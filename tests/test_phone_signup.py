"""Phone sign-up (P82): the rules and the refusals with their codes, offline. Frappe and the sign-in service are faked
(an in-memory table store and a recorded API); the module's own code is imported for real.

What is checked: nobody learns from the answers whether a person has an account; the photo is deleted at the
identity check, a refusal and an expiry, and never logged; the project manager of the person's site confirms, never
the person; the admin is a second person; the invitation reaches only the install that asked, once; a replacement
phone records the old keys and the enrolment removes what the enrolment flow left; every setting has its range.
"""
import base64
import io
import json
import sys
import time
import types
import unittest
from datetime import datetime, timedelta
from pathlib import Path

# ---------- a small Frappe ----------
fake = types.ModuleType('frappe')
fake.conf = {}
fake.session = types.SimpleNamespace(user='Guest')
fake.local = types.SimpleNamespace(response={}, form_dict={}, request_ip='198.51.100.7')
fake.flags = types.SimpleNamespace(in_install=False, in_migrate=False, in_patch=False)
fake.whitelist = lambda **_: (lambda f: f)
fake._ = lambda s: s
for _name in ('ValidationError', 'AuthenticationError', 'PermissionError', 'DuplicateEntryError',
              'UniqueValidationError', 'DoesNotExistError', 'TimestampMismatchError', 'RateLimitExceededError'):
    setattr(fake, _name, type(_name, (Exception,), {}))
LOGGED = []


def throw(message, exc=None):
    raise (exc or fake.ValidationError)(message)


fake.throw = throw
fake.log_error = lambda *a, **k: LOGGED.append((a, k))
fake.clear_messages = lambda: None
NOW = [datetime(2026, 12, 2, 10, 0, 0)]
utils = types.ModuleType('frappe.utils')
utils.now_datetime = lambda: NOW[0]
utils.add_to_date = lambda value, hours=0, **_: value + timedelta(hours=hours)
utils.add_days = lambda value, days: value + timedelta(days=days)
utils.get_datetime = lambda value: value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
utils.cint = lambda value: int(value or 0) if str(value or '0').lstrip('-').isdigit() else (1 if value is True else 0)
utils.get_system_timezone = lambda: 'Asia/Kolkata'
utils.get_url = lambda path='': 'https://erp.example.com' + (path or '')
password = types.ModuleType('frappe.utils.password')
password.get_encryption_key = lambda: 'site-secret-key'
AUTH = {}
password.remove_encrypted_password = lambda doctype, name, field: AUTH.pop((doctype, name, field), None)
utils.password = password
fake.utils = utils
model = types.ModuleType('frappe.model')
document = types.ModuleType('frappe.model.document')
document.Document = object
sys.modules.update({'frappe': fake, 'frappe.utils': utils, 'frappe.utils.password': password, 'frappe.model': model,
                    'frappe.model.document': document})


class Cache:
    def __init__(self):
        self.store = {}

    def make_key(self, key):
        return key

    def get_value(self, key):
        return self.store.get(key)

    def set_value(self, key, value, expires_in_sec=None):
        self.store[key] = value

    def get(self, key):
        return self.store.get(key)

    def pipeline(self):
        cache, ops = self, []

        class Pipe:
            def incrby(self, name, n):
                ops.append(name)

            def expire(self, name, seconds):
                pass

            def execute(self):
                name = ops[0]
                cache.store[name] = int(cache.store.get(name) or 0) + 1
                return [cache.store[name]]
        return Pipe()


TABLES = {}
ROLES = {}


def _match(row, filters):
    for key, want in (filters or {}).items():
        have = row.get(key)
        if isinstance(want, (list, tuple)):
            op, value = want[0], want[1]
            if op == 'in' and have not in value:
                return False
            if op == '!=' and have == value:
                return False
            if op == 'like' and str(value).strip('%') not in str(have or ''):
                return False
            if op == 'is' and (value == 'set') != bool(have):
                return False
            if op == '>=' and (have is None or have < value):
                return False
        elif have != want:
            return False
    return True


class DB:
    def rows(self, doctype, filters):
        if isinstance(filters, str):
            row = TABLES.get(doctype, {}).get(filters)
            return [row] if row else []
        return [r for r in TABLES.get(doctype, {}).values() if _match(r, filters)]

    def get_value(self, doctype, filters, fields='name', as_dict=False, **_):
        rows = self.rows(doctype, filters)
        if not rows:
            return None
        row = rows[0]
        if isinstance(fields, (list, tuple)):
            out = types.SimpleNamespace(**{f: row.get(f) for f in fields})
            out.get = lambda k, d=None, _o=out: getattr(_o, k, d)
            return out
        return row.get(fields)

    def exists(self, doctype, filters=None):
        if doctype == 'DocType':
            return filters in TABLES or filters in ('Phone Sign-up Settings',)
        rows = self.rows(doctype, filters)
        return rows[0]['name'] if rows else None

    def set_value(self, doctype, name, field, value=None, update_modified=True):
        values = field if isinstance(field, dict) else {field: value}
        TABLES[doctype][name].update(values)

    def get_single_value(self, doctype, key):
        return TABLES.get(doctype, {}).get(doctype, {}).get(key)

    def savepoint(self, name):
        pass

    def rollback(self, save_point=None):
        pass

    def commit(self):
        COMMITS.append(1)


COMMITS = []
fake.db = DB()
fake.cache = Cache()


def get_all(doctype, filters=None, pluck=None, fields=None, **_):
    rows = fake.db.rows(doctype, filters)
    if pluck:
        return [r.get(pluck) for r in rows]
    return [types.SimpleNamespace(**r, get=r.get) if False else dict(r) for r in rows]


fake.get_all = get_all
fake.get_roles = lambda user: list(ROLES.get(user, []))
COUNTER = [0]


class Doc:
    def __init__(self, data):
        object.__setattr__(self, '_d', dict(data))
        object.__setattr__(self, 'flags', types.SimpleNamespace(get=lambda k, d=None: None))

    def __getattr__(self, key):
        return self._d.get(key)

    def __setattr__(self, key, value):
        self._d[key] = value

    def get(self, key, default=None):
        return self._d.get(key, default)

    def set(self, key, value):
        self._d[key] = value

    @property
    def doctype(self):
        return self._d['doctype']

    @property
    def name(self):
        return self._d.get('name')

    def _store(self):
        data = dict(self._d)
        if data.get('invitation') and data['invitation'] != '*****':
            AUTH[(data['doctype'], data['name'], 'invitation')] = data['invitation']
            data['invitation'] = '*****'
            self._d['invitation'] = '*****'
        TABLES.setdefault(data['doctype'], {})[data['name']] = data

    def insert(self, ignore_permissions=False):
        COUNTER[0] += 1
        if self.doctype == 'File':
            self._d['name'] = f'FILE-{COUNTER[0]}'
            self._d['file_url'] = '/private/files/' + self._d['file_name']
        else:
            self._d['name'] = f'PSU-2026-{COUNTER[0]:05d}'
            if self.doctype == 'Phone Sign-up Request':
                assert getattr(self.flags, 'signup_service', False), 'inserted around the service'
                for row in TABLES.get(self.doctype, {}).values():
                    assert row.get('signup_hash') != self._d.get('signup_hash'), 'signup_hash is unique'
        self._d['modified'] = NOW[0] + timedelta(microseconds=COUNTER[0])
        self._store()
        return self

    def save(self, ignore_permissions=False):
        assert getattr(self.flags, 'signup_service', False), 'saved around the service'
        stored = TABLES[self.doctype][self.name]
        assert stored['modified'] == self._d['modified'], 'saved from an old copy'
        COUNTER[0] += 1
        self._d['modified'] = NOW[0] + timedelta(microseconds=COUNTER[0])
        self._store()

    def delete(self, ignore_permissions=False):
        TABLES[self.doctype].pop(self.name)

    def reload(self):
        self._d.update(TABLES[self.doctype][self.name])

    def get_password(self, field, raise_exception=True):
        value = AUTH.get((self.doctype, self.name, field))
        if value is None and raise_exception:
            raise fake.ValidationError('no password')
        return value

    def get_content(self):
        return self._d['content']


def get_doc(arg, name=None, for_update=False):
    if isinstance(arg, dict):
        return Doc(arg)
    if name not in TABLES.get(arg, {}):
        raise fake.DoesNotExistError(name)
    return Doc(TABLES[arg][name])


fake.get_doc = get_doc
fake.get_request_header = lambda name: HEADERS.get(name)
HEADERS = {}
SENT = []
fake.sendmail = lambda recipients=None, subject=None, message=None, **_: SENT.append((tuple(recipients), subject))
fake.get_site_path = lambda *parts: '/nonexistent/' + '/'.join(parts)
fake.db.get_singles_dict = lambda doctype, cast=False: dict(SINGLES)
SINGLES = {}

from erpnext_drive_integrations.phone_app import mobile_signup, signup  # noqa: E402
from erpnext_drive_integrations.phone_app import signup_authentik as authentik  # noqa: E402
from erpnext_drive_integrations.phone_app import signup_rules as rules  # noqa: E402

AAGUID = '6e3c0f7a-1b2c-4d5e-8f90-a1b2c3d4e5f6'
OTHER_AAGUID = 'fbfc3007-154e-4ecc-8c0b-6e020557d7bd'   # Apple Passwords (an Apple-group key)


def photo_data(size=(200, 240)):
    from PIL import Image
    out = io.BytesIO()
    Image.new('RGB', size, (120, 90, 60)).save(out, format='JPEG')
    return 'data:image/jpeg;base64,' + base64.b64encode(out.getvalue()).decode()


PHOTO = photo_data()


class FakeService:
    """The sign-in service: flows, invitations, users and keys, with every call recorded."""

    def __init__(self):
        self.calls, self.invitations, self.users, self.keys = [], {}, {}, []
        self.fail, self.made = None, 0

    def send(self, method, url, headers, body, timeout):
        assert headers['Authorization'] == 'Bearer ' + TOKEN
        path = url.split('/api/v3/', 1)[1]
        self.calls.append((method, path))
        if self.fail and self.fail in path:
            return 500, b''
        data = json.loads(body) if body else None
        if path.startswith('flows/instances/'):
            return 200, json.dumps({'results': [{'pk': 'flow-pk', 'slug': rules.ENROLMENT_FLOW}]}).encode()
        if path == 'stages/invitation/invitations/' and method == 'POST':
            self.made += 1
            pk = f'inv-{self.made:04d}-0000-0000-0000-000000000000'
            self.invitations[pk] = data
            return 201, json.dumps({'pk': pk}).encode()
        if path.startswith('stages/invitation/invitations/?') and method == 'GET':
            name = path.split('name=')[1].split('&')[0]
            return 200, json.dumps({'results': [dict(v, pk=k) for k, v in self.invitations.items()
                                                if v['name'] == name]}).encode()
        if path.startswith('stages/invitation/invitations/') and method == 'DELETE':
            pk = path.split('/')[3]
            return (204 if self.invitations.pop(pk, None) else 404), b''
        if path.startswith('core/users/?'):
            name = path.split('username=')[1].split('&')[0].replace('%40', '@')
            user = self.users.get(name)
            return 200, json.dumps({'results': [user] if user else []}).encode()
        if path.startswith('core/users/') and method == 'GET':
            pk = path.split('/')[2]
            user = next((u for u in self.users.values() if str(u['pk']) == pk), None)
            if not user:
                return 404, b''
            accepted = {k['pk']: {'signed': True} for k in self.keys if k.get('accepted') and str(k['user']['pk']) == pk}
            return 200, json.dumps(dict(user, attributes={'app_keys': accepted})).encode()
        if path.startswith('authenticators/admin/all/') and method == 'GET':
            pk = path.split('user=')[1].split('&')[0]
            return 200, json.dumps([{'pk': k['pk'], 'type': 'authentik_stages_authenticator_webauthn.WebAuthnDevice'}
                                    for k in self.keys if str(k['user']['pk']) == pk]).encode()
        if path.startswith('authenticators/admin/webauthn/') and method == 'GET':
            pk = path.split('/')[3]
            key = next((k for k in self.keys if str(k['pk']) == pk), None)
            return (200, json.dumps(key).encode()) if key else (404, b'')
        if path.startswith('authenticators/admin/webauthn/') and method == 'DELETE':
            pk = path.split('/')[3]
            before = len(self.keys)
            self.keys = [k for k in self.keys if str(k['pk']) != pk]
            return (204 if len(self.keys) < before else 404), b''
        return 404, b''

    def key(self, pk, user_pk, aaguid=AAGUID, accepted=True):
        self.keys.append({'pk': pk, 'user': {'pk': user_pk}, 'aaguid': aaguid, 'accepted': accepted})


TOKEN = 'token-for-tests-0123456789abcdef'
SERVICE = [None]
_Client = authentik.Client
authentik.Client = lambda url, token, send=None, timeout=15: _Client(url, token, send=SERVICE[0].send)
TOLD, SETTLED = [], []
signup.tell = lambda users, doc: TOLD.append((sorted(users), doc.name, doc.state))
signup.settle = lambda doc: SETTLED.append((doc.name, doc.state))
signup._alerts = lambda: None
signup.MIN_ANSWER_SECONDS = 0  # the padding has its own test


def reset():
    TABLES.clear()
    ROLES.clear()
    AUTH.clear()
    TOLD.clear()
    SETTLED.clear()
    LOGGED.clear()
    HEADERS.clear()
    SENT.clear()
    SINGLES.clear()
    fake.cache.store.clear()
    fake.conf.clear()
    fake.conf['cloud_signup_authentik'] = {'url': 'https://sso.example.com', 'token': TOKEN,
                                          'erp_mobile_aaguid': AAGUID}
    fake.local.response = {}
    fake.local.form_dict = {}
    fake.local.request_ip = '198.51.100.7'
    fake.session.user = 'Guest'
    NOW[0] = datetime(2026, 12, 2, 10, 0, 0)
    SERVICE[0] = FakeService()
    SERVICE[0].users = {'ravi@example.com': {'pk': 7, 'username': 'ravi@example.com', 'is_active': True},
                        'asha@example.com': {'pk': 8, 'username': 'asha@example.com', 'is_active': True}}
    TABLES['DocType'] = {}
    TABLES['Phone Sign-up Request'] = {}
    TABLES['File'] = {}

    def user(name, roles=(), mobile=None, enabled=1):
        TABLES.setdefault('User', {})[name] = {'name': name, 'email': name, 'enabled': enabled,
                                               'user_type': 'System User', 'mobile_no': mobile}
        ROLES[name] = list(roles)
        for role in roles:
            TABLES.setdefault('Has Role', {})[f'{name}-{role}'] = {'name': f'{name}-{role}', 'parent': name,
                                                                   'role': role, 'parenttype': 'User'}
    user('ravi@example.com', mobile='+91 98765 43210')
    user('pm@example.com', roles=['Field Attendance Approver'])
    user('admin@example.com', roles=['System Manager'])
    user('admin2@example.com', roles=['System Manager'])
    user('hrhead@example.com', roles=['HR Manager'])
    user('sup@example.com', roles=['Field Supervisor'])
    TABLES['Employee'] = {
        'EMP-1': {'name': 'EMP-1', 'user_id': 'ravi@example.com', 'status': 'Active', 'company_email': None,
                  'cell_number': '9876543210', 'employee_name': 'Ravi'},
        'EMP-2': {'name': 'EMP-2', 'user_id': None, 'status': 'Active', 'company_email': 'asha@example.com',
                  'cell_number': '91234 56789', 'employee_name': 'Asha'},
        'EMP-PM': {'name': 'EMP-PM', 'user_id': 'pm@example.com', 'status': 'Active', 'cell_number': '9000000001'},
    }
    TABLES['Field Site'] = {'SITE-1': {'name': 'SITE-1', 'enabled': 1}}
    TABLES['Field Site Member'] = {
        'm1': {'name': 'm1', 'parent': 'SITE-1', 'parenttype': 'Field Site', 'user': 'pm@example.com',
               'team_role': 'Approver', 'enabled': 1},
        'm2': {'name': 'm2', 'parent': 'SITE-1', 'parenttype': 'Field Site', 'user': 'sup@example.com',
               'team_role': 'Supervisor', 'enabled': 1}}
    TABLES['Field Worker Assignment'] = {'a1': {'name': 'a1', 'employee': 'EMP-1', 'site': 'SITE-1'},
                                         'a2': {'name': 'a2', 'employee': 'EMP-2', 'site': 'SITE-1'}}


INSTALL = 'install-' + 'a' * 40
OTHER_INSTALL = 'install-' + 'b' * 40


def ask(email='ravi@example.com', mobile='9876543210', install=INSTALL, request_id=None, **more):
    fake.session.user = 'Guest'
    fake.local.form_dict = {'photo': more.get('photo', PHOTO)}
    args = dict(email=email, mobile=mobile, first_name='Ravi', surname='Kumar', photo=PHOTO, install_id=install,
                confirmation_version='1', request_id=request_id or ('req-' + str(time.time_ns()) + 'x' * 8))
    args.update(more)
    return mobile_signup.request(**args)


def code_of(call):
    fake.local.response = {}
    try:
        call()
    except Exception as error:  # noqa: BLE001
        return fake.local.response.get('code'), type(error).__name__
    return None, None


def only_request():
    rows = list(TABLES['Phone Sign-up Request'].values())
    assert len(rows) == 1, rows
    return rows[0]


def as_user(user):
    fake.session.user = user
    fake.local.response = {}


def version(name):
    return rules.stamp(TABLES['Phone Sign-up Request'][name]['modified'])


class Rules(unittest.TestCase):
    def test_every_setting_has_a_default_in_range_and_out_of_range_is_refused(self):
        for spec in rules.SETTINGS:
            self.assertEqual(rules.checked_setting(spec['key'], None), spec['default'])
            self.assertTrue(spec['low'] <= spec['default'] <= spec['high'])
            for wrong in (spec['low'] - 1, spec['high'] + 1, 'abc', True, 1.5):
                with self.assertRaises(ValueError, msg=(spec['key'], wrong)):
                    rules.checked_setting(spec['key'], wrong)
        self.assertEqual(rules.settings_from({'request_expiry_hours': 9999})['request_expiry_hours'], 72)

    def test_what_the_app_sends_is_checked_with_a_code(self):
        cases = ((rules.email, 'not-an-address', 'email_invalid'), (rules.mobile, '12345', 'mobile_invalid'),
                 (lambda v: rules.name(v, True), '', 'name_invalid'),
                 (lambda v: rules.name(v, True), 'R2D2', 'name_invalid'),
                 (lambda v: rules.name(v, True), '\u093e\u0930', 'name_invalid'),      # starts with a vowel sign
                 (lambda v: rules.name(v, True), 'Ravi \u093e', 'name_invalid'),        # a sign on a space
                 (lambda v: rules.name(v, True), 'Ravi\u200b Kumar', 'name_invalid'),   # a zero-width space
                 (lambda v: rules.name(v, True), 'Ravi\u200d', 'name_invalid'),         # ends with a joiner
                 (lambda v: rules.name(v, True), 'Ra\u202evi', 'name_invalid'),         # a direction override
                 (rules.install_id, 'short', 'install_id_invalid'), (rules.confirmation, '', 'confirmation_needed'),
                 (rules.reason, '  ', 'reason_needed'), (rules.id_document, 'Library card', 'id_document_needed'))
        for check, value, code in cases:
            with self.assertRaises(rules.SignupError) as caught:
                check(value)
            self.assertEqual(caught.exception.code, code)
        self.assertEqual(rules.email(' Ravi@Example.com '), 'ravi@example.com')
        self.assertEqual(rules.mobile('+91 98765-43210'), '919876543210')
        self.assertEqual(rules.name('  Mary  Ann ', True), 'Mary Ann')
        # Owner, 6 December 2026: internal communication is English only, so a staff name is in English letters.
        for written in ("D'Souza-Rao Jr.", 'Ravi Kumar', 'A'):
            self.assertEqual(rules.name(written, True), written, ascii(written))
        for written in ('\u0930\u0935\u093f \u0915\u0941\u092e\u093e\u0930',      # Devanagari
                        '\u0c30\u0c35\u0c3f \u0c15\u0c41\u0c2e\u0c3e\u0c30\u0c4d',      # Telugu
                        'Jos\u00e9', '\u0420\u0430\u0432\u0438'):                    # an accent, Cyrillic
            with self.assertRaises(rules.SignupError, msg=ascii(written)):
                rules.name(written, True)
        self.assertEqual(len(rules.name('Ab' * 30, True)), 60)
        with self.assertRaises(rules.SignupError):
            rules.name('Ab' * 30 + 'c', True)
        self.assertEqual(rules.name(None, False), '')
        self.assertTrue(rules.same_mobile('+919876543210', '98765 43210'))
        self.assertFalse(rules.same_mobile('9876543211', '9876543210'))

    def test_a_signup_id_is_bound_to_its_install_and_cannot_be_changed(self):
        install = rules.install_hash(INSTALL)
        signup_id = rules.make_signup_id('k', install, 2_000_000_000)
        self.assertRegex(signup_id, r'^[A-Za-z0-9_-]{48}$')
        self.assertEqual(rules.read_signup_id('k', signup_id, install), 2_000_000_000)
        self.assertIsNone(rules.read_signup_id('k', signup_id, rules.install_hash(OTHER_INSTALL)))
        self.assertIsNone(rules.read_signup_id('other-key', signup_id, install))
        changed = signup_id[:-2] + ('AA' if signup_id[-2:] != 'AA' else 'BB')
        self.assertIsNone(rules.read_signup_id('k', changed, install))
        self.assertIsNone(rules.read_signup_id('k', 'x' * 48, install))
        self.assertIsNone(rules.read_signup_id('k', None, install))

    def test_the_check_code_is_kept_only_as_a_keyed_hash(self):
        code = rules.check_code('k', 'some-id')
        self.assertRegex(code, r'^\d{6}$')
        kept = rules.code_digest('k', code)
        self.assertNotIn(code, kept)
        self.assertTrue(rules.same_code('k', code, kept))
        self.assertTrue(rules.same_code('k', code[:3] + ' ' + code[3:], kept))
        self.assertFalse(rules.same_code('k', '000000' if code != '000000' else '111111', kept))
        self.assertFalse(rules.same_code('other', code, kept))

    def test_one_person_or_nobody(self):
        ravi = {'key': 'user:r', 'user': 'r', 'employee': 'E1'}
        self.assertEqual(rules.match([ravi, dict(ravi, user=None)])['employee'], 'E1')
        self.assertIsNone(rules.match([ravi, {'key': 'employee:E2', 'user': None, 'employee': 'E2'}]))
        self.assertIsNone(rules.match([]))

    def test_who_decides(self):
        self.assertEqual(rules.identity_checkers(['pm', 'ravi'], ['hr'], {'ravi'}), (['pm'], 'project_manager'))
        self.assertEqual(rules.identity_checkers(['ravi'], ['hr', 'ravi'], {'ravi'}), (['hr'], 'hr_head'))
        self.assertEqual(rules.may_approve('a', False, {'r'}, 'pm')[1], 'not_allowed')
        self.assertEqual(rules.may_approve('r', True, {'r'}, 'pm')[1], 'own_request')
        self.assertEqual(rules.may_approve('a', True, {'r'}, 'a')[1], 'second_approver_needed')
        self.assertEqual(rules.may_approve('a', True, {'r'}, 'pm', 'E9', 'E9')[1], 'own_request')
        self.assertIsNone(rules.may_approve('a', True, {'r'}, 'pm'))

    def test_keys_of_the_app_only_and_a_key_without_its_maker_stops(self):
        rows = [{'pk': 1, 'aaguid': AAGUID}, {'pk': 2, 'aaguid': OTHER_AAGUID},
                {'pk': 4, 'device_type': {'aaguid': AAGUID.upper()}}]
        self.assertEqual(rules.mobile_keys(rows, AAGUID), ['1', '4'])
        with self.assertRaises(rules.SignupError) as caught:
            rules.mobile_keys([{'pk': 5}], AAGUID)
        self.assertEqual(caught.exception.code, 'signin_service_error')
        self.assertEqual(rules.new_keys(['1', '9'], ['1']), ['9'])
        self.assertEqual(rules.new_keys(['1', '9', '10'], ['1'], {'10'}), ['10'], 'only keys the rule accepted')

    def test_the_invitation_carries_the_fixed_interface(self):
        self.assertEqual(rules.fixed_data('ravi@example.com', 'ravi@example.com', 'PSU-2026-00001'),
                         {'username': 'ravi@example.com', 'email': 'ravi@example.com',
                          'erp_signup_request': 'PSU-2026-00001'})
        self.assertEqual(rules.invitation_link('https://sso.example.com/', 'abc'),
                         'https://sso.example.com/if/flow/erp-mobile-enrollment/?itoken=abc')
        self.assertRegex(rules.invitation_name('PSU-2026-00001', 'ab12cd'), r'^[a-z0-9_-]+$')


class Request(unittest.TestCase):
    def setUp(self):
        reset()

    def test_a_known_and_an_unknown_person_get_the_same_answer(self):
        known = ask()
        unknown = ask(email='nobody@example.com', mobile='9000000999')
        self.assertEqual(set(known), set(unknown))
        self.assertEqual(known['state'], unknown['state'])
        self.assertEqual(len(known['signup_id']), len(unknown['signup_id']))
        self.assertEqual(known['expires_at'], unknown['expires_at'])
        self.assertEqual(len(TABLES['Phone Sign-up Request']), 1, 'only the known person has a request')
        # The status calls answer alike too, and for both after the expiry.
        for answer in (known, unknown):
            now = mobile_signup.status(signup_id=answer['signup_id'], install_id=INSTALL)
            self.assertEqual((now['state'], now['check_code']), ('pending_identity', answer['check_code']))
        self.assertEqual(set(mobile_signup.status(signup_id=known['signup_id'], install_id=INSTALL)),
                         set(mobile_signup.status(signup_id=unknown['signup_id'], install_id=INSTALL)))

    def test_every_accepted_request_takes_the_same_minimum_time(self):
        slept = []
        _sleep, signup.time.sleep = signup.time.sleep, slept.append
        signup.MIN_ANSWER_SECONDS = 1.5
        try:
            ask()
            ask(email='nobody@example.com', mobile='9000000999')
        finally:
            signup.time.sleep, signup.MIN_ANSWER_SECONDS = _sleep, 0
        self.assertEqual(len(slept), 2)
        self.assertTrue(all(0 < s <= 1.5 for s in slept), slept)

    def test_ambiguous_or_disabled_people_are_answered_alike_and_get_nothing(self):
        TABLES['User']['ravi@example.com']['enabled'] = 0
        ask()
        TABLES['User']['ravi@example.com']['enabled'] = 1
        ask(email='asha@example.com', mobile='9876543210')  # mail of one person, number of another
        self.assertEqual(TABLES['Phone Sign-up Request'], {})

    def test_a_person_found_by_mobile_alone_gets_the_mail_address_on_record_later(self):
        ask(email='typo@example.com', mobile='+91 91234 56789')
        row = only_request()
        self.assertEqual((row['employee'], row['user']), ('EMP-2', None))
        self.assertEqual(TOLD, [(['pm@example.com'], row['name'], rules.PENDING)])

    def test_the_photo_is_kept_privately_without_metadata_and_never_in_the_arguments(self):
        ask()
        row = only_request()
        files = list(TABLES['File'].values())
        self.assertEqual(len(files), 1)
        self.assertEqual(files[0]['is_private'], 1)
        self.assertNotIn('ravi', files[0]['file_name'].lower())
        self.assertTrue(row['photo'].startswith('/private/files/signup-'))
        self.assertNotIn('photo', fake.local.form_dict, 'taken out before anything can log it')
        self.assertNotIn('check_code', row)
        self.assertNotIn(PHOTO[:40], json.dumps(row, default=str))

    def test_refusals_carry_codes(self):
        cases = {'install_id_invalid': dict(install='short'), 'email_invalid': dict(email='x'),
                 'mobile_invalid': dict(mobile='12'), 'name_invalid': dict(first_name=''),
                 'confirmation_needed': dict(confirmation_version=''), 'photo_invalid': dict(photo='data:text/plain;base64,AA'),
                 'request_id_invalid': dict(request_id='bad id!')}
        for code, change in cases.items():
            reset()
            self.assertEqual(code_of(lambda: ask(**change))[0], code, change)
        reset()
        self.assertEqual(code_of(lambda: mobile_signup.request(
            email='ravi@example.com', mobile='9876543210', first_name='Ravi', photo=PHOTO, install_id=INSTALL,
            confirmation_version='1'))[0], 'request_id_needed')
        fake.conf['cloud_features'] = {'phone_app': False}
        self.assertEqual(code_of(lambda: ask()), ('not_available', 'PermissionError'))

    def test_a_resend_gets_the_first_answer_and_other_content_is_refused(self):
        first = ask(request_id='same-request-id-0001')
        again = ask(request_id='same-request-id-0001')
        self.assertEqual(again['signup_id'], first['signup_id'])
        self.assertTrue(again['repeated'])
        self.assertEqual(len(TABLES['Phone Sign-up Request']), 1)
        self.assertEqual(code_of(lambda: ask(request_id='same-request-id-0001', first_name='Other'))[0],
                         'request_id_mismatch')
        # An unknown person's resend is answered the same way.
        one = ask(email='nobody@example.com', mobile='9000000999', request_id='same-request-id-0002')
        self.assertEqual(ask(email='nobody@example.com', mobile='9000000999',
                             request_id='same-request-id-0002')['signup_id'], one['signup_id'])

    def test_rate_limits(self):
        for _ in range(5):
            ask()
        self.assertEqual(code_of(lambda: ask())[0], 'rate_limited', 'per install and day')
        self.assertEqual(len(TABLES['Phone Sign-up Request']), 3, 'three per person a day; the rest answered alike')
        reset()
        for n in range(20):
            ask(install=f'install-{n:02d}' + 'c' * 40, email='nobody@example.com', mobile='9000000999')
        self.assertEqual(code_of(lambda: ask(install='install-99' + 'c' * 40))[0], 'rate_limited', 'per address')
        reset()
        answer = ask()
        for _ in range(360):
            mobile_signup.status(signup_id=answer['signup_id'], install_id=INSTALL)
        self.assertEqual(code_of(lambda: mobile_signup.status(signup_id=answer['signup_id'], install_id=INSTALL))[0],
                         'rate_limited')

    def test_only_the_open_calls_and_the_invitation_page_pass_the_sign_in_gateway(self):
        import yaml
        root = Path(__file__).resolve().parents[1]
        http = yaml.safe_load((root / 'deployment/config/proxy/cloud-native-clients.yaml').read_text())['http']
        mine = {n: r for n, r in http['routers'].items() if 'signup' in n}
        self.assertEqual(sorted(mine), ['cloud-native-signup-invite', 'cloud-native-signup-rekey-cue',
                                        'cloud-native-signup-rekey-face', 'cloud-native-signup-rekey-request',
                                        'cloud-native-signup-request', 'cloud-native-signup-status'])
        call = '/api/method/erpnext_drive_integrations.phone_app.mobile_signup.'
        expect = {'cloud-native-signup-request': (call + 'request', 'POST'),
                  'cloud-native-signup-status': (call + 'status', 'POST'),
                  'cloud-native-signup-rekey-request': (call + 'rekey_request', 'POST'),
                  'cloud-native-signup-rekey-cue': (call + 'rekey_cue', 'POST'),
                  'cloud-native-signup-rekey-face': (call + 'rekey_face', 'POST'),
                  'cloud-native-signup-invite': (rules.INVITE_PATH, 'GET')}
        source = (root / 'erpnext_drive_integrations/phone_app/mobile_signup.py').read_text(encoding='utf-8')
        self.assertEqual(source.count('allow_guest=True'), 5, 'every open call has its route, and no other is open')
        for name, (path, method) in expect.items():
            rule = ' '.join(mine[name]['rule'].split())
            self.assertIn(f'Path(`{path}`)', rule)
            self.assertIn(f'Method(`{method}`)', rule)
            self.assertNotIn('PathPrefix', rule)
            self.assertEqual(mine[name]['middlewares'], ['cloud-native-clean-headers'])
        hooks = (root / 'erpnext_drive_integrations/phone_app/hooks.py').read_text(encoding='utf-8')
        self.assertIn("{'from_route': '/erp-mobile-invite', 'to_route': 'erp_mobile_invite'}", hooks,
                      'Frappe serves the www file under this address only through a route rule')
        page = (root / 'erpnext_drive_integrations/www/erp_mobile_invite.html').read_text(encoding='utf-8')
        self.assertIn("history.replaceState(null,'',location.pathname)", page, 'the token is dropped from the bar')

    def test_status_of_another_install_or_a_changed_id_is_not_found(self):
        answer = ask()
        self.assertEqual(code_of(lambda: mobile_signup.status(signup_id=answer['signup_id'],
                                                              install_id=OTHER_INSTALL))[0], 'not_found')
        self.assertEqual(code_of(lambda: mobile_signup.status(signup_id='A' * 48, install_id=INSTALL))[0], 'not_found')
        self.assertEqual(code_of(lambda: mobile_signup.status(signup_id=answer['signup_id'], install_id='x'))[0],
                         'install_id_invalid')


class Decisions(unittest.TestCase):
    def setUp(self):
        reset()
        self.answer = ask()
        self.name = only_request()['name']

    def confirm(self, user='pm@example.com', code=None, **more):
        as_user(user)
        args = dict(check_code=code or self.answer['check_code'], id_document='Aadhaar', phone_list_seen=1,
                    version=version(self.name))
        args.update(more)
        return signup.confirm_identity(self.name, **args)

    def approve(self, user='admin@example.com'):
        as_user(user)
        return signup.approve(self.name, version(self.name))

    def status(self, install=INSTALL):
        fake.session.user = 'Guest'
        return mobile_signup.status(signup_id=self.answer['signup_id'], install_id=install)

    def test_p1_one_more_fetch_by_the_same_install_within_the_window_logged(self):
        self.confirm()
        self.approve()
        first = self.status()['invitation_url']
        self.assertEqual(code_of(lambda: self.status(OTHER_INSTALL))[0], 'not_found', 'never another install')
        NOW[0] += timedelta(minutes=10)
        self.assertEqual(self.status()['invitation_url'], first, 'within 10 minutes: the same link again')
        row = TABLES['Phone Sign-up Request'][self.name]
        self.assertTrue(row['link_refetched_at'])
        self.assertNotIn('inv-', json.dumps(row, default=str), 'the token is still never stored')
        notes = [c['content'] for c in TABLES.get('Comment', {}).values() if c.get('reference_name') == self.name]
        self.assertEqual(len(notes), 2, 'both fetches are logged on the request')
        self.assertNotIn('inv-', ' '.join(notes), 'the log holds no link')
        self.assertNotIn('invitation_url', self.status(), 'once only')

    def test_p1_no_fetch_after_the_window_or_once_the_invitation_was_used(self):
        self.confirm()
        self.approve()
        self.status()
        NOW[0] += timedelta(minutes=10, seconds=1)
        self.assertNotIn('invitation_url', self.status(), 'after 10 minutes: none')
        reset()
        self.answer = ask()
        self.name = only_request()['name']
        self.confirm()
        self.approve()
        self.status()
        SERVICE[0].invitations.clear()  # used: the sign-in service removes a single-use invitation
        self.assertNotIn('invitation_url', self.status(), 'used or gone: nothing to hand again')
        self.assertFalse(TABLES['Phone Sign-up Request'][self.name].get('link_refetched_at'))

    def test_p1_the_window_is_a_setting_with_a_range_owner_only(self):
        spec = rules.SETTING['link_refetch_minutes']
        self.assertEqual((spec['default'], spec['low'], spec['high'], spec.get('owner_only')), (10, 1, 30, True))
        self.assertTrue(rules.may_fetch_again(NOW[0], None, NOW[0] + timedelta(minutes=10), 10))
        self.assertFalse(rules.may_fetch_again(NOW[0], None, NOW[0] + timedelta(minutes=11), 10))
        self.assertFalse(rules.may_fetch_again(NOW[0], NOW[0], NOW[0], 10), 'only once')
        self.assertFalse(rules.may_fetch_again(None, None, NOW[0], 10))

    def test_the_whole_way_first_phone(self):
        as_user('pm@example.com')
        listed = signup.pending()['items']
        self.assertEqual([i['name'] for i in listed], [self.name])
        self.assertEqual(listed[0]['actions'], ['confirm_identity', 'refuse'])
        self.assertTrue(signup.detail(self.name)['photo'].startswith('data:image/jpeg;base64,'))
        self.assertEqual(self.confirm()['state'], rules.CONFIRMED)
        row = TABLES['Phone Sign-up Request'][self.name]
        self.assertEqual((row['identity_by'], row['id_document'], row['phone_list_seen']),
                         ('pm@example.com', 'Aadhaar', 1))
        self.assertEqual(TABLES['File'], {}, 'the photo is gone after the identity check')
        self.assertIsNone(row['photo'])
        self.assertIn((['admin2@example.com', 'admin@example.com'], self.name, rules.CONFIRMED), TOLD)
        self.assertEqual(self.status()['state'], 'identity_confirmed')
        approved = self.approve()
        self.assertEqual((approved['state'], approved['kind'], approved['account']),
                         (rules.APPROVED, rules.FIRST, 'ravi@example.com'))
        self.assertEqual(SERVICE[0].invitations, {}, 'no invitation exists until the app asks for it')
        self.assertIn((('ravi@example.com',), 'A phone was approved for your account'), SENT)
        # Another install learns nothing and makes nothing.
        self.assertEqual(code_of(lambda: self.status(OTHER_INSTALL))[0], 'not_found')
        self.assertEqual(SERVICE[0].invitations, {})
        first = self.status()
        invitation = list(SERVICE[0].invitations.values())[0]
        self.assertEqual(invitation['fixed_data'], {'username': 'ravi@example.com', 'email': 'ravi@example.com',
                                                    'erp_signup_request': self.name})
        self.assertTrue(invitation['single_use'])
        self.assertEqual(invitation['flow'], 'flow-pk')
        self.assertNotIn('inv-', json.dumps(TABLES['Phone Sign-up Request'][self.name], default=str),
                         'the link\'s token is never stored, so nobody can read it from the ERP')
        self.assertEqual(first['state'], 'approved')
        # A verified App Link on the ERP host; the token only in the fragment (#225 L9).
        self.assertRegex(first['invitation_url'],
                         r'^https://erp\.example\.com/erp-mobile-invite#itoken=inv-[0-9a-f-]+&flow=erp-mobile-enrollment$')
        again = self.status()
        self.assertEqual(again['invitation_url'], first['invitation_url'],
                         'P1: the same install fetches the lost answer once more, the same invitation')
        self.assertNotIn('invitation_url', self.status(), 'and never a third time')
        self.assertEqual(len(SERVICE[0].invitations), 1, 'no second invitation was made')
        # A key of the app the sign-in service's rule did not accept (an unfinished step) is no enrolment.
        SERVICE[0].key('k-half', 7, accepted=False)
        NOW[0] += timedelta(minutes=1)
        self.assertEqual(self.status()['state'], 'approved')
        # The phone enrols: a new, accepted key of the app on the account.
        SERVICE[0].key('k-new', 7)
        NOW[0] += timedelta(minutes=1)
        self.assertEqual(self.status()['state'], 'enrolled')
        row = TABLES['Phone Sign-up Request'][self.name]
        self.assertEqual(row['new_key'], 'k-new')
        self.assertEqual(SERVICE[0].invitations, {})

    def test_nobody_decides_their_own_request(self):
        ROLES['ravi@example.com'] = ['System Manager', 'Field Attendance Approver']
        TABLES['Field Site Member']['m3'] = {'name': 'm3', 'parent': 'SITE-1', 'parenttype': 'Field Site',
                                             'user': 'ravi@example.com', 'team_role': 'Approver', 'enabled': 1}
        self.assertEqual(code_of(lambda: self.confirm(user='ravi@example.com'))[0], 'own_request')
        as_user('ravi@example.com')
        self.assertEqual(signup.pending()['items'], [])
        self.confirm()
        self.assertEqual(code_of(lambda: self.approve(user='ravi@example.com'))[0], 'own_request')
        self.assertEqual(code_of(lambda: signup.refuse_request(self.name, 'no', version(self.name)))[0],
                         'own_request')

    def test_only_the_persons_project_manager_confirms_and_with_the_phones_code(self):
        self.assertEqual(code_of(lambda: self.confirm(user='sup@example.com'))[0], 'not_allowed')
        self.assertEqual(code_of(lambda: self.confirm(user='admin@example.com'))[0], 'not_allowed')
        self.assertEqual(code_of(lambda: self.confirm(id_document=''))[0], 'id_document_needed')
        self.assertEqual(code_of(lambda: self.confirm(phone_list_seen=0))[0], 'phone_list_needed')
        self.assertEqual(code_of(lambda: self.confirm(version=None))[0], 'version_needed')
        self.assertEqual(code_of(lambda: self.confirm(version='2020-01-01 00:00:00.000000'))[0], 'changed')
        wrong = '000000' if self.answer['check_code'] != '000000' else '111111'
        for n in range(4):
            self.assertEqual(code_of(lambda: self.confirm(code=wrong))[0], 'check_code_wrong')
        self.assertEqual(TABLES['Phone Sign-up Request'][self.name]['state'], rules.PENDING)
        self.assertEqual(TABLES['Phone Sign-up Request'][self.name].get('code_misses'), 0, 'nothing kept on a refusal')
        last = self.confirm(code=wrong)
        self.assertEqual((last['code'], last['state']), ('check_code_wrong', rules.REFUSED))
        row = TABLES['Phone Sign-up Request'][self.name]
        self.assertEqual((row['state'], row['code_misses']), (rules.REFUSED, 5), 'the fifth wrong code refuses it')
        self.assertEqual(TABLES['File'], {})
        self.assertEqual(code_of(lambda: self.confirm())[0], 'decided')

    def test_the_hr_head_confirms_when_the_person_has_no_project_manager(self):
        TABLES['Field Worker Assignment'].clear()
        reset_answer = ask(email='asha@example.com', mobile='9111111111', install=OTHER_INSTALL)
        rows = [r for r in TABLES['Phone Sign-up Request'].values() if r['employee'] == 'EMP-2']
        self.assertEqual(rows[0]['checker_role'], 'hr_head')
        self.assertEqual(rows[0]['identity_checkers'], 'hrhead@example.com')
        self.assertTrue(reset_answer['signup_id'])

    def test_the_admin_is_a_second_person_and_the_link_is_lost_only_to_a_new_approval(self):
        ROLES['pm@example.com'] = ['Field Attendance Approver', 'System Manager']
        self.confirm()
        self.assertEqual(code_of(lambda: self.approve(user='pm@example.com'))[0], 'second_approver_needed')
        self.assertEqual(code_of(lambda: self.approve(user='sup@example.com'))[0], 'not_allowed')
        self.assertEqual(code_of(lambda: self.approve(user='Administrator'))[0], 'not_allowed')
        # The confirmer's second account (the same mobile number on record) is still the confirmer.
        TABLES['User']['pm-other@example.com'] = {'name': 'pm-other@example.com', 'email': 'pm-other@example.com',
                                                  'enabled': 1, 'user_type': 'System User',
                                                  'mobile_no': '9000000001'}
        ROLES['pm-other@example.com'] = ['System Manager']
        self.assertEqual(code_of(lambda: self.approve(user='pm-other@example.com'))[0], 'second_approver_needed')
        self.approve()
        first = self.status()['invitation_url']
        self.approve(user='admin2@example.com')  # the answer was lost: approved again
        second = self.status()['invitation_url']
        self.assertNotEqual(first, second)
        self.assertEqual(len(SERVICE[0].invitations), 1, 'the first invitation was removed')
        NOW[0] += timedelta(hours=73)
        self.assertEqual(code_of(lambda: self.approve())[0], 'expired', 'no new link after the request\'s expiry')

    def test_refusing_an_approved_request_removes_its_invitation(self):
        self.confirm()
        self.approve()
        self.assertIn('invitation_url', self.status())
        as_user('admin2@example.com')
        self.assertEqual(code_of(lambda: signup.refuse_request(self.name, '', version(self.name)))[0],
                         'reason_needed')
        signup.refuse_request(self.name, 'Phone lost before enrolling', version(self.name))
        self.assertEqual(SERVICE[0].invitations, {})
        self.assertEqual(self.status()['state'], 'refused')
        self.assertNotIn('invitation_url', self.status())

    def test_the_person_must_be_in_the_sign_in_service_and_no_administrator(self):
        self.confirm()
        SERVICE[0].users.pop('ravi@example.com')
        self.assertEqual(code_of(lambda: self.approve())[0], 'no_signin_account')
        SERVICE[0].users['ravi@example.com'] = {'pk': 7, 'username': 'ravi@example.com', 'is_active': False}
        self.assertEqual(code_of(lambda: self.approve())[0], 'no_signin_account')
        SERVICE[0].users['ravi@example.com'] = {'pk': 7, 'username': 'ravi@example.com', 'is_active': True,
                                                'is_superuser': True}
        self.assertEqual(code_of(lambda: self.approve())[0], 'signin_admin_account')

    def test_without_delete_rights_a_refusal_still_refuses_and_tells_the_admin(self):
        raised = []
        signup._alerts = lambda: types.SimpleNamespace(validate=lambda a: a, upsert=lambda src, a: raised.append(a['key']))
        try:
            self.confirm()
            self.approve()
            self.status()
            SERVICE[0].fail = 'invitations/inv'
            as_user('admin2@example.com')
            signup.refuse_request(self.name, 'Phone lost', version(self.name))
        finally:
            signup._alerts = lambda: None
        row = TABLES['Phone Sign-up Request'][self.name]
        self.assertEqual(row['state'], rules.REFUSED)
        self.assertTrue(row['invitation_name'], 'kept for the sweep and the admin')
        self.assertIn(rules.alert_key(self.name + '-invitation'), raised)
        NOW[0] += timedelta(hours=25)
        signup.sweep()
        self.assertIsNone(TABLES['Phone Sign-up Request'][self.name]['invitation_name'], 'forgotten after its end')

    def test_the_admin_cannot_approve_without_the_sign_in_service_or_an_erp_account(self):
        self.confirm()
        fake.conf['cloud_signup_authentik'] = {'url': 'https://sso.example.com', 'token': 'x'}
        self.assertEqual(code_of(lambda: self.approve())[0], 'signin_service_not_configured')
        reset()
        ask(email='asha@example.com', mobile='9123456789')
        self.name = only_request()['name']
        self.answer = {'check_code': rules.check_code('site-secret-key', 'unused')}
        row = only_request()
        row['check_code_digest'] = rules.code_digest('site-secret-key', '123456')
        self.confirm(code='123456')
        self.assertEqual(code_of(lambda: self.approve())[0], 'no_erp_user')
        # HR makes her user afterwards: accepted only when it carries her mail address on record.
        TABLES['User']['someone@example.com'] = {'name': 'someone@example.com', 'email': 'someone@example.com',
                                                 'enabled': 1, 'user_type': 'System User', 'mobile_no': None}
        TABLES['Employee']['EMP-2']['user_id'] = 'someone@example.com'
        self.assertEqual(code_of(lambda: self.approve())[0], 'account_changed')
        TABLES['User']['asha@example.com'] = {'name': 'asha@example.com', 'email': 'asha@example.com', 'enabled': 1,
                                              'user_type': 'System User', 'mobile_no': None}
        TABLES['Employee']['EMP-2']['user_id'] = 'asha@example.com'
        self.assertEqual(self.approve()['account'], 'asha@example.com')
        reset()
        self.answer = ask()
        self.name = only_request()['name']
        self.confirm()
        SERVICE[0].fail = 'flows'
        self.assertEqual(code_of(lambda: self.approve())[0], 'signin_service_error')
        self.assertEqual(TABLES['Phone Sign-up Request'][self.name]['state'], rules.CONFIRMED)
        SERVICE[0].fail = None
        self.approve()
        SERVICE[0].fail = 'invitations'
        answer = self.status()
        self.assertEqual(answer['state'], 'approved')
        self.assertNotIn('invitation_url', answer, 'no link when the invitation could not be made')
        self.assertNotIn('code', fake.local.response, 'nothing of the failure in a successful answer')
        SERVICE[0].fail = None
        self.assertIn('invitation_url', self.status(), 'the next poll makes it')

    def test_a_replacement_phone_records_the_old_key_and_the_erp_removes_what_is_left(self):
        SERVICE[0].key('k-old', 7)
        SERVICE[0].key('k-apple', 7, OTHER_AAGUID)
        self.confirm()
        approved = self.approve()
        self.assertEqual(approved['kind'], rules.REPLACEMENT)
        self.assertEqual(json.loads(TABLES['Phone Sign-up Request'][self.name]['keys_before']), ['k-old'])
        self.status()  # the link is handed
        SERVICE[0].key('k-new', 7)   # the enrolment flow left the old key (the ERP's backstop removes it)
        NOW[0] += timedelta(minutes=1)
        self.assertEqual(self.status()['state'], 'enrolled')
        self.assertEqual(sorted(k['pk'] for k in SERVICE[0].keys), ['k-apple', 'k-new'], 'only the old app key goes')
        self.assertEqual(TABLES['Phone Sign-up Request'][self.name]['old_keys_removed'],
                         'by the ERP (left by the enrolment flow)')

    def test_one_phone_per_person_other_requests_close_at_the_approval(self):
        other = ask(install=OTHER_INSTALL)
        self.confirm()
        self.approve()
        rows = {r['name']: r['state'] for r in TABLES['Phone Sign-up Request'].values()}
        self.assertEqual(sorted(rows.values()), [rules.APPROVED, rules.EXPIRED])
        self.assertEqual(TABLES['File'], {}, 'the other request\'s photo is gone too')
        # Closed before any identity check: it reads as waiting, like a request for nobody, until its expiry.
        self.assertEqual(mobile_signup.status(signup_id=other['signup_id'], install_id=OTHER_INSTALL)['state'],
                         'pending_identity')

    def test_expiry_deletes_the_photo_and_an_unused_invitation(self):
        NOW[0] += timedelta(hours=73)
        signup.sweep()
        row = only_request()
        self.assertEqual((row['state'], row['closed_because']), (rules.EXPIRED, 'Not decided in time'))
        self.assertEqual(TABLES['File'], {})
        reset()
        self.answer = ask()
        self.name = only_request()['name']
        self.confirm()
        self.approve()
        NOW[0] += timedelta(hours=25)
        signup.sweep()
        self.assertEqual(only_request()['state'], rules.EXPIRED)
        self.assertEqual(SERVICE[0].invitations, {})

    def test_a_leaver_gets_no_link(self):
        self.confirm()
        self.approve()
        TABLES['Employee']['EMP-1']['status'] = 'Left'
        answer = self.status()
        self.assertEqual(answer['state'], 'expired')
        self.assertNotIn('invitation_url', answer)
        self.assertEqual(SERVICE[0].invitations, {})

    def test_a_refusal_before_the_identity_check_reads_as_waiting_like_a_request_for_nobody(self):
        as_user('pm@example.com')
        signup.refuse_request(self.name, 'Not our worker', version(self.name))
        self.assertEqual(self.status()['state'], 'pending_identity')
        NOW[0] += timedelta(hours=73)
        _real = time.time
        time.time = lambda: _real() + 73 * 3600
        try:
            self.assertEqual(self.status()['state'], 'expired')
        finally:
            time.time = _real

    def test_the_person_is_told_at_their_own_address_never_the_typed_one(self):
        self.assertEqual(SENT, [(('ravi@example.com',), 'ERP Mobile was asked for on your account')])
        reset()
        ask(email='attacker@example.net', mobile='9876543210')
        self.assertEqual(SENT, [(('ravi@example.com',), 'ERP Mobile was asked for on your account')])

    def test_the_photo_is_no_file_anyone_may_open(self):
        file = types.SimpleNamespace(attached_to_doctype='Phone Sign-up Request')
        self.assertFalse(signup.file_permission(file, 'read', 'admin@example.com'))
        self.assertIsNone(signup.file_permission(types.SimpleNamespace(attached_to_doctype='Item'), 'read', 'x'))
        meta = json.loads((Path(__file__).resolve().parents[1] / 'erpnext_drive_integrations/phone_app/doctype/'
                           'phone_sign_up_request/phone_sign_up_request.json').read_text(encoding='utf-8'))
        fields = {f['fieldname']: f for f in meta['fields']}
        self.assertEqual(fields['photo'].get('hidden'), 1)
        self.assertNotIn('Password', {f['fieldtype'] for f in meta['fields']}, 'no stored link anyone can read')
        self.assertEqual(meta['permissions'], [{'role': 'System Manager', 'read': 1, 'report': 1}])

    def test_alert_keys_fit_the_inbox(self):
        self.assertRegex(rules.alert_key('PSU-2026-00001-old-key'), r'^[a-z0-9._:-]{1,80}$')

    def test_the_request_cannot_be_saved_around_its_calls(self):
        from erpnext_drive_integrations.phone_app.doctype.phone_sign_up_request import phone_sign_up_request as dt
        doc = types.SimpleNamespace(flags=types.SimpleNamespace(get=lambda k, d=None: None))
        with self.assertRaises(fake.PermissionError):
            dt.PhoneSignupRequest.validate(doc)
        with self.assertRaises(fake.PermissionError):
            dt.PhoneSignupRequest.on_trash(doc)

    def test_a_database_race_on_a_decision_answers_busy(self):
        fake.QueryDeadlockError = type('QueryDeadlockError', (Exception,), {})
        _approve = signup.approve

        def raced(name, version):
            raise fake.QueryDeadlockError('Record has changed since last read')
        signup.approve = raced
        try:
            as_user('admin@example.com')
            self.assertEqual(code_of(lambda: mobile_signup.approve(name=self.name, version='v'))[0], 'busy')
        finally:
            signup.approve = _approve
            del fake.QueryDeadlockError

    def test_a_decision_is_refused_without_sign_in(self):
        as_user('Guest')
        self.assertEqual(code_of(lambda: signup.pending())[0], 'not_signed_in')


# ---------- the re-key (P172) ----------

def face_photo(person=100, turn=0, live=200):
    """A photo the fake engine reads: red names the person (100 the registered one), green the head turn (100
    straight, 160 turned to the person's left, 40 to their right), blue the live chance (200 live, 20 a print)."""
    from PIL import Image
    out = io.BytesIO()
    Image.new('RGB', (200, 240), (person, 100 + turn, live)).save(out, format='JPEG', quality=95)
    return 'data:image/jpeg;base64,' + base64.b64encode(out.getvalue()).decode()


class FirstAdminBootstrap(unittest.TestCase):
    """The owner's one-time approval of the first admin's sign-up (owner, 5 December 2026). These checks fail if it
    could be called in a request or by a person; used for anyone but an admin; used once somebody has a phone key or
    while another bootstrap waits; used without the check code on the person's phone; or left unrecorded."""

    def setUp(self):
        reset()
        self.answer = ask()
        self.name = only_request()['name']
        ROLES['ravi@example.com'] = ['System Manager']   # the person asking is the first admin
        self.addCleanup(lambda: setattr(fake.local, 'request', None))
        fake.local.request = None

    def bootstrap(self, user='Administrator', **more):
        as_user(user)
        args = dict(check_code=self.answer['check_code'], id_document='Aadhaar', issued_by='the owner')
        args.update(more)
        return signup.bootstrap_first_admin(self.name, **args)

    def status(self):
        fake.session.user = 'Guest'
        return mobile_signup.status(signup_id=self.answer['signup_id'], install_id=INSTALL)

    def row(self):
        return TABLES['Phone Sign-up Request'][self.name]

    def test_the_first_admin_is_approved_on_the_server_and_the_app_gets_its_invitation(self):
        answer = self.bootstrap()
        self.assertEqual((answer['code'], answer['state'], answer['kind'], answer['bootstrap']),
                         ('done', 'Approved', 'First phone', True))
        row = self.row()
        self.assertEqual((row['bootstrap'], row['bootstrap_by'], row['approved_by']), (1, 'the owner', 'Administrator'))
        self.assertEqual((row['id_document'], row['phone_list_seen']), ('Aadhaar', 1))
        self.assertFalse(row.get('photo'), 'the photo is dropped as at the identity check')
        self.assertIn('invitation_url', self.status(), 'the app gets its link at its next status, as after any approval')
        notes = [c['content'] for c in TABLES.get('Comment', {}).values() if c.get('reference_name') == self.name]
        self.assertTrue(any('first-admin-bootstrap' in n and 'the owner' in n for n in notes))

    def test_never_in_a_request_and_never_by_a_person(self):
        fake.local.request = types.SimpleNamespace(path='/api/method/x', method='POST')
        self.assertEqual(code_of(self.bootstrap)[0], 'not_allowed')
        fake.local.request = None
        for user in ('admin@example.com', 'ravi@example.com', 'Guest'):
            self.assertEqual(code_of(lambda: self.bootstrap(user=user))[0], 'not_allowed')
        self.assertEqual(self.row()['state'], 'Pending identity')

    def test_it_is_not_a_call_of_the_app_or_the_web(self):
        import ast
        for module in ('signup.py', 'mobile_signup.py', 'api.py'):
            path = Path(__file__).resolve().parents[1] / 'erpnext_drive_integrations' / 'phone_app' / module
            for node in ast.parse(path.read_text(encoding='utf-8')).body:
                if isinstance(node, ast.FunctionDef) and 'bootstrap' in node.name:
                    self.assertFalse(any('whitelist' in ast.unparse(d) for d in node.decorator_list), node.name)
        self.assertNotIn('bootstrap_first_admin', (Path(__file__).resolve().parents[1] / 'erpnext_drive_integrations'
                                                   / 'phone_app' / 'mobile_signup.py').read_text(encoding='utf-8'))

    def test_only_for_an_admin(self):
        ROLES['ravi@example.com'] = []
        self.assertEqual(code_of(self.bootstrap)[0], 'not_an_admin')
        self.assertEqual(self.row()['state'], 'Pending identity')

    def test_the_check_code_on_the_phone_the_document_and_the_issuer_are_needed(self):
        self.assertEqual(code_of(lambda: self.bootstrap(check_code='000000'))[0], 'check_code_wrong')
        self.assertEqual(code_of(lambda: self.bootstrap(issued_by=' '))[0], 'issued_by_needed')
        self.assertNotEqual(code_of(lambda: self.bootstrap(id_document=''))[0], None)
        self.assertEqual(self.row()['state'], 'Pending identity')

    def test_closed_once_somebody_has_a_phone_key(self):
        TABLES['Phone Sign-up Request']['PSU-OLD'] = dict(self.row(), name='PSU-OLD', state='Enrolled',
                                                          account='asha@example.com', user='asha@example.com')
        self.assertEqual(code_of(self.bootstrap)[0], 'bootstrap_closed')

    def test_one_at_a_time_and_free_again_when_the_invitation_ran_out_unused(self):
        self.bootstrap()
        self.assertFalse(signup.bootstrap_open())
        self.assertEqual(code_of(self.bootstrap)[0], 'decided', 'the same request is not approved twice here')
        self.row()['state'] = 'Expired'
        self.assertTrue(signup.bootstrap_open())

    def test_not_for_a_person_who_already_has_a_key(self):
        SERVICE[0].keys.append({'pk': 'k-old', 'user': {'pk': 7}, 'aaguid': AAGUID, 'accepted': True})
        code = code_of(self.bootstrap)[0]
        self.assertEqual(code, 'bootstrap_closed')

    def test_a_sign_in_administrator_is_still_refused_here(self):
        SERVICE[0].users['ravi@example.com']['is_superuser'] = True
        self.assertEqual(code_of(self.bootstrap)[0], 'signin_admin_account')

    def test_a_normal_approval_is_unchanged(self):
        ROLES['ravi@example.com'] = []
        as_user('pm@example.com')
        signup.confirm_identity(self.name, check_code=self.answer['check_code'], id_document='Aadhaar',
                                phone_list_seen=1, version=version(self.name))
        as_user('admin@example.com')
        answer = signup.approve(self.name, version(self.name))
        self.assertEqual((answer['state'], answer['kind']), ('Approved', 'First phone'))
        self.assertFalse(self.row().get('bootstrap'))


class FoundingRoles(unittest.TestCase):
    """The same one-time server approval for the founding roles (owner, 6 December 2026): the first HR Head, a second
    admin, the first project manager of a site. Each closes by itself; none works inside a request or without the
    role."""

    def setUp(self):
        reset()
        self.answer = ask()
        self.name = only_request()['name']
        ROLES['ravi@example.com'] = []
        self.addCleanup(lambda: setattr(fake.local, 'request', None))
        fake.local.request = None
        own_admins = ('test_nobody_before_the_first_admin', 'test_a_second_admin', 'test_no_third_admin',
                      'test_the_first_admin_function')
        if not self._testMethodName.startswith(own_admins):
            self.enrol('admin@example.com')   # the order: the first admin has a phone key before anyone else

    def test_nobody_before_the_first_admin_has_a_key(self):
        for role, held in (('hr_head', 'HR Manager'), ('second_admin', 'System Manager')):
            ROLES['ravi@example.com'] = [held]
            self.assertEqual(code_of(lambda: self.go(role))[0], 'bootstrap_closed', role)
        self.assertEqual(self.row()['state'], 'Pending identity')

    def enrol(self, account, key='k'):
        TABLES['Phone Sign-up Request']['PSU-' + account] = dict(
            self.row(), name='PSU-' + account, state='Enrolled', account=account, user=account)

    def row(self):
        return TABLES['Phone Sign-up Request'][self.name]

    def go(self, role, user='Administrator', **more):
        as_user(user)
        args = dict(check_code=self.answer['check_code'], id_document='Aadhaar', issued_by='the owner', role=role)
        args.update(more)
        return signup.bootstrap_founding(self.name, **args)

    def test_the_first_hr_head_while_no_hr_head_has_a_key(self):
        ROLES['ravi@example.com'] = ['HR Manager']
        answer = self.go('hr_head')
        self.assertEqual((answer['code'], answer['state'], answer['bootstrap_role']), ('done', 'Approved', 'hr_head'))
        self.assertEqual((self.row()['bootstrap'], self.row()['bootstrap_role']), (1, 'hr_head'))
        notes = [c['content'] for c in TABLES.get('Comment', {}).values() if c.get('reference_name') == self.name]
        self.assertTrue(any('hr_head' in n and 'the owner' in n for n in notes))

    def test_the_hr_head_needs_the_role_and_closes_when_one_has_a_key(self):
        self.assertEqual(code_of(lambda: self.go('hr_head'))[0], 'not_hr_head')
        ROLES['ravi@example.com'] = ['HR Manager']
        self.enrol('hrhead@example.com')
        self.assertEqual(code_of(lambda: self.go('hr_head'))[0], 'bootstrap_closed')
        self.assertEqual(self.row()['state'], 'Pending identity')

    def test_an_admin_with_the_hr_role_is_not_the_founding_hr_head(self):
        # owner, 7 December 2026: admins hold HR Manager too; their keys must not close the HR Head's step
        ROLES['admin@example.com'] = ['System Manager', 'HR Manager']
        self.assertTrue(signup.founding_open('hr_head'))
        ROLES['ravi@example.com'] = ['System Manager', 'HR Manager']
        self.assertEqual(code_of(lambda: self.go('hr_head'))[0], 'not_hr_head', 'an admin comes as second_admin')
        ROLES['ravi@example.com'] = ['HR Manager']
        self.assertEqual(self.go('hr_head')['bootstrap_role'], 'hr_head')

    def test_one_hr_head_approval_waits_at_a_time(self):
        ROLES['ravi@example.com'] = ['HR Manager']
        self.go('hr_head')
        self.assertFalse(signup.founding_open('hr_head'))
        self.assertTrue(signup.founding_open('second_admin'), 'one admin has a key: a second may come')
        self.row()['state'] = 'Expired'
        self.assertTrue(signup.founding_open('hr_head'))

    def test_a_second_admin_only_while_exactly_one_admin_has_a_key(self):
        ROLES['ravi@example.com'] = ['System Manager']
        self.assertEqual(code_of(lambda: self.go('second_admin'))[0], 'bootstrap_closed', 'no admin has a key yet')
        self.enrol('admin@example.com')
        answer = self.go('second_admin')
        self.assertEqual((answer['state'], answer['bootstrap_role']), ('Approved', 'second_admin'))

    def test_no_third_admin(self):
        ROLES['ravi@example.com'] = ['System Manager']
        self.enrol('admin@example.com')
        self.enrol('admin2@example.com')
        self.assertEqual(code_of(lambda: self.go('second_admin'))[0], 'bootstrap_closed')
        self.assertEqual(code_of(lambda: self.go('first_admin'))[0], 'bootstrap_closed')

    def test_a_second_admin_needs_the_admin_role(self):
        self.enrol('admin@example.com')
        self.assertEqual(code_of(lambda: self.go('second_admin'))[0], 'not_an_admin')

    def test_the_first_project_manager_of_a_site(self):
        ROLES['ravi@example.com'] = ['Field Attendance Approver']
        TABLES['Field Site Member']['m9'] = {'name': 'm9', 'parent': 'SITE-1', 'parenttype': 'Field Site',
                                             'user': 'ravi@example.com', 'team_role': 'Approver', 'enabled': 1}
        answer = self.go('project_manager')
        self.assertEqual((answer['state'], answer['bootstrap_role']), ('Approved', 'project_manager'))

    def test_a_project_manager_needs_the_role_and_a_site(self):
        self.assertEqual(code_of(lambda: self.go('project_manager'))[0], 'bootstrap_closed', 'no site as manager')
        ROLES['ravi@example.com'] = ['Field Attendance Approver']
        self.assertEqual(code_of(lambda: self.go('project_manager'))[0], 'bootstrap_closed')

    def test_a_site_with_a_project_manager_who_has_a_key_is_closed_but_another_site_is_open(self):
        ROLES['ravi@example.com'] = ['Field Attendance Approver']
        ROLES['pm@example.com'] = ['Field Attendance Approver']
        TABLES['Field Site']['SITE-2'] = {'name': 'SITE-2', 'enabled': 1}
        TABLES['Field Site Member']['m9'] = {'name': 'm9', 'parent': 'SITE-1', 'parenttype': 'Field Site',
                                             'user': 'ravi@example.com', 'team_role': 'Approver', 'enabled': 1}
        self.enrol('pm@example.com')
        self.assertEqual(code_of(lambda: self.go('project_manager'))[0], 'bootstrap_closed')
        TABLES['Field Site Member']['m10'] = {'name': 'm10', 'parent': 'SITE-2', 'parenttype': 'Field Site',
                                              'user': 'ravi@example.com', 'team_role': 'Approver', 'enabled': 1}
        self.assertEqual(self.go('project_manager')['state'], 'Approved')

    def test_never_in_a_request_never_by_a_person_never_an_unknown_role(self):
        ROLES['ravi@example.com'] = ['HR Manager']
        fake.local.request = types.SimpleNamespace(path='/api/method/x', method='POST')
        self.assertEqual(code_of(lambda: self.go('hr_head'))[0], 'not_allowed')
        fake.local.request = None
        for user in ('admin@example.com', 'hrhead@example.com', 'Guest'):
            self.assertEqual(code_of(lambda: self.go('hr_head', user=user))[0], 'not_allowed')
        self.assertEqual(code_of(lambda: self.go('owner'))[0], 'bootstrap_role_unknown')
        self.assertEqual(self.row()['state'], 'Pending identity')

    def test_the_other_protections_hold_for_every_kind(self):
        ROLES['ravi@example.com'] = ['HR Manager']
        self.assertEqual(code_of(lambda: self.go('hr_head', check_code='000000'))[0], 'check_code_wrong')
        self.assertEqual(code_of(lambda: self.go('hr_head', issued_by=' '))[0], 'issued_by_needed')
        self.assertNotEqual(code_of(lambda: self.go('hr_head', id_document=''))[0], None)
        SERVICE[0].keys.append({'pk': 'k-old', 'user': {'pk': 7}, 'aaguid': AAGUID, 'accepted': True})
        self.assertEqual(code_of(lambda: self.go('hr_head'))[0], 'bootstrap_closed')
        self.assertEqual(self.row()['state'], 'Pending identity')

    def test_the_first_admin_function_is_the_same_step(self):
        ROLES['ravi@example.com'] = ['System Manager']
        as_user('Administrator')
        answer = signup.bootstrap_first_admin(self.name, check_code=self.answer['check_code'],
                                              id_document='Aadhaar', issued_by='the owner')
        self.assertEqual(answer['bootstrap_role'], 'first_admin')


class FakeEngine:
    model_id = 'fake-model-1'

    def examine_points(self, jpeg):
        from PIL import Image
        r, g, b = Image.open(io.BytesIO(jpeg)).convert('RGB').getpixel((100, 120))
        if r < 30:
            raise ValueError('no single clear face')
        vector = [1.0, 0.0, 0.0] if abs(r - 100) < 20 else [0.0, 1.0, 0.0]
        nose = 55 + (g - 100) / 2   # green 160: the nose 30 px towards the picture's right (eyes 30 px apart)
        return vector, (0.95 if b > 100 else 0.10), [(40, 50), (70, 50), (nose, 70), (45, 90), (65, 90)]


class FakeFaces:
    """custom_hr.face_service as the re-key uses it: who has a registered face, the engine, the thresholds and the
    templates (the registration's and the self-update ones apart)."""

    def __init__(self):
        self.registered_people = {'EMP-1'}
        self.templates = {'EMP-1': {'registration': [[1.0, 0.0, 0.0]], 'adaptive': []}}
        self.model = FakeEngine()

    def registered(self, employee):
        return employee in self.registered_people

    def engine(self):
        return self.model

    def rules(self):
        return {'match': 0.45, 'live_ok': 0.80, 'live_floor': 0.30}

    def active_templates(self, model_id, employees):
        return {e: self.templates[e] for e in employees if e in self.templates}


class Rekey(unittest.TestCase):
    def setUp(self):
        reset()
        self.faces = FakeFaces()
        self._faces = signup._face_service
        signup._face_service = lambda: self.faces
        SERVICE[0].key('old-key', 7)
        TABLES['Notification Log'] = {}
        # Ravi had a key: his first sign-up enrolled (a re-key is only for a person who had one).
        TABLES['Phone Sign-up Request']['PSU-FIRST'] = {
            'name': 'PSU-FIRST', 'state': rules.ENROLLED, 'kind': rules.FIRST, 'account': 'ravi@example.com',
            'user': 'ravi@example.com', 'employee': 'EMP-1', 'signup_hash': 'first', 'modified': NOW[0]}

    def tearDown(self):
        signup._face_service = self._faces

    def rekeys(self):
        return [r for r in TABLES['Phone Sign-up Request'].values() if r.get('kind') == rules.REKEY]

    def ask(self, email='ravi@example.com', mobile='9876543210', install=INSTALL, reason='fingerprint_added',
            request_id=None):
        fake.session.user = 'Guest'
        return mobile_signup.rekey_request(email=email, mobile=mobile, install_id=install, reason=reason,
                                           confirmation_version='1',
                                           request_id=request_id or ('rk-' + str(time.time_ns()) + 'x' * 8))

    def cue(self, answer, install=INSTALL):
        fake.session.user = 'Guest'
        return mobile_signup.rekey_cue(signup_id=answer['signup_id'], install_id=install)

    def face(self, answer, cue=None, front=None, turned=None, nonce=None, install=INSTALL):
        cue = cue or self.cue(answer, install)
        if turned is None:
            turned = face_photo(turn=60 if cue['action'] == 'turn_left' else -60)
        fake.session.user = 'Guest'
        fake.local.form_dict = {'photo': 'x', 'cue_photo': 'y'}
        return mobile_signup.rekey_face(signup_id=answer['signup_id'], install_id=install,
                                        nonce=nonce or cue['nonce'], photo=front or face_photo(), cue_photo=turned,
                                        request_id='rf-' + str(time.time_ns()) + 'x' * 8)

    def request(self):
        rows = self.rekeys()
        self.assertEqual(len(rows), 1, rows)
        return rows[0]

    def passed(self, install=INSTALL, reason='fingerprint_added'):
        answer = self.ask(install=install, reason=reason)
        self.assertEqual(self.face(answer, install=install)['state'], 'face_matched')
        rows = [r for r in TABLES['Phone Sign-up Request'].values()
                if r['signup_hash'] == rules.signup_hash(answer['signup_id'])]
        return answer, rows[0]['name']

    def confirm(self, name, user='pm@example.com'):
        as_user(user)
        return signup.confirm_rekey(name, version(name))

    def test_answers_alike_for_anyone_and_makes_a_request_only_for_a_person_with_a_registered_face(self):
        found = self.ask()
        self.assertEqual(sorted(found), ['expires_at', 'signup_id', 'state'])
        self.assertEqual(found['state'], 'face_needed')
        self.assertEqual(self.request()['kind'], rules.REKEY)
        self.assertEqual(self.request()['state'], rules.FACE_NEEDED)
        self.assertEqual(self.request()['rekey_reason'], 'A fingerprint was added')
        self.assertTrue(SENT, 'the person is told at their own address')
        nobody = self.ask(email='nobody@example.com', mobile='9000000999', install=OTHER_INSTALL)
        self.assertEqual(sorted(nobody), sorted(found))
        self.assertEqual(len(self.rekeys()), 1, 'nothing for nobody')
        self.faces.registered_people.clear()
        before = dict(TABLES['Phone Sign-up Request'])
        self.ask(install='install-' + 'd' * 40)
        self.assertEqual(TABLES['Phone Sign-up Request'], before, 'no registered face: nothing made')
        self.faces.registered_people.add('EMP-1')
        TABLES['Phone Sign-up Request'].pop('PSU-FIRST')
        before = dict(TABLES['Phone Sign-up Request'])
        self.assertEqual(sorted(self.ask(install='install-' + 'e' * 40)), sorted(found))
        self.assertEqual(TABLES['Phone Sign-up Request'], before,
                         'never had a key: nothing made (the first key goes through the full sign-up)')
        fake.session.user = 'Guest'
        for answer, install in ((found, INSTALL), (nobody, OTHER_INSTALL)):
            shown = mobile_signup.status(signup_id=answer['signup_id'], install_id=install)
            self.assertEqual(shown['state'], 'face_needed', 'a person and nobody alike')
            self.assertNotIn('check_code', shown)
        self.assertEqual(code_of(lambda: self.ask(reason='because'))[0], 'rekey_reason_needed')

    def test_the_whole_flow_face_then_project_manager_then_the_invitation_with_the_rekey_mark(self):
        answer, name = self.passed()
        row = TABLES['Phone Sign-up Request'][name]
        self.assertEqual(row['state'], rules.FACE_MATCHED)
        self.assertIn(row['face_cue'], rules.CUES)
        self.assertGreaterEqual(row['face_score'], 0.55)
        self.assertIn((['pm@example.com'], name, rules.FACE_MATCHED), TOLD, 'the project manager is told first')
        fake.session.user = 'Guest'
        self.assertNotIn('invitation_url', mobile_signup.status(signup_id=answer['signup_id'], install_id=INSTALL),
                         'no invitation before the project manager confirms')
        out = self.confirm(name)
        self.assertEqual((out['state'], out['confirmer_role']), (rules.APPROVED, 'project_manager'))
        self.assertEqual(json.loads(TABLES['Phone Sign-up Request'][name]['keys_before']), ['old-key'])
        fake.session.user = 'Guest'
        shown = mobile_signup.status(signup_id=answer['signup_id'], install_id=INSTALL)
        self.assertIn('invitation_url', shown)
        invitation = list(SERVICE[0].invitations.values())[0]
        self.assertEqual(invitation['fixed_data'], {'username': 'ravi@example.com', 'email': 'ravi@example.com',
                                                    'erp_signup_request': name, 'rekey': True})
        SERVICE[0].key('new-key', 7)
        NOW[0] += timedelta(minutes=1)
        mobile_signup.status(signup_id=answer['signup_id'], install_id=INSTALL)
        row = TABLES['Phone Sign-up Request'][name]
        self.assertEqual((row['state'], row['new_key']), (rules.ENROLLED, 'new-key'))
        self.assertEqual([k['pk'] for k in SERVICE[0].keys], ['new-key'], 'the old key is removed')

    def test_the_face_check_is_the_servers_live_turned_and_matched(self):
        answer = self.ask()
        self.assertEqual(code_of(lambda: self.face(answer, front=face_photo(live=20)))[0], 'not_live')
        self.assertEqual(code_of(lambda: self.face(answer, turned=face_photo()))[0], 'cue_not_followed',
                         'a straight photo for the cue')
        cue = self.cue(answer)
        wrong = face_photo(turn=-60 if cue['action'] == 'turn_left' else 60)
        self.assertEqual(code_of(lambda: self.face(answer, cue=cue, turned=wrong))[0], 'cue_not_followed',
                         'the other way')
        self.assertEqual(code_of(lambda: self.face(answer, front=face_photo(turn=60)))[0], 'cue_not_followed',
                         'the front photo must be straight')
        self.assertEqual(code_of(lambda: self.face(answer, front=face_photo(person=200)))[0], 'face_not_matched')
        self.assertEqual(self.request()['state'], rules.FACE_NEEDED)

    def test_without_the_servers_own_reading_there_is_no_rekey(self):
        self.faces.model = types.SimpleNamespace(model_id='old', embed=lambda jpeg: [1.0, 0.0, 0.0])
        self.assertEqual(code_of(lambda: self.face(self.ask()))[0], 'rekey_not_available')

    def test_the_match_is_against_the_registration_only_never_the_self_update_templates(self):
        self.faces.templates['EMP-1'] = {'registration': [[0.0, 0.0, 1.0]], 'adaptive': [[1.0, 0.0, 0.0]]}
        self.assertEqual(code_of(lambda: self.face(self.ask()))[0], 'face_not_matched')

    def test_nobody_gets_the_same_refusals_as_a_wrong_face(self):
        nobody = self.ask(email='nobody@example.com', mobile='9000000999')
        self.assertEqual(code_of(lambda: self.face(nobody))[0], 'face_not_matched')
        self.assertEqual(code_of(lambda: self.face(nobody, front=face_photo(live=20)))[0], 'not_live')

    def test_a_cue_is_used_once_in_time_with_its_nonce(self):
        answer = self.ask()
        cue = self.cue(answer)
        self.assertEqual(code_of(lambda: self.face(answer, cue=cue, nonce='x' * 24))[0], 'cue_invalid')
        self.assertEqual(code_of(lambda: self.face(answer, cue=cue))[0], 'cue_expired', 'the cue was spent')
        cue = self.cue(answer)
        key = rules.cue_key(signup.secret(), rules.signup_hash(answer['signup_id']))
        kept = json.loads(fake.cache.store[key])
        fake.cache.store[key] = json.dumps(dict(kept, until=time.time() - 1))
        self.assertEqual(code_of(lambda: self.face(answer, cue=cue))[0], 'cue_expired', 'too late')

    def test_face_tries_per_day(self):
        answer = self.ask()
        for _ in range(5):
            self.assertEqual(code_of(lambda: self.face(answer, front=face_photo(person=200)))[0], 'face_not_matched')
        self.assertEqual(code_of(lambda: self.face(answer))[0], 'rekey_tries_exceeded')

    def test_who_confirms_never_the_person_and_only_after_the_face(self):
        answer = self.ask()
        name = self.request()['name']
        self.assertEqual(code_of(lambda: self.confirm(name))[0], 'decided', 'not before the face check')
        self.face(answer)
        self.assertEqual(code_of(lambda: self.confirm(name, 'ravi@example.com'))[0], 'own_request')
        self.assertEqual(code_of(lambda: self.confirm(name, 'sup@example.com'))[0], 'not_allowed')
        as_user('admin@example.com')
        self.assertEqual(code_of(lambda: signup.approve(name, version(name)))[0], 'not_allowed',
                         'the admin never approves a re-key around the project manager')
        self.assertEqual(code_of(lambda: self.confirm(name, 'hrhead@example.com'))[0], 'not_allowed',
                         'the HR Head only when the project manager is not available')
        TOLD.clear()
        NOW[0] += timedelta(hours=25)
        fake.session.user = 'Guest'
        mobile_signup.status(signup_id=answer['signup_id'], install_id=INSTALL)
        self.assertEqual([t[0] for t in TOLD], [['hrhead@example.com']], 'told once the wait is over')
        mobile_signup.status(signup_id=answer['signup_id'], install_id=INSTALL)
        self.assertEqual(len(TOLD), 1, 'once')
        self.assertEqual(self.confirm(name, 'hrhead@example.com')['confirmer_role'], 'hr_head')

    def test_a_first_key_never_goes_through_a_rekey(self):
        _, name = self.passed()
        TABLES['Phone Sign-up Request']['PSU-FIRST']['state'] = rules.REFUSED
        self.assertEqual(code_of(lambda: self.confirm(name))[0], 'not_allowed')

    def test_the_line_manager_confirms_when_named(self):
        TABLES['Employee']['EMP-1']['reports_to'] = 'EMP-BOSS'
        TABLES['Employee']['EMP-BOSS'] = {'name': 'EMP-BOSS', 'user_id': 'boss@example.com', 'status': 'Active'}
        TABLES['User']['boss@example.com'] = {'name': 'boss@example.com', 'email': 'boss@example.com', 'enabled': 1,
                                              'user_type': 'System User'}
        _, name = self.passed()
        self.assertEqual(code_of(lambda: self.confirm(name, 'boss@example.com'))[0], 'not_allowed')
        NOW[0] += timedelta(hours=25)
        self.assertEqual(self.confirm(name, 'boss@example.com')['confirmer_role'], 'line_manager')

    def test_without_a_project_manager_the_fallback_confirms_at_once(self):
        TABLES['Field Site Member'].pop('m1')
        _, name = self.passed()
        self.assertEqual(self.confirm(name, 'hrhead@example.com')['confirmer_role'], 'hr_head')

    def test_the_confirmer_sees_the_straight_photo_until_the_decision(self):
        _, name = self.passed()
        as_user('pm@example.com')
        self.assertTrue(signup.detail(name)['photo'].startswith('data:image/jpeg;base64,'))
        self.confirm(name)
        self.assertEqual([f for f in TABLES['File'].values() if f.get('attached_to_name') == name], [],
                         'deleted at the confirmation')

    def test_the_live_line_cannot_be_lowered_by_the_site_config(self):
        self.faces.rules = lambda: {'match': 0.45, 'live_ok': 0.0, 'live_floor': 0.0}
        self.assertEqual(code_of(lambda: self.face(self.ask(), front=face_photo(live=20)))[0], 'not_live')

    def test_the_person_limit_is_silent_and_the_same_for_nobody(self):
        TABLES['Phone Sign-up Settings'] = {'Phone Sign-up Settings': {'requests_per_person_day': 10}}
        for n in range(5):
            answer = self.ask(install=f'install-{n:02d}' + 'f' * 40)
            self.assertEqual(code_of(lambda: self.face(answer, install=f'install-{n:02d}' + 'f' * 40,
                                                       front=face_photo(person=200)))[0], 'face_not_matched')
        answer = self.ask(install='install-77' + 'f' * 40)
        self.assertEqual(code_of(lambda: self.face(answer, install='install-77' + 'f' * 40))[0], 'face_not_matched',
                         'over the person\'s limit: answered as a face that does not match, never a count')
        self.assertEqual(len(self.rekeys()), 6, 'a real request each time')
        nobody = self.ask(email='nobody@example.com', mobile='9000000999', install='install-78' + 'f' * 40)
        self.assertEqual(code_of(lambda: self.face(nobody, install='install-78' + 'f' * 40))[0], 'face_not_matched')

    def test_photos_that_fail_the_live_or_cue_check_never_use_up_the_persons_day(self):
        TABLES['Phone Sign-up Settings'] = {'Phone Sign-up Settings': {'requests_per_person_day': 10}}
        for n in range(6):
            install = f'install-{n:02d}' + 'g' * 40
            answer = self.ask(install=install)
            self.assertEqual(code_of(lambda: self.face(answer, install=install, front=face_photo(live=20)))[0],
                             'not_live', 'someone sends prints to the person\'s request')
        answer = self.ask(install='install-88' + 'g' * 40)
        self.assertEqual(self.face(answer, install='install-88' + 'g' * 40)['state'], 'face_matched')

    def test_the_person_is_told_when_their_face_checks_run_out(self):
        TABLES['Phone Sign-up Settings'] = {'Phone Sign-up Settings': {'requests_per_person_day': 10}}
        for n in range(6):
            install = f'install-{n:02d}' + 'h' * 40
            answer = self.ask(install=install)
            code_of(lambda: self.face(answer, install=install, front=face_photo(person=200)))
        self.assertIn('The face check for a new phone key stopped for today', [subject for _, subject in SENT])

    def test_tries_are_counted_only_with_a_valid_cue(self):
        answer = self.ask()
        for _ in range(8):
            fake.session.user = 'Guest'
            self.assertEqual(code_of(lambda: mobile_signup.rekey_face(
                signup_id=answer['signup_id'], install_id=INSTALL, nonce='n' * 24, photo=None, cue_photo=None,
                request_id='rf-' + str(time.time_ns()) + 'x' * 8))[0], 'cue_expired')
        self.assertEqual(self.face(answer)['state'], 'face_matched', 'answers without a cue spent no tries')

    def test_a_project_manager_never_confirms_their_own_rekey(self):
        TABLES['Field Site Member']['m3'] = {'name': 'm3', 'parent': 'SITE-1', 'parenttype': 'Field Site',
                                             'user': 'ravi@example.com', 'team_role': 'Approver', 'enabled': 1}
        ROLES['ravi@example.com'] = ['Field Attendance Approver']
        _, name = self.passed()
        row = TABLES['Phone Sign-up Request'][name]
        self.assertNotIn('ravi@example.com', row['identity_checkers'].split('\n'))
        self.assertEqual(code_of(lambda: self.confirm(name, 'ravi@example.com'))[0], 'own_request')
        # the same human under a second account (the same mobile number on record)
        TABLES['User']['ravi2@example.com'] = {'name': 'ravi2@example.com', 'email': 'ravi2@example.com',
                                               'enabled': 1, 'user_type': 'System User', 'mobile_no': '9876543210'}
        ROLES['ravi2@example.com'] = ['HR Manager']
        TABLES['Has Role']['ravi2-hr'] = {'name': 'ravi2-hr', 'parent': 'ravi2@example.com', 'role': 'HR Manager',
                                          'parenttype': 'User'}
        self.assertEqual(code_of(lambda: self.confirm(name, 'ravi2@example.com'))[0], 'own_request')

    def test_several_rekeys_alert_hr(self):
        _, first = self.passed()
        self.confirm(first)
        self.assertEqual(TABLES['Notification Log'], {}, 'one re-key: no alert')
        self.passed(install=OTHER_INSTALL, reason='new_phone')
        logs = list(TABLES['Notification Log'].values())
        self.assertEqual([(l['for_user'], l['document_type']) for l in logs],
                         [('hrhead@example.com', 'Phone Sign-up Request')])

    def test_a_resent_face_check_answers_the_first_answer(self):
        answer = self.ask()
        cue = self.cue(answer)
        fake.session.user = 'Guest'
        fake.local.form_dict = {}
        args = dict(signup_id=answer['signup_id'], install_id=INSTALL, nonce=cue['nonce'], photo=face_photo(),
                    cue_photo=face_photo(turn=60 if cue['action'] == 'turn_left' else -60),
                    request_id='same-face-request-01')
        self.assertEqual(mobile_signup.rekey_face(**args)['state'], 'face_matched')
        self.assertTrue(mobile_signup.rekey_face(**args)['repeated'])

    def test_refused_before_the_face_reads_as_waiting(self):
        answer = self.ask()
        name = self.request()['name']
        as_user('admin@example.com')
        signup.refuse_request(name, 'not them', version(name))
        fake.session.user = 'Guest'
        self.assertEqual(mobile_signup.status(signup_id=answer['signup_id'], install_id=INSTALL)['state'],
                         'face_needed')
        self.assertEqual(code_of(lambda: self.face(answer))[0], 'face_not_matched', 'answered as for nobody')

    def test_the_rules(self):
        self.assertEqual(rules.turn([(40, 50), (70, 50), (55, 70)]), 0)
        self.assertAlmostEqual(rules.turn([(40, 50), (70, 50), (61, 70)]), 0.2)
        self.assertIsNone(rules.turn([(40, 50), (40, 50), (61, 70)]))
        self.assertTrue(rules.cue_followed('turn_left', 0.0, 0.2, 15))
        self.assertFalse(rules.cue_followed('turn_left', 0.0, -0.2, 15))
        self.assertTrue(rules.cue_followed('turn_right', 0.05, -0.16, 15))
        self.assertFalse(rules.cue_followed('turn_right', 0.1, -0.3, 15), 'the front photo was not straight')
        self.assertFalse(rules.cue_followed('blink', 0.0, 0.0, 15), 'a cue the server cannot check is no cue')
        self.assertEqual(rules.rekey_line(50, 0.45), 0.5)
        self.assertEqual(rules.rekey_line(50, 0.60), 0.65, 'never at or below the crowd line + 0.05')
        with self.assertRaises(ValueError):
            rules.rekey_line_allowed(50, 0.60)
        rules.rekey_line_allowed(65, 0.60)
        install = rules.install_hash(INSTALL)
        rekey_id = rules.make_signup_id('k', install, 2_000_000_000, rekey=True)
        self.assertTrue(rules.is_rekey_id(rekey_id))
        self.assertFalse(rules.is_rekey_id(rules.make_signup_id('k', install, 2_000_000_000,
                                                                rand=bytes(15) + bytes([rules.REKEY_MARK]))))
        self.assertEqual(rules.fixed_data('a@x', 'a@x', 'PSU-1'), {'username': 'a@x', 'email': 'a@x',
                                                                   'erp_signup_request': 'PSU-1'})
        self.assertTrue(rules.fixed_data('a@x', 'a@x', 'PSU-1', rekey=True)['rekey'])
        self.assertEqual(set(rules.CUES), {'turn_left', 'turn_right'})


class Settings(unittest.TestCase):
    def test_the_settings_form_refuses_out_of_range(self):
        from erpnext_drive_integrations.phone_app.doctype.phone_sign_up_settings import phone_sign_up_settings as st
        values = {'request_expiry_hours': 0}
        doc = types.SimpleNamespace(get=values.get, set=values.__setitem__)
        with self.assertRaises(fake.ValidationError):
            st.PhoneSignupSettings.validate(doc)
        values.clear()
        st.PhoneSignupSettings.validate(doc)
        self.assertEqual(values['invitation_valid_hours'], 24)
        values.clear()
        values['check_code_tries'] = 9
        with self.assertRaises(fake.PermissionError):  # a security number: the owner's only
            st.PhoneSignupSettings.validate(doc)
        values.clear()
        values['requests_per_address_hour'] = 50
        st.PhoneSignupSettings.validate(doc)

    def test_every_setting_and_code_is_in_the_docs(self):
        from pathlib import Path
        root = Path(__file__).resolve().parents[1]
        readme = (root / 'erpnext_drive_integrations/phone_app/README.md').read_text(encoding='utf-8')
        api = (root / 'erpnext_drive_integrations/custom_hr/API.md').read_text(encoding='utf-8')
        for spec in rules.SETTINGS:
            self.assertIn(f'| `{spec["key"]}`', readme, spec['key'])
        source = (root / 'erpnext_drive_integrations/phone_app/mobile_signup.py').read_text(encoding='utf-8')
        import re
        codes = set(re.findall(r'\b([a-z]+(?:_[a-z]+)+)\b', ' '.join(re.findall(r'Refusals: ([^"]+)"', source))))
        self.assertGreater(len(codes), 20)
        for code in codes:
            self.assertIn(f'`{code}`', api, code)


if __name__ == '__main__':
    unittest.main()
