#!/usr/bin/env python3
"""TEST ONLY (P198, the last copy, 29 December 2026): one virtual PC for the live proof, on the build machine as root
under both locks, with tcpc.py and tclib.py (their box, and the test stick of a built version); tcoff_run.sh runs it.

    tcoff_try.py --config tc.conf --work DIR up VERSION_DIR   start, wait for the test shell and the kiosk, push
    tcoff_try.py ... pc ARGS...        tcoff_pc.py ARGS inside the PC
    tcoff_try.py ... tcb ARGS...       tcb.py (tcbrowser_pc.py) ARGS inside the PC
    tcoff_try.py ... link on|off       the PC's network cable (QEMU's set_link)
    tcoff_try.py ... shot LABEL        a screenshot (DIR/shots/off-LABEL.png)
    tcoff_try.py ... down              the PC off, the container gone
Written with AI assistance (Claude)."""
import argparse
import base64
import glob
import io
import json
import os
import sys
import tarfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import tclib  # noqa: E402
import tcpc  # noqa: E402

NAME = 'off'
MEMORY_MB = 3072
IN_PC = '/run/tc-test'
FILES = (('tcbrowser_pc.py', 'tcb.py'), 'tcoff_pc.py')
CHANGED = ['usr/local/lib/thinclient/tcsettings.py', 'usr/local/sbin/thinclient-consent-host',
           'usr/local/sbin/thinclient-profile-ctl', 'usr/share/thinclient/pages/start.html'] + [
    'usr/share/thinclient/consent-extension/' + n for n in
    ('background.js', 'desk-offline.js', 'manifest.json', 'offline-page.js', 'offline-view.js', 'offline.html',
     'offline.js')]


def state_path(work):
    return os.path.join(work, 'state.json')


def pc_of(cfg, work, version_dir=None):
    st = {}
    if os.path.exists(state_path(work)):
        st = json.load(open(state_path(work)))
    version_dir = version_dir or st['version_dir']
    box = tcpc.Box('tcd-off-try', cfg['TC_QEMU_IMAGE'], work, version_dir)
    p = tcpc.PC(box, NAME, 'uefi', 'stick', f'{NAME}-disk', '-', MEMORY_MB)
    if st.get('log'):
        p.console = tclib.Console(st['log'])
        p.started = True
    return box, p, st


def push(p):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode='w:gz') as tar:
        for f in FILES:
            src, dst = (f, f) if isinstance(f, str) else f
            tar.add(os.path.join(HERE, src), dst)
        for rel in CHANGED:
            tar.add(os.path.join(HERE, '..', 'rootfs', rel), 'rootfs/' + rel)
    text = base64.b64encode(buf.getvalue()).decode()
    p.sh(f'mkdir -p {IN_PC}; chmod 755 {IN_PC}; : > {IN_PC}/b.b64', 30)
    for i in range(0, len(text), 2000):
        p.sh(f"printf %s '{text[i:i + 2000]}' >> {IN_PC}/b.b64", 30)
    return p.sh(f'base64 -d {IN_PC}/b.b64 | tar -xz --no-same-owner -C {IN_PC} && rm -f {IN_PC}/b.b64 && '
                f'chmod -R a+rX {IN_PC} && echo unpacked', 60)


def quote(text):
    return "'" + str(text).replace("'", "'\\''") + "'"


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--config', required=True)
    ap.add_argument('--work', required=True)
    ap.add_argument('cmd')
    ap.add_argument('rest', nargs=argparse.REMAINDER)
    a = ap.parse_args(argv)
    cfg = tclib.load_config(a.config)
    work = os.path.abspath(a.work)
    os.makedirs(work, mode=0o700, exist_ok=True)
    if a.cmd == 'up':
        version_dir = os.path.abspath(a.rest[0])
        box, p, _ = pc_of(cfg, work, version_dir)
        box.up()
        box.disk(f'{NAME}-disk', 'blank')
        p.start()
        json.dump({'version_dir': version_dir, 'log': p.console.path if hasattr(p.console, 'path') else
                   sorted(glob.glob(os.path.join(work, 'logs', f'{NAME}-*.log')))[-1]}, open(state_path(work), 'w'))
        shell = p.wait(tcpc.SHELL_MARK, 300)
        kiosk = p.wait(r'Started thinclient-kiosk\.service', 180)
        print(json.dumps({'shell': bool(shell), 'kiosk': bool(kiosk)}))
        if shell:
            time.sleep(10)
            print(push(p))
        return 0
    box, p, st = pc_of(cfg, work)
    if a.cmd == 'pc':
        print(p.sh(f'python3 {IN_PC}/tcoff_pc.py ' + ' '.join(quote(x) for x in a.rest), 180))
    elif a.cmd == 'tcb':
        print(p.sh(f'python3 {IN_PC}/tcb.py ' + ' '.join(quote(x) for x in a.rest), 180))
    elif a.cmd == 'sh':
        print(p.sh(' '.join(a.rest), 180))
    elif a.cmd == 'link':
        print(p.hmp('set_link n0 ' + ('on' if a.rest[0] == 'on' else 'off')))
    elif a.cmd == 'shot':
        p.hmp('mouse_move 4 4')        # wake a screen the idle time switched off
        time.sleep(2)
        print(p.shot(a.rest[0]))
    elif a.cmd == 'down':
        try:
            p.off()
        finally:
            box.down()
            os.unlink(state_path(work))
        print('down')
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
