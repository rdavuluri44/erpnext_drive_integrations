#!/usr/bin/env python3
"""Tables in the real editor we pin, with made-up workbooks (P61): the heading row a file spells out (register OFFICE-20) and a table renamed
while sheet views filter it (OFFICE-21). GitHub runs it with filter_trial.py (`.github/workflows/editor-source-trial.yml`); nothing of ours is reached.

    table_trial.py heading | rename               the editor with every correction
    table_trial.py heading-fault | rename-fault   the same with these two taken out again: the faults must show, and only where expected
    table_trial.py uncorrect <sdk-all.js>         inside the container, before the start: takes OFFICE-20 and OFFICE-21 out
"""
import io
import json
import re
import sys
import zipfile
from pathlib import Path

import filter_trial as t

HEAD = ['No', 'Code', 'Kind', 'Amount', 'Twice', 'Note']
KINDS = ['khaki', 'blue', 'khan', 'green']
LAST = 29                                                    # the table is A2:F29: 27 records
RECORDS = [[str(i), 'c%02d' % (i * 11 % 27 + 10), KINDS[i % 4], str((i * 7 % 27 + 1) * 10), str((i * 7 % 27 + 1) * 20), 'n%d' % i] for i in range(1, 28)]


def workbook(count='1', total=False, table=True, rows=None):
    """`count`: what the file says about the heading row: '1' as openpyxl writes it, '' left out as Excel does, '0' none, '2' two of them."""
    import openpyxl
    from openpyxl.worksheet.table import Table, TableStyleInfo
    b = openpyxl.Workbook()
    b.active.title = 'Main'
    s = b.create_sheet('Sheet1')
    lines = rows or ([] if count == '0' else [HEAD]) + RECORDS
    for r, line in enumerate(lines, 2):
        for c, value in enumerate(line, 1):
            s.cell(r, c, f'=D{r}*2' if c == 5 and value.isdigit() else int(value) if value.isdigit() else value)
    end = 1 + len(lines)
    if table:
        made = Table(displayName='Data', ref='A2:F%d' % (end + total))
        made.tableStyleInfo = TableStyleInfo(name='TableStyleMedium2', showRowStripes=True)
        made._initialise_columns()
        for column, name in zip(made.tableColumns, HEAD):
            column.name = name
        if count == '0':
            made.headerRowCount, made.autoFilter = 0, None
        else:
            made.autoFilter.ref = 'A2:F%d' % end
        if total:
            made.totalsRowCount = 1
            made.tableColumns[0].totalsRowLabel, made.tableColumns[3].totalsRowFunction = 'Total', 'sum'
            s.cell(end + 1, 1, 'Total')
            s.cell(end + 1, 4, '=SUBTOTAL(109,Data[Amount])')
        s.add_table(made)
    b.active = 1
    raw, out = io.BytesIO(), io.BytesIO()
    b.save(raw)
    old = zipfile.ZipFile(raw)
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as new:
        for name in old.namelist():
            data = old.read(name)
            if name.startswith('xl/tables/') and count in ('', '2'):
                assert data.count(b' headerRowCount="1"') == 1
                data = data.replace(b' headerRowCount="1"', b' headerRowCount="2"' if count else b'')
            new.writestr(name, data)
    return out.getvalue()


def grid(v, last=LAST + 1):
    return v.js('(n)=>Asc.editor.getJsApi().GetActiveSheet().GetRange("A2:F"+n).GetValue().map(r=>r.map(x=>x===null||x===undefined?"":String(x)))', last)


def in_file(v):
    """The rows in the saved file, and what it says about the table's heading row."""
    import openpyxl
    data = t.FILES[v.ident]
    s = openpyxl.load_workbook(io.BytesIO(data), data_only=True)['Sheet1']
    text = ''.join(z.read(n).decode() for z in [zipfile.ZipFile(io.BytesIO(data))] for n in z.namelist() if n.startswith('xl/tables/'))
    said = re.search(r'headerRowCount="(\d+)"', text)
    return [['' if x is None else str(x) for x in row] for row in s.iter_rows(2, LAST + 1, 1, 6, values_only=True)], said and said.group(1), re.findall(r'<(?:\w+:)?tableColumn [^>]*?name="([^"]*)"', text)


def verdict(rows, column=None, down=False, head=True, total=False):
    """'right', or what is wrong: the headings on top, every record there once and in order, nothing else."""
    rows = [r for r in rows if any(r)]
    if head and (not rows or rows[0] != HEAD):
        return f'headings are not on top: {rows[:1]}; {sum(r == HEAD for r in rows)} rows hold them'
    rows = rows[1:] if head else rows
    if total:
        last = rows.pop()
        if last[0] != 'Total':
            return f'the total row is not last: {last}'
    if sorted(rows) != sorted(RECORDS):
        return f'{len([r for r in RECORDS if r not in rows])} records lost, {[r for r in rows if r not in RECORDS][:2]} too many'
    keys = [int(r[column]) if r[column].isdigit() else r[column] for r in rows] if column is not None else []
    return 'right' if keys == sorted(keys, reverse=down) else f'not in order: {keys[:6]}'


def answer(v):
    """Our page asks before the first sort; the second button sorts."""
    v.rest(1)
    if v.js("()=>{const q=document.getElementById('cloud-sort-question');if(q)q.querySelectorAll('button')[1].click();return !!q}"):
        v.rest(1)
    v.rest(5)


def by_button(v, cell, down=False):
    v.open_filter(cell)
    v.frame.locator('.filter-dlg.autofilter li a').filter(has_text=re.compile('^Sort highest' if down else '^Sort lowest', re.I)).first.click()
    answer(v)


def by_ribbon(v, cell, down=False):
    v.go(cell)
    v.frame.locator('a[data-tab="data"]').first.click()
    v.rest(1)
    v.frame.locator('.toolbar__icon.btn-sort-%s:visible' % ('up' if down else 'down')).first.click()
    answer(v)


def said(*people):
    return {k: x for k, x in (('windows', ''.join(v.window() for v in people)), ('errors', [e[0] for v in people for e in v.errors[:2]])) if x}


def close(v, seen, *last, **how):
    """Close, look into the file, open it again: the same rows."""
    v.write('H5', 'before')
    v.saved()
    rows, count, columns = in_file(v)
    seen['file'], seen['file says'], seen['columns in the file'] = verdict(rows, *last, **how), count, columns
    again = t.Visit(t.BROWSER, None, v.ident)
    seen['opened again'] = verdict(grid(again), *last, **how)
    seen.update({'again: ' + k: x for k, x in said(again).items()})
    return again


def sorting(way, columns, total=False):
    def steps(v, seen):
        for column in columns:
            for down in (False, True):
                way(v, 'ABCDEF'[column] + ('2' if way is by_button else '9'), down)
                seen[f'{HEAD[column]}, {"down" if down else "up"}'] = verdict(grid(v), column, down, total=total)
        close(v, seen, columns[-1], True, total=total).page.close()
    return steps


def filtered(v, seen):
    v.filter(cell='C2', word='kh')
    seen['rows shown'] = t.rows(v)
    by_button(v, 'D2')
    seen['sorted while filtered'] = [r[2][:2] for r in grid(v) if r != HEAD and any(r)].count('kh')
    v.js('()=>{Asc.editor.asc_clearFilter()}', wait=5)
    seen['every row again'] = verdict(grid(v))
    close(v, seen).page.close()


def taken_back(v, seen):
    by_button(v, 'B2')
    seen['up'] = verdict(grid(v), 1)
    v.js('()=>{Asc.editor.asc_Undo()}', wait=4)
    seen['undo'] = [verdict(grid(v)), grid(v)[1:4] == RECORDS[:3]]
    v.js('()=>{Asc.editor.asc_Redo()}', wait=4)
    seen['redo'] = verdict(grid(v), 1)
    close(v, seen, 1).page.close()


def together(v, seen):
    b = t.Visit(t.BROWSER, None, v.ident, who='Second')
    by_button(v, 'B2')
    b.rest(5)
    seen['up, both'] = [verdict(grid(x), 1) for x in (v, b)]
    by_ribbon(b, 'D9', True)
    v.rest(5)
    seen['the other, down, both'] = [verdict(grid(x), 3, True) for x in (v, b)]
    b.write('H6', 'after')
    seen.update(said(b))
    b.page.close()
    close(v, seen, 3, True).page.close()


TICK = '()=>{const f=Asc.editor.asc_getCellInfo().asc_getFormatTableInfo();return f&&f.asc_getFirstRow()}'


def switched(v, seen):
    """The ribbon's "Header row", off and on."""
    v.go('B9')
    seen['ticked'] = v.js(TICK)
    for on in (False, True):
        v.js('(on)=>{Asc.editor.asc_changeFormatTableInfo("Data",Asc.c_oAscChangeTableStyleInfo.rowHeader,on)}', on, wait=5)
        v.go('B9')
        seen['on' if on else 'off'] = [v.js(TICK), verdict([r for r in grid(v, LAST + 3) if any(r)], head=on)]
    close(v, seen).page.close()


def pasted(v, seen):
    """The table copied beside itself: the copy comes through the same reader. The original is sorted afterwards."""
    v.go('A2:F%d' % (LAST))
    v.js('()=>{Asc.editor.asc_enableKeyEvents(true)}')
    v.page.keyboard.press('Control+C')
    v.rest(3)
    v.go('N2')
    v.js('()=>{Asc.editor.asc_enableKeyEvents(true)}')
    v.page.keyboard.press('Control+V')
    v.rest(6)
    v.go('P9')
    seen['the copy: table, ticked'] = [v.js('()=>{const f=Asc.editor.asc_getCellInfo().asc_getFormatTableInfo();return f&&f.asc_getTableName()!=="Data"}'), v.js(TICK)]
    by_ribbon(v, 'O9')
    rows = v.js('()=>Asc.editor.getJsApi().GetActiveSheet().GetRange("N2:S%d").GetValue().map(r=>r.map(x=>String(x??"")))' % (LAST + 1))
    seen['the copy, up'] = verdict(rows, 1)


BOTH = {
    'sorted by the heading\'s button': sorting(by_button, (1, 2)),
    'sorted by the ribbon': sorting(by_ribbon, (1, 3)),
    'filtered, sorted, the filter cleared': filtered,
    'sorted, undo, redo': taken_back,
    'two people sort': together,
    '"Header row" off and on': switched,
    'the table copied beside itself': pasted,
}


def heading(name, total=False):
    """The same steps in a file that spells the heading row out and in one that leaves it out: both must come out right, and alike."""
    steps = sorting(by_button, (3, 1), total=True) if total else BOTH[name]

    def run(browser, picture):
        t.BROWSER, seen = browser, {}
        for count in ('', '1'):
            v = t.Visit(browser, workbook(count, total=total))
            one = seen['spelled out' if count else 'left out'] = {}
            try:
                steps(v, one)
            except Exception as error:
                one['broke'] = str(error).split('\n')[0][:200]
            if not v.page.is_closed():
                one.update(said(v))
                v.picture(picture + (count and '-spelled'))
                v.page.close()
        return seen
    return run


def whole(seen):
    text = json.dumps(seen)
    return not re.search(r'headings are not|lost|not in order|not last|"broke"|"windows"|"errors"|again: ', text)


GOOD = lambda s: whole(s['left out']) and s['left out'] == s['spelled out'] and s['spelled out'].get('file says') is None
SHOWS = lambda s: whole(s['left out']) and s['left out'] != s['spelled out']


def no_heading(browser, name):
    """A table without a heading row: its first record is a record."""
    t.BROWSER, seen = browser, {}
    v = t.Visit(browser, workbook('0'))
    by_ribbon(v, 'B9')
    seen['up'] = verdict(grid(v), 1, head=False)
    by_ribbon(v, 'D9', True)
    seen['down'] = verdict(grid(v), 3, True, head=False)
    v.go('B9')
    seen['ticked'] = v.js(TICK)
    seen.update(said(v))
    close(v, seen, 3, True, head=False).page.close()
    return seen


def made_here(browser, name):
    """The editor makes the table, or saves one a program made; then it is sorted."""
    t.BROWSER, seen = browser, {}
    v = t.Visit(browser, workbook(table=False))
    v.go('A2:F%d' % LAST)
    v.js('()=>{const e=Asc.editor;e.asc_addAutoFilter("TableStyleMedium2",e.asc_getAddFormatTableOptions("A2:F%d"))}' % LAST, wait=4)
    again = close(v, seen)
    by_button(again, 'B2')
    seen['made by the editor, up'] = verdict(grid(again), 1)
    again.write('H6', 'after')
    again.saved()
    seen['its file'] = [verdict(in_file(again)[0], 1), in_file(again)[1]]
    v = t.Visit(browser, workbook('1'))
    v = close(v, seen)                                       # a program's file, saved by the editor once
    by_button(v, 'B2')
    seen['a program\'s, saved here first, up'] = verdict(grid(v), 1)
    seen.update(said(v, again) if not again.page.is_closed() else said(v))
    v.page.close()
    return seen


def two_rows(browser, name):
    """A file that says 2: the editor knows one heading row at most. Told, not judged beyond that row."""
    t.BROWSER, seen = browser, {}
    v = t.Visit(browser, workbook('2'))
    v.go('B9')
    seen['ticked'] = v.js(TICK)
    by_ribbon(v, 'B9')
    seen['up'] = verdict(grid(v), 1)
    seen.update(said(v))
    close(v, seen, 1).page.close()
    return seen


def damaged(times):
    """A file the fault has been at: the headings stand in row 12 too, or only there, before it was opened again. Nothing more is lost, nothing is made up."""
    def run(browser, name):
        t.BROWSER = browser
        rows = [HEAD if times == 2 else RECORDS[0]] + RECORDS[1:10] + [HEAD] + RECORDS[10:]
        v = t.Visit(browser, workbook('1', rows=rows))
        seen = {'opened as it was': grid(v)[:len(rows)] == rows, 'first row': grid(v)[0]}
        v.write('H5', 'before')
        v.saved()
        seen['the file as it was'], seen['first row in the file'] = in_file(v)[0][:len(rows)] == rows, in_file(v)[0][0]
        again = t.Visit(browser, None, v.ident)
        seen['opened again as it was'], seen['first row, opened again'] = grid(again)[:len(rows)] == rows, grid(again)[0]
        seen.update(said(again))
        again.page.close()
        return seen
    return run


STAYS = lambda s: s['opened as it was'] and s['the file as it was'] and s['opened again as it was'] and 'errors' not in s and 'windows' not in s
RIGHT = lambda s: whole(s)


# ---- a table renamed (OFFICE-21) ------------------------------------------------------------------------------------------------

# What the views of the sheet hold. The names inside the editor change with every build, so they are found by what they are: a view has one list (its
# filters), a filter has one list (its columns) and, beside its own number in braces, one text: the table's name.
INSIDE = """const list=o=>Object.keys(o).find(k=>Array.isArray(o[k])),table=f=>Object.keys(f).find(k=>typeof f[k]==='string'&&f[k][0]!=='{');"""
STATE = "()=>{" + INSIDE + """const e=Asc.editor,t=e.asc_getDefinedNames(Asc.c_oAscGetDefinedNamesList.All).filter(n=>n.asc_getType()===Asc.c_oAscDefNameType.table);
  return {tables:t.map(n=>n.asc_getName()).sort(),views:Object.fromEntries(e.asc_getNamedSheetViews().map(v=>[v.asc_getName(),v[list(v)].map(f=>f[table(f)]+': '+f[list(f)].length)]))}}"""
WINDOW = """()=>{const d=document.querySelector('.filter-dlg.autofilter');if(!d)return 'no window';
  const words=[...document.querySelectorAll('#id-dlg-filter-values .item')].map(e=>e.innerText.trim().split('\\n')[0]).filter(Boolean).slice(1);
  const clear=[...d.querySelectorAll('li a')].filter(e=>/^clear/i.test(e.textContent.trim())).map(e=>e.className+' '+e.parentElement.className);
  return [words.length,clear.length?!clear.some(c=>/disabled/.test(c)):'no Clear']}"""
ME, YOU = t.OWN, 'Private - Second'
RE = [1, 2, 7, 8]                                            # the first rows with "re"


def look(v, cell='D2'):
    """[the first rows shown, [how many words the filter window offers, whether "Clear" can be clicked]]; all six words are offered in a whole window."""
    shown = t.rows(v)
    try:
        v.open_filter(cell)
        window = v.js(WINDOW)
    except Exception as error:
        window = 'did not open: ' + str(error).split('\n')[0][:90]
    for _ in (1, 2):
        v.page.keyboard.press('Escape')
        v.rest(1)
    return [shown, window]


FULL = [6, True]


def rename(v, new='Data2', old='Data', wait=6):
    v.go('D5')
    v.js('([a,b])=>{Asc.editor.asc_changeDisplayNameTable(a,b)}', [old, new], wait=wait)


def pair(browser, **how):
    a = t.Visit(browser, t.book(**how))
    b = t.Visit(browser, None, a.ident, who='Second')
    a.filter()
    b.filter(word='re')
    return a, b


def leave(seen, *people):
    seen.update(said(*people))
    for v in people:
        v.page.close()


def two_people(first, only_look=False):
    def run(browser, name):
        a, b = pair(browser)
        one, seen = (a, b)[first], {}
        rename(one)
        seen['renamed'], seen['state'] = [look(a), look(b)], [a.js(STATE), b.js(STATE)]
        if only_look:                                        # with the fault the window has no other word to choose
            leave(seen, b, a)
            return seen
        a.filter(word='blue')
        b.rest(3)
        seen['a filters again'] = [look(a), look(b)]
        b.js('()=>{Asc.editor.asc_clearFilter()}', wait=5)
        seen['b clears'] = [look(a)[0], look(b)[0]]
        c = t.Visit(browser, None, a.ident, who='Third')
        seen['a third person'], seen['their views'] = look(c), c.js(STATE)
        c.filter(cell='F2', word='n0')
        seen['the third filters'] = [t.rows(x) for x in (a, b, c)]
        rename(one, 'Data', 'Data2')
        seen['back to the old name'], seen['state, old name'] = [look(a), t.rows(b), t.rows(c)], a.js(STATE)
        a.write('H5', 'before')
        a.picture(name)
        leave(seen, c, b)
        seen['file'] = a.saved()
        return seen
    return run


def right_two(s):
    entries = {ME: ['Data2: 1'], YOU: ['Data2: 1']}
    return (s['renamed'] == [[t.KH, FULL], [RE, FULL]] and all(x == {'tables': ['Data2'], 'views': entries} for x in s['state'])
            and s['a filters again'] == [[[5, 11, 17, 23], FULL], [RE, FULL]] and s['b clears'] == [[5, 11, 17, 23], t.ALL]
            and s['a third person'] == [t.ALL, [6, False]] and s['the third filters'] == [[5, 11, 17, 23], t.ALL, [2, 6, 10, 14]]
            and s['back to the old name'] == [[[5, 11, 17, 23], FULL], t.ALL, [2, 6, 10, 14]] and s['state, old name']['tables'] == ['Data']
            and all(e[0].startswith('Data: ') and len(e) == 1 for e in s['state, old name']['views'].values())
            and s['file']['saved'] and s['file']['H5'] == 'before' and s['file']['default filter'] == [] and 'errors' not in s and 'windows' not in s)


def one_person(browser, name):
    v, seen = t.Visit(browser, t.book()), {}
    v.filter()
    rename(v)
    seen['renamed'] = look(v)
    v.js('()=>{Asc.editor.asc_Undo()}', wait=5)
    seen['undo'], seen['state, undo'] = look(v), v.js(STATE)
    v.js('()=>{Asc.editor.asc_Redo()}', wait=5)
    seen['redo'], seen['state, redo'] = look(v), v.js(STATE)
    v.filter(cell='F2', word='n0')
    seen['a second column'] = t.rows(v)
    for _ in (1, 2):
        v.js('()=>{Asc.editor.asc_Undo()}', wait=5)
    seen['filter and rename undone'] = look(v)
    v.picture(name)
    leave(seen, v)
    return seen


def right_one(s):
    state = lambda table: {'tables': [table], 'views': {ME: [table + ': 1']}}
    return (all(s[k] == [t.KH, FULL] for k in ('renamed', 'undo', 'redo', 'filter and rename undone')) and s['state, undo'] == state('Data') and s['state, redo'] == state('Data2')
            and s['a second column'] == [6, 10, 18, 22] and 'errors' not in s and 'windows' not in s)


def kept(browser, name):
    """A view with a name of its own stays in the file: its filter goes along, and a third person finds it there too."""
    v, seen = t.Visit(browser, t.book(views=t.view_xml(t.entry(1), 'Team 1'))), {}
    t.pick('Team 1')(v)
    v.filter()
    rename(v)
    v.write('H5', 'before')
    leave_it = said(v)
    seen['file'] = v.saved()
    for who in ('Tester', 'Third'):
        again = t.Visit(browser, None, v.ident, who=who)
        t.pick('Team 1')(again)
        seen[who], seen[who + ', state'] = look(again), again.js(STATE)
        leave(seen, again)
    return {**seen, **leave_it}


def right_kept(s):
    return (all(s[w] == [t.KH, FULL] and s[w + ', state'] == {'tables': ['Data2'], 'views': {'Team 1': ['Data2: 1']}} for w in ('Tester', 'Third'))
            and s['file']['views'] == {'Team 1': ['khaki', 'khan']} and 'errors' not in s and 'windows' not in s)


def then_column(browser, name):
    """Renamed, then a column put in inside the table: the filter moves with its column for both."""
    a, b = pair(browser)
    seen = {}
    rename(a)
    a.go('C5')
    a.js('()=>{Asc.editor.asc_insertCells(Asc.c_oAscInsertOptions.InsertColumns)}', wait=6)
    seen['after'] = [look(a, 'E2'), look(b, 'E2')]
    a.filter(cell='E2', word='blue')
    seen['a filters again'] = [t.rows(a), t.rows(b)]
    leave(seen, b, a)
    return seen


def leftover(browser, name):
    """An entry left behind under a name (a table gone, "Old") must not come back to life when another table gets that name; a second table in the sheet keeps its filter."""
    v, seen = t.Visit(browser, t.book('notes below')), {}
    v.go('J102:K110')
    v.js('()=>{const e=Asc.editor;e.asc_addAutoFilter("TableStyleMedium2",e.asc_getAddFormatTableOptions("J102:K110"))}', wait=4)
    v.go('J104')
    v.js('()=>{Asc.editor.asc_changeDisplayNameTable(Asc.editor.asc_getCellInfo().asc_getFormatTableInfo().asc_getTableName(),"Other")}', wait=4)
    v.filter()
    v.js("()=>{" + INSIDE + """for(const w of Asc.editor.asc_getNamedSheetViews()){const all=w[list(w)],f=all.find(f=>f[table(f)]==='Data').clone();f[table(f)]='Old';all.unshift(f)}}""")
    v.js('(n)=>{Asc.editor.asc_changeDisplayNameTable("Data",n)}', 'Other', wait=4)      # a live table's name: ONLYOFFICE refuses
    seen['a name in use'] = [v.js(STATE), v.window()]
    v.js('()=>{Asc.editor.asc_changeDisplayNameTable("Other","Old")}', wait=4)
    seen['the second gets the name'], seen['the first'] = v.js(STATE), look(v)
    leave(seen, v)
    return seen


def right_leftover(s):
    first, second = s['a name in use'][0], s['the second gets the name']
    return (first['tables'] == ['Data', 'Other'] and sorted(first['views'][ME]) == ['Data: 1', 'Old: 1', 'Other: 0'] and second['tables'] == ['Data', 'Old']
            and sorted(second['views'][ME]) == ['Data: 1', 'Old: 0'] and s['the first'] == [t.KH, FULL] and 'errors' not in s)


def same_moment(browser, name):
    """One renames while the other presses OK in the filter window, five times, a little earlier or later each time. What each sees is told; nothing may stop, and
    the filter window must be whole for both afterwards."""
    seen = {}
    for number, wait in enumerate((0, 40, 150, 400, 900)):
        a = t.Visit(browser, t.book())
        b = t.Visit(browser, None, a.ident, who='Second')
        a.go('D5')
        b.filter(word='re')
        b.open_filter()
        b.frame.click('#id-sd-cell-search input')
        b.page.keyboard.type('kh', delay=80)
        b.rest(2)
        ok = b.frame.locator('.filter-dlg.autofilter .btn.primary, .filter-dlg.autofilter button.primary').first.element_handle()
        if number % 2:
            ok.click()
            a.page.wait_for_timeout(wait)
            rename(a, wait=0)
        else:
            a.js('([w])=>{setTimeout(()=>Asc.editor.asc_changeDisplayNameTable("Data","Data2"),w)}', [wait])
            ok.click()
        a.rest(6)
        b.rest(6)
        one = seen[f'{wait} ms, {"filter" if number % 2 else "rename"} first'] = {'b': look(b), 'state at a': a.js(STATE), 'state at b': b.js(STATE)}
        b.filter(word='blue')
        one['b filters again'] = look(b)
        a.filter()
        one['a filters'] = [look(a), t.rows(b)]
        b.write('H6', 'after')
        a.write('H5', 'before')
        one.update(said(a, b))
        b.page.close()
        file = a.saved()
        one['file'] = [file.get('H5'), file.get('H6'), file.get('default filter')]
    return seen


def right_same_moment(s):
    return all('errors' not in x and 'windows' not in x and x['b'][1] == FULL and x['b'][0] in (t.KH, RE) and x['b filters again'] == [[5, 11, 17, 23], FULL]
               and x['a filters'] == [[t.KH, FULL], [5, 11, 17, 23]] and x['file'] == ['before', 'after', []] and x['state at a']['tables'] == ['Data2'] == x['state at b']['tables']
               for x in s.values())


def others(browser, name):
    """What never was a fault stays right: the sheet renamed or copied, rows put in, a column before the table."""
    seen = {}
    for what, code in {'sheet renamed': 'e.asc_renameWorksheet("Other")', 'a row put in': 'e.asc_insertCells(Asc.c_oAscInsertOptions.InsertRows)',
                       'sheet copied': 'e.asc_copyWorksheet(2,["Copy"],[1])'}.items():
        a, b = pair(browser)
        a.go('A6')
        a.js('()=>{const e=Asc.editor;' + code + '}', wait=7)
        seen[what] = [look(a)[1][1], look(b)[1][1], [r for r in t.rows(b) if r]]
        leave(seen, b, a)
    return seen


CASES = {
    'heading': {
        **{name: (heading(name), GOOD) for name in BOTH},
        'a total row': (heading('', total=True), GOOD),
        'a table without a heading row': (no_heading, lambda s: whole(s) and s['file says'] == '0' and s['ticked'] is False),
        'made or saved by the editor': (made_here, lambda s: whole(s) and s['its file'][1] is None),
        'a file that says two heading rows': (two_rows, lambda s: whole(s) and s['ticked'] is True),
        'a file damaged twice stays as it is': (damaged(2), STAYS),
        'a file damaged once': (damaged(1), lambda s: 'errors' not in s and 'windows' not in s),
    },
    'rename': {
        'two people': (two_people(0), right_two),
        'two people, the second renames': (two_people(1), right_two),
        'one person, undo and redo': (one_person, right_one),
        'a kept view, saved and opened again': (kept, right_kept),
        'then a column put in inside the table': (then_column, lambda s: s['after'] == [[t.KH, FULL], [RE, FULL]] and s['a filters again'] == [[5, 11, 17, 23], RE] and 'errors' not in s),
        'an entry left under the new name, and a second table': (leftover, right_leftover),
        'a rename in the same moment as a filter': (same_moment, right_same_moment),
        'other changes with filters on': (others, lambda s: all(x[:2] == [True, True] and x[2][0] == 1 for x in s.values())),
    },
}
CASES['heading-fault'] = {
    **{name: (heading(name), SHOWS) for name in BOTH if name != 'the table copied beside itself'},      # a copy was right before too
    'a total row': (heading('', total=True), SHOWS),
    'a table without a heading row': CASES['heading']['a table without a heading row'],
    'a file damaged twice': (damaged(2), lambda s: True), 'a file damaged once': (damaged(1), lambda s: True)}
STUCK = lambda x: x[1] == [2, False]                         # only the words still shown, "Clear" grey
CASES['rename-fault'] = {
    'two people': (two_people(0, only_look=True), lambda s: all(STUCK(x) for x in s['renamed'])),
    'one person, undo and redo': (one_person, lambda s: STUCK(s['renamed'])),
    'a kept view, saved and opened again': (kept, lambda s: s['Tester'] == [t.ALL, [6, False]])}


def uncorrect(path):
    import patch_sdkjs
    script = Path(path)
    text = script.read_text(encoding='utf-8', errors='surrogateescape')
    for old, new in patch_sdkjs.HEADING_CHANGES + patch_sdkjs.RENAME_CHANGES:
        assert text.count(new) == 1, 'the correction is not in the script'
        text = text.replace(new, old)
    script.chmod(0o644)
    script.write_text(text, encoding='utf-8', errors='surrogateescape')
    patch_sdkjs.refresh_gzip(script, script.read_bytes())
    for suffix in ('.bin', '.cache'):
        script.with_suffix(suffix).unlink(missing_ok=True)
    print('OFFICE-20 and 21 taken out again')


if __name__ == '__main__':
    uncorrect(sys.argv[2]) if sys.argv[1] == 'uncorrect' else sys.exit(t.main(sys.argv[1], CASES[sys.argv[1]]))
