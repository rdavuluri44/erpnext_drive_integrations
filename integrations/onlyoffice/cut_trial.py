#!/usr/bin/env python3
"""Cells cut on one sheet and pasted on another: everything that looks at them names the new sheet (P61, OFFICE-40). Made-up numbers, one and two people.
What is right was asked of Excel LTSC 2021 (1 January 2027) with this workbook and these cuts. One difference is known and left: an area of which only an end is cut
shrinks in Excel, the editor leaves it as it was.

    cut_trial.py cut-to-sheet          in the editor, on GitHub only (`editor-source-trial.yml`)
    cut_trial.py files FOLDER          the workbook, to do the same in Excel
"""
import html
import io
import json
import pathlib
import re
import sys
import time
import zipfile

import openpyxl
from openpyxl.chart import BarChart, Reference
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation

SHEETS = ('Sheet1', 'Sheet2', 'Sheet3')
NUMBERS = {'B2': 5, 'B3': 7, 'B4': 11, 'B5': 13}
FAR = ('SUM(Sheet1!B2:B5)', 'SUM(Sheet1!B2:B3)', 'Sheet1!B2', 'SUM(Sheet1!$B$2:$B$3)', 'SUM(Whole)', 'SUM(Part)', 'One*2')
FORMULAS = {('Sheet1', 'D1'): 'SUM(B2:B5)', ('Sheet1', 'D2'): 'SUM(B2:B3)', ('Sheet1', 'D3'): 'B2',
            **{(sheet, 'A%d' % n): f for sheet in SHEETS[1:] for n, f in enumerate(FAR, 1)}}
NAMES = {'Whole': 'Sheet1!$B$2:$B$3', 'Part': 'Sheet1!$B$2:$B$5', 'One': 'Sheet1!$B$2'}
LISTS = {('Sheet3', 'C1'): 'Sheet1!$B$2:$B$3', ('Sheet3', 'C2'): 'Sheet1!$B$2:$B$5', ('Sheet1', 'F1'): '$B$2:$B$3'}
CHARTS = ('Sheet1!$B$2:$B$3', 'Sheet1!$B$2:$B$5')
# a block that is cut with its own formulas; one looks at a cell that stays (ONLYOFFICE/DocumentServer 3840)
BLOCK = {'H2': 3, 'H3': '=H2*2', 'H4': '=Sheet1!H2*2', 'H5': '=SUM(H2:H3)+J1'}
BLOCK_AFTER = {'H10': '3', 'H11': 'H10*2 = 6', 'H12': 'Sheet2!H10*2 = 6', 'H13': 'SUM(H10:H11)+Sheet1!J1 = 109', 'C1': 'SUM(Sheet2!H10:H13) = 124'}     # Excel's own texts
BLOCK_BEFORE = {**{c: '' for c in BLOCK_AFTER}, 'C1': 'SUM(Sheet1!H2:H5) = 124'}
CUTS = {'all of it': (2, 5), 'the upper part': (2, 3), 'the middle': (3, 4), 'one cell': (2, 2)}


def the_cases():
    """Each case, and how many answers it gives: the page, undone, the file, opened again; with two people both pages, twice; a colleague who types: three."""
    cuts = [*CUTS, 'a block with its formulas']
    return {**{'%s, one person' % kind: 4 for kind in cuts}, **{'%s, two people' % kind: 6 for kind in cuts if kind != 'one cell'},
            **{'a colleague types there at that moment, %s first' % who: 3 for who in 'AB'}}


def book():
    b = openpyxl.Workbook()
    b.active.title = SHEETS[0]
    for name in SHEETS[1:]:
        b.create_sheet(name)
    one, three = b[SHEETS[0]], b[SHEETS[2]]
    for cell, n in {**NUMBERS, 'J1': 100, **BLOCK}.items():
        one[cell] = n
    for (sheet, cell), f in FORMULAS.items():
        b[sheet][cell] = '=' + f
    b[SHEETS[1]]['C1'] = '=SUM(Sheet1!H2:H5)'
    for name, ref in NAMES.items():
        b.defined_names[name] = DefinedName(name, attr_text=ref)
    for (sheet, cell), f in LISTS.items():
        b[sheet].add_data_validation(DataValidation(type='list', formula1=f, sqref=cell))
    for n, last in enumerate((3, 5)):
        chart = BarChart()
        chart.add_data(Reference(one, min_col=2, min_row=2, max_row=last))
        chart.height, chart.width = 4, 8
        three.add_chart(chart, 'E%d' % (2 + 12 * n))
    out = io.BytesIO()
    b.save(out)
    return out.getvalue()


def plain(text):
    return re.sub(r"'(Sheet\d)'", r'\1', html.unescape(str(text))).lstrip('=')


def should(cut):
    """What everything says after rows first to last of column B went to Sheet2 at B10; without a cut: as it was."""
    first, last = cut or (99, 99)

    def inside(row):
        return first <= int(row) <= last

    def text(f):
        def moved(m):
            ends = [m[4], m[7]] if m[7] else [m[4]]
            if not all(map(inside, ends)):
                return m[0]
            to = ['%sB%s%d' % (a, b, int(r) + 10 - first) for a, b, r in ((m[2], m[3], m[4]), (m[5], m[6], m[7])) if r]
            return 'Sheet2!' + ':'.join(to)
        return re.sub(r'(Sheet1!)?(\$?)B(\$?)(\d)(?::(\$?)B(\$?)(\d))?', moved, f)

    def total(a, b):
        whole = inside(a) and inside(b)
        return sum(NUMBERS['B%d' % r] for r in range(a, b + 1) if whole or not inside(r))
    value = {'SUM(B2:B5)': total(2, 5), 'SUM(B2:B3)': total(2, 3), 'B2': total(2, 2), 'One*2': 2 * total(2, 2), 'SUM(Whole)': total(2, 3), 'SUM(Part)': total(2, 5)}
    return {'formulas': {'%s %s' % at: '%s = %s' % (text(f), value[f.replace('Sheet1!', '').replace('$', '')]) for at, f in FORMULAS.items()},
            'names': {name: text(ref) for name, ref in NAMES.items()},
            'drop-down lists': {'%s %s' % at: text(f) for at, f in LISTS.items()},
            'charts': sorted(text(f) for f in CHARTS)}


def in_file(data):
    b, z = openpyxl.load_workbook(io.BytesIO(data)), zipfile.ZipFile(io.BytesIO(data))
    values = openpyxl.load_workbook(io.BytesIO(data), data_only=True)
    lists = {'%s %s' % (s.title, v.sqref): plain(v.formula1) for s in b for v in s.data_validations.dataValidation}
    for n, name in enumerate(b.sheetnames, 1):             # the editor writes a list that looks at another sheet in the newer form, which openpyxl does not read
        for one in re.findall(r'<x14:dataValidation .*?</x14:dataValidation>', z.read('xl/worksheets/sheet%d.xml' % n).decode(), re.S):
            lists['%s %s' % (name, re.search('<xm:sqref>(.*?)</xm:sqref>', one)[1])] = plain(re.search('<xm:f>(.*?)</xm:f>', one)[1])
    return {'formulas': {'%s %s' % (s, c): '%s = %s' % (plain(b[s][c].value), values[s][c].value) for s, c in FORMULAS},
            'names': {name: plain(b.defined_names[name].attr_text) for name in NAMES},
            'drop-down lists': lists,
            'charts': sorted((plain(f) for name in z.namelist() if re.match(r'xl/charts/chart\d+\.xml', name) for f in re.findall('<(?:c:)?f>(.*?)</(?:c:)?f>', z.read(name).decode()))),
            'block': {c: say(b['Sheet2'][c].value, values['Sheet2'][c].value) for c in BLOCK_AFTER}}


def say(formula, value):
    return '%s = %s' % (plain(formula), value) if str(formula).startswith('=') else str(value)


def on_page(p):
    """What the page has: formulas and values on all three sheets, the names, and the sources of the lists as their window has them."""
    got = {'formulas': {}, 'names': {}, 'drop-down lists': {}}
    for sheet, cell in FORMULAS:
        got['formulas']['%s %s' % (sheet, cell)] = '%s = %s' % (plain(p.formula(cell, SHEETS.index(sheet))), value(p, sheet, cell))
    for line in p.named():
        name, ref = line.split(' ', 1)
        got['names'][name] = plain(ref)
    for sheet, cell in LISTS:
        p.go(cell, SHEETS.index(sheet))
        got['drop-down lists']['%s %s' % (sheet, cell)] = plain(p.js(
            "()=>{const v=Asc.editor.asc_getDataValidationProps(),f=v&&v.asc_getFormula1&&v.asc_getFormula1();return f?String(f.asc_getValue()):''}"))
    return got


def value(p, sheet, cell):
    return p.js('([c,s])=>String(Asc.editor.getJsApi().GetSheet(s).GetRange(c).GetValue()??"")', [cell, sheet])


def block(p):
    return {c: say(p.formula(c, 1), value(p, 'Sheet2', c)) for c in BLOCK_AFTER}


def page():
    import subprocess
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
        ok = all(got.get(what) == right[what] for what in right)
        print('%s %s' % ('ok   ' if ok else 'WRONG', title), flush=True)
        if not ok:
            wrong.append(title)
            for what in right:
                if got.get(what) != right[what]:
                    pairs = [(k, got.get(what, {}).get(k), v) for k, v in right[what].items()] if isinstance(right[what], dict) else [(what, got.get(what), right[what])]
                    print('\n'.join('      %s %s: is %s, right is %s' % (what, k, is_, v) for k, is_, v in pairs if is_ != v), flush=True)

    def cut(a, area, column, target):
        a.clip(area, 'cut', 0)
        a.clip('%s10' % column, 'paste', 1)
        a.p.wait_for_timeout(4000)
        first = area.split(':')[0]
        if value(a, 'Sheet2', '%s10' % column) != target or value(a, 'Sheet1', first) != '':
            raise RuntimeError('the trial broke: %s was not cut to Sheet2' % area)

    def visit(title, people, area, column, target, seen, before, right):
        """Cut, look, undo, look, cut once more; the saved file, and that file opened again."""
        U.FILE.update(data=book(), version=U.FILE['version'] + 1, saved=None)
        a, b = U.page('A'), None
        try:
            b = U.page('B') if people == 2 else None
            cut(a, area, column, target)
            for who, p in (('A', a), ('B', b)):
                if p:
                    ask('%s, page of %s' % (title, who), seen(p), right)
            a.p.screenshot(path=str(folder / ('cut-%s.png' % re.sub(r'\W+', '-', title))))
            a.undo()
            a.p.wait_for_timeout(4000)
            now = seen(a)
            if people == 2 and now == right and a.said:     # refused as a whole, and nothing has changed
                ask('%s, undone' % title, now, right)
                print('      refused [%s]' % a.said[-1], flush=True)
                ask('%s, undone, page of B' % title, seen(b), right)
            else:
                ask('%s, undone' % title, now, before)
                if b:
                    ask('%s, undone, page of B' % title, seen(b), before)
                if value(a, 'Sheet1', area.split(':')[0]) != '':       # else nothing came back, as with two people in the untouched editor: the file is that of the first cut
                    cut(a, area, column, target)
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
        (folder / ('cut-%s.xlsx' % re.sub(r'\W+', '-', title))).write_bytes(U.FILE['saved'])
        file = in_file(U.FILE['saved'])
        whole = {**right, **({} if 'block' in right else {'charts': should(CUTS[title.split(',')[0]])['charts']})}
        ask('%s, the file' % title, file, whole)
        U.FILE.update(data=U.FILE['saved'], version=U.FILE['version'] + 1, saved=None)
        c = U.page('A')
        ask('%s, opened again' % title, seen(c), right)
        errors += c.errors
        c.close()
        if errors:
            print('      page errors %s' % errors, flush=True)
            wrong.append('%s: page errors' % title)

    def crossed(title, late):
        """A pastes at B10 of Sheet2 while B types 50 into that cell. Whoever is first: both pages and the file say the same, and what looked at the cut cells looks at Sheet2 now."""
        U.FILE.update(data=book(), version=U.FILE['version'] + 1, saved=None)
        a, b = U.page('A'), None
        try:
            b = U.page('B')
            b.go('B10', 1)
            a.clip('B2:B3', 'cut', 0)
            a.go('B10', 1)
            paste = "()=>{Asc.editor.asc_enableKeyEvents(true);document.dispatchEvent(new ClipboardEvent('paste',{clipboardData:window.held,bubbles:true,cancelable:true}))}"
            if late:                                       # B is typing in the cell already
                b.p.keyboard.type('50')
                b.p.keyboard.press('Enter')
                a.js(paste)
            else:                                          # it is there for A, and on its way to B
                a.js(paste)
                a.f.wait_for_function("()=>String(Asc.editor.getJsApi().GetSheet('Sheet2').GetRange('B11').GetValue())==='7'", timeout=20000)
                b.p.keyboard.type('50')
                b.p.keyboard.press('Enter')
            a.p.wait_for_timeout(1500)
            a.agree()
            a.p.wait_for_timeout(6000)
            pages = [on_page(p) for p in (a, b)]
            cells = [[value(p, s, c) for s, c in (('Sheet1', 'B2'), ('Sheet1', 'B3'), ('Sheet2', 'B10'), ('Sheet2', 'B11'))] for p in (a, b)]
            errors = a.errors + b.errors
        finally:
            b and b.close()
            a.close()
        print('      %s: the cells are %s' % (title, cells), flush=True)
        if not late and cells[0][:2] != ['', '']:
            raise RuntimeError('the trial broke: the cut did not come through')
        ask('%s: both pages the same' % title, {'pages': pages[1], 'cells': cells[1]}, {'pages': pages[0], 'cells': cells[0]})
        first, second = (int(x or 0) for x in cells[0][2:])
        if cells[0][:2] == ['', '']:                       # the cut came through
            right = should(CUTS['the upper part'])
            texts, wanted = ({k: v.split(' = ')[0] for k, v in x['formulas'].items()} for x in (pages[0], right))
            ask('%s: they name Sheet2' % title, {'texts': texts, 'names': pages[0]['names'], 'sum': pages[0]['formulas']['Sheet2 A2']},
                {'texts': wanted, 'names': right['names'], 'sum': 'SUM(Sheet2!B10:B11) = %d' % (first + second)})
        else:                                              # refused, because B had the cell
            ask('%s: they name Sheet2' % title, pages[0], {k: should(None)[k] for k in looks})      # here Sheet1 still, as nothing was cut
        for _ in range(90):
            if U.FILE['saved']:
                break
            time.sleep(1)
        if not U.FILE['saved']:
            raise RuntimeError('the trial broke: nothing was saved')
        ask('%s: the file' % title, in_file(U.FILE['saved']), pages[0])
        if errors:
            print('      page errors %s' % errors, flush=True)
            wrong.append('%s: page errors' % title)

    looks = ('formulas', 'names', 'drop-down lists')
    for people in (1, 2):
        said = {1: 'one person', 2: 'two people'}[people]
        for kind, (first, last) in CUTS.items():
            if people == 2 and kind == 'one cell':
                continue
            area = 'B%d:B%d' % (first, last) if first != last else 'B%d' % first
            attempt('%s, %s' % (kind, said), tried, wrong, lambda title: visit(title, people, area, 'B', str(NUMBERS['B%d' % first]), on_page,
                                                                        {k: should(None)[k] for k in looks}, {k: should((first, last))[k] for k in looks}))
        attempt('a block with its formulas, %s' % said, tried, wrong, lambda title: visit(title, people, 'H2:H5', 'H', '3', lambda p: {'block': block(p)},
                                                                                  {'block': BLOCK_BEFORE}, {'block': BLOCK_AFTER}))
    for late in (False, True):
        attempt('a colleague types there at that moment, %s first' % ('B' if late else 'A'), tried, wrong, lambda title: crossed(title, late))
    U.browser.close()
    log = subprocess.run(['docker', 'exec', 'editor', 'cat', '/var/log/onlyoffice/documentserver/docservice/out.log'], check=True, capture_output=True).stdout
    if b'changesError' in log or b'undoOwnStep: ' in log:
        wrong.append("the server's log has a changesError")
    wrong += refused_so_far()
    if set(tried) != set(the_cases()):
        wrong.append('the cases are not the_cases(): %s' % sorted(set(tried) ^ set(the_cases())))
    print('RESULT cut-to-sheet ' + ('wrong: ' + '; '.join(wrong) if wrong else 'all right'), flush=True)
    return 1 if wrong else 0


def attempt(title, tried, wrong, does):
    """A case that could not be tried says so and does not stop the others."""
    tried.append(title)
    try:
        does(title)
    except Exception as e:
        print('WRONG %s, tried\n      the trial broke: %s' % (title, str(e)[:300]), flush=True)
        wrong.append('%s, tried' % title)


if __name__ == '__main__':
    if sys.argv[1] == 'files':
        pathlib.Path(sys.argv[2], 'cut-to-sheet.xlsx').write_bytes(book())
        print(json.dumps({kind: should(cut) for kind, cut in CUTS.items()}, indent=1))
    elif sys.argv[1] == 'cut-to-sheet':
        sys.exit(page())
    else:
        sys.exit(__doc__)
