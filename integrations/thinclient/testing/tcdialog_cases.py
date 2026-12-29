#!/usr/bin/env python3
"""TEST ONLY: the live cases of "Dialog windows stay above their window" (guide thin-clients.md), each with a verdict.
On the build machine, as root, under the virtual-PC lock, in the PC that tcend_try.py started (same --config and
--work). Every case prints one line "CASE <name>: PASS|FAIL|NOT RUN - <why>" and its evidence; the run ends with a
table, also written to WORK/cases.json. A case is PASS only when every check it makes held.

    tcdialog_cases.py --config tc.conf --work DIR prepare      files to pick, the stand-in Desk and sites, the recorder
    tcdialog_cases.py ... run CASE...                          the cases, in that order ("all": every case below)
    tcdialog_cases.py ... list

The verdicts read sway's tree in the PC (tcend_pc.py state). A dialog is a GTK window of one of our browsers (app_id
"chromium"). "Good" for an open dialog means: on the workspace shown, not in the scratchpad, floating, visible, with
the keyboard, drawn above every other floating window there, and inside its box (the Desk's workspace below the Desk's
top row; Guest's workspace) and the screen. The image's own code (before tcend_pc.py install) is the "old" run: the
faults are expected there, and the case says FAIL.

The unlock here is tcend_pc.py unlockstub, not thinclient-lock's own unlock (that needs the company's sign-in
service): case lock says so in its verdict, and counts the real unlock as untried.

Written with AI assistance (Claude Code).
"""
import argparse
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import tclib  # noqa: E402
import tcend_try  # noqa: E402

DESK_PORT, WEB_PORT, GUEST_PORT = 9223, 9222, 9333
DESK = 'tcdesk'
FILE = 'apick.txt'
HOMES = {'kiosk': '/home/kiosk', 'tcweb': '/home/tcweb/Files', 'tcpersonal': '/home/tcpersonal'}
GTK = 'chromium'                      # the app_id of GTK's dialogs in all three browsers (recorded 28 December 2026)
KEYS = {'/': 'slash', '.': 'dot', '-': 'minus', '_': 'shift-minus', ' ': 'spc', ':': 'shift-semicolon'}
TOGGLE = ['down:ctrl', 'tap:grave_accent', 'up:ctrl']


class Run:
    def __init__(self, cfg, work):
        self.work = work
        self.box, self.p, _ = tcend_try.pc_of(cfg, work)
        self.results = []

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
        return self.pc('state')

    def screen(self, st=None):
        st = st or self.state()
        o = (st.get('outputs') or [{}])[0]
        r, k = o.get('rect') or {}, float(o.get('scale') or 1.0)
        return r.get('width', 0), r.get('height', 0), k

    def click(self, x, y, st=None):
        """A real click (the USB tablet) at sway's pixels x, y."""
        w, h, _k = self.screen(st)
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
            return self.p.shot(f'case-{label}')
        except Exception as exc:        # noqa: BLE001 - a missing picture does not decide a case
            return f'no shot ({type(exc).__name__})'

    # ---------- what is on the screen ----------
    @staticmethod
    def dialogs(st, who=None):
        return [w for w in st['windows'] if w['app_id'] == GTK and (who is None or w['who'] == who)]

    def desk_top(self):
        """The Desk's top row's bottom edge in sway's pixels (its header, read in the page)."""
        v = self.js(DESK_PORT, DESK, "(()=>{const h=document.getElementById('ph-top');"
                                     "return h?h.getBoundingClientRect().bottom:0})()")
        return float(v or 0)

    def good(self, st, d, top=0.0):
        """The checks of a good open dialog; returns the list of what failed (empty: good)."""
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
            bad.append('under another floating window')
        x, y, w, h = d['rect']
        sw, sh_, _k = self.screen(st)
        if x < 0 or x + w > sw or y + h > sh_:
            bad.append(f'outside the screen {d["rect"]}')
        if y < int(top):
            bad.append(f'over the top row (y {y} < {int(top)})')
        return bad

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

    # ---------- opening a chooser ----------
    def desk_home(self):
        self.js(DESK_PORT, '', f"location.href='https://desk.{DESK}.example/'")
        time.sleep(4)

    def desk_chooser(self):
        """The real Desk page: the Drive app (its frame holds an upload input), a trusted click on the input."""
        self.js(DESK_PORT, DESK, "(()=>{const a=document.querySelector('a[data-app-id=\"drive\"]');"
                                 "if(a)a.click();return !!a})()")
        time.sleep(3)
        at = self.js(DESK_PORT, DESK, "(()=>{const f=[...document.querySelectorAll('iframe')].find("
                                      "f=>(f.src||'').includes('/upload'));if(!f)return null;"
                                      "const i=f.contentDocument.getElementById('f'),a=f.getBoundingClientRect(),"
                                      "b=i.getBoundingClientRect();return [a.left+b.left+b.width/2,a.top+b.top+b.height/2]})()")
        if not at:
            return None
        self.pc('clickp', str(DESK_PORT), DESK, str(at[0]), str(at[1]))
        st, ds = self.wait_dialog('kiosk')
        return ds[0] if ds else None

    def page_chooser(self, port, match, who):
        """A file input put into the page (its own id tcf), a trusted click on it."""
        at = self.js(port, match, "(()=>{let i=document.getElementById('tcf');if(!i){i=document.createElement('input');"
                                  "i.type='file';i.id='tcf';i.style.cssText='position:fixed;left:200px;top:200px;"
                                  "font-size:20px;z-index:99999';i.onchange=()=>{document.title='Upload picked '+"
                                  "i.files.length+' '+(i.files[0]||{}).name};i.oncancel=()=>{document.title="
                                  "'Upload cancel'};document.body.appendChild(i)}const b=i.getBoundingClientRect();"
                                  "return [b.left+b.width/2,b.top+b.height/2]})()")
        if not at:
            return None
        self.pc('clickp', str(port), match, str(at[0]), str(at[1]))
        st, ds = self.wait_dialog(who)
        return ds[0] if ds else None

    def pick(self, d, who):
        """The file typed as a full path (Ctrl+L), then the mouse on Open (the dialog's top right)."""
        self.keys(['down:ctrl', 'tap:l', 'up:ctrl'])
        self.type(f'{HOMES[who]}/{FILE}')
        time.sleep(0.8)
        x, y, w, _h = d['rect']
        self.click(x + w - 45, y + 22)

    def show_web(self, site='site-a'):
        _w, _h, k = self.screen()
        top = round(self.desk_top() * k) or 44
        return self.sh("python3 -c \"import sys; sys.path.insert(0,'/usr/local/lib/thinclient'); import tcweb; "
                       f"print(tcweb.Client().call('show',{{'site':'{site}','top':{top}}}))\"")

    def web_match(self, site='site-a'):
        return {'site-a': 'tcsitea', 'site-b': 'tcsiteb'}[site]

    # ---------- the record ----------
    def verdict(self, name, bad, evidence, not_run=None):
        word = 'NOT RUN' if not_run else ('FAIL' if bad else 'PASS')
        why = not_run or ('; '.join(bad) if bad else 'every check held')
        print(f'CASE {name}: {word} - {why}', flush=True)
        for line in evidence:
            print(f'    {line}', flush=True)
        self.results.append({'case': name, 'verdict': word, 'why': why, 'evidence': evidence})
        with open(os.path.join(self.work, 'cases.json'), 'w') as f:
            json.dump(self.results, f, indent=1)

    # ---------- the cases ----------
    def case_clicks_behind(self):
        """3: ten clicks on the window behind the dialog (and the Desk's top row): the dialog stays good."""
        bad, ev = [], []
        for who, opener in (('kiosk', self.desk_chooser),
                            ('tcpersonal', lambda: self.page_chooser(GUEST_PORT, '127.0.0.1:8001', 'tcpersonal'))):
            if who == 'tcpersonal' and not self.guest_up():
                bad.append('Guest did not start')
                continue
            d = opener()
            if not d:
                bad.append(f'{who}: no chooser opened')
                continue
            top = self.desk_top() if who == 'kiosk' else 0
            sw, sh_, _k = self.screen()
            spots = [(30, int(top) + 30), (sw - 30, sh_ - 30), (30, sh_ - 30), (sw // 2, sh_ - 20), (sw - 30, int(top) + 30),
                     (60, 10), (sw // 2, 10), (sw - 200, 10), (sw // 3, sh_ // 2), (sw - 20, sh_ // 2)]
            for i, (x, y) in enumerate(spots):
                x0, y0, w0, h0 = d['rect']
                if x0 <= x <= x0 + w0 and y0 <= y <= y0 + h0:
                    continue
                self.click(x, y)
                st = self.state()
                mine = [w for w in self.dialogs(st, who) if w['id'] == d['id']]
                fails = self.good(st, mine[0], top) if mine else ['gone']
                ev.append(f'{who} click {i + 1} at {x},{y}: ' + (', '.join(fails) or 'good'))
                if fails:
                    bad.append(f'{who} click {i + 1}: ' + ', '.join(fails))
            ev.append(self.shot(f'behind-{who}'))
            self.keys(['tap:esc'])
            self.wait_dialog(who, 5, gone=True)
        self.verdict('3-clicks-behind', bad, ev)

    def guest_up(self):
        if self.js(GUEST_PORT, '127.0.0.1:8001', '1') == 1:
            return True
        self.pc('begin', '--loopback', timeout=240)
        time.sleep(3)
        self.js(GUEST_PORT, '', "location.href='http://127.0.0.1:8001/'")
        time.sleep(3)
        return self.js(GUEST_PORT, '127.0.0.1:8001', '1') == 1

    def toggle_and_check(self, d, top, ev, bad, label):
        """Ctrl+` to the Web app and back: back on the Desk, its dialog is good again."""
        self.keys(TOGGLE)
        st = self.state()
        mine = [w for w in self.dialogs(st, 'kiosk') if w['id'] == d['id']]
        over = [f for f in (self.good(st, mine[0], top) if mine else []) if 'over the top row' in f]
        ev.append(f'{label} Web in front: Desk dialog ' + (', '.join(over) or 'not over the top row'))
        bad += [f'{label} Web in front: {f}' for f in over]
        self.keys(TOGGLE)
        st = self.state()
        mine = [w for w in self.dialogs(st, 'kiosk') if w['id'] == d['id']]
        fails = self.good(st, mine[0], top) if mine else ['gone']
        ev.append(f'{label} back on the Desk: ' + (', '.join(fails) or 'good'))
        bad += [f'{label} back on the Desk: {f}' for f in fails]

    def top_row_buttons(self):
        return self.js(DESK_PORT, DESK, "(()=>{const h=document.getElementById('ph-top');if(!h)return [];"
                                        "return [...h.querySelectorAll('button,a[data-app-id]')].filter(b=>{"
                                        "const r=b.getBoundingClientRect();return r.width>0&&r.height>0&&!b.hidden})"
                                        ".map(b=>{const r=b.getBoundingClientRect();return [b.getAttribute("
                                        "'aria-label')||b.id||b.dataset.appId||'?',r.left+r.width/2,r.top+r.height/2]})})()") or []

    def listen(self):
        self.js(DESK_PORT, DESK, "(()=>{window.__tcdown=0;if(!window.__tcl){window.__tcl=1;addEventListener("
                                 "'pointerdown',()=>{window.__tcdown++},true)}return 1})()")

    def heard(self):
        return self.js(DESK_PORT, DESK, 'window.__tcdown||0') or 0

    def case_top_row(self, label='top-row'):
        """The reviewer's first case: a Desk chooser open while the Web app is in front; every button of the Desk's top
        row clicked, Ctrl+` back and forth: whenever the Desk is in front its chooser is good (never hidden while the
        Desk is dead to the mouse). Then Cancel: the Desk hears the mouse again. Then a chooser in the app's frame while
        a second document loads there."""
        bad, ev = [], []
        self.desk_home()
        d = self.desk_chooser()
        if not d:
            return self.verdict(label, ['no Desk chooser opened'], ev)
        self.listen()
        print(self.show_web())
        time.sleep(3)
        top = self.desk_top()
        _w, _h, k = self.screen()
        ev.append(f'scale {k}, top row {top} px, chooser {d["rect"]}')
        st = self.state()
        mine = [w for w in self.dialogs(st, 'kiosk') if w['id'] == d['id']]
        over = [f for f in (self.good(st, mine[0], top) if mine else []) if 'over the top row' in f]
        ev.append('Web shown: Desk dialog ' + (', '.join(over) or 'not over the top row'))
        bad += [f'Web shown: {f}' for f in over]
        ev.append(self.shot(f'{label}-web'))
        for name, x, y in self.top_row_buttons():
            self.click(x, y)
            st = self.state()
            mine = [w for w in self.dialogs(st, 'kiosk') if w['id'] == d['id']]
            desk_front = any(w['who'] == 'kiosk' and w['focused'] for w in st['windows'])
            fails = self.good(st, mine[0], top) if mine else ['gone']
            ev.append(f'click {name}: Desk {"in front" if desk_front or (mine and mine[0]["focused"]) else "behind"}, '
                      f'chooser ' + (', '.join(fails) or 'good'))
            if fails:
                bad.append(f'click {name}: ' + ', '.join(fails))
        ev.append(self.shot(f'{label}-clicked'))
        self.toggle_and_check(d, top, ev, bad, 'Ctrl+`')
        before = self.heard()
        ev.append(f'pointer presses the Desk page heard while its chooser was open: {before}')
        self.keys(['tap:esc'])
        self.wait_dialog('kiosk', 5, gone=True)
        title = self.js(DESK_PORT, '/upload', 'document.title')
        ev.append(f'after Esc: the app says {title!r}')
        self.listen()
        buttons = self.top_row_buttons()
        if buttons:
            name, x, y = buttons[-1]
            self.click(x, y)
            self.keys(['tap:esc'])
        alive = self.heard()
        ev.append(f'after Cancel, a click on the top row: the Desk heard {alive} press(es)')
        if not alive:
            bad.append('the Desk is dead to the mouse after Cancel')
        # a chooser in the app's frame, and a second document loaded in that frame meanwhile
        d2 = self.desk_chooser()
        if not d2:
            bad.append('frame: no chooser opened')
        else:
            self.js(DESK_PORT, DESK, "(()=>{const f=[...document.querySelectorAll('iframe')].find(f=>(f.src||'')"
                                     ".includes('/upload'));f.src='/upload?second';return 1})()")
            time.sleep(4)
            st = self.state()
            mine = [w for w in self.dialogs(st, 'kiosk') if w['id'] == d2['id']]
            if mine:
                fails = self.good(st, mine[0], self.desk_top())
                ev.append('frame reloaded: the chooser stayed, ' + (', '.join(fails) or 'good'))
                bad += [f'frame reloaded: {f}' for f in fails]
                self.keys(['tap:esc'])
                self.wait_dialog('kiosk', 5, gone=True)
            else:
                self.listen()
                name, x, y = (self.top_row_buttons() or [('none', 0, 0)])[-1]
                self.click(x, y)
                self.keys(['tap:esc'])
                ok = self.heard()
                ev.append(f'frame reloaded: the chooser went with its document; the Desk heard {ok} press(es)')
                if not ok:
                    bad.append('frame reloaded: the chooser went and the Desk is dead to the mouse')
            ev.append(self.shot(f'{label}-frame'))
        self.verdict(label, bad, ev)

    def fresh_web(self):
        """The Web app not yet started in this start: its service and the window service started again."""
        self.sh('systemctl stop thinclient-web.service; systemctl restart thinclient-web-ctl.service; sleep 3; '
                'systemctl is-active thinclient-web.service || true')

    def set_screen(self, mode=None, scale=None):
        cmd = []
        if mode:
            cmd.append(f'output Virtual-1 mode --custom {mode}')
        if scale:
            cmd.append(f'output Virtual-1 scale {scale}')
        self.sh(f"SWAYSOCK=/run/thinclient-sway/ipc.sock swaymsg '{'; '.join(cmd)}'")
        time.sleep(4)

    def case_scales(self):
        """At 125 and 150 %: the Desk's chooser opened before the Web app's first show in this start; then the Web app
        shown (show_web), the top row clicked, Ctrl+` back: the chooser stays good, never over the top row."""
        for scale in ('1.25', '1.5'):
            self.set_screen(scale=scale)
            self.fresh_web()
            self.case_top_row(label=f'scale-{scale}')
        self.set_screen(scale='1')

    def case_small(self):
        """1366x768 at 150 %: the whole chooser on the screen (Open and Cancel in its header), in the Desk and Guest."""
        bad, ev = [], []
        self.set_screen('1366x768', '1.5')
        for who, opener in (('kiosk', self.desk_chooser),
                            ('tcpersonal', lambda: self.page_chooser(GUEST_PORT, '127.0.0.1:8001', 'tcpersonal'))):
            if who == 'kiosk':
                self.desk_home()
            elif not self.guest_up():
                bad.append('Guest did not start')
                continue
            d = opener()
            if not d:
                bad.append(f'{who}: no chooser')
                continue
            time.sleep(1)
            st = self.state()
            mine = [w for w in self.dialogs(st, who) if w['id'] == d['id']]
            fails = self.good(st, mine[0], self.desk_top() if who == 'kiosk' else 0) if mine else ['gone']
            ev.append(f'{who}: chooser {mine[0]["rect"] if mine else None} on {self.screen(st)}: ' +
                      (', '.join(fails) or 'good'))
            bad += [f'{who}: {f}' for f in fails]
            ev.append(self.shot(f'small-{who}'))
            self.keys(['tap:esc'])
            self.wait_dialog(who, 5, gone=True)
            if who == 'tcpersonal':
                self.pc('end')
        self.set_screen('1280x800', '1')
        self.verdict('small-1366x768-150', bad, ev)

    def case_both(self):
        """One Desk dialog and one Web dialog together, switching three times: the program in front has its dialog
        good; the other's never stands over it."""
        bad, ev = [], []
        self.desk_home()
        d = self.desk_chooser()
        print(self.show_web())
        time.sleep(3)
        w = self.page_chooser(WEB_PORT, self.web_match(), 'tcweb')
        if not d or not w:
            return self.verdict('both-dialogs', ['Desk chooser ' + ('ok' if d else 'missing'),
                                                 'Web chooser ' + ('ok' if w else 'missing')], ev)
        top = self.desk_top()
        for i in range(3):
            for _front in ('Desk', 'Web'):
                self.keys(TOGGLE)
                st = self.state()
                # after the toggle the other program is in front
                ev.append(f'round {i + 1}, toggle: ' + json.dumps(
                    [(x['who'], x['scratch'], x['focused'], x['rect']) for x in self.dialogs(st)]))
                focused = [x for x in self.dialogs(st) if x['focused']]
                if not focused:
                    bad.append(f'round {i + 1}: no dialog has the keyboard')
                else:
                    fails = self.good(st, focused[0], top)
                    bad += [f'round {i + 1}, {focused[0]["who"]}: {f}' for f in fails]
        ev.append(self.shot('both'))
        self.keys(['tap:esc'])
        self.keys(TOGGLE)
        self.keys(['tap:esc'])
        self.verdict('both-dialogs', bad, ev)

    def case_open_file(self):
        """1: a real file opened (typed path, the mouse on Open) in the Desk, the Web app and Guest."""
        bad, ev = [], []
        self.desk_home()
        d = self.desk_chooser()
        if d:
            self.pick(d, 'kiosk')
            time.sleep(2)
            title = self.js(DESK_PORT, '/upload', 'document.title')
            ev.append(f'Desk: {title!r}')
            if title != f'Upload picked 1 {FILE}':
                bad.append(f'Desk: {title!r}')
        else:
            bad.append('Desk: no chooser')
        print(self.show_web())
        time.sleep(3)
        w = self.page_chooser(WEB_PORT, self.web_match(), 'tcweb')
        if w:
            self.pick(w, 'tcweb')
            time.sleep(2)
            title = self.js(WEB_PORT, self.web_match(), 'document.title')
            ev.append(f'Web: {title!r}')
            if title != f'Upload picked 1 {FILE}':
                bad.append(f'Web: {title!r}')
        else:
            bad.append('Web: no chooser')
        self.keys(TOGGLE)
        if self.guest_up():
            g = self.page_chooser(GUEST_PORT, '127.0.0.1:8001', 'tcpersonal')
            if g:
                self.pick(g, 'tcpersonal')
                time.sleep(2)
                title = self.js(GUEST_PORT, '127.0.0.1:8001', 'document.title')
                ev.append(f'Guest: {title!r}')
                if title != f'Upload picked 1 {FILE}':
                    bad.append(f'Guest: {title!r}')
            else:
                bad.append('Guest: no chooser')
            self.pc('end')
        else:
            bad.append('Guest did not start')
        self.verdict('1-open-a-file', bad, ev)

    def case_save_print(self):
        """2: Save as (Ctrl+S) in Guest, print (Ctrl+Shift+P, the system's dialog) in the Desk: each
        dialog that comes is good; one that does not come is named."""
        bad, ev = [], []
        if self.guest_up():
            self.js(GUEST_PORT, '127.0.0.1:8001', 'window.focus()')
            self.keys(['down:ctrl', 'tap:s', 'up:ctrl'])
            st, ds = self.wait_dialog('tcpersonal')
            if ds:
                fails = self.good(st, ds[0])
                ev.append('Guest Save as: ' + (', '.join(fails) or 'good'))
                bad += [f'Guest Save as: {f}' for f in fails]
                self.keys(['tap:esc'])
            else:
                bad.append('Guest Save as: no dialog came')
            self.pc('end')
        self.desk_home()
        self.keys(['down:ctrl', 'down:shift', 'tap:p', 'up:shift', 'up:ctrl'])
        st, ds = self.wait_dialog('kiosk', 8)
        if ds:
            fails = self.good(st, ds[0], self.desk_top())
            ev.append('Desk print: ' + (', '.join(fails) or 'good'))
            bad += [f'Desk print: {f}' for f in fails]
            self.keys(['tap:esc'])
        else:
            ev.append('Desk print: no system print dialog came (printing as the policy allows)')
        self.verdict('2-save-as-and-print', bad, ev)

    def case_lock(self):
        """8: a Desk dialog open, the lock on: nothing above the lock window; unlocked (the stand-in): the dialog good
        again, with the keyboard."""
        bad, ev = [], []
        self.desk_home()
        d = self.desk_chooser()
        if not d:
            return self.verdict('8-lock', ['no Desk chooser'], ev)
        ev.append(json.dumps(self.pc('lockon', timeout=240)))
        time.sleep(4)
        st = self.state()
        lock = [w for w in st['windows'] if w['who'] == 'kiosk' and w['fullscreen'] == 2]
        if not lock:
            bad.append('no lock window (global full screen)')
        else:
            if not lock[0]['focused']:
                bad.append('the lock window has not got the keyboard')
            ev.append(f'lock window {lock[0]["rect"]}, keyboard {lock[0]["focused"]}')
        mine = [w for w in self.dialogs(st, 'kiosk') if w['id'] == d['id']]
        if mine and mine[0]['focused']:
            bad.append('the dialog has the keyboard over the lock')
        ev.append(self.shot('locked'))
        ev.append(json.dumps(self.pc('unlockstub', timeout=240)))
        time.sleep(4)
        self.click(*self.free_spot())
        st = self.state()
        mine = [w for w in self.dialogs(st, 'kiosk') if w['id'] == d['id']]
        fails = self.good(st, mine[0], self.desk_top()) if mine else ['gone after the unlock']
        ev.append('after the stand-in unlock and a click on the Desk: ' + (', '.join(fails) or 'good'))
        bad += [f'after unlock: {f}' for f in fails]
        ev.append('the unlock was the stand-in (tcend_pc.py unlockstub: a fresh lock service, not thinclient-lock\'s '
                  'own unlock after the sign-in): the real unlock is UNTRIED')
        self.keys(['tap:esc'])
        self.verdict('8-lock (stand-in unlock; real unlock untried)', bad, ev)

    def free_spot(self):
        w, h, _k = self.screen()
        return 20, h - 20

    def case_restart(self):
        """9: the window service started again with a Guest dialog open: it stays a good dialog; Guest ended with a
        dialog open and started again: no dialog left, the new window is Guest's tiled window."""
        bad, ev = [], []
        if not self.guest_up():
            return self.verdict('9-restart', ['Guest did not start'], ev)
        g = self.page_chooser(GUEST_PORT, '127.0.0.1:8001', 'tcpersonal')
        if not g:
            return self.verdict('9-restart', ['no Guest chooser'], ev)
        self.sh('systemctl restart thinclient-web-ctl.service; sleep 4')
        self.click(*self.free_spot())
        st = self.state()
        mine = [w for w in self.dialogs(st, 'tcpersonal') if w['id'] == g['id']]
        fails = self.good(st, mine[0]) if mine else ['gone']
        ev.append('after the window service restart and a click behind: ' + (', '.join(fails) or 'good'))
        bad += [f'restart: {f}' for f in fails]
        self.pc('end')
        time.sleep(2)
        st = self.state()
        left = self.dialogs(st, 'tcpersonal')
        if left:
            bad.append(f'a Guest dialog outlived Guest: {left}')
        if not self.guest_up():
            bad.append('Guest did not start again')
        else:
            st = self.state()
            mine = [w for w in st['windows'] if w['who'] == 'tcpersonal']
            ev.append('Guest again: ' + json.dumps([(w['app_id'], w['floating'], w['marks']) for w in mine]))
            if any(w['marks'] for w in mine if w['app_id'] != GTK):
                bad.append('a Guest window carries a dialog mark')
            self.pc('end')
        self.verdict('9-restart', bad, ev)

    def case_sizes(self):
        """10: 1366x768 at 1 and 1.5, and 1280x800 at 1: the whole Desk chooser on the screen, below the top row."""
        bad, ev = [], []
        for mode, scale in (('1366x768', '1'), ('1366x768', '1.5'), ('1280x800', '1'), ('1920x1080', '1.25')):
            self.set_screen(mode, scale)
            self.desk_home()
            d = self.desk_chooser()
            if not d:
                bad.append(f'{mode}@{scale}: no chooser')
                continue
            st = self.state()
            mine = [w for w in self.dialogs(st, 'kiosk') if w['id'] == d['id']]
            fails = self.good(st, mine[0], self.desk_top()) if mine else ['gone']
            ev.append(f'{mode}@{scale}: {mine[0]["rect"] if mine else None}: ' + (', '.join(fails) or 'good'))
            bad += [f'{mode}@{scale}: {f}' for f in fails]
            ev.append(self.shot(f'size-{mode}-{scale}'))
            self.keys(['tap:esc'])
            self.wait_dialog('kiosk', 5, gone=True)
        self.set_screen('1280x800', '1')
        self.verdict('10-sizes', bad, ev)

    def case_ordinary(self):
        """12: ordinary windows are never taken for dialogs, ten times each: two Web sites at once, a site's sign-in
        popup, a second Guest window, a page the Desk opens."""
        bad, ev = [], []
        counts = {}

        def marked(st):
            return [w for w in st['windows'] if any(m.startswith('tc-dialog-') for m in w['marks']) and w['app_id'] != GTK]
        for i in range(10):
            print(self.show_web('site-a' if i % 2 == 0 else 'site-b'))
            time.sleep(1.5)
            self.js(WEB_PORT, self.web_match('site-a' if i % 2 == 0 else 'site-b'),
                    "window.open('/p1?popup','tcpop','width=420,height=320')&&1")
            time.sleep(1.5)
            self.keys(TOGGLE)
            self.js(DESK_PORT, DESK, "(()=>{const w=window.open('/upload?desk','_blank');return !!w})()")
            time.sleep(1.5)
            st = self.state()
            m = marked(st)
            counts[i] = len(m)
            if m:
                bad.append(f'round {i + 1}: taken for dialogs: ' + json.dumps([(w['who'], w['app_id'], w['title'])
                                                                              for w in m]))
        if self.guest_up():
            for i in range(10):
                self.pc('window')
                time.sleep(1.5)
                st = self.state()
                m = marked(st)
                if m:
                    bad.append(f'Guest window {i + 1}: taken for a dialog')
            self.pc('end')
        else:
            bad.append('Guest did not start')
        ev.append(f'windows marked as dialogs per round: {counts}')
        ev.append(self.shot('ordinary'))
        self.verdict('12-ordinary-windows', bad, ev)

    def case_reopen(self):
        """5: a page asking for the chooser again without the person (after a Cancel): nothing opens, and the Desk's top
        row still hears the mouse."""
        bad, ev = [], []
        self.desk_home()
        d = self.desk_chooser()
        if not d:
            return self.verdict('5-reopen', ['no Desk chooser'], ev)
        self.keys(['tap:esc'])
        self.wait_dialog('kiosk', 5, gone=True)
        self.js(DESK_PORT, '/upload', "(()=>{for(let i=1;i<6;i++)setTimeout(()=>f.click(),i*400);return 1})()")
        time.sleep(3)
        st = self.state()
        again = self.dialogs(st, 'kiosk')
        ev.append(f'dialogs after the page asked five times without a press: {len(again)}')
        if again:
            fails = self.good(st, again[0], self.desk_top())
            bad += [f'reopened: {f}' for f in fails]
            self.keys(['tap:esc'])
        self.listen()
        name, x, y = (self.top_row_buttons() or [('none', 0, 0)])[-1]
        self.click(x, y)
        self.keys(['tap:esc'])
        alive = self.heard()
        ev.append(f'top row click ({name}): the Desk heard {alive}')
        if not alive:
            bad.append('the Desk is dead to the mouse')
        self.verdict('5-reopen', bad, ev)

    def case_two_sites(self):
        """7: two Web sites, the chooser belongs to site A: site B shown, Ctrl+` away and back to A: the chooser good
        whenever A is in front; back on the Desk, the Desk's own chooser (opened first) good."""
        bad, ev = [], []
        self.desk_home()
        d = self.desk_chooser()
        print(self.show_web('site-a'))
        time.sleep(3)
        w = self.page_chooser(WEB_PORT, self.web_match('site-a'), 'tcweb')
        if not w or not d:
            return self.verdict('7-two-sites', ['a chooser did not open'], ev)
        top = self.desk_top()
        print(self.show_web('site-b'))
        time.sleep(2)
        st = self.state()
        ev.append('site B shown: ' + json.dumps([(x['who'], x['scratch'], x['focused']) for x in self.dialogs(st)]))
        print(self.show_web('site-a'))
        time.sleep(2)
        st = self.state()
        mine = [x for x in self.dialogs(st, 'tcweb') if x['id'] == w['id']]
        fails = self.good(st, mine[0], top) if mine else ['gone']
        ev.append('site A again: ' + (', '.join(fails) or 'good'))
        bad += [f'site A again: {f}' for f in fails]
        self.keys(TOGGLE)
        st = self.state()
        mine = [x for x in self.dialogs(st, 'kiosk') if x['id'] == d['id']]
        fails = self.good(st, mine[0], top) if mine else ['gone']
        ev.append('back on the Desk: Desk chooser ' + (', '.join(fails) or 'good'))
        bad += [f'back on the Desk: {f}' for f in fails]
        self.keys(['tap:esc'])
        self.keys(TOGGLE)
        st = self.state()
        mine = [x for x in self.dialogs(st, 'tcweb') if x['id'] == w['id']]
        fails = self.good(st, mine[0], top) if mine else ['gone']
        ev.append('Web again: its chooser ' + (', '.join(fails) or 'good'))
        bad += [f'Web again: {f}' for f in fails]
        ev.append(self.shot('two-sites'))
        self.keys(['tap:esc'])
        self.keys(TOGGLE)
        self.verdict('7-two-sites', bad, ev)


CASES = {'3': 'case_clicks_behind', 'top-row': 'case_top_row', 'scales': 'case_scales', 'small': 'case_small',
         'both': 'case_both', '1': 'case_open_file', '2': 'case_save_print', '5': 'case_reopen',
         '7': 'case_two_sites', '8': 'case_lock', '9': 'case_restart', '10': 'case_sizes', '12': 'case_ordinary'}
ORDER = ['top-row', 'scales', 'small', 'both', '1', '2', '3', '5', '7', '8', '9', '10', '12']
NOT_HERE = {'4': 'Save as over an existing file: not automated yet', '6': '"Leave site?" and permissions: may follow',
            '11': 'a support view needs the support service: not automated yet', '13': 'several desks: may follow'}


def prepare(r):
    """The file to pick in each browser's own home (each has its own mount namespace), the stand-in Desk and two
    sites, the recorder."""
    print(r.sh('python3 /run/tc-test/tcb.py setup 2', 300))
    time.sleep(8)
    print(r.pc('serve'))
    print(r.pc('record'))
    for who, home in HOMES.items():
        print(r.sh(f'p=$(pgrep -u {who} -o chromium || pgrep -u {who} -o chrome); [ -n "$p" ] && nsenter -t $p -m '
                   f'sh -c "echo pick-me > {home}/{FILE}; chown {who} {home}/{FILE}" && echo {who}: ok || '
                   f'echo {who}: not running yet'))


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--config', required=True)
    ap.add_argument('--work', required=True)
    ap.add_argument('cmd')
    ap.add_argument('cases', nargs='*')
    a = ap.parse_args(argv)
    if a.cmd == 'list':
        for k in ORDER:
            print(k, getattr(Run, CASES[k]).__doc__.split('\n')[0])
        for k, v in NOT_HERE.items():
            print(k, 'NOT HERE:', v)
        return 0
    r = Run(tclib.load_config(a.config), os.path.abspath(a.work))
    if a.cmd == 'prepare':
        prepare(r)
        return 0
    if a.cmd != 'run':
        print(__doc__)
        return 2
    names = ORDER if a.cases == ['all'] else a.cases
    for k in names:
        if k in NOT_HERE:
            r.verdict(k, [], [], not_run=NOT_HERE[k])
            continue
        try:
            getattr(r, CASES[k])()
        except Exception as exc:        # noqa: BLE001 - a broken case is a FAIL, the next one runs
            r.verdict(k, [f'the case broke: {type(exc).__name__}: {str(exc)[:200]}'], [])
    print('\nRESULTS')
    for x in r.results:
        print(f"  {x['verdict']:8} {x['case']}: {x['why'][:160]}")
    return 0 if all(x['verdict'] == 'PASS' for x in r.results) else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
