# docker run -d -p 8080:80 --add-host files:host-gateway -e JWT_ENABLED=false -e ALLOW_PRIVATE_IP_ADDRESS=true onlyoffice/documentserver:10.0.0.1
# pip install playwright openpyxl && playwright install chromium
import io, json, re, threading, time, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import openpyxl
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
    out = io.BytesIO(); b.save(out)
    FILE.update(data=out.getvalue(), version=FILE['version'] + 1)

def line(p, ws):                                          # slow: this user's own wish to save takes a while to reach the server
    server = ws.connect_to_server()
    ws.on_message(lambda m: p.late.append((server, m)) if p.slow and isinstance(m, str) and '"isSaveLock"' in m else server.send(m))

def visit(who):
    p = browser.new_page(viewport={'width': 1500, 'height': 900})
    p.slow, p.late = False, []
    p.route_web_socket(re.compile('.*'), lambda ws: line(p, ws))
    p.goto('http://localhost:9000/' + who); p.wait_for_function('window.ready', timeout=90000); p.wait_for_timeout(5000)
    p.f = next(f for f in p.frames if 'spreadsheeteditor' in f.url)
    return p

def do(p, cells, code, wait=5000):
    p.bring_to_front()
    if cells: p.f.fill('#ce-cell-name', cells); p.keyboard.press('Enter'); p.wait_for_timeout(700)
    p.f.evaluate('()=>{Asc.editor.%s}' % code); p.wait_for_timeout(wait)

def put(p, cell, text):
    p.bring_to_front(); p.f.fill('#ce-cell-name', cell); p.keyboard.press('Enter'); p.wait_for_timeout(500)
    p.keyboard.type(text); p.keyboard.press('Enter'); p.wait_for_timeout(500)

def seen(p):
    return p.f.evaluate("""()=>{const s=Asc.editor.getJsApi().GetActiveSheet();return ['D1','D2'].map(c=>s.GetRange(c).GetFormula()+' shows '+s.GetRange(c).GetValue()).join(',  ')}""")

def saved():
    a.close(); b.close(); version = FILE['version']
    for i in range(120):
        if FILE['version'] != version: break
        time.sleep(1)
    else: return 'not known, it was not saved'
    f, v = (openpyxl.load_workbook(io.BytesIO(FILE['data']), data_only=only).worksheets[0] for only in (False, True))
    return ',  '.join('%s shows %s' % (f[c].value, v[c].value) for c in ('D1', 'D2'))

threading.Thread(target=ThreadingHTTPServer(('0.0.0.0', 9000), Host).serve_forever, daemon=True).start()
browser = sync_playwright().start().chromium.launch()
for turn in range(2):
    for held in 'BA':                                     # whose change reaches the server later
        book(); a = visit('A'); b = visit('B'); late = b if held == 'B' else a
        late.slow = True
        put(b, 'D1', '=A8'); put(b, 'D2', '=SUM(A2:A8)')                                                 # B types two formulas
        do(a, 'A4', 'asc_deleteCells(Asc.c_oAscDeleteOptions.DeleteRows)', 6000)                         # A: right-click > Delete > Entire row
        late.slow = False; held_back = len(late.late)
        for server, m in late.late: server.send(m)
        a.wait_for_timeout(8000)
        print("\n%s's change comes later (held back: %d)" % (held, held_back))
        print('  right is  =A7 shows 8,  =SUM(A2:A7) shows 31')
        print('  A sees   ', seen(a)); print('  B sees   ', seen(b)); print('  saved    ', saved(), flush=True)
browser.close()
