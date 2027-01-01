#!/usr/bin/env python3
"""Run only, not for joining (P61). On ONLYOFFICE's untouched editor set GROUND=untouched.

    moved_trial.py moved ROUNDS    B filters and stands on a cell below the table; A switches the filter buttons off, and the rows move on B's screen. Where does B's text go?
    moved_trial.py total           a table's own total formula reads a cell outside the table; that cell's row is deleted, and the step is taken back
"""
import io
import json
import re
import sys
import threading
import time
import zipfile
from http.server import ThreadingHTTPServer

import stress_trial as st
from filter_trial import FILES, OUT, SAVES, Host
from random2_trial import COORD, ROWS

CELL = 'F33'


def spot(v):
    at, box = v.js(COORD), v.frame.locator('#ws-canvas-outer').bounding_box()
    return (box['x'] + at[0] + at[2] / 2, box['y'] + at[1] + at[3] / 2), at[1] + at[3] / 2 < box['height']


def where(v, text):
    return [f'{name} ' + st.cell(*[int(n) for n in k.split(',')]) for name, s in v.read()['sheets'].items() for k, x in s['cells'].items() if x == text]


def moved_once(browser, how, n):
    room = st.Room(browser, ['none', 'none', 'none'])
    a, b = room.people['A'], room.people['B']
    b.page.set_viewport_size({'width': 1740, 'height': 662})
    for v in (a, b):
        v.sheet('Work')
        if st.PLAIN:
            st.act(v, [v.who, 'newview', 'Work'])
    st.act(b, ['B', 'filter', 'Work', 'Name a', [0]])
    b.rest(6)
    room.told()
    b.go(CELL)
    b.rest(.5)
    before, (old, seen) = b.js(ROWS, 'Work'), spot(b)
    view = b.read()['view']
    st.act(a, ['A', 'buttons', 'Work', 'Note a'])
    end = time.time() + 12
    while b.js(ROWS, 'Work') == before and time.time() < end:
        b.rest(.1)
    b.rest(.5)
    after, (new, still) = b.js(ROWS, 'Work'), spot(b)
    text = 'qB%04dz' % n
    b.picture(f'moved-{how}-{n}')
    if how == 'the place of the cell clicked':
        b.page.mouse.click(*new)
    elif how == 'the old place clicked':
        b.page.mouse.click(*old)
    elif how == 'a cell that is seen clicked':
        box = b.frame.locator('#ws-canvas-outer').bounding_box()
        b.page.mouse.click(box['x'] + 700, box['y'] + 240)
    b.page.wait_for_timeout(200)
    b.page.keyboard.type(text)
    b.page.keyboard.press('Enter')
    b.rest(1.5)
    return {'how': how, 'view of B': view, 'rows hidden before': len(before), 'after': len(after), 'cell on the screen before': seen, 'after the move': still, 'text stands in': where(b, text), 'for A': where(a, text), 'told': room.told()}


def moved(browser, rounds):
    found, n = [], 0
    for _ in range(rounds):
        for how in ('the place of the cell clicked', 'nothing clicked', 'the old place clicked', 'a cell that is seen clicked'):
            n += 1
            try:
                found.append(moved_once(browser, how, n))
            except Exception as error:
                found.append({'how': how, 'TRIAL BROKE': repr(error)[:500], 'more': getattr(error, 'more', '')[:300]})
            for context in list(browser.contexts):
                context.close()
            print(json.dumps(found[-1]), flush=True)
    print('SUMMARY', flush=True)
    seen = {}
    for one in found:
        key = json.dumps({k: v for k, v in one.items() if k != 'view of B'})
        seen[key] = seen.get(key, 0) + 1
    for key, times in seen.items():
        print(f'  {times}x {key}')
    return any('TRIAL BROKE' in one for one in found)


def total_book():
    import openpyxl
    from openpyxl.worksheet.table import Table, TableStyleInfo
    b = openpyxl.Workbook()
    b.active.title = 'Other'
    s = b.create_sheet('Work')
    for r, row in enumerate((('No', 'Amount'), (1, 10), (2, 20), (3, 30), ('Total', '=SUBTOTAL(109,Sums[Amount])+$F$20')), 2):
        for c, x in enumerate(row, 1):
            s.cell(r, c, x)
    s['F20'], s['F21'] = 1000, 'below'
    t = Table(displayName='Sums', ref='A2:B6', totalsRowCount=1)
    t._initialise_columns()
    for c, name in zip(t.tableColumns, ('No', 'Amount')):
        c.name = name
    t.autoFilter.ref = 'A2:B5'
    t.tableColumns[0].totalsRowLabel = 'Total'
    t.tableColumns[1].totalsRowFunction = 'custom'
    from openpyxl.worksheet.table import TableFormula
    t.tableColumns[1].totalsRowFormula = TableFormula(attr_text='SUBTOTAL(109,Sums[Amount])+$F$20')
    t.tableStyleInfo = TableStyleInfo(name=st.STYLE, showRowStripes=True)
    s.add_table(t)
    b.active = 1
    out = io.BytesIO()
    b.save(out)
    return out.getvalue()


def stands(v):
    return v.js("()=>{const s=Asc.editor.getJsApi().GetSheet('Work'),r=s.GetRange('B6');return {formula:r.GetFormula(),value:r.GetValue(),F20:s.GetRange('F20').GetValue(),F19:s.GetRange('F19').GetValue(),F21:s.GetRange('F21').GetValue()}}")


def table_of(data):
    z = zipfile.ZipFile(io.BytesIO(data))
    part = [z.read(n).decode() for n in z.namelist() if n.startswith('xl/tables/')][0]
    sheet = next(t for n in z.namelist() if n.startswith('xl/worksheets/sheet') for t in [z.read(n).decode()] if 'r="B6"' in t)
    return {'table': re.findall(r'<(?:totalsRowFormula)[^>]*>(.*?)</', part), 'cell': re.findall(r'<c r="B6".*?</c>', sheet)}


def total_once(browser, name, steps):
    v = st.Person(browser, data=total_book(), who='A')
    v.sheet('Work')
    print('CASE', name, flush=True)
    print('  at the opening', stands(v), flush=True)
    for step in steps:
        if step == 'delete':
            st.act(v, ['A', 'delrow', 'Work', 'A20:B20'])
        elif step == 'undo':
            st.act(v, ['A', 'undo'])
        elif step == 'type':
            st.act(v, ['A', 'type', 'Work', 'H8', 'qA0001z'])
        else:
            v.go('A3')
            v.js("(on)=>{Asc.editor.asc_changeFormatTableInfo('Sums',Asc.c_oAscChangeTableStyleInfo.rowTotal,on)}", step == 'total on')
        v.rest(1.5)
        print(f'  after {step}', stands(v), 'window', repr(v.box()), flush=True)
    v.picture('total-' + re.sub(r'\W+', '-', name))
    had = len(SAVES.get(v.ident, []))
    v.page.close()
    end = time.time() + 90
    while time.time() < end and len(SAVES.get(v.ident, [])) == had:
        time.sleep(1)
    time.sleep(1)
    (OUT / ('total-' + re.sub(r'\W+', '-', name) + '.xlsx')).write_bytes(FILES[v.ident])
    print('  saved', len(SAVES.get(v.ident, [])) > had, table_of(FILES[v.ident]), flush=True)
    w = st.Person(browser, ident=v.ident, who='A')
    w.sheet('Work')
    print('  opened again', stands(w), flush=True)
    for on in (False, True):
        w.go('A3')
        w.js("(on)=>{Asc.editor.asc_changeFormatTableInfo('Sums',Asc.c_oAscChangeTableStyleInfo.rowTotal,on)}", on)
        w.rest(1.5)
        print(f'  then total row {"on" if on else "off"}', stands(w), flush=True)


def total(browser):
    broke = 0
    for name, steps in {'only a cell typed': ['type'], 'row deleted': ['delete', 'type'], 'row deleted and undone': ['delete', 'undo', 'type'],
                        'undone, total row off and on': ['delete', 'undo', 'total off', 'total on', 'type'], 'total row off and on alone': ['total off', 'total on', 'type']}.items():
        try:
            total_once(browser, name, steps)
        except Exception as error:
            broke += 1
            print('  TRIAL BROKE', repr(error)[:700], flush=True)
        for context in list(browser.contexts):
            context.close()
    return broke


def main(which, *more):
    from playwright.sync_api import sync_playwright
    OUT.mkdir(exist_ok=True)
    threading.Thread(target=ThreadingHTTPServer(('0.0.0.0', 9000), Host).serve_forever, daemon=True).start()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        return 1 if (moved(browser, int(more[0])) if which == 'moved' else total(browser)) else 0


if __name__ == '__main__':
    sys.exit(main(*sys.argv[1:]))
