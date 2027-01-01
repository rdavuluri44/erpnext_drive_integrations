#!/usr/bin/env python3
"""Somebody opens a workbook while a colleague works in it (P61). Made-up workbook, two people, on GitHub only (`editor-source-trial.yml`), without our page.

    join_trial.py [count]     count: also how often it happens when nothing is held back

What the server says about locks while a page loads waits until the file is there. The newcomer B changes nothing, and is asked at once, after half a minute of doing
nothing, and after typing in a cell nobody else touched.
"""
import json
import re
import sys
import threading
import time
from http.server import ThreadingHTTPServer

import follow_trial as F

ERRORS = "()=>{window.SAID=[];Asc.editor.asc_registerCallback('asc_onError',id=>{SAID.push(Object.keys(Asc.c_oAscError.ID).find(k=>Asc.c_oAscError.ID[k]===id)||id)})}"


class Person(F.Person):
    """`during`: done while this page waits for the file itself."""
    def __init__(self, who, during=None, at_once=None):
        self.told, person, real = [], self, F.browser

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

    def line(self, page):
        server = page.connect_to_server()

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


def asked(b, can):
    said = {'at once': can(b, 'first')}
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
        return asked(Person('B', during), can)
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
        return asked(b, can)
    return steps


def both_there(do, can):
    def steps():
        a, b = Person('A'), Person('B')
        do(a)
        a.p.wait_for_timeout(8000)
        return asked(b, can)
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


def view(a): a.new_view()
def cell(a): a.type('B3', 'theirs')


CASES = {f'{what}: {when}': way(do, can) for what, do, can in (('a view', view, a_view), ('the same cell', cell, a_cell)) for when, way in (
    ('A is done while B opens the file', while_loading), ('A is saved after B is there', held_until_later),
    ('both were there', both_there), ('A goes without saving', gone_unsaved), ('C is still at it', still_held),
    ('what else frees B', freed_by_colleague))}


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
        for name, steps in CASES.items():
            F.book()
            try:
                said = steps()
                good = said['at once'][0]
            except Exception as e:                        # not a proof of anything
                said, good = {'the trial broke': f'{type(e).__name__}: {e}'[:900]}, False
            print(('ok    ' if good else 'WRONG ') + name + '\n      ' + json.dumps(said), flush=True)
            wrong += [] if good else [name]
            for c in F.browser.contexts:
                c.close()
        if sys.argv[1:] == ['count']:
            count()
    print('RESULT ' + ('wrong: ' + '; '.join(wrong) if wrong else 'all right'), flush=True)
    return int(bool(wrong))


if __name__ == '__main__':
    sys.exit(main())
