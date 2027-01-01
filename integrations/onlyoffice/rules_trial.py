#!/usr/bin/env python3
"""Two rules of our own, tried in the real editor (P61, register OFFICE-11 and 14). Made-up workbook, on GitHub only (`editor-source-trial.yml`).

    rules_trial.py rules    a typed date shows as 22-Dec-26 in India's region; "Auto fit row height" counts every line of a merged, wrapped text, and
                          leaves hidden rows, turned text and cells merged over several rows alone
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


TALL = '\n'.join(['line'] * 14)
# Row: what stands in it. `height`: set by hand before, in points. `wants`: the whole text, one line, the tall cell, the format's limit, or as it was.
ROWS = {
    4: {'wants': 'whole'},
    6: {'height': 40, 'wants': 'whole'},                                         # a fixed height that is too small, and one that is too large
    8: {'height': 300, 'wants': 'whole'},
    10: {'hidden': True, 'wants': 'hidden'},
    12: {'hidden': True, 'height': 33, 'wants': 'hidden'},                       # its own command forgets the fixed height of a hidden row too
    14: {'to': 15, 'wants': 'one'},                                              # merged over two rows
    17: {'turn': 45, 'wants': 'one'},
    19: {'turn': 255, 'wants': 'one'},                                           # letters under each other
    21: {'wrap': False, 'wants': 'one'},
    23: {'text': 'short', 'wants': 'one'},
    25: {'beside': TALL, 'wants': 'tall'},                                       # a taller cell in the same row
    27: {'text': '', 'beside': TALL, 'wants': 'tall'},
    29: {'text': '', 'height': 300, 'beside': 'short', 'wants': 'one'},          # a fixed height without such a text: as ONLYOFFICE does it
    31: {'text': LONG * 12, 'wants': 'limit'},
    300: {'wants': 'whole'},                                                     # never on the screen
    302: {'beside': TALL, 'wants': 'seen tall'}}                                 # the editor measures an ordinary cell when it is shown; until then the file has no height


def many_rows():
    b = openpyxl.Workbook()
    b.active.title = 'Main'
    s = b.create_sheet('Sheet1')
    s['A1'] = 'head'
    for row, how in ROWS.items():
        if text := how.get('text', LONG):
            s.merge_cells(f'B{row}:G{how.get("to", row)}')
            s[f'B{row}'], s[f'B{row}'].alignment = text, Alignment(wrap_text=how.get('wrap', True), vertical='top', text_rotation=how.get('turn', 0))
        if 'beside' in how:
            s[f'I{row}'], s[f'I{row}'].alignment = how['beside'], Alignment(wrap_text=True, vertical='top')
        s.row_dimensions[row].hidden = how.get('hidden', False)
        s.row_dimensions[row].height = how.get('height')
    b.active = 1
    raw = io.BytesIO()
    b.save(raw)
    return raw.getvalue()


def held(data):
    """Each row's height in the saved file, in points, and whether it is hidden. No height: one line."""
    s = openpyxl.load_workbook(io.BytesIO(data))['Sheet1']
    return {str(r): [s.row_dimensions[r].height, bool(s.row_dimensions[r].hidden)] for r in ROWS}


def special_rows(browser, name):
    """The command over all of them at once, read from the file the server saved; the same after one Ctrl+Z."""
    seen = {'before': held(many_rows())}
    for what in ('fitted', 'undone'):
        v = t.Visit(browser, many_rows())
        v.go('A4:A302')
        v.js('()=>{Asc.editor.asc_autoFitRowHeight()}', wait=4)
        if what == 'undone':
            v.js('()=>{Asc.editor.asc_Undo()}', wait=4)
        else:
            v.picture(name)
        v.write('A1', 'changed')
        data = file(v)
        seen[what] = held(data)
        seen['errors'] = seen.get('errors', []) + v.errors[:2]
        if what == 'fitted':                              # what somebody sees who opens that file
            v = t.Visit(browser, data)
            seen['opened again'] = {}
            for row in (4, 27, 300, 302):
                v.go(f'A{row}')
                seen['opened again'][str(row)] = v.js('()=>Asc.editor.asc_getRowHeight()')
            seen['errors'] += v.errors[:2]
            v.page.close()
    return {'wrong': judged(seen), **seen}


def judged(s):
    """The rows that are not as they should be."""
    fitted, before, undone = s['fitted'], s['before'], s['undone']
    whole, tall = fitted['4'][0] or 0, fitted['27'][0] or 0
    near = lambda x, y: x is not None and abs(x - y) <= 1.5
    low = lambda x: x is None or x <= 25
    wrong = []
    for row, how in ROWS.items():
        (height, hidden), want = fitted[str(row)], how['wants']
        ok = {'whole': lambda: near(height, whole), 'tall': lambda: near(height, tall), 'one': lambda: low(height), 'limit': lambda: height is not None and 400 <= height <= 409.5,
              'hidden': lambda: hidden and low(height),
              'seen tall': lambda: height is None or near(height, tall)}[want]()
        if not ok or hidden != (want == 'hidden'):
            wrong.append(f'{row} ({want}): {height}{", hidden" if hidden else ""}')
        back, was = undone[str(row)], before[str(row)]
        if back[1] != was[1] or (not near(back[0], was[0]) if 'height' in how else row in (4, 31, 300) and not low(back[0])):
            wrong.append(f'{row}, undone: {back}')
    again = s['opened again']
    wrong += [f'{row}, opened again: {again[row]}' for row, high in (('4', whole), ('27', tall), ('300', whole), ('302', tall)) if not near(again[row], high)]
    return wrong + ([] if 50 < whole < tall - 30 else [f'the whole text {whole}, the tall cell {tall}: this workbook does not tell them apart'])


CASES = {'rules': {
    'a typed date': (dates, lambda s: [s[x] for x in list(s)[:5]] == ['22-Dec-26'] * 3 + ['05-Jan-27', '22-Dec-26'] and s['a date'] == 'TRUE'
                     and s['saved as'] == '2027-01-05'),
    'row height of a merged, wrapped text': (heights, lambda s: s['fitted'][1] > 2.5 * s['fitted'][0] and s['fitted'][2] <= s['fitted'][0] + 1 and not s['errors']
                                             and s['done again'] == s['fitted'] == s['opened again'] and s['undone'][1] <= s['undone'][0] + 1),
    'row height beside hidden rows, fixed heights and turned or tall cells': (special_rows, lambda s: not s['wrong'] and not s['errors'])}}

if __name__ == '__main__':
    sys.exit(t.main(sys.argv[1], CASES[sys.argv[1]]))
