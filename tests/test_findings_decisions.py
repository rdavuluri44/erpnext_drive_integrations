"""P130: every upstream finding that asks for action gets a decision within the set days, the watch reads what the
TrueNAS server really runs (not hand-typed versions), and advisories with bare pre-release labels are placed.
No network: a fake websocket server and sample answers."""
import base64
import contextlib
import datetime
import hashlib
import io
import json
import struct
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import truenas_versions as tv  # noqa: E402
import upstream_watch as uw  # noqa: E402

TODAY = datetime.date(2026, 11, 30)
KEY = 'sample-nas-key-value'

APPS = [
    {'name': 'rustfs', 'state': 'RUNNING', 'version': '1.1.40', 'latest_version': '1.1.47', 'latest_app_version': '1.0.7',
     'upgrade_available': True, 'image_updates_available': False, 'metadata': {'app_version': '1.0.4'}},
    {'name': 'tailscale', 'state': 'RUNNING', 'version': '1.4.23', 'latest_version': '1.4.30',
     'latest_app_version': 'v1.104.7', 'upgrade_available': True, 'metadata': {'app_version': 'v1.104.2'}},
    {'name': 'frigate', 'state': 'RUNNING', 'version': '1.3.20', 'latest_version': '1.3.20',
     'latest_app_version': '0.18.3', 'upgrade_available': False, 'metadata': {'app_version': '0.18.3'}},
]
UPDATE = {'code': 'NORMAL', 'status': {'current_version': {'train': 'TrueNAS-27-RC', 'profile': 'EARLY_ADOPTER'},
                                       'new_version': None}}


def server_frame(payload, opcode=1, fin=True):
    head = bytes([(0x80 if fin else 0) | opcode])
    size = len(payload)
    head += bytes([size]) if size < 126 else bytes([126]) + struct.pack('!H', size)
    return head + payload


class FakeNAS:
    """A socket that answers like the TrueNAS websocket API: handshake, a ping, a notification, then results."""

    def __init__(self, accept_key=True, refuse=None):
        self.inbox, self.outbox, self.calls, self.accept_key, self.refuse = b'', b'', [], accept_key, refuse
        self.handshaken = False

    def sendall(self, data):
        if not self.handshaken:
            request = data.decode()
            key = [l.split(': ', 1)[1] for l in request.split('\r\n') if l.lower().startswith('sec-websocket-key')][0]
            accept = base64.b64encode(hashlib.sha1((key + tv.GUID).encode()).digest()).decode()
            self.outbox += ('HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n'
                            'Sec-WebSocket-Accept: %s\r\n\r\n' % accept).encode()
            self.outbox += server_frame(b'hello?', opcode=9)  # a ping first: it must be answered
            self.handshaken = True
            return
        self.inbox += data
        while len(self.inbox) >= 2:
            b1, b2 = self.inbox[0], self.inbox[1]
            assert b2 & 0x80, 'client frames must be masked'
            size, at = b2 & 0x7F, 2
            if size == 126:
                size, at = struct.unpack('!H', self.inbox[2:4])[0], 4
            elif size == 127:
                size, at = struct.unpack('!Q', self.inbox[2:10])[0], 10
            if len(self.inbox) < at + 4 + size:
                return
            mask, body = self.inbox[at:at + 4], self.inbox[at + 4:at + 4 + size]
            self.inbox = self.inbox[at + 4 + size:]
            payload = bytes(b ^ mask[i % 4] for i, b in enumerate(body))
            if b1 & 0x0F == 10:
                self.calls.append(('pong', payload.decode()))
                continue
            request = json.loads(payload)
            self.calls.append((request['method'], request['params']))
            self.answer(request)

    def answer(self, request):
        method, ident = request['method'], request['id']
        if method == self.refuse:
            body = {'jsonrpc': '2.0', 'id': ident, 'error': {'code': -32001, 'message': 'Method call error',
                                                             'data': {'reason': 'Not authorized'}}}
        else:
            result = {'auth.login_with_api_key': self.accept_key, 'system.version_short': '27.0.0-RC.1',
                      'update.status': UPDATE, 'app.query': APPS}[method]
            body = {'jsonrpc': '2.0', 'id': ident, 'result': result}
        self.outbox += server_frame(json.dumps({'jsonrpc': '2.0', 'method': 'collection_update', 'params': {}}).encode())
        text = json.dumps(body).encode()  # sent in two fragments to exercise continuation frames
        self.outbox += server_frame(text[:7], fin=False) + server_frame(text[7:], opcode=0)

    def recv(self, n):
        data, self.outbox = self.outbox[:n], self.outbox[n:]
        return data

    def close(self):
        pass


class TrueNASClientTests(unittest.TestCase):
    def test_reads_versions_through_the_websocket_api(self):
        nas = FakeNAS()
        live = tv.read('wss://nas.example/api/current', KEY, connector=lambda url, pin: (nas, 'nas.example', '/api/current'))
        self.assertEqual(live['truenas'], {'version': '27.0.0-RC.1', 'train': 'TrueNAS-27-RC', 'profile': 'EARLY_ADOPTER',
                                           'update': None})
        self.assertEqual(live['apps']['tailscale']['app_version'], 'v1.104.2')
        self.assertTrue(live['apps']['rustfs']['upgrade_available'])
        methods = [c[0] for c in nas.calls]
        self.assertEqual(methods, ['auth.login_with_api_key', 'pong', 'system.version_short', 'update.status', 'app.query'])
        self.assertEqual(nas.calls[0][1], [KEY])  # the key goes only to the server, in the login call

    def test_a_refused_key_or_call_stops_with_a_message_without_the_key(self):
        for nas, words in ((FakeNAS(accept_key=False), 'not accepted'), (FakeNAS(refuse='app.query'), 'Not authorized')):
            with self.assertRaises(tv.TrueNASError) as caught:
                tv.read('wss://nas.example/api/current', KEY, connector=lambda url, pin, n=nas: (n, 'nas.example', '/api/current'))
            self.assertIn(words, str(caught.exception))
            self.assertNotIn(KEY, str(caught.exception))

    def test_frames_are_masked_and_sized(self):
        for size in (5, 200, 70000):
            data = tv.frame(b'x' * size, mask=b'\x01\x02\x03\x04')
            self.assertEqual(data[0], 0x81)
            self.assertTrue(data[1] & 0x80)
        with self.assertRaises(tv.TrueNASError):
            tv.connect('https://nas.example/api/current')


class NasVersionTests(unittest.TestCase):
    PROFILE = {'versions': {'tailscale': '1.104.7', 'rustfs': '1.0.4', 'frigate': '0.18.3'},
               'truenas': {'url': 'wss://nas.example/api/current',
                           'apps': {'rustfs': 'rustfs', 'tailscale': 'tailscale', 'frigate': 'frigate', 'gone': 'gone'}}}

    def live(self):
        return tv.summarise('27.0.0-RC.1', UPDATE, APPS)

    def test_the_servers_versions_replace_the_hand_typed_ones(self):
        notes = []
        profile = uw.nas_versions(self.PROFILE, self.live(), notes)
        self.assertEqual(profile['versions']['tailscale'], 'v1.104.2')
        self.assertEqual(profile['versions']['truenas'], '27.0.0-RC.1')
        self.assertTrue(any('tailscale: the profile said 1.104.7, the server runs v1.104.2' in n for n in notes), notes)
        self.assertTrue(any('gone: not installed' in n for n in notes))
        self.assertFalse(any(n.startswith('rustfs:') for n in notes))  # same version: no note

    def test_the_servers_offers_become_findings(self):
        found = {f['id']: f for f in uw.nas_findings(self.PROFILE, self.live(), TODAY)}
        self.assertEqual(sorted(found), ['nas-train:truenas@27.0.0-RC.1', 'nas-update:rustfs@1.1.40:1.1.47',
                                         'nas-update:tailscale@1.4.23:1.4.30'])
        self.assertIn('1.0.7', found['nas-update:rustfs@1.1.40:1.1.47']['title'])
        self.assertTrue(all(f['recommendation'] == 'schedule' for f in found.values()))

    def test_without_the_server_the_profile_is_used_and_the_failure_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = minimal_source(Path(tmp) / 'src')
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = uw.run(source, Path(tmp) / 'out', dict(self.PROFILE), today=TODAY, nas_key=KEY,
                              nas_reader=lambda *a: (_ for _ in ()).throw(OSError('no route to host')))
            status = json.loads((Path(tmp) / 'out' / 'status.json').read_text())
        self.assertEqual(code, 1)
        self.assertTrue(any('TrueNAS versions: no route to host' in e for e in status['errors']))
        self.assertIsNone(status['truenas'])


def minimal_source(root):
    def write(path, value):
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(value if isinstance(value, str) else json.dumps(value))
    write('deployment/upstream-lock.json', {})
    write('integrations/mail/upstream.json', {'repository': 'https://github.com/example/webmail', 'commit': 'e' * 40,
                                              'version': '1.2.0'})
    write('deployment/build-lock.json', {'frappe_docker': {'url': 'https://github.com/frappe/frappe_docker.git',
                                                           'commit': 'd' * 40},
                                         'bench_version': '5.0.0', 'node_version': '24.1.0'})
    write('deployment/native-clients-lock.json', {'repository': 'https://github.com/example/konnectd', 'commit': 'b' * 40})
    write('deployment/upstream-watch.json', {'images': {}, 'sources': {
        'rustfs': {'name': 'RustFS', 'host': True, 'github': 'rustfs/rustfs', 'exposure': 'tailnet'},
        'tailscale': {'name': 'Tailscale', 'host': True, 'exposure': 'tailnet'},
        'frigate': {'name': 'Frigate', 'host': True, 'exposure': 'tailnet'},
        'truenas': {'name': 'TrueNAS', 'host': True, 'exposure': 'tailnet'}}})
    return root


class DecisionTests(unittest.TestCase):
    def finding(self, ident, recommendation='schedule'):
        return {'id': ident, 'component': 'RustFS', 'version': '1.0.4', 'title': 'x', 'recommendation': recommendation}

    def test_undecided_findings_are_counted_and_overdue_after_the_set_days(self):
        active = [self.finding('a'), self.finding('b'), self.finding('c', 'ignore'), self.finding('d')]
        first = {'a': '2026-11-20', 'b': '2026-11-29', 'c': '2026-11-01', 'd': '2026-11-01'}
        decisions = {'d': {'finding': 'd', 'decided': '2026-11-30', 'disposition': 'not affected', 'reason': 'r'}}
        undecided, overdue = uw.decide(active, decisions, first, TODAY, 7)
        self.assertEqual([f['id'] for f in undecided], ['a', 'b'])  # 'c' needs none (ignore), 'd' is decided
        self.assertEqual([f['id'] for f in overdue], ['a'])
        self.assertEqual(active[3]['decision']['disposition'], 'not affected')

    def test_a_wait_or_an_accepted_risk_ends_at_its_date(self):
        active = [self.finding('a')]
        decisions = {'a': {'finding': 'a', 'decided': '2026-11-01', 'disposition': 'wait', 'until': '2026-11-29',
                           'reason': 'r', 'item': 'P1'}}
        undecided, overdue = uw.decide(active, decisions, {'a': '2026-11-01'}, TODAY, 7)
        self.assertEqual(([f['id'] for f in undecided], [f['id'] for f in overdue]), (['a'], ['a']))

    def test_run_alerts_on_overdue_findings_and_keeps_first_seen(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = minimal_source(Path(tmp) / 'src')
            profile = {'versions': {'rustfs': '1.0.4'}, 'decide_within_days': 3}
            out_dir = Path(tmp) / 'out'
            real = uw.fetch
            answers = {'/repos/rustfs/rustfs/releases': [{'tag_name': '1.0.7', 'body': ''}],
                       '/repos/rustfs/rustfs/security-advisories': [], 'known_exploited': {'vulnerabilities': []}}

            def fake(url, data=None, headers=None):
                for part, value in answers.items():
                    if part in url:
                        return value
                raise urllib.error.HTTPError(url, 404, 'Not Found', {}, io.BytesIO(b''))
            uw.fetch = fake
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    uw.run(source, out_dir, profile, today=datetime.date(2026, 11, 20))
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    code = uw.run(source, out_dir, profile, today=TODAY)
            finally:
                uw.fetch = real
            state = json.loads((out_dir / 'state.json').read_text())
            status = json.loads((out_dir / 'status.json').read_text())
        release = 'release:rustfs@1.0.4:1.0.7'
        self.assertEqual(state['first_seen'][release], '2026-11-20')
        self.assertIn(release, status['overdue'])
        self.assertEqual((status['decide_within_days'], code), (3, 1))
        self.assertIn('ALERT no decision for 10 days: RustFS 1.0.4', out.getvalue())
        self.assertIn('without a decision', out.getvalue())

    def test_a_bad_decide_within_setting_is_the_default(self):
        self.assertEqual(uw.DECIDE_WITHIN, (7, 1, 30))


class RecordedDecisionsTests(unittest.TestCase):
    """docs/upstream-findings.json: one entry per decision, each complete."""

    def test_every_decision_is_complete(self):
        data = json.loads((ROOT / 'docs/upstream-findings.json').read_text(encoding='utf-8'))
        seen = set()
        for d in data['decisions']:
            self.assertNotIn(d['finding'], seen, 'one decision per finding')
            seen.add(d['finding'])
            self.assertIn(d['disposition'], uw.DISPOSITIONS, d['finding'])
            datetime.date.fromisoformat(d['decided'])
            self.assertTrue(d.get('reason', '').strip(), d['finding'] + ': a decision says why')
            self.assertTrue(d.get('checked', '').strip(), d['finding'] + ': what was checked (source, version)')
            if d['disposition'] in ('upgrade', 'wait', 'mitigated'):
                self.assertRegex(d.get('item', ''), r'^P\d+$', d['finding'] + ': an upgrade, a wait or a mitigation names its P item')
            if d['disposition'] in ('wait', 'mitigated', 'accepted'):
                datetime.date.fromisoformat(d['until'])
            if d['disposition'] == 'accepted':
                self.assertEqual(d.get('by'), 'owner', d['finding'] + ': only the owner accepts a risk')


class PreReleaseLabelTests(unittest.TestCase):
    def test_bare_labels_are_completed_from_the_tags(self):
        answers = {
            '/repos/rustfs/rustfs/security-advisories?per_page=100&state=published': [
                {'ghsa_id': 'GHSA-aaaa', 'severity': 'high', 'summary': 'Path traversal',
                 'vulnerabilities': [{'vulnerable_version_range': 'alpha.13 - alpha.78', 'patched_versions': 'alpha.79'}]},
                {'ghsa_id': 'GHSA-bbbb', 'severity': 'high', 'summary': 'Still open',
                 'vulnerabilities': [{'vulnerable_version_range': '<= 1.0.5', 'patched_versions': '1.0.6'}]}],
            '/repos/rustfs/rustfs/git/matching-refs/tags': [{'ref': 'refs/tags/1.0.0-alpha.79'},
                                                           {'ref': 'refs/tags/1.0.0-alpha.13'},
                                                           {'ref': 'refs/tags/1.0.0-alpha.78'},
                                                           {'ref': 'refs/tags/1.0.4'}]}

        class Fake(uw.Watch):
            def github(self, path):
                return answers[path]
        c = {'key': 'rustfs', 'name': 'RustFS', 'github': 'rustfs/rustfs', 'version': '1.0.4', 'exposure': 'tailnet'}
        found = [f for f in uw.check(Fake(), c, TODAY, set(), {}, False) if f['id'].startswith('advisory:')]
        self.assertEqual([f['id'] for f in found], ['advisory:rustfs@1.0.4:GHSA-bbbb'])  # alpha.79 fix: before 1.0.4
        self.assertIs(found[0]['affected'], True)

    def test_a_spaced_range_with_pre_releases_is_read(self):
        self.assertIs(uw.in_range('1.0.4', '1.0.0-alpha.13 - 1.0.0-alpha.78'), False)
        self.assertIs(uw.in_range('1.0.0', '0.9.0 - 1.0.2'), True)


if __name__ == '__main__':
    unittest.main()
