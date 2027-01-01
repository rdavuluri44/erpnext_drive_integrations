#!/usr/bin/env python3
"""Run only, not for joining (P61): round 792/3 of the random trial again and again, with a picture and what lies under the spot before the last click.

    random2_trial.py ours|image MINUTES
"""
import json
import sys
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

import stress_trial as st
from filter_trial import OUT, Host

MARK, SAID = 'qB0113z', []
COORD = '()=>{const c=Asc.editor.asc_getActiveCellCoord();return [c.asc_getX(),c.asc_getY(),c.asc_getWidth(),c.asc_getHeight()]}'
ROWS = """(n)=>{const s=Asc.editor.getJsApi().GetSheets().find(x=>x.GetName()===n),h=[];for(let r=2;r<=70;r++)if(s.GetRange('A'+r).GetEntireRow().GetHidden())h.push(r);return h}"""
SIZES = "()=>{const o=document.querySelector('#ws-canvas-outer').getBoundingClientRect();return {frame:[innerWidth,innerHeight],sheet:[o.x,o.y,o.width,o.height]}}"
# The cell's place every 20 ms, written down when it changes.
WATCH = """()=>{window.R2=[];const t0=performance.now();let last='';window.R2i=setInterval(()=>{let s;try{const c=Asc.editor.asc_getActiveCellCoord();s=[c.asc_getX(),c.asc_getY()].map(Math.round).join()}catch(e){s='error '+e.message}
  if(s!==last){last=s;R2.push([Math.round(performance.now()-t0),s])}},20)}"""
original, shot = st.act, [0]


def press(v, at, text):
    v.page.mouse.click(*at)
    v.page.wait_for_timeout(200)
    v.page.keyboard.type(text)
    v.page.keyboard.press('Enter')
    v.rest(1)
    return text in st.marks(v.read())


def act(v, step):
    if step[1] != 'type' or step[4] != MARK:
        return original(v, step)
    tell = lambda *a: print('   ', *a, flush=True)
    there = v.sheet(step[2])
    rows = v.js(ROWS, step[2])
    v.js(WATCH)
    v.go(step[3])                                                          # from here as the random trial does it
    v.page.wait_for_timeout(300)
    at, sheet = v.js(COORD), v.frame.locator('#ws-canvas-outer').bounding_box()
    spot = [at[0] + at[2] / 2, at[1] + at[3] / 2]
    keys = v.js(st.KEYS, spot)
    v.picture(f'r{shot[0]}-before-click')
    tell('sheet there', there, 'window', v.page.viewport_size, 'sizes', v.js(SIZES), 'cell at', at)
    tell('BEFORE THE CLICK', keys)
    tell('the cell moved (ms, x,y)', v.js('()=>{clearInterval(R2i);return R2}'), 'now', v.js(COORD))
    now = v.js(ROWS, step[2])
    tell('hidden rows before', rows, 'now', now)
    inside = spot[1] < sheet['height'] and spot[0] < sheet['width'] and keys['under'] is not None
    came = press(v, (sheet['x'] + spot[0], sheet['y'] + spot[1]), MARK)
    tell('AFTER', v.js(st.KEYS, spot), 'cell at', v.js(COORD))
    v.picture(f'r{shot[0]}-after')
    box = v.frame.locator('#ws-canvas-outer').bounding_box()
    person = {}
    if not came:                                                           # what a person can do: a cell that is on the screen, by mouse; then the lost cell, looked for again
        person['a visible cell clicked and typed'] = press(v, (box['x'] + box['width'] * .7, box['y'] + box['height'] * .5), 'qB9001z')
        v.picture(f'r{shot[0]}-person')
        v.go(step[3])
        v.page.wait_for_timeout(1500)
        at = v.js(COORD)
        person['the same cell looked for again and clicked'] = press(v, (box['x'] + at[0] + at[2] / 2, box['y'] + at[1] + at[3] / 2), 'qB9002z')
    SAID.append({'round': shot[0], 'spot inside': inside, 'under': keys['under'], 'arrived': came, 'rows changed': rows != now, **person})
    print('REACHED', json.dumps(SAID[-1]), flush=True)
    return {}


def main(way, minutes):
    from playwright.sync_api import sync_playwright
    OUT.mkdir(exist_ok=True)
    threading.Thread(target=ThreadingHTTPServer(('0.0.0.0', 9000), Host).serve_forever, daemon=True).start()
    st.act, end, longest = act, time.time() + float(minutes) * 60, 0
    spec = json.loads(Path(__file__).with_name('random2_round.json').read_text())
    with sync_playwright() as p:
        browser = p.chromium.launch()
        while time.time() + longest < end:
            shot[0] += 1
            began, had = time.time(), len(SAID)
            failure, made, _ = st.play(browser, {**spec, 'tell': way == 'image'})       # the untouched image goes on after its known faults
            longest = max(longest, time.time() - began)
            print(f'ROUND {shot[0]}: step {made} of 92, last step {"reached" if len(SAID) > had else "NOT REACHED"}, {time.time() - began:.0f} s, {failure.kind + ": " + failure.more[:600] if failure else "no failure"}', flush=True)
    print(f'COUNT {way}: {shot[0]} rounds, last step reached {len(SAID)}, typed text lost {sum(not s["arrived"] for s in SAID)}, spot outside {sum(not s["spot inside"] for s in SAID)}', flush=True)
    for s in SAID:
        print('   ', json.dumps(s))
    return 0 if SAID else 1                                                # it tells, and is read by a person


if __name__ == '__main__':
    sys.exit(main(*sys.argv[1:]))
