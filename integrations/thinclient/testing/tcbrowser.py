#!/usr/bin/env python3
"""The browser case of the thin-client round (owner, 28 December 2026: "build" for the seven points and picture B):
the Web app's window, now called "Browser", on one virtual PC, one start, one result line per point.

The round has no Desk and no outside sites, so the case brings a stand-in for both, in the started PC's memory only
(tcbrowser_pc.py: an HTTPS server on 127.0.0.1 with a throwaway certificate made here for this run, the test settings
through the image's own tcsettings, Chromium's DevTools port opened in both browsers). The stand-in Desk page cannot
play the Desk's own half (its popups, its "Browser" button, its switching): where a point needs it, the case checks
the thin client's side only and says "needs the Desk page" in the line. The sites' pages record every key and click
they get; a key typed into a site at the start proves the recording works before any "the site got nothing" counts.
The stand-in Desk greets the thin client as the Desk does, saying it takes the keys of 28 December 2026 ("keys-1228"),
and records the words the thin client posts to it (app-next, ctrl-up, the arrows, enter, cancel).

Result lines (case "browser"; about 7 minutes in all, one virtual PC with 3 GB):
  browser setup            the stand-in is up: settings, certificate, both DevTools ports, the strip (~150 s with
                           the start)
  browser name             no heading above the tiles, the old name "Web" nowhere in the strip (~10 s)
  browser buttons          Back, Forward, Reload in the active tab, titles exact; greyed out with nowhere to go;
                           Back and Forward work; "Reload" stays its title right after a click (~40 s)
  browser narrow           eight tabs: only the active tab shows the three, every tab keeps its x (~30 s)
  browser ctrl-tab         the Browser's own tabs popup (tc/next-1226-keys): a quick press opens the tab used before;
                           held, the popup shows the administrator's names, Down and Enter open the marked tab, Esc
                           changes nothing, letting go opens the marked one; the site gets no key (~45 s)
  browser ctrl-backquote   Ctrl+` in a site: the site gets no key, the Desk hears app-next and then one ctrl-up, and
                           the Browser stays on the screen (the Desk names over-1228) (~10 s)
  browser alt-space        Alt+Space in a site: the Desk hears "commands", the site gets no key, the Browser stays
                           (~10 s)
  browser alt-home         Alt+Home in a site: the Desk hears "home", the site gets no key, the thin client does not
                           hide the Browser itself; after the Desk's POST /web/hide it is hidden (~15 s)
  browser alt-backquote    Alt+` in a site: the Desk hears "home" as for Alt+Home, the site gets no key (~5 s)
  browser over             a Desk popup over the Browser (over-1228, guide section 7): the ask answered ok; the
                           popup's window opens although window.open comes after the answer, not from a key press;
                           it floats at its box with the keyboard; the Browser keeps its place; a key goes to the
                           popup, none to the site (~15 s)
  browser over click-outside   a click on the website closes the popup's window and reaches no site (~5 s)
  browser over end         the Desk closes its popup window: gone, the website has the keyboard again (~10 s)
  browser ctrl-up          in the Desk window: Ctrl+` held, the arrows come to the Desk as words, one ctrl-up when
                           Ctrl is let go; the same once after Ctrl+Tab (~10 s)
  browser mark             the name over the Browser as picture B: no mail address, strength 1, the tile's size
                           from the agreed numbers (~5 s)
  browser desk-tabs WHERE  P369: with the Desk naming "tab-keys-1228", Ctrl+Tab / Ctrl+Shift+Tab pressed with the
                           keyboard in the Desk page, another site's frame, a sandboxed text frame (a mail's text) or
                           a sandboxed frame of the Desk's own address: the Desk hears tab-next / tab-previous once per
                           press (quick and held), the words and one ctrl-up after; no page gets the key (~60 s)
  browser desk-tabs old-desk   a Desk page without "tab-keys-1228": Ctrl+Tab reaches the page as before (~10 s)
  browser desk-real CASE   only when our real Desk page was rendered into this folder (desk-real.html, tcend_try.py
                           render): the kiosk opens it in place of the stand-in, and on its Home tabs: a quick Ctrl+Tab
                           switches to the other tab and back again with no popup left open ("quick"); Ctrl+Tab pressed
                           in the Desk and let go in the Browser: the popup is gone 5 seconds later ("away"); with a
                           Desk dialog open Ctrl+Tab does nothing ("dialog") (~60 s)
  browser app-keys APP     the apps' own keys (29 December 2026, the texts wait for the owner's yes): Mail (C, R, A,
                           Delete, /, Ctrl+Enter), Chat (Ctrl+K, Alt+Up, Alt+Down, Ctrl+Shift+U, Up, Ctrl+D, M) and Drive
                           (Ctrl+A, Ctrl+C, Ctrl+X, Ctrl+V, Space), pressed with the keyboard in another site's frame
                           in the Desk window: each reaches the page with its modifiers, no kiosk script takes it or
                           stops its default (~40 s)
  browser app-keys browser F5 and Ctrl+R in the Browser reload the page (in the Desk window they do nothing, by design:
                           no-reload.js) (~20 s)
  browser crash WINDOW HOW the keys after a crashed renderer (29 December 2026, from the Windows client: no key worked
                           there until a click): a site's renderer in the Browser, or another site's frame in the
                           Desk window, crashes while it has the keyboard; then Ctrl+` and one more key (the Browser:
                           Alt+Home; the Desk: Alt+Space) with no click ("no-click"), and again after a click on the
                           window ("click"): the Desk must hear them. A report: nothing is fixed by it (~60 s)
  browser key WINDOW KEY   in the Desk window and in the Browser: Ctrl+F shows the find bar and Esc closes it,
                           Ctrl+plus, Ctrl+0, Ctrl+minus zoom, Ctrl+P (the Browser: nothing; the Desk: the print
                           preview or a print job, as the policy says) (~100 s for all ten)

The constants marked ADJUST are written against the agreed behaviour; the branches that build it may name things
differently, and then only the constant changes. Written with AI assistance (Claude Code).
"""
import base64
import io
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import time

import tclib
from tclib import FAIL, LOOK, PASS

HERE = os.path.dirname(os.path.abspath(__file__))
PC_HELPER = os.path.join(HERE, 'tcbrowser_pc.py')
IN_PC = '/run/tc-test'
TCB = f'python3 {IN_PC}/tcb.py'
WEB_CTL = '/usr/local/sbin/thinclient-web-ctl'
MEMORY_MB = 3072            # two Chromiums (the kiosk and the Browser) with software drawing
CHUNK = 2000                # characters per line typed into the test shell
WEB_PORT, KIOSK_PORT = 9222, 9223
STRIP = 'tabs.html'         # the strip's page (P257)
DESK_TOP = 48               # the Desk bar's height the stand-in tells the Web app (screen pixels)

# ---------------------------------------------------------------------------------------------------- ADJUST
OLD_LABEL = 'Web'                                   # ADJUST: the old name, read nowhere in the strip any more
NAV_TITLES = ('Back', 'Forward', 'Reload')          # the agreed titles (ui-build-28dec.md B); exact
SEL_TAB = '#tabs [role=tab]'                        # ADJUST: a site's tab in the strip (tabs.js today)
SEL_CLOSE = '.close'                                # ADJUST: a tab's x (tabs.js today)
NARROW_SITES = 8                                    # ADJUST: tabs enough to make them narrow on the round's screen
# A Desk popup over the Browser (docs/guides/thin-clients.md section 7; tcabove.py): the stand-in Desk names
# "over-1228", so Ctrl+` in the Browser tells the Desk app-next and the Browser stays on the screen (no flip).
EXPECT_NO_FLIP = True
OVER_BOX = {'x': 300, 'y': 300, 'width': 360, 'height': 180}   # the stand-in popup's box, CSS pixels of the Desk page
OVER_SLACK = 30             # screen pixels the popup's window may sit off its box (tcwindow's OVER_MIN is 20)
# ADJUST: the words for Alt+Space and Alt+Home in the Browser (the keys helper is adding them, 28 December 2026)
COMMANDS_WORD, HOME_WORD = 'commands', 'home'
# The Desk's words of 28 December 2026 (consent-extension/desk-link.js CTRL_WORDS) and the two above
DESK_WORDS = ('app-next', 'ctrl-up', 'left', 'right', 'up', 'down', 'enter', 'cancel', COMMANDS_WORD, HOME_WORD)
# The tabs popup's quick press (web-extension/tabswitch.js TABS_QUICK_MS 150): held longer than this, the popup shows
HELD_S = 1.2
MARK_KEEPS_MAIL = True                              # the name as the ERP sends it, bracketed mail address kept (owner, 28 Dec)
MARK_STRENGTH = 1                                   # picture B: starting strength 1 (opacity 0.07)
MARK_OPACITY_1 = 0.07
# Ctrl+F's find bar is Chromium's own, outside the page, and the screen reading never read its small grey "1/1"
# (round 20261224-83990ca: FAIL while the shot showed the bar, the word and "1/1"). Read through the page instead: the
# open bar holds the keyboard (the page gets none of the word's keys), and Esc gives the keyboard back with the found
# word selected (Chromium keeps the active match as the selection; the round's find2 shots show it). The page is read
# only before Ctrl+F and after Esc: a DevTools reading while the bar is open makes Chromium drop that selection (round
# 20261224-39b87bb: "after Esc the page's selection is ''"; the same PC with no reading in between: the word selected).
FIND_STATE = '({focus: document.hasFocus(), sel: String(getSelection() || "")})'
FIND_CLEAR = 'getSelection().removeAllRanges(); document.hasFocus()'
PRINT_PREVIEW = r'Destination|Save as PDF|Print preview|Pages per sheet'

NEEDS_DESK = 'needs the Desk page'
TAB_KEYS = 'tab-keys-1228'          # P369: the Desk's hello word for Ctrl+Tab -> tab-next / tab-previous
TAB_KEYS_FILE = '/usr/share/thinclient/consent-extension/desk-link.js'   # the image has it when this file names it
# The frames the Desk tab part lays into the Desk stand-in, by where the keyboard is: another site's page, a mail's text
# (a sandboxed frame without scripts, its text editable) and a frame of the Desk's own address, sandboxed but same-origin.
DESK_FRAMES = '''(() => {
  document.querySelectorAll('.tcf').forEach((f) => f.remove());
  const mk = (id, sandbox, attrs) => { const f = document.createElement('iframe'); f.className = 'tcf'; f.id = id;
    if (sandbox !== null) f.setAttribute('sandbox', sandbox); Object.assign(f, attrs);
    f.style.cssText = 'display:block;width:480px;height:120px;margin:6px 40px;border:1px solid #888'; document.body.append(f); };
  const text = '<p contenteditable style="font:18px sans-serif;min-height:80px;margin:4px">mail text</p>';
  mk('site', null, {src: %(site)s});
  mk('mail', '', {srcdoc: text});
  mk('own', 'allow-same-origin', {srcdoc: text});
  return true; })()'''
# The apps' own keys (29 December 2026; their texts in the Desk's Shortcuts box wait for the owner's yes): app, label,
# QEMU steps, and what the page must see (KeyboardEvent.code, ctrl, alt, shift).
APP_KEYS = (
    ('mail', 'C', ['tap:c'], ('KeyC', False, False, False)),
    ('mail', 'R', ['tap:r'], ('KeyR', False, False, False)),
    ('mail', 'A', ['tap:a'], ('KeyA', False, False, False)),
    ('mail', 'Delete', ['tap:delete'], ('Delete', False, False, False)),
    ('mail', '/', ['tap:slash'], ('Slash', False, False, False)),
    ('mail', 'Ctrl+Enter', ['down:ctrl', 'tap:ret', 'up:ctrl'], ('Enter', True, False, False)),
    ('chat', 'Ctrl+K', ['down:ctrl', 'tap:k', 'up:ctrl'], ('KeyK', True, False, False)),
    ('chat', 'Alt+Up', ['down:alt', 'tap:up', 'up:alt'], ('ArrowUp', False, True, False)),
    ('chat', 'Alt+Down', ['down:alt', 'tap:down', 'up:alt'], ('ArrowDown', False, True, False)),
    ('chat', 'Ctrl+Shift+U', ['down:ctrl', 'down:shift', 'tap:u', 'up:shift', 'up:ctrl'], ('KeyU', True, False, True)),
    ('chat', 'Up', ['tap:up'], ('ArrowUp', False, False, False)),
    ('chat', 'Ctrl+D', ['down:ctrl', 'tap:d', 'up:ctrl'], ('KeyD', True, False, False)),
    ('chat', 'M', ['tap:m'], ('KeyM', False, False, False)),     # the microphone in a call, by Chat's source
    ('drive', 'Ctrl+A', ['down:ctrl', 'tap:a', 'up:ctrl'], ('KeyA', True, False, False)),
    ('drive', 'Ctrl+C', ['down:ctrl', 'tap:c', 'up:ctrl'], ('KeyC', True, False, False)),
    ('drive', 'Ctrl+X', ['down:ctrl', 'tap:x', 'up:ctrl'], ('KeyX', True, False, False)),
    ('drive', 'Ctrl+V', ['down:ctrl', 'tap:v', 'up:ctrl'], ('KeyV', True, False, False)),
    ('drive', 'Space', ['tap:spc'], ('Space', False, False, False)),
)
RELOAD_KEYS = (('F5', ['tap:f5']), ('Ctrl+R', ['down:ctrl', 'tap:r', 'up:ctrl']))
PENDING_YES = "counts after the owner's yes to the texts"
# A text field laid into the Desk page: while somebody types, Mail's letters are text and Drive's Ctrl+C/X/V edit it.
TYPE_FIELD = '''(() => { document.getElementById('tcin')?.remove(); const i = document.createElement('input');
  i.id = 'tcin'; i.style.cssText = 'position:fixed;left:200px;top:420px;width:400px;font:20px sans-serif;z-index:9';
  document.body.append(i); const r = i.getBoundingClientRect(); return {x: r.left + 40, y: r.top + r.height / 2}; })()'''
FIELD_VALUE = "document.getElementById('tcin') ? document.getElementById('tcin').value : null"
SELECT_ALL = "(() => { const i = document.getElementById('tcin'); i.focus(); i.select(); return i.value; })()"
CURSOR_END = "(() => { const i = document.getElementById('tcin'); i.focus(); const n = i.value.length; i.setSelectionRange(n, n); return n; })()"


def app_key_verdict(evs, want):
    """'reached', 'stopped' (a script before the page called preventDefault) or 'missing', for the site's key events
    of one press."""
    code, ctrl, alt, shift = want
    hits = [e for e in evs if e.get('kind') == 'key' and e.get('code') == code and bool(e.get('ctrl')) == ctrl and
            bool(e.get('alt')) == alt and bool(e.get('shift')) == shift]
    if not hits:
        return 'missing'
    return 'stopped' if any(e.get('dp') for e in hits) else 'reached'


# Our real Desk page (desk-real.html beside this file, rendered by tcend_try.py render): pushed under another name, laid
# in place (the stand-in then serves it as the Desk, tcbrowser_pc.py DESK_REAL) only during the desk-real part.
DESK_REAL_HERE = os.path.join(HERE, 'desk-real.html')
DESK_REAL_STATE = '''(() => { const v = document.getElementById('ph-homeview'), b = document.getElementById('ph-tabswitch');
  return {tab: v ? v.dataset.tab || '' : null, popup: !!b && !b.hidden,
          dialog: [...document.querySelectorAll('dialog[open]')].map((d) => d.id)}; })()'''
# Why the Home tabs did not come: which of the page's parts exist (its script stops at the first error).
DESK_REAL_PROBE = '''(() => ({deskTabs: typeof deskTabs, homeTabs: typeof homeTabs, root: document.documentElement.className,
  homeview: !!document.getElementById('ph-homeview'), tab: (document.getElementById('ph-homeview') || {dataset: {}}).dataset.tab,
  ready: document.readyState, url: location.href}))()'''
FRAME_AT = '''(() => { const f = document.getElementById(%s); if (!f) return null; const r = f.getBoundingClientRect();
  return {x: r.left + 60, y: r.top + 40}; })()'''


# ---------------------------------------------------------------------------------------------------- plumbing
def last_json(text):
    """The last line of a command's output that ends in a JSON object (the helper prints one per command). The object
    may follow other text on its line: the test shell's "> " prompts for a command spanning lines came before it
    (round 20261224-83990ca: "no-answer" for every multi-line expression, so 0 tabs and no active tab)."""
    dec = json.JSONDecoder()
    for line in reversed((text or '').splitlines()):
        line = line.rstrip()
        start = line.find('{')
        while start != -1:
            try:
                obj, end = dec.raw_decode(line, start)
            except ValueError:
                obj, end = None, -1
            if isinstance(obj, dict) and end == len(line):
                return obj
            start = line.find('{', start + 1)
    return {'error': 'no-answer', 'text': (text or '')[-200:]}


def q(text):
    """One shell word."""
    return "'" + str(text).replace("'", "'\\''") + "'"


def pcj(p, *args, timeout=60):
    return last_json(p.sh(TCB + ' ' + ' '.join(q(a) for a in args), timeout))


def ctl(p, verb, args=None):
    return last_json(p.sh(f'{WEB_CTL} call {verb}' + (f' {q(json.dumps(args))}' if args is not None else ''), 60))


def js(p, port, match, expr):
    """A JavaScript expression's value in a page of a browser (DevTools); raises when the page is not there."""
    r = pcj(p, 'eval', port, match, expr)
    if 'error' in r:
        raise RuntimeError(f"page {match!r} on {port}: {r.get('error')} {r.get('text', '')}".strip())
    return r.get('value')


WAIT_ERROR = {}             # the last reading error of wait_js per page match, said in a result with no value


def wait_js(p, port, match, expr, ok, deadline, every=2.0):
    """The expression again until ok(value); the last value (or None). A reading that failed every time leaves its
    error in WAIT_ERROR[match] (round 20261224-83990ca: "0 tabs" hid the reading's "no-answer")."""
    last = [None]
    WAIT_ERROR.pop(match, None)

    def check():
        try:
            last[0] = js(p, port, match, expr)
        except RuntimeError as exc:
            WAIT_ERROR[match] = tclib.one_line(str(exc))[:160]
            return False
        WAIT_ERROR.pop(match, None)
        return ok(last[0])
    tclib.wait_for(check, deadline * p.factor, every)
    return last[0]


def bundle(cert_dir):
    """The helper and the throwaway certificate as one base64 text (tar.gz)."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode='w:gz') as tar:
        tar.add(PC_HELPER, 'tcb.py')
        tar.add(os.path.join(cert_dir, 'cert.pem'), 'cert.pem')
        tar.add(os.path.join(cert_dir, 'key.pem'), 'key.pem')
        if os.path.exists(DESK_REAL_HERE):
            tar.add(DESK_REAL_HERE, 'desk-real-page.html')
    return base64.b64encode(buf.getvalue()).decode()


def make_cert(folder, names):
    """A throwaway self-signed certificate for the stand-in's names (made per run, deleted with the run's folder)."""
    san = ','.join(f'DNS:{n}' for n in names)
    subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '2', '-subj', '/CN=tc-test',
                    '-addext', f'subjectAltName={san}', '-keyout', os.path.join(folder, 'key.pem'),
                    '-out', os.path.join(folder, 'cert.pem')], check=True, capture_output=True, timeout=60)


def stand_in_names(n):
    import importlib.util
    spec = importlib.util.spec_from_file_location('tcbrowser_pc', PC_HELPER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod, mod.stand_in_hosts(n)


# The image as the running PC itself has it (the start menu reads the same file, tcshort.running), before any case
# (reviewer, 29 December 2026): a record then says which image's own extension a run tried.
IMAGE_IN_PC = ("echo TCV=$(cat /run/live/medium/version 2>/dev/null); "
               "echo TCI=$(grep -o '\"version\": *\"[^\"]*\"' /run/live/medium/build-info.json 2>/dev/null)")


def image_in_pc(text):
    """The build ID from the medium's version file and the version build-info.json names ('' when absent)."""
    v = re.search(r'^TCV=(\S*)\s*$', text, re.M)
    i = re.search(r'^TCI=.*"version": *"([^"]*)"', text, re.M)
    return {'version': v.group(1) if v else '', 'info': i.group(1) if i else ''}


def harness_head():
    try:
        out = subprocess.run(['git', '-C', HERE, 'rev-parse', '--short=9', 'HEAD'], capture_output=True, text=True,
                             timeout=20)
    except (OSError, subprocess.SubprocessError):
        return 'not a git checkout'
    return out.stdout.strip() if out.returncode == 0 and out.stdout.strip() else 'not a git checkout'


def push(p, text):
    p.sh(f'mkdir -p {IN_PC}; chmod 700 {IN_PC}; : > {IN_PC}/b.b64', 30)
    for i in range(0, len(text), CHUNK):
        p.sh(f"printf %s '{text[i:i + CHUNK]}' >> {IN_PC}/b.b64", 30)
    out = p.sh(f'base64 -d {IN_PC}/b.b64 | tar -xz -C {IN_PC} && rm -f {IN_PC}/b.b64 && echo unpacked', 60)
    if 'unpacked' not in out:
        raise RuntimeError(f'the helper did not unpack: {tclib.one_line(out)[:200]}')


# ---------------------------------------------------------------------------------------------------- strip probes
NAV_STATE = '''(() => {
  const TITLES = %(titles)s;
  const shown = (e) => !!e && e.getClientRects().length > 0 && getComputedStyle(e).visibility !== 'hidden'
    && e.getBoundingClientRect().width > 0;
  const off = (e) => !!e && (e.disabled === true || e.getAttribute('aria-disabled') === 'true'
    || e.classList.contains('disabled'));
  return [...document.querySelectorAll(%(tab)s)].map((t) => {
    const nav = {};
    for (const name of TITLES) {
      const e = [...t.querySelectorAll('[title]')].find((x) => x.getAttribute('title') === name);
      const r = e ? e.getBoundingClientRect() : null;
      nav[name] = e ? {shown: shown(e), off: off(e), x: r.left + r.width / 2, y: r.top + r.height / 2} : null;
    }
    const name = (t.querySelector('.name') || t).textContent.trim();
    return {name, active: t.getAttribute('aria-selected') === 'true' || t.classList.contains('active'),
            site: t.dataset.site || '', close: shown(t.querySelector(%(close)s)), width: t.getBoundingClientRect().width,
            nav};
  });
})()''' % {'titles': json.dumps(list(NAV_TITLES)), 'tab': json.dumps(SEL_TAB), 'close': json.dumps(SEL_CLOSE)}

NAME_STATE = '''(() => {
  const tiles = document.getElementById('tiles');
  const heads = tiles ? tiles.querySelectorAll('h1,h2,h3,h4,[role=heading]').length : 0;
  const words = [];
  document.querySelectorAll('[title],[aria-label]').forEach((e) => {
    for (const a of ['title', 'aria-label']) { const v = e.getAttribute(a); if (v) words.push(v.trim()); }
  });
  const text = (document.body.innerText || '').split('\\n').map((s) => s.trim()).filter(Boolean);
  return {heads, old: words.concat(text).filter((w) => w === %(old)s).length, text: text.slice(0, 12)};
})()''' % {'old': json.dumps(OLD_LABEL)}


# The site page's own link to its second page, where a person would click it (CSS pixels of the page).
NEXT_LINK = '''(() => { const a = document.getElementById('next'); if (!a) return null;
  const r = a.getBoundingClientRect(); return {x: r.left + r.width / 2, y: r.top + r.height / 2}; })()'''


def tabs(p):
    return js(p, WEB_PORT, STRIP, NAV_STATE) or []


def active_tab(state):
    return next((t for t in state if t.get('active')), None)


def read_record(p, *since):
    """The sites' record; raises when it cannot be read (review of 30 December 2026: an empty list or a mark of 0
    from a failed reading made old events new, or a missing event no event at all). A part then ends as needs a
    look."""
    r = pcj(p, 'events', *since)
    if 'error' in r or not isinstance(r.get('total'), int) or not isinstance(r.get('events', []), list):
        raise RuntimeError(f"the sites' record could not be read: {r.get('error', '')} {r.get('text', '')}".strip())
    return r


def events_since(p, mark):
    r = read_record(p, mark)
    return r.get('events', []), r['total']


def ev_mark(p):
    return read_record(p)['total']


def site_keys(evs):
    return [e for e in evs if e.get('kind') == 'key']


def focus(p):
    return pcj(p, 'focus')


def word_keys(evs, word):
    """The keys of `word` that a page recorded (a site's "key" or the Desk stand-in's "keydown"), Ctrl held left out."""
    letters = set(word.lower())
    return [e.get('key') for e in evs
            if (e.get('kind') == 'key' or (e.get('kind') == 'desk' and e.get('type') == 'keydown'))
            and not e.get('ctrl') and (e.get('key') or '').lower() in letters]


def find_verdict(word, before, closed, typed):
    """Ctrl+F's find bar from the page's side (FIND_STATE before Ctrl+F and after Esc, never while the bar is open;
    typed: the word's keys the page got meanwhile): (status, detail). Open: the page had the keyboard and got none of
    the word; closed after Esc: the page has the keyboard again with the word selected (the bar found it)."""
    before, closed = before or {}, closed or {}
    if before.get('focus') is not True:
        return LOOK, f'the page did not have the keyboard before Ctrl+F ({before}): the find bar cannot be read'
    shown = not typed
    found = closed.get('sel') == word
    gone = closed.get('focus') is True
    why = []
    if not shown:
        why.append(f"find bar not open after Ctrl+F and the word: the page got the keys {''.join(typed)}")
    if not found:
        why.append(f"the word was not found (after Esc the page's selection is {closed.get('sel')!r})")
    if not gone:
        why.append(f"after Esc the page did not get the keyboard back ({closed})")
    if why:
        return FAIL, '; '.join(why)
    return PASS, ('find bar open after Ctrl+F and the word (it held the keyboard, the page got none of the word), '
                  'closed after Esc (the keyboard back in the page, the found word selected)')


# ---------------------------------------------------------------------------------------------------- the parts
class Browser:
    def __init__(self, run, case, p, helper):
        self.run, self.case, self.p, self.h = run, case, p, helper
        self.sites = helper.sites(NARROW_SITES)
        self.names = {s['id']: s['name'] for s in self.sites}
        self.recording = None       # the sites' recording proved (a typed key arrived)

    def result(self, part, status, detail):
        self.run.result(f'{self.case} {part}', status, detail)

    def part(self, name, fn):
        try:
            fn()
        except Exception as exc:   # noqa: BLE001 - one part's harness trouble never stops the others
            self.result(name, LOOK, f'harness error: {tclib.one_line(str(exc))[:240]}')

    def show(self, site=None):
        args = {'top': DESK_TOP}
        if site:
            args['site'] = site
        r = ctl(self.p, 'show', args)
        pcj(self.p, 'rules')
        return r

    def site_page(self, sid):
        return self.h.site_host(list(self.names).index(sid))

    def wait_site(self, sid, deadline=60):
        host = self.site_page(sid)
        return wait_js(self.p, WEB_PORT, host, 'document.readyState', lambda v: v == 'complete', deadline)

    def no_key_note(self, keys):
        if self.recording is not True:       # False: disproved; None: never proved (a failed reading)
            return LOOK, "the sites' recording was not proved (a typed key never arrived): 'no key' cannot count"
        return (PASS, 'the site got no key') if not keys else \
            (FAIL, 'the site got ' + ', '.join(sorted({k.get('key') or k.get('code') or '?' for k in keys})))

    # ------------------------------------------------------------ setup
    def setup(self):
        p = self.p
        r = pcj(p, 'setup', NARROW_SITES, timeout=120)
        if r.get('setup') != 'ok':
            raise RuntimeError(f'stand-in: {r}')
        ok = tclib.wait_for(lambda: 'up' in p.sh('systemctl is-active --quiet thinclient-kiosk && '
                                                 'test -S /run/thinclient-sway/ipc.sock && echo up', 30),
                            90 * p.factor, 3)
        if not ok:
            raise RuntimeError('the kiosk did not come back after the test settings in 90 s')
        time.sleep(8)               # the kiosk's first page and its DevTools port
        first = self.show()
        strip = wait_js(p, WEB_PORT, STRIP, 'document.readyState', lambda v: v == 'complete', 90)
        if strip != 'complete':
            raise RuntimeError(f"no strip page on the Browser's DevTools port in 90 s (show: {first}; "
                               f"targets: {pcj(p, 'targets', WEB_PORT)})")
        return first

    def prove_recording(self, sid):
        """A key typed into the site in front must arrive in the recording (or every "no key" is void)."""
        self.show(sid)
        self.wait_site(sid)
        time.sleep(1.5)
        try:
            m = ev_mark(self.p)
            self.p.key_events(['tap:k'])
            time.sleep(1.5)
            evs, _ = events_since(self.p, m)
        except RuntimeError:
            self.recording = None                   # never proved: every "no key" stays void
            return None
        self.recording = any(e.get('key') == 'k' for e in site_keys(evs))
        return self.recording

    # ------------------------------------------------------------ 1 the name
    def name(self):
        self.show()
        st = js(self.p, WEB_PORT, STRIP, NAME_STATE) or {}
        self.p.shot('tiles')
        ok = st.get('heads') == 0 and st.get('old') == 0
        self.result('name', PASS if ok else FAIL,
                    f"heading above the tiles: {st.get('heads')}; '{OLD_LABEL}' read {st.get('old')} time(s) in the "
                    f"strip; text: {' | '.join(st.get('text') or [])[:160]}; the Desk's \"Browser\" button and "
                    f"labels: {NEEDS_DESK} (shots/{self.case}-tiles.png)")

    # ------------------------------------------------------------ 2 the buttons
    def buttons(self):
        p, a, b = self.p, self.sites[0]['id'], self.sites[1]['id']
        self.show(a)
        self.show(b)
        self.wait_site(b)
        state = wait_js(p, WEB_PORT, STRIP, NAV_STATE, lambda v: bool(v) and len(v) >= 2 and active_tab(v), 30) or []
        act = active_tab(state)
        why = []
        if not act:
            err = WAIT_ERROR.get(STRIP)
            self.result('buttons', LOOK if err and not state else FAIL,
                        f'no active tab among {len(state)}' + (f' (reading the strip: {err})' if err else ''))
            return
        nav = act['nav']
        missing = [t for t in NAV_TITLES if not nav.get(t)]
        if missing:
            why.append('no ' + ', '.join(f'"{t}"' for t in missing) + ' in the active tab')
        else:
            if not (nav['Back']['off'] and nav['Forward']['off']):
                why.append('fresh tab: Back/Forward not greyed out '
                           f"(Back off={nav['Back']['off']}, Forward off={nav['Forward']['off']})")
            if nav['Reload']['off']:
                why.append('Reload greyed out')
        if not missing:
            # The second page as a person reaches it: a click on the page's link. Chromium's history skips a page that
            # a script left without the person's click or key (its back-button intervention), so a location.href from
            # DevTools left nothing behind for Back (round 20261224-39b87bb: "Back did not go back (page /p2)").
            link = js(p, WEB_PORT, self.site_page(b), NEXT_LINK) or {}
            if not link:
                raise RuntimeError("the site page has no link to its second page")
            pcj(p, 'click', WEB_PORT, self.site_page(b), link['x'], link['y'])
            time.sleep(3)
            n2 = (active_tab(tabs(p)) or {}).get('nav') or {}
            if not (n2.get('Back') and not n2['Back']['off'] and n2.get('Forward') and n2['Forward']['off']):
                why.append(f'after a second page: Back should work, Forward greyed out ({n2})')
            else:
                pcj(p, 'click', WEB_PORT, STRIP, n2['Back']['x'], n2['Back']['y'])
                time.sleep(3)
                url = js(p, WEB_PORT, self.site_page(b), 'location.pathname')
                n3 = (active_tab(tabs(p)) or {}).get('nav') or {}
                if url != '/p1':
                    why.append(f'Back did not go back (page {url})')
                if not (n3.get('Forward') and not n3['Forward']['off']):
                    why.append('after Back: Forward still greyed out')
                rl = n3.get('Reload') or {}
                if rl:
                    pcj(p, 'click', WEB_PORT, STRIP, rl['x'], rl['y'])
                    titles = js(p, WEB_PORT, STRIP, f'[...document.querySelectorAll({json.dumps(SEL_TAB)})]'
                                '.filter((t) => t.getAttribute("aria-selected") === "true")'
                                '.map((t) => [...t.querySelectorAll("[title]")].map((e) => e.getAttribute("title")))')
                    if not titles or 'Reload' not in (titles[0] or []):
                        why.append(f'right after Reload was clicked its title was not "Reload" ({titles})')
        p.shot('buttons')
        self.result('buttons', FAIL if why else PASS,
                    ('; '.join(why) if why else 'Back, Forward, Reload in the active tab with the exact titles; greyed '
                     'out with nowhere to go; Back and Forward work; "Reload" right after a click (the moment of '
                     'loading itself is too short to catch on a local page)') + f' (shots/{self.case}-buttons.png)')

    def narrow(self):
        p = self.p
        for s in self.sites[2:]:
            self.show(s['id'])
        state = wait_js(p, WEB_PORT, STRIP, NAV_STATE, lambda v: bool(v) and len(v) >= NARROW_SITES, 60) or []
        p.shot('narrow')
        act = active_tab(state)
        why = []
        if len(state) < NARROW_SITES:
            err = WAIT_ERROR.get(STRIP)
            why.append(f'{len(state)} tabs, not {NARROW_SITES}' + (f' (reading the strip: {err})' if err else ''))
        if not act or not all((act['nav'].get(t) or {}).get('shown') for t in NAV_TITLES):
            why.append('the active tab does not show all three')
        shows = [t['name'] for t in state if not t.get('active')
                 and any((t['nav'].get(x) or {}).get('shown') for x in NAV_TITLES)]
        if shows:
            why.append('inactive tabs show them: ' + ', '.join(shows))
        noclose = [t['name'] for t in state if not t.get('close')]
        if noclose:
            why.append('no x on: ' + ', '.join(noclose))
        widths = sorted(round(t.get('width') or 0) for t in state)
        self.result('narrow', FAIL if why else PASS,
                    ('; '.join(why) if why else f'{len(state)} tabs: only the active one shows Back, Forward, '
                     'Reload; every tab keeps its x') + f'; tab widths {widths[:1]}-{widths[-1:]} px '
                    f'(shots/{self.case}-narrow.png)')

    # ------------------------------------------------------------ 3 Ctrl+Tab (the Browser's own tabs popup)
    def front_three(self):
        """Sites A, B, C opened in that order: C in front, B the tab used before it, A the least recent."""
        ids = [s['id'] for s in self.sites[:3]]
        for sid in ids:
            self.show(sid)
            self.wait_site(sid)
        time.sleep(1)
        return ids

    def active(self):
        t = active_tab(tabs(self.p)) or {}
        return t.get('site') or next((k for k, v in self.names.items() if v == t.get('name')), t.get('name'))

    def ctrl_tab(self):
        p = self.p
        a, b, c = self.front_three()
        m = ev_mark(p)
        steps, why = [], []

        pops = {}

        def step(label, keys, want, screen=None):
            if self.active() != c:
                self.show(c)
            time.sleep(0.8)
            p.key_events(keys[0])
            if keys[0][-1].startswith('sleep'):      # held: the popup in the page in front (C's top frame)
                pops[label] = pcj(p, 'popup', WEB_PORT, self.site_page(c))
            if screen:
                p.shot(screen)
            p.key_events(keys[1])
            time.sleep(1.2)
            got = self.active()
            steps.append(f'{label}: {self.names.get(got, got)} in front')
            if got != want:
                why.append(f'{label}: {self.names.get(got, got)} in front, {self.names.get(want, want)} wanted')
        # quick press: the tab used before (B), no popup left on the screen
        step('quick press', (['down:ctrl', 'tap:tab', 'up:ctrl'], []), b)
        if any(pcj(p, 'popup', WEB_PORT, self.site_page(x)).get('open') for x in (b, c)):
            why.append('a popup stayed open after the quick press')
        # held: the popup (most recent first: C, B, A; B marked); Down marks A; Enter opens it
        step('held, Down, Enter', (['down:ctrl', 'tap:tab', f'sleep:{HELD_S}'], ['tap:down', 'tap:ret',
                                                                                        'up:ctrl']), a,
                    screen='ctrltab-held')
        # held, Esc: nothing changes, also when Ctrl is let go after it
        step('held, Esc', (['down:ctrl', 'tap:tab', f'sleep:{HELD_S}'], ['tap:esc', 'up:ctrl']), c)
        # held, let go: the marked one opens (after the Esc the order is C, A, B: A is marked)
        step('held, let go', (['down:ctrl', 'tap:tab', f'sleep:{HELD_S}'], ['up:ctrl']), a)
        f = focus(p)
        evs, _ = events_since(p, m)
        status, keynote = self.no_key_note([e for e in site_keys(evs) if e.get('key') != 'Control'])
        if not f.get('web_visible'):
            why.append('the Browser left the screen')
        st = tabs(p)
        if not st or not all(t['name'] in self.names.values() for t in st):
            why.append("tab names not the administrator's: " + ', '.join(t['name'] for t in st))
        pop = pops.get('held, Down, Enter') or {}
        want_names = [self.names[x] for x in (c, b, a)]          # most recently used first
        if not pop.get('open'):
            why.append(f'held: no popup in the page in front ({pop})')
        else:
            if pop.get('names') != want_names:
                why.append(f"popup names {pop.get('names')}, wanted {want_names}")
            if pop.get('marked') != self.names[b]:
                why.append(f"popup marks {pop.get('marked')}, wanted {self.names[b]} (the tab used before)")
            if 'top' in pop and pop.get('height') and pop['top'] < pop['height'] / 2:
                why.append(f"the popup's box starts at {round(pop['top'])} of {pop['height']} px: not in the lower half")
        fin = FAIL if (why or status == FAIL) else status
        self.result('ctrl-tab', fin, '; '.join(why + steps + [keynote, f"popup: {pop.get('names')}, marked "
                                                              f"{pop.get('marked')}, box {pop.get('top')}-"
                                                              f"{pop.get('bottom')} of {pop.get('height')} px"])
                    + f' (shots/{self.case}-ctrltab-held.png)')

    # ------------------------------------------------------------ 4 Ctrl+` and the Desk's words
    def desk_words(self, evs):
        return [e.get('key') for e in evs if e.get('kind') == 'desk' and e.get('type') == 'key']

    def ctrl_backquote(self):
        p, a = self.p, self.sites[0]['id']
        self.show(a)
        self.wait_site(a)
        time.sleep(1)
        m = ev_mark(p)
        p.key_events(['down:ctrl', 'tap:grave_accent', 'sleep:1.0'])
        f1 = focus(p)
        p.shot('ctrl-backquote')
        p.key_events(['up:ctrl'])
        time.sleep(1.5)
        f2 = focus(p)
        evs, _ = events_since(p, m)
        status, note = self.no_key_note([e for e in site_keys(evs) if e.get('key') != 'Control'])
        words = self.desk_words(evs)
        why = []
        if words.count('app-next') != 1 or words.count('ctrl-up') != 1 or \
                (words and words.index('ctrl-up') < words.index('app-next') if 'app-next' in words and 'ctrl-up' in words
                 else False):
            why.append(f'the Desk heard {words or "nothing"} (app-next, then one ctrl-up, wanted)')
        flipped = not f1.get('web_visible') or not f2.get('web_visible')
        if EXPECT_NO_FLIP and flipped:
            why.append('the Browser left the screen (with over-1228 the Desk is told and decides)')
        self.result('ctrl-backquote', FAIL if (why or status == FAIL) else status,
                    '; '.join(why + [note, f"the Desk heard: {', '.join(words) or 'nothing'}",
                                     f"with Ctrl held: the Browser {'off' if flipped else 'on'} the screen, the "
                                     f"keyboard with {f1.get('focused')}; after letting go: the Browser "
                                     f"{'on' if f2.get('web_visible') else 'off'} the screen",
                                     f'the apps popup itself and its switch: {NEEDS_DESK}'])
                    + f' (shots/{self.case}-ctrl-backquote.png)')

    def desk_types(self, evs, kind):
        return [e for e in evs if e.get('kind') == 'desk' and e.get('type') == kind]

    def in_front(self):
        a = self.sites[0]['id']
        self.show(a)
        self.wait_site(a)
        time.sleep(1)

    def alt_key(self, key, word):
        """Alt+KEY in the site in front: the Desk hears the word once, the site gets no key; the Browser's state after."""
        self.in_front()
        m = ev_mark(self.p)
        self.p.key_events(['down:alt', f'tap:{key}', 'up:alt'])
        time.sleep(1.5)
        f = focus(self.p)
        evs, _ = events_since(self.p, m)
        status, note = self.no_key_note([e for e in site_keys(evs) if e.get('key') != 'Alt'])
        words = self.desk_words(evs)
        why = [] if words.count(word) == 1 else [f'the Desk heard {words or "nothing"} ("{word}" once wanted)']
        return f, evs, status, note, words, why

    def alt_space(self):
        f, _evs, status, note, words, why = self.alt_key('spc', COMMANDS_WORD)
        self.p.shot('alt-space')
        if not f.get('web_visible'):
            why.append('the Browser left the screen')
        self.result('alt-space', FAIL if (why or status == FAIL) else status,
                    '; '.join(why + [note, f"the Desk heard: {', '.join(words) or 'nothing'}",
                                     f"the keyboard with {f.get('focused')}",
                                     f'the commands box itself: {NEEDS_DESK}']) + f' (shots/{self.case}-alt-space.png)')

    def alt_home(self):
        """Alt+Home: the thin client tells the Desk "home" and does not hide the Browser itself; the Desk hides it
        (POST /web/hide; the stand-in does it when tcHideOnHome is on)."""
        js(self.p, KIOSK_PORT, self.h.DESK_HOST, 'window.tcHideOnHome = false; 1')
        f1, _e, status, note, words, why = self.alt_key('home', HOME_WORD)
        if not f1.get('web_visible'):
            why.append('the thin client hid the Browser itself')
        js(self.p, KIOSK_PORT, self.h.DESK_HOST, 'window.tcHideOnHome = true; 1')
        f2, evs2, status2, note2, words2, why2 = self.alt_key('home', HOME_WORD)
        hides = self.desk_types(evs2, 'hide')
        if not hides or hides[-1].get('status') != 200:
            why2.append(f"the stand-in's POST /web/hide: {[h.get('status') for h in hides] or 'not made'}")
        elif f2.get('web_visible'):
            why2.append('after the Desk\'s /web/hide the Browser was still on the screen')
        worst = FAIL if (why or why2 or FAIL in (status, status2)) else (LOOK if LOOK in (status, status2) else PASS)
        self.result('alt-home', worst,
                    '; '.join(why + why2 + [note, f"the Desk heard: {', '.join(words + words2) or 'nothing'}",
                                            'the Browser stayed until the Desk hid it' if not (why or why2) else '']))

    def alt_backquote(self):
        """Alt+` (owner, 28 December 2026: "ya build it"): the same word "home" as Alt+Home, the site gets no key, the
        thin client does not hide the Browser itself."""
        js(self.p, KIOSK_PORT, self.h.DESK_HOST, 'window.tcHideOnHome = false; 1')
        f, _e, status, note, words, why = self.alt_key('grave_accent', HOME_WORD)
        js(self.p, KIOSK_PORT, self.h.DESK_HOST, 'window.tcHideOnHome = true; 1')
        if not f.get('web_visible'):
            why.append('the thin client hid the Browser itself')
        self.result('alt-backquote', FAIL if (why or status == FAIL) else status,
                    '; '.join(why + [note, f"the Desk heard: {', '.join(words) or 'nothing'}"]))

    # ------------------------------------------------------------ a Desk popup over the Browser (over-1228)
    def web_rects(self, wins):
        return sorted(tuple(w['rect']) for w in wins if w['who'] == 'tcweb' and not w['scratch'] and w['visible'])

    def desk_window(self, wins):
        tiled = [w for w in wins if w['who'] == 'kiosk' and not w['floating']]
        return max(tiled, key=lambda w: (w['rect'][2] or 0) * (w['rect'][3] or 0)) if tiled else None

    def open_over(self):
        """The stand-in Desk asks and opens its popup; returns (its answer, the windows before, after, the popup)."""
        before = focus(self.p).get('windows') or []
        r = js(self.p, KIOSK_PORT, self.h.DESK_HOST, f'tcOver({json.dumps(OVER_BOX)})') or {}
        time.sleep(2)
        after = focus(self.p)
        old = {w['id'] for w in before}
        new = [w for w in after.get('windows') or [] if w['who'] == 'kiosk' and w['id'] not in old]
        return r, before, after, (new[0] if new else None)

    def over(self):
        p = self.p
        self.in_front()
        m = ev_mark(p)
        r, before, after, pop = self.open_over()
        p.shot('over')
        why = []
        ans = r.get('answer') or {}
        if ans.get('ok') is not True:
            why.append(f'the ask was answered {ans or "not at all in 3 s"}')
        if ans.get('ok') is True and not r.get('opened'):
            why.append('window.open after the answer (no key press in the Desk page) was blocked')
        wins = after.get('windows') or []
        if self.web_rects(wins) != self.web_rects(before) or not self.web_rects(wins):
            why.append(f'the Browser moved or left: {self.web_rects(before)} -> {self.web_rects(wins)}')
        if not pop:
            why.append('no popup window on the screen')
        else:
            desk = self.desk_window(wins) or {'rect': [0, 0, 0, 0]}
            ratio = float(r.get('ratio') or 1)
            want = [desk['rect'][0] + OVER_BOX['x'] * ratio, desk['rect'][1] + OVER_BOX['y'] * ratio,
                    OVER_BOX['width'] * ratio, OVER_BOX['height'] * ratio]
            off = max(abs((g or 0) - w) for g, w in zip(pop['rect'], want))
            if off > OVER_SLACK:
                why.append(f"the popup's window at {pop['rect']}, its box at {[round(v) for v in want]}")
            if not pop.get('floating'):
                why.append('the popup window is not floating above the Browser')
            if not pop.get('focused'):
                why.append(f"the keyboard with {after.get('focused')}, not the popup")
        p.key_events(['tap:x'])
        time.sleep(1.5)
        evs, m2 = events_since(p, m)
        if not any(e.get('type') == 'popup-key' and e.get('key') == 'x' for e in self.desk_types(evs, 'popup-key')):
            why.append('a key typed did not reach the popup')
        status, note = self.no_key_note(site_keys(evs))
        self.result('over', FAIL if (why or status == FAIL) else status,
                    '; '.join(why + [note, f"popup window {pop['rect'] if pop else None}, Browser "
                                     f"{self.web_rects(wins)}"]) + f' (shots/{self.case}-over.png)')
        # a click outside the box, on the website: no click for the site, the popup's window closed
        if pop:
            desk = self.desk_window(wins) or {'rect': [0, 0, 1024, 768]}
            dx, dy, dw, dh = [float(v or 1) for v in desk['rect']]
            p.click_at((dx + 60) / (dx + dw), (dy + dh - 60) / (dy + dh))
            time.sleep(2)
            f2 = focus(p)
            evs2, _ = events_since(p, m2)
            why2 = []
            clicks = [e for e in evs2 if e.get('kind') == 'click']
            if clicks:
                why2.append(f'the site got {len(clicks)} click(s)')
            if not self.desk_types(evs2, 'popup-closed') or any(w['id'] == pop['id'] for w in f2.get('windows') or []):
                why2.append("the popup's window stayed open")
            if not f2.get('web_visible'):
                why2.append('the Browser left the screen')
            self.result('over click-outside', FAIL if why2 else (LOOK if self.recording is not True else PASS),
                        '; '.join(why2) or 'a click on the website closed the popup and reached no site; the Browser '
                        'stayed')
        # the Desk ends it: closes its window, then on: false; the website has the keyboard again
        self.in_front()
        m3 = ev_mark(p)
        r3, _b, after3, pop3 = self.open_over()
        js(p, KIOSK_PORT, self.h.DESK_HOST, 'tcOverEnd()')
        time.sleep(2)
        f3 = focus(p)
        why3 = []
        if not pop3:
            why3.append(f"the second popup did not open ({r3.get('answer')})")
        elif any(w['id'] == pop3['id'] for w in f3.get('windows') or []):
            why3.append("the popup's window stayed after the Desk closed it")
        if not f3.get('web_visible'):
            why3.append('the Browser left the screen')
        if f3.get('focused') != 'tcweb':
            why3.append(f"the keyboard went to {f3.get('focused')}, not back to the website")
        evs3, _ = events_since(p, m3)
        self.result('over end', FAIL if why3 else PASS,
                    '; '.join(why3) or 'the Desk closed its popup window: gone, the Browser in place with the keyboard'
                    + f" (answers: {[e.get('ok') for e in self.desk_types(evs3, 'over-answer')]})")

    def ctrl_up(self):
        """In the Desk window: Ctrl+` held, Down and Up, let go; then Ctrl+Tab held, let go. The Desk hears the
        arrows as words while Ctrl is held and one ctrl-up per release (the Browser's half is in ctrl-backquote)."""
        p = self.p
        ctl(p, 'desk')
        time.sleep(1.5)
        m = ev_mark(p)
        p.key_events(['down:ctrl', 'tap:grave_accent', 'sleep:0.6', 'tap:down', 'tap:up', 'up:ctrl', 'sleep:1.0'])
        evs, m2 = events_since(p, m)
        first = self.desk_words(evs)
        p.key_events(['down:ctrl', 'tap:tab', 'sleep:0.6', 'up:ctrl', 'sleep:1.0'])
        evs2, _ = events_since(p, m2)
        second = self.desk_words(evs2)
        why = []
        if first.count('ctrl-up') != 1:
            why.append(f'after Ctrl+`: {first.count("ctrl-up")} ctrl-up')
        if 'down' not in first or 'up' not in first:
            why.append(f'the arrows with Ctrl held did not come as words ({first})')
        if second.count('ctrl-up') != 1:
            why.append(f'after Ctrl+Tab: {second.count("ctrl-up")} ctrl-up')
        bad = [w for w in first + second if w not in DESK_WORDS]
        if bad:
            why.append(f'words not agreed: {bad}')
        self.result('ctrl-up', FAIL if why else PASS,
                    '; '.join(why + [f"after Ctrl+` the Desk heard: {', '.join(first) or 'nothing'}",
                                     f"after Ctrl+Tab: {', '.join(second) or 'nothing'}",
                                     f'the Desk finishing its switch on it: {NEEDS_DESK}']))

    # ------------------------------------------------------------ 5b the Desk's tabs: Ctrl+Tab to the Desk (P369)
    def desk_hello(self, port, page, can):
        js(self.p, port, page, f"window.postMessage({{source: 'desk', type: 'hello', can: {json.dumps(can)}}}, "
                               "location.origin); true")
        time.sleep(1.0)

    def desk_tabs(self):
        """P369 (agreed with the Desk side for this build, 28 December 2026): with the Desk's hello naming
        tab-keys-1228, Ctrl+Tab and Ctrl+Shift+Tab never reach a page of the Desk's tab, whatever frame has the keyboard,
        and the Desk hears tab-next / tab-previous once per press; a Desk without the word leaves the key to the page."""
        p = self.p
        if 'yes' not in p.sh(f'grep -q {TAB_KEYS} {TAB_KEYS_FILE} && echo yes', 20):
            self.result('desk-tabs', LOOK, f'this image has no {TAB_KEYS} (its consent extension is from before P369)')
            return
        port, page = self.front('desk')
        site = f'https://{self.h.DESK_APP_HOST}/p1'      # an app's host: the kiosk blocks the Web window's sites
        js(p, port, page, DESK_FRAMES % {'site': json.dumps(site)})
        wait_js(p, port, page,
                "document.getElementById('site') && document.getElementById('site').contentWindow ? true : false",
                lambda v: v is True, 20)
        time.sleep(3)                                   # the frames' pages and their content scripts
        can = list(self.h.DESK_CAN)
        self.desk_hello(port, page, can + [TAB_KEYS])
        presses = (('quick', ['down:ctrl', 'tap:tab', 'up:ctrl'], ['tab-next', 'ctrl-up']),
                   ('held', ['down:ctrl', 'down:tab', 'sleep:1.6', 'up:tab', 'sleep:0.3', 'up:ctrl'],
                    ['tab-next', 'ctrl-up']),
                   ('shift', ['down:ctrl', 'down:shift', 'tap:tab', 'up:shift', 'up:ctrl'], ['tab-previous', 'ctrl-up']),
                   ('words', ['down:ctrl', 'tap:tab', 'sleep:0.4', 'tap:right', 'up:ctrl'],
                    ['tab-next', 'right', 'ctrl-up']))
        try:
            for where in ('desk', 'site', 'mail', 'own'):
                self.desk_tabs_in(port, page, where, presses)
            self.desk_hello(port, page, can)            # a Desk page from before
            self.desk_tabs_old(port, page)
            self.desk_blocked_site(port, page)
        finally:
            js(p, port, page, "document.querySelectorAll('.tcf').forEach((f) => f.remove()); true")
            self.desk_hello(port, page, can)

    def desk_blocked_site(self, port, page):
        """Review of 30 December 2026: a Web window site laid into a Desk frame stays blocked by the kiosk's policy:
        its page records no click and no key."""
        p = self.p
        host = self.site_page(self.sites[0]['id'])
        js(p, port, page, DESK_FRAMES % {'site': json.dumps(f'https://{host}/p1')})
        time.sleep(3)
        try:
            m = ev_mark(p)
            at = js(p, port, page, FRAME_AT % json.dumps('site'))
            if not at:
                why = "no frame 'site' in the Desk stand-in"
            else:
                r = pcj(p, 'click', port, page, at['x'], at['y'])
                time.sleep(0.3)
                active = js(p, port, page, "document.activeElement ? document.activeElement.id : ''")
                why = (f'the click into the frame got no answer ({r})' if 'clicked' not in r else
                       f"the keyboard is not in the frame (the Desk page's active element: {active!r})"
                       if active != 'site' else '')
            if not why:
                p.key_events(['tap:x', 'sleep:1.5'])
                evs, _ = events_since(p, m)
        except RuntimeError as exc:
            why = tclib.one_line(str(exc))[:200]
        if why:
            self.result('desk-tabs blocked-site', LOOK, f'harness: {why}')
        elif self.recording is not True:
            self.result('desk-tabs blocked-site', LOOK, "the sites' recording was not proved: void")
        else:
            got = [e.get('kind') for e in evs if e.get('host') == host]
            self.result('desk-tabs blocked-site', FAIL if got else PASS,
                        f'a Web window site ({host}) in a Desk frame recorded {got or "nothing"} after a click and a '
                        "key (the kiosk's policy blocks it)")
        site = f'https://{self.h.DESK_APP_HOST}/p1'
        js(p, port, page, DESK_FRAMES % {'site': json.dumps(site)})

    def desk_place(self, port, page, where):
        """A click into the place; '' once it is proved to have the keyboard, else why not (review of 30 December 2026:
        a block page has a contentWindow too, and a click is not proof). The app's frame ('site') must record the
        click itself, from its own host; a frame without scripts ('mail', 'own') must be the Desk page's active
        element."""
        p = self.p
        if where == 'desk':
            pcj(p, 'click', port, page, 600, 30)        # the Desk page's own text, above the frames
            return ''
        at = js(p, port, page, FRAME_AT % json.dumps(where))
        if not at:
            return f'no frame {where!r} in the Desk stand-in'
        m = ev_mark(p)
        pcj(p, 'click', port, page, at['x'], at['y'])
        if where == 'site':
            host = self.h.DESK_APP_HOST
            for _ in range(6):                          # the frame's beacon comes a moment later
                time.sleep(0.5)
                evs, _ = events_since(p, m)
                if any(e.get('kind') == 'click' and e.get('host') == host for e in evs):
                    return ''
            return f'the frame on {host} recorded no click of its own (not loaded, or the click went elsewhere)'
        time.sleep(0.3)
        active = js(p, port, page, "document.activeElement ? document.activeElement.id : ''")
        if active != where:
            return f"the keyboard is not in the frame {where!r} (the Desk page's active element: {active!r})"
        return ''

    def desk_tabs_in(self, port, page, where, presses):
        p, why, heard = self.p, [], []
        not_there = self.desk_place(port, page, where)
        if not_there:
            self.result(f'desk-tabs {where}', LOOK, f'harness: {not_there}')
            return
        time.sleep(1.0)
        for name, keys, want in presses:
            m = ev_mark(p)
            p.key_events(keys + ['sleep:1.2'])
            evs, _ = events_since(p, m)
            got = self.desk_words(evs)
            seen = [e for e in evs if e.get('key') == 'Tab' and (e.get('kind') == 'key' or
                                                                (e.get('kind') == 'desk' and e.get('type') == 'keydown'))]
            heard.append(f"{name}: {', '.join(got) or 'nothing'}")
            if got != want:
                why.append(f'{name}: the Desk heard {got}, wanted {want}')
            if seen:
                why.append(f'{name}: a page got Tab ({len(seen)}x)')
        p.shot(f'desk-tabs-{where}')
        sees = 'the site frame and the Desk page record keys' if where in ('desk', 'site') else \
            'this frame runs no script of its own, so its page cannot be asked'
        self.result(f'desk-tabs {where}', FAIL if why else PASS,
                    '; '.join(why + heard) + f' ({sees}; shots/{self.case}-desk-tabs-{where}.png)')

    def desk_tabs_old(self, port, page):
        p, why = self.p, []
        not_there = self.desk_place(port, page, 'site')
        if not_there:
            self.result('desk-tabs old-desk', LOOK, f'harness: {not_there}')
            return
        time.sleep(1.0)
        m = ev_mark(p)
        p.key_events(['down:ctrl', 'tap:tab', 'up:ctrl', 'sleep:1.2'])
        evs, _ = events_since(p, m)
        got = self.desk_words(evs)
        seen = [e for e in site_keys(evs) if e.get('key') == 'Tab' and e.get('ctrl')]
        if any(w.startswith('tab-') for w in got):
            why.append(f'the Desk heard {got}')
        if not seen:
            why.append('the site frame did not get Ctrl+Tab' + ('' if self.recording else
                                                                 " (the sites' recording was not proved)"))
        self.result('desk-tabs old-desk', FAIL if why else PASS,
                    '; '.join(why) or f"a Desk without {TAB_KEYS}: the site frame got Ctrl+Tab, the Desk heard "
                                      f"{', '.join(got) or 'nothing'}")

    # ------------------------------------------------------------ 5c the Desk's tabs on our real Desk page (P369)
    def desk_real(self):
        """Review of 28 December 2026: the tab keys on our real Desk page (its Home tabs: Home, Approvals, Tasks)."""
        p = self.p
        if 'yes' not in p.sh(f'test -f {IN_PC}/desk-real-page.html && echo yes', 20):
            self.result('desk-real', LOOK, 'no real Desk page was rendered for this run (tcend_try.py render): skipped')
            return
        p.sh(f'cp {IN_PC}/desk-real-page.html {IN_PC}/desk-real.html', 20)
        host = self.h.DESK_HOST
        try:
            ctl(p, 'desk')
            loaded = pcj(p, 'load', KIOSK_PORT, host, f'https://{host}/?thinclient=1', 10, timeout=60)
            state = wait_js(p, KIOSK_PORT, host, DESK_REAL_STATE, lambda v: bool(v) and v.get('tab') == 'home', 60)
            if not state or state.get('tab') != 'home':
                p.shot('desk-real')
                try:
                    probe = js(p, KIOSK_PORT, host, DESK_REAL_PROBE)
                except RuntimeError as exc:
                    probe = tclib.one_line(str(exc))[:160]
                self.result('desk-real', LOOK, f'harness: the real Desk page did not show its Home tabs in 60 s '
                                               f'({state}; {WAIT_ERROR.get(host, "")}; page: {probe}; its errors while '
                                               f'loading: {loaded.get("errors", loaded)}; shots/{self.case}-desk-real.png)')
                return
            errs = loaded.get('errors', loaded)
            self.result('desk-real errors', LOOK if errs else PASS,
                        f'its script and console errors while loading: {errs}' if errs else
                        'no script or console error while it loaded')
            time.sleep(3)                               # its hello and our answer
            pcj(p, 'click', KIOSK_PORT, host, 640, 400)  # the Home page, the keyboard in the Desk
            time.sleep(1.0)
            for name, fn in (('quick', self.desk_real_quick), ('away', self.desk_real_away),
                             ('dialog', self.desk_real_dialog)):
                try:
                    fn(host)
                except Exception as exc:   # noqa: BLE001
                    self.result(f'desk-real {name}', LOOK, f'harness error: {tclib.one_line(str(exc))[:240]}')
        finally:
            p.sh(f'rm -f {IN_PC}/desk-real.html', 20)
            try:
                ctl(p, 'desk')
                js(p, KIOSK_PORT, host, "location.replace('/'); true")
            except Exception:   # noqa: BLE001
                pass

    def real_state(self, host):
        return js(self.p, KIOSK_PORT, host, DESK_REAL_STATE)

    def desk_real_quick(self, host):
        p, seen, why = self.p, [], []
        start = self.real_state(host)
        for _ in range(3):
            p.key_events(['down:ctrl', 'tap:tab', 'up:ctrl', 'sleep:1.0'])
            seen.append(self.real_state(host))
        tabs = [start['tab']] + [s['tab'] for s in seen]
        if tabs[1] == tabs[0]:
            why.append('the first quick press did not switch the tab')
        if tabs[2] != tabs[0] or tabs[3] != tabs[1]:
            why.append('quick presses did not swap the last two tabs')
        if any(s['popup'] for s in seen):
            why.append('the popup was still open after the release')
        p.shot('desk-real-quick')
        self.result('desk-real quick', FAIL if why else PASS,
                    '; '.join(why + [f"Home tabs: {' -> '.join(tabs)}",
                                     f"popup after each release: {[s['popup'] for s in seen]}"]))

    def desk_real_away(self, host):
        p, why = self.p, []
        before = self.real_state(host)
        p.key_events(['down:ctrl', 'tap:tab', 'sleep:0.8'])
        held = self.real_state(host)
        a = self.sites[0]['id']
        self.show(a)                                    # the Browser in front, Ctrl still held
        t0 = time.time()
        time.sleep(0.5)
        p.key_events(['up:ctrl'])
        p.shot('desk-real-away')
        gone = wait_js(p, KIOSK_PORT, host, DESK_REAL_STATE, lambda v: bool(v) and not v.get('popup'), 12)
        took = time.time() - t0
        if not held['popup']:
            why.append('the popup was not open while Ctrl was held in the Desk')
        if not gone or gone.get('popup'):
            why.append('the popup was still open 12 s after the Browser came in front')
        elif took > 8 * p.factor:
            why.append(f'the popup closed only after {took:.0f} s')
        self.result('desk-real away', FAIL if why else PASS,
                    '; '.join(why + [f'popup held: {held["popup"]}', f'closed about {took:.0f} s after the Browser came '
                                     f'in front', f"Home tab {before['tab']} -> {(gone or {}).get('tab')}",
                                     f'shots/{self.case}-desk-real-away.png']))
        ctl(p, 'desk')
        time.sleep(1.5)
        pcj(p, 'click', KIOSK_PORT, host, 640, 400)
        time.sleep(1.0)

    def desk_real_dialog(self, host):
        p, why = self.p, []
        opened = js(p, KIOSK_PORT, host, "(() => { const d = document.getElementById('ph-about'); "
                                         "if (!d || !d.showModal) return false; d.showModal(); return true; })()")
        if not opened:
            self.result('desk-real dialog', LOOK, 'harness: no About dialog in this Desk page')
            return
        time.sleep(0.8)
        before = self.real_state(host)
        p.key_events(['down:ctrl', 'tap:tab', 'up:ctrl', 'sleep:0.8', 'down:ctrl', 'tap:tab', 'sleep:0.8'])
        held = self.real_state(host)
        p.key_events(['up:ctrl', 'sleep:1.0'])
        after = self.real_state(host)
        p.shot('desk-real-dialog')
        if after['tab'] != before['tab']:
            why.append(f"the tab changed ({before['tab']} -> {after['tab']})")
        if held['popup'] or after['popup']:
            why.append('a popup opened')
        if 'ph-about' not in after['dialog']:
            why.append('the dialog closed')
        js(p, KIOSK_PORT, host, "(() => { const d = document.getElementById('ph-about'); if (d && d.open) d.close(); "
                                "return true; })()")
        self.result('desk-real dialog', FAIL if why else PASS,
                    '; '.join(why + [f"Home tab {before['tab']} -> {after['tab']}, popup {held['popup']}/"
                                     f"{after['popup']}, dialogs open {after['dialog']}",
                                     f'shots/{self.case}-desk-real-dialog.png']))

    # ------------------------------------------------------------ 5d the apps' own keys (29 December 2026)
    def app_keys(self):
        p = self.p
        port, page = self.front('desk')
        site = f'https://{self.h.DESK_APP_HOST}/p1'      # an app's host: the kiosk blocks the Web window's sites
        js(p, port, page, DESK_FRAMES % {'site': json.dumps(site)})
        wait_js(p, port, page,
                "document.getElementById('site') && document.getElementById('site').contentWindow ? true : false",
                lambda v: v is True, 20)
        time.sleep(3)
        try:
            for app in ('mail', 'chat', 'drive'):
                not_there = self.desk_place(port, page, 'site')
                if not_there:
                    self.result(f'app-keys {app}', LOOK, f'harness: {not_there}')
                    continue
                time.sleep(0.8)
                got, why = [], []
                for a, label, steps, want in APP_KEYS:
                    if a != app:
                        continue
                    m = ev_mark(p)
                    p.key_events(steps + ['sleep:0.6'])
                    evs, _ = events_since(p, m)
                    v = app_key_verdict(evs, want)
                    got.append(f'{label}: {v}')
                    if v != 'reached':
                        why.append(f'{label} {v}')
                p.key_events(['tap:esc', 'sleep:0.3'])
                if self.recording is not True:
                    self.result(f'app-keys {app}', LOOK, "the sites' recording was not proved: void; " + ', '.join(got))
                    continue
                self.result(f'app-keys {app}', FAIL if why else PASS,
                            '; '.join(why + [', '.join(got), 'in another site\'s frame in the Desk window',
                                             PENDING_YES]))
        finally:
            js(p, port, page, "document.querySelectorAll('.tcf').forEach((f) => f.remove()); true")
        self.typing_keys()
        self.reload_keys()

    def typing_keys(self):
        """29 December 2026: while a field has the cursor, Mail's letters type into it and Drive's Ctrl+C/X/V copy,
        cut and paste its selected text: the kiosk takes none of them."""
        p, steps_seen, why = self.p, [], []
        port, page = self.front('desk')
        try:
            at = js(p, port, page, TYPE_FIELD)
            pcj(p, 'click', port, page, at['x'], at['y'])
            time.sleep(0.6)
            p.key_events(['tap:c', 'tap:r', 'tap:a', 'tap:slash', 'tap:delete', 'sleep:0.5'])
            typed = js(p, port, page, FIELD_VALUE)
            steps_seen.append(f'C R A / Delete typed: {typed!r}')
            if typed != 'cra/':
                why.append(f"the letters did not go into the field ({typed!r}, wanted 'cra/')")
            js(p, port, page, SELECT_ALL)
            p.key_events(['down:ctrl', 'tap:c', 'up:ctrl', 'sleep:0.4'])
            js(p, port, page, CURSOR_END)
            p.key_events(['down:ctrl', 'tap:v', 'up:ctrl', 'sleep:0.5'])
            copied = js(p, port, page, FIELD_VALUE)
            steps_seen.append(f'selected, Ctrl+C, Ctrl+V at the end: {copied!r}')
            if copied != 'cra/cra/':
                why.append(f"Ctrl+C then Ctrl+V did not copy the selected text ({copied!r}, wanted 'cra/cra/')")
            js(p, port, page, SELECT_ALL)
            p.key_events(['down:ctrl', 'tap:x', 'up:ctrl', 'sleep:0.5'])
            cut = js(p, port, page, FIELD_VALUE)
            p.key_events(['down:ctrl', 'tap:v', 'up:ctrl', 'sleep:0.5'])
            back = js(p, port, page, FIELD_VALUE)
            steps_seen.append(f'selected, Ctrl+X: {cut!r}, Ctrl+V: {back!r}')
            if cut != '' or back != copied:
                why.append(f'Ctrl+X then Ctrl+V did not cut and paste ({cut!r}, {back!r})')
            p.shot('app-keys-typing')
        finally:
            js(p, port, page, "document.getElementById('tcin')?.remove(); true")
        self.result('app-keys typing', FAIL if why else PASS,
                    '; '.join(why + steps_seen + ['a field in the Desk window', PENDING_YES,
                                                 f'shots/{self.case}-app-keys-typing.png']))

    def reload_keys(self):
        p, got, why = self.p, [], []
        port, page = self.front('browser')
        for label, steps in RELOAD_KEYS:
            js(p, port, page, 'window.__tcmark = 1; true')
            pcj(p, 'click', port, page, 900, 500)       # the page's empty part, away from its link
            time.sleep(0.5)
            p.key_events(steps + ['sleep:2.0'])
            st = wait_js(p, port, page, "document.readyState + ' ' + (window.__tcmark === 1 ? 'kept' : 'reloaded')",
                         lambda v: v == 'complete reloaded', 10)
            ok = st == 'complete reloaded'
            got.append(f"{label}: {'reloaded' if ok else 'not reloaded (' + str(st) + ')'}")
            if not ok:
                why.append(f'{label} did not reload the page')
        self.result('app-keys browser', FAIL if why else PASS, '; '.join(why + got + [PENDING_YES]))

    # ------------------------------------------------------------ 5e the keys after a crashed renderer (29 December 2026)
    def crash_keys(self):
        """From the Windows client: after a site's or the editor's process crashed, no key worked until a click. Here:
        the renderer that has the keyboard crashes (DevTools Page.crash), then the Desk's keys with no click, then
        with a click first. The Desk's hearing them is what counts (its words, or its own page's keydown)."""
        p = self.p
        # the Browser: a site of its own, so the other parts keep theirs
        sid = self.sites[2]['id']
        self.show(sid)
        self.wait_site(sid)
        host = self.site_page(sid)
        pcj(p, 'click', WEB_PORT, host, 900, 500)
        time.sleep(0.8)
        r = pcj(p, 'crash', WEB_PORT, host)
        time.sleep(1.5)
        p.shot('crash-browser')
        for how in ('no-click', 'click'):
            if how == 'click':
                p.click_at(0.5, 0.6)                    # the crashed page's place in the Browser
                time.sleep(0.8)
            self.crash_try('browser', how, r, ['down:alt', 'tap:home', 'up:alt'], 'Alt+Home', 'home')
            self.show(sid)                              # the Browser in front again for the next try
            time.sleep(1.5)
        # the Desk window: another site's frame with the keyboard
        port, page = self.front('desk')
        site = f'https://{self.h.DESK_APP_HOST}/p1'      # another site's frame: a renderer of its own
        js(p, port, page, DESK_FRAMES % {'site': json.dumps(site)})
        wait_js(p, port, page,
                "document.getElementById('site') && document.getElementById('site').contentWindow ? true : false",
                lambda v: v is True, 20)
        time.sleep(3)
        try:
            not_there = self.desk_place(port, page, 'site')
            if not_there:
                for how in ('no-click', 'click'):
                    self.result(f'crash desk {how}', LOOK, f'harness: {not_there}')
                return
            time.sleep(0.8)
            r = pcj(p, 'crash', KIOSK_PORT, site)
            time.sleep(1.5)
            p.shot('crash-desk')
            for how in ('no-click', 'click'):
                if how == 'click':
                    self.desk_place(port, page, 'site')  # a click on the crashed frame's place
                    time.sleep(0.8)
                self.crash_try('desk', how, r, ['down:alt', 'tap:spc', 'up:alt'], 'Alt+Space', 'commands')
                ctl(p, 'desk')
                time.sleep(1.0)
        finally:
            js(p, port, page, "document.querySelectorAll('.tcf').forEach((f) => f.remove()); true")

    def crash_try(self, window, how, crashed, other_keys, other_label, other_word):
        p, why = self.p, []
        m = ev_mark(p)
        p.key_events(['down:ctrl', 'tap:grave_accent', 'sleep:0.8', 'up:ctrl', 'sleep:1.2'])
        evs, m2 = events_since(p, m)
        words = self.desk_words(evs)
        downs = [e.get('key') for e in self.desk_types(evs, 'keydown')]
        heard_bq = 'app-next' in words or 'ctrl-up' in words or '`' in downs
        # the same window and keyboard again (Ctrl+` may have switched): no click, or the click again
        if window == 'browser':
            self.show(self.sites[2]['id'])
            time.sleep(1.0)
            if how == 'click':
                p.click_at(0.5, 0.6)
        else:
            ctl(p, 'desk')
            time.sleep(1.0)
            if how == 'click':
                self.desk_place(*self.front('desk'), 'site')
        time.sleep(0.6)
        m3 = ev_mark(p)
        p.key_events(other_keys + ['sleep:1.2'])
        evs2, _ = events_since(p, m3)
        words2 = self.desk_words(evs2)
        downs2 = [e.get('key') for e in self.desk_types(evs2, 'keydown')]
        heard_other = other_word in words2 or (window == 'desk' and ' ' in downs2)
        p.key_events(['tap:esc', 'sleep:0.3'])
        if 'crashed' not in crashed:
            self.result(f'crash {window} {how}', LOOK, f'harness: the renderer was not crashed ({crashed})')
            return
        if not heard_bq:
            why.append('Ctrl+` was not heard')
        if not heard_other:
            why.append(f'{other_label} was not heard')
        self.result(f'crash {window} {how}', FAIL if why else PASS,
                    '; '.join(why + [f"crashed: {crashed.get('type')} {crashed.get('crashed')}",
                                     f"after Ctrl+` the Desk heard {words or 'no word'} (its page's keydowns: {downs})",
                                     f"after {other_label}: {words2 or 'no word'} (keydowns: {downs2})",
                                     'a report from the Windows client\'s finding: nothing is fixed by it',
                                     f'shots/{self.case}-crash-{window}.png']))

    # ------------------------------------------------------------ 6 the name over the Browser
    def mark(self):
        r = pcj(self.p, 'mark')
        why = []
        if 'error' in r:
            raise RuntimeError(f'mark: {r}')
        if MARK_KEEPS_MAIL and ('@' not in (r.get('line') or '') or '(' not in (r.get('line') or '')):
            why.append(f"the line lost the bracketed mail address: {r.get('line')!r}")
        if r.get('strength_default') != MARK_STRENGTH or r.get('unset_strength') != MARK_STRENGTH:
            why.append(f"strength {r.get('strength_default')} (unset: {r.get('unset_strength')}), not {MARK_STRENGTH}")
        if abs(float((r.get('opacity') or {}).get(str(MARK_STRENGTH), (r.get('opacity') or {}).get(MARK_STRENGTH, 0)))
               - MARK_OPACITY_1) > 1e-9:
            why.append(f"opacity for strength {MARK_STRENGTH}: {r.get('opacity')}")
        if 'w' not in r:
            why.append('no font in the image to measure the tile')
        elif (r['w'], r['h']) != (r['want_w'], r['want_h']):
            why.append(f"tile {r['w']}x{r['h']}, picture B wants {r['want_w']}x{r['want_h']} (text width "
                       f"{round(r['width'], 1)})")
        self.result('mark', FAIL if why else PASS,
                    '; '.join(why) if why else
                    f"picture B: no mail address, strength {MARK_STRENGTH} ({MARK_OPACITY_1}), tile "
                    f"{r['w']}x{r['h']} from the text's width {round(r['width'], 1)}; drawn over the Browser with a "
                    "real name: needs the ERP's answer (not in the round)")

    # ------------------------------------------------------------ 7 the keys in both windows
    def keys(self):
        self.window_keys('browser')
        self.window_keys('desk')

    def front(self, window):
        if window == 'browser':
            a = self.sites[0]['id']
            self.show(a)
            self.wait_site(a)
            return WEB_PORT, self.site_page(a)
        ctl(self.p, 'desk')
        targets = pcj(self.p, 'targets', KIOSK_PORT).get('targets') or []
        page = next((t['url'] for t in targets if re.match(r'(https?|file):', t.get('url') or '')), None)
        if not page:
            raise RuntimeError(f'no page of the kiosk on its DevTools port: {targets}')
        return KIOSK_PORT, page

    def window_keys(self, window):
        p = self.p
        try:
            port, page = self.front(window)
        except Exception as exc:   # noqa: BLE001
            for k in ('ctrl+f', 'ctrl+plus', 'ctrl+0', 'ctrl+minus', 'ctrl+p'):
                self.result(f'key {window} {k}', LOOK, f'harness error: {tclib.one_line(str(exc))[:200]}')
            return
        time.sleep(1)
        lab = f'keys-{window}'
        # Ctrl+F, the word; Esc closes (read through the page: FIND_STATE)
        word = self.h.FIND_WORD
        js(p, port, page, FIND_CLEAR)
        before = js(p, port, page, FIND_STATE)
        m = ev_mark(p)
        p.key_events(['down:ctrl', 'tap:f', 'up:ctrl'])
        time.sleep(1)
        p.type(word, enter=False)
        time.sleep(1)
        p.shot(f'{lab}-find1')               # no reading of the page here (see FIND_STATE)
        evs, _ = events_since(p, m)
        p.key_events(['tap:esc'])
        time.sleep(1)
        closed = js(p, port, page, FIND_STATE)
        p.shot(f'{lab}-find2')
        status, detail = find_verdict(word, before, closed, word_keys(evs, word))
        self.result(f'key {window} ctrl+f', status, detail + f' (shots/{self.case}-{lab}-find1.png, -find2.png)')
        # zoom: the page's devicePixelRatio
        dpr = 'window.devicePixelRatio'

        def z(keys):
            p.key_events(['down:ctrl'] + [f'tap:{k}' for k in keys] + ['up:ctrl'])
            time.sleep(1.2)
            return js(p, port, page, dpr)
        base = js(p, port, page, dpr)
        bigger = z(['equal'])
        back = z(['0'])
        smaller = z(['minus'])
        z(['0'])
        for key, good, what in (('ctrl+plus', bigger is not None and base is not None and bigger > base, bigger),
                                ('ctrl+0', back == base, back),
                                ('ctrl+minus', smaller is not None and base is not None and smaller < base, smaller)):
            self.result(f'key {window} {key}', PASS if good else FAIL,
                        f'page scale {base} -> {what} ({"bigger" if key == "ctrl+plus" else "back" if key == "ctrl+0" else "smaller"} wanted)')
        # Ctrl+P
        st0 = pcj(p, 'print-state')
        p.key_events(['down:ctrl', 'tap:p', 'up:ctrl'])
        time.sleep(3)
        urls = [t.get('url') or '' for t in (pcj(p, 'targets', port).get('targets') or [])]
        preview_target = any(u.startswith('chrome://print') for u in urls)
        preview_screen = bool(re.search(PRINT_PREVIEW, tclib.one_line(p.read_screen(f'{lab}-print'))))
        st1 = pcj(p, 'print-state')
        job = (st1.get('jobs') or 0) > (st0.get('jobs') or 0)
        p.key_events(['tap:esc'])
        policy = st0.get('web' if window == 'browser' else 'kiosk')
        what = ('the print preview' if (preview_target or preview_screen) else 'nothing') + \
            ('; a print job' if job else '')
        if window == 'browser':
            ok = not (preview_target or preview_screen or job) and policy is False
            want = 'nothing (PrintingEnabled false)'
        else:
            ok = bool(preview_target or preview_screen or job) and policy is True
            want = 'the print preview or a print job (PrintingEnabled true)'
        self.result(f'key {window} ctrl+p', PASS if ok else FAIL,
                    f'Ctrl+P: {what}; wanted {want}; the policy says PrintingEnabled {policy} '
                    f'(shots/{self.case}-{lab}-print.png)')


def browser(run, case, shell_line, kiosk_line):
    """The browser case (see the module's text): one PC, the stand-in, then each part with its own line. shell_line,
    kiosk_line: the console lines of the test shell and the kiosk (tccases.MARKERS)."""
    helper, names = stand_in_names(NARROW_SITES)
    if not shutil.which('openssl'):
        run.result(case, LOOK, 'harness error: no openssl on the build machine for the throwaway certificate')
        return
    p = run.pc(case, case, 'uefi', 'stick', f'{case}-disk', memory_mb=MEMORY_MB)
    p.kind, p.extra_kind = 'blank', '-'
    p.make_disks()
    tmp = tempfile.mkdtemp(prefix='tcb-', dir=run.work)
    p.start()
    try:
        if not (p.wait(shell_line, 300) and p.wait(kiosk_line, 180)):
            run.result(f'{case} setup', FAIL, 'the PC did not reach the test shell and the kiosk in time')
            return
        make_cert(tmp, names)
        push(p, bundle(tmp))
        seen = image_in_pc(p.sh(IMAGE_IN_PC, 30))
        run.result(f'{case} image', PASS if seen['version'] else FAIL,
                   f"the PC runs {seen['version'] or 'an image it cannot name'} (read in the PC: /run/live/medium/"
                   f"version; build-info.json: {seen['info'] or 'not on the medium'}); harness {harness_head()}; the "
                   "cases try this image's own extension unless a 'gate' line says the branch's was laid on")
        if not seen['version']:
            return
        b = Browser(run, case, p, helper)
        try:
            first = b.setup()
        except Exception as exc:   # noqa: BLE001
            p.shot('setup')
            run.result(f'{case} setup', LOOK, f'harness error: {tclib.one_line(str(exc))[:260]} '
                                              f'(shots/{case}-setup.png)')
            return
        rec = b.prove_recording(b.sites[0]['id'])
        run.result(f'{case} setup', PASS if rec else LOOK,
                   f"stand-in up ({NARROW_SITES} sites, the Desk stand-in, both DevTools ports; show: {first}); "
                   + ("a key typed into a site reached its recording" if rec else
                      "a key typed into a site did NOT reach its recording: the 'site got no key' checks are void"))
        for name, fn in (('name', b.name), ('buttons', b.buttons), ('ctrl-tab', b.ctrl_tab),
                         ('ctrl-backquote', b.ctrl_backquote), ('alt-space', b.alt_space), ('alt-home', b.alt_home), ('alt-backquote', b.alt_backquote),
                         ('over', b.over),
                         ('ctrl-up', b.ctrl_up), ('desk-tabs', b.desk_tabs),
                         ('desk-real', b.desk_real), ('app-keys', b.app_keys), ('mark', b.mark), ('keys', b.keys),
                         ('narrow', b.narrow), ('crash', b.crash_keys)):
            b.part(name, fn)
    finally:
        p.off()
        shutil.rmtree(tmp, ignore_errors=True)
