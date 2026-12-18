import threading, http.server, socketserver, functools, glob, json
from playwright.sync_api import sync_playwright
H=functools.partial(http.server.SimpleHTTPRequestHandler,directory='site'); H.log_message=lambda *a,**k:None
socketserver.TCPServer.allow_reuse_address=True
srv=socketserver.TCPServer(('127.0.0.1',0),H); PORT=srv.server_address[1]; threading.Thread(target=srv.serve_forever,daemon=True).start()
exe=glob.glob('/opt/pw-browsers/chromium-1228/**/chrome',recursive=True)[0]
res=[]
def ok(n,c,x=''): res.append(bool(c)); print(('PASS ' if c else 'FAIL ')+n,x)
with sync_playwright() as p:
    b=p.chromium.launch(executable_path=exe,args=['--no-sandbox'])
    ctx=b.new_context(timezone_id='America/Los_Angeles',accept_downloads=True)
    ctx.route('**/*',lambda r: r.continue_() if '127.0.0.1' in r.request.url else r.fulfill(status=200,content_type='application/javascript',body=''))
    pg=ctx.new_page(); errs=[]; pg.on('pageerror',lambda e:errs.append(str(e)))
    pg.goto(f'http://127.0.0.1:{PORT}/index.html'); pg.wait_for_timeout(1200)
    # OPFS-backed fake pickers (real FileSystemFileHandles, storable in IndexedDB)
    pg.evaluate("""window.__mkHandle=async(name)=>{const d=await navigator.storage.getDirectory();return d.getFileHandle(name,{create:true})};
      window.showSaveFilePicker=async()=>window.__mkHandle('sync.json');
      window.showOpenFilePicker=async()=>[await window.__mkHandle('sync.json')];
      window.confirm=()=>true;""")
    ok('supported & UI present',pg.evaluate("fileSyncSupported()") and pg.locator('#fileSyncLinkBtn').is_visible())
    pg.evaluate("timeEntries=[emptyEntry('A','1','t')];timeEntries[0].day1_hr='02:00:00';saveData()")
    pg.evaluate("toggleFileSyncLink()"); pg.wait_for_timeout(1200)
    ok('linked + status ok',pg.evaluate("!!fileSyncHandle")=='True' or pg.evaluate("fileSyncState")=='linked', pg.evaluate("[fileSyncState,fileSyncError]"))
    f=json.loads(pg.evaluate("window.__mkHandle('sync.json').then(h=>h.getFile()).then(f=>f.text())"))
    ok('file written with this week',len(json.loads(f['allWeeks']))==1 and 'timerState' in f and f['timerState'] is None and f['metadata']['source']=='file-sync')
    # another device edits file: adds an older week and newer version of existing week
    pg.evaluate("""(async()=>{const h=await __mkHandle('sync.json');const d=JSON.parse(await (await h.getFile()).text());
      const a=JSON.parse(d.allWeeks);const k=Object.keys(a)[0];
      a[k].entries[0].day1_hr='05:00:00';a[k].updatedAt=new Date().toISOString();
      a['2026-11-02']={weekStart:'2026-11-02T08:00:00Z',entries:[emptyEntry('B','2','u')],updatedAt:'2026-11-05T00:00:00Z'};
      d.allWeeks=JSON.stringify(a);const w=await h.createWritable();await w.write(JSON.stringify(d));await w.close();})()""")
    pg.evaluate("fileSyncNow({manual:true})"); pg.wait_for_timeout(800)
    ok('pull merges other device',pg.evaluate("Object.keys(getAllWeeks()).length")==2 and pg.evaluate("sumEntrySeconds(timeEntries)")==5*3600,pg.evaluate("sumEntrySeconds(timeEntries)"))
    # local edit -> auto write (debounced)
    pg.wait_for_timeout(1100); pg.evaluate("timeEntries[0].day2_hr='01:00:00';saveData()"); pg.wait_for_timeout(3500)
    f=json.loads(pg.evaluate("window.__mkHandle('sync.json').then(h=>h.getFile()).then(f=>f.text())"))
    cur=[w for w in json.loads(f['allWeeks']).values() if w['entries'] and w['entries'][0].get('day2_hr')=='01:00:00']
    ok('local save auto-written to file',len(cur)==1)
    # persists across reload (handle in IndexedDB), no re-prompt needed
    pg.reload(); pg.wait_for_timeout(2000)
    pg.evaluate("window.__mkHandle=async(name)=>{const d=await navigator.storage.getDirectory();return d.getFileHandle(name,{create:true})}")
    ok('handle restored after reload',pg.evaluate("!!fileSyncHandle") and pg.evaluate("fileSyncState")=='linked',pg.evaluate("[fileSyncState,fileSyncError]"))
    # corrupt file is never overwritten
    pg.evaluate("(async()=>{const h=await __mkHandle('sync.json');const w=await h.createWritable();await w.write('{ conflicted <<<');await w.close();})()"); pg.wait_for_timeout(300)
    pg.evaluate("fileSyncNow({})"); pg.wait_for_timeout(600)
    txt=pg.evaluate("window.__mkHandle('sync.json').then(h=>h.getFile()).then(f=>f.text())")
    ok('corrupt file protected',txt.startswith('{ conflicted') and pg.evaluate("fileSyncState")=='error',pg.evaluate("fileSyncError"))
    ok('local data intact',pg.evaluate("Object.keys(getAllWeeks()).length")==2)
    # foreign JSON protected
    pg.evaluate("(async()=>{const h=await __mkHandle('sync.json');const w=await h.createWritable();await w.write('{\"hello\":1}');await w.close();})()"); pg.wait_for_timeout(300)
    pg.evaluate("fileSyncNow({})"); pg.wait_for_timeout(600)
    ok('foreign json protected',pg.evaluate("window.__mkHandle('sync.json').then(h=>h.getFile()).then(f=>f.text())")=='{"hello":1}')
    # empty file -> initialised
    pg.evaluate("(async()=>{const h=await __mkHandle('sync.json');const w=await h.createWritable();await w.write('');await w.close();})()"); pg.wait_for_timeout(300)
    pg.evaluate("fileSyncNow({})"); pg.wait_for_timeout(600)
    ok('empty file initialised',pg.evaluate("fileSyncState")=='linked' and len(json.loads(pg.evaluate("window.__mkHandle('sync.json').then(h=>h.getFile()).then(f=>f.text())"))['allWeeks'])>10)
    # permission prompt state
    pg.evaluate("fileSyncHandle.queryPermission=async()=>'prompt';fileSyncHandle.requestPermission=async()=>'granted'")
    pg.evaluate("fileSyncNow({})"); pg.wait_for_timeout(300)
    ok('needs-permission shown, no silent write',pg.evaluate("fileSyncState")=='needs-permission')
    pg.evaluate("fileSyncNow({interactive:true})"); pg.wait_for_timeout(600)
    ok('interactive grant recovers',pg.evaluate("fileSyncState")=='linked')
    # manual export / merge (works without the API)
    with pg.expect_download() as d: pg.evaluate("exportSyncFile()")
    path=d.value.path(); data=json.load(open(path))
    ok('export downloads sync file',len(json.loads(data['allWeeks']))==2)
    other=dict(data); a=json.loads(data['allWeeks']); a['2026-10-05']={'weekStart':'2026-10-05T08:00:00Z','entries':[],'updatedAt':'2026-10-06T00:00:00Z'}; other['allWeeks']=json.dumps(a)
    open('/tmp/other.json','w').write(json.dumps(other))
    pg.set_input_files('#mergeSyncFile','/tmp/other.json'); pg.wait_for_timeout(800)
    ok('merge file adds week',pg.evaluate("Object.keys(getAllWeeks()).length")==3)
    open('/tmp/bad.json','w').write('nope')
    pg.set_input_files('#mergeSyncFile','/tmp/bad.json'); pg.wait_for_timeout(400)
    ok('bad merge file rejected, data kept',pg.evaluate("Object.keys(getAllWeeks()).length")==3 and 'Could not merge' in pg.evaluate("document.getElementById('alertContainer').innerText"))
    # unsupported browser UI
    pg2=ctx.new_page(); pg2.add_init_script("delete window.showSaveFilePicker;delete window.showOpenFilePicker")
    pg2.goto(f'http://127.0.0.1:{PORT}/index.html'); pg2.wait_for_timeout(1200)
    ok('fallback message when API missing',not pg2.locator('#fileSyncLinkBtn').is_visible() and 'Export Sync File' in pg2.evaluate("document.getElementById('fileSyncStatus').textContent"))
    pg.evaluate("window.confirm=()=>true")
    # unlink
    pg.evaluate("toggleFileSyncLink()"); pg.wait_for_timeout(300)
    ok('unlink',pg.evaluate("fileSyncHandle===null") and pg.evaluate("localStorage.getItem('timecard_filesync_on')===null"),pg.evaluate("[String(fileSyncHandle),localStorage.getItem('timecard_filesync_on')]"))
    ok('no page errors',not errs,errs)
    b.close()
print(sum(res),'/',len(res))
