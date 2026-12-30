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
    x, y = p.f.evaluate("()=>{const c=Asc.editor.asc_getActiveCellCoord(),o=document.querySelector('#ws-canvas-outer').getBoundingClientRect();return [o.x+c.asc_getX()+9,o.y+c.asc_getY()+9]}")
    p.mouse.click(x, y, button='right'); p.wait_for_timeout(1200)
    for name in names:
        item = p.f.locator('.dropdown-menu li a:visible').filter(has_text=re.compile(r'^\s*' + name + r'\s*($|Ctrl|Alt|Shift)')).first
        try: item.hover(timeout=6000); p.wait_for_timeout(900)
        except Exception: print('  MENU', name, p.f.evaluate("()=>[...document.querySelectorAll('.dropdown-menu a, .dropdown-menu li')].filter(e=>e.offsetWidth>0).map(e=>e.tagName+':'+e.textContent.trim().replace(/\\s+/g,' '))")); raise
    item.click(); p.wait_for_timeout(5000)

threading.Thread(target=ThreadingHTTPServer(('0.0.0.0', 9000), Host).serve_forever, daemon=True).start()
browser = sync_playwright().start().chromium.launch()


for item in (('Delete', 'Row'), ('Insert', 'Row Above')):                # of the table, in the right-click menu
    for where in ('Default', 'View1', 'B filters, A deletes or inserts'):
        book(); a = visit('A'); b = None
        if where != 'Default': js(a, '()=>{Asc.editor.asc_addNamedSheetView(null,true)}')                # View > Sheet View > New
        if where[0] == 'B': b = visit('B'); view(a, None); view(b, 'View1')                              # A goes back to Default, B is in View1
        reader = b or a
        only(reader, 'C1', 'y'); print(f'\n{" > ".join(item)} at A4, {where}'); print('  filter Town = y', seen(reader))
        menu(a, 'A4', *item); print('  afterwards     ', seen(reader), flush=True)
        a.close(); b and b.close()
browser.close()
