#!/usr/bin/env python3
"""TEST ONLY (P198, the last copy, 29 December 2026): INSIDE the virtual PC, as root over the test shell. Lays the
branch's changed files over the image's (bound, in this start's memory only), drives the kiosk's Desk stand-in over
DevTools (port 9223, opened by tcb.py setup) and plays a stand-in Get help gate. Prints one JSON object per command.
Written with AI assistance (Claude)."""
import hashlib
import ipaddress
import json
import os
import shutil
import socket
import ssl
import subprocess
import sys
import threading
import time
import urllib.request

sys.path.insert(0, '/run/tc-test')
import tcb  # noqa: E402  (tcbrowser_pc.py)

EXT_ID = 'oeamfjpiepmaannnpmndjggndklooipa'
EXT = '/usr/share/thinclient/consent-extension'
R = '/run/tc-test/rootfs'
CHANGED = ['/usr/local/lib/thinclient/tcsettings.py', '/usr/local/sbin/thinclient-consent-host',
           '/usr/local/sbin/thinclient-profile-ctl', '/usr/share/thinclient/pages/start.html',
           EXT + '/background.js', EXT + '/desk-offline.js', EXT + '/manifest.json', EXT + '/offline-page.js',
           EXT + '/offline-view.js', EXT + '/offline.html', EXT + '/offline.js']
GATE_SOCK = '/run/thinclient/consent.sock'
GATE_IN, GATE_OUT = '/run/tc-test/gate-in', '/run/tc-test/gate-out'
PING = '/api/method/ping'
LINES = {'inbox': [{'title': 'Leave request', 'detail': 'Two days'}], 'tasks': [{'title': 'Check the drawings'}]}


def out(obj):
    print(json.dumps(obj), flush=True)


def run(cmd):
    return subprocess.run(cmd, shell=isinstance(cmd, str), capture_output=True, text=True)


def sums():
    got = {}
    for f in CHANGED:
        try:
            got[f] = hashlib.sha256(open(f, 'rb').read()).hexdigest()
        except OSError as exc:
            got[f] = type(exc).__name__
    return got


def lay():
    copy = '/run/tc-test/ext'
    if run(['findmnt', '-n', EXT]).returncode == 0:
        run(['umount', EXT])
    shutil.rmtree(copy, ignore_errors=True)
    shutil.copytree(EXT, copy, symlinks=True)
    for name in os.listdir(R + EXT):
        shutil.copy(os.path.join(R + EXT, name), os.path.join(copy, name))
    run(['chmod', '-R', 'a+rX', copy])
    done = [('ext', run(['mount', '--bind', copy, EXT]).returncode)]
    for f in ('/usr/local/sbin/thinclient-consent-host', '/usr/local/lib/thinclient/tcsettings.py',
              '/usr/local/sbin/thinclient-profile-ctl', '/usr/share/thinclient/pages/start.html'):
        program = '/sbin/' in f
        os.chmod(R + f, 0o755 if program else 0o644)
        if run(['findmnt', '-n', f]).returncode == 0:
            run(['umount', f])
        rc = run(['mount', '--bind', R + f, f]).returncode
        if rc == 0 and program:
            rc = run(['mount', '-o', 'remount,bind,exec', f]).returncode
        done.append((f, rc))
    done.append(('profile-ctl restarted', run(['systemctl', 'restart', 'thinclient-profile-ctl.service']).returncode))
    out({'lay': done, 'sums': sums()})


# ---------------------------------------------------------------------------------------------------- DevTools
def targets():
    with urllib.request.urlopen('http://127.0.0.1:9223/json/list', timeout=5) as r:
        return json.load(r)


def desk():
    for t in targets():
        if t.get('type') == 'page' and tcb.DESK_HOST in (t.get('url') or ''):
            return t
    return None


def worker():
    for t in targets():
        if t.get('type') == 'service_worker' and EXT_ID in (t.get('url') or ''):
            return t
    return None


def ev(t, expr):
    if not t:
        return {'error': 'no-target'}
    ws = tcb.WS(t['webSocketDebuggerUrl'])
    r = ws.call('Runtime.evaluate', {'expression': expr, 'returnByValue': True, 'awaitPromise': True})
    if r.get('exceptionDetails'):
        return {'error': str(r['exceptionDetails'].get('text'))[:200]}
    return {'value': (r.get('result') or {}).get('value')}


FETCH = ("fetch(%s, {method: 'HEAD', mode: '%s', cache: 'no-store', credentials: 'omit'})"
         ".then((r) => 'answered ' + r.type + ' ' + r.status, (e) => 'failed: ' + e)")


def state():
    d, w = desk(), worker()
    page = ev(d, "JSON.stringify({href: location.href, cover: !!document.querySelector('thinclient-offline')})")
    store = ev(w, "chrome.storage.session.get(null).then((o) => JSON.stringify(o))") if w else {'error': 'no worker'}
    out({'pages': [[t.get('type'), (t.get('url') or '')[:120]] for t in targets()], 'desk': page.get('value') or page,
         'session': store.get('value') or store})


def keep(user):
    expr = ("(() => { let s = document.getElementById('ph-tc-data'); if (!s) { s = document.createElement('script');"
            " s.type = 'application/json'; s.id = 'ph-tc-data'; document.head.append(s); }"
            " s.textContent = JSON.stringify({user: %s});"
            " window.postMessage(Object.assign({source: 'desk', type: 'keep-offline'}, %s), location.origin);"
            " return 'posted'; })()") % (json.dumps(user), json.dumps(LINES))
    out(ev(desk(), expr))


def cut():
    for c in ('nft add table inet tcoff',
              "nft 'add chain inet tcoff out { type filter hook output priority -10; }'",
              "nft add rule inet tcoff out tcp dport 443 reject with tcp reset"):
        r = run(c)
        if r.returncode:
            return out({'cut': 'failed', 'cmd': c, 'err': r.stderr.strip()[-200:]})
    out({'cut': 'ok'})


def back():
    out({'back': run('nft delete table inet tcoff').returncode})


def swfetch():
    out(ev(worker(), FETCH % (json.dumps('https://' + tcb.DESK_HOST + PING), 'no-cors')))


def pagefetch():
    out(ev(desk(), FETCH % (json.dumps('https://' + tcb.DESK_HOST + PING), 'same-origin')))


def swstop():
    w = worker()
    if not w:
        return out({'swstop': 'no worker'})
    ev(w, 'self.__tcmark = 1')
    with urllib.request.urlopen('http://127.0.0.1:9223/json/version', timeout=5) as r:
        browser = json.load(r)['webSocketDebuggerUrl']
    ws = tcb.WS(browser)
    try:
        res = ws.call('Target.closeTarget', {'targetId': w['id']})
    except RuntimeError as exc:
        res = {'error': str(exc)}
    time.sleep(3)
    after = worker()
    mark = ev(after, 'typeof self.__tcmark') if after else {'value': 'no worker now'}
    out({'swstop': res, 'before': w['id'], 'after': after and after['id'], 'mark': mark})


def nav(url):
    out(ev(desk() or next((t for t in targets() if t.get('type') == 'page'), None),
           'setTimeout(() => location.assign(%s), 50); "going"' % json.dumps(url)))


def navtab(match, url):
    t = next((t for t in targets() if t.get('type') == 'page' and match in (t.get('url') or '')), None)
    out(ev(t, 'setTimeout(() => location.assign(%s), 50); "going"' % json.dumps(url)))


# ---------------------------------------------------------------------------------------------------- Get help gate
def gateserve():
    if os.path.exists(GATE_SOCK):
        return out({'gate': 'a real gate listens; not replaced'})
    import pwd
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.bind(GATE_SOCK)
    os.chown(GATE_SOCK, 0, pwd.getpwnam('kiosk').pw_gid)
    os.chmod(GATE_SOCK, 0o660)
    s.listen(4)
    conns = []

    def reader(c):
        buf = b''
        while True:
            chunk = c.recv(4096)
            if not chunk:
                return
            buf += chunk
            while b'\n' in buf:
                line, buf = buf.split(b'\n', 1)
                with open(GATE_OUT, 'ab') as f:
                    f.write(line + b'\n')

    def acceptor():
        while True:
            c, _ = s.accept()
            conns.append(c)
            threading.Thread(target=reader, args=(c,), daemon=True).start()
    threading.Thread(target=acceptor, daemon=True).start()
    while True:
        if os.path.exists(GATE_IN):
            os.replace(GATE_IN, GATE_IN + '.now')
            for line in open(GATE_IN + '.now', 'rb').read().splitlines():
                for c in list(conns):
                    try:
                        c.sendall(line + b'\n')
                    except OSError:
                        conns.remove(c)
        time.sleep(0.3)


def gate():
    run('systemctl stop tcoff-gate.service')
    r = run([ 'systemd-run', '--unit', 'tcoff-gate', '--collect', sys.executable, os.path.abspath(__file__), 'gateserve'])
    time.sleep(8)       # the helper tries its socket every 5 s
    out({'gate': r.returncode, 'sock': os.path.exists(GATE_SOCK), 'conns': run('ss -x | grep -c consent.sock').stdout.strip()})


def gatesend(line):
    with open(GATE_IN, 'a') as f:
        f.write(json.dumps(json.loads(line)) + '\n')
    time.sleep(2)
    out({'sent': json.loads(line)})


# ---------------------------------------------------------------------------------------------------- private address
# The first address of a private range, on the loopback (no machine of anyone's).
PRIVATE = str(next(ipaddress.IPv4Network('10.99.0.0/24').hosts()))


def serve10():
    srv = tcb.http.server.ThreadingHTTPServer((PRIVATE, 443), tcb.Handler)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(tcb.CERT, tcb.KEY)
    srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
    srv.serve_forever()


def hosts_to(old, new):
    for path in ('/etc/hosts', '/etc/thinclient-web/hosts'):
        try:
            text = open(path).read()
        except OSError:
            continue
        open(path, 'w').write(text.replace(f'{old}\t{tcb.DESK_HOST}\n', f'{new}\t{tcb.DESK_HOST}\n'))


def private():
    # The image has no iproute2; its busybox has the ip applet (the 12:36 run's stand-in could not bind: errno 99).
    a = run(f'ip addr add {PRIVATE}/32 dev lo 2>/dev/null || busybox ip addr add {PRIVATE}/32 dev lo')
    run('systemctl stop tcoff-sites10.service')
    r = run(['systemd-run', '--unit', 'tcoff-sites10', '--collect', sys.executable, os.path.abspath(__file__), 'serve10'])
    hosts_to('127.0.0.1', PRIVATE)
    rk = run('systemctl restart thinclient-kiosk.service').returncode
    out({'address': a.returncode, 'address_err': a.stderr.strip()[-160:], 'private': r.returncode, 'kiosk': rk,
         'hosts': run(f'grep {tcb.DESK_HOST} /etc/hosts').stdout.strip()})


def loopback():
    """After the private case: the Desk on the loopback again, so the later cases have their Desk."""
    run('systemctl stop tcoff-sites10.service')
    hosts_to(PRIVATE, '127.0.0.1')
    a = run(f'ip addr del {PRIVATE}/32 dev lo 2>/dev/null || busybox ip addr del {PRIVATE}/32 dev lo')
    rk = run('systemctl restart thinclient-kiosk.service').returncode
    out({'loopback': a.returncode, 'kiosk': rk, 'hosts': run(f'grep {tcb.DESK_HOST} /etc/hosts').stdout.strip()})


class Sink(tcb.http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        n = int(self.headers.get('Content-Length') or 0)
        while n > 0:
            got = self.rfile.read(min(n, 65536))
            if not got:
                break
            n -= len(got)
        self.send_response(204)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()


def sinkserve():
    srv = tcb.http.server.ThreadingHTTPServer(('127.0.0.1', 8443), Sink)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(tcb.CERT, tcb.KEY)
    srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
    srv.serve_forever()


def throttle(on):
    """A slow line for the Desk's address only (ports 443 and 8443): 512 kbit/s, one limit shared by both ports and
    both ways (nftables, which the image has; it has no tc). Every loopback packet passes the output hook once."""
    run('nft delete table inet tcslow')
    if on != 'on':
        return out({'throttle': 'off'})
    cmds = ['nft add table inet tcslow',
            "nft 'add limit inet tcslow line { rate over 64 kbytes/second burst 16 kbytes }'",
            "nft 'add chain inet tcslow out { type filter hook output priority -20; }'",
            "nft 'add rule inet tcslow out tcp dport { 443, 8443 } limit name \"line\" drop'",
            "nft 'add rule inet tcslow out tcp sport { 443, 8443 } limit name \"line\" drop'"]
    for c in cmds:
        r = run(c)
        if r.returncode:
            return out({'throttle': 'failed', 'cmd': c, 'err': r.stderr.strip()[-200:]})
    out({'throttle': 'on', 'rules': run('nft list table inet tcslow').stdout.count('drop')})


def upload(mb):
    run('systemctl stop tcoff-sink.service')
    run(['systemd-run', '--unit', 'tcoff-sink', '--collect', sys.executable, os.path.abspath(__file__), 'sinkserve'])
    time.sleep(2)
    expr = ("(() => { const t0 = Date.now(); window.__tcup = 'running';"
            " fetch('https://' + location.hostname + ':8443/sink', {method: 'POST', mode: 'no-cors',"
            " body: new Uint8Array(%d * 1048576)}).then(() => { window.__tcup = 'done ' + (Date.now() - t0) + ' ms'; },"
            " (e) => { window.__tcup = 'failed ' + e; }); return 'started'; })()") % int(mb)
    out(ev(desk(), expr))


def uploaded():
    out(ev(desk(), 'String(window.__tcup)'))


def cert():
    """The stand-in's throwaway certificate (tcbrowser.py pushes one; this run makes it inside the PC, under /run)."""
    if not (os.path.getsize(tcb.CERT) if os.path.exists(tcb.CERT) else 0) or not os.path.exists(tcb.KEY):
        r = run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '2', '-subj', '/CN=tc-test',
                 '-keyout', tcb.KEY, '-out', tcb.CERT])
        if r.returncode:
            return out({'cert': 'failed', 'err': r.stderr.strip()[-200:]})
    os.chmod(tcb.KEY, 0o600)
    out({'cert': 'ok'})


def deskcheck(host='127.0.0.1'):
    host = PRIVATE if host == 'private' else host
    """Does the stand-in Desk answer with its page? (its unit, tc-test-sites, stops at once without a certificate)"""
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    for _ in range(15):
        try:
            with socket.create_connection((host, 443), timeout=3) as raw, ctx.wrap_socket(raw, server_hostname=tcb.DESK_HOST) as c:
                c.sendall(f'GET / HTTP/1.1\r\nHost: {tcb.DESK_HOST}\r\nConnection: close\r\n\r\n'.encode())
                data = b''
                while True:
                    chunk = c.recv(65536)
                    if not chunk:
                        break
                    data += chunk
            if b'Desk stand-in' in data:
                return out({'desk': 'answers'})
        except OSError:
            pass
        time.sleep(2)
    out({'desk': 'NO ANSWER', 'unit': run('systemctl is-active tc-test-sites.service').stdout.strip()})


class Five(tcb.Handler):
    """The stand-in, with the Desk's sign-out answering 500 every time; nobody is signed in any more, so the Desk's
    start address goes to its sign-in page (as Frappe's for a guest)."""
    def do_GET(self):
        if 'finish_logout' in self.path:
            return self._send(500, 'Internal Server Error (stand-in)')
        path = self.path.split('?', 1)[0]
        host = (self.headers.get('Host') or '').split(':')[0]
        if host == tcb.DESK_HOST and path == '/':
            self.send_response(302)
            self.send_header('Location', '/login')
            self.send_header('Content-Length', '0')
            self.end_headers()
            return None
        if host == tcb.DESK_HOST and path == '/login':
            return self._send(200, '<!doctype html><title>Sign in (stand-in)</title><p>Sign in (stand-in)</p>')
        return super().do_GET()


FIRST_FAIL = '/run/tc-test/firstfail'


class Leave(tcb.Handler):
    """The stand-in with the sign-out as the real Desk's: finish_logout and the gate's sign_out send the browser to the
    sign-in page. While FIRST_FAIL exists, a page load (not the start page's fetch) of the Desk's start address gets no
    answer at all (the connection closes): the start page's test passes, then the Desk's load fails."""
    def do_GET(self):
        path = self.path.split('?', 1)[0]
        host = (self.headers.get('Host') or '').split(':')[0]
        if host == tcb.DESK_HOST and path == '/' and os.path.exists(FIRST_FAIL) and \
                self.headers.get('Sec-Fetch-Mode') == 'navigate':
            self.close_connection = True
            return None
        if host == tcb.DESK_HOST and ('finish_logout' in path or path.endswith('/sign_out')):
            self.send_response(302)
            self.send_header('Location', '/login')
            self.send_header('Content-Length', '0')
            self.end_headers()
            return None
        if host == tcb.DESK_HOST and path == '/login':
            return self._send(200, '<!doctype html><title>Sign in (stand-in)</title><p>Sign in (stand-in)</p>')
        return super().do_GET()


def serveleave():
    srv = tcb.http.server.ThreadingHTTPServer(('127.0.0.1', 443), Leave)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(tcb.CERT, tcb.KEY)
    srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
    srv.serve_forever()


def serve500():
    srv = tcb.http.server.ThreadingHTTPServer(('127.0.0.1', 443), Five)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(tcb.CERT, tcb.KEY)
    srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
    srv.serve_forever()


def sites(kind):
    run('systemctl stop tc-test-sites.service')
    time.sleep(1)
    cmd = [sys.executable, os.path.abspath(__file__), 'serve500'] if kind == '500' else \
        [sys.executable, os.path.abspath(__file__), 'serveleave'] if kind == 'leave' else \
        [sys.executable, '/run/tc-test/tcb.py', 'serve']
    r = run(['systemd-run', '--unit', 'tc-test-sites', '--collect'] + cmd)
    out({'sites': kind, 'rc': r.returncode})


def journal(since):
    r = run(['journalctl', '-b', '--since', '@' + since, '--no-pager', '-o', 'cat'])
    lines = [x[:200] for x in r.stdout.splitlines()
             if 'last copy' in x or 'sign-out step' in x or 'offline' in x.lower()]
    out({'journal': lines[-30:]})


def firstfail(on):
    if on == 'on':
        open(FIRST_FAIL, 'w').close()
    elif os.path.exists(FIRST_FAIL):
        os.unlink(FIRST_FAIL)
    out({'firstfail': os.path.exists(FIRST_FAIL)})


def seen(seconds):
    """The kiosk page's addresses, every second for `seconds` (in order, each once)."""
    got = []
    for _ in range(int(seconds)):
        try:
            for t in targets():
                if t.get('type') == 'page' and (not got or got[-1] != t.get('url')):
                    got.append(t.get('url'))
        except OSError:
            if not got or got[-1] != 'no-devtools':
                got.append('no-devtools')
        time.sleep(1)
    out({'seen': [u[:120] for u in got][-20:]})


def unitlog(unit):
    st = run(['systemctl', 'is-active', unit]).stdout.strip()
    r = run(['journalctl', '-b', '-u', unit, '--no-pager', '-o', 'cat', '-n', '15'])
    out({'unit': unit, 'state': st, 'log': [x[:200] for x in r.stdout.splitlines()]})


def screen():
    """The text on the screen's page, as a person reads it (DevTools, the kiosk's page)."""
    t = next((t for t in targets() if t.get('type') == 'page'), None)
    out({'url': t and t.get('url'), 'text': ev(t, 'document.body ? document.body.innerText.slice(0, 600) : ""')})


def kiosk(since):
    """profile-ctl's signout-stuck lines and the kiosk unit's starts since `since`."""
    r = run(['journalctl', '-b', '--since', '@' + since, '--no-pager', '-o', 'short-unix', '-u', 'thinclient-kiosk.service',
             '-u', 'thinclient-profile-ctl.service'])
    lines = [x[:200] for x in r.stdout.splitlines() if 'sign-out step' in x or 'Started' in x or 'Stopp' in x]
    out({'kiosk': lines[-12:], 'restarts': sum('kiosk restarts' in x for x in lines),
         'started': sum('Started' in x and 'kiosk' in x.lower() for x in lines)})


def cookie(value):
    """Set (a value) or read (\"-\") a lasting cookie on the Desk's page: it must be gone after the kiosk restart."""
    expr = 'document.cookie' if value == '-' else \
        'document.cookie = "tcoff=%s; max-age=3600; path=/; secure"; document.cookie' % value
    out(ev(desk(), expr))


def main(argv):
    cmd, rest = argv[1], argv[2:]
    table = {'lay': lay, 'sums': lambda: out(sums()), 'state': state, 'keep': lambda: keep(rest[0]), 'cut': cut,
             'back': back, 'swfetch': swfetch, 'pagefetch': pagefetch, 'swstop': swstop, 'nav': lambda: nav(rest[0]),
             'navtab': lambda: navtab(rest[0], rest[1]), 'gateserve': gateserve, 'gate': gate,
             'gatesend': lambda: gatesend(rest[0]), 'serve10': serve10, 'private': private, 'loopback': loopback,
             'journal': lambda: journal(rest[0]), 'sinkserve': sinkserve, 'throttle': lambda: throttle(rest[0]),
             'upload': lambda: upload(rest[0]), 'uploaded': uploaded, 'cert': cert,
             'deskcheck': lambda: deskcheck(*rest[:1]), 'serve500': serve500, 'sites': lambda: sites(rest[0]),
             'kiosk': lambda: kiosk(rest[0]), 'cookie': lambda: cookie(rest[0]),
             'serveleave': serveleave, 'unitlog': lambda: unitlog(rest[0]), 'screen': screen,
             'firstfail': lambda: firstfail(rest[0]), 'seen': lambda: seen(rest[0]),
             'targets': lambda: out([[t.get('type'), (t.get('url') or '')[:120]] for t in targets()])}
    return table[cmd]()


if __name__ == '__main__':
    try:
        sys.exit(main(sys.argv) or 0)
    except Exception as exc:
        out({'error': type(exc).__name__, 'text': str(exc)[:300]})
        sys.exit(1)
