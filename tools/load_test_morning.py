#!/usr/bin/env python3
"""A made-up morning with up to 200 phones, against a TEST copy only (docs/sop/load-test.md, "The morning").

    python3 tools/load_test_morning.py --practise --phones 20 --ramp 20 --pause 0.5 --quiet 20 --quiet-gap 5
    python3 tools/load_test_morning.py --base http://127.0.0.1:<port> --i-may-load <test site> --keys <keys file>
    python3 tools/load_test_morning.py --base ... --i-may-load ... --keys <keys file> --clean-up
    python3 tools/load_test_morning.py --write-face face.png

Each phone, started one by one over `--ramp` seconds, does what the phone app does in the morning: the start answer
(its site list), Cockpit's cards, the Inbox, the alerts address, the check-in's step, the own check-in with a photo, a
team face check with a photo, the site map (one phone in `--map-every` also fetches the file), one approval, then a
quiet read of the Inbox every `--quiet-gap` seconds for `--quiet` seconds. Every save is sent twice under one request
ID, as after a lost answer: every other phone sends the second one while the first is still on its way.

It never sends more than `--parallel` calls at once, and stops by itself when, of the last 50 answers, more than
`--stop-errors` percent are errors or 5 percent take longer than `--stop-slow` seconds. Ctrl+C stops it too: calls on
their way end, nothing new leaves.

What the server refuses by design: the made-up accounts sign in with API keys and are no key phone, so the step, the
own check-in and the approval end at the rules (EXPECTED). Such a refusal proves nothing about doubles; the table
says how many request IDs did, and the report lists what was not measured. The photo is a drawn face, of nobody
(`face`); `--photo` takes another made-up one, never a real person's.

Where it runs: on another computer, through the operator's SSH port forward to the test server's own web port, or on the
test server itself with `--on-the-server` (last in the queue for the processor, one processor at most). It sends only to
this computer's loopback address, which is where both arrive; a public address would go through production's gateway, so
there is no way to give one. `--i-may-load` names the test site: the owner gave the day and his yes.

No real person is told: it starts only with a keys file that carries the server's own checks of that
(`custom_hr.load_test.make_accounts`, on a marked test copy only), with accounts of the made-up domain; its first calls,
one per site, must answer as a made-up account without mailbox, chat name, employee record or office role, at a site with
made-up people only; and every phone checks its own start answer the same way, or the whole run stops.
It follows no redirect and prints no address, account or key. Python's own library only.
"""
import argparse
import base64
import collections
import functools
import hashlib
import http.server
import ipaddress
import json
import math
import os
import random
import re
import secrets
import struct
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from pathlib import Path

DOMAIN = '@attendance-qa.example.net'  # face_phone.QA_DOMAIN (checked in the tests)
APP = 'erpnext_drive_integrations.'
START = APP + 'custom_hr.api.bootstrap'
CARDS = APP + 'phone_app.api.cockpit_cards'
INBOX = APP + 'notifications.api.waiting'
ALERTS = APP + 'mobile_push.api.register_device'
ALERTS_OFF = APP + 'mobile_push.api.unregister_device'
STEP = APP + 'custom_hr.api.check_in_cue'
CHECK_IN = APP + 'custom_hr.api.self_check_in'
FACE = APP + 'custom_hr.api.face_identify'
MAP = APP + 'custom_hr.site_map.site_map'
MAP_FILE = APP + 'custom_hr.site_map.site_map_file'
APPROVE = APP + 'custom_hr.api.review'
READ_S, SAVE_S = 20, 60  # the app's own limits (core CallLimits)
BUSY = 'in_progress'     # the first call still runs: the app waits 5 s and sends the same again
# Refused by design, no errors: an account without an employee record or a key phone.
EXPECTED = {(STEP, 'phone_only'), (CHECK_IN, 'no_employee'), (CHECK_IN, 'phone_only'), (APPROVE, 'phone_only')}
RULES = {STEP: 'phone_only', CHECK_IN: 'no_employee', APPROVE: 'phone_only'}  # practice, 'rules'
WINDOW, WINDOW_MIN = 50, 20


class Stopped(Exception):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None  # as the app: handed back as an error, never followed to another address


def allowed(base, i_may):
    """Why this address is refused, or None."""
    url = urllib.parse.urlsplit(base)
    host = (url.hostname or '').lower()
    if not host or url.username or url.query or url.fragment or url.path.strip('/') or url.scheme != 'http':
        return 'The address is http://127.0.0.1:<port> and nothing else.'
    try:
        loopback = ipaddress.ip_address(host).is_loopback
    except ValueError:
        loopback = host == 'localhost'
    if not loopback:
        return ('Only this computer\'s own address: reach the test server through a port forward (docs/sop/load-test.md). '
                'A public address would load production\'s gateway.')
    if not re.fullmatch(r'test[.-][a-z0-9.-]+', i_may or ''):  # as the deployment names every test site
        return 'Name the test site in --i-may-load (it begins with "test"): only on the owner\'s day and with his yes.'
    return None


def real_person(account, start):
    """Why this start answer could be, or reach, a real person; or None."""
    if start.get('user') != account['user']:
        return 'the answer is another account\'s'
    if start.get('employee') or start.get('manager') or start.get('hr') or start.get('hr_head') \
            or start.get('chat_name') or start.get('has_mailbox'):
        return 'a made-up account has an employee record, an office role, a chat name or a mailbox'
    people = [p.get('user') for s in start.get('sites') or [] for p in s.get('supervisors') or []]
    if not all(str(p).lower().endswith(DOMAIN) for p in people):
        return 'a real person leads a team at a load-test site'
    return None


@functools.lru_cache(1)
def face(width=540, height=720, seed=1):
    """A drawn grey face, of nobody, as PNG bytes of about 0.4 MB (a selfie's size). The server's face finder takes it as
    one clear face (docs/sop/load-test.md, "The made-up files")."""
    dice, cx, cy, a, b = random.Random(seed), width / 2, height * .46, width * .27, height * .29
    rows = bytearray()

    def blob(x, y, x0, y0, sx, sy):
        far = ((x - x0) / sx) ** 2 + ((y - y0) / sy) ** 2
        return math.exp(-far * 1.5) if far < 6 else 0
    for y in range(height):
        rows.append(0)
        for x in range(width):
            u, v = (x - cx) / a, (y - cy) / b
            grey = 205 - 20 * y / height                                                      # wall
            if ((x - cx) / (width * .46)) ** 2 + ((y - height * 1.08) / (height * .33)) ** 2 < 1:
                grey = 70                                                                     # shoulders
            if abs(u) < .45 and 0 < v < 1.45:
                grey = 135                                                                    # neck
            if (u / 1.12) ** 2 + ((v + .18) / 1.05) ** 2 < 1 and v < .1:
                grey = 35                                                                     # hair
            if u * u + v * v < 1 and v > -.62 + .12 * u * u:
                grey = 185 - 55 * (u * u + v * v)                                             # skin
                for side in (-1, 1):
                    s = side * u
                    grey -= 45 * blob(s, v, .42, -.12, .27, .13) + 75 * blob(s, v, .42, -.29, .26, .045)
                    eye = ((s - .42) / .19) ** 2 + ((v + .12) / .062) ** 2
                    if eye < 1:
                        grey = 40 if ((s - .42) / .085) ** 2 + ((v + .12) / .065) ** 2 < 1 else 215
                    elif eye < 1.5:
                        grey = 70
                    grey -= 60 * blob(s, v, .12, .27, .07, .035) + 18 * blob(s, v, .17, .12, .06, .25)  # nose
                grey += 22 * blob(u, v, 0, .08, .07, .25)
                grey -= 70 * blob(u, v, 0, .53, .38, .055) + 45 * blob(u, v, 0, .6, .3, .07) + 70 * blob(u, v, 0, .555, .38, .015)
            rows.append(max(0, min(255, int(grey + dice.randrange(-8, 9)))))

    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 0, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(bytes(rows), 1)) + chunk(b'IEND', b''))


def picture():
    return 'data:image/png;base64,' + base64.b64encode(face()).decode()


def photo(path):
    kind = {'.jpg': 'jpeg', '.jpeg': 'jpeg', '.png': 'png', '.webp': 'webp'}.get(Path(path).suffix.lower())
    if not kind:
        sys.exit('--photo takes a jpg, png or webp file.')
    return f'data:image/{kind};base64,' + base64.b64encode(Path(path).read_bytes()).decode()


def named(counts):
    return ', '.join(f'{kind} x{n}' for kind, n in sorted(counts.items())) or 'none'


def percentile(ordered, share):
    return ordered[max(0, math.ceil(share * len(ordered)) - 1)]


class Run:
    def __init__(self, base, args, picture_url, site=''):
        self.base, self.args, self.picture, self.site = base.rstrip('/'), args, picture_url, site
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect)
        self.slots, self.lock, self.stop = threading.Semaphore(args.parallel), threading.Lock(), threading.Event()
        self.why, self.rows, self.window = '', [], collections.deque(maxlen=WINDOW)
        self.longest_turn = self.doubles = self.files = self.failed_phones = 0
        self.proved, self.unproved = collections.Counter(), collections.Counter()  # by kind of save

    def halt(self, why):
        with self.lock:
            self.why = self.why or why
        self.stop.set()

    def pause(self, seconds, low=0.7, high=1.3):
        """The app's own spread; ends at once when the run stops."""
        if self.stop.wait(seconds * random.uniform(low, high)):
            raise Stopped

    def expected(self, method, code):
        return (method, code) in EXPECTED

    def call(self, account, kind, method, data=None, get=False, request_id=None):
        """One call as the app makes it: (status, code, message). Never more than `--parallel` at once."""
        asked = time.perf_counter()
        with self.slots:
            if self.stop.is_set():
                raise Stopped
            url, body = f'{self.base}/api/method/{method}', None
            headers = {'Authorization': f"token {account['api_key']}:{account['api_secret']}", 'Accept': 'application/json',
                       'X-App-Version': 'load-test-morning', 'X-Request-ID': request_id or secrets.token_hex(16)}
            if self.site:
                headers['Host'] = self.site
            if get:
                url += '?' + urllib.parse.urlencode(data or {})
            else:
                body = json.dumps(data or {}).encode()
                headers['Content-Type'] = 'application/json'
            request = urllib.request.Request(url, data=body, headers=headers, method='GET' if get else 'POST')
            status, code, answer, wait, began = 0, '', {}, 0, time.perf_counter()
            # ponytail: a new connection for every call (the app keeps some open): a little harder on TLS than life.
            try:
                try:
                    response = self.opener.open(request, timeout=READ_S if get else SAVE_S)
                except urllib.error.HTTPError as error:
                    response = error  # a refusal is an answer too
                with response:
                    status, raw, wait = response.status, response.read(), response.headers.get('Retry-After') or 0
            except Exception as error:  # noqa: BLE001  no answer, or one cut off: an error of the run, never its end
                status, raw, code = 0, b'', type(getattr(error, 'reason', error)).__name__
            took = time.perf_counter() - began
        if method != MAP_FILE or status != 200:
            try:
                answer = json.loads(raw or b'{}')
            except ValueError:
                code = code or ('' if status >= 300 else 'not_json')
        answer = answer if isinstance(answer, dict) else {}
        message = answer.get('message') if isinstance(answer.get('message'), dict) else {}
        code = str(code or answer.get('code') or message.get('code') or answer.get('exc_type') or status)
        bad = (status != 200 or code == 'not_json') and code != BUSY and not self.expected(method, code)
        with self.lock:
            self.longest_turn = max(self.longest_turn, began - asked)
            self.rows.append((kind, began + took, took, status, code, bad))
            # The map file's time is the line's, not the server's: it never counts as a slow answer.
            self.window.append((bad, 0 if method == MAP_FILE else took))
            window = list(self.window)
        if len(window) >= WINDOW_MIN:
            errors = 100 * sum(b for b, _ in window) / len(window)
            slow = percentile(sorted(t for _, t in window), 0.95)
            if errors > self.args.stop_errors:
                self.halt(f'{errors:.0f} % of the last {len(window)} answers were errors')
            elif slow > self.args.stop_slow:
                self.halt(f'5 % of the last {len(window)} answers took longer than {self.args.stop_slow:g} s')
        if status in (429, 503) and str(wait).isdigit():
            self.pause(min(int(wait), 1800), 1, 1)  # as the app (core SlowDown); this phone does nothing meanwhile
        return status, code, message

    def twice(self, account, kind, method, data, request_id, overlap):
        """One save sent twice under one request ID, as after a lost answer; counts what the server did twice."""
        answers = []

        def send(name):
            try:
                answers.append(self.call(account, name, method, data, request_id=request_id))
            except Stopped:
                pass
        if overlap:
            other = threading.Thread(target=send, args=(kind,), daemon=True)
            other.start()
            send(kind + ' again')
            other.join()
        else:
            send(kind)
            self.pause(self.args.pause)
            send(kind + ' again')
        for _ in range(5):
            if not any(code == BUSY for _, code, _ in answers) or self.stop.is_set():
                break
            self.pause(5)
            answers = [a for a in answers if a[1] != BUSY]
            send(kind + ' again')
        done = [message for status, _, message in answers if status == 200]
        fresh = sum(not message.get('repeated') for message in done)
        records = len({message.get('name') for message in done})
        with self.lock:
            self.doubles += max(fresh - 1, records - 1, 0)
            (self.proved if len(done) > 1 else self.unproved)[kind] += 1
        if self.stop.is_set():
            raise Stopped

    def phone(self, number, account):
        try:
            self.pause(self.args.ramp * number / self.args.phones, 1, 1)
            status, _, start = self.call(account, 'start answer', START, get=True)
            if status == 200 and (why := real_person(account, start)):
                self.halt(why)
                return
            sites = [s for s in start.get('sites') or [] if isinstance(s, dict) and s.get('supervisor')]
            if status != 200 or not sites:
                with self.lock:
                    self.failed_phones += 1
                return
            site, overlap, step = sites[0]['name'], number % 2 == 1, lambda: self.pause(self.args.pause)
            self.call(account, 'cockpit cards', CARDS, get=True)
            self.call(account, 'inbox', INBOX, get=True)
            rid = secrets.token_hex(16)
            self.twice(account, 'alerts address', ALERTS,
                       {'token': address(account), 'platform': 'android', 'request_id': rid}, rid, overlap)
            step()
            _, _, cue = self.call(account, 'check-in step', STEP)
            step()
            rid, now = secrets.token_hex(16), time.strftime('%Y-%m-%d %H:%M:%S')
            self.twice(account, 'check-in', CHECK_IN, {'payload': json.dumps({
                'site': site, 'request_id': rid, 'latitude': 0, 'longitude': 0, 'accuracy_m': 10, 'gps_captured_at': now,
                'device_captured_at': now, 'clock_offset_s': 0, 'photo': self.picture, 'cue_id': cue.get('cue_id'),
                'cue': cue.get('cue'), 'cue_result': 'passed'})}, rid, overlap)
            step()
            rid = secrets.token_hex(16)
            self.twice(account, 'face check', FACE, {'site': site, 'shift': sites[0].get('shift_now'),
                                                    'photo': self.picture, 'attempt_id': rid}, rid, overlap)
            step()
            _, _, found = self.call(account, 'site map', MAP, {'site': site}, get=True)
            if found.get('map') and number % self.args.map_every == 0:
                status, _, _ = self.call(account, 'site map file', MAP_FILE, {'site': site}, get=True)
                with self.lock:
                    self.files += status == 200
            step()
            rid = secrets.token_hex(16)
            self.twice(account, 'approval', APPROVE, {'name': 'LOAD-TEST-NO-ENTRY', 'decision': 'Approve', 'remarks': '',
                                                      'revision': 1, 'request_id': rid}, rid, overlap)
            end = time.monotonic() + self.args.quiet
            while time.monotonic() < end:
                self.pause(self.args.quiet_gap, 0.8, 1.2)
                self.call(account, 'inbox (quiet)', INBOX, get=True)
            self.call(account, 'alerts off', ALERTS_OFF, {'token': address(account)})
        except Stopped:
            pass
        except Exception as error:  # noqa: BLE001  a fault of this tool ends the run, never silently one phone
            self.halt(f'a fault in this tool: {type(error).__name__}')

    def report(self, seconds):
        kinds = collections.OrderedDict()
        for row in self.rows:
            kinds.setdefault(row[0], []).append(row)
        print(f'{"call":22}{"answers":>8}{"errors":>7}{"50%":>8}{"95%":>8}{"99%":>8}{"max":>8}  answer codes (times in ms)')
        for kind, rows in [*kinds.items(), ('ALL', self.rows)]:
            times = sorted(r[2] * 1000 for r in rows) or [0]
            codes = collections.Counter(r[4] for r in rows)
            print(f'{kind:22}{len(rows):8}{sum(r[5] for r in rows):7}' + ''.join(f'{percentile(times, p):8.0f}' for p in (.5, .95, .99, 1))
                  + ('  ' + ', '.join(f'{c} x{n}' for c, n in sorted(codes.items())) if kind != 'ALL' else ''))
        busiest = max(collections.Counter(int(r[1]) for r in self.rows).values(), default=0)
        errors = collections.Counter((r[0], r[4]) for r in self.rows if r[5])
        print(f'\nanswers per second: {len(self.rows) / max(seconds, .001):.1f} on average, {busiest} in the busiest second'
              f'\nlongest wait for one of the {self.args.parallel} places: {self.longest_turn * 1000:.0f} ms (not in the times above)'
              f'\nerrors by kind: {", ".join(f"{k} {c} x{n}" for (k, c), n in sorted(errors.items())) or "none"}'
              f'\nphones that could not start: {self.failed_phones}; site map files fetched: {self.files}'
              f'\nDOUBLES MADE BY RETRIES: {self.doubles} (proved on {sum(self.proved.values())} request IDs; '
              f'{sum(self.unproved.values())} were refused or unanswered and prove nothing)'
              f'\n  sent twice and answered twice, so checked for doubles: {named(self.proved)}'
              f'\n  sent twice and refused or unanswered, so not checked: {named(self.unproved)}'
              + ('\n  PRACTICE: these request IDs are the practice server\'s; they prove nothing about the ERP'
                 if self.args.practise else ''))

    def not_measured(self):
        """What these numbers do not say (owner, 24 December 2026)."""
        reached = {r[0].removesuffix(' again') for r in self.rows if r[3] == 200}
        by_rule = sorted({r[0].removesuffix(' again') for r in self.rows} - reached)
        print('\nNOT MEASURED BY THIS RUN'
              '\n- The gateway, its encryption, the sign-in service and the internet or phone network: the calls go straight to'
              '\n  the test server\'s own web port, and a map file\'s time is the tunnel\'s.'
              '\n- Production: these are the numbers of the test server, its size, its data and whatever else ran there.'
              '\n- The own check-in\'s photo against the person\'s own face and its saving, the step of a key phone, a decided'
              '\n  approval: the made-up accounts are no key phones and have no employee record.'
              + ('' if all(self.proved[k] for k in ('check-in', 'approval')) and not self.args.practise else
                 '\n- Whether the ERP saves a check-in or an approval once when it is sent twice.')
              + f'\n- Only refused by the rules or failed, so timed only up to there: {", ".join(by_rule) or "nothing"}.'
              + ('' if self.files else '\n- The site map\'s file: no phone fetched it.')
              + '\n- Alerts arriving on a phone, mail, chat, calls, the office pages, weak signal, waiting work sent later,'
              '\n  a phone\'s first sign-up, and face downloads (tools/load_test_field.py times those).')


def address(account):
    """A made-up alerts address, the same at every run, so --clean-up finds it. Google knows no such phone."""
    return 'LOAD-TEST:' + hashlib.sha256(account['user'].encode()).hexdigest() * 2


# ---------- the practice server: this computer only, made-up answers ----------

class Practice(http.server.ThreadingHTTPServer):
    """Keeps each request ID once, as custom_hr/request_log.py does. `fault`: 'double' forgets the IDs, 'errors' and
    'slow' answer so, 'rules' refuses what the real server refuses a made-up account, 'real' names a real person at the
    site (the tests)."""
    daemon_threads, request_queue_size = True, 128

    def __init__(self, fault='', delay=0.03):
        super().__init__(('127.0.0.1', 0), Answers)
        self.fault, self.delay, self.kept, self.records, self.lock = fault, delay, {}, 0, threading.Lock()
        self.busy = self.most = 0
        self.base = f'http://127.0.0.1:{self.server_address[1]}'
        threading.Thread(target=self.serve_forever, daemon=True).start()


class Answers(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def handle_one(self):
        me, method = self.server, self.path.split('?')[0].rsplit('/', 1)[-1]
        raw = self.rfile.read(int(self.headers.get('Content-Length') or 0))
        user = self.headers.get('Authorization', '').removeprefix('token ').split(':')[0]
        with me.lock:
            me.busy += 1
            me.most = max(me.most, me.busy)
        time.sleep(1.5 if me.fault == 'slow' else me.delay * random.uniform(.5, 2))
        if me.fault == 'errors' and method != START:
            status, answer = 500, {'exc_type': 'MadeUpError'}
        elif me.fault == 'rules' and method in RULES:
            status, answer = 417, {'code': RULES[method]}
        elif method == MAP_FILE:
            status, answer = 200, os.urandom(2 << 20)
        elif method in (ALERTS, CHECK_IN, FACE, APPROVE):
            data = json.loads(raw)
            data = json.loads(data['payload']) if 'payload' in data else data
            rid, digest = data.get('request_id') or data.get('attempt_id'), hashlib.sha256(raw).digest()
            with me.lock:
                kept = None if me.fault == 'double' else me.kept.get(rid)
                if kept is None:
                    me.records += 1
                    me.kept[rid] = digest, {'name': f'MADE-UP-{me.records}', 'request_id': rid}
            if kept and kept[0] != digest:
                status, answer = 417, {'code': 'request_id_mismatch'}
            else:
                status, answer = 200, dict(kept[1], repeated=True) if kept else me.kept[rid][1]
        else:
            status, answer = 200, {
                START: {'user': user, 'employee': None, 'sites': [{
                    'name': 'MADE-UP-SITE', 'supervisor': True, 'shift_now': 'Day',
                    'supervisors': [{'user': 'pm@company.example' if me.fault == 'real' else user}]}]},
                STEP: {'cue_id': secrets.token_hex(16), 'cue': 'blink', 'expires_in_s': 120},
                MAP: {'ok': True, 'map': {'version': 1}}}.get(method, {'ok': True, 'items': []})
        body = answer if isinstance(answer, bytes) else json.dumps(answer if status != 200 else {'message': answer}).encode()
        with me.lock:
            me.busy -= 1
        self.send_response(status)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST = handle_one


def number(low, high, kind=int):
    def read(text):
        value = kind(text)
        if not low <= value <= high:
            raise argparse.ArgumentTypeError(f'from {low} to {high}')
        return value
    return read


def main(argv=None):
    parser = argparse.ArgumentParser(description='A made-up morning with up to 200 phones, against a test copy only.')
    where = parser.add_mutually_exclusive_group(required=True)
    where.add_argument('--practise', action='store_true', help='against a small made-up server on this computer')
    where.add_argument('--base', help='http://127.0.0.1:<port>: this end of the port forward, or the test server itself')
    where.add_argument('--write-face', metavar='FILE', help='only write the made-up face to a new png file, to look at it')
    parser.add_argument('--i-may-load', metavar='TEST SITE', help='the test site\'s name: the owner gave the day and his yes')
    parser.add_argument('--on-the-server', action='store_true',
                        help='this is the test server itself: run last in the queue and on one processor only')
    parser.add_argument('--keys', help='the keys file of custom_hr.load_test.make_accounts')
    parser.add_argument('--phones', type=number(1, 200), default=10,
                        help='how many phones (10: the first real run is a small one)')
    parser.add_argument('--parallel', type=number(1, 200), default=20, help='never more calls at once (default 20)')
    parser.add_argument('--ramp', type=number(0, 7200, float), default=900, help='seconds until the last phone starts (900)')
    parser.add_argument('--pause', type=number(0, 600, float), default=3, help='seconds between two steps of a phone (3)')
    parser.add_argument('--quiet', type=number(0, 7200, float), default=300, help='seconds of quiet reading at the end (300)')
    parser.add_argument('--quiet-gap', type=number(1, 3600, float), default=60, help='seconds between two quiet reads (60)')
    parser.add_argument('--map-every', type=number(1, 200), default=10, help='one phone in so many fetches the map file (10)')
    parser.add_argument('--photo', help='a made-up face (jpg, png, webp), never a real person')
    parser.add_argument('--stop-errors', type=number(0, 50, float), default=5, help='stop above this percent of errors (5)')
    parser.add_argument('--stop-slow', type=number(.1, 60, float), default=10, help='stop when 5 %% take longer, seconds (10)')
    parser.add_argument('--clean-up', action='store_true', help='only take the made-up alerts addresses away again')
    args = parser.parse_args(argv)
    if args.write_face:
        with open(args.write_face, 'xb') as out:
            out.write(face())
        return 0
    if args.on_the_server:
        if not (hasattr(os, 'nice') and hasattr(os, 'sched_setaffinity')):
            parser.error('--on-the-server needs Linux.')
        os.nice(10)
        os.sched_setaffinity(0, {max(os.sched_getaffinity(0))})
    site = args.i_may_load or ''
    if args.practise:
        server = Practice()
        base = server.base
        users = [{'user': f'fake-load-supervisor{i:02d}{DOMAIN}', 'api_key': f'fake-load-supervisor{i:02d}{DOMAIN}',
                  'api_secret': 'none'} for i in range(1, args.phones + 1)]
    else:
        base = args.base
        if refused := allowed(base, args.i_may_load):
            parser.error(refused)
        if not args.keys:
            parser.error('--keys is needed.')
        keys = json.loads(Path(args.keys).read_text(encoding='utf-8'))
        proof = keys.get('proof') or {}
        if proof.get('mail_muted') is not True or proof.get('notice_rules') != 0 or proof.get('told_before_commit') != 0:
            parser.error('the keys file does not carry the server\'s checks that no real person is told; make the accounts '
                         'again with this version of custom_hr.load_test.make_accounts.')
        users = keys['users'][:args.phones]
        if len(users) < args.phones:
            parser.error(f'the keys file has {len(users)} accounts; ask for as many with --phones, or make more.')
    if any(not str(u.get('user')).lower().endswith(DOMAIN) for u in users):
        parser.error('only accounts of the made-up domain are used; the keys file has another one.')
    run = Run(base, args, photo(args.photo) if args.photo else picture(), site)
    # One call per site first, one by one: the server must know the made-up accounts, which production never does.
    for user in {u.get('site'): u for u in reversed(users)}.values():
        status, code, start = run.call(user, 'first look', START, get=True)
        if status != 200 or (code := real_person(user, start)):
            print(f'refused: this server does not answer as a made-up account ({code}). Nothing was saved.')
            return 2
    run.rows.clear()
    run.window.clear()
    began, own = time.perf_counter(), time.process_time()
    if args.clean_up:
        try:
            for user in users:
                run.call(user, 'alerts off', ALERTS_OFF, {'token': address(user)})
        except Stopped:
            print(f'STOPPED EARLY: {run.why}. Run it again later.')
        run.report(time.perf_counter() - began)
        return 2 if run.why else 0
    threads = [threading.Thread(target=run.phone, args=(i, u), daemon=True) for i, u in enumerate(users)]
    for thread in threads:
        thread.start()
    try:
        while any(thread.is_alive() for thread in threads):
            time.sleep(.2)
    except KeyboardInterrupt:
        run.halt('stopped by hand')
        for thread in threads:
            thread.join(SAVE_S)
    seconds = time.perf_counter() - began
    print(f'{args.phones} made-up phones, at most {args.parallel} calls at once, {seconds:.0f} s'
          + (' (PRACTICE: numbers of this computer, not of the ERP)' if args.practise else ''))
    run.report(seconds)
    own = time.process_time() - own
    print(f'this script used {own:.1f} s of processor time, {100 * own / max(seconds, .001):.0f} % of one processor'
          + (' OF THE TEST SERVER, taken from the ERP it measured' if args.on_the_server else ''))
    run.not_measured()
    if args.practise:
        print(f'practice server: {server.records} saves kept, at most {server.most} calls at once')
        server.shutdown()
    if run.why:
        print(f'STOPPED EARLY: {run.why}. Run again with --clean-up when the server is well.')
        return 2
    return 3 if run.doubles or run.failed_phones else 0


if __name__ == '__main__':
    sys.exit(main())
