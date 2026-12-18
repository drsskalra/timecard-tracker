import threading, http.server, socketserver, functools, json, glob
from playwright.sync_api import sync_playwright
H=functools.partial(http.server.SimpleHTTPRequestHandler,directory='site')
H.log_message=lambda *a,**k:None
socketserver.TCPServer.allow_reuse_address=True
srv=socketserver.TCPServer(('127.0.0.1',0),H); PORT=srv.server_address[1]; threading.Thread(target=srv.serve_forever,daemon=True).start()
exe=glob.glob('/opt/pw-browsers/chromium-1228/**/chrome',recursive=True)[0]
errs=[]; res=[]
def ok(n,c,extra=''): res.append((n,bool(c))); print(('PASS ' if c else 'FAIL ')+n,extra)
with sync_playwright() as p:
    b=p.chromium.launch(executable_path=exe,args=['--no-sandbox'])
    ctx=b.new_context(timezone_id='Pacific/Auckland',viewport={'width':1300,'height':900})
    pg=ctx.new_page()
    pg.on('pageerror',lambda e:errs.append(str(e)))
    pg.on('console',lambda m: errs.append('console:'+m.text) if m.type=='error' and 'Failed to load resource' not in m.text else None)
    def route(r):
        u=r.request.url
        if '127.0.0.1' in u: r.continue_()
        else: r.fulfill(status=200,content_type='application/javascript',body='')
    ctx.route('**/*',route)
    pg.goto(f'http://127.0.0.1:{PORT}/index.html'); pg.wait_for_timeout(1500)
    ok('loads, no page errors',not [e for e in errs if not e.startswith('console:')],errs[:3])
    ok('sw registered', pg.evaluate("navigator.serviceWorker.getRegistration().then(r=>!!r)"))
    pg.wait_for_timeout(800)
    ok('sw controls/caches',pg.evaluate("caches.keys().then(k=>k.includes('timecard-tracker-v2'))"))
    # week key local (Auckland is UTC+13 -> old code gave previous day)
    key=pg.evaluate("localDateKey(getWeekDates().monday)")
    mon=pg.evaluate("(()=>{const m=getWeekDates().monday;return m.getDay()+'|'+m.getHours()})()")
    ok('monday midnight', mon=='1|0',mon)
    # start/stop timer
    pg.fill('#projectNameFilter',"O'Brien & <Co>"); pg.fill('#projectName','123'); pg.fill('#taskName','Total station "survey"'); pg.fill('#comment','work')
    pg.evaluate("startTimer()"); pg.wait_for_timeout(300)
    ok('timer running',pg.evaluate("startTime!==null"))
    pg.evaluate("startTimer()") ; ok('double start ignored',pg.evaluate("startTime!==null"))
    pg.evaluate("startTime=Date.now()-3600*1000"); 
    pg.evaluate("weekOffset=-1;loadData();loadWeekDates();updateSummary()")  # browse away while running
    pg.evaluate("stopTimer()"); pg.wait_for_timeout(600)
    ok('stop recorded in CURRENT week', pg.evaluate("weekOffset")==0 and pg.evaluate("sumEntrySeconds(timeEntries)")>=3590, pg.evaluate("sumEntrySeconds(timeEntries)"))
    allw=pg.evaluate("Object.keys(getAllWeeks())")
    ok('week key = local monday', allw==[key], (allw,key))
    ok('names with quotes render escaped', pg.evaluate("""document.getElementById('summaryContainer').innerHTML.includes("O'Brien &amp; &lt;Co&gt;")"""))
    # copy attr round trip
    ok('copy dataset ok', pg.evaluate("[...document.querySelectorAll('[data-copy]')].some(e=>e.dataset.copy===\"O'Brien & <Co>\")"))
    # edit past week then reload -> current week must not look empty
    pg.evaluate("weekOffset=-1;loadData();timeEntries=[emptyEntry('P','1','t')];timeEntries[0].day1_hr='01:00:00';saveData()")
    pg.evaluate("weekOffset=0"); 
    pg.reload(); pg.wait_for_timeout(1200)
    ok('current week survives editing past week', pg.evaluate("sumEntrySeconds(timeEntries)")>=3590, pg.evaluate("sumEntrySeconds(timeEntries)"))
    # week view block edit/drag use right day and project number
    pg.evaluate("switchView('week')")
    pg.evaluate("""(()=>{timeEntries=[];const a=emptyEntry('A','1','T'),b=emptyEntry('A','2','T');
      a.day2_hr='01:00:00';a.day2_clocktime='9:00 AM - 10:00 AM';b.day2_hr='01:00:00';b.day2_clocktime='9:00 AM - 10:00 AM';
      timeEntries.push(a,b);saveData();updateWeekView();})()""")
    ok('two blocks rendered',pg.evaluate("document.querySelectorAll('.time-block').length")==2)
    r=pg.evaluate("updateTimeEntry('A','T','9:00 AM','10:00 AM','11:00 AM','12:00 PM',2,'2')")
    ok('updateTimeEntry targets project number+day', r and pg.evaluate("timeEntries[1].day2_clocktime")=='11:00 AM - 12:00 PM' and pg.evaluate("timeEntries[0].day2_clocktime")=='9:00 AM - 10:00 AM')
    # hidden-block hint + all-day fit
    pg.evaluate("timeEntries[0].day3_hr='01:00:00';timeEntries[0].day3_clocktime='6:00 AM - 7:00 AM';saveData();updateWeekView()")
    ok('hidden hint shown',pg.evaluate("document.getElementById('calendarGrid').innerHTML.includes('outside visible hours')"))
    pg.evaluate("setWorkHours()")
    ok('all day widens',pg.evaluate("+document.getElementById('startHourSelect').value")<=6 and not pg.evaluate("document.getElementById('calendarGrid').innerHTML.includes('outside visible hours')"))
    # delete + undo
    pg.evaluate("pushUndo('x');timeEntries.splice(0,1);saveData();undoLastDelete()")
    ok('undo restores',pg.evaluate("timeEntries.length")==2)
    # midnight split into previous week
    pg.evaluate("localStorage.removeItem(ALL_WEEKS_KEY);timeEntries=[];saveData()")
    pg.fill('#projectNameFilter','M'); pg.fill('#projectName','9'); pg.fill('#taskName','N'); pg.fill('#comment','c')
    pg.evaluate("startTime=Date.now()-30*3600*1000;timerOwnerDeviceId=instanceId")
    pg.evaluate("stopTimer()"); pg.wait_for_timeout(500)
    tot=pg.evaluate("Object.values(getAllWeeks()).reduce((s,w)=>s+sumEntrySeconds(w.entries),0)")
    ok('30h across midnights fully credited',abs(tot-30*3600)<5,tot)
    # clear all removes everything
    pg.evaluate("window.prompt=()=>'DELETE ALL'"); pg.evaluate("clearHistory()")
    pg.reload(); pg.wait_for_timeout(1000)
    ok('clear all stays cleared',pg.evaluate("Object.keys(getAllWeeks()).length")==0 and pg.evaluate("timeEntries.length")==0)
    # merge logic
    m=pg.evaluate("""intelligentMergeV2({allWeeks:JSON.stringify({'2026-12-14':{weekStart:'x',entries:[emptyEntry('A','1','t')],updatedAt:'2026-12-01T00:00:00Z'}}),history:null},
      {allWeeks:JSON.stringify({'2026-12-14':{weekStart:'x',entries:[emptyEntry('A','1','t2')],updatedAt:'2026-12-02T00:00:00Z'},'2026-12-07':{entries:[]}}),history:null}).then(m=>[Object.keys(m.allWeeks).length,m.allWeeks['2026-12-14'].entries[0].task])""")
    ok('merge: newer cloud week wins, extra weeks kept',m==[2,'t2'],m)
    # offline reload via SW
    ctx.set_offline(True)
    pg.reload(); pg.wait_for_timeout(1200)
    ok('offline reload works',pg.evaluate("document.title")=='Time Card Tracker')
    ctx.set_offline(False)
    # arrow key in select does not change week
    pg.evaluate("switchView('week')"); pg.focus('#startHourSelect'); w0=pg.evaluate("weekOffset"); pg.keyboard.press('ArrowLeft')
    ok('arrow in select no week change',pg.evaluate("weekOffset")==w0)
    pg.focus('body'); pg.evaluate("document.activeElement.blur()"); pg.keyboard.press('ArrowLeft')
    ok('arrow on page changes week',pg.evaluate("weekOffset")==w0-1)
    # no Notification (iOS) -> startup must not die
    pg2=ctx.new_page(); pg2.add_init_script("delete window.Notification")
    e2=[]; pg2.on('pageerror',lambda e:e2.append(str(e)))
    pg2.goto(f'http://127.0.0.1:{PORT}/index.html'); pg2.wait_for_timeout(1200)
    ok('works without Notification API',not e2 and pg2.evaluate("typeof setupWeekNavigation")=='function' and pg2.evaluate("document.getElementById('weekDates').textContent.length")>5,e2)
    b.close()
print('errors:',[e for e in errs][:8])
print(sum(1 for _,c in res if c),'/',len(res))
