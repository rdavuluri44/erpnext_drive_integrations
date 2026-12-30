#!/usr/bin/env python3
"""Our editor page tried in the real editor we pin (P61, register OFFICE-1): the opening, the views and the one line people see.

GitHub runs it (`.github/workflows/editor-page-trial.yml`) with the made-up workbook, the file host and the visits of
`filter_trial.py`; nothing of ours is reached. Every case writes what it saw to the log and a picture to `out`.
"""
import io
import json
import re
import sys
import threading
import traceback
import zipfile
from http.server import ThreadingHTTPServer

import filter_trial as t

LINE = 'Your filter did not work just now. Try again.'
# Runs in the editor's frame before any script of its own: what is painted in every frame, who asks for a redraw and when.
WATCH = r"""
if (/spreadsheeteditor/.test(location.pathname)) {
  const S = window.SEEN = {frames: [], early: 0, asked: 0, opened: 0, tipOffAt: '', tip: false, bar: [], errors: []}; let open = false, masked = false;
  addEventListener('error', e => S.errors.push(String(e.message)));
  addEventListener('resize', e => { if (e.isTrusted) return; if (open) S.asked++; else S.early++; }, true);
  const wide = (q, side) => { const e = document.querySelector(q); return e ? Math.round(e.getBoundingClientRect()[side]) : -1; };
  const look = () => {
    const api = window.Asc && Asc.editor;
    if (api && api.asc_registerCallback && !api.watched) {
      api.watched = true;
      api.asc_registerCallback('asc_onDocumentContentReady', () => { open = true; S.opened++; });
      api.asc_registerCallback('asc_onCloseFile', () => { open = false; });
      const before = api.asc_setDocInfo; api.asc_setDocInfo = function (info) { S.info = info; return before.apply(this, arguments); };
    }
    try { if (!S.tipOffAt && Common.Utils.InternalSettings.get('sse-hide-sheet-view-tip')) S.tipOffAt = open ? 'after the opening' : 'while loading'; } catch (e) {}
    const mask = document.getElementById('loading-mask'); if (mask) masked = true;
    if (masked && !mask) {
      const now = JSON.stringify({left: wide('#left-menu', 'width'), right: wide('#right-menu', 'width'), sheet: [wide('#ws-canvas-outer', 'left'), wide('#ws-canvas-outer', 'right'), wide('#ws-canvas-outer', 'bottom')],
        tabs: wide('.box-tabs section.tabs', 'left'), name: (document.getElementById('box-doc-name') || {parentElement: {}}).parentElement.id, side: !!document.getElementById('cloud-strip-toggle')});
      if (S.frames[S.frames.length - 1] !== now) S.frames.push(now);
    }
    for (const e of document.querySelectorAll('.synch-tip-root')) if (/Sheet View mode/.test(e.textContent) && e.getBoundingClientRect().width) S.tip = true;
    const bar = document.getElementById('cloud-view-notice'), said = bar && getComputedStyle(bar).display !== 'none' ? bar.textContent : '';
    if ((S.bar[S.bar.length - 1] || '') !== said) S.bar.push(said);
    requestAnimationFrame(look);
  };
  requestAnimationFrame(look);
}
"""


class Watched:
    """The browser, with the watch in every page it opens."""
    def __init__(self, browser):
        self.browser, self.contexts = browser, browser.contexts

    def new_page(self, **k):
        page = self.browser.new_page(**k)
        page.add_init_script(WATCH)
        return page


def seen(v):
    return v.js('()=>({early:SEEN.early,asked:SEEN.asked,opened:SEEN.opened,frames:SEEN.frames,tipOffAt:SEEN.tipOffAt,tip:SEEN.tip,bar:SEEN.bar.filter(Boolean),errors:SEEN.errors})')


def views_by_sheet(data):
    """Every sheet's stored views and the words each one filters by."""
    z = zipfile.ZipFile(io.BytesIO(data))
    read = lambda n: z.read(n).decode('utf-8')
    names = dict((rid, name) for name, rid in re.findall(r'<sheet [^>]*?name="([^"]*)"[^>]*?r:id="([^"]*)"', read('xl/workbook.xml')))
    out = {}
    for tag in re.findall(r'<Relationship [^>]*>', read('xl/_rels/workbook.xml.rels')):
        rid, target = re.search(r' Id="([^"]*)"', tag).group(1), re.search(r' Target="([^"]*)"', tag).group(1).split('/')[-1]
        rels = f'xl/worksheets/_rels/{target}.rels'
        if rid not in names:
            continue
        parts = re.findall(r'(namedSheetView[^"/]*\.xml)"', read(rels)) if rels in z.namelist() else []
        text = ''.join(read(n) for n in z.namelist() if n.split('/')[-1] in parts and '_rels' not in n)
        out[names[rid]] = {name: sorted(re.findall(r'<x:filter val="(\w+)"', inner))
                           for name, inner in re.findall(r'<namedSheetView [^>]*?name="([^"]*)"[^>]*?(?:/>|>(.*?)</namedSheetView>)', text, re.S)}
    return out


def saved_views(v):
    v.saved()
    return views_by_sheet(t.SAVES[v.ident][-1])


def opening(browser, name):
    """The first picture is the last one, nothing is drawn before the document is there, and one redraw after it."""
    v = t.Visit(browser, t.book())
    v.picture(name)
    said = seen(v)
    said['side menu'] = v.js('()=>{const b=document.querySelector("#cloud-strip-toggle button");b.click();const r=document.querySelector("#view-right-menu>.tool-menu-btns");'
                             'const o=[...r.querySelectorAll("button")].filter(e=>e.getBoundingClientRect().height>0).map(e=>e.id||e.className.slice(0,20)).length;return o}')
    v.picture(name + '-side-menu')
    v.page.close()
    return said


def first_filter(browser, name):
    """The first filter of a visit: into a new own view, without a tip or a word about views, also when they leave it by hand."""
    v = t.Visit(browser, t.book())
    v.filter()
    said = {'views': v.views(), 'rows': t.rows(v)}
    v.js('()=>{Asc.editor.asc_setActiveNamedSheetView(null)}', wait=12)
    said.update(seen(v), windows=v.window())
    v.picture(name)
    v.page.close()
    return said


def colleagues_view(browser, name):
    """Second filters; Tester goes into Second's view and filters another column there."""
    v = t.Visit(browser, t.book())
    b = t.Visit(browser, None, v.ident, who='Second')
    b.filter()
    v.rest(4)
    v.js('()=>{Asc.editor.asc_setActiveNamedSheetView("Private - Second")}', wait=3)
    said = {'in theirs': t.rows(v)}
    v.open_filter('F2')
    v.frame.click('#id-sd-cell-search input')
    v.page.keyboard.type('n1', delay=80)
    v.rest(2)
    v.frame.locator('.filter-dlg.autofilter .btn.primary, .filter-dlg.autofilter button.primary').first.click()
    v.rest(8)
    said.update(seen(v), rows=t.rows(v), theirs=t.rows(b), views=v.views(), windows=v.window() + b.window())
    v.picture(name)
    b.page.close()
    said['file'] = saved_views(v)
    return said


def sheets(browser, name):
    """A filter on one sheet; then sheets are put in, moved, copied and deleted, and every one is looked at."""
    v = t.Visit(browser, t.book())
    v.filter()
    call = lambda code: v.js('()=>{Asc.editor.' + code + '}', wait=4)
    at = lambda sheet: v.js('(n)=>{const e=Asc.editor;for(let i=0;i<e.asc_getWorksheetsCount();i++)if(e.asc_getWorksheetName(i)===n)e.asc_showWorksheet(i)}', sheet, wait=2)
    everywhere = lambda: [at(n) for n in v.js('()=>{const e=Asc.editor,o=[];for(let i=0;i<e.asc_getWorksheetsCount();i++)o.push(e.asc_getWorksheetName(i));return o}')]
    at('Main')
    call('asc_insertWorksheet(["New"])')
    everywhere()
    call('asc_moveWorksheet(0,[Asc.editor.asc_getWorksheetsCount()-1])')
    everywhere()
    at('Main')
    call('asc_copyWorksheet(0,["Copy of Main"],[Asc.editor.asc_getActiveWorksheetIndex()])')
    everywhere()
    at('New')
    call('asc_deleteWorksheet()')
    everywhere()
    said = dict(seen(v), windows=v.window())
    v.picture(name)
    said['file'] = saved_views(v)
    return said


def opened_again(browser, name):
    """The file is opened again in the same tab (as after a lost connection), while the window changes its size all the time."""
    v = t.Visit(browser, t.book())
    v.write('H5', 'before')
    v.rest(6)
    # the page asks too: its own redraw (the file name's width), and the editor's layout
    v.js('''()=>{window.PUSH=setInterval(()=>{dispatchEvent(new Event('resize'));Asc.editor.asc_Resize()},40)}''')
    v.rest(1)
    v.js('()=>{Asc.editor.asc_refreshFile(SEEN.info)}')
    for i in range(24):
        v.page.set_viewport_size({'width': 1500 - 20 * (i % 5), 'height': 900 - 15 * (i % 4)})
        v.rest(.25)
    v.rest(12)
    v.js('()=>{clearInterval(PUSH)}')
    v.page.set_viewport_size({'width': 1300, 'height': 800})
    v.rest(3)
    said = dict(seen(v), windows=v.window(), cell=v.value('H5'))
    v.picture(name)
    v.js('()=>{Asc.editor.asc_showWorksheet(1)}', wait=2)
    v.filter()
    said.update(rows=t.rows(v), views=v.views(), sheet=v.js('()=>Math.round(document.getElementById("ws-canvas-outer").getBoundingClientRect().right)-innerWidth'))
    v.picture(name + '-filtered')
    v.page.close()
    return said


def refused(browser, name):
    """Second has View manager open, so ONLYOFFICE makes no view: one line, no button, gone by itself; afterwards it works."""
    v = t.Visit(browser, t.book())
    b = t.Visit(browser, None, v.ident, who='Second')
    b.filter()                                      # View manager holds the sheet's views, so there is one
    b.frame.locator('a[data-tab="view"]').first.click()
    b.rest(2)
    b.frame.locator('#slot-btn-sheet-view button').last.click()
    b.rest(1)
    b.frame.get_by_text('View manager', exact=True).last.click()
    b.rest(3)
    v.filter(wait=22)
    v.picture(name)
    said = {'rows': t.rows(v), 'line': v.js('()=>{const b=document.getElementById("cloud-view-notice");return b?[b.innerText,getComputedStyle(b).display!=="none",b.querySelectorAll("button").length]:[]}')}
    v.rest(8)
    said['line later'] = v.js('()=>{const b=document.getElementById("cloud-view-notice");return !!b&&getComputedStyle(b).display!=="none"}')
    b.page.keyboard.press('Escape')
    b.rest(3)
    v.page.keyboard.press('Escape')
    v.js('()=>{[...document.querySelectorAll(".asc-window .btn.primary, .asc-window button")].filter(e=>/OK/i.test(e.innerText)).forEach(e=>e.click())}', wait=1)
    v.filter(wait=20)
    said.update(seen(v), **{'rows, tried again': t.rows(v), 'views': v.views()})
    v.picture(name + '-again')
    b.page.close()
    v.page.close()
    return said


quiet = lambda s: s['early'] == 0 and not s['tip'] and s['tipOffAt'] == 'while loading' and not s['errors']
CASES = {
    'the opening': (opening, lambda s: quiet(s) and s['asked'] == 1 and len(s['frames']) == 1 and s['side menu'] > 5 and not s['bar']),
    'the first filter of a visit': (first_filter, lambda s: quiet(s) and s['views'] == ['Private - Tester *'] and s['rows'] == [4, 6, 10, 12] and not s['bar'] and not s['windows']),
    'a filter in a colleague\'s view': (colleagues_view, lambda s: quiet(s) and s['in theirs'] == [4, 6, 10, 12] == s['theirs'] and s['rows'] == [3, 7, 11, 15] and not s['bar'] and not s['windows']
                                        and s['file']['Sheet1'] == {'Private - Second': ['khaki', 'khan'], 'Private - Tester': ['n1']}),
    'sheets put in, moved, copied, deleted': (sheets, lambda s: quiet(s) and not s['bar'] and not s['windows'] and s['file'] == {'Main': {}, 'Copy of Main': {}, 'Sheet1': {'Private - Tester': ['khaki', 'khan']}}),
    'the file opened again in the tab': (opened_again, lambda s: not s['errors'] and not s['windows'] and s['opened'] == 2 and s['cell'] == 'before' and not s['tip']
                                         and s['rows'] == [4, 6, 10, 12] and s['views'] == ['Private - Tester *'] and -20 < s['sheet'] <= 0),
    'no view can be made': (refused, lambda s: s['line'] == [LINE, True, 0] and not s['line later'] and s['rows'] == [1, 2, 3, 4] and s['bar'] == [LINE] and s['rows, tried again'] == [4, 6, 10, 12]),
}


def main():
    from playwright.sync_api import sync_playwright
    t.OUT.mkdir(exist_ok=True)
    threading.Thread(target=ThreadingHTTPServer(('0.0.0.0', 9000), t.Host).serve_forever, daemon=True).start()
    failed, before = [], t.in_log()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for number, (name, (run, right)) in enumerate(CASES.items(), 1):
            for attempt in (1, 2):               # a page now and then fails to load on a slow runner; a wrong answer is not asked twice
                try:
                    said = run(Watched(browser), f'page-{number}')
                    good = bool(right(said))
                    break
                except Exception:
                    said, good = {'the trial broke': traceback.format_exc()[-900:]}, False
                    for page in [page for c in browser.contexts for page in c.pages]:
                        page.screenshot(path=t.OUT / f'page-{number}-broke{attempt}.png')
                        page.close()
            print(('ok    ' if good else 'WRONG ') + name + '\n      ' + json.dumps(said), flush=True)
            if not good:
                failed.append(name)
    if t.in_log() != before:
        failed.append("the server's log has a changesError")
    print('RESULT', 'wrong: ' + '; '.join(failed) if failed else 'all right')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
