#!/usr/bin/env python3
"""TEST ONLY (owner's items 177-177c, step 1): one virtual PC kept on between commands, to try where the red "End"
button of Personal can live (tcend_pc.py inside the PC, tcend_layer.py the prototype button). On the build machine,
as root, under the virtual-PC lock; the PC starts from the test stick of a built version (as the browser case).

    tcend_try.py --config tc.conf --work DIR up VERSION_DIR     start the PC, wait for the test shell and the kiosk,
                                                                copy the helpers in
    tcend_try.py ... sh 'COMMAND'                               a command on the test shell
    tcend_try.py ... pc ARGS...                                 tcend_pc.py ARGS inside the PC
    tcend_try.py ... shot LABEL                                 a screenshot (DIR/shots/end-LABEL.png)
    tcend_try.py ... click X Y                                  a left click at screen pixels X, Y
    tcend_try.py ... keys STEP...                               keys (tcpc.PC.key_events steps)
    tcend_try.py ... down                                       the PC off, the container gone
    tcend_try.py ... render TEMPLATE                            our Desk page (the ERP's www/place_holder.html, Jinja)
                                                                rendered with neutral stand-in values into
                                                                desk-real.html, pushed with the helpers: the stand-in
                                                                Desk then serves it, one app ("Drive") whose page has a
                                                                file input (tcbrowser_pc.py /upload)
Written with AI assistance (Claude Code).
"""
import argparse
import base64
import glob
import io
import json
import os
import struct
import sys
import tarfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import tclib  # noqa: E402
import tcpc  # noqa: E402

NAME = 'end'
MEMORY_MB = 3072
IN_PC = '/run/tc-test'
FILES = ('tcend_pc.py', 'tcend_layer.py', ('tcbrowser_pc.py', 'tcb.py'), 'desk-real.html',
         ('../rootfs/usr/share/thinclient/personal-extension', 'personal-extension'))
# the branch's files for tcend_pc.py install (bound over the image's in the PC's memory)
ROOTFS = ('usr/local/lib/thinclient/tcpersonal-end', 'usr/local/lib/thinclient/tcwindow.py',
          'usr/local/lib/thinclient/tcpersonal.py', 'usr/local/sbin/thinclient-profile-ctl',
          'usr/share/thinclient/pages/start.html', 'usr/share/thinclient/personal/start.html',
          'usr/share/thinclient/personal-extension/manifest.json',
          'usr/share/thinclient/personal-extension/background.js',
          'usr/share/thinclient/personal-extension/open-as-tab.js')


def state_path(work):
    return os.path.join(work, 'state.json')


def pc_of(cfg, work, version_dir=None):
    st = {}
    if os.path.exists(state_path(work)):
        st = json.load(open(state_path(work)))
    version_dir = version_dir or st['version_dir']
    box = tcpc.Box('tcd-end-try', cfg['TC_QEMU_IMAGE'], work, version_dir)
    p = tcpc.PC(box, NAME, 'uefi', 'stick', f'{NAME}-disk', '-', MEMORY_MB)
    if st.get('log'):
        p.console = tclib.Console(st['log'])
        p.started = True
    return box, p, st


# Neutral values only: no client, person or host of ours (the template's own words and code are what is tried).
DESK_CONTEXT = {
    'portal_apps': [{'id': 'drive', 'name': 'Drive', 'url': 'https://desk.tcdesk.example/upload', 'logo': '',
                     'external': False}],
    'user_name': 'Tester', 'user_short': 'T', 'entity_name': 'Test', 'entity_logo': '', 'desk_colour': 'blue',
    'desk_colours': {'blue': 'Blue'}, 'app_name': 'Desk', 'app_version': 'test', 'app_repository': '',
    'web_app': None, 'shortcuts': [], 'desk_commands': [], 'test_refresh_enabled': False, 'own_window': False,
    'portal_clean_root': False, 'screen_name': {}, 'file_tabs': {}, 'thinclient_sessions': {}, 'locale': {}}


def render(template):
    import jinja2
    env = jinja2.Environment(autoescape=False)
    page = env.from_string(open(template, encoding='utf-8').read()).render(**DESK_CONTEXT)
    with open(os.path.join(HERE, 'desk-real.html'), 'w', encoding='utf-8') as f:
        f.write(page)
    return {'rendered': len(page)}


def push(p):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode='w:gz') as tar:
        for f in FILES:
            src, dst = (f, f) if isinstance(f, str) else f
            if os.path.exists(os.path.join(HERE, src)):
                tar.add(os.path.join(HERE, src), dst)
        for rel in ROOTFS:
            if os.path.exists(os.path.join(HERE, '..', 'rootfs', rel)):     # a branch without End has fewer
                tar.add(os.path.join(HERE, '..', 'rootfs', rel), 'rootfs/' + rel)
    text = base64.b64encode(buf.getvalue()).decode()
    p.sh(f'mkdir -p {IN_PC}; chmod 755 {IN_PC}; : > {IN_PC}/b.b64', 30)
    for i in range(0, len(text), 2000):
        p.sh(f"printf %s '{text[i:i + 2000]}' >> {IN_PC}/b.b64", 30)
    return p.sh(f'base64 -d {IN_PC}/b.b64 | tar -xz --no-same-owner -C {IN_PC} && rm -f {IN_PC}/b.b64 && '
                f'chmod -R a+rX {IN_PC} && echo unpacked', 60)


def png_size(path):
    with open(path, 'rb') as f:
        head = f.read(24)
    return struct.unpack('>II', head[16:24])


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
    if a.cmd == 'render':
        print(json.dumps(render(a.rest[0])))
        return 0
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
    if a.cmd == 'sh':
        print(p.sh(' '.join(a.rest), 180))
    elif a.cmd == 'pc':
        print(p.sh(f'python3 {IN_PC}/tcend_pc.py ' + ' '.join(tclib_quote(x) for x in a.rest), 180))
    elif a.cmd == 'push':
        print(push(p))
    elif a.cmd == 'shot':
        path = p.shot(a.rest[0])
        print(path, png_size(path) if os.path.exists(path) else 'none')
    elif a.cmd == 'click':
        shots = sorted(glob.glob(os.path.join(work, 'shots', '*.png')), key=os.path.getmtime)
        w, h = png_size(shots[-1])
        p.click_at((int(a.rest[0]) + 0.5) / w, (int(a.rest[1]) + 0.5) / h)
        print(json.dumps({'clicked': a.rest, 'screen': [w, h]}))
    elif a.cmd == 'keys':
        p.key_events(a.rest)
        print('keys sent')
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


def tclib_quote(text):
    return "'" + str(text).replace("'", "'\\''") + "'"


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
