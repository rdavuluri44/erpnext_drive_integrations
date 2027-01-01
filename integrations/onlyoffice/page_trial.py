#!/usr/bin/env python3
"""Our editor page tried in the real editor we pin (P61, register OFFICE-1): the opening, the views and the one line people see.

GitHub runs it (`.github/workflows/editor-page-trial.yml`) with the made-up workbook, the file host and the visits of
`filter_trial.py`; nothing of ours is reached. Every case writes what it saw to the log and a picture to `out`.
"""
import io
import json
import re
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
import zipfile
from http.server import ThreadingHTTPServer
from pathlib import Path

import filter_trial as t
import table_trial as tables

LINE = 'Your filter did not work just now. Try again.'
# ONLYOFFICE's own window when somebody else is making or changing a view on the sheet at that moment (LockedEditView)
BEING_EDITED = 'The existing sheet view cannot be edited and the new ones cannot be created at the moment as some of them are being edited.'
# Runs in the editor's frame before any script of its own: what is painted in every frame, who asks for a redraw and when.
# Our page looks into that frame early. When its document has not come yet, the browser runs this in the empty one before it, keeps the window for the
# real one and does not run it again. So it waits for the right address, and begins once for each document.
WATCH = r"""
(() => { const put = location.href.split('?')[0]; let seen = null; const begin = () => {
  if (seen === document || !/spreadsheeteditor/.test(location.pathname)) return;
  seen = document;
  const S = window.SEEN = {frames: [], early: 0, asked: 0, opened: 0, tipOffAt: '', tip: false, bar: [], errors: [], put}; let open = false, masked = false;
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
}; begin(); setInterval(begin, 2); })();
"""

READ_ONLY = set()
# Private views are left out at an opening only by the script part (register OFFICE-16); the two are released together.
STARTS_CLEAN = (Path(__file__).parent / 'source/50-own-rules.patch').exists()
STORED = ['Team %d' % n for n in range(1, 24)] + ['View3', 'Private - Person']


class Host(t.Host):
    def answer(self, code=200, body=b'', kind='application/json', **heads):
        if b'"UserCanWrite"' in body and self.path.split('?')[0].split('/')[-1] in READ_ONLY:
            body = json.dumps(dict(json.loads(body), UserCanWrite=False, ReadOnly=True)).encode()
        if b'"UserFriendlyName"' in body:        # "Tester~2" is another person (another id) with the same name
            said = json.loads(body)
            body = json.dumps(dict(said, UserFriendlyName=said['UserFriendlyName'].split('~')[0], **({'IsAnonymousUser': True} if said['UserFriendlyName'].startswith('Guest') else {}))).encode()
        super().answer(code, body, kind, **heads)


class Watched:
    """The browser, with the watch in every page it opens."""
    def __init__(self, browser, **more):
        self.browser, self.contexts, self.more = browser, browser.contexts, more

    def new_page(self, **k):
        page = self.browser.new_page(**k, **self.more)
        page.add_init_script(WATCH)
        page.loads = []                  # how often the editor's own page was asked for: once, or somebody waits twice
        page.on('request', lambda r: r.is_navigation_request() and 'spreadsheeteditor' in r.url.split('?')[0] and page.loads.append(r.url))
        return page


def seen(v):
    said = v.js('()=>({early:SEEN.early,asked:SEEN.asked,opened:SEEN.opened,frames:SEEN.frames,tipOffAt:SEEN.tipOffAt,tip:SEEN.tip,bar:SEEN.bar.filter(Boolean),errors:SEEN.errors,put:SEEN.put})')
    return dict(said, loads=len(v.page.loads))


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
    v.page.keyboard.type('n0', delay=80)
    v.rest(2)
    v.frame.locator('.filter-dlg.autofilter .btn.primary, .filter-dlg.autofilter button.primary').first.click()
    v.rest(8)
    said.update(seen(v), rows=t.rows(v), theirs=t.rows(b), views=v.views(), windows=v.window() + b.window())
    v.picture(name)
    b.page.close()
    said['file'] = saved_views(v)
    return said


def renamed(browser, name):
    """Both have a filter on when the first one renames the table (register OFFICE-21): the filter window offers every word again to both, "Clear" too, and
    each can choose other words at once, without clearing first; then the other one renames it back."""
    v, b = tables.pair(browser)
    whole = lambda: [tables.look(v), tables.look(b)]
    said = {'before': whole()}
    tables.rename(v)
    said['renamed'] = whole()
    v.picture(name)
    v.filter(word='blue')
    b.filter(word='green')
    said['both filter again'] = whole()
    tables.rename(b, 'Data', 'Data2')
    said['back to the old name'] = whole()
    v.js('()=>{Asc.editor.asc_clearFilter()}', wait=5)
    said['the first clears'] = [t.rows(v), t.rows(b)]
    said.update(seen(v), **{'errors, the other': seen(b)['errors'], 'windows': v.window() + b.window()})
    b.page.close()
    v.page.close()
    return said


def right_renamed(s):
    again = s['both filter again']
    return (s['before'] == s['renamed'] == [[t.KH, tables.FULL], [tables.RE, tables.FULL]] and again[0] == [[5, 11, 17, 23], tables.FULL] and again[1][1] == tables.FULL
            and again[1][0] not in (tables.RE, t.ALL, again[0][0]) and s['back to the old name'] == again and s['the first clears'] == [t.ALL, again[1][0]]
            and quiet(s) and not s['errors, the other'] and not s['bar'] and not s['windows'])


def same_name(browser, name):
    """Two people with the same full name in one file: the second one's filter leaves the first one's rows alone."""
    v = t.Visit(browser, t.book())
    v.filter()
    b = t.Visit(browser, None, v.ident, who='Tester~2')
    b.rest(4)
    said = {'the second starts with': t.rows(b)}
    b.open_filter('F2')
    b.frame.click('#id-sd-cell-search input')
    b.page.keyboard.type('n0', delay=80)
    b.rest(2)
    b.frame.locator('.filter-dlg.autofilter .btn.primary, .filter-dlg.autofilter button.primary').first.click()
    b.rest(8)
    said['seconds'] = 8
    while len(b.views()) < 2 and said['seconds'] < 30:       # ONLYOFFICE may still hold the first person's view; our page tries again after about 14 s
        b.rest(2)
        said['seconds'] += 2
    b.rest(2)
    said.update(seen(b), first=t.rows(v), second=t.rows(b), views=b.views(), windows=v.window() + b.window())
    b.picture(name)
    b.page.close()
    v.page.close()
    return said


def read_and_close(x):
    """ONLYOFFICE's windows on this page: their texts, each closed with its button as a person does."""
    texts = []
    while x.window() and len(texts) < 5:
        box = x.frame.locator('.asc-window:visible', has=x.frame.locator('.info-box')).last
        texts.append(' '.join(box.locator('.info-box').inner_text().split()))
        box.locator('.btn.primary, button.primary').first.click()
        x.rest(1)
    return texts


def right_at_once(s):
    """One of the two may be refused, with the one window we know. Whoever still sees every row after that has our line, and filters again. Any other window is wrong."""
    told, again, lines = s['windows'], s['filtered again'], s['our line']
    return (not s['errors'] and not s["the second one's page"] and s['rows'] == [[4, 6, 10, 12], [2, 6, 10, 14]]
            and s['rows, next filter'] == [[6, 12, 18, 24], [4, 8, 12, 16]] and s['in'] == s['in, next filter'] and len(s['views']) == 2
            and len(s['in'][0]) == len(s['in'][1]) == 1 and s['in'][0] != s['in'][1]
            and all(text == BEING_EDITED for texts in told for text in texts)
            and all(lines[i] == ([LINE] if again[i] else []) and (told[i] or not again[i]) for i in (0, 1)))


def same_name_at_once(browser, name):
    """Two people with the same full name filter at the very same moment, before the editor's list of people is complete: each one keeps their own view and rows, also at the next filter."""
    v = t.Visit(browser, t.book())
    b = t.Visit(browser, None, v.ident, who='Tester~2')
    both = (v, 'D2', 'kh'), (b, 'F2', 'n0')
    for x, cell, word in both:
        x.js("()=>{const u=SSE.getCollection('Common.Collections.Users');u.filter=()=>[];setTimeout(()=>{delete u.filter},30000)}")
        x.open_filter(cell)
        x.frame.click('#id-sd-cell-search input')
        x.page.keyboard.type(word, delay=80)
        x.rest(2)
    at = v.js('()=>Date.now()+1500')
    for x, _, _ in both:
        x.js("(at)=>{setTimeout(()=>{document.querySelector('.filter-dlg.autofilter .btn.primary, .filter-dlg.autofilter button.primary').click()},at-Date.now())}", at)
    said, waited, told, again = {}, 0, [[], []], [False, False]
    active = lambda: [[n for n in x.views() if n.endswith(' *')] for x in (v, b)]

    def look():
        for texts, x in zip(told, (v, b)):
            texts += read_and_close(x)
    while waited < 40 and (t.rows(v) == t.ALL or t.rows(b) == t.ALL):          # one of the two may be refused at first; our page tries again
        v.rest(2)
        waited += 2
        look()
    v.rest(3)
    look()
    said['rows at first'] = [t.rows(v), t.rows(b)]
    for i, (x, cell, word) in enumerate(both):                                 # refused, and our page gave up after its 20 seconds: the person filters again
        if told[i] and said['rows at first'][i] == t.ALL:
            again[i] = True
            x.filter(cell=cell, word=word, wait=16)
            look()
    said.update(waited=waited, rows=[t.rows(v), t.rows(b)], **{'in': active()})
    v.filter(word='khan')                                                      # the next filter: in the same own view
    b.filter(cell='F2', word='n2')
    look()
    said.update(seen(v), windows=told, **{'filtered again': again, 'our line': [seen(x)['bar'] for x in (v, b)], 'rows, next filter': [t.rows(v), t.rows(b)], 'in, next filter': active(), 'views': v.views(), "the second one's page": seen(b)['errors']})
    b.picture(name)
    b.page.close()
    v.page.close()
    return said


def in_the_list(browser, name):
    """Our page knows the list of people is there by the person's own entry. So everybody must find themselves in it, by the id our page has: signed in, a guest by a link, without the right to edit."""
    look = '''()=>{const u=SSE.getController('Main').appOptions.user,l=SSE.getCollection('Common.Collections.Users').map(p=>String(p.get('idOriginal')));
      return {id:String(u.id),name:u.fullname,anonymous:!!u.anonymous,guest:!!u.guest,list:l,own:l.includes(String(u.id))}}'''
    said, open_ones = {}, []
    v = t.Visit(browser, t.book())
    open_ones.append(v)
    said['signed in'] = v.js(look)
    for kind, who in (('the same name', 'Tester~2'), ('a guest by a link', 'Guest'), ('without the right to edit', 'Second')):
        if who == 'Second':
            READ_ONLY.add(v.ident)
        x = t.Visit(browser, None, v.ident, who=who)
        open_ones.append(x)
        said[kind] = x.js(look)
    x.picture(name)
    for kind, one in said.items():
        print(f"      IN THE LIST {kind}: {'yes' if one['own'] else 'NO'}, id {one['id']}, list {one['list']}", flush=True)
    for x in reversed(open_ones):
        x.page.close()
    return said


# The editor's list of people, kept empty from the first moment on until `window.PEOPLE` says otherwise
NO_LIST = """const hide=setInterval(()=>{let u;try{u=SSE.getCollection('Common.Collections.Users')}catch(e){}if(!u)return;clearInterval(hide);
const real=u.filter;window.HID=0;u.filter=function(){if(window.PEOPLE)return real.apply(this,arguments);HID++;return []}},1)"""


class Without:
    """The browser with one more script in every page it opens."""
    def __init__(self, browser, script):
        self.browser, self.contexts, self.script = browser, browser.contexts, script

    def new_page(self, **k):
        page = self.browser.new_page(**k)
        page.add_init_script(self.script)
        return page


def late_list(browser, name):
    """The first person has filtered. A second one with the same full name joins and filters at once, and the page looks before the editor's list of people is there; it comes 4 seconds later."""
    v = t.Visit(browser, t.book())
    v.filter()
    b = t.Visit(Without(browser, NO_LIST), None, v.ident, who='Tester~2')
    active = lambda x: [n for n in x.views() if n.endswith(' *')]
    said = {'looked while the list was not there': b.js('()=>HID>0'), 'the second starts with': t.rows(b), 'the second starts in': active(b)}
    b.filter(cell='F2', word='n0', wait=4)
    said['while it waits'] = [t.rows(v), active(b), len(b.views())]
    b.js('()=>{window.PEOPLE=true}')
    waited = 0
    while t.rows(b) == t.ALL and waited < 30:
        b.rest(2)
        waited += 2
    b.rest(3)
    v.filter(word='khan')
    said.update(seen(b), waited=waited, first=t.rows(v), second=t.rows(b), views=b.views(), windows=v.window() + b.window(), **{"the first one's page": seen(v)['errors'], 'the first one is in': active(v)})
    b.picture(name)
    b.page.close()
    v.page.close()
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


# Which of the editor's inner objects hold which others, by their shortened names: the workbook must be one and the same everywhere.
LINKS = """()=>{const a=Asc.editor,out=[],is=x=>x&&typeof x==='object'&&!Array.isArray(x)&&!(x instanceof Node)&&x!==window;
  const own=Object.keys(a).filter(k=>is(a[k])&&a[k]!==a);
  for(const x of own)for(const k of Object.keys(a[x])){const v=a[x][k];if(is(v)&&v!==a)for(const y of own)if(y!==x&&a[y]===v)out.push(x+'.'+k+'='+y)}return out}"""


class Line:
    """The editor's connection to its server: what is said on it, and cut off when wanted."""
    def __init__(self, browser):
        self.browser, self.contexts, self.cut, self.said, self.open = browser, browser.contexts, False, [], []

    def new_page(self, **k):
        page = Watched(self.browser, service_workers='block').new_page(**k)
        page.route_web_socket(re.compile('.*'), self.connect)
        page.on('request', lambda r: 'Editor.bin' in r.url and self.said.append('download'))
        return page

    def connect(self, ws):
        if self.cut:
            return ws.close()
        server = ws.connect_to_server()

        def back(text):
            for kind in ('documentOpen', 'waitAuth', 'updateversion', 'refreshFile', 'reopen'):
                if isinstance(text, str) and kind in text:
                    self.said.append(kind)
            ws.send(text)
        ws.on_message(server.send)
        server.on_message(back)
        self.open.append((ws, server))

    def off(self, noticed=True):
        """noticed: the server sees at once that the person is gone; otherwise it still waits for them, as after a pulled cable."""
        self.cut = True
        for ws, server in self.open:
            if noticed:
                server.close()
            ws.close()
        self.open.clear()


def server_up():
    end = time.time() + 300
    while time.time() < end:
        try:
            if urllib.request.urlopen(t.EDITOR + '/healthcheck', timeout=5).read() == b'true':
                return time.sleep(20)
        except OSError:
            pass
        time.sleep(4)
    raise RuntimeError('the server did not come back')


CELL = "(c)=>{Asc.editor.asc_findCell(c);return Asc.editor.asc_getCellInfo().asc_getText()}"


def line_lost(how, typed=True, noticed=False):
    """The connection is really cut: is everything that was typed still there? What was typed long before the cut, just before it (not waited for), and after
    the line came back: on this screen, on a colleague's, in the saved file. how: 5 or 60 seconds; 'restart' (the server); 'newer' (long enough
    for the server to save, and a colleague changes the file meanwhile). typed: something is typed just before the cut. Filters come last."""
    def run(browser, name):
        line = Line(browser.browser)
        v = t.Visit(line, t.book())
        v.write('H5', 'long before')
        v.rest(8)
        links, first, line.said = v.js(LINKS), line.said, []
        if typed:
            v.go('H6')
            v.page.keyboard.type('just before')
            v.page.keyboard.press('Enter')
            v.rest(1)
        if how == 'restart':
            subprocess.run(['docker', 'restart', '-t', '300', 'editor'], check=True, capture_output=True)
            server_up()
            v.rest(60)
        else:
            line.off(noticed)
            v.rest(how if how != 'newer' else 60)
            if how == 'newer':
                c = t.Visit(browser, None, v.ident, who='Second')
                c.write('H10', 'by a colleague')
                c.saved()
            line.cut = False
            v.rest(75)
        v.picture(name)
        said = {'said at first': first, 'said': line.said, 'opened': v.js('()=>SEEN.opened'), 'window': v.window(), 'message': v.js('()=>[...document.querySelectorAll(".notification-popup,.asc-window.notification,.asc-window.alert,.asc-window.modal")].map(e=>e.innerText).join(" ").slice(0,400)')}
        after = v.js(LINKS)
        said['links lost'] = [k for k in links if k not in after]
        v.js('()=>{Asc.editor.asc_showWorksheet(1)}', wait=2)
        for cell in ('H7', 'H8', 'H9'):
            v.go(cell)
            v.page.keyboard.type('after ' + cell)
            v.page.keyboard.press('Enter')
            v.rest(4)
        cells = ['H5', 'H6', 'H7', 'H8', 'H9'] + (['H10'] if how == 'newer' else [])
        said['screen'] = [v.js(CELL, c) for c in cells]
        v.picture(name + '-typed')
        b = t.Visit(browser, None, v.ident, who='Second')
        said['colleague'] = [b.js(CELL, c) for c in cells]
        b.page.close()
        try:
            v.filter(wait=24)
            said['filtered'] = v.js('()=>(document.getElementById("statusbar").innerText.match(/\\d+ of \\d+/)||[""])[0]')
            said['views'] = v.views()
        except Exception as e:
            said['filter'] = str(e)[:200]
        said.update(errors=v.errors, line=v.js('()=>SEEN.bar.filter(Boolean)'))
        if how == 'newer':
            said['NOT CHECKED'] = 'the filter: the sheet can still be locked by the colleague, in the untouched editor as well (30 Dec 2026)'
        v.picture(name + '-filtered')
        v.saved()
        again = t.Visit(browser, None, v.ident)
        said['opened again'] = [again.js(CELL, c) for c in cells]
        again.page.close()
        return said
    want = ['long before', 'just before' if typed else '', 'after H7', 'after H8', 'after H9'] + (['by a colleague'] if how == 'newer' else [])
    return run, lambda s: s['screen'] == s['colleague'] == s['opened again'] == want and not s['links lost'] and not s['errors'] and (how == 'newer' or s.get('filtered') == '616 of 1848')


def opened_again(browser, name):
    """The file is opened again in the same tab (as after a lost connection), and the window grows while the file is still on its way: rows are
    drawn that were never measured, without styles. The download is held for two seconds, as on a slow line."""
    # their service worker answers for the file from its own store, past the hold below
    line = Line(browser.browser)
    v = t.Visit(line, t.book())
    v.write('H5', 'before')
    v.rest(6)
    held = []

    def hold(route):
        held.append(1)
        time.sleep(2)
        route.continue_()
    v.page.route(re.compile(r'Editor\.bin'), hold)
    v.js('''()=>{const f=frameElement;let n=0;f.style.height='420px';f.style.width='800px';window.GREW=0;
      Asc.editor.asc_registerCallback('asc_onCloseFile',()=>{const g=setInterval(()=>{GREW++;f.style.height=(420+n*9)+'px';f.style.width=(800+n*14)+'px';dispatchEvent(new Event('resize'));
        if(++n>45){clearInterval(g);f.style.height='';f.style.width=''}},40)})}''', wait=2)
    links = v.js(LINKS)
    v.js('()=>{Asc.editor.asc_refreshFile(SEEN.info)}', wait=16)
    text = lambda cell: v.js('(c)=>{Asc.editor.asc_findCell(c);return Asc.editor.asc_getCellInfo().asc_getText()}', cell)
    said = {'said': line.said, 'held': len(held), 'grew': v.js('()=>GREW')}
    after = v.js(LINKS)
    said['links lost'], said['links new'] = [k for k in links if k not in after], [k for k in after if k not in links]
    v.js('()=>{Asc.editor.asc_showWorksheet(1)}', wait=2)
    said.update(seen(v), windows=v.window(), cell=text('H5'))
    v.picture(name)
    if not said['windows']:
        v.js('''()=>{const api=Asc.editor;window.CALLS=[];for(const n of ['asc_addNamedSheetView','asc_setActiveNamedSheetView','asc_deleteNamedSheetViews']){const was=api[n];api[n]=function(a){
          const said={call:n,with:typeof a==='string'?a:a===null?null:typeof a};CALLS.push(said);try{return was.apply(this,arguments)}catch(e){said.threw=String(e.stack).slice(0,900);throw e}}}}''')
        v.filter(wait=24)
        said['active, asked by sheet'] = v.js('()=>[0,1].map(n=>Asc.editor.asc_getActiveNamedSheetView(n))')
        said.update(calls=v.js('()=>CALLS'), thrown=v.errors, **{'errors after': v.js('()=>SEEN.errors'), 'line': v.js('()=>SEEN.bar.filter(Boolean)')})
        # GetActiveSheet of their own macro language still answers for the file as it was: read the screen
        said.update(views=v.views(), filtered=v.js('()=>(document.getElementById("statusbar").innerText.match(/\\d+ of \\d+/)||[""])[0]'),
                    sheet=v.js('()=>Math.round(document.getElementById("ws-canvas-outer").getBoundingClientRect().right)-innerWidth'))
        v.picture(name + '-filtered')
    v.page.close()
    return said


def refused(browser, name):
    """ONLYOFFICE makes no view (it does so while somebody else is changing views): one line, no button, gone by itself; afterwards it works."""
    v = t.Visit(browser, t.book())
    v.js('()=>{window.MAKE=Asc.editor.asc_addNamedSheetView;Asc.editor.asc_addNamedSheetView=function(){}}')
    v.filter(wait=22)
    v.picture(name)
    said = {'rows': t.rows(v), 'line': v.js('()=>{const b=document.getElementById("cloud-view-notice");return b?[b.innerText,getComputedStyle(b).display!=="none",b.querySelectorAll("button").length]:[]}')}
    v.rest(8)
    said['line later'] = v.js('()=>{const b=document.getElementById("cloud-view-notice");return !!b&&getComputedStyle(b).display!=="none"}')
    v.js('()=>{Asc.editor.asc_addNamedSheetView=MAKE}')
    v.filter(wait=16)
    said.update(seen(v), **{'rows, tried again': t.rows(v), 'views': v.views()})
    v.picture(name + '-again')
    v.page.close()
    return said


def many_views(browser, name):
    """25 stored views on the sheet: the filter still goes into the person's own one, the 26th, and nobody else sees it."""
    v = t.Visit(browser, t.book(views=t.view_xml('', *STORED)))
    b = t.Visit(browser, None, v.ident, who='Second')
    said = {'stored': len([n for n in v.views() if n in STORED])}
    v.filter()
    said.update(seen(v), rows=t.rows(v), theirs=t.rows(b), views=len(v.views()), active=[n for n in v.views() if n.endswith('*')], windows=v.window())
    v.picture(name)
    b.page.close()
    file = v.saved()
    said['filter for everybody'], said['own in the file'] = file.get('default filter'), file.get('views', {}).get(t.OWN)
    again = t.Visit(browser, None, v.ident)
    said['opened again'] = [n.rstrip(' *') for n in again.views()]
    said['rows, opened again'] = t.rows(again)
    again.page.close()
    return said


def no_name(browser, name):
    """The new view never gets its name: it goes again, the filter is not applied, and the file holds only what was there."""
    v = t.Visit(browser, t.book(views=t.view_xml('', 'View3', 'By hand')))
    v.js('()=>{window.NAMED=0;Asc.CT_NamedSheetView.prototype.asc_setName=function(){NAMED++}}')
    v.filter(wait=9)
    said = {'line': seen(v)['bar'], 'names asked for': v.js('()=>NAMED'), 'rows': t.rows(v)}
    v.picture(name)
    v.filter(wait=12)
    v.write('H5', 'typed')
    said.update(seen(v), views=v.views(), windows=v.window())
    said['file'] = saved_views(v)
    return said


def protected(browser, name):
    """What is left: on a protected sheet that allows filters, our page makes no view (as agreed on 22 December 2026)."""
    import openpyxl
    book = openpyxl.load_workbook(io.BytesIO(t.book('range')))
    book['Sheet1'].protection.sheet, book['Sheet1'].protection.autoFilter = True, False      # False: not locked
    raw = io.BytesIO()
    book.save(raw)
    v = t.Visit(browser, raw.getvalue())
    b = t.Visit(browser, None, v.ident, who='Second')
    v.filter()
    said = dict(seen(v), rows=t.rows(v), theirs=t.rows(b), views=v.views(), windows=v.window())
    v.picture(name)
    b.page.close()
    v.page.close()
    return said


def may_not_edit(browser, name):
    """A person without the right to edit cannot filter for others."""
    v = t.Visit(browser, t.book())
    READ_ONLY.add(v.ident)
    b = t.Visit(browser, None, v.ident, who='Second')
    try:
        b.filter(wait=22)
        said = {'menu': True}
    except Exception:
        said = {'menu': False}
        b.js('()=>{Asc.editor.asc_reapplyAutoFilter("Data")}', wait=22)
    said.update(seen(b), rows=t.rows(b), theirs=t.rows(v), views=v.views(), windows=b.window())
    b.picture(name)
    b.page.close()
    v.page.close()
    return said


def password(browser, name):
    """What the editor offers on its Protection tab and what a file saved with a password is for the file rule (P17). It only looks."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'mail/filter'))
    import file_rule
    known = set(t.FOUND)
    v, said = t.Visit(browser, t.book()), {}
    v.js('()=>{const tab=document.querySelector("[data-tab=protect]"); if(tab) tab.click()}', wait=2)
    said['on the tab'] = v.js('()=>[...document.querySelectorAll("#toolbar section.panel.active button, [data-tab=protect].panel button")].filter(e=>e.getBoundingClientRect().width).map(e=>e.innerText.trim()).filter(Boolean)')
    v.picture(name)
    button = v.frame.locator('#toolbar section.panel.active button:visible', has_text='Encrypt').first
    said['the button is there'] = bool(button.count())
    if button.count():
        button.click()
        v.rest(2)
        boxes = v.frame.locator('.asc-window input[type=password], .asc-window .form-control:visible')
        said['the window says'] = v.js('()=>[...document.querySelectorAll(".asc-window")].filter(e=>e.getBoundingClientRect().width).map(e=>e.innerText.replace(/\\s+/g," ")).join(" | ")')
        for n in range(min(2, boxes.count())):
            boxes.nth(n).click()
            v.page.keyboard.type('made-up-1')
        v.picture(name + '-window')
        v.frame.locator('.asc-window .btn.primary, .asc-window button.primary').first.click()
        v.rest(5)
        v.write('H5', 'after the password')
    v.page.close()
    end = time.time() + 100
    while time.time() < end and not t.SAVES.get(v.ident):
        time.sleep(2)
    data = (t.SAVES.get(v.ident) or [b''])[-1]
    if data[:4].hex() == 'd0cf11e0' and t.UNTIDY not in known:
        t.FOUND.discard(t.UNTIDY)       # a locked workbook cannot be read, and here it should not be
    said.update(saved=len(data), begins=data[:4].hex(), rule=file_rule.look(io.BytesIO(data), ['a.xlsx'], file_rule.KINDS) if data else None)
    return said


with_sheet = lambda s: [f for f in s['frames'] if json.loads(f)['sheet'][0] >= 0]      # before it ONLYOFFICE shows an empty window
quiet = lambda s: s['loads'] == 1 and s['early'] == 0 and not s['tip'] and s['tipOffAt'] == 'while loading' and not s['errors']
CASES = {
    'the opening': (opening, lambda s: quiet(s) and s['asked'] == 1 and len(with_sheet(s)) == 1 and s['side menu'] > 5 and not s['bar']),
    'the first filter of a visit': (first_filter, lambda s: quiet(s) and s['views'] == ['Private - Tester *'] and s['rows'] == [4, 6, 10, 12] and not s['bar'] and not s['windows']),
    'a filter in a colleague\'s view': (colleagues_view, lambda s: quiet(s) and s['in theirs'] == [4, 6, 10, 12] == s['theirs'] and s['rows'] == [2, 6, 10, 14] and not s['bar'] and not s['windows']
                                        and s['file']['Sheet1'] == {'Private - Second': ['khaki', 'khan'], 'Private - Tester': ['n0']}),
    'renamed by one of two people who filter it': (renamed, right_renamed),
    'two people with the same name': (same_name, lambda s: quiet(s) and not s['bar'] and not s['windows'] and s['the second starts with'] == [1, 2, 3, 4] and s['first'] == [4, 6, 10, 12]
                                       and s['second'] == [2, 6, 10, 14] and len(s['views']) == 2 and s['views'][0] == t.OWN and re.fullmatch(re.escape(t.OWN) + r' \([0-9a-z]{4}\) \*', s['views'][1])),
    'two people with the same name filter at the same moment': (same_name_at_once, right_at_once),
    'everybody is in the list of people by the own id': (in_the_list, lambda s: len(s) == 4 and all(one['own'] for one in s.values()) and s['a guest by a link']['guest'] and not s['signed in']['guest']),
    'a person of the same name joins, the list of people comes late': (late_list, lambda s: s['loads'] == 1 and not s['errors'] and not s["the first one's page"] and not s['windows'] and not s['bar']
                                                                       and s['looked while the list was not there'] and s['the second starts with'] == t.ALL and s['the second starts in'] == []
                                                                       and s['while it waits'] == [[4, 6, 10, 12], [], 1] and s['first'] == [6, 12, 18, 24] and s['second'] == [2, 6, 10, 14]
                                                                       and s['the first one is in'] == [t.OWN + ' *'] and len(s['views']) == 2
                                                                       and re.fullmatch(re.escape(t.OWN) + r' \([0-9a-z]{4}\) \*', s['views'][1])),
    'sheets put in, moved, copied, deleted': (sheets, lambda s: quiet(s) and not s['bar'] and not s['windows'] and s['file'] == {'Main': {}, 'Copy of Main': {}, 'Sheet1': {'Private - Tester': ['khaki', 'khan']}}),
    '25 views on the sheet': (many_views, lambda s: quiet(s) and s['stored'] == 25 - STARTS_CLEAN and s['rows'] == [4, 6, 10, 12] and s['theirs'] == [1, 2, 3, 4] and s['active'] == [t.OWN + ' *']
                              and s['views'] == s['stored'] + 1 and s['filter for everybody'] == [] and s['own in the file'] == ['khaki', 'khan']
                              and set(STORED[:24]) <= set(s['opened again']) and any(n.startswith('Private - ') for n in s['opened again']) != STARTS_CLEAN),
    'the new view gets no name': (no_name, lambda s: s['line'] == [LINE] and s['rows'] == [1, 2, 3, 4] and s['names asked for'] >= 2 and not s['errors'] and not s['windows']
                                  and s['views'] == ['View3', 'By hand'] and sorted(s['file']['Sheet1']) == ['By hand', 'View3']),
    'left as it is: a protected sheet': (protected, lambda s: s['rows'] == [4, 6, 10, 12] == s['theirs'] and s['views'] == [] and not s['errors']),
    'no right to edit': (may_not_edit, lambda s: s['theirs'] == [1, 2, 3, 4] and s['views'] == [] and not s['errors']),
    'no view can be made': (refused, lambda s: s['line'] == [LINE, True, 0] and not s['line later'] and s['rows'] == [1, 2, 3, 4] and s['bar'] == [LINE] and s['rows, tried again'] == [4, 6, 10, 12]),
}

# Not part of the ordinary run: `page_trial.py line` and `page_trial.py tab` run them (a part of the name is enough).
# tab: a file opened again by this trial's direct call leaves ONLYOFFICE with two copies of the workbook, and the first filter is not applied (one line
# says so). After a real lost line there were never two copies (30 Dec 2026).
# line: ONLYOFFICE's own behaviour, the same with its untouched page and script (30 Dec 2026). Two cases are WRONG there: something typed a second before a
# cut of 5 seconds or a restart is kept, but the sheet is locked afterwards, with a message.
BESIDE = {
    'password': (password, lambda s: s['the button is there'] and s['begins'] == 'd0cf11e0'),
    'the file opened again in the tab': (opened_again, lambda s: not s['errors'] and not s['windows'] and s['opened'] == 2 and s['cell'] == 'before' and not s['tip']
                                         and s['held'] and s['grew'] > 20 and s.get('filtered') == '616 of 1848' and s['views'] == ['Private - Tester *'] and -20 < s['sheet'] <= 0 and not s['thrown']),
    'line cut for 5 seconds, nothing unsaved': line_lost(5, typed=False),
    'line cut for a minute, nothing unsaved': line_lost(60, typed=False),
    'line cut for 5 seconds, typed a second before': line_lost(5),
    'line cut for a minute, typed a second before': line_lost(60),
    'line cut, a newer file, nothing unsaved': line_lost('newer', typed=False),
    'line cut, the server started again': line_lost('restart'),
}


WHY = {'password': 'it only looks at what the editor offers; run it with: password',
       'tab': "two copies of the workbook after this trial's direct call, not seen after a real lost line; run it with: tab",
       'line': "ONLYOFFICE's own behaviour, about an hour; run it with: line"}


def chosen(args):
    """The cases to run, by a part of their name; nothing or "ordinary" is the ordinary run. A name that fits no case is an error."""
    if not args or args == ['ordinary']:
        return CASES
    asked = {n: c for n, c in {**CASES, **BESIDE}.items() if len(args) == 1 and args[0] and args[0] in n}
    if not asked:
        raise SystemExit(f'No case fits {args}. Say one of: ordinary, tab, line, password, or a part of a name: ' + '; '.join([*CASES, *BESIDE]))
    return asked


def not_run(cases):
    return [f'NOT RUN {n} ({WHY[next((k for k in ("line", "password") if n.startswith(k)), "tab")] if n in BESIDE else "not asked for"})' for n in [*CASES, *BESIDE] if n not in cases]


def main():
    cases = chosen(sys.argv[1:])
    from playwright.sync_api import sync_playwright
    t.OUT.mkdir(exist_ok=True)
    threading.Thread(target=ThreadingHTTPServer(('0.0.0.0', 9000), Host).serve_forever, daemon=True).start()
    failed, before = [], t.in_log()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        end, ready = time.time() + 120, False    # nothing counts before a page has the watch: the first ones of a cold server may come without it
        while not ready and time.time() < end:
            v = t.Visit(Watched(browser), t.book())
            ready = v.js('()=>!!window.SEEN')
            v.page.close()
        if not ready:
            print("RESULT wrong: no page had the trial's own watch (SEEN) within two minutes; nothing was tried")
            return 1
        for number, (name, (run, right)) in enumerate(cases.items(), 1):
            for attempt in (1, 2, 3, 4):         # a page now and then fails to load on a slow runner, or comes without the watch; a wrong answer is not asked twice
                try:
                    said = run(Watched(browser), f'page-{number}')
                    good = bool(right(said))
                    break
                except Exception:
                    steps = [f'{s.lineno}: {s.line}' for s in traceback.extract_tb(sys.exc_info()[2]) if s.filename == __file__]
                    said, good = {'the trial broke': traceback.format_exc()[-900:], 'at': steps[-1:], 'windows open': []}, False
                    for nth, page in enumerate([page for c in browser.contexts for page in c.pages], 1):
                        for frame in page.frames:
                            try:
                                said['windows open'] += [f'page {nth}: {text}' for text in frame.evaluate('()=>[...document.querySelectorAll(".asc-window .info-box")].map(e=>e.innerText)')]
                            except Exception:
                                pass
                        page.screenshot(path=t.OUT / f'page-{number}-broke{attempt}-{nth}.png')
                        page.close()
            print(('ok    ' if good else 'WRONG ') + name + '\n      ' + json.dumps(said), flush=True)
            if not good:
                failed.append(name)
    if t.in_log() != before:
        failed.append("the server's log has a changesError")
    failed += t.refused_so_far()
    print('\n'.join(not_run(cases)))
    print('RESULT', 'wrong: ' + '; '.join(failed) if failed else 'all right')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
