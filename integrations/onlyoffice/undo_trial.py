#!/usr/bin/env python3
"""Undo with two people in one made-up workbook, in the real editor (P61). GitHub runs it; nothing of ours is reached.

    undo_trial.py cases                 the six cases of ONLYOFFICE/DocumentServer#4044 and two sort cases, one and two people
    undo_trial.py tables                rows of a table under a filter, sorting, formulas; what the server saves; 5,000 rows
    undo_trial.py attached              a merged area, a link and a coloured rule keep to their cells
    undo_trial.py more                  the notice of a refused undo; redo; point 7 of #4044; one person still has the script as published
    undo_trial.py notes                 comments; what a colleague puts into new rows, columns and cells: they are not taken out any more
    undo_trial.py rule                  do the formulas of coloured rules go along when cells move: in the panel, in the saved file, in the file opened again
    undo_trial.py onto                  cells cut onto cells that have a coloured rule, on the same sheet and from the other one
    undo_trial.py sign                  a copied formula whose end without $ passes the one with $
    undo_trial.py otherstyle            rows deleted, and brought back, while the page shows R1C1
    undo_trial.py typed                 a coloured rule and a list that name a table, typed in the editor: does the workbook still open in Excel
    undo_trial.py rulespeed             1,000 coloured rules: how long a row put in, and 2,499 blocks of rows deleted, take. It tells, and is read by a person
    undo_trial.py speed                 2,499 blocks of rows, of the table and of the sheet, deleted in one step and taken back: how long A, B and the save are at it
    undo_trial.py open                  does a page always get ready: opened many times, with the service worker, without it, and blocked by the browser
    undo_trial.py random SEED MINUTES   mixes of both people's steps and undos, compared with what the sheet should be

What the sheet should be: every cell has an identity that travels with it. The steps are kept as "what was done to which
identities"; after an undo they are played again without the undone step. If a later step cannot be played without it, the
only right answer is that nothing changes. An undo may always change nothing: that is counted as refused, by kind of step.
"""
import base64
import binascii
import collections
import html
import io
import itertools
import json
import os
import random
import re
import struct
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import openpyxl
from filter_trial import look_at, refused_so_far
from openpyxl.comments import Comment
from openpyxl.formatting.rule import CellIsRule, ColorScaleRule, DataBarRule, FormulaRule, IconSetRule
from openpyxl.styles import PatternFill
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.hyperlink import Hyperlink
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.table import Table
from playwright.sync_api import TimeoutError, sync_playwright

RUN, FILE = 'u%d-' % time.time(), {'data': b'', 'version': 0}
ROWS, COLS, SHEETS = 45, 8, ('Sheet1', 'Sheet2')
OLD = os.environ.get('PUBLISHED_SCRIPT', '')
PAGE = """<body style="margin:0;height:100vh"><div id="e"></div><script src="http://localhost:8080/web-apps/apps/api/documents/api.js"></script><script>
new DocsAPI.DocEditor("e",{documentType:"cell",width:"100%%",height:"100%%",document:{fileType:"xlsx",key:"%s",title:"book.xlsx",url:"http://files:9000/book.xlsx"},
editorConfig:{callbackUrl:"http://files:9000/save",user:{id:"%s",name:"%s"}},events:{onDocumentReady(){window.ready=1}}})</script>"""


def picture():
    """A red square, 40 by 40."""
    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', binascii.crc32(kind + data))
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 40, 40, 8, 2, 0, 0, 0)) + chunk(
        b'IDAT', zlib.compress((b'\0' + b'\xff\0\0' * 40) * 40)) + chunk(b'IEND', b'')


class Host(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, body, kind):
        self.send_response(200)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if 'book' in self.path:
            return self.reply(FILE['data'], 'application/octet-stream')
        if 'square' in self.path:
            return self.reply(picture(), 'image/png')
        self.reply((PAGE % (RUN + str(FILE['version']), self.path[-1], self.path[-1])).encode(), 'text/html')

    def do_POST(self):
        said = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if said['status'] == 2 and said['key'] == RUN + str(FILE['version']):
            FILE['saved'] = urllib.request.urlopen(said['url']).read()
            look_at(FILE['saved'])
        if said['status'] == 4 and said['key'] == RUN + str(FILE['version']):      # closed, and nothing has changed
            FILE['saved'] = FILE['data']
        self.reply(b'{"error":0}', 'application/json')


def name(r, c):
    return '%s%d' % (chr(65 + c), r + 1)


def book(kind='address', table=False, rules=False):
    """address: every cell holds its own address, as in #4044; words: the same as sortable words; small: five rows to sort; towns: a table with
    records 1 to 8 (or 5,000), so that the filter "y" shows 1, 3, 5, 7, and two sums beside it."""
    b = openpyxl.Workbook()
    b.active.title = SHEETS[0]
    b.create_sheet(SHEETS[1])
    if kind == 'small':
        for r in (['No', 'Name', 'Town'], [3, 'cherry', 'x'], [1, 'apple', 'y'], [4, 'date', 'x'], [2, 'banana', 'y']):
            b.active.append(r)
        if table:
            b.active.add_table(Table(displayName='Data', ref='A1:C5'))
    elif kind == 'blocks':                                 # a table with nothing beside it
        b.active.append(['No', 'Name', 'Town'])
        for n in range(1, 5001):
            b.active.append([n, 'name%d' % n, 'xy'[n % 2]])
        b.active.add_table(Table(displayName='Data', ref='A1:C5001'))
        if rules:                                          # 990 look at their own record, 10 go along the whole table
            fill = PatternFill(bgColor='99CCFF', fill_type='solid')
            for n in range(990):
                b.active.conditional_formatting.add('B%d' % (n * 5 + 2), FormulaRule(formula=['$A$%d>%d' % (n * 5 + 2, n) if n % 2 else '$A%d>%d' % (n * 5 + 2, n)], fill=fill))
            for n in range(10):
                b.active.conditional_formatting.add('C2:C5001', FormulaRule(formula=['$A2=$A3+%d' % n], fill=fill))
    elif kind == 'towns' or kind.startswith('large'):      # large 200 2: 200 records, every second one is a y
        rows, every = 8 if kind == 'towns' else 5000, 2
        if ' ' in kind:
            rows, every = map(int, kind.split()[1:])
        b.active.append(['No', 'Name', 'Town'])
        for n in range(1, rows + 1):
            b.active.append([n, 'name%d' % n, 'xy'[n % every == 1]])
        b.active.add_table(Table(displayName='Data', ref='A1:C%d' % (rows + 1)))
        b.active['H1'], b.active['H2'] = '=SUM(A2:A%d)' % (rows + 1), '=A4*100'
        b.defined_names['Fifth'] = DefinedName('Fifth', attr_text="'%s'!$A$5" % SHEETS[0])
        b.active['H3'] = '=Fifth*10'
        for r in range(2, rows + 2):
            b.active['G%d' % r] = '=A%d*2' % (r + 1)        # each points to the next record
    else:
        for s in b:
            for r in range(28):
                s.append(['%s%02d' % (chr(97 + c), r + 1) if kind == 'words' else name(r, c) for c in range(6)])
        if kind == 'rule':                                 # F20 is red while C5 says "go"; the list of F21 is C5
            b.active['C5'] = 'go'
            b.active.conditional_formatting.add('F20', FormulaRule(formula=['$C$5="go"'], fill=PatternFill(bgColor='FF0000', fill_type='solid')))
            b.active.add_data_validation(DataValidation(type='list', formula1='$C$5', sqref='F21'))
        if kind == 'rules':                                # one of every kind that holds a formula, see RULES
            a, blue = b.active, PatternFill(bgColor='99CCFF', fill_type='solid')
            a['C5'] = 'go'
            b.defined_names['Limit'] = DefinedName('Limit', attr_text='Sheet1!$C$5')
            for where, rule in (('F20', FormulaRule(formula=['$C$5="go"'], fill=blue)), ('E20', CellIsRule(operator='between', formula=['$C$5', '$C$6'], fill=blue)),
                                ('D20:D22', ColorScaleRule(start_type='formula', start_value='$C$7', start_color='FF99CC', end_type='max', end_color='99CCFF')),
                                ('D23:D24', DataBarRule(start_type='formula', start_value='$C$8', end_type='max', color='99CCFF')),
                                ('D25:D26', IconSetRule('3Arrows', 'formula', ['0', '$C$9', '$C$10'])), ('F24', FormulaRule(formula=['$C$11="x"'])),       # no colour: never evaluated
                                ('F25', FormulaRule(formula=['SUM($C$5:$C$8)>0'], fill=blue)), ('F26', FormulaRule(formula=['Limit="go"'], fill=blue)),
                                ('B15:B18', FormulaRule(formula=['$C15="go"'], fill=blue)), ('F12', FormulaRule(formula=['$C$13="go"'], fill=blue))):
                a.conditional_formatting.add(where, rule)
            a.add_data_validation(DataValidation(type='list', formula1='$C$5', sqref='F21'))
            b.worksheets[1].conditional_formatting.add('B20', FormulaRule(formula=['Sheet1!$C$12="go"'], fill=blue))
            if table:
                for r, n in ((30, 'No'), (31, 1), (32, 2)):
                    a['H%d' % r] = n
                a.add_table(Table(displayName='Data', ref='H30:H32'))
                b.defined_names['Numbers'] = DefinedName('Numbers', attr_text='Data[No]')        # a rule or a list that names the table itself: Excel refuses the workbook
                a.conditional_formatting.add('F27', FormulaRule(formula=['SUM(Numbers)>1'], fill=blue))
        if kind.startswith('one '):                        # one rule: 'one A2:A100 | A2=A3'
            where, formula, *hidden = kind[4:].split(' | ')
            if hidden:                                     # a filter hides this row: 'one A10:A20 | B1>5 | 13'
                b.active.auto_filter.ref = 'D9:D20'
                b.active.auto_filter.add_filter_column(0, ['D%d' % r for r in range(10, 21) if r != int(hidden[0])])
                b.active.row_dimensions[int(hidden[0])].hidden = True
            b.active.conditional_formatting.add(where, FormulaRule(formula=[formula], fill=PatternFill(bgColor='99CCFF', fill_type='solid')))
        if kind.startswith('onto '):                       # a rule on Sheet1, and one more: 'onto 1 B2:C3', on Sheet2
            sheet, where = kind.split()[1:]
            for s, place, formula in ((0, ONTO, 'LEN($A19)>1'), (int(sheet), where, 'LEN($A2)>0')):
                if place != '-':
                    b.worksheets[s].conditional_formatting.add(place, FormulaRule(formula=[formula], fill=PatternFill(bgColor='99CCFF', fill_type='solid')))
        if kind == 'attached':
            b.active.merge_cells('B20:C21')
            b.active['D22'].hyperlink = Hyperlink(ref='D22', location='Sheet2!A1')
            b.active.conditional_formatting.add('E20:F22', CellIsRule(operator='notEqual', formula=['0'], fill=PatternFill(bgColor='FFFF00', fill_type='solid')))
    out = io.BytesIO()
    b.save(out)
    FILE.update(data=out.getvalue(), version=FILE['version'] + 1, saved=None)


READ = """([rows,cols])=>{const a=Asc.editor.getJsApi(),out=[];for(const s of a.GetSheets()){const g=[];for(let r=0;r<rows;r++){const l=[];
for(let c=0;c<cols;c++)l.push(String(s.GetRange(String.fromCharCode(65+c)+(r+1)).GetValue()));g.push(l)}out.push(g)}return out}"""


class Stopped(Exception):
    """A page that never got ready. Nothing was tried with it, so it says nothing about the editor: neither right nor wrong."""


SOMEONE, PLAIN = "Can't undo this. Someone changed it since.", "Can't undo this."


class Person:
    def __init__(self, who, old=None, worker='as it is', patience=120):
        """`old`: a folder with the script as it is published; this person gets that one instead of the server's."""
        self.who, self.errors, self.sent, self.served = who, [], [], []
        more = {'service_workers': 'block'} if worker == 'blocked' else {}
        self.p = browser.new_context(viewport={'width': 1500, 'height': 1400}, permissions=['clipboard-read', 'clipboard-write'], **more).new_page()
        self.console, self.open = [], {}
        self.p.on('console', lambda m: self.console.append('%s %s' % (m.type, m.text[:160])))
        self.p.on('request', lambda q: self.open.update({q: time.time()}))
        for done in ('requestfinished', 'requestfailed'):
            self.p.on(done, lambda q: self.open.pop(q, None))
        if old or worker == 'none':                        # its cache would answer in place of `published`
            self.p.add_init_script('delete Navigator.prototype.serviceWorker')
        if old:
            def published(route):
                file = re.search(r'sdk-all(-min)?\.js', route.request.url).group()
                self.served.append(file)
                route.fulfill(path=os.path.join(old, file), content_type='text/javascript')
            self.p.route(re.compile(r'/sdkjs/cell/sdk-all(-min)?\.js'), published)
        self.p.add_init_script('Object.defineProperty(navigator,"clipboard",{get:()=>undefined})')   # so the editor uses the events, see clip
        self.p.on('pageerror', lambda e: self.errors.append(str(e)[:200]))
        self.said = []                                                       # what the editor notes when it refuses an undo
        self.p.on('websocket', lambda s: s.on('framesent', self.note))
        self.p.goto('http://localhost:9000/' + who)
        try:
            self.p.wait_for_function('window.ready', timeout=patience * 1000)
        except TimeoutError as e:
            self.report(patience)
            self.close()
            raise Stopped('the page of %s did not get ready' % who) from e
        self.f = next(f for f in self.p.frames if 'spreadsheeteditor' in f.url)
        self.p.wait_for_timeout(4000)
        # every text that comes up beside the active cell, once for each time it comes up
        self.js("""()=>{window.told=[];let last=null;Asc.editor.asc_registerCallback('asc_onInputMessage',(t,m)=>{if(m&&m!==last)window.told.push(m);last=m||null})}""")

    def report(self, waited):
        """What there is to see of a page that did not get ready."""
        said = ['frames ' + ' '.join(re.sub(r'[?#].*', '', f.url)[-70:] for f in self.p.frames), 'page errors %s' % self.errors[:5], 'console %s' % self.console[-8:],
                'requests without an answer %s' % [(re.sub(r'\?.*', '', q.url)[-80:], q.resource_type, round(time.time() - t)) for q, t in list(self.open.items())[:12]]]
        for f in self.p.frames[1:]:
            try:
                said.append('it shows %r; %s' % (' / '.join(f.locator('body').inner_text(timeout=3000).split())[:300], f.evaluate("""()=>({state:document.readyState,
                    scripts:[...document.scripts].map(x=>x.src.split('?')[0].slice(-40)).filter(Boolean).slice(-4),loader:[...document.querySelectorAll('.asc-loadmask-title,.loadmask')].map(x=>x.innerText).join(' '),
                    api:!!(window.Asc&&Asc.editor),worker:!!(navigator.serviceWorker&&navigator.serviceWorker.controller),slow:performance.getEntriesByType('resource').length})""")))
            except Exception as e:
                said.append('no answer from the frame: ' + str(e)[:120])
        log = subprocess.run(['docker', 'exec', 'editor', 'tail', '-n', '12', '/var/log/onlyoffice/documentserver/docservice/out.log'], capture_output=True, text=True, errors='replace').stdout
        load = open('/proc/loadavg').read().split()[0], re.search(r'MemAvailable: *(\d+)', open('/proc/meminfo').read()).group(1)
        print('NOT READY after %d seconds: %s %s, load %s, free memory %s kB\n      %s\n      server:\n      %s' % (
            waited, RUN + str(FILE['version']), self.who, *load, '\n      '.join(said), '\n      '.join(x[:260] for x in log.splitlines())), flush=True)

    def told(self):
        return self.js('()=>window.told.splice(0)')

    def tip(self):
        """The notice as it stands on the screen, or nothing."""
        return [t for t in self.f.locator('.tooltip:visible').all_inner_texts() if 'undo' in t.lower()]

    def focus(self):
        return self.js("()=>{const e=document.activeElement;return document.hasFocus()+' '+e.tagName+' '+e.id}")

    def note(self, data):
        if isinstance(data, str) and 'saveChanges' in data:
            self.sent += [base64.b64decode(x + '=' * (-len(x) % 4)) for x in re.findall(r'\d+;([A-Za-z0-9+/]{8,}=*)', data)]
        if isinstance(data, str) and 'undoOwnStep' in data:
            self.said.append(data[data.index('undoOwnStep') + 12:].split('"')[0].strip('\\')[:90])

    def close(self):
        self.p.context.close()

    def js(self, code, *a):
        return self.f.evaluate(code, *a)

    def read(self):
        return self.js(READ, [ROWS, COLS])

    def go(self, where, sheet=0):
        if self.js('()=>Asc.editor.asc_getActiveWorksheetIndex()') != sheet:
            self.js('(i)=>{Asc.editor.asc_showWorksheet(i)}', sheet)
            self.p.wait_for_timeout(300)
        self.f.fill('#ce-cell-name', where)
        self.p.keyboard.press('Enter')
        self.p.wait_for_timeout(120)

    def type(self, where, text, sheet=0):
        self.go(where, sheet)
        self.p.keyboard.type(text)
        self.p.keyboard.press('Enter')

    def call(self, where, code, sheet=0):
        self.go(where, sheet)
        self.js('()=>{Asc.editor.%s}' % code)

    def clip(self, where, what, sheet=0):
        """cut, copy or paste: the event that the browser sends for the keys, with a clipboard of our own (a browser without a screen has none).
        Without `where`: what is chosen, such as drawings."""
        if where:
            self.go(where, sheet)
        self.js("""(what)=>{Asc.editor.asc_enableKeyEvents(true);if(what!=='paste')window.held=new DataTransfer();
            document.dispatchEvent(new ClipboardEvent(what,{clipboardData:window.held,bubbles:true,cancelable:true}))}""", what)
        self.p.wait_for_timeout(700)
        self.agree()

    def agree(self):
        """The editor asks before it writes over cells that hold something."""
        button = self.f.locator('.asc-window.alert button.primary')
        if button.count() and button.first.is_visible():
            button.first.click()
            self.p.wait_for_timeout(300)

    def drag(self, where, to, sheet=0, copy=True):
        """The selection pulled by its upper border to another place: moved, or with Ctrl copied."""
        spot = '()=>{const c=Asc.editor.asc_getActiveCellCoord();return [c.asc_getX(),c.asc_getY(),c.asc_getWidth(),c.asc_getHeight()]}'
        self.go(to, sheet)
        end = self.js(spot)
        self.go(where, sheet)
        start = self.js(spot)
        box = self.f.locator('#editor_sdk').bounding_box()

        def at(c):
            return box['x'] + c[0] + c[2] / 3, box['y'] + c[1]
        self.p.mouse.move(*at(start))
        self.p.wait_for_timeout(200)
        if copy:
            self.p.keyboard.down('Control')
        self.p.mouse.down()
        self.p.mouse.move(at(end)[0], at(end)[1] + 4, steps=8)
        self.p.mouse.move(at(end)[0], at(end)[1] + 9, steps=3)
        self.p.wait_for_timeout(200)
        self.p.mouse.up()
        if copy:
            self.p.keyboard.up('Control')
        self.p.wait_for_timeout(400)
        self.agree()

    def undo(self):
        self.js('()=>{Asc.editor.asc_Undo()}')

    def only(self, heading, word):
        """The filter window of a heading: one word."""
        self.p.bring_to_front()
        for turn in range(4):
            self.go(heading)
            self.p.keyboard.press('Alt+ArrowDown')
            try:
                self.f.wait_for_selector('.filter-dlg', timeout=8000)
                break
            except Exception:                             # sometimes it does not open at the first try
                self.p.keyboard.press('Escape')
        self.p.wait_for_timeout(1000)
        self.f.click('#id-sd-cell-search input')
        self.p.keyboard.type(word, delay=80)
        self.p.wait_for_timeout(1500)
        self.f.locator('.filter-dlg .btn.primary').first.click()
        self.p.wait_for_timeout(4000)

    def attached(self):
        """Where the merged area, the link and the rule are for this person."""
        found = {'merged': [], 'link': []}
        for r in range(17, 25):
            for what, where, code in (('merged', 'B%d', 'asc_getMerge()'), ('link', 'D%d', 'asc_getHyperlink()')):
                self.go(where % r)
                if self.js('()=>!!Asc.editor.asc_getCellInfo().%s' % code):
                    found[what].append(where % r)
        found['rule'] = self.js("""()=>Asc.editor.asc_getCF(Asc.c_oAscSelectionForCFType.worksheet,Asc.editor.asc_getActiveWorksheetIndex())[0].map(r=>String(r.asc_getLocation()[1]))""")
        return found

    def comment(self, where, text, sheet=0):
        self.go(where, sheet)
        self.js("""(text)=>{const c=new Asc.asc_CCommentData();c.asc_putText(text);c.asc_putUserName('someone');
            c.asc_putDocumentFlag(false);Asc.editor.asc_addComment(c)}""", text)

    def answer(self, where, text):
        """As the panel does it: the comment is given again, with one answer more."""
        self.js("""([where,text])=>{const id=Asc.editor.getJsApi().GetActiveSheet().GetRange(where).GetComment().GetId(),o=Asc.editor.asc_findComment(id),
            n=new Asc.asc_CCommentData(),a=new Asc.asc_CCommentData();n.asc_putText(o.asc_getText());n.asc_putUserId(o.asc_getUserId());
            n.asc_putUserName(o.asc_getUserName());n.asc_putTime(o.asc_getTime());n.asc_putDocumentFlag(false);n.asc_putSolved(o.asc_getSolved());
            for(let i=0;i<o.asc_getRepliesCount();i++)n.asc_addReply(o.asc_getReply(i));a.asc_putText(text);n.asc_addReply(a);
            Asc.editor.asc_changeComment(id,n)}""", [where, text])

    def notes(self):
        """The comments on the sheet that shows: the cell, the text and how many answers."""
        return self.js("""([rows,cols])=>{const s=Asc.editor.getJsApi().GetActiveSheet(),o=[];for(let r=1;r<=rows;r++)for(let c=0;c<cols;c++){
            const w=String.fromCharCode(65+c)+r,n=s.GetRange(w).GetComment();if(n)o.push(w+' '+n.GetText()+' '+n.GetRepliesCount())}return o}""", [ROWS, COLS])

    def link(self, where):
        """A link on a cell, and no text with it."""
        self.go(where)
        self.js("""()=>{const h=new Asc.asc_CHyperlink();h.asc_setHyperlinkUrl('http://example.org/');h.asc_setText(null);Asc.editor.asc_insertHyperlink(h)}""")

    def has(self, where):
        """Is there a link on the cell, its colour, and the pictures of the sheet."""
        self.go(where)
        return self.js("""()=>{const i=Asc.editor.asc_getCellInfo(),f=i.asc_getXfs().asc_getFillColor();return [!!i.asc_getHyperlink(),f?[f.asc_getR(),f.asc_getG(),f.asc_getB()].join():'',
            Asc.editor.getJsApi().GetActiveSheet().GetAllDrawings().length]}""")

    def formula(self, where, sheet=0):
        return self.js('([w,s])=>Asc.editor.getJsApi().GetSheets()[s].GetRange(w).GetFormula()', [where, sheet])

    def named(self):
        """The names of the workbook and where they point to."""
        return self.js("()=>Asc.editor.asc_getDefinedNames(Asc.c_oAscGetDefinedNamesList.WorksheetWorkbook).map(n=>n.asc_getName()+' '+n.asc_getRef())")

    def filtered(self, heading):
        """Is a filter in force there, and the records that show."""
        self.go(heading)
        return 'in force %s: %s.' % (self.js('()=>{const i=Asc.editor.asc_getCellInfo().asc_getAutoFilterInfo();return !!i&&i.asc_getIsApplyAutoFilter()}'), self.seen())

    def validation(self, where):
        self.go(where)
        return self.js("()=>{const v=Asc.editor.asc_getDataValidationProps(),f=v&&v.asc_getFormula1&&v.asc_getFormula1();return f?String(f.asc_getValue()):''}")

    def rules(self):
        """The formula of each coloured rule on the sheet."""
        return self.js("()=>(Asc.editor.asc_getCF(Asc.c_oAscSelectionForCFType.worksheet)[0]||[]).map(r=>String(r.asc_getValue1()))")

    def table(self):
        """Which of the cells A8 to A11 belong to a table."""
        found = []
        for r in range(8, 12):
            self.go('A%d' % r)
            found.append(self.js('()=>!!Asc.editor.asc_getCellInfo().asc_getFormatTableInfo()'))
        return found

    def seen(self):
        """The records in the rows that show."""
        return self.js("""()=>{const s=Asc.editor.getJsApi().GetActiveSheet(),o=[];for(let r=2;r<10;r++)
          if(!s.GetRange("A"+r).GetEntireRow().GetHidden())o.push(String(s.GetRange("A"+r).GetValue()||'-'));return o.join(' ')}""")


INSERT = {'insrow': 'InsertRows', 'inscol': 'InsertColumns', 'down': 'InsertCellsAndShiftDown', 'right': 'InsertCellsAndShiftRight'}
DELETE = {'delrow': 'DeleteRows', 'delcol': 'DeleteColumns', 'up': 'DeleteCellsAndShiftTop', 'left': 'DeleteCellsAndShiftLeft'}
SORT = 'asc_sortColFilter(Asc.c_oAscSortOptions.Ascending,"")'


def insert(kind):
    return 'asc_insertCells(Asc.c_oAscInsertOptions.%s)' % INSERT[kind]


def delete(kind):
    return 'asc_deleteCells(Asc.c_oAscDeleteOptions.%s)' % DELETE[kind]


# ---- the cases ----------------------------------------------------------------------------------------------------------

def cell(grid, where):
    return grid[int(where[1:]) - 1][ord(where[0]) - 65]


UNKNOWN = []                                               # what a page that did not open has left untried


def page(who, old=''):
    """`old`: who has the script as it is published. ONLYOFFICE's own page does not always start (part `open`), so each page is tried three
    times. A page that needed it is told in the log; one that never starts is an answer that is not known."""
    for left in (2, 1, 0):
        try:
            return Person(who, OLD if who in old else None)
        except Stopped as e:
            print('      the page of %s did not start, %d more tries: %s' % (who, left, e), flush=True)
            if not left:
                raise


def cases(part):
    bad = []

    def case(title, people, steps, right, saved=False, old='', **kind):
        asked = title                                     # the name in the closing line stays the same, whatever is found
        book(**kind)
        a = b = None
        try:
            a = page('A', old)
            b = page('B', old) if people == 2 else None
        except Stopped as e:
            a and a.close()
            UNKNOWN.append('%s, %d in the file' % (asked, people))
            print('NOT KNOWN %s, %d in the file: %s' % (title, people, e), flush=True)
            return

        def wait(ms=5000):
            a.p.wait_for_timeout(ms)
        try:
            start = a.read()
            said = steps(a, b, wait)
            wait()
            end = a.read()
            same = b is None or b.read() == end
            changed = ['%s!%s %r -> %r' % (SHEETS[s], name(r, c), start[s][r][c], end[s][r][c]) for s in range(2) for r in range(ROWS) for c in range(COLS)
                       if start[s][r][c] != end[s][r][c]]
            good = right(start, end, said) and same and not a.errors
            if saved and good:
                a.close()
                b and b.close()
                for _ in range(90):
                    if FILE['saved']:
                        break
                    time.sleep(1)
                kept = openpyxl.load_workbook(io.BytesIO(FILE['saved']), data_only=True).worksheets[0]
                own = openpyxl.load_workbook(io.BytesIO(FILE['saved'])).worksheets[0]
                closed = FILE['saved'] == FILE['data']                      # our own file: its formulas have no results in it
                differs = [name(r, c) for r in range(ROWS) for c in range(COLS) if ('' if kept.cell(r + 1, c + 1).value is None else str(kept.cell(r + 1, c + 1).value)) != end[0][r][c]
                           and not str(own.cell(r + 1, c + 1).value).startswith('=' if closed else '\0')]
                size = [t.ref for t in own.tables.values()]
                if differs or size != [saved]:
                    good, title = False, title + ': the server saved something else at %s, the table is %s' % (differs[:5], size)
            if not good:
                bad.append('%s, %d in the file' % (asked, people))
            if isinstance(said, dict) and said.get('before') != said.get('after'):
                print('      the rows that show: before %s, after the undo %s' % (said['before'], said['after']), flush=True)
            print('%-5s %s, %d in the file\n      differs from the start: %s%s%s' % (
                'ok' if good else 'WRONG', title, people, '; '.join(changed[:9]) or 'nothing', '' if same else ' | THE TWO SEE DIFFERENT CELLS',
                (' | errors %s' % a.errors[:2] if a.errors else '') + (' | the editor noted %s' % a.said if a.said else '')), flush=True)
        except Stopped as e:
            UNKNOWN.append('%s, %d in the file' % (asked, people))
            print('NOT KNOWN %s, %d in the file: %s' % (title, people, e), flush=True)
        except Exception as e:
            bad.append('%s, %d in the file' % (asked, people))
            print('WRONG %s, %d in the file\n      %s' % (title, people, json.dumps({'the trial broke': ('%s: %s' % (type(e).__name__, e))[:900], 'saved': repr((FILE['saved'] or b'')[:80])})), flush=True)
        if not FILE['saved']:
            a.close()
            if b:
                b.close()

    def rows17(a, b, wait):
        a.clip('17:18', 'cut')
        a.clip('A29', 'paste')
        wait()
        moved = a.read()
        if cell(moved[0], 'A29') != 'A17' or cell(moved[0], 'A17'):
            raise RuntimeError('the rows were not moved')
        a.call('17:18', delete('delrow'))
        wait()
        a.undo()
        wait()
        a.undo()

    def other_sheet(a, b, wait):
        a.type('B20', 'NEW')
        wait()
        b.call('5:5', insert('insrow'), 1)
        wait()
        a.undo()

    def removed_row(a, b, wait):
        a.type('B12', 'NEW')
        wait()
        b.call('10:13', delete('delrow'))
        wait()
        middle = a.read()
        a.undo()
        return middle

    def sorted_cells(a, b, wait):
        for i, w in enumerate('bca'):
            a.type('A1%d' % (i + 1), w)
            wait(3000)
        a.call('A11:D13', SORT)
        wait()
        middle = a.read()
        a.undo()
        return middle

    def copied(typing):
        def steps(a, b, wait):
            a.drag('A10:D10', 'A30')
            wait()
            if cell(a.read()[0], 'B30') != 'B10':
                raise RuntimeError('the copy was not made: %r' % a.read()[0][28:32])
            if typing:
                b.type('B30', 'FROM B')
                wait()
            a.undo()
        return steps

    def stale(a, b, wait):
        a.call('10:11', delete('delrow'))
        wait(9000)
        a.undo()
        wait(9000)
        a.type('A20', 'NEW')
        wait(9000)
        late = Person('B')
        late.type('B12', 'by B')
        wait()
        could = []
        for _ in range(3):
            could.append(a.js('()=>Asc.editor.asc_getCanUndo()'))
            a.undo()
            wait()
            could.append(cell(a.read()[0], 'A20'))
        print('      something to undo before each press, and A20 after it:', could, flush=True)
        a.type('C25', 'typed')
        wait()
        seen = late.read()
        late.close()
        return seen

    def small_sort(table):
        def steps(a, b, wait):
            if table:
                a.go('B1')
                a.p.keyboard.press('Alt+ArrowDown')
                a.f.wait_for_selector('.filter-dlg')
                wait(1000)
                a.f.locator('.filter-dlg').get_by_text('Sort lowest to highest').first.click()
            else:
                a.call('A2:C5', SORT)
            wait()
            middle = a.read()
            a.undo()
            return middle
        return steps

    def same(s, e, m):
        return s == e

    def records(grid):
        return ' '.join(r[0] or '-' for r in grid[0][1:10]).rstrip(' -')

    def in_table(first, second=None, view=True):
        """One does something in the table and takes it back; between the two the other may do something too."""
        def steps(a, b, wait):
            if view:
                for _ in range(2):
                    a.js('()=>{Asc.editor.asc_addNamedSheetView(null,true)}')
                    wait(1500)
                a.js('()=>{Asc.editor.asc_setActiveNamedSheetView("View1")}')
                a.only('C1', 'y')
                if b:
                    b.js('()=>{Asc.editor.asc_setActiveNamedSheetView("View2")}')
                    b.only('C1', 'x')
            before = [p.seen() for p in (a, b) if p]
            hides = not view or before == ['1 3 5 7', '2 4 6 8'][:len(before)]       # else the filter, or what asks for hidden rows, does nothing
            first(a)
            wait()
            middle = a.read(), a.table()
            if second:
                second(b)
                wait()
            a.undo()
            wait()
            return {'middle': middle, 'table': a.table(), 'hides': hides, 'before': before, 'after': [p.seen() for p in (a, b) if p]}
        return steps

    def in_rows(where, what):
        return lambda p: p.call(where, "asc_%sCellsInTable('Data',Asc.c_oAsc%s)" % what)
    DELETE, ABOVE, BELOW = ('delete', 'DeleteOptions.DeleteRows'), ('insert', 'InsertOptions.InsertTableRowAbove'), ('insert', 'InsertOptions.InsertTableRowBelow')
    FALLING = "asc_sortColFilter(Asc.c_oAscSortOptions.Descending,'A1','Data')"

    def back(s, e, m):
        """Everything as before, for both, and each still sees the same rows."""
        return s == e and m['middle'] != (e, m['table']) and m['before'] == m['after'] and m['hides']

    def large(a, b, wait):
        took = []
        for what in (lambda: a.call('A1', FALLING), lambda: a.call('A2:C4000', "asc_emptyCells(Asc.c_oAscCleanOptions.Text)"),
                     lambda: in_rows('A3', DELETE)(a)):
            start = a.js('()=>Asc.editor.getJsApi().GetActiveSheet().GetRange("A1:C5001").GetValue()')
            what()
            wait(15000)
            b.type('E3', 'by B')
            wait(8000)
            took.append(a.js("""async(start)=>{const n=performance.now(),now=()=>JSON.stringify(Asc.editor.getJsApi().GetActiveSheet().GetRange("A1:C5001").GetValue());
                start=JSON.stringify(start);Asc.editor.asc_Undo();while(now()!==start&&performance.now()-n<60000)await new Promise(f=>setTimeout(f,250));
                return Math.round(performance.now()-n)}""", start))
            wait(8000)
        print('      5,000 rows, two people, ms until the undo was there (sort, 12,000 cells emptied, one row):', took, flush=True)
        return took
    if part == 'more':
        more(case)
        print('%d wrong' % len(bad))
        return bad
    if part == 'notes':
        notes(case)
        print('%d wrong' % len(bad))
        return bad
    if part == 'attached':
        def crossed(a, b, wait):
            a.call('12:12', delete('delrow'))
            wait()
            b.call('F8', delete('up'))
            wait()
            middle = a.read()
            a.undo()
            return middle

        def kept(first, second=None):
            def steps(a, b, wait):
                before = a.attached()
                first(a)
                wait()
                middle = a.attached()
                if middle == before:
                    raise RuntimeError('the step did nothing')
                if second:
                    second(b)
                    wait()
                a.undo()
                wait()
                after = [p.attached() for p in (a, b) if p]
                if any(x != before for x in after):
                    print('      before %s\n      after the step %s\n      after the undo %s' % (before, middle, after), flush=True)
                return all(x == before for x in after)
            return steps

        def fits(s, e, m):
            return m and s[0][:24] == e[0][:24]
        case('row 12 deleted, B takes F8 out of its column, undo', 2, crossed, lambda s, e, m: e == m)      # no place is right for all columns: refused
        for people in (2, 1):
            case('two rows above deleted, undo', people, kept(lambda a: a.call('5:6', delete('delrow'))), fits, kind='attached')
            case('two rows above put in, undo', people, kept(lambda a: a.call('5:6', insert('insrow'))), fits, kind='attached')
            case('a column before put in, undo', people, kept(lambda a: a.call('A:A', insert('inscol'))), fits, kind='attached')
            case('their own rows deleted, undo', people, kept(lambda a: a.call('20:22', delete('delrow'))), fits, kind='attached')
            case('cells above deleted, the rest moves up, undo', people, kept(lambda a: a.call('A5:F6', delete('up'))), fits, kind='attached')
            case('cut and put elsewhere, undo', people, kept(lambda a: (a.clip('B20:F22', 'cut'), a.clip('B30', 'paste'))), fits, kind='attached')
            case('pulled elsewhere, undo', people, kept(lambda a: a.drag('B20:F22', 'B26', copy=False)), fits, kind='attached')
        print('%d wrong' % len(bad))
        return bad
    if part == 'tables':
        for people in (2, 1):
            case('rows 3 to 5 deleted under a filter, undo', people, in_table(in_rows('A4:A6', DELETE)), back, 'A1:C9', kind='towns')
            case('a table row put in under a filter, undo', people, in_table(in_rows('A6', ABOVE)), back, 'A1:C9', kind='towns')
            case('a table row put in below the last, undo', people, in_table(in_rows('A9', BELOW), view=False), back, 'A1:C9', kind='towns')
        case('a table row deleted, B types in another record, undo', 2, in_table(in_rows('A4', DELETE), lambda b: b.type('B6', 'by B'), False),
             lambda s, e, m: records(e) == '1 2 3 4 5 6 7 8' and e[0][6][:3] == ['6', 'by B', 'x'], 'A1:C9', kind='towns')
        case('a table row deleted, B deletes another, undo', 2, in_table(in_rows('A4', DELETE), in_rows('A6', DELETE), False),
             lambda s, e, m: records(e) == '1 2 3 4 5 7 8', 'A1:C8', kind='towns')
        case('the table sorted, B types in a record, undo', 2, in_table(lambda a: a.call('A1', FALLING), lambda b: b.type('B2', 'by B'), False),
             lambda s, e, m: records(e) == '1 2 3 4 5 6 7 8' and e[0][8][:3] == ['8', 'by B', 'x'], 'A1:C9', kind='towns')
        case('typed over a sum, B puts in a sheet row, undo', 2, in_table(lambda a: a.type('H1', 'x'), lambda b: b.call('4:4', insert('insrow')), False),
             lambda s, e, m: e[0][0][7] == '36' and e[0][1][7] == '300', 'A1:C10', kind='towns')
        case('typed over a formula, B deletes another sheet row, undo', 2, in_table(lambda a: a.type('H2', 'x'), lambda b: b.call('7:7', delete('delrow')), False),
             lambda s, e, m: e[0][0][7] == '30' and e[0][1][7] == '300', 'A1:C8', kind='towns')
        case('two sheet rows deleted, B deletes another, undo', 2, in_table(lambda a: a.call('4:5', delete('delrow')), lambda b: b.call('6:6', delete('delrow')), view=False),
             lambda s, e, m: records(e) == '1 2 3 4 5 6 8' and [e[0][r][6] for r in range(1, 8)] == ['4', '6', '8', '10', '12', '#REF!', '0']
             and [e[0][r][7] for r in range(3)] == ['29', '300', '40'], 'A1:C8', kind='towns')
        case('two sheet rows deleted, B puts in a row above, undo', 2, in_table(lambda a: a.call('4:5', delete('delrow')), lambda b: b.call('2:2', insert('insrow')), view=False),
             lambda s, e, m: records(e) == '- 1 2 3 4 5 6 7 8' and [e[0][r][6] for r in range(2, 10)] == ['4', '6', '8', '10', '12', '14', '16', '0']
             and [e[0][0][7], e[0][2][7], e[0][3][7]] == ['36', '300', '40'], 'A1:C10', kind='towns')
        case('5,000 rows', 2, large, lambda s, e, m: max(m) < 20000, kind='large')
        print('%d wrong' % len(bad))
        return bad
    for people in (2, 1):
        case('1 cut 17:18 to A29, delete 17:18, undo twice', people, rows17, same)
    case('2 type B20, B inserts a row on Sheet2, undo', 2, other_sheet, lambda s, e, m: s[0] == e[0])
    case('3 type B12, B deletes rows 10:13, undo', 2, removed_row, lambda s, e, m: m == e)
    for people in (2, 1):
        case('4 type b c a, sort A11:D13, undo', people, sorted_cells,
             lambda s, e, m: [r[0] for r in e[0][10:13]] == ['b', 'c', 'a'] and [r[1:] for r in e[0]] == [r[1:] for r in s[0]] and m != e)
    case('5 copy A10:D10 to A30 with Ctrl, B types in B30, undo', 2, copied(True), lambda s, e, m: s[0][:28] == e[0][:28] and cell(e[0], 'B30') == 'FROM B')
    for people in (2, 1):
        case('5b the same, nobody types', people, copied(False), same)
    case('6 alone: delete rows, undo, type, B comes, undo three times, type', 1, stale,
         lambda s, e, m: cell(e[0], 'A20') == 'A20' and cell(e[0], 'C25') == 'typed' and cell(e[0], 'B12') == 'by B' and cell(m[0], 'C25') == 'typed')
    for table in (True, False):
        for people in (2, 1):
            case('%s sort, undo' % ('table' if table else 'plain range'), people, small_sort(table), lambda s, e, m: s == e and m != e, kind='small', table=table)
    print('%d wrong' % len(bad))
    return bad


def asked(steps):
    """Steps that ask by themselves; what is not as it should be comes back."""
    def run(a, b, wait):
        wrong = []
        steps(a, b, wait, lambda what, got, want: got == want or wrong.append('%s: %r, not %r' % (what, got, want)))
        print('\n'.join('      ' + w for w in wrong), end='\n' if wrong else '', flush=True)
        return wrong
    return run


def none(s, e, m):
    return not m


RULE = """asc_setCF([(r=>(r.asc_setType(Asc.c_oAscCFType.expression),r.asc_setLocation('%s'),r.asc_setValue1('=$C$5>0'),r))(new Asc.asc_CConditionalFormattingRule())],[])"""


RULES = ('$C$5="go"', '$C$5', '$C$6', '$C$7', '$C$8', '$C$9', '$C$10', '$C$11="x"', 'SUM($C$5:$C$8)>0', 'Limit="go"', '$C15="go"', '$C$13="go"', "Sheet1!$C$12=\"go\"")
ALL = """(sheets)=>{const o=[];for(let i=0;i<sheets;i++)o.push((Asc.editor.asc_getCF(Asc.c_oAscSelectionForCFType.worksheet,i)[0]||[]).flatMap(r=>{
    const s=r.asc_getColorScaleOrDataBarOrIconSetRule();return s?s.asc_getCFVOs().map(v=>String(v.asc_getVal())):[r.asc_getValue1(),r.asc_getValue2()]})
    .filter(x=>x&&/[A-Z#]/.test(x)).map(x=>x.replace(/^=/,'')).sort());return o}"""


def moved(row=lambda r: r, col='C', sheet='Sheet1', but=()):
    """What the rules say, for each sheet, when the rows and the column they look at have gone somewhere. `but`: some that say something else."""
    said = [re.sub(r'(\$?)C(\$?)(\d+)', lambda m: m[1] + col + m[2] + str(row(int(m[3]))), t) for t in RULES]
    said = [dict(but).get(old, new) for old, new in zip(RULES, said)]
    return [sorted(t for t in said[:-1] if t), [said[-1].replace('Sheet1!', sheet + '!')]]


def in_file(data):
    """The formulas of the rules as they stand in a workbook, each once: a bar is written in two places."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        texts = [z.read(n).decode() for n in sorted(n for n in z.namelist() if re.fullmatch(r'xl/worksheets/sheet\d+\.xml', n))]
    out = []
    for text in texts:
        blocks = ' '.join(re.findall(r'<(?:x14:)?conditionalFormatting\b.*?</(?:x14:)?conditionalFormatting>', text, re.S))
        found = re.findall(r'<(?:x14:)?formula>([^<]+)<', blocks) + re.findall(r'<xm:f>([^<]+)<', blocks) + re.findall(r'<(?:x14:)?cfvo\b[^>]*\bval="([^"]+)"', blocks)
        out.append(sorted({html.unescape(f) for f in found if re.search('[A-Z#]', f)}))
    return out


def rule():
    """A coloured rule looks at a cell, and cells move. ONLYOFFICE moves the rule on the screen, but its text stays: in the panel, in the saved file, and so
    in what the next one sees who opens it. Every case ends with the saved file and that file opened again."""
    bad = []
    red = """()=>{let n=0;for(const c of document.querySelectorAll('canvas')){if(!c.width||!c.height)continue;
        const d=c.getContext('2d').getImageData(0,0,c.width,c.height).data;for(let i=0;i<d.length;i+=4)if(d[i]===255&&!d[i+1]&&!d[i+2]&&d[i+3]===255)n++}return n>200}"""

    def saved():
        for _ in range(90):
            if FILE['saved']:
                return FILE['saved']
            time.sleep(1)
        raise RuntimeError('nothing was saved')

    def case(title, people, steps, kind='rules', table=False):
        """`steps`: a list of (what is done, by the last one of the people; what the rules say then) or a function that asks by itself."""
        name, wrong = '%s, %d in the file' % (title, people), []
        def ask(what, got, right):
            if got != right:
                wrong.append({'at': what, 'got': got, 'right': right})
        book(kind=kind, table=table)
        both = []
        try:
            both += [page(who) for who in 'AB'[:people]]
            last = both[-1]
            def wait():
                last.p.wait_for_timeout(4500)
            wait()
            if callable(steps):
                steps(both, last, wait, ask)
            else:
                extra = ['SUM(Numbers)>1'] if table else []
                start = moved()
                ask('before', [p.js(ALL, 2) for p in both], [[sorted(start[0] + extra), start[1]]] * people)
                for n, (act, want) in enumerate(steps):
                    act(last)
                    wait()
                    for p in both:
                        p.go('A1')                         # asked for sheet 0, the editor tells about the one that is open
                    ask('after step %d' % (n + 1), [p.js(ALL, len(want)) for p in both], [want] * people)
                ask('no error', [e for p in both for e in p.errors], [])
                for p in both:
                    p.close()
                both = []
                ask('the saved file', in_file(saved()), [sorted(set(x)) for x in want])
                FILE.update(data=FILE['saved'], version=FILE['version'] + 1, saved=None)
                both.append(page('A'))
                both[0].p.wait_for_timeout(4000)
                both[0].go('A1')
                ask('opened again', both[0].js(ALL, len(want)), want)
        except Stopped as e:
            UNKNOWN.append(name)
            print('NOT KNOWN %s: %s' % (name, e), flush=True)
            return
        except Exception as e:
            wrong.append({'the trial broke': ('%s: %s' % (type(e).__name__, e))[:900]})
        finally:
            if wrong and any(p.said for p in both):
                wrong.append({'refused': [p.said for p in both]})
            for p in both:
                p.close()
        print('%-5s %s' % ('WRONG' if wrong else 'ok', name), flush=True)
        for one in wrong:
            print('      %s' % json.dumps(one)[:1500], flush=True)
        if wrong:
            bad.append(name)

    def colour(both, last, wait, ask):
        ask('F20 is red', [p.js(red) for p in both], [True] * len(both))
        last.call('E20', RULE % 'E20')                     # one that is made now
        wait()
        last.call('1:1', insert('insrow'))
        wait()
        ask('the validation', [p.validation('F22') for p in both], ['=$C$6'] * len(both))
        ask('the rules', [sorted(p.rules()) for p in both], [['=$C$6="go"', '=$C$6>0']] * len(both))
        for word, shown in (('stop', False), ('go', True)):
            last.type('C6', word)
            wait()
            ask('red while C6 says go: ' + word, [p.js(red) for p in both], [shown] * len(both))
        for p in both:
            p.close()
        both.clear()
        ask('the saved file', in_file(saved())[0], ['$C$6="go"', '$C$6>0'])
        FILE.update(data=FILE['saved'], version=FILE['version'] + 1, saved=None)
        both.append(page('A'))
        both[0].p.wait_for_timeout(4000)
        ask('opened again: red', both[0].js(red), True)

    def cell_gone(both, last, wait, ask):
        """As a validation does: #REF!. The undo brings back both formulas of the rule."""
        last.call('5:5', delete('delrow'))
        wait()
        lost = moved(lambda r: r - (r > 5), but={'$C$5="go"': '#REF!="go"', '$C$5': '#REF!', 'SUM($C$5:$C$8)>0': 'SUM($C$5:$C$7)>0'})
        ask('the rules', [p.js(ALL, 2) for p in both], [lost] * len(both))
        ask('the validation', [p.validation('F20') for p in both], ['=#REF!'] * len(both))
        last.undo()
        wait()
        ask('undone', [p.js(ALL, 2) for p in both], [moved()] * len(both))
        last.call('5:5', delete('delrow'))
        wait()
        for p in both:
            p.close()
        both.clear()
        ask('the saved file', in_file(saved()), [sorted(set(x)) for x in lost])

    def do(where, code, sheet=0):
        return lambda p: p.call(where, code, sheet)

    def undo(p):
        p.undo()

    def no_undo(p):
        """The cell is a part of what SUM($C$5:$C$8) looks at: with two people the undo of its cut is refused, with its notice (OFFICE-24)."""
        p.told()
        p.undo()
        p.p.wait_for_timeout(1500)
        told = p.told()
        if told != [PLAIN]:
            raise RuntimeError('the notice was %r, and %r was sent' % (told, p.said))

    def redo(p):
        p.js('()=>{Asc.editor.asc_Redo()}')

    def cut(p):
        p.clip('C5', 'cut')
        p.clip('A9', 'paste')
        p.agree()

    down, up = moved(lambda r: r + 1), moved(lambda r: r - 2)
    grown = moved(lambda r: r + (r >= 7))
    gone = {'$C$13="go"': None}
    cutaway = moved(but={'$C$5="go"': '$A$9="go"', '$C$5': '$A$9'})
    first = moved(but={'$C15="go"': '$C15="go"'})
    named = moved(but={'Limit="go"': 'Floor="go"'})
    fruit = moved()
    for people in (1, 2):
        case('a row put in above, the word goes and comes', people, colour, 'rule')
        # with two people there is no Redo: the step is done again
        case('rows put in above, undone, redone', people, [(do('1:1', insert('insrow')), down), (undo, moved()), (redo if people == 1 else do('1:1', insert('insrow')), down)])
        case('rows deleted above, undone, one put in between', people, [(do('2:3', delete('delrow')), up), (undo, moved()), (do('7:7', insert('insrow')), grown)])
        case('the cell it looks at is deleted, and undone', people, cell_gone)
        case('the first row of a rule is deleted, and undone', people, [(do('15:15', delete('delrow')), first), (undo, moved())])
        case('a rule goes with its row, and undone', people, [(do('12:12', delete('delrow')), moved(lambda r: r - (r > 12), but={**gone, "Sheet1!$C$12=\"go\"": '#REF!="go"'})), (undo, moved())])
        case('the cell is cut and pasted, undone' + (', done again' if people == 1 else ': refused'), people, [(cut, cutaway), (undo, moved()), (cut, cutaway)] if people == 1 else [(cut, cutaway), (no_undo, cutaway)])
        case('the sheet it looks at is renamed, undone, renamed again', people,
             [(do('A1', "asc_renameWorksheet('My data')"), moved(sheet="'My data'")), (undo, moved()), (do('A1', "asc_renameWorksheet('My data')"), moved(sheet="'My data'"))])
    def one(kind, where, act, want):
        def steps(both, last, wait, ask):
            places, formula = kind.split(' | ')[:2]
            start, after, first = [[','.join(sorted(places.split())), formula]], [list(want)], act if callable(act) else do(where, act)
            for what, step, right in (('before', None, start), ('done', first, after), ('undone', undo, start), ('redone', redo if len(both) == 1 else first, after)):
                if step:
                    step(last)
                    wait()
                    last.go('A1')                          # a step can end on the other sheet
                ask(what, [p.js(PLACED) for p in both], [right] * len(both))
            ask('no error', [e for p in both for e in p.errors], [])
            for p in both:
                p.close()
            both.clear()
            ask('the saved file', in_file(saved())[0], [want[1]])
            FILE.update(data=FILE['saved'], version=FILE['version'] + 1, saved=None)
            both.append(page('A'))
            both[0].p.wait_for_timeout(4000)
            both[0].go('A1')                               # it can open on the other sheet
            ask('opened again', both[0].js(PLACED), after)
        return steps
    def over(p):
        """Four cells cut and pasted over a side of what two rows of the rule look at."""
        p.clip('D20:E21', 'cut')
        p.clip('B2', 'paste')
        p.agree()

    def carry(where, to, sheet=0):
        def act(p):
            p.clip(where, 'cut')
            p.clip(to, 'paste', sheet)
            p.agree()
        return act

    def together(both, last, wait, ask):
        """Two steps that are sent in one go: each has to know what the formula was after it, not after both."""
        start, lost, typed = ([[where, text]] for where, text in (('F20', '$C$5="go"'), ('F19', '#REF!="go"'), ('F19', '$C$5="go"')))
        last.js('()=>{Asc.editor.asc_SetFastCollaborative(false)}')
        wait()
        sent = len(last.sent)
        last.call('5:5', delete('delrow'))
        wait()
        ask('the cell is deleted', last.js(PLACED), lost)
        last.js("""()=>{const r=Asc.editor.asc_getCF(Asc.c_oAscSelectionForCFType.worksheet)[0][0];r.asc_setValue1('=$C$5="go"');Asc.editor.asc_setCF([[r]],[])}""")
        wait()
        ask('nothing is sent yet', len(last.sent) - sent, 0)
        last.js('()=>{Asc.editor.asc_SetFastCollaborative(true)}')
        wait()
        ask('the formula is typed again', [p.js(PLACED) for p in both], [typed] * len(both))
        for right in (lost, start):
            last.undo()
            wait()
            ask('undone', [p.js(PLACED) for p in both], [right] * len(both))
        ask('no error', [e for p in both for e in p.errors], [])
        for p in both:
            p.close()
        both.clear()
        ask('the saved file', in_file(saved())[0], ['$C$5="go"'])

    for people in (1, 2):
        case('cells pasted over a part of what it looks at', people, one('F2:F100 | SUM($A2:$B2)>5', None, over, ('F2:F100', 'SUM($A2:$B2)>5')), 'one F2:F100 | SUM($A2:$B2)>5')
        for what, kind, act, want in (
                ('one cell it looks at is cut to another place, beside a whole column', 'F2:F100 | COUNTIF($A:$A,$A2)>1', carry('A2', 'H2'), None),
                ('a cell is pasted over one it looks at, beside a whole column', 'F2:F100 | COUNTIF($A:$A,$A2)>1', carry('D20', 'A2'), None),
                ('one cell it looks at is cut to the same place on another sheet', 'F2:F100 | $A2>5', carry('A2', 'A2', 1), None),
                ('two cells that look at different places afterwards: as the first', 'F2:F3 | $A2>5', carry('A2', 'H2'), ('F2:F3', '$H2>5')),
                ('at the end of the sheet, the last one is pushed off', 'F1048570:F1048576 | $A1048570>5', do('1:1', insert('insrow')), ('F1048571:F1048576', '$A1048571>5')),
                ('the first row looks round to the last one', 'F1:F99 | A1048576>5', do('3:3', insert('insrow')), ('F1:F100', 'A1048576>5'))):
            case(what, people, one(kind, None, act, want or tuple(kind.split(' | '))), 'one ' + kind)
    # Rows 12 and 14 go in one step. The rule stands on them and looks at cells above, which stay: each of the two rows moves what it looks at, for the colleague too
    for looks, all_people in (('', (1, 2)), ('Sheet2!', (2,))):
        for people in all_people:
            kind = 'A10:A20 | %sB1>5 | 13' % looks
            case('two rows of a rule deleted in one step, one between them hidden; it looks at cells above%s' % (' on another sheet' if looks else ''), people,
                 one(kind, '12:14', delete('delrow'), ('A10:A18', '%sB3>5' % looks)), 'one ' + kind)
    case('the cell deleted and the formula typed again, sent together, both undone', 2, together, 'one F20 | $C$5="go"')
    for n, (kind, where, act, want) in enumerate(PLACES, 1):
        for people in (1, 2) if n in (1, 3, 4, 5, 9) else (1,):
            case('as Excel, %d: %s' % (n, kind.replace(' | ', ' looks with ')), people, one(kind, where, act, want), 'one ' + kind)
    case('columns put in and deleted', 1, [(do('A:A', insert('inscol')), moved(col='D')), (do('A:A', delete('delcol')), moved()), (do('A:A', delete('delcol')), moved(col='B'))])
    case('a name it uses is renamed', 1, [(lambda p: p.js("()=>{Asc.editor.asc_editDefinedNames(new Asc.asc_CDefName('Limit','Sheet1!$C$5',null),new Asc.asc_CDefName('Floor','Sheet1!$C$5',null))}"), named)])
    case('a table it uses by a name is renamed', 1, [(do('H31', "asc_changeDisplayNameTable('Data','Fruit')"), [sorted(fruit[0] + ['SUM(Numbers)>1']), fruit[1]])], table=True)
    case('the cells it looks at are sorted', 1, [(do('C5:C8', SORT), moved())])
    def other_writing(p):
        """R1C1 is only a way of showing: the text of a rule stays as it is written in the file."""
        p.js('()=>{Asc.editor.asc_setR1C1Mode(true)}')
        p.js("()=>{Asc.editor.asc_insertCells(Asc.c_oAscInsertOptions.InsertRows)}")
        p.p.wait_for_timeout(2000)
        p.js('()=>{Asc.editor.asc_setR1C1Mode(false)}')
    case('a row put in above while the editor shows R1C1', 1, [(lambda p: (p.go('1:1'), other_writing(p)), down)])
    case('a copy of the sheet, and a row put in there', 1, [(lambda p: p.js("()=>{Asc.editor.asc_copyWorksheet(2,['Copy'])}"), [*moved(), moved()[0]]), (do('1:1', insert('insrow'), 2), [*moved(), down[0]])])
    return bad


# What Excel LTSC 2021 saves for the same workbook and step stands beside each. Excel cuts a rule in two where some cells look at another place afterwards; here a
# rule stays one, and its formula is right for all cells but the few at the edge (named in the register).
PLACES = (
    ('A2:A100 | A2=A3', '3:3', insert('insrow'), ('A2:A101', 'A2=A3')),                    # A4:A101: A4=A5; A2:A3: A2=A4
    ('B2:C10 | B2>5', 'B2', insert('down'), ('B3:B11,C2:C10', 'B2>5')),                    # C2:C10 B3:B11: B2>5
    ('A2:A100 | A2=A5', '3:3', delete('delrow'), ('A2:A99', 'A2=A5')),                     # A3:A99: A3=A6; A2: A2=A4
    ('A1:A2 C5:C6 | A1>0', '1:2', delete('delrow'), ('C3:C4', 'C3>0')),                    # C3:C4: C3>0
    ('C15:C18 | $C14="x"', '15:15', insert('insrow'), ('C16:C19', '$C15="x"')),            # C17:C19: $C16="x"; C16: $C14="x"
    ('F20 | $C$5="go"', '1:1', insert('insrow'), ('F21', '$C$6="go"')),                    # the same
    ('F20 | $C$5="go"', '5:5', delete('delrow'), ('F19', '#REF!="go"')),                   # the same
    ('A2:A100 | A2=A3', '2:2', delete('delrow'), ('A2:A99', 'A2=A3')),                     # the same
    ('A2:A100 | A2=A3', '50:51', insert('insrow'), ('A2:A102', 'A2=A3')),                  # A2:A48 A52:A102: A2=A3; A49:A51: A49=A52
)
PLACED = """()=>(Asc.editor.asc_getCF(Asc.c_oAscSelectionForCFType.worksheet)[0]||[]).map(r=>[String(r.asc_getLocation()[1]).replace(/[$=]/g,'').split(/[,;]/).sort().join(','),
    String(r.asc_getValue1()).replace(/^=/,'')])"""


ONTO = 'D19:E22'


def onto():
    """Cells are cut and pasted onto E20:E21 of the rule D19:E22 (and F20:F21 beside it). The rule keeps the place, as in Excel LTSC 2021, unless the cells come from another
    sheet that has a rule itself. A rule that comes along from another sheet looks along with its cells. Asked of both pages, after the undo, and of the saved file opened again."""
    bad, part = [], 'D19:D22,E19,E22'
    both_sheets = """(n)=>(Asc.editor.asc_getCF(Asc.c_oAscSelectionForCFType.worksheet,n)[0]||[]).map(r=>[String(r.asc_getLocation()[1]).replace(/[$=]/g,''),String(r.asc_getValue1()).replace(/^=/,'')])"""

    def cells(place):
        out = set()
        for one in re.split('[,;]', place):
            a, b = (one.split(':') * 2)[:2]
            out |= {chr(c) + str(r) for c in range(ord(a[0]), ord(b[0]) + 1) for r in range(int(a[1:]), int(b[1:]) + 1)}
        return sorted(out)

    def rules(p, sheet):
        p.go('A1', sheet)
        return sorted([cells(place.split('!')[-1]), text] for place, text in p.js(both_sheets, sheet))

    def right(*some):
        return sorted([cells(place), text] for place, text in some)

    for title, sheet, other, keeps, brought in (
            ('from the same sheet, without a rule', 0, '-', ONTO, None), ('from the same sheet, with another rule', 0, 'B2:C3', ONTO, 'E20:F21'),
            ('from the other sheet, without a rule', 1, '-', ONTO, None), ('from the other sheet, with another rule', 1, 'B2:C3', part, 'E20:F21'),
            ('from the other sheet, which has a rule elsewhere', 1, 'A8:A9', part, None)):
        for people in (1, 2):
            name, wrong, both = 'cells cut onto a rule, %s, %d in the file' % (title, people), [], []

            def ask(what, got, want):
                if got != want:
                    wrong.append({'at': what, 'got': got, 'right': want})
            book(kind='onto %d %s' % (sheet, other))
            try:
                both += [page(who) for who in 'AB'[:people]]
                last = both[-1]

                def cut():
                    last.clip('B2:C3', 'cut', sheet)
                    last.clip('E20', 'paste', 0)
                    last.agree()
                    last.p.wait_for_timeout(4500)
                after = right((keeps, 'LEN($A19)>1'), *([(brought, 'LEN($A20)>0' if sheet else 'LEN($A2)>0')] if brought else []))
                last.p.wait_for_timeout(4500)
                old, grid = [[rules(p, n) for n in (0, 1)] for p in both], [p.js(READ, [28, 6]) for p in both]
                cut()
                ask('the rules after the cut', [rules(p, 0) for p in both], [after] * people)
                ask('the cell has come', [p.js(READ, [28, 6])[0][19][4] for p in both], ['B2'] * people)
                left = rules(last, 1)
                last.undo()
                last.p.wait_for_timeout(4500)
                ask('the rules, undone', [[rules(p, n) for n in (0, 1)] for p in both], old)
                ask('the cells, undone', [p.js(READ, [28, 6]) == g for p, g in zip(both, grid)], [True] * people)
                cut()
                ask('the rules, cut again', [rules(p, 0) for p in both], [after] * people)
                ask('no error', [e for p in both for e in p.errors], [])
                for p in both:
                    p.close()
                both = []
                for _ in range(90):
                    if FILE['saved']:
                        break
                    time.sleep(1)
                else:
                    raise RuntimeError('nothing was saved')
                FILE.update(data=FILE['saved'], version=FILE['version'] + 1, saved=None)
                both.append(page('A'))
                both[0].p.wait_for_timeout(4000)
                ask('the rules, opened again', rules(both[0], 0), after)
            except Stopped as e:
                UNKNOWN.append(name)
                print('NOT KNOWN %s: %s' % (name, e), flush=True)
                continue
            except Exception as e:
                wrong.append({'the trial broke': ('%s: %s' % (type(e).__name__, e))[:900]})
            finally:
                if wrong and any(p.said for p in both):
                    wrong.append({'refused': [p.said for p in both]})
                for p in both:
                    p.close()
            print('%-5s %s' % ('WRONG' if wrong else 'ok', name), flush=True)
            if sheet and not wrong:
                print('      told, not judged: the old sheet has %s' % json.dumps(left), flush=True)        # ONLYOFFICE leaves the rule there, Excel doesn't
            for one in wrong:
                print('      %s' % json.dumps(one)[:1500], flush=True)
            if wrong:
                bad.append(name)
    return bad


EDITED = """()=>({edited:!!Asc.editor.asc_getCellEditMode(),box:document.getElementById('ce-cell-name').disabled,cell:document.getElementById('ce-cell-name').value,
    text:(document.getElementById('ce-cell-content')||{}).value||'',focus:document.activeElement.id,windows:[...document.querySelectorAll('.asc-window')].filter(w=>w.offsetParent).map(w=>w.innerText.slice(0,200))})"""


def sign():
    """A formula is copied so far that the end without $ passes the one with $ (OFFICE-34). What Excel 2021 writes is right."""
    os.makedirs('out', exist_ok=True)
    bad = []
    for name, cells, text, there in (('a row passes the row with $', ('L10', 'L6'), '=SUM(A$5:A7)', '=SUM(A3:A$5)'), ('a column passes the column with $', ('L12', 'I12'), '=SUM($B2:D2)', '=SUM(A2:$B2)')):
        book()
        try:
            a, wrong = page('A'), []
        except Stopped as e:
            UNKNOWN.append(name)
            print('NOT KNOWN %s: %s' % (name, e), flush=True)
            continue

        def ask(what, right):
            got = a.js('(c)=>c.map(c=>Asc.editor.getJsApi().GetActiveSheet().GetRange(c).GetFormula())', list(cells))
            if got != right:
                wrong.append({'at': what, 'got': got, 'right': right})
        steps = (a.type, cells[0], text), (a.clip, cells[0], 'copy'), (a.clip, cells[1], 'paste'), ('copied',), (a.type, cells[0], '0'), (a.clip, cells[1], 'copy'), (a.clip, cells[0], 'paste'), ('copied back',)
        try:
            for n, (step, *with_what) in enumerate(steps, 1):
                if not with_what:
                    ask(step, [text, there])
                    continue
                step(*with_what)
                state = a.js(EDITED)
                if state['edited'] or state['box']:            # a cell is still being edited: the name box is closed then, and the next step would wait for it in vain
                    print('      step %d, %s %s, left a cell being edited: %s' % (n, step.__name__, with_what, json.dumps(state)), flush=True)
                    a.p.screenshot(path='out/sign-%d.png' % n)
                    a.p.keyboard.press('Escape')
                    a.p.wait_for_timeout(500)
                    print('      after Escape: %s' % json.dumps(a.js(EDITED)), flush=True)
            if a.errors:
                wrong.append({'errors': a.errors})
        except Exception as e:
            wrong.append({'the trial broke': ('%s: %s' % (type(e).__name__, e))[:600]})
        finally:
            a.close()
        print('%-5s %s' % ('WRONG' if wrong else 'ok', name), flush=True)
        for one in wrong:
            print('      %s' % json.dumps(one), flush=True)
        bad += [name] if wrong else []
    return bad


def typed():
    """Excel refuses a workbook whose coloured rule or list names a table, such as SUM(Data[No])>1 or Data[Town]; through a name it takes them. What does the editor do when
    a person types one? The window asks asc_isValidDataRefCf (rule) before it takes the formula, and the list's the same by asc_checkDataRange. It tells; `out` keeps the workbooks."""
    rule = """(text)=>{const e=Asc.editor.asc_isValidDataRefCf(Asc.c_oAscCFType.expression,[['='+text]]);if(e)return 'refused: '+JSON.stringify(e);
        const r=new Asc.asc_CConditionalFormattingRule();r.asc_setType(Asc.c_oAscCFType.expression);r.asc_setLocation('F10');r.asc_setValue1('='+text);Asc.editor.asc_setCF([[r]],[]);return 'taken'}"""
    choice = """(text)=>{const e=Asc.editor.asc_checkDataRange(Asc.c_oAscSelectionDialogType.DataValidation,'='+text,true,undefined,Asc.c_oAscEDataValidationType.List);if(e)return 'refused: '+JSON.stringify(e);
        const v=Asc.editor.asc_getDataValidationProps();v.asc_setType(Asc.c_oAscEDataValidationType.List);v.asc_setFormula1(new Asc.CDataFormula('='+text));Asc.editor.asc_setDataValidation(v);return 'taken'}"""
    os.makedirs('out', exist_ok=True)
    bad = []
    for n, (what, code, text) in enumerate((('a rule', rule, 'SUM(Data[No])>1'), ('a list', choice, 'Data[Town]'), ('a rule with addresses', rule, 'SUM($A$2:$A$5)>1'), ('a list with addresses', choice, '$C$2:$C$5')), 1):
        book(kind='small', table=True)
        a, name = page('A'), '%s: %s' % (what, text)
        try:
            a.p.wait_for_timeout(3000)
            a.go('F10')
            said = a.js(code, text)
            a.p.wait_for_timeout(4000)
            a.type('H1', 'word')                               # without a change nothing would be saved
            a.p.wait_for_timeout(2500)
            a.p.screenshot(path='out/typed-%d.png' % n)
            a.close()
            for _ in range(90):
                if FILE['saved']:
                    break
                time.sleep(1)
            open('out/typed-%d.xlsx' % n, 'wb').write(FILE['saved'])
            with zipfile.ZipFile(io.BytesIO(FILE['saved'])) as z:
                sheet = z.read('xl/worksheets/sheet1.xml').decode()
            kept = re.findall(r'<(?:x14:)?formula1?>(.*?)</(?:x14:)?formula1?>|<xm:f>(.*?)</xm:f>', sheet, re.S)
            kept = [re.sub('<[^>]+>', '', x or y) for x, y in kept]
            refused = any('[' in x for x in kept)
            print('      %s -> the editor: %s; in the saved file: %s%s' % (name, said, kept, '; EXCEL REFUSES SUCH A FILE' if refused else ''), flush=True)
            if refused or (not kept and said == 'taken'):
                bad.append(name)
            print('%-5s %s' % ('WRONG' if name in bad else 'ok', name), flush=True)
        except Exception as e:
            bad.append(name)
            print('WRONG %s\n      the trial broke: %s' % (name, ('%s: %s' % (type(e).__name__, e))[:600]), flush=True)
            a.close()
    return bad


def otherstyle():
    """Rows deleted and brought back while the page shows R1C1: the formulas and names of the saved file are as before (OFFICE-28). The untouched editor keeps them in R1C1."""
    bad, mode = [], '(on)=>{Asc.editor.asc_setR1C1Mode(on)}'
    for name, undone, right in (('rows deleted in R1C1', False, ['SUM($C$3:$C$6)', 'C3*2', 'Sheet1!$C$3']), ('rows deleted in R1C1, undone', True, ['SUM($C$5:$C$8)', 'C5*2', 'Sheet1!$C$5'])):
        book(kind='rules')
        both, row = [], 20 if undone else 18
        try:
            b = openpyxl.load_workbook(io.BytesIO(FILE['data']))
            b.worksheets[0]['H20'], b.worksheets[0]['H21'] = '=SUM($C$5:$C$8)', '=C5*2'
            out = io.BytesIO()
            b.save(out)
            FILE['data'] = out.getvalue()
            both += [page(who) for who in 'AB']
            b = both[1]
            b.p.wait_for_timeout(3000)
            b.go('2:3')
            b.js(mode, True)
            b.js('()=>{Asc.editor.%s}' % delete('delrow'))
            b.p.wait_for_timeout(4500)
            if undone:
                b.undo()
                b.p.wait_for_timeout(4500)
            b.js(mode, False)
            b.p.wait_for_timeout(1000)
            shown = [p.js('(c)=>c.map(c=>Asc.editor.getJsApi().GetActiveSheet().GetRange(c).GetFormula())', ['H%d' % row, 'H%d' % (row + 1)]) for p in both]
            for p in both:
                p.close()
            both = []
            for _ in range(90):
                if FILE['saved']:
                    break
                time.sleep(1)
            else:
                raise RuntimeError('nothing was saved')
            s = openpyxl.load_workbook(io.BytesIO(FILE['saved']))
            kept = [str(s.worksheets[0]['H%d' % r].value).lstrip('=') for r in (row, row + 1)] + [s.defined_names['Limit'].attr_text]
            ok = kept == right and all([x.lstrip('=') for x in one] == right[:2] for one in shown)
            print('%-5s %s' % ('ok' if ok else 'WRONG', name), flush=True)
            print('      the pages of A and B: %s; the saved file: %s%s' % (shown, kept, '' if ok else '; right is %s' % right), flush=True)
            if not ok:
                bad.append(name)
        except Stopped as e:
            UNKNOWN.append(name)
            print('NOT KNOWN %s: %s' % (name, e), flush=True)
        except Exception as e:
            bad.append(name)
            print('WRONG %s\n      the trial broke: %s' % (name, ('%s: %s' % (type(e).__name__, e))[:600]), flush=True)
        finally:
            for p in both:
                p.close()
    return bad


def noteplace():
    """A note whose row or column is deleted and brought back, after a row or column step that was taken back. ONLYOFFICE then has no place for the note's window on
    the other person's side, and leaves such a note out when it writes a file. Is the note on both pages, and in the saved file? Not repaired: it tells."""
    bad = []
    def act(where, code):
        return lambda p: p.call(where, code)
    undo = Person.undo
    above, gone, column = act('3:4', insert('insrow')), act('10:10', delete('delrow')), act('F:F', delete('delcol'))
    for name, made, steps in (
            ('only the row of the note, undone', False, 'Bg Bu'),
            ('B puts rows in above and takes them back; A deletes the row of the note and takes that back', False, 'Ba Bu Ag Au'),
            ('the same, and A has made the note on the page', True, 'Ba Bu Ag Au'),
            ('B puts rows in above and takes them back; A deletes the column of the note and takes that back', False, 'Ba Bu Ac Au'),
            ('B does and takes back both', False, 'Ba Bu Bg Bu'),
            ('B does both, and takes back both after that', False, 'Ba Bc Bu Bu')):
        book()
        both = []
        try:
            if not made:
                w = openpyxl.load_workbook(io.BytesIO(FILE['data']))
                w.worksheets[0]['F10'].comment = Comment('keep', 'someone')
                out = io.BytesIO()
                w.save(out)
                FILE['data'] = out.getvalue()
            both += [page(who) for who in 'AB']
            a, b = both
            a.p.wait_for_timeout(4000)
            if made:
                a.comment('F10', 'keep')
                a.p.wait_for_timeout(4000)
            start = [p.notes() for p in both]
            for one in steps.split():
                dict(a=above, g=gone, c=column, u=undo)[one[1]](dict(A=a, B=b)[one[0]])
                a.p.wait_for_timeout(5000)
            shown, said, same = [p.notes() for p in both], [p.told() for p in both], a.read() == b.read()
            errors = a.errors + b.errors
            for p in both:
                p.close()
            both = []
            for _ in range(90):
                if FILE['saved']:
                    break
                time.sleep(1)
            else:
                raise RuntimeError('nothing was saved')
            sheet = openpyxl.load_workbook(io.BytesIO(FILE['saved'])).worksheets[0]
            kept = ['%s %s' % (c.coordinate, c.comment.text) for line in sheet.iter_rows() for c in line if c.comment]
            ok = len(start[0]) == 1 and shown == start and same and not errors and len(kept) == 1 and kept[0].startswith('F10 ') and 'keep' in kept[0]
            print('%-5s %s' % ('ok' if ok else 'WRONG', name), flush=True)
            print('      %s' % json.dumps({'before': start, 'A and B see': shown, 'the saved file': kept, 'told': said, 'the same cells': same, 'errors': errors})[:1500], flush=True)
            if not ok:
                bad.append(name)
        except Stopped as e:
            UNKNOWN.append(name)
            print('NOT KNOWN %s: %s' % (name, e), flush=True)
        except Exception as e:
            bad.append(name)
            print('WRONG %s\n      the trial broke: %s' % (name, ('%s: %s' % (type(e).__name__, e))[:600]), flush=True)
        finally:
            for p in both:
                p.close()
    return bad


def rulespeed():
    for title, act in (('one row put in', lambda p: p.call('3:3', insert('insrow'))),
                       ('2,499 blocks deleted', lambda p: p.js("()=>{Asc.editor.asc_deleteCellsInTable('Data',Asc.c_oAscDeleteOptions.DeleteRows)}"))):
        for rules in (False, True):
            book(kind='blocks', rules=rules)
            a = page('A')
            a.p.wait_for_timeout(5000)
            if 'blocks' in title:
                a.only('C1', 'y')
                a.p.wait_for_timeout(4000)
                a.go('A4:A5001')
            a.js(BUSY)
            for what in ('done', 'undone'):
                a.js('()=>{window.BUSY=[0,0]}')
                last = "()=>String(Asc.editor.getJsApi().GetActiveSheet().GetRange('A%d').GetValue())" % (5002 if 'put in' in title else 5001)
                before, began, seen = a.js(last), time.time(), None
                act(a) if what == 'done' else a.undo()
                took, was = time.time() - began, None
                for _ in range(90):
                    a.p.wait_for_timeout(200)
                    if seen is None and a.js(last) != before:      # the last record has moved
                        seen = time.time() - began
                    now = a.js('()=>new Promise(r=>setTimeout(()=>r(window.BUSY),300))')      # the browser tells of a long task only after it
                    if seen is not None and now == was:
                        break
                    was = now
                    a.p.wait_for_timeout(500 if seen is None else 2500)
                print('      %s, %s, %s: %.1f s, seen after %s; at work %.1f s, longest standstill %.1f s' % (title, '1,000 rules' if rules else 'no rule', what, took, 'NEVER: it was not done, said: %s' % a.said if seen is None else '%.1f s' % seen, now[0] / 1000, now[1] / 1000), flush=True)
            a.close()
    return []


def notes(case):
    def used(where, kind, cell_there, act, look, holds=None, at=None):
        """A puts something in and types in it, B puts something else there, A takes back twice: the word goes, the rest stays and is said."""
        def steps(a, b, wait, ask):
            a.call(where, insert(kind))
            wait()
            a.type(cell_there, 'by A')
            wait()
            act(b)
            wait(7000)
            was = look(b)
            ask('A sees what B has put there', look(a), was)
            if holds is not None:                          # else the case would try nothing
                ask('B has put something there: %r' % (was,), bool(was) and holds in str(was), True)
            before = a.read()
            a.told()
            a.undo()
            wait()
            now = [p.read() for p in (a, b)]
            ask('the word is taken back', [cell(g[0], at or cell_there) for g in now], ['', ''])
            ask('and nothing said', a.told(), [])
            a.undo()
            wait()
            ask('said once', a.told(), [SOMEONE])
            ask('B is told nothing', b.told(), [])
            ask('what was put in stays', [p.read() for p in (a, b)], now)
            ask('it is a real difference', before != now[0], True)
            ask('what B has put there stays', [look(p) for p in (a, b)], [was, was])
            ask('no error', a.errors + b.errors, [])
        return asked(steps)

    def moved(a, b, wait, ask):
        a.comment('C5', 'keep')
        wait()
        ask('before', [p.notes() for p in (a, b)], [['C5 keep 0']] * 2)
        start = a.read()
        a.call('4:5', delete('delrow'))
        wait()
        ask('gone with its row', [p.notes() for p in (a, b)], [[]] * 2)
        b.call('4:4', delete('delrow'))
        wait()
        a.undo()
        wait()
        got = [p.read() for p in (a, b)]
        if a.told():
            ask('refused: nothing has changed', [p.notes() for p in (a, b)], [[]] * 2)
            print('      refused', flush=True)
            return
        ask('rows 4 and 5 are back, 6 is not', got, [[start[0][:5] + start[0][6:] + [[''] * COLS], start[1]]] * 2)
        ask('the comment is on its cell', [p.notes() for p in (a, b)], [['C5 keep 0']] * 2)

    def shifted(a, b, wait, ask):
        a.comment('C9', 'mine')
        wait()
        b.call('3:4', insert('insrow'))
        wait()
        ask('it went down', [p.notes() for p in (a, b)], [['C11 mine 0']] * 2)
        a.undo()
        wait()
        ask('undo of a comment that has moved', [p.notes() for p in (a, b)], [[]] * 2)
        ask('nothing said', a.told(), [])

    def answered(a, b, wait, ask):
        a.comment('C5', 'question')
        wait()
        b.answer('C5', 'answer')
        wait()
        ask('the answer is there', [p.notes() for p in (a, b)], [['C5 question 1']] * 2)
        a.undo()
        wait()
        ask('it stays', [p.notes() for p in (a, b)], [['C5 question 1']] * 2)
        ask('said once', a.told(), [SOMEONE])

    def nobody(a, b, wait, ask):
        a.comment('C5', 'mine')
        wait()
        b.type('C5', 'by B')
        wait()
        a.undo()
        wait()
        ask('an own comment goes, the word of the other stays', [(p.notes(), cell(p.read()[0], 'C5')) for p in (a, b)], [([], 'by B')] * 2)

    def gone(a, b, wait, ask):
        a.type('B12', 'by A')
        wait()
        b.call('10:13', delete('delrow'))
        wait()
        now = a.read()
        a.undo()
        wait()
        ask('nothing has changed', [p.read() for p in (a, b)], [now] * 2)
        ask('said once', a.told(), [SOMEONE])

    def elsewhere(a, b, wait, ask):
        start = a.read()
        a.call('5:6', insert('insrow'))
        wait()
        b.comment('C20', 'elsewhere')
        wait(2000)
        b.link('D21')
        b.type('F22', '=A20&1')
        wait()
        a.undo()
        wait()
        start[0][19][5] = 'A181'
        ask('nothing in the new rows: they go', [p.read() for p in (a, b)], [start] * 2)
        ask('the formula goes along', [p.formula('F20') for p in (a, b)], ['=A18&1'] * 2)
        ask('the comment goes with its cell', [p.notes() for p in (a, b)], [['C18 elsewhere 0']] * 2)
        ask('the link too', [p.has('D19')[0] for p in (a, b)], [True, True])

    def comments(p):
        return p.notes()
    for what, where, kind, spot in (('a row', '5:5', 'insrow', 'C5'), ('a column', 'C:C', 'inscol', 'C5'), ('cells', 'C5:D6', 'down', 'C5')):
        case('A puts in %s and types, B comments there, undo twice' % what, 2, used(where, kind, spot, lambda b, spot=spot: b.comment(spot, 'by B'), comments, 'by B'), none)
    for what, act, holds in (('sets a link', lambda b: b.link('D5'), '[True'),
                      ('colours a cell', lambda b: b.call('D5', 'asc_setCellBackgroundColor(new Asc.asc_CColor(255,0,0))'), '255,0,0'),
                      ('puts a picture', lambda b: b.call('D5', "asc_addImageDrawingObject(['http://files:9000/square.png'])"), ', 1]')):
        case('A puts in a row and types, B %s there, undo twice' % what, 2, used('5:5', 'insrow', 'C5', act, lambda p: p.has('D5'), holds), none)
    def listed(b):
        b.call('F20', "asc_setDataValidation((v=>(v.asc_setType(Asc.c_oAscEDataValidationType.List),v.asc_setFormula1(new Asc.CDataFormula('=$C$5')),v))(Asc.editor.asc_getDataValidationProps()))")

    def coloured(b):
        b.call('F20', RULE % 'F20')

    def above(act):
        """And then B puts in a row above: what was received of a validation or a rule moves along in the editor's own record."""
        def both(b):
            act(b)
            b.p.wait_for_timeout(4000)
            b.call('1:1', insert('insrow'))
        return both
    for what, act, look in (('a formula', lambda b: b.type('F20', '=C5&1'), lambda p: p.formula('F20')),
                            ('a formula on the other sheet', lambda b: b.type('F20', '=Sheet1!C5&1', 1), lambda p: p.formula('F20', 1)),
                            ('a name', lambda b: b.js("()=>{Asc.editor.asc_setDefinedNames(new Asc.asc_CDefName('Mine','Sheet1!$C$5',null))}"), lambda p: p.named()),
                            ('a validation', listed, lambda p: p.validation('F20')),
                            ('a coloured rule', coloured, lambda p: p.rules())):
        case('A puts in a row and types, %s of B points to it, undo twice' % what, 2, used('5:5', 'insrow', 'C5', act, look, '5'), none)
    for what, act, look, holds in (('a validation', listed, lambda p: p.validation('F21'), '$C$6'), ('a coloured rule', coloured, lambda p: p.rules(), '$C$6')):
        case('A puts in a row and types, %s of B points to it and B puts in a row above, undo twice' % what, 2, used('5:5', 'insrow', 'C5', above(act), look, holds, 'C6'), none)
    for what, where, kind in (('a column', 'C:C', 'inscol'), ('cells', 'C5:D6', 'down')):
        case('A puts in %s and types, a formula of B points there, undo twice' % what, 2, used(where, kind, 'C5', lambda b: b.type('F20', '=C5&1'), lambda p: p.formula('F20'), '5'), none)
    case('A puts in a column in a table and types, B filters by it, undo twice', 2, used('B:B', 'inscol', 'B2', lambda b: b.only('B1', 'by'), lambda p: p.filtered('B1'), 'in force True: 1.'), none, kind='towns')
    case('a comment on row 5; A deletes 4 and 5, B deletes the new row 4, undo', 2, asked(moved), none)
    case('A comments, B puts in rows above, undo', 2, asked(shifted), none)
    case('A comments, B answers, undo', 2, asked(answered), none)
    case('A comments, B types in the cell, undo', 2, asked(nobody), none)
    case('A types, B deletes the row, undo: it is said', 2, asked(gone), none)
    case('A puts in rows, B comments and links elsewhere, undo', 2, asked(elsewhere), none)


BUSY = """()=>{window.BUSY=[0,0];new PerformanceObserver(l=>l.getEntries().forEach(e=>{window.BUSY[0]+=e.duration;window.BUSY[1]=Math.max(window.BUSY[1],e.duration)}))
    .observe({entryTypes:['longtask']})}"""
LIMIT = 3                                                  # seconds that a page may stand still for an undo
WORK = 10                                                  # seconds that the other person's page may be at work for it, also in short pieces


def speed():
    """5,000 records, a filter by one word, all but one of the shown rows deleted in one step (2,499 blocks), undo. The case of the filter's trial.
    Rows of the table, and whole rows of the sheet."""
    bad, WHOLE = [], 'whole rows of the sheet'

    def rest(a, people):
        """Until no page is busy any more: seconds at work, and the longest time without a break, of each."""
        was = None
        for _ in range(60):
            now = [p.js('()=>window.BUSY') for p in people]
            if now == was:
                break
            was = now
            a.p.wait_for_timeout(4000)
        return [[round(x / 1000, 1) for x in n] for n in now]

    def shows(p):
        return p.js("""end=>{const s=Asc.editor.getJsApi().GetActiveSheet(),o=[];for(let r=2;r<=end;r++){const x=s.GetRange('A'+r);
            if(!x.GetEntireRow().GetHidden())o.push(String(x.GetValue()))}return o.join(' ')}""", rows + 1)

    def values(p):
        return p.js("""end=>JSON.stringify(Asc.editor.getJsApi().GetActiveSheet().GetRange('A2:C'+end).GetValue())""", rows + 1)

    def names(p):
        """Every name with its cells, tables too, and what stands beside the table: a refused undo must not have touched them."""
        return p.js("""end=>JSON.stringify([Asc.editor.asc_getDefinedNames(Asc.c_oAscGetDefinedNamesList.All).map(n=>n.asc_getName()+' '+n.asc_getRef()).sort(),
            Asc.editor.getJsApi().GetActiveSheet().GetRange('G1:H'+end).GetFormula()])""", rows + 1)

    def word(b):
        b.type('F3', 'by B')
    for title, kind, between, must in ((WHOLE, 'blocks', None, True), (WHOLE + ', B types beside them', 'blocks', word, True),       # row 3 is above the first deleted one
                                       ('nobody else', 'blocks', None, True), ('B types beside it', 'blocks', word, True),
                                       ('B puts in a row above', 'blocks', lambda b: b.call('1:1', insert('insrow')), False),
                                       ('each record has a formula beside it', 'large', None, False),
                                       ('50 blocks, 100 formulas beside them', 'large 100 2', None, True),
                                       ('100 blocks, 200 formulas beside them', 'large 200 2', None, False),       # just about: it says which
                                       ('100 blocks, 5,000 formulas beside them', 'large 5000 50', None, False),
                                       ('1,000 blocks, 2,000 formulas beside them', 'large 2000 2', None, False)):
        rows = int(kind.split()[1]) if ' ' in kind else 5000
        book(kind=kind)
        wrong = []
        try:
            a, b = page('A'), page('B')
        except Stopped as e:
            UNKNOWN.append(title)
            print('NOT KNOWN %s: %s' % (title, e), flush=True)
            continue
        try:
            a.only('C1', 'y')
            a.p.wait_for_timeout(4000)
            start, seen, called = values(a), shows(a), names(a)
            every = int(kind.split()[2]) if ' ' in kind else 2
            if seen != ' '.join(str(n) for n in range(1, rows + 1) if n % every == 1):       # else nothing below says anything about hidden rows
                wrong.append('the filter does not hide the other rows')
            for p in (a, b):
                p.js(BUSY)
            a.go('A4:A%d' % (rows + 1))
            began = time.time()
            a.js('()=>{Asc.editor.%s}' % (delete('delrow') if title.startswith(WHOLE) else "asc_deleteCellsInTable('Data',Asc.c_oAscDeleteOptions.DeleteRows)"))
            took = time.time() - began
            print('      %s\n      deleted: %.1f s; A and B, seconds at work and longest standstill: %s' % (title, took, rest(a, (a, b))), flush=True)
            left = shows(a)
            if left == seen or shows(b) != left:
                wrong.append('the rows were not deleted for both')
            if between:
                between(b)
                rest(a, (a, b))
            deleted, renamed = [values(p) for p in (a, b)], [names(p) for p in (a, b)]
            for p in (a, b):
                p.js('()=>{window.BUSY=[0,0]}')
            a.told()
            began = time.time()
            a.undo()
            took, busy = time.time() - began, rest(a, (a, b))
            said = a.told()
            back = [values(p) for p in (a, b)] == [start] * 2 and [shows(p) for p in (a, b)] == [seen] * 2
            print('      undo: %s; %.1f s; A and B, seconds at work and longest standstill: %s; %s' % ('all back' if back else 'NOT back', took, busy, said or 'nothing said'), flush=True)
            if said and [values(p) for p in (a, b)] != deleted:
                wrong.append('refused, and yet something has changed')
            if said and [names(p) for p in (a, b)] != renamed:
                wrong.append('refused, and yet a name, a table or a formula has changed')
            if back and not between and [names(p) for p in (a, b)] != [called] * 2:
                wrong.append('names, tables or formulas are not as before')
            if said and busy[1][1] > .5:
                wrong.append('the other page stood still for a refused undo')
            if not said and not back and (not between or must):
                wrong.append('not all back, and nothing said')
            if must and not back:
                wrong.append('this undo must work')
            if max(n[1] for n in busy) > LIMIT:
                wrong.append('a page stood still for more than %d seconds' % LIMIT)
            if busy[1][0] > WORK:
                wrong.append('the other page was at work for more than %d seconds' % WORK)
            if between == word and [p.js("()=>String(Asc.editor.getJsApi().GetActiveSheet().GetRange('F3').GetValue())") for p in (a, b)] != ['by B'] * 2:
                wrong.append("B's word is not on both pages")
            if between and not must and values(a) != values(b):
                wrong.append('the two see different cells')
            began = time.time()
            a.close()
            b.close()
            while not FILE['saved'] and time.time() < began + 600:
                time.sleep(.5)
            if FILE['saved']:
                print('      saved %.1f s after both have gone' % (time.time() - began), flush=True)
                kept = openpyxl.load_workbook(io.BytesIO(FILE['saved'])).worksheets[0]
                if back and ([kept.cell(r, 1).value for r in range(2, rows + 2)] != list(range(1, rows + 1)) or
                             ' '.join(str(kept.cell(r, 1).value) for r in range(2, rows + 2) if not kept.row_dimensions[r].hidden) != seen):
                    wrong.append('the server saved something else')
                if between == word and kept['F3'].value != 'by B':
                    wrong.append("B's word is not in the saved file")
            else:
                wrong.append('not saved within ten minutes')
        except Exception as e:
            wrong.append('could not go on: ' + str(e)[:300])
            for p in (a, b):
                try:
                    p.close()
                except Exception:
                    pass
        print('%-5s %s%s' % ('WRONG' if wrong else 'ok', title, ': ' + '; '.join(wrong) if wrong else ''), flush=True)
        bad += wrong and [title]
    return bad


def more(case):
    def ends(person, prop):
        """Records whose last property is this one, and true: 4 is the kind `Bool`."""
        return len([x for x in person.sent if x.endswith(bytes([prop, 4, 1]))])

    def refused(a, b, wait, ask):
        a.type('D5', 'older')
        wait(2500)
        a.type('B5', 'by A')
        wait()
        b.type('B5', 'by B')
        wait()
        a.go('F5')
        focus = a.focus()
        ask('before: nothing said', a.told() + b.told(), [])
        a.p.keyboard.press('Control+z')
        wait(2500)
        ask('said once', a.told(), [SOMEONE])
        ask('it stands on the screen', a.tip(), [SOMEONE])
        ask('the other is told nothing', b.told() + b.tip(), [])
        ask('the focus', a.focus(), focus)
        ask('the cell', cell(a.read()[0], 'B5'), 'by B')
        b.type('H9', 'B goes on')
        wait(1500)
        ask('it still stands while the other works', a.tip(), [SOMEONE])
        a.p.keyboard.type('typed')
        a.p.keyboard.press('Enter')
        wait(2500)
        ask('typing goes into the cell', [cell(p.read()[0], 'F5') for p in (a, b)], ['typed'] * 2)
        ask('it goes with the next cell', a.tip(), [])
        for where, back in (('F5', 'F5'), ('D5', 'D5')):
            a.p.keyboard.press('Control+z')
            wait(3000)
            ask('undo goes on with ' + where, [cell(p.read()[0], where) for p in (a, b)], [back] * 2)
        a.p.keyboard.press('Control+z')
        wait(3000)
        ask('undone, or nothing to undo: nothing said', a.told() + b.told() + a.tip(), [])

    def goes(a, b, wait, ask):
        a.type('B5', 'by A')
        wait()
        b.type('B5', 'by B')
        wait()
        a.p.keyboard.press('Control+z')
        wait(2000)
        ask('it stands', a.tip(), [SOMEONE])
        wait(7000)
        ask('it goes by itself', a.tip(), [])
        ask('said once', a.told(), [SOMEONE])

    def by_himself(a, b, wait, ask):
        a.type('B5', 'first')
        wait(2500)
        a.clip('C1:C2', 'copy')
        a.clip('B5', 'paste')
        wait()
        b.type('B6', 'by B')
        wait()
        for text in (SOMEONE, PLAIN):                      # the paste: B wrote in it; the word before it: only the own paste is in the way
            a.undo()
            wait(2500)
            ask('said', a.told(), [text])
        ask('nothing has changed', [cell(a.read()[0], c) for c in ('B5', 'B6')], ['C1', 'by B'])

    def redone(a, b, wait):
        a.type('B5', 'by A')
        wait()
        b.type('E9', 'by B')
        wait()
        a.undo()
        wait()
        back = cell(a.read()[0], 'B5')
        a.js('()=>{Asc.editor.asc_Redo()}')
        wait()
        a.type('C6', 'goes on')
        return back

    def heights(a, b, wait):
        a.call('B10:B11', insert('down'))
        wait()
        b.call('B3:B7', insert('down'))
        wait()
        a.undo()

    published = {}                                         # what the undo leaves when both have the script as published

    def mixed(what, sheet_rows, old):
        def steps(a, b, wait, ask):
            ask('who has the script as published', [sorted(set(p.served)) for p in (a, b)], [['sdk-all-min.js', 'sdk-all.js'] if who in old else [] for who in 'AB'])
            start = a.read()
            a.call(*what)
            wait()
            ask('deleted for both', a.read() == b.read() != start, True)
            before = ends(a, 3 if sheet_rows else 4)
            a.undo()
            wait()
            ask('the put-back record says so, only from the new script', ends(a, 3 if sheet_rows else 4) - before, 0 if 'A' in old else 1)
            now = [a.read(), b.read()]
            if old == 'AB':                                # ONLYOFFICE's own undo on both sides: the measure, not a verdict
                published[sheet_rows] = now
                print('      both have the script as published: %s' % ('all back for both' if now == [start] * 2 else 'NOT all back: ' + '; '.join(
                    '%s %s %r -> %r' % (who, name(r, c), start[0][r][c], g[0][r][c]) for who, g in zip('AB', now) for r in range(ROWS) for c in range(COLS) if g[0][r][c] != start[0][r][c])[:900]), flush=True)
            elif old == 'A' and sheet_rows in published:   # A's undo is ONLYOFFICE's own: it must do what it does without ours in the file
                ask('A sees what the published script leaves', now[0] == published[sheet_rows][0], True)
                ask('B sees what the published script leaves', now[1] == published[sheet_rows][1], True)
            else:
                ask('all back for A', now[0] == start, True)
                ask('all back for B', now[1] == start, True)
            b.type('B9', 'after, by B')
            wait(2500)
            a.type('E12', 'after, by A')
            wait()
            ask('both go on', [[cell(p.read()[0], c) for c in ('B9', 'E12')] for p in (a, b)], [['after, by B', 'after, by A']] * 2)
            ask('no error', a.errors + b.errors, [])
        return asked(steps)

    case('refused: a notice, once, the focus stays, the older steps are there', 2, asked(refused), none)
    case('refused: the notice goes by itself', 2, asked(goes), none)
    case('refused because of an own step', 2, asked(by_himself), none)
    case('undo, then redo at once: both see the same', 2, redone,
         lambda s, e, m: m == 'B5' and cell(e[0], 'B5') in ('B5', 'by A') and cell(e[0], 'E9') == 'by B' and cell(e[0], 'C6') == 'goes on')
    case('point 7: cells put in, B puts in more above, undo', 2, heights,
         lambda s, e, m: [r[1] for r in e[0][:33]] == [r[1] for r in s[0][:2]] + [''] * 5 + [r[1] for r in s[0][2:28]] and [r[2:] for r in e[0]] == [r[2:] for r in s[0]])
    if os.path.isdir(OLD):
        table_row, sheet_row = ('A4', "asc_deleteCellsInTable('Data',Asc.c_oAscDeleteOptions.DeleteRows)"), ('4:5', delete('delrow'))
        for old, who in (('AB', 'both have'), ('B', 'B has'), ('A', 'A has')):
            case(who + ' the script as published: a table row deleted, undo', 2, mixed(table_row, False, old), none, 'A1:C9', kind='towns', old=old)
            case(who + ' the script as published: sheet rows deleted, undo', 2, mixed(sheet_row, True, old), none, old=old)


# ---- the sheet as it should be ------------------------------------------------------------------------------------------

class Conflict(Exception):
    pass


def play(steps, near=(), instead={}):
    """The sheets after these steps: rows of identities, and what each identity holds. `near`: steps of inserting that keep to the cell before.
    `instead`: for a step that is not made (cells moved or copied), what stands in those places without it."""
    grid = [[[(s, r, c) for c in range(COLS + 12)] for r in range(ROWS + 40)] for s in range(2)]
    hold = {(s, r, c): '%s%02d' % (chr(97 + c), r + 1) for s in range(2) for r in range(28) for c in range(6)}
    for n, kind, s, d in steps:
        g = grid[s]
        where = {i: (r, c) for r, l in enumerate(g) for c, i in enumerate(l)}

        def spot(i):
            if i not in where:
                raise Conflict
            return where[i]

        def block(ids):
            """The place of a rectangle of identities, which must still be one."""
            for names in (ids, [[instead.get(i, i) for i in l] for l in ids]):
                r1, c1 = where.get(names[0][0], (0, 0))
                if all(where.get(i) == (r1 + a, c1 + b) for a, l in enumerate(names) for b, i in enumerate(l)):
                    return r1, c1, r1 + len(ids) - 1, c1 + len(ids[0]) - 1
            raise Conflict

        def known(now):
            """Nothing goes away that the person did not see."""
            if {i for i in now if hold.get(i)} - {i for l in d['all'] for i in l}:
                raise Conflict
        if kind == 'type':
            spot(d['id'])
            hold[d['id']] = d['text']
        elif kind == 'insrow':
            at = spot(d['before'])[0] + 1 if n in near else spot(d['after'])[0]
            for k in range(d['count']):
                g.insert(at + k, [(n, k, c) for c in range(len(g[0]))])
        elif kind == 'inscol':
            at = spot(d['before'])[1] + 1 if n in near else spot(d['after'])[1]
            for r, l in enumerate(g):
                l[at:at] = [(n, r, k) for k in range(d['count'])]
        elif kind == 'sort':
            r1, c1, r2, c2 = block(d['ids'])
            rows = [g[r][c1:c2 + 1] for r in range(r1, r2 + 1)]
            for k, o in enumerate(d['order']):
                g[r1 + k][c1:c2 + 1] = rows[o]
        elif kind == 'copy':                                       # the texts were taken at that time, wherever they stand now
            t1, u1, t2, u2 = block(d['to'])
            for k in range(t2 - t1 + 1):
                g[t1 + k][u1:u2 + 1] = [(n, 'copy', k, j) for j in range(u2 - u1 + 1)]
                hold.update({(n, 'copy', k, j): x for j, x in enumerate(d['texts'][k])})
        else:
            r1, c1, r2, c2 = block(d['ids'])
            if kind == 'delrow':
                known(i for l in g[r1:r2 + 1] for i in l)
                del g[r1:r2 + 1]
                g += [[(n, 'end', k, c) for c in range(len(g[0]))] for k in range(r2 - r1 + 1)]
            elif kind == 'delcol':
                known(i for l in g for i in l[c1:c2 + 1])
                for r, l in enumerate(g):
                    del l[c1:c2 + 1]
                    l += [(n, 'end', r, k) for k in range(c2 - c1 + 1)]
            elif kind in ('down', 'up'):
                for c in range(c1, c2 + 1):
                    col = [l[c] for l in g]
                    if kind == 'down':
                        col[r1:r1] = [(n, k, c) for k in range(r2 - r1 + 1)]
                    else:
                        del col[r1:r2 + 1]
                        col += [(n, 'end', k, c) for k in range(r2 - r1 + 1)]
                    for r, l in enumerate(g):
                        l[c] = col[r]
            elif kind in ('right', 'left'):
                for r in range(r1, r2 + 1):
                    if kind == 'right':
                        g[r] = (g[r][:c1] + [(n, r, k) for k in range(c2 - c1 + 1)] + g[r][c1:])[:len(g[0])]
                    else:
                        g[r] = g[r][:c1] + g[r][c2 + 1:] + [(n, 'end', r, k) for k in range(c2 - c1 + 1)]
            else:
                t1, u1, t2, u2 = block(d['to'])
                carried = [g[r][c1:c2 + 1] for r in range(r1, r2 + 1)]
                for k in range(r2 - r1 + 1):
                    g[r1 + k][c1:c2 + 1] = [(n, 'left', k, c) for c in range(c2 - c1 + 1)]
                for k in range(r2 - r1 + 1):
                    g[t1 + k][u1:u2 + 1] = carried[k]
    return grid, hold


def shown(state):
    grid, hold = state
    return [[[hold.get(i, '') for i in l[:COLS]] for l in g[:ROWS]] for g in grid]


def make(rnd, n, state):
    """A step at random: what is recorded, and how the person does it."""
    grid, hold = state
    s = 0 if rnd.random() < .85 else 1
    g = grid[s]

    def text(i):
        return hold.get(i, '')

    def ids(r1, c1, r2, c2):
        return [g[r][c1:c2 + 1] for r in range(r1, r2 + 1)]

    def area(r1, c1, r2, c2):
        return name(r1, c1) + ':' + name(r2, c2)
    last = max([r for r in range(ROWS) if any(text(i) for i in g[r][:COLS])] or [5])
    kinds = ['type'] * 5 + ['insrow'] * 3 + ['delrow'] * 3 + ['inscol', 'delcol', 'down', 'up', 'right', 'left'] + ['sort'] * 3 + ['move'] * 3 + ['copy'] * 2
    if last > ROWS - 7:
        kinds = ['delrow', 'type', 'up']
    if any(text(l[c]) for l in g[:ROWS] for c in (6, 7)):
        kinds = [k for k in kinds if k not in ('inscol', 'right')]
    kind = rnd.choice(kinds)
    r1, c1 = rnd.randint(1, max(2, last - 3)), rnd.randint(0, 5)
    r2, c2 = r1 + rnd.randint(0, 2), min(5, c1 + rnd.randint(0, 2))
    rows, column = '%d:%d' % (r1 + 1, r2 + 1), '%s:%s' % (chr(65 + c1), chr(65 + c1))
    if kind == 'type':
        word = 'k%03d' % n
        return (n, kind, s, {'id': g[r1][c1], 'text': word}), lambda p: p.type(name(r1, c1), word, s)
    if kind == 'insrow':
        return (n, kind, s, {'before': g[r1 - 1][0], 'after': g[r1][0], 'count': r2 - r1 + 1}), lambda p: p.call(rows, insert(kind), s)
    if kind == 'inscol':
        if not c1:
            return None
        return (n, kind, s, {'before': g[0][c1 - 1], 'after': g[0][c1], 'count': 1}), lambda p: p.call(column, insert(kind), s)
    if kind == 'delrow':
        return (n, kind, s, {'ids': ids(r1, 0, r2, 0), 'all': [list(g[r]) for r in range(r1, r2 + 1)]}), lambda p: p.call(rows, delete(kind), s)
    if kind == 'delcol':
        return (n, kind, s, {'ids': ids(0, c1, 0, c1), 'all': [[l[c1]] for l in g]}), lambda p: p.call(column, delete(kind), s)
    if kind in ('down', 'right', 'up', 'left'):
        return (n, kind, s, {'ids': ids(r1, c1, r2, c2)}), lambda p: p.call(area(r1, c1, r2, c2), (insert if kind in INSERT else delete)(kind), s)
    if kind == 'sort':
        r2 = r1 + rnd.randint(2, 5)
        key = [text(g[r][0]) for r in range(r1, r2 + 1)]
        order = sorted(range(len(key)), key=lambda k: key[k])
        if not all(key) or order == list(range(len(key))):
            return None
        return (n, kind, s, {'ids': ids(r1, 0, r2, 5), 'order': order}), lambda p: p.call(area(r1, 0, r2, 5), SORT, s)
    t1, u1 = rnd.randint(1, last + 3), rnd.randint(0, 5 - (c2 - c1))
    t2, u2 = t1 + r2 - r1, u1 + c2 - c1
    texts = [[text(i) for i in l] for l in ids(r1, c1, r2, c2)]
    if not (t2 < r1 or r2 < t1 or u2 < c1 or c2 < u1) or not all(x for l in texts for x in l):
        return None
    d = {'ids': ids(r1, c1, r2, c2), 'to': ids(t1, u1, t2, u2), 'texts': texts, 'where': name(t1, u1)}

    def by_keys(p):
        p.clip(area(r1, c1, r2, c2), 'cut' if kind == 'move' else 'copy', s)
        p.clip(name(t1, u1), 'paste', s)
    if rnd.random() < .5:
        return (n, kind, s, d), by_keys
    return (n, kind, s, dict(d, drag=True)), lambda p: p.drag(area(r1, c1, r2, c2), name(t1, u1), s, kind == 'copy')


def without(steps, gone):
    """All sheets that are right without this step; an inserted row beside the undone place may keep to either neighbour."""
    left = [x for x in steps if x[0] != gone]
    loose, instead = [x[0] for x in left if x[1] in ('insrow', 'inscol')][-4:], {}
    for n, kind, _, d in steps:
        if n == gone and kind in ('move', 'copy'):
            for k, l in enumerate(d['ids']):
                for j, i in enumerate(l):
                    instead.update({i: d['to'][k][j], (n, 'left', k, j): i} if kind == 'move' else {(n, 'copy', k, j): d['to'][k][j]})
    for k in range(len(loose) + 1):
        for near in itertools.combinations(loose, k):
            try:
                yield near, play(left, near, instead)
            except Conflict:
                pass


def random_walk(seed, minutes):
    rnd, count, faults, end = random.Random(seed), collections.Counter(), [], time.time() + minutes * 60
    while time.time() < end:
        book('words')
        people = {}
        try:
            for w in 'AB':
                people[w] = Person(w)
        except Stopped as e:
            for p in people.values():
                p.close()
            UNKNOWN.append('a round: %s' % e)
            continue
        steps, stack, by, near, log, n, refused = [], {'A': [], 'B': []}, {}, (), [], 100, set()      # above the sheet numbers: identities start with one or the other
        acts, made_at = [], {}                            # who did or undid something, in order
        state = play(steps)

        def settle(rights, patience):
            """What both see, once it is one of these; or, after a while, whatever each sees."""
            stop = time.time() + patience
            while True:
                seen = [people[w].read() for w in 'AB']
                if seen[0] == seen[1] and seen[0] in rights:
                    return seen
                if time.time() > stop:
                    return seen
                people['A'].p.wait_for_timeout(250)
        try:
            for _ in range(70):
                if time.time() > end:
                    break
                who = rnd.choice('AAAB')
                p = people[who]
                before = shown(state)
                if stack[who] and rnd.random() < .38:
                    gone, kind = stack[who].pop()
                    after = '+'.join(sorted({x[1] for x in steps if x[0] > gone and by[x[0]] != who})) or 'nothing of the other'
                    rights = list(without(steps, gone))
                    texts = [shown(st) for _, st in rights]
                    log.append('%s undoes %d %s' % (who, gone, kind))
                    noted, others = len(p.said), any(w != who for w in acts[made_at[gone]:])
                    for w in 'AB':
                        people[w].told()
                    p.undo()
                    acts.append(who)
                    got = settle([t for t in texts if t != before], 4 if any(t != before for t in texts) else 2.5)
                    told, elsewhere = p.told(), people['B' if who == 'A' else 'A'].told()
                    for text in told:
                        count['notice: ' + text] += 1
                    if len(told) != len(p.said) - noted or elsewhere or (SOMEONE in told and not others) or set(told) - {SOMEONE, PLAIN}:
                        count['WRONG notice'] += 1
                        print('WRONG notice: seed %d: %s, after %s: said %s, noted %s, to the other %s' % (seed, log[-1], after, told, p.said[noted:], elsewhere), flush=True)
                    if got[0] == got[1] and got[0] in texts and got[0] != before:
                        near, state = rights[texts.index(got[0])]
                        steps = [x for x in steps if x[0] != gone]
                        count['undone ' + kind] += 1
                        count['next undo after a refusal: went back'] += who in refused
                        refused.discard(who)
                    elif got == [before, before] and (not texts or before in texts):
                        count['nothing to undo ' + kind] += 1
                    elif got == [before, before]:
                        count['next undo after a refusal: refused too'] += who in refused
                        refused.add(who)
                        count['refused ' + kind] += 1
                        count['  refused %s after %s' % (kind, after)] += 1
                        count['    noted: %s' % (p.said[-1].split(',')[0] if p.said else 'nothing')] += 1
                    elif not texts and got[0] == got[1]:
                        count['undone, no answer from the model: ' + kind] += 1
                        print('no answer from the model: seed %d: %s, after %s\n      %s\n      steps: %s' % (seed, log[-1], after, '; '.join(
                            '%s!%s %r -> %r' % (SHEETS[s], name(r, c), before[s][r][c], got[0][s][r][c]) for s in range(2) for r in range(ROWS) for c in range(COLS)
                            if before[s][r][c] != got[0][s][r][c])[:500], ' | '.join(log)), flush=True)
                        break
                    else:
                        want = texts[0] if texts else before
                        diff = ['%s sees %s!%s %r, not %r' % ('AB'[w], SHEETS[s], name(r, c), got[w][s][r][c], want[s][r][c]) for w in range(2) for s in range(2)
                                for r in range(ROWS) for c in range(COLS) if got[w][s][r][c] != want[s][r][c]]
                        count['WRONG ' + kind] += 1
                        faults.append('seed %d: %s, after %s\n      %s\n      steps: %s' % (seed, log[-1], after, '; '.join(diff[:8]), ' | '.join(log)))
                        print('WRONG', faults[-1], flush=True)
                        break
                    continue
                made = make(rnd, n + 1, state)
                if not made:
                    continue
                step, act = made
                new = play(steps + [step], near)
                if shown(new) == before:
                    continue
                n += 1
                act(p)
                log.append('%s %d %s on %s at %s %s' % (who, n, step[1], SHEETS[step[2]], p.f.input_value('#ce-cell-name'),
                                                      {k: v for k, v in step[3].items() if k in ('text', 'count', 'order', 'where', 'drag')}))
                got = settle([shown(new)], 12)
                if got != [shown(new)] * 2:
                    count['a step did not go as the model says: ' + step[1]] += 1
                    want = shown(new)
                    print('step not as the model says:', ' | '.join(log[-4:]), [(SHEETS[s], name(r, c), got[0][s][r][c], got[1][s][r][c], want[s][r][c]) for s in range(2)
                          for r in range(ROWS) for c in range(COLS) if not got[0][s][r][c] == got[1][s][r][c] == want[s][r][c]][:6], flush=True)
                    break
                state, by[n] = new, who
                made_at[n] = len(acts)
                acts.append(who)
                steps.append(step)
                stack[who].append((n, step[1]))
                count['step ' + step[1]] += 1
                count['step made while the last undo was refused'] += who in refused
            errors = [e for w in 'AB' for e in people[w].errors]
            if errors:
                count['page errors'] += len(errors)
                print('page errors:', errors[:3], flush=True)
        except Exception as e:
            count['broke'] += 1
            print('broke:', str(e)[:300], ' | '.join(log[-4:]), flush=True)
        for w in 'AB':
            people[w].close()
    print('\n'.join('%5d  %s' % (v, k) for k, v in sorted(count.items())))
    total = {k: sum(v for x, v in count.items() if x.startswith(k)) for k in ('undone', 'nothing to undo', 'refused', 'WRONG')}
    print('undos %d: %s' % (sum(total.values()), total))
    return total['WRONG']


def opened(minutes):
    """One page after another, in turn with the service worker as it is, without it, and blocked by the browser: how often is one not ready?"""
    count, end = collections.Counter(), time.time() + minutes * 60
    while time.time() < end:
        for way in ('as it is', 'none', 'blocked'):
            book()
            try:
                Person('A', worker=way, patience=60).close()
                count[way + ': ready'] += 1
            except Stopped:
                count[way + ': NOT ready'] += 1
    print('\n'.join('%5d  %s' % (v, k) for k, v in sorted(count.items())))
    return []


if __name__ == '__main__':
    threading.Thread(target=ThreadingHTTPServer(('0.0.0.0', 9000), Host).serve_forever, daemon=True).start()
    browser = sync_playwright().start().chromium.launch()
    named = sys.argv[1] in ('cases', 'tables', 'attached', 'more', 'notes')
    failed = opened(12) if sys.argv[1] == 'open' else speed() if sys.argv[1] == 'speed' else rule() if sys.argv[1] == 'rule' else sign() if sys.argv[1] == 'sign' else typed() if sys.argv[1] == 'typed' else otherstyle() if sys.argv[1] == 'otherstyle' else onto() if sys.argv[1] == 'onto' else rulespeed() if sys.argv[1] == 'rulespeed' else noteplace() if sys.argv[1] == 'noteplace' else cases(sys.argv[1]) if named else ['%d undos' % n for n in [random_walk(int(sys.argv[2]), float(sys.argv[3]))] if n]
    browser.close()
    # the last line: a trial that was cut off has none, and so cannot be read as all right
    log = subprocess.run(['docker', 'exec', 'editor', 'cat', '/var/log/onlyoffice/documentserver/docservice/out.log'], check=True, capture_output=True).stdout
    if b'changesError' in log or b'undoOwnStep: ' in log:
        failed.append("the server's log has a changesError")
    failed += refused_so_far()
    says = (['wrong: ' + '; '.join(failed)] if failed else []) + (['not known: ' + '; '.join(UNKNOWN)] if UNKNOWN else [])
    print('RESULT %s %s' % (sys.argv[1], ' | '.join(says) or 'all right'), flush=True)
    sys.exit(1 if failed else 2 if UNKNOWN else 0)
