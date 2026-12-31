# docker run -d -p 8080:80 --add-host files:host-gateway -e JWT_ENABLED=false -e ALLOW_PRIVATE_IP_ADDRESS=true onlyoffice/documentserver:10.0.0.1
# pip install playwright openpyxl && playwright install chromium
import html, io, json, re, threading, time, urllib.request, zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import openpyxl
from openpyxl.worksheet.datavalidation import DataValidation
from playwright.sync_api import sync_playwright

RUN, FILE = 'k%d-' % time.time(), {'data': b'', 'version': 1}
PAGE = """<body style="margin:0;height:100vh"><div id="e"></div><script src="http://localhost:8080/web-apps/apps/api/documents/api.js"></script><script>
new DocsAPI.DocEditor("e",{documentType:"cell",width:"100%%",height:"100%%",document:{fileType:"xlsx",key:"%s",title:"book.xlsx",url:"http://files:9000/book.xlsx"},
editorConfig:{callbackUrl:"http://files:9000/save",user:{id:"A",name:"A"}},events:{onDocumentReady(){window.ready=1}}})</script>"""

class Host(BaseHTTPRequestHandler):                       # serves the file and the page, takes the saved file
    def log_message(self, *a): pass
    def reply(self, body, kind):
        self.send_response(200); self.send_header('Content-Type', kind); self.send_header('Content-Length', str(len(body)))
        self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        if 'book' in self.path: return self.reply(FILE['data'], 'application/octet-stream')
        self.reply((PAGE % (RUN + str(FILE['version']))).encode(), 'text/html')
    def do_POST(self):
        said = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if said['status'] == 2 and said['key'] == RUN + str(FILE['version']):
            FILE['data'] = urllib.request.urlopen(said['url']).read(); FILE['version'] += 1
        self.reply(b'{"error":0}', 'application/json')

def book():                                               # the colours in C5:C8, a list in F10 that offers them
    b = openpyxl.Workbook(); s = b.active
    for r in range(1, 15): s['A%d' % r] = 'row %d' % r
    for r, colour in zip(range(5, 9), ('red', 'green', 'blue', 'black')): s['C%d' % r] = colour
    s.add_data_validation(DataValidation(type='list', formula1='$C$5:$C$8', sqref='F10'))
    out = io.BytesIO(); b.save(out)
    FILE.update(data=out.getvalue(), version=FILE['version'] + 1)

def visit():
    p = browser.new_page(viewport={'width': 1500, 'height': 900})
    p.goto('http://localhost:9000/A'); p.wait_for_function('window.ready', timeout=90000); p.wait_for_timeout(5000)
    p.f = next(f for f in p.frames if 'spreadsheeteditor' in f.url)
    return p

def do(p, cells, code):
    p.f.fill('#ce-cell-name', cells); p.keyboard.press('Enter'); p.wait_for_timeout(700)
    p.f.evaluate('()=>{Asc.editor.%s}' % code); p.wait_for_timeout(4000)

def offers(p, cell):                                      # the list as it opens under the cell with Alt+Down
    p.f.fill('#ce-cell-name', cell); p.keyboard.press('Enter'); p.wait_for_timeout(700)
    p.f.evaluate("()=>{window.offered=null;Asc.editor.asc_registerCallback('asc_onValidationListMenu',l=>{window.offered=(l||[]).map(x=>x&&x.asc_getText?x.asc_getText():String(x))});Asc.editor.asc_enableKeyEvents(true)}")
    p.keyboard.press('Alt+ArrowDown'); p.wait_for_timeout(1500)
    said = p.f.evaluate('()=>window.offered'); p.keyboard.press('Escape'); p.wait_for_timeout(500)
    return said

def lists_in_file(data):
    """The lists of the first sheet as the file has them: in its own place, or in the part for newer programs, which openpyxl passes over."""
    xml = zipfile.ZipFile(io.BytesIO(data)).read('xl/worksheets/sheet1.xml').decode()
    found = re.findall(r'<(?:x14:)?dataValidation\b.*?</(?:x14:)?dataValidation>', xml, re.S)
    place = lambda x: re.search(r'sqref="([^"]*)"|<xm:sqref>(.*?)</xm:sqref>', x)
    source = lambda x: re.search(r'<(?:x14:)?formula1>(?:<xm:f>)?(.*?)<', x)
    return [((place(x)[1] or place(x)[2]) if place(x) else '?', source(x)[1].lstrip('=') if source(x) else '?') for x in found]

def saved(p):
    p.close(); version = FILE['version']
    for i in range(120):
        if FILE['version'] != version: break
        time.sleep(1)
    else: return 'not known, it was not saved'
    return ' '.join(' '.join(x) for x in lists_in_file(FILE['data'])) or 'no list in the file'

threading.Thread(target=ThreadingHTTPServer(('0.0.0.0', 9000), Host).serve_forever, daemon=True).start()
browser = sync_playwright().start().chromium.launch()
for name, cells, code, right in (('rows 2 and 3 deleted', '2:3', 'asc_deleteCells(Asc.c_oAscDeleteOptions.DeleteRows)', ('F8', '$C$3:$C$6')),
                                 ('column A deleted', 'A:A', 'asc_deleteCells(Asc.c_oAscDeleteOptions.DeleteColumns)', ('E10', '$B$5:$B$8')),
                                 ('for comparison: rows 2 and 3 put in', '2:3', 'asc_insertCells(Asc.c_oAscInsertOptions.InsertRows)', ('F12', '$C$7:$C$10'))):
    book(); p = visit()
    print('\n%s\n  before    ' % name, offers(p, 'F10'))
    p.close(); book(); p = visit()                        # a fresh page: opening the list is a use of it
    do(p, cells, code)
    print('  after     ', offers(p, right[0]), ' right is red, green, blue, black')
    print('  saved     ', saved(p), ' right is', *right, flush=True)

# each cell of the list looks at its own row ($C10), and the row of the first one is deleted
for name, cells, right in (('the first row of the list deleted, source $C10', '10:10', ('F10:F13', '$C10', 'word 11, word 12')),
                           ('rows 9 to 11 deleted, source $C10', '9:11', ('F9:F11', '$C9', 'word 12, word 13'))):
    book()
    b = openpyxl.load_workbook(io.BytesIO(FILE['data'])); s = b.active
    for r in range(8, 16): s['C%d' % r] = 'word %d' % r
    s.data_validations.dataValidation = []
    s.add_data_validation(DataValidation(type='list', formula1='$C10', sqref='F10:F14'))
    out = io.BytesIO(); b.save(out); FILE.update(data=out.getvalue(), version=FILE['version'] + 1)
    p = visit(); do(p, cells, 'asc_deleteCells(Asc.c_oAscDeleteOptions.DeleteRows)')
    first = int(right[0][1:].split(':')[0])
    print('\n%s\n  after     ' % name, [offers(p, 'F%d' % r) for r in (first, first + 1)], ' right is', right[2])
    print('  saved     ', saved(p), ' right is', *right[:2], flush=True)

def clip(p, cell, what):
    p.f.fill('#ce-cell-name', cell); p.keyboard.press('Enter'); p.wait_for_timeout(700)
    p.f.evaluate("""what=>{Asc.editor.asc_enableKeyEvents(true);if(what!=='paste')window.held=new DataTransfer();
        document.dispatchEvent(new ClipboardEvent(what,{clipboardData:window.held,bubbles:true,cancelable:true}))}""", what)
    p.wait_for_timeout(2500)

# what a condition or a source says after its cells are deleted or cut, read from the saved file
ROWS = 'asc_deleteCells(Asc.c_oAscDeleteOptions.DeleteRows)'
CASES = (                                                 # where, text, (sheet, cells deleted or cut, put in at), right
    ('F10:F14', 'F10<$A$5', (0, '5:5', None), 'F9:F13 F9<#REF!'),
    ('F10:F14', 'COUNTIF($C$5:$C$8,F10)>0', (0, '5:8', None), 'F6:F10 COUNTIF(#REF!,F6)>0'),
    ('F10:F14', 'C$5', (0, '5:5', None), 'F9:F13 #REF!'),
    ('C10:C14', 'C10>C9', (0, '9:9', None), 'C9:C13 C9>C8'),
    ('F10:F14', '$C3', (0, '3:3', None), 'F9:F13 $C2'),
    ('F10:F14', 'F10<$A$5', (0, 'A5', 'B5'), 'F10:F14 F10<$B$5'),
    ('F10:F14', 'COUNTIF($H$1:$H$9,F10)>0', (0, 'H1:H9', 'J1'), 'F10:F14 COUNTIF($J$1:$J$9,F10)>0'),
    ('F10:F14', '$C10', (0, 'C10:C11', 'H10'), 'F10:F14 $C10'),
    ('F10:F14', '$C10', (0, 'C10:C12', 'H10'), 'F10:F14 $H10 (most of the cells) or $C10'),
    ('F10:F14', '$C10', (0, 'C10:C14', 'H10'), 'F10:F14 $H10'),
    ('F10:F14', '$C10', (0, 'F10:F11', 'K1'), 'F12:F14 K1:K2 $C1 (most of the cells), or two lists'),
) + tuple(x for name in ('Q1', 'Jan26', 'FY26') for x in (
    ('F10:F14', "'%s'!$C$5:$C$8" % name, (name, '5:8', None), 'F10:F14 #REF!'),
    ('F10:F14', "'%s'!$C$5:$C$8" % name, (name, 'C5:C8', 'H5'), "F10:F14 '%s'!$H$5:$H$8" % name)))
print('\nwhat the text says afterwards', flush=True)
for where, text, (sheet, cells, to), right in CASES:
    try:
        b = openpyxl.Workbook(); s = b.active
        for r in range(1, 20):
            for c in 'ACH': s['%s%d' % (c, r)] = r
        if sheet:
            other = b.create_sheet(sheet)
            for r in range(1, 20): other['C%d' % r] = 'word %d' % r
        s.add_data_validation(DataValidation(type='custom' if '<' in text or '>' in text else 'list', formula1=text, sqref=where))
        out = io.BytesIO(); b.save(out); FILE.update(data=out.getvalue(), version=FILE['version'] + 1)
        p = visit()
        if sheet: p.f.evaluate('()=>{Asc.editor.asc_showWorksheet(1)}'); p.wait_for_timeout(1500)
        if to: clip(p, cells, 'cut'); clip(p, to, 'paste')
        else: do(p, cells, ROWS)
        said = html.unescape(saved(p))
    except Exception as e: said = 'not known: ' + str(e)[:120]
    what = ('%s!' % sheet if sheet else '') + cells + (' cut to ' + to if to else ' deleted')
    print('  %-10s %-28s %-24s -> %-44s right is %s' % (where, text, what, said, right), flush=True)

# a formula with one fixed row is copied upwards, past its fixed row
print('\ncopied from E10 to E6, four rows up')
for text, right in (('=SUM(A$5:A7)', '=SUM(A3:A$5)'), ('=SUM(A5:A$7)', '=SUM(A1:A$7)'), ('=SUM(A5:A7)', '=SUM(A1:A3)')):
    b = openpyxl.Workbook(); s = b.active
    for r in range(1, 15): s['A%d' % r] = 10 ** (r % 5) + r
    s['E10'] = text
    out = io.BytesIO(); b.save(out); FILE.update(data=out.getvalue(), version=FILE['version'] + 1)
    p = visit(); clip(p, 'E10', 'copy'); clip(p, 'E6', 'paste')
    f = p.f.evaluate("()=>Asc.editor.getJsApi().GetActiveSheet().GetRange('E6').GetFormula()")
    clip(p, 'E6', 'copy'); clip(p, 'E10', 'paste')         # and back again: it must be the first one
    again = p.f.evaluate("()=>Asc.editor.getJsApi().GetActiveSheet().GetRange('E10').GetFormula()")
    print('  %-14s -> %-16s right is %-14s copied back: %s' % (text, f, right, again), flush=True); p.close()
browser.close()
