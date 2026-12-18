import threading, http.server, socketserver, functools, glob, json, time
from playwright.sync_api import sync_playwright
H=functools.partial(http.server.SimpleHTTPRequestHandler,directory='site'); H.log_message=lambda *a,**k:None
socketserver.TCPServer.allow_reuse_address=True
srv=socketserver.TCPServer(('127.0.0.1',0),H); PORT=srv.server_address[1]; threading.Thread(target=srv.serve_forever,daemon=True).start()
exe=glob.glob('/opt/pw-browsers/chromium-1228/**/chrome',recursive=True)[0]
res=[]
def ok(n,c,x=''): res.append(bool(c)); print(flush=True,*[('PASS ' if c else 'FAIL ')+n,x])
LAT=1.0   # simulated sync-client delay (s) between one device's write and the other seeing it
hist=[(0,'')]           # (visible_from_time, text)  -- shared file as moved by "the sync client"
writer={'who':None}
def shared_read(who):
    now=time.time()
    vis=[h for h in hist if h[0]<=now-(0 if h[2]==who else LAT)] if False else None
files={}
def make_api(who):
    def rd(*a):
        now=time.time()
        cur=None
        for (t,txt,w) in hist:
            if w==who or t<=now-LAT: cur=(t,txt)
        return {'mtime':int(cur[0]*1000) if cur else 0,'text':cur[1] if cur else ''}
    def wr(txt,*a):
        hist.append((time.time(),txt,who)); return True
    return rd,wr
hist[:]=[(0,'','init')]
MOCK="""window.__mock={name:'shared.json',kind:'file',
 getFile:async()=>{const r=await window.sharedRead();return {lastModified:r.mtime,size:r.text.length,text:async()=>r.text}},
 createWritable:async()=>{let b='';return {write:async d=>{b+=d},close:async()=>{await window.sharedWrite(b)},abort:async()=>{}}},
 queryPermission:async()=>'granted',requestPermission:async()=>'granted'};"""
def new_device(b,who):
    ctx=b.new_context(timezone_id='America/Los_Angeles')
    ctx.route('**/*',lambda r: r.continue_() if '127.0.0.1' in r.request.url else r.fulfill(status=200,content_type='application/javascript',body=''))
    pg=ctx.new_page(); errs=[]; pg.on('pageerror',lambda e:errs.append(str(e)))
    rd,wr=make_api(who)
    pg.expose_function('sharedRead',rd); pg.expose_function('sharedWrite',wr)
    pg.goto(f'http://127.0.0.1:{PORT}/index.html'); pg.wait_for_timeout(1000)
    pg.evaluate(MOCK)
    pg.evaluate("fileSyncHandle=window.__mock;localStorage.setItem('timecard_filesync_on','1');updateFileSyncUI();fileSyncNow({})")
    return ctx,pg,errs
def tm(pg): return pg.evaluate("[startTime!==null,sharedTimerId,document.getElementById('startBtn').disabled,document.getElementById('stopBtn').disabled]")
with sync_playwright() as p:
    b=p.chromium.launch(executable_path=exe,args=['--no-sandbox'])
    cA,A,eA=new_device(b,'A'); cB,B,eB=new_device(b,'B')
    A.wait_for_timeout(500)
    # ---- 1. start on A -> B follows (real 3 s poll, no manual trigger)
    A.fill('#projectNameFilter','Acme'); A.fill('#projectName','100'); A.fill('#taskName','Design'); A.fill('#comment','working')
    A.evaluate("startTimer()"); t0=time.time()
    A.wait_for_timeout(400)
    got=False
    for _ in range(40):
        B.wait_for_timeout(250)
        if B.evaluate("startTime!==null"): got=True; break
    lat=time.time()-t0
    ok('B adopts running timer started on A (poll+latency)',got,f'{lat:.1f}s')
    ok('same start time on both',A.evaluate("startTime")==B.evaluate("startTime"))
    ok('B form fields + buttons',B.evaluate("[document.getElementById('taskName').value,document.getElementById('startBtn').disabled,document.getElementById('stopBtn').disabled]")==['Design',True,False])
    ok('both share same timer id',A.evaluate("sharedTimerId")==B.evaluate("sharedTimerId") and A.evaluate("sharedTimerId"))
    # ---- 2. stop on B -> A clears, entry recorded ONCE
    A.evaluate("startTime=startTime-1800*1000;persistRunningTimerState()")   # make it 30 min long (also tests start-time edit sharing)
    A.wait_for_timeout(500)
    for _ in range(40):
        B.wait_for_timeout(250)
        if abs(B.evaluate("startTime")-A.evaluate("startTime"))<1000: break
    ok('start-time edit on A propagates to B',abs(B.evaluate("startTime")-A.evaluate("startTime"))<1000)
    B.evaluate("stopTimer()"); t0=time.time()
    B.wait_for_timeout(300)
    for _ in range(40):
        A.wait_for_timeout(250)
        if A.evaluate("startTime===null"): break
    ok('A stops after B stops',A.evaluate("startTime===null") and not A.evaluate("document.getElementById('startBtn').disabled"),f'{time.time()-t0:.1f}s')
    sa=A.evaluate("sumEntrySeconds(timeEntries)"); sb=B.evaluate("sumEntrySeconds(timeEntries)")
    ok('time recorded exactly once on both (no double count)',sa==sb and 1795<=sa<=1815,(sa,sb))
    ok('A shows entry made by B',A.evaluate("timeEntries.length")==1)
    ok('timer not resurrected',A.evaluate("startTime===null") and B.evaluate("startTime===null"))
    # ---- 3. start on B, stop on A (symmetry) + both-click-stop race
    B.evaluate("startTimer()")
    for _ in range(40):
        A.wait_for_timeout(250)
        if A.evaluate("startTime!==null"): break
    ok('A adopts timer started on B',A.evaluate("startTime!==null"))
    A.wait_for_timeout(1500)
    A.evaluate("stopTimer()"); B.evaluate("stopTimer()")      # both press stop at the same moment
    A.wait_for_timeout(5000)
    ok('simultaneous stop: both stopped',A.evaluate("startTime===null") and B.evaluate("startTime===null"))
    sa=A.evaluate("sumEntrySeconds(timeEntries)"); sb=B.evaluate("sumEntrySeconds(timeEntries)")
    ok('simultaneous stop: totals agree, no ~2x',sa==sb and sa<1800+30,(sa,sb))
    # ---- 4. stop on A with B reloaded in between (restore)
    A.fill('#taskName','Design')
    A.evaluate("startTimer()")
    for _ in range(40):
        B.wait_for_timeout(250)
        if B.evaluate("startTime!==null"): break
    B.reload(); B.wait_for_timeout(1000); B.evaluate(MOCK); B.evaluate("fileSyncHandle=window.__mock;localStorage.setItem('timecard_filesync_on','1');fileSyncNow({})"); B.wait_for_timeout(800)
    ok('B restores shared timer after reload',B.evaluate("startTime!==null") and B.evaluate("sharedTimerId")==A.evaluate("sharedTimerId"),tm(B))
    A.evaluate("stopTimer()")
    for _ in range(40):
        B.wait_for_timeout(250)
        if B.evaluate("startTime===null"): break
    ok('reloaded B follows A stop',B.evaluate("startTime===null"))
    # ---- 5. heartbeat + abandoned timers
    A.evaluate("startTimer()"); A.wait_for_timeout(500)
    u0=json.loads(hist[-1][1])['sharedTimer']['updatedAt']
    A.evaluate("lastSharedPublishAt=Date.now()-61000"); A.wait_for_timeout(2500)
    u1=json.loads([h for h in hist if h[1]][-1][1])['sharedTimer']['updatedAt']
    ok('heartbeat refreshes updatedAt',u1>u0,(u0,u1))
    A.evaluate("stopTimer()")
    for _ in range(40):
        B.wait_for_timeout(250)
        if B.evaluate("startTime===null"): break
    old=json.dumps({'id':'tOLD_x','status':'running','startTime':int(time.time()*1000)-7200000,'projectNameFilter':'Z','project':'9','task':'Ghost','comment':'','updatedBy':'dead','updatedAt':'2020-01-01T00:00:00Z'})
    B.evaluate("(async()=>{const r=await intelligentMergeV2(snapshotLocalForSync(),{});const w=buildSyncPayload();w.sharedTimer=%s;window.sharedWrite(JSON.stringify(w))})()"%old)
    B.wait_for_timeout(2500); A.wait_for_timeout(3500)
    ok('abandoned running timer is NOT adopted',A.evaluate("startTime===null") and B.evaluate("startTime===null"),(A.evaluate("startTime"),B.evaluate("startTime")))
    # ---- 6. conflict: both start different timers within sync latency
    A.evaluate("localStorage.removeItem('timecard_shared_timer')"); B.evaluate("localStorage.removeItem('timecard_shared_timer')")
    def setf(pg,f,p,k,c): pg.evaluate("([f,p,k,c])=>{for(const [id,v] of [['projectNameFilter',f],['projectName',p],['taskName',k],['comment',c]]) document.getElementById(id).value=v}",[f,p,k,c])
    setf(A,'Acme','100','TaskA','ca'); setf(B,'Beta','200','TaskB','cb')
    A.evaluate("startTimer()"); B.evaluate("startTimer()")
    A.wait_for_timeout(5000); B.wait_for_timeout(1000)
    print('state',A.evaluate("[sharedConflictWarnedFor,startTime!==null,sharedTimerId]"),B.evaluate("[sharedConflictWarnedFor,startTime!==null,sharedTimerId]"),flush=True)
    ok('conflict surfaced to the user, both timers keep running',(A.evaluate("sharedConflictWarnedFor")or B.evaluate("sharedConflictWarnedFor")) and A.evaluate("startTime!==null") and B.evaluate("startTime!==null"))
    print('stopping',flush=True)
    A.evaluate("stopTimer()"); print('A stopped',flush=True); B.evaluate("stopTimer()"); A.wait_for_timeout(3000)
    ok('no page errors',not eA and not eB,(eA,eB))
    b.close()
print(sum(res),'/',len(res))
