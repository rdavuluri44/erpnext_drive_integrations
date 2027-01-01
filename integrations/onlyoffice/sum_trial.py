"""A formula with a table's name, when the last records above the total row go (P61). Made-up numbers, one and two people; called by array_trial.py on a run branch."""
import io
import time

import openpyxl
from openpyxl.worksheet.filters import FilterColumn, Filters
from openpyxl.worksheet.table import Table, TableStyleInfo

ENTIRE, OF_TABLE = 'Asc.editor.asc_deleteCells(Asc.c_oAscDeleteOptions.DeleteRows)', "Asc.editor.asc_deleteCellsInTable('Table1',Asc.c_oAscDeleteOptions.DeleteRows)"
# what is chosen, what is done, is the last record hidden by a filter; then the sum of the records that are left, and of those that show
STEPS = {
    'the last record, entire row': ('B8:C8', ENTIRE, False, 22, 22),
    'the last record, row of the table': ('B8:C8', OF_TABLE, False, 22, 22),
    'the last two records, entire row': ('B7:C8', ENTIRE, False, 15, 15),
    'the last record hidden, the one above it out': ('B7:C7', ENTIRE, True, 23, 15),
}
LOOK = ['E1', 'E2', 'F1', 'F2']
COUNT = len(STEPS) * (3 + 4)


def book(is_hidden):
    b = openpyxl.Workbook()
    s = b.active
    s.title = 'Sheet1'
    s['B3'], s['C3'] = 'Kind', 'Num'
    for r in range(4, 9):
        s['B%d' % r], s['C%d' % r] = 'z' if is_hidden and r == 8 else 'x', r
    s['B9'], s['C9'] = 'Total', '=SUBTOTAL(109,Table1[Num])'
    s['E1'], s['E2'], s['F1'], s['F2'] = '=SUM(Table1[Num])', '=SUM(Table1[[#All],[Num]])', '=Table1[[#Totals],[Num]]', '=ROWS(Table1[Num])'
    t = Table(displayName='Table1', ref='B3:C9', totalsRowCount=1, tableStyleInfo=TableStyleInfo(name='TableStyleLight9', showRowStripes=True))
    t._initialise_columns()
    t.tableColumns[0].name, t.tableColumns[1].name = 'Kind', 'Num'
    t.tableColumns[0].totalsRowLabel, t.tableColumns[1].totalsRowFunction = 'Total', 'sum'
    t.autoFilter.ref = 'B3:C8'
    if is_hidden:
        t.autoFilter.filterColumn.append(FilterColumn(colId=0, filters=Filters(filter=['x'])))
        s.row_dimensions[8].hidden = True
    s.add_table(t)
    out = io.BytesIO()
    b.save(out)
    return out.getvalue()


def run(U, ask, wrong, tried):
    def on_page(p):
        got = p.js('(all)=>{const s=Asc.editor.getJsApi().GetSheets()[0];return all.map(c=>String(s.GetRange(c).GetValue()??""))}', LOOK)
        return {'sums': dict(zip(LOOK, got))}

    def visit(title, people, chosen, does, is_hidden, kept, shown):
        rows = {'B8:C8': 4, 'B7:C8': 3, 'B7:C7': 4}[chosen]
        right = {'sums': dict(zip(LOOK, map(str, (kept, kept + shown, shown, rows))))}
        U.FILE.update(data=book(is_hidden), version=U.FILE['version'] + 1, saved=None)
        a, b = U.page('A'), None
        try:
            b = U.page('B') if people == 2 else None
            before = on_page(a)['sums']
            if before['E1'] != '30' or before['F2'] != '5':
                raise RuntimeError('the workbook did not open as it was made: %s' % before)
            a.go(chosen)
            a.js('()=>{%s}' % does)
            a.p.wait_for_timeout(2500)
            a.type('J3', 'word')
            a.p.wait_for_timeout(4000)
            for who, p in (('A', a), ('B', b)):
                if p:
                    ask('%s, page of %s' % (title, who), on_page(p), right)
        finally:
            b and b.close()
            a.close()
        for _ in range(90):
            if U.FILE['saved']:
                break
            time.sleep(1)
        if not U.FILE['saved']:
            raise RuntimeError('the trial broke: nothing was saved')
        s = openpyxl.load_workbook(io.BytesIO(U.FILE['saved']), data_only=True).active
        ask('%s, the file' % title, {'sums': {c: str(s[c].value) for c in LOOK}}, right)
        U.FILE.update(data=U.FILE['saved'], version=U.FILE['version'] + 1, saved=None)
        c = U.page('A')
        try:
            ask('%s, opened again' % title, on_page(c), right)
        finally:
            c.close()

    for people, said in ((1, 'one person'), (2, 'two people')):
        for step, what in STEPS.items():
            title = 'a sum over a table: %s, %s' % (step, said)
            tried.append(title)
            try:
                visit(title, people, *what)
            except Exception as e:
                print('WRONG %s, tried\n      the trial broke: %s' % (title, str(e)[:600]), flush=True)
                wrong.append('%s, tried' % title)
