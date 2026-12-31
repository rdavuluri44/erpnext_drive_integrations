#!/usr/bin/env python3
"""Does a copy of the workbook, on which the editor works out formulas, leave the real one alone? (P61, OFFICE-33) Made-up workbooks, on GitHub only.

    copy_trial.py PART     PART: copies (two people at the same moment), copies-undo (the own Undo with two people, only with our build),
                           typed (a formula typed while somebody else deletes the cells it looks at; ONLYOFFICE's own fault, not repaired by us),
                           renamed (a table's heading or total gets another word while somebody else puts a row or a column in before the table, OFFICE-36),
                           renamed-old (the same, one page with the script of before: OLD_KIT, a folder with its two files), moved (one person: a formula that names a table which has moved, OFFICE-23),
                           headings (has every new, emptied or overwritten heading a word in its cell, with and without a table style? OFFICE-39),
                           headings-text (is every heading a text cell with its column's name: years, months, amounts, formulas, two equal ones; OFFICE-39), counted (two notes)

A table "Data" of eight records, and formulas under it, outside its rows and columns, that use its name. After each step: what the formulas show for
both, a formula typed newly, the range behind the table's name, where two comments stand, and the saved file.
"""
import datetime
import io
import os
import re
import sys
import threading
import zipfile
from http.server import ThreadingHTTPServer

import openpyxl
from openpyxl.comments import Comment
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.filters import AutoFilter
from openpyxl.worksheet.table import Table, TableColumn, TableStyleInfo

import follow_trial as t
from filter_trial import refused_by_excel

FORMULAS = {'H20': '=SUM(Data[No])', 'H21': '=COUNTA(Data[Town])', 'H22': '=ROWS(Data)', 'H23': '=SUM(A2:A9)'}
TYPED = {'J20': '=SUM(Data[No])+100', 'J21': '=COUNTA(Data[Name])+100', 'J22': '=ROWS(Data)+100'}
NEW = {'L20': '=ROWS(Data)+200', 'L21': '=SUM(Data[No])+200'}
# what the cells of FORMULAS, TYPED and NEW show, the name's range, the table in the file, the two comments; one #REF! counts as one word, as in Excel
WHOLE = ('36 8 8 36', '136 108 108', '208 236', 'Sheet!$A$2:$C$9', 'A1:C9', 'B15 E3')
LEFT = {'row': ('32 7 7 32', '132 107 107', '207 232', 'Sheet!$A$2:$C$8', 'A1:C8', 'B14 E3'),
        'last': ('28 7 7 28', '128 107 107', '207 228', 'Sheet!$A$2:$C$8', 'A1:C8', 'B14 E3'),
        'column': ('36 1 8 36', '136 108 108', '208 236', 'Sheet!$A$2:$B$9', 'A1:B9', 'B15 D3')}
PLACES = ('B14', 'B15', 'B16', 'C3', 'D3', 'E3', 'F3')
# typed by B while A deletes: what they show and what they must be for both afterwards
CROSSED = {'J20': '=SUM(A2:A9)+100', 'J21': '=A9+100', 'J22': '=COUNTA(Data[Town])+100'}
MOVED = {'row': ('132 108 107', ['=SUM(A2:A8)+100', '=A8+100', '=COUNTA(Data[Town])+100']),
         'column': ('136 108 101', ['=SUM(A2:A9)+100', '=A9+100', '=COUNTA(#REF!)+100'])}
DELETE = {'row': ('A5', t.DELETE), 'last': ('A9', t.DELETE), 'column': ('C5', t.table('asc_delete', 'DeleteOptions.DeleteColumns'))}
NAME = "()=>{const n=Asc.editor.asc_getDefinedNames(Asc.c_oAscGetDefinedNamesList.All).find(n=>n.asc_getName()==='Data');return n?n.asc_getRef():'no name'}"
NOTICE = "()=>{window.NOTICE=[];Asc.editor.asc_registerCallback('asc_onInputMessage',(title,text)=>{text&&NOTICE.push(text)})}"


class Person(t.Person):
    """slow: this page's own wish to save waits on its way to the server."""
    slow, held, sent, unanswered, answers = False, (), 0, False, ()

    def line(self, page):
        server = page.connect_to_server()

        def heard(message):
            if self.deaf and isinstance(message, str) and '"saveChanges"' in message:
                self.late.append(lambda: page.send(message))
            elif self.unanswered and isinstance(message, str) and '"unSaveLock"' in message:
                self.answers = [*self.answers, lambda: page.send(message)]
            else:
                page.send(message)
        server.on_message(heard)

        def said(message):
            self.sent += isinstance(message, str) and '"saveChanges"' in message
            if self.slow and isinstance(message, str) and '"isSaveLock"' in message:
                self.held = [*self.held, lambda: server.send(message)]
            else:
                server.send(message)
        page.on_message(said)

    def arrive(self, wait=8000):
        self.slow, held, self.held = False, self.held, ()
        for say in held:
            say()
        self.p.wait_for_timeout(wait)
        return len(held)

    def arrive_just_now(self):
        """Back as soon as the change itself has left this page."""
        before = self.sent
        held = self.arrive(0)
        for _ in range(200):
            if self.sent > before:
                break
            self.p.wait_for_timeout(50)
        return held > 0 and self.sent > before

    def answered(self):
        """The server's word that this page's change is saved comes in only now."""
        self.unanswered, held, self.answers = False, self.answers, ()
        for say in held:
            say()
        self.p.wait_for_timeout(6000)
        return len(held)

    def read(self, sheet, cells, how='GetValue'):
        return self.f.evaluate("([n,c,h])=>{const s=Asc.editor.getJsApi().GetSheet(n);return c.map(c=>String(s.GetRange(c)[h]()))}", [sheet, list(cells), how])

    def shows(self, cells):
        return self.f.evaluate("(c)=>{const s=Asc.editor.getJsApi().GetActiveSheet();return c.map(c=>s.GetRange(c).GetValue()).join(' ')}", list(cells))

    def texts(self, cells):
        return self.f.evaluate("(c)=>{const s=Asc.editor.getJsApi().GetActiveSheet();return c.map(c=>s.GetRange(c).GetFormula())}", list(cells))

    def comments(self):
        return self.f.evaluate("(c)=>{const s=Asc.editor.getJsApi().GetActiveSheet();return c.filter(c=>s.GetRange(c).GetComment()).join(' ')}", list(PLACES))


def open_book():
    t.book()
    b = openpyxl.load_workbook(io.BytesIO(t.FILE['data']))
    for cell, formula in FORMULAS.items():
        b.active[cell] = formula
    b.defined_names['Kept'] = DefinedName('Kept', attr_text='Sheet!$A$5')      # the record that goes
    for cell in ('B15', 'E3'):
        b.active[cell].comment = Comment('note', 'Somebody')
    out = io.BytesIO()
    b.save(out)
    t.FILE['data'] = out.getvalue()
    a, b = Person('A'), Person('B')
    t.CLOSED.extend((a, b))
    a.js(NOTICE, wait=200)
    return a, b


def look(ask, a, b, right, typed=True):
    for who, x in (('A', a), ('B', b)):
        ask(f'the formulas with its name: {who}', x.shows(FORMULAS), right[0])
        if typed:
            ask(f"B's formulas: {who}", x.shows(TYPED), right[1])
        ask(f'the range of its name: {who}', x.f.evaluate(NAME), right[3])
        ask(f'where the comments are: {who}', x.comments(), right[5])
    ask('the texts are the same for both', a.texts([*FORMULAS, *TYPED]), b.texts([*FORMULAS, *TYPED]))
    for x, (cell, formula) in zip((a, b), NEW.items()):
        x.type(cell, formula)
    a.p.wait_for_timeout(4000)
    for who, x in (('A', a), ('B', b)):
        ask(f'two formulas typed now: {who}', x.shows(NEW), right[2])
    shown = {**FORMULAS, **(TYPED if typed else {}), **NEW}
    t.saved()
    with_values, with_texts = (openpyxl.load_workbook(io.BytesIO(t.FILE['data']), data_only=only).worksheets[0] for only in (True, False))
    ask('saved: what they show', ' '.join(str(with_values[c].value) for c in shown), ' '.join(right[:3] if typed else (right[0], right[2])))
    ask('saved: the table', with_texts.tables['Data'].ref, right[4])
    # ONLYOFFICE's own: when a table's row or column goes, the file gets the place a comment had before (coords, Serialize.js); with a whole sheet row it is right
    ask('NOTE saved: where the comments are, and where they belong', (' '.join(c for c in PLACES if with_texts[c].comment), right[5]), None)
    print('      saved, their texts:', [with_texts[c].value for c in shown], flush=True)


def at_once(what, first, typed=None):
    """A deletes while B types; first: whose change the server gets first. The other's page has it before its own change is on its way."""
    formulas = typed or TYPED

    def steps(ask):
        a, b = open_book()
        ask('before', a.shows(FORMULAS), WHOLE[0])
        late, cell_and_code = (b if first == 'A' else a), DELETE[what]
        late.slow = True
        if first == 'A':
            for cell, formula in formulas.items():
                b.type(cell, formula)
            a.at(*cell_and_code)
        else:
            a.at(*cell_and_code)
            for cell, formula in formulas.items():
                b.type(cell, formula)
        a.p.wait_for_timeout(6000)
        ask('it was on its way', late.arrive() > 0, True)
        if typed is None:
            return look(ask, a, b, LEFT[what])
        shown, texts = MOVED[what]
        for who, x in (('A', a), ('B', b)):
            ask(f"B's formulas show: {who}", x.shows(typed), shown)
            ask(f"B's formulas: {who}", x.texts(typed), texts)
        t.saved()
        ask("saved: B's formulas", [openpyxl.load_workbook(io.BytesIO(t.FILE['data'])).worksheets[0][c].value for c in typed], texts)
    return steps


def undone(what, spoilt):
    """A's deletion is on both pages, B types; A's Undo. spoilt: B also makes a name after it, and A's deletion took the cell of another name: refused."""
    def steps(ask):
        a, b = open_book()
        a.at(*DELETE[what])
        a.p.wait_for_timeout(4000)
        for cell, formula in TYPED.items():
            b.type(cell, formula)
        if spoilt:
            b.js("()=>{Asc.editor.asc_setDefinedNames(new Asc.asc_CDefName('Other','Sheet!$F$1',null))}")
        a.p.wait_for_timeout(4000)
        ask('after the deletion', a.shows(FORMULAS), LEFT[what][0])
        a.p.bring_to_front()
        a.undo()
        a.p.wait_for_timeout(5000)
        refused = a.f.evaluate('()=>NOTICE')
        ask('NOTE the notice', refused, None)
        # the last row or a column of a table: cells that come back would stand beside it, not in it (OFFICE-24)
        ask('the Undo is refused', bool(refused), spoilt or what != 'row')
        look(ask, a, b, LEFT[what] if refused else WHOLE)
    return steps


def headed(pushed):
    """On the sheet `Sheet` B makes a table of A2:B5, which has no heading row: the editor puts one in, and the cells go down by one. Then A's Undo of emptied
    cells on the sheet `Sums`, whose formulas looked at them: the table is made once more on the copy only. (With the formulas on the same sheet the Undo is
    refused, and nothing is tried on a copy.) pushed: something stands in the row below, and goes down too."""
    def steps(ask):
        book = openpyxl.Workbook()
        s = book.active
        s.title = 'Sheet'
        for r in range(2, 7 if pushed else 6):
            s[f'A{r}'], s[f'B{r}'] = r - 1, 'name%d' % r
        for cell in ('B3', 'A5', *(['A6'] if pushed else [])):
            s[cell].comment = Comment('note', 'Somebody')
        formulas = {'D10': '=Sheet!A2', 'D11': '=SUM(Sheet!A2:A5)', **({'D12': '=Sheet!A6'} if pushed else {})}
        sums = book.create_sheet('Sums')
        for cell, formula in formulas.items():
            sums[cell] = formula
        out = io.BytesIO()
        book.save(out)
        t.FILE.update(data=out.getvalue(), version=t.FILE['version'] + 1)
        a, b = Person('A'), Person('B')
        t.CLOSED.extend((a, b))
        a.js(NOTICE, wait=200)
        a.js('()=>{Asc.editor.asc_showWorksheet(1)}')
        read = lambda x, sheet, cells, how: x.f.evaluate("([n,c,h])=>{const s=Asc.editor.getJsApi().GetSheet(n);return c.map(c=>s.GetRange(c)[h]())}", [sheet, list(cells), how])
        shows = lambda x, sheet, cells: ' '.join(str(v) for v in read(x, sheet, cells, 'GetValue')).strip()
        notes = ('A4', 'A5', 'A6', 'A7', 'A8', 'B3', 'B4', 'B5', 'B6')
        places = lambda x: x.f.evaluate("(c)=>{const s=Asc.editor.getJsApi().GetSheet('Sheet');return c.filter(c=>s.GetRange(c).GetComment()).join(' ')}", list(notes))
        shown, texts, stand = '1 10', ['=Sheet!A3', '=SUM(Sheet!A3:A6)'], 'A6 B4'
        if pushed:
            shown, texts, stand = '1 10 5', [*texts, '=Sheet!A7'], 'A6 A7 B4'
        ask('before', (shows(a, 'Sums', formulas), places(a)), (shown, 'A5 A6 B3' if pushed else 'A5 B3'))
        a.at('D10:D12', '()=>{Asc.editor.asc_emptyCells(Asc.c_oAscCleanOptions.Text)}')
        a.p.wait_for_timeout(4000)
        ask('emptied', shows(b, 'Sums', formulas), '')
        b.at('A2:B5', "()=>{const o=Asc.editor.asc_getAddFormatTableOptions('A2:B5');o.asc_setIsTitle(false);Asc.editor.asc_addAutoFilter('TableStyleMedium2',o)}")
        b.p.wait_for_timeout(4000)
        for who, x in (('A', a), ('B', b)):
            ask(f'the table is made, the cells have gone down: {who}', shows(x, 'Sheet', ['A3', 'A6']), '1 4')
            ask(f'where the comments are: {who}', places(x), stand)
        a.p.bring_to_front()
        a.undo()
        a.p.wait_for_timeout(5000)
        ask('the Undo is made', a.f.evaluate('()=>NOTICE'), [])
        for who, x in (('A', a), ('B', b)):
            ask(f'the formulas are back: {who}', read(x, 'Sums', formulas, 'GetFormula'), texts)
            ask(f'what they show: {who}', shows(x, 'Sums', formulas), shown)
            ask(f'where the comments are, after the Undo: {who}', places(x), stand)
        t.saved()
        saved = openpyxl.load_workbook(io.BytesIO(t.FILE['data']))
        s = saved['Sheet']
        ask('saved: the formulas', [saved['Sums'][c].value for c in formulas], texts)
        ask('saved: the table', [x.ref.replace('$', '') for x in s.tables.values()], ['A2:B6'])
        ask('NOTE saved: where the comments are, and where they belong', (' '.join(c for c in notes if s[c].comment), stand), None)
    return steps


def listed(spelled=None, beside=False, apart=False, style=None, words=('No', 'Name', 'Town'), over=None, form=None):
    """A table with a free column and free rows before it, and a total row. spelled: what the file says about its heading row; nothing, as Excel does it.
    beside: a second table, `Other`, begins in the very next column. apart: the formula stands on a sheet of its own, `Sums`.
    style: the table's own; None: the file names none at all, as other programs write it. words: the columns' names. over: cells that hold something else in the file already. form: the number format of the last heading."""
    book = openpyxl.Workbook()
    s = book.active
    s.title = 'Sheet'
    rows = [list(words)] + [[n, 'name%d' % n, 'xy'[n % 2]] for n in range(1, 9)] + [['Total', None, None]]
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            s.cell(r + 4, c + 2, value)
    table = Table(displayName='Data', ref='B4:D13', totalsRowCount=1, headerRowCount=spelled)
    table.autoFilter = AutoFilter(ref='B4:D12')
    table.tableColumns = [TableColumn(id=n + 1, name=name, **({} if n else {'totalsRowLabel': 'Total'})) for n, name in enumerate(rows[0])]
    table.tableStyleInfo = style
    s.add_table(table)
    for cell, value in (over or {}).items():
        s[cell] = value
    if form:
        s['D4'].number_format = form
    if apart:
        book.create_sheet('Sums')['A1'] = '=COUNTA(Data[Town])'
    else:
        s['H20'] = '=COUNTA(Data[Town])'
    if beside:
        for r, row in enumerate([['Nr', 'Word', 'Place']] + [[n, 'word%d' % n, 'place%d' % n] for n in range(1, 9)]):
            for c, value in enumerate(row):
                s.cell(r + 4, c + 5, value)
        other = Table(displayName='Other', ref='E4:G12', headerRowCount=None)
        other.autoFilter = AutoFilter(ref='E4:G12')
        other.tableColumns = [TableColumn(id=n + 1, name=name) for n, name in enumerate(('Nr', 'Word', 'Place'))]
        s.add_table(other)
        s['H21'] = '=COUNTA(Other[Nr])'
    out = io.BytesIO()
    book.save(out)
    t.FILE.update(data=out.getvalue(), version=t.FILE['version'] + 1)


def renamed(change, what, first, old=None):
    """B gives the table's last heading, or its total, another word while A puts a whole row above the table, or a whole column left of it. first: whose change
    the server gets first, the other's page has it before its own is on its way. Is it the same column for both, and in the file? old: whose page runs the
    script of before (OLD_KIT), the other's and the server's is the one that is tried."""
    def steps(ask):
        listed()
        kits = {who: os.environ['OLD_KIT'] if who == old else None for who in 'AB'}
        a, b = (Person(who, kits[who]) for who in 'AB')
        t.CLOSED.extend((a, b))
        if old:
            ask('the page of ' + old + ' runs the script of before', sorted(set((a if old == 'A' else b).given)), ['sdk-all-min.js', 'sdk-all.js'])
        heading, total, formula, free, ref = ('D5', 'D14', 'H21', 'H25', 'B5:D14') if what == 'row' else ('E4', 'E13', 'I20', 'I25', 'C4:E13')
        put = t.ROW if what == 'row' else '()=>{Asc.editor.asc_insertCells(Asc.c_oAscInsertOptions.InsertColumns)}'
        name = 'City' if change == 'heading' else 'Town'
        late = a if first == 'word' else b
        late.slow = True
        for x in ((a, b) if late is a else (b, a)):              # the late one first: its change is made before the other's is there
            a.at('A1', put) if x is a else b.type(*(('D4', 'City') if change == 'heading' else ('D13', 'All')))
        a.p.wait_for_timeout(6000)
        ask('it was on its way', late.arrive() > 0, True)
        words = ' '.join((name, '' if change == 'heading' else 'All')).strip()
        for who, x in (('A', a), ('B', b)):
            ask(f'the heading and the total: {who}', x.shows([heading, total]).strip(), words)
            ask(f'the formula that names the column: {who}', x.texts([formula]), [f'=COUNTA(Data[{name}])'])
            ask(f'what it shows: {who}', x.shows([formula]), '8')
        a.type(free, f'=COUNTA(Data[{name}])+100')
        a.p.wait_for_timeout(4000)
        for who, x in (('A', a), ('B', b)):
            ask(f'one typed now by A: {who}', x.shows([free]), '108')
        t.saved()
        s = openpyxl.load_workbook(io.BytesIO(t.FILE['data'])).worksheets[0]
        data = s.tables['Data']
        ask('saved: the table', data.ref, ref)
        ask('saved: the columns of the table', [c.name for c in data.tableColumns], ['No', 'Name', name])
        ask('saved: their words in the total row', [c.totalsRowLabel for c in data.tableColumns], ['Total', None, None if change == 'heading' else 'All'])
        ask('saved: the headings in the cells', [c.value for c in s[data.ref][0]], ['No', 'Name', name])
        ask('saved: the total row in the cells', [c.value for c in s[data.ref][-1]], ['Total', None, None if change == 'heading' else 'All'])
        ask('saved: the formulas', [s[c].value for c in (formula, free)], [f'=COUNTA(Data[{name}])', f'=COUNTA(Data[{name}])+100'])
    return steps


COLUMN = '()=>{Asc.editor.asc_insertCells(Asc.c_oAscInsertOptions.InsertColumns)}'


def agreed(ask, a, b, tables, formulas, free, new=None):
    """Both pages and the saved file: tables: name -> (range, headings); formulas: (sheet, cell) -> (text, what it shows); free: the sheet, a free cell and
    the column that a formula typed now by A names; new: the place in `Data` of a column
    whose name the editor finds: the heading's cell has it (Excel does not open the file when that cell is empty, OFFICE-39)."""
    heads = {name: [f'{openpyxl.utils.get_column_letter(c)}{row}' for c in range(first, last + 1)]
             for name, (ref, _) in tables.items() for first, row, last, _ in (openpyxl.utils.range_boundaries(ref),)}
    for who, x in (('A', a), ('B', b)):
        for name, (_, words) in tables.items():
            ask(f'the headings of {name}: {who}', x.read('Sheet', heads[name]), words)
        for (sheet, cell), right in formulas.items():
            ask(f'the formula in {sheet}!{cell}: {who}', (x.read(sheet, [cell], 'GetFormula')[0], x.read(sheet, [cell])[0]), right)
    sheet, cell, column = free
    a.type(cell, f'=COUNTA(Data[{column}])+100')
    a.p.wait_for_timeout(4000)
    for who, x in (('A', a), ('B', b)):
        ask(f'one typed now by A: {who}', x.read(sheet, [cell]), ['108'])
    t.saved()
    if new is not None and os.environ.get('KEEP'):
        open(os.environ['KEEP'], 'wb').write(t.FILE['data'])
    book = openpyxl.load_workbook(io.BytesIO(t.FILE['data']))
    for name, (ref, words) in tables.items():
        one = book['Sheet'].tables[name]
        if name == 'Data' and new is not None:
            own, inside = one.tableColumns[new].name, book['Sheet'][heads[name][new]].value
            ask('saved: the new column has a name of its own', own not in (None, '', 'No', 'Name', 'Town', 'City'), True)
            ask('NOTE saved: its name, and what stands in the cell of its heading', (own, inside), None)
            ask('saved: that cell has the name', inside, own)
            ask('saved: the other columns', [c.name for i, c in enumerate(one.tableColumns) if i != new], [w for i, w in enumerate(words) if i != new])
            ask('saved: the other headings', [book['Sheet'][c].value for i, c in enumerate(heads[name]) if i != new], [w for i, w in enumerate(words) if i != new])
            continue
        ask(f'saved: the range of {name}', one.ref, ref)
        ask(f'saved: the columns of {name}', [c.name for c in one.tableColumns], words)
        ask(f'saved: the headings of {name} in the cells', [book['Sheet'][c].value for c in heads[name]], words)
    texts = {**{at: text for at, (text, _) in formulas.items()}, (sheet, cell): f'=COUNTA(Data[{column}])+100'}
    ask('saved: the formulas', [book[s][c].value for s, c in texts], list(texts.values()))


def at_the_heading(ask, style=None):
    """A puts a whole column in exactly where the heading stands, inside the table; B, who has not heard of it, gives that heading another word. (Not the
    other way round: by the server's code, compareExcelBlock, a column cannot be put in over a cell that a colleague has locked.)"""
    listed(style=style)
    a, b = Person('A'), Person('B')
    t.CLOSED.extend((a, b))
    b.deaf = b.slow = True                                    # slow too: on a real line B's wish to save is never answered before A's column is there
    a.at('D1', COLUMN)
    a.p.wait_for_timeout(3000)
    ask('B has not heard of the column', b.read('Sheet', ['D4', 'E4']), ['Town', ''])
    b.type('D4', 'City')
    ask('the column was on its way', b.hear() > 0, True)
    ask('the word was on its way', b.arrive() > 0, True)
    new = a.read('Sheet', ['D4'])[0]
    ask('the new heading has a word', new != '', True)
    agreed(ask, a, b, {'Data': ('B4:E13', ['No', 'Name', new, 'City'])}, {('Sheet', 'I20'): ('=COUNTA(Data[City])', '8')}, ('Sheet', 'I25', 'City'), new=2)


def side_by_side(ask):
    """The first heading of the second table: one column to the left stands the last heading of the first one."""
    listed(beside=True)
    a, b = Person('A'), Person('B')
    t.CLOSED.extend((a, b))
    b.slow = True
    b.type('E4', 'Key')
    a.at('A1', COLUMN)
    a.p.wait_for_timeout(6000)
    ask('it was on its way', b.arrive() > 0, True)
    agreed(ask, a, b, {'Data': ('C4:E13', ['No', 'Name', 'Town']), 'Other': ('F4:H12', ['Key', 'Word', 'Place'])},
           {('Sheet', 'I20'): ('=COUNTA(Data[Town])', '8'), ('Sheet', 'I21'): ('=COUNTA(Other[Key])', '8')}, ('Sheet', 'I25', 'Town'))


def not_open(ask):
    """Both have gone to another sheet before the column and the word reach the other one."""
    listed(apart=True)
    a, b = Person('A'), Person('B')
    t.CLOSED.extend((a, b))
    b.slow = a.deaf = b.deaf = True
    b.type('D4', 'City')
    a.at('A1', COLUMN)
    for x in (a, b):
        x.p.bring_to_front()
        x.js('()=>{Asc.editor.asc_showWorksheet(1)}')
    ask('both look at the other sheet', [x.f.evaluate('()=>Asc.editor.getJsApi().GetActiveSheet().GetName()') for x in (a, b)], ['Sums', 'Sums'])
    a.p.wait_for_timeout(3000)
    ask('the column was on its way', b.hear() > 0, True)
    ask('the word was on its way', b.arrive() > 0, True)
    ask('and reaches A now', a.hear() > 0, True)
    agreed(ask, a, b, {'Data': ('C4:E13', ['No', 'Name', 'City'])}, {('Sums', 'A1'): ('=COUNTA(Data[City])', '8')}, ('Sums', 'C5', 'City'))


def undone_at_once(ask):
    """B's word is sent after A's column has come in, and B takes it back while the server's answer to it is still on its way (held here): the editor passes
    over an Undo while it saves, in the untouched script as well. The next Undo, after the answer, is made or refused, and it is the same everywhere."""
    listed()
    a, b = Person('A'), Person('B')
    t.CLOSED.extend((a, b))
    b.js(NOTICE, wait=200)
    b.slow = b.unanswered = True
    b.type('D4', 'City')
    a.at('A1', COLUMN)
    a.p.wait_for_timeout(6000)
    b.p.bring_to_front()
    ask('the word has just left', b.arrive_just_now(), True)
    b.undo()
    ask('an answer of the server was held', b.answered() > 0, True)
    ask('nothing is taken back, nothing is said', (b.read('Sheet', ['E4']), a.read('Sheet', ['E4']), b.f.evaluate('()=>NOTICE')), (['City'], ['City'], []))
    b.p.bring_to_front()
    b.undo()
    b.p.wait_for_timeout(8000)
    notice = b.f.evaluate('()=>NOTICE')
    ask('NOTE the notice', notice, None)
    name = 'City' if notice else 'Town'
    agreed(ask, a, b, {'Data': ('C4:E13', ['No', 'Name', name])}, {('Sheet', 'I20'): (f'=COUNTA(Data[{name}])', '8')}, ('Sheet', 'I25', name))


NAMED = {'H21': '=SUM(Data[No])', 'H22': '=COUNTIF(Data[Name],"name3")', 'H23': '=COUNTIF(Data[Town],"y")', 'H24': '=ROWS(Data)'}
plain = lambda texts: [str(x).replace('Data[]', 'Data') for x in texts]          # the editor writes the whole table as Data[], also in the file: the same


def moved(put, chosen, right, down):
    """One person. Formulas name the three columns of a table, and the table goes `right` or `down` by so many. Do they still look at its cells? At once,
    when a number in the table changes, in the saved file, when that is opened again, and when the number changes once more."""
    def steps(ask):
        listed()
        a = Person('A')
        t.CLOSED.append(a)
        for cell, formula in NAMED.items():
            a.type(cell, formula)
        ask('before', a.read('Sheet', NAMED), ['36', '1', '4', '8'])
        a.at(chosen, put)
        at = lambda cell: openpyxl.utils.get_column_letter(openpyxl.utils.column_index_from_string(cell[0]) + right) + str(int(cell[1:]) + down)
        there = [at(cell) for cell in NAMED]
        ask('after it', a.read('Sheet', there), ['36', '1', '4', '8'])
        a.type(at('B5'), '101')
        ask('the first number is 101 now', a.read('Sheet', there), ['136', '1', '4', '8'])
        t.saved()
        file = lambda only: [openpyxl.load_workbook(io.BytesIO(t.FILE['data']), data_only=only)['Sheet'][cell].value for cell in there]
        ask('saved: what they show', [str(x) for x in file(True)], ['136', '1', '4', '8'])
        a = Person('A')
        t.CLOSED.append(a)
        ask('opened again', a.read('Sheet', there), ['136', '1', '4', '8'])
        a.type(at('B5'), '201')
        ask('the first number is 201 now', a.read('Sheet', there), ['236', '1', '4', '8'])
        ask('the formulas', plain(a.read('Sheet', there, 'GetFormula')), list(NAMED.values()))
        t.saved()
        ask('saved: the formulas', plain(file(False)), list(NAMED.values()))
    return steps


def moved_and_back(ask):
    """One person: a column put in before the table. Is the sum right again after an Undo, on the page and in the saved file? After Undo and Redo, does it help to
    open the formula and close it with Enter, or to type it anew?"""
    listed()
    a = Person('A')
    t.CLOSED.append(a)
    a.type('H21', NAMED['H21'])
    ask('before', a.read('Sheet', ['H21']), ['36'])
    a.at('A1', COLUMN)
    ask('the column is in', a.read('Sheet', ['I21']), ['36'])
    a.undo()
    both = lambda x, cell: (x.read('Sheet', [cell], 'GetFormula'), x.read('Sheet', [cell]))
    ask('Undo', both(a, 'H21'), ([NAMED['H21']], ['36']))
    t.saved()
    file = lambda cell: [str(openpyxl.load_workbook(io.BytesIO(t.FILE['data']), data_only=only)['Sheet'][cell].value) for only in (False, True)]
    ask('saved after the Undo', file('H21'), [NAMED['H21'], '36'])
    a = Person('A')
    t.CLOSED.append(a)
    ask('opened again', both(a, 'H21'), ([NAMED['H21']], ['36']))
    a.at('A1', COLUMN)
    ask('the column is in once more', a.read('Sheet', ['I21']), ['36'])
    a.undo()
    ask('Undo once more', both(a, 'H21'), ([NAMED['H21']], ['36']))
    a.redo()
    ask('Redo', both(a, 'I21'), ([NAMED['H21']], ['36']))
    a.go('I21')
    a.p.keyboard.press('F2')
    a.p.wait_for_timeout(1000)
    a.p.keyboard.press('Enter')
    a.p.wait_for_timeout(3000)
    ask('opened with F2 and closed with Enter', both(a, 'I21'), ([NAMED['H21']], ['36']))
    a.type('I21', NAMED['H21'])
    ask('typed anew', both(a, 'I21'), ([NAMED['H21']], ['36']))
    a.type('C5', '101')
    ask('the first number is 101 now', a.read('Sheet', ['I21']), ['136'])
    t.saved()
    ask('saved', file('I21'), [NAMED['H21'], '136'])


def moved_and_renamed(inside):
    """One person: a column put in, then the table's first heading gets another word. inside: the column goes in between, before the ones the formulas name."""
    def steps(ask):
        listed()
        a = Person('A')
        t.CLOSED.append(a)
        for cell, formula in NAMED.items():
            a.type(cell, formula)
        ask('before', a.read('Sheet', NAMED), ['36', '1', '4', '8'])
        a.at('C1' if inside else 'A1', COLUMN)
        a.type('B4' if inside else 'C4', 'Key')
        there, texts = ['I21', 'I22', 'I23', 'I24'], ['=SUM(Data[Key])', *list(NAMED.values())[1:]]
        ask('the formulas', plain(a.read('Sheet', there, 'GetFormula')), texts)
        ask('what they show', a.read('Sheet', there), ['36', '1', '4', '8'])
        t.saved()
        for only, right in ((False, texts), (True, ['36', '1', '4', '8'])):
            s = openpyxl.load_workbook(io.BytesIO(t.FILE['data']), data_only=only)['Sheet']
            ask('saved: ' + ('what they show' if only else 'the formulas'), plain(s[cell].value for cell in there), right)
    return steps


MEDIUM, NAMELESS = TableStyleInfo(name='TableStyleMedium2', showRowStripes=True), TableStyleInfo(showRowStripes=True)
TO_THE_LEFT, TO_THE_RIGHT = (t.table('asc_insert', 'InsertOptions.InsertTableCol' + side) for side in ('Left', 'Right'))
HEADING_ROW = '()=>{for(const on of [false,true])Asc.editor.asc_changeFormatTableInfo("Data",Asc.c_oAscChangeTableStyleInfo.rowHeader,on)}'


def pasted_empty(a):
    for cell, key in (('F2', 'Control+c'), ('D4', 'Control+v')):
        a.go(cell)
        a.p.keyboard.press(key)
        a.p.wait_for_timeout(2500)


def emptied(a):
    a.go('D4')
    a.p.keyboard.press('Delete')
    a.p.wait_for_timeout(2500)


def back_and_again(a):
    a.at('D1', COLUMN)
    a.undo()
    a.redo()


def then_named(before, heading, sheet, cell, table='Data', apart=False):
    """One person: something happens to the table, then the heading Town gets another word. Does the formula still name that column? Page, file, opened again."""
    def steps(ask):
        listed(style=MEDIUM, apart=apart)
        a = Person('A')
        t.CLOSED.append(a)
        before(a)
        a.type(heading, 'City')
        right = ([f'=COUNTA({table}[City])'], ['8'])
        ask('the formula', (a.read(sheet, [cell], 'GetFormula'), a.read(sheet, [cell])), right)
        t.saved()
        ask('saved: the formula and what it shows', tuple([str(openpyxl.load_workbook(io.BytesIO(t.FILE['data']), data_only=only)[sheet][cell].value)] for only in (False, True)), right)
        a = Person('A')
        t.CLOSED.append(a)
        ask('opened again', (a.read(sheet, [cell], 'GetFormula'), a.read(sheet, [cell])), right)
    return steps


def column_undone(a):
    a.at('D1', COLUMN)
    a.undo()


def table_renamed(a):
    a.at('B5', "()=>{Asc.editor.asc_changeDisplayNameTable('Data','List')}")
    a.at('D1', COLUMN)


def shown_at(a):
    return a.f.evaluate("()=>{const x=Asc.editor.getJsApi().GetActiveSheet(),o={};for(const r of ['3','4','5'])for(const c of 'BCDEF')o[c+r]=String(x.GetRange(c+r).GetValue());return o}")


def headings(name, do, columns, blank=False, book=listed, names_right=None, **kind):
    """One person. After it: does every heading of the table have a word, on the page and in the saved file, the one its column has in the table? The file is
    kept, so that Excel itself can be asked. book: writes the made-up workbook; blank: the page may show something else, as an empty heading that
    was so from the beginning. names_right: what the columns must be called in the file."""
    def steps(ask):
        book(**kind)
        a = Person('A')
        t.CLOSED.append(a)
        a.p.bring_to_front()
        for what, said, right in do(a) or ():
            ask(what, said, right)
        page = shown_at(a)
        t.saved()
        if os.environ.get('KEEP_DIR'):
            os.makedirs(os.environ['KEEP_DIR'], exist_ok=True)
            open(os.path.join(os.environ['KEEP_DIR'], re.sub(r'\W+', '-', name) + '.xlsx'), 'wb').write(t.FILE['data'])
        s = openpyxl.load_workbook(io.BytesIO(t.FILE['data']))['Sheet']
        data = next(iter(s.tables.values()))
        names, cells = [c.name.replace('_x000a_', '\n') for c in data.tableColumns], s[data.ref][0]
        ask('NOTE the table in the file, its columns', (data.ref, names), None)
        ask('so many columns', len(names), columns)
        if names_right:
            ask('saved: the columns are called what the headings say', names, names_right)
        ask('saved: the headings in the cells', [c.value for c in cells], names)
        ask(('NOTE ' if blank else '') + 'the headings on the page', [page.get(c.coordinate) for c in cells], names)
        total = [one for row in s.iter_rows() for one in row if str(one.value).startswith('=COUNTA(')]
        ask('saved: the formula beside the table', [one.value for one in total], [f'=COUNTA(Data[{names[-2 if name.endswith("right of the last") else -1]}])' for _ in total])
        values = openpyxl.load_workbook(io.BytesIO(t.FILE['data']), data_only=True)['Sheet']
        ask('saved: what it shows', [str(values[one.coordinate].value) for one in total], ['8' for _ in total])
        with zipfile.ZipFile(io.BytesIO(t.FILE['data'])) as z:
            looked = [re.search(r'sourceName="([^"]*)"', z.read(part).decode())[1] for part in z.namelist() if re.fullmatch(r'xl/slicerCaches/[^/]+\.xml', part)]
        ask('saved: the slicers look at columns that are there', [x for x in looked if x not in names], [])
        if 'slicers' in name:
            ask('saved: the slicers', sorted(looked), sorted(names[1:]))
        ask('saved: Excel can open it', refused_by_excel(t.FILE['data']), '')
    return steps


HEADINGS = {name: headings(name, do, columns, **more) for name, do, columns, more in [
    (f'{what}{", " + word if word else ""}', do, columns, {'style': style})
    for style, word, only in ((None, '', None), (MEDIUM, 'the table has a style', ('D1', 'D5', 'keys')), (NAMELESS, 'the style has no name', ('D1',)))
    for key, what, do, columns in (
        ('B1', 'a sheet column put in before the first heading', lambda a: a.at('B1', COLUMN), 3), ('C1', 'a sheet column put in before the middle heading', lambda a: a.at('C1', COLUMN), 4),
        ('D1', 'a sheet column put in before the last heading', lambda a: a.at('D1', COLUMN), 4), ('B5', 'a table column put in before the first', lambda a: a.at('B5', TO_THE_LEFT), 4),
        ('C5', 'a table column put in before the middle one', lambda a: a.at('C5', TO_THE_LEFT), 4), ('D5', 'a table column put in before the last', lambda a: a.at('D5', TO_THE_LEFT), 4),
        ('D5R', 'a table column put in right of the last', lambda a: a.at('D5', TO_THE_RIGHT), 4), ('keys', 'the last heading emptied with Delete', emptied, 3),
        ('keys', 'an empty cell pasted over the last heading', pasted_empty, 3), ('row', 'the heading row switched off and on', lambda a: a.at('B5', HEADING_ROW), 3),
        ('back', 'a sheet column put in before the last heading, Undo, Redo', back_and_again, 4))
    if only is None or key in only]}
HEADINGS['a file whose last heading is empty already, a word typed elsewhere'] = headings('a file whose last heading is empty already', lambda a: a.type('H2', 'x'), 3, blank=True, over={'D4': None})


def range_of_dates():
    """A list that is no table yet; its headings are a year, a month and an amount, as numbers."""
    book = openpyxl.Workbook()
    s = book.active
    s.title = 'Sheet'
    for r in range(9):
        for c in range(3):
            s.cell(r + 4, c + 2, r * 10 + c)
    for cell, value, form in (('B4', 2024, 'General'), ('C4', datetime.date(2026, 1, 1), 'mmm-yy'), ('D4', 12.5, '0.00')):
        s[cell], s[cell].number_format = value, form
    out = io.BytesIO()
    book.save(out)
    t.FILE.update(data=out.getvalue(), version=t.FILE['version'] + 1)


def made_table(a):
    before = shown_at(a)
    a.p.bring_to_front()
    a.at('B4:D12', "()=>{const e=Asc.editor;e.asc_addAutoFilter('TableStyleMedium2',e.asc_getAddFormatTableOptions())}")
    after = shown_at(a)
    return [('the headings after it became a table', [after[c] for c in ('B4', 'C4', 'D4')], [before[c] for c in ('B4', 'C4', 'D4')])]


def then_a_row(first):
    """A row put in inside the table: does any heading change by it?"""
    def do(a):
        said = first(a) or []
        before = shown_at(a)
        a.at('A6', t.ROW)
        after = shown_at(a)
        return [*said, ('the headings after a row was put in', [after[c] for c in ('B4', 'C4', 'D4')], [before[c] for c in ('B4', 'C4', 'D4')])]
    return do


def pressed(*keys):
    def do(a):
        a.p.bring_to_front()
        a.go('D4')
        for key in keys:
            a.p.keyboard.press(key[1:]) if key[0] == '+' else a.p.keyboard.type(key)
            a.p.wait_for_timeout(500)
        a.p.keyboard.press('Enter')
        a.p.wait_for_timeout(2500)
    return do


def numbers_pasted(a):
    a.type('F2', '2024')
    a.type('G2', '2025')
    for cells, key in (('F2:G2', 'Control+c'), ('C4', 'Control+v')):
        a.go(cells)
        a.p.keyboard.press(key)
        a.p.wait_for_timeout(2500)


def by_macro(second, third):
    """The table's own list does not hear of a macro. Each heading gets the word the other one has, or had."""
    return lambda a: a.js(t.MACRO % f"s.GetRange('C4').SetValue('{second}');s.GetRange('D4').SetValue('{third}')")


WRITTEN = '()=>Asc.editor.asc_nativeGetFile()'


def slicers_in_a_chain(a):
    """The page itself writes the file twice: the same bytes say that the first time has left everything as it was, slicers and formulas too."""
    a.at('B5', "()=>{Asc.editor.asc_insertSlicer(['Name','Town'])}")
    a.p.wait_for_timeout(2000)
    by_macro('Town', 'Village')(a)
    first, second = a.f.evaluate(WRITTEN), a.f.evaluate(WRITTEN)
    return [('the page writes a file', len(first) > 1000, True), ('and once more, byte for byte the same', first == second, True),
            ('its headings', [shown_at(a)[c] for c in ('B4', 'C4', 'D4')], ['No', 'Town', 'Village']), ('its formula', a.read('Sheet', ['H20'], 'GetFormula'), ['=COUNTA(Data[Town])'])]


def write_breaks(ask):
    """A's page stops halfway in writing a file. Is the page as it was, and does A's next change still reach B?"""
    listed(style=MEDIUM)
    a, b = Person('A'), Person('B')
    t.CLOSED.extend((a, b))
    a.js(t.MACRO % "s.GetRange('D4').SetValue(2024)")
    a.p.wait_for_timeout(3000)
    broke = a.f.evaluate("()=>{const some=Array.prototype.some;let n=0;Array.prototype.some=function(){n++;throw new Error('stopped by the trial')};"
                         "try{Asc.editor.asc_nativeGetFile();return 'written'}catch(e){return e.message}finally{Array.prototype.some=some}}")
    ask('the writing was stopped', broke, 'stopped by the trial')
    ask("A's heading", a.read('Sheet', ['D4']), ['2024'])
    ask("A's formula", (a.read('Sheet', ['H20'], 'GetFormula'), a.read('Sheet', ['H20'])), (['=COUNTA(Data[Town])'], ['8']))
    a.type('H2', 'after it')
    a.p.wait_for_timeout(5000)
    ask("B gets A's next word", b.read('Sheet', ['H2', 'D4']), ['after it', '2024'])
    t.saved()
    s = openpyxl.load_workbook(io.BytesIO(t.FILE['data']))['Sheet']
    ask('saved: the word, the heading, the column', (s['H2'].value, s['D4'].value, s.tables['Data'].tableColumns[2].name), ('after it', '2024', '2024'))
    ask('saved: Excel can open it', refused_by_excel(t.FILE['data']), '')


def table_for_two(ask):
    """A makes a list headed by a year, a month and an amount a table; what does B see, and what is there after A's Undo and Redo?"""
    range_of_dates()
    a, b = Person('A'), Person('B')
    t.CLOSED.extend((a, b))
    a.js(NOTICE, wait=200)
    heads = ['B4', 'C4', 'D4']
    before = a.read('Sheet', heads)
    made_table(a)
    a.p.wait_for_timeout(4000)
    for who, x in (('A', a), ('B', b)):
        ask(f'the headings after it became a table: {who}', x.read('Sheet', heads), before)
    a.p.bring_to_front()
    a.undo()
    a.p.wait_for_timeout(5000)
    ask('the Undo is made', a.f.evaluate('()=>NOTICE'), [])
    for who, x in (('A', a), ('B', b)):
        ask(f'after the Undo: {who}', x.read('Sheet', heads), before)
    a.redo()
    a.p.wait_for_timeout(5000)
    for who, x in (('A', a), ('B', b)):
        ask(f'after the Redo: {who}', x.read('Sheet', heads), before)
    t.saved()
    s = openpyxl.load_workbook(io.BytesIO(t.FILE['data']))['Sheet']
    data = next(iter(s.tables.values()))
    ask('saved: the headings and the columns', ([s[c].value for c in heads], [c.name for c in data.tableColumns]), (before, before))
    ask('saved: Excel can open it', refused_by_excel(t.FILE['data']), '')


def month_for_two(ask):
    """A gives a heading the text of a month, B puts a row in: the same heading for both, and in the file?"""
    listed(style=MEDIUM)
    a, b = Person('A'), Person('B')
    t.CLOSED.extend((a, b))
    a.type('D4', 'Jan-26')
    a.p.wait_for_timeout(4000)
    word = a.read('Sheet', ['D4'])
    b.at('A6', t.ROW)
    b.p.wait_for_timeout(6000)
    for who, x in (('A', a), ('B', b)):
        ask(f'the heading: {who}', x.read('Sheet', ['D4']), word)
        ask(f'the formula: {who}', (x.read('Sheet', ['H21'], 'GetFormula'), x.read('Sheet', ['H21'])), ([f'=COUNTA(Data[{word[0]}])'], ['8']))
    t.saved()
    s = openpyxl.load_workbook(io.BytesIO(t.FILE['data']))['Sheet']
    ask('saved: the heading and the column', (s['D4'].value, s.tables['Data'].tableColumns[2].name), (word[0], word[0]))
    ask('saved: Excel can open it', refused_by_excel(t.FILE['data']), '')


TEXTS = {name: headings(name, do, 3, **{'style': MEDIUM, **more}) for name, do, more in [
    *((f'{word} typed over a heading', pressed(word), {}) for word in ('2024', 'Jan-26', '12.50')),
    *((f'{word} typed over a heading, then a row put in', then_a_row(pressed(word)), {}) for word in ('2024', 'Jan-26', '12.50', '5%', '007')),
    ('two numbers pasted over headings', numbers_pasted, {}), ('a formula typed over a heading', pressed('="ab"&"c"'), {}),
    ('a heading in capitals', pressed('TOWN'), {}), ('a heading of two lines', pressed('two', '+Alt+Enter', 'lines'), {}),
    ('a heading with spaces at its end', pressed('City  '), {}), ('a heading like the one beside it', pressed('Name'), {}),
    ('a macro writes a number into a heading', lambda a: a.js(t.MACRO % "s.GetRange('D4').SetValue(2024)"), {}),
    ('a macro writes a word into a heading', lambda a: a.js(t.MACRO % "s.GetRange('D4').SetValue('City')"), {}),
    ('a file whose heading is a number, a word typed elsewhere', lambda a: a.type('H2', 'x'), {'words': ('No', '2024', 'Town'), 'over': {'C4': 2024}}),
    ('a file whose heading has another word than its column, a word typed elsewhere', lambda a: a.type('H2', 'x'), {'words': ('No', 'Person', 'Town'), 'over': {'C4': 'Name'}}),
    ('a heading with a text format of its own, a word typed elsewhere', lambda a: a.type('H2', 'x'),
     {'words': ('No', 'Name', 'City'), 'form': '"Town: "@', 'blank': True, 'names_right': ['No', 'Name', 'City']}),
    ('two headings changed places by a macro', by_macro('Town', 'Name'), {'names_right': ['No', 'Town', 'Name']}),
    ('two slicers, a macro gives the headings other words in a chain', slicers_in_a_chain, {'names_right': ['No', 'Town', 'Village']})]}
TEXTS.update({name: headings(name, do, 3, book=range_of_dates) for name, do in (
    ('a list headed by a year, a month and an amount made a table', made_table),
    ('the same, then a row put in', then_a_row(made_table)))})
TEXTS['a month typed over a heading, a colleague puts a row in'] = month_for_two
TEXTS['the writing of a file stops halfway, then a word typed'] = write_breaks
TEXTS['a list headed by a year, a month and an amount made a table, two people, Undo, Redo'] = table_for_two


def counted(ask):
    """Does the heading count along where the file spells the heading row out (OFFICE-20)?"""
    for spelled in (None, 1):
        listed(spelled)
        a = Person('A')
        t.CLOSED.append(a)
        ask(('' if spelled is None else 'NOTE ') + f'COUNTA of a column of eight, the file says {spelled} about the heading row', a.shows(['H20']), '8')
        a.close()


def new_table(ask):
    """How the range of a table that is made in the editor stands in the saved file; the file is kept."""
    book = openpyxl.Workbook()
    s = book.active
    s.title = 'Sheet'
    for row in [['No', 'Name']] + [[n, 'name%d' % n] for n in range(1, 5)]:
        s.append(row)
    out = io.BytesIO()
    book.save(out)
    t.FILE.update(data=out.getvalue(), version=t.FILE['version'] + 1)
    a = Person('A')
    t.CLOSED.append(a)
    a.at('A1:B5', "()=>{const o=Asc.editor.asc_getAddFormatTableOptions();window.OPTION=o.asc_getRange();Asc.editor.asc_addAutoFilter('TableStyleMedium2',o)}")
    ask('NOTE the range that the window for a new table offers', a.f.evaluate('()=>OPTION'), None)
    t.saved()
    if os.environ.get('KEEP'):
        open(os.environ['KEEP'], 'wb').write(t.FILE['data'])
    said = zipfile.ZipFile(io.BytesIO(t.FILE['data'])).read('xl/tables/table1.xml').decode()
    ask('NOTE its ranges in the file', re.findall(r' ref="([^"]*)"', said), None)
    ask('it is there', [x.ref.replace('$', '') for x in openpyxl.load_workbook(io.BytesIO(t.FILE['data'])).worksheets[0].tables.values()], ['A1:B5'])


t.PARTS.update({
    'renamed': {**{f'a {change} gets another word, a {what} put in before the table, {words} first': renamed(change, what, first) for change in ('heading', 'total')
                for what in ('row', 'column') for first, words in ((what, 'the ' + what), ('word', 'the word'))},
                'a heading gets another word, a column put in exactly there': at_the_heading,
                'a column put in inside the table and undone, then a heading gets another word': then_named(column_undone, 'D4', 'Sheet', 'H20'),
                'the table renamed, a column put in inside it, then a heading gets another word': then_named(table_renamed, 'E4', 'Sheet', 'I20', 'List'),
                'the formula on another sheet, a column put in inside the table, then a heading gets another word': then_named(lambda a: a.at('D1', COLUMN), 'E4', 'Sums', 'A1', apart=True),
                'a heading gets another word, a column put in exactly there, the table has a style': lambda ask: at_the_heading(ask, MEDIUM),
                'two tables side by side, a heading of the second gets another word, a column put in before both': side_by_side,
                'a heading gets another word, a column put in before the table, both look at another sheet': not_open,
                'a heading gets another word, a column put in before the table, undo as soon as the word is sent': undone_at_once},
    'renamed-old': {f'a heading gets another word, a {what} put in before the table and there first, {words}': renamed('heading', what, what, old)
                    for what in ('row', 'column') for old, words in (('A', 'the page that gets the word is on the script of before'),)},
    'moved': {'one column put in before the table': moved(COLUMN, 'A1', 1, 0), 'three columns put in before the table': moved(COLUMN, 'A1:C1', 3, 0),
              'one row put in above the table': moved(t.ROW, 'A1', 0, 1), 'ten rows put in above the table': moved(t.ROW, 'A1:A10', 0, 10),
              'one column put in before the table, Undo, Redo, the formula typed anew': moved_and_back,
              'one column put in before the table, its first heading gets another word': moved_and_renamed(False),
              'one column put in inside the table, its first heading gets another word': moved_and_renamed(True)},
    'headings': HEADINGS,
    'headings-text': TEXTS,
    'counted': {'the heading row spelled out, or not': counted, 'a new table in the saved file': new_table},
    'copies': {'a table row deleted while the other types, the deletion first': at_once('row', 'A'), 'a table row deleted while the other types, the typing first': at_once('row', 'B'),
               'a table column deleted while the other types, the deletion first': at_once('column', 'A'),
               'a table column deleted while the other types, the typing first': at_once('column', 'B')},
    'copies-undo': {'a table row deleted, undo': undone('row', False), 'a table row deleted, undo refused': undone('row', True), 'a table column deleted, undo refused': undone('column', False),
                    'the last table row deleted, undo refused': undone('last', False), 'a table made without a heading row, undo': headed(False),
                    'the same, with something in the row below, undo': headed(True)},
    'typed': {f'a table {what} deleted while the other types formulas that look at it, {words} first': at_once(what, first, CROSSED)
              for what in ('row', 'column') for first, words in (('A', 'the deletion'), ('B', 'the typing'))},
})

if __name__ == '__main__':
    from playwright.sync_api import sync_playwright
    threading.Thread(target=ThreadingHTTPServer(('0.0.0.0', 9000), t.Host).serve_forever, daemon=True).start()
    with sync_playwright() as play:
        t.browser = play.chromium.launch()
        sys.exit(t.main(sys.argv[1], 'ours', sys.argv[2:]))
