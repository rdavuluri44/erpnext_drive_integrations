#!/usr/bin/env python3
"""Somebody opens a workbook while a colleague works in it (P61). Made-up workbook, two people, on GitHub only (`editor-source-trial.yml`), without our page.

    join_trial.py joining     every case, each judged
    join_trial.py count       how often it happens when nothing is held back; it tells, and is read by a person

What the server says about locks while a page loads waits until the file is there. The newcomer B changes nothing, and is asked at once, after half a minute of doing
nothing, and after typing in a cell nobody else touched.
"""
import io
import json
import re
import sys
import threading
import time
import zipfile
from http.server import ThreadingHTTPServer

import follow_trial as F
import openpyxl
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import PatternFill

ERRORS = "()=>{window.SAID=[];Asc.editor.asc_registerCallback('asc_onError',id=>{SAID.push(Object.keys(Asc.c_oAscError.ID).find(k=>Asc.c_oAscError.ID[k]===id)||id)})}"


class Person(F.Person):
    """`during`: done while this page waits for the file itself."""
    def __init__(self, who, during=None, at_once=None):
        self.told, self.off, self.ends, person, real = [], False, [], self, F.browser

        class Pages:
            @staticmethod
            def new_page(**how):
                page = real.new_page(**{**how, 'service_workers': 'block'})      # their worker would fetch the file past the hold

                def hold(route):
                    if during and 'file asked for' not in person.told:
                        person.told.append('file asked for')
                        during()
                        person.told.append('file given')
                    route.continue_()
                page.route(re.compile(r'Editor\.bin'), hold)
                if at_once:
                    at_once()
                return page
        F.browser = Pages
        try:
            super().__init__(who)
        finally:
            F.browser = real
        self.told.append('open')
        self.js(ERRORS, wait=200)

    def cut(self):
        """The line is lost, and the server sees it; every new try fails until `back`."""
        self.off = True
        for end in self.ends:
            end.close()
        self.ends, self.held = [], []

    def back(self):
        self.off = self.slow = False

    def line(self, page):
        if self.off:
            return page.close()
        server = page.connect_to_server()
        self.ends += [server, page]

        def heard(message):
            if isinstance(message, str):
                self.told += re.findall(r'"type":"(getLock|releaseLock|saveChanges|auth)"', message[:400])
            if self.deaf and isinstance(message, str) and '"saveChanges"' in message:
                self.late.append(lambda: page.send(message))
            else:
                page.send(message)

        def said(message):
            if self.slow and isinstance(message, str) and '"isSaveLock"' in message:
                self.held.append(lambda: server.send(message))
            else:
                server.send(message)
        server.on_message(heard)
        page.on_message(said)

    def close_windows(self):
        for _ in range(3):
            button = self.f.locator('.asc-window:visible .btn.primary:visible')
            if not button.count():
                return
            button.first.click()
            self.p.wait_for_timeout(500)


def a_view(b, word):
    """Can B make a view?"""
    before = len(b.views().split())
    b.js('()=>{SAID.length=0}', wait=50)
    b.js('()=>{Asc.editor.asc_addNamedSheetView(null,false)}', wait=2500)
    b.close_windows()
    return len(b.views().split()) > before, b.js('()=>SAID.slice()', wait=50)


def a_cell(b, word):
    """Can B type in the cell where A typed?"""
    b.js('()=>{SAID.length=0}', wait=50)
    b.type('B3', word)
    b.close_windows()
    b.p.keyboard.press('Escape')
    return b.seen('B', 3, 3) == word, b.js('()=>SAID.slice()', wait=50)


RULE = "()=>Asc.editor.asc_getCF(Asc.c_oAscSelectionForCFType.worksheet)[0][0]"
RANGE = '()=>Asc.editor.asc_getProtectedRanges()[0]'


def set_rule(v, word):
    v.js("(w)=>{const r=(%s)();r.asc_setValue1('=$A2>'+w);Asc.editor.asc_setCF([[r]],[])}" % RULE, str(word), wait=2500)
    return str(word) in v.js('()=>String((%s)().asc_getValue1())' % RULE, wait=50)


def set_range(v, word):
    v.js("(w)=>{const r=(%s)();r.asc_setName(w);Asc.editor.asc_setProtectedRanges([r],[])}" % RANGE, word, wait=2500)
    return v.js('()=>(%s)().asc_getName()' % RANGE, wait=50) == word


def a_rule(b, word):
    """Can B change the coloured rule that A changed?"""
    return set_rule(b, {'first': 51, 'second': 52, 'third': 53}[word]), b.js('()=>String((%s)().asc_getIsLock())' % RULE, wait=50)


def a_range(b, word):
    """Can B change the protected range that A changed?"""
    return set_range(b, word), b.js('()=>String((%s)().asc_getIsLock())' % RANGE, wait=50)


SEES = {a_view: lambda v: sorted(v.views().split()), a_cell: lambda v: v.seen('B', 3, 3), a_rule: lambda v: v.js('()=>String((%s)().asc_getValue1())' % RULE, wait=50),
        a_range: lambda v: v.js('()=>(%s)().asc_getName()' % RANGE, wait=50)}


def asked(b, can, a=None):
    """`a`: whose change must already be in B's page before B is let in; read before B does anything."""
    both = a and (SEES[can](a), SEES[can](b))
    said = {'at once': can(b, 'first')}
    if a:
        said['A and B see'] = both
    if not said['at once'][0]:
        b.p.wait_for_timeout(30000)
        said['half a minute later'] = can(b, 'second')
        b.type('H20', 'own')
        b.p.wait_for_timeout(8000)
        said['after typing elsewhere'] = can(b, 'third')
    said['B heard'] = ' '.join(b.told)
    return said


def while_loading(do, can):
    """A begins and is done while B's file is still on its way."""
    def steps():
        a = Person('A')

        def during():
            do(a)
            a.p.wait_for_timeout(8000)
        return asked(Person('B', during), can, a)
    return steps


def held_until_later(do, can):
    """A begins while B's file is on its way; A's step is saved only when B is there."""
    def steps():
        a = Person('A')

        def during():
            a.slow = True
            do(a)
            a.p.wait_for_timeout(4000)
        b = Person('B', during)
        a.arrive()
        b.p.wait_for_timeout(4000)
        return asked(b, can, a)
    return steps


def both_there(do, can):
    def steps():
        a, b = Person('A'), Person('B')
        do(a)
        a.p.wait_for_timeout(8000)
        return asked(b, can, a)
    return steps


def gone_unsaved(do, can):
    """Both are there; A's page closes with the step not yet saved."""
    def steps():
        a, b = Person('A'), Person('B')
        a.slow = True
        do(a)
        a.p.wait_for_timeout(3000)
        a.close()
        b.p.wait_for_timeout(15000)
        return asked(b, can)
    return steps


def gone_while_loading(do, can):
    """A's page closes with the step not yet saved, while B opens the file: the server releases the lock, and the step never comes."""
    def steps():
        a = Person('A')

        def during():
            a.slow = True
            do(a)
            a.p.wait_for_timeout(3000)
            a.close()
            time.sleep(12)
        return asked(Person('B', during), can)
    return steps


def saved_after_release(do, can, types=True):
    """The release comes before the change is saved: A's line breaks with a step not yet saved, B types in that cell, and A comes back with the old step.
    Right is: everybody sees the same in the end, or A is told. Nobody's word may go without a sign. `types` off: B leaves the cell alone; does A's step come then?"""
    def steps():
        a = Person('A')

        def during():
            a.slow = True
            do(a)
            a.p.wait_for_timeout(3000)
            a.cut()
            time.sleep(12)
        b = Person('B', during)
        first = can(b, 'first') if types else None
        b.p.wait_for_timeout(8000)
        told, screen = [], "()=>({may_edit:Asc.editor.asc_getViewMode?!Asc.editor.asc_getViewMode():null,unsaved:Asc.editor.asc_isDocumentModified(),errors:window.SAID," \
            "shown:[...document.querySelectorAll('.asc-window,.synch-tip-root,#status-label-action,.tip-container,.notification')].filter(w=>w.offsetWidth>0).map(w=>w.innerText.trim().slice(0,160)).filter(Boolean)})"
        told.append(['line gone', a.js(screen, wait=50)])
        a.back()
        for after in (10, 30, 60, 120):
            a.p.wait_for_timeout((after - (told[-1][0] if len(told) > 1 else 0)) * 1000)
            told.append([after, a.js(screen, wait=50), a.seen('B', 3, 3), b.seen('B', 3, 3)])
        c = Person('C')
        seen = {who: v.seen('B', 3, 3) for who, v in (('A', a), ('B', b), ('C', c))}
        good = seen['B'] == seen['C'] and (seen['A'] == seen['C'] or any(t[1]['shown'] or t[1]['errors'] for t in told))
        return {'at once': [good, ''], 'B could type': first, 'in the end': seen, 'A, second by second': told, 'A heard': ' '.join(a.told), 'B heard': ' '.join(b.told)}
    return steps


def freed_by_colleague(do, can):
    """What frees B, when B does nothing: the next change of a colleague? It tells, and judges nothing."""
    def steps():
        a = Person('A')

        def during():
            do(a)
            a.p.wait_for_timeout(8000)
        b = Person('B', during)
        first = can(b, 'first')
        a.type('H10', 'more')
        a.p.wait_for_timeout(8000)
        return {'at once': [True, 'not judged here'], 'B at once': first, 'after a change of A elsewhere': can(b, 'second'), 'B heard': ' '.join(b.told)}
    return steps


def still_held(do, can):
    """A is done while B opens the file, C has begun and is not done: B must stay out until C is, and no longer."""
    def steps():
        a, c = Person('A'), Person('C')

        def during():
            do(a)
            a.p.wait_for_timeout(8000)
            c.slow = True
            do(c)
            c.p.wait_for_timeout(3000)
        b = Person('B', during)
        first = can(b, 'first')
        c.arrive()
        said = asked(b, can)
        return {'at once': [not first[0] and said['at once'][0], ''], 'while C is at it': first, 'when C is done': said['at once'], 'B heard': said['B heard']}
    return steps


RULES = """()=>(Asc.editor.asc_getCF(Asc.c_oAscSelectionForCFType.worksheet)[0]||[]).map(r=>String(r.asc_getLocation()[1]).replace(/[$=]/g,'')+' | '+String(r.asc_getValue1()).replace(/^=/,'')).sort()"""
ONE = "(w)=>(Asc.editor.asc_getCF(Asc.c_oAscSelectionForCFType.worksheet)[0]||[]).find(r=>String(r.asc_getLocation()[1]).replace(/[$=]/g,'').startsWith(w))"


def change(v, where, formula):
    """One of the two rules, by the column it stands on, gets another formula."""
    v.js("([w,f])=>{const r=(%s)(w);r.asc_setValue1('='+f);Asc.editor.asc_setCF([[r]],[])}" % ONE, [where, formula], wait=2500)
    v.close_windows()
    return any(x.startswith(where) and x.endswith('| ' + formula) for x in v.js(RULES, wait=50))


def rule_moved(rows, do, then, looks):
    """A moves the cells that a rule looks at, and its own, while B opens the file, and is done; C is still at the other rule. `looks`: the cell it looks at then."""
    def steps():
        book(two_rules=True)
        a, c = Person('A'), Person('C')

        def during():
            a.at(rows, do)
            a.p.wait_for_timeout(8000)
            c.slow = True
            change(c, 'B', '$A$2>901')
            c.p.wait_for_timeout(3000)
        b = Person('B', during)
        lock = "(w)=>{const x=(%s)(w).asc_getIsLock();return !!x&&x!=='false'}" % ONE
        held = {'first': [v.js(RULES, wait=50)[0] for v in (a, b)], 'marked': [b.js(lock, x, wait=50) for x in 'AB']}
        held['B changes the first'] = change(b, 'A', looks + '>51')
        held['B changes the other'] = change(b, 'B', '$A$2>902')
        c.arrive()
        b.p.wait_for_timeout(4000)
        free = {'marked': b.js(lock, 'B', wait=50), 'B changes the other': change(b, 'B', '$A$2>903')}
        b.p.wait_for_timeout(8000)
        want = [then + ' | ' + looks + '>51', then.replace('A', 'B') + ' | $A$2>903']
        now = {who: v.js(RULES, wait=50) for who, v in (('A', a), ('B', b), ('C', c))}
        F.CLOSED.extend([a, b, c])
        file = F.saved()
        now['opened again'] = Person('D').js(RULES, wait=50) if file != 'not saved' else file
        good = {'the rule went along': held['first'] == [then + ' | ' + looks + '>5'] * 2, 'only the other is marked': held['marked'] == [False, True],
                'B may change the first at once': held['B changes the first'], 'and not the other': not held['B changes the other'],
                'the other when C is done': free['B changes the other'] and not free['marked'], 'everybody, and the file': all(x == want for x in now.values())}
        return {'at once': [all(good.values()), ''], 'right': good, 'while C is at it': held, 'when C is done': free, 'in the end': now, 'B heard': ' '.join(b.told)}
    return steps


def view(a): a.new_view()
def cell(a): a.type('B3', 'theirs')
def rule(a): set_rule(a, 77)
def protected(a): set_range(a, 'theirs')


def book(two_rules=False):
    """The trial's workbook with a coloured rule and a protected range in it. `two_rules`: the rule looks at a cell further down, and there is a second one."""
    F.book()
    b = openpyxl.load_workbook(io.BytesIO(F.FILE['data']))
    b.active.conditional_formatting.add('A2:A9', FormulaRule(formula=['$A$9>5' if two_rules else '$A2>5'], fill=PatternFill('solid', bgColor='FFFF00')))
    if two_rules:
        b.active.conditional_formatting.add('B2:B9', FormulaRule(formula=['$A$2>900'], fill=PatternFill('solid', bgColor='00FF00')))
    raw, out = io.BytesIO(), io.BytesIO()
    b.save(raw)
    old = zipfile.ZipFile(raw)
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as new:
        for name in old.namelist():
            data = old.read(name)
            if name == 'xl/worksheets/sheet1.xml':
                assert data.count(b'</sheetData>') == 1
                data = data.replace(b'</sheetData>', b'</sheetData><protectedRanges><protectedRange sqref="E2:E5" name="Area"/></protectedRanges>')
            new.writestr(name, data)
    F.FILE['data'] = out.getvalue()


CASES = {f'{what}: {when}': way(do, can) for what, do, can in (('a view', view, a_view), ('the same cell', cell, a_cell), ('a coloured rule', rule, a_rule), ('a protected range', protected, a_range)) for when, way in (
    ('A is done while B opens the file', while_loading), ('A is saved after B is there', held_until_later),
    ('both were there', both_there), ('A goes without saving', gone_unsaved), ('A goes without saving while B opens the file', gone_while_loading), ('C is still at it', still_held),
    ('what else frees B', freed_by_colleague))}
CASES['the same cell: A saves after the release'] = saved_after_release(cell, a_cell)
CASES['the same cell: A saves after the release, B leaves the cell alone'] = saved_after_release(cell, a_cell, types=False)

CASES['a coloured rule: A puts in a row while B opens the file, C is at another rule'] = rule_moved('4:4', F.ROW, 'A2:A10', '$A$10')
CASES['a coloured rule: A deletes two rows while B opens the file, C is at another rule'] = rule_moved('4:5', F.ENTIRE, 'A2:A7', '$A$7')


def count():
    """Nothing is held back: A makes a view so long after B began to open the file."""
    refused = 0
    for ms in [0, 500, 1000, 1500, 2000, 2500, 3000, 3500, 4000, 5000, 6000, 8000]:
        F.book()
        a = Person('A')
        begun = time.time()
        b = Person('B', at_once=lambda: a.js('(ms)=>{setTimeout(()=>Asc.editor.asc_addNamedSheetView(null,true),ms)}', ms, wait=0))
        took = time.time() - begun - 4
        b.p.wait_for_timeout(8000)
        made, why = a_view(b, '')
        refused += not made
        print(f"COUNT {ms} ms, B was there after {took:.1f} s: {'made' if made else 'REFUSED'} {why} {' '.join(b.told)}", flush=True)
        for c in F.browser.contexts:
            c.close()
    print(f'COUNT refused {refused} of 12', flush=True)


def main():
    from playwright.sync_api import sync_playwright
    threading.Thread(target=ThreadingHTTPServer(('0.0.0.0', 9000), F.Host).serve_forever, daemon=True).start()
    wrong = []
    with sync_playwright() as play:
        F.browser = play.chromium.launch()
        if sys.argv[1:] == ['count']:
            return count()
        for name, steps in CASES.items():
            book()
            try:
                said = steps()
                good = said['at once'][0] and len({str(x) for x in said.get('A and B see') or ()}) < 2
            except Exception as e:                        # not a proof of anything
                said, good = {'the trial broke': f'{type(e).__name__}: {e}'[:900]}, False
            print(('ok    ' if good else 'WRONG ') + name + '\n      ' + json.dumps(said), flush=True)
            wrong += [] if good else [name]
            for c in F.browser.contexts:
                c.close()
    print('RESULT joining ' + ('wrong: ' + '; '.join(wrong) if wrong else 'all right'), flush=True)
    return int(bool(wrong))


if __name__ == '__main__':
    if sys.argv[1:] not in (['joining'], ['count']):
        sys.exit(__doc__)
    sys.exit(main())
