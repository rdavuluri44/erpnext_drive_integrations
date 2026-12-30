#!/usr/bin/env python3
"""The shortest steps for reports to ONLYOFFICE, on its own image without anything of ours. Made-up workbook. A trial only, not for a release.

    docker run -d -p 8080:80 --add-host files:host-gateway -e JWT_ENABLED=false -e ALLOW_PRIVATE_IP_ADDRESS=true onlyoffice/documentserver:10.0.0.1
    pip install playwright openpyxl && playwright install chromium
    python report_steps.py header|undo|row|rename|old|line
"""
import io, json, re, sys, threading, time, urllib.request, zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import openpyxl
from openpyxl.worksheet.table import Table
from playwright.sync_api import sync_playwright

FILE = {'data': b'', 'version': 1}
PAGE = '''<body style="margin:0;height:100vh"><div id="e"></div><script src="http://localhost:8080/web-apps/apps/api/documents/api.js"></script><script>
new DocsAPI.DocEditor("e",{documentType:"cell",width:"100%%",height:"100%%",document:{fileType:"xlsx",key:"%s",title:"book.xlsx",url:"http://files:9000/book.xlsx"},
editorConfig:{callbackUrl:"http://files:9000/save",user:{id:"%s",name:"%s"}},events:{onDocumentReady(){window.ready=1}}})</script>'''


class Host(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def reply(self, body, kind):
        self.send_response(200); self.send_header('Content-Type', kind); self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        if 'book' in self.path: return self.reply(FILE['data'], 'application/octet-stream')
        who = self.path[-1]
        self.reply((PAGE % (RUN + str(FILE['version']), who, who)).encode(), 'text/html')
    def do_POST(self):
        said = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if said['status'] == 2 and said['key'] == RUN + str(FILE['version']):      # not a late save of the file before
            FILE['data'] = urllib.request.urlopen(said['url']).read(); FILE['version'] += 1
        self.reply(b'{"error":0}', 'application/json')


def book(rows, spelled=True, table=True):
    b = openpyxl.Workbook(); s = b.active
    for r in rows: s.append(r)
    if table: s.add_table(Table(displayName='Data', ref=s.dimensions))       # openpyxl spells out headerRowCount="1"
    out = io.BytesIO(); b.save(out)
    if not spelled:                                                          # the same file with the attribute left out, as Excel writes it
        old, out = zipfile.ZipFile(out), io.BytesIO()
        with zipfile.ZipFile(out, 'w') as new:
            for n in old.namelist(): new.writestr(n, old.read(n).replace(b' headerRowCount="1"', b''))
    FILE.update(data=out.getvalue(), version=FILE['version'] + 1)


def visit(browser, who, prepare=None):
    p = browser.new_page(viewport={'width': 1500, 'height': 900})
    p.errors = []; p.on('pageerror', lambda e: p.errors.append(e.message))
    if prepare: prepare(p)
    p.goto('http://localhost:9000/' + who); p.wait_for_function('window.ready', timeout=90000); p.wait_for_timeout(5000)
    p.f = next(f for f in p.frames if 'spreadsheeteditor' in f.url)
    return p


def js(p, code, *a):
    said = p.f.evaluate(code, *a); p.wait_for_timeout(4000)
    return said


def go(p, cell):
    p.f.fill('#ce-cell-name', cell); p.keyboard.press('Enter'); p.wait_for_timeout(700)


def write(p, cell, text):
    go(p, cell); p.keyboard.type(text); p.keyboard.press('Enter'); p.wait_for_timeout(3000)


def window(p, heading):
    go(p, heading); p.keyboard.press('Alt+ArrowDown'); p.f.wait_for_selector('.filter-dlg', timeout=10000); p.wait_for_timeout(1000)


def sort(p, heading):
    window(p, heading); p.f.get_by_text(re.compile('^Sort (A to Z|lowest to highest)$', re.I)).first.click(); p.wait_for_timeout(5000)


def only(p, heading, word):
    window(p, heading); p.f.click('#id-sd-cell-search input'); p.keyboard.type(word, delay=80); p.wait_for_timeout(1500)
    p.f.locator('.filter-dlg .btn.primary').first.click(); p.wait_for_timeout(5000)


def seen(p, last=9):
    """Every row that is not hidden: its number and what it holds."""
    return p.f.evaluate('''(n)=>{const s=Asc.editor.getJsApi().GetActiveSheet(),o=[];for(let r=1;r<=n;r++)if(!s.GetRange("A"+r).GetEntireRow().GetHidden())
      o.push(r+": "+["A","B","C"].map(c=>s.GetRange(c+r).GetValue()).join(" "));return o}''', last)


def close(*people):
    had = FILE['version']
    for p in people: p.close()
    end = time.time() + 60
    while FILE['version'] == had and time.time() < end: time.sleep(1)
    print('  saved:', FILE['version'] > had)


ROWS = [['No', 'Name', 'Town'], [3, 'cherry', 'x'], [1, 'apple', 'y'], [4, 'date', 'x'], [2, 'banana', 'y']]


def header(browser):
    for spelled in (True, False):
        book(ROWS, spelled)
        xml = zipfile.ZipFile(io.BytesIO(FILE['data'])).read('xl/tables/table1.xml').decode()
        print('== table written', re.search('<table [^>]*>', xml)[0])
        a = visit(browser, 'A'); print('  opened      ', seen(a, 6))
        sort(a, 'B1'); print('  sorted by B ', seen(a, 6)); close(a)
        s = openpyxl.load_workbook(io.BytesIO(FILE['data'])).active
        print('  saved file  ', [[c.value for c in r] for r in s.iter_rows()])
        a = visit(browser, 'A'); print('  opened again', seen(a, 6), a.errors); a.close()


def undo(browser):
    for table in (True, False):
        for people in (1, 2):
            book(ROWS, table=table)
            print('==', 'table' if table else 'cells', 'people in the file:', people)
            a = visit(browser, 'A'); b = visit(browser, 'B') if people == 2 else None
            if table: sort(a, 'B1')
            else:
                go(a, 'A2:C5'); js(a, '()=>{Asc.editor.asc_sortColFilter(Asc.c_oAscSortOptions.Ascending,"")}')
            print('  sorted    ', seen(a, 5))
            for n in (1, 2):
                off = a.f.locator('button:has(.btn-undo):visible').first.is_disabled()
                print('  undo greyed out:', off)
                if off: break
                a.f.locator('button:has(.btn-undo):visible').first.click(); a.wait_for_timeout(5000)
                print('  after undo', seen(a, 5), 'B:', b and seen(b, 5), a.errors)
            write(a, 'A9', 'typed'); a.f.locator('button:has(.btn-undo):visible').first.click(); a.wait_for_timeout(3000); print('  a typed cell, then undo: A9 =', repr(seen(a)[-1]))
            for p in (a, b):
                if p: p.close()


def row(browser):
    for view in (True, False):
        book(ROWS); a = visit(browser, 'A')
        if view: js(a, '()=>{Asc.editor.asc_addNamedSheetView(null,true)}')       # View > Sheet view > New
        name = js(a, '()=>Asc.editor.asc_getActiveNamedSheetView(0)'); print('== view:', name)
        b = visit(browser, 'B')
        if view: js(b, '(n)=>{Asc.editor.asc_setActiveNamedSheetView(n)}', name)   # View > Sheet view > View1
        only(a, 'C1', 'y'); print('  filtered   A', seen(a, 6), 'B', seen(b, 6))
        go(a, 'A5'); js(a, '()=>{Asc.editor.asc_insertCells(Asc.c_oAscInsertOptions.InsertRows)}')       # Home > Insert cells > Entire row
        print('  row put in A', seen(a, 7), 'B', seen(b, 7))
        write(a, 'A5', '99'); print('  99 typed   A', seen(a, 7), 'B', seen(b, 7), a.errors + b.errors); close(a, b)
        a = visit(browser, 'A')
        if view: js(a, '(n)=>{Asc.editor.asc_setActiveNamedSheetView(n)}', name)
        print('  opened again', seen(a, 7)); a.close()


def above(browser):
    """Is it the row above? Rows 2 and 4 are hidden, 3 and 5 are seen: a row put in at 5 (4 is above it) and one put in at 4 (3 is above it)."""
    for cell in ('A5', 'A4'):
        book(ROWS); a = visit(browser, 'A'); js(a, '()=>{Asc.editor.asc_addNamedSheetView(null,true)}'); b = visit(browser, 'B')
        js(b, '()=>{Asc.editor.asc_setActiveNamedSheetView("View1")}'); only(a, 'C1', 'y')
        go(a, cell); js(a, '()=>{Asc.editor.asc_insertCells(Asc.c_oAscInsertOptions.InsertRows)}')
        print('== a row put in at', cell, '\n  A', seen(a, 7), '\n  B', seen(b, 7)); a.close(); b.close()


def rename(browser):
    for change in (True, False):
        book(ROWS); a = visit(browser, 'A'); js(a, '()=>{Asc.editor.asc_addNamedSheetView(null,true)}'); print('== renamed:', change)
        only(a, 'C1', 'y'); print('  filtered', seen(a, 5))
        if change:                                                               # Formula > Named ranges > Name manager > Edit
            go(a, 'A3'); js(a, '()=>{Asc.editor.asc_changeDisplayNameTable("Data","Data2")}'); print('  renamed ', seen(a, 5))
        window(a, 'C1')
        print('  filter window:', a.f.evaluate('''()=>[...document.querySelectorAll('#id-dlg-filter-values .item')].map(e=>e.innerText.trim().split("\\n")[0])'''),
              a.f.evaluate('''()=>[...document.querySelectorAll('.filter-dlg li')].filter(e=>/^clear/i.test(e.innerText.trim())).map(e=>e.innerText.trim()+(/disabled/.test(e.innerHTML+e.className)?" (grey)":" (can be pressed)"))'''))
        a.keyboard.press('Escape'); a.wait_for_timeout(800); a.keyboard.press('Escape'); write(a, 'E9', 'z'); close(a)
        a = visit(browser, 'A'); js(a, '()=>{Asc.editor.asc_setActiveNamedSheetView("View1")}'); print('  opened again, View1', seen(a, 5), a.errors); a.close()


def says(p):
    return p.f.evaluate("""()=>[...document.querySelectorAll('.asc-window,.notification-popup,.asc-synctip,.synch-tip-root')].filter(e=>e.offsetWidth).map(e=>e.innerText.replace(/\\s+/g,' ')).join(' | ').slice(0,400)""")


def old(browser):
    """The steps of issue 4051, and the two places named there."""
    for what in ('filtered again', 'a column put in inside the table'):
        book(ROWS); a = visit(browser, 'A'); js(a, '()=>{Asc.editor.asc_addNamedSheetView(null,true)}'); print('== renamed, then', what)
        only(a, 'C1', 'y'); js(a, '()=>{Asc.editor.asc_clearFilter()}'); go(a, 'A3'); js(a, '()=>{Asc.editor.asc_changeDisplayNameTable("Data","Data2")}')
        if what == 'filtered again': only(a, 'C1', 'x')
        else: go(a, 'B3'); js(a, '()=>{Asc.editor.asc_insertCells(Asc.c_oAscInsertOptions.InsertColumns)}')
        print('  then', seen(a, 5), 'says:', says(a), a.errors); a.screenshot(path='old-%d.png' % len(what)); a.close()


def line(browser):
    for typed in (True, False):
        book(ROWS); held = {'cut': False, 'open': []}

        def prepare(p):
            def connect(ws):
                if held['cut']: return ws.close()
                server = ws.connect_to_server(); ws.on_message(server.send); server.on_message(ws.send); held['open'].append(ws)
            p.route_web_socket(re.compile('.*'), connect)
        a = visit(browser, 'A', prepare); print('== a cell typed a second before the line is cut:', typed)
        write(a, 'E2', 'long before'); a.wait_for_timeout(6000)
        if typed: go(a, 'E3'); a.keyboard.type('just before'); a.keyboard.press('Enter'); a.wait_for_timeout(1000)
        held['cut'] = True
        for ws in held['open']: ws.close()
        a.wait_for_timeout(5000); held['cut'] = False; a.wait_for_timeout(60000)
        print('  errors:', a.errors[:3], '\n  message:', says(a), '| name box disabled:', a.f.locator('#ce-cell-name').is_disabled(), '| connections:', len(held['open'])); a.screenshot(path='line-%s.png' % typed)
        if a.f.locator('#ce-cell-name').is_disabled(): a.keyboard.type('after'); a.keyboard.press('Enter'); a.wait_for_timeout(3000); print('  typed anyway:', says(a), a.errors); a.screenshot(path='line-%s-typed.png' % typed); close(a); continue
        write(a, 'E4', 'after'); print('  E2..E4 on the screen:', a.f.evaluate('()=>["E2","E3","E4"].map(c=>Asc.editor.getJsApi().GetActiveSheet().GetRange(c).GetValue())')); close(a)
        s = openpyxl.load_workbook(io.BytesIO(FILE['data'])).active; print('  in the file:', [s[c].value for c in ('E2', 'E3', 'E4')])


RUN = 'k%d-' % time.time()
if __name__ == '__main__':
    threading.Thread(target=ThreadingHTTPServer(('0.0.0.0', 9000), Host).serve_forever, daemon=True).start()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        globals()[sys.argv[1]](browser)
