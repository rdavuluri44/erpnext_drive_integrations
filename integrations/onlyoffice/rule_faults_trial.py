#!/usr/bin/env python3
"""Two faults of the untouched editor with coloured rules, one person, made-up numbers (P61). It tells, and judges nothing; pictures and files are kept in `out`.

    rule_faults_trial.py page            both in the editor, on GitHub only (`editor-source-trial.yml`)
    rule_faults_trial.py files FOLDER    the two workbooks as they are before the step, to do the same in Excel
"""
import io
import pathlib
import re
import sys
import zipfile

import openpyxl
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import PatternFill

CASES = {'rows-deleted': ('L10:L15 L18:L19', '18:19', 'Delete rows 18 and 19. The rule should be left on L10:L15 only; L18 and L19 should have no colour.'),
         'cell-deleted': ('C2:C9', 'C5', 'Delete cell C5, shift cells left. Column B should have no colour.')}


def book(kind):
    b = openpyxl.Workbook()
    for r in range(1, 31):
        b.active.append([r * 100 + c for c in range(1, 15)])
    b.active.conditional_formatting.add(CASES[kind][0], CellIsRule(operator='greaterThan', formula=['0'], fill=PatternFill(bgColor='99CCFF', fill_type='solid')))
    out = io.BytesIO()
    b.save(out)
    return out.getvalue()


def in_file(data):
    xml = zipfile.ZipFile(io.BytesIO(data)).read('xl/worksheets/sheet1.xml').decode()
    return re.findall(r'<conditionalFormatting[^>]*sqref="([^"]*)"|<xm:sqref>(.*?)</xm:sqref>', xml)


def page():
    import threading
    import time
    from http.server import ThreadingHTTPServer

    import undo_trial as U
    from playwright.sync_api import sync_playwright
    threading.Thread(target=ThreadingHTTPServer(('0.0.0.0', 9000), U.Host).serve_forever, daemon=True).start()
    U.browser = sync_playwright().start().chromium.launch()
    where = "()=>(Asc.editor.asc_getCF(Asc.c_oAscSelectionForCFType.worksheet,0)[0]||[]).map(r=>String(r.asc_getLocation()[1]))"
    pathlib.Path('out').mkdir(exist_ok=True)
    for kind, (_, place, right) in CASES.items():
        U.FILE.update(data=book(kind), version=U.FILE['version'] + 1, saved=None)
        a = U.Person('A')
        look = lambda when: (a.go('A1'), a.p.wait_for_timeout(1500), a.p.screenshot(path='out/%s-%s.png' % (kind, when)), a.js(where))[-1]
        before = look('before')
        a.call(place, U.delete('delrow' if ':' in place else 'left'))
        a.p.wait_for_timeout(4000)
        after = look('after')
        a.close()
        for _ in range(90):
            if U.FILE['saved']:
                break
            time.sleep(1)
        saved = U.FILE['saved']
        if saved:
            pathlib.Path('out', kind + '-saved.xlsx').write_bytes(saved)
        print('%s: %s\n      the rule stands on %s, after the step on %s, in the saved file %s; page errors %s' % (
            kind, right, before, after, in_file(saved) if saved else 'nothing was saved', a.errors), flush=True)
    U.browser.close()


if __name__ == '__main__':
    if sys.argv[1] == 'files':
        for kind in CASES:
            pathlib.Path(sys.argv[2], kind + '.xlsx').write_bytes(book(kind))
            print(kind, in_file(book(kind)), CASES[kind][2])
    else:
        page()
