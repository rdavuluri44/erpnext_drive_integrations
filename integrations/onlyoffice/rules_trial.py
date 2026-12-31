#!/usr/bin/env python3
"""Two rules of our own, tried in the real editor (P61, register OFFICE-11 and 14). Made-up workbook, on GitHub only (`editor-source-trial.yml`).

    rules_trial.py rules    a typed date shows as 22-Dec-26 in India's region; "Auto fit row height" counts every line of a merged, wrapped text
"""
import io
import sys

import openpyxl
from openpyxl.styles import Alignment

import filter_trial as t

LONG = 'This made-up sentence is long enough to need several lines in the merged cells it stands in. ' * 3 + 'The end.'      # no space at the end: our page would ask about it


def book():
    b = openpyxl.Workbook()
    b.active.title = 'Main'
    s = b.create_sheet('Sheet1')
    s['A1'] = 'head'
    for row, text in ((4, LONG), (6, 'short')):
        s.merge_cells(f'B{row}:G{row}')
        s[f'B{row}'], s[f'B{row}'].alignment = text, Alignment(wrap_text=True, vertical='top')
    b.active = 1
    raw = io.BytesIO()
    b.save(raw)
    return raw.getvalue()


def file(v):
    """The workbook as the server saved it after the visit."""
    v.saved()
    return t.SAVES[v.ident][-1]


def dates(browser, name):
    v, said = t.Visit(browser, book()), {}
    for row, typed in enumerate(('22-12-26', '22/12/2026', '2026-12-22', '05-01-27', '22-Dec-26'), 10):
        v.write(f'A{row}', typed)
        said[typed] = v.js('(c)=>Asc.editor.getJsApi().GetActiveSheet().GetRange(c).GetText()', f'A{row}')
    v.write('A20', '=ISNUMBER(A10)')
    said['a date'] = str(v.value('A20')).upper()
    v.picture(name)
    said['saved as'] = str(openpyxl.load_workbook(io.BytesIO(file(v)))['Sheet1']['A13'].value)[:10]
    return said


def heights(browser, name):
    def tall():
        said = []
        for cell in ('A1', 'A4', 'A6'):          # as drawn; the macro's GetRowHeight knows only a height that was set
            v.go(cell)
            said.append(round(v.js('()=>Asc.editor.asc_getRowHeight()')))
        return said
    v = t.Visit(browser, book())
    v.go('A4:A6')
    v.js('()=>{Asc.editor.asc_autoFitRowHeight()}', wait=3)
    said = {'fitted': tall()}
    v.js('()=>{Asc.editor.asc_Undo()}', wait=3)
    said['undone'] = tall()
    v.js('()=>{Asc.editor.asc_Redo()}', wait=3)
    said['done again'] = tall()
    v.picture(name)
    v.write('A1', 'changed')
    v = t.Visit(browser, file(v))
    said['opened again'], said['errors'] = tall(), v.errors
    v.page.close()
    return said


CASES = {'rules': {
    'a typed date': (dates, lambda s: [s[x] for x in list(s)[:5]] == ['22-Dec-26'] * 3 + ['05-Jan-27', '22-Dec-26'] and s['a date'] == 'TRUE'
                     and s['saved as'] == '2027-01-05'),
    'row height of a merged, wrapped text': (heights, lambda s: s['fitted'][1] > 2.5 * s['fitted'][0] and s['fitted'][2] <= s['fitted'][0] + 1 and not s['errors']
                                             and s['done again'] == s['fitted'] == s['opened again'] and s['undone'][1] <= s['undone'][0] + 1)}}

if __name__ == '__main__':
    sys.exit(t.main(sys.argv[1], CASES[sys.argv[1]]))
