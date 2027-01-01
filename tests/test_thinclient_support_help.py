""""Get help" on the thin client (P198, P347; owner, 26 December 2026; integrations/desktop-client/CONTRACT.md, section
17): the gate's two ERP calls (`view` and `answer`, signed with this start's session key; the signatures checked here
with the contract's key of section 14), the ERP's answers (allowed, not allowed, no answer, the 50-second rule, the
60-minute limit), the order of a view (support-open, view, the person's click, answer, only then the relay), the relay's
tag, the attempt (a counter in place of the one-time secret; owner, 27 December 2026) and the consent channel's
messages. The gate, tcsupport and tccover are imported for real from the image's own files; only the network, the ERP,
the relay and wayvnc are faked. Written with AI assistance (Claude)."""
import importlib.machinery
import importlib.util
import json
import os
import shutil
import socket
import struct
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / 'integrations/thinclient/rootfs/usr/local/lib/thinclient'
sys.path.insert(0, str(LIB))
import tcproof  # noqa: E402
import tcsupport  # noqa: E402

GATE = ROOT / 'integrations/thinclient/rootfs/usr/local/sbin/thinclient-vnc-gate'
loader = importlib.machinery.SourceFileLoader('thinclient_vnc_gate_help', str(GATE))
spec = importlib.util.spec_from_loader(loader.name, loader)
gate_module = importlib.util.module_from_spec(spec)
loader.exec_module(gate_module)

# CONTRACT.md section 14's key (section 17 gives no test values of its own)
PRIVATE = bytes([0x07]) * 32
KEY = 'ea4a6c63e29c520abef5507b132ec5f9954776aebebe7b92421eea691446d22c'
SITE = 'https://desk.example.com'
MACHINE_KEY = 'b' * 32
NAME = 'thinclient-a1b2c3'
VIEW = '0123456789abcdef0123456789abcdef'   # section 17: 32 lower-case hex
OTHER = 'fedcba9876543210fedcba9876543210'
HELPER = 'A Helper'
ATTEMPT = 3   # the ERP's attempt (owner, 27 December 2026: a counter in place of the one-time secret)
RELAY = 'support-relay.nodes.example.net'   # the ERP's `relay`: the relay's full name on the private network
API = SITE + '/api/method/erpnext_drive_integrations.support_help.device_api.'


class Refused(Exception):
    pass


class FakeProof:
    """Stands in for P394's tcproof (site, node_device, sign_with_session_key, Refused) with the contract's key."""
    Refused = Refused

    def __init__(self, counted=True):
        self.counted = counted
        self.key = Ed25519PrivateKey.from_private_bytes(PRIVATE)

    def site(self, desk):
        return SITE if desk == SITE + '/app' else ''

    def node_device(self):
        return NAME

    def sign_with_session_key(self, data):
        if not self.counted:
            raise Refused('no-key')
        return {'key': KEY, 'signature': self.key.sign(data).hex()}


class FakeERP:
    """The ERP's device_api as the contract says: checks the signature of the five or seven lines with the kept key;
    `allowed` and `helper` can be changed while a test runs; each challenge counts once."""

    def __init__(self, allowed=True, helper=HELPER, silent=False, seconds=3600):
        self.allowed, self.helper, self.silent, self.seconds = allowed, helper, silent, seconds
        self.public = Ed25519PublicKey.from_public_bytes(bytes.fromhex(KEY))
        self.calls, self.answers, self.issued, self.n = [], [], set(), 0
        self.allowed_at = None   # `seconds` counts down from the allow, as the ERP's time left does
        self.attempt = ATTEMPT   # sent while `allowed` is true; 0 with `allowed: false`
        self.relay = RELAY       # sent while `allowed` is true
        self.allow_after = None  # an Event: the reply to `answer` waits for it (a slow ERP)
        self.refuse_allow = False
        self.answer_seconds = None   # the ERP's time for the question; None leaves it out
        self.lock = threading.Lock()

    def __call__(self, url, body, timeout):
        fields = json.loads(body)
        if url == API + 'answer' and self.allow_after is not None:
            self.allow_after.wait(5)
        with self.lock:
            self.calls.append((url, fields))
            if self.silent:
                return 502, b''
            if url == API + 'view':
                lines = ['tc-support-view-v1', SITE, fields['machine_key'], fields['name'], fields['view']]
            else:
                lines = ['tc-support-answer-v1', SITE, fields['machine_key'], fields['name'], fields['view'],
                         fields['challenge'], fields['answer']]
            try:
                self.public.verify(bytes.fromhex(fields['signature']), '\n'.join(lines).encode())
            except Exception:   # noqa: BLE001
                return 200, json.dumps({'message': {'ok': False, 'code': 'bad_proof'}}).encode()
            if url == API + 'view':
                self.n += 1
                challenge = f'{self.n:064x}'
                self.issued.add(challenge)
                allowed = bool(self.answers) and self.answers[-1] == 'allow'
                extra = {} if self.answer_seconds is None else {'answer_seconds': self.answer_seconds}
                return 200, json.dumps({'message': {**extra,
                    'ok': True, 'allowed': self.allowed, 'state': 'allowed' if allowed else 'taken',
                    'helper': self.helper, 'kind': 'work', 'until': 1798000000 if allowed else 0,
                    'seconds': max(0.0, self.seconds - (time.monotonic() - self.allowed_at)) if allowed else 0,
                    'attempt': self.attempt if self.allowed else 0, 'relay': self.relay if self.allowed else '',
                    'challenge': challenge}}).encode()
            if fields['challenge'] not in self.issued:
                return 200, json.dumps({'message': {'ok': False, 'code': 'bad_proof'}}).encode()
            self.issued.discard(fields['challenge'])
            if self.refuse_allow:
                return 200, json.dumps({'message': {'ok': False, 'code': 'not_allowed'}}).encode()
            self.answers.append(fields['answer'])
            if fields['answer'] == 'allow':
                self.allowed_at = time.monotonic()
            return 200, json.dumps({'message': {'ok': True}}).encode()

    def views(self):
        return [c for c in self.calls if c[0].endswith('.view')]


def asker(erp, counted=True):
    return tcsupport.Asker(proof=FakeProof(counted), machine_key_fn=lambda: MACHINE_KEY,
                           desk_url_fn=lambda: SITE + '/app', post_fn=erp, seconds=2)


class TheBytes(unittest.TestCase):
    def test_the_view_and_answer_lines(self):
        self.assertEqual(tcsupport.view_text(SITE, MACHINE_KEY, NAME, VIEW),
                         f'tc-support-view-v1\n{SITE}\n{MACHINE_KEY}\n{NAME}\n{VIEW}'.encode())
        self.assertEqual(tcsupport.answer_text(SITE, MACHINE_KEY, NAME, VIEW, 'c' * 64, 'ended:time_limit'),
                         f'tc-support-answer-v1\n{SITE}\n{MACHINE_KEY}\n{NAME}\n{VIEW}\n{"c" * 64}\n'
                         'ended:time_limit'.encode())

    def test_the_calls_as_sent_and_checked_by_the_erp(self):
        erp = FakeERP()
        ask = asker(erp)
        got = ask.view(VIEW)
        self.assertEqual(got['result'], 'allowed')
        self.assertEqual((got['helper'], got['attempt'], got['relay'], got['state']), (HELPER, ATTEMPT, RELAY, 'taken'))
        url, fields = erp.calls[0]
        self.assertEqual(url, API + 'view')
        self.assertEqual(sorted(fields), ['machine_key', 'name', 'signature', 'view'])
        self.assertEqual(ask.answer(VIEW, got['challenge'], 'allow'), 'ok')
        url, fields = erp.calls[1]
        self.assertEqual(url, API + 'answer')
        self.assertEqual(sorted(fields), ['answer', 'challenge', 'machine_key', 'name', 'signature', 'view'])
        self.assertEqual(ask.answer(VIEW, got['challenge'], 'allow'), 'bad_proof', 'a challenge counts once')

    def test_what_is_never_signed(self):
        ask = asker(FakeERP())
        for view in ('', 'a b', 'x\n', 'a' * 141, None, '-lead', 'HR-0001', VIEW.upper(), VIEW[:31], VIEW + 'a',
                     VIEW[:31] + '\n'):
            self.assertEqual(ask.view(view)['result'], 'no key', view)
        for answer in ('maybe', 'ended:', 'ended:whatever', 'accept'):
            self.assertEqual(ask.answer(VIEW, 'c' * 64, answer), 'no key', answer)
        for challenge in ('c c', 'c' * 63, 'C' * 64, 'g' * 64, 'c' * 65):
            self.assertEqual(ask.answer(VIEW, challenge, 'allow'), 'no key', challenge)
        for answer in ('allow', 'decline', 'no_answer', 'ended:lost', 'ended:cover_failed'):
            self.assertTrue(tcsupport.answer_ok(answer), answer)

    def test_no_session_key_means_no_view(self):
        erp = FakeERP()
        self.assertEqual(asker(erp, counted=False).view(VIEW)['result'], 'no key')
        self.assertEqual(erp.calls, [], 'nothing is sent without the key')
        no_site = tcsupport.Asker(proof=FakeProof(), machine_key_fn=lambda: MACHINE_KEY, desk_url_fn=lambda: '',
                                  post_fn=erp)
        self.assertEqual(no_site.view(VIEW)['result'], 'no key')

    def test_the_answers(self):
        def body(message):
            return json.dumps({'message': message}).encode()
        self.assertEqual(tcsupport.read_view(200, body({'ok': True, 'allowed': False}))['result'], 'refused')
        no = tcsupport.read_view(200, body({'ok': True, 'allowed': False, 'attempt': 0}))
        self.assertEqual((no['result'], no['attempt']), ('refused', 0), 'allowed false: the ERP\'s own no, not an attempt')
        for code in tcsupport.CODES:
            self.assertEqual(tcsupport.read_view(200, body({'ok': False, 'code': code}))['result'], code)
        for status, raw in ((500, body({'ok': True, 'allowed': True})), (200, b'<html>'), (200, body('x')),
                            (200, body({'ok': True})), (200, body({'ok': False, 'code': 'other'})), (302, b'')):
            self.assertEqual(tcsupport.read_view(status, raw)['result'], 'none', (status, raw))
        odd = tcsupport.read_view(200, body({'ok': True, 'allowed': True, 'helper': 'x\u202ey', 'attempt': ATTEMPT,
                                             'relay': RELAY, 'challenge': 'a b', 'until': True, 'seconds': -1}))
        self.assertEqual((odd['result'], odd['helper'], odd['attempt'], odd['challenge'], odd['until'],
                          odd['seconds']), ('allowed', '', ATTEMPT, '', None, None))
        good = tcsupport.read_view(200, body({'ok': True, 'allowed': True, 'until': 1798000000, 'seconds': 120,
                                              'attempt': 9999, 'relay': RELAY}))
        self.assertEqual((good['until'], good['seconds'], good['attempt']), (1798000000, 120, 9999))
        self.assertEqual(tcsupport.read_reply(200, body({'ok': True})), 'ok')
        self.assertEqual(tcsupport.read_reply(200, body({'ok': False, 'code': 'bad_proof'})), 'bad_proof')
        self.assertEqual(tcsupport.read_reply(404, b''), 'none')

    def test_allowed_without_a_usable_attempt_is_no_view(self):
        # Owner, 27 December 2026: the attempt replaces the one-time secret; without one no relay can be told apart.
        def body(message):
            return json.dumps({'message': message}).encode()
        for attempt in (0, -1, 10000, '3', True, False, 3.0, None, [3]):
            got = tcsupport.read_view(200, body({'ok': True, 'allowed': True, 'helper': HELPER, 'attempt': attempt}))
            self.assertEqual((got['result'], got['attempt']), ('no attempt', 0), attempt)
        missing = tcsupport.read_view(200, body({'ok': True, 'allowed': True, 'helper': HELPER,
                                                 'secret_sha256': 'ab' * 32}))
        self.assertEqual(missing['result'], 'no attempt', 'secret_sha256 is no longer read')
        self.assertNotIn('secret_sha256', missing)
        for attempt in (1, 2, 9999):
            self.assertEqual(tcsupport.read_view(200, body({'ok': True, 'allowed': True, 'attempt': attempt,
                                                            'relay': RELAY}))['attempt'], attempt)

    def test_allowed_without_a_usable_relay_name_is_no_view(self):
        # Contract section 17 after the security review (27 December 2026): the relay the ERP names, by its full name.
        def body(message):
            return json.dumps({'message': message}).encode()
        for relay in (None, '', 'relay', 'Support-Relay.nodes.example.net', 'relay.example.net.', 'relay..example.net',
                      '.relay.example.net', 'relay_1.example.net', 'relay 1.example.net', 'a' * 64 + '.example.net',
                      ('a' * 60 + '.') * 4 + 'abcdefghijk', True, 7, ['relay.example.net'], 'relay.exam\u0131ple.net'):
            got = tcsupport.read_view(200, body({'ok': True, 'allowed': True, 'helper': HELPER, 'attempt': ATTEMPT,
                                                 'relay': relay}))
            self.assertEqual((got['result'], got['relay']), ('no relay', ''), relay)
        for relay in (RELAY, 'a.b', 'relay-1.x9', ('a' * 60 + '.') * 4 + 'abcdefghi'):
            self.assertTrue(tcsupport.relay_ok(relay), relay)
            got = tcsupport.read_view(200, body({'ok': True, 'allowed': True, 'attempt': ATTEMPT, 'relay': relay}))
            self.assertEqual((got['result'], got['relay']), ('allowed', relay))
        no = tcsupport.read_view(200, body({'ok': True, 'allowed': False, 'attempt': 0}))
        self.assertEqual((no['result'], no['relay']), ('refused', ''), 'allowed false needs no relay')

    def test_whois_gives_the_full_node_name_comparable_with_the_relay(self):
        done = mock.Mock(returncode=0, stdout=json.dumps({'Node': {
            'Name': 'Support-Relay.Nodes.Example.Net.', 'ComputedName': 'support-relay', 'Tags': ['tag:support-relay']}}))
        with mock.patch.object(gate_module.subprocess, 'run', return_value=done):
            who = gate_module.whois('100.64.0.9')
        self.assertEqual((who['name'], who['node'], who['tags']), (RELAY, 'support-relay', ['tag:support-relay']))
        self.assertEqual(tcsupport.node_name('relay.example.net..'), 'relay.example.net.', 'one dot only')
        self.assertEqual(tcsupport.node_name(None), '')
        with mock.patch.object(gate_module.subprocess, 'run', side_effect=OSError):
            self.assertEqual(gate_module.whois('100.64.0.9')['name'], '')

    def test_the_relays_first_line(self):
        self.assertEqual(tcsupport.relay_line(f'support-v1 {VIEW} 1'), (VIEW, 1))
        self.assertEqual(tcsupport.relay_line(f'support-v1 {VIEW} 9999'), (VIEW, 9999))
        for line in (f'support-v1 {VIEW} 0', f'support-v1 {VIEW} 03', f'support-v1 {VIEW} 10000', f'support-v1 {VIEW} -1',
                     f'support-v1 {VIEW} +1', f'support-v1 {VIEW}  1', f'support-v1 {VIEW} 1 ', f'support-v1 {VIEW}',
                     f'support-v1 {VIEW} \u0661', f'support-v1 {VIEW} {"ab" * 32}', f'support-v2 {VIEW} 1',
                     f'support-v1 {VIEW.upper()} 1', f'support-v1 {VIEW[:31]} 1', f'support-v1  {VIEW} 1', '', None):
            self.assertIsNone(tcsupport.relay_line(line), line)
        self.assertTrue(tcsupport.attempt_ok(1) and tcsupport.attempt_ok(9999))
        for attempt in (0, 10000, True, '1', 1.0, None):
            self.assertFalse(tcsupport.attempt_ok(attempt), attempt)

    def test_a_slow_erp_is_no_answer(self):
        def slow(url, body, timeout):
            time.sleep(1.5)
            return 200, b''
        ask = tcsupport.Asker(proof=FakeProof(), machine_key_fn=lambda: MACHINE_KEY,
                              desk_url_fn=lambda: SITE + '/app', post_fn=slow, seconds=0.3)
        started = time.monotonic()
        self.assertEqual(ask.view(VIEW)['result'], 'none')
        self.assertLess(time.monotonic() - started, 1.0)

    @unittest.skipUnless(shutil.which('openssl'), 'openssl (the image has it; CI has it)')
    def test_tcproof_signs_with_the_real_session_key(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        key = os.path.join(tmp, 'session-key.pem')
        Path(key).write_bytes(tcproof.pem_from_raw(PRIVATE))
        state = os.path.join(tmp, 'session-key.json')
        Path(state).write_text(json.dumps({'key': key, 'public': KEY, 'accepted': 'tpm'}), encoding='utf-8')
        erp = FakeERP()
        with mock.patch.object(tcproof, 'STATE', state), mock.patch.object(tcproof, 'node_device', lambda: NAME), \
                mock.patch.object(tcproof, 'OPENSSL', shutil.which('openssl')):
            ask = tcsupport.Asker(proof=tcproof, machine_key_fn=lambda: MACHINE_KEY,
                                  desk_url_fn=lambda: 'https://Desk.Example.com/app', post_fn=erp)
            got = ask.view(VIEW)
            self.assertEqual(got['result'], 'allowed', 'the ERP checked the signature with the kept key')
            self.assertEqual(ask.answer(VIEW, got['challenge'], 'allow'), 'ok')
            self.assertIs(tcsupport.Asker().proof, tcproof, 'the gate signs with tcproof itself')


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def view_answer(result, challenge='c' * 64, helper=HELPER):
    out = tcsupport.empty_view(result)
    if result == 'allowed':
        out.update(helper=helper, attempt=ATTEMPT, relay=RELAY)
    out['challenge'] = challenge
    return out


class WatchTiming(unittest.TestCase):
    def test_no_usable_answer_ends_50_seconds_after_the_last_yes_was_asked(self):
        clock = Clock()
        answers = [view_answer('allowed'), view_answer('none'), view_answer('not_available')]
        watch = tcsupport.Watch(lambda: answers.pop(0), clock=clock)
        watch.question()
        clock.now += 20
        watch.question()
        clock.now += 20
        watch.question()
        self.assertEqual(watch.reason(), '')
        clock.now += 9.9
        self.assertEqual(watch.reason(), '')
        clock.now += 0.1
        self.assertEqual(watch.reason(), 'no answer from the ERP')

    def test_allowed_false_or_not_known_ends_at_once(self):
        for result in ('refused', 'not_known'):
            watch = tcsupport.Watch(lambda r=result: view_answer(r))
            watch.question()
            self.assertEqual(watch.reason(), 'not allowed')

    def test_a_challenge_counts_once_and_only_while_fresh(self):
        clock = Clock()
        watch = tcsupport.Watch(lambda: view_answer('allowed', challenge='d' * 64), clock=clock)
        watch.question()
        self.assertEqual(watch.take_challenge(), 'd' * 64)
        self.assertEqual(watch.take_challenge(), '', 'used')
        watch.question()
        clock.now += tcsupport.CHALLENGE_USE
        self.assertEqual(watch.take_challenge(), '', 'too old to reach the ERP in time')

    def test_the_contracts_numbers(self):
        self.assertEqual((tcsupport.ASK_SECONDS, tcsupport.EVERY_SECONDS, tcsupport.GRACE_SECONDS,
                          tcsupport.CHALLENGE_SECONDS, tcsupport.VIEW_MINUTES), (10, 20, 50, 60, 60))
        self.assertLess(tcsupport.CHALLENGE_USE, tcsupport.CHALLENGE_SECONDS)
        for minutes, expected in ((60, 60), (480, 60), (5, 5), (30, 30)):
            self.assertEqual(gate_module.view_minutes({'max_session_minutes': minutes}), expected)


class FakeShare:
    def __init__(self):
        self.terminated = False

    def terminate(self):
        self.terminated = True


class Desk(threading.Thread):
    """The consent extension's side of consent.sock: reads the gate's messages and answers like the person would."""

    def __init__(self, conn, click=None, end_after=None):
        super().__init__(daemon=True)
        self.conn, self.click, self.end_after = conn, click, end_after
        self.seen = []

    def send(self, msg):
        self.conn.sendall((json.dumps(msg) + '\n').encode())

    def run(self):
        buffer = b''
        try:
            while True:
                chunk = self.conn.recv(4096)
                if not chunk:
                    return
                buffer += chunk
                while b'\n' in buffer:
                    line, buffer = buffer.split(b'\n', 1)
                    msg = json.loads(line)
                    self.seen.append(msg)
                    if msg['type'] == 'request' and self.click:
                        self.send({'type': 'answer', 'id': msg['id'], 'answer': self.click})
                    if msg['type'] == 'active' and self.end_after is not None:
                        time.sleep(self.end_after)
                        self.send({'type': 'end'})
        except OSError:
            return

    def types(self):
        return [m['type'] for m in self.seen]

    def wait_for(self, kind, seconds=3):
        until = time.monotonic() + seconds
        while time.monotonic() < until:
            found = [m for m in self.seen if m['type'] == kind]
            if found:
                return found
            time.sleep(0.02)
        return []


def server_side(sock, rects=0):
    """A tiny wayvnc: the RFB 3.8 opening with security None, a 4x2 screen, 32 bits; answers each update request with
    one Raw rectangle of the whole screen in white. Runs until the socket closes."""
    def run():
        try:
            sock.sendall(b'RFB 003.008\n')
            sock.recv(12)
            sock.sendall(b'\x01\x01')
            sock.recv(1)
            sock.sendall(b'\0\0\0\0')
            sock.recv(1)
            fmt = struct.pack('>BBBBHHHBBB3x', 32, 24, 0, 1, 255, 255, 255, 16, 8, 0)
            sock.sendall(struct.pack('>HH', 4, 2) + fmt + struct.pack('>I', 6) + b'WayVNC')
            while True:
                kind = sock.recv(1)
                if not kind:
                    return
                if kind == b'\x03':
                    sock.recv(9)
                    sock.sendall(struct.pack('>BxH', 0, 1) + struct.pack('>HHHHi', 0, 0, 4, 2, 0) + b'\xff' * 32)
                elif kind == b'\x02':
                    count = struct.unpack('>xH', sock.recv(3))[0]
                    sock.recv(4 * count)
                elif kind == b'\x00':
                    sock.recv(19)
        except OSError:
            return
    threading.Thread(target=run, daemon=True).start()


class GateFlow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.log = os.path.join(self.tmp.name, 'support-log.jsonl')
        self.screen = gate_module.Screen()
        self.shares, self.desks = [], []
        self.tags = ['tag:support-relay']
        self.relay_name = RELAY   # the network's own name for the dialling node (whois, Node.Name, made comparable)

    def desk(self, **kw):
        ours, theirs = socket.socketpair()
        self.screen.add(ours)
        d = Desk(theirs, **kw)
        d.start()
        time.sleep(0.05)
        return d

    def gate(self, erp, timeout=2, every=0.1, grace=0.5, wayvnc=None, focus=None):
        def share(_path):
            proc = FakeShare()
            self.shares.append(proc)
            return proc
        g = gate_module.Gate(
            self.screen, {'consent_timeout_seconds': timeout, 'max_session_minutes': 60}, NAME, asker=asker(erp),
            whois_fn=lambda ip: {'node': 'relay', 'address': ip, 'name': self.relay_name, 'tags': list(self.tags)},
            share_fn=share,
            record_fn=lambda e: gate_module.record(e, self.log), connect_fn=lambda _p: wayvnc,
            desk_fn=lambda: self.desks.append('desk'), focus_fn=focus, every=every, grace=grace)
        return g

    def entries(self):
        with open(self.log, encoding='utf-8') as handle:
            return [json.loads(line) for line in handle]

    def answers(self):
        return [e['answer'] for e in self.entries()]

    def wait_state(self, g, state, seconds=3):
        until = time.monotonic() + seconds
        while time.monotonic() < until:
            s = g.session
            if s is not None and s.state == state:
                return s
            time.sleep(0.02)
        self.fail(f'the view never reached {state}')

    def relay(self, g, line=None, peer='relay-peer'):
        """The relay dials the port: its first line, then the picture's protocol. Returns (our end, the record)."""
        ours, theirs = socket.socketpair()
        if line is not False:
            ours.sendall((line or f'support-v1 {VIEW} {ATTEMPT}\n').encode())
        entry = g.relay(theirs, peer)
        return ours, entry

    def test_the_order_view_then_the_person_then_answer_then_the_relay(self):
        erp = FakeERP()
        desk = self.desk(click='accept', end_after=0.4)
        gate_end, wayvnc = socket.socketpair()
        server_side(gate_end)
        g = self.gate(erp, wayvnc=wayvnc)
        _early, early = self.relay(g)
        self.assertEqual(early['answer'], 'refused: no view open', 'no view yet: the relay is refused')
        thread = g.open(VIEW)
        session = self.wait_state(g, 'allowed')
        request = desk.wait_for('request')[0]
        self.assertEqual((request['who'], request['device'], request['timeout']), (HELPER, NAME, 2))
        self.assertEqual(erp.answers, ['allow'], 'the allow reached the ERP before the relay is taken')
        self.assertEqual(self.desks, ['desk'], 'the Desk comes to the front before the question')
        viewer, entry = self.relay(g)
        self.assertEqual(entry['answer'], 'relay connected')
        viewer.settimeout(3)
        self.assertEqual(viewer.recv(12), b'RFB 003.008\n', 'the picture flows only now')
        thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertTrue(self.shares[0].terminated)
        self.assertEqual(erp.answers, ['allow', 'ended:ended_person'])
        self.assertEqual(desk.wait_for('support-ended')[0]['reason'], 'ended_person')
        types = desk.types()
        self.assertEqual(types.index('request') < types.index('active'), True)
        self.assertIn('ended', types)
        self.assertEqual(desk.wait_for('strip')[0], {'type': 'strip', 'covered': True}, 'a view starts covered')
        states = desk.wait_for('support-state')
        self.assertEqual(states[0], {'type': 'support-state', 'state': 'taken', 'helper': HELPER})
        self.assertIsNone(g.session)
        self.assertEqual(session.used, True)
        self.assertEqual(self.answers()[:3], ['refused: no view open', 'allow', 'relay connected'])
        self.assertEqual(self.answers()[-1], 'session over (ended by the person)')

    def test_not_allowed_the_person_sees_nothing(self):
        erp = FakeERP(allowed=False)
        desk = self.desk(click='accept')
        g = self.gate(erp)
        g.open(VIEW).join(3)
        self.assertNotIn('request', desk.types())
        self.assertEqual(desk.wait_for('support-ended')[0]['reason'], 'not_allowed')
        self.assertEqual(self.answers(), ['refused: not allowed'])
        self.assertEqual(erp.answers, [])

    def test_no_answer_from_the_erp_the_person_sees_nothing(self):
        desk = self.desk(click='accept')
        g = self.gate(FakeERP(silent=True))
        g.open(VIEW).join(3)
        self.assertNotIn('request', desk.types())
        self.assertEqual(desk.wait_for('support-ended')[0]['reason'], 'lost')
        self.assertEqual(self.entries()[0]['erp'], 'none')

    def test_without_the_session_key_no_view(self):
        erp = FakeERP()
        desk = self.desk(click='accept')
        g = gate_module.Gate(self.screen, {'consent_timeout_seconds': 2, 'max_session_minutes': 60}, NAME,
                             asker=asker(erp, counted=False), record_fn=lambda e: gate_module.record(e, self.log),
                             desk_fn=lambda: None)
        g.open(VIEW).join(3)
        self.assertEqual(erp.calls, [])
        self.assertNotIn('request', desk.types())
        self.assertEqual(self.entries()[0]['erp'], 'no key')

    def test_decline_and_no_answer_are_sent_and_the_relay_never_gets_in(self):
        for click, timeout, answer, reason in (('decline', 2, 'decline', 'declined'), (None, 0.3, 'no_answer', 'no_answer')):
            with self.subTest(click=click):
                self.screen = gate_module.Screen()
                erp = FakeERP()
                desk = self.desk(click=click)
                g = self.gate(erp, timeout=timeout)
                g.open(VIEW).join(4)
                self.assertEqual(erp.answers, [answer])
                self.assertEqual(desk.wait_for('support-ended')[0]['reason'], reason)
                _v, entry = self.relay(g)
                self.assertEqual(entry['answer'], 'refused: no view open')
                self.assertEqual(self.shares, [])

    def test_nobody_at_the_screen_is_no_answer(self):
        erp = FakeERP()
        g = self.gate(erp)
        g.open(VIEW).join(3)
        self.assertEqual(erp.answers, ['no_answer'])

    def test_the_relay_must_carry_the_tag(self):
        erp = FakeERP()
        self.desk(click='accept')
        g = self.gate(erp)
        g.open(VIEW)
        self.wait_state(g, 'allowed')
        for tags in ([], ['tag:admin'], ['tag:thinclient']):
            self.tags = tags
            _v, entry = self.relay(g)
            self.assertEqual(entry['answer'], 'refused: not the relay', tags)
        self.assertFalse(g.session.used, 'a refused caller uses up nothing')
        g.message({'type': 'support-close'})

    def test_only_the_relay_the_erp_names_connects(self):
        # Security review (27 December 2026): a stray node that was given the tag is not the relay.
        erp = FakeERP()
        self.desk(click='accept')
        gate_end, wayvnc = socket.socketpair()
        server_side(gate_end)
        g = self.gate(erp, wayvnc=wayvnc)
        thread = g.open(VIEW)
        session = self.wait_state(g, 'allowed')
        for name in ('other-node.nodes.example.net', '', 'support-relay', 'support-relay.nodes.example.net.evil'):
            self.relay_name = name
            _v, entry = self.relay(g, False)   # refused before any first line is read
            self.assertEqual(entry['answer'], 'refused: not the relay', name)
        self.assertFalse(session.used, 'a wrong node uses up no attempt')
        self.relay_name = RELAY
        viewer, entry = self.relay(g)
        self.addCleanup(viewer.close)
        self.assertEqual(entry['answer'], 'relay connected')
        g.message({'type': 'support-close'})
        thread.join(5)

    def test_another_relay_name_ends_the_question_and_the_view(self):
        erp = FakeERP()
        desk = self.desk(click=None)
        g = self.gate(erp, timeout=3)
        thread = g.open(VIEW)
        desk.wait_for('request')
        erp.relay = 'support-relay-2.nodes.example.net'
        self.assertTrue(desk.wait_for('withdrawn'), 'the question is taken away at once')
        thread.join(5)
        self.assertEqual(desk.wait_for('support-ended')[0]['reason'], 'not_allowed')
        self.assertEqual(self.answers()[-1], 'refused: another relay')
        self.assertEqual(erp.answers, [])
        # during a view
        self.screen = gate_module.Screen()
        erp = FakeERP()
        desk = self.desk(click='accept')
        gate_end, wayvnc = socket.socketpair()
        server_side(gate_end)
        g = self.gate(erp, wayvnc=wayvnc)
        thread = g.open(VIEW)
        self.wait_state(g, 'allowed')
        viewer, _entry = self.relay(g)
        self.addCleanup(viewer.close)
        self.wait_state(g, 'connected')
        erp.relay = 'support-relay-2.nodes.example.net'
        thread.join(3)
        self.assertFalse(thread.is_alive())
        self.assertEqual(desk.wait_for('support-ended')[0]['reason'], 'not_allowed')
        self.assertEqual(self.answers()[-1], 'session over (another relay)')
        self.assertEqual(erp.answers, ['allow'])

    def test_allowed_without_a_relay_name_the_person_sees_nothing_and_a_view_ends(self):
        erp = FakeERP()
        erp.relay = None
        desk = self.desk(click='accept')
        g = self.gate(erp)
        g.open(VIEW).join(3)
        self.assertNotIn('request', desk.types())
        self.assertEqual(desk.wait_for('support-ended')[0]['reason'], 'not_allowed')
        self.assertEqual((self.entries()[-1]['answer'], self.entries()[-1]['erp']), ('refused: not allowed', 'no relay'))
        self.screen = gate_module.Screen()
        erp = FakeERP()
        desk = self.desk(click='accept')
        gate_end, wayvnc = socket.socketpair()
        server_side(gate_end)
        g = self.gate(erp, wayvnc=wayvnc, every=0.1, grace=30)
        thread = g.open(VIEW)
        self.wait_state(g, 'allowed')
        viewer, _entry = self.relay(g)
        self.addCleanup(viewer.close)
        self.wait_state(g, 'connected')
        erp.relay = 'Not A Name'
        started = time.monotonic()
        thread.join(3)
        self.assertFalse(thread.is_alive())
        self.assertLess(time.monotonic() - started, 2, 'at once, not after the grace')
        self.assertEqual((self.entries()[-1]['answer'], self.entries()[-1]['erp']),
                         ('session over (not allowed)', 'no relay'))
        self.assertEqual(erp.answers, ['allow'])

    def test_one_connection_per_attempt_and_only_for_this_view(self):
        erp = FakeERP()
        self.desk(click='accept')
        gate_end, wayvnc = socket.socketpair()
        server_side(gate_end)
        g = self.gate(erp, wayvnc=wayvnc)
        thread = g.open(VIEW)
        session = self.wait_state(g, 'allowed')
        for line, why in ((f'support-v1 {VIEW} {ATTEMPT + 1}\n', 'refused: another attempt'),
                          (f'support-v1 {VIEW} {ATTEMPT - 1}\n', 'refused: another attempt'),
                          (f'support-v1 {VIEW} 0{ATTEMPT}\n', 'refused: not this view'),
                          (f'support-v1 {VIEW} {"ab" * 32}\n', 'refused: not this view'),
                          (f'support-v1 {OTHER} {ATTEMPT}\n', 'refused: not this view'),
                          (f'support-v2 {VIEW} {ATTEMPT}\n', 'refused: not this view'),
                          (f'support-v1 {VIEW}\n', 'refused: not this view'), ('x' * 300, 'refused: not this view')):
            _v, entry = self.relay(g, line)
            self.assertEqual(entry['answer'], why, line)
        _v, silent = self.relay(g, False)
        self.assertEqual(silent['answer'], 'refused: not this view', 'no first line in time')
        self.assertFalse(session.used, 'a wrong first line uses up nothing')
        viewer, entry = self.relay(g)
        self.assertEqual(entry['answer'], 'relay connected')
        _again, again = self.relay(g)
        self.assertEqual(again['answer'], 'refused: the attempt was used', 'one connection per attempt')
        g.message({'type': 'support-close'})
        thread.join(5)
        self.assertEqual(erp.answers, ['allow'], 'a view the Desk closed is told to the ERP by the Desk')

    def test_the_gate_reads_no_secret_any_more(self):
        source = GATE.read_text(encoding='utf-8')
        self.assertNotIn('secret_sha256', source)
        self.assertNotIn('hashlib', source)
        self.assertFalse(hasattr(gate_module, 'secret_matches'))
        self.assertNotIn("get('secret_sha256')", (LIB / 'tcsupport.py').read_text(encoding='utf-8'))

    def held_relay(self, g):
        """The relay dials while the ERP's reply to the Allow is on its way: Gate.relay runs on its own thread."""
        out = {}
        ours, theirs = socket.socketpair()
        self.addCleanup(ours.close)
        ours.sendall(f'support-v1 {VIEW} {ATTEMPT}\n'.encode())
        worker = threading.Thread(target=lambda: out.update(entry=g.relay(theirs, 'relay-peer'), viewer=ours),
                                  daemon=True)
        worker.start()
        return worker, out

    def test_a_relay_faster_than_the_erps_reply_is_held_and_then_accepted(self):
        # Review finding (27 December 2026): a relay that dialled before the ERP's reply was refused, its attempt spent.
        erp = FakeERP()
        erp.allow_after = threading.Event()
        self.desk(click='accept')
        gate_end, wayvnc = socket.socketpair()
        server_side(gate_end)
        g = self.gate(erp, wayvnc=wayvnc)
        thread = g.open(VIEW)
        self.wait_state(g, 'allowing')
        worker, out = self.held_relay(g)
        time.sleep(0.3)
        self.assertTrue(worker.is_alive(), 'held while the reply is on its way')
        erp.allow_after.set()
        worker.join(3)
        self.assertEqual(out['entry']['answer'], 'relay connected')
        out['viewer'].settimeout(3)
        self.assertEqual(out['viewer'].recv(12), b'RFB 003.008\n')
        g.message({'type': 'support-close'})
        thread.join(5)
        self.assertEqual(self.answers()[:2], ['allow', 'relay connected'])

    def test_a_held_relay_is_refused_when_the_erp_does_not_take_the_allow(self):
        erp = FakeERP()
        erp.allow_after, erp.refuse_allow = threading.Event(), True
        self.desk(click='accept')
        g = self.gate(erp)
        thread = g.open(VIEW)
        self.wait_state(g, 'allowing')
        worker, out = self.held_relay(g)
        time.sleep(0.2)
        erp.allow_after.set()
        worker.join(5)
        thread.join(5)
        # The relay is refused either way; which reason it logs depends on whether the view's own thread
        # has already closed the view (state 'over') when the woken relay reads it.
        self.assertIn(out['entry']['answer'], ('refused: the allow was not taken', 'refused: no view open'))
        self.assertNotIn('relay connected', self.answers())

    def test_a_held_relay_is_refused_when_the_time_runs_out(self):
        erp = FakeERP()
        erp.allow_after = threading.Event()
        self.desk(click='accept')
        g = self.gate(erp)
        g.hold_seconds = 0.3
        thread = g.open(VIEW)
        self.wait_state(g, 'allowing')
        worker, out = self.held_relay(g)
        worker.join(3)
        self.assertEqual(out['entry']['answer'], 'refused: the allow was not taken in time')
        erp.allow_after.set()
        self.wait_state(g, 'allowed')
        _again, again = self.relay(g)
        self.assertEqual(again['answer'], 'refused: the attempt was used', 'its first line was right; it counted')
        g.message({'type': 'support-close'})
        thread.join(5)

    def test_a_relay_before_the_persons_allow_is_refused_at_once(self):
        erp = FakeERP()
        self.desk(click=None)
        g = self.gate(erp, timeout=5)
        thread = g.open(VIEW)
        self.wait_state(g, 'prompt')
        _v, entry = self.relay(g)
        self.assertEqual(entry['answer'], 'refused: no view open', 'not held: the person has not allowed')
        g.message({'type': 'support-close'})
        thread.join(5)

    def test_the_same_name_with_another_attempt_during_the_question_ends_it(self):
        # Review finding (27 December 2026): two people can share a name; the attempt tells them apart. It may rise by
        # more than 1 (a helper dropped the request and another took it): only "the same" counts.
        erp = FakeERP()
        desk = self.desk(click=None)
        g = self.gate(erp, timeout=3)
        thread = g.open(VIEW)
        desk.wait_for('request')
        erp.attempt = ATTEMPT + 4
        self.assertTrue(desk.wait_for('withdrawn'), 'the question is taken away at once')
        desk.send({'type': 'answer', 'id': desk.wait_for('request')[0]['id'], 'answer': 'accept'})
        thread.join(5)
        self.assertEqual(desk.wait_for('support-ended')[0]['reason'], 'not_allowed')
        self.assertEqual(erp.answers, [], 'nothing is sent for an attempt the person was not asked about')
        self.assertEqual(self.answers()[-1], 'refused: another attempt')
        _v, entry = self.relay(g, f'support-v1 {VIEW} {ATTEMPT + 4}\n')
        self.assertEqual(entry['answer'], 'refused: no view open')

    def test_another_attempt_while_viewing_ends_the_view(self):
        erp = FakeERP()
        desk = self.desk(click='accept')
        gate_end, wayvnc = socket.socketpair()
        server_side(gate_end)
        g = self.gate(erp, wayvnc=wayvnc)
        thread = g.open(VIEW)
        self.wait_state(g, 'allowed')
        viewer, _entry = self.relay(g)
        self.addCleanup(viewer.close)
        self.wait_state(g, 'connected')
        erp.attempt = ATTEMPT + 1
        thread.join(3)
        self.assertFalse(thread.is_alive())
        self.assertEqual(desk.wait_for('support-ended')[0]['reason'], 'not_allowed')
        self.assertEqual(self.answers()[-1], 'session over (another attempt)')
        self.assertEqual(erp.answers, ['allow'])

    def test_a_second_relay_for_the_same_attempt_is_refused_while_the_first_is_held(self):
        erp = FakeERP()
        erp.allow_after = threading.Event()
        self.desk(click='accept')
        gate_end, wayvnc = socket.socketpair()
        server_side(gate_end)
        g = self.gate(erp, wayvnc=wayvnc)
        thread = g.open(VIEW)
        self.wait_state(g, 'allowing')
        worker, out = self.held_relay(g)
        time.sleep(0.2)
        _second, second = self.relay(g)
        self.assertEqual(second['answer'], 'refused: the attempt was used', 'counted once its first line was right')
        self.assertTrue(worker.is_alive())
        erp.allow_after.set()
        worker.join(3)
        self.assertEqual(out['entry']['answer'], 'relay connected')
        g.message({'type': 'support-close'})
        thread.join(5)

    def test_an_attempt_that_had_its_relay_is_never_viewed_again(self):
        erp = FakeERP()
        desk = self.desk(click='accept')
        gate_end, wayvnc = socket.socketpair()
        server_side(gate_end)
        g = self.gate(erp, wayvnc=wayvnc)
        thread = g.open(VIEW)
        self.wait_state(g, 'allowed')
        viewer, entry = self.relay(g)
        self.addCleanup(viewer.close)
        self.assertEqual(entry['answer'], 'relay connected')
        g.message({'type': 'support-close'})
        thread.join(5)
        asked = len(desk.wait_for('request'))
        g.open(VIEW).join(5)
        self.assertEqual(len(desk.wait_for('request')), asked, 'the person is not asked again for the same attempt')
        self.assertEqual(self.answers()[-1], 'refused: the attempt was used')

    def test_allowed_without_an_attempt_the_person_sees_nothing(self):
        for attempt in (None, 0, True, 10000, '3'):
            with self.subTest(attempt=attempt):
                self.screen = gate_module.Screen()
                erp = FakeERP()
                erp.attempt = attempt
                desk = self.desk(click='accept')
                g = self.gate(erp)
                g.open(VIEW).join(3)
                self.assertNotIn('request', desk.types())
                self.assertEqual(desk.wait_for('support-ended')[0]['reason'], 'not_allowed')
                self.assertEqual(erp.answers, [])
                self.assertEqual((self.entries()[-1]['answer'], self.entries()[-1]['erp']),
                                 ('refused: not allowed', 'no attempt'))

    def test_allowed_without_an_attempt_while_viewing_ends_the_view_at_once(self):
        # Coordinator, 27 December 2026: section 17 says there is no view then; not the 50-second rule.
        erp = FakeERP()
        desk = self.desk(click='accept')
        gate_end, wayvnc = socket.socketpair()
        server_side(gate_end)
        g = self.gate(erp, wayvnc=wayvnc, every=0.1, grace=30)
        thread = g.open(VIEW)
        self.wait_state(g, 'allowed')
        viewer, _entry = self.relay(g)
        self.addCleanup(viewer.close)
        self.wait_state(g, 'connected')
        erp.attempt = None
        started = time.monotonic()
        thread.join(3)
        self.assertFalse(thread.is_alive())
        self.assertLess(time.monotonic() - started, 2, 'at once, not after the grace')
        self.assertEqual(desk.wait_for('support-ended')[0]['reason'], 'not_allowed')
        self.assertEqual((self.entries()[-1]['answer'], self.entries()[-1]['erp']),
                         ('session over (not allowed)', 'no attempt'))
        self.assertEqual(erp.answers, ['allow'], 'not told to the ERP, as for another attempt')

    def test_allowed_without_an_attempt_ends_the_watch_at_once(self):
        answers = [view_answer('allowed'), dict(view_answer('no attempt'))]
        watch = tcsupport.Watch(lambda: answers.pop(0), grace=30)
        watch.question()
        self.assertEqual(watch.reason(), '')
        watch.question()
        self.assertEqual(watch.reason(), 'not allowed')
        self.assertEqual(watch.attempt, ATTEMPT, 'the attempt asked about is kept, never replaced by none')

    def test_the_consent_connection_dropping_covers_everything_at_once(self):
        # Review finding (27 December 2026): a page gone (sign-out, reload, crash) left the last boxes in place.
        erp = FakeERP()
        desk = self.desk(click=None)
        g = self.gate(erp, timeout=5)
        thread = g.open(VIEW)
        session = self.wait_state(g, 'prompt')
        desk.send({'type': 'cover', 'seq': 1, 'all': False, 'boxes': []})
        desk.wait_for('cover-ok')
        self.assertEqual(session.cover.state(), 'none')
        desk.conn.shutdown(socket.SHUT_RDWR)   # Linux: a close() while another thread is in recv() sends nothing
        desk.conn.close()
        until = time.monotonic() + 2
        while session.cover.state() != 'all' and time.monotonic() < until:
            time.sleep(0.01)
        self.assertEqual(session.cover.state(), 'all')
        g.message({'type': 'support-close'})
        thread.join(5)

    def test_support_close_covers_everything_before_the_view_ends(self):
        erp = FakeERP()
        self.desk(click='accept')
        gate_end, wayvnc = socket.socketpair()
        server_side(gate_end)
        g = self.gate(erp, wayvnc=wayvnc)
        thread = g.open(VIEW)
        session = self.wait_state(g, 'allowed')
        viewer, _entry = self.relay(g)
        self.addCleanup(viewer.close)
        self.wait_state(g, 'connected')
        session.cover.set(1, False, ())
        self.assertEqual(session.cover.state(), 'none')
        g.message({'type': 'support-close'})
        self.assertEqual(session.cover.state(), 'all', 'grey at once, while the view is still ending')
        thread.join(5)
        self.assertEqual(self.answers()[-1], 'session over (closed by the Desk)')

    def test_after_the_allow_the_desk_hears_allowed_at_once(self):
        # Review finding (27 December 2026): support-state allowed waited for the next question, up to 20 seconds.
        erp = FakeERP()
        desk = self.desk(click='accept')
        g = self.gate(erp, every=30, grace=60)
        thread = g.open(VIEW)
        self.wait_state(g, 'allowed')
        until = time.monotonic() + 2
        while time.monotonic() < until and not any(m.get('state') == 'allowed' for m in desk.wait_for('support-state')):
            time.sleep(0.02)
        self.assertIn({'type': 'support-state', 'state': 'allowed', 'helper': HELPER}, desk.wait_for('support-state'))
        self.assertEqual(len(erp.views()), 2, 'the first question, then one right after the ERP took the Allow')
        g.message({'type': 'support-close'})
        thread.join(5)

    def test_an_end_before_the_first_allowed_state_still_reaches_the_desk(self):
        erp = FakeERP()
        erp.refuse_allow = True
        desk = self.desk(click='accept')
        g = self.gate(erp)
        g.open(VIEW).join(5)
        self.assertEqual(desk.wait_for('support-ended')[0], {'type': 'support-ended', 'reason': 'lost'})
        self.assertNotIn('allowed', [m['state'] for m in desk.wait_for('support-state')])
        # an end the gate did not foresee (here a broken call) is told too, once
        erp2 = FakeERP()
        desk.seen.clear()
        g2 = self.gate(erp2)

        def broken(*_args):
            raise RuntimeError('broken')
        g2.asker.answer = broken
        thread = g2.open(VIEW)
        thread.join(5)
        self.assertEqual(desk.wait_for('support-ended'), [{'type': 'support-ended', 'reason': 'lost'}])
        self.assertIsNone(g2.session)

    def test_the_question_waits_for_the_erps_answer_seconds_when_within_the_limits(self):
        # Review finding (27 December 2026): one question time, the ERP's, with the gate's setting as the fallback.
        for given, expected in ((15, 15), (None, 2), (5, 2), (121, 2), (True, 2), ('30', 2), (120, 120), (10, 10)):
            with self.subTest(answer_seconds=given):
                erp = FakeERP()
                erp.answer_seconds = given
                desk = self.desk(click='decline')
                g = self.gate(erp, timeout=2)
                g.open(VIEW).join(5)
                self.assertEqual(desk.wait_for('request')[0]['timeout'], expected)
                desk.conn.close()

    def test_allowed_false_while_viewing_ends_at_once(self):
        erp = FakeERP()
        desk = self.desk(click='accept')
        gate_end, wayvnc = socket.socketpair()
        server_side(gate_end)
        g = self.gate(erp, wayvnc=wayvnc)
        thread = g.open(VIEW)
        self.wait_state(g, 'allowed')
        viewer, _entry = self.relay(g)
        self.addCleanup(viewer.close)
        self.wait_state(g, 'connected')
        erp.allowed = False
        thread.join(3)
        self.assertFalse(thread.is_alive())
        self.assertEqual(desk.wait_for('support-ended')[0]['reason'], 'not_allowed')
        self.assertEqual(self.answers()[-1], 'session over (not allowed)')
        self.assertEqual(erp.answers, ['allow'], 'the ERP ended it itself')

    def test_the_erp_falls_silent_while_viewing_50_second_rule(self):
        erp = FakeERP()
        desk = self.desk(click='accept')
        gate_end, wayvnc = socket.socketpair()
        server_side(gate_end)
        g = self.gate(erp, wayvnc=wayvnc, every=0.1, grace=0.6)
        thread = g.open(VIEW)
        self.wait_state(g, 'allowed')
        viewer, _entry = self.relay(g)
        self.addCleanup(viewer.close)
        self.wait_state(g, 'connected')
        erp.silent = True
        started = time.monotonic()
        thread.join(4)
        self.assertFalse(thread.is_alive())
        self.assertGreater(time.monotonic() - started, 0.3, 'not at once: the last yes counts for the grace')
        self.assertEqual(desk.wait_for('support-ended')[0]['reason'], 'lost')
        self.assertEqual(self.answers()[-1], 'session over (no answer from the ERP)')

    def test_another_helper_from_the_erp_ends_the_view(self):
        erp = FakeERP()
        desk = self.desk(click='accept')
        g = self.gate(erp)
        thread = g.open(VIEW)
        self.wait_state(g, 'allowed')
        erp.helper = 'Someone Else'
        thread.join(3)
        self.assertEqual(desk.wait_for('support-ended')[0]['reason'], 'not_allowed')
        self.assertEqual(self.answers()[-1], 'session over (another helper)')

    def test_the_60_minute_limit(self):
        erp = FakeERP()
        desk = self.desk(click='accept')
        gate_end, wayvnc = socket.socketpair()
        server_side(gate_end)
        g = self.gate(erp, wayvnc=wayvnc)
        self.assertEqual(g.view_seconds, 3600)
        g.view_seconds = 0.5
        thread = g.open(VIEW)
        self.wait_state(g, 'allowed')
        viewer, _entry = self.relay(g)
        self.addCleanup(viewer.close)
        thread.join(4)
        self.assertFalse(thread.is_alive())
        self.assertEqual(desk.wait_for('support-ended')[0]['reason'], 'time_limit')
        self.assertEqual(erp.answers, ['allow', 'ended:time_limit'])

    def test_the_erps_seconds_end_the_view_before_our_60_minutes(self):
        erp = FakeERP(seconds=0.6)
        desk = self.desk(click='accept')
        gate_end, wayvnc = socket.socketpair()
        server_side(gate_end)
        g = self.gate(erp, wayvnc=wayvnc)
        thread = g.open(VIEW)
        self.wait_state(g, 'allowed')
        viewer, _entry = self.relay(g)
        self.addCleanup(viewer.close)
        thread.join(4)
        self.assertFalse(thread.is_alive())
        self.assertEqual(desk.wait_for('support-ended')[0]['reason'], 'time_limit')
        self.assertEqual(erp.answers, ['allow', 'ended:time_limit'])

    def test_seconds_count_only_after_the_allow(self):
        clock = Clock()
        before = dict(view_answer('allowed'), until=0, seconds=0)
        after = dict(view_answer('allowed'), until=1798000000, seconds=100)
        answers = [before, after]
        watch = tcsupport.Watch(lambda: answers.pop(0), clock=clock)
        watch.question()
        self.assertIsNone(watch.ends_at, 'until 0: before the Allow, no end yet')
        clock.now += 20
        watch.question()
        self.assertEqual(watch.ends_at, 1020 + 100)

    def test_after_no_answer_the_helper_asks_again_with_the_same_id(self):
        erp = FakeERP()
        desk = self.desk(click=None)
        gate_end, wayvnc = socket.socketpair()
        server_side(gate_end)
        g = self.gate(erp, timeout=0.3, wayvnc=wayvnc)
        g.open(VIEW).join(4)
        self.assertEqual(erp.answers, ['no_answer'])
        desk.click = 'accept'
        erp.attempt = ATTEMPT + 1
        again = g.open(VIEW)
        self.assertIsNotNone(again, 'an id the gate has had before starts anew')
        self.wait_state(g, 'allowed')
        self.assertEqual(len(desk.wait_for('request')), 2, 'the person is asked anew')
        self.assertEqual(erp.answers, ['no_answer', 'allow'], 'with a new challenge from the ERP')
        _old, old = self.relay(g)
        self.assertEqual(old['answer'], 'refused: another attempt', 'the earlier attempt does not count')
        viewer, entry = self.relay(g, f'support-v1 {VIEW} {ATTEMPT + 1}\n')
        self.addCleanup(viewer.close)
        self.assertEqual(entry['answer'], 'relay connected')
        g.message({'type': 'support-close'})
        again.join(4)

    def test_support_close_while_the_question_is_open_withdraws_it(self):
        erp = FakeERP()
        desk = self.desk(click=None)
        g = self.gate(erp, timeout=5)
        thread = g.open(VIEW)
        desk.wait_for('request')
        desk.send({'type': 'support-close'})
        thread.join(3)
        self.assertFalse(thread.is_alive())
        self.assertTrue(desk.wait_for('withdrawn'))
        self.assertEqual(desk.wait_for('support-ended')[0]['reason'], 'ended_person')
        self.assertEqual(erp.answers, [])

    def test_one_view_at_a_time(self):
        erp = FakeERP()
        self.desk(click=None)
        g = self.gate(erp, timeout=1)
        first = g.open(VIEW)
        self.assertIsNone(g.open(OTHER))
        self.assertIsNone(g.open(VIEW), 'the same id again changes nothing')
        self.assertIsNone(g.open('bad id'))
        first.join(3)
        self.assertIn('refused: busy', self.answers())
        self.assertIn('refused: not a view id', self.answers())

    def test_support_open_and_cover_reach_the_gate_over_the_consent_channel(self):
        erp = FakeERP()
        desk = self.desk(click=None)
        g = self.gate(erp, timeout=5)
        desk.send({'type': 'support-open', 'view': VIEW})
        self.wait_state(g, 'prompt')
        desk.send({'type': 'cover', 'seq': 1, 'all': False, 'boxes': [[0, 0, 10.2, 10]]})
        self.assertEqual(desk.wait_for('cover-ok')[0], {'type': 'cover-ok', 'seq': 1})
        self.assertEqual(g.session.cover.boxes, ((0, 0, 11, 10),))
        desk.send({'type': 'cover', 'seq': 1, 'all': True})
        desk.send({'type': 'cover', 'seq': 2, 'all': False, 'boxes': 'x'})
        time.sleep(0.2)
        self.assertEqual([m['seq'] for m in desk.seen if m['type'] == 'cover-ok'], [1],
                         'an old seq and a cover that cannot be read get no ok')
        self.assertEqual(g.session.cover.state(), 'all', 'a cover that cannot be read covers everything')
        desk.send({'type': 'support-close'})

    def test_the_log_holds_no_picture_and_no_page_name(self):
        erp = FakeERP()
        self.desk(click='decline')
        g = self.gate(erp)
        g.open(VIEW).join(3)
        entry = self.entries()[0]
        self.assertEqual({k: entry[k] for k in ('view', 'helper', 'device', 'answer')},
                         {'view': VIEW, 'helper': HELPER, 'device': NAME, 'answer': 'decline'})
        self.assertRegex(entry['time'], r'^\d{4}-\d{2}-\d{2}T')
        self.assertFalse({'route', 'app', 'page', 'boxes', 'picture'} & set(entry))

    def test_the_port_is_fixed_and_the_old_direct_viewers_are_gone(self):
        source = GATE.read_text(encoding='utf-8')
        self.assertEqual(gate_module.PORT, 5900)
        self.assertNotIn("get('vnc_port'", source)
        self.assertNotIn('may_view', source)
        self.assertNotIn('may_view', (LIB / 'tcsupport.py').read_text(encoding='utf-8').replace(
            "section 15's `may_view`", ''))

    def test_an_old_settings_file_with_vnc_port_still_passes_and_the_port_stays_5900(self):
        import tcsettings
        for port in (5900, 5901):
            s = tcsettings.check({'tailnet': {'vnc_port': port}})
            rendered = json.loads(tcsettings.files(s)['etc/thinclient/tailnet.json'][0])
            self.assertEqual(rendered['vnc_port'], 5900, port)
        self.assertEqual(tcsettings.VNC_PORT, 5900)
        tailnet = (ROOT / 'integrations/thinclient/rootfs/usr/local/sbin/thinclient-tailnet').read_text(encoding='utf-8')
        self.assertNotIn("c.get('vnc_port'", tailnet)

    def test_the_timeout_setting_stays_within_its_range(self):
        path = os.path.join(self.tmp.name, 'support.json')
        for value, expected in ((45, 45), (5, 30), (500, 30), (True, 30), ('x', 30)):
            Path(path).write_text(json.dumps({'consent_timeout_seconds': value}), encoding='utf-8')
            self.assertEqual(gate_module.support_settings(path)['consent_timeout_seconds'], expected, value)


# The ERP side's test values for section 17 (p198/v4-support 83c7ad95d): the same key as section 14's (32 bytes 07).
C17_KEY = 'ea4a6c63e29c520abef5507b132ec5f9954776aebebe7b92421eea691446d22c'
C17 = ('https://desk.example.com', 'b' * 32, 'thinclient-a1b2c3', 'c' * 32)
C17_VIEW = ('f93bd4225500f39fa71302e5fc77feaee6dedb39bac827997c546c6c087d6b01'
            '8b6c4191895efbf10a74fef8c6b180c655241b651120d691cf91172053562607')
C17_ALLOW = ('6cd25fa9f43cbbf60feb3e0e2950cc35ba08ce03bd1e2634f964f311b45af80a'
             '700ba3275830f39ac5c4c24d88dc619631dc6b91f1c04da0c06d7fb9c1765d06')


@unittest.skipUnless(shutil.which('openssl'), 'openssl (the image has it; CI has it)')
class ContractValues(unittest.TestCase):
    def test_view_and_answer_signatures_match_the_erp(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(tcproof, 'OPENSSL', shutil.which('openssl')):
            key = os.path.join(d, 'session.key')
            with open(key, 'wb') as f:
                f.write(tcproof.pem_from_raw(b'\x07' * 32))
            os.chmod(key, 0o600)
            self.assertEqual(tcproof.public_key(key), C17_KEY)
            self.assertEqual(tcproof.sign(key, tcsupport.view_text(*C17)), C17_VIEW)
            self.assertEqual(tcproof.sign(key, tcsupport.answer_text(*C17, 'd' * 64, 'allow')), C17_ALLOW)


if __name__ == '__main__':
    unittest.main()
