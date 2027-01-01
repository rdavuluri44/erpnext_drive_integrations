#!/usr/bin/env python3
"""Does a file open whichever of the editor's scripts come first (P61, register OFFICE-37)? Written with AI assistance (Claude). In Chrome, on an editor that runs on this computer (faults.py start).

    start_trial.py [ROUNDS]     spreadsheet, text, presentation and PDF editor: every part others build on comes last once, then openings with some of the scripts in
                                the cache of the editor's own service worker, as people have it, and the others over the network: three times all but one of those
                                parts, and ROUNDS times (4) a chosen lot. Then what `others` does. Ends with 1 when a file did not open.
                                One thing is told and asked again, not counted as wrong: just after the trial cleared Chrome's cache the browser broke scripts off
                                (ERR_ABORTED, a known fault of the untouched editor too, OFFICE-37). The next opening must work, as for a person who opens the file
                                again, and then the same case once more. Wrong: a second time in one case, more than OFTEN times in a run, or without clearing.
                                One script of each editor is broken off on purpose first: is it seen as that, and does the next opening work?
    start_trial.py loads ROUNDS SEED
                                how often a script does not load at all (OFFICE-37): only the openings with a cache, in three ways in turn: the browser's own
                                cache cleared just before, cleared and five seconds waited, not cleared. Each line says the way, and why a script did not load.
                                It counts, and ends with 1 only when nothing could be tried.
    start_trial.py broken MINUTES
                                what breaks the scripts off? Openings after Chrome's own cache was cleared, with the worker's cache full; for each that failed, and
                                for three that did not, what the browser told: the page left or stopped, the worker stopped, each script with its reason. It counts.
    start_trial.py decide FOLDER
                                reads what all those jobs printed (FOLDER/source-ours-loads1/loads.txt and so on), each side together. What decides, set down before the
                                count: a failure without clearing = a repair is due, on whichever side it shows. One after the wait and none without clearing = not
                                decided. For the rest each way needs ENOUGH chosen openings, those with some of the scripts in the worker's cache; the others only fill
                                it and are counted apart. With fewer, or with a file that did not open and said no reason, it is not decided. Then: failures only when
                                cleared just before = the trial's own doing; none at all = it did not come again, the cause stays open. A script that came too early
                                is another fault, and its opening no try. Ends with 1 when a repair is due, a side is not decided, or a side is missing.
    start_trial.py others       only this: an empty PDF form to fill in and the phone's view of three files, opened once each
    start_trial.py kit FOLDER   a folder for `faults.py start ours --kit FOLDER`: our files of the start, with the image's own spreadsheet script

It takes the example names on the runner itself, as versions_trial.py does, and needs what that one needs.
"""
import collections
import hashlib
import json
import lzma
import random
import re
import shutil
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
SEED = 3822
KEPT, WAITED, JUST = WAYS = 'not cleared', 'cleared, five seconds waited', 'cleared just before'       # Chrome's own cache, before an opening
MISSING, SILENT = 'a script did not load', 'no error told'
CHOSEN, FILLING, OTHER = 'chosen', 'filling the cache', 'other'
BOTH = 'with an error of another script as well'       # counted a second time: which of the two stopped the opening is not known
ENOUGH = 100        # of each way and side, of 144 planned: a fault of 1 in 30, as it was seen just after clearing, would show in 97 of 100 counts
OFTEN = 2           # broken off in one run of 64 cleared openings: 16 of 3,328 were (1 January 2027), so a third one is another fault in 99 of 100 runs
COUNT = re.compile(r'^COUNT (.+?); (.+?); (.+?): (\d+)$', re.M)
LATE = ('component/BaseView', 'component/Window', 'util/utils', 'controller/Desktop')       # what the files of the start build on without naming it
STARTED = "()=>{const n=window.SSE||window.DE||window.PE||window.PDFE,m=n&&n.getController&&n.getController('LeftMenu');return !document.getElementById('loading-mask')&&!!(m&&m.api)}"
SCRIPTS = "()=>performance.getEntriesByType('resource').filter(r=>/web-apps/.test(r.name)&&/\\.js(\\?|$)/.test(r.name)).length"
CACHED = """async keep=>{const has=await caches.keys(),name=has.find(k=>k.startsWith('document_editor_static_'));if(!name||!navigator.serviceWorker.controller)return null;
const cache=await caches.open(name),all=(await cache.keys()).filter(r=>/web-apps/.test(r.url)&&/\\.js(\\?|$)/.test(r.url));if(!keep)return all.map(r=>r.url);
for(const r of all)if(!keep.includes(r.url))await cache.delete(r);return (await cache.keys()).filter(r=>/web-apps/.test(r.url)&&/\\.js(\\?|$)/.test(r.url)).length}"""
PDF = (b'%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n'
       b'3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 300]>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n')

# a page that opens one file without Drive: which editor and which view is the page's own choice there
PAGE = """<!DOCTYPE html><body style="margin:0;height:100vh"><div id="e"></div><script src="http://localhost:8080/web-apps/apps/api/documents/api.js"></script><script>
new DocsAPI.DocEditor("e",Object.assign(%s,{width:"100%%",height:"100%%",events:{onDocumentReady(){window.ready=1},onError(e){window.wrong=JSON.stringify(e.data)}}}))</script>"""
FILES = {}


def kit(folder):
    import faults
    folder = Path(folder)
    shutil.copytree(HERE / 'editor', folder, ignore=shutil.ignore_patterns('__pycache__', '*.xz', 'build.json'))
    box = faults.docker('create', faults.pinned())
    sums = {}
    for name in ('sdk-all-min.js', 'sdk-all.js'):
        subprocess.run(['docker', 'cp', f'{box}:{faults.DS}/sdkjs/cell/{name}', str(folder / name)], check=True, stdout=subprocess.DEVNULL)
        data = (folder / name).read_bytes()
        (folder / name).unlink()
        (folder / (name + '.xz')).write_bytes(lzma.compress(data, preset=0))
        sums[name] = hashlib.sha256(data).hexdigest()
    faults.docker('rm', box)
    (folder / 'build.json').write_text(json.dumps({'docker_image': faults.pinned(), 'patches': {}, 'ours': sums, 'image': sums}))


def frame(p):
    return next((f for f in p.page.frames if '/main/index' in f.url and 'editor/' in f.url), None)


def opened(p, ident, late=None, seconds=25):
    """Opens the file; `late`: this part is held back until the others are there. Did it open?"""
    from versions_trial import DRIVE
    held, errors, failed, asked = [], [], [], time.time()

    def heard(error):
        errors.append(str(error)[:120])

    def missed(request):
        # a script that did not load at all is another fault than one that came too early: which one, why, when, and did the worker answer for it.
        # In the first moment it can still be one that the page of before had asked for
        if '/web-apps/' in request.url and '.js' in request.url:
            failed.append(f"{request.url.split('/web-apps/')[-1].split('?')[0]}: {request.failure}, {'the worker' if request.service_worker else 'the page'}, after {time.time() - asked:.1f} s")
    p.page.on('pageerror', heard)
    p.context.on('requestfailed', missed)
    if late:
        p.page.route(f'**/common/main/lib/{late}.js*', lambda route: held.append(route))
    p.page.goto(DRIVE + '/f/' + ident.replace('$', '%24').replace('!', '%21'))
    begun, was_held, good = time.time(), 0, False
    while time.time() - begun < seconds and not good:
        p.rest(.4)
        if held and not was_held:
            p.rest(2.5)
            was_held = len(held)
            for route in held:
                route.continue_()
            p.page.unroute_all(behavior='ignoreErrors')
        f = frame(p)
        try:
            good = bool(f) and f.evaluate(STARTED)
        except Exception:
            pass
        if errors and f and time.time() - begun > 10:
            break
    try:
        scripts = frame(p).evaluate(SCRIPTS)
    except Exception:
        scripts = 0
    p.page.remove_listener('pageerror', heard)
    p.context.remove_listener('requestfailed', missed)
    if late:
        p.page.unroute_all(behavior='ignoreErrors')
    return {'opened': good, 'scripts': scripts, 'held back': was_held, 'errors': errors, **({'did not load': failed} if failed else {})}


class Plain:
    """A browser without the editor's service worker: what the worker fetches cannot be held back."""
    def __init__(self, browser):
        self.browser = browser

    def new_context(self, **more):
        return self.browser.new_context(service_workers='block', **more)


def person(v, browser):
    p = v.Person(browser, desk=False)
    p.context.unroute_all(behavior='ignoreErrors')       # while Playwright answers for a site, it switches the browser's cache off
    return p


def went(said):
    """What came of an opening. 'did not load' alone says nothing: a request of the page before is broken off too."""
    told = ' '.join(said['errors'])
    return 'opened' if said['opened'] else MISSING if 'Script error for' in told or 'Load timeout for' in told or not told and 'did not load' in said else \
        'a script came too early' if told else SILENT


def scripts_missed(said):
    """The scripts that did not load, whatever stopped the opening: those the editor named, and those the browser named with its reason."""
    return list(dict.fromkeys(re.findall(r'Script error for "([^"]+)"', ' '.join(said['errors'])) + said.get('did not load', [])))


def broken_off(said):
    """The browser itself broke scripts off while the file opened, and nothing else went wrong."""
    return (not said['opened'] and bool(said['errors']) and all(e.startswith('Script error for') for e in said['errors'])
            and bool(said.get('did not load')) and all(': net::ERR_ABORTED,' in one for one in said['did not load']))


def two_faults(said):
    """A file that did not open, a script that did not load, and an error such as `x is not a function` beside it."""
    return not said['opened'] and bool(scripts_missed(said)) and any('Script error for' not in e and 'Load timeout for' not in e for e in said['errors'])


def decided(kinds):
    """What the count of one side says, and whether that settles it; the rule stands at the top of this file."""
    def number(way, *what, among=(CHOSEN, FILLING, OTHER)):
        return sum(kinds.get((kind, way, w), 0) for kind in among for w in what)
    missing, tries, silent = ({way: number(way, MISSING) for way in WAYS}, {way: number(way, 'opened', MISSING, among=(CHOSEN,)) for way in WAYS},
                              sum(number(way, SILENT) for way in WAYS))
    few = [way for way in WAYS if tries[way] < ENOUGH]
    if missing[KEPT]:
        good, says = False, 'a repair is due: it happens without clearing'
    elif missing[WAITED]:
        good, says = False, 'not decided: it happens after the wait too'
    elif silent:
        good, says = False, 'not decided: files did not open and said no reason'
    elif few:
        good, says = False, f'not decided: fewer than {ENOUGH} chosen openings ' + ' and '.join(few)
    elif missing[JUST]:
        good, says = True, "the trial's own doing: only when cleared just before"
    else:
        good, says = True, 'it did not come again, the cause stays open'
    return good, (says + '. A script did not load, of the chosen openings tried: ' + ', '.join(f'{way} {number(way, MISSING, among=(CHOSEN,))} of {tries[way]}' for way in WAYS) +
                  '; while filling the cache: ' + ', '.join(f"{way} {number(way, MISSING, among=(FILLING,))} of {number(way, 'opened', MISSING, among=(FILLING,))}" for way in WAYS) +
                  f'. No error told: {silent}. A script did not load and another had an error in the same opening: {sum(kinds.get((BOTH, way, MISSING), 0) for way in WAYS)}')


def decide(folder):
    """All the jobs of the count together, each side for itself."""
    right = True
    for side in ('ours', 'image'):
        said = [file.read_text(encoding='utf-8') for file in sorted(Path(folder).glob(f'source-{side}-loads*/loads.txt'))]
        kinds = collections.Counter()
        for text in said:
            for kind, way, what, number in COUNT.findall(text):
                kinds[kind, way, what] += int(number)
        good, says = decided(kinds) if kinds else (False, 'not counted')
        print(f'DECIDED {side}, {len(said)} jobs: {says}')
        right = right and good
    return 0 if right else 1


def filled(p, ident, judge, missing=None, clear=None):
    """The scripts in the worker's cache once it has them all: it is there from the second opening on. These openings count too.
    What Chrome takes from its own cache the worker can miss: with `clear` that cache is emptied before the next try, and five seconds waited."""
    names, way = [], KEPT
    for _ in range(6):
        judge(opened(p, ident), way)
        p.rest(4)                                        # it keeps them after the page has them
        names = frame(p).evaluate(CACHED, None) or []
        if len(names) > 120 and (not missing or not clear or any(f'/{missing}.js' in n for n in names)):
            return names
        if clear:
            clear()
            p.rest(5)
            way = WAITED
    raise RuntimeError(f'the cache did not fill: {len(names)}')


class Host(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        body = FILES.get(self.path.strip('/'), b'')
        self.send_response(200 if body else 404)
        self.send_header('Content-Type', 'text/html' if self.path.endswith('.html') else 'application/octet-stream')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        self.rfile.read(int(self.headers['Content-Length']))
        FILES['said'] = b'{"error":0}'
        self.path = '/said'
        self.do_GET()


def others(v, play, judge):
    """What Drive's list does not open here: which page of the editor came, and did it say that the file is ready? No drawing: we have none that the editor takes."""
    threading.Thread(target=ThreadingHTTPServer(('0.0.0.0', 9000), Host).serve_forever, daemon=True).start()
    cases = {'an empty form to fill in': ('pdf', 'pdf', v.new_file('pdf'), '/documenteditor/forms/', {'type': 'embedded'}, {'isForm': True, 'permissions': {'fillForms': True, 'edit': False}}),
             'the same form in the whole editor': ('pdf', 'pdf', v.new_file('pdf'), '/documenteditor/main/', {}, {'isForm': True, 'permissions': {'fillForms': True, 'edit': False}}),
             **{f'the phone, {kind}': (editor, kind, v.new_file(kind), f'/{path}/mobile/', {'type': 'mobile'}, {}) for editor, kind, path in
                (('word', 'docx', 'documenteditor'), ('cell', 'xlsx', 'spreadsheeteditor'), ('slide', 'pptx', 'presentationeditor'))}}
    browser = play.chromium.launch(channel='chrome')
    for number, (name, (editor, kind, data, wanted, more, document)) in enumerate(cases.items()):
        file = f'other{number}.{kind}'
        FILES[file] = data
        FILES[f'{number}.html'] = (PAGE % json.dumps({'documentType': editor, 'document': {'fileType': kind, 'key': f'other-{number}-{time.time():.0f}', 'title': file, 'url': f'http://files:9000/{file}', **document},
                                                      'editorConfig': {'callbackUrl': 'http://files:9000/save', 'user': {'id': '1', 'name': 'one'}}, **more})).encode()
        page, errors = browser.new_context(**(play.devices['Pixel 7'] if more.get('type') == 'mobile' else {})).new_page(), []
        page.on('pageerror', lambda e, errors=errors: errors.append(str(e)[:120]))
        page.goto(f'http://localhost:9000/{number}.html')
        end, ready = time.time() + 60, False
        while time.time() < end and not ready:
            page.wait_for_timeout(500)
            ready = page.evaluate('()=>!!window.ready')
        came = [f.url.split('/web-apps/apps')[-1].split('?')[0] for f in page.frames if '/web-apps/' in f.url]
        page.wait_for_timeout(3000)
        page.screenshot(path=str(v.OUT / f'other-{number}.png'))
        judge(None, name, {'opened': ready and any(wanted in c for c in came), 'the page': came, 'said': page.evaluate('()=>window.wrong||""'), 'errors': errors[:2]})
        page.context.close()
    browser.close()


WATCH = """(()=>{const tell=w=>console.log('TOLD '+w+' '+location.pathname.split('/').slice(-3).join('/')),stop=window.stop;
window.stop=function(){tell('window.stop, '+String(new Error().stack).split('\\n').slice(2,5).join(' | '));return stop.call(window)};
addEventListener('pagehide',()=>tell('the page is left'));if(navigator.serviceWorker)navigator.serviceWorker.addEventListener('controllerchange',()=>tell('another worker took over'))})()"""


def broken(minutes):
    """See the top of this file."""
    import versions_trial as v
    from playwright.sync_api import sync_playwright
    v.OUT.mkdir(exist_ok=True)
    v.SITE = v.Site()
    v.SITE.people()
    idents = [v.SITE.put('start.xlsx', v.t.book()), v.SITE.put('start.pptx', v.new_file('pptx'))]
    end, tried, missed, shown, events = time.time() + minutes * 60, collections.Counter(), collections.Counter(), 0, []
    with sync_playwright() as play:
        key = subprocess.run('openssl pkey -in key.pem -pubout -outform der | openssl dgst -sha256 -binary | openssl base64', shell=True, cwd=v.WORK, check=True, capture_output=True, text=True).stdout.strip()
        browser = play.chromium.launch(channel='chrome', args=['--ignore-certificate-errors-spki-list=' + key])
        print('Chrome', browser.version, flush=True)
        while time.time() < end and sum(missed.values()) < 8:
            p = person(v, browser)
            p.context.add_init_script(WATCH)
            asks, begun = {}, time.time()

            def told(what):
                events.append(f'{time.time() - begun:.2f} {what}')
            cdp = p.context.new_cdp_session(p.page)
            p.page.on('console', lambda m: told(m.text[:400]) if m.text.startswith('TOLD') else None)
            p.context.on('serviceworker', lambda w: told('a worker came ' + w.url[-60:]))

            def sent(e):
                asks[e['requestId']] = e['request']['url'].split('?')[0][-70:]
                if e.get('type') == 'Document':           # a page is opened or left: who asked for it
                    calls, by = [], e['initiator'].get('stack')
                    while by and len(calls) < 8:
                        calls += [f"{c['functionName']} {c['url'].split('?')[0][-60:]}:{c['lineNumber']}:{c['columnNumber']}" for c in by['callFrames']]
                        by = by.get('parent')
                    told(f"document asked for, {e['request']['method']} {asks[e['requestId']]}, by {e['initiator']['type']} {e['initiator'].get('url', '')[-60:]} {calls[:8]}")
            cdp.on('Network.requestWillBeSent', sent)
            cdp.on('Network.loadingFailed', lambda e: told(f"broken off {asks.get(e['requestId'])}: {e['errorText']}, cancelled {e.get('canceled')}, {e.get('blockedReason')}"))
            for name in ('frameRequestedNavigation', 'frameStartedNavigating', 'frameNavigated', 'frameStoppedLoading', 'frameDetached'):
                cdp.on('Page.' + name, lambda e, name=name: told(f"{name} {json.dumps({k: str(x if k != 'frame' else x.get('url'))[:110] for k, x in e.items()})}"))
            cdp.on('ServiceWorker.workerVersionUpdated', lambda e: told('worker ' + json.dumps([[x['runningStatus'], x['status']] for x in e['versions']])))
            for one in ('Page.enable', 'Network.enable', 'ServiceWorker.enable'):
                cdp.send(one)
            try:
                for ident in idents:
                    filled(p, ident, lambda said, way: None)
                    for number in range(12):
                        way = (WAITED, JUST)[number % 2]
                        cdp.send('Network.clearBrowserCache')
                        if way == WAITED:
                            p.rest(5)
                        events.clear()
                        begun = time.time()
                        said = opened(p, ident)
                        kind = idents.index(ident)
                        what = went(said)
                        tried[way] += 1
                        missed[way] += what == MISSING
                        if what == MISSING or what != 'opened' or shown < 3:
                            shown += what == 'opened'
                            later = ''
                            if what != 'opened':           # what does the person see, and does the file come by itself?
                                f = frame(p)
                                try:
                                    later = ' | on the screen: ' + repr(f.evaluate('()=>document.body.innerText')[:200])
                                except Exception as problem:
                                    later = ' | the screen could not be read: ' + str(problem)[:80]
                                p.page.screenshot(path=str(v.OUT / f'broken-{sum(missed.values())}-{sum(tried.values())}.png'))
                                p.rest(40)
                                try:
                                    later += f' | opened by itself within 40 more seconds: {bool(frame(p).evaluate(STARTED))}'
                                except Exception as problem:
                                    later += ' | not known whether it opened later: ' + str(problem)[:80]
                            print(('ok    ' if said['opened'] else 'WRONG '), ('spreadsheet', 'presentation')[kind], way, what, said['scripts'], len(said.get('did not load', [])), 'scripts broken off', said['errors'][:2], later,
                                  ''.join('\n      ' + e for e in events[:220]), flush=True)
                        p.rest(2)
            except Exception as problem:
                print('could not be tried:', str(problem)[:300], flush=True)
            p.context.close()
    for way in (WAITED, JUST):
        print(f'BROKEN {way}: {missed[way]} of {tried[way]}')
    return 0 if sum(tried.values()) else 1


def main(rounds, seed=SEED, count=False):
    import versions_trial as v
    from playwright.sync_api import sync_playwright
    v.OUT.mkdir(exist_ok=True)
    files = {}
    if rounds:
        v.SITE = v.Site()
        v.SITE.people()
        files = {'spreadsheet': ('xlsx', v.t.book()), 'text': ('docx', v.new_file('docx')), 'presentation': ('pptx', v.new_file('pptx')), 'pdf': ('pdf', PDF)}
    chance, broke, tried, lost, kinds, off = random.Random(seed), [], 0, [], collections.Counter(), []
    with sync_playwright() as play:
        if files:
            # the worker, and Chrome's cache, need a certificate Chrome trusts; here it trusts this one key
            key = subprocess.run('openssl pkey -in key.pem -pubout -outform der | openssl dgst -sha256 -binary | openssl base64', shell=True, cwd=v.WORK, check=True, capture_output=True, text=True).stdout.strip()
            browser = play.chromium.launch(channel='chrome', args=['--ignore-certificate-errors-spki-list=' + key])
            print('Chrome', browser.version, flush=True)

        def judge(p, name, said, way=KEPT, kind=OTHER):
            nonlocal tried
            tried += 1
            what = went(said)
            kinds[kind, way, what] += 1
            if two_faults(said):
                kinds[BOTH, way, MISSING] += 1
            if not said['opened']:
                broke.append(f'{name} ({what}' + ''.join(': ' + ', '.join(m) for m in [scripts_missed(said)] if m) + ')')
                if p:
                    p.page.screenshot(path=str(v.OUT / f'start-{len(broke)}.png'))
            print('ok   ' if said['opened'] else 'WRONG', name, {'Chrome\'s cache': way, **said}, flush=True)
        for editor, (kind, data) in files.items():
            ident = v.SITE.put(f'start.{kind}', data)
            for part in () if count else LATE:
                p = person(v, Plain(browser))
                said = opened(p, ident, part)
                if not said['held back']:            # nothing was tried
                    lost.append(f'{editor}, {part} last')
                judge(p, f'{editor}, {part} last', said)
                p.context.close()
            if not count:
                p = person(v, Plain(browser))
                p.page.route('**/app/controller/Viewport.js*', lambda route: route.abort('aborted'))
                said = opened(p, ident)
                p.page.unroute_all(behavior='ignoreErrors')
                if not broken_off(said):
                    lost.append(f'{editor}, a script broken off on purpose: not seen as that: {said}')
                judge(p, f'{editor}, opened again after a script was broken off on purpose', opened(p, ident))
                p.context.close()
            p = person(v, browser)
            cache = p.context.new_cdp_session(p.page)
            for index, (missing, number) in enumerate([(part, n) for part in LATE for n in (1, 2, 3)] + [(None, n) for n in range(1, rounds + 1)]):
                name = f'{editor}, ' + (f'all in the cache but {missing} {number}' if missing else f'mixed cache {number}')
                way = WAYS[index % 3] if count else JUST
                for again in (False, True):
                    try:
                        names = filled(p, ident, lambda said, way: judge(p, name + (', opened again' if again else ', before it'), said, way, FILLING), missing,
                                       (lambda: cache.send('Network.clearBrowserCache')) if count else None)
                        kept = frame(p).evaluate(CACHED, [n for n in names if f'/{missing}.js' not in n] if missing else chance.sample(names, chance.randint(11, 87)))
                        if missing and kept != len(names) - 1:
                            raise RuntimeError(f'{len(names) - kept} scripts taken out, not one')
                        if way != KEPT:
                            cache.send('Network.clearBrowserCache')
                        if way == WAITED:
                            p.rest(5)
                    except Exception as problem:
                        lost.append(f'{name}: {str(problem)[:200]}')
                        break
                    said = opened(p, ident)
                    if not count and not again and way != KEPT and len(off) < OFTEN and broken_off(said):
                        off.append(name)
                        p.page.screenshot(path=str(v.OUT / f'broken-off-{len(off)}.png'))
                        print('AGAIN', name, {'Chrome\'s cache': way, **said}, flush=True)
                        continue
                    judge(p, name, {**said, 'in the cache before': kept}, way, CHOSEN)
                    if not missing and not 0 < kept < said['scripts'] and said['opened']:
                        lost.append(name + ': the cache was not mixed')
                    break
            p.context.close()
        if not count:
            others(v, play, judge)
    if lost:
        print('could not be tried: ' + '; '.join(lost))
    for (kind, way, what), number in sorted(kinds.items()):
        print(f'COUNT {kind}; {way}; {what}: {number}')
    if off:
        print(f'BROKEN OFF by the browser just after clearing, a known fault (OFFICE-37); then opened again and tried again: {len(off)}: ' + '; '.join(off))
    print(f'RESULT {len(broke)} of {tried} did not open' + (': ' + '; '.join(broke) if broke else ''))
    return (0 if tried else 1) if count else 1 if broke or lost else 0


if __name__ == '__main__':
    sys.path.insert(0, str(HERE))
    if sys.argv[1:2] == ['kit'] and len(sys.argv) == 3:
        kit(sys.argv[2])
    elif sys.argv[1:2] == ['loads'] and len(sys.argv) == 4:
        sys.exit(main(int(sys.argv[2]), int(sys.argv[3]), True))
    elif sys.argv[1:2] == ['broken'] and len(sys.argv) == 3:
        sys.exit(broken(float(sys.argv[2])))
    elif sys.argv[1:2] == ['decide'] and len(sys.argv) == 3:
        sys.exit(decide(sys.argv[2]))
    else:
        sys.exit(main(0 if sys.argv[1:] == ['others'] else int(sys.argv[1]) if sys.argv[1:] else 4))
