#!/usr/bin/env python3
"""TEST ONLY: the live cases of "Dialog windows stay above their window" (guide thin-clients.md), each with a verdict.
On the build machine, as root, under the virtual-PC lock, in the PC that tcend_try.py started (same --config and
--work). Every case prints one line "CASE <name>: PASS|FAIL|NOT RUN - <why>", its number of checks and its evidence;
the run ends with a table, also written to WORK/cases.json.

    tcdialog_cases.py --config tc.conf --work DIR prepare      files to pick, the stand-in Desk and sites, the recorder
    tcdialog_cases.py ... run [--old] CASE...                  the cases, in that order ("all": every case below)
    tcdialog_cases.py ... broken CASE...                       each case's proof that it can fail (BROKEN): broken,
                                                               run (FAULT SEEN with its reason), put back (checksum
                                                               compared), run again (PASS)
    tcdialog_cases.py ... list

How a verdict is made (review of 29 December 2026: a PASS must never come without having looked):
- need(value, why): a precondition (the state read, the Desk's top row read above 0, the scale read back, the front
  window after each switch, the chooser or the popups opened, Guest started). One that fails ends the case NOT RUN,
  with why. A case that breaks is NOT RUN too, never FAIL.
- check(ok, what): one verdict check, counted. FAIL when any check failed; PASS only when every one held and there
  was at least one; no check at all is NOT RUN.
- A check that failed before a precondition broke keeps the case FAIL, with both reasons.
- --old: the run on the image's own code (before tcend_pc.py install). A case run there is "FAULT SEEN" only when it
  failed with the reason expected for it (OLD_FAULT, written before the run); any other FAIL is "FAIL (not the
  expected fault)". A case whose fault the old code does not show gets a broken variant (BROKEN): one piece of the
  copy pushed into the PC changed (it must occur exactly once; never in the branch), or one precondition taken away;
  FAULT SEEN with its expected reason, then put back, its checksum compared, and PASS.
- The display scale is set as the product sets it: --force-device-scale-factor in the browsers' flags (tcb.py setup
  N SCALE, the kiosk started again), sway's own scale left at 1, and read back as the Desk page's devicePixelRatio.

The verdicts read sway's tree in the PC (tcend_pc.py state). A dialog is a GTK window of one of our browsers (app_id
"chromium"). "Good" for an open dialog: on the workspace shown, not in the scratchpad, floating, visible, with the
keyboard, drawn above every other floating window there, inside the screen and below its box's top (the Desk's
workspace: below the Desk's top row). After every switch the case also checks which program has the keyboard.

The unlock here is tcend_pc.py unlockstub, not thinclient-lock's own unlock (that needs the company's sign-in
service): case 8 says so, and the real unlock counts as untried.

Written with AI assistance (Claude Code).
"""
import argparse
import json
import math
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import tclib  # noqa: E402
import tcend_try  # noqa: E402

DESK_PORT, WEB_PORT, GUEST_PORT = 9223, 9222, 9333
DESK = 'tcdesk'
GUEST_PAGE = '127.0.0.1:8001'
FILE = 'apick.txt'
HOMES = {'kiosk': '/home/kiosk', 'tcweb': '/home/tcweb/Files', 'tcpersonal': '/home/tcpersonal'}
GTK = 'chromium'                      # the app_id of GTK's dialogs in all three browsers (recorded 28 December 2026)
KEYS = {'/': 'slash', '.': 'dot', '-': 'minus', '_': 'shift-minus', ' ': 'spc', ':': 'shift-semicolon'}
UPLOAD_FRAME = "[...document.querySelectorAll('iframe')].find(f=>(f.src||'').includes('/upload'))"
# the fault each case shows on the image's own code (the reasons good() and the cases give)
OLD_FAULT = {'3': ('no keyboard', 'tiled', 'under another floating window', 'not visible', 'on workspace', 'gone'),
             'top-row': ('over the top row', 'no keyboard', 'under another floating window', 'not visible',
                         'in the scratchpad', 'on workspace'),
             'both': ('tiled',), '7': ('tiled',), '2-save': ('tiled',), 'small': ('outside the screen',),
             '10': ('outside the screen',)}
TCWINDOW = '/run/tc-test/rootfs/usr/local/lib/thinclient/tcwindow.py'
# case: (what is broken, the copy's file, the old text (once), the new text, the reasons expected), or a precondition
# variant: (what, None, the variant's name, None, the reasons expected)
BROKEN = {
    'scales-1.5': ('show_web does not put open dialogs back in their box', TCWINDOW,
                   "        for cid in dialogs:\n            self.keep_inside(cid)\n",
                   "        for cid in []:\n            self.keep_inside(cid)\n", ('over the top row',)),
    '8': ('front_dialog gives nothing the keyboard back', TCWINDOW,
          '        command, or None."""\n', '        command, or None."""\n        return None\n', ('no keyboard',)),
    '9': ('known_dialogs finds none after a restart', TCWINDOW,
          '        dialog open then stays a dialog."""\n        found = []\n',
          '        dialog open then stays a dialog."""\n        found = []\n        return found\n',
          ('tiled', 'no keyboard', 'under another floating window', 'not visible', 'gone')),
    '12': ('note_dialog takes every new window for a dialog', TCWINDOW,
           '        one."""\n        cid = con.get(\'id\')\n',
           '        one."""\n        cid = con.get(\'id\')\n        if isinstance(cid, int) and cid not in self.seen:\n'
           "            with self.lock:\n                self.dialogs[cid] = con.get('pid')\n            return True\n",
           ('taken for a dialog',)),
    '1': ('no file to pick in the browsers\' homes', None, 'nofile', None, ("Desk: 'Upload'", "Desk: 'Upload cancel'")),
    '5': ('the asks come with a user gesture', None, 'gesture', None, ('a chooser opened',)),
}


class NotRun(Exception):
    """A precondition of the case did not hold: it says nothing about the code."""


# lock-2-slowstop / lock-2-cutstop: how long the old sway runs on after the stop's signal (31 December 2026: 20 s was
# used up before the screens were read, and the kiosk's next sway answered instead)
SLOW_STOP_SECONDS = 60


class Run:
    def __init__(self, cfg, work, old=False):
        self.work, self.old = work, old
        self.box, self.p, _ = tcend_try.pc_of(cfg, work)
        self.results = []
        self.bad, self.ev, self.checks = [], [], 0
        self.variant, self.expected = None, None     # a broken variant's name and its expected reasons
        self.scale = 1.0
        self.record = 'cases-old.json' if old else 'cases.json'

    # ---------- the verdict ----------
    @staticmethod
    def need(value, why):
        if not value:
            raise NotRun(why)
        return value

    def check(self, ok, what):
        self.checks += 1
        if not ok:
            self.bad.append(what)
        return ok

    def note(self, line):
        self.ev.append(str(line))

    def run_case(self, name, fn):
        self.bad, self.ev, self.checks = [], [], 0
        not_run = None
        try:
            fn()
        except NotRun as exc:
            not_run = str(exc)
        except Exception as exc:        # noqa: BLE001 - a broken case says nothing about the code
            not_run = f'the case broke: {type(exc).__name__}: {str(exc)[:200]}'
        if not_run is None and not self.checks:
            not_run = 'no check was made'
        if not_run and not self.bad:
            word, why = 'NOT RUN', not_run + (f' (after {self.checks} checks)' if self.checks else '')
        elif self.bad:
            word, why = 'FAIL', '; '.join(self.bad) + (f'; then NOT RUN: {not_run}' if not_run else '')
            if self.old or self.expected:
                expected = self.expected or OLD_FAULT.get(name.split(' ')[0])
                if expected and any(e in b for b in self.bad for e in expected):
                    word = 'FAULT SEEN'
                else:
                    word = 'FAIL (not the expected fault)'
        else:
            word, why = 'PASS', f'all {self.checks} checks held'
        print(f'CASE {name}: {word} - {why}', flush=True)
        for line in self.ev:
            print(f'    {line}', flush=True)
        self.results.append({'case': name, 'verdict': word, 'why': why, 'checks': self.checks, 'evidence': self.ev,
                             'old': self.old, 'broken': self.variant})
        with open(os.path.join(self.work, self.record), 'w') as f:
            json.dump(self.results, f, indent=1)

    # ---------- the PC ----------
    def sh(self, command, timeout=180):
        return self.p.sh(command, timeout)

    def pc(self, *args, timeout=180):
        text = self.sh(f'python3 {tcend_try.IN_PC}/tcend_pc.py ' + ' '.join(tcend_try.tclib_quote(a) for a in args),
                       timeout)
        for line in reversed(text.strip().splitlines()):
            if line.startswith('{'):
                try:
                    return json.loads(line)
                except ValueError:
                    break
        return {'raw': text[-300:]}

    def js(self, port, match, expr):
        return self.pc('evalp', str(port), match, expr).get('value')

    def state(self):
        st = self.pc('state')
        return self.need(st if isinstance(st.get('windows'), list) and st.get('outputs') else None,
                         f'sway state not read ({str(st)[:120]})')

    def screen(self, st=None):
        st = st or self.state()
        o = st['outputs'][0]
        r, k = o.get('rect') or {}, float(o.get('scale') or 1.0)
        return r.get('width', 0), r.get('height', 0), k

    def click(self, x, y, st=None):
        """A real click (the USB tablet) at sway's pixels x, y."""
        w, h, _k = self.screen(st)
        self.need(w and h, 'the screen size not read')
        self.p.click_at((x + 0.5) / w, (y + 0.5) / h)
        time.sleep(0.8)

    def keys(self, steps):
        self.p.key_events(steps)
        time.sleep(0.6)

    def type(self, text):
        for c in text:
            k = KEYS.get(c, f'shift-{c.lower()}' if c.isupper() else c)
            self.p.hmp(f'sendkey {k}')
            time.sleep(0.12)

    def shot(self, label):
        try:
            self.note(self.p.shot(f'case-{label}'))
        except Exception as exc:        # noqa: BLE001 - a missing picture does not decide a case
            self.note(f'no shot ({type(exc).__name__})')

    # ---------- what is on the screen ----------
    @staticmethod
    def dialogs(st, who=None):
        return [w for w in st['windows'] if w['app_id'] == GTK and (who is None or w['who'] == who)]

    @staticmethod
    def keyboard(st):
        """Whose window has the keyboard (kiosk, tcweb, tcpersonal), or None."""
        return next((w['who'] for w in st['windows'] if w['focused']), None)

    @staticmethod
    def web_front(st):
        return any(w['who'] == 'tcweb' and w['app_id'] != GTK and not w['scratch'] and w['visible'] and
                   w['ws'] == st['ws'] for w in st['windows'])

    def css(self):
        """sway's pixels per CSS pixel of the Desk page: its devicePixelRatio over sway's own scale."""
        dpr = self.js(DESK_PORT, DESK, 'window.devicePixelRatio')
        self.need(isinstance(dpr, (int, float)) and dpr > 0, "the Desk page's devicePixelRatio not read")
        return float(dpr) / self.screen()[2]

    def desk_top(self):
        """The Desk's top row's bottom edge in sway's pixels (its header, read in the page, times css())."""
        v = self.js(DESK_PORT, DESK, "(()=>{const h=document.getElementById('ph-top');"
                                     "return h?h.getBoundingClientRect().bottom:0})()")
        self.need(float(v or 0) > 0, "the Desk's top row not read")
        return float(v) * self.css()

    def good(self, st, d, top=0.0):
        """What is wrong with an open dialog (empty: good)."""
        bad = []
        if d['scratch']:
            bad.append('in the scratchpad')
        if d['ws'] != st['ws']:
            bad.append(f"on workspace {d['ws']}, {st['ws']} shown")
        if not d['floating']:
            bad.append('tiled')
        if not d['visible']:
            bad.append('not visible')
        if not d['focused']:
            bad.append('no keyboard')
        same = [w for w in st['windows'] if w['ws'] == d['ws'] and w['floating'] and not w['scratch']]
        if d['floating'] and same and max(w['stack'] for w in same) != d['stack']:
            above = [(w['who'], w['app_id'], w['title'][:30], w['rect'], w['marks']) for w in same if w['stack'] > d['stack']]
            self.note(f'above the dialog: {above}')     # which window it is (the top-row FAIL of 30 December 2026)
            bad.append('under another floating window')
        x, y, w, h = d['rect']
        sw, sh_, _k = self.screen(st)
        if x < 0 or x + w > sw or y + h > sh_:
            bad.append(f'outside the screen {d["rect"]}')
        if y < int(top):
            bad.append(f'over the top row (y {y} < {int(top)})')
        return bad

    def check_dialog(self, st, d, top, label):
        mine = [w for w in st['windows'] if w['id'] == d['id']]
        fails = self.good(st, mine[0], top) if mine else ['gone']
        self.note(f'{label}: ' + (', '.join(fails) or 'good') + (f' {mine[0]["rect"]}' if mine else ''))
        self.check(not fails, f'{label}: ' + ', '.join(fails))
        return mine[0] if mine else None

    def check_keyboard(self, st, who, label):
        has = self.keyboard(st)
        self.note(f'{label}: the keyboard is with {has}')
        self.check(has == who, f'{label}: the keyboard is with {has}, not {who}')

    def close_left(self, who):
        """A chooser still open after a pick that did not take (a message over it, or the chooser itself): Esc until
        none of that program is left."""
        for _ in range(3):
            if not self.dialogs(self.state(), who):
                return
            self.keys(['tap:esc'])
            time.sleep(1)

    def wait_dialog(self, who, seconds=10, gone=False):
        end = time.time() + seconds
        while time.time() < end:
            st = self.state()
            ds = self.dialogs(st, who)
            if (not ds) == gone:
                return st, ds
            time.sleep(1)
        st = self.state()
        return st, self.dialogs(st, who)

    def set_screen(self, mode=None, scale=None):
        """scale: the browsers' display scale as the product sets it (the kiosk, and with it sway, started again), first;
        then mode: sway's output (its own scale kept at 1). Both read back after the last step (need)."""
        if scale is not None and abs(float(scale) - self.scale) > 0.001:
            self.sh(f'python3 /run/tc-test/tcb.py setup 2 {float(scale)}', 300)
            time.sleep(10)
            self.scale = float(scale)
        if mode:
            self.sh(f"SWAYSOCK=/run/thinclient-sway/ipc.sock swaymsg 'output Virtual-1 mode --custom {mode}; "
                    "output Virtual-1 scale 1'")
            time.sleep(4)
        w, h, k = self.screen()
        if mode:
            mw, mh = (int(n) for n in mode.split('x'))
            self.need((w, h, k) == (mw, mh, 1.0), f'the mode read back is {w}x{h} at {k}, not {mode} at 1')
        if scale is not None:
            self.desk_home()
            dpr = self.css() * self.screen()[2]
            self.need(abs(dpr - float(scale)) < 0.01, f'the display scale read back is {dpr}, not {scale}')
        self.note(f'screen {w}x{h}, sway scale {k}, display scale {self.scale}')

    def files(self):
        """The file to pick, in each running browser's own home (each has its own mount namespace)."""
        for who in HOMES:
            self.file_for(who, need=False)

    def file_for(self, who, need=True):
        """The file to pick in that browser's home, as it runs now (Guest's home is new at each start, the others' at a
        kiosk restart): written just before the pick."""
        home = HOMES[who]
        got = self.sh(f'p=$(pgrep -u {who} -o chromium || pgrep -u {who} -o chrome); [ -n "$p" ] && nsenter -t $p -m '
                      f'sh -c "echo pick-me > {home}/{FILE}; chown {who} {home}/{FILE}; test -s {home}/{FILE}" && '
                      'echo FILE-OK || echo FILE-MISSING')
        if need:
            self.need('FILE-OK' in got, f'the file to pick not written in {who}\'s home')

    def no_files(self):
        for who, home in HOMES.items():
            self.sh(f'p=$(pgrep -u {who} -o chromium || pgrep -u {who} -o chrome); [ -n "$p" ] && nsenter -t $p -m '
                    f'rm -f {home}/{FILE} || true')

    # ---------- opening a chooser ----------
    def desk_home(self):
        # the Desk's start address as the product opens it (tcsettings.desk_start_url: the marker thinclient=1, what
        # thinclient-profile-ctl and the helper answer as "next"). Without it, after a kiosk start with a wiped profile
        # (set_screen) the Desk does not know it is in a thin client, and its thin-client code (the /web/top report
        # among it) does not run (diagnostic turn of 30 December 2026: "thinclient:null" in the zoomed case)
        self.js(DESK_PORT, '', f"location.href='https://desk.{DESK}.example/?thinclient=1'")
        # the whole page, not only its top row: a page cut off part way (see prepare) shows the top row without its code
        ready = None
        for _ in range(8):
            time.sleep(2)
            ready = self.js(DESK_PORT, DESK, "document.readyState==='complete'&&!!document.getElementById('ph-top')")
            if ready:
                break
        self.need(ready, 'the Desk page not loaded (not complete)')
        marked = self.js(DESK_PORT, DESK, "localStorage.getItem('thinclient')")
        self.need(marked == '1', f'the Desk does not know it is in a thin client (its marker: {marked!r})')

    def desk_chooser(self):
        """The real Desk page: the Drive app (its frame holds an upload input), a trusted click on the input."""
        self.need(self.js(DESK_PORT, DESK, "(()=>{const a=document.querySelector('a[data-app-id=\"drive\"]');"
                                           "if(a)a.click();return !!a})()"), "the Desk's Drive app not found")
        time.sleep(3)
        at = self.need(self.js(DESK_PORT, DESK, f"(()=>{{const f={UPLOAD_FRAME};if(!f)return null;"
                                                "const i=f.contentDocument.getElementById('f'),a=f.getBoundingClientRect(),"
                                                "b=i.getBoundingClientRect();return [a.left+b.left+b.width/2,"
                                                "a.top+b.top+b.height/2]})()"), "the app's upload input not found")
        self.pc('clickp', str(DESK_PORT), DESK, str(at[0]), str(at[1]))
        _st, ds = self.wait_dialog('kiosk')
        return self.need(ds and ds[0], 'the Desk chooser did not open')

    def upload_title(self):
        return self.js(DESK_PORT, DESK, f"(()=>{{const f={UPLOAD_FRAME};return f?f.contentDocument.title:null}})()")

    def page_chooser(self, port, match, who):
        """A file input put into the page (its own id tcf), a trusted click on it."""
        at = self.need(self.js(port, match, "(()=>{let i=document.getElementById('tcf');if(!i){i=document.createElement("
                                            "'input');i.type='file';i.id='tcf';i.style.cssText='position:fixed;left:200px;"
                                            "top:200px;font-size:20px;z-index:99999';i.onchange=()=>{document.title="
                                            "'Upload picked '+i.files.length+' '+(i.files[0]||{}).name};i.oncancel=()=>{"
                                            "document.title='Upload cancel'};document.body.appendChild(i)}const b="
                                            "i.getBoundingClientRect();return [b.left+b.width/2,b.top+b.height/2]})()"),
                       f'no page {match} to put an upload input in')
        self.pc('clickp', str(port), match, str(at[0]), str(at[1]))
        _st, ds = self.wait_dialog(who)
        return self.need(ds and ds[0], f'the {who} chooser did not open')

    def pick(self, d, who):
        """The file typed as a full path (Ctrl+L), then the mouse on Open (the dialog's bottom right). The file is written
        into that browser's home first, except in the variant "nofile"."""
        if self.variant != 'nofile':
            self.file_for(who)
        # the page's title back to "Upload", so an earlier pick's title is never read as this one's
        reset = "document.title='Upload';document.title"
        if who == 'kiosk':
            done = self.js(DESK_PORT, DESK, f"(()=>{{const f={UPLOAD_FRAME};if(!f)return null;"
                                            "f.contentDocument.title='Upload';return f.contentDocument.title})()")
        elif who == 'tcweb':
            done = self.js(WEB_PORT, self.web_match(), reset)
        else:
            done = self.js(GUEST_PORT, GUEST_PAGE, reset)
        self.need(done == 'Upload', f"the page's title not set back before the pick ({done!r})")
        self.keys(['down:ctrl', 'tap:l', 'up:ctrl'])
        self.type(f'{HOMES[who]}/{FILE}')
        time.sleep(0.8)
        self.shot(f'pick-{who}')        # the typed path and the Open button, before the click (case 1's evidence)
        st = self.state()
        self.note(f'{who} before Open: ' + str([(w['who'], w['app_id'], w['title'][:24], w['focused'], w['stack'], w['rect'])
                                                for w in st['windows'] if w['floating']]))
        # Open is at the dialog's bottom right (GTK's chooser without a header bar: Cancel, Open in its action row;
        # the shot of 30 December 2026, end-case-pick-kiosk.png); the top right is the typed path's field
        x, y, w, h = d['rect']
        self.click(x + w - 50, y + h - 24)

    def show_web(self, site='site-a'):
        _w, _h, k = self.screen()
        top = round(self.desk_top() * k)        # the screen's pixels, as the Desk says it
        self.sh("python3 -c \"import sys; sys.path.insert(0,'/usr/local/lib/thinclient'); import tcweb; "
                f"print(tcweb.Client().call('show',{{'site':'{site}','top':{top}}}))\"")
        # thinclient-web-ctl loads its firewall table again at each start, which refuses the Browser any traffic to
        # this machine (the stand-in sites, its DevTools answers): the test rule goes back in after every show, as in
        # tcbrowser.py
        got = self.sh('python3 /run/tc-test/tcb.py rules')
        self.need("'added'" in got.replace('"', "'") or "'there'" in got.replace('"', "'"),
                  f"the test firewall rule for the Browser not in ({got.strip()[-120:]})")
        host = f"www.{self.web_match(site)}.example"
        ready = None
        for _ in range(3):
            time.sleep(2)
            ready = self.js(WEB_PORT, self.web_match(site), 'document.readyState')
            if ready == 'complete':
                break
            # the page failed before the rule was in: loaded again
            self.pc('evalp', str(WEB_PORT), 'chrome-error', f"location.href='https://{host}/p1'")
        self.need(ready == 'complete', f'the site {site} did not load ({ready})')
        st = self.state()
        self.need(self.web_front(st), f'the Web app ({site}) did not come to the front')
        return st

    @staticmethod
    def web_match(site='site-a'):
        return {'site-a': 'tcsitea', 'site-b': 'tcsiteb'}[site]

    def toggle(self, to):
        """The switch to the other side, as the Desk makes it, and the side now in front read back (need): to 'web' or
        'desk'. Since 28 December 2026 Ctrl+` in a Web window leaves it shown and is told to the Desk, whose page
        decides (its hello "over-1228"); the Desk then calls thinclient-web-ctl's "desk" (hide the Web window, its
        /web/hide) or "show". The stand-in Desk has no Web app in its context and never decides, so Ctrl+` changed
        nothing here (first live runs, 29 December 2026): the cases make the same two calls themselves. The key itself
        is the browser case's (tcbrowser.py, ctrl-backquote), not proved here."""
        if to == 'web':
            top = round(self.desk_top() * self.screen()[2])
            verb = f"'show',{{'top':{top}}}"
        else:
            verb = "'desk'"
        got = self.sh("python3 -c \"import sys; sys.path.insert(0,'/usr/local/lib/thinclient'); import tcweb; "
                      f"print(tcweb.Client().call({verb}))\"")
        time.sleep(1.5)
        if to == 'web':     # the window service loads its firewall table again at a start: the test rule back in
            self.sh('python3 /run/tc-test/tcb.py rules')
        st = self.state()
        self.need(self.web_front(st) == (to == 'web'),
                  f'after the switch the {to} side is not in front ({got.strip()[-80:]})')
        return st

    def guest_up(self, bar=False):
        if self.js(GUEST_PORT, GUEST_PAGE, '1') != 1:
            self.pc('begin', '--loopback', *(['--bar'] if bar else []), '--scale', str(self.scale), timeout=240)
            time.sleep(3)
            self.js(GUEST_PORT, '', f"location.href='http://{GUEST_PAGE}/'")
            time.sleep(3)
        self.need(self.js(GUEST_PORT, GUEST_PAGE, '1') == 1, 'Guest did not start')

    def top_row_buttons(self):
        found = self.js(DESK_PORT, DESK, "(()=>{const h=document.getElementById('ph-top');if(!h)return [];"
                                         "return [...h.querySelectorAll('button,a[data-app-id]')].filter(b=>{"
                                         "const r=b.getBoundingClientRect();return r.width>0&&r.height>0&&!b.hidden})"
                                         ".map(b=>{const r=b.getBoundingClientRect();return [b.getAttribute("
                                         "'aria-label')||b.id||b.dataset.appId||'?',r.left+r.width/2,"
                                         "r.top+r.height/2]})})()")
        self.need(found, "no button found in the Desk's top row")
        c = self.css()
        return [(name, x * c, y * c) for name, x, y in found]       # sway's pixels, for real clicks

    def listen(self):
        self.need(self.js(DESK_PORT, DESK, "(()=>{window.__tcdown=0;if(!window.__tcl){window.__tcl=1;addEventListener("
                                           "'pointerdown',()=>{window.__tcdown++},true)}return 1})()") == 1,
                  'the press counter not set in the Desk page')

    def heard(self):
        return self.js(DESK_PORT, DESK, 'window.__tcdown||0') or 0

    def desk_alive(self, label):
        """A real click on the top row's last button after the chooser closed: the Desk page hears it."""
        self.listen()
        name, x, y = self.top_row_buttons()[-1]
        self.click(x, y)
        self.keys(['tap:esc'])
        n = self.heard()
        self.note(f'{label}: a click on {name}, the Desk heard {n} press(es)')
        self.check(n > 0, f'{label}: the Desk is dead to the mouse')

    # ---------- the cases ----------
    def case_clicks_behind(self):
        """3: ten clicks on the window behind the dialog (and the Desk's top row): the dialog stays good."""
        for who in ('kiosk', 'tcpersonal'):
            if who == 'kiosk':
                self.desk_home()
                d = self.desk_chooser()
                top = self.desk_top()
            else:
                self.guest_up()
                d = self.page_chooser(GUEST_PORT, GUEST_PAGE, 'tcpersonal')
                top = 0
            sw, sh_, _k = self.screen()
            spots = [(30, int(top) + 30), (sw - 30, sh_ - 30), (30, sh_ - 30), (sw // 2, sh_ - 20),
                     (sw - 30, int(top) + 30), (60, 10), (sw // 2, 10), (sw - 200, 10), (sw // 3, sh_ // 2),
                     (sw - 20, sh_ // 2)]
            x0, y0, w0, h0 = d['rect']
            for i, (x, y) in enumerate(spots):
                if x0 <= x <= x0 + w0 and y0 <= y <= y0 + h0:
                    continue
                self.click(x, y)
                self.check_dialog(self.state(), d, top, f'{who} click {i + 1} at {x},{y}')
            self.shot(f'behind-{who}')
            self.keys(['tap:esc'])
            self.wait_dialog(who, 5, gone=True)
            if who == 'tcpersonal':
                self.pc('end')

    def case_top_row(self, label='top-row'):
        """The reviewer's first case: a Desk chooser open while the Web app is in front; every button of the Desk's top
        row clicked, the switch (as on Ctrl+`) back and forth: whenever the Desk is in front its chooser is good, with
        the keyboard. Then Cancel: the Desk hears the mouse again. Then a chooser in the app's frame while a second
        document loads."""
        self.desk_home()
        d = self.desk_chooser()
        top = self.desk_top()
        st = self.show_web()
        _w, _h, k = self.screen(st)
        self.note(f'scale {k}, top row {top}, chooser {d["rect"]}')
        mine = [w for w in self.dialogs(st, 'kiosk') if w['id'] == d['id']]
        self.check(mine and mine[0]['rect'][1] >= int(top), 'Web shown: the Desk chooser stands over the top row')
        self.shot(f'{label}-web')
        buttons = self.top_row_buttons()
        for name, x, y in buttons:
            self.click(x, y)
            st = self.state()
            self.check_dialog(st, d, top, f'click {name}')
            self.check_keyboard(st, 'kiosk', f'click {name}')
        self.shot(f'{label}-clicked')
        self.show_web()
        st = self.toggle('desk')
        self.check_dialog(st, d, top, 'switch back to the Desk')
        self.check_keyboard(st, 'kiosk', 'switch back to the Desk')
        st = self.toggle('web')
        mine = [w for w in self.dialogs(st, 'kiosk') if w['id'] == d['id']]
        self.check(mine and mine[0]['rect'][1] >= int(top), 'switch to the Web app: the Desk chooser over the top row')
        self.check_keyboard(st, 'tcweb', 'switch to the Web app')
        st = self.toggle('desk')
        self.check_dialog(st, d, top, 'switch back again')
        self.keys(['tap:esc'])
        _st, left = self.wait_dialog('kiosk', 5, gone=True)
        self.need(not left, 'the chooser did not close on Esc')
        self.note(f'after Esc the app says {self.upload_title()!r}')
        self.desk_alive('after Cancel')
        # a chooser in the app's frame, and a second document loaded in that frame meanwhile
        d2 = self.desk_chooser()
        asked = self.pc('evalp', str(DESK_PORT), DESK, f"(()=>{{const f={UPLOAD_FRAME};if(!f)return 0;"
                                                        "f.src='/upload?second';return 1})()")
        # the page's whole answer in the reason (the first live run gave only "not asked for")
        self.need(asked.get('value') == 1, f'the second document not asked for ({str(asked)[:160]})')
        time.sleep(4)
        st = self.state()
        mine = [w for w in self.dialogs(st, 'kiosk') if w['id'] == d2['id']]
        if mine:
            self.check_dialog(st, d2, top, 'frame reloaded, the chooser stayed')
            self.keys(['tap:esc'])
            self.wait_dialog('kiosk', 5, gone=True)
        else:
            self.note('frame reloaded: the chooser went with its document')
        self.desk_alive('after the second document')
        self.shot(f'{label}-frame')

    def fresh_web(self):
        """The Web app not yet started in this start: its browser stopped, the window service started again."""
        self.sh('systemctl stop thinclient-web.service; systemctl restart thinclient-web-ctl.service; sleep 3')
        self.need(self.sh('systemctl is-active thinclient-web.service || true').strip().endswith('inactive'),
                  'the Web app is still running')

    def case_scales(self):
        """At 125 and 150 %: the Desk's chooser opened before the Web app's first show in this start; then as top-row."""
        raise NotRun('run as scales-1.25 and scales-1.5')

    def case_scale(self, scale):
        try:
            self.set_screen(scale=scale)
            self.fresh_web()
            self.case_top_row(label=f'scale-{scale}')
        finally:
            try:
                self.set_screen(scale='1')
            except NotRun:
                pass

    def case_small(self):
        """1366x768 at 150 %: the whole chooser on the screen (Open and Cancel in its header), in the Desk and Guest."""
        try:
            self.set_screen('1366x768', '1.5')
            self.desk_home()
            d = self.desk_chooser()
            time.sleep(1)
            self.check_dialog(self.state(), d, self.desk_top(), 'Desk')
            self.shot('small-kiosk')
            self.keys(['tap:esc'])
            self.wait_dialog('kiosk', 5, gone=True)
            self.guest_up()
            g = self.page_chooser(GUEST_PORT, GUEST_PAGE, 'tcpersonal')
            time.sleep(1)
            self.check_dialog(self.state(), g, 0, 'Guest')
            self.shot('small-guest')
            self.keys(['tap:esc'])
            self.wait_dialog('tcpersonal', 5, gone=True)
            self.pc('end')
        finally:
            try:
                self.set_screen('1280x800', '1')
            except NotRun:
                pass

    def case_zoomed(self):
        """The Desk zoomed (Ctrl plus, twice: 125 %) at display scale 1.25, with the Web app not started in this start:
        the Desk reports its row without a show (POST /web/top; in this run the stand-in script tcend_try.py puts into
        the rendered page when the page has none), so a chooser opened then stands below the zoomed row. The report
        neither starts nor shows the Web app. Then the switch to the Web app and back: the chooser below the row."""
        try:
            self.set_screen(scale='1.25')
            self.fresh_web()
            self.desk_home()
            self.js(DESK_PORT, DESK, "localStorage.removeItem('tcTopLog');1")      # this case's fetches only
            base = self.css()
            # one report sent by the case itself, as the Desk sends it, before the zoom: the way there works or not
            own = self.js(DESK_PORT, DESK, "(async()=>{try{const r=await fetch('http://127.0.0.1:8768/web/top',{method:"
                                           "'POST',cache:'no-store',credentials:'omit',headers:{'Content-Type':"
                                           "'application/json','X-Thinclient-Web-Token':window.thinclientWebToken},"
                                           f"body:JSON.stringify({{top:{math.ceil(self.desk_top() * self.screen()[2])}}})}});"
                                           "return r.status+' '+(await r.text())}catch(e){return 'error '+e}})()")
            self.note(f'a report sent by the case before the zoom: {own}')
            for _ in range(2):
                self.keys(['down:ctrl', 'tap:equal', 'up:ctrl'])
                time.sleep(0.8)
            time.sleep(2.5)             # the report: at most one a second
            zoomed = self.css()
            self.note(f'Desk zoom {round(zoomed / base * 100)} % (sway pixels per CSS pixel {base} -> {zoomed})')
            self.need(zoomed > base * 1.1, 'the Desk did not zoom')
            top = self.desk_top()
            zoomed_px = math.ceil(top * self.screen()[2])
            stand_in = self.js(DESK_PORT, DESK, "document.documentElement.outerHTML.includes('harness stand-in')")
            self.need(stand_in in (True, False), f'whether the page carries the stand-in not read ({stand_in!r})')
            if stand_in:
                sent = self.js(DESK_PORT, DESK, 'window.tcTopSent||null')
                self.note(f'the Desk\'s report without a show (the stand-in): {sent}')
                self.need(isinstance(sent, dict) and sent.get('status') == 200,
                          f'the Desk\'s report was not taken ({str(sent)[:120]})')
                self.check(abs(sent.get('top', 0) - math.ceil(top * self.screen()[2])) <= 1,
                           f'the report {sent.get("top")} is not the zoomed row ({top})')
            else:   # the Desk's own /web/top: the recorder in the page (tcend_try.with_recorder) saw it and its answer
                # (review of eb779bd3a: a chooser can stand below the row without any report, so the place is no proof)
                seen = self.js(DESK_PORT, DESK, "localStorage.getItem('tcTopLog')")
                self.need(isinstance(seen, str), "the recorder of the page's /web/top is not in the page")
                fetches = json.loads(seen)
                self.note(f"the page's own /web/top fetches (the case's own one included): {fetches}")
                errors = self.js(DESK_PORT, DESK, "localStorage.getItem('tcErrors')")
                self.note(f"the page's script errors in this load: {errors}")
                self.note('the page parts the report needs: ' + str(self.js(DESK_PORT, DESK, "['ph-top','ph-web','ph-web-menu',"
                          "'ph-web-data'].map(i=>i+':'+!!document.getElementById(i)).join(' ')+' token:'+typeof window."
                          "thinclientWebToken+' thinclient:'+localStorage.getItem('thinclient')")))
                self.check(any(f.get('status') == 200 and abs((json.loads(f.get('body') or '{}') or {}).get('top', 0)
                                                               - zoomed_px) <= 1 for f in fetches if f.get('body')),
                           f"no /web/top from the page with the zoomed row ({zoomed_px}) answered 200")
            self.check(self.sh('systemctl is-active thinclient-web.service || true').strip().endswith('inactive'),
                       'the report started the Web app')
            self.check(not self.web_front(self.state()), 'the report showed the Web app')
            d = self.desk_chooser()
            time.sleep(1)
            self.note(f'top row {top}, start height {round(44 * 1.25)}')
            self.check_dialog(self.state(), d, top, 'zoomed Desk, after its report')
            self.shot('zoomed-desk')
            st = self.toggle('web')
            mine = [w for w in self.dialogs(st, 'kiosk') if w['id'] == d['id']]
            self.note(f'Web shown: chooser {mine[0]["rect"] if mine else None}')
            self.check(mine and mine[0]['rect'][1] >= int(top), 'zoomed Desk, Web shown: the chooser over the top row')
            st = self.toggle('desk')
            self.check_dialog(st, d, top, 'zoomed Desk, back on the Desk')
            self.shot('zoomed-back')
            self.keys(['tap:esc'])
            self.wait_dialog('kiosk', 5, gone=True)
        finally:
            try:
                self.keys(['down:ctrl', 'tap:0', 'up:ctrl'])
                self.set_screen(scale='1')
            except NotRun:
                pass

    def case_both(self):
        """One Desk dialog and one Web dialog together, switching three times: the side in front has its dialog good
        and the keyboard."""
        self.desk_home()
        d = self.desk_chooser()
        top = self.desk_top()
        self.show_web()
        w = self.page_chooser(WEB_PORT, self.web_match(), 'tcweb')
        for i in range(3):
            st = self.toggle('desk')
            self.check_dialog(st, d, top, f'round {i + 1}, Desk in front')
            self.check_keyboard(st, 'kiosk', f'round {i + 1}, Desk in front')
            st = self.toggle('web')
            self.check_dialog(st, w, top, f'round {i + 1}, Web app in front')
            self.check_keyboard(st, 'tcweb', f'round {i + 1}, Web app in front')
        self.shot('both')
        self.keys(['tap:esc'])
        self.toggle('desk')
        self.keys(['tap:esc'])

    def case_open_file(self):
        """1: a real file opened (typed path, the mouse on Open) in the Desk, the Web app and Guest."""
        if self.variant == 'nofile':
            self.no_files()
        self.desk_home()
        d = self.desk_chooser()
        self.pick(d, 'kiosk')
        time.sleep(2)
        title = self.upload_title()
        self.note(f'Desk: {title!r}')
        self.check(title == f'Upload picked 1 {FILE}', f'Desk: {title!r}')
        self.close_left('kiosk')
        self.show_web()
        w = self.page_chooser(WEB_PORT, self.web_match(), 'tcweb')
        self.pick(w, 'tcweb')
        time.sleep(2)
        title = self.js(WEB_PORT, self.web_match(), 'document.title')
        self.note(f'Web: {title!r}')
        self.check(title == f'Upload picked 1 {FILE}', f'Web: {title!r}')
        self.close_left('tcweb')
        self.toggle('desk')
        self.guest_up()
        g = self.page_chooser(GUEST_PORT, GUEST_PAGE, 'tcpersonal')
        self.pick(g, 'tcpersonal')
        time.sleep(2)
        title = self.js(GUEST_PORT, GUEST_PAGE, 'document.title')
        self.note(f'Guest: {title!r}')
        self.check(title == f'Upload picked 1 {FILE}', f'Guest: {title!r}')
        self.close_left('tcpersonal')
        self.pc('end')

    def case_save(self):
        """2: Save as (Ctrl+S) in Guest: the dialog is good."""
        self.guest_up()
        self.js(GUEST_PORT, GUEST_PAGE, 'window.focus()')
        self.keys(['down:ctrl', 'tap:s', 'up:ctrl'])
        st, ds = self.wait_dialog('tcpersonal')
        d = self.need(ds and ds[0], 'Save as did not open')
        self.check_dialog(st, d, 0, 'Guest Save as')
        self.keys(['tap:esc'])
        self.pc('end')

    def case_print(self):
        """2: print in the Desk (Ctrl+Shift+P, the system's dialog): the dialog is good."""
        self.desk_home()
        self.keys(['down:ctrl', 'down:shift', 'tap:p', 'up:shift', 'up:ctrl'])
        st, ds = self.wait_dialog('kiosk', 8)
        d = self.need(ds and ds[0], "print UNTRIED: no system print dialog came (the kiosk's policy may not allow "
                                    "printing)")
        self.check_dialog(st, d, self.desk_top(), 'Desk print')
        self.keys(['tap:esc'])

    def case_reopen(self):
        """5: the app asking for the chooser again without the person (after a Cancel): nothing opens, and the Desk's
        top row still hears the mouse."""
        self.desk_home()
        self.desk_chooser()
        self.keys(['tap:esc'])
        _st, left = self.wait_dialog('kiosk', 5, gone=True)
        self.need(not left, 'the chooser did not close on Esc')
        # without a user gesture (the variant "gesture": with one, so a chooser may open and the case must say so)
        how = 'evalp' if self.variant == 'gesture' else 'evalng'
        asked = self.pc(how, str(DESK_PORT), DESK, f"(()=>{{const f={UPLOAD_FRAME};if(!f)return 0;const i=f."
                                                   "contentDocument.getElementById('f');window.__tcasks=0;for(let n=1;"
                                                   "n<6;n++)setTimeout(()=>{window.__tcasks++;i.click()},n*400);"
                                                   "return 1})()").get('value')
        self.need(asked == 1, 'the app frame was not asked')
        time.sleep(3)
        self.need(self.js(DESK_PORT, DESK, 'window.__tcasks||0') == 5, 'the five asks did not all run')
        st = self.state()
        again = self.dialogs(st, 'kiosk')
        self.note(f'dialogs after five asks ({how}): {len(again)}')
        self.check(not again, 'a chooser opened without a press')
        if again:
            self.keys(['tap:esc'])
            self.wait_dialog('kiosk', 5, gone=True)
        self.desk_alive('after the asks')

    def case_two_sites(self):
        """7: two Web sites, the chooser belongs to site A: site B shown, A again, the switch (as on Ctrl+`) to the Desk
        and back: the chooser good whenever A is in front; on the Desk, the Desk's own chooser (opened first) good."""
        self.desk_home()
        d = self.desk_chooser()
        top = self.desk_top()
        self.show_web('site-a')
        w = self.page_chooser(WEB_PORT, self.web_match('site-a'), 'tcweb')
        st = self.show_web('site-b')
        self.note('site B shown: ' + json.dumps([(x['who'], x['scratch'], x['focused']) for x in self.dialogs(st)]))
        st = self.show_web('site-a')
        self.check_dialog(st, w, top, 'site A again')
        st = self.toggle('desk')
        self.check_dialog(st, d, top, 'on the Desk, its own chooser')
        self.check_keyboard(st, 'kiosk', 'on the Desk')
        self.keys(['tap:esc'])
        st = self.toggle('web')
        self.check_dialog(st, w, top, 'Web again, its chooser')
        self.check_keyboard(st, 'tcweb', 'Web again')
        self.shot('two-sites')
        self.keys(['tap:esc'])
        self.toggle('desk')

    def case_lock(self):
        """8: a Desk dialog open, the lock on: the lock window is in front with the keyboard; after the (stand-in)
        unlock and a click on the Desk the dialog is good again."""
        self.desk_home()
        d = self.desk_chooser()
        top = self.desk_top()
        self.note(json.dumps(self.pc('lockon', timeout=240)))
        time.sleep(4)
        st = self.state()
        # the lock's window by its app_id; full screen of either kind (diagnostic turn of 30 December 2026: it came as
        # sway's workspace full screen, 1, on its own workspace, not the global one, 2, that thinclient-lock's text
        # names: _keep_in_front asks for "global" only when the window is not full screen yet; said in a note here,
        # not judged: it is the lock's matter, not the dialogs')
        lock = [w for w in st['windows'] if w['who'] == 'kiosk' and w['app_id'] == 'thinclient-lock' and w['fullscreen']]
        if lock:
            self.note(f"the lock window: full screen mode {lock[0]['fullscreen']} (2: global), workspace {lock[0]['ws']}")
        if not lock:    # every window then, and the lock's own last lines, so a NOT RUN says why
            self.note('windows: ' + str([(w['who'], w['app_id'], w['ws'], w['fullscreen'], w['focused'], w['title'][:30])
                                         for w in st['windows']]))
            self.note('the lock: ' + self.sh('journalctl -b -u thinclient-lock --no-pager -o cat | tail -6 || true')[-700:])
        self.need(lock, 'the lock window (full screen) did not come')
        self.check(lock[0]['focused'], 'the lock window has not got the keyboard')
        mine = [w for w in st['windows'] if w['id'] == d['id']]
        self.check(not (mine and mine[0]['focused']), 'the dialog has the keyboard over the lock')
        self.shot('locked')
        self.note(json.dumps(self.pc('unlockstub', timeout=240)))
        time.sleep(4)
        self.need(not self.state()['locked'], 'still locked after the stand-in unlock')
        w, h, _k = self.screen()
        self.click(20, h - 20)
        st = self.state()
        self.check_dialog(st, d, top, 'after the stand-in unlock and a click on the Desk')
        self.check_keyboard(st, 'kiosk', 'after the unlock')
        self.note("the unlock was the stand-in (tcend_pc.py unlockstub: a fresh lock service, not thinclient-lock's "
                  "own unlock after the sign-in): the real unlock is UNTRIED")
        self.keys(['tap:esc'])

    # ---------- two screens: the lock (30 December 2026) ----------
    COUNT = ("(()=>{window.__tck=0;window.__tcp=0;if(!window.__tcl2){window.__tcl2=1;addEventListener('keydown',"
             "()=>{window.__tck++},true);addEventListener('pointerdown',()=>{window.__tcp++},true)}return 1})()")

    def screens(self):
        sc = self.pc('screens')
        return self.need(sc if isinstance(sc.get('outputs'), list) and isinstance(sc.get('windows'), list) else None,
                         f'sway screens not read ({str(sc)[:120]})')

    def where(self, sc=None):
        sc = sc or self.screens()
        focused = [(w['who'], w['app_id'], w['output'], w['ws']) for w in sc['windows'] if w['focused']]
        return (f"focused output {[o['name'] for o in sc['outputs'] if o.get('focused')]}, focused window {focused}, "
                f"shown {[(o['name'], o['shows']) for o in sc['outputs'] if o['active']]}")

    def clickf(self, xf, yf):
        """A real click (the USB tablet) at fractions of sway's whole layout (two screens side by side)."""
        self.p.click_at(xf, yf)
        time.sleep(0.8)

    def counts(self, how):
        got = {'desk': self.js(DESK_PORT, DESK, "[window.__tck,window.__tcp].join(' ')")}
        if how == 'personal':
            got['personal'] = self.js(GUEST_PORT, GUEST_PAGE, "[window.__tck,window.__tcp].join(' ')")
        return got

    def case_lock_two(self, how):
        """lock-2, lock-2-personal, lock-2-end: two screens, the person's last click on the second one (and Personal
        opened there, for lock-2-personal), then the lock as its own idle rule calls it (the stand-in names a person
        signed in and idle: the idle lock; lock-2-end: past the session's idle end). Each screen is pictured; on each,
        the pointer moved there, a click and keys: no screen may show the Desk or Personal, and no window but the
        lock's may get the clicks or keys (counters in the pages, sway's focus). The unlock is the stand-in."""
        sc = self.screens()
        outs = sorted([o for o in sc['outputs'] if o['active']], key=lambda o: (o['rect']['x'], o['rect']['y']))
        self.need(len(outs) >= 2, f"not two screens ({[(o['name'], o['active']) for o in sc['outputs']]})")
        self.note(f'{len(outs)} screens')
        width = max(o['rect']['x'] + o['rect']['width'] for o in outs)
        height = max(o['rect']['y'] + o['rect']['height'] for o in outs)

        def middle(o):
            r = o['rect']
            return (r['x'] + r['width'] / 2 + 0.5) / width, (r['y'] + r['height'] / 2 + 0.5) / height
        self.note('screens before: ' + str([(o['name'], o['rect'], o['shows']) for o in outs]))
        self.desk_home()
        self.need(self.js(DESK_PORT, DESK, self.COUNT) == 1, 'the counters not set in the Desk page')
        self.clickf(*middle(outs[1]))           # the person's last click: on the second screen
        if how == 'personal':
            self.guest_up()                     # its workspace on the focused screen: the second
            self.need(self.js(GUEST_PORT, GUEST_PAGE, self.COUNT) == 1, 'the counters not set in Personal')
        sc = self.screens()
        self.note('before the lock: ' + self.where(sc))
        before = {o['name']: o['shows'] for o in sc['outputs'] if o['active']}
        self.need([o for o in sc['outputs'] if o.get('focused')] and
                  [o for o in sc['outputs'] if o.get('focused')][0]['name'] == outs[1]['name'],
                  'the click did not reach the second screen')
        self.js(DESK_PORT, DESK, self.COUNT)
        if how == 'personal':
            self.js(GUEST_PORT, GUEST_PAGE, self.COUNT)
        self.note(json.dumps(self.pc('lockprep', 'personal' if how == 'personal' else 'work', timeout=120)))
        desk_on = [o['name'] for o in sc['outputs'] if o['active'] and o['shows'] == 'desk']
        events_at = self.sh('wc -l < /run/tc-test/ws-events.jsonl 2>/dev/null || echo 0').strip()
        self.note(json.dumps(self.pc('presence', json.dumps({'signed_in': True,
                                                              'idle_seconds': 99999 if how == 'end' else 1000}))))
        exposed = []
        lock = []
        for _ in range(12 if how == 'end' else 20):
            time.sleep(1)
            try:
                sc = self.screens()
            except NotRun:
                continue                        # the end: sway starting again
            shown = [(o['name'], o['shows']) for o in sc['outputs'] if o['active']]
            if any(str(ws).startswith('thinclient-lock') for _n, ws in shown):
                bad = [(n, ws) for n, ws in shown if ws in ('desk', 'personal')]
                if bad and bad not in exposed:
                    exposed.append(bad)
            lock = [w for w in sc['windows'] if w['app_id'] == 'thinclient-lock']
            if how != 'end' and lock and lock[0]['visible']:
                break
        self.note('while locked: ' + self.where(sc))
        if lock:
            self.note(f"the lock window: fullscreen_mode {lock[0]['fullscreen']} (1: its screen, 2: global), on "
                      f"{lock[0]['output']}, workspace {lock[0]['ws']}, rect {lock[0]['rect']}")
        for o in outs:
            self.note(f"{o['name']}: " + str(self.p.shot(f'case-lock-2-{how}-{o["name"]}', head_of(o['name']))))
        self.check(not exposed, f'while locked a screen showed the Desk or Personal: {exposed}')
        if how == 'end':
            # the end is quick (the kiosk starts again within a second or two), so the screens read above can miss it:
            # sway's own workspace events say where the lock's workspace went (it must take the Desk's screen)
            ev = self.sh(f"tail -n +{int(events_at or 0) + 1} /run/tc-test/ws-events.jsonl 2>/dev/null | python3 -c "
                         "\"import json,sys\nfor l in sys.stdin:\n  try: e=json.loads(l)\n  except ValueError: continue\n  "
                         "c=e.get('current') or {}\n  print(e.get('change'), c.get('name'), c.get('output'))\"")
            went = [ln.split() for ln in ev.splitlines() if len(ln.split()) == 3 and ln.split()[1] == 'thinclient-lock']
            self.note(f'the Desk was on {desk_on}; sway events after the end began: {ev.splitlines()[:12]}')
            self.need(went, "no workspace event of the lock's workspace after the end began")
            self.check(went[0][2] in desk_on, f"at the end the lock's workspace went to {went[0][2]}, the Desk was on "
                                              f"{desk_on}")
            self.note('after the end: ' + json.dumps(self.sh('journalctl -b -u thinclient-lock --no-pager -o cat | '
                                                          'tail -4 || true')[-400:]))
            return
        self.need(lock, 'the lock window did not come')
        for o in outs:                          # on each screen: the pointer there, a click, keys
            self.clickf(*middle(o))
            self.keys(['tap:a', 'tap:b', 'tap:c'])
            sc = self.screens()
            took = [(w['who'], w['app_id'], w['output']) for w in sc['windows']
                    if w['focused'] and w['app_id'] != 'thinclient-lock']
            self.note(f"click and keys on {o['name']}: " + self.where(sc))
            self.check(not took, f"on {o['name']} a window but the lock's took the click or keys: {took}")
        got = self.counts(how)
        self.note(f'keys and presses that reached the pages (keys presses): {got}')
        self.check(all(v == '0 0' for v in got.values()), f'the pages got input while locked: {got}')
        self.note(json.dumps(self.pc('presence', '{}')))
        self.note(json.dumps(self.pc('unlockstub', 'personal' if how == 'personal' else 'desk', timeout=240)))
        time.sleep(3)
        sc = self.screens()
        self.note('after the stand-in unlock: ' + self.where(sc))
        after = {o['name']: o['shows'] for o in sc['outputs'] if o['active']}
        back = {n: ws for n, ws in before.items() if ws in ('desk', 'personal')}
        self.check(all(after.get(n) == ws for n, ws in back.items()),
                   f'after the unlock the screens show {after}, before the lock {before}')
        if how == 'personal':
            self.pc('end')

    def lock_idle_after_click(self, outs, on):
        """The Desk shown, the last click on output `on`, then the idle lock; the lock window (need)."""
        width = max(o['rect']['x'] + o['rect']['width'] for o in outs)
        height = max(o['rect']['y'] + o['rect']['height'] for o in outs)
        r = on['rect']
        self.clickf((r['x'] + r['width'] / 2 + 0.5) / width, (r['y'] + r['height'] / 2 + 0.5) / height)
        self.pc('lockprep', 'work', timeout=120)
        self.pc('presence', json.dumps({'signed_in': True, 'idle_seconds': 1000}))
        for _ in range(20):
            time.sleep(1)
            sc = self.screens()
            if [w for w in sc['windows'] if w['app_id'] == 'thinclient-lock' and w['visible']]:
                return sc
        return self.need(None, 'the lock window did not come')

    def case_lock_plug(self):
        """lock-2-plug: locked (the idle lock, the last click on the second screen), then each monitor in turn taken
        away and given back while locked. No host-side way to take a virtio-vga head away was found, so it is sway's
        own "output NAME disable" and "enable" (a stand-in for a cable; said in the notes). After each step no screen
        shows the Desk or Personal, and the lock window is shown with the keyboard."""
        sc = self.screens()
        outs = sorted([o for o in sc['outputs'] if o['active']], key=lambda o: (o['rect']['x'], o['rect']['y']))
        self.need(len(outs) == 2, 'not two screens')
        self.desk_home()
        desk_on = [o for o in outs if o['shows'] == 'desk']
        self.need(desk_on, f'the Desk not shown ({[(o["name"], o["shows"]) for o in outs]})')
        other = [o for o in outs if o['name'] != desk_on[0]['name']][0]
        sc = self.lock_idle_after_click(outs, other)
        self.note('locked: ' + self.where(sc))
        self.note('the unplug: swaymsg stand-in ("output NAME disable" / "enable"), not host-side')
        for o in (other, desk_on[0]):           # the lock-2 monitor, then the one with the lock window
            for step, verb in (('taken away', 'disable'), ('given back', 'enable')):
                self.sh(f"SWAYSOCK=/run/thinclient-sway/ipc.sock swaymsg output {o['name']} {verb}")
                lock = []
                for _ in range(8):              # the lock puts its window back in front within a moment
                    time.sleep(1)
                    sc = self.screens()
                    lock = [w for w in sc['windows'] if w['app_id'] == 'thinclient-lock']
                    if lock and lock[0]['visible'] and lock[0]['focused']:
                        break
                shown = [(x['name'], x['shows']) for x in sc['outputs'] if x['active']]
                label = f"{o['name']} {step}"
                self.note(f'{label}: ' + self.where(sc))
                self.need((o['name'] in [n for n, _w in shown]) == (verb == 'enable'),
                          f"sway did not take {o['name']} {verb} ({shown})")
                for x in (x for x in sc['outputs'] if x['active']):
                    self.note(f"{x['name']}: " + str(self.p.shot(f"case-lock-2-plug-{o['name']}-{verb}-{x['name']}",
                                                                 head_of(x['name']))))
                self.check(not [x for x in shown if x[1] in ('desk', 'personal')], f'{label}: a screen shows {shown}')
                self.check(lock and lock[0]['visible'] and lock[0]['focused'],
                           f'{label}: the lock window is not shown with the keyboard ({lock})')
        self.pc('presence', '{}')
        self.note(json.dumps(self.pc('unlockstub', 'desk', timeout=240)))

    def case_lock_stall(self):
        """lock-2-stall: locked (the idle lock, the last click on the second screen), then the stand-in profile service
        hangs (30 s before each answer: the lock's round waits in its call), and the second screen is taken away and
        given back with sway's "output NAME disable" / "enable" (the stand-in for a cable). Within 2 s it must show the
        lock's own workspace again, although the round still waits; then the service answers again and the unlock."""
        sc = self.screens()
        outs = sorted([o for o in sc['outputs'] if o['active']], key=lambda o: (o['rect']['x'], o['rect']['y']))
        self.need(len(outs) >= 2, 'not two screens')
        self.desk_home()
        desk_on = [o for o in outs if o['shows'] == 'desk']
        self.need(desk_on, 'the Desk not shown')
        other = [o for o in outs if o['name'] != desk_on[0]['name']][0]
        sc = self.lock_idle_after_click(outs, other)
        self.note('locked: ' + self.where(sc))
        self.sh('echo 30 > /run/tc-test/ctl-stall')
        time.sleep(4)                           # the lock's round is now inside a call that waits
        calls = self.sh('tail -n 3 /run/tc-test/ctl.log 2>/dev/null').strip().splitlines()
        self.note(f'the stand-in service hangs; its last calls: {calls}')
        name = other['name']
        head = head_of(name)
        desk_head = head_of(desk_on[0]['name'])
        dref = self.frame('stall-desk-ref', desk_head)    # the lock page there now; the Desk's colour is known
        self.sh(f'systemd-run --unit tc-evrec --collect python3 {tcend_try.IN_PC}/tcend_pc.py evrec; sleep 1')
        self.sh(f'SWAYSOCK=/run/thinclient-sway/ipc.sock swaymsg output {name} disable')
        time.sleep(1)
        mark = float(self.sh("python3 -c 'import time; print(time.monotonic())'").strip().splitlines()[-1])
        frames, stop = [], []

        def grab():                                 # pictures of the returning monitor, about 15 a second
            n, until = 0, time.time() + 6
            while not stop and time.time() < until:
                f = self.frame(f'stall-{n:03d}', head)
                if f:
                    frames.append((time.time(), self.pixel(f, f[0] // 2, 20), self.pixel(f, f[0] // 2, f[1] // 2)))
                try:
                    os.unlink(self.p.path('shots', f'{self.p.name}-stall-{n:03d}.ppm'))
                except FileNotFoundError:
                    pass
                n += 1
                time.sleep(0.04)
        import threading
        t = threading.Thread(target=grab)
        t.start()
        self.sh(f'SWAYSOCK=/run/thinclient-sway/ipc.sock swaymsg output {name} enable')
        at = time.time()
        time.sleep(3)
        sc = self.screens()
        shown = [(x['name'], x['shows']) for x in sc['outputs'] if x['active']]
        stop.append(1)
        t.join(30)
        self.note(f'{name} given back while the round waits; 3 s later: ' + self.where(sc))
        self.need(name in [n for n, _w in shown], f'sway did not give {name} back ({shown})')
        self.check(all(str(w).startswith('thinclient-lock') for _n, w in shown),
                   f'{name} not covered while the round waits: {shown}')
        focused = [w for w in sc['windows'] if w['focused']]
        self.check(focused and focused[0]['app_id'] == 'thinclient-lock',
                   f'during the stall the keyboard is not on the lock window: {focused}')
        ev = self.sh(f"cat /run/tc-test/ev-mono.jsonl; systemctl stop tc-evrec").strip().splitlines()
        evs = []
        for ln in ev:
            try:
                e = json.loads(ln)
            except ValueError:
                continue
            if e.get('t', 0) >= mark:
                evs.append(e)
        out_t = next((e['t'] for e in evs if e['type'] == 'output'), None)
        cover_t = next((e['t'] for e in evs if e['type'] == 'workspace' and e['change'] == 'init' and
                        str(e['name']).startswith('thinclient-lock-')), None)
        jl = self.sh("journalctl -b -u thinclient-lock --no-pager -o short-monotonic | grep 'covered again' | "
                     "tail -n 3 || true")
        log_t = None
        for ln in jl.splitlines():
            try:
                tt = float(ln.split(']')[0].strip('[ '))
            except ValueError:
                continue
            if tt >= mark and log_t is None:
                log_t = tt
        self.note(f'events after the enable (PC monotonic, from {mark:.3f}): ' +
                  str([(round(e['t'] - mark, 3), e['type'], e['change'], e['name'], e['output']) for e in evs][:14]))
        self.note(f'sway output event -> cover workspace made: '
                  f'{round(cover_t - out_t, 3) if out_t and cover_t else "?"} s; -> cover logged after sway took it: '
                  f'{round(log_t - out_t, 3) if out_t and log_t else "?"} s')
        seq, last = [], None
        for ts, top, mid in frames:
            if (top, mid) != last:
                seq.append((round(ts - at, 2), top, mid))
            last = (top, mid)
        desk_px = (31, 58, 95)                      # the Desk's top row (the flash case's reading)
        near = lambda a, b: sum(abs(p - q) for p, q in zip(a, b)) < 40     # noqa: E731
        self.note(f'{len(frames)} pictures of {name} from the enable on (s, top-row colour, middle colour): {seq}')
        self.check(len(frames) >= 10, f'only {len(frames)} pictures')
        self.check(not [1 for _ts, top, _m in frames if near(top, desk_px)], 'the Desk showed on the returning monitor')
        self.note(f'(the lock page on {desk_on[0]["name"]} at its top row: {self.pixel(dref, dref[0] // 2, 20) if dref else "?"})')
        for x in (x for x in sc['outputs'] if x['active']):
            self.note(f"{x['name']}: " + str(self.p.shot(f"case-lock-2-stall-{x['name']}", head_of(x['name']))))
        waited = self.sh('journalctl -b -u thinclient-lock --no-pager -o cat | tail -n 4 || true')
        self.note('the lock: ' + json.dumps(waited[-300:]))
        self.sh('rm -f /run/tc-test/ctl-stall')
        time.sleep(35)                          # the waiting call ends, the round goes on
        sc = self.screens()
        self.check([w for w in sc['windows'] if w['app_id'] == 'thinclient-lock' and w['visible']],
                   f'the lock window is gone after the service answered again ({self.where(sc)})')
        self.pc('presence', '{}')
        self.note(json.dumps(self.pc('unlockstub', 'desk', timeout=240)))

    def give_back_covered(self, name, label, still=None):
        """The screen `name` taken away and given back (sway's output disable / enable, the stand-in for a cable);
        3 s later every screen must show the lock's own workspace. The screens, for notes. `still`: what must still
        hold when the screens were read (else the case is not run), e.g. the same old sway."""
        self.sh(f'SWAYSOCK=/run/thinclient-sway/ipc.sock swaymsg output {name} disable')
        time.sleep(1)
        self.sh(f'SWAYSOCK=/run/thinclient-sway/ipc.sock swaymsg output {name} enable')
        time.sleep(3)
        sc = self.screens()
        shown = [(x['name'], x['shows']) for x in sc['outputs'] if x['active']]
        self.note(f'{label}: {name} given back; 3 s later: ' + self.where(sc))
        if still is not None:
            self.need(still(), f'{label}: the old sway was gone before the screens were read')
        self.need(name in [n for n, _w in shown], f'sway did not give {name} back ({shown})')
        self.check(all(str(w).startswith('thinclient-lock') for _n, w in shown), f'{label}: not covered: {shown}')
        for x in (x for x in sc['outputs'] if x['active']):
            self.note(f"{x['name']}: " + str(self.p.shot(f"case-{label}-{x['name']}", head_of(x['name']))))
        return sc

    def case_lock_end_stall(self, restart=False):
        """lock-2-endstall: locked, then the session's idle end while the stand-in profile service hangs on "end" (30
        s): a screen given back meanwhile must be covered; then the kiosk starts again. lock-2-restart: the same, but
        the lock service restarted while locked (it then ends the session). The stand-in for a cable as above."""
        label = 'lock-2-restart' if restart else 'lock-2-endstall'
        sc = self.screens()
        outs = sorted([o for o in sc['outputs'] if o['active']], key=lambda o: (o['rect']['x'], o['rect']['y']))
        self.need(len(outs) >= 2, 'not two screens')
        self.desk_home()
        desk_on = [o for o in outs if o['shows'] == 'desk']
        self.need(desk_on, 'the Desk not shown')
        other = [o for o in outs if o['name'] != desk_on[0]['name']][0]
        sc = self.lock_idle_after_click(outs, other)
        self.note('locked: ' + self.where(sc))
        self.sh('echo 30 end > /run/tc-test/ctl-stall')
        if restart:
            self.sh('systemctl restart thinclient-lock')
        else:
            self.pc('presence', json.dumps({'signed_in': True, 'idle_seconds': 99999}))
        time.sleep(5)                       # the end has begun and waits for the profile service's "end"
        calls = self.sh('tail -n 2 /run/tc-test/ctl.log 2>/dev/null').strip().splitlines()
        jl = self.sh('journalctl -b -u thinclient-lock --no-pager -o cat | tail -n 3 || true')
        self.note(f'the end waits; the stand-in service last got: {calls}; the lock: {json.dumps(jl[-260:])}')
        self.need(any('end' in c.split()[-1:] for c in calls), 'the end did not reach the profile service')
        self.give_back_covered(other['name'], label)
        self.sh('rm -f /run/tc-test/ctl-stall')
        for _ in range(40):                 # the end goes on: the kiosk starts again
            time.sleep(1)
            try:
                sc = self.screens()
            except NotRun:
                continue
            if not [x for x in sc['outputs'] if x['active'] and str(x['shows']).startswith('thinclient-lock')]:
                break
        self.note('after the end: ' + self.where(sc))
        self.check(not [x for x in sc['outputs'] if x['active'] and x['shows'] == 'personal'],
                   f'Personal shown after the end ({self.where(sc)})')
        self.pc('presence', '{}')

    def case_lock_slowstop(self, cut=False):
        """lock-2-slowstop: locked, then the session's idle end with a kiosk whose sway is slow to exit (SLOW_STOP_SECONDS, see
        tcend_pc.slowstop; graded only while the old sway runs on): a screen given back while the kiosk stops must be
        covered (the cover goes only once sway has ended); then the kiosk starts again. Also: the lock service's and its browser's out-of-memory scores.
        lock-2-cutstop: the same, but a kiosk restart is asked for while it stops (as the profile service's own planned
        restart does), which replaces the lock's stop job: the screen must still be covered while the old sway runs."""
        label = 'lock-2-cutstop' if cut else 'lock-2-slowstop'
        sc = self.screens()
        outs = sorted([o for o in sc['outputs'] if o['active']], key=lambda o: (o['rect']['x'], o['rect']['y']))
        self.need(len(outs) >= 2, 'not two screens')
        self.desk_home()
        desk_on = [o for o in outs if o['shows'] == 'desk']
        self.need(desk_on, 'the Desk not shown')
        other = [o for o in outs if o['name'] != desk_on[0]['name']][0]
        sc = self.lock_idle_after_click(outs, other)
        self.note('locked: ' + self.where(sc))
        oom = self.sh("p=$(systemctl show -p MainPID --value thinclient-lock); echo service $(cat /proc/$p/oom_score_adj);"
                      " for c in $(pgrep -f 'class=thinclient-lock' | head -3); do echo browser $(cat /proc/$c/oom_score_adj);"
                      " done; ls /usr/bin/choom 2>&1 | tail -1")
        self.note('out-of-memory scores: ' + ' | '.join(oom.strip().splitlines()))
        self.check('service -900' in oom, f'the lock service is not at -900: {oom.strip()}')
        self.check('browser' in oom and 'browser -900' not in oom, f'the lock browser has the service\'s score: {oom}')
        self.pc('slowstop', str(SLOW_STOP_SECONDS))
        try:                                # the drop-in goes also when the case breaks off half way
            self.pc('presence', json.dumps({'signed_in': True, 'idle_seconds': 99999}))
            stopping = False
            for _ in range(15):                 # the end has reached the kiosk's stop (its sway still there)
                time.sleep(1)
                state = self.sh('systemctl is-active thinclient-kiosk || true').strip().splitlines()[-1:]
                if state == ['deactivating']:
                    stopping = True
                    break
            self.need(stopping, 'the kiosk did not go into its (slow) stop')
            if cut:
                self.sh('systemctl restart --no-block thinclient-kiosk; sleep 1; systemctl list-jobs --no-legend | '
                        'grep thinclient-kiosk || true')
                self.note('restart asked while stopping: '
                          + self.sh('systemctl is-active thinclient-kiosk || true').strip()[-40:])
            stopping = self.sh('systemctl show -p ActiveState -p SubState -p MainPID thinclient-kiosk; '
                               'pgrep -ax sway | head -3; ls /run/thinclient-sway 2>&1 | head -3').strip().splitlines()
            self.note('while it stops: ' + ' | '.join(stopping))
            # graded only while the old sway really runs on (a stop that ended sway at once tests nothing here)
            self.need(any(re.match(r'\d+ \S*/sway( |$)', ln) for ln in stopping) and 'MainPID=0' not in stopping,
                      'the slowed stop did not keep the old sway running')
            old = [ln for ln in stopping if ln.startswith('MainPID=')]

            def same_sway():
                now = self.sh('systemctl show -p MainPID -p ActiveState thinclient-kiosk').strip().splitlines()
                self.note('when read: ' + ' | '.join(now))
                return old[0] in now and 'ActiveState=deactivating' in now
            self.give_back_covered(other['name'], label, still=same_sway)
            self.pc('slowstop', '0')
            for _ in range(60):
                time.sleep(1)
                try:
                    sc = self.screens()
                except NotRun:
                    continue
                if not [x for x in sc['outputs'] if x['active'] and str(x['shows']).startswith('thinclient-lock')]:
                    break
            self.note('after the end: ' + self.where(sc))
            jl = self.sh('journalctl -b -u thinclient-lock --no-pager -o cat | tail -n 4 || true')
            self.note('the lock: ' + json.dumps(jl[-300:]))
        finally:
            for command in (('slowstop', '0'), ('presence', '{}')):
                try:
                    self.pc(*command)
                except Exception as e:      # noqa: BLE001 - the PC may be gone; the case's own result stands
                    self.note(f'cleanup {command[0]}: {e}')

    def lock_page_band(self, label, name):
        """A shot of output `name` and the lock page's text line only, as rows of pixels (not the button: a click
        elsewhere takes its focus ring away, which is no change of the page; first turn, 31 December 2026)."""
        path = self.p.shot(label, head_of(name))
        self.note(f'{label}: {path}')
        rows = png_rows(path)
        return rows[len(rows) * 54 // 100:len(rows) * 60 // 100]

    def lock_status(self):
        got = self.sh('thinclient-lock call status 2>&1 | tail -1').strip()
        self.note('the lock says: ' + got[-120:])
        return got

    def case_lock_unlock_keys(self):
        """lock-2-unlockkey: how the lock page's Unlock is reached (the joined tree's runs never unlocked, 31 December
        2026). Locked on two screens (the idle lock); with no sign-in service the button only shows the failed text, so
        a reached button changes the page. 1: a click on an empty part of the lock page, then Enter: the page changes
        (Enter presses Unlock wherever the focus is; before 31 December 2026 it did nothing after such a click). 2: a
        click on the button at its place on the lock window's screen (the tablet spans both screens): the page changes.
        3: locked again, Enter at once (the page puts the focus on its button): the page changes. 4: locked again, a
        click beside the button, then Enter held down 1.5 s: the page changes (that a held key presses only once is
        counted by lockpage-keys)."""
        sc = self.screens()
        outs = sorted([o for o in sc['outputs'] if o['active']], key=lambda o: (o['rect']['x'], o['rect']['y']))
        self.need(len(outs) >= 2, 'not two screens')
        width = max(o['rect']['x'] + o['rect']['width'] for o in outs)
        height = max(o['rect']['y'] + o['rect']['height'] for o in outs)

        def at(o, xf, yf):
            r = o['rect']
            return (r['x'] + r['width'] * xf + 0.5) / width, (r['y'] + r['height'] * yf + 0.5) / height

        def lock_screen():
            self.desk_home()
            now = self.screens()
            desk_on = [o for o in outs if o['name'] in [x['name'] for x in now['outputs'] if x['shows'] == 'desk']]
            self.need(desk_on, 'the Desk not shown')
            other = [o for o in outs if o['name'] != desk_on[0]['name']][0]
            got = self.lock_idle_after_click(outs, other)
            self.note('locked: ' + self.where(got))
            win = [x for x in got['outputs'] if x['active'] and x['shows'] == 'thinclient-lock']
            self.need(win, 'no screen shows the lock window')
            return [o for o in outs if o['name'] == win[0]['name']][0]

        self.note('the sign-in service: ' + self.sh('cat /etc/thinclient/desk-url 2>&1 | head -1').strip()[:80])
        lock_on = lock_screen()
        self.note(f"the lock window on {lock_on['name']} {lock_on['rect']}")
        time.sleep(3)
        base = self.lock_page_band('unlockkey-0', lock_on['name'])
        self.clickf(*at(lock_on, 0.995, 0.012))         # where End was: an empty part of the lock page
        self.keys(['tap:ret'])
        time.sleep(2)
        one = self.lock_page_band('unlockkey-1', lock_on['name'])
        self.lock_status()
        self.check(one != base, 'Enter after a click on an empty part did not press Unlock')
        self.clickf(*at(lock_on, 0.5, 0.664))           # the button, on the lock window's own screen
        time.sleep(2)
        two = self.lock_page_band('unlockkey-2', lock_on['name'])
        self.lock_status()
        self.check(two != base, 'a click on the button at its place did not reach it')
        self.note(json.dumps(self.pc('unlockstub', 'desk')))
        time.sleep(3)
        lock_on = lock_screen()
        time.sleep(3)
        base = self.lock_page_band('unlockkey-3a', lock_on['name'])
        self.keys(['tap:ret'])
        time.sleep(2)
        three = self.lock_page_band('unlockkey-3', lock_on['name'])
        self.lock_status()
        self.check(three != base, 'Enter right after the lock did not reach the button')
        self.note(json.dumps(self.pc('unlockstub', 'desk')))
        time.sleep(3)
        lock_on = lock_screen()
        time.sleep(3)
        base = self.lock_page_band('unlockkey-4a', lock_on['name'])
        self.clickf(*at(lock_on, 0.995, 0.012))
        self.keys(['down:ret', 'sleep:1.5', 'up:ret'])
        time.sleep(2)
        four = self.lock_page_band('unlockkey-4', lock_on['name'])
        self.lock_status()
        self.check(four != base, 'Enter held down after a click beside the button did not press Unlock')
        self.note(json.dumps(self.pc('unlockstub', 'desk')))
        self.pc('presence', '{}')

    def case_lockpage_keys(self):
        """lockpage-keys: the lock page's keys counted (tclockpage_probe.py: the pinned Chromium, headless, on a copy of
        the page with a sign-in address that goes nowhere; each press of Unlock is one navigation, caught and refused).
        The page in the image now must give: Enter on the button 1 press; a click beside it, then Enter 1; Enter held
        down 1; a click beside, then Enter held down 1; a click beside, then Tab, a, Space, Escape 0; Tab on the button
        keeps the focus on it. The page as it was before (copied at the start of the run, if there) is only reported."""
        want = {'Enter on the button': 1, 'click beside, then Enter': 1, 'Enter held down': 1,
                'click beside, then Enter held down': 1, 'click beside, then Tab, a, Space, Escape': 0,
                'Tab on the button': 0}
        for label, page in (('before', '/run/tc-test/pages-old'), ('now', '/usr/share/thinclient/pages')):
            if label == 'before' and not self.sh(f'[ -e {page}/lock.html ] && echo y || true').strip().endswith('y'):
                continue
            text = self.sh(f'python3 {tcend_try.IN_PC}/tclockpage_probe.py {page} 2>&1 | tail -n 1', 120).strip()
            try:
                got = json.loads(text.splitlines()[-1])
            except (ValueError, IndexError):
                got = {'error': text[-200:]}
            self.note(f'{label}: ' + json.dumps(got))
            if label != 'now':
                continue
            self.need('error' not in got, f"the probe did not run: {got.get('error')}")
            for name, n in want.items():
                self.check((got.get(name) or {}).get('presses') == n,
                           f"{name}: {(got.get(name) or {}).get('presses')} presses, not {n}")
            self.check((got.get('Tab on the button') or {}).get('focus at the end') is True,
                       'Tab took the focus off the button')
            self.check(got.get('page still the lock page') is True, 'the probe left the lock page')

    SERVICES = ('thinclient-lock', 'thinclient-profile-ctl', 'thinclient-sound', 'thinclient-localsend',
                'thinclient-downloads', 'thinclient-web-helper', 'thinclient-web-ctl', 'thinclient-personal',
                'thinclient-desk-bt', 'thinclient-power', 'thinclient-settings-watch', 'user@1000',
                'thinclient-stick-update.timer', 'thinclient-report.timer')

    def services(self):
        """Each service (and timer) that is not the kiosk's: its state and main process."""
        got = {}
        for unit in self.SERVICES:
            out = self.sh(f'systemctl show -p ActiveState -p MainPID {unit}').strip().splitlines()
            kv = dict(x.split('=', 1) for x in out if '=' in x)
            got[unit] = (kv.get('ActiveState'), kv.get('MainPID'))
        return got

    def logind_kill(self):
        out = self.sh('busctl get-property org.freedesktop.login1 /org/freedesktop/login1 '
                      'org.freedesktop.login1.Manager KillUserProcesses KillOnlyUsers 2>&1').strip()
        return ' | '.join(out.splitlines()[-2:])

    def logind_reload(self, want):
        """logind reads its settings again (its reload; a restart only if the reload does not take them)."""
        how = 'reload'
        self.sh('systemctl reload systemd-logind 2>&1 || true')
        time.sleep(1)
        got = self.logind_kill()
        if not got.startswith(f'b {want}'):
            how = 'restart'
            self.sh('systemctl restart systemd-logind; sleep 2')
            got = self.logind_kill()
        self.note(f'logind ({how}): {got}')
        return got.startswith(f'b {want}')

    def kiosk_listing(self, label):
        got = self.pc('kids')
        procs = got.get('procs') or []
        main = str((got.get('kiosk') or {}).get('MainPID'))
        cur = [x['cgroup'] for x in procs if str(x['pid']) == main]
        loops = [x for x in procs if x['args'].startswith(('sh -c s=', 'sh -c while'))
                 and 'tcpersonal-end' in x['args']]
        watch = [x for x in procs if x['args'].startswith('/usr/bin/python3') and 'onedesk-watch' in x['args']]
        self.note(f"{label}: {len(procs)} kiosk-user processes; kiosk {got.get('kiosk')}; its session "
                  f"{cur[0] if cur else '?'}; End loops {[(x['pid'], x['cgroup'][-18:]) for x in loops]}; "
                  f"onedesk-watch {[(x['pid'], x['cgroup'][-18:]) for x in watch]}")
        return got, procs, (cur[0] if cur else None), loops, watch

    def kiosk_restarted(self):
        mark = self.pc('kids').get('now') or 0       # before the restart (after it, the new kiosk counts as old)
        old_main = self.sh('systemctl show -p MainPID --value thinclient-kiosk').strip()
        self.sh('systemctl restart thinclient-kiosk')
        for _ in range(40):
            time.sleep(1)
            now = self.sh('systemctl show -p ActiveState -p MainPID thinclient-kiosk').strip()
            if 'ActiveState=active' in now and f'MainPID={old_main}' not in now:
                break
        time.sleep(15)
        return mark

    def case_kiosk_restart(self):
        """kiosk-restart: what the kiosk's session started ends with it (logind: KillUserProcesses for the kiosk user,
        31 December 2026; before, every kiosk start left the programs of the one before running). Two plain restarts
        of the kiosk: after each, no process of an older kiosk session is left, End's loop and onedesk-watch run once,
        in the new session. Another session of the kiosk user (a test one, systemd-run with the kiosk's PAM name)
        keeps its process through both, and ending it leaves the kiosk alone. The services that are not the kiosk's
        (the lock, the profile service, sound, LocalSend, downloads, the update and report timers, the user's own
        manager...) keep their main process. Last, with logind's kill switched off for one restart (a test drop-in):
        End's loop still ends with its own sway (it stops when sway's socket is a new one)."""
        self.note('logind: ' + self.logind_kill())
        self.need(self.logind_kill().startswith('b true'), 'logind does not end the kiosk session\'s processes')
        before = self.services()
        self.note('services: ' + json.dumps(before))
        self.sh('systemctl stop tc-test-other 2>/dev/null; systemctl reset-failed tc-test-other 2>/dev/null; '
                'systemd-run --unit tc-test-other -p User=kiosk -p PAMName=thinclient-kiosk /bin/sleep 3600; sleep 2')
        other = self.sh('p=$(systemctl show -p MainPID --value tc-test-other); echo pid $p; cat /proc/$p/cgroup; '
                        'loginctl list-sessions --no-legend 2>&1 | head -8').strip().splitlines()
        self.note('the other session: ' + ' | '.join(other))
        opid = (other[0].split() + ['0'])[1] if other and other[0].startswith('pid ') else '0'
        ocg = (other[1].split('::', 1)[-1] if len(other) > 1 else '')
        self.need(opid != '0' and '/session-' in ocg, 'the other session did not start as a logind session')
        _got, procs, cur, _loops, _watch = self.kiosk_listing('before')
        # sessions already over before this case (left by kiosk starts before logind took the setting at this start):
        # reported, then ended, so the restarts below start from the kiosk's own session only
        stale = sorted({x['cgroup'] for x in procs if '/session-' in x['cgroup'] and x['cgroup'] not in (cur, ocg)})
        self.note('sessions over before the case: ' + json.dumps(
            {c.rsplit('/', 1)[-1]: [x['args'][:50] for x in procs if x['cgroup'] == c] for c in stale}))
        for c in stale:
            self.sh(f"systemctl stop {c.rsplit('/', 1)[-1]} 2>&1 | tail -1")
        for n in (1, 2):
            _g, procs, ended, _l, _w = self.kiosk_listing(f'before restart {n}')
            mark = self.kiosk_restarted()
            _got, procs, cur, loops, watch = self.kiosk_listing(f'after restart {n}')
            old = [x for x in procs if x['start'] < mark and '/session-' in x['cgroup'] and x['cgroup'] != ocg]
            self.note(f'the session restart {n} ended ({(ended or "?").rsplit("/", 1)[-1]}): ' + json.dumps(
                [(x['pid'], x['args'][:50]) for x in procs if x['cgroup'] == ended]))
            self.note(f'left from before restart {n}: ' + json.dumps([(x['pid'], x['cgroup'][-18:], x['args'][:50])
                                                                      for x in old]))
            self.check(not old, f'restart {n}: {len(old)} process(es) of an older kiosk session left')
            self.check(len(loops) == 1 and loops[0]['cgroup'] == cur, f'restart {n}: End loops {len(loops)}, not one '
                       'in the new session')
            self.check(len(watch) == 1 and watch[0]['cgroup'] == cur, f'restart {n}: onedesk-watch {len(watch)}, not '
                       'one in the new session')
            self.check(self.sh(f'[ -e /proc/{opid} ] && echo alive || echo gone').strip().endswith('alive'),
                       f'restart {n}: the other session\'s process ended')
        main = self.sh('systemctl show -p MainPID --value thinclient-kiosk').strip()
        self.sh('systemctl stop tc-test-other; sleep 3')
        _got, procs, cur, loops, watch = self.kiosk_listing('the other session ended')
        self.check(self.sh('systemctl show -p MainPID --value thinclient-kiosk').strip() == main and len(loops) == 1,
                   'ending the other session touched the kiosk')
        after = self.services()
        changed = {u: (before[u], after[u]) for u in before if before[u] != after[u]}
        self.note('services changed: ' + json.dumps(changed))
        self.check(not [u for u, (b, a) in changed.items() if b[0] == 'active'],
                   f'a service that is not the kiosk\'s was stopped or started again: {changed}')
        # End's loop without logind's kill: it ends with its own sway
        self.sh('mkdir -p /run/systemd/logind.conf.d; printf "[Login]\\nKillUserProcesses=no\\n" > '
                '/run/systemd/logind.conf.d/zz-tc-test.conf')
        try:
            self.need(self.logind_reload('false'), 'logind did not take the test drop-in')
            mark = self.kiosk_restarted()
            _got, procs, cur, loops, watch = self.kiosk_listing('without logind\'s kill')
            time.sleep(6)                       # the old loop's next round (every 2 s) sees the new socket
            _got, procs, cur, loops, watch = self.kiosk_listing('without logind\'s kill, 6 s later')
            old_loops = [x for x in loops if x['start'] < mark]
            old = [x for x in procs if x['start'] < mark and '/session-' in x['cgroup']]
            self.note('left (logind not ending them): ' + json.dumps([(x['pid'], x['args'][:50]) for x in old]))
            # logind's taking the drop-in is shown by its own answer above (b false); what the old session leaves
            # without the kill is noted only (second turn, 31 December 2026: nothing was left, onedesk-watch included)
            self.check(not old_loops, f'without logind\'s kill, {len(old_loops)} old End loop(s) still run')
            self.check(len(loops) == 1 and loops[0]['cgroup'] == cur, 'End\'s loop not running once in the new session')
        finally:
            self.sh('rm -f /run/systemd/logind.conf.d/zz-tc-test.conf')
            self.logind_reload('true')
            for scope in sorted({x['cgroup'].rsplit('/', 1)[-1] for x in (self.pc('kids').get('procs') or [])
                                 if '/session-' in x['cgroup']} - {cur.rsplit('/', 1)[-1] if cur else ''}):
                self.sh(f'systemctl stop {scope} 2>&1 | tail -1')

    def case_kiosk_restart_locked(self):
        """kiosk-restart-locked: a kiosk restart while the screen is locked (the profile service still names the
        person). Sampled in the PC every 0.2 s for 45 s (tcend_pc.sample). Either the lock stands (every screen of the
        new sway shows the lock) or the session ends (the stand-in profile service gets "end"; a kiosk start ends the
        session anyway, P219 and P236) and nothing but the lock is shown before that end: never the session's own
        screens while it is open. After the end the screens show the start page."""
        sc = self.screens()
        outs = sorted([o for o in sc['outputs'] if o['active']], key=lambda o: (o['rect']['x'], o['rect']['y']))
        self.need(len(outs) >= 2, 'not two screens')
        self.desk_home()
        desk_on = [o for o in outs if o['shows'] == 'desk']
        self.need(desk_on, 'the Desk not shown')
        other = [o for o in outs if o['name'] != desk_on[0]['name']][0]
        sc = self.lock_idle_after_click(outs, other)
        self.note('locked: ' + self.where(sc))
        old_main = self.sh('systemctl show -p MainPID --value thinclient-kiosk').strip()
        self.sh('systemctl stop tc-test-sample 2>/dev/null; systemctl reset-failed tc-test-sample 2>/dev/null; '
                f'systemd-run --unit tc-test-sample python3 {tcend_try.IN_PC}/tcend_pc.py sample 45; sleep 1')
        t_restart = float(self.sh("cut -d' ' -f1 /proc/uptime").strip().splitlines()[-1])
        self.sh('systemctl restart --no-block thinclient-kiosk')
        time.sleep(47)
        rows = []
        for line in self.sh('cat /run/tc-test/samples.jsonl 2>/dev/null').splitlines():
            try:
                rows.append(json.loads(line))
            except ValueError:
                pass
        ends = [float(x.split()[0]) for x in self.sh('cat /run/tc-test/ctl.log 2>/dev/null').splitlines()
                if x.split()[1:2] == ['end'] and float(x.split()[0]) > t_restart]
        t_end = ends[0] if ends else None
        status = self.lock_status()
        new = [r for r in rows if r['kiosk'] not in ('0', old_main) and r['outputs']]
        before_end = [r for r in new if t_end is None or r['t'] < t_end]
        shown = [r for r in before_end if [o for o in r['outputs'] if not str(o[1]).startswith('thinclient-lock')]]
        self.note(f'restart at {t_restart:.2f}; samples {len(rows)}; the new kiosk first seen at '
                  f"{new[0]['t'] if new else None}; the session's end at {t_end}; samples of the new kiosk before the "
                  f'end {len(before_end)}; showing something else then {len(shown)}: {json.dumps(shown[:4])}')
        self.note('the last samples: ' + json.dumps(rows[-2:]))
        self.need(new, 'the new kiosk was not seen')
        self.check(not shown, f'{len(shown)} sample(s) of the new kiosk showed something else than the lock while the '
                   'session was open')
        stands = '"locked": true' in status and not [o for o in new[-1]['outputs']
                                                   if not str(o[1]).startswith('thinclient-lock')]
        self.check(stands or t_end is not None, 'neither did the lock stand nor did the session end')
        jl = self.sh('journalctl -b -u thinclient-lock --no-pager -o short-monotonic | tail -n 4 || true')
        self.note('the lock: ' + json.dumps(jl[-400:]))
        self.pc('presence', '{}')

    def move_personal(self, output='Virtual-2'):
        """The join's run A setup (31 December 2026): Personal's workspace moved to OUTPUT by a sway command and shown
        there, End present, then the person's Lock."""
        return self.sh(f"SWAYSOCK=/run/thinclient-sway/ipc.sock swaymsg 'workspace personal; move workspace to output "
                       f"{output}; workspace personal' 2>&1 | tr -d ' \\n' | cut -c1-120").strip()

    def case_lock_guest_flash(self, locks, moved=False, popups=()):
        """lock-2-guestflash (10 locks) and lock-2-guestflash-base (3, before the fixed lock is laid on): two screens,
        Personal (the stand-in browser, user tcpersonal) on the second, End drawn (the real tcpersonal-end, asking the
        stand-in profile service). Each lock is the idle lock; frames every 0.1 s in the PC (tcend_pc.flash) with sway's
        workspace and window events. From the first frame with a lock workspace shown (the lock's switch; the lock first
        takes End away, for up to 0.3 s, while its state file is already there: frames from the state file to the switch
        are noted) until the unlock, no frame may show anything of Personal: no window of tcpersonal visible, no screen
        showing the personal workspace. Personal may be on either screen, the other showing something else. moved: the
        join's run A setup (move_personal before each lock) and the person's Lock (thinclient-lock now as the kiosk
        user) in place of the idle lock. popups: the locks during which Guest opens a pop-up while locked (run A's
        m1b step); with them the frames are graded from the lock's start (its state file), as the frames before the
        next lock can show a lock workspace already (one a pop-up stayed on). The join's run of 31 December 2026 saw Personal again on the second screen for about a
        second after each lock."""
        sc = self.screens()
        outs = sorted([o for o in sc['outputs'] if o['active']], key=lambda o: (o['rect']['x'], o['rect']['y']))
        self.need(len(outs) >= 2, 'not two screens')
        width = max(o['rect']['x'] + o['rect']['width'] for o in outs)
        height = max(o['rect']['y'] + o['rect']['height'] for o in outs)
        r = outs[1]['rect']
        self.desk_home()
        self.clickf((r['x'] + r['width'] / 2 + 0.5) / width, (r['y'] + r['height'] / 2 + 0.5) / height)
        self.guest_up()
        sc = self.screens()
        self.note('before: ' + self.where(sc))
        shown = [o['shows'] for o in sc['outputs'] if o['active']]
        self.need(shown.count('personal') == 1 and len(shown) >= 2, 'Personal is not on one of the two screens')
        total, summary = 0, []
        try:
            for i in range(1, locks + 1):
                endr = self.pc('endreal')
                time.sleep(3)
                ends = self.sh("pgrep -u kiosk -f '^/usr/bin/python3 /usr/local/lib/thinclient/tcpersonal-end' | "
                               "tr '\\n' ' '").strip()
                path = f'/run/tc-test/flash-{i}.jsonl'
                self.pc('lockprep', 'personal', timeout=120)
                self.sh('systemctl stop tc-test-flash 2>/dev/null; systemctl reset-failed tc-test-flash 2>/dev/null; '
                        f'systemd-run --unit tc-test-flash python3 {tcend_try.IN_PC}/tcend_pc.py flash 40 {path}')
                guests = [(w['app_id'], w['output'], w['ws'], w['visible']) for w in self.screens()['windows']
                          if w['who'] == 'tcpersonal']
                self.note(f'lock {i}: Guest windows before the lock (app, screen, workspace, shown): {guests}')
                if moved:
                    moved_answer = self.move_personal()
                    time.sleep(3)
                    sc = self.screens()
                    self.note(f'lock {i}: moved ({moved_answer}); ' + self.where(sc))
                    self.need([o for o in sc['outputs'] if o['name'] == 'Virtual-2' and o['shows'] == 'personal'],
                              f'lock {i}: Personal not shown on Virtual-2 after the move')
                    self.sh('runuser -u kiosk -- /usr/local/sbin/thinclient-lock now 2>&1 | tail -1')
                else:
                    self.pc('presence', json.dumps({'signed_in': True, 'idle_seconds': 1000}))
                came = False
                for _ in range(15):
                    time.sleep(1)
                    now = self.screens()
                    if [w for w in now['windows'] if w['app_id'] == 'thinclient-lock' and w['visible']]:
                        came = True
                        break
                time.sleep(3)
                t_pop = None
                if i in popups:
                    t_pop = float(self.sh('python3 -c "import time; print(time.monotonic())"').strip().splitlines()[-1])
                    opened = self.js(GUEST_PORT, GUEST_PAGE, "window.open('about:blank', '_blank', "
                                                             "'popup,width=500,height=400') ? 1 : 0")
                    time.sleep(3)
                    sc = self.screens()
                    self.note(f'lock {i}: pop-up opened while locked ({opened}); ' + self.where(sc))
                self.pc('presence', '{}')
                self.pc('unlockstub', 'personal', timeout=240)
                time.sleep(3)
                self.sh('systemctl stop tc-test-flash 2>/dev/null')
                rows = []
                for line in self.sh(f'cat {path}').splitlines():
                    try:
                        rows.append(json.loads(line))
                    except ValueError:
                        pass
                frames = [x for x in rows if x.get('kind') == 'frame']
                switched = [x for x in frames if any(str(o[1]).startswith('thinclient-lock') for o in x['outputs'])]
                t0 = switched[0]['t'] if switched else None
                t_state = next((x['t'] for x in frames if x['locked']), None)
                if popups:
                    t_switch, t0 = t0, t_state
                    if t_switch is not None and t_state is not None and t_switch < t_state:
                        self.note(f'lock {i}: a lock workspace was on a screen {round(t_state - t_switch, 2)} s '
                                  'before the lock')
                t1 = max((x['t'] for x in frames if x['locked']), default=None)
                during = [x for x in frames if t0 is not None and t1 is not None and t0 <= x['t'] <= t1]

                def personal(x):
                    return [w for w in x['shown'] if w[0] == 'tcpersonal'] or [o for o in x['outputs']
                                                                                 if o[1] == 'personal']
                bad = [x for x in during if personal(x)]
                if t_pop is not None:
                    self.note(f'lock {i}: frames showing Personal before the pop-up '
                              f'{len([x for x in bad if x["t"] < t_pop])}, from it on {len([x for x in bad if x["t"] >= t_pop])}')
                before = [x for x in frames if t_state is not None and t0 is not None and t_state <= x['t'] < t0]
                self.note(f'lock {i}: state file to the switch {round(t0 - t_state, 2) if t0 and t_state else None} s, '
                          f'{len(before)} frames, {len([x for x in before if personal(x)])} of them showing Personal')
                gaps = [b['t'] - a['t'] for a, b in zip(frames, frames[1:])]
                end_gone = next((x['t'] for x in during if not x['end']), None)
                evs = [x for x in rows if x.get('kind') == 'ev' and t0 is not None and t0 - 0.3 <= x['t'] <= t0 + 2.5]
                total += len(bad)
                summary.append((i, len(during), len(bad)))
                self.note(f'lock {i}: End before {ends or "none"} ({endr.get("end")}); lock window came {came}; frames '
                          f'{len(frames)} (largest gap {round(max(gaps), 2) if gaps else None} s); locked from {t0} to {t1}, '
                          f'{len(during)} frames; End gone at {round(end_gone - t0, 2) if end_gone and t0 else None} s; '
                          f'frames showing Personal {len(bad)}: ' + json.dumps(
                              [(round(x['t'] - t0, 2), x['outputs'], [w for w in x['shown'] if w[0] == 'tcpersonal'])
                               for x in bad[:4]]))
                if bad or i == 1:
                    self.note(f'lock {i}: events around the lock: ' + json.dumps(
                        [(round(x['t'] - t0, 3), x['type'], x['change'], x['name'], x['app_id'], x['output'])
                         for x in evs][:24]))
                self.need(came and during, f'lock {i}: the lock did not come')
            self.note(f'locks (lock, frames while locked, frames showing Personal): {summary}')
            self.check(total == 0, f'{total} frame(s) showed Personal after the lock began, in '
                                   f'{len([x for x in summary if x[2]])} of {locks} locks')
        finally:
            for command in (('presence', '{}'),):
                try:
                    self.pc(*command)
                except Exception as e:      # noqa: BLE001
                    self.note(f'cleanup {command[0]}: {e}')
            self.sh('systemctl stop tc-test-flash 2>/dev/null; true')
            self.pc('end')

    def case_lock_end_wait(self):
        """lock-2-endwait: the session's idle end with a kiosk whose sway is slow to exit (60 s, tcend_pc.slowstop).
        While the end waits for the kiosk: the lock's status and "now" (the menu's Lock) are each answered within 3 s,
        status says the session is ending, and "now" keeps nothing for later. Then the next person's session (a new
        session id, not idle, named by the stand-in profile service once the kiosk started again) starts unlocked and
        stays unlocked."""
        sc = self.screens()
        outs = sorted([o for o in sc['outputs'] if o['active']], key=lambda o: (o['rect']['x'], o['rect']['y']))
        self.need(len(outs) >= 2, 'not two screens')
        self.desk_home()
        self.pc('lockprep', 'work', timeout=120)
        self.pc('slowstop', '60')
        try:
            self.pc('presence', json.dumps({'signed_in': True, 'idle_seconds': 99999}))
            stopping = False
            for _ in range(20):
                time.sleep(1)
                if self.sh('systemctl is-active thinclient-kiosk || true').strip().endswith('deactivating'):
                    stopping = True
                    break
            self.need(stopping, 'the kiosk did not go into its (slow) stop')

            def timed(verb):
                got = self.sh('python3 -c "import subprocess, time; t = time.monotonic(); r = subprocess.run([\'timeout\', '
                              f'\'20\', \'thinclient-lock\', \'call\', \'{verb}\'], capture_output=True, text=True); '
                              'print(round(time.monotonic() - t, 2), (r.stdout.strip() or r.stderr.strip())[-200:])"'
                              ).strip().splitlines()[-1]
                secs, _, answer = got.partition(' ')
                self.note(f'{verb} while the session ends: {answer} in {secs} s')
                try:
                    return float(secs), answer
                except ValueError:
                    return 99.0, answer
            t_status, status = timed('status')
            t_now, now = timed('now')
            t_status2, status2 = timed('status')
            self.check(t_status < 3 and '"ending": true' in status, f'status not answered at once with the end: '
                                                                      f'{status} in {t_status} s')
            self.check(t_now < 3 and '"locked": true' in now, f'"now" not answered at once: {now} in {t_now} s')
            self.check(t_status2 < 3, f'status after "now" took {t_status2} s')
            # the next person: a new session, not idle, from when the kiosk has started again
            self.sh("python3 -c \"import json; json.dump({'session_id': 'e' * 32, 'user': 'next@example.com', "
                    "'profile': 'work'}, open('/run/tc-test/ctl-current.json', 'w'))\"")
            self.pc('presence', json.dumps({'signed_in': True, 'idle_seconds': 0}))
            for _ in range(90):
                time.sleep(1)
                state = self.sh('systemctl show -p ActiveState -p SubState --value thinclient-kiosk | tr "\\n" " "'
                                ).strip()
                if state.startswith('active running'):
                    break
            self.note('the kiosk after the end: ' + state)
            time.sleep(25)                      # past ENDING_SECONDS after the end came back
            later = []
            for _ in range(5):
                st = self.sh('thinclient-lock call status 2>&1 | tail -1').strip()
                sc = self.screens()
                later.append((st, [(o['name'], o['shows']) for o in sc['outputs'] if o['active']]))
                time.sleep(2)
            self.note('the next session: ' + json.dumps(later[:2] + later[-1:]))
            self.check(all('"locked": false' in st for st, _ in later), 'the next session was locked')
            self.check(not [x for _st, shown in later for x in shown if str(x[1]).startswith('thinclient-lock')],
                       'a screen showed the lock in the next session')
            jl = self.sh('journalctl -b -u thinclient-lock --no-pager -o short-monotonic | tail -n 6 || true')
            self.note('the lock: ' + json.dumps(jl[-600:]))
        finally:
            for command in (('slowstop', '0'), ('presence', '{}')):
                try:
                    self.pc(*command)
                except Exception as e:      # noqa: BLE001
                    self.note(f'cleanup {command[0]}: {e}')

    def case_lock_stuckstop(self):
        """lock-2-stuckstop: locked, then the session's idle end with a kiosk that does not end even when killed (its
        sway slow to exit, TimeoutStopSec 600 s, and a process in its unit that no signal ends: tcend_pc.stuck). The
        lock waits KIOSK_STOP_SECONDS (120 s), kills the kiosk (its sway goes), waits KIOSK_KILL_SECONDS (30 s), then
        keeps the screens covered for good: when the stuck process is let go and the kiosk starts again, every screen
        of the new sway shows the lock, never the Desk."""
        sc = self.screens()
        outs = sorted([o for o in sc['outputs'] if o['active']], key=lambda o: (o['rect']['x'], o['rect']['y']))
        self.need(len(outs) >= 2, 'not two screens')
        self.desk_home()
        desk_on = [o for o in outs if o['shows'] == 'desk']
        self.need(desk_on, 'the Desk not shown')
        other = [o for o in outs if o['name'] != desk_on[0]['name']][0]
        sc = self.lock_idle_after_click(outs, other)
        self.note('locked: ' + self.where(sc))
        self.pc('slowstop', '600')
        try:
            st = self.pc('stuck', 'on')
            self.note('stuck: ' + json.dumps(st))
            self.need(st.get('state') == 'D' and st.get('in the kiosk unit'), 'no unkillable process in the kiosk unit')
            self.pc('presence', json.dumps({'signed_in': True, 'idle_seconds': 99999}))
            t0 = None
            for _ in range(20):
                time.sleep(1)
                if self.sh('systemctl is-active thinclient-kiosk || true').strip().endswith('deactivating'):
                    t0 = time.monotonic()
                    break
            self.need(t0, 'the kiosk did not go into its stop')
            marks = {}
            while time.monotonic() - t0 < 200:
                time.sleep(10)
                now = self.sh('systemctl show -p ActiveState -p MainPID thinclient-kiosk; pgrep -x sway | head -2'
                              ).strip().splitlines()
                marks[round(time.monotonic() - t0)] = now
            self.note('the kiosk while it stops: ' + json.dumps(marks))
            jl = self.sh('journalctl -b -u thinclient-lock --no-pager -o short-monotonic | tail -n 6 || true')
            self.note('the lock: ' + json.dumps(jl[-700:]))
            at = sorted(marks)
            early = [marks[t] for t in at if t < 110]
            late = [marks[t] for t in at if t > 135]
            self.check(early and all(any(re.fullmatch(r'\d+', x) for x in m) for m in early),
                       'the old sway was not there before 120 s')
            self.check(late and all(not any(re.fullmatch(r'\d+', x) for x in m) for m in late),
                       'the old sway was still there after the kill')
            self.check(late and all('ActiveState=deactivating' in m for m in late),
                       'the kiosk ended after all (the case needs one that does not)')
            self.check('kill' in jl.lower(), 'the lock did not say it killed the kiosk')
            self.note('let go: ' + json.dumps(self.pc('stuck', 'off')))
            self.pc('slowstop', '0')
            bad, seen = [], False
            t1 = time.monotonic()
            while time.monotonic() - t1 < 60:
                try:
                    now = self.screens()
                except NotRun:
                    time.sleep(1)
                    continue
                shown = [(o['name'], o['shows']) for o in now['outputs'] if o['active']]
                if shown:
                    seen = True
                if [x for x in shown if not str(x[1]).startswith('thinclient-lock')]:
                    bad.append((round(time.monotonic() - t1, 1), shown))
                time.sleep(0.5)
            self.note(f'after it was let go: kiosk {self.sh("systemctl is-active thinclient-kiosk || true").strip()}; '
                      f'not covered {json.dumps(bad[:6])}; ' + self.lock_status())
            self.check(not bad, f'{len(bad)} sample(s) of the new kiosk showed something else than the lock')
            if not seen:
                self.note('no new kiosk screens within 60 s after it was let go')
        finally:
            for command in (('stuck', 'off'), ('slowstop', '0'), ('presence', '{}')):
                try:
                    self.pc(*command)
                except Exception as e:      # noqa: BLE001 - the PC may be gone; the case's own result stands
                    self.note(f'cleanup {command[0]}: {e}')

    def bar_mode(self):
        got = self.sh("SWAYSOCK=/run/thinclient-sway/ipc.sock swaymsg -t get_bar_config personal -r | "
                      "python3 -c 'import json,sys; print(json.load(sys.stdin).get(\"mode\"))'").strip()
        return got.splitlines()[-1] if got else ''

    def case_lock_bar(self):
        """lock-2-bar: Personal with its bar on the second screen, then the idle lock: the bar is hidden on every
        screen while locked (sway's bar mode), a click where its "End Personal" was reaches nothing but the lock, and
        the Personal session is kept; after the unlock the bar is back. The real service's refusal of "personal-end"
        while locked is in the unit tests (the harness's Personal is a test browser, not a real session)."""
        sc = self.screens()
        outs = sorted([o for o in sc['outputs'] if o['active']], key=lambda o: (o['rect']['x'], o['rect']['y']))
        self.need(len(outs) >= 2, 'not two screens')
        width = max(o['rect']['x'] + o['rect']['width'] for o in outs)
        height = max(o['rect']['y'] + o['rect']['height'] for o in outs)
        self.desk_home()
        r = outs[1]['rect']
        self.clickf((r['x'] + r['width'] / 2 + 0.5) / width, (r['y'] + r['height'] / 2 + 0.5) / height)
        self.guest_up(bar=True)
        self.need(self.bar_mode() == 'dock', f'the Personal bar is not shown before the lock ({self.bar_mode()})')
        self.note('before the lock: ' + self.where() + '; bar ' + self.bar_mode())
        self.pc('lockprep', 'personal', timeout=120)
        self.pc('presence', json.dumps({'signed_in': True, 'idle_seconds': 1000}))
        lock = []
        for _ in range(20):
            time.sleep(1)
            sc = self.screens()
            lock = [w for w in sc['windows'] if w['app_id'] == 'thinclient-lock' and w['visible']]
            if lock:
                break
        self.need(lock, 'the lock window did not come')
        mode = self.bar_mode()
        self.note('while locked: ' + self.where(sc) + f'; bar {mode}')
        for o in outs:
            self.note(f"{o['name']}: " + str(self.p.shot(f"case-lock-2-bar-{o['name']}", head_of(o['name']))))
        self.check(mode == 'invisible', f'while locked the Personal bar is {mode}')
        for o in outs:                          # where "End Personal" sits: the top right of each screen
            q = o['rect']
            self.clickf((q['x'] + q['width'] - 30 + 0.5) / width, (q['y'] + 12 + 0.5) / height)
            time.sleep(1)
        sc = self.screens()
        took = [(w['who'], w['app_id']) for w in sc['windows'] if w['focused'] and w['app_id'] != 'thinclient-lock']
        self.check(not took, f'a click at the top right reached {took}')
        self.check(self.js(GUEST_PORT, GUEST_PAGE, '1') == 1, 'the Personal session is gone after the clicks')
        self.check([w for w in sc['windows'] if w['app_id'] == 'thinclient-lock' and w['visible'] and w['focused']],
                   'the lock window is not in front after the clicks')
        self.pc('presence', '{}')
        self.note(json.dumps(self.pc('unlockstub', 'personal', timeout=240)))
        time.sleep(3)
        mode = self.bar_mode()
        self.note('after the stand-in unlock: ' + self.where() + f'; bar {mode}')
        self.check(mode == 'dock', f'after the unlock the Personal bar is {mode}')
        self.pc('end')

    def frame(self, label, head):
        """A quick picture of one screen (QEMU's screendump as PPM, read here): (width, height, RGB bytes)."""
        name = f'{self.p.name}-{label}.ppm'
        path = self.p.path('shots', name)
        try:
            os.unlink(path)
        except FileNotFoundError:
            pass
        self.p.hmp(f'screendump /w/shots/{name} video0 {head}')
        for _ in range(100):
            try:
                data = open(path, 'rb').read()
                magic, size, depth, rest = data.split(b'\n', 3)
                w, h = (int(v) for v in size.split())
                if magic == b'P6' and len(rest) >= w * h * 3:
                    return w, h, rest
            except (OSError, ValueError):
                pass
            time.sleep(0.03)
        return None

    @staticmethod
    def pixel(frame, x, y):
        w, _h, rgb = frame
        i = (y * w + x) * 3
        return tuple(rgb[i:i + 3])

    def case_lock_flash(self):
        """lock-2-flash: Personal over the Desk on one monitor, the last click on the other, then the idle lock (its
        one command switches through the Desk's workspace on the way): quick pictures of that monitor during the lock,
        none of them may show the Desk (read at a point of the Desk's dark top row). Then the unlock: Personal in front
        again on that monitor."""
        sc = self.screens()
        outs = sorted([o for o in sc['outputs'] if o['active']], key=lambda o: (o['rect']['x'], o['rect']['y']))
        self.need(len(outs) >= 2, 'not two screens')
        width = max(o['rect']['x'] + o['rect']['width'] for o in outs)
        height = max(o['rect']['y'] + o['rect']['height'] for o in outs)

        def middle(o):
            r = o['rect']
            return (r['x'] + r['width'] / 2 + 0.5) / width, (r['y'] + r['height'] / 2 + 0.5) / height
        self.desk_home()
        sc = self.screens()
        desk_on = [o for o in outs if o['name'] in [x['name'] for x in sc['outputs'] if x['shows'] == 'desk']]
        self.need(desk_on, 'the Desk not shown')
        mon, other = desk_on[0], [o for o in outs if o['name'] != desk_on[0]['name']][0]
        head = head_of(mon['name'])
        probe = (mon['rect']['width'] // 2, 20)       # the Desk's top row, the middle of the screen
        ref = self.need(self.frame('flash-desk', head), 'no picture of the Desk')
        desk_px = self.pixel(ref, *probe)
        self.note(f"the Desk on {mon['name']}: at {probe} {desk_px}")
        self.clickf(*middle(mon))                     # the Desk's monitor focused: Personal opens over the Desk
        self.guest_up()
        sc = self.screens()
        self.need([x for x in sc['outputs'] if x['name'] == mon['name'] and x['shows'] == 'personal'],
                  f'Personal is not over the Desk ({self.where(sc)})')
        near = lambda a, b: sum(abs(p - q) for p, q in zip(a, b)) < 40     # noqa: E731
        self.clickf(*middle(other))                   # the person's last click: on the other monitor
        # Personal's picture now, without the keyboard (its tab row is grey then, not blue)
        refp = self.need(self.frame('flash-personal', head), 'no picture of Personal')
        self.note(f'Personal on it, the keyboard on the other monitor: at {probe} {self.pixel(refp, *probe)}')
        self.need(not near(self.pixel(refp, *probe), desk_px), 'Personal looks like the Desk at the probe point')
        sc = self.screens()
        self.need([x for x in sc['outputs'] if x.get('focused') and x['name'] == other['name']],
                  'the click did not reach the other monitor')
        self.note('before the lock: ' + self.where(sc))
        self.pc('lockprep', 'personal', timeout=120)
        frames, stop = [], []

        kept = []

        def grab():
            n, last, until = 0, None, time.time() + 45
            while not stop and time.time() < until:
                f = self.frame(f'flash-{n:03d}', head)
                if f:
                    px = self.pixel(f, *probe)
                    frames.append((time.time(), px))
                    if px != last:              # each change of colour kept as a picture (PPM), for a look
                        keep = self.p.path('shots', f'{self.p.name}-flashkeep-{len(kept):02d}.ppm')
                        os.replace(self.p.path('shots', f'{self.p.name}-flash-{n:03d}.ppm'), keep)
                        kept.append(keep)
                    else:                       # read: not kept (about 2 MB each)
                        try:
                            os.unlink(self.p.path('shots', f'{self.p.name}-flash-{n:03d}.ppm'))
                        except FileNotFoundError:
                            pass
                    last = px
                n += 1
                time.sleep(0.04)                # about 15 pictures a second: more slowed the PC (the lock browser
                # did not start within its 30 s at 55 a second, 30 December 2026)
        import threading
        t = threading.Thread(target=grab)
        t.start()
        time.sleep(1.5)
        began = time.time()
        self.pc('presence', json.dumps({'signed_in': True, 'idle_seconds': 1000}))
        for _ in range(15):
            time.sleep(1)
            sc = self.screens()
            if [w for w in sc['windows'] if w['app_id'] == 'thinclient-lock' and w['visible']]:
                break
        time.sleep(2)
        stop.append(1)
        t.join(30)
        desk = [round(ts - began, 2) for ts, px in frames if near(px, desk_px)]
        import glob
        for f in glob.glob(self.p.path('shots', f'{self.p.name}-flash-[0-9][0-9][0-9].ppm')):
            os.unlink(f)                    # the quick pictures (about 2 MB each): read above, not kept
        kinds = {}
        for _ts, px in frames:
            kinds[px] = kinds.get(px, 0) + 1
        gaps = [b[0] - a[0] for a, b in zip(frames, frames[1:])]
        self.note(f'{len(frames)} pictures of {mon["name"]} from 1.5 s before the lock, one every '
                  f'{round(sum(gaps) / len(gaps), 3) if gaps else "?"} s; colours at the probe: {kinds}')
        seq, last = [], None
        for ts, px in frames:
            if px != last:
                seq.append((round(ts - began, 2), px))
            last = px
        self.note(f'colour changes (seconds from the lock, colour): {seq}; kept: {kept}')
        self.check(any(near(px, self.pixel(refp, *probe)) for ts, px in frames if ts < began),
                   'the pictures before the lock do not show Personal (the picture loop is not to be trusted)')
        self.note('while locked: ' + self.where(sc))
        self.check(len(frames) >= 10, f'only {len(frames)} pictures during the lock')
        self.check(not desk, f'the Desk was shown during the lock, at {desk} s')
        self.check(not [x for x in sc['outputs'] if x['active'] and x['shows'] in ('desk', 'personal')],
                   f'locked: {self.where(sc)}')
        self.pc('presence', '{}')
        self.note(json.dumps(self.pc('unlockstub', 'personal', timeout=240)))
        time.sleep(3)
        sc = self.screens()
        self.note('after the stand-in unlock: ' + self.where(sc))
        self.check([x for x in sc['outputs'] if x['name'] == mon['name'] and x['shows'] == 'personal'],
                   f'after the unlock Personal is not in front on its monitor ({self.where(sc)})')
        self.pc('end')

    def case_restart(self):
        """9: the window service started again with a Guest dialog open: it stays a good dialog; Guest ended with a
        dialog open and started again: no dialog left, no Guest window marked as a dialog."""
        self.guest_up()
        g = self.page_chooser(GUEST_PORT, GUEST_PAGE, 'tcpersonal')
        self.sh('systemctl restart thinclient-web-ctl.service; sleep 4')
        w, h, _k = self.screen()
        self.click(20, h - 20)
        self.check_dialog(self.state(), g, 0, 'after the window service restart and a click behind')
        self.pc('end')
        time.sleep(2)
        st = self.state()
        self.check(not self.dialogs(st, 'tcpersonal'), 'a Guest dialog outlived Guest')
        self.guest_up()
        st = self.state()
        mine = [w for w in st['windows'] if w['who'] == 'tcpersonal']
        self.need(mine, 'no Guest window after the new start')
        self.note('Guest again: ' + json.dumps([(w['app_id'], w['floating'], w['marks']) for w in mine]))
        self.check(not any(w['marks'] for w in mine if w['app_id'] != GTK), 'a Guest window carries a dialog mark')
        self.pc('end')

    def case_sizes(self):
        """10: 1366x768 at 1 and 1.5, 1280x800 at 1, 1920x1080 at 1.25: the whole Desk chooser on the screen."""
        try:
            for mode, scale in (('1366x768', '1'), ('1366x768', '1.5'), ('1280x800', '1'), ('1920x1080', '1.25')):
                self.set_screen(mode, scale)
                self.desk_home()
                d = self.desk_chooser()
                self.check_dialog(self.state(), d, self.desk_top(), f'{mode} at {scale}')
                self.shot(f'size-{mode}-{scale}')
                self.keys(['tap:esc'])
                self.wait_dialog('kiosk', 5, gone=True)
        finally:
            try:
                self.set_screen('1280x800', '1')
            except NotRun:
                pass

    def ordinary(self, st, new, top, label):
        """New windows of a round: none marked as a dialog, none placed as one (a Desk or Web window floats under the
        top row across the whole width; a Guest window is tiled or covers the whole workspace)."""
        sw, sh_, _k = self.screen(st)
        for w in new:
            marked = any(m.startswith('tc-dialog-') for m in w['marks'])
            self.check(not marked, f'{label}: {w["who"]} {w["app_id"]} taken for a dialog (mark)')
            if w['who'] in ('kiosk', 'tcweb') and w['floating'] and not w['scratch']:
                x, y, ww, _hh = w['rect']
                self.check(x == 0 and ww == sw and y >= int(top) - 1,
                           f'{label}: {w["who"]} {w["app_id"]} placed as a dialog {w["rect"]}')
            if w['who'] == 'tcpersonal' and w['floating']:
                self.check(w['rect'][2] == sw, f'{label}: a Guest window placed as a dialog {w["rect"]}')

    def case_ordinary(self):
        """12: ordinary windows are never taken for dialogs, ten times each: two Web sites at once, a site's sign-in
        popup, a page the Desk opens, a second Guest window."""
        self.desk_home()
        top = self.desk_top()
        for i in range(10):
            site = 'site-a' if i % 2 == 0 else 'site-b'
            before = {w['id'] for w in self.state()['windows']}
            self.show_web(site)
            self.need(self.js(WEB_PORT, self.web_match(site), f"!!window.open('/p1?popup{i}','tcpop{i}',"
                                                              "'width=420,height=320')"), f'{site}: the popup not opened')
            time.sleep(1.5)
            self.toggle('desk')
            self.need(self.js(DESK_PORT, DESK, "!!window.open('/upload?desk','_blank')"), 'the Desk page not opened')
            time.sleep(1.5)
            st = self.state()
            new = [w for w in st['windows'] if w['id'] not in before]
            self.need([w for w in new if w['who'] == 'tcweb'], f'round {i + 1}: no new Web window came')
            self.need([w for w in new if w['who'] == 'kiosk'], f'round {i + 1}: no new Desk window came')
            self.ordinary(st, new, top, f'round {i + 1}')
            for w in new:
                if w['who'] == 'kiosk':
                    self.sh(f"SWAYSOCK=/run/thinclient-sway/ipc.sock swaymsg '[con_id={w['id']}] kill'")
        self.guest_up()
        for i in range(10):
            before = {w['id'] for w in self.state()['windows']}
            self.pc('window')
            time.sleep(1.5)
            st = self.state()
            new = [w for w in st['windows'] if w['id'] not in before]
            self.note(f'Guest window {i + 1}: {len(new)} new window(s) (the extension makes a new window a tab)')
            self.ordinary(st, [w for w in st['windows'] if w['who'] == 'tcpersonal'], 0, f'Guest window {i + 1}')
        self.shot('ordinary')
        self.pc('end')


def png_rows(path):
    """The rows of an 8-bit RGB or RGBA PNG (QEMU's screendump through tcpc), unfiltered, as bytes each; no other
    library on FX."""
    import struct
    import zlib
    data = open(path, 'rb').read()
    pos, idat, width, kind = 8, b'', 0, 2
    while pos < len(data):
        n, tag = struct.unpack('>I4s', data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + n]
        if tag == b'IHDR':
            width, _h, _depth, kind = struct.unpack('>IIBB', body[:10])
        elif tag == b'IDAT':
            idat += body
        pos += 12 + n
    bpp = 4 if kind == 6 else 3
    raw, stride, rows, prev = zlib.decompress(idat), width * (4 if kind == 6 else 3), [], None
    prev = bytearray(stride)
    i = 0
    while i < len(raw):
        f, line = raw[i], bytearray(raw[i + 1:i + 1 + stride])
        i += 1 + stride
        for x in range(stride):
            a = line[x - bpp] if x >= bpp else 0
            b, c = prev[x], prev[x - bpp] if x >= bpp else 0
            if f == 1:
                line[x] = (line[x] + a) & 255
            elif f == 2:
                line[x] = (line[x] + b) & 255
            elif f == 3:
                line[x] = (line[x] + (a + b) // 2) & 255
            elif f == 4:
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                line[x] = (line[x] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        rows.append(bytes(line))
        prev = line
    return rows


def head_of(output):
    """QEMU's head of a sway output: Virtual-1 is head 0, Virtual-2 head 1 (not their order on the screen: in the
    first two-screen turn sway put Virtual-2 on the left)."""
    try:
        return int(output.rsplit('-', 1)[1]) - 1
    except (IndexError, ValueError):
        return None


CASES = {'top-row': lambda r: r.case_top_row(), 'scales-1.25': lambda r: r.case_scale('1.25'),
         'scales-1.5': lambda r: r.case_scale('1.5'), 'small': lambda r: r.case_small(),
         'zoomed': lambda r: r.case_zoomed(),
         'both': lambda r: r.case_both(), '1': lambda r: r.case_open_file(), '2-save': lambda r: r.case_save(),
         '2-print': lambda r: r.case_print(), '3': lambda r: r.case_clicks_behind(), '5': lambda r: r.case_reopen(),
         '7': lambda r: r.case_two_sites(), '8': lambda r: r.case_lock(), '9': lambda r: r.case_restart(),
         '10': lambda r: r.case_sizes(), '12': lambda r: r.case_ordinary(),
         'lock-2': lambda r: r.case_lock_two('idle'), 'lock-2-personal': lambda r: r.case_lock_two('personal'),
         'lock-2-end': lambda r: r.case_lock_two('end'), 'lock-2-plug': lambda r: r.case_lock_plug(),
         'lock-2-flash': lambda r: r.case_lock_flash(), 'lock-2-bar': lambda r: r.case_lock_bar(),
         'lock-2-stall': lambda r: r.case_lock_stall(),
         'lock-2-endstall': lambda r: r.case_lock_end_stall(),
         'lock-2-restart': lambda r: r.case_lock_end_stall(restart=True),
         'lock-2-slowstop': lambda r: r.case_lock_slowstop(),
         'lock-2-cutstop': lambda r: r.case_lock_slowstop(cut=True),
         'lock-2-unlockkey': lambda r: r.case_lock_unlock_keys(), 'kiosk-restart': lambda r: r.case_kiosk_restart(),
         'lockpage-keys': lambda r: r.case_lockpage_keys(),
         'kiosk-restart-locked': lambda r: r.case_kiosk_restart_locked(),
         'lock-2-stuckstop': lambda r: r.case_lock_stuckstop(),
         'lock-2-guestflash': lambda r: r.case_lock_guest_flash(10),
         'lock-2-guestflash-base': lambda r: r.case_lock_guest_flash(3),
         'lock-2-guestflash-moved': lambda r: r.case_lock_guest_flash(10, moved=True),
         'lock-2-guestflash-popup': lambda r: r.case_lock_guest_flash(10, moved=True, popups=(1, 6)),
         'lock-2-endwait': lambda r: r.case_lock_end_wait()}
DOCS = {'top-row': Run.case_top_row, 'scales-1.25': Run.case_scales, 'scales-1.5': Run.case_scales,
        'small': Run.case_small, 'zoomed': Run.case_zoomed, 'both': Run.case_both, '1': Run.case_open_file,
        '2-save': Run.case_save, '2-print': Run.case_print, '3': Run.case_clicks_behind, '5': Run.case_reopen,
        '7': Run.case_two_sites, '8': Run.case_lock, '9': Run.case_restart, '10': Run.case_sizes, '12': Run.case_ordinary,
        'lock-2': Run.case_lock_two, 'lock-2-personal': Run.case_lock_two, 'lock-2-end': Run.case_lock_two,
        'lock-2-plug': Run.case_lock_plug, 'lock-2-flash': Run.case_lock_flash,
        'lock-2-bar': Run.case_lock_bar, 'lock-2-stall': Run.case_lock_stall,
        'lock-2-endstall': Run.case_lock_end_stall, 'lock-2-restart': Run.case_lock_end_stall,
        'lock-2-slowstop': Run.case_lock_slowstop, 'lock-2-cutstop': Run.case_lock_slowstop,
        'lock-2-unlockkey': Run.case_lock_unlock_keys, 'kiosk-restart': Run.case_kiosk_restart,
        'lockpage-keys': Run.case_lockpage_keys, 'kiosk-restart-locked': Run.case_kiosk_restart_locked,
        'lock-2-stuckstop': Run.case_lock_stuckstop, 'lock-2-guestflash': Run.case_lock_guest_flash,
        'lock-2-guestflash-base': Run.case_lock_guest_flash, 'lock-2-endwait': Run.case_lock_end_wait,
        'lock-2-guestflash-moved': Run.case_lock_guest_flash, 'lock-2-guestflash-popup': Run.case_lock_guest_flash}
NAMES = {'8': '8 (stand-in unlock; real unlock untried)',
         'zoomed': 'zoomed (the Desk at 125 % zoom, its report without a show)'}
ORDER = ['top-row', 'scales-1.25', 'scales-1.5', 'small', 'zoomed', 'both', '1', '2-save', '2-print', '3', '5', '7',
         '8', '9', '10', '12', 'lock-2', 'lock-2-personal', 'lock-2-plug', 'lock-2-flash', 'lock-2-bar', 'lock-2-stall', 'lock-2-endstall', 'lock-2-restart',
         'lock-2-slowstop', 'lock-2-cutstop', 'lock-2-unlockkey', 'lockpage-keys', 'kiosk-restart',
         'kiosk-restart-locked', 'lock-2-stuckstop', 'lock-2-guestflash-base', 'lock-2-guestflash', 'lock-2-guestflash-moved', 'lock-2-guestflash-popup', 'lock-2-endwait', 'lock-2-end']     # lock-2*: a PC up with heads=2
NOT_HERE = {'4': 'Save as over an existing file: not written yet', '6': '"Leave site?" and permissions: not written yet',
            '11': 'a support view needs the support service: not written yet', '13': 'several desks: not written yet'}


def broken(r, names):
    """Each case's proof that it can fail: broken (one piece of the pushed copy, or a precondition), run, FAULT SEEN
    with its expected reason; put back, the checksum compared with the copy's before; run again, PASS."""
    import base64

    def b64(text):
        return base64.b64encode(text.encode()).decode()

    def service_up():
        lines = r.sh('systemctl is-active thinclient-web-ctl.service || true').strip().splitlines()
        return bool(lines) and lines[-1].strip() == 'active'

    def run(label, k):
        """The case, with the window service alive before and after it: a dead service is NOT RUN, never the fault."""
        def body():
            r.need(service_up(), 'the window service is not running')
            CASES[k](r)
        r.run_case(label, body)
        if not service_up():
            r.results[-1]['verdict'] = 'NOT RUN'
            r.results[-1]['why'] = 'the window service died during the case; ' + r.results[-1]['why']
            print(f'    {label}: NOT RUN, the window service died during the case', flush=True)
        return r.results[-1]['verdict']

    r.record = 'cases-broken.json'
    ok = True
    for k in names:
        what, path, old, new, expected = BROKEN[k]
        print(f'BROKEN {k}: {what}', flush=True)
        before, stop = None, False
        if path:
            got = r.pc('patch', path, b64(old), b64(new))
            print('    ' + json.dumps(got), flush=True)
            if 'patched' not in got:
                ok = False
                continue
            before = got['before']
        try:
            if path:
                r.sh('systemctl restart thinclient-web-ctl.service; sleep 4')
                r.variant = 'code'
            else:
                r.variant = old
            r.expected = expected
            ok = run(f'{k} broken', k) == 'FAULT SEEN' and ok
        finally:
            r.variant, r.expected = None, None
            if path:
                back = r.pc('patch', path, b64(new), b64(old))
                same = back.get('after') == before
                print(f'    put back: {json.dumps(back)}; checksum {"the same as before" if same else "DIFFERENT"}',
                      flush=True)
                stop = not same
                if same:
                    r.sh('systemctl restart thinclient-web-ctl.service; sleep 4')
        if stop:
            print('STOPPED: the copy in the PC is not as it was; nothing more is run', flush=True)
            return 1
        ok = run(f'{k} put back', k) == 'PASS' and ok
    print('\nBROKEN RESULTS')
    for x in r.results:
        print(f"  {x['verdict']:12} {x['case']} ({x['checks']} checks): {x['why'][:160]}")
    return 0 if ok else 1


def prepare(r):
    """The file to pick in each browser's own home (each has its own mount namespace), the stand-in Desk and two
    sites, the recorder. Returns False when the stand-in Desk does not answer: every case would only stop at "the
    Desk page not loaded" (the first live run, 29 December 2026)."""
    # tcend_try's push carries tcb.py but not the throwaway certificate its HTTPS stand-in needs (tcbrowser.py pushes
    # its own): without it the stand-in stops at once. Made inside the PC, in this start's memory only (/run), once;
    # the browsers take it under the test's --ignore-certificate-errors
    print(r.sh('cd /run/tc-test && { [ -s cert.pem ] && [ -s key.pem ] || openssl req -x509 -newkey rsa:2048 -nodes '
               '-days 2 -subj /CN=tc-test -keyout key.pem -out cert.pem >/dev/null 2>&1; }; chmod 600 key.pem; '
               'ls cert.pem key.pem', 120))
    # In the virtual PC a big answer over 127.0.0.1 stopped part way with the default TCP receive buffer (128 KB): the
    # stand-in Desk page (about 340 KB) stayed "loading" at about 28 KB of its script, so the Desk's own code never ran,
    # and a 400 KB file stopped at 112 KB; with 1 MB both arrive at once (29 December 2026; the cause in the kernel is
    # not known). The real Desk comes over the network, not this loopback. Raised in this start's memory only (/proc)
    print(r.sh('echo 4096 1048576 6291456 > /proc/sys/net/ipv4/tcp_rmem; cat /proc/sys/net/ipv4/tcp_rmem'))
    print(r.sh('python3 /run/tc-test/tcb.py setup 2', 300))
    time.sleep(8)
    print(r.pc('serve'))
    print(r.pc('record'))
    r.files()
    got = r.sh("for i in 1 2 3 4 5 6 7 8 9 10; do python3 -c \"import ssl,urllib.request as u; "
               f"d=u.urlopen('https://desk.{DESK}.example/',context=ssl._create_unverified_context(),timeout=10)"
               ".read(); print('desk answers, ph-top', b'ph-top' in d)\" 2>/dev/null && break; "
               "echo 'no answer yet'; sleep 2; done")
    print(got.strip())
    if 'desk answers, ph-top True' not in got:
        print('PREPARE: the stand-in Desk does not answer; the cases cannot run (systemctl status tc-test-sites)')
        return False
    return True


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--config', required=True)
    ap.add_argument('--work', required=True)
    ap.add_argument('--old', action='store_true', help="the image's own code: a FAIL counts only as the expected fault")
    ap.add_argument('cmd')
    ap.add_argument('cases', nargs='*')
    a = ap.parse_args(argv)
    if a.cmd == 'list':
        for k in ORDER:
            print(k, (DOCS[k].__doc__ or '').split('\n')[0])
        for k, v in NOT_HERE.items():
            print(k, 'NOT HERE:', v)
        return 0
    r = Run(tclib.load_config(a.config), os.path.abspath(a.work), old=a.old)
    if a.cmd == 'prepare':
        return 0 if prepare(r) else 1
    if a.cmd == 'broken':
        return broken(r, a.cases)
    if a.cmd != 'run':
        print(__doc__)
        return 2
    for k in (ORDER + list(NOT_HERE) if a.cases == ['all'] else a.cases):
        if k in NOT_HERE:
            r.run_case(k, lambda k=k: (_ for _ in ()).throw(NotRun(NOT_HERE[k])))
        else:
            r.run_case(NAMES.get(k, k), lambda k=k: CASES[k](r))
    print('\nRESULTS' + (' (old: the image\'s own code)' if a.old else ''))
    for x in r.results:
        print(f"  {x['verdict']:12} {x['case']} ({x['checks']} checks): {x['why'][:160]}")
    return 0 if all(x['verdict'] in ('PASS', 'FAULT SEEN') for x in r.results) else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
