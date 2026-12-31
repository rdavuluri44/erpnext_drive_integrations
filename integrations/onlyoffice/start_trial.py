#!/usr/bin/env python3
"""Does a file open whichever of the editor's scripts come first (P61, register OFFICE-37)? Written with AI assistance (Claude). In Chrome, on an editor that runs on this computer (faults.py start).

    start_trial.py [ROUNDS]     each of the four editors: every part others build on comes last once, then ROUNDS openings (12) with some of the scripts in
                                the browser's cache and the others over the network. Ends with 1 when a file did not open.
    start_trial.py kit FOLDER   a folder for `faults.py start ours --kit FOLDER`: our files of the start, with the image's own spreadsheet script

It takes the example names on the runner itself, as versions_trial.py does, and needs what that one needs.
"""
import hashlib
import json
import lzma
import random
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SEED = 3822
LATE = ('component/BaseView', 'component/Window', 'util/utils', 'controller/Desktop')       # what the files of the start build on without naming it
STARTED = "()=>{const n=window.SSE||window.DE||window.PE||window.PDFE,m=n&&n.getController&&n.getController('LeftMenu');return !document.getElementById('loading-mask')&&!!(m&&m.api)}"
SCRIPTS = "()=>performance.getEntriesByType('resource').filter(r=>/web-apps/.test(r.name)&&/\\.js(\\?|$)/.test(r.name)).map(r=>[r.name,!r.transferSize&&r.decodedBodySize>0])"
FILL = "urls=>Promise.all(urls.map(u=>fetch(u).then(r=>r.text()))).then(all=>all.length)"
PDF = (b'%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n'
       b'3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 300]>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n')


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
    """Opens the file; `late`: this part is held back until the others are there. Did it open, and how many scripts came from the cache?"""
    from versions_trial import DRIVE
    held, errors = [], []

    def heard(error):
        errors.append(str(error)[:120])
    p.page.on('pageerror', heard)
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
        scripts = []
    p.page.remove_listener('pageerror', heard)
    if late:
        p.page.unroute_all(behavior='ignoreErrors')
    return {'opened': good, 'scripts': len(scripts), 'from the cache': sum(1 for s in scripts if s[1]), 'held back': was_held, 'errors': errors[:2]}, [s[0] for s in scripts]


def main(rounds):
    import versions_trial as v
    from playwright.sync_api import sync_playwright
    v.OUT.mkdir(exist_ok=True)
    v.SITE = v.Site()
    v.SITE.people()
    files = {'spreadsheet': ('xlsx', v.t.book()), 'text': ('docx', v.new_file('docx')), 'presentation': ('pptx', v.new_file('pptx')), 'pdf': ('pdf', PDF)}
    chance, broke, tried, lost = random.Random(SEED), [], 0, []
    with sync_playwright() as play:
        # Chrome keeps nothing in its cache from a site whose certificate it does not trust; here it trusts this one key
        key = subprocess.run('openssl pkey -in key.pem -pubout -outform der | openssl dgst -sha256 -binary | openssl base64', shell=True, cwd=v.WORK, check=True, capture_output=True, text=True).stdout.strip()
        browser = play.chromium.launch(channel='chrome', args=['--ignore-certificate-errors-spki-list=' + key])
        print('Chrome', browser.version, flush=True)
        for editor, (kind, data) in files.items():
            ident = v.SITE.put(f'start.{kind}', data)
            p = v.Person(browser, desk=False)
            p.context.unroute_all(behavior='ignoreErrors')       # while Playwright answers for a site, it switches the browser's cache off
            p.page.add_init_script("performance.setResourceTimingBufferSize(3000)")
            cache = p.context.new_cdp_session(p.page)
            for _ in range(4):                       # one whole opening, for the list of the scripts
                first, names = opened(p, ident)
                if first['opened']:
                    break
            print(editor, 'first opening', first, flush=True)
            if not first['opened']:
                lost.append(editor)
                p.context.close()
                continue
            cases = [(f'{part} last', part, 0) for part in LATE] + [(f'mixed cache {i + 1}', None, chance.randint(11, 87)) for i in range(rounds)]
            for name, late, some in cases:
                cache.send('Network.clearBrowserCache')
                if some:
                    frame(p).evaluate(FILL, chance.sample(names, min(some, len(names))))
                said, _ = opened(p, ident, late)
                tried += 1
                if late and not said['held back']:   # nothing was tried
                    lost.append(f'{editor}, {name}')
                if some and not 0 < said['from the cache'] < said['scripts'] and said['opened']:
                    lost.append(f'{editor}, {name}: the cache was not mixed')
                if not said['opened']:
                    broke.append(f'{editor}, {name}')
                    p.page.screenshot(path=str(v.OUT / f'start-{editor}-{len(broke)}.png'))
                print('ok   ' if said['opened'] else 'WRONG', editor, name, said, flush=True)
            p.context.close()
    if lost:
        print('could not be tried: ' + '; '.join(lost))
    print(f'RESULT {len(broke)} of {tried} did not open' + (': ' + '; '.join(broke) if broke else ''))
    return 1 if broke or lost else 0


if __name__ == '__main__':
    sys.path.insert(0, str(HERE))
    if sys.argv[1:2] == ['kit'] and len(sys.argv) == 3:
        kit(sys.argv[2])
    else:
        sys.exit(main(int(sys.argv[1]) if sys.argv[1:] else 12))
