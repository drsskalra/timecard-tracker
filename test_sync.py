import threading, http.server, socketserver, functools, glob
from playwright.sync_api import sync_playwright
H=functools.partial(http.server.SimpleHTTPRequestHandler,directory='site'); H.log_message=lambda *a,**k:None
socketserver.TCPServer.allow_reuse_address=True
srv=socketserver.TCPServer(('127.0.0.1',0),H); PORT=srv.server_address[1]; threading.Thread(target=srv.serve_forever,daemon=True).start()
exe=glob.glob('/opt/pw-browsers/chromium-1228/**/chrome',recursive=True)[0]
res=[]
def ok(n,c,x=''): res.append(c); print(('PASS ' if c else 'FAIL ')+n,x)
CLOUD="window.__cloud=null;window.__puts=0;window.fetch=async(u,o={})=>{if(String(u).includes('graph.microsoft.com')){if(o.method==='PUT'){window.__cloud=JSON.parse(o.body);window.__puts++;return {ok:true,status:200,json:async()=>({})}}if(!window.__cloud)return {ok:false,status:404,statusText:'nf'};return {ok:true,status:200,json:async()=>JSON.parse(JSON.stringify(window.__cloud))}}return {ok:false,status:404,statusText:'x'}};"
with sync_playwright() as p:
    b=p.chromium.launch(executable_path=exe,args=['--no-sandbox'])
    ctx=b.new_context(timezone_id='America/Los_Angeles')
    pg=ctx.new_page(); errs=[]; pg.on('console',lambda m: print(m.text[:600]) if 'POPSTACK' in m.text else None); pg.on('pageerror',lambda e:errs.append(str(e)))
    ctx.route('**/*',lambda r: r.continue_() if '127.0.0.1' in r.request.url else r.fulfill(status=200,content_type='application/javascript',body=''))
    pg.goto(f'http://127.0.0.1:{PORT}/index.html'); pg.wait_for_timeout(1200)
    pg.evaluate(CLOUD)
    pg.evaluate("""oneDriveAccount={username:'u@x',homeAccountId:'h'};msalInstance={acquireTokenSilent:async()=>({accessToken:'t'})};isOnline=true""")
    # device A saves a week
    pg.evaluate("timeEntries=[emptyEntry('A','1','t')];timeEntries[0].day1_hr='02:00:00';saveData()"); pg.wait_for_timeout(2500)
    ok('auto-sync uploaded',pg.evaluate("window.__puts")>=1 and pg.evaluate("Object.keys(JSON.parse(window.__cloud.allWeeks)).length")==1)
    # device B (cloud) adds another week + newer version of current week
    pg.evaluate("""(()=>{const a=JSON.parse(window.__cloud.allWeeks);a['2026-11-30']={weekStart:'2026-11-30T08:00:00Z',entries:[emptyEntry('B','2','u')],updatedAt:'2026-12-10T00:00:00Z'};window.__cloud.allWeeks=JSON.stringify(a);
       window.__cloud.timerState={isRunning:true,startTime:Date.now()-60000,deviceId:'other',lastUpdate:new Date().toISOString(),projectNameFilter:'Z'}})()""")
    n0=pg.evaluate("document.querySelectorAll('#alertContainer .alert').length")
    pg.evaluate("syncFromOneDriveEnhanced({silent:true})"); pg.wait_for_timeout(500)
    ok('pull merges cloud-only week',pg.evaluate("Object.keys(getAllWeeks()).length")==2)
    ok('merged result pushed back',pg.evaluate("Object.keys(JSON.parse(window.__cloud.allWeeks)).length")==2)
    ok('other device live timer preserved',pg.evaluate("window.__cloud.timerState&&window.__cloud.timerState.deviceId")=='other')
    ok('silent sync shows no toast',pg.evaluate("document.querySelectorAll('#alertContainer .alert').length")==n0)
    # no interactive popup in background when token fails
    pg.evaluate("window.__popup=0;msalInstance.acquireTokenSilent=async()=>{throw new Error('x')};msalInstance.acquireTokenPopup=async()=>{window.__popup++;console.log('POPSTACK',new Error().stack);return {accessToken:'t'}};0")
    r=pg.evaluate("syncFromOneDriveEnhanced({silent:true}).then(()=>'ok',e=>e.message)")
    ok('background never opens popup',pg.evaluate("window.__popup")==0 and 'sign' in r.lower(),(r,pg.evaluate("window.__popup")))
    pg.evaluate("msalInstance.acquireTokenSilent=async()=>({accessToken:'t'})")
    pg.evaluate("window.__cloud.timerState=null")
    # running timer -> timerState uploaded, owner device
    pg.fill('#projectNameFilter','R');pg.fill('#projectName','7');pg.fill('#taskName','Q');pg.fill('#comment','c')
    pg.evaluate("startTimer()"); pg.wait_for_timeout(2500)
    print('DBG',pg.evaluate("[startTime!==null,timerOwnerDeviceId===instanceId,!!oneDriveAccount,window.__cloud&&JSON.stringify(window.__cloud.timerState)]"))
    ok('own timer published',pg.evaluate("window.__cloud.timerState&&window.__cloud.timerState.isRunning&&window.__cloud.timerState.deviceId===instanceId"))
    pg.evaluate("stopTimer()"); pg.wait_for_timeout(2500)
    ok('stop clears timerState/keeps data',pg.evaluate("window.__cloud.timerState")in(None,) or pg.evaluate("window.__cloud.timerState&&window.__cloud.timerState.deviceId")=='other')
    # clear all pushes empty cloud
    pg.evaluate("window.prompt=()=>'DELETE ALL';clearHistory()"); pg.wait_for_timeout(1500)
    ok('clear all overwrites cloud',pg.evaluate("Object.keys(JSON.parse(window.__cloud.allWeeks||'{}')).length")==0,pg.evaluate("window.__cloud.allWeeks"))
    ok('no page errors',not errs,errs)
    b.close()
print(sum(res),'/',len(res))
