#!/usr/bin/env python3
"""Do the hidden rows of a filter follow their records? (P61, OFFICE-19, OFFICE-22, OFFICE-23, OFFICE-26) Made-up workbooks, on GitHub only (`editor-source-trial.yml`).

    follow_trial.py PART GROUND     PART: one, two, more, stay, rows, blocks, left, near, large; GROUND: ours (all must be right) or untouched (the faults must show)

Records 1 to 8 have the towns y x y x y x y x, so the filter "y" shows 1, 3, 5, 7 and "x" shows 2, 4, 6, 8. '-' is an empty row.
The right-click menu does not open in a browser without a screen: the functions behind its items are called instead.
"""
import io
import json
import lzma
import re
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import openpyxl
from filter_trial import look_at, refused_so_far
from openpyxl.chart import BarChart, Reference
from openpyxl.worksheet.filters import AutoFilter
from openpyxl.worksheet.table import Table

# with the repair of Undo in the build (40-), an undo also puts the hidden marks right for everybody else; without it that is only told
PUTS_BACK = '' if list((Path(__file__).parent / 'source').glob('40-*.patch')) else 'NOTE '
RUN, FILE = 'k%d-' % time.time(), {'data': b'', 'version': 1}
PAGE = """<body style="margin:0;height:100vh"><div id="e"></div><script src="http://localhost:8080/web-apps/apps/api/documents/api.js"></script><script>
new DocsAPI.DocEditor("e",{documentType:"cell",width:"100%%",height:"100%%",document:{fileType:"xlsx",key:"%s",title:"book.xlsx",url:"http://office-collaboration:9000/book.xlsx"},
editorConfig:{callbackUrl:"http://office-collaboration:9000/save",user:{id:"%s",name:"%s"}},events:{onDocumentReady(){window.ready=1}}})</script>"""


class Host(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def reply(self, body, kind):
        self.send_response(200)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if 'book' in self.path:
            return self.reply(FILE['data'], 'application/octet-stream')
        self.reply((PAGE % (RUN + str(FILE['version']), self.path[-1], self.path[-1])).encode(), 'text/html')

    def do_POST(self):
        said = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if said['status'] == 2 and said['key'] == RUN + str(FILE['version']):
            FILE['data'] = urllib.request.urlopen(said['url']).read()
            look_at(FILE['data'])
            FILE['version'] += 1
        self.reply(b'{"error":0}', 'application/json')


def book(kind='table', rows=8):
    b = openpyxl.Workbook()
    s = b.active
    for n in range(rows + 1):
        s.append([n, 'name%d' % n, 'xy'[n % 2]] if n else ['No', 'Name', 'Town'])
    if kind == 'range':
        s.auto_filter.ref = f'A1:C{rows + 1}'
    elif kind != 'plain':
        s.add_table(Table(displayName='Data', ref=f'A1:C{rows + 1}'))
    if kind == 'beside':                                  # a second table in the same rows, its towns the other way round in pairs
        for n in range(9):
            for c, v in zip('EFG', [n, 'word%d' % n, 'ppqq'[n % 4]] if n else ['Nr', 'Word', 'Kind']):
                s[f'{c}{n + 1}'] = v
        s.add_table(Table(displayName='Right', ref='E1:G9'))
    if kind == 'below':                                   # a second table under the first
        for n in range(9):
            for c, v in zip('ABC', [n + 10, 'low%d' % n, 'xy'[n % 2]] if n else ['Nr', 'Low', 'City']):
                s[f'{c}{n + 13}'] = v
        s.add_table(Table(displayName='Low', ref='A13:C21'))
    if kind == 'blocks':                                  # marks beside and under the table, to see what goes
        for c in 'EFGH':
            s[c + '1'] = c
        for r in range(11, 15):
            s[f'E{r}'] = 'r%d' % r
    if kind == 'total':
        s.append(['=SUBTOTAL(103,Data[No])', None, 'total'])
        s.tables['Data'].ref, s.tables['Data'].totalsRowCount = 'A1:C10', 1
        s.tables['Data'].autoFilter = AutoFilter(ref='A1:C9')
    if kind == 'pointed':                                 # formulas and a chart that point into the table
        s['H1'], s['H2'] = '=SUM(Data[No])', '=SUM(A2:A9)'
        chart = BarChart()
        chart.add_data(Reference(s, min_col=1, min_row=2, max_row=9))
        s.add_chart(chart, 'J2')
    if kind in ('own', 'next'):                           # a formula beside each record: from the record itself, or from the one under it
        for r in range(2, rows + 2):
            s[f'G{r}'] = '=A%d*2' % (r + (kind == 'next'))
    if kind == 'over':                                    # the sheet's own filter buttons over the table's headings and the column beside it
        for n in range(9):
            s[f'D{n + 1}'] = n + 20 if n else 'More'
        s.auto_filter.ref = 'A1:D9'
        s.tables['Data'].autoFilter = AutoFilter(ref='A1:C9')
    out = io.BytesIO()
    b.save(out)
    FILE.update(data=out.getvalue(), version=FILE['version'] + 1)


class Person:
    def __init__(self, who, kit=None):
        """kit: the folder of another build of the script, for this page only; the server keeps its own."""
        self.p = p = browser.new_page(viewport={'width': 1500, 'height': 900}, **({'service_workers': 'block'} if kit else {}))
        self.given = []                                   # the files of that other build that the page took
        if kit:
            def give(route):
                name = route.request.url.split('?')[0].rsplit('/', 1)[1]
                self.given.append(name)
                plain = Path(kit) / name                   # as taken from an image, or packed as we ship it
                route.fulfill(body=plain.read_bytes() if plain.is_file() else lzma.decompress((Path(kit) / (name + '.xz')).read_bytes()), content_type='application/javascript')
            p.route(re.compile(r'/sdkjs/cell/sdk-all(-min)?\.js(\?|$)'), give)
        self.deaf, self.late = False, []                  # deaf: what the others change waits
        self.slow, self.held = False, []                  # slow: this page's own wish to save waits on its way to the server
        self.refused = []                                 # what the page told the server about an own Undo that was not made
        self.errors = []                                  # what the page itself stumbled over
        p.on('pageerror', lambda e: self.errors.append(str(e)[:300]))
        p.route_web_socket(re.compile('.*'), self.line)
        p.goto('http://localhost:9000/' + who)
        try:
            p.wait_for_function('window.ready', timeout=90000)
        except Exception:
            print(f'  the page of {who} did not open; its errors: {self.errors[:5]}', flush=True)
            raise
        p.wait_for_timeout(4000)
        self.f = next(f for f in p.frames if 'spreadsheeteditor' in f.url)

    def line(self, page):
        server = page.connect_to_server()

        def heard(message):
            if self.deaf and isinstance(message, str) and '"saveChanges"' in message:
                self.late.append(lambda: page.send(message))
            else:
                page.send(message)
        server.on_message(heard)

        def said(message):
            if isinstance(message, str) and 'undoOwnStep' in message:
                self.refused.append(message[message.index('undoOwnStep'):][:200])
            if self.slow and isinstance(message, str) and '"isSaveLock"' in message:
                self.held.append(lambda: server.send(message))
            else:
                server.send(message)
        page.on_message(said)

    def arrive(self):
        self.slow = False
        for say in self.held:
            say()
        count = len(self.held)
        self.held = []
        self.p.wait_for_timeout(8000)
        return count

    def hear(self):
        self.deaf = False
        for say in self.late:
            say()
        count = len(self.late)
        self.late = []
        self.p.wait_for_timeout(6000)
        return count

    def words(self, press):
        """The words the filter window of heading C1 offers; + is ticked. By the keys or by a click on the button."""
        self.p.bring_to_front()
        self.js("()=>{if(!window.HEARD){window.HEARD=1;Asc.editor.asc_registerCallback('asc_onSetAFDialog',c=>{window.OFFERED=c})}window.OFFERED=null}", wait=200)
        for turn in range(4):
            self.go('C1')
            if press == 'keys':
                self.p.keyboard.press('Alt+ArrowDown')
            else:
                x, y, w, h = self.f.evaluate('()=>{const c=Asc.editor.asc_getActiveCellCoord();return [c.asc_getX(),c.asc_getY(),c.asc_getWidth(),c.asc_getHeight()]}')
                sheet = self.f.locator('#ws-canvas-outer').bounding_box()
                self.p.mouse.click(sheet['x'] + x + w - 8, sheet['y'] + y + h - 8)
            self.p.wait_for_timeout(2500)
            said = self.f.evaluate("()=>window.OFFERED&&[...new Set(window.OFFERED.asc_getValues().map(v=>v.asc_getText()+(v.asc_getVisible()?'+':'-')))].sort().join(' ')")
            self.p.keyboard.press('Escape')
            self.p.wait_for_timeout(500)
            if said:
                return said
        return 'no window'

    def drop_view(self, name):
        self.js('(n)=>{Asc.editor.asc_deleteNamedSheetViews(Asc.editor.asc_getNamedSheetViews().filter(v=>v.asc_getName()===n))}', name)

    def views(self):
        return self.f.evaluate("()=>Asc.editor.asc_getNamedSheetViews().map(v=>v.asc_getName()).join(' ')")

    def js(self, code, *a, wait=3000):
        said = self.f.evaluate(code, *a)
        self.p.wait_for_timeout(wait)
        return said

    def go(self, cell):
        self.f.fill('#ce-cell-name', cell)
        self.p.keyboard.press('Enter')
        self.p.wait_for_timeout(600)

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

    def type(self, cell, word):
        self.p.bring_to_front()
        self.go(cell)
        self.p.keyboard.type(word)
        self.p.keyboard.press('Enter')
        self.p.wait_for_timeout(2500)

    def seen(self, column='A', first=2, last=9):
        """What stands in the rows that show."""
        return self.f.evaluate("""([c,f,n])=>{const s=Asc.editor.getJsApi().GetActiveSheet(),o=[];for(let r=f;r<=n;r++)
          if(!s.GetRange("A"+r).GetEntireRow().GetHidden())o.push(String(s.GetRange(c+r).GetValue()||'-'));return o.join(' ')}""", [column, first, last])

    def at(self, cell, code):
        self.p.bring_to_front()
        self.go(cell)
        self.js(code)

    def new_view(self): self.js('()=>{Asc.editor.asc_addNamedSheetView(null,true)}')
    def view(self, name): self.js('(n)=>{Asc.editor.asc_setActiveNamedSheetView(n)}', name)
    def undo(self): self.js('()=>{Asc.editor.asc_Undo()}')
    def redo(self): self.js('()=>{Asc.editor.asc_Redo()}')
    def again(self, table='Data'): self.js('(t)=>{Asc.editor.asc_reapplyAutoFilter(t)}', table)
    def close(self): self.p.close()


def table(*code): return "()=>{Asc.editor.%sCellsInTable('Data',Asc.c_oAsc%s)}" % code


DELETE = table('asc_delete', 'DeleteOptions.DeleteRows')
ABOVE = table('asc_insert', 'InsertOptions.InsertTableRowAbove')
BELOW = table('asc_insert', 'InsertOptions.InsertTableRowBelow')
ENTIRE = '()=>{Asc.editor.asc_deleteCells(Asc.c_oAscDeleteOptions.DeleteRows)}'
ROW = '()=>{Asc.editor.asc_insertCells(Asc.c_oAscInsertOptions.InsertRows)}'
UP = '()=>{Asc.editor.asc_deleteCells(Asc.c_oAscDeleteOptions.DeleteCellsAndShiftTop)}'
DOWN = '()=>{Asc.editor.asc_insertCells(Asc.c_oAscInsertOptions.InsertCellsAndShiftDown)}'
MACRO = '()=>{const s=Asc.editor.getJsApi().GetActiveSheet();%s}'
FALLING = "()=>{Asc.editor.asc_sortColFilter(Asc.c_oAscSortOptions.Descending,'A1','Data')}"
CLOSED = []


def two(where_a, where_b, kind='table'):
    """Two people; a view's name, or None for Default."""
    book(kind)
    a = Person('A')
    for _ in range(2):
        a.new_view()
    b = Person('B')
    a.view(where_a)
    b.view(where_b)
    return a, b


def saved():
    """Both gone, the server has saved: what does the file hide, and what does one see who opens it?"""
    version = FILE['version']
    for person in list(CLOSED):
        person.close()
    CLOSED.clear()
    for _ in range(120):
        if FILE['version'] != version:
            break
        time.sleep(1)
    else:
        return 'not saved'
    s = openpyxl.load_workbook(io.BytesIO(FILE['data'])).worksheets[0]
    return ' '.join(str(s.cell(r, 1).value or '-') for r in range(2, 10) if not s.row_dimensions[r].hidden)


def alone(view, code, now, last):
    def steps(ask):
        book()
        a = Person('A')
        CLOSED.append(a)
        if view:
            a.new_view()
        a.only('C1', 'y')
        ask('filtered', a.seen(), '1 3 5 7')
        a.at('A4', code)
        ask('after the step', a.seen(last=last), now)
        a.undo()
        ask('undo', a.seen(), '1 3 5 7')
        a.redo()
        ask('redo', a.seen(last=last), now)
        a.undo()
        a.at('A6', DELETE)
        ask('then record 5 deleted', a.seen(last=8), '1 3 7')
        a.again()
        ask('Reapply', a.seen(last=8), '1 3 7')
        if not view:
            ask('saved by the server', saved(), '1 3 7 -')
    return steps


def typed(ask):
    book()
    a = Person('A')
    a.only('C1', 'y')
    a.type('C4', 'x')
    ask('record 3 gets the town x: it stays', a.seen(), '1 3 5 7')
    a.at('A6', DELETE)
    ask('record 5 deleted: 3 still stays', a.seen(last=8), '1 3 7')
    a.js(MACRO % "s.GetRange('C3').SetValue('y')")
    ask('record 2 gets y while hidden: it stays hidden', a.seen(last=8), '1 3 7')
    a.again()
    ask('Reapply: 2 shows, 3 goes', a.seen(last=8), '1 2 7')


def below(ask):
    book()
    a = Person('A')
    a.only('C1', 'y')
    a.at('A8', BELOW)
    ask('a row under the last', a.seen(last=10), '1 3 5 7 -')
    a.at('A8', DELETE)
    ask('record 7 deleted', a.seen(last=9), '1 3 5 -')
    a.undo()
    ask('undo', a.seen(last=10), '1 3 5 7 -')


CLEAR = '()=>{Asc.editor.asc_clearFilter()}'                   # for the table the active cell is in


def stays(view, chosen, shown, kept, kind='table'):
    """Rows chosen across hidden ones: only those that show are deleted, in one step."""
    def steps(ask):
        book(kind)
        a = Person('A')
        if view:
            a.new_view()
        a.only('C1', 'y')
        a.at(chosen, DELETE)
        ask(chosen + ' chosen and deleted', a.seen(), shown)
        a.undo()
        ask('one undo', a.seen(), '1 3 5 7')
        a.redo()
        ask('redo', a.seen(), shown)
        a.undo()
        a.at('A2', CLEAR)
        ask('undo, the filter cleared: all there, in place', a.seen(), '1 2 3 4 5 6 7 8')
        a.only('C1', 'y')
        a.at(chosen, DELETE)
        a.at('A2', CLEAR)
        ask('deleted, the filter cleared: the hidden ones are there', a.seen(), kept)
    return steps


def stays_for_two(ask):
    a, b = two('View1', 'View2')
    CLOSED.extend((a, b))
    a.only('C1', 'y')
    b.only('C1', 'x')
    a.at('A4:A6', DELETE)
    ask('A deletes 3 to 5: A', a.seen(last=7), '1 7')
    ask('B, who sees record 4, keeps it', b.seen(last=7), '2 4 6 8')
    a.undo()
    ask(PUTS_BACK + 'one undo with two people: A', a.seen(), '1 3 5 7')
    ask(PUTS_BACK + 'one undo with two people: B', b.seen(), '2 4 6 8')
    ask(PUTS_BACK + 'and in the file', saved(), '1 2 3 4 5 6 7 8')


def back_in_default(ask):
    a, b = two('View1', None)
    CLOSED.extend((a, b))
    a.only('C1', 'x')
    b.only('C1', 'y')
    a.at('A5', DELETE)
    ask('A, in a view, deletes record 4, which Default hides: A', a.seen(last=8), '2 6 8')
    ask('B in Default', b.seen(last=8), '1 3 5 7')
    a.undo()
    ask(PUTS_BACK + 'undo: A', a.seen(), '2 4 6 8')
    ask(PUTS_BACK + 'undo: B in Default', b.seen(), '1 3 5 7')
    ask(PUTS_BACK + 'and in the file', saved(), '1 3 5 7')


def between(first, change, now, back):
    """B's own filter changes between A's deletion of records 3 and 5 and A's undo: the filter in force counts."""
    def steps(ask):
        a, b = two('View1', 'View2')
        a.only('C1', 'y')
        b.only('C1', first)
        a.at('A4:A6', DELETE)
        change(b)
        ask('A deleted 3 and 5, then B changed the filter: B', b.seen(last=7), now)
        a.undo()
        ask(PUTS_BACK + 'undo: A', a.seen(), '1 3 5 7')
        ask(PUTS_BACK + 'undo: B', b.seen(), back)
    return steps


def by_hand(ask):
    a, b = two('View1', None)
    CLOSED.extend((a, b))
    a.only('C1', 'y')
    b.only('C1', 'x')
    b.at('A9', '()=>{Asc.editor.asc_hideRows()}')
    ask('B hides record 8 by hand', b.seen(), '2 4 6')
    a.at('A4:A6', DELETE)
    ask('A deletes 3 and 5: B', b.seen(last=7), '2 4 6')
    a.undo()
    ask(PUTS_BACK + 'undo: B', b.seen(), '2 4 6')
    ask(PUTS_BACK + 'and in the file', saved(), '2 4 6')


def stands(word, *people):
    """The row a word of column F stands in, for each of them."""
    return [x.f.evaluate("(w)=>{const s=Asc.editor.getJsApi().GetActiveSheet();return [...Array(20).keys()].map(r=>r+1).filter(r=>s.GetRange('F'+r).GetValue()===w).join(' ')}", word) for x in people]


def in_file(*words):
    s = openpyxl.load_workbook(io.BytesIO(FILE['data'])).worksheets[0]
    return [' '.join(str(r) for r in range(1, 21) if s.cell(r, 6).value == w) for w in words]


def crossing(first, back):
    """A chooses the rows of records 1 to 7, of which 1, 3, 5 and 7 show, and deletes entire rows. B's words cross that on their way.
    first: 'B' - B's words are sent before the deletion and reach A after it; 'A' - the deletion is sent first and reaches B after the typing.
    A cell in the chosen rows cannot be typed in while the other's step is under way (it is locked), so that word is there before."""
    def steps(ask):
        a, b = two('View1', None)
        CLOSED.extend((a, b))
        a.only('C1', 'y')
        b.type('F5', 'middle')
        ask('a word beside record 4, before', stands('middle', a, b), ['5', '5'])
        late = a if first == 'B' else b
        late.deaf = True
        if first == 'A':
            a.at('A2:A8', ENTIRE)
        b.type('F1', 'above')
        b.type('F10', 'under')
        if first == 'B':
            a.at('A2:A8', ENTIRE)
        ask('A has deleted, before anything arrives: A, column F', stands('middle', a), ['3'])
        ask('something was held back', late.hear() > 0, True)
        ask('B has records 2 4 6 8', b.seen(last=5), '2 4 6 8')
        ask('A sees none of them', a.seen(last=5), '')
        for word, row in (('above', '1'), ('middle', '3'), ('under', '6')):
            ask(f'the word {word}: A and B', stands(word, a, b), [row, row])
        b.type('F12', 'later')
        ask('B types once more: A and B', stands('later', a, b), ['12', '12'])
        if back:
            a.deaf = first == 'B'                         # a word is on its way to A when A takes the deletion back
            if a.deaf:
                b.type('F7', 'quick')
            a.undo()
            if a.deaf:
                ask('a word was on its way during the undo', a.hear() > 0, True)
                ask('the word quick: A and B', stands('quick', a, b), ['11', '11'])
            ask('A takes the deletion back: A', a.seen(), '1 3 5 7')
            ask('B', b.seen(), '1 2 3 4 5 6 7 8')
            for word, row in (('above', '1'), ('middle', '5'), ('under', '10'), ('later', '16')):
                ask(f'the word {word}: A and B', stands(word, a, b), [row, row])
            b.type('F18', 'newest')
            ask('B types after the undo: A and B', stands('newest', a, b), ['18', '18'])
        ask('saved: the numbers', saved(), '1 2 3 4 5 6 7 8' if back else '2 4 6 8 - - - -')
        ask('saved: the words', in_file('above', 'middle', 'under', 'later'), ['1', '5', '10', '16'] if back else ['1', '3', '6', '12'])
        if back:
            ask('saved: the last words', in_file('quick', 'newest'), ['11' if first == 'B' else '', '18'])
    return steps


HELD = "()=>{const s=Asc.editor.getJsApi().GetActiveSheet(),o=[];for(let r=1;r<25;r++)for(const c of 'ABCDEFGHIJKLMN'){const v=s.GetRange(c+r).GetValue();if(v!=='')o.push([c+r,String(v)])}return o}"


def blocks(do, marks, typed, right, first):
    """No filter. A's step moves rows or columns while B's word is under way (first: whose step is sent first). marks: which stay, for A."""
    def steps(ask):
        a, b = two(None, None, 'blocks')
        CLOSED.extend((a, b))
        late = a if first == 'B' else b
        late.deaf = True
        if first == 'A':
            do(a)
        b.type(typed, 'word')
        if first == 'B':
            do(a)
        if marks:
            ask('the step is done, for A', ' '.join(v for k, v in a.f.evaluate(HELD) if v in list('EFGH') or re.fullmatch(r'r1\d', v)), marks)
        ask('something was held back', late.hear() > 0, True)

        def place(word):
            return [' '.join(k for k, v in x.f.evaluate(HELD) if v == word) for x in (a, b)]
        now = place('word')
        ask(f'the word typed in {typed}: A and B', now, [right or now[0]] * 2)
        ask('it stands somewhere', now[0] != '', True)
        b.type('M20', 'later')
        ask('B types once more in M20: A and B', place('later'), ['M20', 'M20'])
        saved()
        s = openpyxl.load_workbook(io.BytesIO(FILE['data'])).worksheets[0]
        kept = {w: ' '.join(c.coordinate for row in s.iter_rows() for c in row if c.value == w) for w in ('word', 'later')}
        ask('in the file', [kept['word'], kept['later']], [right or now[0], 'M20'])
    return steps


def busy(cells):
    """No filter. B is typing in F13 and has not pressed Enter; A deletes entire rows, row 13 among them: refused, and possible once B is done."""
    def steps(ask):
        a, b = two(None, None, 'blocks')
        CLOSED.extend((a, b))

        def marks(held): return ' '.join(v for k, v in held if v in list('EFGH') or re.fullmatch(r'r1\d', str(v)))
        b.p.bring_to_front()
        b.go('F13')
        b.p.keyboard.type('word')
        b.p.wait_for_timeout(3000)
        a.at(cells, ENTIRE)
        ask('B is typing in F13, A deletes: nothing goes, for A', marks(a.f.evaluate(HELD)), 'E F G H r11 r12 r13 r14')
        b.p.bring_to_front()
        b.p.keyboard.press('Enter')
        b.p.wait_for_timeout(6000)
        ask('B is done, the word: A and B', stands('word', a, b), ['13', '13'])
        a.at(cells, ENTIRE)
        left = 'E F G H r12 r14' if ',' in cells else 'E F G H r11 r12 r14'
        ask('A deletes again: A and B', [marks(x.f.evaluate(HELD)) for x in (a, b)], [left, left])
        saved()
        s = openpyxl.load_workbook(io.BytesIO(FILE['data'])).worksheets[0]
        ask('in the file', marks([(c.coordinate, c.value) for row in s.iter_rows() for c in row]), left)
    return steps


COLUMNS = '()=>{Asc.editor.asc_deleteCells(Asc.c_oAscDeleteOptions.DeleteColumns)}'


def on(cells, code): return lambda a: a.at(cells, code)


def no_filter(ask):
    """The same with no filter: every chosen row goes. Right on the untouched editor too."""
    a, b = two(None, None)
    CLOSED.extend((a, b))
    a.deaf = True
    b.type('F10', 'under')
    a.at('A2:A8', ENTIRE)
    ask('something was held back', a.hear() > 0, True)
    ask('record 8 is left: A', a.seen(last=2), '8')
    ask('the word under: A and B', stands('under', a, b), ['3', '3'])
    b.type('F12', 'later')
    ask('B types once more: A and B', stands('later', a, b), ['12', '12'])
    saved()
    ask('in the file', in_file('under', 'later'), ['3', '12'])


def unsent(ask):
    """A chooses a row that A's own filter hides: nothing goes. B's next word must stand in the same row for both."""
    a, b = two('View1', None)
    CLOSED.extend((a, b))

    a.only('C1', 'y')
    a.at('A5', ENTIRE)
    ask('row 5, which is hidden, chosen, Delete > Entire row: A', a.seen(), '1 3 5 7')
    ask('B', b.seen(), '1 2 3 4 5 6 7 8')
    b.type('F9', 'one')
    ask('B types in F9: its row for A and for B', stands('one', a, b), ['9', '9'])
    a.type('F2', 'mine')
    b.type('F10', 'two')
    ask('A has typed too, B types in F10', stands('two', a, b), ['10', '10'])
    a.at('A4:A6', ENTIRE)
    ask('rows 4 to 6 chosen, two of them show: A', a.seen(last=7), '1 7')
    b.type('F12', 'three')
    ask('B types in F12', stands('three', a, b), ['12', '12'])
    saved()
    ask('in the file', in_file('one', 'two', 'three'), ['7', '8', '12'])


def total(ask):
    book('total')
    a = Person('A')
    a.only('C1', 'y')
    ask('with a total row', a.seen('C', last=10), 'y y y y total')
    a.at('A4:A6', DELETE)
    ask('3 to 5 deleted', a.seen('C', last=8), 'y y total')
    a.undo()
    a.at('A8:A10', DELETE)
    ask('7 to the total row deleted', a.seen('A', last=8), '1 3 5')
    a.at('A2', CLEAR)
    ask('the filter cleared: record 8 is there', a.seen('A', last=8), '1 2 3 4 5 6 8')


def pointed(ask):
    book('pointed')
    a = Person('A')
    CLOSED.append(a)
    a.only('C1', 'y')
    a.at('A4:A6', DELETE)
    ask('the sums without 3 and 5', a.f.evaluate("()=>['H1','H2'].map(c=>Asc.editor.getJsApi().GetActiveSheet().GetRange(c).GetValue()).join(' ')"), '28 28')
    ask('saved', saved(), '1 7 - -')
    with zipfile.ZipFile(io.BytesIO(FILE['data'])) as z:
        chart = next(z.read(n).decode() for n in z.namelist() if re.match(r'xl/charts/chart\d+\.xml', n))
        sheet = z.read('xl/worksheets/sheet1.xml').decode()
    ask('NOTE the chart points to', re.findall(r'<c:f>(.*?)</c:f>', chart), ['Sheet!$A$2:$A$7'])
    ask('the formula', re.findall(r'<f>(SUM\(A.*?)</f>', sheet), ['SUM(A2:A7)'])


def named(ask):
    book()
    a = Person('A')
    a.only('C1', 'y')
    a.js(MACRO % "s.GetRange('A4:C6').Delete('up')")
    a.at('A2', CLEAR)
    ask('a macro names the cells of 3 to 5: it gets them all, as before', a.seen(last=6), '1 2 6 7 8')


BUTTONS = "()=>{Asc.editor.asc_changeAutoFilter('Data',Asc.c_oAscChangeFilterOptions.filter,%s)}"


def buttons(ask):
    book()
    a = Person('A')
    a.new_view()
    a.only('C1', 'y')
    ask('filtered in a view', a.seen(), '1 3 5 7')
    a.at('A2', BUTTONS % 'false')
    ask('buttons off', a.seen(), '1 2 3 4 5 6 7 8')
    a.at('A2', BUTTONS % 'true')
    ask('buttons on again', a.seen(), '1 2 3 4 5 6 7 8')
    ask('the window offers', a.words('keys'), 'x+ y+')


def gone_view(clearing):
    """B deletes View1 while A, who has not heard of it yet, filters there or clears the filter there."""
    def steps(ask):
        a, b = two('View1', None)
        CLOSED.extend((a, b))
        if clearing:
            a.only('C1', 'y')
            b.only('C1', 'x')
        rows = '2 4 6 8' if clearing else '1 2 3 4 5 6 7 8'
        ask('Default before', b.seen(), rows)
        a.deaf = True
        b.drop_view('View1')
        ask('the view is gone for B, not yet for A', [b.views(), a.views()], ['View2', 'View1 View2'])
        if clearing:
            a.at('A2', CLEAR)
        else:
            a.only('C1', 'y')
        ask('A saw the own step', a.seen(), '1 2 3 4 5 6 7 8' if clearing else '1 3 5 7')
        ask('something was held back', a.hear() > 0, True)
        ask('Default for B', b.seen(), rows)
        ask('Default for A, whose view is gone', a.seen(), rows)
        ask("the window of Default's filter, for B", b.words('keys'), 'x+ y-' if clearing else 'x+ y+')
        a.type('F2', 'one')
        b.type('F4', 'two')
        a.p.wait_for_timeout(4000)
        ask('both can still write, and each sees it', [x.f.evaluate("()=>['F2','F4'].map(c=>Asc.editor.getJsApi().GetActiveSheet().GetRange(c).GetValue()).join(' ')") for x in (a, b)], ['one two'] * 2)
        ask('saved by the server', saved(), rows)
        kept = openpyxl.load_workbook(io.BytesIO(FILE['data'])).worksheets[0].tables['Data'].autoFilter.filterColumn
        ask("Default's filter in the file", [c.filters.filter for c in kept if c.filters], [['x']] if clearing else [])
    return steps


def over(press):
    """The sheet's own filter buttons lie over the table's: the window is the table's."""
    def steps(ask):
        book('over')
        a = Person('A')
        ask('the window before', a.words(press), 'x+ y+')
        a.only('C1', 'y')
        ask('filtered', a.seen(), '1 3 5 7')
        ask('the window now', a.words(press), 'x- y+')
    return steps


def near(what, do):
    """What the editor's other commands do with hidden records: only told."""
    def steps(ask):
        book()
        a = Person('A')
        a.only('C1', 'y')
        do(a)
        a.at('A2', CLEAR)
        ask('NOTE ' + what + ': numbers', a.seen(last=15), None)
        ask('NOTE names', a.seen('B', last=15), None)
        ask('NOTE beside', [a.seen(c, last=15) for c in 'EFG'], None)
    return steps


def keys(*steps):
    def do(a):
        for cell, press in steps:
            a.p.bring_to_front()
            a.go(cell)
            a.p.keyboard.press(press)
            a.p.wait_for_timeout(2500)
    return do


def macros(ask):
    book()
    a = Person('A')
    a.only('C1', 'y')
    a.js(MACRO % "s.GetRange('A4:C4').Delete('up')")
    ask('macro deletes the cells of record 3', a.seen(last=8), '1 5 7')
    a.js(MACRO % "s.GetRange('A3:C3').Insert('down')")
    ask('macro inserts cells above record 2', a.seen(last=9), '1 - 5 7')


def cut(ask):
    book()
    a = Person('A')
    a.new_view()
    a.only('C1', 'y')
    a.js(MACRO % "s.GetRange('A4:C4').Cut(s.GetRange('A5'))")
    ask('record 3 cut and put over hidden record 4: it shows there', a.seen(), '1 - 3 5 7')
    a.undo()
    ask('undo', a.seen(), '1 3 5 7')
    a.js(MACRO % "s.GetRange('A3:C3').Cut(s.GetRange('A4'))")
    ask('hidden record 2 cut and put over 3: it stays hidden', a.seen(), '1 - 5 7')


def cells(ask):
    book('range')
    a = Person('A')
    a.only('C1', 'y')
    a.at('A4:C4', UP)
    ask('plain range, cells of record 3 deleted, shifted up', a.seen(last=8), '1 5 7')
    a.at('A4:C4', DOWN)
    ask('cells inserted, shifted down', a.seen(), '1 - 5 7')
    a.undo()
    a.undo()
    ask('undo twice', a.seen(), '1 3 5 7')


def beside(ask):
    book('beside')
    a = Person('A')
    a.only('C1', 'y')
    a.only('G1', 'p')
    ask('NOTE left y, then right p', a.seen(), '1 5')
    a.again()
    ask('Reapply at the left: both hide', a.seen(), '1 5')
    a.at('A6', DELETE)
    ask('record 5 deleted at the left; the right table', a.seen('E'), '1 8')
    ask('the left one', a.seen(), '1 -')


def one_beside(ask):
    book('beside')
    a = Person('A')
    a.only('G1', 'p')
    ask('only the right table filtered', a.seen('E'), '1 4 5 8')
    a.at('A3', DELETE)
    ask('a row deleted at the left', a.seen('E'), '1 4 5 8')


def under(ask):
    book('below')
    a = Person('A')
    a.only('C13', 'y')
    ask('the lower table filtered', a.seen(first=14, last=21), '11 13 15 17')
    a.at('A4', DELETE)
    ask('a row deleted in the upper one', a.seen(first=13, last=20), '11 13 15 17')
    a.at('A4', ABOVE)
    a.at('A4', ABOVE)
    ask('two rows added in the upper one', a.seen(first=15, last=22), '11 13 15 17')


def together(where_a, where_b, filter_a, filter_b):
    def steps(ask):
        a, b = two(where_a, where_b)
        CLOSED.extend((a, b))
        if filter_a:
            a.only('C1', filter_a)
        if filter_b and not (where_a == where_b and filter_a):
            b.only('C1', filter_b)
        mine = {'y': '1 3 5 7', 'x': '2 4 6 8', None: '1 2 3 4 5 6 7 8'}
        fa, fb = filter_a, filter_b
        ask('A filtered', a.seen(), mine[fa])
        ask('B filtered', b.seen(), mine[fb])
        without = {k: v.replace('3 ', '') for k, v in mine.items()}
        a.at('A4', DELETE)
        ask('A deletes 3: A', a.seen(last=8), without[fa])
        ask('A deletes 3: B', b.seen(last=8), without[fb])
        last = {'y': '1 5 7', 'x': '2 4 - 6 8', None: '1 2 4 - 5 6 7 8'}
        a.at('A5', ABOVE)
        last['y'] = '1 - 5 7'
        ask('A adds a row above 5: A', a.seen(), last[fa])
        ask('A adds a row above 5: B', b.seen(), last[fb])
        a.type('B5', 'new')
        ask('A types there: B', b.seen('B', 5, 5), 'new')
        if None in (where_a, where_b):
            fd = fa if where_a is None else fb
            ask('saved by the server', saved(), last[fd])
    return steps


def sorted_by_other(ask):
    a, b = two(None, 'View1')
    b.only('C1', 'y')
    ask('B filtered', b.seen(), '1 3 5 7')
    a.at('A2', FALLING)
    ask('A without a filter sorts, 8 first: A', a.seen(), '8 7 6 5 4 3 2 1')
    ask('A sorts: B', b.seen(), '7 5 3 1')


def sheet_row(ask):
    a, b = two('View1', 'View1')
    a.only('C1', 'y')
    ask('B in the same view', b.seen(), '1 3 5 7')
    a.at('A4', ROW)
    ask('A inserts a sheet row above 3: A', a.seen(), '1 - 3 5 7')
    ask('A inserts a sheet row above 3: B', b.seen(), '1 - 3 5 7')
    a.at('A7', ENTIRE)
    ask('A deletes the sheet row of 5: A', a.seen(last=9), '1 - 3 7')
    ask('A deletes the sheet row of 5: B', b.seen(last=9), '1 - 3 7')


def large(ask):
    book(rows=5000)
    a = Person('A')
    a.only('C1', 'y')
    took = []
    for code in (DELETE, ABOVE, DELETE, "()=>{Asc.editor.asc_reapplyAutoFilter('Data')}"):
        a.go('A4')
        took.append(a.js('()=>{const n=performance.now();(' + code + ')();return Math.round(performance.now()-n)}', wait=6000))
    print('    5,000 rows, ms: delete, add, delete, Reapply', took, flush=True)
    ask('the first rows', a.seen(last=10), '1 5 7 9')
    ask('the last rows', a.seen(first=4995, last=5000), '4995 4997 4999')
    ask('each step under 5 seconds', all(ms < 5000 for ms in took), True)


BUSY = "()=>{window.BUSY=0;new PerformanceObserver(l=>l.getEntries().forEach(e=>{window.BUSY+=e.duration})).observe({entryTypes:['longtask']})}"


def crossed(first, where='above', kind='table'):
    """B has put in two sheet rows and takes them back with Undo; A adds a table row above or below them at the same moment. An undo asks for no lock,
    so nothing refuses it. Both pages must end with the same rows, and no record may be gone.
    'A': A's row is on A's page, its way to the server is slow, B's undo comes in between: an order that a slow line gives by itself.
    'B': B's undo is made and has not reached A when A adds the row.
    'plain': no table at all; A puts in cells and moves those under them down (A:C). The untouched editor's Undo gives up on rows put into a
    table, so there only this kind can cross."""
    cell, soon, end = {'above': ('A4', '1 2 - 3 4 - - 5 6 7 8', '1 2 - 3 4 5 6 7 8 - -'),
                       'below': ('A10', '1 2 3 4 - - 5 6 - 7 8', '1 2 3 4 5 6 - 7 8 - -')}[where]

    def steps(ask):
        a, b = two(None, None, kind)
        CLOSED.extend((a, b))
        b.at('A6:B7', ROW)
        b.p.wait_for_timeout(4000)
        ask('two rows put in by B: A', a.seen(last=11), '1 2 3 4 - - 5 6 7 8')
        a.p.bring_to_front()
        a.go(cell if kind == 'table' else f'{cell}:C{cell[1:]}')

        def undo():
            b.f.evaluate('()=>{Asc.editor.asc_Undo()}')
            for _ in range(100):
                if b.seen(last=11) == '1 2 3 4 5 6 7 8 - -':
                    break
                b.p.wait_for_timeout(100)
            ask('B has taken the rows back', b.seen(last=11), '1 2 3 4 5 6 7 8 - -')

        def add():
            a.f.evaluate(ABOVE if kind == 'table' else DOWN)
            for _ in range(50):
                if a.seen(last=12) == soon:
                    break
                a.p.wait_for_timeout(50)
            ask('A has added a table row', a.seen(last=12), soon)
        if first == 'A':
            a.slow = True
            add()
            undo()
            a.p.wait_for_timeout(3000)
            ask("A's row waited on its way", a.arrive() > 0, True)
        else:
            a.deaf = True
            undo()
            add()
            ask("B's undo waited on its way", a.hear() > 0, True)
        a.p.wait_for_timeout(8000)
        for who, x in (('A', a), ('B', b)):
            ask(f'both are done: {who}', x.seen(last=12), end)
        saved()
        s = openpyxl.load_workbook(io.BytesIO(FILE['data'])).worksheets[0]
        ask('in the file', ' '.join(str(s.cell(r, 1).value or '-') for r in range(2, 13)), end)
    return steps


def held(code, kind):
    """The formulas beside 5,000 records after all shown ones but the first are gone: {row: text}."""
    def now(r): return r - sum(1 for _ in range(4, min(r, 5001), 2))      # rows 4, 6 ... 5000 go: records 3, 5 ... 4999
    gone, right = set(range(4, 5001, 2)), {}
    for r in range(2, 5002):
        to = r + (kind == 'next')
        if code == DELETE or r not in gone:
            right[r if code == DELETE else now(r)] = '=#REF!*2' if to in gone else '=A%d*2' % now(to)
    return right


def many(code, left, kind='table'):
    """5,000 records, a filter by one word, 2,499 separate shown rows deleted in one step, two people. How long are A, B and the save at it?"""
    def steps(ask):
        book(kind, rows=5000)
        a, b = Person('A'), Person('B')
        a.only('C1', 'y')
        b.p.wait_for_timeout(3000)
        ask('B sees the filter', b.seen(last=9), '1 3 5 7')
        a.p.bring_to_front()
        a.go('A4:A5001')
        for x in (a, b):
            x.js(BUSY, wait=200)
        began = time.time()
        a.f.evaluate(code)
        for who, x in (('A', a), ('B', b)):
            while x.f.evaluate("()=>Asc.editor.getJsApi().GetActiveSheet().GetRange('A5001').GetValue()") != '' and time.time() < began + 900:
                x.p.wait_for_timeout(300)
            print(f'    {who} has it after {time.time() - began:.1f} s', flush=True)
        for _ in range(40):                               # until neither is busy any more
            was = [x.f.evaluate('()=>window.BUSY') for x in (a, b)]
            a.p.wait_for_timeout(5000)
            now = [x.f.evaluate('()=>window.BUSY') for x in (a, b)]
            if was == now:
                break
        print('    busy, seconds: A %.1f, B %.1f' % tuple(n / 1000 for n in now), flush=True)
        for who, x in (('A', a), ('B', b)):
            ask(f'what shows in rows 2 to 2502: {who}', x.seen(last=2502), left)
        right = held(code, kind) if kind != 'table' else None
        for who, x in (('A', a), ('B', b)) if right else ():
            has = x.f.evaluate("()=>Asc.editor.getJsApi().GetActiveSheet().GetRange('G2:G5001').GetFormula()")
            has = {r: str(v[0]) for r, v in enumerate(has, 2) if str(v[0])}
            wrong = [(r, has.get(r), right.get(r)) for r in {**has, **right} if has.get(r) != right.get(r)]
            ask(f'formulas that are not right: {who}', (len(wrong), sorted(wrong)[:3]), (0, []))
        version, began = FILE['version'], time.time()
        a.close()
        b.close()
        while FILE['version'] == version and time.time() < began + 900:
            time.sleep(0.2)
        print(f'    saved {time.time() - began:.1f} s after both have gone', flush=True)
        ask('saved', FILE['version'] != version, True)
        s = openpyxl.load_workbook(io.BytesIO(FILE['data'])).worksheets[0]
        ask('in the file, rows that show', ' '.join(str(s.cell(r, 1).value or '-') for r in range(2, 2503) if not s.row_dimensions[r].hidden), left)
        ask('in the file, the records', [s.cell(r, 1).value for r in range(2, 2503)] == [1, *range(2, 5001, 2)], True)
        if right:
            has = {r: str(s.cell(r, 7).value) for r in range(2, 5002) if s.cell(r, 7).value is not None}
            ask('in the file, formulas that are not right', sum(has.get(r) != right.get(r) for r in {**has, **right}), 0)
    return steps


def hand(ask):
    """A row hidden by hand inside a filter: Reapply shows it, as the filter given again always did."""
    a, _ = two(None, None)
    a.only('C1', 'y')
    a.at('A4', '()=>{Asc.editor.asc_hideRows()}')
    ask('row 4 hidden by hand', a.seen(), '1 5 7')
    a.go('A1')
    a.again()
    ask('Reapply shows every row that matches', a.seen(), '1 3 5 7')
    a.at('A4', '()=>{Asc.editor.asc_hideRows()}')
    a.only('C1', 'y')
    ask('hidden again, the same word given again', a.seen(), '1 3 5 7')


def outside(ask):
    a, _ = two('View1', None)
    a.only('C1', 'y')
    for row in ('A10', 'A12'):
        a.at(row, '()=>{Asc.editor.asc_hideRows()}')
    ask('rows 10 and 12, under the table, hidden by hand', a.seen(first=9, last=14), '- - -')
    a.go('A1')
    a.again()
    ask('Reapply: the rows under the table', a.seen(first=9, last=14), '- - -')
    ask('and in it', a.seen(), '1 3 5 7')


def group(ask):
    a, _ = two(None, None)
    a.only('C1', 'y')
    a.at('A4:A5', '()=>{Asc.editor.asc_group(true)}')
    a.at('A4:A5', '()=>{Asc.editor.asc_changeGroupDetails(false)}')
    ask('rows 4 and 5 in a closed group', a.seen(), '1 5 7')
    a.go('A1')
    a.again()
    ask('Reapply leaves the group closed', a.seen(), '1 5 7')
    a.p.bring_to_front()
    a.go('A6')                                            # its button, on the row under it, at the left edge
    x, y, w, h = a.f.evaluate('()=>{const c=Asc.editor.asc_getActiveCellCoord();return [c.asc_getX(),c.asc_getY(),c.asc_getWidth(),c.asc_getHeight()]}')
    sheet = a.f.locator('#ws-canvas-outer').bounding_box()
    a.p.mouse.click(sheet['x'] + 10, sheet['y'] + y + h / 2)
    a.p.wait_for_timeout(3000)
    ask('the group opened by its button shows both rows', a.seen(), '1 3 4 5 7')
    a.go('A1')
    a.again()
    ask('Reapply with the group open', a.seen(), '1 3 5 7')


def button(ask):
    a, _ = two(None, None)
    a.only('C1', 'y')
    a.at('A3:A4', '()=>{Asc.editor.asc_group(true)}')
    a.at('A3:A4', '()=>{Asc.editor.asc_changeGroupDetails(false)}')
    ask('rows 3 and 4 in a closed group, its button on row 5, which the filter hides', a.seen(), '1 5 7')
    a.js(MACRO % "s.GetRange('C5').SetValue('y')")
    a.go('A1')
    for turn in ('once', 'twice'):
        a.again()
        ask(f'row 5 matches now, Reapply {turn}: row 5 shows, the group stays closed', a.seen(), '1 4 5 7')


PARTS = {
    'speed': {'Delete > Row': many(DELETE, '1'), 'Delete > Entire row': many(ENTIRE, '1')},
    'formulas': {f'Delete > {name}, a formula from {which}': many(code, '1', kind) for kind, which in (('own', 'the record itself'), ('next', 'the record under it'))
                 for name, code in (('Row', DELETE), ('Entire row', ENTIRE))},
    'crossed': {f"a table row {where} and a colleague's Undo cross, {who}'s step first, time {n}": crossed(who, where)
                for where in ('above', 'below') for who in 'AB' for n in (1, 2, 3)},
    'crossed-plain': {f"no table, cells put in {where} and a colleague's Undo cross, {who}'s step first, time {n}": crossed(who, where, 'plain')
                      for where in ('above', 'below') for who in 'AB' for n in (1, 2, 3)},
    'again': {'hidden by hand': hand, 'closed group': group, 'button row of a closed group': button, 'outside the filter': outside},
    'one': {'delete in Default': alone(False, DELETE, '1 5 7', 8), 'delete in a view': alone(True, DELETE, '1 5 7', 8),
            'add in Default': alone(False, ABOVE, '1 - 3 5 7', 10), 'add in a view': alone(True, ABOVE, '1 - 3 5 7', 10)},
    'two': {'same view': together('View1', 'View1', 'y', 'y'), 'Default and a view': together(None, 'View1', 'y', 'x'),
            'A without a filter, B in a view': together(None, 'View1', None, 'y'),
            'A in a view, B without a filter': together('View1', None, 'y', None),
            'A in a view, Default filtered': together('View1', None, 'y', 'x'),
            'two views': together('View1', 'View2', 'y', 'x')},
    'more': {'typed': typed, 'below': below, 'macros': macros, 'cut': cut, 'cells': cells, 'beside': beside,
             'one beside': one_beside, 'under': under, 'sort': sorted_by_other, 'sheet row': sheet_row},
    'stay': {'in Default': stays(False, 'A4:A6', '1 7 - -', '1 2 4 6 7 8 - -'), 'in a view': stays(True, 'A4:A6', '1 7 - -', '1 2 4 6 7 8 - -'),
             'the last one that shows': stays(False, 'A8:A9', '1 3 5 -', '1 2 3 4 5 6 8 -'),
             'all that show': stays(True, 'A2:A9', '- - - -', '2 4 6 8 - - - -'), 'two people': stays_for_two, 'hidden in Default': back_in_default,
             'cleared in between': between('x', lambda b: b.at('A2', CLEAR), '1 2 4 6 7 8', '1 2 3 4 5 6 7 8'),
             'changed in between': between('y', lambda b: b.only('C1', 'x'), '2 4 6 8', '2 4 6 8'), 'by hand': by_hand, 'total': total, 'pointed': pointed,
             'named': named},
    'left': {'buttons off and on': buttons, 'a filter for a view that is gone': gone_view(False), 'a filter cleared in a view that is gone': gone_view(True),
             'a range over the table, keys': over('keys'), 'a range over the table, mouse': over('mouse')},
    'rows': {'a hidden row chosen': unsent, 'no filter': no_filter, "B's words sent first": crossing('B', False), "A's deletion sent first": crossing('A', False),
             **({} if PUTS_BACK else {"B's words sent first, undo": crossing('B', True), "A's deletion sent first, undo": crossing('A', True)})},
    'blocks': {'two blocks of columns deleted, word first': blocks(on('E1,G1', COLUMNS), 'F H', 'J5', 'H5', 'B'),
               'two blocks of columns deleted, step first': blocks(on('E1,G1', COLUMNS), 'F H', 'J5', 'H5', 'A'),
               'two blocks of rows deleted, word first': blocks(on('E11,E13', ENTIRE), 'E F G H r12 r14', 'F16', 'F14', 'B'),
               'two blocks of rows deleted, step first': blocks(on('E11,E13', ENTIRE), 'E F G H r12 r14', 'F16', 'F14', 'A'),
               'rows deleted by a macro, word first': blocks(lambda a: a.js(MACRO % "s.GetRange('A11:XFD12').Delete('up')"), 'E F G H r13 r14', 'F16', 'F14', 'B'),
               'rows deleted by a macro, step first': blocks(lambda a: a.js(MACRO % "s.GetRange('A11:XFD12').Delete('up')"), 'E F G H r13 r14', 'F16', 'F14', 'A'),
               'rows put in by a macro, word first': blocks(lambda a: a.js(MACRO % "s.GetRange('A11:XFD12').Insert('down')"), '', 'F16', 'F18', 'B'),
               'one block of rows put in, word first': blocks(on('E11:E12', ROW), '', 'F16', 'F18', 'B'),
               'a table row deleted, a word under it on its way': blocks(on('A4', DELETE), '', 'B12', '', 'B'),
               'all rows of a table deleted, word first': blocks(on('A2:A9', ENTIRE), 'E F G H r11 r12 r13 r14', 'F16', 'F9', 'B'),
               'a colleague typing in the lower of two blocks': busy('E11,E13'), 'a colleague typing in the only block': busy('E13')},
    'near': {'Delete key': near('B4:B6 chosen, Delete key', keys(('B4:B6', 'Delete'))),
             'cut': near('A4:C6 cut, pasted at E12', keys(('A4:C6', 'Control+x'), ('E12', 'Control+v'))),
             'paste over': near('B2:B4 copied (two rows show), pasted over from B6', keys(('B2:B4', 'Control+c'), ('B6', 'Control+v'))),
             'fill down': near('B4:B8 chosen, Ctrl+D', keys(('B4:B8', 'Control+d'))),
             'several rows': near('A4:A6 chosen, Insert > Row Above', lambda a: a.at('A4:A6', ABOVE)),
             'column': near('B4:B6 chosen, Delete > Column', lambda a: a.at('B4:B6', table('asc_delete', 'DeleteOptions.DeleteColumns')))},
    'large': {'large': large},
}


def in_log():
    said = subprocess.run(['docker', 'exec', 'editor', 'cat', '/var/log/onlyoffice/documentserver/docservice/out.log'], capture_output=True, text=True, encoding='utf-8', errors='replace', check=True)
    return said.stdout.count('changesError')


def main(part, ground, names=()):
    wrong, broke, before = {}, {}, in_log()
    for name, steps in PARTS[part].items():
        if names and name not in names:
            continue
        print(f'\n{name}', flush=True)
        wrong[name] = 0

        def ask(what, said, right):
            ok = said == right or right is None
            if not ok and not what.startswith('NOTE'):
                wrong[name] += 1
            print(f"  {'ok   ' if ok else 'WRONG'} {what}: {said}" + ('' if ok else f'   (right: {right})'), flush=True)
        try:
            steps(ask)
        except Exception as e:                            # a step that could not be done is not a proof of anything
            if not wrong[name]:
                broke[name] = f'{type(e).__name__}: {e}'[:900]
            wrong[name] += 1
            print('  WRONG could not go on:', str(e)[:300], flush=True)
        for c in browser.contexts:
            c.close()
        CLOSED.clear()
    print()
    for name, count in wrong.items():                     # one line for each case, for the table over all trials
        print(('WRONG ' if count else 'ok    ') + f'{part}: {name}' + ('\n      ' + json.dumps({'the trial broke': broke[name]}) if name in broke else ''), flush=True)
    failed = [name for name, count in wrong.items() if count]
    if in_log() != before:
        failed.append("the server's log has a changesError")
    failed += refused_so_far()
    print('RESULT', part, 'wrong: ' + '; '.join(failed) if failed else 'all right', flush=True)
    if part in ('near', 'speed', 'formulas', 'crossed', 'crossed-plain'):
        return 0
    return int(bool(failed)) if ground == 'ours' else int(not failed)


if __name__ == '__main__':
    from playwright.sync_api import sync_playwright
    threading.Thread(target=ThreadingHTTPServer(('0.0.0.0', 9000), Host).serve_forever, daemon=True).start()
    with sync_playwright() as play:
        browser = play.chromium.launch()
        sys.exit(main(*sys.argv[1:3], sys.argv[3:]))
