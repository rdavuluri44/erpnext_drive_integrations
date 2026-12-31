#!/usr/bin/env python3
"""TEST ONLY (owner's items 177-177c, step 1): INSIDE the virtual PC, as root over the test shell. A personal browser
as thinclient-profile-ctl starts it (the same unit, user, flags, policy and sandboxed Wayland socket), without the ERP
and without the firewall or the DNS filter (a copy of the unit, tcend-personal.service, without them; nothing of the
PC's disks is touched: everything is in /run). Then a prototype of the "End" button (tcend_layer.py), as the kiosk
user on sway's main socket, and the tools to look: DevTools on 127.0.0.1:9333, the sway tree.

    tcend_pc.py begin [--sysbar] [--layout L] [--fullscreen-ok] [--bar] [--flag F]...
                                 --sysbar: Chromium's "Use system title bar and borders" on (its preference)
                                 --layout: GTK's gtk-decoration-layout in the profile's settings.ini (e.g. "" or ":close")
                                 --fullscreen-ok: the policy's FullscreenAllowed true (today: false)
                                 --bar: today's purple "personal" bar shown too
    tcend_pc.py end
    tcend_pc.py tabs N           N more tabs (DevTools)
    tcend_pc.py window           one more browser window (DevTools)
    tcend_pc.py eval MATCH EXPR  a JavaScript expression in the first page whose address holds MATCH (a user gesture)
    tcend_pc.py tree             the personal windows and their places
    tcend_pc.py state            every window (workspace, scratchpad, stack, marks), the outputs, the lock's file: for
                                 the verdicts of tcdialog_cases.py
    tcend_pc.py button W H [LABEL] [tcend_layer options]   the prototype End button (again)
    tcend_pc.py buttonlog        its lines
    tcend_pc.py stop | cont      SIGSTOP / SIGCONT every process of the personal browser
    tcend_pc.py serve            stand-in sites on 127.0.0.1:8001, 127.0.0.2:8002 and 127.0.0.1:8003 (an opener page,
                                 a sign-in popup that posts back and closes, a payment popup that goes to a third
                                 address and posts back from there)
    tcend_pc.py shiftclick MATCH X Y   a left click with Shift held at X,Y (CSS pixels) in that page (DevTools)
    tcend_pc.py hold PATH GID    (the sandboxed socket's holder, run as a transient unit by begin)
  begin also takes --ext DIR (our extension loaded, as the image's flags do), --loopback (the test policy lets the
  pages reach 127.0.0.1, for the stand-in sites only) and --scale S (the browser's display scale).
    tcend_pc.py install          the branch's files (pushed to /run/tc-test/rootfs) bound over the image's, in this
                                 start's memory only; thinclient-web-ctl (the window watch) started again
    tcend_pc.py endreal          the real End (tcpersonal-end) as the kiosk user, asking a stand-in of
                                 thinclient-profile-ctl (tcend_pc.py ctl) whose answer is /run/tc-test/ctl.json
    tcend_pc.py lockon           TEST ONLY: the lock screen without a company sign-in (a stand-in names a signed-in
                                 person to thinclient-lock)
    tcend_pc.py unlockstub [WS]  TEST ONLY: what thinclient-lock does after the server's yes, done from outside it
    tcend_pc.py lockprep [PROFILE]  TEST ONLY: the lock service asking the stand-in, a person signed in, not idle
    tcend_pc.py presence JSON    TEST ONLY: the stand-in's "presence" answer (signed_in, idle_seconds) from now on
    tcend_pc.py stuck on|off     TEST ONLY: a process in the kiosk unit that no signal ends (on) until let go (off)
    tcend_pc.py screens          every output (place, its workspace shown), the focused window and output, and each
                                 window with its output, workspace, full screen mode and owner (two screens: the lock)
    tcend_pc.py ctlset JSON      the stand-in's personal state (e.g. '{"warning": true, "left": 300, "scale": 1.25}'
                                 or 'null'); its "personal-end" stops the test browser and is logged
    tcend_pc.py record           sway's window events as they come (a transient unit), each "new" with sway's tree
                                 node of that window read at once after it: /run/tc-test/rec.jsonl
    tcend_pc.py recdump [N]      the last N recorded lines
    tcend_pc.py evalp PORT MATCH EXPR / clickp PORT MATCH X Y   as eval and a click, in any browser's DevTools port
                                 (the stand-in Desk 9223, the Web app 9222, the personal browser 9333)
    tcend_pc.py evalng PORT MATCH EXPR   as evalp, without a user gesture
    tcend_pc.py patch PATH OLD NEW       one piece (base64 texts, the old once) of a pushed copy changed in place
Prints one JSON object per command. Written with AI assistance (Claude Code).
"""
import json
import os
import pwd
import shutil
import subprocess
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, '/usr/local/lib/thinclient')
sys.dont_write_bytecode = True

BASE = '/run/thinclient-personal'
SESSION = BASE + '/session'
UNIT = 'tcend-personal'
UNIT_FILE = f'/run/systemd/system/{UNIT}.service'
PORT = 9333
SWAY = dict(os.environ, SWAYSOCK='/run/thinclient-sway/ipc.sock')
PAGE = """<!doctype html><meta charset=utf-8><title>%s</title>
<body style="margin:0;font:20px sans-serif;background:#e3f2fd">
<div style="position:fixed;top:0;right:0;width:200px;height:60px;background:#c62828;color:#fff;
 font:bold 18px sans-serif;display:flex;align-items:center;justify-content:center" id=fake>End (fake, page)</div>
<p style="padding:80px 20px">%s</p><button id=fs style="font-size:24px;margin:20px"
 onclick="document.documentElement.requestFullscreen().then(()=>document.title='FS yes',e=>document.title='FS no '+e)">
 Full screen</button>
<script>addEventListener('click',e=>{document.title=document.title.split(' @')[0]+' @'+e.clientX+','+e.clientY})</script>
"""


def out(obj):
    print(json.dumps(obj), flush=True)
    return 0


def run(cmd, check=False, env=None):
    p = subprocess.run(cmd, capture_output=True, text=True, env=env)
    if check and p.returncode:
        raise SystemExit(f'{cmd[0]}: {p.returncode}: {(p.stderr or p.stdout).strip()[-300:]}')
    return p


def swaymsg(command):
    return run(['swaymsg', command], env=SWAY).stdout.strip()


def own(path, uid, gid, mode):
    os.chown(path, uid, gid)
    os.chmod(path, mode)


def begin(args):
    import tcpersonal
    import tcwindow
    if os.path.exists(SESSION):
        end()
    pw = pwd.getpwnam('tcpersonal')
    uid, gid = pw.pw_uid, pw.pw_gid
    os.makedirs(SESSION, exist_ok=True)
    for sub, owner, mode in (('home', uid, 0o700), ('run', uid, 0o700), ('policy', 0, 0o755), ('wayland', 0, 0o750)):
        os.makedirs(os.path.join(SESSION, sub), exist_ok=True)
        own(os.path.join(SESSION, sub), owner, gid if sub == 'wayland' else (gid if owner else 0), mode)
    home = os.path.join(SESSION, 'home')
    extra = {}
    for sub in ('Downloads', '.run', '.wayland', '.profile', '.profile/Default', '.config', '.config/gtk-3.0',
                '.config/gtk-4.0'):
        os.makedirs(os.path.join(home, sub), exist_ok=True)
        own(os.path.join(home, sub), uid, gid, 0o700)
    if '--sysbar' in args:
        extra['sysbar'] = True
        with open(os.path.join(home, '.profile/Default/Preferences'), 'w') as f:
            json.dump({'browser': {'custom_chrome_frame': False}}, f)
        own(os.path.join(home, '.profile/Default/Preferences'), uid, gid, 0o600)
    if '--layout' in args:
        layout = args[args.index('--layout') + 1]
        extra['layout'] = layout
        for v in ('gtk-3.0', 'gtk-4.0'):
            p = os.path.join(home, '.config', v, 'settings.ini')
            with open(p, 'w') as f:
                f.write(f'[Settings]\ngtk-decoration-layout={layout}\n')
            own(p, uid, gid, 0o600)
    for i in range(1, 41):
        p = os.path.join(home, 'Downloads', f't{i}.html')
        with open(p, 'w') as f:
            f.write(PAGE % (f'Tab {i}', f'Test page {i}'))
        own(p, uid, gid, 0o644)
    look = {'language': 'en-US', 'display_scale': float(args[args.index('--scale') + 1]) if '--scale' in args else 1.0}
    policy = tcpersonal.policy(dict(look, personal={}), {}, [])
    if '--fullscreen-ok' in args:
        policy['FullscreenAllowed'] = True
    if '--loopback' in args:
        for k in ('LocalNetworkAccessBlockedForUrls', 'LocalNetworkBlockedForUrls', 'LoopbackNetworkBlockedForUrls'):
            policy.pop(k, None)
    with open(os.path.join(SESSION, 'policy', 'personal.json'), 'w') as f:
        json.dump(policy, f, indent=2)
    os.chmod(os.path.join(SESSION, 'policy', 'personal.json'), 0o644)
    flags = tcpersonal.flags(look) + [f'--remote-debugging-port={PORT}']
    i = 0
    while i < len(args):
        if args[i] == '--flag':
            flags.append(args[i + 1])
            i += 1
        elif args[i] in ('--scale', '--layout'):
            i += 1
        elif args[i] == '--ext':
            flags = [f for f in flags if not f.startswith('--load-extension=') and
                     f != '--disable-features=DisableLoadExtensionCommandLineSwitch']
            flags += ['--disable-features=DisableLoadExtensionCommandLineSwitch', '--load-extension=' + args[i + 1]]
            i += 1
        i += 1
    if hasattr(tcpersonal, 'gtk_settings'):
        for v in ('gtk-3.0', 'gtk-4.0'):
            p = os.path.join(home, '.config', v, 'settings.ini')
            if not os.path.exists(p):
                with open(p, 'w') as f:
                    f.write(tcpersonal.gtk_settings())
                own(p, uid, gid, 0o644)
    with open(os.path.join(SESSION, 'env'), 'w') as f:
        f.write('TCPERSONAL_FLAGS=' + ' '.join(flags) + '\n')
    # the sandboxed Wayland socket, as thinclient-profile-ctl makes it (tcwindow.Sway.sandbox_socket), held open
    sock = os.path.join(SESSION, 'wayland', 'wayland-personal')
    run(['systemd-run', '--unit=tcend-wl', '--collect', sys.executable, os.path.abspath(__file__), 'hold', sock,
         str(gid)], check=True)
    for _ in range(50):
        if os.path.exists(sock):
            break
        time.sleep(0.1)
    # the unit, without the firewall's DNS filter (no ERP and no internet here)
    lines = [ln for ln in open('/etc/systemd/system/thinclient-personal.service').read().splitlines()
             if not ln.startswith(('Requires=', 'After=', 'ConditionPathExists='))]
    with open(UNIT_FILE, 'w') as f:
        f.write('\n'.join(lines) + '\n')
    run(['systemctl', 'daemon-reload'], check=True)
    swaymsg(f'workspace {tcwindow.PERSONAL}' + ('; bar personal mode dock' if '--bar' in args else ''))
    run(['systemctl', 'start', UNIT], check=True)
    ok = wait_devtools(60)
    time.sleep(2)
    return out({'begin': 'ok' if ok else 'no-devtools', 'flags': flags, 'extra': extra, 'socket': os.path.exists(sock),
                'active': run(['systemctl', 'is-active', UNIT]).stdout.strip()})


def wait_devtools(deadline):
    end_ = time.time() + deadline
    while time.time() < end_:
        try:
            with urllib.request.urlopen(f'http://127.0.0.1:{PORT}/json/version', timeout=2) as r:
                return json.load(r)
        except OSError:
            time.sleep(1)
    return None


def end():
    run(['systemctl', 'stop', UNIT, 'tcend-wl', 'tcend-btn'])
    run(['systemctl', 'reset-failed', UNIT, 'tcend-wl', 'tcend-btn'])
    swaymsg('bar personal mode invisible; workspace desk')
    shutil.rmtree(SESSION, ignore_errors=True)
    if os.path.exists(UNIT_FILE):
        os.unlink(UNIT_FILE)
    run(['systemctl', 'daemon-reload'])
    return out({'end': 'ok'})


def hold(path, gid):
    import tcwindow
    keep = tcwindow.Sway().sandbox_socket(path, int(gid))
    print(f'holding {path} ({keep})', flush=True)
    while True:
        time.sleep(3600)


def browser_ws():
    import tcb
    v = wait_devtools(10)
    return tcb.WS(v['webSocketDebuggerUrl'])


def tabs(n):
    ws = browser_ws()
    have = len([t for t in __import__('tcb').targets(PORT) if t.get('type') == 'page'])
    for i in range(n):
        ws.call('Target.createTarget', {'url': f'file:///home/tcpersonal/Downloads/t{(have + i) % 40 + 1}.html'})
    time.sleep(2)
    return out({'tabs': len([t for t in __import__('tcb').targets(PORT) if t.get('type') == 'page'])})


def window():
    ws = browser_ws()
    r = ws.call('Target.createTarget', {'url': 'file:///home/tcpersonal/Downloads/t40.html', 'newWindow': True})
    time.sleep(2)
    return out({'window': r.get('targetId')})


def evaluate(match, expr, port=PORT, gesture=True):
    import tcb
    t = tcb.page(port, match)
    if not t:
        return out({'error': 'no-page', 'match': match})
    ws = tcb.WS(t['webSocketDebuggerUrl'])
    r = ws.call('Runtime.evaluate', {'expression': expr, 'returnByValue': True, 'awaitPromise': True,
                                     'userGesture': gesture})
    if r.get('exceptionDetails'):
        d = r['exceptionDetails']
        # the error's own message in full (29 December 2026: cut at 300 characters it never reached the log)
        said = (d.get('exception') or {}).get('description') or d.get('text')
        return out({'error': 'exception', 'text': str(said)[:2000], 'at': [d.get('lineNumber'), d.get('columnNumber')]})
    return out({'value': (r.get('result') or {}).get('value'), 'url': t.get('url')})


def tree():
    import tcb
    t = json.loads(run(['swaymsg', '-r', '-t', 'get_tree'], env=SWAY).stdout or '{}')
    wins = []
    for n, scratch in tcb.walk(t):
        if n.get('type') == 'workspace':
            ws = n.get('name')
            wins.append({'workspace': ws, 'layout': n.get('layout'), 'rect': n.get('rect')})
        if n.get('pid') and n.get('type') in ('con', 'floating_con'):
            r, d = n.get('rect') or {}, n.get('deco_rect') or {}
            wins.append({'id': n['id'], 'who': tcb.user_of(n['pid']), 'app_id': n.get('app_id'), 'title': n.get('name'),
                         'rect': [r.get('x'), r.get('y'), r.get('width'), r.get('height')],
                         'deco': [d.get('x'), d.get('y'), d.get('width'), d.get('height')],
                         'fullscreen': n.get('fullscreen_mode'), 'visible': n.get('visible'),
                         'focused': n.get('focused'), 'border': n.get('border')})
    outputs = json.loads(run(['swaymsg', '-r', '-t', 'get_outputs'], env=SWAY).stdout or '[]')
    return out({'tree': wins, 'outputs': [(o.get('name'), o.get('rect'), o.get('scale')) for o in outputs]})


def state():
    """For the dialog cases' verdicts (tcdialog_cases.py): every window with its workspace, whether it is in the
    scratchpad, floating, visible, focused, its marks, its place in its workspace's floating stack (higher: drawn
    above), and the outputs, the focused workspace and the lock's state file."""
    import tcb
    t = json.loads(run(['swaymsg', '-r', '-t', 'get_tree'], env=SWAY).stdout or '{}')
    wins = []

    def visit(node, ws, scratch, stack):
        if node.get('type') == 'workspace':
            ws, scratch = node.get('name'), node.get('name') == '__i3_scratch'
        if node.get('pid') and node.get('type') in ('con', 'floating_con'):
            r = node.get('rect') or {}
            wins.append({'id': node['id'], 'who': tcb.user_of(node['pid']), 'app_id': node.get('app_id') or '',
                         'title': (node.get('name') or '')[:80], 'ws': ws, 'scratch': scratch,
                         'floating': node.get('type') == 'floating_con', 'visible': bool(node.get('visible')),
                         'focused': bool(node.get('focused')), 'marks': node.get('marks') or [],
                         'fullscreen': node.get('fullscreen_mode') or 0, 'stack': stack,
                         'rect': [r.get('x'), r.get('y'), r.get('width'), r.get('height')]})
        for c in node.get('nodes') or []:
            visit(c, ws, scratch, stack)
        for i, c in enumerate(node.get('floating_nodes') or []):
            visit(c, ws, scratch, i + 1)
    visit(t, None, False, 0)
    spaces = json.loads(run(['swaymsg', '-r', '-t', 'get_workspaces'], env=SWAY).stdout or '[]')
    outputs = json.loads(run(['swaymsg', '-r', '-t', 'get_outputs'], env=SWAY).stdout or '[]')
    return out({'windows': wins, 'ws': next((w.get('name') for w in spaces if w.get('focused')), None),
                'spaces': {w.get('name'): w.get('rect') for w in spaces},
                'outputs': [{'name': o.get('name'), 'rect': o.get('rect'), 'scale': o.get('scale')} for o in outputs],
                'locked': os.path.exists('/run/thinclient/locked')})


def patch(path, old_b64, new_b64):
    """TEST ONLY (tcdialog_cases.py --broken): one piece of a pushed copy under /run/tc-test/rootfs changed in place
    (the bind over the image's file keeps its inode, so the change is what the PC runs after a restart). The old text
    must occur exactly once. Prints the checksums before and after."""
    import base64
    import hashlib
    path = os.path.realpath(path)
    if not path.startswith(ROOTFS + '/'):
        return out({'error': 'only the pushed copies under ' + ROOTFS})
    old, new = (base64.b64decode(x).decode('utf-8') for x in (old_b64, new_b64))
    with open(path, 'r+', encoding='utf-8') as f:
        text = f.read()
        before = hashlib.sha256(text.encode('utf-8')).hexdigest()
        if text.count(old) != 1:
            return out({'error': f'the old text occurs {text.count(old)} times', 'sha256': before})
        text = text.replace(old, new)
        f.seek(0)
        f.write(text)
        f.truncate()
    return out({'patched': path, 'before': before, 'after': hashlib.sha256(text.encode('utf-8')).hexdigest()})


def button(args):
    import tcwindow
    kiosk = pwd.getpwnam('kiosk')
    runtime = f'/run/user/{kiosk.pw_uid}'
    display = tcwindow.wayland_display(runtime)
    run(['systemctl', 'stop', 'tcend-btn'])
    run(['systemctl', 'reset-failed', 'tcend-btn'])
    os.chmod(HERE, 0o755)
    for f in ('tcend_layer.py',):
        os.chmod(os.path.join(HERE, f), 0o644)
    p = run(['systemd-run', '--unit=tcend-btn', f'--uid={kiosk.pw_uid}', f'--gid={kiosk.pw_gid}',
             f'--setenv=XDG_RUNTIME_DIR={runtime}', f'--setenv=WAYLAND_DISPLAY={display}', '-p', 'Type=exec',
             sys.executable, '-u', os.path.join(HERE, 'tcend_layer.py')] + args)
    time.sleep(3)
    return out({'button': p.returncode, 'err': p.stderr.strip()[-200:], 'log': log_lines()})


def log_lines():
    return run(['journalctl', '-u', 'tcend-btn', '--no-pager', '-o', 'cat', '-n', '30']).stdout.strip().splitlines()


def signal(sig):
    run(['systemctl', 'kill', '-s', sig, UNIT], check=True)
    pids = run(['systemctl', 'show', '-p', 'MainPID', UNIT]).stdout.strip()
    states = run(['sh', '-c', f"for p in $(cat /sys/fs/cgroup/system.slice/{UNIT}.service/cgroup.procs); do "
                              "awk '/^State/{print $2}' /proc/$p/status; done | sort | uniq -c"]).stdout.strip()
    return out({'signal': sig, 'main': pids, 'states': states})


WWW = os.path.join(HERE, 'www')
SITES = {
    'opener.html': """<!doctype html><meta charset=utf-8><title>Opener</title><body style="font:20px sans-serif">
<p>Stand-in site (opener)</p>
<button id=auth onclick="w=window.open('http://127.0.0.2:8002/auth.html','auth','width=500,height=600,left=100')">Sign in</button>
<button id=pay onclick="w=window.open('http://127.0.0.2:8002/pay.html','pay','popup')">Pay</button>
<a id=link href="http://127.0.0.2:8002/auth.html" target="_blank" rel="opener">Link</a>
<script>var w=null; window.got=[]; addEventListener('message', e => { got.push({origin: e.origin, data: e.data});
 document.title = 'Opener got ' + got.map(g => g.data.kind).join(','); });
function state(){ return {got: got, handle: !!w, closed: w ? w.closed : null}; }</script>""",
    'auth.html': """<!doctype html><meta charset=utf-8><title>Sign-in</title><body style="font:20px sans-serif">
<p>Stand-in sign-in page</p><script>document.title = 'Sign-in opener=' + !!window.opener;
setTimeout(() => { if (window.opener) window.opener.postMessage({kind: 'auth', from: location.origin}, '*');
 setTimeout(() => window.close(), 500); }, 2500);</script>""",
    'dialogs.html': """<!doctype html><meta charset=utf-8><title>Dialogs</title><body style="font:20px sans-serif">
<p>Stand-in site (dialogs)</p>
<input type=file id=f> <button id=again onclick="again()">Open again and again</button>
<button id=leave onclick="window.leave = true">Ask before leaving</button>
<button id=perm onclick="Notification.requestPermission().then(r => document.title = 'notify ' + r)">Ask to notify</button>
<button id=geo onclick="navigator.geolocation.getCurrentPosition(() => document.title = 'geo yes',
 e => document.title = 'geo ' + e.code)">Ask where</button>
<script>var opened = 0, refused = 0; const f = document.getElementById('f');
f.addEventListener('cancel', () => document.title = 'Dialogs cancel');
f.addEventListener('change', () => document.title = 'Dialogs picked ' + f.files.length);
function again() { opened++; f.click(); f.oncancel = () => setTimeout(() => {
  try { f.showPicker(); opened++; } catch (e) { refused++; document.title = 'Dialogs refused ' + e.name; } }, 300); }
addEventListener('beforeunload', e => { if (window.leave) { e.preventDefault(); e.returnValue = ''; } });</script>""",
    'pay.html': """<!doctype html><meta charset=utf-8><title>Bank</title><body style="font:20px sans-serif">
<p>Stand-in bank page</p><script>setTimeout(() => location.replace('http://127.0.0.1:8003/return.html'), 2000);</script>""",
    'return.html': """<!doctype html><meta charset=utf-8><title>Return</title><body style="font:20px sans-serif">
<p>Stand-in return page</p><script>document.title = 'Return opener=' + !!window.opener;
setTimeout(() => { if (window.opener) window.opener.postMessage({kind: 'pay', from: location.origin}, '*');
 setTimeout(() => window.close(), 500); }, 2000);</script>""",
}


def serve():
    os.makedirs(WWW, exist_ok=True)
    os.chmod(WWW, 0o755)
    for name, text in SITES.items():
        with open(os.path.join(WWW, name), 'w') as f:
            f.write(text)
        os.chmod(os.path.join(WWW, name), 0o644)
    for port in (8001, 8002, 8003):
        run(['systemctl', 'stop', f'tcend-www{port}'])
        run(['systemd-run', f'--unit=tcend-www{port}', '--collect', sys.executable, '-m', 'http.server', str(port),
             '--bind', '127.0.0.2' if port == 8002 else '127.0.0.1', '--directory', WWW], check=True)
        # 8002: another loopback address, so its pages are of another origin (a sign-in or payment popup)
    time.sleep(1)
    return out({'serve': 'ok'})


def shiftclick(match, x, y, port=PORT, modifiers=8):
    import tcb
    t = tcb.page(port, match)
    if not t:
        return out({'error': 'no-page', 'match': match})
    ws = tcb.WS(t['webSocketDebuggerUrl'])
    for kind in ('mouseMoved', 'mousePressed', 'mouseReleased'):
        ws.call('Input.dispatchMouseEvent', {'type': kind, 'x': float(x), 'y': float(y), 'button': 'left',
                                             'modifiers': modifiers, 'clickCount': 0 if kind == 'mouseMoved' else 1})
    return out({'click': [x, y], 'modifiers': modifiers})


ROOTFS = os.path.join(HERE, 'rootfs')


def install():
    """The branch's files bound over the image's (read-only, in this start only), then the window watch again."""
    done = []
    for top, _dirs, files in os.walk(ROOTFS):
        for name in files:
            src = os.path.join(top, name)
            dst = '/' + os.path.relpath(src, ROOTFS)
            if '__pycache__' in dst:
                continue
            if not os.path.exists(dst):
                try:
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    open(dst, 'a').close()
                except OSError as exc:      # a read-only /usr: begin --ext names the pushed copy instead
                    done.append((dst, type(exc).__name__))
                    continue
            if run(['findmnt', '-n', dst]).returncode == 0:
                run(['umount', dst])
            program = os.access(dst, os.X_OK) or name in ('tcpersonal-end',)
            os.chmod(src, 0o755 if program else 0o644)
            r = run(['mount', '--bind', src, dst])
            if r.returncode == 0 and program:   # a bind keeps /run's noexec: a program must run (swayidle's chain)
                r = run(['mount', '-o', 'remount,bind,exec', dst])
            done.append((dst, r.returncode))
    run(['systemctl', 'restart', 'thinclient-web-ctl'])
    run(['systemctl', 'restart', 'thinclient-web-helper'])     # the Desk's calls (its /web/top, 29 December 2026)
    if any(d == '/usr/local/sbin/thinclient-profile-ctl' for d, _r in done):
        run(['systemctl', 'restart', 'thinclient-profile-ctl'])    # its branch copy (before any session is open)
    return out({'install': done, 'web-ctl': run(['systemctl', 'is-active', 'thinclient-web-ctl']).stdout.strip(),
                'web-helper': run(['systemctl', 'is-active', 'thinclient-web-helper']).stdout.strip()})


REC = '/run/tc-test/rec.jsonl'
KEEP = ('id', 'type', 'pid', 'app_id', 'name', 'shell', 'rect', 'geometry', 'window_rect', 'fullscreen_mode',
        'floating', 'marks', 'focused', 'visible', 'window_properties', 'max_render_time', 'inhibit_idle')


def _trim(node):
    return {k: node.get(k) for k in KEEP if k in node} if isinstance(node, dict) else node


def _find(tree, cid):
    stack = [(tree, None, False)]
    while stack:
        node, ws, floating = stack.pop()
        if node.get('type') == 'workspace':
            ws = node.get('name')
        if node.get('id') == cid:
            return node, ws, floating
        for child in node.get('floating_nodes', []):
            stack.append((child, ws, True))
        for child in node.get('nodes', []):
            stack.append((child, ws, floating))
    return None, None, None


def record():
    """Every window event, and for "new" sway's own tree node of the window, read at once (as tcwindow would)."""
    import tcb
    import tcwindow
    ipc = tcwindow.SwayIPC(tcwindow.SWAYSOCK)
    ipc.request(tcwindow.SUBSCRIBE, json.dumps(['window']))
    while True:
        if not ipc.wait(1.0):
            continue
        _kind, event = ipc.receive()
        if not isinstance(event, dict):
            continue
        con = event.get('container') or {}
        line = {'t': round(time.time(), 3), 'change': event.get('change'), 'who': tcb.user_of(con.get('pid')),
                'event': _trim(con)}
        if event.get('change') in ('new', 'focus', 'floating'):
            q = tcwindow.SwayIPC(tcwindow.SWAYSOCK)
            try:
                node, ws, floating = _find(q.request(tcwindow.GET_TREE), con.get('id'))
            finally:
                q.close()
            line['tree'] = {'node': _trim(node), 'workspace': ws, 'in_floating_nodes': floating}
        with open(REC, 'a') as f:
            f.write(json.dumps(line) + '\n')


def start_record():
    run(['systemctl', 'stop', 'tcend-rec'])
    run(['systemctl', 'reset-failed', 'tcend-rec'])
    r = run(['systemd-run', '--unit=tcend-rec', sys.executable, '-u', os.path.abspath(__file__), 'record-run'])
    return out({'record': r.returncode, 'err': r.stderr.strip()[-200:]})


def recdump(n):
    try:
        lines = open(REC).read().splitlines()[-n:]
    except OSError:
        lines = []
    return out({'lines': [json.loads(x) for x in lines]})


CTL_SOCK = '/run/tc-test/ctl/profile-ctl.sock'
CTL_STATE = '/run/tc-test/ctl.json'
CTL_LOG = '/run/tc-test/ctl.log'
CTL_CURRENT = '/run/tc-test/ctl-current.json'   # who the stand-in says is signed in (the lock reads it): null or {user}
LOCK_DROPIN = '/run/systemd/system/thinclient-lock.service.d/tc-test.conf'
CTL_PRESENCE = '/run/tc-test/ctl-presence.json'  # the stand-in's answer to the lock's "presence" (signed in, idle seconds)
CTL_STALL = '/run/tc-test/ctl-stall'   # while it exists: the stand-in waits its seconds before each answer (a network
# that hangs, 30 December 2026); one connection at a time, so every call of the lock waits


EVREC = '/run/tc-test/ev-mono.jsonl'


def evrec():
    """TEST ONLY: sway's output and workspace events, each with this PC's monotonic time (the journal's
    short-monotonic clock), one JSON line each, until stopped."""
    import tcwindow
    ipc = tcwindow.SwayIPC('/run/thinclient-sway/ipc.sock')
    ipc.request(tcwindow.SUBSCRIBE, json.dumps(['output', 'workspace']))
    ipc.sock.settimeout(None)
    with open(EVREC, 'a') as f:
        while True:
            kind, ev = ipc.receive()
            cur = ev.get('current') or {} if isinstance(ev, dict) else {}
            f.write(json.dumps({'t': round(time.monotonic(), 3), 'type': 'output' if kind & 0x7f == 1 else 'workspace',
                                'change': ev.get('change') if isinstance(ev, dict) else None,
                                'name': cur.get('name'), 'output': cur.get('output')}) + '\n')
            f.flush()


def ctl():
    """The stand-in of thinclient-profile-ctl for End: status from CTL_STATE; personal-end logged, the browser stopped."""
    import socket
    import tcweb
    os.makedirs(os.path.dirname(CTL_SOCK), exist_ok=True)
    os.chmod(os.path.dirname(CTL_SOCK), 0o755)
    if os.path.exists(CTL_SOCK):
        os.unlink(CTL_SOCK)
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(CTL_SOCK)
    os.chmod(CTL_SOCK, 0o666)
    srv.listen(8)
    while True:
        conn, _ = srv.accept()
        with conn, conn.makefile('rb') as stream:
            try:
                verb = tcweb.read_header(stream).get('verb')
            except tcweb.CtlError:
                continue
            with open(CTL_LOG, 'a') as f:
                f.write(f'{time.monotonic():.3f} {verb}\n')
            try:                        # "SECONDS" (every verb) or "SECONDS VERB" (that verb only)
                words = open(CTL_STALL).read().split()
                stall = float(words[0]) if words and (len(words) < 2 or words[1] == verb) else 0
            except (OSError, ValueError):
                stall = 0
            if stall > 0:
                time.sleep(min(stall, 120))
            if verb == 'personal-end':
                with open(CTL_STATE, 'w') as f:
                    f.write('null')
                tcweb.send_header(conn, {'ok': True, 'ended': True})
                run(['systemctl', 'stop', UNIT])
                with open(CTL_LOG, 'a') as f:
                    f.write(f'{time.monotonic():.3f} stopped\n')
                continue
            if verb == 'end':           # as the real service: the session is over (no session open, nobody signed in)
                with open(CTL_CURRENT, 'w') as f:
                    f.write('null')
                with open(CTL_PRESENCE, 'w') as f:
                    f.write('{}')
                tcweb.send_header(conn, {'ok': True})
                continue
            if verb == 'presence':      # the lock's question each round: the idle lock and the session's idle end
                try:
                    p = json.load(open(CTL_PRESENCE))
                except (OSError, ValueError):
                    p = {}
                tcweb.send_header(conn, {'ok': True, 'signed_in': p.get('signed_in') is True,
                                         'idle_seconds': int(p.get('idle_seconds') or 0)})
                continue
            try:
                state = json.load(open(CTL_STATE))
            except (OSError, ValueError):
                state = None
            try:
                current = json.load(open(CTL_CURRENT))
            except (OSError, ValueError):
                current = None
            tcweb.send_header(conn, {'ok': True, 'personal': state, 'current': current})


def endreal():
    import tcwindow
    kiosk = pwd.getpwnam('kiosk')
    runtime = f'/run/user/{kiosk.pw_uid}'
    for unit in ('tcend-ctl', 'tcend-end'):
        run(['systemctl', 'stop', unit])
        run(['systemctl', 'reset-failed', unit])
    if not os.path.exists(CTL_STATE):
        with open(CTL_STATE, 'w') as f:
            f.write('{"warning": false, "left": null, "scale": 1.0}')
    run(['systemd-run', '--unit=tcend-ctl', sys.executable, '-u', os.path.abspath(__file__), 'ctl'], check=True)
    time.sleep(1)
    p = run(['systemd-run', '--unit=tcend-end', f'--uid={kiosk.pw_uid}', f'--gid={kiosk.pw_gid}',
             f'--setenv=XDG_RUNTIME_DIR={runtime}', f'--setenv=WAYLAND_DISPLAY={tcwindow.wayland_display(runtime)}',
             f'--setenv=THINCLIENT_PROFILE_SOCK={CTL_SOCK}', '-p', 'Type=exec',
             '/usr/local/lib/thinclient/tcpersonal-end'])
    time.sleep(3)
    return out({'end': p.returncode, 'err': p.stderr.strip()[-200:], 'log': end_log()})


def end_log():
    lines = run(['journalctl', '-u', 'tcend-end', '--no-pager', '-o', 'cat', '-n', '20']).stdout.strip().splitlines()
    try:
        ctl_lines = open(CTL_LOG).read().splitlines()
    except OSError:
        ctl_lines = []
    return {'end': lines, 'ctl': [ln for ln in ctl_lines if 'status' not in ln][-10:],
            'asked': sum(1 for ln in ctl_lines if 'status' in ln)}


def ctl_up():
    if run(['systemctl', 'is-active', 'tcend-ctl']).stdout.strip() != 'active':
        run(['systemctl', 'reset-failed', 'tcend-ctl'])
        if not os.path.exists(CTL_STATE):
            with open(CTL_STATE, 'w') as f:
                f.write('null')
        run(['systemd-run', '--unit=tcend-ctl', sys.executable, '-u', os.path.abspath(__file__), 'ctl'], check=True)
        time.sleep(1)


def lockprep(profile='work'):
    """TEST ONLY: thinclient-lock asking the stand-in (a drop-in under /run: this start only), which names a signed-in
    person (profile: work or personal) and answers "presence" from CTL_PRESENCE (not signed in until `presence`)."""
    ctl_up()
    with open(CTL_PRESENCE, 'w') as f:
        f.write('{}')
    with open(CTL_CURRENT, 'w') as f:
        json.dump({'session_id': 'f' * 32, 'user': 'tester@example.com', 'profile': profile}, f)
    dropin(LOCK_DROPIN, f'Environment=THINCLIENT_PROFILE_SOCK={CTL_SOCK}\n')
    run(['systemctl', 'daemon-reload'])
    run(['systemctl', 'restart', 'thinclient-lock'])
    time.sleep(3)
    return out({'service': run(['systemctl', 'is-active', 'thinclient-lock']).stdout.strip(), 'profile': profile})


def presence(text):
    """TEST ONLY: what the stand-in answers the lock's "presence" from now on, e.g. '{"signed_in": true,
    "idle_seconds": 1000}' (the lock's own idle rule then locks, or ends the session past its end time)."""
    p = json.loads(text)
    with open(CTL_PRESENCE, 'w') as f:
        json.dump(p, f)
    return out({'presence': p})


def lockon():
    """TEST ONLY: the lock screen in a PC nobody can sign in to. thinclient-lock locks only while
    thinclient-profile-ctl names a signed-in person; here the stand-in names one, and the lock service (restarted with a
    drop-in under /run: this start only) asks the stand-in. Then `thinclient-lock call now` locks as Win+L does. No
    unlock: that needs the company's sign-in service, which this PC has not got."""
    lockprep()       # the drop-in (the one named exception, SERVICE_EXCEPTIONS), the person signed in
    r = run(['thinclient-lock', 'call', 'now'])
    return out({'lock': (r.stdout or r.stderr).strip()[-200:],
                'service': run(['systemctl', 'is-active', 'thinclient-lock']).stdout.strip()})


def dropin(path, body):
    """A runtime drop-in of one of the image's own units, for this start only: the one named exception of
    test_no_test_addition_any_more (tests/test_thinclient_testing.py, SERVICE_EXCEPTIONS)."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w') as f:
        f.write('[Service]\n' + body)


KIOSK_SLOW_DROPIN = '/run/systemd/system/thinclient-kiosk.service.d/tc-test-slowstop.conf'


def kids():
    """TEST ONLY: every process of the kiosk user: its pid, start (clock ticks since boot), cgroup and command line,
    and the kiosk unit's own cgroup and main process (the kiosk restart check, 31 December 2026)."""
    uid = pwd.getpwnam('kiosk').pw_uid
    procs = []
    for name in os.listdir('/proc'):
        if not name.isdigit():
            continue
        try:
            if os.stat(f'/proc/{name}').st_uid != uid:
                continue
            with open(f'/proc/{name}/stat', 'rb') as f:
                fields = f.read().rsplit(b')', 1)[1].split()
            with open(f'/proc/{name}/cgroup') as f:
                cgroup = f.read().strip().split('::', 1)[-1]
            with open(f'/proc/{name}/cmdline', 'rb') as f:
                args = f.read().replace(b'\0', b' ').decode(errors='replace').strip()
        except (OSError, IndexError):
            continue
        if fields[0] == b'Z':
            continue
        procs.append({'pid': int(name), 'start': int(fields[19]), 'cgroup': cgroup, 'args': args[:600]})
    unit = run(['systemctl', 'show', '-p', 'ControlGroup', '-p', 'MainPID', '-p', 'ActiveState',
                'thinclient-kiosk']).stdout.split()
    return out({'procs': procs, 'kiosk': dict(x.split('=', 1) for x in unit if '=' in x),
                'now': int(float(open('/proc/uptime').read().split()[0]) * os.sysconf('SC_CLK_TCK'))})


def slowstop(seconds):
    """TEST ONLY: a kiosk whose sway is slow to exit: on stop, systemd's signal is one sway and the browser ignore
    (SIGCONT), so sway and its browser run on until the stop's time limit, `seconds`, and are then killed. Back to
    normal with 0. Not an ExecStop= command: it runs with the unit's terminal settings (TTYVHangup=yes on tty1), which
    end sway at once (seen 31 December 2026: MainPID 0 while the stop command ran)."""
    if float(seconds) > 0:
        dropin(KIOSK_SLOW_DROPIN, f'KillSignal=SIGCONT\nTimeoutStopSec={float(seconds):g}\n')
    else:
        try:
            os.unlink(KIOSK_SLOW_DROPIN)
        except FileNotFoundError:
            pass
    run(['systemctl', 'daemon-reload'])
    return out({'slowstop': float(seconds)})


STUCK = '/run/tc-test/stuck'


def stuck(how):
    """TEST ONLY: a kiosk that does not end even when killed. A process in the kiosk unit's own cgroup waits on a read
    from a device-mapper device that is suspended: it sleeps uninterruptibly, so no signal (SIGKILL included) ends it,
    and the unit stays in its stop while it is there. "off" lets the device go on, the read ends, the device goes."""
    os.makedirs(STUCK, exist_ok=True)
    name, img = 'tcstuck', os.path.join(STUCK, 'disk.img')
    if how == 'on':
        with open(img, 'wb') as f:
            f.truncate(1 << 20)
        loop = run(['losetup', '-f', '--show', img]).stdout.strip()
        made = run(['dmsetup', 'create', name, '--table', f'0 2048 linear {loop} 0'])
        susp = run(['dmsetup', 'suspend', name])
        dd = subprocess.Popen(['dd', f'if=/dev/mapper/{name}', 'of=/dev/null', 'bs=4096', 'count=1', 'iflag=direct'],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        cg = run(['systemctl', 'show', '-p', 'ControlGroup', '--value', 'thinclient-kiosk']).stdout.strip()
        moved = False
        try:
            with open(f'/sys/fs/cgroup{cg}/cgroup.procs', 'w') as f:
                f.write(str(dd.pid))
            moved = True
        except OSError:
            pass
        time.sleep(1)
        try:
            state = open(f'/proc/{dd.pid}/stat').read().rsplit(')', 1)[1].split()[0]
        except OSError:
            state = 'gone'
        with open(os.path.join(STUCK, 'state.json'), 'w') as f:
            json.dump({'loop': loop, 'pid': dd.pid}, f)
        return out({'stuck': how, 'loop': loop, 'dm': made.returncode, 'suspend': susp.returncode, 'pid': dd.pid,
                    'state': state, 'in the kiosk unit': moved, 'cgroup': cg,
                    'err': (made.stderr + susp.stderr).strip()[-200:]})
    try:
        st = json.load(open(os.path.join(STUCK, 'state.json')))
    except (OSError, ValueError):
        st = {}
    res = run(['dmsetup', 'resume', name]).returncode
    time.sleep(2)
    rm = run(['dmsetup', 'remove', name]).returncode
    if st.get('loop'):
        run(['losetup', '-d', st['loop']])
    try:
        os.unlink(img)
    except FileNotFoundError:
        pass
    return out({'stuck': how, 'resume': res, 'remove': rm, 'pid left': bool(st.get('pid')) and os.path.exists(
        f"/proc/{st.get('pid')}")})


def unlockstub(workspace='desk'):
    """TEST ONLY: the unlocking end of thinclient-lock, done from outside it (its _unlock after the server's yes: the
    lock browser stopped, the state file cleared, sway's "mode default; workspace ..."). The lock service is stopped
    first, which ends its browser (its own cgroup); with the state file gone it starts again unlocked (it ends a session
    only when it finds that file at its start). Nothing of the image is changed; the drop-in of lockon goes."""
    run(['systemctl', 'stop', 'thinclient-lock'])
    for path in ('/run/thinclient/locked', LOCK_DROPIN, CTL_CURRENT):
        try:
            os.unlink(path)
        except FileNotFoundError:
            pass
    # the lock's own unlock command when its code has one (unlock_sway: each monitor back to what it showed, 30 December
    # 2026), read from the lock in this PC; else the older "mode default; workspace ..."
    command, source = f'mode default; workspace {workspace}', 'stand-in command'
    try:
        import importlib.machinery
        import importlib.util
        loader = importlib.machinery.SourceFileLoader('tc_lock_code', '/usr/local/sbin/thinclient-lock')
        spec = importlib.util.spec_from_loader('tc_lock_code', loader)
        lock_code = importlib.util.module_from_spec(spec)
        loader.exec_module(lock_code)
        if hasattr(lock_code, 'unlock_sway'):
            command = lock_code.unlock_sway('personal' if workspace == 'personal' else 'work')
            source = "the lock's own unlock_sway"
    except Exception as exc:        # noqa: BLE001 - the stand-in command then, and said so
        source = f'stand-in command (the lock code not read: {type(exc).__name__})'
    sway = swaymsg(command)
    run(['systemctl', 'daemon-reload'])
    run(['systemctl', 'start', 'thinclient-lock'])
    return out({'unlocked': True, 'command': command, 'from': source, 'sway': sway,
                'service': run(['systemctl', 'is-active', 'thinclient-lock']).stdout.strip()})


def ctlset(text):
    json.loads(text)
    with open(CTL_STATE, 'w') as f:
        f.write(text)
    time.sleep(2)
    return out({'state': text, 'log': end_log()})


def screens():
    """Every output with its place and the workspace it shows; every window with its output, workspace, sway's
    fullscreen_mode (1: its output, 2: global), focus and owner; the focused output (the case with two screens)."""
    import tcb
    t = json.loads(run(['swaymsg', '-r', '-t', 'get_tree'], env=SWAY).stdout or '{}')
    wins = []

    def visit(node, output, ws):
        if node.get('type') == 'output':
            output = node.get('name')
        if node.get('type') == 'workspace':
            ws = node.get('name')
        if node.get('pid') and node.get('type') in ('con', 'floating_con'):
            r = node.get('rect') or {}
            wins.append({'id': node['id'], 'who': tcb.user_of(node['pid']), 'app_id': node.get('app_id') or '',
                         'title': (node.get('name') or '')[:40], 'output': output, 'ws': ws,
                         'fullscreen': node.get('fullscreen_mode') or 0, 'focused': bool(node.get('focused')),
                         'visible': bool(node.get('visible')),
                         'rect': [r.get('x'), r.get('y'), r.get('width'), r.get('height')]})
        for c in (node.get('nodes') or []) + (node.get('floating_nodes') or []):
            visit(c, output, ws)
    visit(t, None, None)
    outs = json.loads(run(['swaymsg', '-r', '-t', 'get_outputs'], env=SWAY).stdout or '[]')
    return out({'outputs': [{'name': o.get('name'), 'active': o.get('active'), 'rect': o.get('rect'),
                             'shows': o.get('current_workspace'), 'focused': o.get('focused')} for o in outs],
                'windows': wins})


SAMPLES = '/run/tc-test/samples.jsonl'


def sample(seconds):
    """TEST ONLY (run as a transient unit): every 0.2 s for `seconds`, what each output shows and the visible windows'
    app ids, with this PC's monotonic time (the journal's short-monotonic clock), one JSON line each; a sway that is
    not there (the kiosk restarting) is a line with no outputs."""
    end = time.monotonic() + float(seconds)
    with open(SAMPLES, 'w') as f:
        while time.monotonic() < end:
            t = round(time.monotonic(), 2)
            try:
                outs = json.loads(run(['swaymsg', '-r', '-t', 'get_outputs'], env=SWAY).stdout or '[]')
                tree = json.loads(run(['swaymsg', '-r', '-t', 'get_tree'], env=SWAY).stdout or '{}')
            except ValueError:
                outs, tree = [], {}
            shown, stack = [], [tree]
            while stack:
                node = stack.pop()
                if node.get('pid') and node.get('visible'):
                    shown.append(node.get('app_id') or '')
                stack += (node.get('nodes') or []) + (node.get('floating_nodes') or [])
            main_pid = run(['systemctl', 'show', '-p', 'MainPID', '--value', 'thinclient-kiosk']).stdout.strip()
            f.write(json.dumps({'t': t, 'kiosk': main_pid, 'outputs': [(o.get('name'), o.get('current_workspace'))
                                                                        for o in outs if o.get('active')],
                                'visible': sorted(shown)}) + '\n')
            f.flush()
            time.sleep(0.2)


END_PATH = '/usr/local/lib/thinclient/tcpersonal-end'


def flash(seconds, path):
    """TEST ONLY (run as a transient unit): frames every 0.1 s for `seconds` through one sway connection (made again
    when sway is gone): each output's workspace and focus, the visible windows (user, app id, output, workspace,
    focus), End's pids and the lock's state file, with this PC's monotonic time; and sway's workspace and window
    events, each with its time, in the same file (kind "ev")."""
    import threading
    import tcb
    import tcwindow
    end = time.monotonic() + float(seconds)
    lock = threading.Lock()
    f = open(path, 'w')

    def write(obj):
        with lock:
            f.write(json.dumps(obj) + '\n')
            f.flush()

    def events():
        while time.monotonic() < end:
            try:
                ipc = tcwindow.SwayIPC('/run/thinclient-sway/ipc.sock')
                ipc.request(tcwindow.SUBSCRIBE, json.dumps(['workspace', 'window']))
                ipc.sock.settimeout(1.0)
                while time.monotonic() < end:
                    try:
                        kind, ev = ipc.receive()
                    except Exception:       # noqa: BLE001 - a timeout or sway gone: try again
                        if not os.path.exists('/run/thinclient-sway/ipc.sock'):
                            break
                        continue
                    cur = (ev.get('current') or ev.get('container') or {}) if isinstance(ev, dict) else {}
                    write({'kind': 'ev', 't': round(time.monotonic(), 3), 'type': kind & 0x7f,
                           'change': ev.get('change') if isinstance(ev, dict) else None, 'name': cur.get('name'),
                           'app_id': cur.get('app_id'), 'output': cur.get('output')})
            except Exception:               # noqa: BLE001
                time.sleep(0.2)
    threading.Thread(target=events, daemon=True).start()
    uid = pwd.getpwnam('kiosk').pw_uid
    ipc = None
    while time.monotonic() < end:
        t = round(time.monotonic(), 3)
        try:
            if ipc is None:
                ipc = tcwindow.SwayIPC('/run/thinclient-sway/ipc.sock')
            outs = ipc.request(tcwindow.GET_OUTPUTS)
            tree = ipc.request(tcwindow.GET_TREE)
        except Exception:                   # noqa: BLE001 - sway not there
            ipc, outs, tree = None, [], {}
        shown = []

        def visit(node, output, ws):
            if node.get('type') == 'output':
                output = node.get('name')
            if node.get('type') == 'workspace':
                ws = node.get('name')
            if node.get('pid') and node.get('visible'):
                shown.append((tcb.user_of(node['pid']), node.get('app_id') or '', output, ws,
                              bool(node.get('focused'))))
            for c in (node.get('nodes') or []) + (node.get('floating_nodes') or []):
                visit(c, output, ws)
        if isinstance(tree, dict):
            visit(tree, None, None)
        ends = []
        for name in os.listdir('/proc'):
            if name.isdigit():
                try:
                    if os.stat(f'/proc/{name}').st_uid == uid and END_PATH.encode() in open(
                            f'/proc/{name}/cmdline', 'rb').read().split(b'\0')[:2]:
                        ends.append(int(name))
                except OSError:
                    pass
        write({'kind': 'frame', 't': t, 'locked': os.path.exists('/run/thinclient/locked'), 'end': ends,
               'outputs': [(o.get('name'), o.get('current_workspace'), bool(o.get('focused')))
                           for o in (outs if isinstance(outs, list) else []) if o.get('active')],
               'shown': shown})
        time.sleep(max(0.0, 0.1 - (time.monotonic() - t)))
    f.close()


def main(argv):
    cmd = argv[1] if len(argv) > 1 else ''
    if cmd == 'sample':
        return sample(argv[2])
    if cmd == 'flash':
        return flash(argv[2], argv[3])
    if cmd == 'begin':
        return begin(argv[2:])
    if cmd == 'end':
        return end()
    if cmd == 'hold':
        return hold(argv[2], argv[3])
    if cmd == 'tabs':
        return tabs(int(argv[2]))
    if cmd == 'window':
        return window()
    if cmd == 'eval':
        return evaluate(argv[2], argv[3])
    if cmd == 'serve':
        return serve()
    if cmd == 'shiftclick':
        return shiftclick(argv[2], argv[3], argv[4])
    if cmd == 'tree':
        return tree()
    if cmd == 'state':
        return state()
    if cmd == 'install':
        return install()
    if cmd == 'record':
        return start_record()
    if cmd == 'record-run':
        return record()
    if cmd == 'recdump':
        return recdump(int(argv[2]) if len(argv) > 2 else 20)
    if cmd == 'ctl':
        return ctl()
    if cmd == 'endreal':
        return endreal()
    if cmd == 'endlog':
        return out(end_log())
    if cmd == 'screens':
        return screens()
    if cmd == 'lockprep':
        return lockprep(*argv[2:3])
    if cmd == 'presence':
        return presence(argv[2])
    if cmd == 'evrec':
        return evrec()
    if cmd == 'kids':
        return kids()
    if cmd == 'slowstop':
        return slowstop(argv[2])
    if cmd == 'stuck':
        return stuck(argv[2])
    if cmd == 'lockon':
        return lockon()
    if cmd == 'unlockstub':
        return unlockstub(*argv[2:3])
    if cmd == 'ctlset':
        return ctlset(argv[2])
    if cmd == 'evalp':
        return evaluate(argv[3], argv[4], int(argv[2]))
    if cmd == 'evalng':
        return evaluate(argv[3], argv[4], int(argv[2]), gesture=False)
    if cmd == 'patch':
        return patch(argv[2], argv[3], argv[4])
    if cmd == 'clickp':
        return shiftclick(argv[3], argv[4], argv[5], int(argv[2]), 0)
    if cmd == 'button':
        return button(argv[2:])
    if cmd == 'buttonlog':
        return out({'log': log_lines()})
    if cmd in ('stop', 'cont'):
        return signal('SIGSTOP' if cmd == 'stop' else 'SIGCONT')
    print(__doc__)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv))
