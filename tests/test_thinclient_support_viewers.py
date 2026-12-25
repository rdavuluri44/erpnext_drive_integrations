"""Who may view a thin client's screen (P198; owner, 25 December 2026; integrations/desktop-client/CONTRACT.md, section
15): the support gate asks the ERP, signed with this start's session key, before the person at the thin client is
asked and every 20 seconds while a view runs. The contract's test values (the signature recomputed here), the call's
form, refusals before the prompt (a tagged node, no person, a bad name, not on the list, every other answer), time-outs,
an empty list, replays, and the end of a running view by the list. The gate and tcsupport are imported for real from
the image's own files; only the network, the ERP and wayvnc are faked. Written with AI assistance (Claude)."""
import base64
import importlib.machinery
import importlib.util
import json
import os
import shutil
import socket
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / 'integrations/thinclient/rootfs/usr/local/lib/thinclient'
sys.path.insert(0, str(LIB))
import tcproof  # noqa: E402
import tcsupport  # noqa: E402
import tcwaiting  # noqa: E402

GATE = ROOT / 'integrations/thinclient/rootfs/usr/local/sbin/thinclient-vnc-gate'
loader = importlib.machinery.SourceFileLoader('thinclient_vnc_gate_support', str(GATE))
spec = importlib.util.spec_from_loader(loader.name, loader)
gate_module = importlib.util.module_from_spec(spec)
loader.exec_module(gate_module)

# CONTRACT.md section 15, test values
PRIVATE = bytes([0x07]) * 32
SITE = 'https://desk.example.com'
MACHINE_KEY = 'b' * 32
NAME = 'thinclient-a1b2c3'
VIEWER = 'boss@example.com'
KEY = 'ea4a6c63e29c520abef5507b132ec5f9954776aebebe7b92421eea691446d22c'
SIGNATURE = ('c2716a4eccd79d677773a5493e8a7165c06bc0baffbbaf2311eea9b4df6ed3b9c'
             '7870ce22023c6d95bf023127e79bb9ef79a540fd1bca012e01cfca3234abf04')
URL = SITE + '/api/method/erpnext_drive_integrations.private_network.support_viewers.may_view'


class Refused(Exception):
    pass


class FakeProof:
    """Stands in for P394's tcproof (site, node_device, sign_with_session_key, Refused) with the contract's key."""
    Refused = Refused

    def __init__(self, counted=True):
        self.counted, self.signed = counted, []
        self.key = Ed25519PrivateKey.from_private_bytes(PRIVATE)

    def site(self, desk):
        return SITE if desk == SITE + '/app' else ''

    def node_device(self):
        return NAME

    def sign_with_session_key(self, data):
        if not self.counted:
            raise Refused('no-key')
        self.signed.append(data)
        return {'key': KEY, 'signature': self.key.sign(data).hex()}


class FakeERP:
    """The ERP's side as the contract says: checks the five lines' signature with the kept key, then the list."""

    def __init__(self, listed=()):
        self.listed, self.calls = list(listed), []
        self.public = Ed25519PublicKey.from_public_bytes(bytes.fromhex(KEY))

    def __call__(self, url, body, timeout):
        fields = json.loads(body)
        self.calls.append((url, fields, timeout))
        if (fields.get('machine_key'), fields.get('name')) != (MACHINE_KEY, NAME):
            return 200, json.dumps({'message': {'ok': False, 'code': 'not_known'}}).encode()
        text = '\n'.join(('tc-support-v1', SITE, fields['machine_key'], fields['name'], fields['viewer'])).encode()
        try:
            self.public.verify(bytes.fromhex(fields['signature']), text)
        except (InvalidSignature, ValueError):
            return 200, json.dumps({'message': {'ok': False, 'code': 'bad_proof'}}).encode()
        allowed = fields['viewer'].lower() in [v.lower() for v in self.listed]
        return 200, json.dumps({'message': {'ok': True, 'allowed': allowed}}).encode()


def asker(erp, proof=None, seconds=2):
    return tcsupport.Asker(proof=proof or FakeProof(), machine_key_fn=lambda: MACHINE_KEY,
                           desk_url_fn=lambda: SITE + '/app', post_fn=erp, seconds=seconds)


class TheBytes(unittest.TestCase):
    def test_the_contracts_key_and_signature_recomputed(self):
        text = tcsupport.support_text(SITE, MACHINE_KEY, NAME, VIEWER)
        self.assertEqual(text, b'tc-support-v1\nhttps://desk.example.com\n' + b'b' * 32
                         + b'\nthinclient-a1b2c3\nboss@example.com')
        key = Ed25519PrivateKey.from_private_bytes(PRIVATE)
        self.assertEqual(key.public_key().public_bytes_raw().hex(), KEY)
        self.assertEqual(key.sign(text).hex(), SIGNATURE)

    def test_the_call_as_sent(self):
        erp = FakeERP(listed=[VIEWER])
        self.assertEqual(asker(erp)(VIEWER), 'allowed')
        url, fields, timeout = erp.calls[0]
        self.assertEqual(url, URL)
        self.assertEqual(fields, {'machine_key': MACHINE_KEY, 'name': NAME, 'viewer': VIEWER, 'signature': SIGNATURE})
        self.assertEqual(timeout, 2)

    def test_the_real_post_is_json_without_a_cookie_and_follows_no_redirect(self):
        seen = {}

        class Opener:
            def open(self, request, timeout):
                seen.update(url=request.full_url, method=request.get_method(), body=request.data,
                            headers={k.lower(): v for k, v in request.header_items()}, timeout=timeout)
                raise tcsupport.urllib.error.HTTPError(request.full_url, 302, 'Found', {}, None)

        handlers = []
        with mock.patch.object(tcsupport.urllib.request, 'build_opener',
                               side_effect=lambda *h: handlers.extend(h) or Opener()):
            got = tcsupport.post(URL, b'{"a": 1}', 10)
        self.assertEqual(got, (302, b''), 'a redirect is another HTTP status: no usable answer')
        self.assertEqual(tcsupport.read_answer(*got), 'none')
        self.assertEqual((seen['method'], seen['body'], seen['timeout']), ('POST', b'{"a": 1}', 10))
        self.assertEqual(seen['headers']['content-type'], 'application/json')
        self.assertNotIn('cookie', seen['headers'])
        self.assertTrue(any(isinstance(h, tcsupport._NoRedirect) for h in handlers))
        https = [h for h in handlers if isinstance(h, tcsupport.urllib.request.HTTPSHandler)][0]
        self.assertEqual(https._context.verify_mode, tcsupport.ssl.CERT_REQUIRED, 'the normal TLS check')
        self.assertTrue(https._context.check_hostname)

    def test_the_answers(self):
        def body(message):
            return json.dumps({'message': message}).encode()
        cases = [((200, body({'ok': True, 'allowed': True})), 'allowed'),
                 ((200, body({'ok': True, 'allowed': False})), 'refused'),
                 ((200, body({'ok': True, 'allowed': 'true'})), 'none'),
                 ((200, body({'ok': True})), 'none'),
                 ((500, body({'ok': True, 'allowed': True})), 'none'),
                 ((403, b''), 'none'),
                 ((200, b'<html>'), 'none'),
                 ((200, b'\xff'), 'none'),
                 ((200, b'[]'), 'none'),
                 ((200, json.dumps({'ok': True, 'allowed': True}).encode()), 'none'),
                 ((200, body({'ok': False, 'code': 'something_else'})), 'none')]
        cases += [((200, body({'ok': False, 'code': code})), code) for code in tcsupport.CODES]
        for answer, expected in cases:
            self.assertEqual(tcsupport.read_answer(*answer), expected, answer)

    def test_the_names_the_gate_sends(self):
        for good in ('boss@example.com', 'a', 'x' * 140, 'Bösé@example.com'):
            self.assertTrue(tcsupport.viewer_ok(good), good)
        for bad in ('', 'x' * 141, 'boss@example.com\n', 'boss\x00', 'boss\u200b@example.com', '\u202eboss',
                    'boss\u2028', 'boss\ufeff', None, 7):
            self.assertFalse(tcsupport.viewer_ok(bad), repr(bad))


class NoQuestion(unittest.TestCase):
    """When this thin client cannot sign, nothing is sent and nobody can view."""

    def test_no_session_key_that_counts(self):
        erp = FakeERP(listed=[VIEWER])
        self.assertEqual(asker(erp, proof=FakeProof(counted=False))(VIEWER), 'no key')
        self.assertEqual(erp.calls, [])

    def test_without_a_machine_key_or_a_site(self):
        erp = FakeERP(listed=[VIEWER])
        ask = asker(erp)
        ask.machine_key = lambda: ''
        self.assertEqual(ask(VIEWER), 'no key')
        ask = asker(erp)
        ask.desk_url = lambda: 'http://desk.example.com/app'
        self.assertEqual(ask(VIEWER), 'no key')
        self.assertEqual(erp.calls, [])

    def test_the_machine_key_is_the_one_of_tailscaleds_state(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        state = os.path.join(tmp, 'tailscaled.state')
        private = 'privkey:' + '11' * 32
        Path(state).write_text(json.dumps({'_machinekey': base64.b64encode(private.encode()).decode()}),
                               encoding='utf-8')
        proc = os.path.join(tmp, 'proc')
        for pid, argv in (('1', [b'/sbin/init']), ('77', [b'/usr/sbin/tailscaled', b'--state=' + state.encode(),
                                                          b'--socket=/run/tailscale/tailscaled.sock']),
                          ('self', [b'x'])):
            os.makedirs(os.path.join(proc, pid))
            Path(proc, pid, 'cmdline').write_bytes(b'\0'.join(argv) + b'\0')
        self.assertEqual(tcsupport.tailscaled_state(proc), state)
        got = tcsupport.machine_key(proc)
        self.assertEqual(got, tcwaiting.machine_key_fingerprint(state))
        self.assertRegex(got, r'^[0-9a-f]{32}$')
        self.assertEqual(tcsupport.machine_key(os.path.join(tmp, 'none')), '')


@unittest.skipUnless(shutil.which('openssl'), 'openssl (the image has it; CI has it)')
class WithTheRealSessionKey(unittest.TestCase):
    def test_tcproof_signs_the_contracts_value(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        key = os.path.join(tmp, 'session-key.pem')
        Path(key).write_bytes(tcproof.pem_from_raw(PRIVATE))
        state = os.path.join(tmp, 'session-key.json')
        Path(state).write_text(json.dumps({'key': key, 'public': KEY, 'accepted': 'tpm'}), encoding='utf-8')
        erp = FakeERP(listed=[VIEWER])
        with mock.patch.object(tcproof, 'STATE', state), mock.patch.object(tcproof, 'node_device', lambda: NAME), \
                mock.patch.object(tcproof, 'OPENSSL', shutil.which('openssl')):
            ask = tcsupport.Asker(proof=tcproof, machine_key_fn=lambda: MACHINE_KEY,
                                  desk_url_fn=lambda: 'https://Desk.Example.com/app', post_fn=erp)
            self.assertEqual(ask(VIEWER), 'allowed')
            self.assertIs(tcsupport.Asker().proof, tcproof, 'the gate signs with tcproof itself')
            Path(state).write_text(json.dumps({'key': key, 'public': KEY, 'accepted': ''}), encoding='utf-8')
            self.assertEqual(ask(VIEWER), 'no key', "a key the ERP does not count signs nothing (tcproof's no-key)")
        self.assertEqual(erp.calls[0][1]['signature'], SIGNATURE)
        self.assertEqual(len(erp.calls), 1)


class TimeOut(unittest.TestCase):
    def test_no_answer_within_ten_seconds_is_no_answer(self):
        def slow(url, body, timeout):
            time.sleep(2)
            return 200, json.dumps({'message': {'ok': True, 'allowed': True}}).encode()
        started = time.monotonic()
        self.assertEqual(asker(slow, seconds=0.2)(VIEWER), 'none')
        self.assertLess(time.monotonic() - started, 1.5, 'the wait is bounded in all, not per read')
        self.assertEqual(tcsupport.ASK_SECONDS, 10)

    def test_a_failing_connection_is_no_answer(self):
        def broken(url, body, timeout):
            raise OSError('unreachable')
        self.assertEqual(asker(broken)(VIEWER), 'none')


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class WatchTiming(unittest.TestCase):
    def test_the_last_yes_counts_from_when_its_question_was_sent(self):
        clock = Clock()
        answers = []

        def ask():
            got = answers.pop(0)
            clock.now += got[1]          # how long the answer took
            return got[0]
        watch = tcsupport.Watch(ask, clock=clock)
        answers.append(('allowed', 3))
        watch.question()                  # sent at 1000
        clock.now = 1049.9
        self.assertEqual(watch.reason(), '')
        clock.now = 1050
        self.assertEqual(watch.reason(), 'no answer from the ERP')
        # A late yes (replayed or slow) counts from its own sending, never from its arrival.
        clock.now = 1020
        answers.append(('allowed', 25))
        watch.question()                  # sent at 1020, back at 1045
        clock.now = 1069.9
        self.assertEqual(watch.reason(), '')
        clock.now = 1070
        self.assertEqual(watch.reason(), 'no answer from the ERP')

    def test_other_answers_keep_the_view_until_the_grace_runs_out(self):
        clock = Clock()
        results = iter(['allowed', 'none', 'too_many', 'bad_proof', 'not_available', 'no key', 'bad_request'])
        watch = tcsupport.Watch(lambda: next(results), clock=clock)
        watch.question()
        for _ in range(6):
            clock.now += 7
            watch.question()
            self.assertEqual(watch.reason(), '')
        clock.now = 1050
        self.assertEqual(watch.reason(), 'no answer from the ERP')

    def test_a_no_or_not_known_ends_at_once(self):
        for result in ('refused', 'not_known'):
            results = iter(['allowed', result])
            watch = tcsupport.Watch(lambda: next(results), clock=Clock())
            watch.question()
            watch.question()
            self.assertEqual(watch.reason(), 'not on the list', result)

    def test_the_contracts_numbers(self):
        self.assertEqual((tcsupport.EVERY_SECONDS, tcsupport.GRACE_SECONDS, tcsupport.VIEWER_MAX), (20, 50, 140))


class FakeShare:
    def __init__(self):
        self.terminated = False

    def terminate(self):
        self.terminated = True


class Person(threading.Thread):
    def __init__(self, conn, answer=None, end_after=None):
        super().__init__(daemon=True)
        self.conn, self.answer, self.end_after = conn, answer, end_after
        self.seen = []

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
                    if msg['type'] == 'request' and self.answer:
                        if isinstance(self.answer, tuple):
                            time.sleep(self.answer[1])
                        reply = self.answer[0] if isinstance(self.answer, tuple) else self.answer
                        self.conn.sendall((json.dumps({'type': 'answer', 'id': msg['id'], 'answer': reply}) + '\n')
                                          .encode())
                    if msg['type'] == 'active' and self.end_after is not None:
                        time.sleep(self.end_after)
                        self.conn.sendall(b'{"type": "end"}\n')
        except OSError:
            return


class Script:
    """The ERP's answers in order; the last one repeats. Counts the questions."""

    def __init__(self, *answers):
        self.answers, self.viewers = list(answers), []

    def __call__(self, viewer):
        self.viewers.append(viewer)
        return self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]


class GateWithTheList(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.log = os.path.join(self.tmp.name, 'support-log.jsonl')
        self.screen = gate_module.Screen()
        self.shares = []
        self.who = {'node': 'support-laptop', 'user': VIEWER, 'tags': []}

    def person(self, **kw):
        ours, theirs = socket.socketpair()
        self.screen.add(ours)
        p = Person(theirs, **kw)
        p.start()
        time.sleep(0.05)
        return p

    def gate(self, ask, wayvnc_side=None, every=0.1, grace=0.5):
        def share(_path):
            proc = FakeShare()
            self.shares.append(proc)
            return proc
        return gate_module.Gate(
            self.screen, {'consent_timeout_seconds': 2, 'max_session_minutes': 5}, NAME,
            whois_fn=lambda ip: dict(self.who, address=ip), share_fn=share,
            record_fn=lambda e: gate_module.record(e, self.log), connect_fn=lambda _path: wayvnc_side,
            desk_fn=lambda: None, ask_fn=ask, every=every, grace=grace)

    def entries(self):
        with open(self.log, encoding='utf-8') as handle:
            return [json.loads(line) for line in handle]

    def refused_before_the_prompt(self, ask, expected, erp=None):
        person = self.person(answer='accept')
        admin, conn = socket.socketpair()
        entry = self.gate(ask).handle(conn, '100.100.0.9')
        self.assertEqual(entry['answer'], expected)
        self.assertEqual(entry.get('erp'), erp)
        self.assertEqual(self.shares, [])
        time.sleep(0.05)
        self.assertEqual(person.seen, [], 'the person sees nothing')
        admin.settimeout(2)
        self.assertEqual(admin.recv(10), b'', 'the connection is closed')
        return entry

    def test_a_tagged_node_is_refused_tag_admin_included(self):
        for tags in (['tag:admin'], ['tag:erp'], ['tag:thinclient', 'tag:admin']):
            ask = Script('allowed')
            self.who = {'node': 'admin-desk', 'user': 'tagged-devices', 'tags': tags}
            self.refused_before_the_prompt(ask, 'refused: tagged device')
            self.assertEqual(ask.viewers, [], 'the ERP is not asked')

    def test_no_person_or_a_name_that_cannot_be_one(self):
        for user in ('', 'x' * 141, 'boss\u200b@example.com', 'boss@example.com\r\n'):
            ask = Script('allowed')
            self.who = {'node': 'laptop', 'user': user, 'tags': []}
            self.refused_before_the_prompt(ask, 'refused: no person')
            self.assertEqual(ask.viewers, [])

    def test_a_refused_name_reaches_the_journal_escaped(self):
        self.who = {'node': 'laptop', 'user': 'boss@example.com\nthinclient-vnc-gate: forged\u200b', 'tags': []}
        with mock.patch.object(gate_module, 'log') as log:
            self.refused_before_the_prompt(Script('allowed'), 'refused: no person')
        line = log.call_args[0][0]
        self.assertNotIn('\n', line)
        self.assertIn('boss@example.com\\nthinclient-vnc-gate: forged\\u200b', line)

    def test_whois_reads_the_tags(self):
        answer = json.dumps({'Node': {'ComputedName': 'admin-desk', 'Tags': ['tag:admin']},
                             'UserProfile': {'LoginName': 'tagged-devices'}})
        with mock.patch.object(gate_module.subprocess, 'run',
                               return_value=mock.Mock(returncode=0, stdout=answer)):
            who = gate_module.whois('100.100.0.9')
        self.assertEqual(who['tags'], ['tag:admin'])
        self.assertEqual(tcsupport.refusal(who), 'refused: tagged device')
        with mock.patch.object(gate_module.subprocess, 'run', side_effect=OSError):
            who = gate_module.whois('100.100.0.9')
        self.assertEqual(tcsupport.refusal(who), 'refused: no person', 'whois failed: nobody is named')

    def test_not_on_the_list(self):
        ask = Script('refused')
        self.refused_before_the_prompt(ask, 'refused: not on the list', 'refused')
        self.assertEqual(ask.viewers, [VIEWER], 'the sign-in name is sent unchanged')

    def test_not_known_and_every_other_answer(self):
        self.refused_before_the_prompt(Script('not_known'), 'refused: not on the list', 'not_known')
        for result in ('bad_request', 'bad_proof', 'too_many', 'not_available', 'none', 'no key'):
            self.refused_before_the_prompt(Script(result), 'refused: no answer from the ERP', result)

    def test_the_empty_list_lets_nobody_view(self):
        erp = FakeERP(listed=[])
        self.refused_before_the_prompt(asker(erp), 'refused: not on the list', 'refused')
        self.assertEqual(len(erp.calls), 1)

    def test_on_the_list_the_person_is_asked_and_may_still_decline(self):
        erp = FakeERP(listed=['Boss@Example.com'])
        person = self.person(answer='decline')
        _admin, conn = socket.socketpair()
        entry = self.gate(asker(erp)).handle(conn, '100.100.0.9')
        self.assertEqual(entry['answer'], 'decline')
        self.assertEqual(person.seen[0]['type'], 'request')
        self.assertEqual(self.shares, [])

    def test_a_session_signature_is_no_question_here(self):
        """A replay across the two questions: the session proof's lines never verify as a support question."""
        key = Ed25519PrivateKey.from_private_bytes(PRIVATE)
        session = '\n'.join(('tc-session-v2', SITE, MACHINE_KEY, NAME, VIEWER)).encode()

        class SessionSigner(FakeProof):
            def sign_with_session_key(self, data):
                return {'key': KEY, 'signature': key.sign(session).hex()}
        erp = FakeERP(listed=[VIEWER])
        self.refused_before_the_prompt(asker(erp, proof=SessionSigner()), 'refused: no answer from the ERP',
                                       'bad_proof')

    def test_every_connection_asks_again(self):
        """No yes is kept: a second connection after the owner took the name off is refused."""
        erp = FakeERP(listed=[VIEWER])
        person = self.person(answer='decline')
        _a, first = socket.socketpair()
        self.assertEqual(self.gate(asker(erp)).handle(first, '100.100.0.9')['answer'], 'decline')
        erp.listed = []
        _b, second = socket.socketpair()
        self.assertEqual(self.gate(asker(erp)).handle(second, '100.100.0.9')['answer'], 'refused: not on the list')
        self.assertEqual(len(erp.calls), 2)
        self.assertEqual([m['type'] for m in person.seen].count('request'), 1)

    def run_view(self, ask, end_after=None, **kw):
        person = self.person(answer='accept', end_after=end_after)
        admin, conn = socket.socketpair()
        wayvnc, wayvnc_gate_end = socket.socketpair()
        result = {}
        worker = threading.Thread(target=lambda: result.update(
            self.gate(ask, wayvnc_side=wayvnc_gate_end, **kw).handle(conn, '100.100.0.9')))
        worker.start()
        return person, admin, wayvnc, worker, result

    def test_taken_off_the_list_while_viewing_ends_the_view_at_once(self):
        for result_ in ('refused', 'not_known'):
            self.shares = []
            ask = Script('allowed', 'allowed', result_)
            _person, admin, _wayvnc, worker, result = self.run_view(ask)
            worker.join(5)
            self.assertEqual(result['answer'], 'session over (not on the list)')
            self.assertEqual(result['erp'], result_)
            self.assertTrue(self.shares[0].terminated, 'wayvnc stopped')
            admin.settimeout(2)
            self.assertEqual(admin.recv(10), b'', 'the viewer is cut off')

    def test_the_erp_falls_silent_while_viewing(self):
        ask = Script('allowed', 'none')
        _person, _admin, _wayvnc, worker, result = self.run_view(ask, every=0.1, grace=0.6)
        started = time.monotonic()
        worker.join(5)
        self.assertEqual(result['answer'], 'session over (no answer from the ERP)')
        self.assertEqual(result['erp'], 'none')
        self.assertGreater(time.monotonic() - started, 0.3, 'the view went on until the last yes was 50 s old')
        self.assertGreater(len(ask.viewers), 3)

    def test_still_on_the_list_the_view_runs_until_end_now_and_the_asking_never_blocks_the_picture(self):
        def slow(viewer, calls=[]):     # noqa: B006 each question takes a while; the picture keeps flowing
            calls.append(viewer)
            if len(calls) > 1:
                time.sleep(0.3)
            return 'allowed'
        person, admin, wayvnc, worker, result = self.run_view(slow, end_after=1.2, every=0.1, grace=2)
        wayvnc.settimeout(2)
        time.sleep(0.4)
        for _ in range(4):
            started = time.monotonic()
            admin.sendall(b'frame')
            self.assertEqual(wayvnc.recv(100), b'frame')
            self.assertLess(time.monotonic() - started, 0.25)
            time.sleep(0.1)
        worker.join(5)
        self.assertEqual(result['answer'], 'session over (ended)')
        self.assertNotIn('erp', result)

    def test_taken_off_while_the_prompt_is_open(self):
        person = self.person(answer=('accept', 0.4))
        _admin, conn = socket.socketpair()
        entry = self.gate(Script('allowed', 'refused')).handle(conn, '100.100.0.9')
        self.assertEqual(entry['answer'], 'refused: not on the list')
        self.assertEqual(self.shares, [], 'the screen is never shared')
        self.assertEqual([e['answer'] for e in self.entries()], ['accept', 'refused: not on the list'])

    def test_the_log_words(self):
        self.who = {'node': 'admin-desk', 'user': 'tagged-devices', 'tags': ['tag:admin']}
        self.refused_before_the_prompt(Script('allowed'), 'refused: tagged device')
        self.who = {'node': 'laptop', 'user': '', 'tags': []}
        self.refused_before_the_prompt(Script('allowed'), 'refused: no person')
        self.who = {'node': 'laptop', 'user': VIEWER, 'tags': []}
        self.refused_before_the_prompt(Script('refused'), 'refused: not on the list', 'refused')
        self.refused_before_the_prompt(Script('none'), 'refused: no answer from the ERP', 'none')
        entries = self.entries()
        self.assertEqual([e['answer'] for e in entries],
                         ['refused: tagged device', 'refused: no person', 'refused: not on the list',
                          'refused: no answer from the ERP'])
        self.assertEqual({e['device'] for e in entries}, {NAME})


if __name__ == '__main__':
    unittest.main()
