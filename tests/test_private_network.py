"""P196: the private network's Devices page. Its settings, who may act, the codes and confirmations, the calls to
the control server (Headscale v0.29's REST API, faked here), and the page's calls on a fake site with the real
module. The API key is never returned, shown or logged."""
import datetime
import io
import json
import sys
import types
import unittest
import urllib.error
from pathlib import Path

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
        joined = dict(node(5, 'phone'), preAuthKey={'id': '17', 'key': 'secret-join-key'})
        self.assertEqual(rules.device(joined)['key_id'], '17')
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

    SERVICE = {'url': 'http://100.64.0.10:8087', 'token': 't' * 40}

    def call(self, status, body):
        seen = []

        def opener(request, timeout=None):
            seen.append((request.full_url, request.headers.get('Authorization'), json.loads(request.data)))
            if status != 200:
                raise urllib.error.HTTPError(request.full_url, status, 'x', {}, io.BytesIO(json.dumps(body).encode()))
            return FakeAnswer(body)
        return thinclient_approval.Service(self.SERVICE, opener=opener), seen

    def test_the_key_and_its_id(self):
        service, seen = self.call(200, {'ok': True, 'key': 'one-time-key-value', 'id': 17})
        self.assertEqual(service.phone_key('tag:phone', 600, True), ('one-time-key-value', '17'))
        self.assertEqual(seen, [('http://100.64.0.10:8087/phone-key', 'Bearer ' + 't' * 40,
                                 {'tag': 'tag:phone', 'seconds': 600, 'ephemeral': True})])
        service.expire_phone_key('17', 'one-time-key-value')
        self.assertEqual(seen[-1][2], {'id': '17'}, 'by its id: the key is not sent again')
        service.expire_phone_key('', 'one-time-key-value')
        self.assertEqual(seen[-1][2], {'key': 'one-time-key-value'})

    def test_errors_carry_a_code_never_the_services_text(self):
        service, _ = self.call(500, {'code': 'x', 'message': 'one-time-key-value'})
        with self.assertRaises(thinclient_approval.RuleError) as caught:
            service.expire_phone_key('', 'one-time-key-value')
        self.assertEqual(caught.exception.code, 'approval_service_error')
        self.assertNotIn('one-time-key-value', str(caught.exception))
        service, _ = self.call(200, {'ok': True})
        with self.assertRaises(thinclient_approval.RuleError):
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

    def get_all(doctype, filters=None, fields=None, **_):
        assert doctype == 'Activity Log'
        wanted = set(filters['subject'][1])
        return [dict(row) for row in frappe.activity if row['subject'] in wanted]
    frappe.get_all = get_all
    frappe.db = types.SimpleNamespace(exists=lambda *_: False)   # P198: no Windows client on record
    return frappe


class Page(unittest.TestCase):
    """The page's calls with the real module on a fake site."""

    def load(self, roles=('System Manager',), conf=None):
        self.frappe = fake_frappe({'cloud_private_network': conf or RAW}, roles)
        sys.modules['frappe'] = self.frappe
        self.addCleanup(sys.modules.pop, 'frappe', None)
        import importlib
        import erpnext_drive_integrations.private_network as package
        for name in ('api', 'phone', 'client_renewal'):  # all read `frappe` when imported: fresh for this fake site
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
        self.server.nodes['2']['preAuthKey'] = {'id': '17', 'key': 'secret-join-key'}
        self.server.nodes['1']['preAuthKey'] = {'id': '18'}
        self.frappe.activity += [{'subject': 'private-network: phone key 17', 'user': 'worker@example.com'},
                                 {'subject': 'private-network: phone key 18', 'user': 'other@example.com'}]
        rows = {d['id']: d for d in api.devices()['devices']}
        self.assertEqual(rows['2']['person'], 'worker@example.com')
        self.assertEqual(rows['1']['person'], '', 'only a phone node is named')
        self.assertNotIn('secret', json.dumps(rows))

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
        # P369 step 1: Devices is a tab of Admin (admin_board/desk.py), no longer an entry of its own
        self.assertIn('admin_board import desk', (www / 'place_holder.py').read_text())
        self.assertIn("{'id': 'devices', 'name': 'Devices', 'url': '/private-network'}",
                      (ROOT / 'erpnext_drive_integrations/admin_board/desk.py').read_text())
        script = (ROOT / 'erpnext_drive_integrations/public/private_network/devices.js').read_text()
        self.assertNotIn('innerHTML', script, 'device names are shown as text only')


class FakeMaker:
    """The narrow key service's two phone calls (`thinclient_approval.Service`)."""

    def __init__(self):
        self.made, self.expired, self.key_id, self.fail, self.expire_fails = [], [], '17', None, False

    def phone_key(self, tag, seconds, ephemeral):
        if self.fail:
            raise thinclient_approval.RuleError('The approval service refused the request.', self.fail)
        self.made.append((tag, seconds, ephemeral))
        return 'one-time-key-value', self.key_id

    def expire_phone_key(self, key_id, key):
        if self.expire_fails:
            raise thinclient_approval.RuleError('The approval service cannot be reached.', 'approval_service_error')
        self.expired.append((key_id, key))


SERVICE = {'url': 'http://100.64.0.10:8087', 'token': 't' * 40}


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
        frappe.get_roles = lambda user=None: list(roles)
        frappe.enqueued, counters = [], {}
        frappe.cache = types.SimpleNamespace(
            make_key=lambda key: 'site|' + key, ttl=lambda key: 100, expire=lambda key, seconds: None,
            incr=lambda key: counters.__setitem__(key, counters.get(key, 0) + 1) or counters[key])
        self.counters = counters
        frappe.enqueue = lambda method, **kwargs: frappe.enqueued.append((method, kwargs))

        def set_value(doctype, name, field, value, update_modified=True):
            next(row for row in frappe.activity if row['name'] == name)[field] = value
        self.set_value_fails = False

        def set_value_or_fail(*args, **kwargs):
            if self.set_value_fails:
                raise RuntimeError('database down')
            set_value(*args, **kwargs)
        frappe.db = types.SimpleNamespace(set_value=set_value_or_fail,
                                          commit=lambda: (_ for _ in ()).throw(AssertionError('no commit in a join')))
        self.record_fails = False

        class Doc(dict):
            name = None

            def insert(self, ignore_permissions=False):
                if self_.record_fails:
                    raise RuntimeError('database down')
                self.name = f'log-{len(frappe.activity)}'
                frappe.activity.append(dict(self, name=self.name, creation=self_.NOW))
        self_ = self
        frappe.get_doc = Doc
        self.frappe = frappe
        state = self.state = {'device': 'phone', 'binding': {'device': 'phone'}, 'suspended': False, 'send_only': False,
                              'signature': None, 'signed': [], 'ends': self.NOW + datetime.timedelta(days=30)}

        def signed(action, strict=False):
            state['signed'].append((action, strict))
            if state['signature']:
                refuse('signature', state['signature'])
        fakes = {
            'erpnext_drive_integrations.custom_hr.app_settings': {
                'values': lambda: dict(self.SETTINGS, **(settings or {}))},
            'erpnext_drive_integrations.custom_hr.presence': {
                'request_device': lambda: state['device'], 'suspended': lambda user: state['suspended'],
                'require_signed_decision': signed},
            'erpnext_drive_integrations.custom_hr.send_token': {
                'in_use': lambda: state['send_only'], 'refuse_send_only': lambda what=None: refuse('send only', 'send_only'),
                'key_mark': lambda user: 'f' * 64, '_sign_in_ends_at': lambda binding: state['ends']},
            'erpnext_drive_integrations.custom_hr.request_log': {'refuse': None},
            'erpnext_drive_integrations.portal.mobile': {
                'token_binding_now': lambda: state['binding'], 'binding_device': lambda b: b['device']},
        }

        def refuse(message, code, exc=None):
            frappe.local.response['code'] = code
            raise (exc or frappe.ValidationError)(message)
        fakes['erpnext_drive_integrations.custom_hr.request_log']['refuse'] = refuse
        import erpnext_drive_integrations.custom_hr as custom_hr
        import erpnext_drive_integrations.portal as portal
        import erpnext_drive_integrations.private_network as package
        saved = {name: sys.modules.get(name) for name in list(fakes) + ['frappe', 'erpnext_drive_integrations.private_network.phone']}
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
        self.addCleanup(restore)
        sys.modules.pop('erpnext_drive_integrations.private_network.phone', None)
        package.__dict__.pop('phone', None)
        phone = importlib.import_module('erpnext_drive_integrations.private_network.phone')
        self.server = FakeServer()
        phone._client = lambda config: headscale.Headscale(config, opener=self.server)
        self.maker = FakeMaker()
        phone._maker = lambda config: self.maker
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
        self.assertEqual(self.frappe.activity[-1]['subject'], 'private-network: phone key 17')
        self.assertEqual(self.frappe.activity[-1]['user'], 'worker@example.com')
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
        for service in (None, {'enabled': False, **SERVICE}, {'url': 'http://8.8.8.8', 'token': 't' * 40},
                        {'url': SERVICE['url'], 'token': 'short'}):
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

    def test_a_key_without_its_id_is_expired_and_refused(self):
        phone = self.load()
        self.maker.key_id = ''
        with self.assertRaises(Refused):
            phone.join()
        self.assertEqual(self.frappe.local.response.get('code'), 'control_unavailable')
        self.assertEqual(self.maker.expired, [('', 'one-time-key-value')])

    def test_any_error_between_making_and_returning_expires_the_key_item_5(self):
        phone = self.load()
        self.set_value_fails = True
        with self.assertRaises(RuntimeError):
            phone.join()
        self.assertEqual(self.maker.expired, [('17', 'one-time-key-value')])
        self.assertNotIn('one-time-key-value', json.dumps(self.frappe.logged))

    def test_an_expire_that_fails_logs_only_the_status_item_5(self):
        phone = self.load()
        self.maker.key_id, self.maker.expire_fails = '', True
        with self.assertRaises(Refused):
            phone.join()
        self.assertEqual(self.frappe.local.response.get('code'), 'control_unavailable')
        self.assertIn(('private-network: phone key not expired', 'key id -: approval_service_error'), self.frappe.logged)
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

    def test_a_leavers_phone_nodes_are_removed_and_only_theirs(self):
        phone = self.load()
        self.server.nodes['2']['preAuthKey'] = {'id': '17'}
        self.server.nodes['3'] = dict(node(3, 'phone-cccccc', ('tag:phone',)), preAuthKey={'id': '18'})
        self.server.nodes['1']['preAuthKey'] = {'id': '17'}  # a thin client: never removed here
        self.frappe.activity += [{'subject': 'private-network: phone key 17', 'user': 'worker@example.com'},
                                 {'subject': 'private-network: phone key 18', 'user': 'other@example.com'}]
        phone.remove_nodes_later('worker@example.com', 'sessions_ended')
        self.assertEqual(self.frappe.enqueued, [(phone.JOB, {'queue': 'short', 'enqueue_after_commit': False,
                                                              'user': 'worker@example.com', 'why': 'sessions_ended'})])
        self.assertEqual(phone.remove_nodes_job('worker@example.com', 'sessions_ended'), 1)
        self.assertEqual(sorted(self.server.nodes), ['1', '3'])
        self.assertTrue(self.frappe.activity[-1]['subject'].startswith('private-network: phone nodes removed'))

    def test_a_delete_that_fails_part_way_removes_the_others_and_names_the_failed(self):
        phone = self.load()
        for ident in ('2', '3', '4'):
            self.server.nodes[ident] = dict(node(int(ident), f'phone-{ident}', ('tag:phone',)), preAuthKey={'id': ident})
            self.frappe.activity.append({'subject': f'private-network: phone key {ident}', 'user': 'worker@example.com'})
        self.server.fail_delete = {'3'}
        self.assertEqual(phone.remove_nodes_job('worker@example.com', 'user_disabled'), 2)
        self.assertEqual(sorted(self.server.nodes), ['1', '3'])
        self.assertEqual(self.frappe.logged, [('private-network: phone nodes not removed',
                                               'user_disabled: node 3: The control server answered 500.')])
        self.assertIn('2, 4', self.frappe.activity[-1]['content'])

    def test_removal_needs_only_the_devices_settings(self):
        phone = self.load(conf=RAW)  # phones switched off (no phones' values): their nodes still go
        self.server.nodes['2']['preAuthKey'] = {'id': '17'}
        self.frappe.activity.append({'subject': 'private-network: phone key 17', 'user': 'worker@example.com'})
        phone.remove_nodes_later('worker@example.com', 'user_disabled')
        self.assertEqual(len(self.frappe.enqueued), 1)
        self.assertEqual(phone.remove_nodes_job('worker@example.com', 'user_disabled'), 1)

    def test_removal_is_off_without_a_private_network_and_never_fails_the_caller(self):
        phone = self.load(conf={})
        phone.remove_nodes_later('worker@example.com', 'kill_switch')
        self.assertEqual(self.frappe.enqueued, [])
        self.assertEqual(phone.remove_nodes_job('worker@example.com', 'kill_switch'), 0)
        self.assertEqual(self.server.calls, [])
        phone = self.load()
        self.server.fail = 503
        self.assertEqual(phone.remove_nodes_job('worker@example.com', 'kill_switch'), 0)
        self.assertTrue(self.frappe.logged)

if __name__ == '__main__':
    unittest.main()
