#!/usr/bin/env python3
"""Does a copy of the workbook, on which the editor works out formulas, leave the real one alone? (P61, OFFICE-33) Made-up workbooks, on GitHub only.

    copy_trial.py PART     PART: copies (two people at the same moment), copies-undo (the own Undo with two people, only with our build),
                           typed (a formula typed while somebody else deletes the cells it looks at; ONLYOFFICE's own fault, not repaired by us),
                           renamed (a table's heading renamed while somebody else puts a row or a column in before the table)

A table "Data" of eight records, and formulas under it, outside its rows and columns, that use its name. After each step: what the formulas show for
both, a formula typed newly, the range behind the table's name, where two comments stand, and the saved file.
"""
import io
import sys
import threading
from http.server import ThreadingHTTPServer

import openpyxl
from openpyxl.comments import Comment
from openpyxl.workbook.defined_name import DefinedName

import follow_trial as t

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
    slow, held = False, ()

    def line(self, page):
        server = page.connect_to_server()
        server.on_message(page.send)

        def said(message):
            if self.slow and isinstance(message, str) and '"isSaveLock"' in message:
                self.held = [*self.held, lambda: server.send(message)]
            else:
                server.send(message)
        page.on_message(said)

    def arrive(self):
        self.slow, held, self.held = False, self.held, ()
        for say in held:
            say()
        self.p.wait_for_timeout(8000)
        return len(held)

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


def renamed(what, first):
    """B gives the table's last heading another word while A puts a whole row above the table, or a whole column left of it. first: whose change the server
    gets first, the other's page has it before its own is on its way; None: one after the other. Is it the same column for both, and in the file?"""
    def steps(ask):
        a, b = open_book()
        heading, formula, free = ('C2', 'H22', 'L25') if what == 'row' else ('D1', 'I21', 'M25')
        put = t.ROW if what == 'row' else '()=>{Asc.editor.asc_insertCells(Asc.c_oAscInsertOptions.InsertColumns)}'
        late = {'word': a, what: b}.get(first)
        if late:
            late.slow = True
        for x in ((a, b) if late is a else (b, a)):              # the late one first: its change is made before the other's is there
            a.at('A1', put) if x is a else b.type('C1', 'City')
            if not late:
                a.p.wait_for_timeout(5000)
        a.p.wait_for_timeout(6000)
        if late:
            ask('it was on its way', late.arrive() > 0, True)
        for who, x in (('A', a), ('B', b)):
            ask(f'the heading: {who}', x.shows([heading]), 'City')
            ask(f'the formula that names the column: {who}', x.texts([formula]), ['=COUNTA(Data[City])'])
            ask(f'what it shows: {who}', x.shows([formula]), '8')
        a.type(free, '=COUNTA(Data[City])+100')
        a.p.wait_for_timeout(4000)
        for who, x in (('A', a), ('B', b)):
            ask(f'one typed now by A: {who}', x.shows([free]), '108')
        t.saved()
        with_values, with_texts = (openpyxl.load_workbook(io.BytesIO(t.FILE['data']), data_only=only).worksheets[0] for only in (True, False))
        data = with_texts.tables['Data']
        ask('saved: the table', data.ref, 'A2:C10' if what == 'row' else 'B1:D9')
        ask('saved: the columns of the table', [c.name for c in data.tableColumns], ['No', 'Name', 'City'])
        ask('saved: the headings in the cells', [c.value for c in with_texts[data.ref][0]], ['No', 'Name', 'City'])
        ask('saved: the formulas', [with_texts[c].value for c in (formula, free)], ['=COUNTA(Data[City])', '=COUNTA(Data[City])+100'])
        ask('saved: what they show', [str(with_values[c].value) for c in (formula, free)], ['8', '108'])
    return steps


t.PARTS.update({
    'renamed': {f"a heading renamed, a {what} put in before the table: {words}": renamed(what, first) for what in ('row', 'column')
                for first, words in ((None, 'one after the other'), (what, f'at once, the {what} arrives first'), ('word', 'at once, the word arrives first'))},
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
