#!/usr/bin/env python3
"""TEST ONLY: the browser case's helper INSIDE the virtual PC (tcbrowser.py copies it there over the test shell).

It plays the parts the round has no real system for, in the PC's memory only (nothing is written to a disk, and a
release never carries this file):
  - a stand-in for the outside sites and the Desk: an HTTPS server on 127.0.0.1:443, with a throwaway certificate made
    for the round, for the names below (the Web app's and the PC's hosts files point them at 127.0.0.1). The sites'
    pages record every key and click they get (/ev), so a case can prove a site got none;
  - the test settings (two to eight sites, a Desk address), written through the image's own tcsettings.apply;
  - a way to look inside the two browsers: Chromium's DevTools port (the Web browser 9222, the kiosk 9223), opened by
    flags added to the browsers' flag files, with the Web browser's address limits widened for 127.0.0.1 only
    (its unit's address lists emptied for this start, and one nftables rule marked "tc-test").

    tcbrowser_pc.py setup N        the stand-in with N sites; restarts the Web app's service and the kiosk
                                   (setup N SCALE: and the display scale as the product sets it)
    tcbrowser_pc.py serve          the HTTPS server (started by setup as a transient unit)
    tcbrowser_pc.py rules          the "tc-test" nftables rule (again after the Web app made its table)
    tcbrowser_pc.py targets PORT   the browser's pages (JSON)
    tcbrowser_pc.py eval PORT MATCH EXPR      a JavaScript expression in the first page whose address holds MATCH
    tcbrowser_pc.py popup PORT MATCH          the Browser's tabs popup in that page (its closed shadow root, pierced)
    tcbrowser_pc.py click PORT MATCH X Y      a real left click at X,Y (CSS pixels) in that page
    tcbrowser_pc.py crash PORT MATCH          that page's or another site's frame's renderer crashes
    tcbrowser_pc.py load PORT MATCH URL SECONDS   opens URL in that page; its script and console errors meanwhile
    tcbrowser_pc.py events [SINCE]  the sites' recorded keys and clicks (JSON lines, from line SINCE)
    tcbrowser_pc.py focus          who has the keyboard: the focused window's user (kiosk or tcweb) and whether the Web
                                   window is on the screen
    tcbrowser_pc.py mark           the name over the Web window: the shipped tcmark's numbers for a sample line
    tcbrowser_pc.py print-state    PrintingEnabled in both policies, and the number of print jobs CUPS knows
    tcbrowser_pc.py journal SINCE REGEX   lines of this start's journal since SINCE (epoch) matching REGEX, counted
Prints one JSON object per command. Written with AI assistance (Claude Code).
"""
import base64
import http.server
import json
import math
import os
import re
import select
import socket
import ssl
import struct
import subprocess
import sys
import time
import urllib.request

LIB = '/usr/local/lib/thinclient'
HERE = '/run/tc-test'
EVENTS = HERE + '/events.jsonl'
CERT, KEY = HERE + '/cert.pem', HERE + '/key.pem'
DESK_HOST = 'desk.tcdesk.example'
# An app of the Desk (Chat, Mail, the ERP) in a frame of the Desk page: on another site than the Desk, as the Drive may
# be, so its frame has a renderer of its own, and allowed in the Desk window through allowed_hosts, as the apps are. The
# round's sites are the Web window's only: the kiosk's policy blocks them in a Desk frame ("Your organization doesn't
# allow you to view this site", round of 29 December 2026), so the Desk's frame cases use this host.
APP_DOMAIN = 'tcapp.example'
DESK_APP_HOST = 'www.' + APP_DOMAIN
DESK_REAL = HERE + '/desk-real.html'
# An app's upload button for the dialog cases: the title says what came back (picked N / cancel).
UPLOAD_PAGE = """<!doctype html><meta charset=utf-8><title>Upload</title><body style="font:20px sans-serif">
<p>Upload stand-in</p><input type=file id=f style="font-size:20px">
<script>f.onchange = () => { document.title = 'Upload picked ' + f.files.length + ' ' + (f.files[0] || {}).name; };
f.oncancel = () => { document.title = 'Upload cancel'; };
// as an app in the Desk says it is ready (session.js, no_mailbox.html): the Desk then takes its "Loading" cover off the
// frame; without it the cover stayed up to 20 seconds over the input, and the dialog cases' click landed on the cover
if (window.parent !== window) try { window.parent.postMessage({source: 'cloud-session', type: 'ready'},
                                                               location.origin); } catch (_) {}</script>"""
LETTERS = 'abcdefgh'
NAMES = ['Site Alpha', 'Site Bravo', 'Site Charlie', 'Site Delta', 'Site Echo', 'Site Foxtrot', 'Site Golf',
         'Site Hotel']
FIND_WORD = 'tcfindword'            # once on every stand-in page: Ctrl+F, then this word, shows "1/1"
WEB_PORT, KIOSK_PORT = 9222, 9223
KIOSK_POLICY = '/etc/chromium/policies/managed/thinclient.json'
WEB_POLICY = '/etc/thinclient-web/policy/web.json'
POLICIES = (KIOSK_POLICY, WEB_POLICY)


def site_host(i):
    return f'www.tcsite{LETTERS[i]}.example'


def sites(n):
    return [{'id': f'site-{LETTERS[i]}', 'name': NAMES[i], 'url': f'https://{site_host(i)}/p1',
             'hosts': [site_host(i)]} for i in range(n)]


def out(obj):
    print(json.dumps(obj), flush=True)


def sh(cmd, check=False):
    p = subprocess.run(cmd, shell=isinstance(cmd, str), capture_output=True, text=True)
    if check and p.returncode:
        raise RuntimeError(f'{cmd if isinstance(cmd, str) else " ".join(cmd)}: {(p.stderr or p.stdout).strip()[-300:]}')
    return p


# ---------------------------------------------------------------------------------------------------- the stand-in
PAGE = '''<!doctype html><meta charset="utf-8"><title>%(title)s</title>
<style>body{font:20px sans-serif;margin:40px}</style>
<h1>%(title)s</h1><p>Stand-in page for the thin-client round. %(word)s</p><p><a id="next" href="/p2">Next page</a></p>
<script>
const ev = (kind, e) => navigator.sendBeacon('/ev', JSON.stringify({kind, key: e.key || '', code: e.code || '',
  ctrl: !!e.ctrlKey, alt: !!e.altKey, shift: !!e.shiftKey, dp: !!e.defaultPrevented, t: Date.now()}));
window.addEventListener('keydown', (e) => ev('key', e), true);
window.addEventListener('mousedown', (e) => ev('click', e), true);
</script>'''

# The Desk stand-in: greets the thin client as the Desk does (consent-extension/desk-link.js: {source: 'desk', type:
# 'hello', can}), naming the keys of 28 December 2026 ("keys-1228") and the popup over the Web window ("over-1228",
# docs/guides/thin-clients.md section 7), and records, as kind "desk", every message the thin client posts to it
# ({source: 'thinclient', type: 'key', key}), the answers to its asks and its own key presses. The case drives it over
# DevTools: tcOver(box) asks {type: 'thinclient-over-ask', id, on: true, box} and, on ok, opens the popup's window with
# window.open('', name, 'popup,width=W,height=H') right after the answer (no key or click in this page: the kiosk policy's
# PopupsAllowedForUrls must let it through) and draws a stand-in popup that records its keys and clicks; when that
# window closes (the Desk's tcOverEnd(), or the thin client after a click outside) it posts on: false. On the key "home"
# it hides the Web window as the Desk does (POST /web/hide with the Web app's token). It switches nothing else.
DESK_CAN = ['keys-1228', 'over-1228']
DESK_PAGE = '''<!doctype html><meta charset="utf-8"><title>Desk stand-in</title>
<style>body{font:20px sans-serif;margin:40px}</style>
<h1>Desk stand-in</h1><p>Stand-in Desk for the thin-client round. %(word)s</p>
<script>
const rec = (o) => navigator.sendBeacon('/ev', JSON.stringify(Object.assign({kind: 'desk', t: Date.now()}, o)));
const hello = () => window.postMessage({source: 'desk', type: 'hello', can: %(can)s}, location.origin);
const answers = {};
let seq = 0, pop = null;
async function hide() {
  try {
    const r = await fetch('http://127.0.0.1:8768/web/hide', {method: 'POST',
      headers: {'X-Thinclient-Web-Token': window.thinclientWebToken || ''}});
    rec({type: 'hide', status: r.status});
  } catch (err) { rec({type: 'hide', status: 0}); }
}
window.addEventListener('message', (e) => {
  const d = e.data;
  if (e.source !== window || e.origin !== location.origin || !d || typeof d !== 'object') return;
  if (d.type === 'thinclient-over' && typeof d.id === 'string') {
    rec({type: 'over-answer', ok: d.ok === true, code: String(d.code || '')});
    const f = answers[d.id];
    if (f) { delete answers[d.id]; f(d); }
    return;
  }
  if (d.source !== 'thinclient') return;
  if (d.type === 'hello') { hello(); rec({type: 'hello'}); return; }
  rec({type: String(d.type || ''), key: String(d.key || '')});
  if (d.type === 'key' && d.key === 'home' && window.tcHideOnHome) hide();
});
window.addEventListener('keydown', (e) => rec({type: 'keydown', key: e.key || '', ctrl: !!e.ctrlKey}), true);
window.tcOver = (box) => new Promise((resolve) => {
  const id = 'tc' + (++seq);
  const late = setTimeout(() => { delete answers[id]; resolve({answer: null, opened: false, id}); }, 3000);
  answers[id] = (d) => {
    clearTimeout(late);
    if (d.ok !== true) { resolve({answer: d, opened: false, id}); return; }
    pop = window.open('', 'tcpop' + id, 'popup,width=' + box.width + ',height=' + box.height);
    if (pop) {
      pop.document.write('<!doctype html><title>Popup stand-in</title><body style="margin:0;background:#fff;' +
                         'font:18px sans-serif"><p>Popup stand-in</p><input id="i" autofocus>');
      pop.document.close();
      pop.addEventListener('keydown', (e) => rec({type: 'popup-key', key: e.key || ''}), true);
      pop.addEventListener('mousedown', () => rec({type: 'popup-click'}), true);
      const w = pop;
      const watch = setInterval(() => {
        if (!w.closed) return;
        clearInterval(watch);
        rec({type: 'popup-closed'});
        window.postMessage({type: 'thinclient-over-ask', id, on: false}, location.origin);
      }, 200);
    }
    resolve({answer: d, opened: !!pop, id, ratio: window.devicePixelRatio || 1,
             page: {x: window.screenX, y: window.screenY}});
  };
  window.postMessage({type: 'thinclient-over-ask', id, on: true, box}, location.origin);
});
window.tcHideOnHome = true;   // the case turns it off to see that the thin client does not hide by itself
window.tcOverEnd = () => { if (pop && !pop.closed) pop.close(); return true; };
hello();
</script>'''


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype='text/html; charset=utf-8'):
        data = body.encode()
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        host = (self.headers.get('Host') or '').split(':')[0]
        path = self.path.split('?', 1)[0].split('#', 1)[0]      # the Desk's start address carries a marker query
        if host == DESK_HOST and path == '/' and os.path.exists(DESK_REAL):
            return self._send(200, open(DESK_REAL, encoding='utf-8').read())     # our real Desk page (tcend_try render)
        if host == DESK_HOST and path == '/':
            return self._send(200, DESK_PAGE % {'word': FIND_WORD, 'can': json.dumps(DESK_CAN)})
        if path == '/upload':
            return self._send(200, UPLOAD_PAGE)
        if path in ('/', '/p1', '/p2'):
            title = host + (' page 2' if path == '/p2' else '')
            return self._send(200, PAGE % {'title': title, 'word': FIND_WORD})
        return self._send(404, 'not here')

    def do_POST(self):
        n = min(int(self.headers.get('Content-Length') or 0), 4096)
        body = self.rfile.read(n).decode(errors='replace')
        if self.path == '/ev':
            try:
                rec = json.loads(body)
            except ValueError:
                rec = {'kind': 'bad'}
            rec['host'] = (self.headers.get('Host') or '').split(':')[0]
            with open(EVENTS, 'a') as f:
                f.write(json.dumps(rec) + '\n')
        return self._send(204, '')


def serve():
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 443), Handler)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(CERT, KEY)
    srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
    srv.serve_forever()


def add_flags(path, flags):
    try:
        with open(path) as f:
            words = f.read().split()
    except OSError:
        words = []
    words += [w for w in flags if w not in words]
    with open(path, 'w') as f:
        f.write(' '.join(words) + '\n')


def add_hosts(path, names):
    with open(path) as f:
        text = f.read()
    extra = ''.join(f'127.0.0.1\t{n}\n' for n in names if n not in text)
    with open(path, 'a') as f:
        f.write(extra)


def settings_raw(n):
    """The round's settings: the Desk, its allowed hosts (the Desk's parent domain, as the image gives it when none
    are set, and the app's domain), and N sites of the Web window."""
    return {'desk_url': f'https://{DESK_HOST}/', 'allowed_hosts': [DESK_HOST.split('.', 1)[1], APP_DOMAIN],
            'web': {'sites': sites(n)}}


def stand_in_hosts(n):
    """Every name the stand-in answers for (the certificate's names and the hosts files' lines)."""
    return [DESK_HOST, DESK_APP_HOST] + [site_host(i) for i in range(n)]


def setup(n, scale=None):
    sys.path.insert(0, LIB)
    import tcsettings
    os.makedirs(HERE, exist_ok=True)
    open(EVENTS, 'a').close()
    raw = settings_raw(n)
    if scale:           # the display scale as the product sets it: --force-device-scale-factor in the browsers' flags
        raw['display_scale'] = float(scale)
    s = tcsettings.check(raw)          # the image's own checks: a refused test setting is a harness error, said here
    build = {}
    try:
        with open('/etc/thinclient/build.json') as f:
            build = json.load(f)
    except (OSError, ValueError):
        pass
    tcsettings.apply(s, '/', build)
    names = stand_in_hosts(n)
    add_hosts('/etc/thinclient-web/hosts', names)
    add_hosts('/etc/hosts', names)
    # the browsers trust the round's throwaway certificate and open their DevTools port on 127.0.0.1
    add_flags('/etc/thinclient-web/flags', [f'--remote-debugging-port={WEB_PORT}', '--ignore-certificate-errors'])
    add_flags('/etc/thinclient/browser-flags', [f'--remote-debugging-port={KIOSK_PORT}', '--ignore-certificate-errors'])
    # both policies forbid DevTools (DeveloperToolsAvailability 2), which also closes the DevTools port: allowed here,
    # in this started system's memory only; nothing else in the policies changes but the warning bar below
    # (PrintingEnabled stays as built)
    for pol in POLICIES:
        try:
            with open(pol) as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        # and no warning bar for the test's --ignore-certificate-errors: in the Browser it filled the strip's 40 px
        # window (its first window), so the strip's tabs were not on the screen (round 20261224-83990ca, the shots of
        # narrow and over); the warning is a test artefact, the image never carries that flag
        data.update({'DeveloperToolsAvailability': 1, 'RemoteDebuggingAllowed': True,
                     'CommandLineFlagSecurityWarningsEnabled': False})
        with open(pol, 'w') as f:
            json.dump(data, f, indent=2)
    # the Browser's unit may reach 127.0.0.1 (the stand-in's sites, its own DevTools port): its address lists emptied
    # for this start only (--runtime: under /run)
    sh(['systemctl', 'set-property', '--runtime', 'thinclient-web.service', 'IPAddressDeny=', 'IPAddressAllow='],
       check=True)
    sh(['systemctl', 'stop', 'tc-test-sites.service'])
    sh(['systemd-run', '--unit', 'tc-test-sites', '--collect', sys.executable, os.path.abspath(__file__), 'serve'],
       check=True)
    # not enrolled, the start page goes to the first-start page; the stand-in Desk is shown instead (thinclient-enrol's
    # two signs taken away, its page stopped), in this start only
    for sign in ('/run/thinclient/enrol-needed', '/usr/share/thinclient/pages/enrol-needed.js'):
        try:
            os.unlink(sign)
        except FileNotFoundError:
            pass
    sh(['systemctl', 'stop', 'thinclient-enrol-page.service'])
    sh(['systemctl', 'restart', 'thinclient-web-ctl.service'], check=True)
    sh(['systemctl', 'restart', 'thinclient-kiosk.service'], check=True)
    out({'setup': 'ok', 'sites': [x['id'] for x in sites(n)], 'desk': DESK_HOST})


def rules():
    have = sh('nft list chain inet thinclient_web out').stdout
    if 'tc-test' in have:
        return out({'rules': 'there'})
    if 'chain out' not in have:
        return out({'rules': 'no table yet'})
    for rule in (f'tcp sport {WEB_PORT} accept comment "tc-test"',
                 f'ip daddr 127.0.0.1 tcp dport {{ 443, {WEB_PORT} }} accept comment "tc-test"'):
        sh(f"nft insert rule inet thinclient_web out {rule}", check=True)
    out({'rules': 'added'})


# ---------------------------------------------------------------------------------------------------- DevTools
def targets(port, frames=False):
    """The browser's pages; with frames, also the frames that have a renderer of their own (another site's frame)."""
    kinds = ('page', 'app', 'other', 'webview') + (('iframe',) if frames else ())
    with urllib.request.urlopen(f'http://127.0.0.1:{port}/json/list', timeout=5) as r:
        return [t for t in json.load(r) if t.get('type') in kinds]


class WS:
    """A small WebSocket client (RFC 6455, text frames, client masking), enough for DevTools' JSON."""

    def __init__(self, url, timeout=10):
        m = re.match(r'ws://([^/:]+):(\d+)(/.*)', url)
        self.s = socket.create_connection((m.group(1), int(m.group(2))), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall((f'GET {m.group(3)} HTTP/1.1\r\nHost: {m.group(1)}:{m.group(2)}\r\nUpgrade: websocket\r\n'
                        f'Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n')
                       .encode())
        head = b''
        while b'\r\n\r\n' not in head:
            chunk = self.s.recv(4096)
            if not chunk:
                raise RuntimeError('DevTools closed the connection')
            head += chunk
        if b' 101 ' not in head.split(b'\r\n', 1)[0]:
            raise RuntimeError('DevTools refused: ' + head.split(b'\r\n', 1)[0].decode(errors='replace'))
        self.buf = head.split(b'\r\n\r\n', 1)[1]
        self.n = 0

    def _read(self, n):
        while len(self.buf) < n:
            chunk = self.s.recv(65536)
            if not chunk:
                raise RuntimeError('DevTools closed the connection')
            self.buf += chunk
        data, self.buf = self.buf[:n], self.buf[n:]
        return data

    def send(self, obj):
        data = json.dumps(obj).encode()
        n = len(data)
        head = bytes([0x81]) + (bytes([0x80 | n]) if n < 126 else
                                bytes([0x80 | 126]) + struct.pack('>H', n) if n < 65536 else
                                bytes([0x80 | 127]) + struct.pack('>Q', n))
        mask = os.urandom(4)
        self.s.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def recv(self):
        parts = b''
        while True:
            b0, b1 = self._read(2)
            n = b1 & 0x7f
            if n == 126:
                n = struct.unpack('>H', self._read(2))[0]
            elif n == 127:
                n = struct.unpack('>Q', self._read(8))[0]
            mask = self._read(4) if b1 & 0x80 else None
            data = self._read(n)
            if mask:
                data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
            op = b0 & 0x0f
            if op == 8:
                raise RuntimeError('DevTools closed the connection')
            if op in (9, 10):
                continue
            parts += data
            if b0 & 0x80:
                return json.loads(parts.decode())

    def call(self, method, params=None):
        self.n += 1
        self.send({'id': self.n, 'method': method, 'params': params or {}})
        while True:
            msg = self.recv()
            if msg.get('id') == self.n:
                if 'error' in msg:
                    raise RuntimeError(f"{method}: {msg['error'].get('message')}")
                return msg.get('result') or {}


def page(port, match, frames=False):
    for t in targets(port, frames):
        if match in (t.get('url') or '') and t.get('webSocketDebuggerUrl'):
            return t
    return None


def evaluate(port, match, expr):
    t = page(port, match)
    if not t:
        return out({'error': 'no-page', 'match': match})
    ws = WS(t['webSocketDebuggerUrl'])
    r = ws.call('Runtime.evaluate', {'expression': expr, 'returnByValue': True, 'awaitPromise': True})
    if r.get('exceptionDetails'):
        return out({'error': 'exception', 'text': str(r['exceptionDetails'].get('text'))[:200]})
    out({'value': (r.get('result') or {}).get('value'), 'url': t.get('url')})


def click(port, match, x, y):
    t = page(port, match)
    if not t:
        return out({'error': 'no-page', 'match': match})
    ws = WS(t['webSocketDebuggerUrl'])
    for kind in ('mouseMoved', 'mousePressed', 'mouseReleased'):
        ws.call('Input.dispatchMouseEvent', {'type': kind, 'x': float(x), 'y': float(y), 'button': 'left',
                                             'clickCount': 0 if kind == 'mouseMoved' else 1})
    out({'clicked': [x, y]})


def load(port, match, url, seconds):
    """Opens URL in that page and returns the script errors and the console's errors while it loads (SECONDS): why a
    page did not come up (round of 29 December 2026: the real Desk page showed no Home tabs)."""
    t = page(port, match)
    if not t:
        return out({'error': 'no-page', 'match': match})
    ws = WS(t['webSocketDebuggerUrl'])
    ws.call('Runtime.enable')
    ws.call('Log.enable')
    ws.call('Page.navigate', {'url': url})
    errors, end = [], time.time() + float(seconds)
    while time.time() < end and len(errors) < 8:
        if not ws.buf and not select.select([ws.s], [], [], 0.5)[0]:
            continue
        msg = ws.recv()
        m, prm = msg.get('method'), msg.get('params') or {}
        if m == 'Runtime.exceptionThrown':
            d = prm.get('exceptionDetails') or {}
            text = ((d.get('exception') or {}).get('description') or d.get('text') or '').splitlines()[:1]
            errors.append(f"exception {''.join(text)[:160]} (line {d.get('lineNumber')}, {(d.get('url') or '')[-60:]})")
        elif m == 'Runtime.consoleAPICalled' and prm.get('type') == 'error':
            args = prm.get('args') or [{}]
            errors.append('console ' + str(args[0].get('value') or args[0].get('description') or '')[:160])
        elif m == 'Log.entryAdded' and (prm.get('entry') or {}).get('level') == 'error':
            e = prm['entry']
            errors.append(f"log {e.get('source')} {(e.get('text') or '')[:120]} {(e.get('url') or '')[-60:]}")
    out({'loaded': url, 'errors': errors})


def crash(port, match):
    """The renderer of a page or frame crashes (DevTools Page.crash; no answer comes back from a dead renderer). A frame
    of another site has a renderer of its own and a target of type "iframe"."""
    t = page(port, match, frames=True)
    if not t:
        seen = [f"{x.get('type')} {(x.get('url') or '')[:80]}" for x in targets(port, frames=True)]
        return out({'error': 'no-page', 'match': match, 'seen': seen[:8]})
    # review of 30 December 2026: "crashed" only on the browser's own word (Inspector.targetCrashed), never by waiting
    try:
        ws = WS(t['webSocketDebuggerUrl'], timeout=5)
        ws.call('Inspector.enable')
        ws.send({'id': 900, 'method': 'Page.crash', 'params': {}})
        ev = wait_event(ws, ('Inspector.targetCrashed',), 8)
    except (RuntimeError, OSError) as exc:
        return out({'error': 'no-crash-event', 'match': match, 'text': str(exc)[:160]})
    if not ev:
        return out({'error': 'no-crash-event', 'match': match, 'text': 'no Inspector.targetCrashed within 8 s'})
    out({'crashed': t.get('url'), 'type': t.get('type')})


def wait_event(ws, names, seconds):
    """The first DevTools event named in NAMES within SECONDS, or None."""
    end = time.time() + float(seconds)
    while time.time() < end:
        if not ws.buf and not select.select([ws.s], [], [], 0.5)[0]:
            continue
        msg = ws.recv()
        if msg.get('method') in names:
            return msg
    return None


def attrs(node):
    a = node.get('attributes') or []
    return dict(zip(a[0::2], a[1::2]))


def nodes(node):
    yield node
    for k in ('children', 'shadowRoots'):
        for c in node.get(k) or []:
            yield from nodes(c)
    if node.get('contentDocument'):
        yield from nodes(node['contentDocument'])


def popup(port, match):
    """The Browser's tabs popup in a page (keys.js draws it in a closed shadow root, which DevTools reads with
    pierce): open or not, the names in its order, the marked one, and where its box is against the window's height."""
    t = page(port, match)
    if not t:
        return out({'error': 'no-page', 'match': match})
    ws = WS(t['webSocketDebuggerUrl'])
    doc = ws.call('DOM.getDocument', {'depth': -1, 'pierce': True}).get('root') or {}
    box = next((n for n in nodes(doc) if attrs(n).get('role') == 'listbox'), None)
    if box is None:
        return out({'open': False})
    opts = [attrs(n) for n in nodes(box) if attrs(n).get('role') == 'option']
    res = {'open': True, 'names': [o.get('title', '') for o in opts],
           'marked': next((o.get('title', '') for o in opts if o.get('aria-selected') == 'true'), None)}
    try:
        quad = ws.call('DOM.getBoxModel', {'nodeId': box['nodeId']})['model']['border']
        ys = quad[1::2]
        h = ws.call('Runtime.evaluate', {'expression': 'innerHeight', 'returnByValue': True})['result']['value']
        res.update({'top': min(ys), 'bottom': max(ys), 'height': h})
    except (KeyError, RuntimeError, TypeError):
        pass
    out(res)


# ---------------------------------------------------------------------------------------------------- the screen
def sway_tree():
    env = dict(os.environ, SWAYSOCK='/run/thinclient-sway/ipc.sock')
    p = subprocess.run(['swaymsg', '-r', '-t', 'get_tree'], capture_output=True, text=True, env=env)
    return json.loads(p.stdout or '{}')


def walk(node, scratch=False):
    scratch = scratch or node.get('name') == '__i3_scratch'
    yield node, scratch
    for k in ('nodes', 'floating_nodes'):
        for c in node.get(k) or []:
            yield from walk(c, scratch)


def user_of(pid):
    try:
        uid = os.stat(f'/proc/{int(pid)}').st_uid
        import pwd
        return pwd.getpwuid(uid).pw_name
    except (OSError, KeyError, TypeError, ValueError):
        return '?'


def windows():
    """Every window on the screen: whose (kiosk or tcweb), floating, in the scratchpad, visible, focused, its place."""
    out_ = []
    for n, scratch in walk(sway_tree()):
        if not n.get('pid') or n.get('type') not in ('con', 'floating_con'):
            continue
        r = n.get('rect') or {}
        out_.append({'id': n.get('id'), 'who': user_of(n['pid']), 'app_id': n.get('app_id') or '',
                     'floating': n.get('type') == 'floating_con', 'scratch': scratch, 'visible': bool(n.get('visible')),
                     'focused': bool(n.get('focused')), 'rect': [r.get('x'), r.get('y'), r.get('width'), r.get('height')]})
    return out_


def focus():
    wins = windows()
    focused = next((w['who'] for w in wins if w['focused']), None)
    web_visible = any(w['who'] == 'tcweb' and not w['scratch'] and w['visible'] for w in wins)
    st = sh(['/usr/local/sbin/thinclient-web-ctl', 'call', 'status']).stdout
    try:
        status = json.loads(st)
    except ValueError:
        status = {'raw': st[-200:]}
    out({'focused': focused, 'web_visible': web_visible, 'status': status, 'windows': wins})


# ---------------------------------------------------------------------------------------------------- the name
def mark():
    sys.path.insert(0, LIB)
    import tcmark
    sample = 'Sample Person (sample.person@example.com)'
    shown = tcmark.clean_name(sample) or ''
    text = tcmark.line(shown, 1_800_000_000)
    # tcmark.Font takes the font file's bytes, not its path (round 20261224-83990ca: "a bytes-like object is
    # required, not 'str'"); Font.load reads the first of the image's fonts that it can use, as tcmark does itself
    try:
        font = tcmark.Font.load()
    except tcmark.FontError:
        font = None
    res = {'line': text, 'strength_default': tcmark.STRENGTH_DEFAULT, 'opacity': tcmark.OPACITY,
           'unset_strength': None}
    kind, data = tcmark.read_answer({'message': {'ok': True, 'name': sample, 'now': 1_800_000_000}})
    res['unset_strength'] = data and data.get('strength')
    res['answer_name'] = data and data.get('name')
    if font:
        _g, units = font.layout(text)
        width = units * tcmark.FONT_PX / font.units
        w, h, _rows = tcmark.tile(font, text, 1)
        res.update({'width': width, 'w': w, 'h': h, 'want_w': math.ceil(width) + 260,
                    'want_h': max(360, math.ceil(width * .342) + 170)})
    out(res)


def print_state():
    """What the policies say about printing, and the print jobs CUPS knows (all, finished ones too)."""
    res = {}
    for name, pol in (('kiosk', KIOSK_POLICY), ('web', WEB_POLICY)):
        try:
            with open(pol) as f:
                res[name] = json.load(f).get('PrintingEnabled')
        except (OSError, ValueError):
            res[name] = None
    jobs = sh(['lpstat', '-W', 'all', '-o']).stdout
    res['jobs'] = len([ln for ln in jobs.splitlines() if ln.strip()])
    out(res)


def journal(since, regex):
    p = sh(['journalctl', '-b', '--no-pager', '-o', 'cat', '--since', f'@{int(float(since))}'])
    lines = [ln for ln in p.stdout.splitlines() if re.search(regex, ln)]
    out({'count': len(lines), 'lines': lines[-5:]})


def events(since=0):
    try:
        with open(EVENTS) as f:
            lines = f.read().splitlines()
    except OSError:
        lines = []
    out({'total': len(lines), 'events': [json.loads(x) for x in lines[int(since):] if x.startswith('{')]})


def main(argv):
    cmd = argv[1] if len(argv) > 1 else ''
    if cmd == 'setup':
        return setup(int(argv[2]) if len(argv) > 2 else 2, argv[3] if len(argv) > 3 else None)
    if cmd == 'serve':
        return serve()
    if cmd == 'rules':
        return rules()
    if cmd == 'targets':
        return out({'targets': [{'url': t.get('url'), 'type': t.get('type')} for t in targets(int(argv[2]))]})
    if cmd == 'eval':
        return evaluate(int(argv[2]), argv[3], argv[4])
    if cmd == 'popup':
        return popup(int(argv[2]), argv[3])
    if cmd == 'click':
        return click(int(argv[2]), argv[3], argv[4], argv[5])
    if cmd == 'crash':
        return crash(int(argv[2]), argv[3])
    if cmd == 'load':
        return load(int(argv[2]), argv[3], argv[4], argv[5])
    if cmd == 'events':
        return events(argv[2] if len(argv) > 2 else 0)
    if cmd == 'focus':
        return focus()
    if cmd == 'mark':
        return mark()
    if cmd == 'print-state':
        return print_state()
    if cmd == 'journal':
        return journal(argv[2], argv[3])
    print(__doc__)
    return 2


if __name__ == '__main__':
    try:
        sys.exit(main(sys.argv))
    except Exception as exc:   # one line the case reads, never a trace on the console
        out({'error': type(exc).__name__, 'text': str(exc)[:300]})
        sys.exit(1)
