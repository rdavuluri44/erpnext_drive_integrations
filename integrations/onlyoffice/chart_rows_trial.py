#!/usr/bin/env python3
"""Does a chart go along with its rows when rows are deleted? (P61; DocumentServer issues 3600 and 2031.) In the real editor, a made-up workbook; GitHub runs it.

    chart_rows_trial.py rows

The chart shows B10:C20. Rows 3 to 5 go, above it, then rows 12 to 13, inside it. Excel LTSC 2021: rows 7 to 17, then 7 to 15, the same for a plain sheet, a table with whole
rows deleted, and a table whose own rows go (the cells beside it stay). Asked of every page, after each Undo, of the saved file and of that file opened again.
"""
import io
import json
import re
import sys
import threading
import time
import zipfile
from http.server import ThreadingHTTPServer
from pathlib import Path

import openpyxl
import undo_trial as U
from openpyxl.chart import BarChart, Reference
from openpyxl.worksheet.table import Table
from playwright.sync_api import sync_playwright

AREA = """()=>{const c=Asc.editor.getJsApi().GetActiveSheet().GetAllCharts()[0];c.Select(true);
for(const o of Asc.editor.asc_getGraphicObjectProps()||[]){const v=o.asc_getObjectValue&&o.asc_getObjectValue(),p=v&&v.asc_getChartProperties&&v.asc_getChartProperties();if(p)return String(p.getRange())}return 'no chart chosen'}"""
CELL = '(where)=>String(Asc.editor.getJsApi().GetActiveSheet().GetRange(where).GetValue())'


def area(first, last):
    return 'B%d:C%d' % (first, last)


def book(table):
    b = openpyxl.Workbook()
    s = b.active
    s.title = 'Sheet1'
    s.append(['No', 'Name', 'Sum'])
    for r in range(2, 31):
        s.append([r, 'n%d' % r, r * 10])
    if table:
        s.add_table(Table(displayName='Data', ref='A1:C30'))
    chart = BarChart()
    chart.add_data(Reference(s, min_col=3, min_row=10, max_row=20))
    chart.set_categories(Reference(s, min_col=2, min_row=10, max_row=20))
    chart.height, chart.width = 7, 12
    s.add_chart(chart, 'F2')
    out = io.BytesIO()
    b.save(out)
    U.FILE.update(data=out.getvalue(), version=U.FILE['version'] + 1, saved=None)


def plain(text):
    return text.replace('$', '').replace("'", '').replace('Sheet1!', '').lstrip('=')


def in_file(data):
    """The areas that the chart names in a workbook, and the numbers it keeps for drawing."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        text = z.read(next(n for n in z.namelist() if re.fullmatch(r'xl/charts/chart\d+\.xml', n))).decode()
    numbers = re.search(r'<(?:c:)?val>.*?</(?:c:)?val>', text, re.S)
    return [plain(f) for f in re.findall(r'<(?:c:)?f>(.*?)</(?:c:)?f>', text)], re.findall(r'<(?:c:)?v>(.*?)</(?:c:)?v>', numbers.group(0) if numbers else '')


def choose(p, where):
    p.p.keyboard.press('Escape')
    p.js('(where)=>{Asc.editor.asc_findCell(where)}', where)
    p.p.wait_for_timeout(400)


def seen(p):
    got = plain(p.js(AREA))
    p.p.wait_for_timeout(300)
    choose(p, 'A1')
    return got


def main():
    wrong, out = [], Path('out')
    out.mkdir(exist_ok=True)
    gone = [(7, 17, 'B7'), (7, 15, 'B7')]
    for title, table, steps, code, right in (
            ('a plain sheet, whole rows', False, ('3:5', '12:13'), U.delete('delrow'), gone), ('a table, whole rows', True, ('3:5', '12:13'), U.delete('delrow'), gone),
            # the menu's entry for a table; cells deleted in a part of a table are refused by the editor
            ('a table, its own rows', True, ('A3:C5', 'A12:C13'), "asc_deleteCellsInTable('Data',Asc.c_oAscDeleteOptions.DeleteRows)", gone), ('control: whole rows put in above', False, ('3:4',), U.insert('insrow'), [(12, 22, 'B12')])):
        for people in (1, 2):
            name, bad, both = '%s, %d in the file' % (title, people), [], []

            def ask(what, got, want):
                print('      %-5s %s: %s%s' % ('ok' if got == want else 'WRONG', what, json.dumps(got), '' if got == want else ', right is ' + json.dumps(want)), flush=True)
                if got != want:
                    bad.append(what)
            print('== ' + name, flush=True)
            book(table)
            try:
                both += [U.page(who) for who in 'AB'[:people]]
                last = both[-1]
                last.p.wait_for_timeout(3000)

                def do(n):
                    choose(last, steps[n])
                    last.js('()=>{Asc.editor.%s}' % code)
                    last.p.wait_for_timeout(4500)
                ask('before', [seen(p) for p in both], [area(10, 20)] * people)
                for n, (a, b, first) in enumerate(right):
                    do(n)
                    ask('the first record stands in %s after %s' % (first, steps[n]), [p.js(CELL, first) for p in both], ['n10'] * people)
                    ask('the chart after %s' % steps[n], [seen(p) for p in both], [area(a, b)] * people)
                last.p.screenshot(path=str(out / ('chart-%s.png' % re.sub(r'\W+', '-', name))))
                for a, b in [x[:2] for x in right[:-1]][::-1] + [(10, 20)]:
                    last.undo()
                    last.p.wait_for_timeout(4500)
                    ask('the chart, undone', [seen(p) for p in both], [area(a, b)] * people)
                ask('the first record, all undone', [p.js(CELL, 'B10') for p in both], ['n10'] * people)
                for n in range(len(steps)):
                    do(n)
                print('      page errors: %s' % [e for p in both for e in p.errors], flush=True)
                for p in both:
                    p.close()
                both = []
                for _ in range(90):
                    if U.FILE['saved']:
                        break
                    time.sleep(1)
                else:
                    raise RuntimeError('nothing was saved')
                a, b, _ = right[-1]
                (out / ('chart-%s.xlsx' % re.sub(r'\W+', '-', name))).write_bytes(U.FILE['saved'])
                names, numbers = in_file(U.FILE['saved'])
                ask('the saved file names', sorted(names), ['B%d:B%d' % (a, b), 'C%d:C%d' % (a, b)])
                still = [r for r in range(10, 21) if len(steps) == 1 or r not in (15, 16)]         # rows 12 and 13 were 15 and 16 at the start
                ask('the numbers it keeps', numbers, [str(r * 10) for r in still])
                U.FILE.update(data=U.FILE['saved'], version=U.FILE['version'] + 1, saved=None)
                both.append(U.page('A'))
                both[0].p.wait_for_timeout(4000)
                ask('opened again', seen(both[0]), area(a, b))
            except Exception as e:
                bad.append('the trial broke')
                print('      the trial broke: %s' % ('%s: %s' % (type(e).__name__, e))[:900], flush=True)
            finally:
                for p in both:
                    p.close()
            print('%-5s %s' % ('WRONG' if bad else 'ok', name), flush=True)
            if bad:
                wrong.append(name)
    print('RESULT rows ' + ('wrong: ' + '; '.join(wrong) if wrong else 'all right'), flush=True)
    return 1 if wrong else 0


if __name__ == '__main__':
    if sys.argv[1:] != ['rows']:
        sys.exit(__doc__)
    threading.Thread(target=ThreadingHTTPServer(('0.0.0.0', 9000), U.Host).serve_forever, daemon=True).start()
    U.browser = sync_playwright().start().chromium.launch()
    answer = main()
    U.browser.close()
    sys.exit(answer)
