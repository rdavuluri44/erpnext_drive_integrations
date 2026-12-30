# docker run -d -p 8080:80 --add-host files:host-gateway -e JWT_ENABLED=false -e ALLOW_PRIVATE_IP_ADDRESS=true onlyoffice/documentserver:10.0.0.1
# pip install playwright openpyxl && playwright install chromium
import io, json, re, threading, time, urllib.request, zipfile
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

def book(table=True, spelled=True):
    b = openpyxl.Workbook(); s = b.active
    for r in (['No', 'Name', 'Town'], [3, 'cherry', 'x'], [1, 'apple', 'y'], [4, 'date', 'x'], [2, 'banana', 'y']): s.append(r)
    if table: s.add_table(Table(displayName='Data', ref='A1:C5'))        # openpyxl writes headerRowCount="1"
    out = io.BytesIO(); b.save(out)
    if not spelled:                                                      # the same file without that attribute
        old, out = zipfile.ZipFile(out), io.BytesIO()
        with zipfile.ZipFile(out, 'w') as new:
            for n in old.namelist(): new.writestr(n, old.read(n).replace(b' headerRowCount="1"', b''))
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

def sort(p, heading):
    window(p, heading); p.f.get_by_text(re.compile('^Sort lowest to highest$', re.I)).first.click(); p.wait_for_timeout(5000)

def seen(p, last=5):                                      # the rows that are not hidden
    return p.f.evaluate("""(n)=>{const s=Asc.editor.getJsApi().GetActiveSheet(),o=[];for(let r=1;r<=n;r++)if(!s.GetRange("A"+r).GetEntireRow().GetHidden())
      o.push(r+": "+["A","B","C"].map(c=>s.GetRange(c+r).GetValue()).join(" "));return o}""", last)

def close(p):                                             # and wait for the save
    had, end = FILE['version'], time.time() + 60; p.close()
    while FILE['version'] == had and time.time() < end: time.sleep(1)

threading.Thread(target=ThreadingHTTPServer(('0.0.0.0', 9000), Host).serve_forever, daemon=True).start()
browser = sync_playwright().start().chromium.launch()

for spelled in (True, False):
    book(spelled=spelled); print('headerRowCount="1" in the file:', spelled)
    a = visit('A'); print('  opened      ', seen(a)); sort(a, 'B1'); print('  sorted by B ', seen(a)); close(a)
    a = visit('A'); print('  opened again', seen(a)); a.close()
browser.close()
