#!/usr/bin/env python3
"""TEST ONLY (owner's items 177-177c, step 1): one virtual PC kept on between commands, to try where the red "End"
button of Personal can live (tcend_pc.py inside the PC, tcend_layer.py the prototype button). On the build machine,
as root, under the virtual-PC lock; the PC starts from the test stick of a built version (as the browser case).

    tcend_try.py --config tc.conf --work DIR up VERSION_DIR [heads=2]   start the PC (heads=2: two screens), wait for the test shell and the kiosk,
                                                                copy the helpers in
    tcend_try.py ... sh 'COMMAND'                               a command on the test shell
    tcend_try.py ... pc ARGS...                                 tcend_pc.py ARGS inside the PC
    tcend_try.py ... shot LABEL [HEAD]                          a screenshot (DIR/shots/end-LABEL.png; HEAD 1: the second screen)
    tcend_try.py ... click X Y                                  a left click at screen pixels X, Y
    tcend_try.py ... clickf XF YF                               a left click at fractions of the whole pointer area
    tcend_try.py ... keys STEP...                               keys (tcpc.PC.key_events steps)
    tcend_try.py ... down                                       the PC off, the container gone
    tcend_try.py ... render TEMPLATE [browser] [recorder]       our Desk page (the ERP's www/place_holder.html, Jinja)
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
MEMORY_MB = int(os.environ.get("TC_END_MEMORY_MB", "3072"))   # the virtual PC's memory (a turn may set it)
IN_PC = '/run/tc-test'
FILES = ('tcend_pc.py', 'tcend_layer.py', ('tcbrowser_pc.py', 'tcb.py'), 'desk-real.html', 'tclockpage_probe.py',
         ('../rootfs/usr/share/thinclient/personal-extension', 'personal-extension'))
# the branch's files for tcend_pc.py install (bound over the image's in the PC's memory)
ROOTFS = ('usr/local/lib/thinclient/tcpersonal-end', 'usr/local/lib/thinclient/tcwindow.py',
          'usr/local/lib/thinclient/tcpersonal.py', 'usr/local/sbin/thinclient-profile-ctl',
          'usr/share/thinclient/pages/start.html', 'usr/share/thinclient/personal/start.html',
          'usr/share/thinclient/personal-extension/manifest.json',
          'usr/share/thinclient/personal-extension/background.js',
          'usr/share/thinclient/personal-extension/open-as-tab.js',
          # 29 December 2026: the Desk's report without a show (POST /web/top): the helper and the window service
          'usr/local/sbin/thinclient-web-ctl', 'usr/local/sbin/thinclient-web-helper')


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


# Harness only: the Desk's report of its top row without a show (POST /web/top, 29 December 2026), as the Desk's own
# part is to send it (built on the ERP's branch): the row's bottom times devicePixelRatio, rounded up, once it is drawn
# and whenever it changes (zoom, window size), at most once a second. Put into the rendered page only when the page
# has no /web/top of its own, so the Desk's real code is what runs once it is there. window.tcTopSent: the last answer.
STAND_IN_TOP = """<script>/* harness stand-in: the Desk's POST /web/top */(()=>{let last=0,at=0,timer=null;
const px=()=>{const h=document.getElementById('ph-top');return h?Math.ceil(Math.max(1,h.getBoundingClientRect().bottom)*
(window.devicePixelRatio||1)):0};
const send=()=>{timer=null;const n=px(),t=window.thinclientWebToken;if(!n||n===last||typeof t!=='string')return;
const wait=1000-(Date.now()-at);if(wait>0){timer=setTimeout(send,wait);return}last=n;at=Date.now();
fetch('http://127.0.0.1:8768/web/top',{method:'POST',cache:'no-store',credentials:'omit',headers:{'Content-Type':
'application/json','X-Thinclient-Web-Token':t},body:JSON.stringify({top:n})}).then(r=>{window.tcTopSent={top:n,
status:r.status};if(!r.ok)last=0}).catch(e=>{window.tcTopSent={top:n,status:String(e)};last=0})};
const soon=()=>{if(!timer)timer=setTimeout(send,50)};addEventListener('resize',soon);setInterval(soon,1000);soon()})();
</script>"""

# Harness only: watches the page's own fetches to /web/top (the body and the answer, or the error), kept in
# localStorage "tcTopLog" across reloads; it changes nothing the page does. Put at the top of <head> by with_recorder.
RECORD_TOP = """<script>/* harness recorder: the page's own /web/top, and the page's script errors of this load */(()=>{
const F=window.fetch.bind(window);localStorage.setItem('tcErrors','[]');
const E=m=>{try{const l=JSON.parse(localStorage.getItem('tcErrors')||'[]');l.push(m);localStorage.setItem('tcErrors',JSON.stringify(l.slice(-20)))}catch(_){}};
addEventListener('error',e=>E({t:Date.now(),msg:String(e.message),line:e.lineno,col:e.colno}));
addEventListener('unhandledrejection',e=>E({t:Date.now(),msg:'rejection '+String(e.reason&&e.reason.stack||e.reason).slice(0,300)}));
const L=()=>{try{return JSON.parse(localStorage.getItem('tcTopLog')||'[]')}catch(_){return[]}};
const add=r=>{const l=L();l.push(r);localStorage.setItem('tcTopLog',JSON.stringify(l.slice(-40)))};
window.fetch=function(u,i){const s=String(u&&u.url||u);if(!s.includes('/web/top'))return F(u,i);
const r={t:Date.now(),body:i&&typeof i.body==='string'?i.body:String(i&&i.body)};
return F(u,i).then(x=>{r.status=x.status;add(r);return x},e=>{r.error=String(e);add(r);throw e})}})();</script>"""


def with_recorder(page):
    return page.replace('<head>', '<head>' + RECORD_TOP, 1) if '<head>' in page else RECORD_TOP + page


# The Desk with its Browser part (the review of the zoomed FAIL, 30 December 2026): the Desk's report of its row
# (/web/top) is in that part only (its code runs for a thin client with the Browser button, menu and settings), so a page
# rendered with web_app None never sends it. Used for the round with the Desk's own /web/top; the other cases keep the
# page without the Browser part.
DESK_WEB_APP = {'downloads_check_seconds': 4, 'handover_max_mb': 100}


def render_page(template, browser=False, recorder=False):
    import jinja2
    env = jinja2.Environment(autoescape=False)
    context = dict(DESK_CONTEXT, web_app=DESK_WEB_APP) if browser else DESK_CONTEXT
    page = env.from_string(open(template, encoding='utf-8').read()).render(**context)
    if '/web/top' not in page:
        page = page.replace('</body>', STAND_IN_TOP + '</body>', 1) if '</body>' in page else page + STAND_IN_TOP
    return with_recorder(page) if recorder else page


def render(template, browser=False, recorder=False):
    page = render_page(template, browser, recorder)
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
        # TC_END_TREE and TC_END_ROOTFS (30 December 2026, the two-screen lock): the product files from another
        # checkout (its integrations/thinclient), only those named (comma-separated, below rootfs/), for `pc install`
        tree = os.environ.get('TC_END_TREE') or os.path.join(HERE, '..')
        names = [n for n in os.environ.get('TC_END_ROOTFS', '').split(',') if n] or ROOTFS
        for rel in names:
            if os.path.exists(os.path.join(tree, 'rootfs', rel)):     # a branch without End has fewer
                tar.add(os.path.join(tree, 'rootfs', rel), 'rootfs/' + rel)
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
        print(json.dumps(render(a.rest[0], 'browser' in a.rest[1:], 'recorder' in a.rest[1:])))
        return 0
    if a.cmd == 'up':
        version_dir = os.path.abspath(a.rest[0])
        box, p, _ = pc_of(cfg, work, version_dir)
        if 'heads=2' in a.rest[1:]:     # two screens: virtio-vga with two outputs (tcpc.PC.heads), as a desks PC has
            p.heads = 2
        if 'heads=3' in a.rest[1:]:     # three screens (the lock over three monitors, 30 December 2026)
            p.heads = 3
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
    elif a.cmd == 'shot':           # shot LABEL [HEAD]: HEAD 1 is the second screen of a PC started with heads=2
        path = p.shot(a.rest[0], int(a.rest[1]) if len(a.rest) > 1 else None)
        print(path, png_size(path) if os.path.exists(path) else 'none')
    elif a.cmd == 'click':
        shots = sorted(glob.glob(os.path.join(work, 'shots', '*.png')), key=os.path.getmtime)
        w, h = png_size(shots[-1])
        p.click_at((int(a.rest[0]) + 0.5) / w, (int(a.rest[1]) + 0.5) / h)
        print(json.dumps({'clicked': a.rest, 'screen': [w, h]}))
    elif a.cmd == 'clickf':         # clickf XF YF: a left click at fractions of the whole pointer area (two screens:
        # the USB tablet's range spans sway's whole layout, so 0.75 of the width is the middle of the right screen)
        p.click_at(float(a.rest[0]), float(a.rest[1]))
        print(json.dumps({'clicked': a.rest}))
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
