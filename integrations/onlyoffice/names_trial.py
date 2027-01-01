#!/usr/bin/env python3
"""Run only, not for joining (P61): when does ONLYOFFICE's list of function names stay open behind a formula, and which way of typing is safe? It tells, and is read by a person."""
import json
import os
import threading
from http.server import ThreadingHTTPServer

from playwright.sync_api import sync_playwright
import undo_trial as u

WATCH = """()=>{window.seen=[];const t0=performance.now(),note=(...a)=>window.seen.push([Math.round(performance.now()-t0),...a]);
Asc.editor.asc_registerCallback('asc_onFormulaCompleteMenu',a=>note(a?'asked to open, '+a.length:'asked to close'));
document.addEventListener('keydown',e=>note('key '+e.key),true);let last=false;
new MutationObserver(()=>{const m=document.querySelector('#menu-formula-selection .dropdown-menu'),on=!!(m&&m.offsetWidth);if(on!==last)note(on?'LIST OPEN':'list closed');last=on})
.observe(document.body,{subtree:true,childList:true,attributes:true,attributeFilter:['class','style']})}"""
STATE = """()=>{const m=document.querySelector('#menu-formula-selection .dropdown-menu');return {edited:!!Asc.editor.isCellEdited,list:!!(m&&m.offsetWidth),names:m&&m.offsetWidth?m.innerText.split('\\n').slice(0,4):[],
cls:m?m.className:'',line:(document.getElementById('ce-cell-content')||{}).value||''}}"""
BUSY = """(ms)=>{clearInterval(window.busy);if(ms)window.busy=setInterval(()=>{const t=performance.now();while(performance.now()-t<ms);},ms+15)}"""
FORMULAS = '=SUM($B2:D2)', '=SUM(A$5:A7)'
TIMES = 12


def one(a, cell, text, way, pause, busy, shot):
    a.js('()=>{window.seen.length=0}')
    a.go(cell)
    a.js(BUSY, busy)
    if way == 'at once':                                   # as one piece of text
        a.p.keyboard.insert_text(text)
    elif shot:                                             # a picture after each key
        for n, key in enumerate(text):
            a.p.keyboard.type(key)
            a.p.screenshot(path='out/%s-%02d.png' % (shot, n))
    else:
        a.p.keyboard.type(text, delay=pause)
    if way != 'enter at once':
        a.js(BUSY, 0)
        a.p.wait_for_timeout(700)
    before = a.js(STATE)
    if shot:
        a.p.screenshot(path='out/%s-before-enter.png' % shot)
    if way == 'escape' and before['list']:
        a.p.keyboard.press('Escape')
        a.p.wait_for_timeout(200)
        before['after Escape'] = a.js(STATE)
    a.p.keyboard.press('Enter')
    a.js(BUSY, 0)
    a.p.wait_for_timeout(500)
    after = a.js(STATE)
    if shot:
        a.p.screenshot(path='out/%s-after-enter.png' % shot)
    log = a.js('()=>window.seen.slice()')
    for _ in range(3):                                     # leave nothing open for the next one
        state = a.js(STATE)
        if state['edited'] or state['list']:
            a.p.keyboard.press('Escape')
            a.p.wait_for_timeout(200)
    got = a.js('(c)=>Asc.editor.getJsApi().GetActiveSheet().GetRange(c).GetFormula()', cell)
    a.js("(c)=>{Asc.editor.getJsApi().GetActiveSheet().GetRange(c).SetValue('')}", cell)
    return got == text and not after['edited'] and not after['list'], {'before Enter': before, 'after': after, 'in the cell': got, 'log': log}


def main():
    os.makedirs('out', exist_ok=True)
    threading.Thread(target=ThreadingHTTPServer(('0.0.0.0', 9000), u.Host).serve_forever, daemon=True).start()
    u.browser = sync_playwright().start().chromium.launch()
    u.book()
    a = u.page('A')
    a.js(WATCH)
    row = 0
    for way, pause, busy in (('pictures', 0, 0), ('wait', 0, 0), ('enter at once', 0, 0), ('wait', 20, 0), ('wait', 50, 0), ('wait', 90, 0), ('wait', 150, 0), ('wait', 90, 150), ('wait', 90, 400),
                             ('enter at once', 90, 400), ('escape', 0, 0), ('escape', 90, 400), ('at once', 0, 0)):
        right, lists, told, times = 0, 0, 0, 2 if way == 'pictures' else TIMES
        for n in range(times):
            row = row % 25 + 1
            text = FORMULAS[n % 2]
            ok, said = one(a, 'L%d' % row, text, way, pause, busy, 'key%d' % n if way == 'pictures' else '')
            right += ok
            lists += said['before Enter']['list']
            if way == 'pictures' or (not ok or said['before Enter']['list']) and told < 2:
                told += 1
                print('   %s %s %s' % ('ok   ' if ok else 'WRONG', text, json.dumps(said)[:2600]), flush=True)
        print('COUNT %-14s %3d ms a key, page busy for %3d ms: %d of %d right, the list open before Enter %d times' % (way, pause, busy, right, times, lists), flush=True)
    print('page errors %s' % a.errors, flush=True)
    a.close()
    u.browser.close()


main()
