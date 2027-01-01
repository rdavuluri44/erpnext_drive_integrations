#!/usr/bin/env python3
"""Undo asks for the locks of an ordinary step (P61, OFFICE-24). Two people, made-up workbooks, on GitHub only (`editor-source-trial.yml`).

    lock_trial.py locks     one takes a step back while the other's step is on its way: nothing is lost, both pages and the file are the same
    lock_trial.py asked     two requests at the same moment, words far from the rows, links, charts, late answers, a lost line, drop-down lists
    lock_trial.py sources   a drop-down list goes on looking at the cells it was made for (OFFICE-30)
    lock_trial.py fault     the server never hears of the undo's request: the named cases must go wrong, or this trial would not see a missing lock
    lock_trial.py count     how often is an undo refused, and how long does it take, while a colleague types in the same table? It tells, and judges nothing

Whatever was refused is done again when everything has arrived, as a person would.
"""
import html
import io
import json
import pathlib
import random
import re
import subprocess
import sys
import threading
import time
import zipfile
from http.server import ThreadingHTTPServer

import openpyxl
import undo_trial as U
from openpyxl.formatting.rule import CellIsRule, ColorScaleRule, FormulaRule
from openpyxl.styles import PatternFill
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.filters import AutoFilter
from openpyxl.worksheet.table import Table
from playwright.sync_api import sync_playwright

TOWNS = {n: [str(n), 'name%d' % n, 'xy'[n % 2]] for n in range(1, 9)}
ROW_ABOVE = "asc_insertCellsInTable('Data',Asc.c_oAscInsertOptions.InsertTableRowAbove)"
RULES = """()=>[0,1].map(i=>(Asc.editor.asc_getCF(Asc.c_oAscSelectionForCFType.worksheet,i)[0]||[]).map(r=>{const s=r.asc_getColorScaleOrDataBarOrIconSetRule();
    return String(r.asc_getLocation()[1])+' '+(s?s.asc_getCFVOs().map(v=>String(v.asc_getVal())).join():String(r.asc_getValue1()))}).sort())"""


LISTS = """()=>{const s=Asc.editor.getJsApi().GetSheets()[0],o=[];for(let r=1;r<=34;r++){let f;try{f=s.GetRange('F'+r).GetValidation().GetFormula1()}catch(e){}
    if(f)o.push(r+' '+f.replace(/^=/,''))}return o}"""
SOURCES = """()=>{const s=Asc.editor.getJsApi().GetSheets()[0],o=[];for(const c of 'DEFGH')for(let r=1;r<=30;r++){let f;try{f=s.GetRange(c+r).GetValidation().GetFormula1()}catch(e){}
    if(f)o.push(c+r+' '+f.replace(/^=/,''))}return o}"""
BLIND = False                                             # the fault: see `fault`


class Person(U.Person):
    """`deaf`: what the others change waits on its way to this page; `slow`: this page's own wish to save waits on its way to the server;
    `asking`: so do its requests for locks."""
    def __init__(self, who):
        self.deaf, self.late, self.slow, self.held, self.locks = False, [], False, [], 0
        self.asking, self.wishes, self.blind, self.blocks, self.user, self.ends = False, [], False, set(), None, None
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
        self.ends = page, server

        def heard(message):
            if isinstance(message, str) and '"getLock"' in message and not self.user:
                locks = json.loads(message[message.index('['):])[1].get('locks') or {}
                self.user = next((x['user'] for x in locks.values() if x and x['block']['guid'] in self.blocks), None)
            if self.deaf and isinstance(message, str) and '"saveChanges"' in message:
                self.late.append(lambda: page.send(message))
            else:
                page.send(message)

        def says(message):
            if isinstance(message, str):
                self.locks += '"getLock"' in message
                super(Person, self).note(message)
                if '"getLock"' in message:
                    blocks = json.loads(message[message.index('['):])[1]['block']
                    self.blocks |= {x['guid'] for x in blocks}
                    if self.blind:                        # granted at once, and the server never hears of it
                        locks = {x['guid']: {'time': 1, 'user': self.user, 'block': x} for x in blocks}
                        page.send('42' + json.dumps(['message', {'type': 'getLock', 'locks': locks}]))
                        return
                    if self.asking:
                        self.wishes.append(lambda: server.send(message))
                        return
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

    def undo(self):
        if BLIND and not self.user:
            raise RuntimeError('the name of this person at the server is not known')
        self.blind = BLIND
        super().undo()
        self.p.wait_for_timeout(300)
        self.blind = False

    def ask(self):
        """Its requests for locks go on to the server."""
        self.asking, waited, self.wishes = False, self.wishes, []
        for go in waited:
            go()
        self.p.wait_for_timeout(20)                       # short: the next one's request has to be there before this one's step is saved
        return len(waited)

    def cut(self):
        """The line is lost, with the request on it."""
        self.asking, self.wishes = False, []
        for end in self.ends:
            end.close()

    def linked(self, where):
        self.go(where)
        return self.js('()=>!!Asc.editor.asc_getCellInfo().asc_getHyperlink()')

    def drawings(self):
        return self.js('()=>Asc.editor.getJsApi().GetActiveSheet().GetAllDrawings().length')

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
        if kind in ('list', 'lists'):
            a.add_data_validation(DataValidation(type='list', formula1='$C$5', sqref='F10:F14' + (' F17' if kind == 'lists' else '')))
            out = io.BytesIO()
            b.save(out)
            return U.FILE.update(data=out.getvalue(), version=U.FILE['version'] + 1, saved=None)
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


def lists_in_file(data):
    """The lists of the first sheet as the file has them: in its own place, or in the part for newer programs, which openpyxl passes over."""
    xml = zipfile.ZipFile(io.BytesIO(data)).read('xl/worksheets/sheet1.xml').decode()
    found = re.findall(r'<(?:x14:)?dataValidation\b.*?</(?:x14:)?dataValidation>', xml, re.S)
    place = lambda x: re.search(r'sqref="([^"]*)"|<xm:sqref>(.*?)</xm:sqref>', x)
    source = lambda x: re.search(r'<(?:x14:)?formula1>(?:<xm:f>)?(.*?)<', x)
    return [((place(x)[1] or place(x)[2]) if place(x) else '?', html.unescape(source(x)[1]) if source(x) else '?') for x in found]


def crossed(first, kind, step, act, put_in, right, soon, stays=False):
    """`step`: what B does and then takes back; `act`: what A does at the same moment. `right`: what stands at the end, when both have got their wish.
    `stays`: A's step moves only some columns of B's lines, so these are not whole any more: B's second try is refused too, and `right` is what stands then."""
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
            was = [who.read() for who in (a, b)]
            b.undo()
            b.p.wait_for_timeout(6000)
            if stays:
                ask('the second time it is said once', b.told(), [U.SOMEONE])
                ask('and nothing changes on either page', [who.read() for who in (a, b)], was)
            else:
                ask('the second time nothing is refused', b.told(), [])
        elif stays:
            ask('B is refused', back, False)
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


def goes_on(who, other, ask, where='E2'):
    """Nobody is stuck: a word of the one arrives at the other."""
    who.type(where, 'more')
    who.p.wait_for_timeout(6000)
    column, row = ord(where[0]) - 65, int(where[1:]) - 1
    ask('a word of %s after it' % who.who, [p.read()[0][row][column] for p in (who, other)], ['more', 'more'])


def together(kind, first):
    """Both ask before the server has heard of either. It gives both their locks; only the one that came first may go on.
    Two undos never ask at the same moment: an undo waits until this page may save, and asks then. Both are taken back, one after the other."""
    def steps(people, ask, tell):
        book('plain')
        a, b = people(), people('B')
        shift = lambda: a.call('A4:C4', U.insert('down'))
        if kind == 'two steps':
            acts = {'A': shift, 'B': lambda: b.call('3:4', U.delete('delrow'))}
            right = {'A': '1 2 - 3 4 5 6 7 8', 'B': '1 4 5 6 7 8'}
        elif kind == 'an undo and a step':
            b.call('6:7', U.insert('insrow'))
            b.p.wait_for_timeout(5000)
            acts, right = {'A': shift, 'B': b.undo}, {'A': '1 2 - 3 4 - - 5 6 7 8', 'B': '1 2 3 4 5 6 7 8'}
        else:
            a.call('4:4', U.insert('insrow'))
            a.p.wait_for_timeout(5000)
            b.call('8:8', U.insert('insrow'))
            b.p.wait_for_timeout(5000)
            acts, right = {'A': a.undo, 'B': b.undo}, dict.fromkeys('AB', '1 2 3 4 5 6 7 8')
        both = {'A': a, 'B': b}
        a.asking = b.asking = True
        for who in 'AB':
            acts[who]()
        a.p.wait_for_timeout(500)
        second = 'B' if first == 'A' else 'A'
        asked = [both[who].ask() > 0 for who in (first, second)]
        ask('who has asked', sum(asked) if kind == 'two undos' else asked, 1 if kind == 'two undos' else [True, True])
        a.p.wait_for_timeout(12000 if kind == 'two undos' else 6000)
        for who in (a, b):
            who.agree()
            ask('%s: %s' % ('both went on' if kind == 'two undos' else 'only %s went on' % first, who.who), who.grid(), records(right[first]))
        goes_on(both[second], both[first], ask)
        goes_on(both[first], both[second], ask, 'F2')
        people.close(ask)
    return steps


def far(where, code, word, at):
    """A word that is not sent yet goes along with rows or columns that an undo puts in or takes out."""
    def steps(people, ask, tell):
        book('plain')
        a, b = people(), people('B')
        before = b.grid()
        b.call(where, code)
        b.p.wait_for_timeout(5000)
        a.slow = True
        a.type(word, 'word')
        a.p.wait_for_timeout(1500)
        b.undo()
        b.p.wait_for_timeout(5000)
        ask('taken back', (b.grid(), b.told()), (before, []))
        ask('the word was waiting', a.through() > 0, True)
        for who in (a, b):
            ask('the word: ' + who.who, ['%s%d' % (chr(65 + c), r + 1) for r, row in enumerate(who.read()[0]) for c, x in enumerate(row) if x == 'word'], [at])
        people.close(ask)
    return steps


def linked(word):
    """B takes a link back while a word of A is on its way: into the same cell, or into another."""
    def steps(people, ask, tell):
        book('plain')
        a, b = people(), people('B')
        b.link('D3')
        b.p.wait_for_timeout(5000)
        ask('a link', [p.linked('D3') for p in (a, b)], [True, True])
        b.told()
        a.slow = True
        a.type(word, 'word')
        a.p.wait_for_timeout(1500)
        b.undo()
        b.p.wait_for_timeout(5000)
        ask('B is told', b.told(), [U.PLAIN] if word == 'D3' else [])
        a.through()
        ask('the link', [p.linked('D3') for p in (a, b)], [word == 'D3'] * 2)
        ask('the word', [p.read()[0][int(word[1:]) - 1][3] for p in (a, b)], ['word'] * 2)
        people.close(ask)
    return steps


CHART = '()=>{Asc.editor.asc_addChartDrawingObject(Asc.editor.asc_getChartSettings())}'
PICTURE = ("()=>{const c=document.createElement('canvas');c.width=c.height=60;const x=c.getContext('2d');x.fillStyle='#c00';x.fillRect(0,0,60,60);"
           "Asc.editor.asc_addImageDrawingObject([c.toDataURL('image/png')])}")
SHAPE = "()=>Asc.editor.asc_addShapeOnSheet('rect')"
PLACES = """()=>Asc.editor.getJsApi().GetActiveSheet().GetAllDrawings().map(d=>[d.GetClassType(),...[d.GetPosX(),d.GetPosY(),d.GetWidth(),d.GetHeight()].map(Math.round)].join(' ')).sort()"""


def drawing(puts, does=None):
    """B puts drawings on the sheet, or then moves them with an arrow key, copies and pastes them, or deletes them; a word of A is on its way, elsewhere. B takes the last step back.
    A drawing that was put in last is chosen; Ctrl+A chooses them all."""
    def steps(people, ask, tell):
        book('plain')
        a, b = people(), people('B')
        look = lambda: [p.js(PLACES) for p in (a, b)]
        counts, last = [look()], None
        for put in puts:
            b.go('A1:A9')
            last = look()
            b.js(put)
            b.p.wait_for_timeout(6000)
            counts.append(look())
        ask('put in', [[len(x) for x in seen] for seen in counts], [[n, n] for n in range(len(puts) + 1)])
        ask('both see the same', *counts[-1])
        before = last
        if does:
            before = look()
            if len(puts) > 1:
                b.p.keyboard.press('Control+a')
                b.p.wait_for_timeout(500)
            for key in does:
                if key in ('copy', 'paste'):
                    b.clip(None, key)
                else:
                    b.p.keyboard.press(key)
                b.p.wait_for_timeout(500)
            b.p.wait_for_timeout(5500)
            after = look()
            ask('the step reached both', after[0], after[1])
            if 'paste' in does:
                ask('they are there twice', len(after[1]), 2 * len(puts))
            else:
                ask('it has changed every one', set(after[1]) & set(before[1]), set())
        b.told()
        a.slow = True
        a.type('E3', 'word')
        b.go('A1')
        b.undo()
        b.p.wait_for_timeout(6000)
        now, said = b.js(PLACES), b.told()
        if said and does and 'paste' in does and len(set(puts)) > 1:
            # a chart and a picture in one paste: a part does not say which of them it belongs to, so it is refused as a whole
            tell('refused %s %s' % (said, b.said[-1:]))
            ask('with the text', said, [U.PLAIN])
            before = after
        else:
            ask('no notice', said, [])
        ask('refused as a whole' if said else 'taken back', now, before[1])
        a.through()
        ask('the word is there, and nothing else has changed', [(p.js(PLACES), p.read()[0][2][4]) for p in (a, b)], [(before[1], 'word')] * 2)
        people.close(ask)
    return steps


def across(where, refused):
    """B puts a cell in, sideways, across cells that a sum adds up. Above the last of them it can be taken out again. At the last one that would cut the sum:
    refused. The sum stays as it is both times."""
    def steps(people, ask, tell):
        book('plain')
        a, b = people(), people('B')
        b.type('E12', '=SUM(A2:A9)')
        b.p.wait_for_timeout(4000)
        look = lambda: [(p.grid(), p.js("()=>Asc.editor.getJsApi().GetSheets()[0].GetRange('E12').GetFormula()")) for p in (a, b)]
        before = look()
        ask('the sum', [x[1] for x in before], ['=SUM(A2:A9)'] * 2)
        b.call(where, U.insert('right'))
        b.p.wait_for_timeout(5000)
        after = look()
        ask('the cell is in', [x[0][int(where[1:]) - 1][:2] for x in after], [['', str(int(where[1:]) - 1)]] * 2)
        b.told()
        b.undo()
        b.p.wait_for_timeout(5000)
        ask('B is told', b.told(), [U.PLAIN] if refused else [])
        ask('nothing has changed' if refused else 'as before', look(), after if refused else before)
        people.close(ask)
    return steps


DAILY = """()=>{const s=Asc.editor.getJsApi().GetSheets()[0],o=[];for(let r=1;r<=34;r++){let f='',m=s.GetRange('A'+r).MergeArea.GetAddress(false,false);
    try{f=s.GetRange('D'+r).GetValidation().GetFormula1()}catch(e){}
    o.push([s.GetRange('A'+r).GetEntireRow().GetHidden()?'hidden':'',m.includes(':')?m:'',f||'',String(s.GetRange('E'+r).GetFormula())].join(' ').trim())}return o}"""


def rules_in_file(data):
    """The coloured rules of the first sheet: cells, kind and formulas. The editor writes them in Excel's newer form (x14) too, which openpyxl leaves out."""
    page = zipfile.ZipFile(io.BytesIO(data)).read('xl/worksheets/sheet1.xml').decode()
    res = []
    for block in re.findall(r'<(?:x14:)?conditionalFormatting\b.*?</(?:x14:)?conditionalFormatting>', page, re.S):
        where = (re.findall(r'<xm:sqref>(.*?)</xm:sqref>', block) or re.findall(r'\bsqref="(.*?)"', block))[0]
        res += [(where, kind, re.findall(r'<(?:formula|xm:f)>(.*?)</', rule, re.S)) for kind, rule in re.findall(r'<(?:x14:)?cfRule\b[^>]*?\btype="(\w+)"[^>]*>(.*?)</(?:x14:)?cfRule>', block, re.S)]
    return sorted(res)


def visible_rows(alone):
    """A table with a filter; B chooses rows 3 to 10 and deletes the ones that show, in one step, while a word of A is on its way. Then B takes it back.
    A coloured rule and another one stand over the table, merged cells, a drop-down list and a sum below it."""
    def steps(people, ask, tell):
        b = openpyxl.Workbook()
        s, blue = b.active, PatternFill(bgColor='99CCFF', fill_type='solid')
        b.create_sheet('Sheet2')
        s.title = 'Sheet1'
        s.append(['No', 'Name', 'Town'])
        for n in range(1, 13):
            s.append([n, 'name%d' % n, None])
            s.row_dimensions[n + 1].hidden = n % 3 == 0
            s.cell(n + 1, 3).value = 'z' if n % 3 == 0 else 'xy'[n % 2]
        s.add_table(Table(displayName='Data', ref='A1:C13'))
        s.tables['Data'].autoFilter = AutoFilter(ref='A1:C13')
        s.tables['Data'].autoFilter.add_filter_column(2, ['x', 'y'])
        s.conditional_formatting.add('A2:A13', CellIsRule(operator='greaterThan', formula=['0'], fill=blue))
        s.conditional_formatting.add('B5:B10', FormulaRule(formula=['TRUE'], fill=blue))
        s['A16'] = 'merged'
        s.merge_cells('A16:B18')
        for r, x in zip((20, 21, 22), ('red', 'green', 'blue')):
            s['B%d' % r] = x
        s.add_data_validation(DataValidation(type='list', formula1='$B$20:$B$22', sqref='D20:D24'))
        s['E26'] = '=SUM(A2:A13)'
        out = io.BytesIO()
        b.save(out)
        U.FILE.update(data=out.getvalue(), version=U.FILE['version'] + 1, saved=None)

        def in_the(data):
            """What the file has: values and formulas, hidden rows, merged cells, rules, lists."""
            s = openpyxl.load_workbook(io.BytesIO(data)).worksheets[0]
            return {'cells': [[str(s.cell(r, c).value if s.cell(r, c).value is not None else '') for c in range(1, 6)] for r in range(1, 31)],
                    'hidden': [r for r in range(1, 35) if s.row_dimensions[r].hidden], 'merged': sorted(str(x) for x in s.merged_cells.ranges), 'lists': sorted(lists_in_file(data)),
                    'rules': rules_in_file(data)}
        started = in_the(out.getvalue())
        a, b = None if alone else people(), people('B')
        pages = [b] if alone else [a, b]
        look = lambda p: ([row[:5] for row in p.read()[0][:30]], p.js(DAILY), p.js(RULES)[0])
        before = look(b)
        ask('filtered', [i + 1 for i, x in enumerate(before[1]) if x.startswith('hidden')], [4, 7, 10, 13])
        if a:
            ask('both see the same', look(a), before)
            a.slow = True
            a.type('G1', 'word')
        b.call('3:10', U.delete('delrow'))
        b.p.wait_for_timeout(5000)
        after = look(b)
        ask('only the rows that show are gone', [row[0] for row in after[0][:8]], ['No', '1', '3', '6', '9', '10', '11', '12'])
        b.told()
        b.undo()
        b.p.wait_for_timeout(5000)
        said = b.told()
        if a:
            a.through()
        now = [look(p) for p in pages]
        if said:
            tell('refused %s %s' % (said, b.said[-1:]))
            ask('with the text', said[0] in (U.PLAIN, U.SOMEONE), True)
        ask('refused as a whole' if said else 'as before', now, [after if said else before] * len(pages))
        if a:
            ask('the word', [p.read()[0][0][6] for p in pages], ['word'] * 2)
        people.close(ask)
        in_file()
        pathlib.Path('out').mkdir(exist_ok=True)
        pathlib.Path('out', 'visible-rows-%s.xlsx' % ('alone' if alone else 'two')).write_bytes(U.FILE['saved'])
        if not said:
            ask('in the file', in_the(U.FILE['saved']), started)
    return steps


def waits(how):
    """The answer comes after 1.5 seconds, or after 5 when the undo has given up; a colleague types before it, and that word waits until the undo is through; or the line is lost."""
    def steps(people, ask, tell):
        book('plain')
        a, b = people(), people('B')
        b.call('6:7', U.insert('insrow'))
        b.p.wait_for_timeout(5000)
        b.told()
        b.asking = True
        b.undo()
        if how == 'a word':
            a.type('E2', 'word')
        b.p.wait_for_timeout({'line': 1000, 'too late': 5000}.get(how, 1500))
        ask('nothing before the answer', b.grid()[5][0], '')
        if how == 'line':
            b.cut()
            b.p.wait_for_timeout(25000)
        else:
            b.ask()
            b.p.wait_for_timeout(5000)
        refused = how not in ('late', 'a word')
        ask('B is told', b.told(), [U.PLAIN] if refused else [])
        ask('the rows', b.grid()[5][0], '' if refused else '5')
        if how == 'a word':
            b.p.wait_for_timeout(4000)
            ask('the word', [p.grid()[1][4] for p in (a, b)], ['word'] * 2)
        goes_on(b, a, ask, 'F2')
        goes_on(a, b, ask, 'F3')
        if how == 'too late':                             # the lock that came after all has gone back
            goes_on(a, b, ask, 'A6')
        elif refused:
            b.undo()
            b.undo()
            b.p.wait_for_timeout(6000)
            ask('taken back in the end', [p.grid()[5][0] for p in (a, b)], ['5', '5'])
        people.close(ask)
        ask('in the file', in_file()[2][5], 'more')
    return steps


def typed(first):
    """Both start to type in the same cell. One keeps the text; the other's editor closes."""
    def steps(people, ask, tell):
        book('plain')
        a, b = people(), people('B')
        both = {'A': a, 'B': b}
        for who in both.values():
            who.go('E2')
            who.asking = True
            who.p.keyboard.type(who.who.lower())
        second = 'B' if first == 'A' else 'A'
        ask('both have asked', [both[who].ask() > 0 for who in (first, second)], [True, True])
        a.p.wait_for_timeout(2000)
        for who in (second, first):
            both[who].p.keyboard.press('Enter')
        a.p.wait_for_timeout(6000)
        ask('the text of the first', [who.grid()[1][4] for who in (a, b)], [first.lower()] * 2)
        goes_on(both[second], both[first], ask, 'F2')
        people.close(ask)
        ask('in the file', in_file()[1][4], first.lower())
    return steps


def three(people, ask, tell):
    """B comes second and presses again before its lock has gone back; the third one is not held up for long."""
    book('plain')
    a, b, c = people(), people('B'), people('C')
    a.asking = b.asking = a.slow = b.slow = True
    a.call('3:3', U.delete('delrow'))
    b.call('3:4', U.delete('delrow'))
    a.p.wait_for_timeout(500)
    ask('both have asked', [a.ask() > 0, b.ask() > 0], [True, True])
    b.p.wait_for_timeout(1500)
    b.agree()
    b.call('3:4', U.delete('delrow'))
    b.p.wait_for_timeout(4000)
    b.agree()
    ask('B has done nothing', b.grid(), records('1 2 3 4 5 6 7 8'))
    a.through()
    for who in (a, c):
        ask('only A went on: ' + who.who, who.grid(), records('1 3 4 5 6 7 8'))
    goes_on(c, a, ask, 'E9')
    b.through()                                           # B takes nothing in while its own wish to save waits
    ask('only A went on: B', [row[:4] for row in b.grid()], records('1 3 4 5 6 7 8', 4))
    ask('B sees what A sees', b.grid(), a.grid())
    goes_on(c, b, ask, 'E3')
    b.call('3:4', U.delete('delrow'))
    b.p.wait_for_timeout(6000)
    for who in (a, b, c):
        ask('B later: ' + who.who, [row[0] for row in who.grid()[:6]], ['No', '1', '5', '6', '7', '8'])
    people.close(ask)


def listed(where, code, kind='list', other=None):
    """A drop-down list goes along with the rows, its source as well; after the undo all is as before. `other`: what A does in between."""
    def steps(people, ask, tell):
        book(kind)
        a, b = people(), people('B')

        def state():
            return [([row[:6] for row in p.read()[0][:30]], p.js(LISTS)) for p in (a, b)]
        before = state()
        ask('the lists of the file', before[0][1], ['%d $C$5' % r for r in (*range(10, 15), *([17] if kind == 'lists' else []))])
        b.call(where, code)
        b.p.wait_for_timeout(5000)
        if other:
            a.call(*other)
            a.p.wait_for_timeout(5000)
        after = state()
        ask('something has changed', after != before, True)
        ask('both see the same', after[0], after[1])
        b.told()
        b.undo()
        b.p.wait_for_timeout(5000)
        now, notice = state(), b.told()
        ask('both see the same after the undo', now[0], now[1])
        if notice:
            tell('refused %s' % b.said[-1:])
            ask('refused: nothing has changed', now, after)
        elif not other:
            ask('all as before', now, before)
        elif other[0] == '2:2':                           # the colleague's row above everything stays
            ask('the lists, one row lower', now[0][1], ['%d $C$6' % r for r in range(11, 16)])
        people.close(ask)
        in_file()
        got = lists_in_file(U.FILE['saved'])
        ask('in the file', sorted('%d %s' % (row[0].row, source) for cells, source in got for part in cells.split() for row in openpyxl.Workbook().active[part + ('' if ':' in part else ':' + part)]), sorted(now[0][1]))
        pathlib.Path('out').mkdir(exist_ok=True)
        pathlib.Path('out', 'list-%s-%s.xlsx' % (re.sub(r'\W', '', where), 'deleted' if 'elete' in code else 'put-in')).write_bytes(U.FILE['saved'])       # for a look in Excel
    return steps


def sourced(text, wanted, moves, both):
    """`text`: what the list in F10:F14 looks at, {r}: the row of each cell, {r-1}: the one above, {r+3}: three below; a move `cut to X`: cut there; `wanted`: its first and last cell and the text after all `moves`. Then undo, and with one person redo; with two the file, opened again."""
    def put(text, r):
        return text.replace('{r-1}', str(r - 1)).replace('{r+3}', str(r + 3)).replace('{r}', str(r))

    def lists(first, last, text):
        return ['%s%d %s' % (first[0], r, put(text, r)) for r in range(int(first[1:]), int(last[1:]) + 1)]

    def steps(people, ask, tell):
        b = openpyxl.Workbook()
        a, other = b.active, b.create_sheet('Sheet2')
        a.title = 'Sheet1'
        for sheet in (a, other):
            for r in range(1, 21):
                sheet.append(['%s%d' % (c, r) for c in 'abcdef'])
        b.defined_names['Places'] = DefinedName('Places', attr_text='Sheet1!$C$5:$C$8')
        a.add_data_validation(DataValidation(type='custom' if set(text) & set('<>') else 'list', formula1=put(text, 10), sqref='F10:F14'))
        out = io.BytesIO()
        b.save(out)
        U.FILE.update(data=out.getvalue(), version=U.FILE['version'] + 1, saved=None)
        all_ = [people()] + ([people('B')] if both else [])
        last, before, after = all_[-1], lists('F10', 'F14', text), lists(*wanted)

        def look(what, right):
            for p in all_:
                ask('%s: %s' % (what, p.who), p.js(SOURCES), right)

        def move():
            for where, code, sheet in moves:
                if code.startswith('cut to '):
                    last.clip(where, 'cut', sheet)
                    last.clip(code[7:], 'paste', sheet)
                else:
                    last.call(where, code, sheet)
                last.p.wait_for_timeout(4000)
        look('at first', before)
        move()
        look('moved', after)
        last.told()
        for _ in moves:
            last.undo()
            last.p.wait_for_timeout(4000)
        ask('no refusal', last.told(), [])
        look('taken back', before)
        if not both:
            for _ in moves:
                last.js('()=>{Asc.editor.asc_Redo()}')
                last.p.wait_for_timeout(1500)
            look('redone', after)
            return people.close(ask)
        move()
        look('moved again', after)
        people.close(ask)
        in_file()
        ask('in the file', lists_in_file(U.FILE['saved']), [(wanted[0] + ':' + wanted[1], put(wanted[2], int(wanted[0][1:])))])
        U.FILE.update(data=U.FILE['saved'], version=U.FILE['version'] + 1, saved=None)
        again = people()
        ask('opened again', again.js(SOURCES), after)
        again.call('1:1', U.insert('insrow'))
        again.p.wait_for_timeout(3000)
        again.undo()
        again.p.wait_for_timeout(3000)
        ask('opened again, a row put in and taken back', again.js(SOURCES), after)
        people.close(ask)
    return steps


def cut_between(where, to, gone, back):
    """B deletes the last row of the list, which looks at $C10; A cuts `where` to `to`; B undoes. `gone`: the text after the cut, for the first cell; `back`: does the undo happen?"""
    def steps(people, ask, tell):
        b = openpyxl.Workbook()
        a = b.active
        a.title = 'Sheet1'
        for r in range(1, 21):
            a.append(['%s%d' % (c, r) for c in 'abcdef'])
        a.add_data_validation(DataValidation(type='list', formula1='$C10', sqref='F10:F14'))
        out = io.BytesIO()
        b.save(out)
        U.FILE.update(data=out.getvalue(), version=U.FILE['version'] + 1, saved=None)
        first, second = both = [people(), people('B')]

        def lists(last, text):
            return ['F%d %s' % (r, text.replace('10', str(r))) for r in range(10, last + 1)]

        def look(what, right):
            for p in both:
                ask('%s: %s' % (what, p.who), p.js(SOURCES), right)
        second.call('14:14', U.delete('delrow'), 0)
        second.p.wait_for_timeout(4000)
        look('the last row deleted', lists(13, '$C10'))
        first.clip(where, 'cut', 0)
        first.clip(to, 'paste', 0)
        first.p.wait_for_timeout(4000)
        look('cut by the other', lists(13, gone))
        second.told()
        second.undo()
        second.p.wait_for_timeout(4000)
        ask('said', second.told(), [] if back else ["Can't undo this. Someone changed it since."])
        look('after the undo', lists(14 if back else 13, gone))
        people.close(ask)
    return steps


# the sheets and the names of the workbook
NAMES = """()=>[[...Array(Asc.editor.asc_getWorksheetsCount()).keys()].map(i=>Asc.editor.asc_getWorksheetName(i)),
    Asc.editor.asc_getDefinedNames(Asc.c_oAscGetDefinedNamesList.All).map(n=>n.asc_getName()+' '+n.asc_getRef())]"""


def meanwhile(step, other, back, source='$C$5:$C$8'):
    """A list in F10:F14; `step`: what B does; `other`: what A does then; B undoes. `back`: does the undo happen? No cell may ever have two lists."""
    def steps(people, ask, tell):
        b = openpyxl.Workbook()
        a = b.active
        a.title = 'Sheet1'
        for r in range(1, 21):
            a.append(['%s%d' % (c, r) for c in 'abcdef'])
        b.defined_names['Places'] = DefinedName('Places', attr_text='Sheet1!$C$5:$C$8')
        a.add_data_validation(DataValidation(type='list', formula1=source, sqref='F10:F14'))
        out = io.BytesIO()
        b.save(out)
        U.FILE.update(data=out.getvalue(), version=U.FILE['version'] + 1, saved=None)
        first, second = both = [people(), people('B')]

        def state():
            return [(p.read()[0], p.js(SOURCES), p.js(NAMES)) for p in both]
        before = state()
        ask('at first', before[0][1], ['F%d %s' % (r, source) for r in range(10, 15)])
        second.call(*step)
        second.p.wait_for_timeout(4000)
        after = state()
        ask('something has changed', after != before, True)
        if other:
            mine = after
            first.call(*other)
            first.p.wait_for_timeout(4000)
            after = state()
            ask('the other has changed something, too', after != mine, True)
        ask('both see the same', after[0], after[1])
        second.told()
        second.undo()
        second.p.wait_for_timeout(4000)
        now = state()
        ask('said', second.told(), [] if back else ["Can't undo this. Someone changed it since."])
        ask('both see the same after the undo', now[0], now[1])
        ask('as it was before' if back else 'nothing has changed', now, before if back else after)
        people.close(ask)
        in_file()
        cells = [cell.coordinate for place, _ in lists_in_file(U.FILE['saved']) for part in place.split() for row in openpyxl.Workbook().active[part + ('' if ':' in part else ':' + part)] for cell in row]
        ask('in the file no cell has two lists', len(cells), len(set(cells)))
    return steps


def looks_on(people, ask, tell):
    """The smallest case: F10:F28 looks at $C23, B puts in row 15 and takes it back, A only has the file open. No cell may look one row higher afterwards."""
    b = openpyxl.Workbook()
    b.active.title = 'Sheet1'
    b.active.add_data_validation(DataValidation(type='list', formula1='$C23', sqref='F10:F28'))
    out = io.BytesIO()
    b.save(out)
    U.FILE.update(data=out.getvalue(), version=U.FILE['version'] + 1, saved=None)
    both = [people(), people('B')]

    def look(what, last):
        for p in both:
            ask('%s: %s' % (what, p.who), p.js(SOURCES), ['F%d $C%d' % (r, r + 13) for r in range(10, last + 1)])
    look('at first', 28)
    both[1].call('15:15', U.insert('insrow'), 0)
    both[1].p.wait_for_timeout(4000)
    look('a row put in', 29)
    both[1].told()
    both[1].undo()
    both[1].p.wait_for_timeout(4000)
    ask('no refusal', both[1].told(), [])
    look('taken back', 28)
    people.close(ask)
    in_file()
    ask('in the file', lists_in_file(U.FILE['saved']), [('F10:F28', '$C23')])


def the_sources():
    source, put_in, gone = '$C$5:$C$8', U.insert('insrow'), U.delete('delrow')
    for both in (False, True):
        for what, text, wanted, moves in (
                ('rows deleted', source, ('F8', 'F12', '$C$3:$C$6'), (('2:3', gone, 0),)),
                ('rows put in', source, ('F12', 'F16', '$C$7:$C$10'), (('2:3', put_in, 0),)),
                ('rows deleted, then a row put in', source, ('F9', 'F13', '$C$4:$C$7'), (('2:3', gone, 0), ('1:1', put_in, 0))),
                ('a column deleted', source, ('E10', 'E14', '$B$5:$B$8'), (('A:A', U.delete('delcol'), 0),)),
                ('a column put in', source, ('G10', 'G14', '$D$5:$D$8'), (('A:A', U.insert('inscol'), 0),)),
                ('all it looks at deleted', source, ('F6', 'F10', '#REF!'), (('5:8', gone, 0),)),
                ('it looks at another sheet, rows deleted here and there', 'Sheet2!' + source, ('F9', 'F13', 'Sheet2!$C$4:$C$7'), (('2:2', gone, 0), ('2:2', gone, 1))),
                ('it looks at a name', 'Places', ('F8', 'F12', 'Places'), (('2:3', gone, 0),)),
                # each cell looks at its own row: what is written is meant for the first cell, and that one goes away
                ('each cell its own row, the first row deleted', '$C{r}', ('F10', 'F13', '$C{r}'), (('10:10', gone, 0),)),
                ('each cell its own row, rows across the first one deleted', '$C{r}', ('F9', 'F11', '$C{r}'), (('9:11', gone, 0),)),
                ('one fixed row, the first row of the list deleted', 'C$5', ('F10', 'F13', 'C$5'), (('10:10', gone, 0),)),
                # four of the five cells it looks at move up
                ('each cell its own row, only the first one looked at deleted', '$C{r}', ('F10', 'F14', '$C{r-1}'), (('C10', U.delete('up'), 0),)),
                # each reference is judged alone
                ('a fixed cell beside its own one, the fixed one deleted', 'F{r}<$A$5', ('F9', 'F13', 'F{r}<#REF!'), (('5:5', gone, 0),)),
                ('one fixed row for all, that row deleted', 'C$5', ('F9', 'F13', '#REF!'), (('5:5', gone, 0),)),
                ('each cell and the one above it, the row above the list deleted', 'F{r}>F{r-1}', ('F9', 'F13', 'F{r}>F{r-1}'), (('9:9', gone, 0),)),
                ('a fixed cell beside its own one, the fixed one cut', 'F{r}<$A$5', ('F10', 'F14', 'F{r}<$H$5'), (('A5', 'cut to H5', 0),)),
                ('each cell its own row, two of the five cells it looks at cut', '$C{r}', ('F10', 'F14', '$C{r}'), (('C10:C11', 'cut to H10', 0),)),
                ('each cell its own row, three of the five cells it looks at cut', '$C{r}', ('F10', 'F14', '$H{r}'), (('C10:C12', 'cut to H10', 0),)),
                ('two references, most of the cells lose only the second one to a cut', '$C{r}>$C{r-1}', ('F10', 'F14', '$C{r}>$H{r-1}'), (('C9:C11', 'cut to H9', 0),)),
                # two of the cells stay and what they look at moves; most go along with it
                ('each cell looks three rows down, a row put in, twice', '$C{r+3}', ('F10', 'F16', '$C{r+3}'), (('12:12', put_in, 0), ('12:12', put_in, 0))),
                # most of the cells lose what they look at, and the text stays as it is: the undo has to bring it back all the same
                ('each cell its own row on another sheet, three of the five deleted there', 'Sheet2!$C{r}', ('F10', 'F14', 'Sheet2!$C{r}'), (('12:14', gone, 1),)),
                ('each cell looks three rows down, three of the five rows deleted', '$C{r+3}', ('F10', 'F14', '$C{r+3}'), (('15:17', gone, 0),)),
                ('each cell its own row, others cut onto three of the five', '$H{r}', ('F10', 'F14', '$H{r}'), (('A10:A12', 'cut to H10', 0),)),
                ('a whole column, the first row deleted', '$C:$C', ('F10', 'F13', '$C:$C'), (('10:10', gone, 0),))):
            yield 'a list and its source, %s: %s' % (what, 'two people' if both else 'one person'), sourced(text, wanted, moves, both)
    yield 'a list and its source, each cell looks 13 rows down, a row put in and taken back while the other looks on', looks_on
    # the undo would put the noted list on cells that have another one by now
    clear = 'asc_emptyCells(Asc.c_oAscCleanOptions.All)'
    theirs = "asc_setDataValidation((v=>(v.asc_setType(Asc.c_oAscEDataValidationType.List),v.asc_setFormula1(new Asc.CDataFormula('=$A$1:$A$3')),v))(Asc.editor.asc_getDataValidationProps()))"
    yield 'a list cleared, the other puts his own there, undo', meanwhile(('F10:F14', clear), ('F10:F14', theirs), False)
    yield 'a list made shorter, the other puts his own on the rest, undo', meanwhile(('F12:F14', clear), ('F12:F14', theirs), False)
    # a sort moves what the cells hold, and neither the list nor what it looks at
    yield 'a list cleared, the other renames the sheet it looks at, undo', meanwhile(('F10:F14', clear), ('A1', "asc_renameWorksheet('Other')"), False, 'Sheet1!$C$5:$C$8')
    rename = "asc_editDefinedNames(new Asc.asc_CDefName('Places','Sheet1!$C$5:$C$8',null),new Asc.asc_CDefName('Towns','Sheet1!$C$5:$C$8',null))"
    yield 'a list cleared, the other renames the name it looks at, undo', meanwhile(('F10:F14', clear), ('A1', rename), False, 'Places')
    yield 'a list in a block that is sorted, two people, undo', meanwhile(('A1:F20', U.SORT), None, True)
    # the first and the last cell keep theirs: they don't speak for the ones between them
    yield 'a list and its source, most of the cells it looks at cut by the other before the undo', cut_between('C11:C13', 'H11', '$H10', False)
    yield 'a list and its source, cells elsewhere cut by the other before the undo', cut_between('A2:A3', 'K2', '$C10', True)


def the_asked():
    for kind in ('two steps', 'an undo and a step', 'two undos'):
        for first in 'AB':
            yield 'asked at the same moment, %s: %s first' % (kind, first), together(kind, first)
    yield 'a word far below, two rows taken back', far('6:7', U.insert('insrow'), 'E25', 'E23')
    yield 'a word far below, two deleted rows come back', far('6:7', U.delete('delrow'), 'E25', 'E27')
    yield 'a word beside, two columns taken back', far('B:C', U.insert('inscol'), 'F20', 'D20')
    yield 'a link taken back, a word on its way into the same cell', linked('D3')
    yield 'a link taken back, a word on its way elsewhere', linked('D9')
    yield 'a chart taken back', drawing([CHART])
    yield 'a picture taken back', drawing([PICTURE])
    yield 'a shape taken back', drawing([SHAPE])
    yield 'a second chart taken back', drawing([CHART, CHART])
    yield 'a chart moved', drawing([CHART], ['ArrowRight'])
    yield 'a chart deleted', drawing([CHART], ['Delete'])
    yield 'a picture deleted', drawing([PICTURE], ['Delete'])
    yield 'two charts moved in one step', drawing([CHART, CHART], ['ArrowRight'])
    yield 'two charts deleted in one step', drawing([CHART, CHART], ['Delete'])
    yield 'a chart and a picture pasted at once', drawing([CHART, PICTURE], ['copy', 'paste'])
    yield 'a cell put in across a sum, above its end', across('A4', False)
    yield 'a cell put in across a sum, at its end', across('A9', True)
    yield 'the visible rows of a filtered table deleted and taken back, one person', visible_rows(True)
    yield 'the visible rows of a filtered table deleted and taken back, while the other types', visible_rows(False)
    yield 'the answer comes after 1.5 seconds', waits('late')
    yield 'the answer comes after 5 seconds', waits('too late')
    for first in 'AB':
        yield 'both type in one cell: %s first' % first, typed(first)
    yield 'three people, the second presses again before its lock is back', three
    yield 'a word comes in before the answer', waits('a word')
    yield 'the line is lost before the answer', waits('line')
    put_in, gone = U.insert('insrow'), U.delete('delrow')
    for what, where, code in (('rows above it put in', '2:3', put_in), ('rows above it deleted', '2:3', gone), ('rows below it put in', '20:21', put_in), ('a row inside it put in', '12:12', put_in),
                              ('its end deleted', '13:16', gone), ('all of it deleted', '9:16', gone)):
        yield 'a drop-down list, ' + what, listed(where, code)
    yield 'a drop-down list in two places, one of them deleted', listed('16:18', gone, 'lists')
    yield 'a drop-down list, a row inside it, a row of the other above', listed('12:12', put_in, other=('2:2', put_in))
    yield 'a drop-down list, a row inside it, deleted by the other with those beside it', listed('12:12', put_in, other=('11:13', gone))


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
    whole = lambda p: p.call('4:4', U.insert('insrow'))
    for kind in ('table', 'plain'):
        for first in 'AB':
            # a row of the table, or cells pushed down: above B's whole rows it moves three of their columns only
            stays = first == 'A'
            for turn in (1, 2):
                for where, at, right in (('above', '3', '1 2 - 3 4 - - 5 6 7 8' if stays else '1 2 - 3 4 5 6 7 8'), ('below', '7', '1 2 3 4 5 6 - 7 8')):
                    yield 'two rows taken back, a row %s: %s, %s first, %d' % (where, kind, first, turn), crossed(
                        first, kind, rows, above(kind, at), records('1 2 3 4 - - 5 6 7 8'), records(right), records(start), stays and where == 'above')
            for where, at, right in (('above', '3', '1 2 - 3 4 7 8' if stays else '1 2 - 3 4 5 6 7 8'), ('below', '8', '1 2 3 4 5 6 7 - 8')):
                yield 'two deleted rows come back, a row %s: %s, %s first' % (where, kind, first), crossed(
                    first, kind, gone, above(kind, at), records('1 2 3 4 7 8'), records(right), records(start), stays and where == 'above')
            yield 'two rows taken back, a whole row above: %s, %s first' % (kind, first), crossed(
                first, kind, rows, whole, records('1 2 3 4 - - 5 6 7 8'), records('1 2 - 3 4 5 6 7 8'), records(start))
            yield 'two deleted rows come back, a whole row above: %s, %s first' % (kind, first), crossed(
                first, kind, gone, whole, records('1 2 3 4 7 8'), records('1 2 - 3 4 5 6 7 8'), records(start))
    wide = [[r[0], '', '', *r[1:4]] for r in records(start)]
    moved = records(start)
    moved[3] = ['', *moved[3][:5]]
    torn = [list(row) for row in wide]
    torn[3] = ['', *wide[3][:5]]
    for first in 'AB':
        yield 'two columns taken back, cells moved right in them: %s first' % first, crossed(
            first, 'plain', lambda p: p.call('B:C', U.insert('inscol')), lambda p: p.call('A4', U.insert('right')), wide, torn if first == 'A' else moved, records(start), first == 'A')
    yield 'one person: no lock', alone
    for kind in ('one sheet', 'two sheets'):
        for where, code in (('1:1', U.insert('insrow')), ('2:3', U.delete('delrow')), ('5:5', U.delete('delrow')), ('12:12', U.delete('delrow')), ('15:15', U.delete('delrow'))):
            yield 'rules look at moved cells, %s, %s %s' % (kind, 'put in' if 'nsert' in code else 'deleted', where), looked_at(kind, where, code)
    yield 'rules look at moved cells, one person, undone and redone', looked_at('two sheets', '12:12', U.delete('delrow'), alone=True)


def fault():
    """Without the undo's request at the server the colleague's step is let through. Where the colleague was first, the page knows the lock already."""
    global BLIND
    BLIND = True
    named = ['two rows taken back, a row above: table, B first, 1', 'two rows taken back, a row above: plain, B first, 1', 'two deleted rows come back, a row above: plain, B first']
    chosen = [(name, steps) for name, steps in the_cases() if name in named]
    red = locks(chosen)
    return ['the trial does not see it: ' + name for name in named if name not in red]


def locks(cases=None):
    bad = []
    for name, steps in cases or the_cases():
        wrong, told, there, noted = [], [], [], []

        def ask(what, got, right):
            if got != right:
                wrong.append('%s: %s, right is %s' % (what, str(got)[:700], str(right)[:700]))

        def people(who='A'):
            there.append(Person(who))
            return there[-1]

        def close(ask):
            ask('no error', [e for p in there for e in p.errors], [])
            noted.extend('the editor of %s noted: %s' % (p.who, x) for p in there for x in p.said)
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
        for line in told + wrong + (noted if wrong else []):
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
    failed = {'locks': locks, 'asked': lambda: locks(the_asked()), 'sources': lambda: locks(the_sources()), 'fault': fault, 'count': count}[sys.argv[1]]()
    BROWSER.close()
    log = subprocess.run(['docker', 'exec', 'editor', 'cat', '/var/log/onlyoffice/documentserver/docservice/out.log'], check=True, capture_output=True).stdout
    if b'changesError' in log and not BLIND:
        failed.append("the server's log has a changesError")
    failed += U.refused_so_far()
    says = (['wrong: ' + '; '.join(failed)] if failed else []) + (['not known: ' + '; '.join(U.UNKNOWN)] if U.UNKNOWN else [])
    print('RESULT %s %s' % (sys.argv[1], ' | '.join(says) or 'all right'), flush=True)
    sys.exit(1 if failed else 2 if U.UNKNOWN else 0)
