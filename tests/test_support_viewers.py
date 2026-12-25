"""P198: who may view a screen for support: the owner's list and the question a Windows client asks about it.

The real `private_network.support_viewers`, `client_renewal`, `app_settings` and `access` on a fake site, with the real
signing key. These checks fail if anyone counted who is not on the owner's list, or is on it but switched off, gone, paused
or no longer an administrator; if a value written around the settings page counted; if an unsigned or altered question got
an answer; or if the answer named anyone. Written with AI assistance.
"""
import datetime
import importlib
import json
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import cryptography.exceptions  # noqa: E402,F401 - loaded before `sys.modules` is patched, so every test has the same class
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402

APP = 'erpnext_drive_integrations'
KEY = Ed25519PrivateKey.from_private_bytes(b'\x01' * 32)
MKEY, NAME, BOSS, OTHER = 'a' * 32, 'wc-0123abcd', 'boss@example.com', 'second@example.com'
ORIGIN = 'https://desk.example.com'
TEXT = f'wc-support-v1\n{ORIGIN}\n{MKEY}\n{NAME}\n{BOSS}'


class Site(unittest.TestCase):
    def setUp(self):
        self.version = {'support_viewers': [BOSS]}
        self.stored = {}
        self.users = {BOSS: 1, OTHER: 1, 'Administrator': 1}
        self.roles = {BOSS: ['System Manager'], OTHER: ['System Manager'], 'Administrator': ['System Manager']}
        self.staff, self.incidents, self.errors, counts = {}, [], [], {}
        self.client = {'node_name': NAME, 'renew_key': KEY.public_key().public_bytes_raw().hex()}
        frappe = self.frappe = types.ModuleType('frappe')
        frappe.conf = {'host_name': 'https://Desk.example.com'}
        frappe.session = types.SimpleNamespace(user='Guest')
        frappe.local = types.SimpleNamespace(response={})
        frappe.whitelist = lambda **kind: (setattr(self, 'kind', kind), lambda fn: fn)[1]
        frappe._ = lambda text: text
        frappe.log_error = lambda title=None, message=None: self.errors.append(title)
        frappe.get_roles = lambda user: self.roles.get(user, [])
        frappe.cache = types.SimpleNamespace(make_key=lambda key: key, expire=lambda key, seconds: None,
                                             incr=lambda key: counts.__setitem__(key, counts.get(key, 0) + 1) or counts[key])
        self.counts = counts

        def get_all(doctype, filters=None, fields=None, pluck=None, **_):
            if doctype == 'Employee':
                return self.staff.get(filters['user_id'], [])
            if doctype == 'Phone App Settings Version' and self.version is not None:
                return [types.SimpleNamespace(settings=json.dumps({'app': self.version, 'face': {}}))]
            return []
        frappe.get_all = get_all

        def get_value(doctype, name, fields, as_dict=False):
            if doctype == 'Windows Client':
                return self.client if name == MKEY else None
            # As MariaDB: any case finds the row.
            found = next((user for user in self.users if user.lower() == name.lower()), None)
            return {'name': found, 'enabled': self.users[found]} if found else None
        frappe.db = types.SimpleNamespace(
            get_value=get_value, get_singles_dict=lambda *a, **k: self.stored,
            exists=lambda doctype, filters: (doctype, filters['user'], filters['state']) in self.incidents)
        utils = types.ModuleType('frappe.utils')
        utils.now_datetime = lambda: datetime.datetime(2026, 12, 25, 9, 0)
        frappe.utils = utils
        limiter = types.ModuleType('frappe.rate_limiter')
        limiter.rate_limit = lambda **limit: (setattr(self, 'limit', limit), lambda fn: fn)[1]
        presence = types.ModuleType(f'{APP}.custom_hr.presence')
        presence.INCIDENT = 'Presence Incident'
        patch = mock.patch.dict(sys.modules, {'frappe': frappe, 'frappe.utils': utils, 'frappe.rate_limiter': limiter})
        patch.start()
        self.addCleanup(patch.stop)
        for name in ('private_network.support_viewers', 'private_network.client_renewal', 'custom_hr.access',
                     'custom_hr.app_settings', 'custom_hr.face_settings'):
            # Fresh on this fake site, and the package as it was afterwards: other tests in this process have their own.
            package, _, last = f'{APP}.{name}'.rpartition('.')
            kept = mock.patch.dict(vars(importlib.import_module(package)))
            kept.start()
            self.addCleanup(kept.stop)
            vars(sys.modules[package]).pop(last, None)
            sys.modules.pop(f'{APP}.{name}', None)
        self.module = importlib.import_module(f'{APP}.private_network.support_viewers')
        self.settings = importlib.import_module(f'{APP}.custom_hr.app_settings')
        sys.modules[presence.__name__] = presence
        self.asks_them = self.module._administrators   # their own rules have their own tests
        self.module._administrators = lambda: None
        attr = mock.patch.object(importlib.import_module(f'{APP}.custom_hr'), 'presence', presence, create=True)
        attr.start()
        self.addCleanup(attr.stop)

    def ask(self, viewer=BOSS, signature=None, **changed):
        fields = dict(machine_key=MKEY, name=NAME, viewer=viewer)
        text = '\n'.join(('wc-support-v1', ORIGIN, MKEY, NAME, str(viewer)))
        fields['signature'] = signature or KEY.sign(text.encode()).hex()
        self.frappe.local = types.SimpleNamespace(response={})   # a new request
        return self.module.may_view(**dict(fields, **changed))

    def allowed(self, viewer=BOSS):
        answer = self.ask(viewer)
        self.assertEqual((set(answer), answer['ok']), ({'ok', 'allowed'}, True))
        return answer['allowed']


class Who(Site):
    def test_only_a_person_on_the_owners_list(self):
        self.assertTrue(self.allowed())
        self.assertTrue(self.allowed('BOSS@Example.com'), 'the private network may write the name in another case')
        self.assertFalse(self.allowed(OTHER), 'an administrator who is not on the list')
        self.assertFalse(self.allowed('boss@example.co'))
        self.version['support_viewers'] = []
        self.assertFalse(self.allowed(), 'taken off: the very next question is a no')

    def test_only_the_listed_address_itself_names_a_person(self):
        """No other field of an account an administrator can write (a username, a full name) stands in for it."""
        source = (ROOT / APP / 'private_network/support_viewers.py').read_text(encoding='utf-8')
        self.assertNotIn('Social Login', source)
        self.assertNotIn('signin_name', source)
        self.assertFalse(self.allowed('boss'))

    def test_nobody_by_default(self):
        for version in (None, {}, {'support_viewers': []}, {'support_viewers': None}):
            self.version = version
            self.assertFalse(self.allowed(), version)
        self.assertEqual(self.settings.DEFAULTS['support_viewers'], [])

    def test_a_value_written_around_the_page_counts_for_nobody(self):
        self.stored = {'support_viewers': f'{BOSS}\n{OTHER}'}
        self.assertFalse(self.allowed(OTHER))
        self.version = {}
        self.assertFalse(self.allowed(), 'no version names anyone')

    def test_off_by_itself(self):
        cases = {'switched off': lambda: self.users.__setitem__(BOSS, 0), 'deleted': lambda: self.users.pop(BOSS),
                 'no longer an administrator': lambda: self.roles.__setitem__(BOSS, ['HR Manager']),
                 'left': lambda: self.staff.__setitem__(BOSS, ['Left']),
                 'suspended at work': lambda: self.staff.__setitem__(BOSS, ['Suspended', 'Left']),
                 'paused': lambda: self.incidents.append(('Presence Incident', BOSS, 'Suspended'))}
        for why, change in cases.items():
            with self.subTest(why):
                self.setUp()
                self.assertTrue(self.allowed())
                change()
                self.assertFalse(self.allowed())

    def test_who_still_counts(self):
        self.staff[BOSS] = ['Left', 'Active']   # came back under a new record
        self.incidents.append(('Presence Incident', BOSS, 'Lifted'))
        self.assertTrue(self.allowed())

    def test_never_the_built_in_accounts(self):
        self.version['support_viewers'] = ['Administrator', 'Guest']
        self.assertFalse(self.allowed('Administrator'))
        self.assertFalse(self.allowed('Guest'))

    def test_the_rules_on_administrators_are_asked(self):
        """P398: the emergency pause and the sealed record of who is an administrator."""
        rules = types.SimpleNamespace(paused=lambda user: user in self.held, is_admin=lambda user: user in self.sealed)
        self.held, self.sealed = [], [BOSS]
        with mock.patch.object(self.module, '_administrators', return_value=rules):
            self.assertTrue(self.allowed())
            self.held = [BOSS]
            self.assertFalse(self.allowed(), 'paused')
            self.held, self.sealed = [], []
            self.assertFalse(self.allowed(), 'holds the role, but the sealed record does not name them')

    def test_rules_on_administrators_that_do_not_load_allow_nobody(self):
        self.module._administrators = self.asks_them
        with mock.patch.object(self.module.importlib.util, 'find_spec', return_value=object()), \
                mock.patch.object(self.module.importlib, 'import_module', side_effect=ImportError):
            self.assertEqual(self.ask()['code'], 'not_available')
        with mock.patch.object(self.module.importlib.util, 'find_spec', return_value=None):
            self.assertTrue(self.allowed(), 'a build without them')


class Question(Site):
    def test_the_agreed_text(self):
        """The same vector as the node's test (integrations/desktop-client/node)."""
        self.assertEqual(self.module.message(ORIGIN, MKEY, NAME, BOSS).decode(), TEXT)
        self.assertEqual(self.ask(signature=KEY.sign(TEXT.encode()).hex()), {'ok': True, 'allowed': True})

    def test_open_to_the_pc_and_limited(self):
        self.assertEqual(self.kind, {'allow_guest': True, 'methods': ['POST']})
        self.assertEqual((self.limit['limit'], self.limit['ip_based']), (20000, True))

    def test_the_proof(self):
        good = KEY.sign(TEXT.encode()).hex()
        self.assertEqual(self.ask(OTHER, good)['code'], 'bad_proof', 'signed for another viewer')
        renewal = '\n'.join(('wc-renew-v1', ORIGIN, MKEY, NAME, BOSS)).encode()
        for wrong in ('', '00' * 64, good[:-2], good.upper(), 7, ['x'], KEY.sign(renewal).hex(),
                      KEY.sign(TEXT.replace('desk.', 'test.').encode()).hex()):
            self.assertEqual(self.module.may_view(MKEY, NAME, BOSS, wrong)['code'], 'bad_proof', wrong)
        self.assertEqual(self.counts, {}, 'a question without a proof uses up nobody\'s number')

    def test_only_an_approved_client(self):
        self.assertEqual(self.ask(machine_key='b' * 32)['code'], 'not_known')
        self.assertEqual(self.ask(name='wc-0123abce')['code'], 'not_known')
        for key in ('', None):
            self.client['renew_key'] = key
            self.assertEqual(self.ask()['code'], 'not_known')

    def test_what_cannot_be_read(self):
        for changed in ({'machine_key': None}, {'machine_key': 'A' * 32}, {'machine_key': ['a' * 32]}, {'machine_key': 'a' * 32 + '\n'},
                        {'name': 'tc-a1b2c3'}, {'name': 5}, {'viewer': ''}, {'viewer': None}, {'viewer': {'like': '%'}},
                        {'viewer': 'x' * 141}, {'viewer': BOSS + '\n'}, {'viewer': 'a\u202eb'}, {'viewer': 'a\u2028b'}):
            self.assertEqual(self.ask(**changed), {'ok': False, 'code': 'bad_request'}, changed)

    def test_too_many_from_one_pc(self):
        for _ in range(600):
            self.assertTrue(self.ask()['ok'])
        self.assertEqual(self.ask()['code'], 'too_many')

    def test_no_answer_is_never_a_yes(self):
        with mock.patch.object(self.module, 'may_view_now', side_effect=RuntimeError):
            self.assertEqual(self.ask()['code'], 'not_available')
        self.assertEqual(len(self.errors), 1)
        self.frappe.conf['host_name'] = 'http://desk.example.com'
        self.assertEqual(self.ask()['code'], 'not_available')


class TheSetting(Site):
    def test_the_owners_alone(self):
        setting = self.settings.BY_KEY['support_viewers']
        self.assertEqual((setting.label, setting.kind, setting.owner_only, setting.phone),
                         ('Who may view screens for support', 'users', True, False))
        for stored, before in (({'support_viewers': OTHER}, {}), ({}, {'support_viewers': [BOSS]})):
            with self.assertRaises(self.settings.SettingError) as refused:
                self.settings.validate(stored, before, owner=False)
            self.assertEqual(refused.exception.code, 'owner_only')
        self.assertEqual(self.settings.validate({'support_viewers': BOSS}, {}, owner=True)['support_viewers'], [BOSS])

    def test_only_administrators_are_put_on_it(self):
        with self.assertRaises(self.settings.SettingError) as refused:
            self.settings.viewers_problem([BOSS, OTHER], [BOSS], [BOSS])
        self.assertEqual(refused.exception.code, 'not_an_administrator')
        self.settings.viewers_problem([BOSS, OTHER], [OTHER], [BOSS])   # one already on it never stops the owner's save
        page = (ROOT / APP / 'custom_hr/doctype/phone_app_settings/phone_app_settings.py').read_text(encoding='utf-8')
        self.assertIn('app_settings.viewers_problem(viewers', page)

    def test_the_form_has_it(self):
        form = json.loads((ROOT / APP / 'custom_hr/doctype/phone_app_settings/phone_app_settings.json').read_text(encoding='utf-8'))
        field = next(f for f in form['fields'] if f['fieldname'] == 'support_viewers')
        self.assertEqual((field['label'], field['permlevel']), ('Who may view screens for support', 1))


if __name__ == '__main__':
    unittest.main()
