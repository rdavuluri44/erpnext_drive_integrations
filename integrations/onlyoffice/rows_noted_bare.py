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

def line(p, ws):
    server = ws.connect_to_server()
    server.on_message(lambda m: p.late.append((ws, m)) if p.hold and isinstance(m, str) and '"saveChanges"' in m else ws.send(m))

def arrive(p):
    p.hold = False
    for ws, m in p.late: ws.send(m)
    p.late = []; p.wait_for_timeout(6000)

def visit(who):
    p = browser.new_page(viewport={'width': 1500, 'height': 900})
    p.hold, p.late = False, []                            # hold: the other user's changes wait on their way to this one
    p.route_web_socket(re.compile('.*'), lambda ws: line(p, ws))
    p.goto('http://localhost:9000/' + who); p.wait_for_function('window.ready', timeout=90000); p.wait_for_timeout(5000)
    p.f = next(f for f in p.frames if 'spreadsheeteditor' in f.url)
    return p

def js(p, code, *a):
    said = p.f.evaluate(code, *a); p.wait_for_timeout(4000)
    return said

def go(p, cell):
    p.f.fill('#ce-cell-name', cell); p.keyboard.press('Enter'); p.wait_for_timeout(700)

def window(p, heading):                                   # the filter window of a heading
    p.bring_to_front()
    for turn in range(4):
        go(p, heading); p.keyboard.press('Alt+ArrowDown')
        try: p.f.wait_for_selector('.filter-dlg', timeout=8000); break
        except Exception: p.keyboard.press('Escape')      # sometimes it does not open at the first try
    p.wait_for_timeout(1000)

def only(p, heading, word):                               # filter by one word
    window(p, heading); p.f.click('#id-sd-cell-search input'); p.keyboard.type(word, delay=80); p.wait_for_timeout(1500)
    p.f.locator('.filter-dlg .btn.primary').first.click(); p.wait_for_timeout(5000)

def seen(p, last=10):                                     # the rows that are not hidden
    return p.f.evaluate("""(n)=>{const s=Asc.editor.getJsApi().GetActiveSheet(),o=[];for(let r=2;r<=n;r++)if(!s.GetRange("A"+r).GetEntireRow().GetHidden()&&s.GetRange("A"+r).GetValue()!=='')
      o.push(r+": "+["A","B","C"].map(c=>s.GetRange(c+r).GetValue()).join(" "));return o}""", last)


threading.Thread(target=ThreadingHTTPServer(('0.0.0.0', 9000), Host).serve_forever, daemon=True).start()
browser = sync_playwright().start().chromium.launch()

def write(p, cell, word):
    p.bring_to_front(); go(p, cell); p.keyboard.type(word); p.keyboard.press('Enter'); p.wait_for_timeout(4000)

def row(p, word):                                         # the row of column F where this user sees the word
    return p.f.evaluate("""(w)=>{const s=Asc.editor.getJsApi().GetActiveSheet();for(let r=1;r<21;r++)if(s.GetRange('F'+r).GetValue()===w)return r;return null}""", word)

def saved():
    a.close(); b.close(); version = FILE['version']
    for i in range(120):
        if FILE['version'] != version: break
        time.sleep(1)
    else: return 'not known, it was not saved'
    s = openpyxl.load_workbook(io.BytesIO(FILE['data'])).worksheets[0]
    return ' '.join(str(r) for r in range(1, 21) if s.cell(r, 6).value == 'word') or 'none'

ENTIRE = '()=>{Asc.editor.asc_deleteCells(Asc.c_oAscDeleteOptions.DeleteRows)}'                          # right-click > Delete > Entire row
for chosen, typed, late, right in (('A5', 'F9', False, 9), ('A2:A8', 'F10', True, 6)):
    book(); a = visit('A'); b = visit('B')
    only(a, 'C1', 'y')
    a.hold = late
    if late: write(b, typed, 'word')                      # B's word is on its way to A when A deletes
    a.bring_to_front(); go(a, chosen); js(a, ENTIRE)
    if late: arrive(a)
    else: write(b, typed, 'word')
    print(f'\nfilter Town = y; A selects {chosen}, Delete > Entire row; B types in {typed} ' + ('just before that' if late else 'afterwards'))
    print('  the word is in row', row(a, 'word'), 'for A, row', row(b, 'word'), 'for B; the right row is', right)
    print('  in the saved file: row', saved(), flush=True)
browser.close()
