#!/usr/bin/env python3
"""An array formula stays whole: what would change only a part of it is refused, as in Excel (P61, OFFICE-42). Made-up numbers, one and two people.
What is right was asked of Excel LTSC 2021 (1 January 2027) with the same cells. Without a browser: model_trial/array-rows.js, with more cases.

    array_trial.py arrays              in the editor, on GitHub only (`editor-source-trial.yml`)
    array_trial.py files FOLDER        the workbook, to do the same in Excel
"""
import io
import pathlib
import re
import sys
import time

import openpyxl
from openpyxl.worksheet.filters import FilterColumn, Filters
from openpyxl.worksheet.formula import ArrayFormula
from openpyxl.worksheet.table import Table

# sheet 1: a filter that hides rows 6 and 10, and an array over rows 5 to 8; sheet 2: a table with a wider array below it; sheet 3: a table with an array beside it
HIDDEN = (6, 10)
ARRAYS = {0: ('F5:F8', 'A14:A17*2'), 1: ('C15:F15', 'A20*2'), 2: ('F5:F8', 'A14:A17*2')}
TABLES = {1: ('Below', 'C3:D9'), 2: ('Beside', 'C4:D8')}
ROWS, FILLED = 'Asc.editor.asc_deleteCells(Asc.c_oAscDeleteOptions.DeleteRows)', 'Asc.editor.asc_FillCells(Asc.c_oAscFillType.fillDown)'
# each step: the sheet, what is chosen, what is done, and what is right: nothing changes and the editor says so, or the array as it stands then
STEPS = {
    'the visible rows deleted': (0, 'A5:A8', ROWS, None),
    'rows below deleted': (0, 'A11:A12', ROWS, ('F5:F8', 'A12:A15*2')),
    'the array cleared': (0, 'F5:F8', 'Delete', None),
    'the array merged': (0, 'E5:F8', 'Asc.editor.asc_mergeCells(Asc.c_oAscMergeOptions.Merge)', None),
    'filled down over the array': (0, 'F3:F9', FILLED, None),
    'a table row deleted above a wider array': (1, 'C5:D5', "Asc.editor.asc_deleteCellsInTable('Below',Asc.c_oAscDeleteOptions.DeleteRows)", None),
    'a table row put in above a wider array': (1, 'C5:D5', "Asc.editor.asc_insertCellsInTable('Below',Asc.c_oAscInsertOptions.InsertTableRowAbove)", None),
    'all rows of a table deleted, an array beside it': (2, 'A5:T8', ROWS, None),
}


def the_cases():
    """Each case, and how many answers it gives: the page, the message, the file, opened again; with two people one page more."""
    return {'%s, %s' % (step, said): n for said, n in (('one person', 4), ('two people', 5)) for step in STEPS} | {'a sum over a table: %s, %s' % (step, said): n for said, n in (('one person', 3), ('two people', 4)) for step in __import__('sum_trial').STEPS}


def cells(ref):
    a, r, b, s = re.fullmatch(r'([A-Z])(\d+):([A-Z])(\d+)', ref).groups()
    return ['%s%d' % (chr(c), n) for n in range(int(r), int(s) + 1) for c in range(ord(a), ord(b) + 1)]


def book():
    b = openpyxl.Workbook()
    for n in range(3):
        s = b.active if not n else b.create_sheet()
        s.title = 'Sheet%d' % (n + 1)
        for r in range(2, 31):
            s['A%d' % r] = r
        ref, text = ARRAYS[n]
        s[ref.split(':')[0]] = ArrayFormula(ref, '=' + text)
        s['H1'] = '=SUM(%s)' % ref
        if n in TABLES:
            name, where = TABLES[n]
            for k, cell in enumerate(cells(where)):
                s[cell] = ('Head%d' if k < 2 else 'word%d') % k
            s.add_table(Table(displayName=name, ref=where))
        else:
            s['A1'], s['B1'], s['F3'] = 'No', 'Town', 7
            for r in range(2, 31):
                s['B%d' % r] = 'z' if r in HIDDEN else 'x'
                s.row_dimensions[r].hidden = r in HIDDEN
            s.auto_filter.ref = 'A1:B30'
            s.auto_filter.filterColumn.append(FilterColumn(colId=1, filters=Filters(filter=['x'])))
    out = io.BytesIO()
    b.save(out)
    return out.getvalue()


def looked_at(n):
    """The array, what stands around it, and the numbers of the rows: together they show every part that went or moved."""
    ref = ARRAYS[n][0]
    around = {0: ['F3', 'F4', 'F9'], 1: cells('C13:F14') + cells('C16:F17'), 2: cells('F3:F4') + cells('F9:F10')}[n]
    return sorted(set(cells(ref) + around)), ['A%d' % r for r in range(2, 31)]


def should(n, array):
    """The page after the step; `array`: where it stands then and what it says, or nothing when nothing has changed."""
    where, numbers = looked_at(n)
    ref, text = array or ARRAYS[n]
    first = int(re.search(r'\d+', text)[0])
    gone = (11, 12) if array else ()
    left = [r for r in range(2, 31) if r not in gone]
    value = {cell: 2 * (left[first - 2 + k] if n != 1 else 20) for k, cell in enumerate(cells(ref))}
    grid = {cell: '%s = %s' % (text, value[cell]) if cell in value else '7' if (n, cell) == (0, 'F3') else '' for cell in where}
    return {'cells': grid, 'rows': [str(r) for r in left] + [''] * len(gone), 'sum': str(sum(value.values()))}


def on_page(p, n):
    where, numbers = looked_at(n)
    got = p.js("""([n,all])=>{const s=Asc.editor.getJsApi().GetSheets()[n];return all.map(c=>{const r=s.GetRange(c);return [String(r.GetFormula()??''),String(r.GetValue()??'')]})}""", [n, where + numbers + ['H1']])
    grid = {c: '%s = %s' % (f.strip('{}='), v) if f.strip('{').startswith('=') else v for c, (f, v) in zip(where, got)}
    return {'cells': grid, 'rows': [v for _, v in got[len(where):-1]], 'sum': got[-1][1]}


def in_file(data, n):
    """The array with its area and formula, the value of each cell, and the numbers of the rows."""
    s, v = (openpyxl.load_workbook(io.BytesIO(data), data_only=values).worksheets[n] for values in (False, True))
    where, numbers = looked_at(n)
    found = [(c.value.ref, c.value.text.lstrip('=')) for row in s.iter_rows() for c in row if isinstance(c.value, ArrayFormula)]
    return {'arrays': found, 'values': {c: number(v[c].value) for c in where}, 'rows': [number(v[c].value) for c in numbers], 'sum': number(v['H1'].value)}


def number(x):
    return '' if x is None else str(int(x)) if isinstance(x, float) and x == int(x) else str(x)


def file_should(n, array):
    page = should(n, array)
    return {'arrays': [array or ARRAYS[n]], 'values': {c: x.split(' = ')[-1] for c, x in page['cells'].items()}, 'rows': page['rows'], 'sum': page['sum']}


def page():
    import threading
    from http.server import ThreadingHTTPServer

    import undo_trial as U
    from filter_trial import refused_so_far
    from playwright.sync_api import sync_playwright
    threading.Thread(target=ThreadingHTTPServer(('0.0.0.0', 9000), U.Host).serve_forever, daemon=True).start()
    U.browser = sync_playwright().start().chromium.launch()
    folder, wrong, tried = pathlib.Path('out'), [], []
    folder.mkdir(exist_ok=True)

    def ask(title, got, right):
        ok = got == right
        print('%s %s' % ('ok   ' if ok else 'WRONG', title), flush=True)
        if not ok:
            wrong.append(title)
            for what in right:
                if got[what] != right[what]:
                    pairs = [(k, got[what][k], v) for k, v in right[what].items() if got[what][k] != v] if isinstance(right[what], dict) else [('', got[what], right[what])]
                    print('\n'.join('      %s %s: is %s, right is %s' % (what, *x) for x in pairs), flush=True)

    def visit(title, people, n, chosen, does, array):
        U.FILE.update(data=book(), version=U.FILE['version'] + 1, saved=None)
        a, b = U.page('A'), None
        try:
            b = U.page('B') if people == 2 else None
            for p in (a, b):
                p and p.go('J2', n)
            if on_page(a, n) != should(n, None):
                raise RuntimeError('the workbook did not open as it was made: %s' % on_page(a, n))
            if n == 0 and [r for r in range(2, 12) if a.js('(r)=>!!Asc.editor.getJsApi().GetActiveSheet().GetRange("A"+r).GetEntireRow().GetHidden()', r)] != list(HIDDEN):
                raise RuntimeError('the filter hides other rows')
            a.js("()=>{window.told51=[];Asc.editor.asc_registerCallback('asc_onError',(id)=>window.told51.push(id===Asc.c_oAscError.ID.CannotChangeFormulaArray?'part of an array':String(id)))}")
            a.go(chosen, n)
            if does == 'Delete':
                a.p.keyboard.press('Delete')
            else:
                a.js('()=>{%s}' % does)
            a.p.wait_for_timeout(2500)
            said = a.js('()=>window.told51')
            a.p.screenshot(path=str(folder / ('array-%s.png' % re.sub(r'\W+', '-', title))))
            a.agree()                                      # the message goes away with its button
            a.type('J3', 'word', n)                        # a refused step changes nothing, and then nothing would be saved
            a.p.wait_for_timeout(4000)
            for who, p in (('A', a), ('B', b)):
                if p:
                    ask('%s, page of %s' % (title, who), on_page(p, n), should(n, array))
            ask('%s, what the editor says' % title, {'message': said}, {'message': [] if array else ['part of an array']})
            errors = a.errors + (b.errors if b else [])
        finally:
            b and b.close()
            a.close()
        for _ in range(90):
            if U.FILE['saved']:
                break
            time.sleep(1)
        if not U.FILE['saved']:
            raise RuntimeError('the trial broke: nothing was saved')
        (folder / ('array-%s.xlsx' % re.sub(r'\W+', '-', title))).write_bytes(U.FILE['saved'])
        ask('%s, the file' % title, in_file(U.FILE['saved'], n), file_should(n, array))
        U.FILE.update(data=U.FILE['saved'], version=U.FILE['version'] + 1, saved=None)
        c = U.page('A')
        try:
            c.go('J2', n)
            ask('%s, opened again' % title, on_page(c, n), should(n, array))
            errors += c.errors
        finally:
            c.close()
        if errors:
            print('      page errors %s' % errors, flush=True)
            wrong.append('%s: page errors' % title)

    for people, said in ((1, 'one person'), (2, 'two people')):
        for step, what in STEPS.items():
            title = '%s, %s' % (step, said)
            tried.append(title)
            try:
                visit(title, people, *what)
            except Exception as e:                         # a case that could not be tried says so and does not stop the others
                print('WRONG %s, tried\n      the trial broke: %s' % (title, str(e)[:600]), flush=True)
                wrong.append('%s, tried' % title)
    import sum_trial
    sum_trial.run(U, ask, wrong, tried)
    U.browser.close()
    wrong += refused_so_far()
    if set(tried) != set(the_cases()):
        wrong.append('the cases are not the_cases(): %s' % sorted(set(tried) ^ set(the_cases())))
    print('RESULT arrays ' + ('wrong: ' + '; '.join(wrong) if wrong else 'all right'), flush=True)
    return 1 if wrong else 0


if __name__ == '__main__':
    if sys.argv[1] == 'files':
        pathlib.Path(sys.argv[2], 'arrays.xlsx').write_bytes(book())
    elif sys.argv[1] == 'arrays':
        sys.exit(page())
    else:
        sys.exit(__doc__)
