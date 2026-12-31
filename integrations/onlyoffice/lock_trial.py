#!/usr/bin/env python3
"""Undo asks for the locks of an ordinary step (P61, OFFICE-24). Two people, made-up workbooks, on GitHub only (`editor-source-trial.yml`).

    lock_trial.py locks     one takes a step back while the other's step is on its way: nothing is lost, both pages and the file are the same
    lock_trial.py count     how often is an undo refused, and how long does it take, while a colleague types in the same table? It tells, and judges nothing

Whatever was refused is done again when everything has arrived, as a person would.
"""
import io
import random
import re
import subprocess
import sys
import threading
import time
from http.server import ThreadingHTTPServer

import openpyxl
import undo_trial as U
from openpyxl.formatting.rule import ColorScaleRule, FormulaRule
from openpyxl.styles import PatternFill
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.table import Table
from playwright.sync_api import sync_playwright

TOWNS = {n: [str(n), 'name%d' % n, 'xy'[n % 2]] for n in range(1, 9)}
ROW_ABOVE = "asc_insertCellsInTable('Data',Asc.c_oAscInsertOptions.InsertTableRowAbove)"
RULES = """()=>[0,1].map(i=>(Asc.editor.asc_getCF(Asc.c_oAscSelectionForCFType.worksheet,i)[0]||[]).map(r=>{const s=r.asc_getColorScaleOrDataBarOrIconSetRule();
    return String(r.asc_getLocation()[1])+' '+(s?s.asc_getCFVOs().map(v=>String(v.asc_getVal())).join():String(r.asc_getValue1()))}).sort())"""


class Person(U.Person):
    """`deaf`: what the others change waits on its way to this page; `slow`: this page's own wish to save waits on its way to the server."""
    def __init__(self, who):
        self.deaf, self.late, self.slow, self.held, self.locks = False, [], False, [], 0
        person = self

        class Line:                                       # the line is ours before the page opens
            @staticmethod
            def new_context(**how):
                context = BROWSER.new_context(**how)
                context.route_web_socket(re.compile('.*'), person.line)
                return context
        U.browser = Line
        super().__init__(who)
        self.p.wait_for_timeout(4000)

    def line(self, page):
        server = page.connect_to_server()

        def heard(message):
            if self.deaf and isinstance(message, str) and '"saveChanges"' in message:
                self.late.append(lambda: page.send(message))
            else:
                page.send(message)

        def says(message):
            if isinstance(message, str):
                self.locks += '"getLock"' in message
                super(Person, self).note(message)
            if self.slow and isinstance(message, str) and '"isSaveLock"' in message:
                self.held.append(lambda: server.send(message))
            else:
                server.send(message)
        server.on_message(heard)
        page.on_message(says)

    def note(self, data):
        """Everything is read in `line`."""

    def through(self):
        """What waited goes on."""
        self.deaf = self.slow = False
        waited, self.late, self.held = self.late + self.held, [], []
        for go in waited:
            go()
        self.p.wait_for_timeout(7000)
        return len(waited)

    def grid(self):
        return [row[:6] for row in self.read()[0][:14]]


def records(said, width=6):
    """'1 2 - 3': the rows with the heading, as `grid` gives them."""
    rows = [['No', 'Name', 'Town']] + [TOWNS[int(x)] if x != '-' else ['', '', ''] for x in said.split()]
    return [(r + [''] * width)[:width] for r in rows + [[]] * (14 - len(rows))]


def book(kind):
    b = openpyxl.Workbook()
    a, other = b.active, b.create_sheet('Sheet2')
    a.title = 'Sheet1'
    if kind in ('table', 'plain'):
        a.append(['No', 'Name', 'Town'])
        for n in TOWNS:
            a.append([n] + TOWNS[n][1:])
        if kind == 'table':
            a.add_table(Table(displayName='Data', ref='A1:C9'))
    else:                                                 # rules, a validation and a name that look at other cells, one from another sheet
        for r in range(1, 29):
            a.append(['%s%d' % (c, r) for c in 'abcdef'])
        a['C5'], blue = 'go', PatternFill(bgColor='99CCFF', fill_type='solid')
        b.defined_names['Limit'] = DefinedName('Limit', attr_text='Sheet1!$C$5')
        for where, text in (('F20', '$C$5="go"'), ('F25', 'SUM($C$5:$C$8)>0'), ('F26', 'Limit="go"'), ('B15:B18', '$C15="go"'), ('F12', '$C$13="go"')):
            a.conditional_formatting.add(where, FormulaRule(formula=[text], fill=blue))
        a.conditional_formatting.add('D20:D22', ColorScaleRule(start_type='formula', start_value='$C$7', start_color='FF99CC', end_type='max', end_color='99CCFF'))
        a.add_data_validation(DataValidation(type='list', formula1='$C$5', sqref='F21'))
        if kind == 'two sheets':
            other.conditional_formatting.add('B20', FormulaRule(formula=['Sheet1!$C$12="go"'], fill=blue))
    out = io.BytesIO()
    b.save(out)
    U.FILE.update(data=out.getvalue(), version=U.FILE['version'] + 1, saved=None)


def in_file():
    for _ in range(90):
        if U.FILE['saved']:
            sheet = openpyxl.load_workbook(io.BytesIO(U.FILE['saved'])).worksheets[0]
            return [[str('' if sheet.cell(r, c).value is None else sheet.cell(r, c).value) for c in range(1, 7)] for r in range(1, 15)]
        time.sleep(1)
    raise RuntimeError('nothing was saved')


def crossed(first, kind, step, act, put_in, right, soon):
    """`step`: what B does and then takes back; `act`: what A does at the same moment. `right`: what stands at the end, when both have got their wish."""
    def steps(people, ask, tell):
        book(kind)
        a, b = people(), people('B')
        step(b)
        b.p.wait_for_timeout(5000)
        ask('B has done it: A', a.grid(), put_in)
        b.told()

        def tried():
            """A's step; False when the editor refused it."""
            was = a.grid()
            a.agree()
            act(a)
            a.p.wait_for_timeout(1500)
            a.agree()
            return a.grid() != was
        if first == 'A':
            a.slow = True
            done = tried()
            ask('A has done it before anything is on its way', done, True)
            b.undo()
            b.p.wait_for_timeout(4500)
        else:
            a.deaf = True
            b.undo()
            b.p.wait_for_timeout(2500)
            done = tried()
        back, notice = b.grid() == soon, b.told()
        tell('B: %s; A: %s' % ('taken back' if back else 'refused ' + str(b.said[-1:]), 'done' if done else 'refused'))
        ask('B is told of a refusal, and only then', notice, [] if back else [U.PLAIN])
        a.through()
        b.p.wait_for_timeout(3000)
        if not done:
            ask('A does it again', tried(), True)
            a.p.wait_for_timeout(5000)
        if not back:
            b.undo()
            b.p.wait_for_timeout(6000)
            ask('the second time nothing is refused', b.told(), [])
        for who in (a, b):
            ask('at the end: ' + who.who, who.grid(), right)
        people.close(ask)
        ask('the saved file', in_file(), right)
    return steps


def looked_at(kind, where, code, alone=False):
    """Rules look at cells that move. After the undo everything stands as before, or it is refused and nothing at all has changed."""
    def steps(people, ask, tell):
        book(kind)
        all_ = [people()] + ([] if alone else [people('B')])
        last = all_[-1]

        def state():
            return [(p.read(), p.js(RULES)) for p in all_]
        before = state()
        last.call(where, code)
        last.p.wait_for_timeout(5000)
        after = state()
        ask('something has changed', after != before, True)
        last.told()
        last.undo()
        last.p.wait_for_timeout(5000)
        now, notice = state(), last.told()
        if notice:
            tell('refused %s' % last.said[-1:])
            ask('refused: nothing has changed', now, after)
        else:
            ask('all as before', now, before)
        if alone:
            last.js('()=>{Asc.editor.asc_Redo()}')
            last.p.wait_for_timeout(2000)
            ask('redone', state(), after)
        people.close(ask)
    return steps


def alone(people, ask, tell):
    """One person in the file: nobody is asked for anything."""
    book('table')
    a = people()
    a.call('A4', ROW_ABOVE)
    a.p.wait_for_timeout(3000)
    ask('a row is there', a.grid(), records('1 2 - 3 4 5 6 7 8'))
    a.locks = 0
    a.undo()
    a.p.wait_for_timeout(3000)
    ask('taken back', a.grid(), records('1 2 3 4 5 6 7 8'))
    ask('no lock asked for', a.locks, 0)
    people.close(ask)


def the_cases():
    start, rows = '1 2 3 4 5 6 7 8', lambda p: p.call('6:7', U.insert('insrow'))
    gone = lambda p: p.call('6:7', U.delete('delrow'))

    def above(kind, record):
        """A row put in above a record, wherever that stands on the page just then."""
        def act(p):
            r = 1 + [row[0] for row in p.grid()].index(record)
            p.call('A%d' % r, ROW_ABOVE) if kind == 'table' else p.call('A%d:C%d' % (r, r), U.insert('down'))
        return act
    for kind in ('table', 'plain'):
        for first in 'AB':
            for turn in (1, 2):
                for where, at, right in (('above', '3', '1 2 - 3 4 5 6 7 8'), ('below', '7', '1 2 3 4 5 6 - 7 8')):
                    yield 'two rows taken back, a row %s: %s, %s first, %d' % (where, kind, first, turn), crossed(
                        first, kind, rows, above(kind, at), records('1 2 3 4 - - 5 6 7 8'), records(right), records(start))
            for where, at, right in (('above', '3', '1 2 - 3 4 5 6 7 8'), ('below', '8', '1 2 3 4 5 6 7 - 8')):
                yield 'two deleted rows come back, a row %s: %s, %s first' % (where, kind, first), crossed(
                    first, kind, gone, above(kind, at), records('1 2 3 4 7 8'), records(right), records(start))
    wide = [[r[0], '', '', *r[1:4]] for r in records(start)]
    moved = records(start)
    moved[3] = ['', *moved[3][:5]]
    for first in 'AB':
        yield 'two columns taken back, cells moved right in them: %s first' % first, crossed(
            first, 'plain', lambda p: p.call('B:C', U.insert('inscol')), lambda p: p.call('A4', U.insert('right')), wide, moved, records(start))
    yield 'one person: no lock', alone
    for kind in ('one sheet', 'two sheets'):
        for where, code in (('1:1', U.insert('insrow')), ('2:3', U.delete('delrow')), ('5:5', U.delete('delrow')), ('12:12', U.delete('delrow')), ('15:15', U.delete('delrow'))):
            yield 'rules look at moved cells, %s, %s %s' % (kind, 'put in' if 'nsert' in code else 'deleted', where), looked_at(kind, where, code)
    yield 'rules look at moved cells, one person, undone and redone', looked_at('two sheets', '12:12', U.delete('delrow'), alone=True)


def locks():
    bad = []
    for name, steps in the_cases():
        wrong, told, there = [], [], []

        def ask(what, got, right):
            if got != right:
                wrong.append('%s: %s, right is %s' % (what, str(got)[:700], str(right)[:700]))

        def people(who='A'):
            there.append(Person(who))
            return there[-1]

        def close(ask):
            ask('no error', [e for p in there for e in p.errors], [])
            while there:
                there.pop().close()
        people.close = close
        try:
            steps(people, ask, told.append)
        except U.Stopped as e:
            U.UNKNOWN.append(name)
            print('NOT KNOWN %s: %s' % (name, e), flush=True)
            continue
        except Exception as e:
            wrong.append('the trial broke: %s: %s' % (type(e).__name__, str(e)[:700]))
        finally:
            while there:
                there.pop().close()
        print('%-5s %s' % ('WRONG' if wrong else 'ok', name), flush=True)
        for line in told + wrong:
            print('      ' + line, flush=True)
        if wrong:
            bad.append(name)
    return bad


def count():
    """A types one word after another in the table; B puts something in and takes it back. The same for the step itself, which has always asked for locks."""
    rnd, back = random.Random(5), {}
    book('table')
    a, b = Person('A'), Person('B')
    whole = lambda p: p.read()[0]
    for what, step in (('a table row', lambda: b.call('A5', ROW_ABOVE)), ('a word', lambda: b.type('B3', 'word%d' % rnd.randrange(10**6))), ('a sheet row', lambda: b.call('20:20', U.insert('insrow')))):
        done, undone, times = [], [], []
        for turn in range(20):
            for name, act, into in (('step', step, done), ('undo', b.undo, undone)):
                b.told()
                a.type('C%d' % rnd.choice((3, 4, 8, 9)), 'w%d' % turn)
                a.p.wait_for_timeout(rnd.choice((0, 0, 100, 300, 800)))
                sent, began = len(b.sent), time.time()
                act()
                while len(b.sent) == sent and time.time() - began < 5:      # its change goes out; a word of A is no change of B
                    b.p.wait_for_timeout(50)
                into.append(len(b.sent) > sent)
                if name == 'undo' and into[-1]:
                    times.append(time.time() - began)
                b.agree()
                b.p.wait_for_timeout(1500)
                if name == 'step' and not into[-1]:
                    break                                 # nothing to take back
        a.p.wait_for_timeout(6000)
        same = whole(a) == whole(b)
        times.sort()
        print('%s: done %d of %d, taken back %d of %d, %s s until it was sent (middle, longest), both pages the same: %s; B said %s' % (
            what, sum(done), len(done), sum(undone), len(undone), '%.1f, %.1f' % (times[len(times) // 2], times[-1]) if times else '-', same, sorted(set(b.said))), flush=True)
        back[what] = same
    return ['%s: the pages differ' % k for k, v in back.items() if not v]


if __name__ == '__main__':
    threading.Thread(target=ThreadingHTTPServer(('0.0.0.0', 9000), U.Host).serve_forever, daemon=True).start()
    BROWSER = sync_playwright().start().chromium.launch()
    failed = {'locks': locks, 'count': count}[sys.argv[1]]()
    BROWSER.close()
    log = subprocess.run(['docker', 'exec', 'editor', 'cat', '/var/log/onlyoffice/documentserver/docservice/out.log'], check=True, capture_output=True).stdout
    if b'changesError' in log:
        failed.append("the server's log has a changesError")
    failed += U.refused_so_far()
    says = (['wrong: ' + '; '.join(failed)] if failed else []) + (['not known: ' + '; '.join(U.UNKNOWN)] if U.UNKNOWN else [])
    print('RESULT %s %s' % (sys.argv[1], ' | '.join(says) or 'all right'), flush=True)
    sys.exit(1 if failed else 2 if U.UNKNOWN else 0)
