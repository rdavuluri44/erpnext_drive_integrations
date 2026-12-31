# docker run -d -p 8080:80 --add-host files:host-gateway -e JWT_ENABLED=false -e ALLOW_PRIVATE_IP_ADDRESS=true onlyoffice/documentserver:10.0.0.1
# pip install playwright openpyxl && playwright install chromium
import io, json, re, threading, time, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import openpyxl
from openpyxl.comments import Comment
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
    for n in range(1, 9): s.append([n, 'name%d' % n])     # rows 1 to 8, columns A and B; no table, no filter
    s['B6'].comment = Comment('about record 6', 'Somebody')
    out = io.BytesIO(); b.save(out)
    FILE.update(data=out.getvalue(), version=FILE['version'] + 1)

def visit(who):
    p = browser.new_page(viewport={'width': 1500, 'height': 900})
    p.goto('http://localhost:9000/' + who); p.wait_for_function('window.ready', timeout=90000); p.wait_for_timeout(5000)
    p.f = next(f for f in p.frames if 'spreadsheeteditor' in f.url)
    return p

def do(p, cells, code, wait=5000):
    p.bring_to_front()
    if cells: p.f.fill('#ce-cell-name', cells); p.keyboard.press('Enter'); p.wait_for_timeout(700)
    p.f.evaluate('()=>{Asc.editor.%s}' % code); p.wait_for_timeout(wait)

def seen(p):
    return p.f.evaluate("""()=>{const s=Asc.editor.getJsApi().GetActiveSheet(),o=[];for(let r=1;r<12;r++){const c=s.GetRange('B'+r).GetComment();
      c&&o.push('"'+c.GetText()+'" beside record '+s.GetRange('A'+r).GetValue())}return o.join(',  ')}""")

def saved(p):
    p.close(); version = FILE['version']
    for i in range(120):
        if FILE['version'] != version: break
        time.sleep(1)
    else: return 'not known, it was not saved'
    s = openpyxl.load_workbook(io.BytesIO(FILE['data'])).worksheets[0]
    return ',  '.join('"%s" beside record %s' % (s.cell(r, 2).comment.text.strip(), s.cell(r, 1).value) for r in range(1, 12) if s.cell(r, 2).comment)

threading.Thread(target=ThreadingHTTPServer(('0.0.0.0', 9000), Host).serve_forever, daemon=True).start()
browser = sync_playwright().start().chromium.launch()
for what, cells, code in (('row 3 deleted', 'A3', 'asc_deleteCells(Asc.c_oAscDeleteOptions.DeleteRows)'),   # right-click > Delete > Entire row
                          ('a row put in at 3', 'A3', 'asc_insertCells(Asc.c_oAscInsertOptions.InsertRows)')):   # right-click > Insert > Entire row
    book(); p = visit('A')
    p.f.evaluate("()=>{Asc.editor.getJsApi().GetActiveSheet().GetRange('B8').AddComment('about record 8', 'A')}"); p.wait_for_timeout(2000)
    print('\n' + what); print('  before        ', seen(p))
    do(p, cells, code)
    print('  on the screen ', seen(p)); print('  saved         ', saved(p), flush=True)
browser.close()
