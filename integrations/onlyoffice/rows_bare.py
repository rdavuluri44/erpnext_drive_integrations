# docker run -d -p 8080:80 --add-host files:host-gateway -e JWT_ENABLED=false -e ALLOW_PRIVATE_IP_ADDRESS=true onlyoffice/documentserver:10.0.0.1
# pip install playwright openpyxl && playwright install chromium
import io, json, threading, time, urllib.request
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

def saved():                                              # what the saved file holds, hidden or not
    s = openpyxl.load_workbook(io.BytesIO(FILE['data'])).active
    return [[c.value for c in r] for r in s.iter_rows(2, 10, 1, 3) if r[0].value is not None], [n for n in range(1, 11) if s.row_dimensions[n].hidden]

threading.Thread(target=ThreadingHTTPServer(('0.0.0.0', 9000), Host).serve_forever, daemon=True).start()
browser = sync_playwright().start().chromium.launch()

DELETE, INSERT = ("()=>{Asc.editor.asc_%s('Data',Asc.%s)}" % x for x in (('deleteCellsInTable', 'c_oAscDeleteOptions.DeleteRows'), ('insertCellsInTable', 'c_oAscInsertOptions.InsertTableRowAbove')))
for what, code in (('Delete > Table rows', DELETE), ('Insert > Table rows above', INSERT)):
    for own_view in (True, False):
        for people in (1, 2):
            book(); a = visit('A'); b = None
            if own_view: js(a, '()=>{Asc.editor.asc_addNamedSheetView(null,true)}')                      # View > Sheet View > New
            if people == 2:
                b = visit('B')
                if own_view: view(b, 'View1')
            only(a, 'C1', 'y')
            print(f'\n{what} at A4, {"View1" if own_view else "Default"}, {people} in the file'); print('  filter Town = y  ', seen(a))
            go(a, 'A4'); js(a, code)                                                                      # right-click > the menu item
            print('  A sees           ', seen(a))
            if b: print('  B sees           ', seen(b))
            who, name = (b, 'B') if b else (a, 'A')
            if own_view:
                view(who, None); view(who, 'View1'); print(f'  {name} chose Default, then View1 again', seen(who))
                if b: print('  A now sees       ', seen(a))
            try:
                js(a, "()=>{Asc.editor.asc_reapplyAutoFilter('Data')}"); print('  A: Reapply       ', seen(a))      # Data > Reapply
                if b: print('  B now sees       ', seen(b))
            except Exception as e: print('  Reapply:', str(e)[:200])
            had = FILE['version']; a.close(); b and b.close()
            for _ in range(40):
                if FILE['version'] > had: break
                time.sleep(2)
            print('  the saved file   ', saved() if FILE['version'] > had else 'NOT SAVED', flush=True)
browser.close()
