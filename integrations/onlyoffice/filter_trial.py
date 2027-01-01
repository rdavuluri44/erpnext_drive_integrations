#!/usr/bin/env python3
"""Column filters in sheet views, tried in the real editor we pin, with a made-up workbook (P61, register OFFICE-15 to 18).

GitHub runs it (`.github/workflows/editor-source-trial.yml`); nothing of ours is reached. A small file host stands in for
Drive, a headless browser for the people.

    filter_trial.py clean | view | made | excel | several    the editor with every correction of patch_sdkjs.py: each case must filter and save
    filter_trial.py fault    the same page, the corrections of the views (OFFICE-15 to 17) taken out again (`uncorrect`): the
                             editor stops, the person must see it, cannot type on, and the server's log has the error
    filter_trial.py uncorrect <sdk-all.js>    inside the container, before the start: puts ONLYOFFICE's own code back
"""
import io
import json
import os
import posixpath
import re
import subprocess
import sys
import threading
import time
import traceback
import urllib.parse
import uuid
import xml.etree.ElementTree as ElementTree
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HOST, EDITOR, OUT = 'http://office-collaboration:9000', 'http://localhost:8080', Path('out')
FILES, SAVES, OWN, LAST = {}, {}, 'Private - Tester', 1850
EXCEL = 'Excel refuses a saved file'
UNTIDY = 'a saved file is not as it should be'      # Excel opens it, but the editor should not write it so
FOUND = set()                                    # which of the two was seen in the workbooks saved so far
# Views made by hand: the way to try a stored fault. Our page holds every filter outside one's own view, however many there are (since 30 December 2026), so
# the cases that work in one of these go past it (`past_our_page`), as a slicer or a macro still does.
TEAM = ['Team %d' % n for n in range(1, 21)]
ALL, KH = [1, 2, 3, 4], [4, 6, 10, 12]                       # the first rows shown: nothing filtered; words with "kh"


def guid():
    return '{%s}' % str(uuid.uuid4()).upper()


def view_xml(entries, *names):
    """Stored sheet views as the file holds them; `entries` is what the first one knows of the sheet's tables."""
    one = '<namedSheetView name="%s" id="%s">%s</namedSheetView>'
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><namedSheetViews xmlns="http://schemas.microsoft.com/office/spreadsheetml/2019/namedsheetviews" '
            'xmlns:x="http://schemas.openxmlformats.org/spreadsheetml/2006/main">%s</namedSheetViews>'
            % ''.join(one % (name, guid(), entries) for name in names or [OWN]))


def nothing_inside(column=2):
    return '<columnFilter colId="%d" id="%s"></columnFilter>' % (column, guid())


def entry(table, inner=''):
    return '<nsvFilter filterId="%s" ref="A2:F%d" tableId="%d">%s</nsvFilter>' % (guid(), LAST, table, inner)


def sorted_entry():
    return entry(1, '<sortRules><sortRule colId="0" id="%s"><sortCondition ref="A3:A%d"/></sortRule></sortRules>' % (guid(), LAST))


def book(kind='table', views=None):
    import datetime
    import openpyxl
    from openpyxl.worksheet.filters import DateGroupItem, FilterColumn, Filters
    from openpyxl.worksheet.filters import AutoFilter, SortCondition, SortState
    from openpyxl.worksheet.table import Table, TableStyleInfo
    b = openpyxl.Workbook()
    b.active.title = 'Main'
    s = b.create_sheet('Sheet1')
    words = ['khaki', 'blue', 'khan', 'green', 'red', 'white']
    s.append(['', '', '', '', '=SUBTOTAL(9,E3:E%d)' % LAST, '=SUBTOTAL(3,F3:F%d)' % LAST])
    s.append(['No', 'Date', 'Place', 'Name', 'Amount', 'Note'])
    for i in range(3, LAST + 1):
        s.append([i - 2, datetime.date(2026, 1 + i % 12, 5) if kind == 'dates' else i, 'P%d' % (i % 9), words[i % 6], i * 10, 'n%d' % (i % 4)])
    if kind == 'as laid out':                    # what a save must leave as it is
        s.row_dimensions[20].hidden = s.row_dimensions[31].hidden = True
        s.print_area = 'A1:F60'
        s.merge_cells('J8:L8')
        s['J8'] = 'merged'
    if kind == 'notes beside':                   # cells to the right of the table: the filter button takes in more than the table
        for i in range(2, 21):
            s.cell(i, 10, 'note %d' % i)
    if kind == 'notes below':                    # a second list, far below the first rows; a group that can be closed
        for i in range(102, 111):
            s.cell(i, 10, 'note %d' % i)
            s.cell(i, 11, i)
        s.row_dimensions.group(7, 8)
    if kind == 'merged headings':                # a list without a filter; two headings are one cell
        s['F2'] = None
        s.merge_cells('E2:F2')
    if kind == 'two lists':                      # beside the table: a list with the sheet's own filter, and one without
        for i in range(2, 21):
            for column in (10, 14):
                s.cell(i, column, words[i % 6] if i > 2 else 'Word')
                s.cell(i, column + 1, i if i > 2 else 'Number')
        s.auto_filter.ref = 'J2:K20'
    s.freeze_panes = 'A3'
    if kind == 'merged headings':
        pass
    elif kind != 'range':
        t = Table(displayName='Data', ref='A2:F%d' % LAST)
        t.tableStyleInfo = TableStyleInfo(name='TableStyleMedium2', showRowStripes=True)
        t.sortState = SortState(ref='A3:F%d' % LAST, sortCondition=[SortCondition(ref='A3:A%d' % LAST)])
        if kind in ('dates', 'words'):           # filtered in Default, by another program; rows 3 to 40 stand as that program leaves them
            only = Filters(dateGroupItem=[DateGroupItem(year=2026, month=4, dateTimeGrouping='month')]) if kind == 'dates' else Filters(filter=['khaki', 'khan'])
            t.autoFilter = AutoFilter(ref='A2:F%d' % LAST, filterColumn=[FilterColumn(colId=1 if kind == 'dates' else 3, filters=only)])
            for i in range(3, LAST + 1):
                s.row_dimensions[i].hidden = not (i % 12 == 3 if kind == 'dates' else i % 6 in (0, 2))
        s.add_table(t)
    else:
        s.auto_filter.ref = 'A2:F%d' % LAST
    b.active = 1
    raw = io.BytesIO()
    b.save(raw)
    if not views:
        return raw.getvalue()
    out, old, rels = io.BytesIO(), zipfile.ZipFile(raw), 'xl/worksheets/_rels/sheet2.xml.rels'
    rel = '<Relationship Id="rIdV" Type="http://schemas.microsoft.com/office/2019/04/relationships/namedSheetView" Target="/xl/namedSheetViews/namedSheetView1.xml"/>'
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as new:
        for name in old.namelist():
            data = old.read(name)
            if name == '[Content_Types].xml':
                data = data.replace(b'</Types>', b'<Override PartName="/xl/namedSheetViews/namedSheetView1.xml" ContentType="application/vnd.ms-excel.namedsheetviews+xml"/></Types>')
            if name == rels:
                data = data.replace(b'</Relationships>', rel.encode() + b'</Relationships>')
            new.writestr(name, data)
        if rels not in old.namelist():
            new.writestr(rels, '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' + rel + '</Relationships>')
        new.writestr('xl/namedSheetViews/namedSheetView1.xml', views)
    return out.getvalue()


def headings_unlike(z):
    """Tables with a heading cell that is not a text with exactly its column's name (register OFFICE-39). Excel LTSC 2021 itself, 31 December 2026: it does not
    open a file with an empty heading, another word, a space more at the end, a space for a line break, or the number 2024 where the column is called 2024.
    Capitals do not matter to it, and a line break in the column's name may be written as _x000a_. A formula in a heading is told as well (not tried with Excel)."""
    tree = lambda part: ElementTree.fromstring(re.sub(rb'\sxmlns="[^"]*"', b'', z.read(part)))
    strings = [''.join(t.text or '' for r in [si, *si.findall('r')] for t in r.findall('t')) for si in tree('xl/sharedStrings.xml').findall('si')] if 'xl/sharedStrings.xml' in z.namelist() else []
    plain = lambda word: re.sub(r'_x([0-9A-Fa-f]{4})_', lambda m: chr(int(m[1], 16)), word or '').replace('\r\n', '\n')
    wrong = []
    for rels in z.namelist():
        if not (found := re.fullmatch(r'xl/worksheets/_rels/([^/]+)\.rels', rels)):
            continue
        parts = [posixpath.normpath(posixpath.join('/xl/worksheets', one.get('Target')))[1:] for one in tree(rels) if one.get('Type').endswith('/table')]
        cells = {c.get('r'): c for c in tree('xl/worksheets/' + found[1]).iter('c')} if parts else {}
        for part in parts:
            table = tree(part)
            if table.get('headerRowCount') == '0':
                continue
            letters, row = re.match(r'\$?([A-Z]+)\$?(\d+)', table.get('ref')).groups()
            first = sum((ord(x) - 64) * 26 ** i for i, x in enumerate(reversed(letters)))
            for n, column in enumerate(table.iter('tableColumn'), first):
                at = ''
                while n:
                    n, rest = divmod(n - 1, 26)
                    at = chr(65 + rest) + at
                cell = cells.get(at + row)
                value = '' if cell is None else cell.findtext('v') or ''.join(t.text or '' for t in cell.iter('t'))
                if cell is not None and cell.get('t') == 's' and value:
                    value = strings[int(value)]
                if cell is not None and value and (cell.get('t') not in ('s', 'str', 'inlineStr') or cell.find('f') is not None):
                    wrong.append(f'{table.get("displayName")}: the heading in {at}{row} is not a plain text: {value!r}')
                elif plain(value).casefold() != plain(column.get('name')).casefold():
                    wrong.append(f'{table.get("displayName")}: the heading in {at}{row} is {value!r}, the column is {column.get("name")!r}')
    return wrong


def faults_in(data):
    """Two texts about a saved workbook, each empty when there is nothing: what Excel refuses, and what it opens but the editor should not write.
    Tried with Excel LTSC 2021 itself on 31 December 2026. Refused (register OFFICE-27): a column without a filter in a view; two views of one name on a sheet, also when the names differ only in
    capitals; a view with a name over 127 characters. Opened (OFFICE-35): a column twice in one filter, of a view, a sheet or a table; a view's column whose two numbers differ.
    A table twice in one view (OFFICE-32) opens too: its own cases count the entries. The headings of tables (OFFICE-39): see `headings_unlike`."""
    refused, untidy = [], []
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        refused += headings_unlike(z)
        for part in z.namelist():
            if re.fullmatch(r'xl/(?:worksheets|tables)/[^/]+\.xml', part):
                for one in re.findall(r'<(?:\w+:)?autoFilter\b[^>]*[^/]>.*?</(?:\w+:)?autoFilter>', z.read(part).decode('utf-8'), re.S):
                    columns = re.findall(r'<(?:\w+:)?filterColumn\b[^>]*?colId="(\d+)"', one)
                    untidy += [f'{part}: column {c} twice in the filter' for c in sorted({c for c in columns if columns.count(c) > 1})]
            if not re.fullmatch(r'xl/namedSheetViews/[^/]+\.xml', part):
                continue
            tree = ElementTree.fromstring(z.read(part))
            for elem in tree.iter():
                elem.tag = elem.tag.split('}')[-1]
            names = [str(view.get('name')).lower() for view in tree.iter('namedSheetView')]
            refused += [f'{part}: a name of {len(name.encode("utf-16-le")) // 2} characters' for name in names if len(name.encode('utf-16-le')) > 254]
            refused += [f'{part}: two views named {name}' for name in sorted({n for n in names if names.count(n) > 1})]
            for view in tree.iter('namedSheetView'):
                for one in view.iter('nsvFilter'):
                    columns = [column.get('colId') for column in one.iter('columnFilter')]
                    untidy += [f'{part}, {view.get("name")}: column {c} twice in one filter' for c in sorted({c for c in columns if columns.count(c) > 1})]
                    for column in one.iter('columnFilter'):
                        held = column.find('filter')
                        if held is None or not len(held) and set(held.keys()) <= {'colId'}:
                            refused.append(f'{part}, {view.get("name")}: column {column.get("colId")} without a filter')
                        elif held.get('colId') != column.get('colId'):
                            untidy.append(f'{part}, {view.get("name")}: column {column.get("colId")} holds the filter of column {held.get("colId")}')
    return '; '.join(refused), '; '.join(untidy)


def refused_by_excel(data):
    return faults_in(data)[0]


def look_at(data):
    """Every workbook a trial gets back from the server comes by here; `refused_so_far` is asked at the end."""
    try:
        refused, untidy = faults_in(data)
    except Exception as error:
        refused, untidy = '', f'cannot be read: {error!r}'[:300]
    for why, kind, said in ((refused, EXCEL, 'EXCEL REFUSES THE SAVED FILE:'), (untidy, UNTIDY, 'THE SAVED FILE IS NOT AS IT SHOULD BE (not a refusal by Excel):')):
        if why:
            FOUND.add(kind)
            print(' ', said, why[:900], flush=True)


def refused_so_far():
    return [kind for kind in (EXCEL, UNTIDY) if kind in FOUND]


def stored(data):
    """What the saved file holds: the words filtered by in each view, and the two cells people typed into."""
    import openpyxl
    if not data:
        return {'saved': False}
    z = zipfile.ZipFile(io.BytesIO(data))
    text = ''.join(z.read(n).decode('utf-8') for n in z.namelist() if 'namedSheetView' in n and n.endswith('.xml'))
    views = {name: sorted(re.findall(r'<x:filter val="(\w+)"', inner))
             for name, inner in re.findall(r'<namedSheetView [^>]*?name="([^"]*)"[^>]*>(.*?)</namedSheetView>', text, re.S)}
    sheet = openpyxl.load_workbook(io.BytesIO(data))['Sheet1']
    empty = len(re.findall(r'<(?:\w+:)?columnFilter\b[^>]*?(?:/>|>\s*</)', text))
    return {'saved': True, 'views': views, 'columns with nothing inside': empty, 'H5': sheet['H5'].value, 'H6': sheet['H6'].value, 'I5': sheet['I5'].value,
            'default filter': sorted(v for t in sheet.tables.values() if t.autoFilter for c in t.autoFilter.filterColumn if c.filters for v in c.filters.filter)}


class Host(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def answer(self, code=200, body=b'', kind='application/json', **heads):
        self.send_response(code)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(body)))
        for k, v in heads.items():
            self.send_header(k.replace('_', '-'), v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urllib.parse.urlparse(self.path)
        asked = dict(urllib.parse.parse_qsl(path.query))
        if path.path == '/open':
            src = urllib.parse.quote(f'{HOST}/wopi/files/{asked["file"]}', safe='')
            page = f'''<!doctype html><style>html,body,iframe{{margin:0;height:100%;width:100%;border:0;overflow:hidden}}</style>
<form id="f" method="post" target="e" action="{EDITOR}/hosting/wopi/cell/edit?wopisrc={src}&ui=en-US&rs=en-IN"><input type="hidden" name="access_token" value="{asked["who"]}">
<input type="hidden" name="access_token_ttl" value="{int(time.time() * 1000) + 36000000}"></form><iframe name="e"></iframe><script>f.submit()</script>'''
            return self.answer(body=page.encode(), kind='text/html')
        ident = path.path.split('/')[3] if path.path.startswith('/wopi/files/') else ''
        if ident not in FILES:
            return self.answer(404)
        if path.path.endswith('/contents'):
            return self.answer(body=FILES[ident], kind='application/octet-stream')
        who = asked['access_token']               # the made-up person's name
        self.answer(body=json.dumps({
            'BaseFileName': f'{ident}.xlsx', 'OwnerId': 'tester', 'Size': len(FILES[ident]), 'UserId': who.lower(), 'UserFriendlyName': who,
            'Version': str(len(SAVES.get(ident, []))), 'UserCanWrite': True, 'SupportsUpdate': True, 'SupportsLocks': True, 'UserCanNotWriteRelative': True}).encode())

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get('Content-Length') or 0))
        if self.headers.get('Transfer-Encoding') == 'chunked':
            body = b''
            while n := int(self.rfile.readline().strip() or b'0', 16):
                body += self.rfile.read(n)
                self.rfile.readline()
        path = self.path.split('?')[0]
        ident = path.split('/')[3]
        if path.endswith('/contents'):
            SAVES.setdefault(ident, []).append(body)
            look_at(body)
            FILES[ident] = body
        self.answer(body=b'{}', X_WOPI_ItemVersion=str(len(SAVES.get(ident, []))))


class Visit:
    def __init__(self, browser, data=None, ident=None, who='Tester', old=''):
        self.ident, self.errors = ident or uuid.uuid4().hex[:12], []
        if data:
            FILES[self.ident] = data
        self.page = browser.new_page(viewport={'width': 1500, 'height': 900})
        self.page.on('pageerror', lambda e: self.errors.append((e.message, (e.stack or '')[:1500])))
        self.served = []
        if old:                                  # a tab that was open since before the editor was changed: it has the image's own script, from this folder
            def published(route):
                file = re.search(r'sdk-all(-min)?\.js', route.request.url).group()
                self.served.append(file)
                route.fulfill(path=os.path.join(old, file), content_type='text/javascript')
            self.page.add_init_script('delete Navigator.prototype.serviceWorker')      # its cache would answer instead
            self.page.route(re.compile(r'/sdkjs/cell/sdk-all(-min)?\.js'), published)
        self.page.goto(f'http://localhost:9000/open?file={self.ident}&who={who}')
        end = time.time() + 90
        while True:
            self.frame = next((f for f in self.page.frames if 'spreadsheeteditor' in f.url), None)
            try:
                if self.frame and self.frame.evaluate('()=>!!(window.Asc&&Asc.editor&&Asc.editor.asc_getWorksheetsCount&&Asc.editor.asc_getWorksheetsCount()>1)'):
                    break
            except Exception:
                pass
            if time.time() > end:
                raise RuntimeError('did not load; frames: ' + str([f.url[:120] for f in self.page.frames]))
            self.rest(1)
        self.rest(9)
        self.js('()=>{Asc.editor.asc_showWorksheet(1)}', wait=2)

    def rest(self, seconds):          # a plain sleep would leave the browser's news unread
        self.page.wait_for_timeout(seconds * 1000)

    def js(self, code, *a, wait=0):
        said = self.frame.evaluate(code, *a)
        self.rest(wait)
        return said

    def go(self, cell):
        self.js('(c)=>{Asc.editor.asc_findCell(c)}', cell, wait=1)

    def views(self):
        return self.js('()=>(Asc.editor.asc_getNamedSheetViews()||[]).map(v=>v.asc_getName()+(v.asc_getIsActive()?" *":""))')

    def open_filter(self, cell='D2'):
        self.go(cell)
        self.js('()=>{Asc.editor.asc_enableKeyEvents(true)}')
        self.page.keyboard.press('Alt+ArrowDown')
        self.frame.wait_for_selector('.filter-dlg.autofilter', timeout=15000)
        self.rest(1)

    def confirm(self, search=True, word='kh'):
        if search:
            self.frame.click('#id-sd-cell-search input')
            self.page.keyboard.type(word, delay=80)
            self.rest(2)
        else:
            self.frame.locator('#id-dlg-filter-values .item').nth(1).click()
            self.rest(.5)
        self.frame.locator('.filter-dlg.autofilter .btn.primary, .filter-dlg.autofilter button.primary').first.click()

    def filter(self, search=True, wait=8, cell='D2', word='kh'):
        self.open_filter(cell)
        self.confirm(search, word)
        self.rest(wait)

    def value(self, cell):
        return self.js('(c)=>Asc.editor.getJsApi().GetActiveSheet().GetRange(c).GetValue()', cell)

    def window(self):
        """The text of ONLYOFFICE's error window, or an empty text."""
        return self.js('()=>[...document.querySelectorAll(".asc-window .info-box")].map(e=>e.innerText).join(" ")')

    def picture(self, name):
        self.page.screenshot(path=OUT / f'{name}.png')

    def write(self, cell, text):
        self.go(cell)
        self.page.keyboard.type(text)
        self.page.keyboard.press('Enter')
        self.rest(4)

    def saved(self, wait=100, stopped=False):
        # a stopped editor has left the document already: the server may have saved it before the page is closed
        had, end = 0 if stopped else len(SAVES.get(self.ident, [])), time.time() + wait
        self.page.close()
        while time.time() < end and len(SAVES.get(self.ident, [])) == had:
            time.sleep(2)
        time.sleep(2)
        done = SAVES.get(self.ident) or []
        return stored(done[-1] if len(done) > had else None)


def past_our_page(v):
    """Filters and sorts go straight to ONLYOFFICE, in the view the person is in: our page's own calls in front of them are taken off."""
    v.js("()=>{for(const n of ['asc_applyAutoFilter','asc_applyAutoFilterByType','asc_reapplyAutoFilter','asc_sortColFilter','asc_clearFilter','asc_clearFilterColumn',"
         "'asc_sortCells','asc_setSortProps'])delete Asc.editor[n]}")


def pick(name):
    def go(v):
        if name in TEAM:
            past_our_page(v)
        v.js('(n)=>{Asc.editor.asc_setActiveNamedSheetView(n)}', name, wait=3)
    return go


def rows(v):
    """The numbers in column A of the first rows a person sees."""
    return v.js('()=>{const s=Asc.editor.getJsApi().GetActiveSheet(),o=[];for(let r=3;r<30&&o.length<4;r++)'
                'if(!s.GetRange("A"+r).GetEntireRow().GetHidden())o.push(+s.GetRange("A"+r).GetValue());return o}')


def simple(kind='table', views='', before=None, cell='D2', team=True, right=KH):
    """Open, (prepare,) filter "kh", type a cell, save; open the saved file again and filter once more. `team`: in a view made
    by hand, which holds the stored fault; otherwise in the own view, which every opening makes anew."""
    name = 'Team 1' if team else OWN

    def run(browser, picture):
        v = Visit(browser, book(kind, view_xml(views, *(TEAM if team else [OWN, 'View1']))))
        seen = {'views at the first opening': len(v.views())}
        if team:
            pick(name)(v)
        v.write('H5', 'before')
        if before:
            before(v)
        v.filter(cell=cell)
        seen.update({'rows': rows(v), 'window': v.window(), 'errors': v.errors[:2], 'empty columns': v.js(EMPTY)})
        v.write('H6', 'after')
        v.picture(picture)
        seen['file'] = v.saved()
        again = Visit(browser, None, v.ident)
        seen['views, opened again'], seen['rows, opened again'] = again.views(), rows(again)
        if team:
            pick(name)(again)
            seen['rows in the view, opened again'] = rows(again)
        again.filter(cell=cell)
        seen['window, opened again'], seen['errors, opened again'] = again.window(), again.errors[:2]
        seen['rows, filtered again'] = rows(again)
        again.page.close()
        return seen

    def good(seen):
        file = seen['file']
        return (seen['rows'] == right == seen['rows, filtered again'] and seen['rows, opened again'] == ALL
                and seen.get('rows in the view, opened again', right) == right and OWN not in ''.join(seen['views, opened again'])
                and len(seen['views, opened again']) == (20 if team else 1) == seen['views at the first opening']
                and file['saved'] and (file['H5'], file['H6']) == ('before', 'after') and file['views'].get(name) == ['khaki', 'khan']
                and not file['columns with nothing inside'] and not seen['empty columns']
                and not (seen['window'] or seen['errors'] or seen['window, opened again'] or seen['errors, opened again']))
    return run, good


# How many columns with nothing inside the views of this sheet hold now: without a filter, or with one that holds no words, dates, condition or colour (what OK with everything ticked left).
EMPTY = """()=>(Asc.editor.asc_getNamedSheetViews()||[]).reduce((n,v)=>n+(Object.values(v).find(x=>Array.isArray(x))||[]).reduce((m,f)=>
  m+(Object.values(f).find(x=>Array.isArray(x))||[]).filter(e=>!Object.values(e).some(x=>x&&typeof x==='object'&&Object.values(x).some(y=>y&&typeof y==='object'))).length,0),0)"""


def button(v, cells):
    """Data, Filter: the buttons on or off, by its own keys."""
    v.go(cells)
    v.js('()=>{Asc.editor.asc_enableKeyEvents(true)}')
    v.page.keyboard.press('Control+Shift+L')
    v.rest(4)


def off_and_on(cells):
    def change(v):
        v.filter()
        button(v, 'A5')
        button(v, cells)
        if rows(v) != ALL:                       # the view holds no filter now: nothing may be hidden (OFFICE-19)
            raise RuntimeError('rows of the old filter are hidden again: %s' % rows(v))
    return change


def off_and_back(v):
    """Off takes the view's filter away, Ctrl+Z brings it back, once."""
    v.filter()
    button(v, 'A5')
    v.js('()=>{Asc.editor.asc_Undo()}', wait=6)
    if rows(v) != KH:
        raise RuntimeError('the filter did not come back: %s' % rows(v))


def ticked(v):
    """OK with everything ticked, on a column without a filter; then the same on one that is filtered."""
    for cell in ('C2', 'B2'):
        v.open_filter(cell)
        v.frame.locator('.filter-dlg.autofilter .btn.primary, .filter-dlg.autofilter button.primary').first.click()
        v.rest(4)
    if v.js(EMPTY):
        raise RuntimeError('a column with nothing inside was made')


def cleared(team):
    """Columns of a view filtered and cleared again, each twice: by "Clear", by OK with everything ticked, and OK on a column that never had a filter. At the end that OK once, on a
    column nobody touched: this one leaves the column without a filter in the untouched editor; a second OK on the same column takes it out again, so only an odd number shows it."""
    def run(browser, name):
        v = Visit(browser, book(views=view_xml(entry(1), *TEAM) if team else None))
        if team:
            pick('Team 1')(v)
        v.write('H5', 'before')
        v.filter()                                         # this one stays
        for _ in range(2):
            v.filter(cell='C2', word='P3')                 # one that the first filter leaves
            v.go('C2')
            v.js("()=>{Asc.editor.asc_clearFilterColumn('C2','Data')}", wait=4)            # what the window's "Clear" calls
            v.filter(cell='F2', word='n0')
            for cell in ('F2', 'B2'):
                v.open_filter(cell)
                if cell == 'F2':
                    for _ in range(3):                     # "Select all": with some ticks out, the first click takes all out, the next one puts all in
                        if v.js("()=>{const c=document.querySelector('#id-dlg-filter-values .item input[type=checkbox]');return c.checked&&!c.indeterminate}"):
                            break
                        v.frame.locator('#id-dlg-filter-values .item').first.click()
                        v.rest(.5)
                    else:
                        raise RuntimeError('"Select all" could not be ticked')
                v.frame.locator('.filter-dlg.autofilter .btn.primary, .filter-dlg.autofilter button.primary').first.click()
                v.rest(4)
        before = v.js(EMPTY)
        v.open_filter('E2')
        v.frame.locator('.filter-dlg.autofilter .btn.primary, .filter-dlg.autofilter button.primary').first.click()
        v.rest(4)
        seen = {'empty columns': [before, v.js(EMPTY)], 'rows': rows(v), 'window': v.window(), 'errors': v.errors[:2]}
        v.picture(name)
        seen['file'] = v.saved()
        seen['Excel'] = refused_by_excel(SAVES[v.ident][-1]) if seen['file']['saved'] else 'nothing saved'
        return seen
    return run, lambda s: (s['Excel'] == '' and s['empty columns'] == [0, 0] and s['rows'] == KH and not s['window'] and not s['errors'] and s['file']['H5'] == 'before'
                           and s['file']['views'].get('Team 1' if team else OWN) == ['khaki', 'khan'])


def empty_ones_stored(browser, name):
    """A file saved before our repair: its views hold columns without a filter. Nobody looks at them; one cell is typed."""
    v = Visit(browser, book(views=view_xml(entry(1, nothing_inside(0) + nothing_inside()), *TEAM)))
    v.write('H5', 'before')
    seen = {'before': refused_by_excel(FILES[v.ident])[:60], 'window': v.window(), 'errors': v.errors[:2], 'file': v.saved()}
    seen['Excel'] = refused_by_excel(SAVES[v.ident][-1]) if seen['file']['saved'] else 'nothing saved'
    return seen


def names_in(data):
    """The names of the sheet's views as the saved file holds them, in its order."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return [n for part in z.namelist() if re.fullmatch(r'xl/namedSheetViews/[^/]+\.xml', part) for n in re.findall(r'<namedSheetView [^>]*?name="([^"]*)"', z.read(part).decode('utf-8'))]


def names(v):
    return sorted(n.removesuffix(' *') for n in v.views())


NEW_VIEW = 'Asc.editor.asc_addNamedSheetView(null,true)'
RENAME = "Asc.editor.asc_getNamedSheetViews().find(v=>v.asc_getName()==='%s').asc_setName('%s')"


def same_moment(views, one, two):
    """Two people do something with the views at the very same moment, before either page hears of the other; then the second one undoes it and does it again."""
    def run(browser, name):
        a = Visit(browser, book(views=views))
        b = Visit(browser, None, a.ident, who='Second')
        at = a.js('()=>Date.now()+1500')
        for v, what in ((a, one), (b, two)):
            v.js('(at)=>{setTimeout(()=>{%s},at-Date.now())}' % what, at)
        a.rest(9)
        seen = {'names': [names(a), names(b)], 'in': [[n for n in v.views() if n.endswith(' *')] for v in (a, b)]}
        for step in ('Undo', 'Redo'):
            b.js('()=>{Asc.editor.asc_%s()}' % step, wait=7)
            seen['after ' + step] = [names(a), names(b)]
        c = Visit(browser, None, a.ident, who='Third')              # joins later: the changes are played to this page in the server's order
        seen['the one who joined'] = names(c)
        a.write('H5', 'before')
        a.rest(4)
        seen['at the end'] = [names(a), names(b)]
        seen['windows'], seen['errors'] = a.window() + b.window(), (a.errors + b.errors + c.errors)[:2]
        b.picture(name)
        c.page.close()
        b.page.close()
        seen['file'] = a.saved()
        saved = SAVES[a.ident][-1] if seen['file']['saved'] else None
        seen['names in the file'], seen['Excel'] = sorted(names_in(saved)) if saved else None, refused_by_excel(saved) if saved else 'nothing saved'
        return seen

    def right(s, want):
        pairs = [s['names'], s['after Undo'], s['after Redo'], s['at the end']]
        return (s['names'][0] == want and all(x == y and len({n.lower() for n in x}) == len(x) for x, y in pairs) and s['the one who joined'] == s['after Redo'][0]
                and s['names in the file'] == s['at the end'][0] and s['Excel'] == '' and s['file']['H5'] == 'before' and not s['errors'])
    return run, right


def two_new_views():
    run, right = same_moment(None, NEW_VIEW, NEW_VIEW)
    return run, lambda s: right(s, ['View1', 'View1 (2)']) and s['in'][0] != s['in'][1] and len(s['in'][0]) == len(s['in'][1]) == 1


def two_renames():
    run, right = same_moment(view_xml('', 'Alpha', 'Beta'), RENAME % ('Alpha', 'Same'), RENAME % ('Beta', 'same'))
    return run, lambda s: right(s, ['Same', 'same (2)'])


def name_taken(browser, name):
    """One person: a name that is taken, also in other capitals; undone and done again; the same name in other capitals for the view itself; a new view after that."""
    v = Visit(browser, book(views=view_xml('', 'Alpha', 'Beta')))
    seen = {}
    for step, code in (('renamed to ALPHA', RENAME % ('Beta', 'ALPHA')), ('undone', 'Asc.editor.asc_Undo()'), ('done again', 'Asc.editor.asc_Redo()'), ('a new view', NEW_VIEW),
                       ('its own name in small letters', RENAME % ('View1', 'view1')), ('one more', NEW_VIEW)):
        v.js('()=>{%s}' % code, wait=4)
        seen[step] = names(v)
    v.write('H5', 'before')
    seen['window'], seen['errors'] = v.window(), v.errors[:2]
    v.picture(name)
    seen['file'] = v.saved()
    saved = SAVES[v.ident][-1] if seen['file']['saved'] else None
    seen['names in the file'], seen['Excel'] = sorted(names_in(saved)) if saved else None, refused_by_excel(saved) if saved else 'nothing saved'
    return seen


def right_names(s):
    taken = ['ALPHA (2)', 'Alpha']
    return (s['renamed to ALPHA'] == s['done again'] == taken and s['undone'] == ['Alpha', 'Beta'] and s['a new view'] == [*taken, 'View1'] and s['its own name in small letters'] == [*taken, 'view1']
            and s['one more'] == [*taken, 'View2', 'view1'] == s['names in the file'] and s['Excel'] == '' and s['file']['H5'] == 'before' and not s['window'] and not s['errors'])


def new_view(v):
    """The person's new view. ONLYOFFICE refuses it with a window of its own while it still holds another person's new view; what is typed then goes into that window, not into the
    sheet, and Enter closes it. So the window is read and closed, and the view asked for again. Gives the windows seen."""
    said = []
    for _ in range(6):
        v.js('()=>{%s}' % NEW_VIEW, wait=6)
        if any(n.endswith(' *') for n in v.views()):
            return said
        said.append(v.window())
        v.page.keyboard.press('Enter')
        v.rest(4)
    raise RuntimeError('no new view in six tries: ' + str(said))


def several(whose):
    """Two people, each in a new view of their own, beside five stored ones. The first deletes three in one call, as our page's clean-up is written (`emptyBin`): `whose` in that order."""
    def run(browser, name):
        a = Visit(browser, book(views=view_xml('', 'Stay 1', 'Go 1', 'Stay 2', 'Go 2', 'Stay 3')))
        new_view(a)
        b = Visit(browser, None, a.ident, who='Second')
        seen = {'refused at first': new_view(b)}
        a.rest(4)
        seen['before'] = [names(a), names(b)]
        a.js('(l)=>{const all=Asc.editor.asc_getNamedSheetViews();Asc.editor.asc_deleteNamedSheetViews(l.map(n=>all.find(v=>v.asc_getName()===n)))}', whose, wait=8)
        seen['after'], seen['in'] = [names(a), names(b)], [[n for n in v.views() if n.endswith(' *')] for v in (a, b)]
        seen['windows'] = a.window() + b.window()
        b.write('H6', 'after')
        a.write('H5', 'before')
        a.rest(4)
        seen['typed'] = [[v.value(cell) for cell in ('H5', 'H6')] for v in (a, b)]
        seen['windows'], seen['errors'] = seen['windows'] + a.window() + b.window(), (a.errors + b.errors)[:2]
        a.picture(name)
        b.page.close()
        seen['file'] = a.saved()
        seen['names in the file'] = sorted(names_in(SAVES[a.ident][-1])) if seen['file']['saved'] else None
        return seen
    stay = sorted({'Stay 1', 'Go 1', 'Stay 2', 'Go 2', 'Stay 3', 'View1', 'View2'} - set(whose))
    return run, lambda s: (s['before'] == [sorted([*stay, *whose])] * 2 and s['after'] == [stay, stay] and s['names in the file'] == stay and s['in'] == [[] if 'View1' in whose else ['View1 *'], ['View2 *']]
                           and s['typed'] == [['before', 'after']] * 2 and (s['file']['H5'], s['file']['H6']) == ('before', 'after') and not s['windows'] and not s['errors'])


def name_back(browser, name):
    """Two people make a view at the same moment; the first of the two views is deleted, and the second gets back the name it was given."""
    a = Visit(browser, book())
    b = Visit(browser, None, a.ident, who='Second')
    at = a.js('()=>Date.now()+1500')
    for v in (a, b):
        v.js('(at)=>{setTimeout(()=>{%s},at-Date.now())}' % NEW_VIEW, at)
    a.rest(9)
    seen = {'names': [names(a), names(b)]}
    a.js("()=>{Asc.editor.asc_deleteNamedSheetViews([Asc.editor.asc_getNamedSheetViews().find(v=>v.asc_getName()==='View1')])}", wait=8)
    seen['after'] = [names(a), names(b)]
    seen['in'] = sorted(n for v in (a, b) for n in v.views() if n.endswith(' *'))              # one is in the view that stayed, the other in none
    a.write('H5', 'before')
    a.rest(4)
    seen['windows'], seen['errors'] = a.window() + b.window(), (a.errors + b.errors)[:2]
    b.page.close()
    seen['file'] = a.saved()
    saved = SAVES[a.ident][-1] if seen['file']['saved'] else None
    seen['names in the file'], seen['Excel'] = names_in(saved) if saved else None, refused_by_excel(saved) if saved else 'nothing saved'
    return seen


def tables_in(data):
    """Every view of the saved file and how many entries it holds for the tables of its sheet, sorted."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        parts = [z.read(part).decode('utf-8') for part in z.namelist() if re.fullmatch(r'xl/namedSheetViews/[^/]+\.xml', part)]
    return sorted([name, len(re.findall(r'<nsvFilter\b', inner))] for text in parts for name, inner in re.findall(r'<namedSheetView [^>]*?name="([^"]*)"[^>]*>(.*?)</namedSheetView>', text, re.S))


# Every view of this sheet and how many entries it holds, as the page has them now.
ENTRIES = "()=>(Asc.editor.asc_getNamedSheetViews()||[]).map(v=>[v.asc_getName(),(Object.values(v).find(x=>Array.isArray(x))||[]).length]).sort()"
DELETE = "()=>{Asc.editor.asc_deleteNamedSheetViews([Asc.editor.asc_getNamedSheetViews().find(v=>v.asc_getName()==='Team 1')])}"
TWO_COLUMNS = ''.join('<columnFilter colId="%d" id="%s"><filter colId="%d"><x:filters>%s</x:filters></filter></columnFilter>'
                      % (c, guid(), c, ''.join('<x:filter val="%s"/>' % w for w in words)) for c, words in ((3, ('khaki', 'khan')), (5, ('n0', 'n1', 'n2', 'n3'))))


def seen_and_saved(v, seen, name, others=()):
    seen['window'], seen['errors'] = v.window(), v.errors[:2]
    v.picture(name)
    for one in others:
        one.page.close()
    seen['file'] = v.saved()
    saved = SAVES[v.ident][-1] if seen['file']['saved'] else None
    if saved:
        (OUT / (name + '.xlsx')).write_bytes(saved)      # to be opened in Excel by hand; made-up words only
    seen['in the file'], (seen['Excel'], seen['untidy']) = tables_in(saved) if saved else None, faults_in(saved) if saved else ('nothing saved', '')
    return seen


def brought_back(copied):
    """A view with filters on two columns is deleted and brought back, twice (OFFICE-32); then, with `copied`, a copy is made of it: that is sent to the server as the page has it."""
    def run(browser, name):
        v = Visit(browser, book(views=view_xml(entry(1, TWO_COLUMNS), 'Team 1', 'Team 2')))
        v.write('H5', 'before')
        seen = {'at first': v.js(ENTRIES)}
        for step, code in (('deleted', DELETE), ('undone', '()=>{Asc.editor.asc_Undo()}'), ('redone', '()=>{Asc.editor.asc_Redo()}'), ('undone again', '()=>{Asc.editor.asc_Undo()}')):
            v.js(code, wait=5)
            seen[step] = v.js(ENTRIES)
        if copied:
            v.js("()=>{Asc.editor.asc_addNamedSheetView(Asc.editor.asc_getNamedSheetViews().find(v=>v.asc_getName()==='Team 1'))}", wait=5)
        pick('Team 1')(v)
        seen['rows'] = rows(v)
        return seen_and_saved(v, seen, name)
    both, copy = [['Team 1', 1], ['Team 2', 1]], [['Team 1 (2)', 1]] if copied else []
    return run, lambda s: (s['at first'] == s['undone'] == s['undone again'] == both and s['deleted'] == s['redone'] == [['Team 2', 1]] and s['in the file'] == sorted(both + copy)
                           and s['rows'] == KH and s['Excel'] == '' and s['file']['H5'] == 'before' and not s['window'] and not s['errors'])


def sheet_copied(browser, name):
    v = Visit(browser, book(views=view_xml(entry(1, TWO_COLUMNS), 'Team 1')))
    v.write('H5', 'before')
    v.js('()=>{Asc.editor.asc_copyWorksheet(0,["Copy of Sheet1"],[Asc.editor.asc_getActiveWorksheetIndex()])}', wait=8)
    seen = {'sheet': v.js('()=>Asc.editor.asc_getWorksheetName(Asc.editor.asc_getActiveWorksheetIndex())'), 'the copy': v.js(ENTRIES)}
    pick('Team 1')(v)
    seen['rows'] = rows(v)
    return seen_and_saved(v, seen, name)


def back_with_two(browser, name):
    """Two people: one deletes a view and presses Undo. Whether it comes back is ONLYOFFICE's affair; both pages and the file must say the same, with no table twice."""
    a = Visit(browser, book(views=view_xml(entry(1, TWO_COLUMNS), 'Team 1', 'Team 2')))
    b = Visit(browser, None, a.ident, who='Second')
    seen = {}
    for step, code in (('deleted', DELETE), ('undone', '()=>{Asc.editor.asc_Undo()}'), ('redone', '()=>{Asc.editor.asc_Redo()}'), ('undone again', '()=>{Asc.editor.asc_Undo()}')):
        a.js(code, wait=7)
        seen[step] = [v.js(ENTRIES) for v in (a, b)]
    seen['windows'], seen['errors of the second'] = [v.window() for v in (a, b)], b.errors[:2]
    for v in (a, b):                                       # a refusal stands in a window of its own
        if v.window():
            v.page.keyboard.press('Enter')
            v.rest(1)
    a.write('H5', 'before')
    a.rest(4)
    seen['at the end'] = [v.js(ENTRIES) for v in (a, b)]
    return seen_and_saved(a, seen, name, [b])


def right_with_two(s):
    steps = [s[k] for k in ('deleted', 'undone', 'redone', 'undone again', 'at the end')]
    return (s['deleted'][0] == [['Team 2', 1]] and all(x == y and all(n == 1 for _, n in x) for x, y in steps) and s['in the file'] == s['at the end'][0]
            and s['Excel'] == '' and s['file']['H5'] == 'before' and not s['window'] and not s['errors'] and not s['errors of the second'])


def asked_twice(browser, name):
    """The filter of a list with a merged heading is asked for twice, a view filters in between; then a column is put in before the filtered one (OFFICE-35)."""
    v = Visit(browser, book('merged headings', views=view_xml('', 'Team 1', 'Team 2')))
    add = '()=>{Asc.editor.asc_addAutoFilter()}'
    v.write('H5', 'before')
    v.go('A2:F%d' % LAST)
    v.js(add, wait=4)
    pick('Team 1')(v)
    v.filter()
    seen = {'rows': rows(v)}
    v.go('A2:F%d' % LAST)
    v.js(add, wait=4)
    seen['asked again'] = rows(v)
    v.go('C5')
    v.js('()=>{Asc.editor.asc_insertCells(Asc.c_oAscInsertOptions.InsertColumns)}', wait=5)
    seen['a column put in'] = rows(v)
    v.filter(cell='E2')                                # the same column again, at its new place
    seen['filtered again'] = rows(v)
    seen = seen_and_saved(v, seen, name)
    saved = SAVES[v.ident][-1] if seen['file']['saved'] else None
    if saved:
        with zipfile.ZipFile(io.BytesIO(saved)) as z:
            text = ''.join(z.read(part).decode('utf-8') for part in z.namelist() if 'namedSheetView' in part and part.endswith('.xml'))
        seen['columns'] = {one: re.findall(r'<columnFilter\b[^>]*?colId="(\d+)"', inner) for one, inner in re.findall(r'<namedSheetView [^>]*?name="([^"]*)"[^>]*>(.*?)</namedSheetView>', text, re.S)}
    return seen


BY_VALUE = '''()=>{const A=Asc,o=new A.AutoFiltersOptions(),f=new A.AutoFilterObj(),all=new A.CustomFilters(),one=new A.CustomFilter();
one.asc_setOperator(A.c_oAscCustomAutoFilter.equals);all.asc_setCustomFilters([one]);all.asc_setAnd(true);f.asc_setFilter(all);f.asc_setType(A.c_oAscAutoFilterTypes.CustomFilters);
o.asc_setFilterObj(f);A.editor.asc_applyAutoFilterByType(o)}'''               # as the menu "Filter by cell's value"


def two_lists(browser, name):
    """A sheet's own filter is there already: a table still gets its buttons back, and "Filter by cell's value" in another list moves the filter there (OFFICE-35)."""
    v = Visit(browser, book('two lists', views=view_xml('', 'Team 1')))
    v.write('H5', 'before')
    pick('Team 1')(v)
    seen = {}
    for step, on in (('off', 'false'), ('on', 'true')):
        v.go('A5')
        v.js("()=>{Asc.editor.asc_changeAutoFilter('Data',Asc.c_oAscChangeFilterOptions.filter,%s)}" % on, wait=4)
        seen['buttons ' + step] = v.js('()=>Asc.editor.asc_getCellInfo().asc_getAutoFilterInfo().asc_getIsAutoFilter()')
    v.go('N5')
    v.js(BY_VALUE, wait=6)
    seen['rows'] = rows(v)
    seen = seen_and_saved(v, seen, name)
    saved = SAVES[v.ident][-1] if seen['file']['saved'] else None
    if saved:
        with zipfile.ZipFile(io.BytesIO(saved)) as z:
            seen['filters'] = [re.findall(r'<(?:\w+:)?autoFilter\b[^>]*?ref="([^"]*)"', ''.join(z.read(part).decode('utf-8') for part in z.namelist() if part.startswith(folder) and part.endswith('.xml')))
                               for folder in ('xl/worksheets/', 'xl/tables/')]
    return seen


FULL, LONG = 'N' * 127, 'L' * 140


def long_names(browser, name):
    """A view with the longest name Excel opens is copied, as the View manager does it; the file also holds a name that is longer."""
    v = Visit(browser, book(views=view_xml('', FULL, LONG)))
    seen = {'before': refused_by_excel(FILES[v.ident])}
    v.js("(n)=>{Asc.editor.asc_addNamedSheetView(Asc.editor.asc_getNamedSheetViews().find(v=>v.asc_getName()===n))}", FULL, wait=5)
    seen['names'] = names(v)
    v.write('H5', 'before')
    seen['window'], seen['errors'], seen['file'] = v.window(), v.errors[:2], v.saved()
    saved = SAVES[v.ident][-1] if seen['file']['saved'] else None
    seen['names in the file'], seen['Excel'] = names_in(saved) if saved else None, refused_by_excel(saved) if saved else 'nothing saved'
    return seen


def names_stored(browser, name):
    """A file that already has views of one name: the first keeps it, and the next save puts the others right."""
    v = Visit(browser, book(views=view_xml('', 'Old', 'Old', 'old', 'Other')))
    seen = {'before': refused_by_excel(FILES[v.ident]), 'names': names(v)}
    v.write('H5', 'before')
    seen['window'], seen['errors'], seen['file'] = v.window(), v.errors[:2], v.saved()
    saved = SAVES[v.ident][-1] if seen['file']['saved'] else None
    seen['names in the file'], seen['Excel'] = names_in(saved) if saved else None, refused_by_excel(saved) if saved else 'nothing saved'
    return seen


def start_clean(browser, name):
    """The own view is not there at the next opening: every row, no error, for the person and for a colleague; it is made anew at the
    first filter. A view made by hand stays. Somebody who joins later sees the live view, and their own rows."""
    v = Visit(browser, book(views=view_xml(entry(1, nothing_inside()), OWN, 'View1', 'Private - Second')))
    seen = {'views at the first opening': v.views()}
    v.filter()
    seen['rows'] = rows(v)
    b = Visit(browser, None, v.ident, who='Second')             # joins later
    seen['views of the one who joined'], seen['rows of the one who joined'] = b.views(), rows(b)
    b.write('H6', 'after')
    v.write('H5', 'before')
    v.rest(4)
    seen['rows, still'] = rows(v)
    b.page.close()
    seen['file'] = v.saved()
    again = Visit(browser, None, v.ident)
    second = Visit(browser, None, v.ident, who='Second')
    seen['views, opened again'], seen['rows, opened again'], seen['rows of Second'] = again.views(), rows(again), rows(second)
    second.picture(name)
    again.filter()
    seen['rows, filtered again'], seen['views, filtered again'], seen['rows of Second, still'] = rows(again), again.views(), rows(second)
    seen['windows'], seen['errors'] = ''.join(x.window() for x in (again, second)), v.errors + b.errors + again.errors + second.errors
    second.page.close()
    again.write('I6', 'third')
    seen['file 2'] = again.saved()
    return seen


def clean(s):
    one, two = s['file'], s['file 2']
    return (s['views at the first opening'] == ['View1'] == s['views, opened again'] and s['rows'] == KH == s['rows, still'] == s['rows, filtered again']
            and ALL == s['rows of the one who joined'] == s['rows, opened again'] == s['rows of Second'] == s['rows of Second, still']
            and sorted(s['views of the one who joined']) == [OWN, 'View1'] and sorted(s['views, filtered again']) == [OWN + ' *', 'View1']
            and one['views'] == {OWN: ['khaki', 'khan'], 'View1': []} == two['views'] and not one['columns with nothing inside']
            and (one['H5'], one['H6']) == ('before', 'after') and two['saved'] and not s['windows'] and not s['errors'])


def layout(data):
    import openpyxl
    s = openpyxl.load_workbook(io.BytesIO(data))['Sheet1']
    return {'hidden rows': [r for r in range(1, LAST + 1) if s.row_dimensions[r].hidden], 'order': [[c.value for c in row] for row in s.iter_rows(min_row=2, max_row=LAST, max_col=6)],
            'panes': s.freeze_panes, 'print area': s.print_area, 'merged': sorted(map(str, s.merged_cells.ranges))}


def only_private(browser, name):
    """A file whose only views are private ones: opened, one cell typed, saved, opened again; nothing else has changed."""
    kh = '<columnFilter colId="3" id="%s"><filter colId="3"><x:filters><x:filter val="khaki"/></x:filters></filter></columnFilter>' % guid()
    data = book('as laid out', view_xml(entry(1, kh), OWN, 'Private - Second'))
    v = Visit(browser, data)
    seen = {'views': v.views(), 'rows': rows(v)}
    v.write('H5', 'before')
    seen['windows'], seen['errors'] = v.window(), v.errors[:2]
    seen['file'] = v.saved()
    was, now = layout(data), layout(FILES[v.ident])
    seen['changed'] = [k for k in was if was[k] != now[k]]
    seen['layout'] = {k: x for k, x in now.items() if k != 'order'}
    again = Visit(browser, None, v.ident)
    seen['views, opened again'], seen['rows, opened again'] = again.views(), rows(again)
    seen['value'] = again.value('H5')
    again.picture(name)
    seen['windows'] += again.window()
    seen['errors'] += again.errors[:2]
    again.page.close()
    return seen


def shown(browser, name):
    """A view made by hand holds a column with nothing inside: showing it, filtering in it, a colleague showing it."""
    v = Visit(browser, book(views=view_xml(entry(1, nothing_inside(0) + nothing_inside()), *TEAM)))
    b = Visit(browser, None, v.ident, who='Second')
    for one in (v, b):
        pick('Team 1')(one)
        one.rest(2)
    seen = {'empty columns': v.js(EMPTY) + b.js(EMPTY)}
    v.filter()
    b.rest(2)
    seen['rows'], seen['rows of Second'] = rows(v), rows(b)
    b.write('H6', 'after')
    v.write('H5', 'before')
    seen['windows'], seen['errors'] = v.window() + b.window(), v.errors + b.errors
    v.picture(name)
    b.page.close()
    seen['file'] = v.saved()
    return seen


def by_words(kind, right, word='n0'):
    """Default is filtered (by words, by a month); the own view and one made by hand start from it. Saved, the one made by hand shows the
    same rows again."""
    def run(browser, name):
        v = Visit(browser, book(kind))
        seen = {'rows in Default': rows(v)}
        v.js('()=>{Asc.editor.asc_addNamedSheetView(null,true)}', wait=5)
        made = [x[:-2] for x in v.views() if x.endswith(' *')]
        seen['made'], seen['rows in the new view'] = made, rows(v)
        v.write('H5', 'before')
        v.filter(cell='F2', word=word)
        seen['views'], seen['errors'], seen['windows'] = v.views(), v.errors[:2], v.window()
        v.write('H6', 'after')
        seen['file'] = v.saved()
        again = Visit(browser, None, v.ident)
        pick(made[0])(again)
        seen['rows in the view, opened again'] = rows(again)
        seen['errors'] += again.errors[:2]
        again.picture(name)
        again.page.close()
        return seen
    return run, lambda s: (s['rows in Default'] == right == s['rows in the new view'] == s['rows in the view, opened again'] and not s['errors']
                           and not s['windows'] and s['file']['saved'] and (s['file']['H5'], s['file']['H6']) == ('before', 'after'))


# Twelve moments that repeat down the list: on both sides of ten o'clock and of 10:15, the same time a day earlier and later, and in the evening. Half a second, because a
# moment that is exactly the filter's first one may fall on either side of it by rounding, in every program.
MOMENTS = [(5, 9, 59, 30), (5, 10, 0, 30), (5, 10, 14, 45), (5, 10, 15, 10), (5, 10, 15, 50), (5, 10, 16, 5), (5, 10, 59, 40), (5, 11, 0, 20), (6, 10, 15, 30), (4, 10, 15, 30),
           (5, 22, 15, 30), (5, 0, 0, 20)]
UNITS = {'hour': {1, 2, 3, 4, 5, 6}, 'minute': {3, 4}, 'second': {3}}      # which of them each filter shows


def timed_book(unit):
    """The table filtered in Default by one hour, one minute or one second, as another program stores it."""
    import datetime
    import openpyxl
    from openpyxl.worksheet.filters import AutoFilter, DateGroupItem, FilterColumn, Filters
    b = openpyxl.load_workbook(io.BytesIO(book()))
    s = b['Sheet1']
    for i in range(3, LAST + 1):
        day, hour, minute, second = MOMENTS[i % 12]
        s.cell(i, 2).value = datetime.datetime(2026, 4, day, hour, minute, second, 500000)
        s.cell(i, 2).number_format = 'yyyy-mm-dd hh:mm:ss'
        s.row_dimensions[i].hidden = i % 12 not in UNITS[unit]
    one = DateGroupItem(dateTimeGrouping=unit, **{k: int(v) for k, v in wanted(unit).items() if k != 'dateTimeGrouping'})
    s.tables['Data'].autoFilter = AutoFilter(ref='A2:F%d' % LAST, filterColumn=[FilterColumn(colId=1, filters=Filters(dateGroupItem=[one]))])
    raw = io.BytesIO()
    b.save(raw)
    return raw.getvalue()


def wanted(unit):
    parts = {'year': '2026', 'month': '4', 'day': '5', 'hour': '10', 'minute': '15', 'second': '10'}
    return {**{k: parts[k] for k in list(parts)[:list(parts).index(unit) + 1]}, 'dateTimeGrouping': unit}


def dates_in(data):
    """The date filters a saved file holds: of its tables, and of its sheet views."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return [[dict(re.findall(r'(\w+)="([^"]*)"', one)) for part in z.namelist() if re.fullmatch(where, part)
                 for one in re.findall(r'<(?:\w+:)?dateGroupItem\b([^>]*)>', z.read(part).decode('utf-8'))] for where in (r'xl/tables/[^/]+\.xml', r'xl/namedSheetViews/[^/]+\.xml')]


def shown_rows(v, last=200):
    return v.js('(n)=>{const s=Asc.editor.getJsApi().GetActiveSheet(),o=[];for(let r=3;r<=n;r++)if(!s.GetRange("A"+r).GetEntireRow().GetHidden())o.push(r);return o}', last)


def by_time(unit):
    """Default is filtered by an hour, a minute or a second; a view is made from it. The same rows for the person, for a colleague in the file, for one who joins later, and when the
    saved file is opened; the same words in the file, also when it is saved a second time. A time of day that is lost makes no error: only the rows tell."""
    right = [r for r in range(3, 201) if r % 12 in UNITS[unit]]

    def run(browser, name):
        v = Visit(browser, timed_book(unit))
        b = Visit(browser, None, v.ident, who='Second')
        seen = {'in Default': shown_rows(v) == right}
        v.js('()=>{%s}' % NEW_VIEW, wait=8)
        made = [x[:-2] for x in v.views() if x.endswith(' *')]
        c = Visit(browser, None, v.ident, who='Third')
        for one in (b, c):
            pick(made[0])(one)
            one.rest(3)
        told = [shown_rows(x) for x in (v, b, c)]
        seen['in the view'], seen['rows'] = [x == right for x in told], [x[:6] for x in told]
        seen['windows'], seen['errors'] = ''.join(x.window() for x in (v, b, c)), (v.errors + b.errors + c.errors)[:2]
        v.picture(name)
        b.page.close()
        c.page.close()
        v.write('H5', 'before')
        seen['file'], files = v.saved(), []
        files.append(FILES[v.ident])
        again = Visit(browser, None, v.ident)
        pick(made[0])(again)
        told = shown_rows(again)
        seen['opened again'], seen['rows, opened again'] = told == right, told[:6]
        again.write('H6', 'after')
        seen['windows'] += again.window()
        seen['errors'] += again.errors[:2]
        seen['file 2'] = again.saved()
        files.append(FILES[v.ident])
        seen['held in the files'] = [dates_in(x) for x in files]
        return seen

    def good(s):
        return (s['in Default'] and s['in the view'] == [True] * 3 and s['opened again'] and s['file']['saved'] and s['file 2']['saved'] and s['file 2']['H6'] == 'after'
                and all(held == [wanted(unit)] for file in s['held in the files'] for held in file) and not s['windows'] and not s['errors'])
    return run, good


def khaki():
    return '<columnFilter colId="3" id="%s"><filter colId="3"><x:filters><x:filter val="khaki"/></x:filters></filter></columnFilter>' % guid()


def older_tab(browser, name):
    """A file that holds the private views of two people. One of them works in a tab from before the editor was changed: there the stored view is still in use, and the filter is
    recorded in it, by its number. Everybody else has the new script, where that view is set aside: a colleague in a view of their own, the same person in a second tab, whose new
    view has the very name of the stored one, and somebody who joins later without a view. Nobody's rows may move, nothing may land in Default, in the page or in the file.
    PUBLISHED_SCRIPT: a folder with the image's own script for that tab; faults.py gives it."""
    stored_views = view_xml('', OWN, 'Private - Second', 'View1')
    for who in (OWN, 'Private - Second'):
        stored_views = re.sub(r'(<namedSheetView name="%s" id="[^"]*">)' % re.escape(who), lambda m: m[1] + entry(1, khaki()), stored_views)
    a = Visit(browser, book(views=stored_views), old=os.environ.get('PUBLISHED_SCRIPT', ''))
    seen = {'the older script': sorted(set(a.served)), 'the older tab, at the start': rows(a)}
    b = Visit(browser, None, a.ident, who='Second')
    c = Visit(browser, None, a.ident)
    seen['at the start'] = [rows(b), rows(c)]
    b.filter(cell='C2', word='P1')
    b.rest(4)
    c.filter(cell='F2', word='n0')
    c.rest(4)
    seen['own filters'] = [rows(b), rows(c)]
    seen['the older tab, after the others'] = rows(a)
    a.filter()                                   # the change that names the stored view
    b.rest(6)
    c.rest(2)
    d = Visit(browser, None, a.ident, who='Third')
    seen['the older tab'], seen['after it'], seen['the one who joined'] = rows(a), [rows(b), rows(c)], rows(d)
    d.write('H5', 'before')
    c.write('H6', 'after')
    b.rest(4)
    seen['still'] = [rows(b), rows(c), rows(d)]
    seen['views'] = [sorted(x.views()) for x in (b, c, d)]
    seen['windows'], seen['errors'] = ''.join(x.window() for x in (a, b, c, d)), (a.errors + b.errors + c.errors + d.errors)[:2]
    d.picture(name)
    for x in (a, b, d):
        x.page.close()
    seen['file'] = c.saved()
    seen['hidden in the file'] = layout(FILES[a.ident])['hidden rows'][:6]
    again, second = Visit(browser, None, a.ident), Visit(browser, None, a.ident, who='Second')
    seen['opened again'], seen['views, opened again'] = [rows(again), rows(second)], [again.views(), second.views()]
    seen['errors'] += again.errors[:2] + second.errors[:2]
    again.page.close()
    second.page.close()
    return seen


def nobody_moved(s):
    own = [[8, 17, 26], [2, 6, 10, 14]]
    # The older script finds the view of a change by its name, so the older tab also takes the filter that the same person set in the second tab ("n0"): it shows the rows
    # both filters leave. It never takes the colleague's ("P1"), and the newer tabs take nothing of it.
    both = [n for n in range(1, 28) if n % 6 in (0, 4) and n % 4 == 2][:4]
    return (s['the older script'] and s['the older tab, at the start'] == [4, 10, 16, 22] and s['the older tab'] == both      # it did work in the stored view
            and s['at the start'] == [ALL, ALL] and s['own filters'] == s['after it'] == own and s['still'] == own + [ALL] and s['the one who joined'] == ALL
            and s['views'] == [sorted(['View1', 'Private - Second *', OWN]), sorted(['View1', 'Private - Second', OWN + ' *']), sorted(['View1', 'Private - Second', OWN])]
            and s['file']['saved'] and s['file']['views'] == {'View1': [], OWN: ['n0'], 'Private - Second': ['P1']} and s['file']['default filter'] == [] == s['hidden in the file']
            and (s['file']['H5'], s['file']['H6']) == ('before', 'after') and s['opened again'] == [ALL, ALL] and s['views, opened again'] == [['View1']] * 2
            and not s['windows'] and not s['errors'])


def loaded_again(browser, name):
    """The editor loads the file again in the open tab (as when it got a newer version meanwhile), redraws asked all the time."""
    v = Visit(browser, book())
    said = v.js("""()=>{const e=Asc.editor, info=Object.values(e).find(x=>x&&typeof x==='object'&&typeof x.get_Wopi==='function');
      if(!info) return 'no document info found'; const t=setInterval(()=>window.dispatchEvent(new Event('resize')),40);
      setTimeout(()=>clearInterval(t),15000); setTimeout(()=>e.asc_refreshFile(info),10); return 'asked'}""")
    v.rest(25)
    seen = {'asked': said, 'errors': v.errors[:2], 'windows': v.window()}
    v.js('()=>{Asc.editor.asc_showWorksheet(1)}', wait=2)
    v.filter()
    seen['rows'] = rows(v)
    v.picture(name)
    v.page.close()
    return seen


def renamed(v):
    v.filter()
    v.js('()=>{Asc.editor.asc_clearFilter()}', wait=4)
    v.go('D5')
    v.js('()=>{Asc.editor.asc_changeDisplayNameTable("Data","Data2")}', wait=5)


def column(v):
    v.go('C5')
    v.js('()=>{Asc.editor.asc_insertCells(Asc.c_oAscInsertOptions.InsertColumns)}', wait=6)
    v.js('()=>{Asc.editor.asc_Undo()}', wait=4)


def undone(v):
    v.filter()
    v.js('()=>{Asc.editor.asc_Undo()}', wait=5)


def two(browser, name):
    """Both have the file open. One filters in a view without an entry; the other sees every row, and both go on typing."""
    a = Visit(browser, book(views=view_xml('')))
    b = Visit(browser, None, a.ident, who='Second')
    a.filter()
    b.write('H6', 'after')
    a.write('H5', 'before')
    a.rest(8)
    b.rest(1)
    seen = {'rows': rows(a), 'rows of the other': rows(b), 'windows': a.window() + b.window(), 'errors': a.errors + b.errors}
    b.picture(name)
    b.page.close()
    seen['file'] = a.saved()
    return seen


def default_first(browser, name):
    """Second's filter reaches Default, for everyone, past our page. Then Tester filters in a view made
    by hand, which has no entry."""
    v = Visit(browser, book(views=view_xml('', *TEAM)))
    pick('Team 1')(v)
    b = Visit(browser, None, v.ident, who='Second')
    past_our_page(b)
    b.filter()
    v.rest(3)
    seen = {'rows of the other': rows(b), 'rows before': rows(v)}
    v.filter()
    v.write('H5', 'before')
    b.rest(8)
    b.write('H6', 'after')
    v.rest(4)
    seen.update({'rows': rows(v), 'windows': v.window() + b.window(), 'errors': v.errors + b.errors})
    v.picture(name)
    b.page.close()
    seen['file'] = v.saved()
    return seen


def by_hand(browser, name):
    """The way out for a person on an editor without the correction: every step clicked."""
    v = Visit(browser, book(views=view_xml('')))
    menu = v.frame.locator('#slot-btn-sheet-view button').last
    v.frame.locator('a[data-tab="view"]').first.click()
    v.rest(2)
    menu.click()
    v.rest(1)
    v.frame.get_by_text('Default', exact=True).last.click()
    v.rest(3)
    seen = {'in Default': v.views()}
    menu.click()
    v.rest(1)
    v.frame.get_by_text('View manager', exact=True).last.click()
    v.rest(2)
    v.frame.locator('#view-manager-list .item', has_text=OWN).click()
    v.frame.locator('#view-manager-btn-delete').click()
    v.rest(1)
    v.picture(name + '-manager')
    v.frame.locator('.asc-window button', has_text='Yes').last.click()
    v.rest(3)
    v.page.keyboard.press('Escape')
    v.rest(2)
    seen['after the deletion'] = v.views()
    v.filter()
    v.write('H5', 'before')
    seen.update({'rows': rows(v), 'windows': v.window(), 'errors': v.errors})
    v.picture(name)
    seen['file'] = v.saved()
    return seen


def late(spent):
    """An error in a change our page does not hold (a column put in stops on the same missing entry), out of a timer: when
    ONLYOFFICE's own listener still works, and after it took itself off."""
    def cause(v):
        if spent:
            v.js(SPENT)
        v.go('E5')
        v.js('()=>{setTimeout(function(){Asc.editor.asc_insertCells(Asc.c_oAscInsertOptions.InsertColumns)},10)}', wait=8)
    return cause


SPENT = "()=>{window.onerror('Script error.', '', 0, 0, null); window.onunhandledrejection({reason: {message: 'Script error.', stack: 'chrome-extension://x'}})}"


def goes_on(browser, name):
    """Harmless, once ONLYOFFICE's own listener is off: a refused clipboard, an error of the toolbar; and an error in a timer of our page at any time. Typing and saving go on."""
    v = Visit(browser, book(views=view_xml('')))
    v.write('H5', 'before')
    ours = next(f for f in v.page.frames if '/hosting/wopi/' in f.url)
    ours.evaluate("()=>{const w=document.querySelector('iframe[name=frameEditor]').contentWindow; w.setTimeout(function(){throw new Error('layout')},10)}")
    v.rest(2)
    v.js(SPENT)
    v.js("()=>{Promise.reject(new DOMException('no', 'NotAllowedError')); setTimeout(function(){throw new Error('toolbar')},10)}", wait=4)
    v.write('H6', 'after')
    seen = {'window': v.window(), 'typed on the screen': v.value('H6')}
    v.picture(name)
    seen['noted'] = [text for text in ('an error of our own page', 'a refused promise', 'an error beside the sheet') if text in server_log()]
    seen['file'] = v.saved()
    return seen


def stops(from_default, cause=lambda v: v.filter()):
    """The editor's own fault, met in the own view or by a filter that waited for it."""
    def run(browser, name):
        v = Visit(browser, book(views=view_xml('')))
        v.write('H5', 'before')
        if from_default:
            pick(None)(v)
        logged = in_log()
        cause(v)
        seen = {'window': v.window(), 'logged': in_log() - logged}
        v.picture(name)
        v.page.keyboard.press('Enter')
        v.rest(1)
        v.write('H6', 'after')
        seen['typed on the screen'] = v.value('H6')
        seen['file'] = v.saved(stopped=True)
        return seen
    return run


def server_log():
    return subprocess.run(['docker', 'exec', 'editor', 'sh', '-c', 'cat /var/log/onlyoffice/documentserver/docservice/out.log'],
                          capture_output=True, text=True, encoding='utf-8', errors='replace').stdout


def in_log():
    return server_log().count('changesError')


ERROR = 'An error occurred during the work with the document.'
TWO = lambda s, name, default: (s['rows'] == KH and not s['windows'] and not s['errors'] and (s['file']['H5'], s['file']['H6']) == ('before', 'after')
                                and s['file']['views'].get(name) == ['khaki', 'khan'] and s['file']['default filter'] == default)


def three_steps(together):
    """One person filters while another switches the filter buttons off, then on over the table and the cells beside it, then filters:
    the first person's rows stay as they are."""
    def run(browser, name):
        v = Visit(browser, book('notes beside', view_xml('', 'View1')))
        b = Visit(browser, None, v.ident, who='Second')
        b.filter()                               # both in their own views
        v.filter(cell='F2', word='n0', wait=0 if together else 8)
        button(b, 'A5')
        button(b, 'A2:P2')
        v.rest(6)
        seen = {'rows before': rows(v)}
        b.filter(cell='C2', word='P1')
        v.write('H5', 'before')
        v.rest(4)
        seen['rows'], seen['rows of the other'] = rows(v), rows(b)
        v.picture(name)
        seen['windows'], seen['errors'] = v.window() + b.window(), v.errors[:2] + b.errors[:2]
        b.page.close()
        seen['file'] = v.saved()
        return seen
    return run, lambda s: (s['rows before'] == s['rows'] and s['rows'] in ([ALL, [2, 6, 10, 14]] if together else [ALL]) and s['rows of the other'] == [8, 17, 26]
                           and not s['windows'] and not s['errors'] and s['file']['H5'] == 'before' and s['file']['default filter'] == [])


# The first row and the columns of the sheet's own range filter, counted from 0; null without one.
RANGE = """()=>{const r=Asc.editor.getJsApi().GetActiveSheet().AutoFilter.GetRange();if(!r)return null;
  const [a,b]=r.GetAddress(false,false).split(':').map(x=>/([A-Z]+)(\\d+)$/.exec(x)),n=x=>[...x].reduce((s,c)=>s*26+c.charCodeAt(0)-64,0)-1;return [+a[2]-1,n(a[1]),n(b[1])]}"""


def hidden_by_hand(browser, name):
    """In a view, rows of the table are hidden by hand and a group is closed. Filter buttons put on another list change nothing of that,
    whoever puts them there."""
    v = Visit(browser, book('notes below', view_xml('', *TEAM)))
    b = Visit(browser, None, v.ident, who='Second')
    pick('Team 1')(v)
    pick('Team 2')(b)
    v.go('A4')
    v.js('()=>{Asc.editor.asc_hideRows()}', wait=3)
    v.go('A7:A8')
    v.js('()=>{Asc.editor.asc_changeGroupDetails(false)}', wait=5)
    both = lambda: [x.js(RANGE) for x in (v, b)]
    seen = {'rows': [rows(v), rows(b)], 'the range filter': [both()]}
    button(b, 'J102:K102')
    v.rest(5)
    seen['the range filter'].append(both())
    seen['a colleague puts buttons on'] = [rows(v), rows(b)]
    button(v, 'J102')
    b.rest(5)
    seen['the range filter'].append(both())
    button(v, 'J102:K102')
    b.rest(5)
    seen['the range filter'].append(both())
    seen['the person, off and on'] = [rows(v), rows(b)]
    v.picture(name)
    seen['windows'], seen['errors'] = v.window() + b.window(), v.errors[:2] + b.errors[:2]
    b.page.close()
    v.page.close()
    return seen


def asked_first(browser, name):
    """What an operator asks before the editor is replaced (tools/editor_safety.py open): no while a file is open, for editing or reading."""
    settings = OUT / 'check.json'
    settings.write_text('{"editor_container": "editor"}')

    def said():
        return subprocess.run([sys.executable, 'tools/editor_safety.py', '--config', str(settings), 'open'], capture_output=True, text=True, timeout=120)
    one = Visit(browser, book())
    two_open = Visit(browser, None, one.ident, who='Second')
    seen = {'two open': (lambda r: [r.returncode, r.stdout.splitlines()[-1:]])(said())}
    two_open.page.close()
    one.rest(3)
    seen['one open'] = said().returncode
    one.page.close()
    for _ in range(12):
        time.sleep(5)
        last = said()
        if last.returncode == 0:
            break
    seen['closed'] = [last.returncode, last.stdout.splitlines()[-1:]]
    return seen


OURS = {
    'clean': {
        'asked before a release': (asked_first, lambda s: s == {'two open': [2, ['do NOT replace the editor: 2 open tab(s)']], 'one open': 2, 'closed': [0, ['no file is open']]}),
        'start clean': (start_clean, clean),
        'only private views, one cell typed': (only_private, lambda s: s['views'] == [] == s['views, opened again'] and s['rows'] == ALL == s['rows, opened again']
                                              and s['file']['saved'] and s['file']['views'] == {} and s['value'] == 'before' and not s['changed']
                                              and s['layout']['hidden rows'] == [20, 31] and not s['windows'] and not s['errors']),
        'the own view, made anew at every opening': simple(team=False),
        'the filter waits for the own view': simple(before=pick(None), team=False),
        'two people at once': (two, lambda s: s['rows of the other'] == ALL and TWO(s, OWN, [])),
        'a column put in and taken back, own view': simple(before=lambda v: (v.filter(), column(v)), team=False),
        'OK with everything ticked, own view': simple(before=ticked, team=False),
        'filtered by words, a view made from it': by_words('words', KH),
        'filtered by a month, a view made from it': by_words('dates', [1, 13, 25], 'n3'),
        'filtered by an hour, a view made from it': by_time('hour'),
        'filtered by a minute, a view made from it': by_time('minute'),
        'filtered by a second, a view made from it': by_time('second'),
        'a filter from an older tab, in a stored private view': (older_tab, nobody_moved),
        'loaded again in the open tab': (loaded_again, lambda s: s['asked'] == 'asked' and s['rows'] == KH and not s['errors'] and not s['windows']),
    },
    'view': {
        'the view has no entry': simple(),
        'the entry is from when the table was a range': simple(views=entry(0)),
        'an entry of a table that is gone': simple(views=entry(7)),
        'a plain range': simple('range'),
        'a stored sort rule': simple(views=sorted_entry()),
        'a column with nothing inside': simple(views=entry(1, nothing_inside(0) + nothing_inside())),
        'the same, shown to two people': (shown, lambda s: not s['empty columns'] and s['rows'] == KH == s['rows of Second'] and not s['file']['columns with nothing inside']
                                          and TWO(s, 'Team 1', [])),
        'another person filtered in Default first': (default_first, lambda s: s['rows of the other'] == KH and s['rows before'] == ALL
                                                     and TWO(s, 'Team 1', ['khaki', 'khan'])),
    },
    'made': {
        'a column put in and taken back': simple(before=column),
        'the table renamed': simple(views=entry(1), before=renamed),
        'filter, undo, filter': simple(before=undone),
        'OK with everything ticked': simple(before=ticked),
        'buttons off and on, a cell of the table selected': simple('notes beside', before=off_and_on('A5')),
        'buttons off and on, A2:P2 selected': simple('notes beside', before=off_and_on('A2:P2')),
        'buttons off and on, A2:P2 selected, own view': simple('notes beside', before=off_and_on('A2:P2'), team=False),
        'buttons off, taken back': simple(before=off_and_back),
        'buttons off and on, a plain range': simple('range', before=off_and_on('A2:F2')),
        'buttons off and on by a colleague, then a filter': three_steps(False),
        'the same, while the first person filters': three_steps(True),
        'rows hidden by hand and a closed group stay': (hidden_by_hand, lambda s: s['rows'][0] == [1, 3, 4, 7] and s['rows'] == s['a colleague puts buttons on'] == s['the person, off and on']
                                                        and s['the range filter'] == [[None] * 2, [[101, 9, 10]] * 2, [None] * 2, [[101, 9, 10]] * 2]
                                                        and not s['windows'] and not s['errors']),
    },
    'several': {
        'three views deleted at once, in the order of the list': several(['Go 1', 'Go 2', 'View1']),
        'three views deleted at once, the own one first': several(['View1', 'Go 2', 'Go 1']),
    },
    'excel': {
        'columns filtered and cleared, own view': cleared(False),
        'columns filtered and cleared, a view made by hand': cleared(True),
        'a file that holds columns without a filter, one cell typed': (empty_ones_stored, lambda s: s['before'] and s['Excel'] == '' and s['file']['H5'] == 'before' and len(s['file']['views']) == 20
                                                                        and not s['window'] and not s['errors']),
        'two people make a view at the same moment': two_new_views(),
        'two people give one name at the same moment': two_renames(),
        'a view renamed to a name that is taken': (name_taken, right_names),
        'the first of two views deleted, the second gets its name back': (name_back, lambda s: s['names'] == [['View1', 'View1 (2)']] * 2 and s['after'] == [['View1']] * 2 and s['in'] == ['View1 *']
                                                                           and s['names in the file'] == ['View1'] and s['Excel'] == '' and s['file']['H5'] == 'before' and not s['windows'] and not s['errors']),
        'names as long as Excel takes, and longer': (long_names, lambda s: 'a name of 140 characters' in s['before'] and sorted(s['names in the file']) == s['names'] == ['L' * 127, 'N' * 123 + ' (2)', FULL]
                                                     and s['Excel'] == '' and s['file']['H5'] == 'before' and not s['window'] and not s['errors']),
        'a file that has views of one name, one cell typed': (names_stored, lambda s: 'two views named old' in s['before'] and s['names in the file'] == ['Old', 'Old (2)', 'old (3)', 'Other']
                                                               and s['names'] == sorted(s['names in the file']) and s['Excel'] == '' and s['file']['H5'] == 'before' and not s['window'] and not s['errors']),
        'a view deleted and brought back': brought_back(False),
        'a view deleted and brought back, then copied': brought_back(True),
        'a sheet copied with its view': (sheet_copied, lambda s: s['sheet'] == 'Copy of Sheet1' and s['the copy'] == [['Team 1', 1]] and s['in the file'] == [['Team 1', 1]] * 2 and s['rows'] == KH
                                         and s['Excel'] == '' and s['file']['H5'] == 'before' and not s['window'] and not s['errors']),
        'two people, one deletes a view and presses Undo': (back_with_two, right_with_two),
        'a filter asked for twice, a merged heading, a column put in': (asked_twice, lambda s: s['rows'] == s['asked again'] == s['a column put in'] == s['filtered again'] == KH and s['Excel'] == '' == s['untidy']
                                                                        and sorted(s['columns']['Team 1']) == ['4', '5'] and len(s['columns']['Team 2']) == len(set(s['columns']['Team 2']))
                                                                        and s['file']['I5'] == 'before' and not s['window'] and not s['errors']),
        'a table and two lists: buttons back on, and a filter by the value of a cell': (two_lists, lambda s: (s['buttons off'], s['buttons on']) == (False, True) and s['rows'] == [3, 9, 15, 19]
                                                                                       and s['filters'] == [['N2:O20'], ['A2:F%d' % LAST]] and s['Excel'] == '' == s['untidy'] and s['file']['H5'] == 'before'
                                                                                       and not s['window'] and not s['errors']),
    },
}
STOPPED = lambda s: (ERROR in s['window'] and s['window'].count(ERROR) == 1 == s['logged'] and not s['typed on the screen']
                     and 'before' in (s['file'].get('H5'), s['file'].get('I5')) and not s['file'].get('H6'))      # I5: the column was put in
FAULT = {
    'in the own view': (stops(False), STOPPED),
    'the filter waited for the own view': (stops(True), STOPPED),
    'harmless errors': (goes_on, lambda s: not s['window'] and s['typed on the screen'] == 'after' == s['file'].get('H6') and len(s['noted']) == 3),
    'an error in a callback': (stops(False, late(False)), STOPPED),
    'an error in a callback, nobody else listening': (stops(False, late(True)), STOPPED),
    'filtered by words, a view made from it': (by_words('words', KH)[0], lambda s: s['rows in the new view'] == KH and not s['rows in the view, opened again']),
    'the way out by hand': (by_hand, lambda s: OWN not in ''.join(s['after the deletion']) and s['rows'] == [4, 6, 10, 12] and not s['windows'] and not s['errors']
                            and s['file'].get('H5') == 'before' and s['file']['views'].get(OWN) == ['khaki', 'khan']),
}


def uncorrect(path):
    import patch_sdkjs
    script = Path(path)
    text = script.read_text(encoding='utf-8', errors='surrogateescape')
    for old, new in patch_sdkjs.CLEAN_CHANGES + patch_sdkjs.VIEW_CHANGES + patch_sdkjs.WORDS_CHANGES:
        assert text.count(new) == 1, 'the correction is not in the script'
        text = text.replace(new, old)
    script.chmod(0o644)
    script.write_text(text, encoding='utf-8', errors='surrogateescape')
    patch_sdkjs.refresh_gzip(script, script.read_bytes())
    for suffix in ('.bin', '.cache'):
        script.with_suffix(suffix).unlink(missing_ok=True)
    print('OFFICE-15 to 17 taken out again')


def main(which, cases=None):
    from playwright.sync_api import sync_playwright
    OUT.mkdir(exist_ok=True)
    threading.Thread(target=ThreadingHTTPServer(('0.0.0.0', 9000), Host).serve_forever, daemon=True).start()
    failed, before = [], in_log()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for number, (name, (run, right)) in enumerate((cases or {**OURS, 'fault': FAULT}[which]).items(), 1):
            for attempt in (1, 2):               # a page now and then fails to load on a slow runner; a wrong answer is not asked twice
                try:
                    seen = run(browser, f'{which}-{number:02}')
                    good = bool(right(seen))
                    break
                except Exception as error:       # the error's own first lines, and where in the trial
                    seen, good = {'the trial broke': f'{type(error).__name__}: {error}'[:900] + '\n' + traceback.format_exc()[:900]}, False
                    for page in [page for c in browser.contexts for page in c.pages]:
                        page.screenshot(path=OUT / f'{which}-{number:02}-broke{attempt}.png')
                        page.close()
            if not which.endswith('fault') and in_log() != before:
                seen, good, before = {**seen, "the server's log": 'changesError'}, False, in_log()
            print(('ok    ' if good else 'WRONG ') + name + '\n      ' + json.dumps(seen), flush=True)
            if not good:
                failed.append(name)
    if not which.endswith('fault') and in_log() != before:
        failed.append("the server's log has a changesError")
    failed += refused_so_far()
    print('RESULT', which, 'wrong: ' + '; '.join(failed) if failed else 'all right')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(uncorrect(sys.argv[2]) if sys.argv[1] == 'uncorrect' else main(sys.argv[1]))
