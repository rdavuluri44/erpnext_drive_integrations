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
import os
import shutil
import sys
import tempfile
import time
import types
import unittest
from unittest import mock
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
# With the status Frappe's own classes have (exceptions.py, version 16): by it a refusal is told from a fault.
for _name, _status in {'ValidationError': 417, 'AuthenticationError': 401, 'PermissionError': 403, 'DuplicateEntryError': 409, 'UniqueValidationError': 417,
                       'DoesNotExistError': 404, 'TimestampMismatchError': 417, 'RateLimitExceededError': 429}.items():
    setattr(fake, _name, type(_name, (Exception,), {'http_status_code': _status}))


class Row(dict):
    """A row as Frappe answers it with `as_dict` (`frappe._dict`): a dict whose keys are attributes too."""
    __getattr__ = dict.get
    __setattr__ = dict.__setitem__


LOGGED = []


def throw(message, exc=None):
    raise (exc or fake.ValidationError)(message)


fake.throw = throw
fake.log_error = lambda *a, **k: LOGGED.append((a, k))
fake.clear_messages = lambda: None
NOW = [datetime(2026, 12, 2, 10, 0, 0)]
utils = types.ModuleType('frappe.utils')
utils.now_datetime = lambda: NOW[0]
utils.nowdate = lambda: str(NOW[0].date())
utils.add_to_date = lambda value, hours=0, minutes=0, days=0, **_: value + timedelta(days=days, hours=hours, minutes=minutes)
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

    def delete_value(self, key):
        self.store.pop(key, None)

    def pipeline(self):
        cache, ops = self, []

        class Pipe:
            def incrby(self, name, n):
                ops.append((name, n))

            def expire(self, name, seconds):
                pass

            def execute(self):
                name, n = ops[0]
                cache.store[name] = int(cache.store.get(name) or 0) + n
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
            if op == '>' and (have is None or have <= value):
                return False
            if op == '<' and (have is None or have >= value):
                return False
        elif have != want:
            return False
    return True


class DB:
    get_global = staticmethod(lambda key: None)      # the move to custom_hr/full_rights.py has not happened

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
        if as_dict and isinstance(fields, (list, tuple)):
            return Row({f: row.get(f) for f in fields})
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

    class Hooks(list):
        def add(self, fn):
            self.append(fn)

    after_commit = Hooks()

    def rollback(self, save_point=None):
        pass

    def commit(self):
        COMMITS.append(1)
        self.after_commit.run()


class Callbacks:
    def __init__(self):
        self.calls = []

    def add(self, call):
        self.calls.append(call)

    def run(self):
        calls, self.calls = self.calls, []
        for call in calls:
            call()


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
        self._d.setdefault('creation', self._d['modified'])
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
SITE = tempfile.mkdtemp(prefix='p221-site-')
fake.get_site_path = lambda *parts: os.path.join(SITE, *parts)
STORE = os.path.join(SITE, 'private', 'signup-photo')
QUEUED = []
fake.enqueue = lambda method, **kwargs: QUEUED.append((method, kwargs))
# P232: Frappe's Access Log, written by the view itself (no job of ours).
ACCESS = []
for _module in ('frappe.core', 'frappe.core.doctype', 'frappe.core.doctype.access_log'):
    sys.modules.setdefault(_module, types.ModuleType(_module))
_access_log = types.ModuleType('frappe.core.doctype.access_log.access_log')
_access_log.make_access_log = lambda **kwargs: ACCESS.append(kwargs)
sys.modules['frappe.core.doctype.access_log.access_log'] = _access_log
# What portal/sso.py imports from Frappe (the owner record's copy lies in its registry, P398); nothing of it is used here.
_oauth = types.ModuleType('frappe.utils.oauth')
for _name in ('get_oauth2_authorize_url', 'get_oauth2_flow', 'get_oauth_keys', 'get_oauth2_providers', 'get_redirect_uri',
              'login_oauth_user', 'consume_oauth_state', 'create_oauth_state'):
    setattr(_oauth, _name, None)
sys.modules.setdefault('frappe.utils.oauth', _oauth)


def signup_setting(**values):
    """Phone Sign-up Settings as the admin saved them (P232)."""
    TABLES['DocType']['Phone Sign-up Settings'] = {'name': 'Phone Sign-up Settings'}
    TABLES.setdefault('Phone Sign-up Settings', {}).setdefault('Phone Sign-up Settings', {}).update(values)


def stored():
    return sorted(os.listdir(STORE)) if os.path.isdir(STORE) else []
fake.db.get_singles_dict = lambda doctype, cast=False: dict(SINGLES)
SINGLES = {}

from erpnext_drive_integrations.phone_app import mobile_signup, signup  # noqa: E402
from erpnext_drive_integrations.phone_app import signup_authentik as authentik  # noqa: E402
from erpnext_drive_integrations.phone_app import signup_rules as rules  # noqa: E402
from erpnext_drive_integrations.custom_hr import presence  # noqa: E402


def on_device(device):
    """The device of this request as presence reads it (`p172_device` on Frappe's local, set by its own check)."""
    presence.frappe.local.p172_device = device


def tearDownModule():
    presence.frappe.local.__dict__.pop('p172_device', None)
    shutil.rmtree(SITE, ignore_errors=True)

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
        self.calls, self.invitations, self.users, self.keys, self.sessions = [], {}, {}, [], []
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
            accepted = {k['pk']: dict({'signed': True}, **({'kind': k.get('kind'), 'public_key_spki': k['spki']}
                                                            if k.get('spki') else {}))
                        for k in self.keys if k.get('accepted') and str(k['user']['pk']) == pk}
            return 200, json.dumps(dict(user, attributes={'app_keys': accepted})).encode()
        if path.startswith('authenticators/admin/all/') and method == 'GET':
            pk = path.split('user=')[1].split('&')[0]
            return 200, json.dumps([{'pk': k['pk'], 'type': 'authentik_stages_authenticator_webauthn.WebAuthnDevice'}
                                    for k in self.keys if str(k['user']['pk']) == pk]).encode()
        if path.startswith('authenticators/admin/webauthn/') and method == 'GET':
            pk = path.split('/')[3]
            key = next((k for k in self.keys if str(k['pk']) == pk), None)
            return (200, json.dumps(key).encode()) if key else (404, b'')
        if path.startswith('core/authenticated_sessions/?') and method == 'GET':
            # Every row, whatever the filter: the ERP must itself keep to the person's own sessions.
            return 200, json.dumps({'results': self.sessions}).encode()
        if path.startswith('core/authenticated_sessions/') and method == 'DELETE':
            uuid = path.split('/')[2]
            before = len(self.sessions)
            self.sessions = [r for r in self.sessions if r['uuid'] != uuid]
            return (204 if len(self.sessions) < before else 404), b''
        if path.startswith('authenticators/admin/webauthn/') and method == 'DELETE':
            pk = path.split('/')[3]
            before = len(self.keys)
            self.keys = [k for k in self.keys if str(k['pk']) != pk]
            return (204 if len(self.keys) < before else 404), b''
        return 404, b''

    def key(self, pk, user_pk, aaguid=AAGUID, accepted=True, spki=None, kind='phone'):
        self.keys.append({'pk': pk, 'user': {'pk': user_pk}, 'aaguid': aaguid, 'accepted': accepted, 'spki': spki,
                          'kind': kind})


def phone_key():
    # A new phone's own EC P-256 key, as the sign-in service keeps its public half (SubjectPublicKeyInfo).
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    private = ec.generate_private_key(ec.SECP256R1())
    spki = base64.b64encode(private.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)).decode()
    return private, spki


def key_proof(private, signup_id, key_pk):
    # API.md, `status`: the new phone signs {signup_id, key_pk} with the key it enrolled (kind new-phone-key).
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    raw = json.dumps({'signup_id': signup_id, 'key_pk': key_pk}).encode()
    signature = private.sign(b'unformat-new-phone-key-v1\n' + raw, ec.ECDSA(hashes.SHA256()))
    text = lambda data: base64.urlsafe_b64encode(data).decode().rstrip('=')
    return text(raw) + '.' + text(signature)


TOKEN = 'token-for-tests-0123456789abcdef'
SERVICE = [None]
_Client = authentik.Client
authentik.Client = lambda url, token, send=None, timeout=15: _Client(url, token, send=SERVICE[0].send)
TOLD, SETTLED = [], []
REAL_SETTLE = signup.settle
def _told(users, doc):
    # P230 guard: a sign-up decision is only ever asked for while the request waits (told_once in the notification
    # service keys on the state Approved, which only the move of tell_moved may use); every test that tells fails here.
    assert doc.state in rules.OPEN, f'a decision asked for in the state {doc.state}'
    TOLD.append((sorted(users), doc.name, doc.state))


signup.tell = _told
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
    fake.db.after_commit, fake.db.after_rollback = Callbacks(), Callbacks()
    shutil.rmtree(STORE, ignore_errors=True)
    QUEUED.clear()
    ACCESS.clear()
    on_device('phone')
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
                  'cell_number': '9876543210', 'employee_name': 'Ravi', 'date_of_birth': '1990-01-02'},
        'EMP-2': {'name': 'EMP-2', 'user_id': None, 'status': 'Active', 'company_email': 'asha@example.com',
                  'cell_number': '91234 56789', 'employee_name': 'Asha', 'date_of_birth': '1990-01-02'},
        'EMP-PM': {'name': 'EMP-PM', 'user_id': 'pm@example.com', 'status': 'Active', 'cell_number': '9000000001', 'date_of_birth': '1990-01-02'},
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
THIRD_INSTALL = 'install-' + 'c' * 40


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
        with mock.patch.object(time, 'time', return_value=time.time()):  # one moment: else a second may pass between the two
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
        # P229: no Frappe File (a System Manager could download that by its address); a store of its own.
        self.assertEqual(TABLES['File'], {})
        self.assertRegex(row['photo'], r'^su-[0-9a-f]{32}\.jpg$', 'a random name, nothing of the person')
        self.assertEqual(stored(), [row['photo']])
        if os.name == 'posix':
            self.assertEqual(os.stat(os.path.join(STORE, row['photo'])).st_mode & 0o777, 0o600)
            self.assertEqual(os.stat(STORE).st_mode & 0o777, 0o700)
        with open(os.path.join(STORE, row['photo']), 'rb') as kept:
            from PIL import Image
            self.assertFalse(Image.open(kept).getexif(), 'no camera metadata')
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
        self.assertIsNone(row['photo'])
        fake.db.commit()
        self.assertEqual(stored(), [], 'the photo is gone after the identity check')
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
        fake.db.commit()
        self.assertEqual(stored(), [])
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
        fake.db.commit()
        self.assertEqual(stored(), [], 'the other request\'s photo is gone too')
        # Closed before any identity check: it reads as waiting, like a request for nobody, until its expiry.
        self.assertEqual(mobile_signup.status(signup_id=other['signup_id'], install_id=OTHER_INSTALL)['state'],
                         'pending_identity')

    def test_expiry_deletes_the_photo_and_an_unused_invitation(self):
        NOW[0] += timedelta(hours=73)
        signup.sweep()
        row = only_request()
        self.assertEqual((row['state'], row['closed_because']), (rules.EXPIRED, 'Not decided in time'))
        self.assertEqual(stored(), [], 'the sweep commits, so the stored photo goes')
        reset()
        self.answer = ask()
        self.name = only_request()['name']
        self.confirm()
        self.approve()
        NOW[0] += timedelta(hours=25)
        signup.sweep()
        self.assertEqual(only_request()['state'], rules.EXPIRED)
        self.assertEqual(SERVICE[0].invitations, {})

    def test_nobody_under_18_or_without_a_date_of_birth_is_approved(self):
        """P421: at the identity check and again at the approval, by the record as it is then."""
        person = TABLES['Employee']['EMP-1']
        for born, code in (('2008-12-03', 'under_18'), (None, 'birth_date_missing')):
            person['date_of_birth'] = born   # the day before the 18th birthday; no date
            self.assertEqual(code_of(self.confirm)[0], code)
            self.assertEqual(only_request()['state'], rules.PENDING)
        person['date_of_birth'] = '2008-12-02'   # 18 today
        self.confirm()
        person['date_of_birth'] = '2008-12-03'
        self.assertEqual(code_of(self.approve)[0], 'under_18')
        self.assertEqual((only_request()['state'], SERVICE[0].invitations), (rules.CONFIRMED, {}))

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
        # Any other file is not refused here: Frappe 16 takes None from a has_permission hook as a refusal.
        self.assertIs(signup.file_permission(types.SimpleNamespace(attached_to_doctype='Item'), 'read', 'x'), True)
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

    def test_an_administrator_without_full_rights_in_daily_work_is_refused_too(self):
        # After the move to custom_hr/full_rights.py `is_superuser` is false for everybody.
        SERVICE[0].users['ravi@example.com'].update(is_superuser=False, groups_obj=[{'name': 'authentik Admins'}])
        self.assertEqual(code_of(self.bootstrap)[0], 'signin_admin_account')
        SERVICE[0].users['ravi@example.com']['groups_obj'] = []
        from erpnext_drive_integrations.custom_hr import full_rights
        with mock.patch.object(full_rights, 'administers', side_effect=lambda user: user == 'ravi@example.com'):
            self.assertEqual(code_of(self.bootstrap)[0], 'signin_admin_account')
        source = Path(signup.__file__).read_text(encoding='utf-8')
        self.assertEqual(source.count('if _signin_administrator(existing, '), 2, 'the first key and the re-key')
        self.assertNotIn("if existing.get('is_superuser')", source)

    def test_nobody_under_18_is_the_founding_one_either(self):
        TABLES['Employee']['EMP-1']['date_of_birth'] = '2008-12-03'   # P421: 18 tomorrow
        self.assertEqual(code_of(self.bootstrap)[0], 'under_18')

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

    def test_a_matched_re_key_shows_no_photo_once_expired_or_for_an_inactive_person_review_1(self):
        _, name = self.passed()
        row = TABLES['Phone Sign-up Request'][name]
        stream = lambda: (as_user('pm@example.com'), mobile_signup.photo(name))[1]
        self.assertEqual(stream().mimetype, 'image/jpeg')
        self.assertTrue(signup.may_see_photo(signup.lock(name), ['confirm_rekey']))
        row['expires_at'] = NOW[0] - timedelta(seconds=1)
        self.assertFalse(signup.may_see_photo(signup.lock(name), ['confirm_rekey']), 'expired')
        self.assertEqual(code_of(stream)[0], 'not_allowed')
        row['expires_at'] = NOW[0] + timedelta(hours=1)
        TABLES['Employee']['EMP-1']['status'] = 'Left'
        self.assertFalse(signup.may_see_photo(signup.lock(name), ['confirm_rekey']), 'not active')
        self.assertEqual(code_of(stream)[0], 'not_allowed')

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
        fake.db.commit()
        self.assertEqual(stored(), [], 'deleted at the confirmation')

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

    def face_args(self, answer, cue, **other):
        return dict(dict(signup_id=answer['signup_id'], install_id=INSTALL, nonce=cue['nonce'], photo=face_photo(),
                         cue_photo=face_photo(turn=60 if cue['action'] == 'turn_left' else -60),
                         request_id='same-face-request-01'), **other)

    def test_a_face_request_id_with_other_content_is_refused_and_spends_nothing(self):
        answer = self.ask()
        args = self.face_args(answer, self.cue(answer))
        self.assertEqual(mobile_signup.rekey_face(**args)['state'], 'face_matched')
        other = self.ask(install=INSTALL)
        waiting = self.cue(other)  # a second re-key of this install, its cue not used yet
        before = dict(fake.cache.store)
        slept = []
        _sleep, signup.time.sleep = signup.time.sleep, slept.append
        signup.MIN_ANSWER_SECONDS = 1.5
        try:
            for change in ({'photo': face_photo(person=200)}, {'cue_photo': face_photo()}, {'nonce': 'n' * 24},
                           {'photo': None}, {'photo': args['cue_photo'], 'cue_photo': args['photo']},
                           self.face_args(other, waiting)):
                fake.local.form_dict = {'photo': 'x', 'cue_photo': 'y'}
                self.assertEqual(code_of(lambda: mobile_signup.rekey_face(**dict(args, **change)))[0],
                                 'request_id_mismatch', sorted(change))
                self.assertEqual(fake.local.form_dict, {}, 'the photos never reach a log')
        finally:
            signup.time.sleep, signup.MIN_ANSWER_SECONDS = _sleep, 0
        self.assertEqual(len(slept), 6)
        self.assertTrue(all(1 < s <= 1.5 for s in slept), 'the same minimum time as every answer')
        spent = {k for k in fake.cache.store if fake.cache.store[k] != before.get(k)}
        self.assertFalse([k for k in spent if ':face:' not in k], 'no try, cue or kept answer touched')
        self.assertEqual(self.face(other, cue=waiting)['state'], 'face_matched', 'the waiting cue is still good')
        self.assertTrue(mobile_signup.rekey_face(**args)['repeated'], 'the true repeat still gets the first answer')

    def test_the_kept_face_answer_holds_a_digest_and_never_a_photo(self):
        answer = self.ask()
        args = self.face_args(answer, self.cue(answer))
        mobile_signup.rekey_face(**args)
        key = rules.repeat_key(signup.secret(), rules.install_hash(INSTALL), 'rekey-face:' + args['request_id'])
        kept = json.loads(fake.cache.store[key])
        self.assertEqual(sorted(kept), ['answer', 'digest'])
        self.assertRegex(kept['digest'], r'^[0-9a-f]{64}$')
        self.assertEqual(kept['answer'], {'signup_id': answer['signup_id'], 'state': 'face_matched'})

    def test_a_face_answer_kept_before_the_update_is_still_repeated(self):
        answer = self.ask()
        args = self.face_args(answer, self.cue(answer))
        first = mobile_signup.rekey_face(**args)
        key = rules.repeat_key(signup.secret(), rules.install_hash(INSTALL), 'rekey-face:' + args['request_id'])
        fake.cache.store[key] = json.dumps(first)  # the shape before: the answer alone
        self.assertEqual(mobile_signup.rekey_face(**args), dict(first, repeated=True))

    def test_a_refused_face_check_keeps_nothing_for_a_person_and_for_nobody_alike(self):
        nobody = self.ask(email='nobody@example.com', mobile='9000000999')
        for answer in (self.ask(), nobody):
            for photo, code in ((face_photo(person=200), 'face_not_matched'), (face_photo(live=20), 'not_live')):
                args = self.face_args(answer, self.cue(answer), photo=photo)
                self.assertEqual(code_of(lambda: mobile_signup.rekey_face(**args))[0], code,
                                 'the same request ID after a refusal is a new try, never a mismatch')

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


class Response:
    """werkzeug's Response, as the stream uses it (werkzeug is not installed off a bench)."""
    def __init__(self, body, status=200, mimetype=None):
        self.body, self.status, self.mimetype, self.headers = body, status, mimetype, {}

    def get_data(self):
        return self.body


try:
    import werkzeug.wrappers  # noqa: F401
except ImportError:
    _wrappers = types.ModuleType('werkzeug.wrappers')
    _wrappers.Response = Response
    sys.modules.setdefault('werkzeug', types.ModuleType('werkzeug'))
    sys.modules['werkzeug.wrappers'] = _wrappers


class PhotoStore(unittest.TestCase):
    """P229 (#225): the sign-up photo is no Frappe File: a random name in a private store, read only through the
    stream (or `detail`, for the apps of today) by the one who confirms, on the key phone; deleted at the decision,
    and by the orphan purge; the patch moves the older File photos."""

    def setUp(self):
        reset()
        self.answer = ask()
        self.name = only_request()['name']

    def stream(self, user='pm@example.com', name=None):
        as_user(user)
        return mobile_signup.photo(name or self.name)

    def test_the_field_holds_only_a_name_at_a_level_no_role_reads(self):
        meta = json.loads((Path(__file__).resolve().parents[1] / 'erpnext_drive_integrations/phone_app/doctype/'
                           'phone_sign_up_request/phone_sign_up_request.json').read_text(encoding='utf-8'))
        field = next(f for f in meta['fields'] if f['fieldname'] == 'photo')
        self.assertEqual((field['fieldtype'], field.get('permlevel'), field.get('hidden')), ('Data', 1, 1),
                         'not an Attach field (Frappe would make a File of it), and nobody reads the name')
        self.assertFalse([p for p in meta['permissions'] if p.get('permlevel', 0) >= 1])

    def test_only_names_of_our_own_form_become_paths(self):
        for bad in (None, '', '../site_config.json', '/etc/passwd', 'su-' + 'a' * 32 + '.jpg/../x',
                    'su-' + 'A' * 32 + '.jpg', 'su-' + 'a' * 31 + '.jpg', '/private/files/signup-0123456789abcdef.jpg'):
            self.assertIsNone(signup.photo_path(bad), bad)
        self.assertEqual(signup.photo_path(only_request()['photo']), os.path.join(STORE, only_request()['photo']))

    def test_the_confirmer_streams_it_on_the_key_phone_unstored_and_logged(self):
        answer = self.stream()
        with open(os.path.join(STORE, only_request()['photo']), 'rb') as kept:
            self.assertEqual(answer.get_data(), kept.read())
        self.assertEqual(answer.mimetype, 'image/jpeg')
        self.assertEqual(answer.headers['Cache-Control'], 'no-store, private')
        self.assertEqual(answer.headers['X-Content-Type-Options'], 'nosniff')
        self.assertNotIn(self.name, answer.headers['Content-Disposition'])
        self.assertEqual(ACCESS, [{'doctype': 'Phone Sign-up Request', 'document': self.name,
                                   'method': 'phone_signup_photo', 'file_type': 'jpg'}], 'each view in the Access Log')
        self.assertEqual(QUEUED, [], 'P232: no job of ours; Frappe stores the Access Log itself')

    def test_nobody_else_and_no_other_device_streams_it(self):
        on_device('tablet')
        self.assertEqual(code_of(self.stream)[0], 'phone_only')
        on_device(None)
        self.assertEqual(code_of(self.stream)[0], 'phone_only', 'a computer, an API key')
        on_device('phone')
        for user in ('admin@example.com', 'sup@example.com', 'ravi@example.com', 'hrhead@example.com'):
            self.assertEqual(code_of(lambda: self.stream(user))[0], 'not_allowed', user)
        self.assertEqual(code_of(lambda: self.stream(name='PSU-2026-99999'))[0], 'not_allowed',
                         'the same as for a request that exists')
        self.assertEqual(ACCESS, [], 'a refused view is no view')

    def test_an_expired_request_or_an_inactive_person_shows_no_photo_before_the_sweep_review_1(self):
        row = only_request()
        self.assertTrue(signup.may_see_photo(signup.lock(self.name), ['confirm_identity']))
        row['expires_at'] = NOW[0] - timedelta(seconds=1)
        self.assertFalse(signup.may_see_photo(signup.lock(self.name), ['confirm_identity']), 'expired')
        self.assertEqual(code_of(self.stream)[0], 'not_allowed')
        row['expires_at'] = NOW[0] + timedelta(hours=1)
        TABLES['User']['ravi@example.com']['enabled'] = 0
        self.assertFalse(signup.may_see_photo(signup.lock(self.name), ['confirm_identity']), 'not active')
        self.assertEqual(code_of(self.stream)[0], 'not_allowed')
        self.assertEqual(ACCESS, [], 'no view')

    def test_after_the_decision_nobody_streams_it_and_it_is_deleted_at_the_commit(self):
        key = only_request()['photo']
        as_user('pm@example.com')
        signup.confirm_identity(self.name, check_code=self.answer['check_code'], id_document='Aadhaar',
                                phone_list_seen=1, version=version(self.name))
        self.assertEqual(stored(), [key], 'kept until the decision is committed (a rollback keeps the request)')
        fake.db.commit()
        self.assertEqual(stored(), [])
        self.assertEqual(code_of(self.stream)[0], 'not_allowed')

    def test_a_missing_copy_is_no_photo(self):
        os.remove(os.path.join(STORE, only_request()['photo']))
        self.assertEqual(code_of(self.stream)[0], 'no_photo')
        as_user('pm@example.com')
        item = signup.detail(self.name)
        self.assertFalse(item['has_photo'])
        self.assertNotIn('photo', item)

    def test_views_are_rate_limited_per_person_the_stream_and_detail_apart(self):
        values = signup.settings()
        self.assertEqual((values['photo_views_per_hour'], values['photo_detail_views_per_hour']), (30, 60))
        signup_setting(photo_views_per_hour=5, photo_detail_views_per_hour=30)
        for _ in range(5):
            self.stream()
        self.assertEqual(code_of(self.stream)[0], 'rate_limited', 'the admin\'s number, not a fixed one')
        as_user('pm@example.com')
        self.assertTrue(signup.detail(self.name).get('photo'), 'P232: detail has its own count; a refreshing app '
                        'never uses up the stream\'s')
        for _ in range(29):
            signup.detail(self.name)
        logged = len(ACCESS)
        item = signup.detail(self.name)
        self.assertEqual((item['has_photo'], 'photo' in item, len(ACCESS)), (True, False, logged),
                         'over its count detail leaves only the photo out, and logs no view')
        self.assertEqual(code_of(self.stream)[0], 'rate_limited', 'the stream still refuses')

    def test_a_view_the_access_log_cannot_take_detail_leaves_out_the_stream_refuses_p232(self):
        def broken(**kwargs):
            raise RuntimeError('the Access Log queue is down')
        errors = []
        with mock.patch.object(_access_log, 'make_access_log', side_effect=broken), \
                mock.patch.object(fake, 'log_error', side_effect=lambda **kw: errors.append(kw), create=True):
            as_user('pm@example.com')
            item = signup.detail(self.name)
            self.assertEqual((item['has_photo'], 'photo' in item, item['name']), (True, False, self.name),
                             'the request still opens, without the photo')
            self.assertEqual([e['title'] for e in errors],
                             ['Phone sign-up: a photo view could not be written in the Access Log'])
            self.assertNotIn('ravi', json.dumps(errors, default=str).lower(), 'no personal data in the error')
            with self.assertRaises(RuntimeError):
                self.stream()
        self.assertEqual(ACCESS, [])

    def test_detail_keeps_the_data_url_for_todays_apps_only_on_the_key_phone(self):
        as_user('pm@example.com')
        item = signup.detail(self.name)
        self.assertTrue(item['has_photo'])
        self.assertTrue(item['photo'].startswith('data:image/jpeg;base64,'))
        self.assertEqual(len(ACCESS), 1, 'a view: logged')
        on_device('tablet')
        item = signup.detail(self.name)
        self.assertTrue(item['has_photo'])
        self.assertNotIn('photo', item, 'off the key phone: no photo')
        on_device('phone')
        as_user('admin@example.com')
        item = signup.detail(self.name)
        self.assertFalse(item['has_photo'])
        self.assertNotIn('photo', item, 'the admin never sees it')

    def test_a_rolled_back_save_leaves_no_photo(self):
        before = stored()
        fake.db.after_rollback.run()
        self.assertEqual(stored(), [], 'the write is undone with the transaction')
        self.assertEqual(len(before), 1)

    def test_a_failed_request_leaves_no_photo(self):
        reset()
        _make = signup._make

        def broken(*args):
            signup.write_photo(args[-1], b'\xff\xd8\xffjpeg')
            raise RuntimeError('database gone')
        signup._make = broken
        try:
            ask()
        finally:
            signup._make = _make
        self.assertEqual(stored(), [])

    def test_the_orphan_purge_deletes_only_old_photos_no_request_names(self):
        named = only_request()['photo']
        old, new = signup.photo_file_name(), signup.photo_file_name()
        for key in (old, new):
            signup.write_photo(key, b'\xff\xd8\xffjpeg')
        foreign = os.path.join(STORE, 'notes.txt')
        with open(foreign, 'w') as out:
            out.write('not ours')
        hour_ago = time.time() - 2 * 3600
        for key in (named, old, 'notes.txt'):
            os.utime(os.path.join(STORE, key), (hour_ago, hour_ago))
        self.assertEqual(signup.remove_orphans(), 1)
        self.assertEqual(stored(), sorted([named, new, 'notes.txt']), 'named, too new to judge, or not ours: kept')
        signup_setting(photo_orphan_hours=3)
        signup.write_photo(old, b'\xff\xd8\xffjpeg')
        os.utime(os.path.join(STORE, old), (hour_ago, hour_ago))
        self.assertEqual(signup.remove_orphans(), 0, 'P232: two hours is younger than the admin\'s three')
        signup_setting(photo_orphan_hours=1)
        self.assertEqual(signup.remove_orphans(), 1)
        NOW[0] += timedelta(minutes=5)
        os.utime(os.path.join(STORE, new), (hour_ago, hour_ago))
        signup.sweep()
        self.assertEqual(stored(), sorted([named, 'notes.txt']), 'the sweep purges too')

    def test_the_file_hook_stays_on(self):
        hooks = (Path(__file__).resolve().parents[1] / 'erpnext_drive_integrations/hooks.py').read_text(encoding='utf-8')
        self.assertIn('"erpnext_drive_integrations.phone_app.signup.file_permission"', hooks)
        self.assertIs(signup.file_permission({'attached_to_doctype': 'Phone Sign-up Request'}), False)
        self.assertIs(signup.file_permission({'attached_to_doctype': 'Item'}), True)


class PhotoPatch(unittest.TestCase):
    """The patch that moves the older requests' File photos into the store: copies first, committed, then deletes."""

    def setUp(self):
        reset()
        self.events = []
        fake.db.sql = lambda query, as_dict=False: [dict(r) for r in TABLES['Phone Sign-up Request'].values()]
        fake.db.delete = lambda doctype, filters: [TABLES.get(doctype, {}).pop(n) for n in
                                                   [r['name'] for r in fake.db.rows(doctype, filters)]]
        self._commit, self._delete = DB.commit, Doc.delete
        DB.commit = lambda db: (self.events.append('commit'), self._commit(db))
        Doc.delete = lambda doc, **k: (self.events.append('delete'), self._delete(doc, **k))
        from erpnext_drive_integrations.phone_app.patches import signup_photos_private
        self.patch = signup_photos_private

    def tearDown(self):
        DB.commit, Doc.delete = self._commit, self._delete

    def old_request(self, state, content=b'\xff\xd8\xffold'):
        COUNTER[0] += 1
        name = f'PSU-OLD-{COUNTER[0]}'
        url = f'/private/files/signup-{COUNTER[0]:016x}.jpg'
        TABLES['Phone Sign-up Request'][name] = {'name': name, 'doctype': 'Phone Sign-up Request', 'state': state,
                                                 'photo': url}
        TABLES['File'][f'F-{name}'] = {'name': f'F-{name}', 'doctype': 'File', 'attached_to_doctype': 'Phone Sign-up Request',
                                       'attached_to_name': name, 'file_url': url, 'content': content}
        TABLES.setdefault('Comment', {})[f'C-{name}'] = {'name': f'C-{name}', 'comment_type': 'Attachment',
                                                         'reference_doctype': 'Phone Sign-up Request'}
        return name

    def test_waiting_photos_move_the_rest_are_deleted_and_a_rerun_changes_nothing(self):
        waiting, rekey, closed = (self.old_request(rules.PENDING), self.old_request(rules.FACE_MATCHED, b'rk'),
                                  self.old_request(rules.REFUSED))
        TABLES['File']['F-other'] = {'name': 'F-other', 'doctype': 'File', 'attached_to_doctype': 'Item', 'attached_to_name': 'I'}
        self.patch.execute()
        rows = TABLES['Phone Sign-up Request']
        for name, content in ((waiting, b'\xff\xd8\xffold'), (rekey, b'rk')):
            self.assertRegex(rows[name]['photo'], r'^su-[0-9a-f]{32}\.jpg$')
            with open(os.path.join(STORE, rows[name]['photo']), 'rb') as kept:
                self.assertEqual(kept.read(), content)
        self.assertIsNone(rows[closed]['photo'], 'a decided request\'s photo is not copied')
        self.assertEqual(list(TABLES['File']), ['F-other'], 'every sign-up File is gone, nothing else')
        self.assertEqual(TABLES['Comment'], {})
        self.assertLess(self.events.index('commit'), self.events.index('delete'), 'copies committed before deletes')
        moved = (stored(), dict(rows))
        self.patch.execute()
        self.assertEqual((stored(), dict(rows)), moved, 'safe to run again')

    def test_a_new_phone_accepted_at_once_keeps_its_photo_inside_its_undo_window_only(self):
        inside, past = self.old_request(rules.ENROLLED, b'in'), self.old_request(rules.APPROVED, b'past')
        rows = TABLES['Phone Sign-up Request']
        for name, until in ((inside, NOW[0] + timedelta(hours=1)), (past, NOW[0] - timedelta(seconds=1))):
            rows[name].update(kind=rules.REKEY, rekey_confirmer_role=rules.AUTO, rekey_undo_until=until)
        self.patch.execute()
        with open(os.path.join(STORE, rows[inside]['photo']), 'rb') as kept:
            self.assertEqual(kept.read(), b'in', 'the Undo safeguard keeps its photo')
        self.assertIsNone(rows[past]['photo'], 'past its Undo window: not copied')
        self.assertEqual(stored(), [rows[inside]['photo']])
        self.assertEqual(TABLES['File'], {})

    def test_a_stop_after_the_copies_loses_no_photo(self):
        waiting = self.old_request(rules.PENDING)
        Doc.delete = lambda doc, **k: (_ for _ in ()).throw(RuntimeError('stopped'))
        with self.assertRaises(RuntimeError):
            self.patch.execute()
        key = TABLES['Phone Sign-up Request'][waiting]['photo']
        self.assertEqual(stored(), [key])
        Doc.delete = self._delete
        self.patch.execute()
        self.assertEqual((TABLES['Phone Sign-up Request'][waiting]['photo'], stored(), TABLES['File']), (key, [key], {}))


class FakeNotices:
    """The notification service as the sign-up uses it (P230): one open decision per person and thing; `resolve` keeps
    the items made for the state the thing is in now."""
    RECORD, DECIDE = 'Notification Record', 'decide'

    def notify(self, users, kind, doctype, name, reason=None, state=None):
        for user in sorted(set(users)):
            key = f'{kind}|{doctype}|{name}|{user}'
            if any(r['open_key'] == key for r in TABLES['Notification Record'].values()):
                continue
            record = f'NR-{len(TABLES["Notification Record"]) + 1}'
            TABLES['Notification Record'][record] = {
                'name': record, 'user': user, 'kind': kind, 'reason': reason, 'state': state or '',
                'reference_doctype': doctype, 'reference_name': name, 'open_key': key}

    def resolve(self, doctype, name, current_state=None):
        for r in TABLES['Notification Record'].values():
            if r['reference_name'] == name and r['open_key'] and (current_state is None or r['state'] != current_state):
                r['open_key'] = None


class AutoAccept(Rekey):
    """P217 (S10, Q26): a new phone started from its own fresh passkey sign-in is accepted at once after the server's
    face check, and its confirmers may undo it. These fail if it is accepted without a fresh sign-in, for a suspended
    person, an admin or someone who never had a key; below the automatic line or with a passkey that does not count
    (O5); without someone to undo it; if the photo outlives the Undo window (O9); or if Undo leaves the new key, the
    sessions or the send-only token (O7), or works for someone else, late or without a reason."""

    def setUp(self):
        super().setUp()
        from unittest import mock
        from erpnext_drive_integrations.custom_hr import presence
        from erpnext_drive_integrations.custom_hr import signin_service
        from erpnext_drive_integrations.portal import phone_signout
        self.signin = [int(time.time()) - 60, ['hybrid']]
        self.ended = []

        def everything(user):       # its own tests: test_phone_signout
            try:
                signin_service.end_sessions(user)
                return True
            except signin_service.Unavailable:
                return False
        for patch in (mock.patch.object(phone_signout, 'end_everything', side_effect=everything),
                      mock.patch.object(signup, '_sign_in', side_effect=lambda: tuple(self.signin)),
                      mock.patch.object(presence, 'end_all_sessions', side_effect=self.ended.append)):
            patch.start()
            self.addCleanup(patch.stop)
        self.mock = mock
        TABLES['Notification Record'] = {}
        notices = FakeNotices()
        self.notices = lambda: notices
        for patch in (mock.patch.object(signup, '_notices', side_effect=lambda: (notices, notices)),
                      mock.patch.object(signup, 'settle', side_effect=REAL_SETTLE)):
            patch.start()
            self.addCleanup(patch.stop)

    def inbox(self, name, open_only=True):
        return sorted((r for r in TABLES['Notification Record'].values() if r['reference_name'] == name
                       and (r['open_key'] or not open_only)), key=lambda r: r['user'])

    def test_every_recorded_confirmer_gets_one_inbox_item_the_admin_none_p230(self):
        answer, name = self.started()
        self.face(answer)
        row = TABLES['Phone Sign-up Request'][name]
        confirmers = sorted(signup.recorded_confirmers(row))
        self.assertGreater(len(confirmers), 1, 'the project manager and the HR Head at least')
        self.assertNotIn('admin@example.com', confirmers)
        items = self.inbox(name)
        self.assertEqual([r['user'] for r in items], confirmers, 'one each, nobody else, never the admin as such')
        self.assertEqual({(r['kind'], r['reason'], r['state']) for r in items}, {('decide', 'verify', rules.APPROVED)})
        self.assertFalse([r for r in TABLES['Notification Log'].values() if r.get('document_name') == name],
                         'no bell notice any more')
        fake.session.user = 'Guest'
        mobile_signup.status(signup_id=answer['signup_id'], install_id=INSTALL)
        SERVICE[0].key('new-key', 7)
        NOW[0] += timedelta(minutes=1)
        mobile_signup.status(signup_id=answer['signup_id'], install_id=INSTALL)
        self.assertEqual(TABLES['Phone Sign-up Request'][name]['state'], rules.ENROLLED)
        self.assertEqual(len(self.inbox(name)), len(confirmers), 'the enrolment leaves them open for the Undo')
        signup.sweep()
        self.assertEqual(len(self.inbox(name, open_only=False)), len(confirmers), 'no second item on a sweep')

    def test_the_undo_closes_every_inbox_item_p230(self):
        answer, name = self.started()
        self.face(answer)
        self.assertTrue(self.inbox(name))
        self.undo(name)
        self.assertEqual(self.inbox(name), [])

    def test_the_end_of_the_undo_window_closes_them_once_p230(self):
        answer, name = self.started()
        self.face(answer)
        fake.session.user = 'Guest'
        mobile_signup.status(signup_id=answer['signup_id'], install_id=INSTALL)
        SERVICE[0].key('new-key', 7)
        NOW[0] += timedelta(minutes=1)
        mobile_signup.status(signup_id=answer['signup_id'], install_id=INSTALL)
        self.assertEqual(TABLES['Phone Sign-up Request'][name]['state'], rules.ENROLLED)
        count = len(self.inbox(name))
        NOW[0] += timedelta(hours=71)
        signup.sweep()
        self.assertEqual(len(self.inbox(name)), count, 'still open inside the window')
        NOW[0] += timedelta(hours=2)
        signup.sweep()
        self.assertEqual(self.inbox(name), [])
        self.assertEqual(signup.close_moved(), 0, 'a repeat sweep finds nothing to do')
        self.assertEqual(len(self.inbox(name, open_only=False)), count, 'and makes no new item')

    def test_an_admin_refusing_the_accepted_phone_closes_the_items_p230(self):
        answer, name = self.started()
        self.face(answer)
        self.assertTrue(self.inbox(name))
        as_user('admin@example.com')
        signup.refuse_request(name, 'Not this person', version(name))
        self.assertEqual(TABLES['Phone Sign-up Request'][name]['state'], rules.REFUSED)
        self.assertEqual(self.inbox(name), [])

    def test_approved_requests_that_cannot_be_undone_close_their_items_p230(self):
        _, confirmed = self.passed()
        self.notices().notify(['hrhead@example.com'], 'decide', signup.DOCTYPE, confirmed, state=rules.APPROVED)
        self.confirm(confirmed)
        self.assertEqual(TABLES['Phone Sign-up Request'][confirmed]['state'], rules.APPROVED)
        self.assertEqual(self.inbox(confirmed), [], 'a re-key a person confirmed has no Undo window')
        for state in (rules.APPROVED, rules.ENROLLED):
            TABLES['Phone Sign-up Request']['PSU-FIRST']['state'] = state
            self.notices().notify(['pm@example.com'], 'decide', signup.DOCTYPE, 'PSU-FIRST', state=rules.APPROVED)
            signup.settle(signup.lock('PSU-FIRST'))
            self.assertEqual(self.inbox('PSU-FIRST'), [], f'a first phone, {state}')

    def test_the_sweep_closes_the_items_of_a_request_that_is_gone_and_one_failure_stops_nothing_p230(self):
        answer, name = self.started()
        self.face(answer)
        self.notices().notify(['pm@example.com'], 'decide', signup.DOCTYPE, 'PSU-GONE', state=rules.APPROVED)
        NOW[0] += timedelta(hours=73)
        _, other = self.passed(install='install-2' + 'c' * 40)
        broken = TABLES['Phone Sign-up Request'][other]
        broken.update(state=rules.APPROVED, kind=rules.REKEY, rekey_undo_until=NOW[0] - timedelta(hours=1))
        self.notices().notify(['pm@example.com'], 'decide', signup.DOCTYPE, other, state=rules.APPROVED)
        real = signup.settle
        with self.mock.patch.object(signup, 'settle',
                                    side_effect=lambda doc: (_ for _ in ()).throw(RuntimeError('stopped'))
                                    if doc.name == other else real(doc)):
            self.assertEqual(signup.close_moved(), 2, 'the gone request and the ended window, not the broken one')
        self.assertEqual((self.inbox('PSU-GONE'), self.inbox(name)), ([], []))
        self.assertEqual(len(self.inbox(other)), 1, 'tried again at the next sweep')
        self.assertEqual(signup.close_moved(), 1)
        self.assertEqual(self.inbox(other), [])

    def test_the_push_carries_no_name_p230(self):
        from erpnext_drive_integrations.mobile_push import rules as push_rules
        data = push_rules.message('token', 'decide', about='signup', mark='m-1')['message']['data']
        self.assertFalse({'ravi', 'Ravi', 'Ravi Kumar', 'ravi@example.com'} & set(map(str, data.values())))
        self.assertEqual(set(data), {'v', 'kind', 'about', 'mark'})

    def start(self, install=INSTALL, reason='new_phone', request_id=None):
        as_user('ravi@example.com')
        return mobile_signup.rekey_start(reason=reason, install_id=install,
                                         request_id=request_id or ('rs-' + str(time.time_ns()) + 'x' * 8))

    def started(self, **kw):
        answer = self.start(**kw)
        row = next(r for r in self.rekeys() if r['signup_hash'] == rules.signup_hash(answer['signup_id']))
        return answer, row['name']

    def undo(self, name, user='pm@example.com', reason='not this person at all'):
        as_user(user)
        return mobile_signup.rekey_undo(name=name, reason=reason, request_id='ru-' + str(time.time_ns()) + 'x' * 8)

    def test_the_undo_photo_streams_only_to_a_confirmer_on_the_key_phone_within_the_window(self):
        answer, name = self.started()
        self.face(answer)
        stream = lambda user='pm@example.com': (as_user(user), mobile_signup.photo(name))[1]
        self.assertEqual(stream().mimetype, 'image/jpeg', 'the recorded confirmer, in the Undo window')
        self.assertEqual(code_of(lambda: stream('sup@example.com'))[0], 'not_allowed')
        on_device('tablet')
        self.assertEqual(code_of(stream)[0], 'phone_only')
        on_device('phone')
        NOW[0] += timedelta(hours=72, seconds=1)
        self.assertTrue(TABLES['Phone Sign-up Request'][name]['photo'], 'not yet swept')
        self.assertEqual(code_of(stream)[0], 'not_allowed', 'past the Undo window, before the sweep')

    def test_the_undo_photo_is_hidden_once_the_person_is_inactive_owner_12_december(self):
        answer, name = self.started()
        self.face(answer)
        as_user('pm@example.com')
        self.assertTrue(signup.detail(name)['has_photo'])
        TABLES['Employee']['EMP-1']['status'] = 'Left'
        as_user('pm@example.com')
        item = signup.detail(name)
        self.assertEqual((item['has_photo'], 'photo' in item), (False, False), 'deactivated: no photo in detail')
        self.assertEqual(code_of(lambda: (as_user('pm@example.com'), mobile_signup.photo(name)))[0], 'not_allowed')

    def test_a_fresh_sign_in_and_a_match_at_the_line_accept_at_once(self):
        answer, name = self.started()
        self.assertEqual(answer['state'], 'face_needed')
        row = TABLES['Phone Sign-up Request'][name]
        self.assertEqual((row['rekey_signed_in'], json.loads(row['signin_amr'])), (1, ['hybrid']))
        self.assertEqual(self.face(answer)['state'], 'approved')
        row = TABLES['Phone Sign-up Request'][name]
        self.assertEqual((row['state'], row['rekey_confirmer_role'], row['rekey_confirmed_by']),
                         (rules.APPROVED, 'auto', None))
        self.assertEqual(row['rekey_undo_until'], NOW[0] + timedelta(hours=72))
        self.assertEqual([r['user'] for r in self.inbox(name)], sorted(signup.recorded_confirmers(row)),
                         'P230: every recorded confirmer in the Inbox')
        self.assertIn(row['photo'], stored(), 'the straight photo is kept for the Undo window (P229: no File)')
        self.assertEqual(TABLES['File'], {})
        fake.session.user = 'Guest'
        self.assertIn('invitation_url', mobile_signup.status(signup_id=answer['signup_id'], install_id=INSTALL))
        as_user('pm@example.com')
        item = signup.detail(name)
        self.assertEqual(item['actions'], ['undo'])
        self.assertTrue(item['photo'].startswith('data:image/jpeg;base64,'))
        self.assertIn(name, [i['name'] for i in signup.pending()['items']])

    def test_a_stale_sign_in_and_the_wrong_people_are_refused_before_anything_is_made(self):
        TABLES['Phone Sign-up Settings'] = {'Phone Sign-up Settings': {'requests_per_install_day': 20}}
        self.signin[0] = int(time.time()) - 11 * 60
        self.assertEqual(code_of(self.start)[0], 'signin_too_old')
        self.signin[0] = int(time.time()) - 60
        from erpnext_drive_integrations.custom_hr import presence
        with self.mock.patch.object(presence, 'suspended', return_value=True):
            self.assertEqual(code_of(self.start)[0], 'key_suspended')
        ROLES['ravi@example.com'] = ['System Manager']
        self.assertEqual(code_of(self.start)[0], 'signin_admin_account')
        ROLES['ravi@example.com'] = []
        TABLES['Employee']['EMP-1']['status'] = 'Left'
        self.assertEqual(code_of(self.start)[0], 'person_inactive')
        TABLES['Employee']['EMP-1']['status'] = 'Active'
        TABLES['Phone Sign-up Request'].pop('PSU-FIRST')
        self.assertEqual(code_of(self.start)[0], 'not_allowed', 'never had a key')
        self.assertEqual(self.rekeys(), [])
        with self.mock.patch.object(signup, '_sign_in', return_value=None):
            self.assertEqual(code_of(self.start)[0], 'signin_too_old')
        as_user('Guest')
        self.assertEqual(code_of(lambda: mobile_signup.rekey_start(reason='new_phone', install_id=INSTALL,
                                                                   request_id='rs-' + 'g' * 20))[0], 'not_signed_in')

    def test_switched_off_it_is_refused_and_the_open_re_key_stays(self):
        SINGLES['rekey_auto'] = 0
        TABLES['Phone Sign-up Settings'] = {'Phone Sign-up Settings': {'rekey_auto': 0}}
        self.assertEqual(code_of(self.start)[0], 'rekey_auto_off')

    def test_below_the_automatic_line_it_waits_for_the_project_manager(self):
        # 0.58: above the re-key line (0.55), below the automatic line (0.60).
        self.faces.templates['EMP-1']['registration'] = [[0.58, (1 - 0.58 ** 2) ** 0.5, 0.0]]
        answer, name = self.started()
        self.assertEqual(self.face(answer)['state'], 'face_mismatch_review')
        row = TABLES['Phone Sign-up Request'][name]
        self.assertEqual(row['state'], rules.FACE_MATCHED)
        self.assertIn((['pm@example.com'], name, rules.FACE_MATCHED), TOLD)
        self.assertEqual(self.confirm(name)['confirmer_role'], 'project_manager')

    def test_a_synced_passkey_or_a_qr_sign_in_counts_and_the_way_is_recorded_O5(self):
        # The owner, 11 December 2026 on #225: both. The face match on the server is always needed (other tests).
        self.signin[1] = ['hwk', 'mfa']  # a synced passkey on the new phone: no cross-device mark
        answer, name = self.started()
        self.assertEqual(self.face(answer)['state'], 'approved')
        self.assertEqual(TABLES['Phone Sign-up Request'][name]['rekey_signin_way'], rules.SIGNIN_SYNCED)
        TABLES['Phone Sign-up Settings'] = {'Phone Sign-up Settings': {'rekey_auto_passkey': 1}}
        self.signin[1] = ['hwk', 'mfa']
        answer, name = self.started(install=OTHER_INSTALL)
        self.assertEqual(self.face(answer, install=OTHER_INSTALL)['state'], 'face_matched', '1: the QR sign-in only')

    def test_a_sign_in_without_amr_is_recorded_unknown_and_goes_to_the_project_manager_O5(self):
        self.signin[1] = []
        answer, name = self.started()
        self.assertEqual(self.face(answer)['state'], 'face_matched')
        row = TABLES['Phone Sign-up Request'][name]
        self.assertEqual((row['state'], row['rekey_signin_way']), (rules.FACE_MATCHED, rules.SIGNIN_UNKNOWN))

    def test_a_password_or_one_time_code_sign_in_is_unknown_and_goes_to_the_project_manager_O5(self):
        for amr, install in ((['pwd'], INSTALL), (['otp', 'mfa'], OTHER_INSTALL)):
            self.signin[1] = amr
            answer, name = self.started(install=install)
            self.assertEqual(self.face(answer, install=install)['state'], 'face_matched', amr)
            row = TABLES['Phone Sign-up Request'][name]
            self.assertEqual((row['state'], row['rekey_signin_way']), (rules.FACE_MATCHED, rules.SIGNIN_UNKNOWN), amr)

    def test_a_qr_sign_in_through_the_old_phone_is_recorded_hybrid_O5(self):
        answer, name = self.started()  # the default sign-in here carries `hybrid`
        self.assertEqual(self.face(answer)['state'], 'approved')
        self.assertEqual(TABLES['Phone Sign-up Request'][name]['rekey_signin_way'], rules.SIGNIN_HYBRID)

    def test_nobody_to_undo_it_no_accept_at_once(self):
        TABLES['Field Site Member'].pop('m1')
        for user in ('hrhead@example.com',):
            ROLES[user] = []
        TABLES['Has Role'] = {}
        answer, name = self.started()
        self.assertEqual(self.face(answer)['state'], 'face_matched')
        self.assertEqual(TABLES['Phone Sign-up Request'][name]['state'], rules.FACE_MATCHED)

    def test_a_sign_in_service_that_refuses_leaves_it_to_the_project_manager(self):
        SERVICE[0].fail = 'core/users'
        answer, name = self.started()
        self.assertEqual(self.face(answer)['state'], 'face_matched')
        self.assertEqual(TABLES['Phone Sign-up Request'][name]['state'], rules.FACE_MATCHED)
        self.assertNotIn('code', fake.local.response)

    def test_undo_removes_the_new_key_ends_the_sessions_and_tells_hr_O7(self):
        answer, name = self.started()
        self.face(answer)
        fake.session.user = 'Guest'
        mobile_signup.status(signup_id=answer['signup_id'], install_id=INSTALL)
        SERVICE[0].key('new-key', 7)
        NOW[0] += timedelta(minutes=1)
        mobile_signup.status(signup_id=answer['signup_id'], install_id=INSTALL)
        self.assertEqual(TABLES['Phone Sign-up Request'][name]['state'], rules.ENROLLED)
        self.assertEqual([k['pk'] for k in SERVICE[0].keys], ['new-key'], 'the old key went at enrolment (O8)')
        key = TABLES['Phone Sign-up Request'][name]['photo']
        self.assertIn(key, stored())
        self.assertEqual(self.undo(name)['state'], rules.UNDONE)
        row = TABLES['Phone Sign-up Request'][name]
        self.assertEqual((row['undone_by'], row['undo_reason']), ('pm@example.com', 'not this person at all'))
        self.assertEqual(SERVICE[0].keys, [], 'the new key is deleted; the old one does not come back')
        self.assertEqual(self.ended, ['ravi@example.com'])
        self.assertTrue([r for r in TABLES['Notification Log'].values() if r.get('for_user') == 'hrhead@example.com'
                         and 'undone' in r.get('subject', '')])
        fake.db.commit()
        self.assertEqual((row['photo'], key in stored()), (None, False), 'the photo goes with the Undo')
        self.assertEqual(code_of(lambda: self.undo(name))[0], 'decided')

    def handed(self):
        answer, name = self.started()
        self.face(answer)
        fake.session.user = 'Guest'
        mobile_signup.status(signup_id=answer['signup_id'], install_id=INSTALL)
        return answer, name

    def test_undo_removes_a_key_enrolled_while_the_request_still_says_approved_B1(self):
        _, name = self.handed()
        SERVICE[0].key('new-key', 7)  # the new phone enrolled; the ERP has not looked yet
        self.assertEqual(TABLES['Phone Sign-up Request'][name]['state'], rules.APPROVED)
        out = self.undo(name)
        self.assertEqual((out['state'], out['keys_removed']), (rules.UNDONE, 1))
        self.assertEqual([k['pk'] for k in SERVICE[0].keys], ['old-key'],
                         'the enrolled new key does not survive the Undo; a key from before the approval stays')
        self.assertEqual(SERVICE[0].invitations, {})

    def test_undo_changes_nothing_when_the_keys_cannot_be_listed(self):
        _, name = self.handed()
        SERVICE[0].key('new-key', 7)
        SERVICE[0].fail = 'authenticators'
        self.assertEqual(code_of(lambda: self.undo(name))[0], 'signin_service_error')
        self.assertEqual(TABLES['Phone Sign-up Request'][name]['state'], rules.APPROVED)
        self.assertEqual(self.ended, [])

    def test_undo_ends_the_persons_sessions_at_the_sign_in_service_M4(self):
        _, name = self.handed()
        SERVICE[0].sessions = [{'uuid': 'sess-ravi-1', 'user': 7}, {'uuid': 'sess-ravi-2', 'user': {'pk': 7}},
                               {'uuid': 'sess-asha-1', 'user': 8}]
        out = self.undo(name)
        self.assertTrue(out['signin_sessions_ended'])
        self.assertEqual(SERVICE[0].sessions, [{'uuid': 'sess-asha-1', 'user': 8}], "never another person's")

    def alerts(self):
        raised = []
        self.mock.patch.object(signup, 'alert', side_effect=lambda key, title, detail, resolved=False:
                               raised.append((title, detail))).start()
        self.addCleanup(self.mock.patch.stopall)
        return raised

    def test_an_enrolment_that_finishes_after_the_undo_keeps_no_key_M2(self):
        raised = self.alerts()
        _, name = self.handed()
        self.undo(name)  # no key yet: the enrolment is still under way
        undone = [d for t, d in raised if 'was undone' in t]
        self.assertTrue(undone and 'keeps looking' in undone[0] and 'The new key was removed' not in undone[0],
                        'the Undo alert does not claim the key is gone while one can still come')
        SERVICE[0].key('late-key', 7)  # the passkey is made afterwards, in the flow already open
        signup.sweep()
        self.assertEqual([k['pk'] for k in SERVICE[0].keys], ['old-key'])
        self.assertTrue([t for t, _ in raised if 'after a new phone was undone' in t])
        expires = TABLES['Phone Sign-up Request'][name]['invitation_expires_at']
        NOW[0] = expires + timedelta(hours=24, seconds=1)
        SERVICE[0].key('much-later-key', 7)
        signup.sweep()
        self.assertIn('much-later-key', [k['pk'] for k in SERVICE[0].keys], 'only within the watch')
        found = rules.SETTING['rekey_undo_watch_hours']
        self.assertEqual((found['default'], found['low'], found['high'], found.get('owner_only')), (24, 1, 72, True))

    def undone_and_watched(self):
        TABLES['Phone Sign-up Settings'] = {'Phone Sign-up Settings': {'requests_per_install_day': 20,
                                                                       'requests_per_person_day': 10}}
        _, name = self.handed()
        self.undo(name)
        return name

    def later(self, key, **row):
        # Another request of the same person, with the key it enrolled.
        COUNTER[0] += 1
        name = f'PSU-2026-{COUNTER[0]:05d}'
        TABLES['Phone Sign-up Request'][name] = dict(dict(
            name=name, doctype='Phone Sign-up Request', kind=rules.REKEY, account='ravi@example.com',
            state=rules.ENROLLED, new_key=key, creation=NOW[0] + timedelta(minutes=1)), **row)
        SERVICE[0].key(key, 7)
        return name

    def test_a_later_auto_waiting_or_earlier_request_never_ends_the_watch_fourth_review_1(self):
        undone = self.undone_and_watched()
        at = TABLES['Phone Sign-up Request'][undone]['undone_at']
        self.later('auto-key', rekey_confirmer_role=rules.AUTO, rekey_confirmed_at=at + timedelta(minutes=1))
        self.later('wait-key', state=rules.FACE_MATCHED, new_key=None)
        self.later('early-key', rekey_confirmer_role='Project manager', rekey_confirmed_at=at - timedelta(minutes=1))
        signup.sweep()
        keys = [k['pk'] for k in SERVICE[0].keys]
        for key in ('auto-key', 'wait-key', 'early-key'):
            self.assertNotIn(key, keys, key)

    def confirmed_later(self):
        # The person's next new phone, confirmed by the project manager after the Undo, inside its watch; its phone has
        # fetched the invitation.
        answer, again = self.started(install=OTHER_INSTALL)
        self.assertEqual(self.face(answer, install=OTHER_INSTALL)['state'], 'face_matched')  # waits (S8)
        NOW[0] += timedelta(minutes=2)
        as_user('pm@example.com')
        signup.confirm_rekey(again, TABLES['Phone Sign-up Request'][again]['modified'])
        fake.session.user = 'Guest'
        mobile_signup.status(signup_id=answer['signup_id'], install_id=OTHER_INSTALL)
        return answer, again

    def prove(self, answer, private, key_pk):
        fake.session.user = 'Guest'
        return mobile_signup.status(signup_id=answer['signup_id'], install_id=OTHER_INSTALL, key_pk=key_pk,
                                    key_proof=key_proof(private, answer['signup_id'], key_pk))

    def test_a_late_key_is_never_taken_for_the_waiting_new_phones_own_fifth_review_1(self):
        undone = self.undone_and_watched()
        answer, again = self.confirmed_later()
        late, late_spki = phone_key()
        SERVICE[0].key('late-key', 7, spki=late_spki)  # the undone phone's flow finishes while B waits
        signup.check_enrolment(signup.lock(again))
        row = TABLES['Phone Sign-up Request'][again]
        self.assertEqual((row['state'], row.get('new_key')), (rules.APPROVED, None), 'an unproven key is not B\'s')
        own, own_spki = phone_key()
        SERVICE[0].key('own-key', 7, spki=own_spki)
        # Neither the late key's proof made with another key, nor its own proof for a key of another phone, counts.
        self.assertEqual(code_of(lambda: self.prove(answer, own, 'late-key'))[0], 'key_proof_invalid')
        bad = key_proof(own, 'another-signup-id', 'own-key')
        self.assertEqual(code_of(lambda: mobile_signup.status(signup_id=answer['signup_id'], install_id=OTHER_INSTALL,
                                                              key_pk='own-key', key_proof=bad))[0],
                         'key_proof_invalid')
        self.assertEqual(code_of(lambda: self.prove(answer, own, 'old-key'))[0], 'key_proof_invalid')
        self.assertEqual(self.prove(answer, own, 'own-key')['state'], 'enrolled')
        row = TABLES['Phone Sign-up Request'][again]
        self.assertEqual((row['state'], row['new_key']), (rules.ENROLLED, 'own-key'))
        NOW[0] += timedelta(minutes=1)
        signup.sweep()
        keys = [k['pk'] for k in SERVICE[0].keys]
        self.assertIn('own-key', keys)
        self.assertNotIn('late-key', keys, 'once B enrolled its proven key, the late one goes at once')
        self.assertEqual(TABLES['Phone Sign-up Request'][undone]['state'], rules.UNDONE)

    def test_two_new_keys_in_an_open_watch_keep_only_the_proven_one_fifth_review_2(self):
        raised = self.alerts()
        undone = self.undone_and_watched()
        answer, again = self.confirmed_later()
        late, late_spki = phone_key()
        own, own_spki = phone_key()
        SERVICE[0].key('late-key', 7, spki=late_spki)
        SERVICE[0].key('own-key', 7, spki=own_spki)
        # Past the undone phone's watch: it goes on while the confirmed phone still waits for its enrolment.
        expires = TABLES['Phone Sign-up Request'][undone]['invitation_expires_at']
        NOW[0] = max(NOW[0], expires + timedelta(hours=24, seconds=1))
        TABLES['Phone Sign-up Request'][again]['invitation_expires_at'] = NOW[0] + timedelta(hours=2)
        self.assertTrue(signup.undone_watch_open(signup.lock(again)))
        self.assertEqual(self.prove(answer, own, 'own-key')['state'], 'enrolled')
        self.assertEqual([k['pk'] for k in SERVICE[0].keys], ['own-key'], 'the late key goes; the old phone\'s '
                         'key is removed by the enrolment as for every new phone')
        self.assertTrue([t for t, _ in raised if 'after a new phone was undone' in t])
        self.assertFalse(signup.undone_watch_open(signup.lock(again)), 'the watch ends once B has enrolled')

    def test_while_the_confirmed_phone_waits_an_unproven_key_is_left_its_minutes_fifth_review_3(self):
        self.undone_and_watched()
        answer, again = self.confirmed_later()
        own, own_spki = phone_key()
        SERVICE[0].key('own-key', 7, spki=own_spki)  # enrolled; its phone has not sent the proof yet
        signup.sweep()
        self.assertIn('own-key', [k['pk'] for k in SERVICE[0].keys], 'its phone may still prove it')
        NOW[0] += timedelta(minutes=14)
        signup.sweep()
        self.assertIn('own-key', [k['pk'] for k in SERVICE[0].keys])
        NOW[0] += timedelta(minutes=2)  # rekey_prove_minutes (15) passed without a proof
        signup.sweep()
        self.assertNotIn('own-key', [k['pk'] for k in SERVICE[0].keys])
        # Sixth review, 2: the request does not stay Approved for nothing; the app shows it expired and asks again.
        row = TABLES['Phone Sign-up Request'][again]
        self.assertEqual((row['state'], row['closed_because']),
                         (rules.EXPIRED, 'The new phone did not prove its key in time'))
        fake.session.user = 'Guest'
        self.assertEqual(mobile_signup.status(signup_id=answer['signup_id'], install_id=OTHER_INSTALL)['state'],
                         'expired')
        found = rules.SETTING['rekey_prove_minutes']
        self.assertEqual((found['default'], found['low'], found['high'], found.get('owner_only')), (15, 5, 60, True))

    def signed_in(self):
        # The person is signed in everywhere, with their phone key cached (sixth review, 1).
        from erpnext_drive_integrations.custom_hr import signin_service
        cached = signin_service._key_cache('ravi@example.com')
        fake.cache.store[cached] = {'spki': 'cached'}
        SERVICE[0].sessions = [{'uuid': 'sess-ravi-1', 'user': 7}, {'uuid': 'sess-asha-1', 'user': 8}]
        self.ended.clear()
        return cached

    def assert_signed_out(self, cached):
        self.assertNotIn(cached, fake.cache.store, 'the cached phone key is forgotten')
        self.assertEqual(self.ended, ['ravi@example.com'], 'ERP sessions, app tokens and the send-only token end')
        self.assertEqual(SERVICE[0].sessions, [{'uuid': 'sess-asha-1', 'user': 8}], 'and the sign-in service\'s')

    def test_a_proof_that_lands_while_the_watch_runs_keeps_its_key_and_request_seventh_review_2(self):
        self.undone_and_watched()
        answer, again = self.confirmed_later()
        own, own_spki = phone_key()
        SERVICE[0].key('own-key', 7, spki=own_spki)
        signup.sweep()  # first seen now, after the link
        NOW[0] += timedelta(minutes=16)  # past rekey_prove_minutes
        real = signup.confirmed_after_undo

        def read_then_proved(doc):
            rows = [dict(row) for row in real(doc)]  # what the watch read: still waiting, no key
            TABLES['Phone Sign-up Request'][again]['new_key'] = 'own-key'  # the proof is saved just then
            return rows
        with self.mock.patch.object(signup, 'confirmed_after_undo', side_effect=read_then_proved), \
                self.mock.patch.object(signup, 'check_enrolment', return_value=False):
            signup.watch_undone()
        self.assertIn('own-key', [k['pk'] for k in SERVICE[0].keys], 'the proven key is read under the lock')
        self.assertEqual(TABLES['Phone Sign-up Request'][again]['state'], rules.APPROVED, 'not closed as expired')

    def test_the_undo_forgets_the_cached_phone_key_now_and_after_the_commit_seventh_review_3_4(self):
        _, name = self.handed()
        cached = self.signed_in()
        fake.db.after_commit.calls.clear()
        self.undo(name)
        self.assert_signed_out(cached)
        fake.cache.store[cached] = {'spki': 'cached again by a worker before the commit'}
        fake.db.after_commit.run()
        self.assertNotIn(cached, fake.cache.store, 'forgotten again after the commit')

    def test_removing_a_late_key_signs_the_person_out_everywhere_sixth_review_1(self):
        self.undone_and_watched()
        cached = self.signed_in()
        SERVICE[0].key('late-key', 7)
        signup.sweep()
        self.assertNotIn('late-key', [k['pk'] for k in SERVICE[0].keys])
        self.assert_signed_out(cached)

    def test_removing_other_keys_at_a_proven_enrolment_signs_the_person_out_sixth_review_1(self):
        self.undone_and_watched()
        answer, again = self.confirmed_later()
        late, late_spki = phone_key()
        own, own_spki = phone_key()
        SERVICE[0].key('late-key', 7, spki=late_spki)
        SERVICE[0].key('own-key', 7, spki=own_spki)
        cached = self.signed_in()
        self.assertEqual(self.prove(answer, own, 'own-key')['state'], 'enrolled')
        self.assertEqual([k['pk'] for k in SERVICE[0].keys], ['own-key'])
        self.assert_signed_out(cached)

    def test_a_key_seen_before_the_waiting_phone_got_its_link_goes_at_once_sixth_review_1(self):
        self.undone_and_watched()
        answer, again = self.started(install=OTHER_INSTALL)
        self.face(answer, install=OTHER_INSTALL)
        NOW[0] += timedelta(minutes=2)
        as_user('pm@example.com')
        signup.confirm_rekey(again, TABLES['Phone Sign-up Request'][again]['modified'])
        SERVICE[0].key('early-key', 7)  # before the confirmed phone even fetched its link
        signup.sweep()
        self.assertNotIn('early-key', [k['pk'] for k in SERVICE[0].keys], 'no link yet: it cannot be that phone\'s')
        SERVICE[0].key('seen-key', 7)
        signup.first_seen('seen-key')  # seen by the ERP before the link went out
        NOW[0] += timedelta(minutes=1)
        fake.session.user = 'Guest'
        mobile_signup.status(signup_id=answer['signup_id'], install_id=OTHER_INSTALL)  # the link is handed now
        signup.sweep()
        self.assertNotIn('seen-key', [k['pk'] for k in SERVICE[0].keys])
        self.assertEqual(TABLES['Phone Sign-up Request'][again]['state'], rules.APPROVED, 'the phone may still enrol')

    def test_a_key_waiting_for_its_proof_is_held_only_during_a_watch_sixth_review_1(self):
        self.assertFalse(signup.key_on_hold('ravi@example.com', 'any-key'), 'no undone new phone: nothing held')
        undone = self.undone_and_watched()
        answer, again = self.confirmed_later()
        own, own_spki = phone_key()
        SERVICE[0].key('own-key', 7, spki=own_spki)
        self.assertTrue(signup.key_on_hold('ravi@example.com', 'own-key'))
        self.assertFalse(signup.key_on_hold('ravi@example.com', 'old-key'), 'a key from before the approval')
        self.prove(answer, own, 'own-key')
        self.assertFalse(signup.key_on_hold('ravi@example.com', 'own-key'), 'proven')
        self.assertTrue(signup.key_on_hold('ravi@example.com', 'late-key'))
        with self.mock.patch.object(signup, 'watches_of', side_effect=RuntimeError('down')):
            self.assertTrue(signup.key_on_hold('ravi@example.com', 'own-key'), 'not checkable: held')
        self.assertEqual(TABLES['Phone Sign-up Request'][undone]['state'], rules.UNDONE)

    def test_a_key_not_yet_listed_or_a_sign_in_service_failure_asks_the_app_to_wait_sixth_review_2(self):
        self.undone_and_watched()
        answer, again = self.confirmed_later()
        own, own_spki = phone_key()
        self.assertEqual(code_of(lambda: self.prove(answer, own, 'own-key'))[0], 'key_proof_wait',
                         'the sign-in service does not list the key yet')
        SERVICE[0].key('own-key', 7, spki=own_spki)
        SERVICE[0].fail = 'core/users'
        self.assertEqual(code_of(lambda: self.prove(answer, own, 'own-key'))[0], 'key_proof_wait')
        SERVICE[0].fail = None
        self.assertEqual(self.prove(answer, own, 'own-key')['state'], 'enrolled', 'the app\'s own resend')

    def test_a_proof_for_an_old_key_or_a_key_of_another_kind_is_refused_sixth_review_3(self):
        self.undone_and_watched()
        answer, again = self.confirmed_later()
        old, old_spki = phone_key()
        next(k for k in SERVICE[0].keys if k['pk'] == 'old-key')['spki'] = old_spki  # a real key, rightly signed
        self.assertEqual(code_of(lambda: self.prove(answer, old, 'old-key'))[0], 'key_proof_invalid')
        other, other_spki = phone_key()
        SERVICE[0].key('other-key', 7, spki=other_spki, kind='computer')
        self.assertEqual(code_of(lambda: self.prove(answer, other, 'other-key'))[0], 'key_proof_invalid')
        self.assertIsNone(TABLES['Phone Sign-up Request'][again].get('new_key'))

    def test_a_proof_outside_the_approved_state_changes_nothing_sixth_review_3(self):
        self.undone_and_watched()
        answer, again = self.started(install=OTHER_INSTALL)
        self.face(answer, install=OTHER_INSTALL)  # waits for the project manager: no link, no key of its own yet
        own, own_spki = phone_key()
        SERVICE[0].key('own-key', 7, spki=own_spki)
        self.assertEqual(self.prove(answer, own, 'own-key')['state'], 'face_matched')
        self.assertIsNone(TABLES['Phone Sign-up Request'][again].get('new_key'), 'not recorded before the approval')

    def test_an_undo_without_an_invitation_is_watched_from_the_undo_sixth_review_3(self):
        undone = datetime(2026, 12, 2, 9, 0)
        doc = types.SimpleNamespace(get={'undone_at': undone}.get)
        self.assertEqual(signup.watch_until(doc, {'rekey_undo_watch_hours': 24}), undone + timedelta(hours=24))

    def test_an_undo_ends_what_the_sessions_opened_too_p198(self):
        from erpnext_drive_integrations.portal import phone_signout
        for done in (True, False):
            with self.subTest(done):
                self.tearDown(), self.doCleanups(), self.setUp()
                everything = phone_signout.end_everything
                everything.side_effect = lambda user: done
                raised = self.alerts()
                _, name = self.handed()
                SERVICE[0].sessions = [{'uuid': 'sess-ravi-1', 'user': 7}]
                self.assertEqual(self.undo(name)['signin_sessions_ended'], done)
                everything.assert_called_once_with('ravi@example.com')
                self.assertEqual(SERVICE[0].sessions == [], not done, 'not done: the sessions end by the plain call')
                self.assertEqual(bool([t for t, _ in raised if 'did not end' in t]), not done)

    def test_no_session_listed_is_not_taken_as_ended_Q2(self):
        raised = self.alerts()
        _, name = self.handed()
        SERVICE[0].sessions = [{'uuid': 'sess-asha-1', 'user': 8}]  # nobody of this person
        self.assertFalse(self.undo(name)['signin_sessions_ended'])
        self.assertTrue([t for t, _ in raised if 'listed no session' in t])

    def test_undo_is_done_and_says_so_when_the_sign_in_service_sessions_cannot_end(self):
        _, name = self.handed()
        SERVICE[0].sessions = [{'uuid': 'sess-ravi-1', 'user': 7}]
        SERVICE[0].fail = 'authenticated_sessions'
        out = self.undo(name)
        self.assertEqual((out['state'], out['signin_sessions_ended']), (rules.UNDONE, False))
        self.assertEqual(self.ended, ['ravi@example.com'], 'the ERP sessions end whatever the sign-in service says')

    def test_after_an_undo_the_next_new_phone_waits_for_the_project_manager_S8(self):
        TABLES['Phone Sign-up Settings'] = {'Phone Sign-up Settings': {'requests_per_install_day': 20,
                                                                       'requests_per_person_day': 10}}
        _, name = self.handed()
        self.undo(name)
        answer, again = self.started(install=OTHER_INSTALL)
        self.assertEqual(self.face(answer, install=OTHER_INSTALL)['state'], 'face_matched')
        self.assertEqual(TABLES['Phone Sign-up Request'][again]['state'], rules.FACE_MATCHED)
        NOW[0] += timedelta(days=31)
        answer, later = self.started(install=THIRD_INSTALL)
        self.assertEqual(self.face(answer, install=THIRD_INSTALL)['state'], 'approved')
        found = rules.SETTING['rekey_auto_cooldown_days']
        self.assertEqual((found['default'], found['low'], found['high'], found.get('owner_only')), (30, 1, 365, True))
        self.assertEqual(rules.auto_problem(True, 1, 0.6, True, True), 'undone_recently')

    def test_undo_before_enrolment_removes_the_invitation(self):
        answer, name = self.started()
        self.face(answer)
        fake.session.user = 'Guest'
        mobile_signup.status(signup_id=answer['signup_id'], install_id=INSTALL)
        self.assertTrue(SERVICE[0].invitations)
        self.undo(name)
        self.assertEqual(SERVICE[0].invitations, {})

    def test_undo_only_by_a_recorded_confirmer_in_time_with_a_reason(self):
        answer, name = self.started()
        self.face(answer)
        self.assertEqual(code_of(lambda: self.undo(name, user='sup@example.com'))[0], 'not_allowed')
        self.assertEqual(code_of(lambda: self.undo(name, user='ravi@example.com'))[0], 'own_request')
        self.assertEqual(code_of(lambda: self.undo(name, reason='   no '))[0], 'reason_needed')
        NOW[0] += timedelta(hours=72, seconds=1)
        self.assertEqual(code_of(lambda: self.undo(name))[0], 'undo_window_over')
        self.assertEqual(TABLES['Phone Sign-up Request'][name]['state'], rules.APPROVED)

    def test_a_confirmed_re_key_cannot_be_undone(self):
        _, name = self.passed()
        self.confirm(name)
        self.assertEqual(code_of(lambda: self.undo(name))[0], 'not_allowed')

    def test_the_photo_goes_at_the_end_of_the_undo_window_O9(self):
        answer, name = self.started()
        self.face(answer)
        NOW[0] += timedelta(hours=71)
        key = TABLES['Phone Sign-up Request'][name]['photo']
        signup.drop_undo_photos()
        fake.db.commit()
        self.assertIn(key, stored())
        NOW[0] += timedelta(hours=2)
        signup.sweep()
        self.assertEqual((TABLES['Phone Sign-up Request'][name]['photo'], key in stored()), (None, False))

    def test_the_rules(self):
        self.assertEqual(rules.settings_from({})['rekey_auto_match_percent'], 60)
        self.assertEqual(rules.settings_from({'rekey_match_percent': 70})['rekey_auto_match_percent'], 75)
        self.assertEqual(rules.settings_from({'rekey_match_percent': 95})['rekey_auto_match_percent'], 100)
        self.assertEqual(rules.settings_from({'rekey_match_percent': 70, 'rekey_auto_match_percent': 60})
                         ['rekey_auto_match_percent'], 70, 'never below the re-key line, at use')
        with self.assertRaises(ValueError):
            rules.rekey_auto_allowed(60, 70)
        rules.rekey_auto_allowed(None, 70)
        for key, spec in (('rekey_undo_hours', (72, 1, 168)), ('rekey_auto', (1, 0, 1)),
                          ('rekey_signin_minutes', (10, 1, 30)), ('rekey_auto_passkey', (2, 1, 2)),
                          ('rekey_auto_match_percent', (60, 50, 100))):
            found = rules.SETTING[key]
            self.assertEqual((found['default'], found['low'], found['high'], found.get('owner_only')), spec + (True,))
        self.assertTrue(rules.passkey_counts(1, ['hybrid']))
        self.assertFalse(rules.passkey_counts(1, ['pwd']))
        self.assertFalse(rules.passkey_counts(1, None))
        self.assertTrue(rules.passkey_counts(2, ['hybrid']))
        self.assertTrue(rules.passkey_counts(2, ['swk', 'mfa']))
        self.assertFalse(rules.passkey_counts(2, ['pwd', 'mfa']), 'a password shows no passkey')
        self.assertFalse(rules.passkey_counts(2, []), 'no amr: never at once (O5)')
        self.assertFalse(rules.passkey_counts(2, None))
        self.assertEqual([rules.signin_way(a) for a in (['hybrid', 'mfa'], ['hwk'], ['swk', 'user'], ['mfa'],
                                                        ['pwd'], ['otp'], ['pwd', 'hwk'], ['other'], [], None,
                                                        ['hybrid', 'pwd'], ['otp', 'hybrid'])],
                         ['hybrid', 'synced', 'synced', 'unknown', 'unknown', 'unknown', 'unknown', 'unknown',
                          'unknown', 'unknown', 'unknown', 'unknown'])
        self.assertFalse(rules.passkey_counts(1, ['hybrid', 'pwd']), 'a knowledge factor beats hybrid')
        self.assertEqual(rules.auto_problem(False, 1, 0.6, True), 'auto_off')
        self.assertEqual(rules.auto_problem(True, 1, 0.6, False), 'passkey')
        self.assertEqual(rules.auto_problem(True, 0.59, 0.6, True), 'face')
        self.assertIsNone(rules.auto_problem(True, 0.6, 0.6, True))
        self.assertTrue(rules.signin_fresh(940, 1000, 1))
        self.assertFalse(rules.signin_fresh(939, 1000, 1))
        self.assertFalse(rules.signin_fresh(1100, 1000, 1), 'a sign-in from the future is no sign-in')
        self.assertIn(rules.UNDONE, rules.CLOSED)


class SignInRecord(unittest.TestCase):
    """The real `_sign_in` (P217, S10): the new phone's passkey sign-in is read from the sign-in registry's own record
    (a temporary SQLite registry here, made by portal.sso itself). These fail if a missing, revoked or ended record,
    or someone else's, counts as a sign-in, or if its time or its `amr` are not the record's."""

    def setUp(self):
        import tempfile
        if 'frappe.utils.oauth' not in sys.modules:
            oauth = types.ModuleType('frappe.utils.oauth')
            for name in ('get_oauth2_authorize_url', 'get_oauth2_flow', 'get_oauth_keys', 'get_oauth2_providers',
                         'get_redirect_uri', 'login_oauth_user', 'consume_oauth_state', 'create_oauth_state'):
                setattr(oauth, name, None)
            sys.modules['frappe.utils.oauth'] = oauth
        from erpnext_drive_integrations.portal import mobile, sso
        self.sso, self.mobile = sso, mobile
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        kept = sso.STATE_PATH
        sso.STATE_PATH = str(Path(folder.name) / 'sessions.sqlite3')
        self.addCleanup(setattr, sso, 'STATE_PATH', kept)
        sso.init_state()
        fake.local.site = 'site1'
        fake.session.user, fake.session.sid = 'ravi@example.com', 'sid-ravi'
        fake.local.cloud_native_binding = None
        self.addCleanup(setattr, fake.local, 'cloud_native_binding', None)
        with sso.registry() as db:
            db.execute('INSERT INTO browsers(id,user,revoked,created) VALUES(?,?,0,?)', ('br-1', 'ravi@example.com', 900))
            db.execute('INSERT INTO sessions(site,hash,browser,oidc_sid,user,created,auth_time,amr) VALUES(?,?,?,?,?,?,?,?)',
                       ('site1', sso.digest('sid-ravi'), 'br-1', 'oidc-1', 'ravi@example.com', 990, 950,
                        '["hybrid"]'))

    def sql(self, statement, *args):
        with self.sso.registry() as db:
            db.execute(statement, args)

    def test_a_browser_session_gives_its_own_sign_in(self):
        self.assertEqual(signup._sign_in(), (950, ['hybrid']))
        self.sql('UPDATE sessions SET auth_time=NULL, amr=NULL')
        self.assertEqual(signup._sign_in(), (990, []), 'no auth_time: the session\'s start; no amr: nothing counts')

    def test_the_apps_token_gives_the_browser_sign_in_it_came_from(self):
        fake.local.cloud_native_binding = {'browser': 'br-1', 'oidc_sid': 'oidc-1', 'signed_in': 100, 'created': 100}
        fake.session.sid = 'a-token-request'
        self.assertEqual(signup._sign_in(), (950, ['hybrid']))
        fake.local.cloud_native_binding = {'browser': 'br-1', 'oidc_sid': 'oidc-other', 'signed_in': 100,
                                           'created': 100}
        self.assertIsNone(signup._sign_in(), 'a token whose sign-in has no record proves nothing')

    def test_no_record_a_revoked_one_or_someone_elses_is_no_sign_in(self):
        fake.session.sid = 'sid-unknown'
        self.assertIsNone(signup._sign_in())
        fake.session.sid = 'sid-ravi'
        self.sql('UPDATE browsers SET revoked=1')
        self.assertIsNone(signup._sign_in())
        self.sql('UPDATE browsers SET revoked=0')
        self.sql('INSERT INTO revoked_oidc(sid,created) VALUES(?,?)', 'oidc-1', 1000)
        self.assertIsNone(signup._sign_in(), 'the sign-in service logged it out')
        self.sql('DELETE FROM revoked_oidc')
        fake.session.user = 'asha@example.com'
        self.assertIsNone(signup._sign_in(), "another person's record")
        fake.session.user = 'ravi@example.com'
        fake.local.cloud_native_binding = {'browser': 'br-1', 'oidc_sid': 'oidc-1', 'signed_in': 100, 'created': 100}
        self.sql('UPDATE browsers SET revoked=1')
        self.assertIsNone(signup._sign_in(), "a token from a revoked browser's sign-in")


class OnlyTheMoveIsApproved(unittest.TestCase):
    """P230: the notification service never reminds a sign-up decision in the state Approved (`told_once`), because
    only a move is one. This fails if any other code path could ask for such a decision: only `tell` and `tell_moved`
    call the notification service, `tell_moved` is called once (after an accept at once, which sets Approved), and
    `tell` runs only for waiting requests (checked at run time by every test above through the fake `tell`)."""

    def test_only_tell_and_tell_moved_ask_for_decisions_and_the_move_only_after_an_accept(self):
        import ast
        root = Path(__file__).resolve().parents[1] / 'erpnext_drive_integrations'
        callers = {}
        for path in root.rglob('*.py'):
            text = path.read_text(encoding='utf-8')
            if 'Phone Sign-up Request' not in text and 'phone_app' not in str(path):
                continue
            tree = ast.parse(text)
            for func in (n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)):
                for call in (c for c in ast.walk(func) if isinstance(c, ast.Call)):
                    name = getattr(call.func, 'attr', None) or getattr(call.func, 'id', None)
                    if name in ('notify', 'tell_moved'):
                        callers.setdefault(name, set()).add(f'{path.name}:{func.name}')
        from erpnext_drive_integrations.phone_app import number_check_rules
        self.assertNotEqual(number_check_rules.DOCTYPE, signup.DOCTYPE, 'the number check notifies its own records')
        self.assertEqual({c for c in callers['notify'] if not c.startswith('number_check.py:')},
                         {'signup.py:tell', 'signup.py:tell_moved'})
        self.assertEqual(callers['tell_moved'], {'signup.py:rekey_face'})
        source = (root / 'phone_app' / 'signup.py').read_text(encoding='utf-8')
        face = source.split('\ndef rekey_face(')[1].split('\ndef ')[0]
        self.assertEqual(face.count('tell_moved('), 1)
        self.assertRegex(face, r'if accepted:\n(?:\s+.*\n)*?\s+tell_moved\(', 'only in the accepted branch')
        self.assertIn("rules.APP_STATE[rules.APPROVED] if accepted", face)
        self.assertNotIn(rules.APPROVED, rules.OPEN)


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
