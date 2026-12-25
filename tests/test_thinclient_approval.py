"""P234 (owner, 13 December 2026: "lets just keep this to admin only. is sending code necessary? can the admin see
code on his panel? user spells out over phone to confirm"): the admin approves a waiting thin client in the ERP.

Three parts, each with the real module: the approval service next to the control server (it gives tag:thinclient and
nothing else, to the node that announced itself, only for the ERP; it can turn a request down), the ERP's rules (the
thin client's message, the entries, the typed match, the service's settings) and the ERP's calls on a fake site
(announce, the list, approve, refuse: the admin, the guard, the match, the expiry, the log). Headscale and the
presence guard are faked. The typed-code command, the fallback, is run with a fake `docker`.
"""
import datetime
import hashlib
import http.client
import importlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import types
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SERVICE_FILE = ROOT / 'integrations' / 'headscale' / 'thinclient_approval.py'
UNIT = ROOT / 'integrations' / 'headscale' / 'systemd' / 'headscale-thinclient-approval.service'
SCRIPT = ROOT / 'integrations' / 'headscale' / 'approve-thinclient.sh'


def load_service():
    spec = importlib.util.spec_from_file_location('thinclient_approval_service', SERVICE_FILE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


svc = load_service()
from erpnext_drive_integrations.private_network import thinclient_approval as rules  # noqa: E402

API_KEY = 'hskey-api-' + 'a' * 40
SECRET = 'tok_' + 'b' * 44
CODE = 'LAzpnEyHxUd6DONgq7bDVkLW'
MKEY = '185f9df460a383c487f43f14e18c1750'
FULL_MKEY = 'mkey:' + MKEY + 'c5' * 16
NOW = datetime.datetime(2026, 12, 13, 6, 0, tzinfo=datetime.timezone.utc)


def service_config(**extra):
    folder = Path(tempfile.mkdtemp())
    (folder / 'headscale-api-key').write_text(API_KEY + '\n', encoding='utf-8')
    (folder / 'erp-token-sha256').write_text(hashlib.sha256(SECRET.encode()).hexdigest(), encoding='utf-8')
    env = {'APPROVAL_BIND': '100.64.0.5', 'APPROVAL_ALLOW_FROM': '100.64.0.9, 172.18.0.4',
           'HEADSCALE_URL': 'http://100.64.0.5:8085', 'THINCLIENT_NAME_PREFIX': 'tc'}
    env.update(extra)
    return svc.settings(env, str(folder)), folder


class FakeHeadscale:
    """Headscale's REST API as the service uses it: register gives the node of the waiting request."""

    def __init__(self, node=None, register_error=None, reject_error=None):
        self.node = node if node is not None else {'id': '23', 'machineKey': FULL_MKEY, 'name': 'tc-a1b2c3',
                                                   'givenName': 'tc-a1b2c3', 'tags': [], 'user': {'name': 'x'}}
        self.register_error, self.reject_error = register_error, reject_error
        self.calls = []

    def call(self, method, path, body=None, query=None):
        self.calls.append((method, path, body, query))
        if path == 'auth/register' and self.register_error:
            raise svc.Refused(self.register_error, 'headscale_refused', 'x')
        if path == 'auth/reject':
            if self.reject_error:
                raise svc.Refused(self.reject_error, 'headscale_refused', 'x')
            return {}
        return {'node': dict(self.node)}


class Counter:
    def __init__(self, count=0):
        self.count = count

    def today(self, now):
        return now.strftime('%Y-%m-%d'), self.count

    def add(self, now):
        self.count += 1
        return self.count


class ServiceSettings(unittest.TestCase):
    def test_defaults_and_no_secret_in_the_environment(self):
        config, _ = service_config()
        self.assertEqual((config['port'], config['per_day'], config['expiry_days'], config['user']),
                         (8087, 100, 30, 'thinclient-approvals'))
        self.assertEqual(config['api_key'], API_KEY)
        self.assertEqual([str(a) for a in config['allow']], ['100.64.0.9', '172.18.0.4'])

    def test_ranges_and_refusals(self):
        for bad in ({'APPROVAL_BIND': '0.0.0.0'}, {'APPROVAL_BIND': ''}, {'APPROVAL_ALLOW_FROM': ''},
                    {'APPROVAL_ALLOW_FROM': 'erp.example.com'}, {'APPROVALS_PER_DAY_MAX': '0'},
                    {'APPROVALS_PER_DAY_MAX': '101'}, {'APPROVAL_PORT': '80'}, {'HEADSCALE_URL': 'http://vpn.example.com'},
                    {'HEADSCALE_URL': 'https://vpn.example.com/api'}, {'HEADSCALE_USER': 'a b'},
                    {'THINCLIENT_NAME_PREFIX': 'TC'}, {'HEADSCALE_THINCLIENT_EXPIRY_DAYS': '366'}):
            with self.assertRaises(svc.SettingsError, msg=bad):
                service_config(**bad)
        _, folder = service_config()
        (folder / 'erp-token-sha256').write_text('not a digest', encoding='utf-8')
        base = {'APPROVAL_BIND': '100.64.0.5', 'APPROVAL_ALLOW_FROM': '100.64.0.9', 'HEADSCALE_URL': 'http://100.64.0.5:8085'}
        with self.assertRaises(svc.SettingsError):
            svc.settings(base, str(folder))
        with self.assertRaises(svc.SettingsError) as missing:
            svc.settings(base, str(folder / 'none'))
        self.assertNotIn(API_KEY, str(missing.exception))

    def test_the_unit_holds_the_secrets_as_credentials_and_allows_no_network_by_default(self):
        unit = UNIT.read_text(encoding='utf-8')
        for line in ('DynamicUser=yes', 'IPAddressDeny=any', 'NoNewPrivileges=yes', 'ProtectSystem=strict',
                     'LoadCredential=headscale-api-key:', 'LoadCredential=erp-token-sha256:',
                     'StateDirectory=headscale-thinclient-approval', 'CapabilityBoundingSet=\n'):
            self.assertIn(line, unit)
        self.assertNotIn('Environment=HEADSCALE_API', unit)


class ServiceApproves(unittest.TestCase):
    def setUp(self):
        self.config, _ = service_config()
        self.log = mock.patch.object(svc, 'log').start()
        self.addCleanup(mock.patch.stopall)

    def test_a_waiting_thin_client_gets_the_thin_client_tag_and_its_expiry(self):
        hs, counter = FakeHeadscale(), Counter()
        out = svc.approve(self.config, hs, counter, CODE, MKEY, 'tc-a1b2c3', NOW)
        self.assertEqual(out, {'ok': True, 'node_id': '23', 'name': 'tc-a1b2c3', 'until': '2027-01-12',
                               'approved_today': 1})
        self.assertEqual(hs.calls[0], ('POST', 'auth/register',
                                       {'user': 'thinclient-approvals', 'authId': 'hskey-authreq-' + CODE}, None))
        self.assertEqual(hs.calls[1], ('POST', 'node/23/tags', {'tags': ['tag:thinclient']}, None))
        self.assertEqual(hs.calls[2], ('POST', 'node/23/expire', None, {'expiry': '2027-01-12T06:00:00Z'}))
        self.assertNotIn(CODE, ' '.join(str(c) for c in self.log.call_args_list))

    def test_only_the_thin_client_tag_is_ever_given(self):
        with self.assertRaises(svc.Refused) as refused:
            svc.request_fields(json.dumps({'code': CODE, 'machine_key': MKEY, 'name': 'tc-a1b2c3',
                                           'tags': ['tag:admin']}).encode())
        self.assertEqual(refused.exception.code, 'bad_request')
        hs = FakeHeadscale()
        svc.approve(self.config, hs, Counter(), CODE, MKEY, 'tc-a1b2c3', NOW)
        given = [c[2]['tags'] for c in hs.calls if c[1].endswith('/tags')]
        self.assertEqual(given, [['tag:thinclient']])
        self.assertEqual(svc.TAG, 'tag:thinclient')
        source = SERVICE_FILE.read_text(encoding='utf-8')
        self.assertEqual(source.count("'tag:"), 2, 'two tags in the whole service: TAG and PHONE_TAG')
        self.assertEqual(svc.PHONE_TAG, 'tag:phone')

    def test_another_device_behind_the_code_is_removed(self):
        hs = FakeHeadscale(node={'id': '24', 'machineKey': 'mkey:' + 'f' * 64, 'name': 'tc-a1b2c3', 'tags': []})
        with self.assertRaises(svc.Refused) as refused:
            svc.approve(self.config, hs, Counter(), CODE, MKEY, 'tc-a1b2c3', NOW)
        self.assertEqual(refused.exception.code, 'key_mismatch')
        self.assertEqual([c[:2] for c in hs.calls], [('POST', 'auth/register'), ('DELETE', 'node/24')])

    def test_not_a_thin_client_is_refused_and_undone(self):
        for change in ({'name': 'laptop-7'}, {'name': 'tc-a1b2c4'}, {'tags': ['tag:admin']},
                       {'tags': ['tag:thinclient', 'tag:server']}):
            node = dict(FakeHeadscale().node, **change)
            hs = FakeHeadscale(node=node)
            with self.assertRaises(svc.Refused, msg=change) as refused:
                svc.approve(self.config, hs, Counter(), CODE, MKEY, 'tc-a1b2c3', NOW)
            self.assertEqual(refused.exception.code, 'not_a_thin_client')
            undo = hs.calls[-1][:2]
            self.assertEqual(undo, ('POST', 'node/23/expire') if node['tags'] else ('DELETE', 'node/23'), change)
            self.assertFalse(any(c[1].endswith('/tags') for c in hs.calls), 'never tagged')
        hs = FakeHeadscale()
        with self.assertRaises(svc.Refused) as refused:
            svc.approve(self.config, hs, Counter(), CODE, MKEY, 'phone-a1b2c3', NOW)
        self.assertEqual((refused.exception.code, hs.calls), ('not_a_thin_client', []))

    def test_an_unknown_code_and_the_services_own_daily_limit(self):
        with self.assertRaises(svc.Refused) as refused:
            svc.approve(self.config, FakeHeadscale(register_error=500), Counter(), CODE, MKEY, 'tc-a1b2c3', NOW)
        self.assertEqual((refused.exception.status, refused.exception.code), (404, 'unknown_code'))
        hs = FakeHeadscale()
        with self.assertRaises(svc.Refused) as refused:
            svc.approve(self.config, hs, Counter(100), CODE, MKEY, 'tc-a1b2c3', NOW)
        self.assertEqual((refused.exception.code, hs.calls), ('daily_limit', []))

    def test_reject_turns_the_request_down_and_registers_nothing(self):
        hs = FakeHeadscale()
        self.assertEqual(svc.reject(hs, CODE), {'ok': True})
        self.assertEqual(hs.calls, [('POST', 'auth/reject', {'authId': 'hskey-authreq-' + CODE}, None)])
        with self.assertRaises(svc.Refused) as refused:
            svc.reject(FakeHeadscale(reject_error=500), CODE)
        self.assertEqual(refused.exception.code, 'unknown_code')
        for body in ({'code': CODE, 'tags': ['tag:admin']}, {'code': 'x'}, {}):
            with self.assertRaises(svc.Refused):
                svc.reject_fields(json.dumps(body).encode())

    def test_the_counter_starts_again_each_day(self):
        counter = svc.Counter(str(Path(tempfile.mkdtemp()) / 'count.json'))
        self.assertEqual(counter.today(NOW)[1], 0)
        counter.add(NOW)
        counter.add(NOW)
        self.assertEqual(counter.today(NOW)[1], 2)
        self.assertEqual(counter.today(NOW + datetime.timedelta(days=1))[1], 0)


class ServiceOverHttp(unittest.TestCase):
    """The running service on the loopback: only the ERP's address with the ERP's secret, only its two calls."""

    def start(self, allow):
        config, _ = service_config(APPROVAL_BIND='127.0.0.1', APPROVAL_ALLOW_FROM=allow)
        self.hs = FakeHeadscale()
        mock.patch.object(svc, 'log').start()
        self.addCleanup(mock.patch.stopall)
        from http.server import HTTPServer
        server = HTTPServer(('127.0.0.1', 0), svc.handler(config, self.hs, Counter()))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.base = f'http://127.0.0.1:{server.server_address[1]}'

    def post(self, body, secret=SECRET, path='/approve', method='POST'):
        request = urllib.request.Request(self.base + path, data=json.dumps(body).encode(), method=method,
                                         headers={'Authorization': 'Bearer ' + secret,
                                                  'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(request, timeout=5) as answer:
                return answer.status, json.loads(answer.read())
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read())

    def test_the_erp_approves_and_refuses(self):
        self.start('127.0.0.1')
        status, body = self.post({'code': CODE, 'machine_key': MKEY, 'name': 'tc-a1b2c3'})
        self.assertEqual((status, body['ok'], body['node_id']), (200, True, '23'))
        self.assertEqual(self.post({'code': CODE}, path='/reject'), (200, {'ok': True}))
        self.assertEqual(self.hs.calls[-1][:2], ('POST', 'auth/reject'))

    def test_a_wrong_secret_or_another_path_does_nothing(self):
        self.start('127.0.0.1')
        self.assertEqual(self.post({'code': CODE}, secret='wrong-' + 'x' * 30),
                         (401, {'ok': False, 'code': 'unauthorised'}))
        self.assertEqual(self.post({'code': CODE}, secret='wrong-' + 'x' * 30, path='/reject')[0], 401)
        self.assertEqual(self.post({}, path='/register')[0], 404)
        self.assertEqual(self.post({}, method='PUT')[0], 405)
        self.assertEqual(self.post({'code': CODE, 'machine_key': MKEY})[1]['code'], 'bad_request')
        self.assertEqual(self.hs.calls, [])
        with urllib.request.urlopen(self.base + '/healthz', timeout=5) as answer:
            self.assertEqual(json.loads(answer.read()), {'ok': True})

    def test_only_from_the_erps_address(self):
        self.start('100.64.0.9')
        status, body = self.post({'code': CODE, 'machine_key': MKEY, 'name': 'tc-a1b2c3'})
        self.assertEqual((status, body['code']), (403, 'not_allowed_from'))
        self.assertEqual(self.hs.calls, [])


PHONE_SECRET = 'ph_' + 'c' * 44
CREATED = '2026-12-13T06:00:00.123456789Z'
JOIN_KEY = 'hskey-auth-' + 'j' * 40


def phone_config(**extra):
    config, folder = service_config(**extra)
    (folder / 'erp-phone-token-sha256').write_text(hashlib.sha256(PHONE_SECRET.encode()).hexdigest(),
                                                   encoding='utf-8')
    env = {'APPROVAL_BIND': '100.64.0.5', 'APPROVAL_ALLOW_FROM': '100.64.0.9, 172.18.0.4',
           'HEADSCALE_URL': 'http://100.64.0.5:8085', 'THINCLIENT_NAME_PREFIX': 'tc'}
    env.update(extra)
    return svc.settings(env, str(folder))


class FakePhoneHeadscale:
    """Headscale's REST API for phone keys: users, preauthkey (with its answer as 0.29.8 gives it), expire, nodes."""

    def __init__(self, answer=None, nodes=None, fail=()):
        self.answer = answer if answer is not None else {
            'id': '41', 'key': JOIN_KEY, 'reusable': False, 'ephemeral': True, 'used': False,
            'createdAt': CREATED, 'aclTags': ['tag:phone'], 'user': {'id': '7', 'name': 'phone-keys'}}
        self.nodes, self.fail, self.calls, self.down = nodes or [], set(fail), [], False

    def call(self, method, path, body=None, query=None):
        self.calls.append((method, path, body, query))
        if self.down:
            raise svc.Refused(502, 'headscale_unreachable', 'Headscale could not be reached')
        if path in self.fail:
            raise svc.Refused(500, 'headscale_refused', 'Headscale answered 500')
        if path == 'user':
            return {'users': [{'id': '7', 'name': 'phone-keys'}, {'id': '1', 'name': 'admin'}]}
        if path == 'preauthkey':
            return {'preAuthKey': dict(self.answer)}
        if path == 'node':
            return {'nodes': self.nodes}
        return {}


def phone_node(ident, key_id, created=CREATED, tags=('tag:phone',)):
    return {'id': ident, 'name': f'phone-{ident}', 'tags': list(tags),
            'preAuthKey': {'id': key_id, 'createdAt': created, 'key': JOIN_KEY}}


class ServicePhoneKeys(unittest.TestCase):
    """P241 (#225 plan B1, review 7912164769): the phone paths, their own token, a dedicated user, ids never keys."""

    def setUp(self):
        self.config = phone_config()
        self.log = mock.patch.object(svc, 'log').start()
        self.addCleanup(mock.patch.stopall)
        self.pending = svc.Pending(str(Path(tempfile.mkdtemp()) / 'pending.json'))

    def logged(self):
        return ' '.join(str(c) for c in self.log.call_args_list)

    def test_settings_a_dedicated_user_and_a_token_of_its_own(self):
        self.assertEqual((self.config['phone_user'], self.config['phone_per_day']), ('phone-keys', 100))
        self.assertEqual(self.config['phone_token_sha256'], hashlib.sha256(PHONE_SECRET.encode()).hexdigest())
        self.assertIsNone(service_config()[0]['phone_token_sha256'], 'no credential, no phone paths')
        for bad in ({'PHONE_KEY_USER': 'admin'}, {'PHONE_KEY_USER': 'person@example.com'},
                    {'PHONE_KEY_USER': 'thinclient-approvals'}, {'PHONE_KEY_USER': 'a b'},
                    {'PHONE_KEYS_PER_DAY_MAX': '0'}, {'PHONE_KEYS_PER_DAY_MAX': '1001'}):
            with self.assertRaises(svc.SettingsError, msg=bad):
                phone_config(**bad)
        _, folder = service_config()
        (folder / 'erp-phone-token-sha256').write_text((folder / 'erp-token-sha256').read_text(), encoding='utf-8')
        with self.assertRaises(svc.SettingsError):
            svc.settings({'APPROVAL_BIND': '100.64.0.5', 'APPROVAL_ALLOW_FROM': '100.64.0.9',
                          'HEADSCALE_URL': 'http://100.64.0.5:8085'}, str(folder))

    def test_the_key_is_single_use_ephemeral_tag_phone_under_the_dedicated_user(self):
        hs = FakePhoneHeadscale()
        out = svc.phone_key(self.config, hs, Counter(), self.pending, 600, NOW)
        self.assertEqual(out, {'ok': True, 'key': JOIN_KEY, 'id': '41', 'created': '2026-12-13T06:00:00Z'})
        self.assertEqual(hs.calls[0], ('GET', 'user', None, {'name': 'phone-keys'}))
        self.assertEqual(hs.calls[1], ('POST', 'preauthkey', {'user': 7, 'reusable': False, 'ephemeral': True,
                                                              'expiration': '2026-12-13T06:10:00Z',
                                                              'aclTags': ['tag:phone']}, None))
        self.assertEqual(self.pending.load(), [{'id': '41', 'created': '2026-12-13T06:00:00Z',
                                                'expires': (NOW + datetime.timedelta(minutes=10)).timestamp(),
                                                'made': NOW.timestamp(), 'acked': False}])
        self.assertNotIn(JOIN_KEY, Path(self.pending.path).read_text())
        self.assertNotIn(JOIN_KEY, self.logged())

    def test_the_request_is_exactly_tag_phone_60_to_3600_seconds_ephemeral(self):
        self.assertEqual(svc.phone_key_fields(json.dumps({'tag': 'tag:phone', 'seconds': 3600,
                                                          'ephemeral': True}).encode()), 3600)
        for body in ({'tag': 'tag:admin', 'seconds': 600, 'ephemeral': True},
                     {'tag': 'tag:phone', 'seconds': 59, 'ephemeral': True},
                     {'tag': 'tag:phone', 'seconds': 3601, 'ephemeral': True},
                     {'tag': 'tag:phone', 'seconds': True, 'ephemeral': True},
                     {'tag': 'tag:phone', 'seconds': 600, 'ephemeral': False},
                     {'tag': 'tag:phone', 'seconds': 600, 'ephemeral': True, 'reusable': True}, ['x']):
            with self.assertRaises(svc.Refused, msg=body):
                svc.phone_key_fields(json.dumps(body).encode())

    def test_a_wrong_answer_from_headscale_expires_the_key_and_refuses(self):
        good = FakePhoneHeadscale().answer
        for change in ({'aclTags': ['tag:phone', 'tag:server']}, {'aclTags': []}, {'reusable': True},
                       {'ephemeral': False}, {'createdAt': ''}, {'key': ''}):
            hs = FakePhoneHeadscale(answer=dict(good, **change))
            with self.assertRaises(svc.Refused, msg=change) as refused:
                svc.phone_key(self.config, hs, Counter(), self.pending, 600, NOW)
            self.assertEqual(refused.exception.code, 'headscale_unreachable')
            self.assertEqual(hs.calls[-1][:3], ('POST', 'preauthkey/expire', {'id': 41}), change)
        hs = FakePhoneHeadscale(answer=dict(good, id=''))
        with self.assertRaises(svc.Refused):
            svc.phone_key(self.config, hs, Counter(), self.pending, 600, NOW)
        self.assertEqual(self.pending.load(), [])
        self.assertNotIn(JOIN_KEY, self.logged())

    def test_the_services_own_daily_limit_counts_every_key_made(self):
        hs = FakePhoneHeadscale()
        with self.assertRaises(svc.Refused) as refused:
            svc.phone_key(self.config, hs, Counter(100), self.pending, 600, NOW)
        self.assertEqual((refused.exception.code, hs.calls), ('daily_limit', []))
        counter = Counter()
        with self.assertRaises(svc.Refused):
            svc.phone_key(self.config, FakePhoneHeadscale(answer={}), counter, self.pending, 600, NOW)
        self.assertEqual(counter.count, 1, 'a refused key still counts')
        with self.assertRaises(svc.Refused):   # the user is not on Headscale: no key, nothing counted
            svc.phone_key(dict(self.config, phone_user='nobody'), FakePhoneHeadscale(), counter, self.pending, 600,
                          NOW)
        self.assertEqual(counter.count, 1)

    def test_ack_and_expire_only_for_keys_this_service_made(self):
        hs = FakePhoneHeadscale()
        svc.phone_key(self.config, hs, Counter(), self.pending, 600, NOW)
        for call in (lambda: svc.phone_key_ack(self.pending, '42'), lambda: svc.phone_key_expire(hs, self.pending, '9')):
            with self.assertRaises(svc.Refused) as refused:
                call()
            self.assertEqual(refused.exception.code, 'unknown_key')
        self.assertEqual(svc.phone_key_ack(self.pending, '41'), {'ok': True})
        self.assertTrue(self.pending.load()[0]['acked'])
        self.assertEqual(svc.phone_key_expire(hs, self.pending, '41'), {'ok': True})
        self.assertEqual(hs.calls[-1][:3], ('POST', 'preauthkey/expire', {'id': 41}))
        self.assertEqual(self.pending.load(), [])
        for body in ({'key': JOIN_KEY}, {'id': 'x'}, {'id': '41', 'key': JOIN_KEY}, {'id': True}):
            with self.assertRaises(svc.Refused, msg=body):
                svc.id_fields(json.dumps(body).encode())

    def test_an_unacknowledged_key_is_expired_after_120_seconds(self):
        hs = FakePhoneHeadscale()
        svc.phone_key(self.config, hs, Counter(), self.pending, 600, NOW)
        hs.answer = dict(hs.answer, id='42')
        svc.phone_key(self.config, hs, Counter(), self.pending, 600, NOW)
        svc.phone_key_ack(self.pending, '42')
        svc.sweep(hs, self.pending, NOW + datetime.timedelta(seconds=120))
        self.assertFalse([c for c in hs.calls if c[1] == 'preauthkey/expire'], 'not before 120 s')
        svc.sweep(hs, self.pending, NOW + datetime.timedelta(seconds=121))
        self.assertEqual([c[2] for c in hs.calls if c[1] == 'preauthkey/expire'], [{'id': 41}])
        self.assertEqual([e['id'] for e in self.pending.load()], ['42'], 'the acknowledged key is kept')
        svc.sweep(hs, self.pending, NOW + datetime.timedelta(minutes=59))
        self.assertEqual(len(self.pending.load()), 1, 'known for an hour, also past its own expiry')
        svc.sweep(hs, self.pending, NOW + datetime.timedelta(hours=1))
        self.assertEqual(self.pending.load(), [])

    def test_the_removal_of_a_key_past_its_own_expiry_is_finished_at_once(self):
        # Third review, S3: the file had forgotten the key, so a node that was removed was reported as not finished.
        hs = FakePhoneHeadscale(nodes=[phone_node('1', '41')])
        svc.phone_key(self.config, hs, Counter(), self.pending, 600, NOW)
        svc.phone_key_ack(self.pending, '41')
        later = NOW + datetime.timedelta(minutes=20)
        svc.sweep(hs, self.pending, later)
        hs.calls.clear()
        self.assertEqual(svc.remove_phone_nodes(hs, self.pending, {('41', '2026-12-13T06:00:00Z')}, later),
                         {'ok': True, 'removed': ['1'], 'failed': 0})
        self.assertEqual([c[:2] for c in hs.calls], [('GET', 'node'), ('DELETE', 'node/1')], 'nothing left to expire')
        self.assertEqual(self.pending.load(), [])

    def test_a_phone_node_that_names_no_join_key_keeps_the_removal_unfinished(self):
        # Third review, S1: it was skipped and the removal said "finished".
        pair = ('41', '2026-12-13T06:00:00Z')
        later = NOW + datetime.timedelta(days=1)
        for made in (None, {}, {'id': '41'}, {'id': '41', 'createdAt': 'x'}, {'createdAt': CREATED}):
            odd = dict(phone_node('2', '41'), preAuthKey=made)
            hs = FakePhoneHeadscale(nodes=[odd, phone_node('1', '41')])
            self.assertEqual(svc.remove_phone_nodes(hs, self.pending, {pair}, later),
                             {'ok': True, 'removed': ['1'], 'failed': 1}, made)
            self.assertIn('phone node 2: Headscale names no join key', self.logged())
            self.assertEqual([e['id'] for e in self.pending.load()], ['41'], 'the sweep and the ERP go on')
            hs.nodes = [dict(odd, tags=['tag:thinclient'])]   # the device is gone; one with another tag is no phone
            svc.sweep(hs, self.pending, later)
            self.assertEqual(self.pending.load(), [])

    def test_a_failed_expire_is_tried_again_at_the_next_pass(self):
        hs = FakePhoneHeadscale()
        svc.phone_key(self.config, hs, Counter(), self.pending, 600, NOW)
        hs.fail.add('preauthkey/expire')
        svc.sweep(hs, self.pending, NOW + datetime.timedelta(seconds=200))
        self.assertEqual(len(self.pending.load()), 1)
        hs.fail.clear()
        svc.sweep(hs, self.pending, NOW + datetime.timedelta(seconds=210))
        self.assertEqual(self.pending.load(), [])

    def test_removal_deletes_only_nodes_tagged_exactly_tag_phone_with_a_listed_key_id_and_time(self):
        nodes = [phone_node('1', '41'),                                     # listed: removed
                 phone_node('2', '41', created='2026-01-01T00:00:00Z'),      # same id, other time (a rebuilt server)
                 phone_node('3', '41', tags=('tag:phone', 'tag:server')),    # another tag as well
                 phone_node('4', '41', tags=('tag:thinclient',)),            # a thin client
                 phone_node('5', '43')]                                      # another key
        hs = FakePhoneHeadscale(nodes=nodes)
        keys = svc.remove_fields(json.dumps({'keys': [{'id': '41', 'created': '2026-12-13T06:00:00Z'}]}).encode())
        self.assertEqual(svc.remove_phone_nodes(hs, self.pending, keys), {'ok': True, 'removed': ['1'], 'failed': 0})
        self.assertEqual([c[:2] for c in hs.calls if c[0] == 'DELETE'], [('DELETE', 'node/1')])
        hs = FakePhoneHeadscale(nodes=nodes[:1], fail={'node/1'})
        self.assertEqual(svc.remove_phone_nodes(hs, self.pending, keys)['failed'], 1)
        for body in ({'keys': []}, {'keys': [{'id': '41'}]}, {'keys': [{'id': '41', 'created': 'x'}]},
                     {'keys': [{'id': '41', 'created': CREATED}] * 201}, {'keys': 'x'}):
            with self.assertRaises(svc.Refused):
                svc.remove_fields(json.dumps(body).encode())

    def test_removal_expires_the_persons_open_keys_before_it_reads_the_nodes(self):
        # Review of #487, 2: a key given a moment ago stays valid up to 60 minutes, so the phone could join again.
        hs = FakePhoneHeadscale(nodes=[phone_node('1', '41')])
        svc.phone_key(self.config, hs, Counter(), self.pending, 3600, NOW)
        svc.phone_key_ack(self.pending, '41')
        hs.answer = dict(hs.answer, id='42')
        svc.phone_key(self.config, hs, Counter(), self.pending, 3600, NOW)   # another person's
        hs.calls.clear()
        keys = {('41', '2026-12-13T06:00:00Z'), ('42', '2026-01-01T00:00:00Z')}   # 42: the same id, another time
        self.assertEqual(svc.remove_phone_nodes(hs, self.pending, keys, NOW),
                         {'ok': True, 'removed': ['1'], 'failed': 0})
        self.assertEqual([c[:3] for c in hs.calls], [('POST', 'preauthkey/expire', {'id': 41}), ('GET', 'node', None),
                                                     ('DELETE', 'node/1', None)])
        self.assertEqual([(e['id'], e.get('end')) for e in self.pending.load()], [('42', None)])

    def test_a_key_that_removal_could_not_expire_is_never_acknowledged_and_tried_again(self):
        hs = FakePhoneHeadscale(nodes=[phone_node('1', '41')])
        svc.phone_key(self.config, hs, Counter(), self.pending, 3600, NOW)
        svc.phone_key_ack(self.pending, '41')
        hs.fail.add('preauthkey/expire')
        out = svc.remove_phone_nodes(hs, self.pending, {('41', '2026-12-13T06:00:00Z')}, NOW)
        self.assertEqual((out['removed'], out['failed']), (['1'], 1), 'the nodes still go')
        with self.assertRaises(svc.Refused) as refused:
            svc.phone_key_ack(self.pending, '41')
        self.assertEqual(refused.exception.code, 'unknown_key')
        hs.fail.clear()
        hs.nodes = [phone_node('7', '41')]   # joined with the key that was still open
        svc.sweep(hs, self.pending, NOW + datetime.timedelta(seconds=10))
        self.assertIn(('DELETE', 'node/7'), [c[:2] for c in hs.calls])
        self.assertEqual(self.pending.load(), [])

    def test_a_removal_that_failed_goes_on_at_every_sweep_until_it_succeeds(self):
        # Second review of #487, 1: the key was tried again, its node never.
        hs = FakePhoneHeadscale(nodes=[phone_node('1', '41'), phone_node('2', '9')], fail={'node/1'})
        pair = ('41', '2026-12-13T06:00:00Z')   # not in the file any more
        self.assertEqual(svc.remove_phone_nodes(hs, self.pending, {pair}, NOW),
                         {'ok': True, 'removed': [], 'failed': 1})
        self.assertEqual(self.pending.load(), [{'id': pair[0], 'created': pair[1], 'end': True,
                                                'until': (NOW + datetime.timedelta(hours=1)).timestamp()}])
        svc.sweep(hs, self.pending, NOW + datetime.timedelta(days=2))
        self.assertEqual(len(self.pending.load()), 1, 'still refused: kept, however long it takes')
        hs.fail.clear()
        svc.sweep(hs, self.pending, NOW + datetime.timedelta(days=2, seconds=10))
        self.assertEqual(self.pending.load(), [])
        self.assertEqual([c[1] for c in hs.calls if c[0] == 'DELETE'], ['node/1'] * 3, 'never another person\'s node')

    def test_after_a_lost_file_a_key_is_watched_until_it_can_no_longer_be_used(self):
        # Security review of the follow-up, 5: the key may still be open, and its phone joins again after the removal.
        hs = FakePhoneHeadscale(nodes=[phone_node('1', '41')])
        pair = ('41', '2026-12-13T06:00:00Z')
        out = svc.remove_phone_nodes(hs, self.pending, {pair}, NOW)
        self.assertEqual((out['removed'], out['failed']), (['1'], 1), 'its node goes; not finished')
        hs.nodes = [phone_node('7', '41')]
        svc.sweep(hs, self.pending, NOW + datetime.timedelta(minutes=59))
        self.assertEqual([c[1] for c in hs.calls if c[0] == 'DELETE'], ['node/1', 'node/7'])
        hs.nodes = [phone_node('8', '41')]
        svc.sweep(hs, self.pending, NOW + datetime.timedelta(hours=1))
        self.assertEqual([c[1] for c in hs.calls if c[0] == 'DELETE'], ['node/1', 'node/7', 'node/8'], 'once more')
        self.assertEqual(self.pending.load(), [])
        self.assertFalse([c for c in hs.calls if c[1] == 'preauthkey/expire'], 'never by an id this file does not know')

    def test_an_answer_that_is_no_list_of_nodes_is_never_read_as_none_left(self):
        # Security review of the follow-up, 3.
        pair = ('41', CREATED[:19] + 'Z')
        for nodes in ({}, None, 'x', {'1': phone_node('1', '41')}):
            hs = FakePhoneHeadscale()
            hs.nodes = nodes
            with self.assertRaises(svc.Refused, msg=nodes) as refused:
                svc.remove_phone_nodes(hs, self.pending, {pair}, NOW + datetime.timedelta(days=1))
            self.assertEqual(refused.exception.code, 'headscale_unreachable')
            self.assertEqual([e['id'] for e in self.pending.load()], ['41'], 'kept for the next sweep')
        for body, good in ((b'', False), (b'[]', False), (b'null', False), (b'x', False), (b'{}', True),
                           (http.client.IncompleteRead(b''), False)):
            answer = mock.MagicMock()
            answer.__enter__.return_value.read.side_effect = [body]
            client = svc.Headscale('http://100.64.0.5:8085', 'k', opener=lambda *a, **k: answer)
            if good:
                self.assertEqual(client.call('DELETE', 'node/1'), {})
                continue
            with self.assertRaises(svc.Refused, msg=body) as refused:
                client.call('GET', 'node')
            self.assertEqual(refused.exception.code, 'headscale_unreachable')

    def test_a_sweep_stops_at_a_control_server_that_is_down_also_for_keys_nobody_acknowledged(self):
        hs = FakePhoneHeadscale()
        for ident in ('41', '42', '43'):
            hs.answer = dict(hs.answer, id=ident)
            svc.phone_key(self.config, hs, Counter(), self.pending, 3600, NOW)
        hs.calls.clear()
        hs.down = True
        svc.sweep(hs, self.pending, NOW + datetime.timedelta(seconds=200))
        self.assertEqual((len(hs.calls), len(self.pending.load())), (1, 3), 'one time-out, not one for each key')

    def test_a_control_server_that_is_down_is_asked_once_and_everything_is_kept(self):
        # Second review of #487, 5: not one time-out for each key.
        hs = FakePhoneHeadscale(nodes=[phone_node('1', '41'), phone_node('2', '42')])
        for ident in ('41', '42'):
            hs.answer = dict(hs.answer, id=ident)
            svc.phone_key(self.config, hs, Counter(), self.pending, 3600, NOW)
            svc.phone_key_ack(self.pending, ident)
        keys = {('41', '2026-12-13T06:00:00Z'), ('42', '2026-12-13T06:00:00Z')}
        hs.calls.clear()
        hs.down = True
        with self.assertRaises(svc.Refused) as refused:
            svc.remove_phone_nodes(hs, self.pending, keys, NOW)
        self.assertEqual((refused.exception.code, len(hs.calls)), ('headscale_unreachable', 1))
        self.assertEqual([e.get('end') for e in self.pending.load()], [True, True])
        svc.sweep(hs, self.pending, NOW + datetime.timedelta(seconds=10))
        self.assertEqual(len(hs.calls), 2, 'one try in a sweep')
        hs.down = False
        svc.sweep(hs, self.pending, NOW + datetime.timedelta(seconds=20))
        self.assertEqual(self.pending.load(), [])
        self.assertEqual([c[1] for c in hs.calls if c[0] == 'DELETE'], ['node/1', 'node/2'])

    def test_a_key_that_cannot_be_held_is_expired_and_refused(self):
        hs = FakePhoneHeadscale()
        with mock.patch.object(self.pending, 'save', side_effect=OSError('disk full')):
            with self.assertRaises(svc.Refused) as refused:
                svc.phone_key(self.config, hs, Counter(), self.pending, 600, NOW)
        self.assertEqual((refused.exception.status, refused.exception.code), (502, 'headscale_unreachable'))
        self.assertEqual(hs.calls[-1][:3], ('POST', 'preauthkey/expire', {'id': 41}))
        self.assertNotIn(JOIN_KEY, self.logged())

    def test_the_server_sweeps_between_requests_at_most_every_10_seconds_and_only_with_phone_keys(self):
        for config, expected in ((dict(self.config, bind='127.0.0.1', port=0), 1),
                                 (dict(self.config, bind='127.0.0.1', port=0, phone_token_sha256=None), 0)):
            server = svc.make_server(config, FakePhoneHeadscale(), Counter(), Counter(), self.pending)
            self.addCleanup(server.server_close)
            with mock.patch.object(svc, 'sweep') as sweep:
                server.service_actions()
                server.service_actions()    # within 10 seconds: not again
                self.assertEqual(sweep.call_count, expected)
            with mock.patch.object(svc, 'sweep', side_effect=RuntimeError('x')):
                server.last = None
                server.service_actions()    # a failed pass never stops the service

    def test_the_drop_in_holds_the_phone_credential_and_the_unit_stays_as_it_was(self):
        drop_in = (UNIT.parent / 'headscale-thinclient-approval.service.d' / 'phones.conf').read_text(encoding='utf-8')
        self.assertIn('LoadCredential=erp-phone-token-sha256:/etc/headscale-thinclient-approval/', drop_in)
        self.assertNotIn('erp-phone-token', UNIT.read_text(encoding='utf-8'), 'no phones: the unit is unchanged')


class ServicePhoneOverHttp(unittest.TestCase):
    """The phone paths over HTTP: only with the phone token, and only where the phone credential is given."""

    post = ServiceOverHttp.post

    def start(self, allow, phones=True):
        config = phone_config(APPROVAL_BIND='127.0.0.1', APPROVAL_ALLOW_FROM=allow)
        if not phones:
            config['phone_token_sha256'] = None
        self.hs = FakePhoneHeadscale(nodes=[phone_node('1', '41')])
        mock.patch.object(svc, 'log').start()
        self.addCleanup(mock.patch.stopall)
        pending = svc.Pending(str(Path(tempfile.mkdtemp()) / 'pending.json'))
        from http.server import HTTPServer
        server = HTTPServer(('127.0.0.1', 0), svc.handler(config, self.hs, Counter(), Counter(), pending))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.base = f'http://127.0.0.1:{server.server_address[1]}'

    def test_each_token_opens_only_its_own_paths(self):
        self.start('127.0.0.1')
        ask = {'tag': 'tag:phone', 'seconds': 600, 'ephemeral': True}
        self.assertEqual(self.post(ask, path='/phone-key')[0], 401, 'the thin-client token opens no phone path')
        self.assertEqual(self.post({'code': CODE}, secret=PHONE_SECRET, path='/reject')[0], 401)
        status, body = self.post(ask, secret=PHONE_SECRET, path='/phone-key')
        self.assertEqual((status, body['id'], body['key']), (200, '41', JOIN_KEY))
        self.assertEqual(self.post({'id': '41'}, secret=PHONE_SECRET, path='/phone-key-ack'), (200, {'ok': True}))
        self.assertEqual(self.post({'id': '9'}, secret=PHONE_SECRET, path='/phone-key-expire'),
                         (404, {'ok': False, 'code': 'unknown_key'}))
        status, body = self.post({'keys': [{'id': '41', 'created': CREATED}]}, secret=PHONE_SECRET,
                                 path='/phone-nodes-remove')
        self.assertEqual((status, body['removed']), (200, ['1']))

    def test_the_phone_token_on_approve_and_the_16_kb_limit(self):
        self.start('127.0.0.1')
        self.assertEqual(self.post({'code': CODE, 'machine_key': MKEY, 'name': 'tc-a1b2c3'}, secret=PHONE_SECRET)[0],
                         401, 'the phone token opens no thin-client path')
        keys = [{'id': str(n), 'created': CREATED} for n in range(200)]
        self.assertEqual(self.post({'keys': keys}, secret=PHONE_SECRET, path='/phone-nodes-remove')[0], 200,
                         'over 1 KB is fine on a phone path')
        self.assertEqual(self.post({'keys': keys, 'pad': 'x' * 16384}, secret=PHONE_SECRET,
                                   path='/phone-nodes-remove'), (400, {'ok': False, 'code': 'bad_request'}))

    def test_no_phone_credential_no_phone_paths(self):
        self.start('127.0.0.1', phones=False)
        self.assertEqual(self.post({'tag': 'tag:phone', 'seconds': 600, 'ephemeral': True}, secret=PHONE_SECRET,
                                   path='/phone-key')[0], 404)
        self.assertEqual(self.hs.calls, [])

    def test_the_phone_paths_only_from_the_erps_address(self):
        self.start('100.64.0.9')
        status, body = self.post({'id': '41'}, secret=PHONE_SECRET, path='/phone-key-ack')
        self.assertEqual((status, body['code']), (403, 'not_allowed_from'))


def entry(**change):
    fields = {'code': CODE, 'machine_key': MKEY, 'name': 'tc-a1b2c3'}
    out = dict(fields, id=rules.entry_id(fields), first_seen=1000.0, last_seen=1000.0, status='waiting',
               address='203.0.113.7')
    out.update(change)
    return out


class Rules(unittest.TestCase):
    def test_the_thin_clients_message(self):
        self.assertEqual(rules.announced('LAzp nEyH xUd6 DONg q7bD VkLW', MKEY, 'tc-a1b2c3'),
                         {'code': CODE, 'machine_key': MKEY, 'name': 'tc-a1b2c3'})
        self.assertEqual(rules.announced('hskey-authreq-' + CODE, MKEY, 'thinclient-0a1b2c-weak')['code'], CODE)
        for code, key, name in (('', MKEY, 'tc-a1b2c3'), (CODE, MKEY[:-1], 'tc-a1b2c3'), (CODE, MKEY, 'laptop'),
                                (CODE, MKEY, 'TC-A1B2C3'), (CODE, MKEY, 'tc-a1b2c3-strong'), (None, None, None),
                                ('bad code!', MKEY, 'tc-a1b2c3')):
            with self.assertRaises(rules.RuleError, msg=(code, key, name)) as refused:
                rules.announced(code, key, name)
            self.assertEqual(refused.exception.code, 'not_a_thin_client')

    def test_an_entry_per_name_and_code(self):
        a = rules.entry_id({'name': 'tc-a1b2c3', 'code': CODE})
        self.assertRegex(a, rules.ENTRY_ID)
        self.assertNotEqual(a, rules.entry_id({'name': 'tc-a1b2c3', 'code': CODE[:-1] + 'X'}))
        self.assertNotEqual(a, rules.entry_id({'name': 'tc-a1b2c4', 'code': CODE}))

    def test_the_listing_shows_only_waiting_thin_clients(self):
        rows = [entry(), entry(id='b' * 16, name='tc-000002', first_seen=1500.0, last_seen=2700.0),
                entry(id='c' * 16, first_seen=0.0, last_seen=2700.0),      # asked 46 minutes ago: expired
                entry(id='d' * 16, first_seen=2600.0, last_seen=2500.0),   # silent for over 3 minutes: gone
                'not an entry']
        now = 2800.0
        self.assertEqual([r['id'] for r in rules.pending(rows, now, 30)], ['b' * 16])   # the first is silent too
        rows[0]['last_seen'] = 2790.0
        self.assertEqual([r['id'] for r in rules.pending(rows, now, 30)], [rows[0]['id'], 'b' * 16])
        self.assertEqual(rules.state(rows[2], now, 30), 'expired')
        self.assertEqual(rules.state(rows[2], now, 120), 'waiting')
        self.assertEqual(rules.state(rows[3], now, 30), 'gone')
        row = rules.row(rows[0], now, 30)
        self.assertEqual(row, {'id': rows[0]['id'], 'name': 'tc-a1b2c3', 'code': 'LAzp nEyH xUd6 DONg q7bD VkLW',
                               'asked': 1000, 'address': '203.0.113.7', 'minutes_left': 0})
        self.assertNotIn('machine_key', row)

    def test_the_typed_match(self):
        self.assertTrue(rules.matches(CODE, 'bDVkLW'))
        self.assertTrue(rules.matches(CODE, 'bdvklw'), 'letters without case, as spelled over the phone')
        self.assertTrue(rules.matches(CODE, ' bDV kLW '))
        for typed in ('bDVkLx', 'DVkLW', 'qbDVkLW', '', None, 'LAzpnE', 123456):
            self.assertFalse(rules.matches(CODE, typed), typed)

    def test_the_service_settings(self):
        self.assertIsNone(rules.service_config(None))
        self.assertIsNone(rules.service_config({'enabled': False, 'url': 'x'}))
        self.assertEqual(rules.service_config({'url': 'http://100.64.0.5:8087/', 'token': SECRET}),
                         {'url': 'http://100.64.0.5:8087', 'token': SECRET})
        for bad in ({'url': 'http://example.com:8087', 'token': SECRET}, {'url': 'http://127.0.0.1:8087', 'token': SECRET},
                    {'url': 'https://approve.example.com/x', 'token': SECRET}, {'url': 'http://100.64.0.5:8087'},
                    {'url': 'http://100.64.0.5:8087', 'token': 'short'}, 'x'):
            with self.assertRaises(rules.RuleError, msg=bad) as refused:
                rules.service_config(bad)
            self.assertNotIn(SECRET, str(refused.exception))

    def test_the_client_names_the_services_refusals(self):
        def opener_for(status, body, expect):
            def opener(request, timeout=None):
                self.assertEqual(request.get_header('Authorization'), 'Bearer ' + SECRET)
                self.assertEqual((request.full_url.rsplit('/', 1)[1], json.loads(request.data)), expect)
                if status != 200:
                    raise urllib.error.HTTPError(request.full_url, status, 'x', {}, io.BytesIO(json.dumps(body).encode()))
                return io.BytesIO(json.dumps(body).encode())
            return opener
        config = {'url': 'http://100.64.0.5:8087', 'token': SECRET}
        approve = ('approve', {'code': CODE, 'machine_key': MKEY, 'name': 'tc-a1b2c3'})
        out = rules.Service(config, opener_for(200, {'ok': True, 'node_id': '23', 'name': 'tc-a1b2c3',
                                                     'until': '2027-01-12'}, approve)).approve(entry())
        self.assertEqual(out, {'node_id': '23', 'name': 'tc-a1b2c3', 'until': '2027-01-12'})
        for status, code, want in ((404, 'unknown_code', 'unknown_code'), (409, 'key_mismatch', 'key_mismatch'),
                                   (409, 'not_a_thin_client', 'not_a_thin_client'), (429, 'daily_limit', 'daily_limit'),
                                   (401, 'unauthorised', 'approval_service_error'),
                                   (502, 'headscale_unreachable', 'approval_service_error')):
            with self.assertRaises(rules.RuleError) as refused:
                rules.Service(config, opener_for(status, {'ok': False, 'code': code}, approve)).approve(entry())
            self.assertEqual(refused.exception.code, want)
            self.assertNotIn(SECRET, str(refused.exception))
        reject = ('reject', {'code': CODE})
        rules.Service(config, opener_for(200, {'ok': True}, reject)).reject(entry())
        rules.Service(config, opener_for(404, {'ok': False, 'code': 'unknown_code'}, reject)).reject(entry())
        with self.assertRaises(rules.RuleError):
            rules.Service(config, opener_for(502, {'ok': False, 'code': 'headscale_unreachable'}, reject)).reject(entry())


class Refused(Exception):
    pass


class FakeCache:
    def __init__(self):
        self.data = {}

    def hgetall(self, name):
        return dict(self.data.get(name, {}))

    def hset(self, name, key, value):
        self.data.setdefault(name, {})[key] = json.loads(json.dumps(value))

    def hdel(self, name, key):
        self.data.get(name, {}).pop(key, None)


def fake_frappe(conf, roles, user='admin@example.com'):
    frappe = types.ModuleType('frappe')
    frappe.conf = conf
    frappe.session = types.SimpleNamespace(user=user)
    frappe.local = types.SimpleNamespace(response={}, request_ip='203.0.113.7')
    frappe.PermissionError = type('PermissionError', (Refused,), {})
    frappe.ValidationError = type('ValidationError', (Refused,), {})
    frappe.logs, frappe.committed, frappe.errors, frappe.sql = [], [], [], []
    frappe.cache = FakeCache()

    def throw(message, kind=None):
        raise (kind or Refused)(message)
    frappe.throw = throw
    frappe.get_roles = lambda user=None: list(roles)
    frappe.whitelist = lambda **_: (lambda fn: fn)
    frappe.log_error = lambda title=None, message=None: frappe.errors.append(title)

    class Doc(dict):
        def insert(self, ignore_permissions=False):
            frappe.logs.append(dict(self))
            return self
    frappe.get_doc = lambda data: Doc(data)

    def rollback():
        frappe.logs[:] = [row for row in frappe.logs if row in frappe.committed]
    frappe.db = types.SimpleNamespace(
        sql=lambda query, values=None: (frappe.sql.append(query), [[1]])[1],
        rollback=rollback,
        commit=lambda: frappe.committed.extend(row for row in frappe.logs if row not in frappe.committed))
    limiter = types.ModuleType('frappe.rate_limiter')
    frappe.limits = []
    limiter.rate_limit = lambda **kw: (lambda fn: (frappe.limits.append(kw), fn)[1])
    frappe.rate_limiter = limiter
    return frappe, limiter


CONF = {'cloud_thinclient_approval': {'url': 'http://100.64.0.5:8087', 'token': SECRET}}


class ErpCalls(unittest.TestCase):
    """announce, waiting_list, approve and refuse on a fake site, with the real module, request_log.refuse and
    app_settings."""

    def load(self, roles=(rules.ADMIN_ROLE,), conf=CONF, minutes=30, now=10_000.0):
        self.frappe, limiter = fake_frappe(conf, roles)
        sys.modules['frappe'] = self.frappe
        sys.modules['frappe.rate_limiter'] = limiter
        for name in ('frappe', 'frappe.rate_limiter'):
            self.addCleanup(sys.modules.pop, name, None)
        for name in ('erpnext_drive_integrations.private_network.waiting',
                     'erpnext_drive_integrations.custom_hr.request_log'):
            sys.modules.pop(name, None)
            self.addCleanup(sys.modules.pop, name, None)
        import erpnext_drive_integrations.custom_hr as custom_hr
        import erpnext_drive_integrations.private_network as package
        package.__dict__.pop('waiting', None)
        custom_hr.__dict__.pop('request_log', None)
        module = importlib.import_module('erpnext_drive_integrations.private_network.waiting')
        from erpnext_drive_integrations.custom_hr import app_settings
        self.minutes = {'thinclient_waiting_minutes': minutes}
        mock.patch.object(app_settings, 'value', lambda key: self.minutes[key]).start()
        self.clock = [now]
        mock.patch.object(module.time, 'time', side_effect=lambda: self.clock[0]).start()
        self.addCleanup(mock.patch.stopall)
        # P172's guard, faked: called with 'approve' after the admin check and the site's setup.
        self.guard_calls, self.guard_refuses = [], None
        presence = types.ModuleType('erpnext_drive_integrations.custom_hr.presence')

        def guard(action, *args, **kwargs):
            self.guard_calls.append(action)
            if self.guard_refuses:
                from erpnext_drive_integrations.custom_hr import request_log
                request_log.refuse('presence', self.guard_refuses, self.frappe.ValidationError)
        presence.guard = guard
        presence.in_request = lambda: True
        sys.modules['erpnext_drive_integrations.custom_hr.presence'] = presence
        self.addCleanup(sys.modules.pop, 'erpnext_drive_integrations.custom_hr.presence', None)
        custom_hr.presence = presence
        self.addCleanup(custom_hr.__dict__.pop, 'presence', None)
        self.service_calls = []
        self.service_answer = {'node_id': '23', 'name': 'tc-a1b2c3', 'until': '2027-01-12'}
        self.reject_answer = None

        class Service:
            def __init__(inner, config):
                inner.config = config

            def approve(inner, found):
                self.service_calls.append(('approve', inner.config, found))
                if isinstance(self.service_answer, Exception):
                    raise self.service_answer
                return dict(self.service_answer)

            def reject(inner, found):
                self.service_calls.append(('reject', inner.config, found))
                if self.reject_answer:
                    raise self.reject_answer
        module._service = Service
        return module

    def announce(self, module, code=CODE, name='tc-a1b2c3'):
        self.frappe.session.user = 'Guest'
        try:
            return module.announce(code, MKEY, name)
        finally:
            self.frappe.session.user = 'admin@example.com'

    def listed(self, module):
        return module.waiting_list()['waiting']

    def refused(self, fn, code):
        before = len(self.frappe.logs)
        with self.assertRaises(Refused):
            fn()
        self.assertEqual(self.frappe.local.response.get('code'), code)
        self.frappe.local.response = {}
        row = self.frappe.logs[-1]
        self.assertEqual(len(self.frappe.logs), before + 1)
        self.assertEqual((row['status'], row['user']), ('Failed', 'admin@example.com'))
        self.assertEqual(row['operation'], '', "Activity Log's operation takes only Login, Logout or nothing")
        self.assertTrue(row['subject'].startswith(f'Thin client approval: {code}: '), row['subject'])
        self.assertIn(row, self.frappe.committed, 'a refused attempt is kept')
        return row

    def test_a_waiting_thin_client_is_listed_with_its_code_name_time_and_address(self):
        module = self.load()
        self.assertEqual(self.announce(module), {'ok': True})
        self.clock[0] += 60
        self.announce(module)   # once a minute: the same entry
        rows = self.listed(module)
        self.assertEqual(rows, [{'id': rules.entry_id({'name': 'tc-a1b2c3', 'code': CODE}), 'name': 'tc-a1b2c3',
                                 'code': 'LAzp nEyH xUd6 DONg q7bD VkLW', 'asked': 10_000, 'address': '203.0.113.7',
                                 'minutes_left': 29}])
        self.assertEqual(self.frappe.limits, [{'limit': 300, 'seconds': 3600, 'methods': ['POST'], 'ip_based': True,
                                               'user_based': False}])
        self.assertEqual(self.frappe.logs, [], 'a message is not an approval: nothing is logged')

    def test_the_listing_shows_only_pending_thin_clients(self):
        module = self.load()
        with self.assertRaises(Refused):
            self.announce(module, name='laptop-of-someone')
        self.assertEqual(self.frappe.local.response.get('code'), 'not_a_thin_client')
        self.announce(module)
        self.announce(module, code='Zzzzyyyyxxxxwwww', name='tc-000002')
        for _ in range(4):   # the first stops saying it waits (approved with the command, switched off)
            self.clock[0] += 60
            self.announce(module, code='Zzzzyyyyxxxxwwww', name='tc-000002')
        self.assertEqual([r['name'] for r in self.listed(module)], ['tc-000002'])
        for _ in range(27):   # still saying so every minute, but past the setting: expired, and not listed again
            self.clock[0] += 60
            self.announce(module, code='Zzzzyyyyxxxxwwww', name='tc-000002')
        self.assertEqual(self.listed(module), [])
        self.assertEqual(module.waiting_list()['minutes'], 30)

    def test_not_set_up_or_too_many_messages(self):
        module = self.load(conf={})
        with self.assertRaises(Refused):
            self.announce(module)
        self.assertEqual(self.frappe.local.response.get('code'), 'not_available')
        module = self.load()
        for i in range(rules.MAX_WAITING):
            self.announce(module, name=f'tc-{i:06x}')
        with self.assertRaises(Refused):
            self.announce(module, name='tc-ffffff')
        self.assertEqual(self.frappe.local.response.get('code'), 'too_many_waiting')
        self.announce(module, name='tc-000001')   # one already waiting still says so

    def test_approved_after_the_typed_match_and_logged(self):
        module = self.load()
        self.announce(module)
        found = self.listed(module)[0]
        out = module.approve(found['id'], 'bdv klw')
        self.assertEqual(out, {'ok': True, 'name': 'tc-a1b2c3', 'node_id': '23', 'until': '2027-01-12'})
        self.assertEqual(self.guard_calls, ['approve'])
        kind, config, sent = self.service_calls[0]
        self.assertEqual((kind, config, sent['code'], sent['machine_key']),
                         ('approve', {'url': 'http://100.64.0.5:8087', 'token': SECRET}, CODE, MKEY))
        row = self.frappe.logs[-1]
        self.assertEqual((row['subject'], row['status'], row['user']),
                         ('Thin client approval: approved: tc-a1b2c3', 'Success', 'admin@example.com'))
        self.assertNotIn(CODE, row['content'], 'the code is never logged')
        self.assertNotIn(SECRET, json.dumps(self.frappe.logs))
        self.assertEqual(self.listed(module), [], 'approved: no longer listed')
        self.assertTrue(any('RELEASE_LOCK' in q for q in self.frappe.sql))

    def test_the_wrong_last_six_is_refused(self):
        module = self.load()
        self.announce(module)
        found = self.listed(module)[0]
        for typed in ('bDVkLx', 'DVkLW', '', 'LAzpnE'):
            self.refused(lambda: module.approve(found['id'], typed), 'code_mismatch')
        self.assertEqual(self.service_calls, [], 'nothing reaches the control server without the match')
        self.assertEqual(len(self.listed(module)), 1, 'the entry stays for the right code')

    def test_an_expired_entry_is_refused(self):
        module = self.load(minutes=5)
        self.announce(module)
        found = self.listed(module)[0]
        self.clock[0] += 5 * 60 + 1
        self.announce(module)   # still waiting with the same code
        self.refused(lambda: module.approve(found['id'], 'bDVkLW'), 'entry_expired')
        self.assertEqual(self.service_calls, [])

    def test_a_non_admin_is_refused(self):
        module = self.load(roles=('HR Manager', 'Projects Manager', 'Desk User'))
        self.announce(module)
        with self.assertRaises(Refused):
            module.waiting_list()
        self.assertEqual(self.frappe.local.response.get('code'), 'not_allowed')
        self.frappe.local.response = {}
        entry_id = rules.entry_id({'name': 'tc-a1b2c3', 'code': CODE})
        self.refused(lambda: module.approve(entry_id, 'bDVkLW'), 'not_allowed')
        self.refused(lambda: module.refuse(entry_id), 'not_allowed')
        self.assertEqual((self.guard_calls, self.service_calls), ([], []))

    def test_the_built_in_administrator_is_refused(self):
        module = self.load()
        self.announce(module)
        found = self.listed(module)[0]
        self.frappe.session.user = 'Administrator'
        with self.assertRaises(self.frappe.PermissionError):
            module.approve(found['id'], 'bDVkLW')
        self.assertEqual((self.guard_calls, self.service_calls), ([], []))

    def test_the_presence_rule_and_the_setup(self):
        for code in ('phone_only', 'no_check_in', 'signature_needed'):
            module = self.load()
            self.announce(module)
            self.guard_refuses = code
            with self.assertRaises(Refused):
                module.approve(self.listed(module)[0]['id'], 'bDVkLW')
            self.assertEqual(self.service_calls, [], code)
        module = self.load()
        self.announce(module)
        found = self.listed(module)[0]
        self.frappe.conf = {}
        self.refused(lambda: module.approve(found['id'], 'bDVkLW'), 'not_available')

    def test_the_services_refusals_reach_the_admin(self):
        for code, dropped in (('unknown_code', True), ('key_mismatch', True), ('daily_limit', False),
                              ('approval_service_error', False)):
            module = self.load()
            self.announce(module)
            found = self.listed(module)[0]
            self.service_answer = rules.RuleError('x', code)
            row = self.refused(lambda: module.approve(found['id'], 'bDVkLW'), code)
            self.assertEqual(row['subject'], f'Thin client approval: {code}: tc-a1b2c3')
            self.assertEqual(len(self.listed(module)), 0 if dropped else 1, code)

    def test_refuse_turns_it_down_logs_it_and_it_is_not_listed_again(self):
        module = self.load()
        self.announce(module)
        found = self.listed(module)[0]
        self.assertEqual(module.refuse(found['id']), {'ok': True, 'name': 'tc-a1b2c3'})
        self.frappe.db.commit()   # Frappe commits at the end of a request that went well
        self.assertEqual(self.guard_calls, ['approve'])
        self.assertEqual(self.service_calls[0][0], 'reject')
        row = self.frappe.logs[-1]
        self.assertEqual((row['subject'], row['status'], row['user']),
                         ('Thin client approval: refused: tc-a1b2c3', 'Success', 'admin@example.com'))
        self.clock[0] += 60
        self.announce(module)   # the same code again: stays refused
        self.assertEqual(self.listed(module), [])
        self.refused(lambda: module.approve(found['id'], 'bDVkLW'), 'not_waiting')
        module = self.load()
        self.announce(module)
        self.reject_answer = rules.RuleError('down', 'approval_service_error')
        found = self.listed(module)[0]
        self.refused(lambda: module.refuse(found['id']), 'approval_service_error')
        self.assertEqual(len(self.listed(module)), 1, 'kept when the control server was not told')


class AdminSetting(unittest.TestCase):
    def test_default_and_range(self):
        from erpnext_drive_integrations.custom_hr import app_settings as a
        minutes = a.BY_KEY['thinclient_waiting_minutes']
        self.assertEqual((minutes.default, minutes.low, minutes.high), (30, 5, 120))
        self.assertFalse(minutes.owner_only or minutes.phone, 'the admin sets it; the server applies it')
        for value in (5, 120, '45'):
            self.assertEqual(a.check(minutes, value), int(value))
        for value in (4, 121, 'x', True, 2.5):
            with self.assertRaises(a.SettingError, msg=value):
                a.check(minutes, value)


@unittest.skipUnless(shutil.which('sh') and shutil.which('python3'), 'needs a POSIX shell and python3')
class TypedCodeFallback(unittest.TestCase):
    """approve-thinclient.sh, the administrator's command on the control server, unchanged: run with a fake docker."""

    def run_script(self, code):
        folder = Path(tempfile.mkdtemp())
        calls = folder / 'calls'
        fake = folder / 'docker'
        fake.write_text('#!/bin/sh\n'
                        f'echo "$*" >> "{calls.as_posix()}"\n'
                        'case "$*" in *"auth register"*) echo \'{"node": {"id": "31"}}\' ;; esac\n', encoding='utf-8')
        fake.chmod(0o755)
        env = dict(os.environ, PATH=f'{folder.as_posix()}{os.pathsep}{os.environ.get("PATH", "")}')
        result = subprocess.run(['sh', SCRIPT.as_posix(), code], capture_output=True, text=True, env=env, timeout=60)
        return result, (calls.read_text(encoding='utf-8').splitlines() if calls.exists() else [])

    def test_the_typed_code_still_approves_as_a_thin_client(self):
        result, calls = self.run_script('LAzp nEyH xUd6 DONg')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('node 31 is now tag:thinclient', result.stdout)
        self.assertIn('headscale auth register --auth-id hskey-authreq-LAzpnEyHxUd6DONg --user admin -o json', calls[0])
        self.assertIn('headscale nodes tag -i 31 -t tag:thinclient', calls[1])

    def test_a_bad_code_changes_nothing(self):
        result, calls = self.run_script('bad code!')
        self.assertEqual((result.returncode, calls), (2, []))


if __name__ == '__main__':
    unittest.main()
