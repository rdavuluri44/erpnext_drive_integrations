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
        self.assertEqual(source.count("'tag:"), 1, 'one tag in the whole service')

    def test_another_device_behind_the_code_is_removed(self):
        hs = FakeHeadscale(node={'id': '24', 'machineKey': 'mkey:' + 'f' * 64, 'name': 'tc-a1b2c3', 'tags': []})
        with self.assertRaises(svc.Refused) as refused:
            svc.approve(self.config, hs, Counter(), CODE, MKEY, 'tc-a1b2c3', NOW)
        self.assertEqual(refused.exception.code, 'key_mismatch')
        self.assertEqual([c[:2] for c in hs.calls], [('POST', 'auth/register'), ('DELETE', 'node/24')])

    def test_a_desk_is_approved_by_its_own_code_only(self):
        for real, asked, ok in (('tc-a1b2c3-d2', 'tc-a1b2c3-d2', True), ('tc-a1b2c3-weak-d1', 'tc-a1b2c3-weak-d1', True),
                                ('tc-a1b2c3', 'tc-a1b2c3-d2', False), ('tc-a1b2c3-d2', 'tc-a1b2c3', False),
                                ('tc-a1b2c3-d1', 'tc-a1b2c3-d2', False), ('tc-a1b2c3-d0', 'tc-a1b2c3-d0', False),
                                ('laptop-d1', 'laptop-d1', False)):
            hs = FakeHeadscale(node=dict(FakeHeadscale().node, name=real, tags=[]))
            if ok:
                self.assertEqual(svc.approve(self.config, hs, Counter(), CODE, MKEY, asked, NOW)['name'], real)
                continue
            with self.assertRaises(svc.Refused, msg=(real, asked)) as refused:
                svc.approve(self.config, hs, Counter(), CODE, MKEY, asked, NOW)
            self.assertEqual(refused.exception.code, 'not_a_thin_client')
            self.assertFalse(any(c[1].endswith('/tags') for c in hs.calls), 'never tagged')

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
                     'erpnext_drive_integrations.private_network.client_renewal',
                     'erpnext_drive_integrations.custom_hr.request_log'):
            sys.modules.pop(name, None)
            self.addCleanup(sys.modules.pop, name, None)
        import erpnext_drive_integrations.custom_hr as custom_hr
        import erpnext_drive_integrations.private_network as package
        package.__dict__.pop('waiting', None)
        package.__dict__.pop('client_renewal', None)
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

    def run_script(self, code, known=''):
        folder = Path(tempfile.mkdtemp())
        calls = folder / 'calls'
        fake = folder / 'docker'
        refuse = (f'case "$*" in *"auth register"*) case "$*" in *"hskey-authreq-{known} "*) ;; *) exit 1 ;; esac ;; '
                  'esac\n') if known else ''
        fake.write_text('#!/bin/sh\n'
                        f'echo "$*" >> "{calls.as_posix()}"\n' + refuse +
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

    def test_a_code_with_the_tpms_six_is_approved_by_its_control_server_part(self):
        # P366: the PC's page adds its TPM's six characters; the control server knows only its own part
        result, calls = self.run_script('LAzp nEyH xUd6 DONg ABCD EF', known='LAzpnEyHxUd6DONg')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('--auth-id hskey-authreq-LAzpnEyHxUd6DONgABCDEF ', calls[0])
        self.assertIn('--auth-id hskey-authreq-LAzpnEyHxUd6DONg ', calls[1])
        self.assertIn('headscale nodes tag -i 31 -t tag:thinclient', calls[2])

    def test_a_bad_code_changes_nothing(self):
        result, calls = self.run_script('bad code!')
        self.assertEqual((result.returncode, calls), (2, []))


class ThinClientsTab(unittest.TestCase):
    """P369 step 1: the Admin tab "Thin clients", section Thin clients: every PC and its desks, waiting, online or
    offline, and the number on the tab."""

    def test_a_desk_is_told_by_its_name(self):
        self.assertEqual(rules.pc_of('office-7-d2'), ('office-7', 2))
        self.assertEqual(rules.pc_of('office-7'), ('office-7', 0))
        self.assertEqual(rules.pc_of('office-d10'), ('office-d10', 0))
        self.assertEqual(rules.pc_of(None), ('', 0))

    def test_waiting_and_approved_thin_clients_without_keys_or_addresses(self):
        waiting = [{'id': 'e1', 'name': 'tc-a1-d1', 'code': 'X', 'asked': 1, 'address': '203.0.113.7',
                    'minutes_left': 3}, 'junk', {'id': 'e2'}]
        devices = [{'name': 'tc-b2', 'tags': ['tag:thinclient'], 'online': True, 'last_seen': '2026-12-24T10:00:00Z',
                    'addresses': ['100.64.0.9'], 'key_id': '7'},
                   {'name': 'tc-b2-d2', 'tags': ['tag:thinclient'], 'online': False, 'last_seen': '0001-01-01T00:00:00Z'},
                   {'name': 'laptop', 'tags': [], 'online': True}, {'tags': ['tag:thinclient']}, None]
        rows = rules.thin_client_rows(waiting, devices)
        self.assertEqual([(r['name'], r['pc'], r['desk'], r['status'], r['last_seen']) for r in rows], [
            ('tc-a1-d1', 'tc-a1', 1, 'waiting', ''), ('tc-b2', 'tc-b2', 0, 'online', '2026-12-24T10:00:00Z'),
            ('tc-b2-d2', 'tc-b2', 2, 'offline', '')])
        self.assertEqual(rows[0]['code'], 'X', 'a waiting one keeps what the approval needs')
        for row in rows[1:]:
            self.assertEqual(set(row), {'name', 'pc', 'desk', 'status', 'last_seen'})
        self.assertEqual(rules.THIN_CLIENT_TAG, __import__(
            'erpnext_drive_integrations.private_network.rules', fromlist=['APPROVE_TAG']).APPROVE_TAG)


class ThinClientsTabCalls(unittest.TestCase):
    """The calls behind the tab, on the same fake site as ErpCalls."""
    load = ErpCalls.load
    announce = ErpCalls.announce

    def test_the_number_on_the_tab(self):
        module = self.load()
        self.assertEqual(module.waiting_count(), 0)
        self.announce(module)
        self.assertEqual(module.waiting_count(), 1)
        self.clock[0] += 31 * 60
        self.assertEqual(module.waiting_count(), 0, 'gone after the waiting time')
        self.assertIsNone(self.load(roles=('HR Manager',)).waiting_count(), 'not the admin: no number')
        self.assertIsNone(self.load(conf={}).waiting_count(), 'not set up: no number')

    def test_the_list_with_or_without_the_control_server(self):
        module = self.load()
        from erpnext_drive_integrations.private_network import api as network, headscale
        self.announce(module)
        with mock.patch.object(network, 'config', lambda: None):
            out = module.thin_clients()
        self.assertEqual(out['devices'], 'none')
        self.assertEqual([(r['name'], r['status']) for r in out['rows']], [('tc-a1b2c3', 'waiting')])
        self.assertTrue(out['configured'])
        self.assertEqual(out['typed'], rules.TYPED)

        class Down:
            def __init__(self, settings):
                pass

            def nodes(self):
                raise headscale.HeadscaleError('down')

        class Up(Down):
            def nodes(self):
                return [{'id': '1', 'givenName': 'tc-x', 'tags': ['tag:thinclient'], 'online': True}]
        with mock.patch.object(network, 'config', lambda: {'base_url': 'x'}), \
                mock.patch.object(network, 'allowed', lambda settings=None: True):
            with mock.patch.object(headscale, 'Headscale', Down):
                failed = module.thin_clients()
            with mock.patch.object(headscale, 'Headscale', Up):
                ok = module.thin_clients()
        self.assertEqual((failed['devices'], len(failed['rows'])), ('failed', 1), 'the waiting ones are still listed')
        self.assertEqual(ok['devices'], 'ok')
        self.assertEqual([(r['name'], r['status']) for r in ok['rows']], [('tc-a1b2c3', 'waiting'), ('tc-x', 'online')])

    def test_only_the_admin_reads_the_list(self):
        module = self.load(roles=('HR Manager',))
        with self.assertRaises(Refused):
            module.thin_clients()


if __name__ == '__main__':
    unittest.main()
