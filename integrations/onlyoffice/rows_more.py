# docker run -d -p 8080:80 --add-host files:host-gateway -e JWT_ENABLED=false -e ALLOW_PRIVATE_IP_ADDRESS=true onlyoffice/documentserver:10.0.0.1
# pip install playwright openpyxl && playwright install chromium
import io, json, re, threading, time, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import openpyxl
from openpyxl.worksheet.table import Table
from playwright.sync_api import sync_playwright

RUN, FILE = 'k%d-' % time.time(), {'data': b'', 'version': 1}
PAGE = """<body style="margin:0;height:100vh"><div id="e"></div><script src="http://localhost:8080/web-apps/apps/api/documents/api.js"></script><script>
new DocsAPI.DocEditor("e",{documentType:"cell",width:"100%%",height:"100%%",document:{fileType:"xlsx",key:"%s",title:"book.xlsx",url:"http://files:9000/book.xlsx"},
editorConfig:{callbackUrl:"http://files:9000/save",user:{id:"%s",name:"%s"}},events:{onDocumentReady(){window.ready=1}}})</script>"""

class Host(BaseHTTPRequestHandler):                       # serves the file and the page, takes the saved file
    def log_message(self, *a): pass
    def reply(self, body, kind):
        self.send_response(200); self.send_header('Content-Type', kind); self.send_header('Content-Length', str(len(body)))
        self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        if 'book' in self.path: return self.reply(FILE['data'], 'application/octet-stream')
        self.reply((PAGE % (RUN + str(FILE['version']), self.path[-1], self.path[-1])).encode(), 'text/html')
    def do_POST(self):
        said = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if said['status'] == 2 and said['key'] == RUN + str(FILE['version']):
            FILE['data'] = urllib.request.urlopen(said['url']).read(); FILE['version'] += 1
        self.reply(b'{"error":0}', 'application/json')

def book():
    b = openpyxl.Workbook(); s = b.active
    for r in [['No', 'Name', 'Town']] + [[n, 'name%d' % n, 'xy'[n % 2]] for n in range(1, 9)]: s.append(r)      # Town: y x y x y x y x
    s.add_table(Table(displayName='Data', ref='A1:C9'))
    out = io.BytesIO(); b.save(out)
    FILE.update(data=out.getvalue(), version=FILE['version'] + 1)

def visit(who):
    p = browser.new_page(viewport={'width': 1500, 'height': 900})
    p.goto('http://localhost:9000/' + who); p.wait_for_function('window.ready', timeout=90000); p.wait_for_timeout(5000)
    p.f = next(f for f in p.frames if 'spreadsheeteditor' in f.url)
    return p

def js(p, code, *a):
    said = p.f.evaluate(code, *a); p.wait_for_timeout(4000)
    return said

def go(p, cell):
    p.f.fill('#ce-cell-name', cell); p.keyboard.press('Enter'); p.wait_for_timeout(700)

def window(p, heading):                                   # the filter window of a heading
    go(p, heading); p.keyboard.press('Alt+ArrowDown'); p.f.wait_for_selector('.filter-dlg'); p.wait_for_timeout(1000)

def only(p, heading, word):                               # filter by one word
    window(p, heading); p.f.click('#id-sd-cell-search input'); p.keyboard.type(word, delay=80); p.wait_for_timeout(1500)
    p.f.locator('.filter-dlg .btn.primary').first.click(); p.wait_for_timeout(5000)

def seen(p, last=10):                                     # the rows that are not hidden
    return p.f.evaluate("""(n)=>{const s=Asc.editor.getJsApi().GetActiveSheet(),o=[];for(let r=2;r<=n;r++)if(!s.GetRange("A"+r).GetEntireRow().GetHidden()&&s.GetRange("A"+r).GetValue()!=='')
      o.push(r+": "+["A","B","C"].map(c=>s.GetRange(c+r).GetValue()).join(" "));return o}""", last)

def view(p, name): js(p, '(n)=>{Asc.editor.asc_setActiveNamedSheetView(n)}', name)                       # View > Sheet View > the view, or Default

def menu(p, cell, *names):                                # right-click on a cell, then the menu items
    go(p, cell)
    x, y = p.f.evaluate("()=>{const c=Asc.editor.asc_getActiveCellCoord(),o=document.querySelector('#ws-canvas-outer').getBoundingClientRect();return [o.x+c.asc_getX()+15,o.y+c.asc_getY()+8]}")
    p.mouse.click(x, y); p.wait_for_timeout(800)
    texts = lambda: p.f.evaluate("()=>[...document.querySelectorAll('.dropdown-menu a')].filter(e=>e.getBoundingClientRect().width>0).map(e=>e.innerText.trim().split(/\\s{2,}|\\n|\\t/)[0])")
    for turn in range(3):
        p.mouse.click(x, y, button='right', delay=90); p.wait_for_timeout(1500)
        if 'Delete' in str(texts()): break
        print('  no menu yet:', texts(), p.f.evaluate("([x,y])=>{const e=document.elementFromPoint(x,y);return [x,y,e&&e.id,e&&String(e.className).slice(0,40),document.querySelector('#ce-cell-name').value]}", [x, y]))
        p.keyboard.press('Escape'); p.wait_for_timeout(500)
    try:
        for name in names:
            item = p.f.locator('.dropdown-menu a:visible').filter(has_text=re.compile(r'^\s*' + name + r'\s*($|Ctrl|Alt|Shift)')).first
            item.hover(timeout=6000); p.wait_for_timeout(1000)
        item.click(); p.wait_for_timeout(5000); print('  (through the menu)')
    except Exception:
        print('  MENU', texts(), '- the function behind it is called instead'); p.keyboard.press('Escape'); p.keyboard.press('Escape'); go(p, cell)
        js(p, "()=>{Asc.editor.asc_%s('Data',Asc.%s)}" % (('deleteCellsInTable', 'c_oAscDeleteOptions.DeleteRows') if names[0] == 'Delete' else ('insertCellsInTable', 'c_oAscInsertOptions.InsertTableRowAbove')))

threading.Thread(target=ThreadingHTTPServer(('0.0.0.0', 9000), Host).serve_forever, daemon=True).start()
browser = sync_playwright().start().chromium.launch()


KEY = lambda p, k: (p.f.evaluate('()=>{Asc.editor.asc_enableKeyEvents(true)}'), p.keyboard.press(k), p.wait_for_timeout(5000))
def after(p, what): print(f'  {what:38}', seen(p), flush=True)
def trouble(p, own):
    book(); a = visit('A')
    if own: js(a, '()=>{Asc.editor.asc_addNamedSheetView(null,true)}')
    only(a, 'C1', 'y'); return a
for own in (False, True):
    for way in ('undo', 'filter again', 'clear', 'other word', 'reapply', 'close and open'):
        a = trouble(None, own); js(a, "()=>{Asc.editor.asc_deleteCellsInTable('Data',Asc.c_oAscDeleteOptions.DeleteRows)}") if False else menu(a, 'A4', 'Delete', 'Row')
        print(f'\nput right by: {way}, {"View1" if own else "Default"}'); after(a, 'after deleting')
        try:
            if way == 'undo': js(a, '()=>{Asc.editor.asc_Undo()}')
            if way == 'filter again': only(a, 'C1', 'y')
            if way == 'other word': only(a, 'C1', 'x')
            if way == 'clear': js(a, '()=>{Asc.editor.asc_clearFilter()}')
            if way == 'reapply': js(a, "()=>{Asc.editor.asc_reapplyAutoFilter('Data')}")
            if way == 'close and open':
                had = FILE['version']; a.close()
                for _ in range(60):
                    if FILE['version'] > had: break
                    time.sleep(2)
                s = openpyxl.load_workbook(io.BytesIO(FILE['data'])).active
                print('  saved', FILE['version'] > had, [[c.value for c in r] for r in s.iter_rows(2, 10, 1, 3) if r[0].value is not None], 'hidden', [n for n in range(1, 11) if s.row_dimensions[n].hidden])
                a = visit('A')
                if own: after(a, 'opened, Default'); view(a, 'View1')
            after(a, 'then')
            if way == 'reapply': js(a, '()=>{Asc.editor.asc_clearFilter()}'); after(a, 'then cleared')
        except Exception as e: print('  BROKE', str(e)[:300])
        a.close()
for own in (False, True):
    a = trouble(None, own); go(a, 'A4'); js(a, '()=>{Asc.editor.asc_deleteCells(Asc.c_oAscDeleteOptions.DeleteRows)}')
    print(f'\ncontrol: a whole sheet row deleted, {"View1" if own else "Default"}'); after(a, 'afterwards'); a.close()
for own in (False, True):                                 # a plain range with filter buttons, cells moved up
    book(); a = visit('A'); js(a, "()=>{Asc.editor.asc_convertTableToRange('Data')}")
    if own: js(a, '()=>{Asc.editor.asc_addNamedSheetView(null,true)}')
    print(f'\na range, not a table, {"View1" if own else "Default"}')
    try:
        go(a, 'A1'); js(a, '()=>{if(!Asc.editor.asc_getCellInfo().asc_getAutoFilterInfo()||!Asc.editor.asc_getCellInfo().asc_getAutoFilterInfo().asc_getIsAutoFilter())Asc.editor.asc_addAutoFilter()}')
        only(a, 'C1', 'y'); after(a, 'filter Town = y')
        a.f.fill('#ce-cell-name', 'A4:C4'); a.keyboard.press('Enter'); a.wait_for_timeout(700)
        js(a, '()=>{Asc.editor.asc_deleteCells(Asc.c_oAscDeleteOptions.DeleteCellsAndShiftTop)}'); after(a, 'three cells deleted, moved up')
        print('  window:', a.f.evaluate('()=>[...document.querySelectorAll(".asc-window .info-box")].map(e=>e.innerText).join(" ")')[:200])
    except Exception as e: print('  BROKE', str(e)[:300])
    a.close()
browser.close()
