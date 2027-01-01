#!/usr/bin/env python3
"""Run only, not for joining (P61): three rounds of the oracle trial in which Undo, alone in the file, leaves another shown result than before.

Asked of each: what stands after the Undo, after a full calculation, and in the saved file; and what a full calculation alone does, with no step at all."""
import io
import re
import sys
import threading
import time
from http.server import ThreadingHTTPServer

import openpyxl

import follow_trial as t
import oracle_trial as o

CALCULATE = '()=>{Asc.editor.asc_calculate(Asc.c_oAscCalculateType.All)}'
CELLS = {9601: ['B24', 'C24', 'D24'], 9602: ['G3', 'G1', 'G4'], 9679: ['I15']}


def steps(a, p, whole, wait=200):
    a.f.evaluate("(x)=>{Asc.editor.getJsApi().GetActiveSheet().GetRange(x).Select()}", p['area'])
    do = {'row': "()=>{Asc.editor.asc_deleteCellsInTable('%s',Asc.c_oAscDeleteOptions.DeleteRows)}" % p['table'], 'entire': t.ENTIRE, 'up': t.UP}[p['command']]
    for code in [do, '()=>{Asc.editor.asc_Undo()}'] + (['()=>{Asc.editor.asc_Redo()}'] + ['()=>{Asc.editor.asc_Undo()}'] * p['again'] if whole else []):
        a.f.evaluate(code)
        a.p.wait_for_timeout(wait)


def one(seed, way):
    number, n = divmod(seed, o.SHEETS)
    plans, a = o.book(number), t.Person('A')
    p, said = plans[n], {}

    def see(what):
        seen = a.f.evaluate(o.SEEN, [[p['name']], o.ROWS, o.COLUMNS])
        said[what] = {c: seen.get(p['name'] + '!' + c) for c in CELLS[seed]}
        return seen
    for k in range(0 if 'as in the trial' in way else n, n + 1):
        a.f.evaluate('(n)=>{Asc.editor.asc_showWorksheet(n)}', k)
        a.p.wait_for_timeout(200)
        o.pivot(a, plans[k])
        if k < n:
            steps(a, plans[k], True)
    before = see('before')
    if 'no step' not in way:
        steps(a, p, False, 6000)
        after = see('Undo')
        print('   other cells not as before:', [k for k in sorted(before.keys() | after.keys()) if before.get(k) != after.get(k)], flush=True)
    if 'calculated' in way:
        a.f.evaluate(CALCULATE)
        a.p.wait_for_timeout(500)
        see('calculated')
    if True:                                              # something must be changed, or nothing is saved
        a.f.evaluate("()=>{Asc.editor.getJsApi().GetSheet('Far').GetRange('N30').SetValue('x')}")
    version = t.FILE['version']
    a.p.wait_for_timeout(3000)
    a.close()
    for c in t.browser.contexts:
        c.close()
    for _ in range(90):
        if t.FILE['version'] != version:
            break
        time.sleep(1)
    if t.FILE['version'] == version:
        said['file'] = 'not saved'
    else:
        b = openpyxl.load_workbook(io.BytesIO(o.no_pivots(t.FILE['data'])), data_only=True)
        said['file'] = {c: b[p['name']][c].value for c in CELLS[seed]}
    for what, x in said.items():
        print('   %-10s %s' % (what, x), flush=True)


# the smallest cases: the array, its formula, the chosen rows; a filter shows the rows 2 to 5 and 10 to 12 only, so the delete takes 5 and 10
SMALL = {'above and between': ('A14:C14', '=A9:C9&"-"', 'A5:A10'), 'down, above and between': ('E14:E16', '=B7:B9&"-"', 'A5:A10'), 'above only': ('A14:C14', '=A9:C9&"-"', 'A5:A9'),
         'between only': ('A14:C14', '=A9:C9&"-"', 'A6:A10'), 'one value': ('A14:C14', '=SUM(A7:A9)', 'A5:A10')}


def finish(a, version):
    a.p.wait_for_timeout(4000)
    a.close()
    for c in t.browser.contexts:
        c.close()
    for _ in range(90):
        if t.FILE['version'] != version:
            return openpyxl.load_workbook(io.BytesIO(o.no_pivots(t.FILE['data'])), data_only=True)
        time.sleep(1)


def small(wait, typed):
    """wait: the step has gone to the server before the Undo. typed: then a cell that the array reads is typed again."""
    b, names = openpyxl.Workbook(), ['S%d' % n for n in range(len(SMALL))]
    b.remove(b.active)
    for name, (ref, what, _) in zip(names, SMALL.values()):
        s = b.create_sheet(name)
        for r in range(1, 13):
            s.cell(r, 1, r), s.cell(r, 2, 'b%d' % r), s.cell(r, 3, 'c%d' % r), s.cell(r, 4, 'no' if 6 <= r <= 9 else 'yes')
            s.row_dimensions[r].hidden = 6 <= r <= 9
        for c, word in enumerate(['No', 'B', 'C', 'Show'], 1):
            s.cell(1, c, word)
        s.auto_filter.ref = 'A1:D12'
        s.auto_filter.add_filter_column(3, ['yes'])
        s[ref.split(':')[0]] = o.ArrayFormula(ref, what)
    b.create_sheet('Far')
    out = io.BytesIO()
    b.save(out)
    t.FILE.update(data=out.getvalue(), version=t.FILE['version'] + 1)
    a, said = t.Person('A'), {}

    def see(name):
        seen = a.f.evaluate(o.SEEN, [[name], 20, 8])
        return {k.split('!')[1]: v for k, v in seen.items() if '!' in k and int(re.sub(r'\D', '', k.split('!')[1])) > 9}
    for n, (name, (case, (ref, what, rows))) in enumerate(zip(names, SMALL.items())):
        a.f.evaluate('(n)=>{Asc.editor.asc_showWorksheet(n)}', n)
        a.p.wait_for_timeout(300)
        a.f.evaluate("(x)=>{Asc.editor.getJsApi().GetActiveSheet().GetRange(x).Select()}", rows)
        x = said[case] = {'before': see(name)}
        a.f.evaluate(t.ENTIRE)
        a.p.wait_for_timeout(wait)
        x['step'] = see(name)
        a.f.evaluate('()=>{Asc.editor.asc_Undo()}')
        a.p.wait_for_timeout(wait)
        x['Undo'] = see(name)
        if typed:
            a.f.evaluate("()=>{Asc.editor.getJsApi().GetActiveSheet().GetRange('B9').SetValue('new')}")
            a.p.wait_for_timeout(300)
            x['B9 typed'] = see(name)
    version = t.FILE['version']
    a.f.evaluate("()=>{Asc.editor.getJsApi().GetSheet('Far').GetRange('A1').SetValue('x')}")
    b = finish(a, version)
    for name, (case, x) in zip(names, said.items()):
        x['file'] = {c.coordinate: c.value for row in b[name]['A13:H20'] for c in row if c.value is not None} if b else 'not saved'
        print('SMALL', 'RIGHT' if x['before'] == x['Undo'] else 'WRONG', case, SMALL[case], flush=True)
        for k, v in x.items():
            print('   %-9s %s' % (k, v), flush=True)


if __name__ == '__main__':
    from playwright.sync_api import sync_playwright
    threading.Thread(target=ThreadingHTTPServer(('0.0.0.0', 9000), t.Host).serve_forever, daemon=True).start()
    with sync_playwright() as play:
        t.browser = play.chromium.launch()
        for wait, typed in ((300, False), (6000, False), (6000, True)):
            print('ROUND small cases, %d ms between, B9 typed after: %s' % (wait, typed), flush=True)
            try:
                small(wait, typed)
            except Exception as e:
                print('   FAILED', str(e)[:500], flush=True)
                for c in t.browser.contexts:
                    c.close()
