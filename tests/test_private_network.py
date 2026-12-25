"""P196: the private network's Devices page. Its settings, who may act, the codes and confirmations, the calls to
the control server (Headscale v0.29's REST API, faked here), and the page's calls on a fake site with the real
module. The API key is never returned, shown or logged."""
import datetime
import http.client
import io
import json
import sys
import types
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from erpnext_drive_integrations.private_network import headscale, rules, thinclient_approval  # noqa: E402

KEY = 'hs_' + 'k' * 40
RAW = {'base_url': 'https://vpn.example.com', 'api_key': KEY}


def node(ident, name, tags=('tag:thinclient',), online=True):
    return {'id': str(ident), 'givenName': name, 'name': name, 'user': {'name': 'admin'}, 'tags': list(tags),
            'ipAddresses': [f'100.100.0.{ident}'], 'online': online, 'lastSeen': '2026-12-07T04:00:00Z',
            'expiry': '2027-01-06T04:00:00Z', 'machineKey': 'mkey:secret', 'nodeKey': 'nodekey:secret'}


class Settings(unittest.TestCase):
    def test_off_unless_set(self):
        self.assertIsNone(rules.settings(None))
        self.assertIsNone(rules.settings({}))
        self.assertIsNone(rules.settings(RAW, {'private_network': False}))
        self.assertIsNone(rules.settings(dict(RAW, enabled=False)))

    def test_defaults_and_the_key_stays_out_of_what_the_page_sees(self):
        config = rules.settings(RAW)
        self.assertEqual(config['role'], 'System Manager')
        self.assertEqual(config['service_user'], 'admin')
        self.assertEqual(config['key_hours'], 1)
        self.assertEqual(config['thinclient_expiry_days'], 30)
        self.assertIn('tag:thinclient', config['tags'])
        self.assertNotIn('api_key', rules.public(config))
        self.assertNotIn(KEY, json.dumps(rules.public(config)))

    def test_ranges(self):
        for name, good, bad in (('thinclient_expiry_days', (1, 30, 365), (0, 366, '30', True)),
                                ('key_hours', (1, 24), (0, 25, 1.5))):
            for value in good:
                self.assertEqual(rules.settings(dict(RAW, **{name: value}))[name], value)
            for value in bad:
                with self.assertRaises(rules.SettingsError, msg=(name, value)):
                    rules.settings(dict(RAW, **{name: value}))

    def test_address_https_or_http_on_a_private_address(self):
        for url in ('https://vpn.example.com', 'https://vpn.example.com/', 'http://100.82.1.2:8085',
                    'http://10.0.0.5:8080'):
            self.assertTrue(rules.settings(dict(RAW, base_url=url)))
        for url in ('http://vpn.example.com', 'https://vpn.example.com/api', 'https://u:p@vpn.example.com',
                    'http://127.0.0.1:8080', 'http://8.8.8.8', 'ftp://vpn.example.com', '', None):
            with self.assertRaises(rules.SettingsError, msg=url):
                rules.settings(dict(RAW, base_url=url))

    def test_errors_never_repeat_the_key(self):
        for change in ({'api_key': 'short'}, {'tags': ['admin']}, {'role': 'x' * 200}, {'service_user': 'a b'}):
            with self.assertRaises(rules.SettingsError) as caught:
                rules.settings(dict(RAW, **change))
            self.assertNotIn(KEY, str(caught.exception))

    def test_only_the_role_may_manage(self):
        config = rules.settings(RAW)
        self.assertTrue(rules.may_manage(['System Manager'], config))
        self.assertFalse(rules.may_manage(['HR Manager'], config))
        self.assertFalse(rules.may_manage(['System Manager'], None))


PHONES = {'control_url': 'https://vpn.example.com', 'server_address': '100.100.0.1:443'}


class PhoneSettings(unittest.TestCase):
    """P241: the phones' join values are server details in the site config; absent, phones do not join."""

    def test_absent_by_default_and_a_wrong_one_never_hides_the_devices_page(self):
        self.assertIsNone(rules.phones(None))
        self.assertNotIn('phones', rules.settings(RAW))
        self.assertTrue(rules.settings(dict(RAW, phones={'control_url': 'typo'})), 'checked only where phones join')

    def test_the_values_the_app_accepts_and_nothing_else(self):
        self.assertEqual(rules.phones(PHONES), PHONES)
        for url, clean in (('https://vpn.example.com/', 'https://vpn.example.com'),
                           ('https://VPN.example.com:8443', 'https://vpn.example.com:8443')):
            self.assertEqual(rules.phones(dict(PHONES, control_url=url))['control_url'], clean)
        for change in ({'control_url': 'http://100.100.0.2'}, {'control_url': 'https://vpn.example.com/x'},
                       {'control_url': 'https://u:p@vpn.example.com'}, {'control_url': None},
                       {'control_url': 'https://vpn.example.com:0'}, {'control_url': 'https://vpn.example.com:70000'},
                       {'control_url': 'https://vpn.example.com:x'}, {'control_url': 'https://vpn.example.com:'},
                       {'server_address': '10.0.0.5:443'}, {'server_address': '100.100.0.1'},
                       {'server_address': '100.128.0.1:443'}, {'server_address': '100.100.0.1:0'},
                       {'server_address': '100.100.0.1:70000'}, {'server_address': 'vpn:443'},
                       {'server_address': '100.100.0.1:8443'}):  # P241: the ERP's 443 only, as the policy
            with self.assertRaises(rules.SettingsError, msg=change):
                rules.phones(dict(PHONES, **change))
        with self.assertRaises(rules.SettingsError):
            rules.phones(['x'])

    def test_every_person_may_join_unless_roles_are_named(self):
        self.assertTrue(rules.may_join(['Employee'], []))
        self.assertTrue(rules.may_join(['Employee', 'Site Engineer'], ['Site Engineer']))
        self.assertFalse(rules.may_join(['Employee'], ['Site Engineer']))


class Codes(unittest.TestCase):
    def test_the_code_a_stick_shows(self):
        self.assertEqual(rules.auth_id('L0UD CCUT yW71 Tak7 QcHw 44TZ'), 'hskey-authreq-L0UDCCUTyW71Tak7QcHw44TZ')
        self.assertEqual(rules.auth_id('hskey-authreq-L0UDCCUTyW71'), 'hskey-authreq-L0UDCCUTyW71')
        for bad in ('', 'short', 'has;semicolon12', None, 5):
            self.assertIsNone(rules.auth_id(bad), bad)

    def test_confirmation_repeats_exactly(self):
        self.assertTrue(rules.confirmed('L0UD CCUT', 'L0UDCCUT'))
        self.assertTrue(rules.confirmed('thinclient-1a2b3c', 'thinclient-1a2b3c'))
        self.assertFalse(rules.confirmed('thinclient-1a2b3d', 'thinclient-1a2b3c'))
        self.assertFalse(rules.confirmed('', ''))
        self.assertFalse(rules.confirmed(None, 'x'))

    def test_node_ids_and_key_hours(self):
        config = rules.settings(RAW)
        self.assertEqual(rules.node_id(12), '12')
        self.assertIsNone(rules.node_id('12; drop'))
        self.assertEqual(rules.key_hours(None, config), 1)
        self.assertEqual(rules.key_hours('24', config), 24)
        self.assertIsNone(rules.key_hours(25, config))
        self.assertIsNone(rules.key_hours('x', config))

    def test_a_device_for_the_page_has_no_keys_and_shows_a_weak_pc(self):
        row = rules.device(node(3, 'thinclient-1a2b3c-weak'))
        self.assertTrue(row['weak_fingerprint'])
        self.assertNotIn('secret', json.dumps(row))
        self.assertFalse(rules.device(node(4, 'thinclient-1a2b3c'))['weak_fingerprint'])
        joined = dict(node(5, 'phone'), preAuthKey={'id': '17', 'key': 'secret-join-key',
                                                    'createdAt': '2026-12-13T09:59:00.5Z'})
        self.assertEqual((rules.device(joined)['key_id'], rules.device(joined)['key_created']), ('17', '2026-12-13T09:59:00Z'))
        self.assertNotIn('secret', json.dumps(rules.device(joined)))
        listed = rules.devices([node(1, 'b', online=False), node(2, 'a'), 'junk'])
        self.assertEqual([d['name'] for d in listed], ['a', 'b'])


class FakeAnswer:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def read(self):
        return json.dumps(self.body).encode()


class FakeServer:
    """The control server's REST API, as far as the page uses it."""

    def __init__(self):
        self.calls, self.nodes = [], {'1': node(1, 'thinclient-aaaaaa'), '2': node(2, 'phone-bbbbbb', ('tag:phone',))}
        self.fail, self.fail_delete = None, set()

    def __call__(self, request, timeout=None):
        self.calls.append((request.get_method(), request.full_url, request.headers.get('Authorization'),
                           json.loads(request.data) if request.data else None))
        if self.fail or (request.get_method() == 'DELETE' and request.full_url.rsplit('/', 1)[1] in self.fail_delete):
            raise urllib.error.HTTPError(request.full_url, self.fail or 500, 'x', {}, io.BytesIO(b'{"message":"no"}'))
        path = request.full_url.split('/api/v1/', 1)[1].split('?')[0]
        method = request.get_method()
        if method == 'GET' and path == 'node':
            return FakeAnswer({'nodes': list(self.nodes.values())})
        if method == 'GET' and path == 'user':
            return FakeAnswer({'users': [{'id': '1', 'name': 'admin'}]})
        if method == 'POST' and path == 'auth/register':
            new = node(9, 'thinclient-cccccc', tags=())
            self.nodes['9'] = new
            return FakeAnswer({'node': new})
        if method == 'POST' and path.endswith('/tags'):
            self.nodes[path.split('/')[1]]['tags'] = json.loads(request.data)['tags']
            return FakeAnswer({'node': self.nodes[path.split('/')[1]]})
        if method == 'POST' and path.endswith('/expire'):
            return FakeAnswer({'node': self.nodes[path.split('/')[1]]})
        if method == 'DELETE' and path.startswith('node/'):
            self.nodes.pop(path.split('/')[1])
            return FakeAnswer({})
        if method == 'POST' and path == 'preauthkey':
            return FakeAnswer({'preAuthKey': {'id': '17', 'key': 'one-time-key-value',
                                              'aclTags': json.loads(request.data)['aclTags']}})
        raise AssertionError(path)


class Client(unittest.TestCase):
    def setUp(self):
        self.server = FakeServer()
        self.client = headscale.Headscale(rules.settings(RAW), opener=self.server)

    def test_every_call_carries_the_key_as_a_bearer_and_errors_never_do(self):
        self.client.nodes()
        self.assertEqual(self.server.calls[0][2], 'Bearer ' + KEY)
        self.server.fail = 401
        with self.assertRaises(headscale.HeadscaleError) as caught:
            self.client.nodes()
        self.assertNotIn(KEY, str(caught.exception))
        self.assertEqual(caught.exception.status, 401)

    def test_unreachable(self):
        def down(*_args, **_kwargs):
            raise urllib.error.URLError('refused')
        with self.assertRaises(headscale.HeadscaleError):
            headscale.Headscale(rules.settings(RAW), opener=down).nodes()

    def test_register_tag_expire(self):
        new = self.client.register('hskey-authreq-ABCDEFGH')
        self.assertEqual(self.server.calls[-1][3], {'user': 'admin', 'authId': 'hskey-authreq-ABCDEFGH'})
        self.client.set_tags(new['id'], ['tag:thinclient'])
        until = datetime.datetime(2027, 1, 6, tzinfo=datetime.timezone.utc)
        self.client.expire(new['id'], until)
        self.assertIn('expiry=2027-01-06T00%3A00%3A00Z', self.server.calls[-1][1])

    def test_one_time_key_is_single_use_and_tagged(self):
        key, _ = self.client.one_time_key('tag:thinclient', 2)
        body = self.server.calls[-1][3]
        self.assertEqual(key, 'one-time-key-value')
        self.assertEqual((body['reusable'], body['ephemeral'], body['aclTags'], body['user']),
                         (False, False, ['tag:thinclient'], '1'))


    def test_an_error_carries_the_status_only_never_the_servers_message_P241(self):
        self.server.fail = 400
        with self.assertRaises(headscale.HeadscaleError) as caught:
            self.client.nodes()
        self.assertEqual(str(caught.exception), 'The control server answered 400.')


class KeyService(unittest.TestCase):
    """P241: a phone's join key is made only by the narrow key service (P234's), never with the admin key."""

    SERVICE = {'url': 'http://100.64.0.10:8087', 'token': 't' * 40, 'phone_token': 'p' * 40}

    def call(self, status, body):
        seen = []

        def opener(request, timeout=None):
            seen.append((request.full_url, request.headers.get('Authorization'), json.loads(request.data)))
            if status != 200:
                raise urllib.error.HTTPError(request.full_url, status, 'x', {}, io.BytesIO(json.dumps(body).encode()))
            return FakeAnswer(body)
        return thinclient_approval.Service(self.SERVICE, opener=opener), seen

    def test_the_key_its_id_and_its_time_with_the_phone_token(self):
        service, seen = self.call(200, {'ok': True, 'key': 'one-time-key-value', 'id': 17, 'created': '2026-12-13T09:59:00Z'})
        self.assertEqual(service.phone_key('tag:phone', 600, True), ('one-time-key-value', '17', '2026-12-13T09:59:00Z'))
        self.assertEqual(seen, [('http://100.64.0.10:8087/phone-key', 'Bearer ' + 'p' * 40,
                                 {'tag': 'tag:phone', 'seconds': 600, 'ephemeral': True})])
        service.ack_phone_key('17')
        self.assertEqual(seen[-1][::2], ('http://100.64.0.10:8087/phone-key-ack', {'id': '17'}))
        service.expire_phone_key('17')
        self.assertEqual(seen[-1][2], {'id': '17'}, 'by its id: the key is never sent back')
        self.assertTrue(all(auth == 'Bearer ' + 'p' * 40 for _, auth, _ in seen), 'never the thin-client token')

    def test_removal_sends_ids_with_their_times(self):
        service, seen = self.call(200, {'ok': True, 'removed': ['5', 'x'], 'failed': 1})
        self.assertEqual(service.remove_phone_nodes([('17', '2026-12-13T09:59:00Z')]), (['5'], 1))
        # Security review of the follow-up, 3: an answer that says nothing is never read as "all done".
        for answer in ({}, {'removed': []}, {'failed': 0}, {'removed': [], 'failed': None}, {'removed': [], 'failed': '0'},
                       {'removed': [], 'failed': False}, {'removed': [], 'failed': -1}, {'removed': None, 'failed': 0}):
            with self.assertRaises(thinclient_approval.RuleError, msg=answer) as caught:
                self.call(200, dict(answer, ok=True))[0].remove_phone_nodes([('17', '2026-12-13T09:59:00Z')])
            self.assertFalse(caught.exception.down, 'the service answers: the next person is still asked for')
        service, seen = self.call(200, {'ok': True, 'removed': ['5', 'x'], 'failed': 1})
        service.remove_phone_nodes([('17', '2026-12-13T09:59:00Z')])
        self.assertEqual(seen[-1][::2], ('http://100.64.0.10:8087/phone-nodes-remove',
                                         {'keys': [{'id': '17', 'created': '2026-12-13T09:59:00Z'}]}))

    def test_no_phone_token_no_phone_call(self):
        service = thinclient_approval.Service({'url': 'http://100.64.0.10:8087', 'token': 't' * 40},
                                              opener=lambda *a, **k: (_ for _ in ()).throw(AssertionError('sent')))
        with self.assertRaises(thinclient_approval.RuleError):
            service.phone_key('tag:phone', 600, True)
        self.assertEqual(thinclient_approval.service_config({'url': 'http://100.64.0.10:8087', 'token': 't' * 40,
                                                             'phone_token': 'p' * 40})['phone_token'], 'p' * 40)
        for bad in ('short', 't' * 40, 7):
            with self.assertRaises(thinclient_approval.RuleError, msg=bad):
                thinclient_approval.service_config({'url': 'http://100.64.0.10:8087', 'token': 't' * 40,
                                                    'phone_token': bad})

    def test_nothing_answering_is_told_apart_from_a_refusal(self):
        # Security review of the follow-up, 2: IncompleteRead is no OSError, so it went through and killed the job.
        def cut(*_args, **_kwargs):
            raise http.client.IncompleteRead(b'')

        def ask(service):
            with self.assertRaises(thinclient_approval.RuleError) as caught:
                service.remove_phone_nodes([('17', '2026-12-13T09:59:00Z')])
            return caught.exception.code, caught.exception.down
        self.assertEqual(ask(thinclient_approval.Service(self.SERVICE, opener=cut)), ('approval_service_error', True))
        self.assertEqual(ask(self.call(502, {'code': 'headscale_unreachable'})[0]), ('approval_service_error', True))
        self.assertEqual(ask(self.call(400, {'code': 'bad_request'})[0]), ('approval_service_error', False))

    def test_errors_carry_a_code_never_the_services_text(self):
        service, _ = self.call(500, {'code': 'x', 'message': 'one-time-key-value'})
        with self.assertRaises(thinclient_approval.RuleError) as caught:
            service.expire_phone_key('17')
        self.assertEqual(caught.exception.code, 'approval_service_error')
        with self.assertRaises(thinclient_approval.RuleError) as caught:
            self.call(404, {'code': 'unknown_key'})[0].expire_phone_key('17')
        self.assertEqual(caught.exception.code, 'unknown_key')
        self.assertNotIn('one-time-key-value', str(caught.exception))
        for answer in ({'ok': True}, {'ok': True, 'key': 'k', 'id': 17}, {'ok': True, 'key': 'k', 'created': '2026-12-13T09:59:00Z'}):
            service, _ = self.call(200, answer)
            with self.assertRaises(thinclient_approval.RuleError, msg=answer):
                service.phone_key('tag:phone', 600, True)


class Refused(Exception):
    pass


def fake_frappe(conf, roles, user='admin@example.com'):
    frappe = types.ModuleType('frappe')
    frappe.conf = conf
    frappe.session = types.SimpleNamespace(user=user)
    frappe.PermissionError = type('PermissionError', (Refused,), {})
    frappe.logged = []

    def throw(message, kind=None):
        raise (kind or Refused)(message)
    frappe.throw = throw
    frappe.get_roles = lambda: list(roles)
    frappe.whitelist = lambda **_: (lambda fn: fn)
    frappe.log_error = lambda title=None, message=None: frappe.logged.append((title, message))
    frappe.activity = []  # Activity Log rows: subject, user
    frappe.employee = ['Active']  # the statuses of the person's Employee records

    frappe.keys = []      # Phone Network Key rows: name, key_id, user, made_at
    frappe.events = []    # inserts, commits and the key service's acknowledgements, in order

    def get_all(doctype, filters=None, fields=None, limit_page_length=20, **_):
        if doctype == 'Employee' and 'status' in filters:   # the daily look: whom an Active record names
            return filters['user_id'][1] if 'Active' in frappe.employee else []
        if doctype == 'Employee':
            return list(frappe.employee)
        if doctype == 'User':
            return filters['name'][1]
        if doctype == 'Phone Network Key' and not filters:
            return sorted({r['user'] for r in frappe.keys})
        if doctype == 'Phone Network Key':
            if 'removal' in filters:
                return [dict(r) for r in frappe.keys if r.get('removal')][:limit_page_length or None]
            if 'user' in filters:
                until = filters.get('creation', ['<=', '9999'])[1]
                return [dict(r) for r in reversed(frappe.keys) if r['user'] == filters['user']
                        and str(r['creation']) <= until][:limit_page_length or None]
            return [dict(r) for r in frappe.keys if r['name'] in set(filters['name'][1])]
        assert doctype == 'Activity Log'
        op, value = filters['subject']
        rows = [r for r in frappe.activity if r['user'] == filters['user']] if 'user' in filters else frappe.activity
        if op == 'like':
            return [dict(r) for r in reversed(rows) if r['subject'].startswith(value.rstrip('%'))]
        return [dict(r) for r in rows if r['subject'] in set(value)]
    frappe.get_all = get_all
    return frappe


def key_row(key_id, user, created='2026-12-13T09:59:00Z', phone_key='f' * 64):
    return {'name': f'{key_id} {created}', 'key_id': key_id, 'user': user, 'made_at': created, 'phone_key': phone_key,
            'control_server': 'https://vpn.example.com', 'creation': datetime.datetime(2026, 12, 13, 10, 0)}


class Page(unittest.TestCase):
    """The page's calls with the real module on a fake site."""

    def load(self, roles=('System Manager',), conf=None):
        self.frappe = fake_frappe({'cloud_private_network': conf or RAW}, roles)
        sys.modules['frappe'] = self.frappe
        self.addCleanup(sys.modules.pop, 'frappe', None)
        import importlib
        import erpnext_drive_integrations.private_network as package
        for name in ('api', 'phone'):  # both read `frappe` when imported: fresh for this fake site
            sys.modules.pop(f'erpnext_drive_integrations.private_network.{name}', None)
            package.__dict__.pop(name, None)
        api = importlib.import_module('erpnext_drive_integrations.private_network.api')
        self.addCleanup(sys.modules.pop, 'erpnext_drive_integrations.private_network.api', None)
        self.server = FakeServer()
        api._client = lambda settings: headscale.Headscale(settings, opener=self.server)
        # P172's presence rule, faked: the page must call it, after the role check and before anything changes.
        self.guard_calls, self.guard_refuses = [], False
        presence = types.ModuleType('erpnext_drive_integrations.custom_hr.presence')

        def guard(action, *args, **kwargs):
            self.guard_calls.append(action)
            if self.guard_refuses:
                raise Refused('presence')
        presence.guard = guard
        self.in_request = True
        presence.in_request = lambda: self.in_request
        import erpnext_drive_integrations.custom_hr as custom_hr
        sys.modules['erpnext_drive_integrations.custom_hr.presence'] = presence
        self.addCleanup(sys.modules.pop, 'erpnext_drive_integrations.custom_hr.presence', None)
        custom_hr.presence = presence
        self.addCleanup(custom_hr.__dict__.pop, 'presence', None)
        return api

    def test_only_administrators(self):
        api = self.load(roles=('HR Manager',))
        with self.assertRaises(self.frappe.PermissionError):
            api.devices()

    def test_every_change_is_held_to_the_presence_rule_and_the_list_is_not(self):
        calls = (lambda api: api.approve('ABCD EFGH IJKL', 'ABCDEFGHIJKL'), lambda api: api.remove('1', 'thinclient-aaaaaa'),
                 lambda api: api.expire('2', 'phone-bbbbbb'), lambda api: api.one_time_key('tag:thinclient', 1, 'tag:thinclient'))
        for call in calls:
            api = self.load()
            self.guard_refuses = True
            with self.assertRaises(Refused):
                call(api)
            self.assertEqual(self.guard_calls, ['approve'])
            self.assertEqual(self.server.calls, [], 'nothing reaches the control server when the rule refuses')
        api = self.load()
        api.devices()
        self.assertEqual(self.guard_calls, [], 'reading the list needs the role only')
        api = self.load()
        calls[1](api)
        self.assertEqual(self.guard_calls, ['approve'])

    def test_the_built_in_administrator_changes_nothing_in_a_web_request(self):
        # The presence rule skips that account as system work; the page must not let it through (owner, 7 December).
        calls = (lambda api: api.approve('ABCD EFGH IJKL', 'ABCDEFGHIJKL'), lambda api: api.remove('1', 'thinclient-aaaaaa'),
                 lambda api: api.expire('2', 'phone-bbbbbb'), lambda api: api.one_time_key('tag:thinclient', 1, 'tag:thinclient'))
        for call in calls:
            api = self.load()
            self.frappe.session.user = 'Administrator'
            with self.assertRaises(self.frappe.PermissionError):
                call(api)
            self.assertEqual(self.server.calls, [], 'nothing reaches the control server')
        api = self.load()
        self.frappe.session.user = 'Administrator'
        api.devices()  # reading the list is still allowed

    def test_the_server_console_is_not_a_web_request(self):
        api = self.load()
        self.frappe.session.user = 'Administrator'
        self.in_request = False
        api.remove('1', 'thinclient-aaaaaa')
        self.assertEqual(self.guard_calls, ['approve'])

    def test_the_role_is_checked_before_the_presence_rule(self):
        api = self.load(roles=('HR Manager',))
        with self.assertRaises(self.frappe.PermissionError):
            api.approve('ABCD EFGH IJKL', 'ABCDEFGHIJKL')
        self.assertEqual(self.guard_calls, [])

    def test_list_has_no_key_and_no_node_keys(self):
        api = self.load()
        answer = api.devices()
        text = json.dumps(answer)
        self.assertEqual(len(answer['devices']), 2)
        self.assertNotIn(KEY, text)
        self.assertNotIn('secret', text)

    def test_a_phone_node_names_the_person_its_key_was_made_for(self):
        api = self.load()
        self.server.nodes['2']['preAuthKey'] = {'id': '17', 'key': 'secret-join-key', 'createdAt': '2026-12-13T09:59:00Z'}
        self.server.nodes['1']['preAuthKey'] = {'id': '18', 'createdAt': '2026-12-13T09:59:00Z'}
        self.frappe.keys += [key_row('17', 'worker@example.com'), key_row('18', 'other@example.com')]
        rows = {d['id']: d for d in api.devices()['devices']}
        self.assertEqual(rows['2']['person'], 'worker@example.com')
        self.assertEqual(rows['1']['person'], '', 'only a phone node is named')
        self.assertNotIn('secret', json.dumps(rows))

    def test_a_rebuilt_control_server_never_names_the_wrong_person_blocker_3(self):
        api = self.load()
        self.server.nodes['2']['preAuthKey'] = {'id': '17', 'createdAt': '2026-12-20T08:00:00Z'}  # id 17 again
        self.frappe.keys.append(key_row('17', 'worker@example.com'))
        self.assertEqual({d['id']: d['person'] for d in api.devices()['devices']}['2'], '')

    def test_a_planted_activity_log_row_names_nobody_review_point_6(self):
        # Only Phone Network Key (written by the server; staff have no create right) is trusted, never the log.
        api = self.load()
        self.server.nodes['2']['preAuthKey'] = {'id': '17', 'createdAt': '2026-12-13T09:59:00Z'}
        self.frappe.activity.append({'subject': 'private-network: phone key 17 2026-12-13T09:59:00Z',
                                     'user': 'planter@example.com'})
        self.assertEqual({d['id']: d['person'] for d in api.devices()['devices']}['2'], '')

    def test_approve_needs_the_code_twice_and_gives_the_thin_client_tag_and_the_expiry(self):
        api = self.load(conf=dict(RAW, thinclient_expiry_days=30))
        with self.assertRaises(Refused):
            api.approve('ABCD EFGH IJKL', 'ABCD EFGH IJKX')
        done = api.approve('ABCD EFGH IJKL', 'ABCDEFGHIJKL')
        self.assertEqual(done['id'], '9')
        self.assertEqual(self.server.nodes['9']['tags'], ['tag:thinclient'])
        expiry = [c for c in self.server.calls if c[1].endswith('expire') or '/expire?' in c[1]]
        self.assertTrue(expiry, 'the approved device gets its 30-day expiry')
        self.assertTrue(self.frappe.logged, 'the action is recorded (here: the error log, as the inbox is absent)')
        self.assertIn('admin@example.com', self.frappe.logged[-1][1])

    def test_remove_and_expire_need_the_device_name(self):
        api = self.load()
        with self.assertRaises(Refused):
            api.remove('1', 'thinclient-aaaaab')
        api.remove('1', 'thinclient-aaaaaa')
        self.assertNotIn('1', self.server.nodes)
        with self.assertRaises(Refused):
            api.expire('99', 'x')
        api.expire('2', 'phone-bbbbbb')
        self.assertTrue(any(c[1].endswith('node/2/expire') for c in self.server.calls))

    def test_one_time_key_offered_tags_and_hours_only_and_the_key_is_not_recorded(self):
        api = self.load(conf=dict(RAW, tags=['tag:thinclient']))
        with self.assertRaises(Refused):
            api.one_time_key('tag:admin', 1, 'tag:admin')
        with self.assertRaises(Refused):
            api.one_time_key('tag:thinclient', 48, 'tag:thinclient')
        made = api.one_time_key('tag:thinclient', 2, 'tag:thinclient')
        self.assertEqual(made['key'], 'one-time-key-value')
        api = self.load()  # tag:phone is among the default tags, and still never made by hand (P241)
        with self.assertRaises(Refused):
            api.one_time_key('tag:phone', 1, 'tag:phone')
        api = self.load(conf=dict(RAW, tags=['tag:thinclient', 'tag:erp']))  # named in the site config: still refused
        with self.assertRaises(Refused):
            api.one_time_key('tag:erp', 1, 'tag:erp')
        self.assertEqual([c for c in self.server.calls if c[1].endswith('preauthkey')], [])
        self.assertNotIn('one-time-key-value', json.dumps(self.frappe.logged))

    def test_the_page_and_its_menu_entry_exist(self):
        www = ROOT / 'erpnext_drive_integrations/www'
        self.assertTrue((www / 'private-network.html').exists())
        self.assertIn('private_network import desk', (www / 'place_holder.py').read_text())
        script = (ROOT / 'erpnext_drive_integrations/public/private_network/devices.js').read_text()
        self.assertNotIn('innerHTML', script, 'device names are shown as text only')


class FakeMaker:
    """The narrow key service's two phone calls (`thinclient_approval.Service`)."""

    def __init__(self):
        self.made, self.expired, self.acked, self.removals = [], [], [], []
        self.key_id, self.created, self.fail, self.expire_fails, self.ack_fails = '17', '2026-12-13T09:59:00Z', None, False, False
        self.remove_answer, self.remove_fails, self.asks = None, False, 0
        self.refuses = set()   # key ids the service refuses, while it answers for the others

    def phone_key(self, tag, seconds, ephemeral):
        if self.fail:
            raise thinclient_approval.RuleError('The approval service refused the request.', self.fail)
        self.made.append((tag, seconds, ephemeral))
        return 'one-time-key-value', self.key_id, self.created

    def ack_phone_key(self, key_id):
        self.events.append('ack')
        if self.ack_fails:
            raise thinclient_approval.RuleError('The approval service cannot be reached.', 'approval_service_error')
        self.acked.append(key_id)

    def expire_phone_key(self, key_id):
        if self.expire_fails:
            raise thinclient_approval.RuleError('The approval service cannot be reached.', 'approval_service_error')
        self.expired.append(key_id)

    def remove_phone_nodes(self, keys):
        self.asks += 1
        self.events.append('remove')
        assert 1 <= len(keys) <= 200, 'the service refuses more'
        if self.remove_fails:
            raise thinclient_approval.RuleError('The approval service cannot be reached.', 'approval_service_error',
                                                down=True)
        if self.refuses & {i for i, _ in keys}:
            raise thinclient_approval.RuleError('The approval service refused.', 'approval_service_error')
        self.removals.append(list(keys))
        return self.remove_answer or ([str(i) for i, _ in keys], 0)


SERVICE = {'url': 'http://100.64.0.10:8087', 'token': 't' * 40, 'phone_token': 'p' * 40}


class Join(unittest.TestCase):
    """P241: `pn_join` with the real module on a fake site: off unless switched on, only the key phone with its
    signature, the day's limit recorded before the key, and the key returned once and never recorded."""

    SETTINGS = {'private_network': 'yes', 'private_network_roles': [], 'private_network_key_minutes': 10,
                'private_network_joins_per_day': 2}
    NOW = datetime.datetime(2026, 12, 13, 10, 0)

    def load(self, conf=None, settings=None, roles=('Employee',), service=SERVICE):
        import importlib
        frappe = fake_frappe({'cloud_private_network': dict(RAW, phones=PHONES) if conf is None else conf,
                              'cloud_thinclient_approval': service}, roles, user='worker@example.com')
        frappe.ValidationError = type('ValidationError', (Refused,), {})
        frappe.AuthenticationError = type('AuthenticationError', (Refused,), {})
        frappe.local = types.SimpleNamespace(response={})
        frappe.utils = types.SimpleNamespace(now_datetime=lambda: self.NOW)
        frappe.get_roles = lambda user=None: list(frappe.roles)
        frappe.roles, frappe._ = roles, str
        frappe.get_request_header = lambda name, default=None: self.headers.get(name, default)
        frappe.enqueued, counters = [], {}
        frappe.after, frappe.kept, frappe.cleared = [], {}, []   # after the commit; kept in the cache
        frappe.clear_cache = lambda user: frappe.cleared.append(user)
        frappe.cache = types.SimpleNamespace(
            make_key=lambda key: 'site|' + key, ttl=lambda key: 100, expire=lambda key, seconds: None,
            get_value=lambda key: frappe.kept.get(key),
            set_value=lambda key, value, expires_in_sec=None: frappe.kept.__setitem__(key, value),
            incr=lambda key: counters.__setitem__(key, counters.get(key, 0) + 1) or counters[key])
        self.counters = counters
        frappe.enqueue = lambda method, **kwargs: frappe.enqueued.append((method, kwargs))

        def set_value(doctype, name, field, value=None, update_modified=True):
            if doctype == 'Phone Network Key':
                before = name['removal']
                for row in frappe.keys:
                    mark = row.get('removal')
                    fits = mark == before if isinstance(before, str) else bool(mark) == (tuple(before) == ('is', 'set'))
                    if row['name'] in name['name'][1] and fits:
                        row.update(field)
                return
            next(row for row in frappe.activity if row['name'] == name)[field] = value
        self.set_value_fails = False

        def set_value_or_fail(*args, **kwargs):
            if self.set_value_fails:
                raise RuntimeError('database down')
            set_value(*args, **kwargs)

        def commit():
            frappe.events.append('commit')
            self.state.update(self.state['after_record'])   # what another request changed meanwhile
            frappe.employee = self.state['after_record'].get('employee', frappe.employee)
        frappe.db = types.SimpleNamespace(set_value=set_value_or_fail, commit=commit,
                                          after_commit=types.SimpleNamespace(add=frappe.after.append))
        self.record_fails = self.key_record_fails = False

        class Doc(dict):
            name = None

            def insert(self, ignore_permissions=False):
                if self_.record_fails:
                    raise RuntimeError('database down')
                frappe.events.append('insert ' + self['doctype'])
                if self['doctype'] == 'Phone Network Key':
                    assert ignore_permissions, 'the server writes the key record as the system'
                    if self_.key_record_fails:
                        raise RuntimeError('database down')
                    self.name = self['name']
                    frappe.keys.append(dict(self, creation=self_.NOW))
                    return
                self.name = f'log-{len(frappe.activity)}'
                frappe.activity.append(dict(self, name=self.name, creation=self_.NOW))
        self_ = self
        frappe.get_doc = Doc
        self.frappe, self.alerts, self.alert_texts = frappe, [], []
        self.headers = {'X-App-Private-Network': '1'}
        state = self.state = {'device': 'phone', 'binding': {'device': 'phone'}, 'suspended': False, 'send_only': False,
                              'mark': 'f' * 64, 'active': True, 'after_record': {},
                              'signature': None, 'signed': [], 'ends': self.NOW + datetime.timedelta(days=30)}

        def signed(action, strict=False):
            state['signed'].append((action, strict))
            if state['signature']:
                refuse('signature', state['signature'])

        def key_mark(user):
            if state['mark'] is None:
                refuse('The phone\'s key cannot be checked right now.', 'key_check_unavailable')
            return state['mark']
        fakes = {
            'erpnext_drive_integrations.custom_hr.app_settings': {
                'alert': lambda key, title, detail, state='open', severity='warning':
                    self.alerts.append((key, state, severity)) or self.alert_texts.append((title, detail)),
                'values': lambda: dict(self.SETTINGS, **(settings or {}))},
            'erpnext_drive_integrations.custom_hr.presence': {
                'request_device': lambda: state['device'], 'suspended': lambda user: state['suspended'],
                'require_signed_decision': signed},
            'erpnext_drive_integrations.custom_hr.send_token': {
                'in_use': lambda: state['send_only'], 'refuse_send_only': lambda what=None: refuse('send only', 'send_only'),
                'REKEYED': 'rekeyed', 'key_mark': key_mark, '_sign_in_ends_at': lambda binding: state['ends']},
            'erpnext_drive_integrations.custom_hr.request_log': {'refuse': None},
            'erpnext_drive_integrations.portal.mobile': {
                'token_binding_now': lambda: state['binding'], 'binding_device': lambda b: b['device'],
                'active': lambda b: state['active']},
            'erpnext_drive_integrations.custom_hr.signin_service': {
                'forget_key': lambda user: frappe.events.append('forget key')},
        }

        def refuse(message, code, exc=None):
            frappe.local.response['code'] = code
            raise (exc or frappe.ValidationError)(message)
        fakes['erpnext_drive_integrations.custom_hr.request_log']['refuse'] = refuse
        import erpnext_drive_integrations.custom_hr as custom_hr
        import erpnext_drive_integrations.portal as portal
        import erpnext_drive_integrations.private_network as package
        access = 'erpnext_drive_integrations.custom_hr.access'   # the real one, on this fake site
        saved = {name: sys.modules.get(name) for name in list(fakes) + [
            'frappe', access, 'erpnext_drive_integrations.private_network.phone']}
        kept = custom_hr.__dict__.pop('access', None)
        sys.modules.pop(access, None)
        for name, parts in fakes.items():
            module = types.ModuleType(name)
            module.__dict__.update(parts)
            sys.modules[name] = module
            setattr(custom_hr if '.custom_hr.' in name else portal, name.rsplit('.', 1)[1], module)
        sys.modules['frappe'] = frappe

        def restore():
            for name, module in saved.items():
                if module is None:
                    sys.modules.pop(name, None)
                else:
                    sys.modules[name] = module
            for name in fakes:
                (custom_hr if '.custom_hr.' in name else portal).__dict__.pop(name.rsplit('.', 1)[1], None)
            package.__dict__.pop('phone', None)
            custom_hr.__dict__.pop('access', None)
            if kept is not None:
                custom_hr.access = kept
        self.addCleanup(restore)
        sys.modules.pop('erpnext_drive_integrations.private_network.phone', None)
        package.__dict__.pop('phone', None)
        phone = importlib.import_module('erpnext_drive_integrations.private_network.phone')
        self.server = FakeServer()
        self.maker = FakeMaker()
        self.maker.events = frappe.events
        phone._maker = lambda config: self.maker
        phone.thinclient_approval = types.SimpleNamespace(**{
            k: getattr(thinclient_approval, k) for k in ('RuleError', 'KEY_ID', 'created_at', 'service_config')},
            Service=lambda config: self.maker)
        return phone

    def made(self):
        return self.maker.made

    def refused(self, phone, code):
        with self.assertRaises(Refused):
            phone.join()
        self.assertEqual(self.frappe.local.response.get('code'), code)
        self.assertEqual(self.made(), [], 'no key was made')

    def test_the_answer_the_app_reads(self):
        phone = self.load()
        answer = phone.join()
        self.assertEqual(answer, {'key': 'one-time-key-value', 'control_url': 'https://vpn.example.com',
                                  'server_address': '100.100.0.1:443', 'expires_in': 600})
        self.assertEqual(self.made(), [('tag:phone', 600, True)])
        self.assertEqual(self.server.calls, [], 'never with the control server\'s admin key')
        self.assertEqual(self.state['signed'], [('approve', True)], 'signed by the phone key, strictly once')
        self.assertEqual(self.frappe.activity[-1]['subject'], 'private-network: phone key 17 2026-12-13T09:59:00Z')
        self.assertEqual(self.frappe.activity[-1]['user'], 'worker@example.com')
        self.assertEqual(self.maker.acked, ['17'], 'acknowledged after the record, before the answer')
        self.assertEqual(self.frappe.keys, [dict(key_row('17', 'worker@example.com'), doctype='Phone Network Key')])
        self.assertEqual(self.frappe.events, ['insert Activity Log', 'insert Phone Network Key', 'commit',
                                              'forget key', 'ack'],
                         'record, commit, the sign-in checked again, then the acknowledgement')
        self.assertNotIn('one-time-key-value', json.dumps(self.frappe.activity + self.frappe.logged, default=str))

    def test_off_by_default(self):
        self.refused(self.load(settings={'private_network': 'no'}), 'private_network_off')
        self.refused(self.load(conf=RAW), 'private_network_off')       # no phones' values in the site config
        self.refused(self.load(conf={}), 'private_network_off')        # no private network on this site
        phone = self.load(conf=dict(RAW, phones=dict(PHONES, server_address='8.8.8.8:443')))
        self.assertFalse(phone.ready())
        self.refused(phone, 'private_network_off')
        self.assertTrue(self.frappe.logged, 'a wrong site config is logged')
        self.assertTrue(self.load().ready())

    def test_never_without_the_narrow_key_service_blocking_2(self):
        for service in ({'url': SERVICE['url'], 'token': 't' * 40}, None, {'enabled': False, **SERVICE},
                        {'url': 'http://8.8.8.8', 'token': 't' * 40}, {'url': SERVICE['url'], 'token': 'short'}):
            phone = self.load(service=service)
            self.assertFalse(phone.ready(), service)
            self.refused(phone, 'private_network_off')
            self.assertEqual(self.server.calls, [])
        self.assertTrue(self.frappe.logged, 'a wrong key service setting is logged')

    def test_guest_and_only_the_key_phones_own_app_with_its_signature(self):
        phone = self.load()
        self.frappe.session.user = 'Guest'
        with self.assertRaises(self.frappe.AuthenticationError):
            phone.join()
        for change in ({'device': 'qr'}, {'binding': None}, {'binding': {'device': 'tablet'}}):
            phone = self.load()
            self.state.update(change)
            self.refused(phone, 'phone_only')
        phone = self.load()
        self.state['signature'] = 'signature_needed'
        self.refused(phone, 'signature_needed')
        self.assertEqual(self.frappe.activity, [])

    def test_a_suspended_key_a_send_only_token_and_a_role_not_named(self):
        phone = self.load()
        self.state['suspended'] = True
        self.refused(phone, 'key_suspended')
        phone = self.load()
        self.state['send_only'] = True
        self.refused(phone, 'send_only')
        self.refused(self.load(settings={'private_network_roles': ['Site Engineer']}), 'private_network_not_allowed')
        self.assertTrue(self.load(settings={'private_network_roles': ['Employee']}).join()['key'])

    def test_the_key_never_outlives_the_sign_in(self):
        phone = self.load()
        self.state['ends'] = self.NOW + datetime.timedelta(minutes=4)
        self.assertEqual(phone.join()['expires_in'], 240)
        phone = self.load()
        self.state['ends'] = self.NOW + datetime.timedelta(seconds=30)
        self.refused(phone, 'sign_in_ending')

    def test_joins_a_day_are_limited_per_person_and_day(self):
        phone = self.load()
        self.counters['site|p241:pn_join:worker@example.com:2026-12-12'] = 9  # yesterday's
        self.counters['site|p241:pn_join:other@example.com:2026-12-13'] = 9   # someone else's
        phone.join()
        phone.join()
        self.maker.made.clear()
        self.refused(phone, 'too_many_joins')
        self.assertEqual(self.counters['site|p241:pn_join:worker@example.com:2026-12-13'], 3, 'every ask counts')

    def test_a_key_without_its_id_or_time_is_refused_and_never_acknowledged(self):
        for change in ({'key_id': ''}, {'created': ''}):
            phone = self.load()
            self.maker.__dict__.update(change)
            with self.assertRaises(Refused):
                phone.join()
            self.assertEqual(self.frappe.local.response.get('code'), 'control_unavailable')
            self.assertEqual(self.maker.acked, [], 'the service expires it, unacknowledged, within 2 minutes')
        self.assertEqual(self.maker.expired, ['17'], 'one with an id is expired at once')

    def test_a_failed_acknowledgement_expires_the_key_and_refuses(self):
        phone = self.load()
        self.maker.ack_fails = True
        with self.assertRaises(Refused):
            phone.join()
        self.assertEqual(self.frappe.local.response.get('code'), 'control_unavailable')
        self.assertEqual(self.maker.expired, ['17'])
        self.assertNotIn('one-time-key-value', json.dumps(self.frappe.logged))

    def test_any_error_between_making_and_returning_expires_the_key_item_5(self):
        phone = self.load()
        self.set_value_fails = True
        with self.assertRaises(RuntimeError):
            phone.join()
        self.assertEqual(self.maker.expired, ['17'])
        self.assertNotIn('one-time-key-value', json.dumps(self.frappe.logged))

    def test_an_expire_that_fails_logs_only_the_status_item_5(self):
        phone = self.load()
        self.maker.ack_fails, self.maker.expire_fails = True, True
        with self.assertRaises(Refused):
            phone.join()
        self.assertEqual(self.frappe.local.response.get('code'), 'control_unavailable')
        self.assertIn(('private-network: phone key not expired', 'key id 17: approval_service_error'), self.frappe.logged)
        self.assertNotIn('one-time-key-value', json.dumps(self.frappe.logged))

    def test_the_record_goes_with_the_refusal_after_control_unavailable(self):
        # The record is written, then the service fails: the refusal is raised, never caught and never committed, so
        # Frappe rolls the record back with the request (the fake database refuses a commit).
        phone = self.load()
        self.maker.fail = 'approval_service_error'
        with self.assertRaises(self.frappe.ValidationError):
            phone.join()
        self.assertEqual(self.frappe.local.response.get('code'), 'control_unavailable')
        self.assertEqual([row['subject'] for row in self.frappe.activity], ['private-network: phone key new'])
        self.assertEqual(self.frappe.logged, [('private-network: phone key not made', 'approval_service_error')])
        self.assertNotIn('commit', self.frappe.events, 'nothing committed before a key exists')

    def test_access_that_ends_while_the_key_is_made_expires_the_key(self):
        # Review of #487, 2: the removal job may have read the person's keys just before this one was recorded.
        for change in ({'active': False}, {'suspended': True}, {'mark': 'e' * 64}, {'employee': ['Left']}, {'employee': []}):
            phone = self.load()
            self.state['after_record'] = change
            with self.assertRaises(self.frappe.AuthenticationError):
                phone.join()
            self.assertEqual(self.frappe.local.response.get('code'), 'sign_in_ending', change)
            self.assertEqual((self.maker.expired, self.maker.acked), (['17'], []), change)
            self.assertEqual(len(self.frappe.keys), 1, 'the record is there for a removal that starts now')

    def test_a_leaver_whose_user_is_still_enabled_joins_no_more(self):
        # Second review of #487, 3.
        values = dict(self.SETTINGS, private_network_pins=['A' * 43 + '='])
        for states, allowed in ((['Active'], True), ([], False), (['Left', 'Active'], True), (['Left'], False),
                                (['Inactive', 'Suspended'], False)):
            phone = self.load()
            self.frappe.employee = states
            self.assertEqual(phone.open_to('worker@example.com', values), allowed, states)
            if allowed:
                self.assertTrue(phone.join()['key'], states)
            else:
                self.refused(phone, 'private_network_not_allowed')

    def test_without_an_employee_record_only_hr_or_the_admin_joins(self):
        # Owner, 23 December 2026: "With no Employee record, only a manager or HR may join."
        values = dict(self.SETTINGS, private_network_pins=['A' * 43 + '='])
        for role, allowed in (('Employee', False), ('Field Attendance Approver', False), ('Field Supervisor', False),
                              ('Field Attendance Verifier', False), ('Field Attendance Manager', False),
                              ('Projects Manager', False), ('HR Manager', True), ('HR User', True),
                              ('System Manager', True)):
            phone = self.load(roles=('Employee', role))
            self.frappe.employee = []
            self.assertEqual(phone.open_to('worker@example.com', values), allowed, role)
            if allowed:
                self.assertTrue(phone.join()['key'], role)
            else:
                self.refused(phone, 'private_network_not_allowed')
            # A record that is not Active refuses whatever the role; an Active one needs no such role.
            for states, says in ((['Left'], False), (['Active'], True)):
                phone = self.load(roles=('Employee', role))
                self.frappe.employee = states
                self.assertEqual(phone.open_to('worker@example.com', values), says, (role, states))
        phone = self.load(roles=('Employee', 'HR User'), settings={'private_network_roles': ['HR Manager']})
        self.frappe.employee = []
        self.refused(phone, 'private_network_not_allowed')   # the named roles still decide too

    def committed(self):
        """What a commit does: the looks queued by the saves run now, then their jobs."""
        looks, self.frappe.after[:] = list(self.frappe.after), []
        for look in looks:
            look()
        jobs, self.frappe.enqueued[:] = list(self.frappe.enqueued), []
        return [self.phone.remove_nodes_job(**{k: v for k, v in kwargs.items() if k in ('user', 'why', 'at')})
                for _, kwargs in jobs]

    def test_a_joined_person_who_may_not_stay_without_a_record_loses_their_phone_nodes(self):
        phone = self.phone = self.load()
        self.record('17', 'worker@example.com')
        for states, roles in ((['Active'], ('Employee',)), ([], ('Employee', 'HR User')), ([], ('System Manager',))):
            self.frappe.employee, self.frappe.roles = states, roles
            phone.record_changed('worker@example.com')
            self.assertEqual((self.committed(), self.maker.removals), ([0], []), (states, roles))
        self.frappe.employee, self.frappe.roles = [], ('Employee', 'Field Attendance Approver')
        phone.record_changed('worker@example.com')
        phone.record_changed('nobody@example.com')   # no join key: no job
        phone.record_changed(None)
        self.assertEqual((self.frappe.enqueued, self.maker.asks), ([], 0), 'nothing before the commit')
        self.assertEqual((self.committed(), self.marks()), ([1], [None]))
        self.assertEqual(self.maker.removals, [[('17', '2026-12-13T09:59:00Z')]])
        self.assertIn('(employee_record_check)', self.frappe.activity[-1]['subject'])
        self.assertEqual(self.frappe.cleared, ['worker@example.com'] * 4, 'the roles are read again by every job')

    def test_only_the_committed_end_of_a_save_counts(self):
        # Review of 5438d1448, 1: nothing is decided inside the open transaction.
        phone = self.phone = self.load()
        self.record('17', 'worker@example.com')
        self.frappe.employee = []            # taken off the record, then the save fails
        phone.record_changed('worker@example.com')
        self.frappe.employee, self.frappe.after[:] = ['Active'], []   # a rollback drops what waits for the commit
        self.assertEqual((self.frappe.enqueued, self.committed(), self.frappe.cleared), ([], [], []))
        self.frappe.employee = []            # moved from one record to another: two saves in one transaction
        phone.record_changed('worker@example.com')
        self.frappe.employee = ['Active']
        phone.record_changed('worker@example.com')
        self.assertEqual((self.committed(), self.maker.asks, self.marks()), ([0, 0], 0, [None]))
        self.frappe.employee = []
        self.frappe.keys.clear()             # a first `pn_join` at the same moment: its key is seen after the commit
        phone.record_changed('worker@example.com')
        self.record('18', 'worker@example.com')
        self.assertEqual(self.committed(), [1])

    def test_a_check_that_cannot_be_queued_never_fails_the_save(self):
        phone = self.phone = self.load()
        phone.record_changed('worker@example.com')
        self.frappe.get_all = mock.Mock(side_effect=RuntimeError('database down'))
        self.assertEqual(self.committed(), [])
        self.frappe.db.after_commit = None
        phone.record_changed('worker@example.com')
        self.assertEqual(self.frappe.logged, [('private-network: Employee record check not queued', None)] * 2)

    def test_everyone_with_a_join_key_is_looked_at_once_a_day(self):
        # Review of 5438d1448, 2: a change no event told (db.set_value, a lost job).
        phone = self.phone = self.load()
        for n, user in enumerate(('gone@x', 'gone@x', 'active@x', 'disabled@x')):
            self.record(str(17 + n), user)
        real, asked = self.frappe.get_all, []

        def get_all(doctype, filters=None, **kw):
            asked.append(doctype)
            if doctype == 'Employee' and 'status' in filters:
                return [u for u in filters['user_id'][1] if u == 'active@x']
            if doctype == 'User':
                return [u for u in filters['name'][1] if u != 'disabled@x']
            return real(doctype, filters, **kw)
        self.frappe.get_all = get_all
        self.assertEqual(phone.retry_removals(), 0)
        self.assertEqual(len(self.frappe.after), 1, 'only the enabled user without an Active record')
        self.frappe.employee = []
        self.assertEqual(self.committed(), [2])
        self.assertEqual(sorted(self.maker.removals[0]), [('17', '2026-12-13T09:59:00Z'), ('18', '2026-12-13T09:59:00Z')])
        asked.clear()
        phone.retry_removals()
        self.assertEqual((self.frappe.after, asked), ([], ['Phone Network Key']), 'once a day; the retries go on')
        self.frappe.kept.clear()
        self.frappe.get_all = lambda doctype, filters=None, **kw: real(doctype, filters, **kw) if filters else 1 / 0
        self.assertEqual(phone.retry_removals(), 0)
        self.assertEqual(self.frappe.logged, [('private-network: daily Employee record check failed', None)])

    def test_a_person_back_on_a_record_loses_the_mark_not_the_phone(self):
        # Second review of the record rule, 1: the User ID was cleared by mistake while the key service was down.
        phone = self.phone = self.load()
        self.record('17', 'back@x')
        self.record('18', 'unknown@x')
        self.record('19', 'gone@x')
        self.frappe.employee, self.maker.remove_fails = [], True
        for user in ('back@x', 'unknown@x', 'gone@x'):
            phone.remove_nodes_job(user, phone.RECORD_CHECK)
        self.assertEqual(self.marks(), ['employee_record_check'] * 3)
        self.maker.remove_fails = False

        def on_record(user):
            if user == 'unknown@x':
                raise RuntimeError('database down')
            return user == 'back@x'
        phone._on_record = on_record
        self.assertEqual(phone.retry_removals(), 1, 'only the one that could not be looked at still waits')
        self.assertEqual(self.maker.removals, [[('19', '2026-12-13T09:59:00Z')]])
        self.assertEqual(self.marks(), [None, 'employee_record_check', None])
        self.assertIn(('private-network: Employee record check failed', None), self.frappe.logged)

    def test_a_key_already_gone_is_no_error(self):
        phone = self.load()
        self.state['after_record'] = {'active': False}
        self.maker.expire_phone_key = mock.Mock(side_effect=thinclient_approval.RuleError('gone', 'unknown_key'))
        with self.assertRaises(self.frappe.AuthenticationError):
            phone.join()
        self.assertEqual(self.frappe.logged, [])

    def test_bootstrap_says_yes_only_to_a_phone_that_can_join(self):
        # Review of #487, 1: with the fallback "no" the app holds every call until it has joined.
        values = dict(self.SETTINGS, private_network_pins=['A' * 43 + '='])
        self.assertTrue(self.load().open_to('worker@example.com', values))
        self.assertFalse(self.load().open_to('worker@example.com', dict(values, private_network_pins=[])), 'no pins')
        self.assertFalse(self.load().open_to('worker@example.com', dict(values, private_network_roles=['HR Head'])))
        self.assertTrue(self.load().open_to('worker@example.com', dict(values, private_network_roles=['Employee'])))
        self.assertFalse(self.load(service=None).open_to('worker@example.com', values), 'the site is not ready')
        for change in ({'device': 'tablet'}, {'binding': None}, {'binding': {'device': 'tablet'}}):
            phone = self.load()
            self.state.update(change)
            self.assertFalse(phone.open_to('worker@example.com', values), change)

    def test_an_app_that_does_not_say_it_can_join_is_told_no_and_nothing_else_changes(self):
        # Second review of #487, 2: with the fallback "no" a yes would hold nearly every call of such an app.
        values = dict(self.SETTINGS, private_network_pins=['A' * 43 + '='])
        for sent, says in ((None, False), ('0', False), ('yes', False), ('1', True)):
            phone = self.load()
            self.headers = headers = {'X-App-Private-Network': sent} if sent else {}
            self.assertEqual(phone.open_to('worker@example.com', values), says, headers)
            self.assertTrue(phone.join()['key'], 'pn_join decides by its own checks, with or without the header')
        # It opens nothing: each of the server's own checks still says no with it.
        self.assertFalse(self.load().open_to('worker@example.com', dict(values, private_network_roles=['HR Head'])))
        phone = self.load(roles=('Employee',), settings=dict(values, private_network_roles=['HR Head']))
        self.refused(phone, 'private_network_not_allowed')
        texts = {p.name: p.read_text(encoding='utf-8') for p in (ROOT / 'erpnext_drive_integrations').rglob('*.py')}
        used = [name for name, text in texts.items() if 'X-App-Private-Network' in text or 'CAN_JOIN_HEADER' in text]
        self.assertEqual(used, ['phone.py'])
        self.assertEqual(texts['phone.py'].count('get_request_header(CAN_JOIN_HEADER)'), 1, 'read in open_to only')

    def test_a_key_record_that_cannot_be_written_expires_the_key_and_is_never_acknowledged(self):
        phone = self.load()
        self.key_record_fails = True
        with self.assertRaises(RuntimeError):
            phone.join()
        self.assertEqual((self.maker.expired, self.maker.acked), (['17'], []))
        self.assertNotIn('commit', self.frappe.events)

    def test_no_record_no_key(self):
        phone = self.load()
        self.record_fails = True
        with self.assertRaises(RuntimeError):
            phone.join()
        self.assertEqual(self.made(), [], 'the record comes before the key')

    def test_the_key_service_down(self):
        phone = self.load()
        self.maker.fail = 'approval_service_error'
        with self.assertRaises(Refused):
            phone.join()
        self.assertEqual(self.frappe.local.response.get('code'), 'control_unavailable')

    def record(self, key_id, user, created='2026-12-13T09:59:00Z', **change):
        self.frappe.keys.append(dict(key_row(key_id, user, created), **change))

    def marks(self):
        return [row.get('removal') for row in self.frappe.keys]

    def test_a_leavers_phone_nodes_are_removed_through_the_key_service_and_only_theirs(self):
        phone = self.load()
        self.record('17', 'worker@example.com')
        self.record('18', 'other@example.com')
        self.record('19', 'worker@example.com', '2026-12-13T10:30:00Z')
        self.frappe.activity.append({'subject': 'private-network: phone key 20 2026-12-13T09:59:00Z',
                                     'user': 'worker@example.com'})   # a planted log row: never sent
        phone.remove_nodes_later('worker@example.com', 'sessions_ended')
        self.assertEqual(self.frappe.enqueued, [(phone.JOB, {'queue': 'short', 'enqueue_after_commit': False,
                                                              'user': 'worker@example.com', 'why': 'sessions_ended',
                                                              'at': str(self.NOW)})])
        self.assertEqual(phone.remove_nodes_job('worker@example.com', 'sessions_ended'), 2)
        self.assertEqual(self.maker.removals, [[('19', '2026-12-13T10:30:00Z'), ('17', '2026-12-13T09:59:00Z')]],
                         'the person\'s keys, newest first, each with its time')
        self.assertEqual(self.server.calls, [], 'never the Devices page\'s admin key')
        self.assertTrue(self.frappe.activity[-1]['subject'].startswith('private-network: phone nodes removed'))

    def test_the_removal_runs_again_after_the_commit(self):
        # A user switched off is not visible to a pn_join running meanwhile before the commit.
        phone = self.load()
        later = []
        self.frappe.db.after_commit = types.SimpleNamespace(add=later.append)
        self.record('17', 'worker@example.com')
        phone.remove_nodes_later('worker@example.com', 'user_disabled')
        self.assertEqual((len(self.frappe.enqueued), len(later)), (1, 1), 'at once, whatever the request does')
        after = self.NOW + datetime.timedelta(seconds=2)
        self.frappe.utils.now_datetime = lambda: after
        later[0]()
        first, second = (kwargs for _, kwargs in self.frappe.enqueued)
        self.assertEqual((first['at'], second), (str(self.NOW), dict(first, at=str(after))),
                         'a key made between the two is still ended')

    def test_a_removal_that_fails_part_way_is_logged(self):
        phone = self.load()
        self.record('17', 'worker@example.com')
        self.maker.remove_answer = (['5'], 2)
        self.assertEqual(phone.remove_nodes_job('worker@example.com', 'user_disabled'), 1)
        self.assertEqual(self.frappe.logged, [('private-network: phone nodes not removed', 'user_disabled: 2 failed')])
        self.assertIn('5', self.frappe.activity[-1]['content'])
        self.assertEqual(self.frappe.keys[0]['removal'], 'user_disabled', 'not finished: tried again')

    def test_a_failed_removal_is_tried_again_until_it_succeeds_with_an_alert_after_an_hour(self):
        # Second review of #487, 1: it was logged and forgotten.
        phone = self.load()
        self.record('17', 'worker@example.com')
        self.assertEqual(phone.retry_removals(), 0)
        self.assertEqual((self.maker.removals, self.alerts), ([], [('phone-nodes-not-removed', 'resolved', 'warning')]),
                         'nothing waits: nothing asked, and a close that was lost is sent again')
        self.alerts.clear()
        self.maker.remove_fails = True
        self.assertEqual(phone.remove_nodes_job('worker@example.com', 'user_disabled'), 0)
        self.record('30', 'worker@example.com')   # a key of a later, proper sign-in: never touched by the retry
        self.assertEqual(phone.retry_removals(), 1)
        self.assertEqual(self.alerts, [], 'not in the first hour')
        later = self.NOW + datetime.timedelta(hours=1)
        self.frappe.utils.now_datetime = lambda: later
        phone.remove_nodes_job('worker@example.com', 'user_disabled')
        self.assertEqual(self.frappe.keys[0]['removal_since'], self.NOW, 'counted from the first try')
        self.frappe.keys[1].update(removal=None, removal_since=None)
        self.assertEqual(phone.retry_removals(), 1)
        self.assertEqual(self.alerts, [('phone-nodes-not-removed', 'open', 'critical')])
        self.maker.remove_fails = False
        self.assertEqual(phone.retry_removals(), 0)
        self.assertEqual(self.maker.removals, [[('17', '2026-12-13T09:59:00Z')]])
        self.assertEqual(self.alerts[-1], ('phone-nodes-not-removed', 'resolved', 'warning'))
        self.assertIsNone(self.frappe.keys[0]['removal'])
        self.assertEqual(self.frappe.activity[-1]['user'], 'worker@example.com')
        self.assertIn('*/5 * * * *"].append("erpnext_drive_integrations.private_network.phone.retry_removals")',
                      (ROOT / 'erpnext_drive_integrations/hooks.py').read_text(encoding='utf-8'))

    def test_the_alert_names_what_stopped_the_removal_and_is_true_for_a_phone_that_left(self):
        # It blamed the key service or the control server for every cause, and showed a code.
        def unreadable(user):
            raise RuntimeError('database down')
        for why, service, broken, words in (
                ('user_disabled', SERVICE, lambda: setattr(self.maker, 'remove_fails', True),
                 'The key service or the control server did not answer'),
                ('user_disabled', SERVICE, lambda: setattr(self.maker, 'remove_answer', ([], 1)),
                 'Not everything could be ended on the control server.'),
                ('user_disabled', None, lambda: None, 'The key service for phones is switched off here'),
                ('rekeyed', SERVICE, lambda: self.state.update(mark=None), 'The sign-in service did not say which '
                 'phone is the person\'s now. Check that it runs and that the person has one phone key there.'),
                ('employee_record_check', SERVICE, lambda: setattr(self.frappe, 'clear_cache', unreadable),
                 'An Employee record or a person\'s roles could not be read.')):
            phone = self.load(service=service)
            self.record('17', 'worker@example.com', removal=why, removal_since=self.NOW - datetime.timedelta(hours=1))
            broken()
            self.assertEqual(phone.retry_removals(), 1, words)
            (title, detail), = self.alert_texts
            self.assertIn('may still be on it', title)
            self.assertIn('At the last try: ' + words, detail)
            self.assertNotRegex(title + detail.replace('(why)', ''), r'[_(]', 'no code')
            self.assertNotIn('Devices', detail)   # that page does not say whose phone it is

    def test_removal_needs_only_the_key_services_phone_token(self):
        phone = self.load(conf={})  # phones switched off since (no private-network settings): their nodes still go
        self.record('17', 'worker@example.com')
        phone.remove_nodes_later('worker@example.com', 'user_disabled')
        self.assertEqual(len(self.frappe.enqueued), 1)
        self.assertEqual(phone.remove_nodes_job('worker@example.com', 'user_disabled'), 1)

    def test_removal_is_off_without_the_phone_token_and_never_fails_the_caller(self):
        # The one deliberate way to stop removals (SOP thin-client-approval.md, C1.7): only `phone_token` taken out.
        phone = self.load(service={'url': SERVICE['url'], 'token': 't' * 40})
        self.record('17', 'worker@example.com')
        phone.remove_nodes_later('worker@example.com', 'kill_switch')
        self.assertEqual(self.frappe.enqueued, [])
        self.assertEqual(phone.remove_nodes_job('worker@example.com', 'kill_switch'), 0)
        self.assertEqual((self.maker.asks, self.marks()), (0, [None]))
        phone = self.load()
        phone.remove_nodes_later('nobody@example.com', 'kill_switch')
        self.assertEqual(self.frappe.enqueued, [], 'no keys, no job')
        self.assertEqual(phone.remove_nodes_job('nobody@example.com', 'kill_switch'), 0, 'no keys, no call')
        self.record('17', 'worker@example.com')
        self.maker.remove_fails = True
        self.assertEqual(phone.remove_nodes_job('worker@example.com', 'kill_switch'), 0)
        self.assertEqual(self.frappe.logged, [('private-network: phone nodes not removed',
                                               'kill_switch: approval_service_error')])

    def test_a_key_service_setting_that_is_off_or_wrong_never_drops_a_removal(self):
        # Security review of the follow-up, 1 (blocking): no mark, no retry and no alert.
        for service in (None, {}, 'typo', dict(SERVICE, enabled=False), dict(SERVICE, url='http://8.8.8.8'),
                        dict(SERVICE, phone_token='short'), {'phone_token': SERVICE['phone_token']}):
            phone = self.load(service=service)
            self.record('17', 'worker@example.com')
            phone.remove_nodes_later('worker@example.com', 'user_disabled')
            self.assertEqual(len(self.frappe.enqueued), 1, service)
            self.assertEqual(phone.remove_nodes_job('worker@example.com', 'user_disabled'), 0)
            self.assertEqual((self.marks(), self.maker.asks), (['user_disabled'], 0), service)
            self.assertIn(('private-network: phone nodes not removed', 'user_disabled: no key service'),
                          self.frappe.logged)
            later = self.NOW + datetime.timedelta(hours=1)
            self.frappe.utils.now_datetime = lambda later=later: later
            self.assertEqual((phone.retry_removals(), self.alerts),
                             (1, [('phone-nodes-not-removed', 'open', 'critical')]), service)
            self.assertEqual(self.marks(), ['user_disabled'], 'the retry keeps it too')
            self.frappe.conf['cloud_thinclient_approval'] = SERVICE   # the operator put the setting right
            self.assertEqual((phone.retry_removals(), self.marks()), (0, [None]), service)
            self.assertEqual(self.maker.removals, [[('17', '2026-12-13T09:59:00Z')]])

    def test_a_job_that_dies_leaves_its_mark_committed_before_the_service_is_asked(self):
        # Security review of the follow-up, 2.
        phone = self.load()
        self.record('17', 'worker@example.com')
        self.maker.remove_phone_nodes = mock.Mock(side_effect=MemoryError())   # a killed worker
        with self.assertRaises(MemoryError):
            phone.remove_nodes_job('worker@example.com', 'user_disabled')
        self.assertEqual((self.marks(), self.frappe.events), (['user_disabled'], ['commit']))
        del self.maker.remove_phone_nodes
        self.assertEqual((phone.retry_removals(), self.marks()), (0, [None]))

    def test_every_key_is_asked_for_in_parts_of_200_and_a_finished_part_is_done(self):
        # Security review of the follow-up, 4: keys after the 200th were never sent.
        phone = self.load()
        for n in range(450):
            self.record(str(1000 + n), 'worker@example.com')
        self.maker.refuses = {'1449'}   # in the first part: the newest
        phone.remove_nodes_job('worker@example.com', 'user_disabled')
        self.assertEqual([len(part) for part in self.maker.removals], [200, 50])
        self.assertEqual(self.marks(), [None] * 250 + ['user_disabled'] * 200)
        self.maker.refuses, self.maker.removals = set(), []
        self.assertEqual(phone.retry_removals(), 0)
        self.assertEqual([len(part) for part in self.maker.removals], [200])

    def test_one_refused_key_holds_back_nobody_else_and_the_alert_stays_until_nothing_waits(self):
        # Security review of the follow-up, 4.
        phone = self.load()
        long_ago = self.NOW - datetime.timedelta(hours=2)
        self.record('17', 'worker@example.com', removal='user_disabled', removal_since=long_ago)
        for n in range(250):
            self.record(str(1000 + n), f'person{n}@example.com', removal='user_disabled', removal_since=long_ago)
        self.maker.refuses = {'17'}
        self.assertEqual(phone.retry_removals(), 1)
        self.assertEqual(self.marks(), ['user_disabled'] + [None] * 250)
        self.assertEqual(self.alerts, [('phone-nodes-not-removed', 'open', 'critical')])
        self.maker.refuses = set()
        self.assertEqual(phone.retry_removals(), 0)
        self.assertEqual(self.alerts[-1][1], 'resolved')

    def test_a_removal_marked_during_a_pass_keeps_the_alert_open(self):
        phone = self.load()
        self.record('17', 'worker@example.com', removal='user_disabled', removal_since=self.NOW)

        def removed(keys):
            self.record('18', 'other@example.com', removal='user_disabled', removal_since=self.NOW)
            return ['5'], 0
        self.maker.remove_phone_nodes = removed
        self.assertEqual((phone.retry_removals(), self.alerts), (1, []), 'nothing says "back to normal" yet')

    def test_a_service_that_is_down_is_asked_once_in_a_pass(self):
        phone = self.load()
        for n in range(3):
            self.record(str(n + 1), f'person{n}@example.com', removal='user_disabled', removal_since=self.NOW)
        self.maker.remove_fails = True
        self.assertEqual((phone.retry_removals(), self.maker.asks), (3, 1))

    def test_a_new_phone_keeps_its_own_key(self):
        # Security review of the follow-up, 6: the enrolment is noticed up to 5 minutes late, after the new phone joined.
        phone = self.load()
        self.record('17', 'worker@example.com', phone_key='e' * 64)   # the old phone
        self.record('18', 'worker@example.com', phone_key=None)       # from before this field
        self.record('19', 'worker@example.com')                       # the new phone, joined before the sweep
        later = self.NOW + datetime.timedelta(seconds=1)
        self.record('20', 'worker@example.com', phone_key='d' * 64, creation=later)   # made after the event
        self.state['mark'] = None   # the sign-in service cannot tell now which phone is the person's
        phone.remove_nodes_job('worker@example.com', 'rekeyed', str(self.NOW))
        self.assertEqual((self.maker.asks, self.marks()), (0, ['rekeyed'] * 3 + [None]))
        self.assertIn(('private-network: phone nodes not removed', 'rekeyed: key_check_unavailable'), self.frappe.logged)
        self.state['mark'] = 'f' * 64
        self.assertEqual(phone.retry_removals(), 0)
        self.assertEqual([[i for i, _ in part] for part in self.maker.removals], [['17', '18']])
        self.assertEqual(self.marks(), [None] * 4)

    def test_a_person_switched_off_loses_every_key_also_with_a_new_phone_waiting(self):
        phone = self.load()
        self.record('17', 'worker@example.com', phone_key='e' * 64)
        self.record('19', 'worker@example.com')
        self.maker.remove_fails = True
        phone.remove_nodes_job('worker@example.com', 'rekeyed')
        self.assertEqual(self.marks(), ['rekeyed', None], 'the new phone\'s key is not in it')
        self.frappe.keys[1].update(removal='rekeyed', removal_since=self.NOW)   # and where it could not be told yet
        phone.remove_nodes_job('worker@example.com', 'user_disabled')
        self.assertEqual(self.marks(), ['user_disabled'] * 2)
        phone.remove_nodes_job('worker@example.com', 'rekeyed')
        self.assertEqual(self.marks(), ['user_disabled'] * 2, 'a new phone never cancels it')
        self.maker.remove_fails = False
        self.assertEqual(phone.retry_removals(), 0)
        self.assertEqual([[i for i, _ in part] for part in self.maker.removals], [['17', '19']])


class PhoneNetworkKeyDoctype(unittest.TestCase):
    """B3: the key record is written by the server only; System Manager may read it, nobody may change it."""

    def test_read_only_for_everyone(self):
        path = ROOT / 'erpnext_drive_integrations/cloud_integrations/doctype/phone_network_key/phone_network_key.json'
        doc = json.loads(path.read_text(encoding='utf-8'))
        self.assertEqual(doc['in_create'], 1)
        self.assertNotIn('<', doc['description'], 'the Desk may read it as HTML and hide it')
        labels = {f['label'] for f in doc['fields']}
        self.assertLessEqual({'Removal waiting (why)', 'Removal waiting since'}, labels, 'named in the alert and the guide')
        removal = next(f for f in doc['fields'] if f['fieldname'] == 'removal')
        self.assertEqual((removal.get('in_list_view'), removal.get('in_standard_filter')), (1, 1),
                         'the alert sends the admin to this list')
        self.assertEqual([p['role'] for p in doc['permissions']], ['System Manager'])
        rights = doc['permissions'][0]
        self.assertEqual((rights.get('read'), rights.get('report')), (1, 1))
        for right in ('create', 'write', 'delete', 'import', 'export', 'submit', 'cancel', 'amend', 'share'):
            self.assertFalse(rights.get(right), right)
        self.assertTrue(doc['fields'])
        for field in doc['fields']:
            self.assertEqual(field.get('read_only'), 1, field['fieldname'])


if __name__ == '__main__':
    unittest.main()
