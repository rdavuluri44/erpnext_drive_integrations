#!/usr/bin/env python3
"""TEST ONLY: the freeze case's helper INSIDE the virtual PC (tcfreeze.py copies it there over the test shell, next to
the browser case's helper, tcbrowser_pc.py, which it uses as tcb.py).

The freeze of 28 December 2026 (the screen did not take clicks or keys, the mouse moved; once in Personal after a long
time without input, once in Work while two documents opened) is looked for here. Everything stays in the started PC's
memory; a release never carries this file. On top of the browser case's stand-in (sites, the Desk, DevTools in the
kiosk and the Web browser) it plays:
  - the ERP's two calls Personal needs (the offer and the session events, with the policy the ERP sends: idle minutes
    from /run/tc-test/erp.json), so a personal session can be begun as root with `thinclient-profile-ctl call begin`;
  - DevTools in the personal browser (port 9224): the flag through Debian's /etc/chromium.d (for the personal user
    only), DevTools allowed through the image's extra personal policy folder, and its firewall answering on that port
    only (an nftables rule marked "tc-test", added after the session began);
  - the throwaway certificate trusted by the system (the ERP calls of thinclient-profile-ctl are plain HTTPS);
  - a heavy page (/heavy: memory, a large page, drawing, busy loops), a stand-in for a document editor opening.

    tcfreeze_pc.py setup SCREEN_OFF_MIN    the stand-in (tcb setup) plus the above; power.screen_off_minutes as given
    tcfreeze_pc.py serve [PORT]            the HTTPS server (tcb's, with the ERP calls, /heavy and /box); 443 or PORT
    tcfreeze_pc.py personal-port           the personal firewall answers on the DevTools port (again)
    tcfreeze_pc.py begin IDLE_MIN          begin a personal session as the Desk would (the ERP stand-in's idle minutes)
    tcfreeze_pc.py state                   presence, sessions, sway's windows (idle inhibitors), outputs, swayidle
    tcfreeze_pc.py procs                   every browser process: user, type, state, wchan, memory, threads, CPU
    tcfreeze_pc.py probe PORT [MATCH]      is the browser answering (DevTools /json/list) and the page (evaluate 1)
    tcfreeze_pc.py hang PORT MATCH SECONDS make the page's main thread busy for SECONDS (a stand-in for a hung page)
    tcfreeze_pc.py heavy-file              the heavy page as a file in the personal Downloads folder
    tcfreeze_pc.py sway COMMAND            a sway command (swaymsg) on the kiosk's IPC socket
    tcfreeze_pc.py stacks PID              every thread's state and wchan of one process, with the kernel stack
Prints one JSON object per command. Written with AI assistance (Claude Code).
"""
import glob
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tcb  # noqa: E402  the browser case's helper, copied next to this file

HERE = tcb.HERE
ERP = HERE + '/erp.json'
ERP_LOG = HERE + '/erp-events.jsonl'
API = '/api/method/erpnext_drive_integrations.thinclient_sessions.api.'
PERSONAL_PORT = 9224
SESSION = '/run/thinclient-personal/session'
CHROMIUM_D = '/etc/chromium.d/zz-tc-test-personal'
POLICY_D = '/etc/thinclient-personal/policy.d'
SWAYSOCK = '/run/thinclient-sway/ipc.sock'
CA_BUNDLE = '/etc/ssl/certs/ca-certificates.crt'
# 29 December 2026: the lock's sign-in stand-in (thinclient-lock, tclock.signin_url and whoami): the Desk's address,
# asked by the lock service itself (Python, no cookies), redirects to this name's flow page; the flow page sets a
# cookie and goes on to "who am I", which answers for SIGNIN_USER while the cookie is sent. The same name in tcfreeze.py.
SIGNIN_HOST = 'signin.tcdesk.example'
SIGNIN_USER = 'person@tcdesk.example'
SIGNIN_FLOW = '/if/flow/tc-test-passkey/'
ME_PATH = '/api/v3/core/users/me/'
SIGNIN_ON = '/run/tc-test/signin-on'     # only while a case asks for it: other checks of the Desk see the Desk
out, sh = tcb.out, tcb.sh

HEAVY = '''<!doctype html><meta charset="utf-8"><title>Heavy stand-in %(tag)s</title>
<body style="margin:0;font:14px sans-serif"><h1>Heavy stand-in %(tag)s</h1><canvas id="c" width="1200" height="700">
</canvas><div id="d"></div><script>
const q = new URLSearchParams(location.search), tag = %(tagj)s;
const mb = +(q.get('mb') || 300), nodes = +(q.get('nodes') || 60000), busy = +(q.get('busy') || 400);
const rec = (o) => { try { navigator.sendBeacon('/ev', JSON.stringify(Object.assign({kind: 'heavy', tag, t: Date.now()}, o))); } catch (e) {} };
rec({type: 'start'});
const keep = [];
for (let i = 0; i < mb; i++) { const a = new Uint8Array(1 << 20); for (let j = 0; j < a.length; j += 4096) a[j] = i; keep.push(a); }
const d = document.getElementById('d'), frag = document.createDocumentFragment();
for (let i = 0; i < nodes; i++) { const s = document.createElement('span'); s.textContent = 'w' + i + ' '; frag.appendChild(s); }
d.appendChild(frag);
const c = document.getElementById('c').getContext('2d');
let n = 0;
function draw() { n++; for (let i = 0; i < 400; i++) { c.fillStyle = 'hsl(' + ((i + n) %% 360) + ',70%%,50%%)';
  c.fillRect((i * 37 + n) %% 1200, (i * 53) %% 700, 40, 40); } requestAnimationFrame(draw); }
draw();
setInterval(() => { const t = Date.now(); while (Date.now() - t < busy) {} rec({type: 'beat'}); }, 1000);
window.addEventListener('keydown', (e) => rec({type: 'keydown', key: e.key}), true);
window.addEventListener('mousedown', () => rec({type: 'click'}), true);
rec({type: 'loaded', mb: keep.length});
</script>'''


# 28 December 2026 (tcbox.py): message boxes and "Leave site?" in a page or a frame, on any of the stand-in's names (and
# on a second port: another address of the same name). /box?k=KIND&d=MS; every answer and click is recorded (/ev).
# 29 December 2026: k=top-assign&to=URL moves the whole window (top.location.assign) after d ms, as a page in a frame
# that sends the Desk to the sign-in service does. With on=click: d ms after the first click in the frame (Chromium lets a
# frame of another address move the whole window only within about 5 s of a click in it: run 11 waited 8.7 s and got
# SecurityError).
BOX = '''<!doctype html><meta charset="utf-8"><title>Box stand-in</title><body%(body)s style="margin:0;font:14px sans-serif;
background:#cde"><p style="margin:4px">box stand-in %(k)s</p><script>
const q = new URLSearchParams(location.search), k = q.get('k') || '', d = +(q.get('d') || 500);
const rec = (o) => { try { navigator.sendBeacon('/ev', JSON.stringify(Object.assign({kind: 'box', k, t: Date.now(),
  host: location.host}, o))); } catch (e) {} };
if (k === 'alert' || k === 'confirm' || k === 'prompt') setTimeout(() => { const t = Date.now();
  const r = window[k]('stand-in ' + k); rec({type: 'answered', ms: Date.now() - t, r: String(r)}); }, d);
if (k === 'leave-listener') addEventListener('beforeunload', (e) => { e.preventDefault(); });
if (k === 'leave-returnvalue') addEventListener('beforeunload', (e) => { e.returnValue = 'x'; });
if (k === 'leave-listener-return') addEventListener('beforeunload', () => 'text');
if (k === 'leave-prop') onbeforeunload = () => true;
if (k === 'leave-prop-null') onbeforeunload = () => null;
if (k === 'leave-bodyprop') document.body.onbeforeunload = () => 'x';
if (k === 'fake') setTimeout(() => { dispatchEvent(new Event('beforeunload', {cancelable: true})); rec({type: 'faked'}); }, d);
if (k === 'steal') { const call = Function.prototype.call; Function.prototype.call = function (...a) {
  rec({type: 'call', what: String(a[0] && a[0].localName)}); return Reflect.apply(call, this, a); };
  setTimeout(() => alert('steal'), d); }
if (k === 'top-assign') { const go = () => { try { top.location.assign(q.get('to') || '/'); rec({type: 'assigned'}); }
  catch (e) { rec({type: 'assign-refused', e: String(e && e.name)}); } };
  if (q.get('on') === 'click') document.addEventListener('mousedown', () => { rec({type: 'armed', d}); setTimeout(go, d); },
    {capture: true, once: true});
  else setTimeout(go, d); }
// 29 December 2026 (the net, background.js): pages that take box-main.js's watch away. opened-*: document.open() (the
// window's listeners go), then "Leave site?" set again; written: document.write() on the finished page; blank-*: a
// function kept from a fresh about:blank frame; srcdoc: a box in a srcdoc frame; print: window.print(); loop: an
// endless loop (a Desk that really hangs).
const reopen = (how) => { if (how === 'write') { document.write('<p>written ' + k + '</p>'); } else { document.open();
  document.write('<p>opened ' + k + '</p>'); document.close(); } };
if (k === 'opened-listener' || k === 'written-listener') setTimeout(() => { reopen(k[0] === 'w' ? 'write' : 'open');
  addEventListener('beforeunload', (e) => { e.preventDefault(); }); rec({type: 'reopened'}); }, d);
if (k === 'opened-prop') setTimeout(() => { reopen('open'); onbeforeunload = () => 'x'; rec({type: 'reopened'}); }, d);
if (k === 'blank-alert' || k === 'blank-leave') { const f = document.createElement('iframe'); f.style.display = 'none';
  document.documentElement.append(f); const w = f.contentWindow;
  if (k === 'blank-alert') { const a = w.alert; setTimeout(() => { const t = Date.now(); a.call(window, 'blank');
    rec({type: 'answered', ms: Date.now() - t}); }, d); }
  else { const pd = w.Event.prototype.preventDefault; addEventListener('beforeunload', (e) => { pd.call(e); }); } }
if (k === 'srcdoc') { const f = document.createElement('iframe'); f.style = 'width:90%%;height:60px';
  f.srcdoc = '<p>srcdoc</p><script>setTimeout(() => alert("srcdoc"), ' + d + ')<' + '/script>';
  document.body.append(f); }
if (k === 'loop') setTimeout(() => { rec({type: 'looping'}); for (;;) {} }, d);   // the page never answers again
if (k === 'print') setTimeout(() => { const t = Date.now(); window.print(); rec({type: 'printed', ms: Date.now() - t}); }, d);
addEventListener('pageshow', () => rec({type: 'shown'}));
document.addEventListener('mousedown', () => rec({type: 'click'}), true);
</script>'''


def load_erp():
    try:
        with open(ERP) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


class Handler(tcb.Handler):
    def _json(self, obj, code=200):
        return self._send(code, json.dumps(obj), 'application/json')

    def _go(self, where, cookie=None):
        self.send_response(302)
        self.send_header('Location', where)
        if cookie:
            self.send_header('Set-Cookie', cookie)
        self.send_header('Content-Length', '0')
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()

    def do_GET(self):
        path = self.path.split('?', 1)[0]
        host = (self.headers.get('Host') or '').split(':')[0]
        if host == tcb.DESK_HOST and path == '/' and os.path.exists(SIGNIN_ON) and \
                (self.headers.get('User-Agent') or '').startswith('Python-urllib'):
            return self._go(f'https://{SIGNIN_HOST}{SIGNIN_FLOW}')
        if host == SIGNIN_HOST and path == SIGNIN_FLOW:
            return self._go(ME_PATH, cookie='tc_signin=ok; Path=/; Secure')
        if host == SIGNIN_HOST and path == ME_PATH:
            if 'tc_signin=ok' not in (self.headers.get('Cookie') or ''):
                return self._json({'detail': 'not signed in'}, 403)
            return self._json({'user': {'pk': 7, 'email': SIGNIN_USER, 'is_active': True, 'username': 'person'}})
        if path == API + 'offer':
            return self._json({'message': {'personal': True, 'until': None}})
        if path == '/box':
            k = (self.path.split('k=', 1)[1].split('&', 1)[0] if 'k=' in self.path else '')[:30]
            k = ''.join(c for c in k if c.isalnum() or c == '-')
            body = ' onbeforeunload="return \'x\'"' if k == 'leave-bodyattr' else ''
            return self._send(200, BOX % {'k': k, 'body': body})
        if path == '/heavy':
            tag = (self.path.split('tag=', 1)[1].split('&', 1)[0] if 'tag=' in self.path else 'x')[:20]
            return self._send(200, HEAVY % {'tag': tag, 'tagj': json.dumps(tag)})
        return super().do_GET()

    def do_POST(self):
        if self.path.split('?', 1)[0] == API + 'event':
            n = min(int(self.headers.get('Content-Length') or 0), 65536)
            try:
                ev = json.loads(self.rfile.read(n).decode(errors='replace'))
            except ValueError:
                ev = {}
            with open(ERP_LOG, 'a') as f:
                f.write(json.dumps({'t': time.time(), 'kind': ev.get('kind'), 'reason': ev.get('reason')}) + '\n')
            policy = load_erp().get('policy') or {'allowed': True, 'idle_minutes': 10}
            return self._json({'message': {'ok': True, 'policy': policy}})
        return super().do_POST()


def serve(port=443):
    import http.server
    import ssl
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', port), Handler)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(tcb.CERT, tcb.KEY)
    srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
    srv.serve_forever()


def setup(screen_off):
    # the system trusts the round's throwaway certificate (thinclient-profile-ctl's calls to the ERP stand-in)
    with open(tcb.CERT) as f:
        cert = f.read()
    with open(CA_BUNDLE) as f:
        have = f.read()
    if cert not in have:
        with open(CA_BUNDLE, 'a') as f:
            f.write('\n' + cert)
    with open(ERP, 'w') as f:
        json.dump({'policy': {'allowed': True, 'idle_minutes': 10}}, f)
    sys.path.insert(0, tcb.LIB)
    import tcsettings
    check = tcsettings.check
    # the monitor's idle time for this run (power.screen_off_minutes); the PC never powers itself off in the run
    tcsettings.check = lambda raw, *a, **k: check(
        dict(raw, power={'screen_off_minutes': int(screen_off), 'poweroff_minutes': 0}), *a, **k)
    run_sh = tcb.sh

    def sh2(cmd, check=False):
        if isinstance(cmd, list) and cmd[:3] == ['systemd-run', '--unit', 'tc-test-sites']:
            cmd = ['systemd-run', '--unit', 'tc-test-sites', '--collect', sys.executable, os.path.abspath(__file__),
                   'serve']
        return run_sh(cmd, check)
    tcb.sh = sh2
    # DevTools in the personal browser: Debian's /usr/bin/chromium reads /etc/chromium.d/* (for the personal user
    # only, by its name), and the personal policy takes the image's extra policy folder (thinclient-profile-ctl)
    os.makedirs('/etc/chromium.d', exist_ok=True)
    with open(CHROMIUM_D, 'w') as f:
        f.write('# TEST ONLY (tcfreeze_pc.py): DevTools in the personal browser\n'
                'if [ "$(id -un)" = tcpersonal ]; then\n'
                f'  CHROMIUM_FLAGS="$CHROMIUM_FLAGS --remote-debugging-port={PERSONAL_PORT}"\n'
                'fi\n')
    os.makedirs(POLICY_D, exist_ok=True)
    with open(os.path.join(POLICY_D, 'zz-tc-test.json'), 'w') as f:
        json.dump({'DeveloperToolsAvailability': 1, 'RemoteDebuggingAllowed': True}, f)
    tcb.setup(2)
    tcb.add_hosts('/etc/hosts', [SIGNIN_HOST])


def personal_port():
    """The personal firewall answers on the DevTools port (its table is made anew with every session)."""
    have = sh('nft list chain inet thinclient_personal guard').stdout
    if 'tc-test' in have or 'chain guard' not in have:
        return 'there' if 'tc-test' in have else 'no table'
    sh(f'nft insert rule inet thinclient_personal guard tcp sport {PERSONAL_PORT} accept comment "tc-test"')
    return 'added'


def begin(idle, profile='personal', user='test'):
    with open(ERP, 'w') as f:
        json.dump({'policy': {'allowed': True, 'idle_minutes': int(idle)}}, f)
    sid = os.urandom(16).hex()
    ticket = 'v1.tctest.' + os.urandom(18).hex()
    p = sh(['/usr/local/sbin/thinclient-profile-ctl', 'call', 'begin',
            json.dumps({'session_id': sid, 'ticket': ticket, 'profile': profile, 'user': user})])
    out({'begin': (p.stdout or p.stderr).strip()[-300:], 'sid': sid, 'port': personal_port()})


def ctl(cmd, *args):
    p = sh([cmd, 'call', *args])
    try:
        return json.loads(p.stdout)
    except ValueError:
        return {'raw': (p.stdout + p.stderr)[-200:]}


def swaymsg(*args):
    env = dict(os.environ, SWAYSOCK=SWAYSOCK)
    p = subprocess.run(['swaymsg', '-r', *args], capture_output=True, text=True, env=env, timeout=10)
    try:
        return json.loads(p.stdout or 'null')
    except ValueError:
        return {'raw': (p.stdout + p.stderr)[-200:]}


def state():
    views = []
    try:
        for n, scratch in tcb.walk(swaymsg('-t', 'get_tree')):
            if n.get('pid') and n.get('type') in ('con', 'floating_con'):
                views.append({'who': tcb.user_of(n['pid']), 'app_id': n.get('app_id'), 'pid': n['pid'],
                              'visible': n.get('visible'), 'focused': n.get('focused'), 'scratch': scratch,
                              'inhibit_idle': n.get('inhibit_idle'), 'inhibitors': n.get('idle_inhibitors'),
                              'name': (n.get('name') or '')[:40]})
    except Exception as exc:   # noqa: BLE001
        views = [{'error': str(exc)[:120]}]
    outputs = swaymsg('-t', 'get_outputs')
    outs = [{'name': o.get('name'), 'power': o.get('power'), 'dpms': o.get('dpms'), 'focused': o.get('focused')}
            for o in (outputs if isinstance(outputs, list) else [])]
    ws = swaymsg('-t', 'get_workspaces')
    mem = {}
    with open('/proc/meminfo') as f:
        for ln in f:
            k, v = ln.split(':', 1)
            if k in ('MemTotal', 'MemAvailable', 'SwapFree'):
                mem[k] = int(v.split()[0]) // 1024
    try:
        with open('/proc/pressure/memory') as f:
            mem['psi'] = f.readline().strip()
    except OSError:
        pass
    out({'t': time.time(), 'presence': ctl('/usr/local/sbin/thinclient-profile-ctl', 'presence'),
         'profile': ctl('/usr/local/sbin/thinclient-profile-ctl', 'status'),
         'web': ctl('/usr/local/sbin/thinclient-web-ctl', 'status'),
         'swayidle': sh('pgrep -a swayidle').stdout.strip()[:200],
         'personal_unit': sh('systemctl is-active thinclient-personal.service').stdout.strip(),
         'kiosk_unit': sh('systemctl show -p ActiveState,NRestarts,ExecMainStartTimestamp thinclient-kiosk.service')
         .stdout.split(),
         'views': views, 'outputs': outs,
         'workspaces': [w.get('name') for w in (ws if isinstance(ws, list) else []) if w.get('visible')],
         'mem': mem})


def proc_info(pid):
    d = f'/proc/{pid}'
    with open(d + '/stat') as f:
        st = f.read()
    rest = st[st.rindex(')') + 2:].split()
    state_, utime, stime = rest[0], int(rest[11]), int(rest[12])
    try:
        with open(d + '/wchan') as f:
            wchan = f.read().strip()
    except OSError:
        wchan = '?'
    rss = threads = 0
    with open(d + '/status') as f:
        for ln in f:
            if ln.startswith('VmRSS:'):
                rss = int(ln.split()[1]) // 1024
            elif ln.startswith('Threads:'):
                threads = int(ln.split()[1])
    with open(d + '/cmdline', 'rb') as f:
        argv = f.read().split(b'\0')
    kind = next((a.decode()[7:] for a in argv if a.startswith(b'--type=')), 'browser')
    hz = os.sysconf('SC_CLK_TCK')
    tstates = {}
    for t in glob.glob(d + '/task/*/stat'):
        try:
            with open(t) as f:
                s = f.read()
            ts = s[s.rindex(')') + 2]
            tstates[ts] = tstates.get(ts, 0) + 1
        except OSError:
            pass
    return {'pid': pid, 'user': tcb.user_of(pid), 'type': kind, 'state': state_, 'wchan': wchan, 'rss_mb': rss,
            'threads': threads, 'tstates': tstates, 'cpu_s': round((utime + stime) / hz, 1)}


def procs():
    res = []
    for d in glob.glob('/proc/[0-9]*'):
        try:
            with open(d + '/comm') as f:
                comm = f.read().strip()
            if comm not in ('chromium', 'chrome', 'sway', 'swayidle', 'swaybar'):
                continue
            res.append(dict(proc_info(int(d[6:])), comm=comm))
        except (OSError, ValueError):
            continue
    out({'procs': sorted(res, key=lambda r: (r['user'], r['pid']))})


def stacks(pid):
    res = []
    for t in sorted(glob.glob(f'/proc/{pid}/task/*')):
        try:
            with open(t + '/stat') as f:
                s = f.read()
            with open(t + '/comm') as f:
                comm = f.read().strip()
            with open(t + '/wchan') as f:
                wchan = f.read().strip()
            try:
                with open(t + '/stack') as f:
                    stack = [ln.split()[-1] for ln in f.read().splitlines()[:6]]
            except OSError:
                stack = []
            res.append({'tid': int(t.rsplit('/', 1)[1]), 'comm': comm, 'state': s[s.rindex(')') + 2],
                        'wchan': wchan, 'stack': stack})
        except (OSError, ValueError):
            continue
    out({'pid': pid, 'threads': res})


def probe(port, match=None, timeout=4):
    """The browser process (DevTools' /json/list is answered on its main thread) and the page's main thread."""
    res = {'port': port}
    t0 = time.time()
    try:
        with urllib.request.urlopen(f'http://127.0.0.1:{port}/json/list', timeout=timeout) as r:
            pages = json.load(r)
        res['browser'] = f'answered in {round(time.time() - t0, 2)} s'
        res['pages'] = [p.get('url', '')[:80] for p in pages if p.get('type') == 'page']
    except Exception as exc:   # noqa: BLE001
        res['browser'] = f'no answer in {round(time.time() - t0, 2)} s: {type(exc).__name__} {str(exc)[:80]}'
        return out(res)
    t = next((p for p in pages if (match or '') in (p.get('url') or '') and p.get('webSocketDebuggerUrl')), None)
    if not t:
        res['page'] = 'no such page'
        return out(res)
    t0 = time.time()
    try:
        ws = tcb.WS(t['webSocketDebuggerUrl'], timeout=timeout)
        ws.call('Runtime.evaluate', {'expression': '1', 'returnByValue': True})
        res['page'] = f"answered in {round(time.time() - t0, 2)} s ({t.get('url', '')[:60]})"
    except (OSError, socket.timeout, RuntimeError) as exc:
        res['page'] = f'no answer in {round(time.time() - t0, 2)} s: {type(exc).__name__}'
    out(res)


def hang(port, match, seconds):
    expr = (f'setTimeout(() => {{ const t = Date.now(); while (Date.now() - t < {int(seconds) * 1000}) {{}} }}, 200);'
            ' "armed"')
    tcb.evaluate(port, match, expr)


def heavy_file():
    path = os.path.join(SESSION, 'home', 'Downloads', 'heavy.html')
    with open(path, 'w') as f:
        f.write(HEAVY % {'tag': 'personal', 'tagj': '"personal"'})
    os.chmod(path, 0o644)
    out({'file': 'file:///home/tcpersonal/Downloads/heavy.html'})


def main(argv):
    cmd = argv[1] if len(argv) > 1 else ''
    if cmd == 'setup':
        return setup(argv[2] if len(argv) > 2 else 2)
    if cmd == 'serve':
        return serve(int(argv[2]) if len(argv) > 2 else 443)
    if cmd == 'personal-port':
        return out({'rule': personal_port()})
    if cmd == 'begin':
        return begin(argv[2] if len(argv) > 2 else 2, *argv[3:5])
    if cmd == 'state':
        return state()
    if cmd == 'procs':
        return procs()
    if cmd == 'stacks':
        return stacks(int(argv[2]))
    if cmd == 'probe':
        return probe(int(argv[2]), argv[3] if len(argv) > 3 else None)
    if cmd == 'hang':
        return hang(int(argv[2]), argv[3], argv[4])
    if cmd == 'heavy-file':
        return heavy_file()
    if cmd == 'sway':
        return out({'sway': swaymsg(*argv[2:])})
    print(__doc__)
    return 2


if __name__ == '__main__':
    try:
        sys.exit(main(sys.argv))
    except Exception as exc:   # one line the case reads, never a trace on the console
        out({'error': type(exc).__name__, 'text': str(exc)[:300]})
        sys.exit(1)
