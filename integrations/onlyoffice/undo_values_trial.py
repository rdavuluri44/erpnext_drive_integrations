#!/usr/bin/env python3
"""Run only, not for joining (P61): three rounds of the oracle trial in which Undo, alone in the file, leaves another shown result than before.

Asked of each: what stands after the Undo, after a full calculation, and in the saved file; and what a full calculation alone does, with no step at all."""
import io
import sys
import threading
import time
from http.server import ThreadingHTTPServer

import openpyxl

import follow_trial as t
import oracle_trial as o

CALCULATE = '()=>{Asc.editor.asc_calculate(Asc.c_oAscCalculateType.All)}'
CELLS = {9601: ['B24', 'C24', 'D24'], 9602: ['G3', 'G1', 'G4'], 9679: ['I15']}


def steps(a, p, whole):
    a.f.evaluate("(x)=>{Asc.editor.getJsApi().GetActiveSheet().GetRange(x).Select()}", p['area'])
    do = {'row': "()=>{Asc.editor.asc_deleteCellsInTable('%s',Asc.c_oAscDeleteOptions.DeleteRows)}" % p['table'], 'entire': t.ENTIRE, 'up': t.UP}[p['command']]
    for code in [do, '()=>{Asc.editor.asc_Undo()}'] + (['()=>{Asc.editor.asc_Redo()}'] + ['()=>{Asc.editor.asc_Undo()}'] * p['again'] if whole else []):
        a.f.evaluate(code)
        a.p.wait_for_timeout(200)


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
        steps(a, p, False)
        after = see('Undo')
        print('   other cells not as before:', [k for k in sorted(before.keys() | after.keys()) if before.get(k) != after.get(k)], flush=True)
    if 'calculated' in way:
        a.f.evaluate(CALCULATE)
        a.p.wait_for_timeout(500)
        see('calculated')
    if 'no step' in way:                                  # something must be changed, or nothing is saved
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


if __name__ == '__main__':
    from playwright.sync_api import sync_playwright
    threading.Thread(target=ThreadingHTTPServer(('0.0.0.0', 9000), t.Host).serve_forever, daemon=True).start()
    with sync_playwright() as play:
        t.browser = play.chromium.launch()
        for seed in CELLS:
            for way in ('as in the trial', 'as in the trial, calculated', 'the sheet alone', 'the sheet alone, calculated', 'no step, calculated'):
                print('ROUND', seed, way, flush=True)
                try:
                    one(seed, way)
                except Exception as e:
                    print('   FAILED', str(e)[:500], flush=True)
                    for c in t.browser.contexts:
                        c.close()
