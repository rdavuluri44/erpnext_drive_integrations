#!/usr/bin/env python3
"""The visible rows of a filtered list deleted in one step: what stands in the hidden rows stays, and all that stands below moves by the deleted rows only (P61, OFFICE-38).
One person, made-up numbers. What is right is counted here by the names of the rows.

    hidden_rows_trial.py hidden          in the editor, on GitHub only (`editor-source-trial.yml`)
    hidden_rows_trial.py files FOLDER    the workbook as it is before the step, to do the same in Excel, and what is right after it
"""
import io
import json
import pathlib
import re
import sys
import zipfile

import openpyxl
from openpyxl.chart import BarChart, Reference
from openpyxl.comments import Comment
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import PatternFill
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation

HIDDEN, CHOSEN = {4, 7, 10, 13}, range(3, 12)
GONE = [r for r in CHOSEN if r not in HIDDEN]


def book():
    b = openpyxl.Workbook()
    s = b.active
    s.title = 'Sheet1'
    s.append(['No', 'Name', 'Town', 'Pick'])
    for n in range(1, 13):
        s.append([n, 'name%d' % n, 'z' if n + 1 in HIDDEN else 'xy'[n % 2]])
        s.row_dimensions[n + 1].hidden = n + 1 in HIDDEN
    s.auto_filter.ref = 'A1:C13'
    s.auto_filter.add_filter_column(2, ['x', 'y'])
    s.add_data_validation(DataValidation(type='list', formula1='"x,y"', sqref='D2:D13'))
    for where in ('B4', 'B5', 'B7', 'B12', 'B16'):
        s[where].comment = Comment('note at ' + where, 'A')
    s.conditional_formatting.add('B2:B13', FormulaRule(formula=['TRUE'], fill=PatternFill(bgColor='99CCFF', fill_type='solid')))
    for where in ('A7', 'A17'):
        s[where].hyperlink = 'https://example.com/' + where
    s.merge_cells('F7:G7')
    s.merge_cells('F18:G19')
    s['E20'] = '=SUM(A2:A13)'
    s.print_area = 'A1:D18'
    b.defined_names['InHidden'] = DefinedName('InHidden', attr_text='Sheet1!$B$7')
    chart = BarChart()
    chart.add_data(Reference(s, min_col=1, min_row=1, max_row=13), titles_from_data=True)
    chart.height, chart.width = 3, 6
    s.add_chart(chart, 'I22')
    out = io.BytesIO()
    b.save(out)
    # a range that some may change on a protected sheet: openpyxl does not write it
    res = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(out.getvalue())) as old, zipfile.ZipFile(res, 'w', zipfile.ZIP_DEFLATED) as new:
        for name in old.namelist():
            data = old.read(name)
            if name == 'xl/worksheets/sheet1.xml':
                assert data.count(b'<autoFilter') == 1
                data = data.replace(b'<autoFilter', b'<protectedRanges><protectedRange sqref="A10 A21" name="Some"/></protectedRanges><autoFilter')
            new.writestr(name, data)
    return res.getvalue()


def cells(refs):
    return sorted((c.row, c.column_letter) for ref in str(refs).split() for row in openpyxl.Workbook().active[ref + (':' + ref if ':' not in ref else '')] for c in row)


def in_file(data):
    """Everything that belongs to a cell, by its row."""
    b = openpyxl.load_workbook(io.BytesIO(data))
    s, xml = b.worksheets[0], zipfile.ZipFile(io.BytesIO(data)).read('xl/worksheets/sheet1.xml').decode()
    lists = [x for v in s.data_validations.dataValidation for x in cells(v.sqref)]
    rules = [x for where in s.conditional_formatting for x in cells(where.sqref)]
    # the editor writes both in the newer form, which openpyxl does not read
    for kind, found in ((lists, 'x14:dataValidation'), (rules, 'x14:conditionalFormatting')):
        for where in re.findall(r'<%s .*?<xm:sqref>(.*?)</xm:sqref>' % found, xml, re.S):
            kind += cells(where)
    return {
        'numbers': [(r, s.cell(r, 1).value) for r in range(2, 14) if isinstance(s.cell(r, 1).value, (int, float))],
        'hidden rows': [r for r in range(1, 40) if s.row_dimensions[r].hidden],
        'drop-down lists': sorted(lists),
        'notes': sorted((c.row, c.column_letter, c.comment.text.strip().split('\n')[-1].strip()) for row in s.iter_rows() for c in row if c.comment),
        'coloured rule': sorted(rules),
        'links': sorted((c.row, c.column_letter, (c.hyperlink.target or '').rstrip('/')) for row in s.iter_rows() for c in row if c.hyperlink),
        'merged cells': sorted(str(x) for x in s.merged_cells.ranges),
        'protected ranges': sorted(x for found in re.findall(r'<protectedRange [^>]*sqref="([^"]*)"', xml) for x in cells(found)),
        'print area': str(s.print_area).replace('$', '').split('!')[-1],
        'a name': b.defined_names['InHidden'].attr_text.replace("'", '') if 'InHidden' in b.defined_names else None,
        'a sum': [c.coordinate + ' ' + str(c.value) for row in s.iter_rows() for c in row if str(c.value).startswith('=SUM')],
        'a chart starts in row': [x.anchor._from.row + 1 for x in s._charts],
    }


def after(was):
    """The same after the step: a row that is taken out is gone, the others go up by the ones taken out above them."""
    def to(row):
        return None if row in GONE else row - sum(1 for x in GONE if x < row)

    def span(ref):
        ends = [re.fullmatch(r'\$?([A-Z]+)\$?(\d+)', x) for x in ref.split(':')]
        first, last = int(ends[0][2]), int(ends[-1][2])
        left = [to(r) for r in range(first, last + 1) if to(r)]
        return ':'.join(m[1] + str(r) for m, r in zip(ends, (left[0], left[-1])))
    res = {k: sorted((to(x[0]), *x[1:]) for x in was[k] if to(x[0])) for k in ('numbers', 'drop-down lists', 'notes', 'coloured rule', 'links', 'protected ranges')}
    res['hidden rows'] = [to(r) for r in was['hidden rows']]
    res['merged cells'] = sorted(span(x) for x in was['merged cells'])
    res['print area'] = span(was['print area'])
    res['a name'] = 'Sheet1!$B$%d' % to(7)
    res['a sum'] = ['E%d =SUM(%s)' % (to(20), span('A2:A13'))]
    res['a chart starts in row'] = [to(r) for r in was['a chart starts in row']]
    return res


def page():
    import threading
    import time
    from http.server import ThreadingHTTPServer

    import undo_trial as U
    from filter_trial import refused_by_excel
    from playwright.sync_api import sync_playwright
    threading.Thread(target=ThreadingHTTPServer(('0.0.0.0', 9000), U.Host).serve_forever, daemon=True).start()
    U.browser = sync_playwright().start().chromium.launch()
    folder, was, wrong = pathlib.Path('out'), in_file(book()), []
    folder.mkdir(exist_ok=True)
    if was['hidden rows'] != sorted(HIDDEN):
        raise SystemExit('the workbook has no hidden rows as it should: %s' % was['hidden rows'])
    for kind, right in (('before', was), ('deleted', after(was)), ('deleted and taken back', was), ('deleted, taken back and done again', after(was))):
        U.FILE.update(data=book(), version=U.FILE['version'] + 1, saved=None)
        a, name = U.Person('A'), 'hidden-rows-' + kind.replace(',', '').replace(' ', '-')
        if kind != 'before':
            a.call('%d:%d' % (CHOSEN[0], CHOSEN[-1]), U.delete('delrow'))
            a.p.wait_for_timeout(4000)
        if 'taken back' in kind:
            a.undo()
            a.p.wait_for_timeout(4000)
        if 'again' in kind:
            a.js('()=>{Asc.editor.asc_Redo()}')
            a.p.wait_for_timeout(4000)
        if right is was:
            a.go('H1')                                    # without a change nothing would be saved
            a.type('H1', 'word')
            a.p.wait_for_timeout(2000)
        a.p.screenshot(path=str(folder / (name + '.png')))
        errors = a.errors
        a.close()
        for _ in range(90):
            if U.FILE['saved']:
                break
            time.sleep(1)
        if not U.FILE['saved']:
            print('WRONG %s: nothing was saved; page errors %s' % (kind, errors), flush=True)
            wrong.append(kind)
            continue
        (folder / (name + '.xlsx')).write_bytes(U.FILE['saved'])
        got = in_file(U.FILE['saved'])
        refused = refused_by_excel(U.FILE['saved'])
        if refused:
            print('WRONG %s: Excel would refuse the file: %s' % (kind, refused), flush=True)
            wrong.append(kind + ': the file')
        for what in right:
            ok = got[what] == right[what]
            count = ' (%d in the file)' % len(got[what]) if isinstance(got[what], list) else ''
            print('%s %s: %s%s%s' % ('ok   ' if ok else 'WRONG', kind, what, count, '' if ok else '\n      is    %s\n      right %s' % (got[what], right[what])), flush=True)
            if not ok:
                wrong.append('%s: %s' % (kind, what))
        if errors:
            print('WRONG %s: page errors %s' % (kind, errors), flush=True)
            wrong.append(kind + ': page errors')
    U.browser.close()
    print('RESULT hidden ' + ('wrong: ' + '; '.join(wrong) if wrong else 'all right'), flush=True)
    return 1 if wrong else 0


if __name__ == '__main__':
    if sys.argv[1] == 'files':
        pathlib.Path(sys.argv[2], 'hidden-rows.xlsx').write_bytes(book())
        print('Choose rows %d to %d, delete rows. Then:' % (CHOSEN[0], CHOSEN[-1]))
        print(json.dumps(after(in_file(book())), indent=1, default=str))
    elif sys.argv[1] == 'hidden':
        sys.exit(page())
    else:
        sys.exit(__doc__)
