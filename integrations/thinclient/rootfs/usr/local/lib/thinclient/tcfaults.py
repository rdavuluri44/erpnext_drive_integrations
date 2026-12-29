"""Fault reports of the thin client (P198; owner, 28 December 2026: "build a feature for tc and wc to send logs
automatically when something unusual happens"; docs/guides/fault-logs.md, section 3, and the shared contract,
integrations/desktop-client/CONTRACT.md section 23).

What went wrong on this PC goes to the ERP by itself, from the system side (thinclient-faults, root), never through a
page: the kind, the part, the time, the memory and what happened in the ten minutes before, as fixed codes
(`EVENTS`, a part of the ERP's fault_logs/events.json), and up to 40 technical lines that `tctech.clean` lets through
(the ERP's tech.py, carried unchanged). Never a line of our own log, a text, an address, a file name, a title or a
person's name: what is not in the form cannot leak.

The call: POST <site>/api/method/erpnext_drive_integrations.fault_logs.api.report, without a sign-in, {report, key,
signature}: the signature is this start's session key (tcproof, the same key the session proof uses) over three lines
joined by a line feed: `pc-fault-v1`, the site, the SHA-256 of `report` in hex. Without a key that counts, the open Work
session's ticket goes instead ({report, ticket}), and then no technical line. Neither: the report waits.

Kept as the guide says: 20 reports at most for 7 days on this device's TC_DATA (in memory without it); the same kind and
part once in 10 minutes (what comes in between raises `again`); each class within its own hours and days (serious 6 and
30, a website 2 and 6, everything else 6 and 30); the serious ones first, and dropped last. The answers: 200 ok, or
bad_request, too_big, too_old, off: deleted; 429: this one waits an hour, the next goes; 403 not_known: all wait an hour,
or until the key counts or somebody signs in; anything else, or no network: after 1, 5 and 15 minutes, then each hour.
A fault of the reporting itself is never reported.

Personal (Guest): only that it hung (`screen_frozen`, `page_hung`), part `browser`, `up_s` 0, no memory, codes or
lines. Nothing is noted while it runs, and all that was noted before is forgotten when it ends, so no later report
holds anything from before its end (and never the codes personal_started or personal_ended).

This module is the logic only; thinclient-faults gives it the clock, the store, the key, the ticket and the network.
Written with AI assistance (Claude).
"""
import hashlib
import json
import os
import re
import secrets
import ssl
import threading
import time
import urllib.error
import urllib.request
from collections import deque

import tctech

CALL = '/api/method/erpnext_drive_integrations.fault_logs.api.report'
DOCUMENT = 'pc-fault-v1'
CLIENT = 'thin'
KINDS = ('screen_frozen', 'page_hung', 'page_crashed', 'program_crashed', 'graphics_crashed', 'helper_crashed',
         'out_of_memory', 'start_failed', 'sign_in_failed', 'update_failed', 'network_drops', 'box_waits')
PARTS = ('screen', 'desk', 'editor', 'drive', 'mail', 'chat', 'documents', 'browser', 'rights', 'sign_in', 'start',
         'update', 'network', 'node', 'graphics', 'program', 'unknown')
MODES = ('work', 'personal', 'none')
HANGS = ('screen_frozen', 'page_hung')          # all that Personal may send
SERIOUS = ('screen_frozen', 'program_crashed', 'start_failed', 'sign_in_failed', 'update_failed')
ALLOWED = {'serious': (6, 30), 'other': (6, 30), 'website': (2, 6)}     # reports an hour and a day, as the ERP counts
ORDER = ('serious', 'other', 'website')         # sent first, dropped last
KEPT = 20
MINUTE, HOUR, DAY = 60, 3600, 86400
WEEK = 7 * DAY
AGAIN = 10 * MINUTE                             # the same kind and part once in so long
BEFORE = 10 * MINUTE                            # what happened so long before goes with a report
EVENTS_MOST = 200
LINES_MOST = tctech.LINES_MOST                  # 40
REPORT_MOST = 32 * 1024
BODY_MOST = 80 * 1024
UP_MOST = 366 * DAY
NUMBER_MOST = 2 ** 31 - 1
TRIES = (MINUTE, 5 * MINUTE, 15 * MINUTE, HOUR)
DONE = ('bad_request', 'too_big', 'too_old', 'off')      # the ERP will never take this one
POST_SECONDS = 20
ID = re.compile(r'^[0-9a-f]{32}\Z')
NAME = re.compile(r'^[a-z][a-z0-9-]{0,62}\Z')
VERSION = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,39}\Z')
MOMENT = '%Y-%m-%dT%H:%M:%SZ'
# The codes this thin client names (each is in the ERP's fault_logs/events.json; tests/fixtures/fault_logs_events.json
# is its copy). Never personal_started or personal_ended: what came before a Personal session's end is forgotten here.
EVENTS = frozenset((
    'other', 'program_started', 'program_ended', 'signed_in', 'signed_out', 'sign_in_failed', 'page_answers',
    'page_crashed', 'network_lost', 'network_back', 'node_ended', 'helper_crashed', 'graphics_crashed',
    'graphics_hang', 'memory_low', 'memory_killed', 'disk_error', 'usb_plugged', 'usb_unplugged', 'display_changed',
    'slept', 'woke', 'update_failed',
))
# What the kiosk's helper may say (thinclient-consent-host, from the consent extension's watch of its own pages).
FROM_KIOSK = ('beat', 'hung', 'back', 'crashed', 'box', 'sign_in')
KIOSK_PARTS = ('desk', 'editor', 'sign_in', 'start')


def kind_class(kind, part):
    return 'serious' if kind in SERIOUS else 'website' if part == 'browser' else 'other'


def stamp(wall):
    return time.strftime(MOMENT, time.gmtime(wall))


def sha256(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def signed_text(origin, report):
    """The bytes the key signs: three lines joined by a line feed, none after the last (the ERP's rules.signed_text)."""
    return '\n'.join((DOCUMENT, origin, sha256(report))).encode('utf-8')


def whole(value, most, least=0):
    try:
        number = int(round(float(value)))
    except (TypeError, ValueError, OverflowError):
        return least
    return max(least, min(most, number))


def from_kiosk(msg):
    """The kiosk helper's word, in its fixed form, or None: {what, part?, open?, n?}. Nothing else passes."""
    if not isinstance(msg, dict) or msg.get('what') not in FROM_KIOSK:
        return None
    what = msg['what']
    out = {'what': what}
    if what in ('hung', 'back', 'crashed'):
        if msg.get('part') not in KIOSK_PARTS:
            return None
        out['part'] = msg['part']
    if what == 'box':
        if not isinstance(msg.get('open'), bool):
            return None
        out['open'] = msg['open']
    if what == 'sign_in' and type(msg.get('n')) is int and 0 <= msg['n'] <= 999:
        out['n'] = msg['n']
    if what == 'beat' and type(msg.get('pid')) is int and 0 < msg['pid'] <= NUMBER_MOST:
        out['pid'] = msg['pid']
    return out


# ---------- what the logs say, as codes ----------

# Kernel lines (the journal's kernel transport). Each gives an event code and, for some, a fault; the line itself goes
# only through tctech.clean.
_KERNEL = (
    (re.compile(r'\boom-kill:.*\btask_memcg=([^,\s]*)'), 'memory_killed', 'oom'),
    (re.compile(r'(?:Memory cgroup out of memory|Out of memory): Killed process'), 'memory_killed', None),
    (re.compile(r'invoked oom-killer|page allocation failure'), 'memory_low', None),
    (re.compile(r'\[drm\] GPU HANG|context reset due to GPU hang|GPU reset begin|\*ERROR\* ring \S+ timeout|'
                r'Resetting (?:chip|\S+) for '), 'graphics_hang', ('graphics_crashed', 'graphics')),
    (re.compile(r'I/O error, dev |Buffer I/O error on dev|SQUASHFS error|critical (?:medium|target) error|'
                r'ata\d+: exception|nvme \S+: (?:I/O \d+ QID \d+ timeout|controller is down)'), 'disk_error', None),
    (re.compile(r'usb \S+: new \S+ USB device number'), 'usb_plugged', None),
    (re.compile(r'usb \S+: USB disconnect'), 'usb_unplugged', None),
    (re.compile(r'PM: suspend entry'), 'slept', None),
    (re.compile(r'PM: suspend exit'), 'woke', None),
)
# Which unit's memory ran out, by the kernel's oom-kill line (task_memcg): the part a fault names.
OOM_PARTS = {'thinclient-kiosk.service': 'desk', 'thinclient-web.service': 'browser',
             'thinclient-personal.service': 'personal'}


def kernel_line(text):
    """(event code or None, fault (kind, part) or None) of one kernel line."""
    if not isinstance(text, str):
        return None, None
    for form, code, fault in _KERNEL:
        found = form.search(text)
        if not found:
            continue
        if fault == 'oom':
            unit = found.group(1).rsplit('/', 1)[-1]
            part = OOM_PARTS.get(unit, 'program')
            return code, (None if part == 'personal' else ('out_of_memory', part))
        return code, fault
    return None, None


# The Desk's browser and the Web app's browser write to the journal (their units' output); sway too, in the kiosk's.
BROWSER_ENDED = re.compile(r'^thinclient-kiosk-browser: ended (\d{1,3})$')     # the sway configuration's exec line
_BROWSER = (
    (re.compile(r'GPU process exited unexpectedly|GPU process isn\'t usable|GPU process launch failed'),
     'graphics_crashed', ('graphics_crashed', 'graphics')),
    (re.compile(r'The GPU process hung'), 'graphics_hang', ('graphics_crashed', 'graphics')),
    (re.compile(r'Network service crashed|Failed to launch child process'), 'helper_crashed',
     ('helper_crashed', 'program')),
    (re.compile(r'out_of_memory\.cc|Memory pressure level: critical'), 'memory_low', None),
    (re.compile(r'\[wlr\].*(?:GPU reset|Renderer lost)'), 'graphics_hang', ('graphics_crashed', 'graphics')),
    (re.compile(r'Output \S+ (?:added|removed)'), 'display_changed', None),
)


def browser_line(text):
    """(event code or None, number or None, fault (kind, part) or None) of a line of the kiosk's or the Web app's
    unit. The kiosk browser's end is ('program_ended', its exit status, a crash when it is not 0); whether it was
    stopped on purpose is for the caller to tell."""
    if not isinstance(text, str):
        return None, None, None
    ended = BROWSER_ENDED.match(text.strip())
    if ended:
        status = int(ended.group(1))
        return 'program_ended', status, (None if status == 0 else ('program_crashed', 'program'))
    for form, code, fault in _BROWSER:
        if form.search(text):
            return code, None, fault
    return None, None, None


# systemd's own lines about our units (the journal's lines of PID 1).
STOPPING = re.compile(r'^Stopping (\S+\.service)\b')
STARTED = re.compile(r'^Started (\S+\.service)\b')
EXITED = re.compile(r'^(\S+\.service): Main process exited, code=(\w+), status=(\d+)')
FAILED = re.compile(r"^(\S+\.service): Failed with result '([a-z-]+)'")
KIOSK, WEB = 'thinclient-kiosk.service', 'thinclient-web.service'
# Our programs that run all the time: one that ends by itself is a helper that crashed. The node's are the private
# network's. thinclient-faults is not here: a fault of the reporting itself is never reported.
HELPERS = {
    'thinclient-web-ctl.service': 'program', 'thinclient-profile-ctl.service': 'program',
    'thinclient-downloads.service': 'program', 'thinclient-desk.service': 'program', 'thinclient-lock.service': 'program',
    'thinclient-sound.service': 'program', 'thinclient-power.service': 'program',
    'thinclient-localsend.service': 'program', 'thinclient-vnc.service': 'program',
    'thinclient-web-helper.service': 'program', 'thinclient-settings-watch.service': 'program',
    'thinclient-usb.service': 'program',
    'thinclient-tailnet.service': 'node', 'thinclient-tailscaled.service': 'node',
}
QUIT_SIGNALS = (1, 2, 9, 13, 15)       # HUP, INT, KILL, PIPE, TERM: ended from outside, not by itself


def systemd_line(text, unit=''):
    """What systemd says of one of our units: ('stopping' | 'started' | 'exited' | 'failed', unit, (code, status) or
    result), or None."""
    if not isinstance(text, str):
        return None
    for name, form in (('stopping', STOPPING), ('started', STARTED)):
        found = form.match(text)
        if found:
            return name, found.group(1), None
    found = EXITED.match(text)
    if found:
        return 'exited', found.group(1), (found.group(2), int(found.group(3)))
    found = FAILED.match(text)
    if found:
        return 'failed', found.group(1), found.group(2)
    return None


def unit_fault(said):
    """The fault of systemd's line (systemd_line), or None, before the caller's check that no stop was asked: the
    compositor (the kiosk's main process) or the Web app's browser killed by a signal of its own; a helper failed."""
    if not said:
        return None
    what, unit, detail = said
    if what == 'exited' and unit in (KIOSK, WEB):
        code, status = detail
        by_itself = (code in ('killed', 'dumped') and status not in QUIT_SIGNALS) or (code == 'exited' and unit == WEB
                                                                                  and status not in (0, 143))
        if by_itself:
            return ('program_crashed', 'screen' if unit == KIOSK else 'browser')
    if what == 'failed' and unit in HELPERS and detail not in ('success', 'exit-code-success'):
        return ('helper_crashed', HELPERS[unit])
    return None


def helper_code(unit):
    return 'node_ended' if HELPERS.get(unit) == 'node' else 'helper_crashed'


# ---------- what this start was, for the next one ----------

START_WAIT = 3 * MINUTE    # a start that never showed the kiosk for so long did not start (shorter: switched off)


def after_start(before, running, told=()):
    """What the start before this one leaves to report: [(kind, part, version, at)]. `before` is its mark ({version,
    began, seen, up, offered}); `running` this start's version. start_failed: it never showed the kiosk (or a desk's
    host screen) for START_WAIT. update_failed: it had written a new version for the next start (`offered`), and this
    start runs another one, once for each version (`told`)."""
    out = []
    if not isinstance(before, dict):
        return out
    version = before.get('version') if isinstance(before.get('version'), str) and VERSION.match(before['version']) else ''
    began, seen = before.get('began'), before.get('seen')
    if (version and before.get('up') is False and isinstance(began, (int, float)) and isinstance(seen, (int, float))
            and seen - began >= START_WAIT):
        out.append(('start_failed', 'start', version, seen))
    offered = before.get('offered')
    if (isinstance(offered, str) and VERSION.match(offered) and offered != running and offered != version
            and offered not in told and running):
        out.append(('update_failed', 'update', running, seen if isinstance(seen, (int, float)) else None))
    return out


# ---------- signs that the screen stands still, the network drops, a box waits ----------

EVERY = 5
STOOD = 30           # seconds without an answer: the screen stands still
DROPS, DROPS_IN = 5, 30 * MINUTE
BOX_WAITS = 5 * MINUTE


class Stalls:
    """screen_frozen from two signs, each told once until it answers again: sway's IPC does not answer (part screen),
    or the Desk's browser stops its beat while its helper still runs (part desk). A gap in the rounds longer than three
    rounds (the PC slept, or this program stood still) starts both anew."""

    def __init__(self):
        self.sway_from = None
        self.sway_told = False
        self.beat_at = None
        self.beat_pid = None
        self.beat_told = False
        self.ticked = None

    def tick(self, now):
        if self.ticked is not None and now - self.ticked > 3 * EVERY:
            self.sway_from = now if self.sway_from is not None else None
            self.beat_at = now if self.beat_at is not None else None
        self.ticked = now

    def sway(self, now, answered):
        """answered: True, False (connected, no answer in time), None (no sway: not frozen, it is not there)."""
        if answered is not False:
            self.sway_from, self.sway_told = None, False
            return None
        if self.sway_from is None:
            self.sway_from = now
        if not self.sway_told and now - self.sway_from >= STOOD:
            self.sway_told = True
            return ('screen_frozen', 'screen')
        return None

    def beat(self, now, pid=None):
        self.beat_at, self.beat_pid, self.beat_told = now, pid, False

    def beats(self, now, helper_alive, sway_fine):
        """helper_alive(pid): whether the kiosk's helper that beat last still runs (a new browser starts a new one)."""
        if self.beat_at is None or self.beat_told or not sway_fine or now - self.beat_at < STOOD:
            return None
        if not helper_alive(self.beat_pid):
            self.beat_at = None
            return None
        self.beat_told = True
        return ('screen_frozen', 'desk')


class Drops:
    """network_drops: the network was there and went DROPS times within DROPS_IN; the events network_lost and _back."""

    def __init__(self):
        self.up = None
        self.lost = []

    def route(self, now, up):
        """[event codes], fault or None."""
        if self.up is None or up == self.up:
            self.up = up
            return [], None
        self.up = up
        if up:
            return ['network_back'], None
        self.lost = [t for t in self.lost if now - t < DROPS_IN] + [now]
        if len(self.lost) >= DROPS:
            self.lost = []
            return ['network_lost'], ('network_drops', 'network')
        return ['network_lost'], None


class Box:
    """box_waits: a message box in the Desk's window has been open for BOX_WAITS, and somebody then clicks (the
    caller looks again a moment later, so a click that answered the box does not count). Once for each box."""

    def __init__(self):
        self.since = None
        self.told = False
        self.number = 0

    def opened(self, now):
        if self.since is None:
            self.since, self.told = now, False
            self.number += 1

    def closed(self):
        self.since, self.told = None, False

    def watching(self, now):
        """Whether clicks are looked at now (the pointer's buttons only, while a box is that old)."""
        return self.since is not None and not self.told and now - self.since >= BOX_WAITS

    def clicked(self, now):
        """The number of the box to look at again, or None."""
        return self.number if self.watching(now) else None

    def still(self, number):
        if self.since is not None and not self.told and number == self.number:
            self.told = True
            return True
        return False


# ---------- the network ----------

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def post(origin, body, timeout=POST_SECONDS):
    """(status, code): one POST to the ERP, the normal TLS check, no cookie, no redirect followed. code: 'ok', the
    ERP's code (its answer's message.code), or ''. (0, '') without an answer."""
    opener = urllib.request.build_opener(_NoRedirect(), urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    request = urllib.request.Request(origin + CALL, data=body.encode('utf-8'), method='POST',
                                     headers={'Content-Type': 'application/json', 'Accept': 'application/json'})
    try:
        with opener.open(request, timeout=timeout) as response:
            status, said = response.status, response.read(8192)
    except urllib.error.HTTPError as error:
        status = error.code
        try:
            said = error.read(8192)
        except OSError:
            said = b''
    except (OSError, ValueError):
        return 0, ''
    try:
        message = json.loads(said.decode('utf-8')).get('message')
    except (UnicodeDecodeError, ValueError, AttributeError):
        message = None
    if isinstance(message, dict) and message.get('ok') is True:
        return status, 'ok'
    if isinstance(message, dict) and isinstance(message.get('code'), str):
        return status, message['code']
    return status, ''


def within(fn, seconds, default):
    """fn() when it returns within `seconds`, else `default` (connect, TLS, sending and reading together)."""
    box = {}

    def run():
        try:
            box['value'] = fn()
        except Exception:   # noqa: BLE001 a failure of the reporting is no fault of its own
            box['value'] = default
    worker = threading.Thread(target=run, daemon=True)
    worker.start()
    worker.join(seconds)
    return default if worker.is_alive() else box.get('value', default)


# ---------- the reports ----------

class Faults:
    """The reports of this start. Every function given:
        origin() -> 'https://<site>' or ''      name() -> this thin client's node name or ''
        mode() -> 'work' | 'personal' | 'none'   memory() -> {total_mb, free_mb, app_mb?}
        sign(bytes) -> {key, signature} or None  ticket() -> {ticket, device} or None
        post(origin, body) -> (status, code)     write(path, text), read(path) -> text or ''
    clock: the wall clock (seconds); mono: the monotonic clock the journal's lines are timed by; uptime: seconds since
    this start."""

    def __init__(self, store, version, origin, name, mode=None, memory=None, sign=None, ticket=None, post_fn=None,
                 clock=time.time, mono=time.monotonic, uptime=None, write=None, read=None):
        self.store, self.version = store, version if isinstance(version, str) and VERSION.match(version) else 'unknown'
        self.origin, self.name = origin, name
        self.mode = mode or (lambda: 'none')
        self.memory = memory or (lambda: {})
        self.sign = sign or (lambda data: None)
        self.ticket = ticket or (lambda: None)
        self.post = post_fn or post
        self.clock, self.mono = clock, mono
        self.uptime = uptime or (lambda: 0)
        self.write = write or _write
        self.read = read or _read
        self.lock = threading.RLock()
        self.events = deque()      # (mono, code, n)
        self.lines = deque()       # (mono, source, line)
        self.quiet = False         # Personal runs: nothing is noted
        self.queue, self.sent, self.held = [], [], {}
        self.last = {}             # 'kind part' -> {mono, id, again}
        self.tries = 0
        self.wake = threading.Event()
        try:
            kept = json.loads(self.read(store) or '{}')
        except ValueError:
            kept = {}
        if isinstance(kept, dict):
            if isinstance(kept.get('queue'), list):
                self.queue = [r for r in kept['queue'] if _waiting_ok(r)][-KEPT:]
            if isinstance(kept.get('sent'), list):
                self.sent = [s for s in kept['sent'] if isinstance(s, list) and len(s) == 2 and s[0] in ALLOWED
                             and isinstance(s[1], (int, float))]

    # ---- what happened before

    def _trim(self, rows, now, most):
        while rows and (len(rows) > most or now - rows[0][0] > BEFORE):
            rows.popleft()

    def note(self, code, n=None, at=None):
        """An event code (not one of ours: 'other'), with a number where one belongs to it."""
        with self.lock:
            if self.quiet:
                return
            now = self.mono() if at is None else at
            self.events.append((now, code if code in EVENTS else 'other', whole(n, NUMBER_MOST) if n is not None
                                else None))
            self._trim(self.events, max(now, self.mono()), EVENTS_MOST)

    def tech(self, source, text, at=None):
        """A technical line, only as tctech.clean gives it back (else nothing of it is kept)."""
        line = tctech.clean(source, text)
        if not line:
            return
        with self.lock:
            if self.quiet:
                return
            now = self.mono() if at is None else at
            self.lines.append((now, source, line))
            self._trim(self.lines, max(now, self.mono()), 4 * LINES_MOST)

    def personal(self, on):
        """Personal began or ended: from its start nothing is noted, and at its end all that was noted is forgotten
        (the ERP drops what came before a Personal session's end; this thin client never sends it)."""
        with self.lock:
            if on or self.quiet:
                self.events.clear()
                self.lines.clear()
            self.quiet = bool(on)

    # ---- a fault

    def happened(self, kind, part, at=None, at_mono=None, version=None, up_s=None, mode=None, with_log=True):
        """Keeps a report of this fault, or raises `again` of the one of 10 minutes ago. Its id, or None (not a
        kind this form knows, or not one Personal may send)."""
        if kind not in KINDS or part not in PARTS:
            return None
        with self.lock:
            mode = mode or ('personal' if self.quiet else self.mode())
            if mode not in MODES:
                mode = 'none'
            if mode == 'personal':
                if kind not in HANGS:
                    return None
                part, with_log, up_s = 'browser', False, 0
            now_mono = self.mono() if at_mono is None else at_mono
            key = f'{kind} {part}'
            last = self.last.get(key)
            if last and 0 <= now_mono - last['mono'] < AGAIN:
                waits = next((r for r in self.queue if r['id'] == last['id']), None)
                if waits:
                    waits['again'] = min(9999, waits['again'] + 1)
                    self._keep()
                else:
                    last['again'] += 1
                return last['id']
            report = {'v': 1, 'id': secrets.token_hex(16), 'client': CLIENT,
                      'version': version if isinstance(version, str) and VERSION.match(version) else self.version,
                      'at': float(self.clock() if at is None else at), 'kind': kind, 'part': part, 'mode': mode,
                      'again': min(9999, last['again']) if last else 0,
                      'up_s': whole(self.uptime() if up_s is None else up_s, UP_MOST)}
            if with_log:
                report['log'] = [_event(now_mono, e) for e in self.events if 0 <= now_mono - e[0] <= BEFORE][-EVENTS_MOST:]
                report['tech'] = [{'s': whole(now_mono - m, BEFORE), 'f': f, 't': t} for m, f, t in self.lines
                                  if 0 <= now_mono - m <= BEFORE][-LINES_MOST:]
                memory = _memory(self.memory())
                if memory:
                    report['mem'] = memory
            self.last[key] = {'mono': now_mono, 'id': report['id'], 'again': 0}
            self.queue.append(report)
            if len(self.queue) > KEPT:     # too many wait: the oldest of the least serious class goes
                least = next(c for c in reversed(ORDER) if any(kind_class(r['kind'], r['part']) == c for r in self.queue))
                self.queue.remove(next(r for r in self.queue if kind_class(r['kind'], r['part']) == least))
            self._keep()
        self.soon()
        return report['id']

    def _keep(self):
        try:
            self.write(self.store, json.dumps({'queue': self.queue, 'sent': self.sent}, separators=(',', ':')))
        except OSError:
            pass      # a full or missing disk: it is sent all the same, or lost

    @property
    def waiting(self):
        return len(self.queue)

    # ---- sending

    def soon(self):
        """Something changed for the better (a fault, the key counts, somebody signed in): try at once."""
        self.tries = 0
        self.wake.set()

    def _later(self):
        wait = TRIES[min(self.tries, len(TRIES) - 1)]
        self.tries += 1
        return wait

    def _free(self, of, now):
        mine = sorted(t for c, t in self.sent if c == of)
        hour = [t for t in mine if now - t < HOUR]
        an_hour, a_day = ALLOWED[of]
        return max(now, hour[-an_hour] + HOUR if len(hour) >= an_hour else 0,
                   mine[-a_day] + DAY if len(mine) >= a_day else 0)

    def text(self, report, now, name, tech=True):
        """The report as it goes: its name, its times by this clock, at most 32 KB (the oldest codes go first)."""
        out = {k: v for k, v in report.items() if k != 'tech' or tech}
        out.update(name=name, at=stamp(min(report['at'], now)), now=stamp(now))
        if not out.get('tech'):
            out.pop('tech', None)
        if not out.get('log'):
            out.pop('log', None)
        while True:
            text = json.dumps(out, separators=(',', ':'))
            if len(text.encode('utf-8')) <= REPORT_MOST:
                return text
            if out.get('tech'):
                out['tech'] = out['tech'][len(out['tech']) // 4 + 1:] or None
                if not out['tech']:
                    out.pop('tech')
            elif out.get('log'):
                out['log'] = out['log'][len(out['log']) // 4 + 1:]
                if not out['log']:
                    out.pop('log')
            else:
                return text

    def send_one(self):
        """Sends the next report that may go. The seconds until the next try (0: at once)."""
        with self.lock:
            now = self.clock()
            fresh = [r for r in self.queue if abs(now - r['at']) <= WEEK]
            if len(fresh) != len(self.queue):
                self.queue = fresh
                self._keep()
            if not self.queue:
                return HOUR
            self.sent = [s for s in self.sent if 0 <= now - s[1] < DAY]
            self.held = {k: t for k, t in self.held.items() if t > now}

            def when(r):
                return max(self._free(kind_class(r['kind'], r['part']), now), self.held.get(r['id'], 0))
            ordered = [r for c in ORDER for r in self.queue if kind_class(r['kind'], r['part']) == c]
            report = next((r for r in ordered if when(r) <= now), None)
            if report is None:
                return max(1, min(when(r) for r in self.queue) - now)
        origin, name = self.origin(), self.name()
        if not origin or not name or not NAME.match(name):
            return self._later()
        text = self.text(report, now, name)
        signed = self.sign(signed_text(origin, text))
        if signed and isinstance(signed.get('key'), str) and isinstance(signed.get('signature'), str):
            body = {'report': text, 'key': signed['key'], 'signature': signed['signature']}
        else:
            ticket = self.ticket()
            if not (isinstance(ticket, dict) and isinstance(ticket.get('ticket'), str) and ticket['ticket']
                    and ticket.get('device') == name):
                return self._later()
            body = {'report': self.text(report, now, name, tech=False), 'ticket': ticket['ticket']}  # no lines with it
        raw = json.dumps(body, separators=(',', ':'))
        if len(raw.encode('utf-8')) > BODY_MOST:
            with self.lock:
                self._drop(report['id'])
            return 0
        status, code = within(lambda: self.post(origin, raw), POST_SECONDS + 5, (0, ''))
        with self.lock:
            if (status == 200 and code == 'ok') or code in DONE:
                self._drop(report['id'])
                if status == 200:
                    self.sent.append([kind_class(report['kind'], report['part']), now])
                    self._keep()
                self.tries = 0
                return 0
            if status == 429:
                self.held[report['id']] = now + HOUR      # this one waits an hour; the next may go
                return 0
            if code == 'not_known':
                return HOUR       # not approved (any more, or yet): soon() when the key counts or somebody signs in
            return self._later()

    def _drop(self, report_id):
        self.queue = [r for r in self.queue if r['id'] != report_id]
        self._keep()

    def run(self, stop=None):
        """The sender: one report at a time, waiting as the answers say, woken by soon()."""
        while stop is None or not stop.is_set():
            try:
                wait = self.send_one()
            except Exception:   # noqa: BLE001 a fault of the reporting itself is never reported
                wait = self._later()
            self.wake.wait(wait)
            self.wake.clear()


def _event(now_mono, row):
    at, code, n = row
    out = {'s': whole(now_mono - at, BEFORE), 'e': code}
    if n is not None and code != 'other':
        out['n'] = n
    return out


def _memory(found):
    if not isinstance(found, dict):
        return None
    out = {k: whole(found[k], NUMBER_MOST) for k in ('total_mb', 'free_mb', 'app_mb') if found.get(k) is not None}
    return out or None


def _waiting_ok(report):
    return (isinstance(report, dict) and isinstance(report.get('id'), str) and ID.match(report['id'])
            and isinstance(report.get('at'), (int, float)) and report.get('kind') in KINDS
            and report.get('part') in PARTS and type(report.get('again')) is int)


def _read(path):
    try:
        with open(path, encoding='utf-8') as handle:
            return handle.read(1 << 20)
    except OSError:
        return ''


def _write(path, text):
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    fd = os.open(path + '.new', os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as handle:
        handle.write(text)
    os.replace(path + '.new', path)


# ---------- the PC ----------

def memory(meminfo='/proc/meminfo', cgroup='/sys/fs/cgroup/system.slice/thinclient-kiosk.service/memory.current'):
    """{total_mb, free_mb (what the kernel says is available), app_mb (the kiosk's: the Desk's browser and sway)}."""
    out = {}
    try:
        with open(meminfo, encoding='ascii') as handle:
            for line in handle:
                key, _, rest = line.partition(':')
                if key in ('MemTotal', 'MemAvailable') and rest.split():
                    out['total_mb' if key == 'MemTotal' else 'free_mb'] = int(rest.split()[0]) // 1024
    except (OSError, ValueError):
        pass
    try:
        with open(cgroup, encoding='ascii') as handle:
            out['app_mb'] = int(handle.read(64).strip()) // (1024 * 1024)
    except (OSError, ValueError):
        pass
    return out


def uptime(path='/proc/uptime'):
    try:
        with open(path, encoding='ascii') as handle:
            return float(handle.read(64).split()[0])
    except (OSError, ValueError, IndexError):
        return 0


def default_route(path='/proc/net/route', path6='/proc/net/ipv6_route'):
    """Whether this PC has a way out (a default route, IPv4 or IPv6, on a device other than the private network's)."""
    try:
        with open(path, encoding='ascii') as handle:
            for line in handle.readlines()[1:]:
                parts = line.split()
                if len(parts) > 7 and parts[1] == '00000000' and parts[7] == '00000000' and not parts[0].startswith('tailscale'):
                    return True
    except (OSError, IndexError):
        pass
    try:
        with open(path6, encoding='ascii') as handle:
            for line in handle:
                parts = line.split()
                if len(parts) == 10 and parts[0] == '0' * 32 and parts[1] == '00' and parts[9] != 'lo' \
                        and not parts[9].startswith('tailscale'):
                    return True
    except OSError:
        pass
    return False


def running_version(line=None, medium='/run/live/medium'):
    """This start's build ID (its slot's version file, as thinclient-stick writes it), else its short number
    (tcshort; a desk VM's host's), with a dash for the space, else 'unknown'."""
    import tcshort
    if line is None:
        line = tcshort._read('/proc/cmdline', 65536)
    words = dict(w.split('=', 1) for w in line.split() if '=' in w)
    folder = medium
    if words.get('tc_route') == 'desktop':
        folder = os.path.join(medium, tcshort.DESKTOP_DIRS.get(words.get('tc_slot') or 'A', 'live'))
    if tcshort.KERNEL_KEY not in words:
        build = tcshort._read(os.path.join(folder, 'version'), 128).strip()
        if VERSION.match(build):
            return build
    short = tcshort.running(line, medium).replace(' ', '-')
    return short if VERSION.match(short) else 'unknown'


# Pointer devices (box_waits): only their buttons are read, never a key; a device with letter keys is never opened.
BTN_LEFT, BTN_RIGHT, BTN_TOUCH, KEY_A = 0x110, 0x111, 0x14a, 30
EV_KEY = 1


def has_bit(words, bit, word_bits=64):
    parts = (words or '').split()
    at = len(parts) - 1 - bit // word_bits
    try:
        return at >= 0 and bool(int(parts[at], 16) >> (bit % word_bits) & 1)
    except ValueError:
        return False


def pointer_devices(root='/sys/class/input', dev='/dev/input'):
    """The event devices with a pointer's or a touch screen's button and without letter keys."""
    out = []
    try:
        names = sorted(n for n in os.listdir(root) if re.fullmatch(r'event\d{1,4}', n))
    except OSError:
        return out
    for name in names:
        try:
            with open(os.path.join(root, name, 'device', 'capabilities', 'key'), encoding='ascii') as handle:
                keys = handle.read(4096)
        except OSError:
            continue
        if (has_bit(keys, BTN_LEFT) or has_bit(keys, BTN_TOUCH)) and not has_bit(keys, KEY_A):
            out.append(os.path.join(dev, name))
    return out


def presses(data, size, unpack):
    """How many button presses (left, right, touch) are in these input events; nothing else of them is looked at."""
    count = 0
    for at in range(0, len(data) - size + 1, size):
        kind, code, value = unpack(data[at:at + size])[-3:]
        if kind == EV_KEY and code in (BTN_LEFT, BTN_RIGHT, BTN_TOUCH) and value == 1:
            count += 1
    return count
