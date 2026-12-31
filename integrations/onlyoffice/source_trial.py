#!/usr/bin/env python3
"""Is an editor built from the public source the same as the image's own? (P61) Made-up workbooks, on GitHub only (`editor-source-trial.yml`).

    source_trial.py cases    the same cases on an editor without any correction, each answer printed: to be laid beside another editor's
    source_trial.py speed    opening (first time, then from the browser's store), 5,000 rows, memory, the server's save
"""
import io
import json
import statistics
import sys
import threading
import time
from http.server import ThreadingHTTPServer

import openpyxl

import filter_trial as t
import table_trial

CASES = {**{'clean: ' + k: t.OURS['clean'][k] for k in ('two people at once', 'filtered by words, a view made from it', 'loaded again in the open tab')},
         **{'view: ' + k: t.OURS['view'][k] for k in ('a plain range', 'the view has no entry', 'a stored sort rule')},
         **{'fault: ' + k: t.FAULT[k] for k in ('in the own view', 'harmless errors', 'filtered by words, a view made from it')},
         **{'heading: ' + k: v for k, v in table_trial.CASES['heading-fault'].items()}}
LOADED = '()=>!!(window.Asc&&Asc.editor&&Asc.editor.asc_getWorksheetsCount&&Asc.editor.asc_getWorksheetsCount()>1)'


def large(rows=5000):
    b = openpyxl.Workbook()
    b.active.title = 'Main'
    s = b.create_sheet('Sheet1')
    s.append(['No', 'Code', 'Kind', 'Amount', 'Twice', 'Note'])
    for i in range(1, rows + 1):
        s.append([i, 'c%05d' % (i * 7919 % rows), ('khaki', 'blue', 'khan', 'green')[i % 4], i * 7 % 997, f'=D{i + 1}*2', 'n%d' % i])
    s.auto_filter.ref = f'A1:F{rows + 1}'
    b.active = 1
    raw = io.BytesIO()
    b.save(raw)
    return raw.getvalue()


def opened(where, ident):
    page, sizes = where.new_page(viewport={'width': 1500, 'height': 900}), {}

    def came(r):
        if '/cell/sdk-all' in r.url:
            sizes[r.url.split('?')[0].rsplit('/', 1)[1]] = r.headers.get('content-length')
    page.on('response', came)
    start = time.time()
    page.goto(f'http://localhost:9000/open?file={ident}&who=Tester')
    while time.time() - start < 180:
        frame = next((f for f in page.frames if 'spreadsheeteditor' in f.url), None)
        try:
            if frame and frame.evaluate(LOADED):
                return page, frame, round(time.time() - start, 2), sizes
        except Exception:
            pass
        page.wait_for_timeout(50)
    raise RuntimeError('did not load')


def speed(browser):
    first, again, seen = [], [], {}
    for n in range(4):
        where = browser.new_context()
        for kind, times in (('first', first), ('again', again)):
            ident = f'speed{n}{kind}'
            t.FILES[ident] = t.book()
            page, frame, took, sizes = opened(where, ident)
            times.append(took)
            seen.setdefault('sent to the browser, bytes', sizes)
            page.wait_for_timeout(4000)
            seen['script memory, MB'] = round(frame.evaluate('()=>performance.memory.usedJSHeapSize') / 1e6)
            page.close()
        where.close()
    seen.update({'opened the first time, s': first, 'first, middle': statistics.median(first[1:]),
                 'opened again, s': again, 'again, middle': statistics.median(again[1:])})
    t.FILES['large'] = large()
    page, frame, seen['5,000 rows opened, s'], _ = opened(browser, 'large')
    page.wait_for_timeout(8000)

    def run(code):
        return round(frame.evaluate('()=>{const e=Asc.editor,n=performance.now();' + code + ';return performance.now()-n}'))
    seen['all formulas anew, ms'] = [run('e.asc_calculate(Asc.c_oAscCalculateType.All)') for _ in range(3)]
    seen['1,000 cells written, ms'] = run('const s=e.getJsApi().GetSheet("Sheet1");for(let r=2;r<1002;r++)s.GetRange("H"+r).SetValue("w"+r)')
    page.wait_for_timeout(3000)
    start = time.time()
    page.close()
    while not t.SAVES.get('large') and time.time() - start < 150:
        time.sleep(.2)
    saved = t.SAVES.get('large')
    seen['saved by the server after closing, s'] = round(time.time() - start, 1) if saved else 'not saved'
    seen['H1001 in the file'] = openpyxl.load_workbook(io.BytesIO(saved[-1]))['Sheet1']['H1001'].value if saved else None
    print(json.dumps(seen, indent=1), flush=True)
    return 0 if seen['H1001 in the file'] == 'w1001' else 1


if __name__ == '__main__':
    if sys.argv[1] == 'cases':
        sys.exit(t.main('source-fault', CASES))
    from playwright.sync_api import sync_playwright
    threading.Thread(target=ThreadingHTTPServer(('0.0.0.0', 9000), t.Host).serve_forever, daemon=True).start()
    with sync_playwright() as p:
        sys.exit(speed(p.chromium.launch(args=['--enable-precise-memory-info'])))
