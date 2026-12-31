#!/usr/bin/env python3
"""Does a copy of the workbook, on which the editor works out formulas, leave the real one alone? (P61, OFFICE-33) Made-up workbooks, on GitHub only.

    copy_trial.py PART     PART: copies (two people at the same moment), copies-undo (the own Undo with two people, only with our build)

A table "Data" of eight records, and formulas under it, outside its rows and columns, that use its name. After each step: what the formulas show for
both, a formula typed newly, the range behind the table's name, and the saved file.
"""
import io
import sys
import threading
from http.server import ThreadingHTTPServer

import openpyxl
from openpyxl.workbook.defined_name import DefinedName

import follow_trial as t

FORMULAS = {'H20': '=SUM(Data[No])', 'H21': '=COUNTA(Data[Town])', 'H22': '=ROWS(Data)', 'H23': '=SUM(A2:A9)'}
TYPED = {'J20': '=SUM(Data[No])+100', 'J21': '=COUNTA(Data[Town])+100', 'J22': '=ROWS(Data)+100'}
NEW = {'L20': '=ROWS(Data)+200', 'L21': '=SUM(Data[No])+200'}
# what the cells of FORMULAS, TYPED and NEW show, the name's range, the table in the file
WHOLE = ('36 8 8 36', '136 108 108', '208 236', 'Sheet!$A$2:$C$9', 'A1:C9')
LEFT = {'row': ('32 7 7 32', '132 107 107', '207 232', 'Sheet!$A$2:$C$8', 'A1:C8'),
        'last': ('28 7 7 28', '128 107 107', '207 228', 'Sheet!$A$2:$C$8', 'A1:C8'),
        'column': ('36 #REF! 8 36', '136 #REF! 108', '208 236', 'Sheet!$A$2:$B$9', 'A1:B9')}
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


def open_book():
    t.book()
    b = openpyxl.load_workbook(io.BytesIO(t.FILE['data']))
    for cell, formula in FORMULAS.items():
        b.active[cell] = formula
    b.defined_names['Kept'] = DefinedName('Kept', attr_text='Sheet!$A$5')      # the record that goes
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
    print('      saved, their texts:', [with_texts[c].value for c in shown], flush=True)


def at_once(what, first):
    """A deletes while B types; first: whose change the server gets first. The other's page has it before its own change is on its way."""
    def steps(ask):
        a, b = open_book()
        ask('before', a.shows(FORMULAS), WHOLE[0])
        late, cell_and_code = (b if first == 'A' else a), DELETE[what]
        late.slow = True
        if first == 'A':
            for cell, formula in TYPED.items():
                b.type(cell, formula)
            a.at(*cell_and_code)
        else:
            a.at(*cell_and_code)
            for cell, formula in TYPED.items():
                b.type(cell, formula)
        a.p.wait_for_timeout(6000)
        ask('it was on its way', late.arrive() > 0, True)
        look(ask, a, b, LEFT[what])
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
        # a table that got smaller at its end would come back without its last record or column
        ask('the Undo is refused', bool(refused), spoilt or what != 'row')
        look(ask, a, b, LEFT[what] if refused else WHOLE)
    return steps


t.PARTS.update({
    'copies': {'a table row deleted while the other types, the deletion first': at_once('row', 'A'), 'a table row deleted while the other types, the typing first': at_once('row', 'B'),
               'a table column deleted while the other types, the deletion first': at_once('column', 'A'),
               'a table column deleted while the other types, the typing first': at_once('column', 'B')},
    'copies-undo': {'a table row deleted, undo': undone('row', False), 'a table row deleted, undo refused': undone('row', True), 'a table column deleted, undo refused': undone('column', False),
                    "a table's last row deleted, undo refused": undone('last', False)},
})

if __name__ == '__main__':
    from playwright.sync_api import sync_playwright
    threading.Thread(target=ThreadingHTTPServer(('0.0.0.0', 9000), t.Host).serve_forever, daemon=True).start()
    with sync_playwright() as play:
        t.browser = play.chromium.launch()
        sys.exit(t.main(sys.argv[1], 'ours', sys.argv[2:]))
