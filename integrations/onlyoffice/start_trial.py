#!/usr/bin/env python3
"""Does a file open whichever of the editor's scripts come first (P61, register OFFICE-37)? Written with AI assistance (Claude). In Chrome, on an editor that runs on this computer (faults.py start).

    start_trial.py [ROUNDS]     each of the four editors: every part others build on comes last once, then openings with some of the scripts in
                                the cache of the editor's own service worker, as people have it, and the others over the network: three times all but one of those
                                parts, and ROUNDS times (4) a chosen lot. Then what `others` does. Ends with 1 when a file did not open.
    start_trial.py others       only this: a drawing, an empty PDF form to fill in and the phone's view of three files, opened once each
    start_trial.py kit FOLDER   a folder for `faults.py start ours --kit FOLDER`: our files of the start, with the image's own spreadsheet script

It takes the example names on the runner itself, as versions_trial.py does, and needs what that one needs.
"""
import hashlib
import io
import json
import lzma
import random
import shutil
import subprocess
import sys
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
SEED = 3822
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
        scripts = 0
    p.page.remove_listener('pageerror', heard)
    if late:
        p.page.unroute_all(behavior='ignoreErrors')
    return {'opened': good, 'scripts': scripts, 'held back': was_held, 'errors': errors[:2]}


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


def filled(p, ident, judge):
    """The scripts in the worker's cache once it has them all: it is there from the second opening on. These openings count too."""
    names = []
    for _ in range(6):
        judge(opened(p, ident))
        p.rest(4)                                        # it keeps them after the page has them
        names = frame(p).evaluate(CACHED, None) or []
        if len(names) > 120:
            return names
    raise RuntimeError(f'the cache did not fill: {len(names)}')


def drawing():
    """A page with one rectangle, as small as a drawing can be."""
    main, rel, office = 'http://schemas.microsoft.com/office/visio/2012/main', 'http://schemas.openxmlformats.org/package/2006/relationships', 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
    links = lambda *a: f'<Relationships xmlns="{rel}">' + ''.join(f'<Relationship Id="rId{i}" Type="http://schemas.microsoft.com/visio/2010/relationships/{kind}" Target="{to}"/>' for i, (kind, to) in enumerate(a, 1)) + '</Relationships>'
    cells = lambda **a: ''.join(f'<Cell N="{n}" V="{x}"/>' for n, x in a.items())
    row = lambda i, kind, x, y: f'<Row T="{kind}" IX="{i}">{cells(X=x, Y=y)}</Row>'
    corners = ((0, 0), (2, 0), (2, 1), (0, 1), (0, 0))
    parts = {
        '[Content_Types].xml': '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                               '<Default Extension="xml" ContentType="application/xml"/><Override PartName="/visio/document.xml" ContentType="application/vnd.ms-visio.drawing.main+xml"/>'
                               '<Override PartName="/visio/pages/pages.xml" ContentType="application/vnd.ms-visio.pages+xml"/><Override PartName="/visio/pages/page1.xml" ContentType="application/vnd.ms-visio.page+xml"/></Types>',
        '_rels/.rels': links(('document', 'visio/document.xml')),
        'visio/document.xml': f'<VisioDocument xmlns="{main}" xmlns:r="{office}"><StyleSheets><StyleSheet ID="0" NameU="No Style" Name="No Style">{cells(LineWeight=0.01, LineColor=0, FillForegnd=1, FillPattern=1, LinePattern=1)}</StyleSheet></StyleSheets></VisioDocument>',
        'visio/_rels/document.xml.rels': links(('pages', 'pages/pages.xml')),
        'visio/pages/pages.xml': f'<Pages xmlns="{main}" xmlns:r="{office}"><Page ID="0" NameU="Page-1" Name="Page-1"><PageSheet LineStyle="0" FillStyle="0" TextStyle="0">{cells(PageWidth=8.5, PageHeight=11, PageScale=1, DrawingScale=1)}</PageSheet><Rel r:id="rId1"/></Page></Pages>',
        'visio/pages/_rels/pages.xml.rels': links(('page', 'page1.xml')),
        'visio/pages/page1.xml': f'<PageContents xmlns="{main}"><Shapes><Shape ID="1" Type="Shape" LineStyle="0" FillStyle="0" TextStyle="0">{cells(PinX=4, PinY=5, Width=2, Height=1, LocPinX=1, LocPinY=0.5)}'
                                 f'<Section N="Geometry" IX="0">{"".join(row(i, "LineTo" if i > 1 else "MoveTo", x, y) for i, (x, y) in enumerate(corners, 1))}</Section></Shape></Shapes></PageContents>',
    }
    box = io.BytesIO()
    with zipfile.ZipFile(box, 'w', zipfile.ZIP_DEFLATED) as z:
        for name, text in parts.items():
            z.writestr(name, '<?xml version="1.0" encoding="UTF-8"?>\n' + text)
    return box.getvalue()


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
    """What Drive's list does not open here: which page of the editor came, and did it say that the file is ready?"""
    threading.Thread(target=ThreadingHTTPServer(('0.0.0.0', 9000), Host).serve_forever, daemon=True).start()
    cases = {'a drawing': ('diagram', 'vsdx', drawing(), '/visioeditor/main/', {}, {}),
             'an empty form to fill in': ('pdf', 'pdf', v.new_file('pdf'), '/documenteditor/forms/', {'type': 'embedded'}, {'isForm': True, 'permissions': {'fillForms': True, 'edit': False}}),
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


def main(rounds):
    import versions_trial as v
    from playwright.sync_api import sync_playwright
    v.OUT.mkdir(exist_ok=True)
    files = {}
    if rounds:
        v.SITE = v.Site()
        v.SITE.people()
        files = {'spreadsheet': ('xlsx', v.t.book()), 'text': ('docx', v.new_file('docx')), 'presentation': ('pptx', v.new_file('pptx')), 'pdf': ('pdf', PDF)}
    chance, broke, tried, lost = random.Random(SEED), [], 0, []
    with sync_playwright() as play:
        if files:
            # the worker, and Chrome's cache, need a certificate Chrome trusts; here it trusts this one key
            key = subprocess.run('openssl pkey -in key.pem -pubout -outform der | openssl dgst -sha256 -binary | openssl base64', shell=True, cwd=v.WORK, check=True, capture_output=True, text=True).stdout.strip()
            browser = play.chromium.launch(channel='chrome', args=['--ignore-certificate-errors-spki-list=' + key])
            print('Chrome', browser.version, flush=True)

        def judge(p, name, said):
            nonlocal tried
            tried += 1
            if not said['opened']:
                broke.append(name)
                if p:
                    p.page.screenshot(path=str(v.OUT / f'start-{len(broke)}.png'))
            print('ok   ' if said['opened'] else 'WRONG', name, said, flush=True)
        for editor, (kind, data) in files.items():
            ident = v.SITE.put(f'start.{kind}', data)
            for part in LATE:
                p = person(v, Plain(browser))
                said = opened(p, ident, part)
                if not said['held back']:            # nothing was tried
                    lost.append(f'{editor}, {part} last')
                judge(p, f'{editor}, {part} last', said)
                p.context.close()
            p = person(v, browser)
            cache = p.context.new_cdp_session(p.page)
            for missing, number in [(part, n) for part in LATE for n in (1, 2, 3)] + [(None, n) for n in range(1, rounds + 1)]:
                name = f'{editor}, ' + (f'all in the cache but {missing} {number}' if missing else f'mixed cache {number}')
                try:
                    names = filled(p, ident, lambda said: judge(p, name + ', before it', said))
                    kept = frame(p).evaluate(CACHED, [n for n in names if f'/{missing}.js' not in n] if missing else chance.sample(names, chance.randint(11, 87)))
                    if missing and kept != len(names) - 1:
                        raise RuntimeError(f'{len(names) - kept} scripts taken out, not one')
                    cache.send('Network.clearBrowserCache')
                except Exception as problem:
                    lost.append(f'{name}: {str(problem)[:200]}')
                    continue
                said = opened(p, ident)
                judge(p, name, {**said, 'in the cache before': kept})
                if not missing and not 0 < kept < said['scripts'] and said['opened']:
                    lost.append(name + ': the cache was not mixed')
            p.context.close()
        others(v, play, judge)
    if lost:
        print('could not be tried: ' + '; '.join(lost))
    print(f'RESULT {len(broke)} of {tried} did not open' + (': ' + '; '.join(broke) if broke else ''))
    return 1 if broke or lost else 0


if __name__ == '__main__':
    sys.path.insert(0, str(HERE))
    if sys.argv[1:2] == ['kit'] and len(sys.argv) == 3:
        kit(sys.argv[2])
    else:
        sys.exit(main(0 if sys.argv[1:] == ['others'] else int(sys.argv[1]) if sys.argv[1:] else 4))
