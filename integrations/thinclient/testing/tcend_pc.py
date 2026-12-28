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
    tcend_pc.py button W H [LABEL] [tcend_layer options]   the prototype End button (again)
    tcend_pc.py buttonlog        its lines
    tcend_pc.py stop | cont      SIGSTOP / SIGCONT every process of the personal browser
    tcend_pc.py hold PATH GID    (the sandboxed socket's holder, run as a transient unit by begin)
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
    look = {'language': 'en-US', 'display_scale': 1.0}
    policy = tcpersonal.policy(dict(look, personal={}), {}, [])
    if '--fullscreen-ok' in args:
        policy['FullscreenAllowed'] = True
    with open(os.path.join(SESSION, 'policy', 'personal.json'), 'w') as f:
        json.dump(policy, f, indent=2)
    os.chmod(os.path.join(SESSION, 'policy', 'personal.json'), 0o644)
    flags = tcpersonal.flags(look) + [f'--remote-debugging-port={PORT}']
    i = 0
    while i < len(args):
        if args[i] == '--flag':
            flags.append(args[i + 1])
            i += 1
        i += 1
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


def evaluate(match, expr):
    import tcb
    t = tcb.page(PORT, match)
    if not t:
        return out({'error': 'no-page', 'match': match})
    ws = tcb.WS(t['webSocketDebuggerUrl'])
    r = ws.call('Runtime.evaluate', {'expression': expr, 'returnByValue': True, 'awaitPromise': True,
                                     'userGesture': True})
    if r.get('exceptionDetails'):
        return out({'error': 'exception', 'text': str(r['exceptionDetails'])[:300]})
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


def main(argv):
    cmd = argv[1] if len(argv) > 1 else ''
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
    if cmd == 'tree':
        return tree()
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
