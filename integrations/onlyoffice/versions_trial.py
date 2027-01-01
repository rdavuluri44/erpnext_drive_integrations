#!/usr/bin/env python3
"""Trial (P61): "Version history" in the editor, with the Drive release and the editor we pin, our own Desk page, Drive script and start page, in Chrome
with its pop-up blocker on. The versions must show in Drive's own tab, no window may open, and nothing typed may be lost.

Runs on GitHub only, beside an editor that `faults.py start` has started with our page (never "bare"); with or without our build of the script:

    versions_trial.py [part of a case's name]

It takes the example names (erp, drive, office .example.com) on the runner itself, nothing of ours is reached. It needs sudo (names, nginx), openssl and Chrome.
Written with AI assistance (Claude Code).
"""
import hashlib
import http.client
import http.server
import io
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'integrations/file-archive'), str(HERE)]
import drive_trial as d  # noqa: E402
import filter_trial as t  # noqa: E402

OCIS = ('9.0.0-rc.3', '439fb06befcea7c8af2114ab556c0a245fbef510a5904e5fea7a902504b62d6b')
DESK, DRIVE, OFFICE = ('https://%s.example.com' % n for n in ('erp', 'drive', 'office'))
SCRIPT_AT = '/assets/apps/cloud-workspace/workspace-20261231-erp.js'
HERE_IS = '127.0.0.1'        # the names lead here, and only here do we listen: GitHub's computer can have a program of its own on another 127 address
OUT, WORK = Path('out'), Path(tempfile.mkdtemp(prefix='versions-'))
MANAGER, EDITOR, READER = '312c0871-5ef7-4b3a-85b6-0e4074c64049', '58c63c02-1d89-4572-916a-870abc5a1b7d', 'a8d5fe5e-96e3-418d-825b-534dbdf22b99'
PEOPLE = {n: (n, secrets.token_urlsafe(18) + 'aA1!') for n in ('asha', 'priya', 'arun')}
PANEL, DATE = '#oc-file-versions-sidebar', '[data-testid="file-versions-file-last-modified-date"]'
RESTORE = '[data-testid="file-versions-revert-button"]'
NGINX = """
worker_processes 2; error_log %(w)s/nginx.log; pid %(w)s/nginx.pid;
events { worker_connections 512; }
http {
 access_log off; client_max_body_size 0; proxy_buffering off; proxy_read_timeout 600s; include /etc/nginx/mime.types;
 map $http_upgrade $up { default upgrade; '' close; }
 ssl_certificate %(w)s/cert.pem; ssl_certificate_key %(w)s/key.pem;
 proxy_http_version 1.1; proxy_set_header Host $host; proxy_set_header Upgrade $http_upgrade; proxy_set_header Connection $up;
 proxy_set_header X-Forwarded-Proto https; proxy_set_header X-Forwarded-Host $host;
 server { listen %(here)s:443 ssl; server_name erp.example.com; root %(w)s/desk; }
 server { listen %(here)s:443 ssl; server_name drive.example.com; proxy_hide_header X-Frame-Options; location = %(at)s { alias %(w)s/workspace.js; } location / { proxy_pass http://127.0.0.1:9200; } }
 server { listen %(here)s:443 ssl; server_name office.example.com; location / { %(office)s; } }
}
"""


def run(*a, **k):
    done = subprocess.run(a, capture_output=True, text=True, **k)
    if done.returncode:
        raise SystemExit(f'{a[0]} {a[1]} failed: ' + done.stderr[-1500:])
    return done.stdout


class Between(http.server.BaseHTTPRequestHandler):
    """Between the editor's server and Drive's connector: passes everything on, a written file only after `hold` seconds; the file can be opened meanwhile."""
    hold, held = 0, 0
    protocol_version = 'HTTP/1.1'

    def pass_on(self):
        self.close_connection = True
        if 'chunked' in self.headers.get('Transfer-Encoding', '').lower():
            body = b''
            while size := int(self.rfile.readline().split(b';')[0], 16):
                body += self.rfile.read(size)
                self.rfile.readline()
            self.rfile.readline()
        else:
            body = self.rfile.read(int(self.headers.get('Content-Length') or 0))
        if self.command == 'POST' and self.path.split('?')[0].endswith('/contents'):
            Between.held += 1
            time.sleep(Between.hold)
        there = http.client.HTTPConnection('127.0.0.1', 9310, timeout=120)
        try:
            there.request(self.command, self.path, body, {k: v for k, v in self.headers.items() if k.lower() not in ('transfer-encoding', 'content-length', 'connection')})
            answer = there.getresponse()
            data = answer.read()
        except OSError:                          # the connector is gone: no answer, as without us
            return
        self.send_response(answer.status)
        for k, v in answer.getheaders():
            if k.lower() not in ('transfer-encoding', 'content-length', 'connection', 'date'):
                self.send_header(k, v)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Connection', 'close')
        self.end_headers()
        self.wfile.write(data)
    do_GET = do_POST = pass_on

    def log_message(self, *a):
        pass


class Site:
    """Drive, its connector to the editor, and the names, on this computer."""
    def __init__(self):
        self.ocis, self.connector = WORK / 'ocis', None
        with urllib.request.urlopen(f'https://github.com/owncloud/ocis/releases/download/v{OCIS[0]}/ocis-{OCIS[0]}-linux-amd64', timeout=300) as answer:
            data = answer.read()
        if hashlib.sha256(data).hexdigest() != OCIS[1]:
            raise SystemExit('the Drive release is not the one we pin')
        self.ocis.write_bytes(data)
        self.ocis.chmod(0o755)
        run('sudo', 'tee', '-a', '/etc/hosts', input=HERE_IS + ' erp.example.com drive.example.com office.example.com\n')
        run('openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '2', '-subj', '/CN=example.com', '-addext',
            'subjectAltName=DNS:erp.example.com,DNS:drive.example.com,DNS:office.example.com', '-keyout', str(WORK / 'key.pem'), '-out', str(WORK / 'cert.pem'))
        (WORK / 'workspace.js').write_bytes((ROOT / 'integrations/drive/workspace.js').read_bytes())
        # The Desk's page comes from this computer too: Chrome lets no page without an address of its own show one from here in a frame
        from tests import test_desk_windows_client as wc
        (WORK / 'desk').mkdir()
        for name in PEOPLE:
            page = wc.render(wc.APPS)
            assert '"drive": ["asha"]' in page
            (WORK / f'desk/{name}.html').write_text(page.replace('"drive": ["asha"]', f'"drive": ["{name}"]'), encoding='utf-8')
        run('chmod', '-R', 'a+rX', str(WORK))
        self.proxy()
        config = ROOT / 'integrations/drive/config'
        web = json.loads((config / 'web-with-picker.json').read_text())
        web.update(theme=DRIVE + '/themes/owncloud/theme.json', scripts=[{'src': SCRIPT_AT, 'async': False}],
                   openIdConnect={'metadata_url': DRIVE + '/.well-known/openid-configuration', 'authority': DRIVE, 'client_id': 'web', 'response_type': 'code',
                                  'scope': 'openid profile email'})
        (WORK / 'web.json').write_text(json.dumps(web))
        self.admin = ('admin', secrets.token_urlsafe(18))
        self.env = {**os.environ, 'OCIS_BASE_DATA_PATH': str(WORK / 'data'), 'OCIS_CONFIG_DIR': str(WORK / 'config'), 'OCIS_URL': DRIVE, 'OCIS_INSECURE': 'true',
                    'PROXY_HTTP_ADDR': '127.0.0.1:9200', 'PROXY_TLS': 'false', 'PROXY_ENABLE_BASIC_AUTH': 'true', 'IDM_ADMIN_PASSWORD': self.admin[1],
                    'OCIS_LOG_LEVEL': 'error', 'POSTPROCESSING_DELAY': '3s',      # Drive takes this long over each written file, as with a virus scan
                    'OCIS_ENABLE_PUBLIC_SHARING': 'false', 'WEB_UI_CONFIG_FILE': str(WORK / 'web.json'),
                    'PROXY_CSP_CONFIG_FILE_LOCATION': str(config / 'csp.yaml')}
        run(str(self.ocis), 'init', '--insecure', 'true', env=self.env)
        (WORK / 'config/app-registry.yaml').write_bytes((config / 'app-registry.yaml').read_bytes())
        self.log = open(WORK / 'drive.log', 'ab')
        self.server = subprocess.Popen([self.ocis, 'server'], env=self.env, stdout=self.log, stderr=self.log)
        d.BASE = DRIVE
        self.wait(lambda: d.call(self.admin, 'GET', '/graph/v1.0/me/drives')[0] == 200, 'Drive did not start')
        threading.Thread(target=http.server.ThreadingHTTPServer(('0.0.0.0', 9300), Between).serve_forever, daemon=True).start()
        self.connect()

    def wait(self, right, what, seconds=150):
        end = time.time() + seconds
        while True:
            try:
                if right():
                    return
            except OSError:
                pass
            if time.time() > end:
                self.log.flush()
                raise SystemExit(what + ':\n' + (WORK / 'drive.log').read_text(errors='replace')[-3000:])
            time.sleep(1)

    def connect(self):
        """The connector (WOPI), a program of its own as in the stack; without it the editor can write nothing to Drive."""
        self.connector = subprocess.Popen([self.ocis, 'collaboration', 'server'], stdout=self.log, stderr=self.log, env={
            **self.env, 'COLLABORATION_APP_NAME': 'OnlyOffice', 'COLLABORATION_APP_PRODUCT': 'OnlyOffice', 'COLLABORATION_APP_ADDR': OFFICE,
            'COLLABORATION_APP_INSECURE': 'true', 'COLLABORATION_WOPI_SRC': 'http://office-collaboration:9300', 'COLLABORATION_HTTP_ADDR': '127.0.0.1:9310',
            'COLLABORATION_GRPC_ADDR': '127.0.0.1:9301', 'COLLABORATION_CS3API_DATAGATEWAY_INSECURE': 'true'})
        self.wait(lambda: b'OnlyOffice' in d.call(self.admin, 'GET', '/app/list')[2], 'the editor is not known to Drive')
        time.sleep(3)

    def proxy(self, office=True, first=True):
        """The names on this computer; `office`: the editor can be reached. Every connection of before is cut."""
        (WORK / 'nginx.conf').write_text(NGINX % {'here': HERE_IS, 'w': WORK, 'at': SCRIPT_AT, 'office': 'proxy_pass http://127.0.0.1:8080' if office else 'return 502'})
        if not first:
            run('sudo', 'nginx', '-c', str(WORK / 'nginx.conf'), '-s', 'stop')
            time.sleep(2)
        else:       # GitHub's computer can come with an nginx that already runs and holds the addresses; without one this does nothing
            subprocess.run(['sudo', 'systemctl', 'stop', 'nginx'], stderr=subprocess.DEVNULL)
            if os.environ.get('GITHUB_ACTIONS'):       # it does not come back by itself; on a computer of somebody's own that is not ours to set
                subprocess.run(['sudo', 'systemctl', 'mask', '--runtime', 'nginx'], stderr=subprocess.DEVNULL)
            for left in range(30, -1, -1):       # and yet the address was taken in two jobs of one run, not known by whom: wait, and then name it
                holds = subprocess.run(['sudo', 'ss', '-Hltnp', 'sport = :443'], capture_output=True, text=True).stdout.splitlines()
                holds = '; '.join(line for line in holds if line.split()[3].rsplit(':', 1)[0] in (HERE_IS, '0.0.0.0', '*', '[::]'))
                if not holds:
                    break
                if left in (30, 0):
                    print('port 443 is taken by: ' + holds, flush=True)
                time.sleep(2)
        run('sudo', 'nginx', '-c', str(WORK / 'nginx.conf'))

    def cut(self):
        self.connector.kill()
        self.connector.wait(30)

    def people(self):
        ids = {}
        for name, who in PEOPLE.items():
            d.graph(self.admin, 'POST', 'v1.0/users', {'displayName': name.title(), 'onPremisesSamAccountName': name, 'mail': name + '@example.com',
                                                       'passwordProfile': {'password': who[1]}})
            ids[name] = d.graph(who, 'GET', 'v1.0/me')['id']
        self.space = d.graph(self.admin, 'POST', 'v1.0/drives', {'name': 'Project one'})['id']
        for name, role in (('asha', MANAGER), ('priya', EDITOR), ('arun', READER)):
            d.graph(self.admin, 'POST', f'v1beta1/drives/{self.space}/root/invite',
                    {'recipients': [{'objectId': ids[name], '@libre.graph.recipient.type': 'user'}], 'roles': [role]})
        time.sleep(2)

    def put(self, name, data):
        """A file of the project, once Drive is done with it; its id."""
        self.at = f'/dav/spaces/{self.space}/{name}'
        status = d.call(PEOPLE['asha'], 'PUT', self.at, data)[0]
        assert status in (201, 204), status
        time.sleep(1)
        for _ in range(60):
            said = d.props(PEOPLE['asha'], self.at)
            if '425 TOO EARLY' not in said:
                break
            time.sleep(.5)
        return re.search(r'<oc:fileid>([^<]+)', said)[1]

    def words(self):
        """The words inside the file as Drive has it now."""
        return inside(d.call(PEOPLE['asha'], 'GET', self.at)[2])


SITE = None


def inside(data):
    z = zipfile.ZipFile(io.BytesIO(data))
    return ' '.join(re.sub(r'<[^>]+>', ' ', z.read(n).decode('utf-8', 'replace')) for n in z.namelist() if n.endswith('.xml'))


def new_file(kind):
    """An empty document as the editor itself makes it."""
    run('docker', 'cp', f'editor:/var/www/onlyoffice/documentserver/document-templates/new/en-US/new.{kind}', str(WORK / f'new.{kind}'))
    return (WORK / f'new.{kind}').read_bytes()


class Person:
    """Somebody in a browser of their own: signed in to Drive, a file open in the Desk or in Drive alone."""
    def __init__(self, browser, name='asha', desk=True):
        from tests import test_desk_windows_client as wc
        self.name, self.desk, self.windows = name, desk, []
        self.context = browser.new_context(ignore_https_errors=True, locale='en-US', viewport={'width': 1500, 'height': 900})
        self.page = self.context.new_page()
        self.context.on('page', lambda p: self.windows.append(p.url or 'a window'))
        steps, self.failed = [], []
        self.page.on('pageerror', lambda e: self.failed.append('error: ' + str(e)[:200]))
        self.page.on('response', lambda r: self.failed.append(f'{r.status} {r.url[:120]}') if r.status >= 400 and 'office.' in r.url else None)
        self.page.on('websocket', lambda w: w.on('close', lambda _: self.failed.append('closed ' + w.url[:90])))
        self.page.on('requestfailed', lambda r: self.failed.append(f'{r.url[:90]}: {r.failure}') if r.is_navigation_request() else None)

        def desk_answers(route):
            url = route.request.url
            if '//sso.example.com/' in url:
                return wc.silent(route, 'yes', steps)
            if '/mail-signed-in' in url:
                while steps:
                    steps.pop().abort()
                return route.fulfill(status=200, content_type='text/html; charset=utf-8', body=wc.ANSWER_PAGE)
            if '/place_holder' in url:
                return route.continue_(url=f'{DESK}/{name}.html')
            if '/api/' in url:
                return route.fulfill(status=200, content_type='application/json', body=json.dumps({'message': wc.HOME if 'inbox.home' in url else {'items': []}}))
            return route.fulfill(status=404, body='')
        for host in ('erp', 'sso', 'mail', 'chat'):
            self.context.route(f'https://{host}.example.com/**', desk_answers)
        self.page.goto(DRIVE + '/files/spaces/projects')
        self.page.fill('#oc-login-username', PEOPLE[name][0], timeout=60000)
        self.page.fill('#oc-login-password', PEOPLE[name][1])
        self.page.click('button[type=submit]')
        self.page.wait_for_selector('#web-nav-sidebar', timeout=60000)

    def rest(self, seconds):
        self.page.wait_for_timeout(seconds * 1000)

    def until(self, right, what, seconds=60):
        end = time.time() + seconds
        while True:
            try:
                found = right()
                if found:
                    return found
            except Exception:
                pass
            if time.time() > end:
                raise RuntimeError(f'{what}; frames: ' + str([f.url[:140] for f in self.page.frames]) + '; refused: ' + str(self.failed[-12:]))
            self.rest(.3)

    def open(self, ident):
        path = '/f/' + urllib.parse.quote(ident, safe='')
        self.page.goto((DESK + '/place_holder#drive:' if self.desk else DRIVE) + path)
        self.ready()

    def ready(self, others=()):
        self.editor = self.until(lambda: next((f for f in self.page.frames if f not in others and re.search(r'/(spreadsheet|document|presentation)editor/', f.url)), None), 'no editor', 120)
        self.until(lambda: self.js("()=>{const n=window.SSE||window.DE||window.PE,m=n.getController('LeftMenu');"
                                   "return !document.getElementById('loading-mask')&&!!m.api&&!!m.leftMenu.getMenu('file')}"), 'the editor did not get ready', 120)
        self.rest(8)

    def click(self, name):
        """A file opened as people do: a click on it in Drive's list."""
        others = [f for f in self.page.frames if '/spreadsheeteditor/' in f.url]
        self.until(lambda: self.seen(f'[data-test-resource-name="{name}"] >> nth=0'), name + ' is not in the list').locator(f'[data-test-resource-name="{name}"]').first.click()
        self.ready(others)

    def js(self, code, *a):
        return self.editor.evaluate(code, *a)

    def write(self, cell, text):
        self.js("c=>{Asc.editor.asc_findCell(c);Asc.editor.asc_enableKeyEvents(true)}", cell)
        self.page.keyboard.type(text)
        self.page.keyboard.press('Enter')

    def cell(self, cell):
        return self.js("c=>{Asc.editor.asc_findCell(c);return Asc.editor.asc_getCellInfo().asc_getText()}", cell)

    def type(self, text):
        """Typed as a person does, near the start of the file."""
        if 'spreadsheet' in self.editor.url:
            return self.write('B7', text)
        box = self.editor.locator('#editor_sdk').bounding_box()
        at = (box['x'] + box['width'] * .5, box['y'] + box['height'] * .4)
        if 'presentation' in self.editor.url:
            self.page.mouse.dblclick(*at)
        else:
            self.page.mouse.click(*at)
        self.page.keyboard.type(text)

    def unsaved(self):
        return self.js("()=>{const n=window.SSE||window.DE||window.PE,a=n.getController('LeftMenu').api;return a.asc_isDocumentModified?a.asc_isDocumentModified():a.isDocumentModified()}")

    def saved(self):
        """What was typed is with the editor's server."""
        self.until(lambda: not self.unsaved(), 'not saved')
        self.rest(1)

    def press(self):
        """Version history at once, as the button in the head line asks for it."""
        self.js("()=>{const n=window.SSE||window.DE||window.PE;n.getController('LeftMenu').clickMenuFileItem(null,'history')}")

    def history(self, by='menu', text=None):
        """Presses Version history, with `text` typed just before. Says whether it was still unsaved at the press."""
        line = '#fm-btn-history' if by == 'menu' else '#slot-btn-history button'
        if by != 'menu':
            self.editor.click('a[data-tab="review"]')
            self.editor.wait_for_selector(line, state='visible')
        if text:
            self.type(text)
        if by == 'menu':
            self.editor.click('a[data-tab="file"]')
            self.editor.wait_for_selector(line, state='visible')
        was = self.unsaved()
        self.editor.click(line)
        return was

    def dismiss(self):
        self.js("()=>{const b=document.querySelector('.asc-window .btn.primary, .asc-window button.primary');b&&b.click()}")
        self.rest(1)

    def seconds(self, limit=60):
        """How long until Drive comes to the front; None: it did not."""
        begun = time.time()
        while time.time() - begun < limit:
            if self.tabs()[0] == ['Drive', True]:
                return round(time.time() - begun)
            self.rest(.3)
        return None

    def back(self):
        """To the file again, by its tab."""
        self.page.click('.ph-ftab-name >> nth=1')     # the first is Drive
        self.until(lambda: self.tabs()[0] == ['Drive', False], 'the file did not come back')
        self.js("()=>Asc.editor.asc_enableKeyEvents(true)")
        self.rest(1)

    def question(self):
        """What stands in ONLYOFFICE's own windows."""
        try:
            return self.js("()=>[...document.querySelectorAll('.asc-window')].filter(e=>e.getBoundingClientRect().width).map(e=>e.innerText.trim().replace(/\\s+/g,' ')).join(' | ')")
        except Exception:
            return ''

    def status(self):
        return self.js("()=>(document.querySelector('.statusbar')||{innerText:''}).innerText.replace(/\\s+/g,' ')")

    def drive(self):
        """Drive's own page: the Desk's first Drive frame, or the page itself."""
        return next((f for f in self.page.frames if f.name == 'place-holder-drive'), None) if self.desk else self.page.main_frame

    def seen(self, what):
        f = self.drive()
        return f if f and f.locator(what).is_visible() else None

    def versions(self, seconds=60):
        """How many versions Drive shows, once its panel is there."""
        f = self.until(lambda: self.seen(PANEL), 'the versions did not show', seconds)
        self.until(lambda: f.locator(DATE).count() or f.locator('[data-testid="file-versions-no-versions"]').count(), 'the list stayed empty', 20)
        return f.locator(DATE).count()

    def tabs(self):
        """Drive's own page and the files', and which of them is in front."""
        return self.page.evaluate("()=>[...document.querySelectorAll('iframe')].filter(f=>/^place-holder-drive/.test(f.name)).map(f=>[f.name==='place-holder-drive'?'Drive':'file',!f.hidden])")

    def blocked(self):
        """Chrome's blocker is really on: a window without a click is not given."""
        self.page.evaluate("()=>{setTimeout(()=>{window.GOT=String(!!window.open('about:blank'))},7000)}")
        self.rest(8)
        return self.page.evaluate('window.GOT') == 'false'

    def picture(self, name):
        self.page.screenshot(path=OUT / f'{name}.png')


def shown(p, name, **more):
    said = {'versions': p.versions(), 'windows': p.windows, 'question': p.question(), **more}
    p.picture(name)
    return said


def fine(s, **more):
    return s['versions'] > 0 and not s['windows'] and not s['question'] and all(s.get(k) == v for k, v in more.items())


def alone(browser, name, kind='xlsx'):
    p = Person(browser)
    p.open(SITE.put(f'{name}.{kind}', t.book() if kind == 'xlsx' else new_file(kind)))
    said = shown(p, name, unsaved=p.history(text='typedbyasha'))
    said.update({'in the file': 'typedbyasha' in re.sub(r'\s', '', SITE.words()), 'tabs': p.tabs(), 'blocker': p.blocked()})
    return said


ALONE = {'unsaved': True, 'blocker': True, 'tabs': [['Drive', True], ['file', False]], 'in the file': True}


def two(browser, name):
    ident = SITE.put(f'{name}.xlsx', t.book())
    a, b = Person(browser), Person(browser, 'priya')
    a.open(ident)
    b.open(ident)
    b.write('B9', 'typedbypriya')
    said = shown(a, name, unsaved=a.history('button', 'typedbyasha'))
    words = SITE.words()
    said.update({'in the file': ['typedbyasha' in words, 'typedbypriya' in words],
                 'the colleague': [b.question(), b.windows, b.tabs()[-1], b.cell('B7')]})
    b.write('B11', 'stillworks')
    b.history()
    said.update({'then the colleague': b.versions(), 'and theirs': 'stillworks' in SITE.words()})
    b.picture(name + '-second')
    return said


def reader(browser, name):
    ident = SITE.put(f'{name}.xlsx', t.book())
    SITE.put(f'{name}.xlsx', t.book())
    p = Person(browser, 'arun')
    p.open(ident)
    p.history()
    f = p.until(lambda: p.seen('#app-sidebar'), 'nothing showed')
    p.rest(4)
    said = {'windows': p.windows, 'question': p.question(), 'tabs': p.tabs(), 'versions panel': f.locator(PANEL).count(), 'restore': f.locator(RESTORE).count(),
            'side': re.sub(r'\s+', ' ', f.locator('#app-sidebar').inner_text())[:200]}
    p.picture(name)
    return said


def not_written(browser, name):
    p = Person(browser)
    p.open(SITE.put(f'{name}.xlsx', t.book()))
    SITE.cut()
    try:
        p.history(text='typedbyasha')
        p.until(p.question, 'the editor said nothing', 90)
        said = {'the editor says': p.question(), 'tabs': p.tabs(), 'windows': list(p.windows), 'still there': p.cell('B7')}
        p.picture(name)
    finally:
        SITE.connect()
    p.dismiss()
    p.write('B9', 'typedlater')
    p.history()
    said['later'] = p.versions(90)
    words = SITE.words()
    said['in the file'] = ['typedbyasha' in words, 'typedlater' in words]
    return said


def restored(browser, name):
    """Not changed by us, only written down: a version set back while the file is open in the editor, and after it was closed."""
    ident, p, taken = SITE.put(f'{name}.xlsx', t.book()), Person(browser), []
    p.page.on('response', lambda r: taken.append([r.status, r.url.split('/v/')[-1]]) if r.request.method == 'COPY' else None)
    p.open(ident)

    def kept():
        """Drive's versions of the file, newest first, and whether each holds what was typed."""
        return [[at.split('/v/')[-1], 'typedbyasha' in inside(d.call(PEOPLE['asha'], 'GET', at)[2])] for at in d.versions(PEOPLE['asha'], ident)]
    p.history(text='typedbyasha')
    said, f = {'versions': p.versions(), 'windows': p.windows, 'question': p.question()}, p.drive()
    old = next(v for v, typed in kept() if not typed)
    f.locator(RESTORE).first.click()
    p.rest(5)
    said.update({'answer while open': [s for s, _ in taken], 'the person is told': re.sub(r'\s+', ' ', ' '.join(f.locator('.oc-notification-message').all_inner_texts()))[:200],
                 'typed is still in the file': 'typedbyasha' in SITE.words()})
    p.picture(name)
    taken.clear()
    p.page.evaluate("()=>document.querySelectorAll('iframe').forEach(f=>{if(/^place-holder-drive-file/.test(f.name))f.remove()})")
    for _ in range(24):                          # the editor lets the file go some seconds after it was closed; the old version is asked for by its name
        p.rest(5)
        status = d.call(PEOPLE['asha'], 'COPY', f'/remote.php/dav/meta/{ident}/v/{old}', headers={'Destination': DRIVE + SITE.at})[0]
        if status < 300:
            break
    said.update({'answer after closing': status, 'kept': kept(), 'then in the file': 'typedbyasha' in SITE.words()})
    p.rest(30)                                   # nothing of the editor's comes afterwards
    said.update({'half a minute later': 'typedbyasha' in SITE.words()})
    return said


def clicked(browser, name):
    """Every day: Drive's page is there, the file is opened from its list; again after its panel was closed; then a second file of the folder."""
    first, second = f'{name}-a.xlsx', f'{name}-b.xlsx'
    SITE.put(second, t.book())
    at_second = SITE.at
    SITE.put(first, t.book())
    p = Person(browser)
    p.page.goto(DESK + '/place_holder#drive')
    f = p.until(p.drive, 'no Drive')
    f.get_by_text('Project one', exact=True).first.click(timeout=60000)
    p.click(first)
    file_page = p.editor
    p.history(text='typedbyasha')

    def panel():
        return re.sub(r'\s+', ' ', p.drive().locator('#app-sidebar').inner_text())
    said = {'versions': p.versions(), 'windows': p.windows, 'question': p.question(), 'of the file': first in panel(), 'in the file': ['typedbyasha' in SITE.words()]}
    f.locator('#app-sidebar .header__close:visible').first.click()
    p.until(lambda: not p.seen(PANEL), 'the panel stayed')
    p.page.click(f'.ph-ftab-name:has-text("{first}")')
    p.rest(1)
    p.js("()=>Asc.editor.asc_enableKeyEvents(true)")
    p.write('B9', 'typedagain')
    p.history()
    said.update({'again': p.versions(), 'of the same file': first in panel()})
    said['in the file'].append('typedagain' in SITE.words())
    p.picture(name + '-again')
    p.click(second)
    p.history(text='typedbyasha')
    p.until(lambda: p.seen(PANEL) and second in panel(), 'no versions of the second file')
    said.update({'second': p.versions(), 'tabs': p.tabs(), 'editors': [file_page is not p.editor]})
    SITE.at = at_second
    said['in the file'].append('typedbyasha' in SITE.words())
    p.picture(name)
    return said


def slow(browser, name):
    """The server answers only after 8 seconds: Drive must not show the versions before the newest one is in it."""
    p = Person(browser)
    p.open(SITE.put(f'{name}.xlsx', t.book()))
    p.type('typedbyasha')
    p.saved()
    run('docker', 'pause', 'editor')
    try:
        p.press()
        p.rest(8)
        early = p.tabs()
    finally:
        run('docker', 'unpause', 'editor')
    said = shown(p, name)
    said.update({'while it waits': early, 'in the file': 'typedbyasha' in SITE.words()})
    return said


def together(browser, name):
    """Two people press at the same moment: the second one's change is written by the first one's press."""
    ident = SITE.put(f'{name}.xlsx', t.book())
    a, b = Person(browser), Person(browser, 'priya')
    a.open(ident)
    b.open(ident)
    a.type('typedbyasha')
    a.saved()
    b.press()
    a.press()
    said = shown(a, name)
    said.update({'in the file': 'typedbyasha' in SITE.words(), 'the other': b.versions()})
    return said


def line_lost(browser, name):
    p = Person(browser)
    p.open(SITE.put(f'{name}.xlsx', t.book()))
    p.type('typedbyasha')
    p.saved()
    SITE.proxy(office=False, first=False)
    try:
        p.press()
        p.rest(20)
        said = {'without the line': p.tabs(), 'windows': p.windows, 'still there': p.cell('B7')}
        p.picture(name)
    finally:
        SITE.proxy(first=False)

    def back():
        p.press()
        p.rest(5)
        return p.seen(PANEL)
    p.until(back, 'no versions after the line came back', 120)
    said.update({'later': p.versions(), 'in the file': 'typedbyasha' in SITE.words()})
    return said


def repeated(browser, name):
    """The automatic write fails; pressed, it fails again; the connection is back; pressed without any new change: the server repeats that write."""
    p = Person(browser)
    p.open(SITE.put(f'{name}.xlsx', t.book()))
    p.type('typedbyasha')
    p.saved()
    SITE.cut()
    try:
        p.until(p.question, 'the automatic write did not fail', 330)
        said = {'the editor says': p.question(), 'in the file before': 'typedbyasha' in SITE.words()}
        p.dismiss()
        p.press()                                # fails again
        p.until(p.question, 'the second failure was not told', 30)
        said.update({'and again': p.question(), 'then': p.tabs()[-1], 'signs': p.status()})
        p.picture(name + '-again')
        p.dismiss()
    finally:
        SITE.connect()
    begun = time.time()
    p.press()
    said.update(shown(p, name))
    said.update({'seconds': round(time.time() - begun), 'in the file': 'typedbyasha' in SITE.words(),
                 'status': p.status()})
    return said


def outside(browser, name):
    p = Person(browser, desk=False)
    p.open(SITE.put(f'{name}.xlsx', t.book()))
    said = shown(p, name, unsaved=p.history(text='typedbyasha'))
    said.update({'in the file': 'typedbyasha' in SITE.words(), 'where': urllib.parse.urlsplit(p.page.url).path})
    return said


def typed_on(browser, name):
    """Without the Desk Drive's page is the file's page: somebody who types on while Drive still checks the file is not taken away from it."""
    p = Person(browser, desk=False)
    p.open(SITE.put(f'{name}.xlsx', t.book()))
    p.page.evaluate("()=>{window.TOLD=0;addEventListener('message',e=>{if(e.data&&e.data.type==='versions')window.TOLD++})}")
    p.type('typedbyasha')
    p.press()
    p.until(lambda: p.page.evaluate('window.TOLD'), 'Drive was not told')
    p.write('B9', 'typedon')
    p.rest(8)
    said = {'stays': 'external' in urllib.parse.urlsplit(p.page.url).path, 'still there': [p.cell('B7'), p.cell('B9')], 'windows': p.windows}
    p.press()
    said.update({'then': p.versions(), 'in the file': 'typedon' in SITE.words()})
    p.picture(name)
    return said


def at_once(browser, name):
    """Ctrl+S and Version history in the same moment, right after typing."""
    p = Person(browser)
    p.open(SITE.put(f'{name}.xlsx', t.book()))
    p.type('typedbyasha')
    p.page.keyboard.press('Control+s')
    p.press()
    said = shown(p, name)
    said.update({'in the file': 'typedbyasha' in SITE.words()})
    return said


def before(browser, name):
    """Only looking: a file nobody changed; then one that a colleague changed, who is still there and whose change is in Drive already."""
    ident = SITE.put(f'{name}.xlsx', t.book())
    a = Person(browser)
    a.open(ident)
    a.press()
    said = {'nobody changed it': a.seconds()}
    a.back()
    a.type('typedbyasha')
    a.press()
    said['in the file'] = bool(a.seconds()) and 'typedbyasha' in SITE.words()
    a.back()
    b = Person(browser, 'priya')
    b.open(ident)
    b.press()
    said.update({'just come': b.seconds(), 'versions': b.versions(), 'windows': b.windows, 'question': b.question()})
    b.back()
    b.press()
    said['later'] = b.seconds()
    b.picture(name)
    return said


def colleague_types(browser, name):
    """The write takes 15 seconds and a colleague types all the time."""
    ident = SITE.put(f'{name}.xlsx', t.book())
    a, b = Person(browser), Person(browser, 'priya')
    a.open(ident)
    b.open(ident)
    a.type('typedbyasha')
    a.saved()
    Between.hold, early = 15, []
    try:
        a.press()
        for i in range(12):
            b.write(f'C{i + 5}', f'colleague{i}')
            early.append([a.tabs()[0], a.question()])
    finally:
        Between.hold = 0
    said = {'while it writes': [early[0], early[-1], len(early)], 'after': a.seconds()}
    said.update(shown(a, name))
    said.update({'in the file': 'typedbyasha' in SITE.words(), 'the colleague': [b.question(), b.cell('C16')]})
    return said


def begun_before(browser, name):
    """The one thing not known: a colleague's write began before this person came and lasts long. What each of them then sees."""
    ident = SITE.put(f'{name}.xlsx', t.book())
    a, b = Person(browser), Person(browser, 'priya')
    a.open(ident)
    a.type('typedbyasha')
    a.saved()
    Between.hold, Between.held = 55, 0
    try:
        a.press()
        a.until(lambda: Between.held, 'nothing was written')
        begun = time.time()
        b.open(ident)
        b.press()
        said = {'b waits': b.seconds(), 'the write runs': round(time.time() - begun), 'newest in Drive then': 'typedbyasha' in SITE.words(), 'the first person then': a.tabs()[-1]}
        b.rest(4)
        said.update({'b sees': re.sub(r'\s+', ' ', b.drive().locator('#app-sidebar').inner_text())[:200], 'question': b.question()})
        b.picture(name)
        said['the first person at the end'] = a.seconds(70) is not None
    finally:
        Between.hold = 0
    said.update({'versions': a.versions(), 'windows': a.windows + b.windows, 'in the file': 'typedbyasha' in SITE.words()})
    return said


CASES = {
    'a spreadsheet with unsaved changes, by the File menu': (alone, lambda s: fine(s, **ALONE)),
    'two people in the file, by the button': (two, lambda s: fine(s, unsaved=True) and s['in the file'] == [True, True]
                                              and s['the colleague'] == ['', [], ['file', True], 'typedbyasha'] and s['then the colleague'] > 0 and s['and theirs']),
    'a text document': (lambda b, n: alone(b, n, 'docx'), lambda s: fine(s, **ALONE)),
    'a presentation': (lambda b, n: alone(b, n, 'pptx'), lambda s: fine(s, **ALONE)),
    'somebody who may only read': (reader, lambda s: not s['windows'] and not s['question'] and s['tabs'][0] == ['Drive', True] and not s['restore']),
    'Drive in a tab of its own, without the Desk': (outside, lambda s: fine(s, unsaved=True, **{'in the file': True}) and s['where'].startswith('/files/')),
    'an old version set back while the file is open': (restored, lambda s: fine(s) and s['answer while open'] == [423] and s['typed is still in the file']
                                                       and s['answer after closing'] in (201, 204) and not s['then in the file'] and not s['half a minute later']),
    'opened from Drive\'s list, again after closing the panel, a second file': (clicked, lambda s: fine(s) and s['of the file'] and s['again'] > s['versions']
                                                                            and s['of the same file'] and s['second'] > 0 and s['in the file'] == [True] * 3
                                                                            and s['tabs'] == [['Drive', True], ['file', False], ['file', False]]),
    'a slow server': (slow, lambda s: fine(s, **{'in the file': True}) and s['while it waits'][-1] == ['file', True]),
    'two people press at once': (together, lambda s: fine(s, **{'in the file': True}) and s['the other'] > 0),
    'Drive in a tab of its own, typed on while Drive checks the file': (typed_on, lambda s: s['stays'] and s['still there'] == ['typedbyasha', 'typedon'] and not s['windows']
                                                                       and s['then'] > 0 and s['in the file']),
    'Ctrl+S and Version history at once': (at_once, lambda s: fine(s, **{'in the file': True})),
    'only looking, also after a colleague\'s work': (before, lambda s: fine(s, **{'in the file': True}) and s['nobody changed it'] is not None and s['nobody changed it'] < 8
                                                    and s['just come'] is not None and s['just come'] < 33 and s['later'] is not None and s['later'] < 8),
    'a slow write while a colleague types all the time': (colleague_types, lambda s: fine(s, **{'in the file': True}) and s['while it writes'] == [[['Drive', False], '']] * 2 + [12]
                                                          and s['after'] is not None and s['the colleague'] == ['', 'colleague11']),
    'a colleague\'s long write that began before this person came': (begun_before, lambda s: fine(s, **{'in the file': True}) and s['b waits'] is not None and s['the first person at the end']),
    # these cut something off, so they come last
    'the file cannot be written to Drive': (not_written, lambda s: s['the editor says'] and s['tabs'][-1] == ['file', True] and not s['windows']
                                            and s['still there'] == 'typedbyasha' and s['later'] > 0 and s['in the file'] == [True, True]),
    'the line is lost': (line_lost, lambda s: s['without the line'][-1] == ['file', True] and not s['windows'] and s['still there'] == 'typedbyasha' and s['later'] > 0 and s['in the file']),
    'the automatic write failed before': (repeated, lambda s: fine(s, **{'in the file': True, 'in the file before': False}) and s['the editor says'] and s['seconds'] < 40
                                          and 'Saving' not in s['status'] and s['and again'] and s['then'] == ['file', True] and 'Saving' not in s['signs']),
}


def main():
    global SITE
    cases = {n: c for n, c in CASES.items() if not sys.argv[1:] or sys.argv[1] in n}
    if not cases:
        raise SystemExit('No case fits. Say a part of: ' + '; '.join(CASES))
    from playwright.sync_api import sync_playwright
    OUT.mkdir(exist_ok=True)
    SITE = Site()
    SITE.people()
    failed, broke, tries, before = [], [], 0, t.in_log()
    with sync_playwright() as play:
        # Playwright switches the blocker off by itself; here it stays on
        browser = play.chromium.launch(channel='chrome', ignore_default_args=['--disable-popup-blocking'])
        print('Chrome', browser.version, flush=True)
        for number, (name, (one, right)) in enumerate(cases.items(), 1):
            for attempt in (1, 2):               # a case that breaks is tried once more, for the log only: the run ends red all the same
                tries += 1
                try:
                    said = one(browser, f'versions-{number}-{attempt}')
                    good = bool(right(said))
                    break
                except Exception:
                    said, good = {'the trial broke': traceback.format_exc()[-1500:]}, False
                    broke.append(name)
                    print(f'broke {name}, attempt {attempt}: ' + str(said['the trial broke'])[-1400:], flush=True)
                    for i, page in enumerate([page for c in browser.contexts for page in c.pages]):
                        page.screenshot(path=OUT / f'versions-{number}-broke{attempt}-{i}.png')
                finally:
                    for c in browser.contexts:
                        c.close()
            print(('ok    ' if good else 'WRONG ') + name + '\n      ' + json.dumps(said), flush=True)
            if not good:
                failed.append(name)
    if t.in_log() != before:
        failed.append("the server's log has a changesError")
    SITE.log.flush()
    if failed:
        print('Drive said last:\n' + (WORK / 'drive.log').read_text(errors='replace')[-2500:])
    print(f'broke {len(broke)} of {tries}' + (': ' + '; '.join(broke) if broke else ''))
    print('RESULT', 'wrong: ' + '; '.join(failed) if failed else 'broke, see above' if broke else 'all right')
    return 1 if failed or broke else 0


if __name__ == '__main__':
    sys.exit(main())
