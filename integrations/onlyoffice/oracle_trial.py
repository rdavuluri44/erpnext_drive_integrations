#!/usr/bin/env python3
"""Does moving what points at deleted rows once give the same as moving it block by block (P61, OFFICE-23)? Made-up workbooks, on GitHub only.

    oracle_trial.py run OUT FIRST BOOKS     one person
    oracle_trial.py two OUT FIRST BOOKS     two people: what both see after the step and after A's own Undo, and what A's page sent; the editor that is started now; writes down everything that is seen after each step
                                            with the folder of another build in OTHER_KIT, B's page runs that one
                                            at the end of a book a third person opens it (with OTHER_KIT: on that build): it is made from the changes that the server has kept
    oracle_trial.py books FIRST BOOKS       only makes the books and counts what is in them
    oracle_trial.py compare ONE OTHER       the same steps on two builds: every difference, and how many rounds were alike. One kind is known and only counted, see known()

A book has 12 sheets, each with a filtered table and random formulas around it; every sheet is one round: delete, Undo, Redo, and for half of
them Undo again. From book 500 on also columns that were filled down in two or more goes (each its own shared formula in the file) and array formulas over several cells.
From book 600 on some arrays stand on all the chosen rows while the filter hides a part of them, and "Shift cells up" is used beside or under the table: in the older books it was chosen inside the table, where the editor refuses it, so it never did anything.
From book 700 on coloured rules stand on the records and beside them, which look at their own row, the next one, a column outside the table or the first record; half of these sheets
have nothing else that would be moved block by block.
From book 800 on a table can have a total row, the sheet a print area and title rows, ranges that are protected, and a pivot table of the table below it, which A makes in the editor first.
The same number gives the same book and the same steps on every build. With two people the editor has no Redo: that step must
change nothing, so the saved file shows what the Undos have left.
"""
import base64
import io
import json
import os
import random
import re
import struct
import sys
import threading
import time
import zipfile
from collections import Counter
from http.server import ThreadingHTTPServer
from pathlib import Path

import openpyxl
from openpyxl.chart import BarChart, Reference
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import PatternFill
from openpyxl.utils import get_column_letter as letter
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.filters import AutoFilter, FilterColumn, Filters
from openpyxl.worksheet.formula import ArrayFormula
from openpyxl.worksheet.table import Table

import follow_trial as t

SHEETS, ROWS, COLUMNS = 12, 34, 14
WITH = ['total', 'print', 'protected', 'pivot']
PIVOT = """([from,to])=>{const api=Asc.editor.getJsApi(),s=api.GetActiveSheet(),t=api.InsertPivotExistingWorksheet(s.GetRange(from),s.GetRange(to));window.PIVOT=t}"""
# With two people each waits for its lock. ONLYOFFICE's AddDataField reads the new field at once, before the lock is there, and throws; the field comes all the same.
FIELDS = ("()=>{window.PIVOT.AddFields({rows:'Town'})}", "()=>{try{window.PIVOT.AddDataField('No')}catch(e){if(!/reading 'length'/.test(e.message))throw e}}")
HAS = "()=>{const n=f=>{try{return (f()||[]).length}catch(e){return 0}};return [n(()=>window.PIVOT.GetRowFields()),n(()=>window.PIVOT.GetDataFields())]}"
SEEN = """([names,rows,columns])=>{const api=Asc.editor.getJsApi(),o={};for(const n of names){const s=api.GetSheet(n);for(let r=1;r<=rows;r++)for(let c=0;c<columns;c++){
const x=s.GetRangeByNumber(r-1,c),f=String(x.GetFormula()),v=String(x.GetValue());if(f!==''||v!=='')o[n+'!'+String.fromCharCode(65+c)+r]=f===v?v:f+' -> '+v}
let h='';for(let r=1;r<=rows;r++)h+=s.GetRange('A'+r).GetEntireRow().GetHidden()?'#':'.';o[n+' hidden']=h}
for(const d of Asc.editor.asc_getDefinedNames(0)||[])o['name '+d.asc_getName()+' '+d.asc_getScope()]=String(d.asc_getRef());return o}"""


def make(seed):
    """One sheet's plan: the table, what stands around it, and the step."""
    r = random.Random(seed)
    n = seed % SHEETS
    top, left, rows = r.randint(1, 3), r.randint(1, 3), r.randint(5, 16)
    p = {'name': 'S%d' % n, 'table': 'Data_%d' % n, 'top': top, 'left': left, 'rows': rows, 'towns': [r.choice('xy') for _ in range(rows)],
         'inside': r.choice([None, None, 'cell', 'named', 'above', 'fixed']), 'command': r.choice(['row', 'row', 'row', 'entire', 'entire', 'up']),
         'again': r.random() < .5, 'extra': r.sample(['rule', 'list', 'merge', 'chart', 'array'], r.randint(0, 2))}
    p['towns'][0] = 'y'
    first = r.randint(0, rows - 2)
    p['chosen'] = (top + 1 + first, top + 1 + r.randint(first + 1, rows - 1))
    wide = 4 if p['inside'] else 3
    p['wide'] = wide
    own = "'%s'!" % p['name']

    def cell(sheet=''):
        return sheet + r.choice(['', '$']) + letter(r.randint(max(1, left - 1), left + wide)) + r.choice(['', '$']) + str(r.randint(1, top + rows + 4))

    def area(sheet=''):
        a, b = sorted([r.randint(1, top + rows + 4), r.randint(1, top + rows + 4)])
        c, d = sorted([r.randint(max(1, left - 1), left + wide), r.randint(max(1, left - 1), left + wide)])
        kind = r.random()
        if kind < .1:
            return f'{sheet}{letter(c)}:{letter(d)}'
        if kind < .15:
            return f'{sheet}{a}:{b}'
        s, e = r.choice(['', '$']), r.choice(['', '$'])
        return f'{sheet}{s}{letter(c)}{s}{a}:{e}{letter(d)}{e}{b}'

    def formula(sheet=''):
        return r.choice([lambda: '=' + cell(sheet), lambda: '=%s+1' % cell(sheet), lambda: '=SUM(%s)' % area(sheet), lambda: '=SUM(%s,%s)' % (area(sheet), cell(sheet)),
                         lambda: '=COUNTA(%s)' % area(sheet), lambda: '=SUM(%s[No])' % p['table'], lambda: '=SUM(%s[No])+%s' % (p['table'], cell(sheet)), lambda: '=Sum_%d+1' % n,
                         lambda: '=SUM(Sum_%d,%s)' % (n, area(sheet)), lambda: '=SUM(INDEX(%s,1):%s)' % (area(sheet), cell(sheet)), lambda: '=SUM(OFFSET(%s,1,0))' % cell(sheet),
                         lambda: '=IF(%s="","-",%s)' % (cell(sheet), cell(sheet)), lambda: '=ROWS(%s)' % area(sheet)])()
    # kept off the table's own columns, except under and above it
    p['cells'] = {}
    right = left + wide + 1
    for _ in range(r.randint(2, 9)):
        p['cells'][letter(r.randint(right, right + 3)) + str(r.randint(1, top + rows + 5))] = formula(r.choice(['', '', own]))
    if r.random() < .5:                                   # the same formula beside each record
        move, by = r.choice([-1, 0, 0, 0, 1, 2]), r.choice(['=%s%d*2', '=$%s%d*2', '=SUM(%s$%d:%s%d)'])
        for k in range(rows):
            at = max(1, top + 1 + k + move)
            p['cells'][letter(right + 4) + str(top + 1 + k)] = by % ((letter(left), at) if by.count('%') == 2 else (letter(left), top + 1, letter(left), max(at, top + 1)))
    if r.random() < .4:
        p['cells'][letter(left) + str(top + rows + 3)] = '=SUM(%s%d:%s%d)' % (letter(left), top + 1, letter(left), top + rows)
    p['far'] = {letter(1 + n) + str(k + 1): formula(own) for k in range(r.randint(0, 6))}
    p['named'] = own + '$%s$%d:$%s$%d' % (letter(left), r.randint(1, top + rows), letter(left), top + rows + r.randint(0, 3))
    p['goes'], p['arrays'] = [], []
    p['area'] = f"{letter(left)}{p['chosen'][0]}:{letter(left)}{p['chosen'][1]}"
    if seed // SHEETS >= 500:
        more(p, random.Random('more %d' % seed), n, right)
    if seed // SHEETS >= 600:
        r = random.Random('up %d' % seed)
        if r.random() < .2:
            p['command'] = 'up'
        if p['command'] == 'up':
            a, b = (right, p['chosen'][0]) if r.random() < .7 else (left, top + rows + 1)
            p['area'] = '%s%d:%s%d' % (letter(a), b, letter(a + r.randint(0, 3)), b + r.randint(0, 3))
        shown = [k for k in range(p['chosen'][0], p['chosen'][1] + 1) if p['towns'][k - top - 1] == 'y']
        if p['command'] == 'entire' and shown and len(shown) <= p['chosen'][1] - p['chosen'][0] and r.random() < .6:
            # an array on all the chosen rows, and the filter hides a part of it: the editor looks at the chosen rows only and cuts the array
            side, a, b = letter(right + 5), *p['chosen']
            low = r.choice([a, top + rows - 1, top + rows + 2])
            p['arrays'] = [x for x in p['arrays'] if not x[1].startswith(side)] + [
                (p['name'], '%s%d:%s%d' % (side, a, side, b), '=' + r.choice(['', own]) + '%s%d:%s%d*2' % (letter(left), low, letter(left), low + b - a))]
            p['extra'] = [x for x in p['extra'] if x not in ('array', 'arrays')] + ['arrays', 'a cut array']
    if seed // SHEETS >= 700:
        r = random.Random('rules %d' % seed)
        p['rules'] = r.sample(['own', 'next', 'outside', 'outside', 'beside', 'first'], r.randint(1, 2))
        p['extra'] = [x for x in p['extra'] if x != 'rule'] + ['rules']
        if r.random() < .5:
            p.update(cells={letter(right): '=SUM(%s%d:%s%d)' % (letter(left), top + 1, letter(left), top + rows)}, far={}, arrays=[], goes=[], extra=['rules'])
            p['cells'] = {k + '1': v for k, v in p['cells'].items()}
    if seed // SHEETS >= 800:
        r = random.Random('with %d' % seed)
        p['with'] = r.sample(WITH, r.randint(1, 2))
        p['extra'] = p['extra'] + p['with']
        if 'total' in p['with'] and p['command'] == 'up' and p['area'].startswith(letter(left)):      # not in the total row, which is the table's
            a, b = (int(re.sub(r'\D', '', x)) + 1 for x in p['area'].split(':'))
            p['area'] = '%s%d:%s%d' % (letter(left), a, re.sub(r'\d', '', p['area'].split(':')[1]), b)
    return p


def more(p, r, n, right):
    """Formulas filled down in several goes, and arrays over several cells. Drawn apart, so the older books stay as they were."""
    top, left, rows, last = p['top'], p['left'], p['rows'], p['top'] + p['rows']
    no = letter(left)

    def pieces(column):
        """The rows of the records in two or three goes; sometimes one cell between two of them was typed by itself."""
        cuts = sorted(r.sample(range(2, rows - 1), 2 if rows > 8 and r.random() < .4 else 1))
        cuts = [x for i, x in enumerate(cuts) if not i or x - cuts[i - 1] > 2]
        ends, begin = cuts + [rows], 0
        for end in ends:
            if end - begin > 1:
                p['goes'].append((column, top + 1 + begin, top + end))
            begin = end + (1 if end < rows and rows - end > 2 and r.random() < .4 else 0)
    if r.random() < .7:
        move, by = r.choice([-1, 0, 0, 0, 1, 2]), r.choice(['=%s{0}*2' % no, '=$%s{0}*2' % no, '=SUM(%s$%d:%s{0})' % (no, top + 1, no), '=$%s$%d+%s{0}' % (no, top + 1, no),
                                                           "='%s'!%s{0}+1" % (p['name'], no)])
        for k in range(rows):
            p['cells'][letter(right + 6) + str(top + 1 + k)] = by.format(top + 1 + k + (max(move, 0) if '$%d:' % (top + 1) in by else move))
        pieces(letter(right + 6))
    if p['inside'] in ('cell', 'above', 'fixed') and r.random() < .5:
        pieces(letter(left + 3))
    own = "'%s'!" % p['name']

    def text(high, sheet=''):
        a = r.randint(top + 1, max(top + 1, last - high + 1))
        return r.choice(['=%s%s%d:%s%d*2' % (sheet, no, a, no, a + high - 1), '=%s$%s$%d:$%s$%d+1' % (sheet, no, a, no, a + high - 1), '=SUM(%s%s%d:%s%d)' % (sheet, no, a, no, last),
                         '=%s[No]*2' % p['table'], '=%s%s%d:%s%d+Sum_%d' % (sheet, no, a, no, a + high - 1, n)])
    side = letter(right + 5)
    if r.random() < .5:                                   # below the table's rows, beside its columns
        high = r.randint(2, 4)
        p['arrays'].append((p['name'], '%s%d:%s%d' % (side, last + 2, side, last + 1 + high), text(high)))
    if 'array' not in p['extra'] and r.random() < (.5 if p['command'] == 'row' else .15):      # beside the records; whole rows cannot go out of the middle of an array
        high = r.randint(2, min(5, rows))
        a = r.randint(top + 1, last - high + 1)
        p['arrays'].append((p['name'], '%s%d:%s%d' % (side, a, side, a + high - 1), text(high)))
    if r.random() < .4:                                   # under the table: it moves with the rows
        a = r.randint(top + 1, last)
        p['arrays'].append((p['name'], '%s%d:%s%d' % (no, last + 9, letter(left + 2), last + 9), '=%s%d:%s%d&"-"' % (no, a, letter(left + 2), a)))
    if r.random() < .4:                                   # on the other sheet
        high = r.randint(2, 4)
        p['arrays'].append(('Far', '%s10:%s%d' % (letter(1 + n), letter(1 + n), 9 + high), text(high, own)))
    p['extra'] = p['extra'] + ['two goes'] * bool(p['goes']) + ['arrays'] * bool(p['arrays'])


def share(data, plans):
    """Writes the goes into the file as the shared formulas that a filled-down column has there: the library cannot."""
    old, out = zipfile.ZipFile(io.BytesIO(data)), io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        for x in old.namelist():
            text = old.read(x)
            found = re.fullmatch(r'xl/worksheets/sheet(\d+)\.xml', x)
            if found and int(found[1]) <= len(plans):
                text = text.decode()
                for k, (column, a, b) in enumerate(plans[int(found[1]) - 1]['goes']):
                    for at in range(a, b + 1):
                        text, n = re.subn(r'(<c r="%s%d"[^>]*>)<f>([^<]*)</f>' % (column, at), lambda m: m[1] + (f'<f t="shared" ref="{column}{a}:{column}{b}" si="{k}">{m[2]}</f>' if at == a else f'<f t="shared" si="{k}"/>'), text)
                        if n != 1:
                            raise SystemExit('no formula to share in %s, %s%d' % (x, column, at))
                p = plans[int(found[1]) - 1]
                if 'protected' in p.get('with', []):
                    a, b, c = letter(p['left']), letter(p['left'] + 1), p['top'] + p['rows']
                    text, n = re.subn('</sheetData>', f'</sheetData><protectedRanges><protectedRange sqref="{a}{p["top"] + 1}:{a}{c}" name="Records"/><protectedRange sqref="{b}{c - 1}:{b}{c + 4}" name="End"/></protectedRanges>', text)
                    if n != 1:
                        raise SystemExit('no place for protected ranges in ' + x)
                text = text.encode()
            z.writestr(x, text)
    return out.getvalue()


OTHER = os.environ.get('OTHER_KIT')


def book(number):
    b = openpyxl.Workbook()
    b.remove(b.active)
    plans = [make(number * SHEETS + n) for n in range(SHEETS)]
    far = {}
    for n, p in enumerate(plans):
        s, top, left = b.create_sheet(p['name']), p['top'], p['left']
        for c, word in enumerate(['No', 'Name', 'Town', 'More'][:p['wide']]):
            s.cell(top, left + c, word)
        for k, town in enumerate(p['towns']):
            at, no = top + 1 + k, letter(left)
            s.cell(at, left, k + 1), s.cell(at, left + 1, 'name%d' % (k + 1)), s.cell(at, left + 2, town)
            if p['inside']:
                s.cell(at, left + 3, {'cell': f'={no}{at}*2', 'named': f"={p['table']}[[#This Row],[No]]*2", 'above': f'=SUM({no}${top + 1}:{no}{at})', 'fixed': f'=${no}${top + 1}+{no}{at}'}[p['inside']])
            s.row_dimensions[at].hidden = town != 'y'
        end = f"{letter(left + p['wide'] - 1)}{top + p['rows']}"
        table = Table(displayName=p['table'], ref=f'{letter(left)}{top}:{end}')
        table.autoFilter = AutoFilter(ref=table.ref, filterColumn=[FilterColumn(colId=2, filters=Filters(filter=['y']))])
        if 'total' in p.get('with', []):
            under = top + p['rows'] + 1
            s.cell(under, left, '=SUBTOTAL(109,%s[No])' % p['table']), s.cell(under, left + 1, 'Total')
            table.ref, table.totalsRowCount = f"{letter(left)}{top}:{letter(left + p['wide'] - 1)}{under}", 1
            table._initialise_columns()
            table.autoFilter = AutoFilter(ref=f'{letter(left)}{top}:{end}', filterColumn=[FilterColumn(colId=2, filters=Filters(filter=['y']))])
            for c, word in zip(table.tableColumns, ['No', 'Name', 'Town', 'More']):
                c.name = word
            table.tableColumns[0].totalsRowFunction, table.tableColumns[1].totalsRowLabel = 'sum', 'Total'
        if 'print' in p.get('with', []):
            s.print_area, s.print_title_rows = f'A1:{letter(left + 2)}{top + p["rows"]}', f'1:{top}'
        s.add_table(table)
        for at, what in p['cells'].items():
            s[at] = what
        right, last = left + p['wide'] + 1, top + p['rows']
        no = f'{letter(left)}{top + 1}:{letter(left)}{last}'
        if 'rule' in p['extra']:
            s.conditional_formatting.add(f'{letter(left)}{top + 1}:{end}', FormulaRule(formula=[f'${letter(left)}{top + 1}>3'], fill=PatternFill('solid', bgColor='FFCC00')))
        for kind in p.get('rules', []):
            on = f'{letter(right + 9)}{top + 1}:{letter(right + 9)}{last}' if kind == 'beside' else no if kind == 'outside' else f'{letter(left)}{top + 1}:{end}'
            what = {'own': f'${letter(left)}{top + 1}>3', 'next': f'${letter(left + 2)}{top + 1}=${letter(left + 2)}{top + 2}', 'outside': f'${letter(right + 10)}{top + 1}>3',
                    'beside': f'${letter(left)}{top + 1}>3', 'first': f'${letter(left)}{top + 1}>${letter(left)}${top + 1}'}[kind]
            s.conditional_formatting.add(on, FormulaRule(formula=[what], fill=PatternFill('solid', bgColor='FFCC00')))
        if 'list' in p['extra']:
            v = DataValidation(type='list', formula1='$%s$%d:$%s$%d' % (letter(left + 1), top + 1, letter(left + 1), last))
            v.add(f'{letter(left + 2)}{top + 1}:{letter(left + 2)}{last}')
            s.add_data_validation(v)
            # a list beside the table for each record, and one fixed list of a few cells
            for c, what in ((right + 7, f'${no.split(":")[0]}'), (right + 8, f'${letter(left)}${top + 1}:${letter(left)}${min(top + 8, last)}')):
                v = DataValidation(type='list', formula1=what)
                v.add(f'{letter(c)}{top + 1}:{letter(c)}{last}')
                s.add_data_validation(v)
        if 'merge' in p['extra']:
            s.merge_cells(f'{letter(left)}{last + 6}:{letter(left + 1)}{last + 7}')
        if 'chart' in p['extra']:
            chart = BarChart()
            chart.add_data(Reference(s, min_col=left, min_row=top + 1, max_row=last))
            s.add_chart(chart, 'R2')
        if 'array' in p['extra']:
            s[f'{letter(right + 5)}{top}'] = ArrayFormula(f'{letter(right + 5)}{top}:{letter(right + 5)}{top + 2}', f'={letter(left)}{top + 1}:{letter(left)}{top + 3}*2')
        b.defined_names['Sum_%d' % n] = DefinedName('Sum_%d' % n, attr_text=p['named'])
        far.update(p['far'])
    s = b.create_sheet('Far')
    for at, what in far.items():
        s[at] = what
    for p in plans:
        for sheet, ref, what in p['arrays']:
            b[sheet][ref.split(':')[0]] = ArrayFormula(ref, what)
    out = io.BytesIO()
    b.save(out)
    t.FILE.update(data=share(out.getvalue(), plans), version=t.FILE['version'] + 1)
    return plans


def no_pivots(data):
    """Without the links to the pivot tables: the library may not understand every one, and the rest must be read all the same."""
    old, out = zipfile.ZipFile(io.BytesIO(data)), io.BytesIO()
    with zipfile.ZipFile(out, 'w') as z:
        for x in old.namelist():
            text = old.read(x)
            if 'pivot' in x:
                continue
            if x.endswith('.rels'):
                text = re.sub(rb'<Relationship [^>]*pivot[^>]*?/>', b'', text)
            elif x == 'xl/workbook.xml':
                text = re.sub(rb'<pivotCaches>.*?</pivotCaches>', b'', text, flags=re.S)
            elif x == '[Content_Types].xml':
                text = re.sub(rb'<Override [^>]*pivot[^>]*?/>', b'', text)
            z.writestr(x, text)
    return out.getvalue()


def in_file(data):
    """What the saved file holds: the parts that show references, without what differs from save to save."""
    b, said = openpyxl.load_workbook(io.BytesIO(no_pivots(data))), {}
    for s in b.worksheets:
        for row in s.iter_rows():
            for c in row:
                if c.value is not None:
                    v = c.value
                    said[f'{s.title}!{c.coordinate}'] = f'{{{v.text}}} {v.ref}' if isinstance(v, ArrayFormula) else str(v)
        said[s.title + ' tables'] = str(sorted((x.displayName, x.ref) for x in s.tables.values()))
        said[s.title + ' merged'] = str(sorted(str(x) for x in s.merged_cells.ranges))
        said[s.title + ' rules'] = str(sorted((str(x.sqref), [y.formula for y in x.rules]) for x in s.conditional_formatting))
        said[s.title + ' lists'] = str(sorted((str(x.sqref), x.formula1) for x in s.data_validations.dataValidation))
        said[s.title + ' print'] = str([s.print_area or '', s.print_title_rows or ''])
        said[s.title + ' hidden'] = str(sorted(k for k, x in s.row_dimensions.items() if x.hidden))
    said['names'] = str(sorted((k, x.attr_text) for k, x in b.defined_names.items()))
    z = zipfile.ZipFile(io.BytesIO(data))
    # formulas that are marked to be worked out each time: the editor decides it while it reads the text, so by what names and cells hold at that moment
    said['marked'] = str({x: re.findall(r'<c r="([A-Z]+\d+)"[^>]*><f[^>]* ca="(?:1|true)"', z.read(x).decode()) for x in sorted(z.namelist()) if x.startswith('xl/worksheets/sheet')})
    said['protected'] = str({x: sorted(re.findall(r'<protectedRange [^>]*sqref="([^"]*)"', z.read(x).decode())) for x in sorted(z.namelist()) if x.startswith('xl/worksheets/sheet')})
    said['pivot'] = str([re.findall(r'<location [^>]*?ref="([^"]*)"|<worksheetSource ([^>]*?)/?>', z.read(x).decode()) for x in sorted(z.namelist()) if re.search(r'pivot(Table|CacheDefinition)\d+\.xml$', x)])
    said['charts'] = str([re.findall(r'<c:f>([^<]*)', z.read(x).decode()) for x in sorted(z.namelist()) if re.search(r'charts/chart\d+\.xml$', x)])
    return said


class Teller(t.Person):
    """Notes the changes that this page sends."""
    def line(self, page):
        server = page.connect_to_server()
        self.told = getattr(self, 'told', [])
        server.on_message(lambda m: page.send(m))

        def said(m):
            if isinstance(m, str) and '"saveChanges"' in m:
                try:
                    self.told.extend(json.loads(json.loads(m[m.index('['):])[1]['changes']))
                except Exception as e:
                    self.told.append('not read: ' + str(e)[:100])
            server.send(m)
        page.on_message(said)


def pivot(a, p):
    """Made by A in the editor: the library that writes the books can't make one."""
    if 'pivot' in p.get('with', []):
        under = p['top'] + p['rows']
        a.f.evaluate(PIVOT, ['%s%d:%s%d' % (letter(p['left']), p['top'], letter(p['left'] + 2), under), '%s%d' % (letter(p['left'] + p['wide'] + 14), under + 10)])
        for code in FIELDS:
            a.p.wait_for_timeout(2500)
            a.f.evaluate(code)
        a.p.wait_for_timeout(2500)
        if a.f.evaluate(HAS) != [1, 1]:
            raise RuntimeError('the pivot table of %s has not got its row and its sum: %s' % (p['name'], a.f.evaluate(HAS)))


def two(out, first, books):
    with open(out, 'w', encoding='utf-8') as f:
        for number in range(first, first + books):
            plans, began = book(number), time.time()
            a, b = Teller('A'), Teller('B', OTHER)
            if OTHER and sorted(set(b.given)) != ['sdk-all-min.js', 'sdk-all.js']:
                raise SystemExit(f"B's page did not take the other build: {b.given}")
            for n, p in enumerate(plans):
                for x in (b, a):
                    x.p.bring_to_front()
                    x.f.evaluate('(n)=>{Asc.editor.asc_showWorksheet(n)}', n)
                    x.p.wait_for_timeout(200)
                pivot(a, p)
                a.f.evaluate("(x)=>{Asc.editor.getJsApi().GetActiveSheet().GetRange(x).Select()}", p['area'])
                do = {'row': "()=>{Asc.editor.asc_deleteCellsInTable('%s',Asc.c_oAscDeleteOptions.DeleteRows)}" % p['table'], 'entire': t.ENTIRE, 'up': t.UP}[p['command']]
                for what, code in (('before', None), ('step', do), ('Undo', '()=>{Asc.editor.asc_Undo()}'), ('Redo', '()=>{Asc.editor.asc_Redo()}')):
                    a.told.clear()
                    if code:
                        a.f.evaluate(code)
                        a.p.wait_for_timeout(1500)
                    ask = [[p['name'], 'Far'], ROWS, COLUMNS]
                    for _ in range(12):
                        has, sees = a.f.evaluate(SEEN, ask), b.f.evaluate(SEEN, ask)
                        if has == sees:
                            break
                        a.p.wait_for_timeout(500)
                    for who, seen in (('A', has), ('B', sees), ('sent', a.told[:])):
                        f.write(json.dumps({'key': number * SHEETS + n, 'what': what + ', ' + who, 'command': p['command'], 'inside': p['inside'], 'extra': p['extra'], 'alike': has == sees, 'seen': seen}, sort_keys=True) + '\n')
                    f.flush()
            c = t.Person('C', OTHER)
            ask = [[p['name'] for p in plans] + ['Far'], ROWS, COLUMNS]
            for _ in range(12):
                has, sees = a.f.evaluate(SEEN, ask), c.f.evaluate(SEEN, ask)
                if has == sees:
                    break
                a.p.wait_for_timeout(500)
            f.write(json.dumps({'key': 'book %d' % number, 'what': 'opened later, C', 'alike': has == sees, 'seen': sees}, sort_keys=True) + '\n')
            for who, x in (('A', a), ('B', b), ('C', c)):
                if x.errors:
                    f.write(json.dumps({'key': 'book %d' % number, 'what': 'errors, ' + who, 'seen': x.errors}, sort_keys=True) + '\n')
            version = t.FILE['version']
            a.p.wait_for_timeout(3000)
            for x in (a, b, c):
                x.close()
            for x in t.browser.contexts:
                x.close()
            for _ in range(90):
                if t.FILE['version'] != version:
                    break
                time.sleep(1)
            f.write(json.dumps({'key': 'book %d' % number, 'what': 'file', 'seen': in_file(t.FILE['data']) if t.FILE['version'] != version else 'not saved'}, sort_keys=True) + '\n')
            print('book %d: done in %.0f s' % (number, time.time() - began), flush=True)


def run(out, first, books):
    with open(out, 'w', encoding='utf-8') as f:
        def note(**what):
            f.write(json.dumps(what, sort_keys=True) + '\n')
            f.flush()
        for number in range(first, first + books):
            plans, sent = book(number), []
            a = t.Person('A')
            hears = a.p
            hears.on('pageerror', lambda e: sent.append('page error ' + str(e)[:200]))
            for n, p in enumerate(plans):
                key = number * SHEETS + n
                began = time.time()
                a.f.evaluate('(n)=>{Asc.editor.asc_showWorksheet(n)}', n)
                hears.wait_for_timeout(150)
                pivot(a, p)
                a.f.evaluate("(x)=>{Asc.editor.getJsApi().GetActiveSheet().GetRange(x).Select()}", p['area'])
                do = {'row': "()=>{Asc.editor.asc_deleteCellsInTable('%s',Asc.c_oAscDeleteOptions.DeleteRows)}" % p['table'], 'entire': t.ENTIRE, 'up': t.UP}[p['command']]
                steps = [('before', None), ('step', do), ('Undo', '()=>{Asc.editor.asc_Undo()}'), ('Redo', '()=>{Asc.editor.asc_Redo()}')] + [('Undo again', '()=>{Asc.editor.asc_Undo()}')] * p['again']
                for what, code in steps:
                    if code:
                        try:
                            a.f.evaluate(code)
                        except Exception as e:
                            note(key=key, what=what + ' error', seen=str(e)[:300])
                        hears.wait_for_timeout(150)
                    note(key=key, what=what, command=p['command'], inside=p['inside'], extra=p['extra'], seen=a.f.evaluate(SEEN, [[p['name'], 'Far'], ROWS, COLUMNS]))
                if sent:
                    note(key=key, what='errors', seen=sent[:])
                    sent.clear()
            version = t.FILE['version']
            hears.wait_for_timeout(3000)
            a.close()
            for c in t.browser.contexts:
                c.close()
            for _ in range(90):
                if t.FILE['version'] != version:
                    break
                time.sleep(1)
            note(key='book %d' % number, what='file', seen=in_file(t.FILE['data']) if t.FILE['version'] != version else 'not saved')
            print('book %d: done, the last round took %.1f s' % (number, time.time() - began), flush=True)


def record(text):
    """A sent change: its action, sheet, place and data as (kind, ((number, value), ...)), see UndoRedoItemSerializable.SerializeInner."""
    raw = base64.b64decode(text.split(';', 1)[1])

    def data(at):
        kind, size = struct.unpack_from('<Bi', raw, at)
        at, end, got = at + 5, at + 5 + size, []
        while at < end:
            number, what = raw[at], raw[at + 1]
            at += 2
            if what in (0, 1):
                value = None
            elif what in (2, 3, 4, 5, 6, 7):
                form = {2: '<b', 3: '<B', 4: '<?', 5: '<i', 6: '<I', 7: '<d'}[what]
                value, at = struct.unpack_from(form, raw, at)[0], at + struct.calcsize(form)
            elif what in (8, 10):
                size = struct.unpack_from('<i', raw, at)[0]
                value, at = raw[at + 4:at + 4 + size], at + 4 + size
                value = value.decode('utf-16-le') if what == 8 else value
            elif what == 9:
                value, at = data(at)
            else:
                raise ValueError('a value of type %d' % what)
            got.append((number, value))
        if at != end:
            raise ValueError('its length')
        return (kind, tuple(got)), end
    at, sheet, place = 7, None, None
    if raw[4] != 1:
        raise ValueError('not of a spreadsheet')
    if raw[at]:
        size = struct.unpack_from('<i', raw, at + 1)[0]
        sheet, at = raw[at + 5:at + 5 + size].decode('utf-16-le'), at + 4 + size
    at += 1
    if raw[at]:
        place, at = struct.unpack_from('<4i', raw, at + 1), at + 16
    at += 1
    what, end = data(at)
    if end != len(raw):
        raise ValueError('its end')
    return raw[5], raw[6], sheet, place, what


def known(today, new, stood):
    """The one difference that moving once is known to make, in what A's Undo sends (OFFICE-23). '': another one.

    The Undo writes each formula and name that does not come back by itself again, each once, in the order in which the delete rewrote them.
    Moving once rewrites them in another order; and it notes for a name where it stood before the Undo, not where it stood halfway. A page
    that receives it reads of that part only which name it is. stood: the names after the step."""
    if len(today) != len(new):
        return ''
    first, last = 0, len(today)
    while first < last and today[first] == new[first]:
        first += 1
    while last > first and today[last - 1] == new[last - 1]:
        last -= 1
    kind, sides = 'order', []
    for part in (today[first:last], new[first:last]):
        side = {}
        for text in part:
            try:
                of, action, sheet, place, (form, values) = record(text)
            except (ValueError, IndexError, KeyError, struct.error):
                return ''
            if (action, form) == (16, 0) and sheet and place:                              # a formula in a cell
                key, value = (of, sheet, place), text
            elif (action, form) == (7, 5) and not sheet and not place and [n for n, x in values if x is not None] == [0, 1]:      # a name: from, to
                (was, old), (now, to) = values[0][1], values[1][1]
                if (was, now) != (39, 39) or [x for x in old if x[0] != 1] != [x for x in to if x[0] != 1]:
                    return ''
                key, value = (of, dict(to)[0], dict(to)[2]), (to, dict(old)[1])
            else:
                return ''
            if key in side:                                                                # written twice: then the order counts
                return ''
            side[key] = value
        sides.append(side)
    if not sides[0] or sides[0].keys() != sides[1].keys():
        return ''
    for key, x in sides[0].items():
        y = sides[1][key]
        if x == y:
            continue
        if isinstance(x, str) or isinstance(y, str) or x[0] != y[0] or stood.get('name %s %s' % (key[1], 'null' if key[2] is None else key[2])) != y[1]:
            return ''
        kind = 'where a name stood'
    return kind


def compare(one, other):
    def read(folder):
        said = {}
        for path in sorted(Path(folder).rglob('*.jsonl')):
            for line in path.read_text(encoding='utf-8').splitlines():
                x = json.loads(line)
                said[str(x['key']), x['what']] = x
        return said
    a, b = read(one), read(other)
    wrong, rounds, moved, kinds, shown, harmless = set(), set(), 0, Counter(), 0, Counter()
    apart = {k for k in a.keys() | b.keys() if not (k in a and k in b and a[k]['seen'] == b[k]['seen'])}

    def is_known(key):
        """Only when everything else of this round and of its book is as today, and both pages see the same."""
        n, sent = key[0], (key[0], 'Undo, sent')
        if key != sent or key not in a or key not in b or {k for k in apart if k[0] == n} != {key}:
            return ''
        book = 'book %d' % (int(n) // SHEETS)
        if any(k[0] == book for k in apart) or any(isinstance(said.get((book, 'file'), {}).get('seen'), dict) is False for said in (a, b)):
            return ''
        if not all((n, 'Undo, ' + who) in said and said[n, 'Undo, ' + who]['alike'] for who in 'AB' for said in (a, b)):
            return ''
        return known(a[key]['seen'], b[key]['seen'], b[n, 'step, A']['seen'])
    for key in sorted(a.keys() | b.keys(), key=lambda k: (len(k[0]), k)):
        x, y = a.get(key), b.get(key)
        rounds.add(key[0])
        if key[1] in ('step', 'step, B') and x and a.get((key[0], key[1].replace('step', 'before')), {}).get('seen') != x['seen']:
            moved += 1
        if x and y and x['seen'] == y['seen']:
            continue
        why = is_known(key)
        if why:
            harmless[why] += 1
            continue
        wrong.add(key[0])
        info = x or y
        kinds[key[1], info.get('command'), info.get('inside')] += 1
        shown += 1
        if shown > 60:
            continue
        print('DIFFERENT', key, {k: v for k, v in info.items() if k in ('command', 'inside', 'extra')})
        if x and y and isinstance(x['seen'], dict) and isinstance(y['seen'], dict):
            for k in [k for k in sorted(x['seen'].keys() | y['seen'].keys()) if x['seen'].get(k) != y['seen'].get(k)][:8]:
                print('   %s: today %s | new %s' % (k, x['seen'].get(k), y['seen'].get(k)))
        else:
            print('   today %s | new %s' % (str(x and x['seen'])[:300], str(y and y['seen'])[:300]))
    errors = [x for x in b.values() if 'error' in x['what']]
    for way, said in (('today', a), ('new', b)):
        unlike = sorted(k for k, x in said.items() if x.get('alike') is False and k[1].endswith((', B', ', C')))
        print('%s: A does not see the same as B, or as who opens it later, after %d steps: %s' % (way, len(unlike), unlike[:20]))
        again = [k[0] for k, x in said.items() if k[1] == 'Redo, sent' and (x['seen'] or said[k[0], 'Redo, A']['seen'] != said[k[0], 'Undo, A']['seen'])]
        if again:                                         # then the file no longer shows what the Undos have left
            print('%s: with two people Redo did something in %d rounds: %s' % (way, len(again), again[:20]))
            wrong.update(again)
        left = [k[0] for k in said if k[1] == 'Undo, A' and said[k[0], 'Undo, sent']['seen'] and said[k]['seen'] != said[k[0], 'before, A']['seen']]
        if left:                                          # not a matter of this comparison, but nobody should miss it
            print('%s: undone with two people, and not as before: %s' % (way, left[:20]))
        # did the steps really go back? A refusal gives the same on both builds, and that alone would say nothing
        tail, went = ', A' if any(k[1] == 'step, A' for k in said) else '', {}
        for k, x in said.items():
            before, undone = said.get((k[0], 'before' + tail)), said.get((k[0], 'Undo' + tail))
            if k[1] == 'step' + tail and before and undone and x['seen'] != before['seen']:
                back = 'back as before' if undone['seen'] == before['seen'] else 'stayed as it was' if undone['seen'] == x['seen'] else 'ELSE'
                for kind in ['all', x['command']] + [e for e in x['extra'] if e in ('two goes', 'arrays', 'a cut array', 'rules', *WITH)]:
                    went.setdefault(kind, Counter())[back] += 1
        print('%s: Undo after a step that changed something: %s' % (way, {k: dict(v) for k, v in went.items()}))
    print('KNOWN, only in what the Undo sends, everything else as today: %d %s' % (sum(harmless.values()), dict(harmless)))
    print('RESULT %d rounds and files, %d steps that changed something, %d not alike, %d errors on the new build' % (len(rounds), moved, len(wrong), len(errors)))
    for kind, n in kinds.most_common(20):
        print('   ', n, kind)
    # every table is filtered: pages that never told of a hidden row were asked in the wrong way
    blind = [way for way, said in (('today', a), ('new', b)) if not any('#' in v for k, x in said.items() if k[1] != 'file' and isinstance(x['seen'], dict)
                                                                        for n, v in x['seen'].items() if n.endswith(' hidden'))]
    if blind:
        print('NO page told of a hidden row: %s' % blind)
    lacks = []
    for what, name in (('print', ' print'), ('pivot', 'pivot'), ('protected', 'protected')):
        if any(what in x.get('extra', []) for x in a.values()) and not any(re.search(r'[A-Z]+\$?\d', v) for k, x in a.items() if k[1] == 'file' and isinstance(x['seen'], dict) for n, v in x['seen'].items() if n.endswith(name)):
            lacks.append(what)
    if lacks:
        print('NO saved file holds: %s' % lacks)
    # a command that never changed anything is not tried at all; one book alone may not hold each
    idle = {x['command'] for k, x in a.items() if k[1].startswith('step')} - {x['command'] for k, x in a.items() if k[1] in ('step', 'step, A')
            and a.get((k[0], k[1].replace('step', 'before')), {}).get('seen') != x['seen']}
    if idle:
        print('NEVER changed anything: %s' % sorted(idle))
    return 1 if wrong or not moved or blind or idle or lacks else 0


if __name__ == '__main__':
    if sys.argv[1] == 'compare':
        sys.exit(compare(*sys.argv[2:4]))
    if sys.argv[1] == 'books':
        plans = [p for number in range(int(sys.argv[2]), int(sys.argv[2]) + int(sys.argv[3])) for p in book(number)]
        print('%d sheets; %d with two goes, %d with arrays over several cells' % (len(plans), sum(bool(p['goes']) for p in plans), sum(bool(p['arrays']) for p in plans)))
        sys.exit(not (any(p['goes'] for p in plans) and any(p['arrays'] for p in plans)))
    from playwright.sync_api import sync_playwright
    threading.Thread(target=ThreadingHTTPServer(('0.0.0.0', 9000), t.Host).serve_forever, daemon=True).start()
    with sync_playwright() as play:
        t.browser = play.chromium.launch()
        {'run': run, 'two': two}[sys.argv[1]](sys.argv[2], int(sys.argv[3]), int(sys.argv[4]))
