#!/usr/bin/env python3
"""A trial only, not for a release: what happens to filters in sheet views when a table is renamed. Made-up workbook, neutral words.

    rename_trial.py before <sdk-all.js>   inside the container: takes OFFICE-15 to 19 out again (the script as it was before them)
    rename_trial.py run <script name>     every case below; it prints what was seen and judges nothing
"""
import json
import sys
import threading
import time
import traceback
from http.server import ThreadingHTTPServer
from pathlib import Path

import filter_trial as t

STATE = """()=>{const s=Object.values(Asc.editor.getJsApi().GetActiveSheet()).find(x=>x&&typeof x==='object'&&Array.isArray(x.$e)&&'gf' in x);
  if(!s)return 'no sheet found';return {tables:s.$e.map(t=>t.Cp),views:(s.SQ||[]).map(v=>[v.name,(v.vT||[]).map(f=>f.Vp+': '+(f.wB||[]).length+' columns')])}}"""
WINDOW = """()=>{const d=document.querySelector('.filter-dlg.autofilter');if(!d)return 'no window';
  const words=[...document.querySelectorAll('#id-dlg-filter-values .item')].map(e=>e.innerText.trim()).filter(Boolean);
  const clear=[...d.querySelectorAll('li a, li, .menu-item')].filter(e=>/^clear/i.test(e.textContent.trim())).map(e=>e.className+' '+(e.parentElement||{}).className);
  return {words,'Clear is grey':clear.length?clear.some(c=>/disabled/.test(c)):'not found'}}"""


def window(v, cell='D2'):
    try:
        v.open_filter(cell)
        said = v.js(WINDOW)
    except Exception as error:
        said = 'did not open: ' + str(error).split('\n')[0][:120]
    v.page.keyboard.press('Escape')
    v.rest(1)
    v.page.keyboard.press('Escape')
    v.rest(1)
    return said


def look(cell='D2', open_it=True, **people):
    seen = {}
    for name, v in people.items():
        one = {'rows': t.rows(v), 'state': v.js(STATE)}
        if open_it:
            one['filter window'] = window(v, cell)
            one['state after the window'] = v.js(STATE)
        one.update({k: x for k, x in (('error window', v.window()), ('errors', [e[0] for e in v.errors[:3]])) if x})
        seen[name] = one
    return seen


def rename(v, old='Data', new='Data2'):
    v.go('D5')
    said = v.js('([a,b])=>String(Asc.editor.asc_changeDisplayNameTable(a,b))', [old, new], wait=6)
    return said


def undo(v):
    v.js('()=>{Asc.editor.asc_Undo()}', wait=6)


def pair(browser, hand=False):
    a = t.Visit(browser, t.book(views=t.view_xml(t.entry(1), 'Team 1') if hand else None))
    b = t.Visit(browser, None, a.ident, who='Second')
    return a, b


def steps(seen, name, do):
    """One step; an editor that stopped must not hide what was seen before."""
    try:
        seen[name] = do()
    except Exception as error:
        seen[name] = 'broke: ' + str(error).split('\n')[0][:160]


def two(windows, colleague=False):
    def run(browser):
        a, b = pair(browser)
        a.filter()
        b.filter(cell='D2', word='re')
        one, seen = (b if colleague else a), {}
        steps(seen, '0 both filtered', lambda: look(a=a, b=b))
        steps(seen, '1 renamed, returned', lambda: rename(one))
        steps(seen, '1 renamed', lambda: look(a=a, b=b, open_it=windows))
        steps(seen, '2 undo', lambda: undo(one))
        steps(seen, '2 rename undone', lambda: look(a=a, b=b))
        steps(seen, '3 renamed again, returned', lambda: rename(one))
        steps(seen, '3 b filters the stuck table by its first word', lambda: b.filter(search=False))
        steps(seen, '3 then', lambda: look(a=a, b=b))
        steps(seen, '4 buttons off', lambda: t.button(a, 'A5'))
        steps(seen, '4 buttons on', lambda: t.button(a, 'A5'))
        steps(seen, '4 off and on', lambda: look(a=a, b=b))
        steps(seen, '5 a filters', lambda: a.filter())
        steps(seen, '5 then', lambda: look(a=a, b=b))
        steps(seen, 'pictures', lambda: a.picture(f'two-{windows}-{colleague}'))
        return seen
    return run


def alone(hand=False, default=False):
    def run(browser):
        a = t.Visit(browser, t.book(views=t.view_xml(t.entry(1), 'Team 1') if hand else None))
        if hand:
            t.pick('Team 1')(a)
        if hand or default:
            t.past_our_page(a)
        a.filter()
        seen = {}
        steps(seen, '0 filtered', lambda: look(a=a))
        steps(seen, '1 renamed, returned', lambda: rename(a))
        steps(seen, '1 renamed', lambda: look(a=a))
        a.picture(f'alone-{hand}-{default}')
        steps(seen, '1 filtered by F', lambda: a.filter(cell='F2', word='n0'))
        steps(seen, '1 then', lambda: look(a=a))
        steps(seen, '2 undo of the filter', lambda: undo(a))
        steps(seen, '2 undo of the rename', lambda: undo(a))
        steps(seen, '2 then', lambda: look(a=a))
        return seen
    return run


def kept(browser):
    """A view with a name of its own is kept in the file: rename, save, open again."""
    a = t.Visit(browser, t.book(views=t.view_xml(t.entry(1), 'Team 1')))
    t.pick('Team 1')(a)
    t.past_our_page(a)
    a.filter()
    seen = {'renamed, returned': rename(a), 'state': a.js(STATE), 'rows': t.rows(a)}
    a.write('H5', 'before')
    seen['errors'], seen['file'] = [e[0] for e in a.errors[:3]], a.saved()
    again = t.Visit(browser, None, a.ident)
    steps(seen, 'opened again', lambda: look(again=again, open_it=False))
    t.pick('Team 1')(again)
    steps(seen, 'opened again, in the view', lambda: look(again=again))
    return seen


def other(name, do, cell='D2', first=None, after=None):
    """Two people with private filters; one does something else than renaming the table."""
    def run(browser):
        a, b = pair(browser)
        a.filter()
        b.filter(word='re')
        seen = {}
        if first:
            steps(seen, 'first', lambda: first(a))
        steps(seen, 'did', lambda: do(a))
        b.rest(4)
        steps(seen, 'then', lambda: look(cell=cell, a=a, b=b))
        steps(seen, 'a filters once more', lambda: a.filter(cell=cell, word='blue'))
        steps(seen, 'after that', lambda: look(cell=cell, a=a, b=b, open_it=False))
        if after:
            steps(seen, 'also', lambda: after(a, b))
        a.picture('other-' + name)
        return seen
    return run


def insert(what, cell):
    def do(v):
        v.go(cell)
        v.js('(o)=>{Asc.editor.asc_insertCells(Asc.c_oAscInsertOptions[o])}', what, wait=6)
    return do


def copy_table(v):
    v.go('A2:F%d' % t.LAST)
    v.js('()=>{Asc.editor.asc_enableKeyEvents(true)}')
    v.page.keyboard.press('Control+C')
    v.rest(3)
    v.go('N2')
    v.js('()=>{Asc.editor.asc_enableKeyEvents(true)}')
    v.page.keyboard.press('Control+V')
    v.rest(8)
    return v.js(STATE)


def copy_sheet(v):
    v.js('()=>{Asc.editor.asc_copyWorksheet(2,["Copy"],[1])}', wait=8)
    return v.js('()=>{const n=Asc.editor.asc_getWorksheetsCount();return [...Array(n).keys()].map(i=>Asc.editor.asc_getWorksheetName(i))}')


def on_the_copy(a, b):
    seen = {}
    for name, v in (('a', a), ('b', b)):
        v.js('()=>{const n=Asc.editor.asc_getWorksheetsCount();for(let i=0;i<n;i++)if(Asc.editor.asc_getWorksheetName(i)==="Copy")Asc.editor.asc_showWorksheet(i)}', wait=4)
        seen.update(look(**{name: v}))
    return seen


CASES = {
    'two people, windows opened after the rename': two(True),
    'two people, undone at once': two(False),
    'two people, the colleague renames': two(True, True),
    'one person alone': alone(),
    'one person alone, a view made by hand, past our page': alone(hand=True),
    'one person alone, Default, past our page': alone(default=True),
    'a kept view, saved and opened again': kept,
    'the sheet renamed': other('sheet', lambda v: v.js('()=>{Asc.editor.asc_renameWorksheet("Other")}', wait=6)),
    'a column put in before the table': other('column-before', insert('InsertColumns', 'A5'), 'E2'),
    'a column put in inside the table': other('column-inside', insert('InsertColumns', 'C5'), 'E2'),
    'rows put in inside the table': other('rows', insert('InsertRows', 'A4')),
    'the table renamed, then a column put in inside it': other('rename-column', insert('InsertColumns', 'C5'), 'E2', first=rename),
    'the table copied beside itself': other('copy-table', copy_table, after=lambda a, b: look(cell='Q2', a=a, b=b)),
    'the sheet copied': other('copy-sheet', copy_sheet, after=on_the_copy),
}


def before(path):
    import patch_sdkjs as p
    script = Path(path)
    text = script.read_text(encoding='utf-8', errors='surrogateescape')
    for old, new in p.LEFT_CHANGES + p.REDRAW_CHANGES + p.CLEAN_CHANGES + p.VIEW_CHANGES + p.WORDS_CHANGES:
        assert text.count(new) == 1, 'the correction is not in the script'
        text = text.replace(new, old)
    script.chmod(0o644)
    script.write_text(text, encoding='utf-8', errors='surrogateescape')
    p.refresh_gzip(script, script.read_bytes())
    for suffix in ('.bin', '.cache'):
        script.with_suffix(suffix).unlink(missing_ok=True)
    print('OFFICE-15 to 19 taken out again')


def main(which):
    from playwright.sync_api import sync_playwright
    t.OUT.mkdir(exist_ok=True)
    threading.Thread(target=ThreadingHTTPServer(('0.0.0.0', 9000), t.Host).serve_forever, daemon=True).start()
    everything = {}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for name, run in CASES.items():
            for _ in (1, 2):                     # a page now and then fails to load on a slow runner
                try:
                    seen = run(browser)
                    break
                except Exception:
                    seen = {'the trial broke': traceback.format_exc()[-700:]}
                    for c in browser.contexts:
                        for page in c.pages:
                            page.close()
            for c in browser.contexts:
                for page in c.pages:
                    page.close()
            everything[name] = seen
            print(f'== {which}: {name}', flush=True)
            for step, value in seen.items():
                print('   ', step, json.dumps(value, ensure_ascii=False), flush=True)
    (t.OUT / f'{which}.json').write_text(json.dumps(everything, indent=1))


if __name__ == '__main__':
    before(sys.argv[2]) if sys.argv[1] == 'before' else main(sys.argv[2])
