#!/usr/bin/env python3
"""Undo with two people in one made-up workbook, in the real editor (P61). GitHub runs it; nothing of ours is reached.

    undo_trial.py cases                 the six cases of ONLYOFFICE/DocumentServer#4044 and two sort cases, one and two people
    undo_trial.py random SEED MINUTES   mixes of both people's steps and undos, compared with what the sheet should be

What the sheet should be: every cell has an identity that travels with it. The steps are kept as "what was done to which
identities"; after an undo they are played again without the undone step. If a later step cannot be played without it, the
only right answer is that nothing changes. An undo may always change nothing: that is counted as refused, by kind of step.
"""
import collections
import io
import itertools
import json
import random
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import openpyxl
from openpyxl.worksheet.table import Table
from playwright.sync_api import sync_playwright

RUN, FILE = 'u%d-' % time.time(), {'data': b'', 'version': 0}
ROWS, COLS, SHEETS = 45, 8, ('Sheet1', 'Sheet2')
PAGE = """<body style="margin:0;height:100vh"><div id="e"></div><script src="http://localhost:8080/web-apps/apps/api/documents/api.js"></script><script>
new DocsAPI.DocEditor("e",{documentType:"cell",width:"100%%",height:"100%%",document:{fileType:"xlsx",key:"%s",title:"book.xlsx",url:"http://files:9000/book.xlsx"},
editorConfig:{callbackUrl:"http://files:9000/save",user:{id:"%s",name:"%s"}},events:{onDocumentReady(){window.ready=1}}})</script>"""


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
        self.reply((PAGE % (RUN + str(FILE['version']), self.path[-1], self.path[-1])).encode(), 'text/html')

    def do_POST(self):
        said = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if said['status'] == 2 and said['key'] == RUN + str(FILE['version']):
            FILE['saved'] = urllib.request.urlopen(said['url']).read()
        self.reply(b'{"error":0}', 'application/json')


def name(r, c):
    return '%s%d' % (chr(65 + c), r + 1)


def book(kind='address', table=False):
    """address: every cell holds its own address, as in #4044; words: the same as sortable words; small: five rows to sort."""
    b = openpyxl.Workbook()
    b.active.title = SHEETS[0]
    b.create_sheet(SHEETS[1])
    if kind == 'small':
        for r in (['No', 'Name', 'Town'], [3, 'cherry', 'x'], [1, 'apple', 'y'], [4, 'date', 'x'], [2, 'banana', 'y']):
            b.active.append(r)
        if table:
            b.active.add_table(Table(displayName='Data', ref='A1:C5'))
    else:
        for s in b:
            for r in range(28):
                s.append(['%s%02d' % (chr(97 + c), r + 1) if kind == 'words' else name(r, c) for c in range(6)])
    out = io.BytesIO()
    b.save(out)
    FILE.update(data=out.getvalue(), version=FILE['version'] + 1, saved=None)


READ = """([rows,cols])=>{const a=Asc.editor.getJsApi(),out=[];for(const s of a.GetSheets()){const g=[];for(let r=0;r<rows;r++){const l=[];
for(let c=0;c<cols;c++)l.push(String(s.GetRange(String.fromCharCode(65+c)+(r+1)).GetValue()));g.push(l)}out.push(g)}return out}"""


class Person:
    def __init__(self, who):
        self.who, self.errors = who, []
        self.p = browser.new_context(viewport={'width': 1500, 'height': 1400}, permissions=['clipboard-read', 'clipboard-write']).new_page()
        self.p.on('pageerror', lambda e: self.errors.append(str(e)[:200]))
        self.p.goto('http://localhost:9000/' + who)
        self.p.wait_for_function('window.ready', timeout=120000)
        self.f = next(f for f in self.p.frames if 'spreadsheeteditor' in f.url)
        self.p.wait_for_timeout(4000)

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

    def keys(self, where, key, sheet=0):
        self.go(where, sheet)
        self.js('()=>{Asc.editor.asc_enableKeyEvents(true)}')      # clipboard keys count only while the sheet has the focus
        self.p.keyboard.press(key)
        self.p.wait_for_timeout(400)

    def drag(self, where, to, sheet=0):
        """The selection pulled by its upper border to another place with Ctrl: a copy."""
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
        self.p.keyboard.down('Control')
        self.p.mouse.down()
        self.p.mouse.move(at(end)[0], at(end)[1] + 4, steps=8)
        self.p.mouse.move(at(end)[0], at(end)[1] + 9, steps=3)
        self.p.wait_for_timeout(200)
        self.p.mouse.up()
        self.p.keyboard.up('Control')

    def undo(self):
        self.js('()=>{Asc.editor.asc_Undo()}')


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


def cases():
    bad = 0

    def case(title, people, steps, right, **kind):
        nonlocal bad
        book(**kind)
        a = Person('A')
        b = Person('B') if people == 2 else None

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
            bad += not good
            print('%-5s %s, %d in the file | differs from the start: %s%s%s' % (
                'right' if good else 'WRONG', title, people, '; '.join(changed[:9]) or 'nothing', '' if same else ' | THE TWO SEE DIFFERENT CELLS',
                ' | errors %s' % a.errors[:2] if a.errors else ''), flush=True)
        except Exception as e:
            bad += 1
            print('BROKE %s, %d: %s' % (title, people, str(e)[:300]), flush=True)
        a.close()
        if b:
            b.close()

    def rows17(a, b, wait):
        a.keys('17:18', 'Control+x')
        a.keys('A29', 'Control+v')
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
        for _ in range(3):
            a.undo()
            wait()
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
    case('6 alone: delete rows, undo, type; B comes; undo three times, type', 1, stale,
         lambda s, e, m: cell(e[0], 'A20') == 'A20' and cell(e[0], 'C25') == 'typed' and cell(e[0], 'B12') == 'by B' and cell(m[0], 'C25') == 'typed')
    for table in (True, False):
        for people in (2, 1):
            case('%s sort, undo' % ('table' if table else 'plain range'), people, small_sort(table), lambda s, e, m: s == e and m != e, kind='small', table=table)
    print('%d wrong' % bad)
    return bad


# ---- the sheet as it should be ------------------------------------------------------------------------------------------

class Conflict(Exception):
    pass


def play(steps, near=()):
    """The sheets after these steps: rows of identities, and what each identity holds. `near`: steps of inserting that keep to the cell before."""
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
            r1, c1 = spot(ids[0][0])
            if any(spot(i) != (r1 + a, c1 + b) for a, l in enumerate(ids) for b, i in enumerate(l)):
                raise Conflict
            return r1, c1, r1 + len(ids) - 1, c1 + len(ids[0]) - 1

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
                    if kind == 'move':
                        g[r1 + k][c1:c2 + 1] = [(n, 'left', k, c) for c in range(c2 - c1 + 1)]
                for k in range(r2 - r1 + 1):
                    if kind == 'move':
                        g[t1 + k][u1:u2 + 1] = carried[k]
                    else:
                        g[t1 + k][u1:u2 + 1] = [(n, 'copy', k, j) for j in range(u2 - u1 + 1)]
                        hold.update({(n, 'copy', k, j): x for j, x in enumerate(d['texts'][k])})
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
        p.keys(area(r1, c1, r2, c2), 'Control+x' if kind == 'move' else 'Control+c', s)
        p.keys(name(t1, u1), 'Control+v', s)
    if kind == 'move' or rnd.random() < .5:
        return (n, kind, s, d), by_keys
    return (n, kind, s, dict(d, drag=True)), lambda p: p.drag(area(r1, c1, r2, c2), name(t1, u1), s)


def without(steps, gone):
    """All sheets that are right without this step; an inserted row beside the undone place may keep to either neighbour."""
    left = [x for x in steps if x[0] != gone]
    loose = [x[0] for x in left if x[1] in ('insrow', 'inscol')][-4:]
    for k in range(len(loose) + 1):
        for near in itertools.combinations(loose, k):
            try:
                yield near, play(left, near)
            except Conflict:
                pass


def random_walk(seed, minutes):
    rnd, count, faults, end = random.Random(seed), collections.Counter(), [], time.time() + minutes * 60
    while time.time() < end:
        book('words')
        people = {w: Person(w) for w in 'AB'}
        steps, stack, by, near, log, n = [], {'A': [], 'B': []}, {}, (), [], 0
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
                    p.undo()
                    got = settle([t for t in texts if t != before], 4 if any(t != before for t in texts) else 2.5)
                    if got[0] == got[1] and got[0] in texts and got[0] != before:
                        near, state = rights[texts.index(got[0])]
                        steps = [x for x in steps if x[0] != gone]
                        count['undone ' + kind] += 1
                    elif got == [before, before] and (not texts or before in texts):
                        count['nothing to undo ' + kind] += 1
                    elif got == [before, before]:
                        count['refused ' + kind] += 1
                        count['  refused %s after %s' % (kind, after)] += 1
                    else:
                        want = texts[0] if texts else before
                        diff = ['%s sees %s!%s %r, not %r' % ('AB'[w], SHEETS[s], name(r, c), got[w][s][r][c], want[s][r][c]) for w in range(2) for s in range(2)
                                for r in range(ROWS) for c in range(COLS) if got[w][s][r][c] != want[s][r][c]]
                        count['WRONG ' + kind] += 1
                        faults.append('seed %d: %s, after %s\n      %s\n      steps: %s' % (seed, log[-1], after, '; '.join(diff[:8]), ' | '.join(log[-14:])))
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
                steps.append(step)
                stack[who].append((n, step[1]))
                count['step ' + step[1]] += 1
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


if __name__ == '__main__':
    threading.Thread(target=ThreadingHTTPServer(('0.0.0.0', 9000), Host).serve_forever, daemon=True).start()
    browser = sync_playwright().start().chromium.launch()
    failed = cases() if sys.argv[1] == 'cases' else random_walk(int(sys.argv[2]), float(sys.argv[3]))
    browser.close()
    sys.exit(bool(failed))
