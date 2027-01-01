#!/usr/bin/env python3
"""Where does the time go when many separate table rows are deleted at once (P61, OFFICE-23)? Made-up workbooks, a throwaway editor on this machine.

    pace_trial.py MAPS KIND/COMMAND/BLOCKS[/profile|/undo|/alone[/profile]] ...     MAPS: the folder with the source maps of the build, or -
        KIND own (a formula beside each record, =A2*2), next (from the record under it), table (none),
        rules (as own, and ten coloured rules over the table; rules1, rules30: so many), inside (a column of the table, =A2*2), named (the same by the table's own words), sums (ten sums over the table); COMMAND row, entire,
        or put (with undo or alone only): a macro puts a whole row in above every second record, all one step; the editor's own command puts in one block at a time
        undo: with two people, then A takes it back; alone: one person, the step, Undo, Redo
        stand/SECONDS[/word] instead of all that (word: B has just put in a word that is not sent yet, as on a computer that goes to sleep): B's page stands still so long while A types a word; does B get it, is B still connected, and what comes of the next words of both? Only told, never red
    With undo or alone it ends red when a page does not show a step within 20 s, an Undo is refused, or a cell, a formula or a hidden row is not as before after the Undo, at A or at B.
"""
import bisect
import collections
import io
import json
import os
import re
import sys
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

import openpyxl
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import PatternFill
from openpyxl.worksheet.table import Table

import follow_trial as t

DIGIT = {c: n for n, c in enumerate('ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/')}


class Map:
    """A source map: from a place in the built script to a line of the source."""
    def __init__(self, path):
        data = json.loads(path.read_text(encoding='utf-8'))
        self.files, self.text, self.lines = data['sources'], [(c or '').split('\n') for c in data['sourcesContent']], []
        file = line = column = 0
        for part in data['mappings'].split(';'):
            at, row = 0, []
            for piece in part.split(',') if part else ():
                numbers, value, shift = [], 0, 0
                for c in piece:
                    d = DIGIT[c]
                    value += (d & 31) << shift
                    if d & 32:
                        shift += 5
                    else:
                        numbers.append(-(value >> 1) if value & 1 else value >> 1)
                        value = shift = 0
                at += numbers[0]
                if len(numbers) > 3:
                    file, line, column = file + numbers[1], line + numbers[2], column + numbers[3]
                    row.append((at, file, line))
            self.lines.append(row)

    def find(self, line, column):
        row = self.lines[line] if 0 <= line < len(self.lines) else []
        n = bisect.bisect_right(row, (column, 1 << 40, 0)) - 1
        if n < 0:
            return '?'
        _, file, at = row[n]
        said = re.sub(r'\s+', ' ', self.text[file][at]).strip()
        return f"{self.files[file].split('/')[-1]}:{at + 1} {said[:80]}"


def spent(profile, maps, who):
    """Own time and time with everything called from it, by function of the source."""
    nodes = {n['id']: n for n in profile['nodes']}
    mine = collections.Counter()
    for node, us in zip(profile['samples'], profile['timeDeltas']):
        mine[node] += us
    names = {}
    for key, n in nodes.items():
        f = n['callFrame']
        script = f['url'].split('/')[-1].split('?')[0]
        names[key] = maps[script].find(f['lineNumber'], f['columnNumber']) if script in maps else f"{f['functionName'] or '-'} {script}"
    parent = {c: n['id'] for n in profile['nodes'] for c in n.get('children', ())}
    own, whole = collections.Counter(), collections.Counter()
    for key, us in mine.items():
        own[names[key]] += us
        seen, at = set(), key
        while at is not None:
            if names[at] not in seen:
                seen.add(names[at])
                whole[names[at]] += us
            at = parent.get(at)
    for title, table, count in (('own time', own, 30), ('with all it calls', whole, 70)):
        print(f'    {who}, {title}, ms:', flush=True)
        for name, us in table.most_common(count):
            if us > 20000:
                print(f'      {us / 1000:8.0f}  {name}')


def book(kind, rows=5000):
    if kind.startswith('rules'):
        t.book('own', rows=rows)
        b = openpyxl.load_workbook(io.BytesIO(t.FILE['data']))
        for n in range(int(kind[5:] or 10)):
            b.worksheets[0].conditional_formatting.add(f'A{n + 2}:C{rows + 1}', FormulaRule(formula=[f'$A{n + 2}={n * 7}'], fill=PatternFill('solid', bgColor='FFFF00')))
        out = io.BytesIO()
        b.save(out)
        t.FILE.update(data=out.getvalue(), version=t.FILE['version'] + 1)
        return
    if kind not in ('inside', 'named', 'sums'):
        return t.book(kind, rows=rows)
    b = openpyxl.Workbook()
    s = b.active
    for n in range(rows + 1):
        s.append([n, 'name%d' % n, 'xy'[n % 2]] if n else ['No', 'Name', 'Town'])
        if kind != 'sums':
            s[f'D{n + 1}'] = 'Twice' if not n else '=A%d*2' % (n + 1) if kind == 'inside' else '=Data[[#This Row],[No]]*2'
    s.add_table(Table(displayName='Data', ref=f"A1:{'C' if kind == 'sums' else 'D'}{rows + 1}"))
    for n in range(10) if kind == 'sums' else ():
        s[f'G{n + 1}'] = '=SUM(Data[No])+%d' % n if n % 2 else '=SUM(A2:A%d)+%d' % (rows + 1, n)
    out = io.BytesIO()
    b.save(out)
    t.FILE.update(data=out.getvalue(), version=t.FILE['version'] + 1)


def one(kind, command, blocks, maps, look):
    book(kind)
    a, b = t.Person('A'), t.Person('B')
    a.only('C1', 'y')
    b.p.wait_for_timeout(3000)
    a.p.bring_to_front()
    a.go(f'A4:A{2 * blocks + 2}')
    people, tools = (('A', a), ('B', b)), []
    for _, x in people:
        x.js(t.BUSY, wait=200)
        if look:
            tool = x.p.context.new_cdp_session(x.p)
            tool.send('Profiler.enable')
            tool.send('Profiler.setSamplingInterval', {'interval': 1000})
            tool.send('Profiler.start')
            tools.append(tool)
    began = time.time()
    a.f.evaluate({'row': t.DELETE, 'entire': t.ENTIRE}[command])
    has = []
    for _, x in people:
        while x.f.evaluate(f"()=>Asc.editor.getJsApi().GetActiveSheet().GetRange('A{5002 - blocks}').GetValue()") != '' and time.time() < began + 300:
            x.p.wait_for_timeout(200)
        has.append(time.time() - began)
    for _ in range(40):
        was = [x.f.evaluate('()=>window.BUSY') for _, x in people]
        a.p.wait_for_timeout(5000)
        now = [x.f.evaluate('()=>window.BUSY') for _, x in people]
        if was == now:
            break
    print('PACE %s, %s, %d blocks: busy A %.2f s, B %.2f s; shown at A after %.1f s, at B after %.1f s%s' % (
        kind, command, blocks, now[0] / 1000, now[1] / 1000, *has, ' (with a profile)' if look else ''), flush=True)
    for (who, _), tool in zip(people, tools):
        spent(tool.send('Profiler.stop')['profile'], maps, who)
    for _, x in people:
        x.close()
    for c in t.browser.contexts:
        c.close()


KEEP = os.environ.get('KEEP_FILES')      # a folder for the saved files
LIMIT, SLOW = 120, 20      # a page that has not got there after so many seconds is stopped; later than that is red as well


GONE = """()=>{window.GONE=[];const at=()=>new Date().toISOString().slice(11,19);Asc.editor.asc_registerCallback('asc_onCoAuthoringDisconnect',()=>GONE.push(at()+' disconnected'));
  Asc.editor.asc_registerCallback('asc_onError',(id,level)=>GONE.push(at()+' error '+id+' level '+level))}"""


def stand(seconds, unsent=False):
    """The server drops a page that gives no sign of life for 45 s (pingInterval and pingTimeout in its default.json). What then?"""
    t.book()
    a, b = t.Person('A'), t.Person('B')
    b.js(GONE, wait=200)

    def gets(x, cell, word, most):
        began = time.time()
        while time.time() < began + most:
            try:
                x.f.wait_for_function("([c,w])=>String(Asc.editor.getJsApi().GetActiveSheet().GetRange(c).GetValue())===w", arg=[cell, word], polling=200, timeout=2000)
                return 'after %.1f s' % (time.time() - began)
            except t.Late:
                pass
        return 'NOT in %d s' % most
    a.type('F2', 'before')
    said = ['before it: B gets a word ' + gets(b, 'F2', 'before', 30)]
    version = t.FILE['version']
    # the word goes in and the page stands still in one go: nothing can be sent in between
    b.f.evaluate('''([s,unsent])=>{setTimeout(()=>{if(unsent)Asc.editor.getJsApi().GetActiveSheet().GetRange('F6').SetValue('unsent');
      const end=Date.now()+s*1000;while(Date.now()<end);},300)}''', [seconds, unsent])
    a.p.wait_for_timeout(1000)
    a.type('F3', 'meanwhile')
    said.append('typed meanwhile, B gets it ' + gets(b, 'F3', 'meanwhile', seconds + 120) + ', counted from the typing')
    tips = "()=>[...document.querySelectorAll('.asc-window,.asc-synchronizetip,.tooltip')].filter(w=>w.getClientRects().length&&w.innerText.trim()).map(w=>w.innerText.trim().slice(0,300))"
    shown = b.f.evaluate(tips)
    if unsent:
        said.append("B's unsent word: B has it %s, A gets it %s" % (gets(b, 'F6', 'unsent', 5), gets(a, 'F6', 'unsent', 30)))
    a.type('F4', 'later')
    said.append('typed later, B gets it ' + gets(b, 'F4', 'later', 30))
    try:
        b.type('F5', 'by B')
        said.append("B's own word: B has it %s, A gets it %s" % (gets(b, 'F5', 'by B', 5), gets(a, 'F5', 'by B', 30)))
    except Exception as e:                                # a window in front, or the page takes no words any more
        said.append("B can't type: " + str(e)[:200])
    print('STAND %d s: %s; the page of B noted %s; its errors: %s' % (seconds, '; '.join(said), b.f.evaluate('()=>GONE'), b.errors[:5]), flush=True)
    print('    shown to B: %s; at the end: %s' % (shown, b.f.evaluate(tips)), flush=True)
    data = saved(version)
    print('    the saved file: %s' % ({c.coordinate: c.value for c in openpyxl.load_workbook(io.BytesIO(data)).worksheets[0]['F'] if c.value} if data else 'NOT saved in 120 s'), flush=True)


# a macro in the book, and what it does. Nobody filters here: the rows are named, not chosen
PUT = """blocks=>{Asc.editor.pluginMethod_SetMacros(JSON.stringify({macrosArray:[{name:'put',guid:'put',autostart:false,
  value:"const s=Api.GetActiveSheet();for(let r="+(2*blocks+2)+";r>3;r-=2)s.GetRange('A'+r+':XFD'+r).Insert('down')"}],current:0}))}"""


# GetHidden answers only for a whole row: asked of a single cell it always says no
CELLS = """()=>{const s=Asc.editor.getJsApi().GetActiveSheet(),r=s.GetRange('A1:H5010'),v=r.GetValue(),f=r.GetFormula(),o=[];
  for(let n=0;n<5010;n++)o.push((s.GetRange('A'+(n+1)).GetEntireRow().GetHidden()?'hidden ':'')+JSON.stringify([v[n],f[n]]));return o}"""


def saved(version):
    """All pages closed: the file that the server saves, once `version` is no longer the newest. None: it saved nothing."""
    for c in t.browser.contexts:
        c.close()
    for _ in range(120):
        if t.FILE['version'] != version:
            return t.FILE['data']
        time.sleep(1)


def in_file(data):
    """As CELLS says it of a page: values with their kind, a number as a number and a text as a text; formulas always as text."""
    formulas, values = (openpyxl.load_workbook(io.BytesIO(data), data_only=only).worksheets[0] for only in (False, True))

    def value(v):
        return '' if v is None else int(v) if isinstance(v, float) and v.is_integer() else v if isinstance(v, (int, float, str)) else str(v)
    said = []
    for n in range(1, 5011):
        rows = [value(c.value) for c in values[f'A{n}:H{n}'][0]], [str(value(c.value)) for c in formulas[f'A{n}:H{n}'][0]]
        said.append(('hidden ' if formulas.row_dimensions[n].hidden else '') + json.dumps(rows, separators=(',', ':'), ensure_ascii=False))
    return said


def differs(who, first, now):
    """Says what is not as before, by kind and column; the number of rows."""
    off, kinds = [n for n, (one, other) in enumerate(zip(first, now, strict=True), 1) if one != other], collections.Counter()
    for n in off:
        (hid, one), (hides, other) = ((x.startswith('hidden '), json.loads(x.removeprefix('hidden '))) for x in (first[n - 1], now[n - 1]))
        if hid != hides:
            kinds['hidden rows'] += 1
        for name, was, has in zip(('value', 'formula'), one, other):
            for column, x, y in zip('ABCDEFGH', was, has):
                if x != y or type(x) is not type(y):
                    kinds[f"{name} in {column}{', only its kind' if str(x) == str(y) else ''}"] += 1
    print('    %s: %s' % (who, 'NOT AS BEFORE in %d rows: %s; row %d was %s, is %s' % (len(off), dict(kinds), off[0], first[off[0] - 1], now[off[0] - 1]) if off
          else 'all %d rows are as before: values, formulas, hidden rows' % len(now)), flush=True)
    return len(off)


def told(frames):
    first = min((f[0] for f in frames), default=0)
    for at, who, way, text in sorted(frames)[:60]:
        kind = re.search(r'\\*"type\\*":\\*"(\w+)', text)
        if kind and kind[1] not in ('cursor', 'ping', 'pong'):
            print('    %6.2f s after the first: %s %s %s, %d letters' % (at - first, who, way, kind[1], len(text)), flush=True)


def back(kind, command, blocks, two, maps=None):
    """The step, Undo, and alone Redo: how long is each person's page busy with each, and are all records there again? Says how many went wrong."""
    book(kind)
    a, bad = t.Person('A'), 0
    people = [('A', a)] + ([('B', t.Person('B'))] if two else [])
    if command == 'put':
        a.js(PUT, blocks)
    else:
        a.only('C1', 'y')
    a.p.wait_for_timeout(3000)
    a.p.bring_to_front()
    a.go('A1' if command == 'put' else f'A4:A{2 * blocks + 2}')
    for _, x in people:
        x.js(t.BUSY, wait=200)
        x.js(GONE, wait=200)
    a.js("()=>{window.NOTICE=[];Asc.editor.asc_registerCallback('asc_onInputMessage',(title,text)=>{text&&NOTICE.push([Math.round(performance.now()),text])})}", wait=200)
    start, undone, version = [x.f.evaluate(CELLS) for _, x in people], False, t.FILE['version']
    # the filter hides every second record, on both pages; a trial that doesn't see that proves nothing about hidden rows
    for (who, _), rows in zip(people, start):
        hides = {n for n, row in enumerate(rows, 1) if row.startswith('hidden ')}
        right = set() if command == 'put' else set(range(3, 5002, 2))
        print('    %s before the step: %d hidden rows, %s' % (who, len(hides), 'as the filter says' if hides == right else 'NOT AS THE FILTER SAYS'), flush=True)
        bad += hides != right
    # the last record, 5000, tells when: it stands in row 5001, and in another one after the step
    was, after = [0] * len(people), 5001 + (blocks if command == 'put' else -blocks)

    def busy(x, seconds):
        """None: the page does not answer. An ordinary question would wait for a busy page without an end."""
        try:
            return x.f.wait_for_function('()=>[window.BUSY]', timeout=max(1, seconds) * 1000).json_value()[0]
        except t.Late:
            return None
    step = {'row': t.DELETE, 'entire': t.ENTIRE, 'put': "()=>{Asc.editor.asc_runMacros('put')}"}[command]
    for what, code, row in (('the step', step, after), ('Undo', '()=>{Asc.editor.asc_Undo()}', 5001), ('Redo', '()=>{Asc.editor.asc_Redo()}', after))[:2 if two else 3]:
        tools = [x.p.context.new_cdp_session(x.p) for _, x in people]
        for tool in tools if maps is not None else ():
            tool.send('Profiler.enable')
            tool.send('Profiler.setSamplingInterval', {'interval': 1000})
            tool.send('Profiler.start')
        frames = []
        for (who, _), tool in zip(people, tools) if two else ():
            for event, way in (('Network.webSocketFrameSent', 'sends'), ('Network.webSocketFrameReceived', 'gets')):
                tool.on(event, lambda m, who=who, way=way: frames.append((m['timestamp'], who, way, m['response']['payloadData'])))
            tool.send('Network.enable')
        a.f.evaluate('()=>{window.NOTICE.length=0;window.BEGAN=performance.now()}')
        began, has = time.time(), []
        a.f.evaluate(code)
        for _, x in people:
            there = False
            while not there and time.time() < began + LIMIT and not a.refused:
                try:
                    x.f.wait_for_function("(row)=>String(Asc.editor.getJsApi().GetActiveSheet().GetRange('A'+row).GetValue())==='5000'", arg=row, polling=200, timeout=2000)
                    there = True
                except t.Late:
                    pass
            has.append(time.time() - began if there else None)
        now = [busy(x, 5) for _, x in people]
        while None not in now and time.time() < began + 2 * LIMIT:
            a.p.wait_for_timeout(5000)
            then, now = now, [busy(x, 5) for _, x in people]
            if then == now:
                break
        print('PACE %s, %s, %d blocks, %s: %s: busy %s s; shown after %s s' % (kind, command, blocks, 'two people' if two else 'alone', 'Undo REFUSED' if a.refused else what,
              ' / '.join('no answer' if n is None else '%.2f' % ((n - w) / 1000) for n, w in zip(now, was)), ' / '.join('never' if n is None else '%.1f' % n for n in has)), flush=True)
        if two and what == 'Undo':                          # what goes between the pages, and when: the lock, the changes
            told(frames)
        for tool in tools if two else ():
            tool.send('Network.disable')
        stuck = [None in (n, h) and not a.refused for n, h in zip(now, has)]
        for (who, x), tool, hangs, took in zip(people, tools, stuck, has):
            if hangs:
                answers = busy(x, 5) is not None
                print('    NOT SHOWN: the page of %s has not got there in %d s; it %s; its errors: %s' % (who, LIMIT, 'answers' if answers else 'is still busy', x.errors[:5]), flush=True)
                if not answers:
                    tool.send('Runtime.terminateExecution')
                print('    it noted: %s' % (x.f.evaluate('()=>GONE') if busy(x, 10) is not None else 'no answer'), flush=True)
            elif took and took > SLOW:
                print('    SLOW: %s waits longer than %d s' % (who, SLOW), flush=True)
            if maps is not None:
                spent(tool.send('Profiler.stop')['profile'], maps, who + ', ' + what)
        if a.refused:
            print('    REFUSED: %s; shown to A: %s' % (a.refused, a.f.evaluate("()=>NOTICE.map(n=>'%s after %s s'.replace('%s',n[1]).replace('%s',((n[0]-BEGAN)/1000).toFixed(1)))")), flush=True)
        if a.refused or any(stuck):
            bad += 1
            break
        bad += any(took > SLOW for took in has)
        if what == 'Undo':
            bad += sum(bool(differs(who, first, x.f.evaluate(CELLS))) for (who, x), first in zip(people, start))
            undone = True
        was = now
    if undone and two:                                    # alone the step stands again, by Redo
        data = saved(version)
        if not data:
            print('    the file: NOT saved in 120 s', flush=True)
        elif KEEP:
            Path(KEEP, f'{kind}-{command}-{blocks}-{version}.xlsx').write_bytes(data)
        # the file hides what the filter of the sheet hides, not that of a view of one's own; A may be in one
        bad += not data or bool(differs('the saved file, against A before the step', start[0], in_file(data)))
    for c in t.browser.contexts:
        c.close()
    return bad


if __name__ == '__main__':
    from playwright.sync_api import sync_playwright, TimeoutError as Late
    t.Late = Late
    maps = {} if sys.argv[1] == '-' else {p.name[:-4]: Map(p) for p in Path(sys.argv[1]).glob('*.map')}
    threading.Thread(target=ThreadingHTTPServer(('0.0.0.0', 9000), t.Host).serve_forever, daemon=True).start()
    with sync_playwright() as play:
        t.browser, bad = play.chromium.launch(), 0
        for case in sys.argv[2:]:
            if case.startswith('stand/'):
                stand(int(case.split('/')[1]), case.endswith('/word'))
                continue
            kind, command, blocks, *look = case.split('/')
            if look and look[0] != 'profile':
                bad += back(kind, command, int(blocks), look[0] == 'undo', maps if look[1:] else None)
            else:
                one(kind, command, int(blocks), maps, bool(look))
    sys.exit(1 if bad else 0)
