#!/usr/bin/env python3
"""Two made-up people work at random in one made-up workbook, in the real editor we pin (P61, register OFFICE-15).

GitHub runs it (`.github/workflows/editor-stress-trial.yml`); nothing of ours is reached. The file host and the browser page
are those of filter_trial.py.

    stress_trial.py fixed                 the scripts below, one for each kind of fault met before
    stress_trial.py shift                 rows deleted under a filter: does a colleague's text stay in its row?
    stress_trial.py random SEED MINUTES   rounds of random steps; every failure is played again until its list of steps is short
    stress_trial.py play '{"views": [...], "steps": [...]}'    a list that a failure printed, once more; or several in [ ]

After every step: no stop in the server's log or on a screen, both people see the same cells, one person's filter leaves
the other's rows alone, and a typed cell is there. At the end of a round: the saved file opens and holds what both saw.
"""
import collections
import io
import json
import os
import random
import re
import subprocess
import sys
import threading
import time
import traceback
import zipfile
from datetime import date, timedelta
from http.server import ThreadingHTTPServer

import filter_trial
from filter_trial import ERROR, FILES, OUT, SAVES, Host, Visit, faults_in, guid, server_log

PEOPLE = ['A', 'B']                         # their own views are "Private - A" and "Private - B"
WORDS = {letter: [letter + word for word in ('khaki', 'blue', 'khan', 'green', 'red', 'white')] for letter in 'abcd'}
TABLES = {'a': ('Work', 'A2', 28), 'b': ('Main', 'A2', 14), 'c': ('List', 'A2', 38), 'd': ('List', 'A46', 14)}   # c: a range, no table; below it a table
TEXT_COLUMNS, STYLE = ('Name', 'Place', 'Note'), 'TableStyleMedium2'
MARK = re.compile(r'q[AB]\d{4}z')
PRIVATE = {'filter', 'date', 'clearcol', 'clear', 'view', 'resize'}         # never seen by the other person
KEEPS = PRIVATE | {'sort', 'buttons', 'wide', 'insrow', 'inscol', 'rename', 'torange', 'totable', 'copysheet', 'addsheet', 'movesheet', 'reopen'}     # loses no cell

PLAIN = os.environ.get('GROUND') == 'untouched'  # ONLYOFFICE's own page and script, nothing of ours: no own views, so no rule about them
CLEAN = not PLAIN                               # the rules of OFFICE-16 hold: an opening has no private view and shows every row
OWN, MADE = 'Private - ', re.compile(r'(View|Temporary View )\d+')           # MADE: the editor's own names; our page gives another at once


# ---- the workbook -------------------------------------------------------------------------------------------------------

def views_part(kinds):
    """The old stored views: "Private - A", "Private - B" and View1, each whole or faulty in one of the known ways."""
    def nsv(table, ref, inner=''):
        return '<nsvFilter filterId="%s" ref="%s" tableId="%d">%s</nsvFilter>' % (guid(), ref, table, inner)
    empty = '<columnFilter colId="3" id="%s"></columnFilter>' % guid()
    inner = {'none': '',                                                   # does not know the table
             'whole': nsv(2, 'A2:F30'),
             'range': nsv(0, 'A2:F30'),                                     # from when the table was a range
             'empty': nsv(2, 'A2:F30', empty),                              # a column filter with nothing inside
             'sort': nsv(2, 'A2:F30', '<sortRules><sortRule colId="0" id="%s"><sortCondition ref="A3:A30"/></sortRule></sortRules>' % guid())}
    ns = 'xmlns="http://schemas.microsoft.com/office/spreadsheetml/2019/namedsheetviews" xmlns:x="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    return '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><namedSheetViews %s>%s</namedSheetViews>' % (
        ns, ''.join('<namedSheetView name="%s" id="%s">%s</namedSheetView>' % (name, guid(), inner[kind])
                    for name, kind in zip(('Private - A', 'Private - B', 'View1', *('Team %d' % n for n in range(22))), kinds + ['none'] * 22 * ('crowd' in kinds)) if kind not in ('no view', 'crowd', 'default', 'spelled', 'alone')))


def book(kinds):
    import openpyxl
    from openpyxl.worksheet.filters import AutoFilter, FilterColumn, Filters
    from openpyxl.worksheet.table import Table, TableStyleInfo
    b = openpyxl.Workbook()
    main = b.active
    main.title = 'Main'
    for name in ('Main', 'Work', 'List'):
        s = main if name == 'Main' else b.create_sheet(name)
        s.freeze_panes = 'A3'
        s['E1'] = '=SUBTOTAL(9,E3:E30)'
        s.merge_cells('H2:I3')
        s['H2'] = 'merged ' + name
    for letter, (sheet, start, rows) in TABLES.items():
        s, top = b[sheet], int(start[1:])
        for column, word in enumerate(('No', 'Date', 'Place', 'Name', 'Amount', 'Note'), 1):
            s.cell(top, column, f'{word} {letter}')
        for i in range(1, rows + 1):
            day = date(2025, 11, 3) + timedelta(days=i * 11)
            for column, value in enumerate((i, day, '%splace%d' % (letter, i % 4), WORDS[letter][i % 6], i * 10, '%snote%d' % (letter, i % 3)), 1):
                s.cell(top + i, column, value)
            s.cell(top + i, 2).number_format = 'dd-mmm-yy'
        ref = f'{start}:F{top + rows}'
        if letter == 'c':
            s.auto_filter.ref = ref
        else:
            table = Table(displayName='Table' + letter, ref=ref)
            table.tableStyleInfo = TableStyleInfo(name=STYLE, showRowStripes=True)
            if letter == 'a':
                s['L2'], s['N2'], s['L4'] = 'beside', 'the table', 'more'
                if 'default' in kinds:                                      # filtered by words for everyone, before our pages were
                    keep = WORDS['a'][:3]
                    table.autoFilter = AutoFilter(ref=ref, filterColumn=[FilterColumn(colId=3, filters=Filters(filter=keep))])
                    for i in range(1, rows + 1):
                        s.row_dimensions[top + i].hidden = WORDS['a'][i % 6] not in keep
            s.add_table(table)
    b.active = 1
    raw, out = io.BytesIO(), io.BytesIO()
    b.save(raw)
    old, parts = zipfile.ZipFile(raw), {2: views_part(kinds), 3: views_part(['none', 'no view', 'none'])}
    ooxml, rel_ns = 'application/vnd.ms-excel.namedsheetviews+xml', 'http://schemas.openxmlformats.org/package/2006/relationships'
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as new:
        for name in old.namelist():
            data = old.read(name)
            if name.startswith('xl/tables/') and 'spelled' not in kinds:   # Excel leaves this out, as it is the default; openpyxl spells it out
                data = data.replace(b' headerRowCount="1"', b'')
            if name == '[Content_Types].xml':
                data = data.replace(b'</Types>', ''.join(f'<Override PartName="/xl/namedSheetViews/namedSheetView{n}.xml" ContentType="{ooxml}"/>' for n in parts).encode() + b'</Types>')
            if not re.fullmatch(r'xl/worksheets/_rels/sheet[23]\.xml\.rels', name):
                new.writestr(name, data)
        for n, text in parts.items():
            rels = f'xl/worksheets/_rels/sheet{n}.xml.rels'
            had = old.read(rels).decode() if rels in old.namelist() else f'<Relationships xmlns="{rel_ns}"></Relationships>'
            link = ('<Relationship Id="rIdV" Type="http://schemas.microsoft.com/office/2019/04/relationships/namedSheetView" '
                    f'Target="/xl/namedSheetViews/namedSheetView{n}.xml"/>')
            new.writestr(rels, had.replace('</Relationships>', link + '</Relationships>'))
            new.writestr(f'xl/namedSheetViews/namedSheetView{n}.xml', text)
    return out.getvalue()


# ---- a person -----------------------------------------------------------------------------------------------------------

HELPER = r'''()=>{
  const e = Asc.editor;
  window.ST = {
    told: [], config: null,
    read() {                                       // every sheet: its cells from row 2 on, and the rows this person does not see
      const o = {active: e.asc_getWorksheetName(e.asc_getActiveWorksheetIndex()), sheets: {}};
      const j = e.getJsApi();
      for (const s of j.GetSheets()) {
        const v = s.GetRange('A2:R70').GetValue(), cells = {}, hidden = [];
        v.forEach((row, r) => row.forEach((x, c) => { if (x !== '' && x !== null && x !== undefined) cells[(r + 2) + ',' + (c + 1)] = String(x); }));
        for (let r = 2; r <= 70; r++) if (s.GetRange('A' + r).GetEntireRow().GetHidden()) hidden.push(r);
        o.sheets[s.GetName()] = {cells, hidden, view: ''};
      }
      for (let i = 0; i < e.asc_getWorksheetsCount(); i++) {                 // the view this person has on each sheet, also the ones not in front
        const x = e.asc_getActiveNamedSheetView(i), s = o.sheets[e.asc_getWorksheetName(i)];
        if (s && x) s.view = x;
      }
      const on = (e.asc_getNamedSheetViews() || []).filter(x => x.asc_getIsActive())[0];
      o.view = on ? on.asc_getName() : '';
      o.views = (e.asc_getNamedSheetViews() || []).map(x => x.asc_getName());
      return o;
    },
    info() {
      const i = e.asc_getCellInfo(), t = i.asc_getFormatTableInfo(), f = i.asc_getAutoFilterInfo();
      return {table: t ? t.asc_getTableName() : '', buttons: f ? f.asc_getIsAutoFilter() : null};
    },
    choose(kind, picks) {                          // what the filter window does at OK
      const cfg = ST.config, all = cfg.asc_getValues(), said = {chosen: [], other: [], days: []};
      if (kind === 'text') {
        const texts = [...new Set(all.map(x => x.asc_getText()))], want = picks.map(p => texts[p % texts.length]);
        all.forEach(x => { const yes = want.includes(x.asc_getText()); x.asc_setVisible(yes); (yes ? said.chosen : said.other).push(x.asc_getText()); });
      } else {
        const dates = all.filter(x => x.asc_getIsDateFormat());
        if (!dates.length) return null;
        const d = dates[picks[0] % dates.length], G = Asc.EDateTimeGroup, month = kind === 'month';
        all.forEach(x => {
          const yes = x.asc_getIsDateFormat() && x.asc_getYear() === d.asc_getYear() && x.asc_getMonth() === d.asc_getMonth() && (month || x.asc_getDay() === d.asc_getDay());
          x.asc_setVisible(yes);
          if (x.asc_getIsDateFormat()) x.asc_setDateTimeGrouping(yes && month ? G.datetimegroupMonth : G.datetimegroupDay);
        });
      }
      cfg.asc_getFilterObj().asc_setType(Asc.c_oAscAutoFilterTypes.Filters);
      e.asc_applyAutoFilter(cfg);
      return said;
    }
  };
  e.asc_registerCallback('asc_onSetAFDialog', c => { ST.config = c; }, true);          // instead of the window: the same object
  const name = (all, id) => Object.keys(all).filter(k => all[k] === id).sort((x, y) => y.length - x.length)[0] || String(id);  // not the short built one
  e.asc_registerCallback('asc_onError', id => { ST.told.push(name(Asc.c_oAscError.ID, id)); });
  e.asc_registerCallback('asc_onCoAuthoringDisconnect', () => { ST.told.push('DISCONNECTED'); });
}'''


class Failure(Exception):
    def __init__(self, kind, more=''):
        super().__init__(kind)
        self.kind, self.more = kind, more


def last_stop(before):
    """The newest stop in the server's log as a short name: the error's text and where in the script it began."""
    said = [entry for entry in re.split(r'\n(?=\[20)', server_log()) if 'changesError' in entry]
    if len(said) <= before:
        return None
    line = said[before]
    text = re.search(r'changesError: (?:Error: )?(?:Uncaught )?(.{0,140}?)(?:\\n|\n|Script:|StackTrace|$)', line)
    where = re.findall(r'at (?:new )?([\w.$<>\[\] ]+?) ?\(?[^\s(]*?sdk-all(?:-min)?\.js[^:]*:(\d+)', line.replace('\\n', '\n')) or re.findall(r'at (\w[\w.$]*)', line)[:3]
    return Failure('STOP ' + (text.group(1).strip() if text else '?') + ' | ' + ' < '.join(str(w[0] if isinstance(w, tuple) else w) for w in where[:3]), line[:2600])


def stops():
    return sum('changesError' in line for line in server_log().split('\n'))


class Person(Visit):
    """filter_trial's visitor, faster and with the window pulled about while the file loads."""

    def __init__(self, browser, data=None, ident=None, who='A', shake=False):
        self.opening, self.shake, self.who, self.log, self.began = True, shake, who, stops(), time.time()
        super().__init__(browser, data, ident, who)
        self.opening = False
        if not PLAIN:
            self.frame.wait_for_function('()=>Asc.editor.asc_applyAutoFilter&&Asc.editor.asc_applyAutoFilter.cloudHeld', timeout=30000)
        self.js(HELPER)

    def rest(self, seconds):
        if not self.opening:
            return super().rest(seconds)
        if self.shake and seconds <= 1:
            for i in range(8):
                self.page.set_viewport_size({'width': 900 + 70 * (i * 5 % 8), 'height': 600 + 30 * (i * 3 % 8)})
                self.page.wait_for_timeout(100)
        else:
            self.page.wait_for_timeout(min(seconds, 2.5) * 1000)
        if time.time() - self.began > 20 and (stop := last_stop(self.log)):
            raise stop

    def sheet(self, name):
        n = self.js('(n)=>{for(let i=0;i<Asc.editor.asc_getWorksheetsCount();i++)if(Asc.editor.asc_getWorksheetName(i)===n)return i;return -1}', name)
        if n >= 0 and self.js('()=>Asc.editor.asc_getActiveWorksheetIndex()') != n:
            self.js('(n)=>{Asc.editor.asc_showWorksheet(n)}', n, wait=.6)
        return n >= 0

    def go(self, cell):
        self.js('(c)=>{Asc.editor.asc_findCell(c)}', cell, wait=.25)

    def read(self):
        return self.js('()=>ST.read()')

    def find(self, sheet, text):
        """Where a heading stands now: a cell name, or nothing when it is gone."""
        cells = (self.read()['sheets'].get(sheet) or {'cells': {}})['cells']
        at = next((k for k, v in cells.items() if v == text), None)
        return at and tuple(int(n) for n in at.split(','))

    def box(self):
        """Answers a window: ONLYOFFICE's own message, or our question before the first sort. Its text, when it has one."""
        if self.js("()=>{const q=document.getElementById('cloud-sort-question');if(q)q.querySelectorAll('button')[1].click();return !!q}"):
            self.rest(.5)
        text = self.window()
        if text and ERROR not in text:
            self.js('()=>{const w=[...document.querySelectorAll(".asc-window")].filter(x=>x.querySelector(".info-box"));'
                    'w.forEach(x=>{const b=[...x.querySelectorAll("button")];(b.find(y=>/^(OK|Yes)$/i.test(y.innerText.trim()))||b[0]||{click(){}}).click()})}', wait=.4)
        return text


def cell(row, column):
    return chr(64 + column) + str(row)


# ---- the steps ------------------------------------------------------------------------------------------------------------

def open_filter(v, sheet, heading):
    at = v.sheet(sheet) and v.find(sheet, heading)
    if not at:
        return None
    v.go(cell(*at))
    v.js('()=>{ST.config=null;Asc.editor.asc_enableKeyEvents(true)}')
    v.page.keyboard.press('Alt+ArrowDown')
    for _ in range(12):
        v.rest(.1)
        if v.js('()=>!!ST.config'):
            return at
    return None


def month_of(text):
    """A date cell's (year, month, day); its value is a number of days."""
    if not re.fullmatch(r'\d{5}(\.\d+)?', text or ''):
        return None
    d = date(1899, 12, 30) + timedelta(days=int(float(text)))
    return d.year, d.month, d.day


KEYS = '''([x,y])=>{const e=Asc.editor,d=document,at=d.activeElement,name=n=>n?n.tagName+'#'+n.id+'.'+String(n.className).slice(0,50):null,o=d.querySelector('#ws-canvas-outer').getBoundingClientRect(),
    soft=f=>{try{return f()}catch(x){return 'error '+x.message}},seen=q=>[...d.querySelectorAll(q)].filter(n=>n.offsetWidth>0).map(name);
    return {focus: name(at), outside: soft(()=>name(parent.document.activeElement)), page: d.hasFocus(), under: name(d.elementFromPoint(o.x+x,o.y+y)), editing: seen('#ce-canvas-outer').length>0,
        cell: (d.querySelector('#ce-cell-name')||{}).value, line: (d.querySelector('#ce-cell-content')||{}).value, windows: seen('.asc-window'), says: [...d.querySelectorAll('.asc-window')].filter(n=>n.offsetWidth>0).map(n=>n.innerText.trim().slice(0,300)), menus: seen('.dropdown-menu, .open > .dropdown-menu'),
        sheet: soft(()=>e.asc_isWorksheetLockedOrDeleted(e.asc_getActiveWorksheetIndex())), book: soft(()=>e.asc_isWorkbookLocked()), can: soft(()=>e.canEdit())}}'''


def undo_button(v):
    """Undo as a person has it: the button in the toolbar, when it is not grey."""
    v.rest(3)                                                              # what others do arrives, and the button settles
    seen = v.frame.evaluate('''()=>{const all=[...document.querySelectorAll('[id*="undo"] button, button[id*="undo"], button:has(.btn-undo)')].filter(b=>b.offsetWidth>0);
        const on=all.filter(b=>!b.disabled&&!b.classList.contains('disabled')); if(on[0])on[0].setAttribute('data-st-undo','1');
        return {shown: all.length, usable: on.length, editor: Asc.editor.asc_getCanUndo()}}''')
    print(f'  UNDO BUTTON {v.who}: {seen}', flush=True)
    if not seen['shown']:
        raise Failure('no undo button found on the page', str(seen))
    if not seen['usable']:
        return {'grey': True}
    v.frame.click('[data-st-undo]', timeout=5000)
    v.rest(3)
    return {'pressed': True}


def act(v, step):
    """One person's step. 'skip': there is nothing it could be done to; else what the checks need to know."""
    kind, a = step[1], step[2:]
    js = v.js
    if kind in ('filter', 'date'):
        at = open_filter(v, a[0], a[1])
        if not at:
            return 'skip'
        said = js('([k,p])=>ST.choose(k,p)', ['text' if kind == 'filter' else a[2], a[2] if kind == 'filter' else [a[3]]])
        return {'filtered': (a[0], at, said)} if said and kind == 'filter' and said['chosen'] else 'skip' if not said else {}
    if kind in ('clearcol', 'sort'):
        if not open_filter(v, a[0], a[1]):
            return 'skip'
        js('()=>{const c=ST.config;Asc.editor.asc_clearFilterColumn(c.asc_getCellId(),c.asc_getDisplayName())}' if kind == 'clearcol' else
           '(d)=>{const c=ST.config;Asc.editor.asc_sortColFilter(Asc.c_oAscSortOptions[d],c.asc_getCellId(),c.asc_getDisplayName())}', *a[2:])
        return {}
    if kind == 'resize':
        v.page.set_viewport_size({'width': a[0], 'height': a[1]})
        return {}
    if kind == 'undobutton':
        return undo_button(v)
    if kind in ('undo', 'redo'):
        if not js("(k)=>{const e=Asc.editor,f=e['asc_getCan'+k];return !f||f.call(e)}", kind.capitalize()):      # the button is grey
            return 'skip'
        js('()=>{Asc.editor.asc_%s()}' % kind.capitalize())
        return {}
    if not v.sheet(a[0]):
        return 'skip'
    if kind == 'view':
        if a[1] and a[1] not in v.read()['views']:
            return 'skip'
        js('(n)=>{Asc.editor.asc_setActiveNamedSheetView(n)}', a[1] or None)
    elif kind == 'newview':                                                 # by hand, for the ground without our page
        js('()=>{Asc.editor.asc_addNamedSheetView(null,true)}')
        v.rest(1.5)
        return {'by hand': v.read()['view']}
    elif kind in ('clear', 'buttons', 'wide', 'rename', 'torange', 'totable', 'tablerow', 'tablecol', 'deltablerow'):
        at = v.find(a[0], a[1])
        if not at:
            return 'skip'
        # 'wide': the row of headings selected across the table and the cells beside it
        v.go(f'A{at[0]}:N{at[0]}' if kind == 'wide' else cell(at[0] + (0 if kind in ('totable', 'buttons') else a[2] if len(a) > 2 and kind in ('tablerow', 'deltablerow') else 2), at[1]))
        info = js('()=>ST.info()')
        if kind == 'clear':
            js('()=>{Asc.editor.asc_clearFilter()}')
        elif kind in ('buttons', 'wide'):                                          # as the button in the toolbar
            js('([t,f])=>{if(t||f)Asc.editor.asc_changeAutoFilter(t||undefined,Asc.c_oAscChangeFilterOptions.filter,!f);else Asc.editor.asc_addAutoFilter()}',
               [info['table'], info['buttons']])
        elif kind == 'totable':
            if info['table']:
                return 'skip'
            js('(s)=>{Asc.editor.asc_addAutoFilter(s)}', STYLE)
        elif not info['table']:
            return 'skip'
        elif kind == 'rename':
            js('([o,n])=>{Asc.editor.asc_changeDisplayNameTable(o,n)}', [info['table'], a[2]])
        elif kind == 'torange':
            js('(t)=>{Asc.editor.asc_convertTableToRange(t)}', info['table'])
        elif not js('''([t,k])=>{const e=Asc.editor,i=e.asc_getCellInfo().asc_getFormatTableInfo();        // grey in the menu: not possible
            if(!{tablerow:()=>i.asc_getIsInsertRowAbove(),tablecol:()=>i.asc_getIsInsertColumnLeft(),deltablerow:()=>i.asc_getIsDeleteRow()}[k]())return false;
            if(k==="deltablerow")e.asc_deleteCellsInTable(t,Asc.c_oAscDeleteOptions.DeleteRows);
            else e.asc_insertCellsInTable(t,Asc.c_oAscInsertOptions[k==="tablerow"?"InsertTableRowAbove":"InsertTableColLeft"]);return true}''', [info['table'], kind]):
            return 'skip'
    elif kind == 'newtable':
        v.go(a[1])
        js('([s,r])=>{const e=Asc.editor;e.asc_addAutoFilter(s,e.asc_getAddFormatTableOptions(r))}', [STYLE, a[1]])
    elif kind in ('insrow', 'delrow', 'inscol', 'delcol'):
        v.go(a[1])
        js('([f,o])=>{Asc.editor[f+"Cells"](Asc[f==="asc_insert"?"c_oAscInsertOptions":"c_oAscDeleteOptions"][o])}',
           ['asc_insert' if kind.startswith('ins') else 'asc_delete', ('Insert' if kind.startswith('ins') else 'Delete') + ('Rows' if kind.endswith('row') else 'Columns')])
    elif kind == 'copysheet':
        js('(n)=>{const e=Asc.editor;e.asc_copyWorksheet(e.asc_getActiveWorksheetIndex()+1,[n])}', a[1])
        v.rest(1)
    elif kind == 'addsheet':
        js('(n)=>{Asc.editor.asc_addWorksheet(n)}', a[1])
        v.rest(1)
    elif kind == 'delsheet':
        if js('()=>Asc.editor.asc_getWorksheetsCount()') < 3:
            return 'skip'
        js('()=>{Asc.editor.asc_deleteWorksheet()}')
        v.rest(1)
    elif kind == 'movesheet':
        js('(n)=>{Asc.editor.asc_moveWorksheet(n)}', a[1])
        v.rest(1)
    elif kind == 'fill':
        v.go(a[1])
        if a[2] == 'menu':
            js('()=>{Asc.editor.asc_FillCells(Asc.c_oAscFillType.fillDown)}')
        else:                                                               # the small square, pulled down with the mouse
            at, sheet = js('()=>{const c=Asc.editor.asc_getActiveCellCoord();return [c.asc_getX(),c.asc_getY(),c.asc_getWidth(),c.asc_getHeight()]}'), v.frame.locator('#ws-canvas-outer').bounding_box()
            x, y = sheet['x'] + at[0] + at[2] - 1, sheet['y'] + at[1] + at[3] - 1
            v.page.mouse.move(x, y)
            v.page.mouse.down()
            v.page.mouse.move(x, y + 25, steps=3)
            v.page.mouse.move(x, y + 70, steps=4)
            v.page.mouse.up()
    elif kind == 'type':
        v.go(a[1])
        lost, told_first = [], ''
        for turn in (1, 2):                                                 # a person whose text does not appear clicks and types again
            v.page.wait_for_timeout(300)
            at, sheet = js('()=>{const c=Asc.editor.asc_getActiveCellCoord();return [c.asc_getX(),c.asc_getY(),c.asc_getWidth(),c.asc_getHeight()]}'), v.frame.locator('#ws-canvas-outer').bounding_box()
            spot = [at[0] + at[2] / 2, at[1] + at[3] / 2]
            told = ['before the click ' + str(js(KEYS, spot))]
            v.page.mouse.click(sheet['x'] + spot[0], sheet['y'] + spot[1])
            v.page.wait_for_timeout(200)
            told.append('after the click  ' + str(js(KEYS, spot)))
            v.page.keyboard.type(a[2])
            told.append('after typing     ' + str(js(KEYS, spot)))
            v.page.keyboard.press('Enter')
            v.rest(1)
            told_first = told_first or told[0]
            if a[2] in marks(v.read()):
                break
            lost += [f'turn {turn}, {v.who} at {a[0]} {a[1]}', *told, 'after Enter      ' + str(js(KEYS, spot)), f'script errors    {v.errors[-3:]}, told {js("()=>ST.told")}']
        if lost:
            raise Failure('typed text did not arrive' + (', a message stood over the sheet' if "'says': ['" in told_first else ''), '\n'.join([*lost, 'a second click and typing ' + ('WORKS' if turn == 2 and a[2] in marks(v.read()) else 'does not work either')]))
        return {'typed': a[2]}
    else:
        raise ValueError(kind)
    return {}


def headings(seen):
    return {(name, text) for name, s in seen['sheets'].items() for text in s['cells'].values() if re.fullmatch(r'\w+ [a-d]', text)}


def marks(seen):
    return {m for s in seen['sheets'].values() for text in s['cells'].values() for m in MARK.findall(text)}


def differ(one, two):
    """Where two readings of the workbook differ, in words; empty when they agree. Row 1 is not read: its sums follow the person's own filter."""
    if list(one['sheets']) != list(two['sheets']):
        return f"sheets {list(one['sheets'])} / {list(two['sheets'])}"
    for name, s in one['sheets'].items():
        a, b = s['cells'], two['sheets'][name]['cells']
        wrong = [(k, a.get(k), b.get(k)) for k in {**a, **b} if a.get(k) != b.get(k)]
        if wrong:
            return f'{name}: {len(wrong)} cells, {sorted(wrong)[:3]}'
    return ''


def top(seen, wrong):
    """The first rows of the sheet a difference names, and every place a heading stands: what a person would look at."""
    cells = seen['sheets'][wrong.split(':')[0]]['cells'] if wrong.split(':')[0] in seen['sheets'] else {}
    return ' | '.join(' '.join(cells.get(f'{r},{c}', '-') for c in range(1, 8)) for r in range(2, 6)) + ' headings at ' + str({k: v for k, v in cells.items() if re.fullmatch(r'\w+ [a-d]', v)})


class Room:
    """Both people in the workbook, and the checks after each step."""

    def __init__(self, browser, views, shake=False):
        self.browser, self.views, self.shake, self.log, self.changed = browser, views, shake, stops(), False
        self.refused, self.done, self.apart = collections.Counter(), collections.Counter(), set()
        self.people, self.tell, self.by_hand, self.past = {}, False, set(), None
        a = self.enter('A', data=book(views), shake=shake)
        self.ident = a.ident
        if 'alone' not in views:
            self.enter('B', ident=self.ident)
        self.seen = self.agree(20)
        self.first = {name: s['hidden'] for name, s in self.seen['A']['sheets'].items()}
        self.clean()

    def clean(self):
        """Just opened: nobody has a private view, and every row is seen (OFFICE-16)."""
        for who, seen in self.seen.items() if CLEAN else ():
            if any(name.startswith(OWN) for name in seen['views']):
                raise Failure('a private view is there at the opening', f'{who}: {seen["views"]}')
            for name, s in seen['sheets'].items():
                if s['hidden'] != (self.first.get(name, []) if 'default' in self.views else []):
                    told = {w: {'in front': v['active'], 'view per sheet': {n: x['view'] for n, x in v['sheets'].items()}, 'hidden': {n: x['hidden'] for n, x in v['sheets'].items()}} for w, v in self.seen.items()}
                    for w, v in self.people.items():
                        v.sheet('List')
                        v.rest(6)
                        now = v.read()
                        told[w]['six seconds later, List in front'] = {'view': now['view'], 'views': now['views'], 'hidden': now['sheets']['List']['hidden']}
                    raise Failure('rows are hidden at the opening', f'{who}, {name}: {s["hidden"]} WHY ' + str(told))

    def strays(self):
        """A view with the editor's own name that stays: our page made it and lost it."""
        end = time.time() + 20
        while CLEAN:
            left = [(who, seen['active'], name) for who, seen in self.seen.items() for name in seen['views'] if MADE.fullmatch(name) and name not in self.by_hand and (name != 'View1' or seen['active'] == 'Main')]
            if not left:
                return
            if time.time() > end:
                raise Failure('a stray view', str(left))
            self.people['A'].rest(1)
            self.seen = self.agree()

    def enter(self, who, shake=False, **file):
        for attempt in (1, 2):
            try:
                self.people[who] = Person(self.browser, who=who, shake=shake, **file)
                self.stopped()
                return self.people[who]
            except Failure:
                raise
            except Exception:
                if stop := last_stop(self.log):
                    raise stop
                if attempt == 2:                                           # a slow runner now and then fails to load a page once
                    raise Failure('the file did not open', traceback.format_exc()[-700:])

    def stopped(self):
        if stop := last_stop(self.log):
            raise stop
        for who, v in self.people.items():
            if ERROR in v.window():
                raise Failure('STOP on the screen, nothing in the log', who)

    def told(self):
        """Refusals the editor put in words. A stop or a lost connection is a failure."""
        said = []
        for v in self.people.values():
            said += [text.strip()[:90]] if (text := v.box()) else []
            said += v.js('()=>ST.told.splice(0)')
        self.stopped()
        if 'DISCONNECTED' in said or 'EditingError' in said:
            raise Failure('a person can no longer edit', str(said))
        self.refused.update(said)
        return said

    def agree(self, wait=12):
        """Both screens hold the same cells, at the latest after some seconds."""
        end = time.time() + wait
        while True:
            seen = {who: v.read() for who, v in self.people.items()}
            wrong = differ(*seen.values()) if len(seen) == 2 else ''
            if not wrong:
                return seen
            if time.time() > end:
                self.stopped()
                raise Failure('the two screens differ', wrong)
            self.told()
            for v, wait_ in zip(self.people.values(), (.4, .1)):
                v.rest(wait_)

    def step(self, step):
        try:
            self._step(step)
        except Failure:
            raise
        except Exception:
            self.stopped()                                                 # an error inside the editor's own call: its stop is the news
            raise

    def _step(self, step):
        if step[0] == 'both':
            had, said = self.seen, [act(self.people[one[0]], one) for one in step[1:]]
            self.people['B'].rest(1)
            self.told()
            self.seen = self.agree(25)
            self.changed = True
            self.done.update(one[1] for one, s in zip(step[1:], said) if s != 'skip')
            return
        who, kind = step[:2]
        if kind == 'rows':
            return self.rows(step[2])
        if kind == 'look':                                                 # for a person who reads the log
            now = {w: v.read() for w, v in self.people.items()}
            print('\n'.join(f'  SCREEN {w} (view {now[w]["view"]!r}): {top(now[w], step[2] + ":")} there in {now[w]["sheets"][step[2]]["view"]!r}, hidden {now[w]["sheets"][step[2]]["hidden"]}' for w in now), flush=True)
            return
        if kind == 'leave':                                                # one goes and comes back, the other stays
            self.people.pop(who).page.close()
            self.enter(who, ident=self.ident)
            self.people = {w: self.people[w] for w in PEOPLE}
            now = self.agree(20)
            if lost := marks(self.seen[who]) - marks(now[who]):
                raise Failure('typed cells lost on coming back', str(lost))
            self.seen = now
        elif kind == 'reopen':
            here = list(self.people)
            self.save()
            for w in here:
                self.enter(w, ident=self.ident)
            now = self.agree(20)
            if wrong := differ(self.seen['A'], now['A']):
                raise Failure('the file opened again holds something else', wrong + '\nbefore: ' + top(self.seen['A'], wrong) + '\nafter:  ' + top(now['A'], wrong))
            self.seen, self.first = now, {**{n: [] for n in now['A']['sheets']}, **self.first}
            self.clean()
        else:
            v, other = self.people[who], 'B' if who == 'A' else 'A'
            got = act(v, step)
            if got == 'skip':                                              # Alt+Down on a heading without a button brings a message: a person answers it
                v.rest(.5)
                self.told()
                # The person may have come to another sheet for it, and our page opens the own view there: read again, or the next step is blamed (1 January 2027).
                had, self.seen = self.seen, self.agree()
                self.apart_from(who, other, kind, had, self.seen)
                return
            v.rest(.7)
            said, had = self.told(), self.seen
            if 'filtered' in got:
                self.took(v, *got['filtered'], said)
            if got.get('by hand'):
                self.by_hand.add(got['by hand'])
            now = self.agree()
            if got.get('pressed') and self.past and (wrong := differ(self.past, now[who])):
                raise Failure('undo did not take the step back', wrong + '\nbefore the step: ' + top(self.past, wrong) + '\nafter undo:      ' + top(now[who], wrong))
            self.past = had[who]
            if 'typed' in got and got['typed'] not in marks(now[who]) and not said:
                raise Failure('a typed cell is not there', got['typed'])
            if kind in KEEPS and (lost := marks(had[who]) - marks(now[who])):
                raise Failure(f'cells lost by {kind}', str(lost))
            if kind in KEEPS and (lost := {h for h in headings(had[who]) - headings(now[who]) if h[0] in now[who]['sheets']}):
                raise Failure(f'headings gone after {kind}', f'{sorted(lost)}\n' + '\n'.join(f'{w}: {top(now[w], sorted(lost)[0][0] + ":")}' for w in PEOPLE))
            if kind in PRIVATE:
                self.apart_from(who, other, kind, had, now)
            if 'filtered' in got and not said and not now[who]['view']:
                raise Failure('a filter landed in Default', f'{who} on {now[who]["active"]}, views {now[who]["views"]}')
            for name, one in now[who]['sheets'].items():
                two = now.get(other, now[who])['sheets'].get(name, one)
                if one['view'] and one['view'] == two['view'] and one['hidden'] != two['hidden']:
                    # Who comes into a view later gets the rows its filter gives; a row put in empty before still shows for who was there, until the filter is given again.
                    late = sorted(set(one['hidden']) - set(two['hidden']))
                    if kind == 'view' and not set(two['hidden']) - set(one['hidden']) and not any(one['cells'].get(f'{r},{c}', '').strip() for r in late for c in range(1, 7)):
                        print(f'      NOTE {who} comes into {name}, {one["view"]}: the empty rows {late} show for {other} only', flush=True)
                        self.apart.add((name, one['view']))
                    if (name, one['view']) in self.apart:
                        continue
                    self.rows(name)
                    raise Failure('the same view shows two people other rows', f'{name}, {one["view"]}: {one["hidden"]} / {two["hidden"]}')
            self.seen, self.changed = now, not got.get('pressed') and (self.changed or kind != 'resize')      # all taken back: nothing to save
            if kind in ('filter', 'clear', 'copysheet', 'movesheet', 'delsheet', 'addsheet'):
                self.strays()
        self.told()
        self.done[kind] += 1

    def apart_from(self, who, other, kind, had, now):
        """What one person did for themselves leaves the other's rows alone."""
        for name in had[other]['sheets'] if other in now and other in had else ():
            if name not in now[other]['sheets'] or name not in had[who]['sheets']:
                continue
            was, own = ([x[w]['sheets'][name]['view'] for w in (who, other)] for x in (had, now))      # two people in one view share its rows
            if any(one == two and (one or PLAIN) for one, two in (was, own)) or PLAIN and not all(own):
                continue
            before, after = (x[other]['sheets'][name]['hidden'] for x in (had, now))
            if before != after:
                raise Failure(f"one person's {kind} changed the other's rows", f'{name}: {before} -> {after}; views there {own[0]!r} and {own[1]!r}, before {was[0]!r} and {was[1]!r}')

    def rows(self, name):
        """Every row of a sheet as both have it, for a person who reads the log: x is hidden."""
        now = {w: v.read()['sheets'].get(name) for w, v in self.people.items()}
        print('  ROWS', name, {w: s and s['view'] for w, s in now.items()})
        for r in range(2, 62):
            line = [('x' if r in s['hidden'] else '.') + ' ' + ' '.join(s['cells'].get(f'{r},{c}', '-') for c in range(1, 7)) for s in now.values() if s]
            if any(re.search(r'\w', x[1:]) for x in line):
                print(f'  {r:3} ' + '   |   '.join([line[0]] + ([x if x[1:] != line[0][1:] else x[0] for x in line[1:]])), flush=True)

    def took(self, v, sheet, at, said, refused):
        """The filter works: no row with a value that was left out is seen. The first one on a sheet waits for the own view."""
        end = time.time() + 26
        left = set(said['other']) - set(said['chosen'])
        while True:
            s = v.read()['sheets'].get(sheet)
            ends = next((r for r in range(at[0] + 1, 71) if s and not any(s['cells'].get(f'{r},{c}') for c in range(1, 8))), 71)     # an empty row ends a range
            if s:                                                          # a range or table set over the whole row ends where a table stands beside it
                ends = min([ends, *(int(k.split(',')[0]) for k, x in s['cells'].items() if int(k.split(',')[1]) > 7 and re.fullmatch(r'Column\d+', x) and int(k.split(',')[0]) > at[0])])
            wrong = [r for r in range(at[0] + 1, ends) if s and s['cells'].get(f'{r},{at[1]}') in left and r not in s['hidden']]
            if not wrong or refused:
                return
            if time.time() > end:
                raise Failure('a filter did not take', f'rows still seen {wrong[:9]}, chosen {said["chosen"][:4]}')
            v.rest(.5)
            refused = self.told()

    def save(self):
        """Both leave; the server saves; the file holds what both saw."""
        import openpyxl
        had = len(SAVES.get(self.ident, []))
        for v in self.people.values():
            v.page.close()
        self.people, end = {}, time.time() + 90
        while time.time() < end and len(SAVES.get(self.ident, [])) == had and not last_stop(self.log):
            time.sleep(1)
        time.sleep(1)
        self.stopped()
        if len(SAVES.get(self.ident, [])) == had:
            if self.changed:
                raise Failure('the file was not saved', converter())
            return
        self.changed = False
        try:
            b = openpyxl.load_workbook(io.BytesIO(FILES[self.ident]))
        except Exception as error:
            raise Failure('the saved file does not open', repr(error)[:400])
        refused, untidy = faults_in(FILES[self.ident])
        if refused:
            raise Failure('Excel refuses the saved file', refused[:900])
        if untidy:
            raise Failure('the saved file is not as it should be (Excel opens it)', untidy[:900])
        if self.tell:
            for s in b:
                rows = ' | '.join(' '.join(str(s.cell(r, c).value) for c in range(1, 8)) for r in range(2, 6))
                print(f'  FILE {s.title}: {rows} tables {[(t.name, t.ref, t.headerRowCount, [c.name for c in t.tableColumns], [(c.colId, c.filters and c.filters.filter) for c in (t.autoFilter.filterColumn if t.autoFilter else [])]) for t in s.tables.values()]}, range {s.auto_filter.ref} {[(c.colId, c.filters and c.filters.filter) for c in s.auto_filter.filterColumn]}', flush=True)
            z = zipfile.ZipFile(io.BytesIO(FILES[self.ident]))
            for part in z.namelist():
                if re.search(r'namedSheetViews/|tables/', part):
                    print(f'  FILE {part}: ' + re.sub(r'(id|filterId|xmlns(:\w+)?|xr:uid)="[^"]*" ?', '', z.read(part).decode())[:1500], flush=True)
        self.stored(b)
        seen = self.seen['A']['sheets']
        if b.sheetnames != list(seen):
            raise Failure('the saved file has other sheets', f'{b.sheetnames} / {list(seen)}')
        for name in b.sheetnames:
            held = {f'{c.row},{c.column}': c.value for row in b[name].iter_rows(2, 70, 1, 18) for c in row if isinstance(c.value, str) and not c.value.startswith('=')}
            shown = {k: x for k, x in seen[name]['cells'].items() if not re.fullmatch(r'[-\d.,E+]+|TRUE|FALSE|#.*', x)}
            wrong = [(k, held.get(k), shown.get(k)) for k in {**held, **shown} if held.get(k) != shown.get(k)]
            if wrong and self.tell:
                print(f'  FILE AND SCREEN DIFFER, {name}: {sorted(wrong)[:9]}', flush=True)
            elif wrong:
                raise Failure('the saved file holds something else', f'{name}: {len(wrong)} cells, {sorted(wrong)[:3]}')

    def stored(self, b):
        """The filters in the file: words are words (OFFICE-17), and none of ours is in Default."""
        if not CLEAN:
            return
        z = zipfile.ZipFile(io.BytesIO(FILES[self.ident]))
        for part in z.namelist():
            text = z.read(part).decode('utf-8', 'replace') if re.search(r'namedSheetViews/|tables/|worksheets/sheet', part) else ''
            if re.search(r'<(?:\w+:)?filter val="0"', text):               # no cell of ours is 0
                raise Failure('the words of a filter are saved as 0', part)
            if 'namedSheetViews/' in part and (left := {n for n in re.findall(r'<namedSheetView [^>]*?name="([^"]*)"', text) if MADE.fullmatch(n)} - {'View1'} - self.by_hand):
                raise Failure('a stray view', f'in the saved file: {left}')
        for s in b if 'default' not in self.views else ():
            columns = [c for f in (s.auto_filter, *(t.autoFilter for t in s.tables.values())) if f for c in f.filterColumn]
            if real := [c for c in columns if c.filters or c.customFilters or c.dynamicFilter or c.top10 or c.colorFilter]:         # the rest only hide a button
                raise Failure('a filter landed in Default', f'{s.title}, in the saved file: ' + '; '.join(re.sub(r'\s+', ' ', repr(c))[-500:] for c in real[:2]))


def converter():
    return subprocess.run(['docker', 'exec', 'editor', 'sh', '-c', 'grep -hE "ERROR|TypeError" /var/log/onlyoffice/documentserver/converter/out.log | tail -3 | cut -c1-600'],
                          capture_output=True, text=True, encoding='utf-8', errors='replace').stdout


def play(browser, spec):
    """Plays a list of steps. (failure or None, how many steps were made, the room)"""
    made, room = 0, None
    try:
        room = Room(browser, spec['views'], spec.get('shake', False))
        room.tell = spec.get('tell', False)
        for step in spec['steps'] + [['A', 'reopen']]:
            made += 1
            try:
                room.step(step)
            except Failure as failure:
                if not room.tell or not room.people or failure.kind.startswith('STOP'):
                    raise
                print(f'  AFTER {step}: {failure.kind}: {failure.more}', flush=True)        # told, and on with the list
                room.seen = {w: v.read() for w, v in room.people.items()}
        return None, made, room
    except Failure as failure:
        return failure, made, room
    except Exception:
        return Failure('the trial itself broke', traceback.format_exc()[-900:]), made, room
    finally:
        for context in list(browser.contexts):
            context.close()


# ---- at random --------------------------------------------------------------------------------------------------------------

class Dice:
    def __init__(self, seed):
        self.r, self.count, self.queue = random.Random(seed), 0, []
        self.views = [self.r.choice(('none', 'whole', 'range', 'empty', 'sort', 'no view')) for _ in range(3)] + ['crowd'] * (CLEAN and self.r.random() < .2) + ['spelled'] * (self.r.random() < .15)

    def next(self, seen):
        if self.queue:
            return self.queue.pop(0)
        r = self.r
        if r.random() < .2:                                                # both at the same moment
            one = self.one(seen, 'A')
            two = self.one(seen, 'B')
            if not {one[1], two[1]} & {'leave', 'reopen'}:
                return ['both', one, two]
        return self.one(seen, r.choice(PEOPLE))

    def heading(self, seen, columns):
        """A heading that is there now: (sheet, text)."""
        found = [(name, text) for name, s in seen['sheets'].items() for text in s['cells'].values() if re.fullmatch(r'(%s) [a-d]' % '|'.join(columns), text)]
        return self.r.choice(sorted(found)) if found else ('Work', 'Name a')

    def one(self, seen, who):
        r = self.r
        kind = r.choices(*zip(*{'filter': 20, 'date': 7, 'clearcol': 6, 'clear': 6, 'sort': 4, 'buttons': 6, 'wide': 3, 'insrow': 4, 'delrow': 3, 'inscol': 4, 'delcol': 3,
                                'tablerow': 3, 'tablecol': 3, 'deltablerow': 2, 'rename': 4, 'torange': 3, 'totable': 4, 'newtable': 2, 'copysheet': 2, 'addsheet': 1, 'delsheet': 1,
                                'movesheet': 2, 'undo': 8, 'redo': 3, 'fill': 5, 'type': 12, 'resize': 4, 'view': 5, 'leave': 1.5, 'reopen': 1}.items()))[0]
        sheets = list(seen['sheets'])
        sheet = r.choice([s for s in sheets if s != 'Main'] or sheets)
        sheet_, head = self.heading(seen, TEXT_COLUMNS)
        self.count += 1
        if kind == 'filter':
            return [who, kind, sheet_, head, [r.randrange(9) for _ in range(r.choice((1, 2)))]]
        if kind == 'date':
            return [who, kind, *self.heading(seen, ['Date']), r.choice(('month', 'day')), r.randrange(30)]
        if kind == 'sort':
            return [who, kind, sheet_, head, r.choice(('Ascending', 'Descending'))]
        if kind == 'buttons' and r.random() < .6:                          # off, on, and a filter by somebody
            self.queue = [[who, r.choice(('buttons', 'wide')), sheet_, head], [r.choice(PEOPLE), 'filter', sheet_, head, [r.randrange(9)]]]
        if kind == 'rename':
            return [who, kind, sheet_, head, 'New%d' % self.count]
        if kind in ('clearcol', 'clear', 'buttons', 'wide', 'tablerow', 'tablecol', 'deltablerow', 'torange', 'totable'):
            return [who, kind, sheet_, head]
        if kind in ('insrow', 'delrow'):
            row = r.randrange(3, 56)
            return [who, kind, sheet, f'A{row}:B{row + r.randrange(2)}']
        if kind in ('inscol', 'delcol'):
            return [who, kind, sheet, r.choice('ABCDEFG') + '5']
        if kind == 'newtable':
            row = r.randrange(5, 50)
            return [who, kind, sheet, f'L{row}:N{row + 3}']
        if kind == 'copysheet':
            return [who, kind, sheet, 'Copy%d' % self.count] if len(sheets) < 5 else [who, 'delsheet', sheet]
        if kind == 'addsheet':
            return [who, kind, sheet, 'Sheet%d' % self.count] if len(sheets) < 5 else [who, 'delsheet', sheet]
        if kind == 'movesheet':
            return [who, kind, sheet, r.randrange(len(sheets) + 1)]
        if kind == 'fill':
            row = r.randrange(4, 26)
            return [who, kind, sheet, f'E{row}:E{row + 3}', 'menu'] if r.random() < .5 else [who, kind, sheet, f'E{r.randrange(3, 14)}', 'mouse']
        if kind == 'type':
            return [who, kind, r.choice(sheets), r.choice('AFFHJKKM') + str(r.randrange(4, 60)), 'q%s%04dz' % (who, self.count)]
        if kind == 'resize':
            return [who, kind, r.randrange(700, 1900), r.randrange(450, 1100)]
        if kind == 'view':
            return [who, kind, sheet, r.choice(['', 'Private - ' + who, 'Private - A', 'Private - B', 'View1'])]
        return [who, kind] + ([sheet] if kind == 'delsheet' else [])


def shorter(browser, spec, kind, until):
    """The shortest list found in the time that fails the same way; None when it never did again."""
    steps, best = spec['steps'], None

    def fails(some):
        if time.time() > until:
            return None
        failure, made, _ = play(browser, {**spec, 'steps': some})
        return some[:made] if failure and failure.kind == kind else None
    for size in (1, 2, 4, 8, 16, 32, len(steps)):                          # most failures need only the last steps
        if best := fails(steps[-size:]):
            break
        if size >= len(steps):
            return None
    part = max(1, len(best or []) // 2)
    while best and time.time() < until:
        for start in range(0, len(best), part):
            some = best[:start] + best[start + part:]
            if some and (got := fails(some)):
                best = got
                break
        else:
            if part == 1:
                break
            part //= 2
    return best


def at_random(browser, seed, minutes):
    end, number, found, total = time.time() + minutes * 60, 0, {}, collections.Counter()
    refused = collections.Counter()
    while time.time() < end - 60:
        number += 1
        dice, steps, room = Dice(f'{seed}/{number}'), [], None
        spec = {'views': dice.views, 'shake': number % 2 == 0, 'steps': steps}
        failure = None
        try:
            room = Room(browser, spec['views'], spec['shake'])
            while len(steps) < (150 if number % 2 else 70) and time.time() < end - 45:
                steps.append(dice.next(room.seen['A']))
                room.step(steps[-1])
            room.step(['A', 'reopen'])
        except Failure as said:
            failure = said
        except Exception:
            failure = Failure('the trial itself broke', traceback.format_exc()[-900:])
        if failure and room:
            for who, v in room.people.items():
                try:
                    v.picture(f'random-{seed}-{number}-{who}')
                except Exception:
                    pass
        for context in list(browser.contexts):
            context.close()
        if room:
            total.update(room.done)
            refused.update(room.refused)
        print(f'round {seed}/{number}: {len(steps)} steps, ' + (f'FAILED: {failure.kind}' if failure else 'all right'), flush=True)
        if not failure:
            continue
        known = found.setdefault(failure.kind, {'times': 0, 'more': failure.more, 'spec': spec, 'again': None})
        known['times'] += 1
        if known['times'] == 1:
            print('      ' + failure.more.replace('\\n', '\n      ')[:1800], flush=True)
            best = shorter(browser, spec, failure.kind, min(end - 20, time.time() + 400)) if steps else []
            if best is not None:
                known.update(again=True, spec={**spec, 'steps': best})
            print(f'      {"shortest list found" if best is not None else "not repeated in the time; the whole list"} ({len(known["spec"]["steps"])} steps):\n      '
                  + json.dumps(known['spec']), flush=True)
    print('STEPS MADE', sum(total.values()), dict(total))
    print('REFUSED BY THE EDITOR', dict(refused))
    for kind, one in found.items():
        print(f'FOUND {one["times"]}x {"" if one["again"] else "(not repeated) "}{kind}\n      play: ' + json.dumps(one['spec']))
    print('RESULT random', seed, f'{len(found)} kinds of fault' if found else 'all right')
    return 1 if found else 0


# ---- the kinds met before -----------------------------------------------------------------------------------------------------

NAME, PLACE, DAY = ['Work', 'Name a'], ['Work', 'Place a'], ['Work', 'Date a']
FIXED = {
    'back on a sheet with the own filter, by a step that cannot be done': (['no view', 'no view', 'range'], [
        ['B', 'date', 'List', 'Date d', 'day', 28], ['B', 'view', 'List', 'View1'], ['B', 'type', 'Work', 'H14', 'qB0001z'], ['B', 'date', 'List', 'Nothing d', 'day', 1],
        ['A', 'resize', 1067, 863]]),
    'filter buttons off and on again, then filters': (['whole', 'whole', 'whole'], [
        ['A', 'filter', *NAME, [0, 2]], ['A', 'clear', *NAME], ['A', 'buttons', *NAME], ['A', 'buttons', *NAME], ['A', 'filter', *NAME, [1]], ['B', 'filter', *PLACE, [1]]]),
    'filter buttons off, then on with a selection wider than the table': (['whole', 'whole', 'whole'], [
        ['A', 'buttons', *NAME], ['A', 'wide', *NAME], ['A', 'filter', *NAME, [0]], ['B', 'view', 'Work', 'View1'], ['B', 'filter', *PLACE, [1]],
        ['A', 'view', 'Work', 'View1'], ['A', 'filter', *NAME, [1]]]),
    'more than twenty views on the sheet': (['whole', 'none', 'none', 'crowd'], [
        ['A', 'filter', *NAME, [0]], ['B', 'filter', *PLACE, [1]], ['A', 'view', 'Work', ''], ['A', 'filter', *PLACE, [2]]]),
    'sheets added, moved and copied, a filter on each': (['none', 'none', 'none'], [
        ['A', 'filter', *NAME, [0]], ['B', 'addsheet', 'Work', 'New1'], ['A', 'filter', 'List', 'Name d', [0]], ['A', 'movesheet', 'List', 0], ['A', 'filter', 'List', 'Place d', [1]],
        ['B', 'movesheet', 'Work', 0], ['B', 'filter', *NAME, [1]], ['A', 'copysheet', 'Work', 'Copy1'], ['A', 'filter', 'Copy1', 'Name a', [2]], ['A', 'filter', *PLACE, [1]]]),
    'a view made while a colleague\'s view is filtered by words': (['no view', 'no view', 'no view'], [
        ['A', 'filter', *NAME, [0, 1]], ['B', 'view', 'Work', 'Private - A'], ['B', 'filter', *PLACE, [1]], ['A', 'leave'], ['A', 'view', 'Work', 'Private - B'],
        ['B', 'leave'], ['B', 'view', 'Work', 'Private - A']]),
    'a view made while Default is filtered by words': (['no view', 'no view', 'no view', 'default'], [
        ['A', 'filter', *PLACE, [1]], ['B', 'leave'], ['B', 'view', 'Work', 'Private - A'], ['A', 'reopen']]),
    'a table sorted, the file opened again': (['none', 'none', 'none'], [
        ['A', 'sort', *PLACE, 'Ascending'], ['A', 'reopen'], ['B', 'sort', *NAME, 'Descending'], ['B', 'sort', 'List', 'Name c', 'Ascending']]),
    'a table sorted whose file spells out that it has headings': (['none', 'none', 'none', 'spelled'], [
        ['A', 'sort', *PLACE, 'Ascending'], ['A', 'filter', *NAME, [0]], ['A', 'reopen'], ['B', 'sort', *NAME, 'Descending']]),
    'a sort taken back with the undo button, one person alone': (['none', 'none', 'none', 'alone'], [['A', 'sort', *PLACE, 'Ascending'], ['A', 'undobutton']]),
    'a sort taken back with the undo button, two people': (['none', 'none', 'none'], [['A', 'sort', *PLACE, 'Ascending'], ['A', 'undobutton']]),
    'a typed cell taken back with the undo button, two people': (['none', 'none', 'none'], [['A', 'type', 'Work', 'K9', 'qB0002z'], ['A', 'undobutton']]),
    'a filter, the buttons off and on by the colleague, and the colleague\'s filter': (['none', 'none', 'none'], [
        ['A', 'filter', 'Work', 'Note a', [1, 0]], ['B', 'buttons', *PLACE], ['B', 'wide', *PLACE], ['B', 'filter', *PLACE, [3]]]),
    'views made by hand, a filter in each': (['none', 'none', 'none'], [
        ['A', 'newview', 'Work'], ['B', 'newview', 'Work'], ['A', 'filter', *NAME, [0]], ['B', 'filter', *PLACE, [1]]]),
    'a row put in while a colleague looks into the same view': (['none', 'none', 'none'], [
        ['A', 'filter', 'List', 'Note c', [0]], ['B', 'view', 'List', 'Private - A'], ['A', 'insrow', 'List', 'A25:B25']]),
    'a table row deleted by a colleague, then both in the view (OFFICE-22)': (['none', 'no view', 'none'], [
        ['B', 'filter', *NAME, [1]], ['A', 'deltablerow', *NAME, 7], ['A', 'view', 'Work', 'Private - B']]),
    'table rows added and deleted, both in the view (OFFICE-22)': (['none', 'no view', 'none'], [
        ['B', 'filter', *NAME, [1]], ['A', 'view', 'Work', 'Private - B'], ['B', 'deltablerow', *NAME, 7], ['A', 'tablerow', *NAME, 5], ['A', 'deltablerow', *NAME, 9],
        ['B', 'clearcol', *NAME]]),
    'a filter and a table row deleted at the same moment (OFFICE-22)': (['none', 'no view', 'none'], [
        ['B', 'filter', *NAME, [1]], ['both', ['A', 'filter', *PLACE, [1]], ['B', 'deltablerow', *NAME, 7]], ['A', 'view', 'Work', 'Private - B']]),
    'a table renamed, then a colleague opens the view': (['none', 'none', 'none'], [
        ['A', 'filter', *NAME, [0]], ['A', 'rename', *NAME, 'New1'], ['B', 'view', 'Work', 'Private - A']]),
    'the stored views do not know the table': (['none', 'range', 'none'], [['A', 'filter', *NAME, [0]], ['B', 'filter', *NAME, [1]]]),
    'a column put in and deleted while a view lacks the table': (['none', 'none', 'none'], [
        ['A', 'inscol', 'Work', 'C5'], ['B', 'delcol', 'Work', 'C5'], ['B', 'tablecol', *NAME], ['A', 'filter', *NAME, [0]]]),
    'a row put in and deleted while a view lacks the table': (['none', 'range', 'none'], [
        ['A', 'insrow', 'Work', 'A9:B9'], ['A', 'filter', *NAME, [0]], ['B', 'delrow', 'Work', 'A9:B9'], ['B', 'tablerow', *NAME]]),
    'a stored column filter with nothing inside': (['empty', 'empty', 'empty'], [
        ['A', 'filter', *PLACE, [1]], ['A', 'clearcol', *PLACE], ['B', 'filter', *NAME, [1]], ['B', 'view', 'Work', 'View1'], ['B', 'inscol', 'Work', 'B5'], ['A', 'sort', *NAME, 'Ascending']]),
    'a column filter cleared, taken back and made again': (['whole', 'whole', 'none'], [
        ['A', 'filter', *NAME, [0]], ['A', 'filter', *PLACE, [0]], ['A', 'clearcol', *NAME], ['A', 'undo'], ['A', 'undo'], ['A', 'redo'], ['A', 'clearcol', *PLACE],
        ['B', 'inscol', 'Work', 'B5'], ['A', 'filter', *NAME, [1]]]),
    'a filter by date, saved and opened again': (['whole', 'none', 'none'], [
        ['A', 'date', *DAY, 'month', 3], ['B', 'date', *DAY, 'day', 5], ['B', 'type', 'Work', 'K9', 'qB0001z'], ['A', 'reopen'], ['A', 'date', *DAY, 'day', 1]]),
    'a table renamed, made a range and a table again': (['whole', 'whole', 'sort'], [
        ['A', 'filter', *NAME, [0]], ['A', 'rename', *NAME, 'New1'], ['B', 'filter', *NAME, [0]], ['A', 'torange', *NAME], ['A', 'totable', *NAME], ['B', 'filter', *NAME, [1]], ['A', 'filter', *PLACE, [1]]]),
    'the small square pulled down with a filter on': (['whole', 'whole', 'none'], [
        ['A', 'filter', *NAME, [0]], ['A', 'fill', 'Work', 'E5', 'mouse'], ['B', 'fill', 'Work', 'E8:E12', 'menu'], ['B', 'fill', 'Work', 'E4', 'mouse']]),
    'a sheet copied with filters on, and deleted': (['whole', 'none', 'none'], [
        ['A', 'filter', *NAME, [0]], ['A', 'copysheet', 'Work', 'Copy1'], ['A', 'filter', 'Copy1', 'Name a', [1]], ['B', 'delsheet', 'Work'], ['B', 'filter', 'Copy1', 'Name a', [0]]]),
}
# ONLYOFFICE's own, the same on their untouched editor (10.0.0 build 169, 30 December 2026). When an update changes it, the case fails and says so.
KNOWN = {}
assert KNOWN.keys() <= FIXED.keys()
SHAKEN = [{'views': ['whole', 'whole', 'whole'], 'steps': [], 'shake': True}] * 4


def fixed(browser):
    failed = []
    for name, spec in [*((n, {'views': views, 'steps': steps}) for n, (views, steps) in FIXED.items()), *(('the window pulled about while the file loads', s) for s in SHAKEN)]:
        failure, made, room = play(browser, spec)
        missed = room and [s[1] for s in spec['steps'] if s[0] != 'both' and s[1] not in ('undo', 'redo') and not room.done[s[1]]]
        if not failure and missed:                                         # a script that does nothing proves nothing
            failure = Failure('steps that found nothing to do', str(missed))
        known = failure and failure.kind == KNOWN.get(name)
        if name in KNOWN and not failure:
            failure = Failure('a known fault is gone', 'the editor now does this right: take the case off the known list')
        print(('ok    ' if not failure else 'KNOWN ' if known else 'WRONG ') + name + ('' if not failure else f'\n      step {made} of {len(spec["steps"])}: {failure.kind}\n      ' + failure.more.replace('\\n', '\n      ')[:1500]), flush=True)
        if room and room.refused:
            print('      the editor said', dict(room.refused))
        if failure and not known:
            failed.append(f'{name}: {failure.kind}')
    print('RESULT fixed', '\n  wrong: '.join(['', *failed]) if failed else 'all right')
    return 1 if failed else 0


HIDES = ['A', 'filter', 'List', 'Note c', [0]]                              # shows rows 5, 8, 11, ...; 9 and 10 are hidden
WORD = ['B', 'type', 'List', 'K43', 'qB0001z']
SHIFT = {
    'rows deleted without a filter, then the colleague types': [['A', 'delrow', 'List', 'A9:B10'], WORD],
    'all chosen rows hidden, then the colleague types': [HIDES, ['A', 'delrow', 'List', 'A9:B10'], WORD],
    'some chosen rows hidden, then the colleague types': [HIDES, ['A', 'delrow', 'List', 'A8:B11'], WORD],
    'some chosen rows hidden, the colleague types meanwhile': [HIDES, ['both', ['A', 'delrow', 'List', 'A8:B11'], WORD]],
}


def shift(browser):
    failed = []
    for name, steps in SHIFT.items():
        failure, made, room = play(browser, {'views': ['none', 'none', 'none'], 'steps': steps})
        print(('WRONG ' if failure else 'ok    ') + name + (f'\n      step {made} of {len(steps)}: {failure.kind}\n      {failure.more[:900]}' if failure else '')
              + f'\n      done {dict(room.done) if room else None}, the editor said {dict(room.refused) if room else None}', flush=True)
        if failure:
            failed.append(name)
    print('RESULT shift', 'wrong: ' + '; '.join(failed) if failed else 'all right')
    return 1 if failed else 0


def main(which, *more):
    from playwright.sync_api import sync_playwright
    OUT.mkdir(exist_ok=True)
    threading.Thread(target=ThreadingHTTPServer(('0.0.0.0', 9000), Host).serve_forever, daemon=True).start()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        if which == 'fixed':
            return fixed(browser)
        if which == 'shift':
            return shift(browser)
        if which == 'random':
            return at_random(browser, more[0], float(more[1]))
        given, failed = json.loads(more[0]), 0
        for spec in given if isinstance(given, list) else [given]:
            failure, made, room = play(browser, spec)
            failed += bool(failure)
            print('PLAYED', json.dumps(spec), dict(room.done) if room else '', dict(room.refused) if room else '')
            if failure and spec.get('shorten'):                             # minutes to look for the fewest steps that fail the same way
                print('BEFORE SHORTENING', made, failure.kind, flush=True)
                best = shorter(browser, {**spec, 'steps': spec['steps'][:made]}, failure.kind, time.time() + 60 * spec['shorten'])
                print('SHORTEST', best and len(best), json.dumps({**spec, 'steps': best}), flush=True)
                if best:
                    failure, made, room = play(browser, {**spec, 'steps': best})
                    failure = failure or Failure('the shortest list passed this time')
            print('RESULT play', f'step {made}: {failure.kind}\n      ' + failure.more.replace('\n', '\n      ') if failure else 'all right', flush=True)
        return 1 if failed else 0


if __name__ == '__main__':
    assert filter_trial.HOST and len(sys.argv) > 1, __doc__
    sys.exit(main(*sys.argv[1:]))
