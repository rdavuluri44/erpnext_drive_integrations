"""Device and presence security on a site (P172): the real `custom_hr.presence`, `portal.sso` and `portal.mobile`
modules, a small fake frappe, a temporary SQLite sign-in registry, and the sign-in service mocked
(`custom_hr.signin_service`, whose calls are placeholders until the sign-in service's CONTRACT.md names them).

These checks fail if an approve, verify or pay passes from a laptop, a tablet, an Apple sign-in, an API key or a
session without the device claim, or with a misspelled claim; if a native token could carry another device than
the sign-in it came from; if a person without a check-in works after the grace window, or a queued check-in (D1)
is not counted; if a person away today could act, or their key were suspended before HR confirms (D2); if a
suspended person still acts through an existing session; if a second device outlives its idle time, its hard cap
or the network rule; if a cue could be used twice, late, or for someone else; if a check-in that the key did not
sign, or that differs from what it signed, is taken; and if the queueing routes (bulk workflow approval, the
submission queue) escape the check.
"""
import base64
import datetime
import json
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


class Bag(dict):
    __getattr__ = dict.get

    def __setattr__(self, key, value):
        self[key] = value


# ---------- fake frappe ----------
fake = types.ModuleType('frappe')
for _name in ('ValidationError', 'PermissionError', 'AuthenticationError', 'DoesNotExistError',
              'DuplicateEntryError', 'TimestampMismatchError'):
    setattr(fake, _name, type(_name, (Exception,), {}))
fake.whitelist = lambda **_: (lambda f: f)
fake._ = lambda text: text
fake._dict = Bag
fake.conf = Bag()
fake.flags = Bag()
fake.session = Bag(user='pm@x', sid='sid-1')
fake.local = types.SimpleNamespace(site='site1', response={}, request=None, request_ip='203.0.113.7', headers={})
fake.messages = []
fake.clear_messages = lambda: None
fake.log_error = lambda *a, **k: None


def throw(message, exc=None):
    raise (exc or fake.ValidationError)(message)


fake.throw = throw
fake.get_request_header = lambda name, default=None: fake.local.headers.get(name, default)


class Cache:
    def __init__(self):
        self.data = {}

    def ping(self):
        return True

    def get_value(self, key, use_local_cache=True):
        return self.data.get(key)

    def set_value(self, key, value, expires_in_sec=None):
        self.data[key] = value

    def delete_value(self, key):
        # As Frappe's: the key is made (site prefix) before it is deleted; a key kept unmade is dropped too.
        self.data.pop(key, None)
        self.data.pop(self.make_key(key), None)

    def make_key(self, key):
        return 'site1|' + key

    def set(self, key, value, ex=None, nx=False):
        if nx and key in self.data:
            return None
        self.data[key] = value
        return True


fake.cache = Cache()
utils = types.ModuleType('frappe.utils')
NOW = [datetime.datetime(2026, 12, 2, 11, 0)]
utils.now_datetime = lambda: NOW[0]
utils.nowdate = lambda: str(NOW[0].date())
utils.get_datetime = lambda v: v if isinstance(v, datetime.datetime) else datetime.datetime.fromisoformat(str(v))
fake.utils = utils
oauth = types.ModuleType('frappe.utils.oauth')
for _name in ['get_oauth2_authorize_url', 'get_oauth2_flow', 'get_oauth_keys', 'get_oauth2_providers',
              'get_redirect_uri', 'login_oauth_user', 'consume_oauth_state', 'create_oauth_state']:
    setattr(oauth, _name, lambda *a, **k: None)
sessions = types.ModuleType('frappe.sessions')
CLEARED = []
sessions.clear_sessions = lambda user, keep_current=False, force=False: CLEARED.append(user)


class DB:
    """Only what the presence rules read: who is an employee, the exemption list, incidents, OAuth tokens."""

    def __init__(self):
        self.employees = {'pm@x': 'EMP-PM', 'hr@x': 'EMP-HR'}
        self.exempt = set()
        self.incidents = {}
        self.marks = {}       # Key Mark: what an administrator's block leaves
        self.tokens = {}
        self.commits = self.rollbacks = 0

    def get_value(self, doctype, filters, field=None, as_dict=False, **_):
        if doctype == 'Employee':
            return self.employees.get(filters.get('user_id')) if isinstance(filters, dict) else None
        if doctype == 'Promoter Exemption':
            return 'X' if filters.get('user') in self.exempt and filters.get('exempt') else None
        if doctype == 'Presence Incident':
            for name, row in self.incidents.items():
                if row['user'] == filters.get('user') and str(row['day']) == str(filters.get('day')) and (
                        'state' not in filters or row['state'] in filters['state'][1]):
                    return name
            return None
        if doctype == 'User':
            return 1
        if doctype == 'OAuth Bearer Token':
            token = self.tokens.get(filters)
            return token and token.get(field)
        return None

    def exists(self, doctype, filters=None):
        if doctype == 'Presence Incident':
            if isinstance(filters, str):
                return filters in self.incidents
            return any(row['user'] == filters['user'] and row['state'] == filters['state']
                       for row in self.incidents.values())
        return False

    def sql(self, query, values=None):
        assert 'FOR UPDATE' in query, query
        if 'tabKey Mark' in query:
            return [[name] for name, row in self.marks.items() if row['user'] == values[0] and not row.get('ended_at')]
        assert 'tabPresence Incident' in query, query
        return [[name, row['state']] for name, row in self.incidents.items() if row['user'] == values[0]]

    def set_value(self, doctype, name, field, value, update_modified=True):
        if doctype == 'OAuth Bearer Token':
            self.tokens[name][field] = value

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


fake.db = DB()
fake.get_all = lambda doctype, **kw: [n for n, t in fake.db.tokens.items()
                                       if t['status'] == 'Active' and t['user'] == kw['filters']['user']] \
    if doctype == 'OAuth Bearer Token' else []


class Incident(Bag):
    def save(self, **_):
        fake.db.incidents[self.name] = self

    def insert(self, **_):
        self.name = self.name or f'INC-{len(fake.db.incidents) + 1}'
        fake.db.incidents[self.name] = self
        return self

    def is_new(self):
        return self.name not in fake.db.incidents

    def reload(self):
        pass


def get_doc(*args, **kwargs):
    if isinstance(args[0], dict):
        doc = Incident(args[0])
        doc.flags = Bag()
        doc.name = None
        return doc
    found = fake.db.incidents[args[1]]
    found.flags = Bag()
    return found


fake.get_doc = get_doc
JOBS = []


def enqueue(method, queue=None, enqueue_after_commit=True, **kwargs):
    """Run the job at once (a test has no worker), and note that it was queued whatever the request does."""
    assert enqueue_after_commit is False, method
    JOBS.append(method.rsplit('.', 1)[1])
    module = sys.modules[method.rsplit('.', 1)[0]]
    return getattr(module, method.rsplit('.', 1)[1])(**kwargs)


fake.enqueue = enqueue
sys.modules.update({'frappe': fake, 'frappe.utils': utils, 'frappe.utils.oauth': oauth, 'frappe.sessions': sessions})

from erpnext_drive_integrations.custom_hr import presence, presence_rules as rules, signin_service  # noqa: E402
from erpnext_drive_integrations.custom_hr import app_settings  # noqa: E402
from erpnext_drive_integrations.portal import mobile, sso  # noqa: E402

SETTINGS = {'check_in_grace_minutes': 60, 'presence_day_start_hour': 9, 'check_in_cue_seconds': 30,
            'check_in_offline_allowed': 'yes', 'same_network_rule': 'no', 'same_network_check_minutes': 15,
            'second_device_idle_minutes': 30, 'second_device_max_hours': 4, 'apple_signin_approvals': 'no',
            'apple_pay_limit': 25000,
            # P217: the device rules here are checked on cookie sessions (a web page on the phone, an Apple sign-in),
            # which cannot sign; the class SignedDecisions checks the signature with the stricter defaults.
            'decision_signature': 'yes', 'decision_signature_seconds': 120, 'decision_resend_hours': 24, 'pay_resend_after_rollback': 'no',
            'decision_web_view_unsigned': 'yes',
            # P311 (owner and MD, 20 December 2026): how late each kind of signed decision may arrive, at the defaults.
            **{key: value for key, value in app_settings.DEFAULTS.items() if key.startswith('decision_resend_hours_')}}


def b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b'=').decode()


def key_pair():
    from cryptography.hazmat.primitives.asymmetric import ec
    private = ec.generate_private_key(ec.SECP256R1())
    numbers = private.public_key().public_numbers()
    return private, {'kty': 'EC', 'crv': 'P-256', 'x': b64(numbers.x.to_bytes(32, 'big')),
                     'y': b64(numbers.y.to_bytes(32, 'big'))}


def signed(private, kind, document):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    raw = json.dumps(document).encode()
    return b64(raw), b64(private.sign(rules.message(kind, raw), ec.ECDSA(hashes.SHA256())))


class Site(unittest.TestCase):
    """A fresh registry, request and fake database for each test."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        sso.STATE_PATH = self.tmp.name + '/state.sqlite3'
        fake.conf = Bag(cloud_sso_enforced=True)
        fake.db = DB()
        fake.cache = Cache()
        fake.flags = Bag()
        fake.session = Bag(user='pm@x', sid='sid-1')
        fake.local = types.SimpleNamespace(site='site1', response={}, request=types.SimpleNamespace(
            path='/api/method/x', method='POST'), request_ip='203.0.113.7', headers={})
        CLEARED.clear()
        JOBS.clear()
        NOW[0] = datetime.datetime(2026, 12, 2, 11, 0)
        mobile.init_state()
        self.private, self.jwk = key_pair()
        self.calls = []
        patches = [
            mock.patch.object(presence, 'setting', side_effect=lambda key: SETTINGS[key]),
            mock.patch.object(presence, 'away_today', return_value=None),
            mock.patch.object(presence, 'checked_in', return_value=True),
            mock.patch.object(presence, 'day_started_at', side_effect=lambda employee, now: (
                now.date(), datetime.datetime.combine(now.date(), datetime.time(9, 0)))),
            mock.patch.object(presence, 'documents_of_the_day', return_value=[]),
            mock.patch.object(presence, 'site_of', return_value='SITE-1'),
            mock.patch.object(presence, 'tell', side_effect=lambda doc, failed=False: self.calls.append(('tell',))),
            mock.patch.object(signin_service, 'suspend_key', side_effect=lambda u, r: self.calls.append(('suspend', u))),
            mock.patch.object(signin_service, 'lift_suspension', side_effect=lambda u, r: self.calls.append(('lift', u))),
            mock.patch.object(signin_service, 'end_second_device_sessions',
                              side_effect=lambda u, r=None: self.calls.append(('end_second', u))),
            mock.patch.object(signin_service, 'phone_public_key', side_effect=lambda u: self.jwk),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def tearDown(self):
        self.tmp.cleanup()

    def sign_in(self, claim, user='pm@x', sid='sid-1'):
        """The ERP's OIDC callback made this browser session, with this device claim in the verified ID token."""
        fake.session = Bag(user=user, sid=sid)
        fake.flags.cloud_oidc_claims = {'sid': 'oidc-' + sid, 'sub': 'sub-' + user, **(
            {'unformat_device': claim} if claim is not None else {})}
        fake.local.request = types.SimpleNamespace(path='/api/method/x', method='POST',
                                                   cookies=types.SimpleNamespace(get=lambda k, d='': ''))
        fake.request = fake.local.request
        with mock.patch.object(sso, 'cookie'):
            sso.on_session_creation(types.SimpleNamespace(user=user))
        fake.flags.cloud_oidc_claims = None
        self.forget_device()

    def forget_device(self):
        for name in ('p172_device', 'p172_passed', 'cloud_native_binding'):
            if hasattr(fake.local, name):
                delattr(fake.local, name)

    def refused(self, code, call, *args):
        fake.local.response = {}
        with self.assertRaises(Exception) as caught:
            call(*args)
        self.assertEqual(fake.local.response.get('code'), code, caught.exception)
        return caught.exception


class TheDeviceOfARequest(Site):
    def test_the_claim_is_kept_on_the_session(self):
        for claim, expected in (('phone', 'phone'), ('qr', 'qr'), ('tablet', 'tablet'), ('apple', 'apple'),
                                ('Phone', None), ('laptop', None), (None, None), (['phone'], None)):
            self.sign_in(claim, sid=f'sid-{claim}')
            self.assertEqual(presence.request_device(), expected, claim)

    def test_another_authorization_is_no_device_whatever_cookie_it_carries(self):
        self.sign_in('phone')
        fake.local.headers['Authorization'] = 'token key:secret'
        self.forget_device()
        self.assertIsNone(presence.request_device())

    def test_no_device_without_the_sign_in_rule(self):
        self.sign_in('phone')
        fake.conf = Bag()  # SSO not enforced: a password session
        self.forget_device()
        self.assertIsNone(presence.request_device())

    def test_a_revoked_browser_is_no_device(self):
        self.sign_in('phone')
        sso.end_sessions('pm@x')
        self.forget_device()
        self.assertIsNone(presence.request_device())

    def test_a_native_token_carries_the_device_of_the_sign_in_it_came_from(self):
        record = Bag(browser='b', oidc_sid='o', device='qr', keys=lambda: ['browser', 'oidc_sid', 'device'])
        self.assertEqual(mobile.binding_device({'device': 'qr'} if False else _Row(device='qr')), 'qr')
        self.assertIsNone(mobile.binding_device(_Row(device='laptop')))
        self.assertIsNone(mobile.binding_device(_Row()))
        fake.local.cloud_native_binding = _Row(device='phone')
        self.assertEqual(presence.request_device(), 'phone')
        del record

    def test_a_refresh_keeps_the_first_use_time_and_device(self):
        token = _Row(refresh_hash='r', last_seen=1000, device='tablet')
        self.assertEqual(mobile.binding_last_seen(token, 5000), 1000)
        self.assertEqual(mobile.binding_last_seen(_Row(signed_in=1), 5000), 5000)  # a code: a first token


class IncidentNames(Site):
    """N19: HR reads whom a Suspend is for: the person's name and the site's label on every row."""

    def test_the_rows_carry_the_name_and_the_site_label(self):
        rows = [dict(name='INC-1', user='pm@x', employee='EMP-PM', site='SITE-1', day='2026-12-02', why='absent',
                     state='Open', suspended=0, actions='', decided_by=None, decided_at=None, decision_reason=None,
                     modified='2026-12-02 11:00:00'),
                dict(name='INC-2', user='hr@x', employee=None, site=None, day='2026-12-02', why='on_leave',
                     state='Open', suspended=0, actions='', decided_by=None, decided_at=None, decision_reason=None,
                     modified='2026-12-02 11:05:00')]
        values = {('Employee', 'EMP-PM', 'employee_name'): 'Asha Rao', ('Field Site', 'SITE-1', 'site_name'): 'North Yard',
                  ('User', 'hr@x', 'full_name'): 'Hari K'}
        with mock.patch.object(fake, 'get_all', new=lambda doctype, **kw: [dict(r) for r in rows]),                 mock.patch.object(fake.db, 'get_value', new=lambda d, n, f=None, **_: values.get((d, n, f))),                 mock.patch.object(presence, 'may_decide_incident', return_value=True):
            found = presence.incidents()
        self.assertEqual([(r['name'], r['employee_name'], r['site_label'], r['version']) for r in found],
                         [('INC-1', 'Asha Rao', 'North Yard', '2026-12-02 11:00:00'),
                          ('INC-2', 'Hari K', None, '2026-12-02 11:05:00')])
        self.assertNotIn('modified', found[0])


class WhoDecidesAnIncident(Site):
    """Owner, 27 December 2026: an administrator has no business in personal records; HR reads and decides these."""

    def test_hr_and_no_administrator(self):
        from erpnext_drive_integrations.custom_hr import access, teams
        roles = {'admin@x': ['System Manager'], 'adminexec@x': ['System Manager', 'HR User'], 'owner@x': ['System Manager'],
                 'head@x': ['HR Manager'], 'exec@x': ['HR User'], 'both@x': ['System Manager', 'HR Manager'], 'pm@x': ['Employee']}
        doc = Bag(user='pm@x', site='SITE-1')
        with mock.patch.object(fake, 'get_roles', new=lambda user=None: roles[user], create=True), \
                mock.patch.object(access, 'sees_people', lambda user=None: user == 'owner@x'), \
                mock.patch.object(teams, 'is_hr_exec', lambda site, user: site == 'SITE-1' and 'HR User' in roles[user]):
            may = [user for user in roles if presence.may_decide_incident(doc, user)]
            self.assertEqual(may, ['owner@x', 'head@x', 'exec@x', 'both@x'], 'both@x: one person who sets everything up, until the handover')
            self.assertFalse(presence.may_decide_incident(Bag(user='head@x', site='SITE-1'), 'head@x'), 'never one\'s own')
            self.assertFalse(presence.may_decide_incident(Bag(user='pm@x', site=None), 'exec@x'))
            with mock.patch.object(fake, 'get_all', new=lambda doctype, **_: [dict(name='INC-1', user='pm@x', site='SITE-1', modified='x')]):
                fake.session.user = 'admin@x'
                self.assertEqual(presence.incidents(), [], 'the phone app then says that there is none for them')


class _Row(dict):
    """A registry row as sqlite3.Row answers it: keys() and item access."""

    def __init__(self, **values):
        super().__init__(values)

    def keys(self):
        return list(super().keys())

    def __getitem__(self, key):
        return dict.get(self, key)


class TheFixedRule(Site):
    def test_verify_approve_and_pay_only_on_the_phone(self):
        for claim in ('qr', 'tablet', 'apple', None):
            for action in ('verify', 'approve', 'pay'):
                self.sign_in(claim, sid=f's-{claim}-{action}')
                self.refused('phone_only', presence.guard, action)
        self.sign_in('phone')
        for action in ('verify', 'approve', 'pay', 'submit'):
            presence.guard(action)

    def test_submit_on_any_signed_in_device(self):
        for claim in ('qr', 'tablet', 'apple', None):
            self.sign_in(claim, sid=f's-{claim}')
            presence.guard('submit')

    def test_the_system_and_background_jobs_are_not_checked_here(self):
        self.sign_in('qr')
        fake.local.request = None  # a background job: checked where its request queued it
        presence.guard('approve')
        fake.local.request = types.SimpleNamespace(path='/', method='POST')
        fake.session = Bag(user='Administrator', sid='x')
        presence.guard('pay')
        fake.session = Bag(user='pm@x', sid='sid-1')
        fake.flags.in_migrate = True
        presence.guard('approve')

    def test_bulk_workflow_approval_is_checked_before_it_queues(self):
        self.sign_in('qr')
        workflow = types.ModuleType('frappe.model.workflow')
        workflow.bulk_workflow_approval = lambda *a: self.calls.append(('queued',))
        model = types.ModuleType('frappe.model')
        model.workflow = workflow
        with mock.patch.dict(sys.modules, {'frappe.model': model, 'frappe.model.workflow': workflow}):
            self.refused('phone_only', presence.bulk_workflow_approval, '["A","B"]', 'Purchase Order', 'Approve')
            self.assertNotIn(('queued',), self.calls)
            self.sign_in('phone')
            presence.bulk_workflow_approval('["A"]', 'Purchase Order', 'Approve')
            self.assertIn(('queued',), self.calls)

    def test_the_submission_queue_is_checked_in_the_request(self):
        self.sign_in('qr')
        with mock.patch.object(presence, '_workflow', return_value=None):
            self.refused('phone_only', presence.on_queue, Bag(ref_doctype='Payment Entry', ref_docname='PE-1'))
            presence.on_queue(Bag(ref_doctype='ToDo', ref_docname='T-1'))  # a plain submit
        with mock.patch.object(presence, '_workflow', return_value=Bag(workflow_state_field='s')):
            self.forget_device()
            self.refused('phone_only', presence.on_queue, Bag(ref_doctype='Purchase Order', ref_docname='PO-1'))

    def test_a_payment_document_submitted_is_a_pay(self):
        self.assertTrue(presence.pays(Bag(doctype='Payment Entry')))
        self.assertTrue(presence.pays(Bag(doctype='Payroll Entry')))
        self.assertTrue(presence.pays(Bag(doctype='Journal Entry', voucher_type='Bank Entry')))
        self.assertFalse(presence.pays(Bag(doctype='Journal Entry', voucher_type='Journal Entry')))
        self.assertTrue(presence.pay_method('Payroll Entry', 'submit_salary_slips'))
        self.assertFalse(presence.pay_method('Payroll Entry', 'fill_employee_details'))
        self.sign_in('qr')
        doc = Bag(doctype='Payment Entry', name='PE-1')
        with mock.patch.object(presence, 'workflow_action', return_value=None):
            self.refused('phone_only', presence.on_submit, doc)

    def test_an_auto_repeat_that_submits_payments_is_set_up_on_the_phone(self):
        self.sign_in('qr')
        self.refused('phone_only', presence.on_auto_repeat, Bag(doctype='Auto Repeat', name='AR-1',
                                                                 submit_on_creation=1, reference_doctype='Payment Entry'))
        presence.on_auto_repeat(Bag(doctype='Auto Repeat', submit_on_creation=0, reference_doctype='Payment Entry'))


class AppleGroup(Site):
    """Owner, 2 December 2026: until the iPhone app, an Apple-group member's Apple sign-in counts as the key phone,
    recorded as `apple-signin`, behind the owner's switch."""

    def sign_in_apple(self, groups, sid='apple'):
        fake.conf = Bag(cloud_sso_enforced=True, cloud_apple_exception_group='Apple Users')
        fake.session = Bag(user='pm@x', sid=sid)
        fake.flags.cloud_oidc_claims = {'sid': 'o-' + sid, 'sub': 's', 'unformat_device': 'apple', 'groups': groups}
        fake.local.request = types.SimpleNamespace(path='/api/method/x', method='POST',
                                                   cookies=types.SimpleNamespace(get=lambda k, d='': ''))
        fake.request = fake.local.request
        with mock.patch.object(sso, 'cookie'):
            sso.on_session_creation(types.SimpleNamespace(user='pm@x'))
        fake.flags.cloud_oidc_claims = None
        self.forget_device()

    def test_a_member_approves_with_the_switch_on_and_it_is_recorded(self):
        SETTINGS['apple_signin_approvals'] = 'yes'
        self.addCleanup(SETTINGS.__setitem__, 'apple_signin_approvals', 'no')
        recorded = self.record_docs()
        self.sign_in_apple(['Workspace Users', 'Apple Users'])
        presence.guard('approve', 'Purchase Order', 'PO-1')
        log = next(r for r in recorded if r['doctype'] == 'Activity Log')
        self.assertEqual(log['subject'], 'apple-signin: approve')
        self.assertEqual((log['reference_doctype'], log['reference_name']), ('Purchase Order', 'PO-1'))
        # AP2: the person is told on their devices: a bell notice (pushed to the phone) and the Inbox
        notice = next(r for r in recorded if r['doctype'] == 'Notification Log')
        self.assertEqual((notice['for_user'], notice['subject']), ('pm@x', 'Approved Purchase Order PO-1 with your Apple sign-in.'))
        inbox = next(r for r in recorded if r['doctype'] == 'Notification Record')
        self.assertEqual((inbox['user'], inbox['kind'], inbox['subject']), ('pm@x', 'inform', notice['subject']))

    def record_docs(self):
        recorded = []
        original = fake.get_doc
        fake.get_doc = lambda *a, **k: types.SimpleNamespace(insert=lambda **_: recorded.append(a[0])) if (
            a and isinstance(a[0], dict) and a[0].get('doctype') in ('Activity Log', 'Notification Log',
                                                                    'Notification Record')) else original(*a, **k)
        self.addCleanup(setattr, fake, 'get_doc', original)
        return recorded

    def test_the_apple_pay_limit(self):
        SETTINGS['apple_signin_approvals'] = 'yes'
        self.addCleanup(SETTINGS.__setitem__, 'apple_signin_approvals', 'no')
        recorded = self.record_docs()
        self.sign_in_apple(['Apple Users'], sid='l1')
        presence.guard('pay', 'Payment Entry', 'PE-1', 25000)
        self.assertIn('Paid Payment Entry PE-1 (₹25,000) with your Apple sign-in.',
                      [r.get('subject') for r in recorded])
        self.sign_in_apple(['Apple Users'], sid='l2')
        self.refused('apple_pay_limit', presence.guard, 'pay', 'Payment Entry', 'PE-2', 25001)
        self.sign_in_apple(['Apple Users'], sid='l3')
        self.refused('apple_pay_limit', presence.guard, 'pay', 'Payroll Entry', 'PAY-1', None)  # no one amount
        self.sign_in_apple(['Apple Users'], sid='l4')
        self.refused('apple_pay_limit', presence.guard, 'approve', 'Payment Entry', 'PE-3', 30000)  # approving a payment
        self.sign_in('phone', sid='p')
        presence.guard('pay', 'Payment Entry', 'PE-4', 900000)  # the key phone has no such limit
        self.assertEqual(rules.amount_text(1000000), '₹10,00,000')

    def test_the_daily_list_to_the_owner(self):
        rows = [Bag(user='pm@x', content='Approved Purchase Order PO-1 with your Apple sign-in.', creation='t')]
        told = []
        from erpnext_drive_integrations.custom_hr import app_settings
        with mock.patch.object(fake, 'get_all', new=lambda doctype, **kw: rows if doctype == 'Activity Log' else []), \
                mock.patch.object(app_settings, 'alert', side_effect=lambda *a, **k: told.append(('alert', a))), \
                mock.patch.object(app_settings, 'tell_owners', side_effect=lambda *a: told.append(('mail', a))):
            self.assertEqual(presence.apple_daily_digest(datetime.date(2026, 12, 2)), 1)
        self.assertEqual([k for k, _ in told], ['alert', 'mail'])
        self.assertNotIn('pm@x', told[0][1][2], 'no names in the alert')
        self.assertIn('pm@x', told[1][1][1], "the list in the owner's mail")

    def test_not_a_member_or_the_switch_off(self):
        SETTINGS['apple_signin_approvals'] = 'yes'
        self.addCleanup(SETTINGS.__setitem__, 'apple_signin_approvals', 'no')
        self.sign_in_apple(['Workspace Users'], sid='a1')
        self.refused('phone_only', presence.guard, 'approve')
        self.sign_in_apple('Apple Users', sid='a2')  # not a list: no membership
        self.refused('phone_only', presence.guard, 'approve')
        SETTINGS['apple_signin_approvals'] = 'no'
        self.sign_in_apple(['Apple Users'], sid='a3')
        self.refused('phone_only', presence.guard, 'pay')

    def test_without_the_site_config_nobody_is_a_member(self):
        self.assertFalse(sso.apple_member({'groups': ['Apple Users']}))


class WorkflowMoves(Site):
    WORKFLOW = Bag(workflow_state_field='workflow_state', states=[Bag(state='Draft'), Bag(state='Pending'),
                                                                  Bag(state='Approved')],
                   transitions=[Bag(state='Draft', next_state='Pending', action='Send', sends_for_approval=1),
                                Bag(state='Pending', next_state='Draft', action='Withdraw', withdraws_request=1),
                                Bag(state='Pending', next_state='Approved', action='Approve')])

    def doc(self, old, new, is_new=False):
        before = None if old is None else Bag(workflow_state=old)
        return types.SimpleNamespace(doctype='Purchase Order', name='PO-1', get=lambda k: new,
                                     get_doc_before_save=lambda: before, is_new=lambda: is_new)

    def test_moves(self):
        notice_rules = types.ModuleType('erpnext_drive_integrations.notifications.rules')
        notice_rules.SENDS, notice_rules.WITHDRAWS = 'sends_for_approval', 'withdraws_request'
        with mock.patch.object(presence, '_workflow', return_value=self.WORKFLOW):
            self.assertEqual(presence.workflow_action(self.doc('Draft', 'Pending')), 'submit')
            self.assertEqual(presence.workflow_action(self.doc('Pending', 'Draft')), 'submit')
            self.assertEqual(presence.workflow_action(self.doc('Pending', 'Approved')), 'approve')
            self.assertEqual(presence.workflow_action(self.doc('Draft', 'Approved')), 'approve')  # a direct save
            self.assertIsNone(presence.workflow_action(self.doc('Pending', 'Pending')))
            self.assertEqual(presence.workflow_action(self.doc(None, 'Approved', is_new=True)), 'approve')
            self.assertIsNone(presence.workflow_action(self.doc(None, 'Draft', is_new=True)))
            self.sign_in('qr')
            self.refused('phone_only', presence.on_save, self.doc('Pending', 'Approved'))
            presence.on_save(self.doc('Draft', 'Pending'))  # sending for approval: a submit, any device


class NoCheckInNoWork(Site):
    def test_after_the_grace_window_without_a_check_in(self):
        self.sign_in('phone')
        presence.checked_in.return_value = False
        NOW[0] = datetime.datetime(2026, 12, 2, 9, 59)
        presence.guard('approve')  # within the grace window
        self.forget_device()
        NOW[0] = datetime.datetime(2026, 12, 2, 10, 1)
        for action in ('submit', 'verify', 'approve', 'pay'):
            self.forget_device()
            self.refused('no_check_in', presence.guard, action)

    def test_a_promoter_is_exempt_but_still_approves_only_on_the_phone(self):
        fake.db.exempt.add('pm@x')
        presence.checked_in.return_value = False
        presence.away_today.return_value = 'on_leave'
        self.sign_in('phone')
        presence.guard('approve')
        self.assertEqual(fake.db.incidents, {})
        self.sign_in('qr', sid='s2')
        self.refused('phone_only', presence.guard, 'approve')

    def test_no_employee_record_means_no_check_in(self):
        fake.db.employees.pop('pm@x')
        self.sign_in('phone')
        self.refused('no_check_in', presence.guard, 'approve')

    def test_p290_leaves_out_only_the_check_in_and_is_not_remembered(self):
        # P290: face_registration_decide on a first registration, while the deciding person has no confirmed face.
        self.sign_in('phone')
        presence.checked_in.return_value = False
        presence.guard('approve', check_in=False)
        self.refused('no_check_in', presence.guard, 'approve')  # the next approve of the request is checked again
        self.sign_in('qr', sid='s2')
        self.refused('phone_only', presence.guard, 'approve', None, None, None, False)

    def test_p290_keeps_the_suspension_and_the_away_day(self):
        presence.checked_in.return_value = False
        fake.db.incidents['INC-9'] = Incident(name='INC-9', user='pm@x', day=datetime.date(2026, 12, 2), state='Suspended')
        self.sign_in('phone')
        self.refused('key_suspended', presence.guard, 'approve', None, None, None, False)
        fake.db.incidents.clear()
        fake.cache = Cache()  # the suspension is cached for a few minutes
        presence.away_today.return_value = 'on_leave'
        self.sign_in('phone', sid='sid-2')
        self.refused('away_today', presence.guard, 'approve', None, None, None, False)
        self.assertEqual(len(fake.db.incidents), 1, 'the day is flagged as for any approve')


class QueuedCheckIn(Site):
    """D1: an own check-in waiting to sync on the key phone counts, when the phone shows it signed."""

    def setUp(self):
        super().setUp()
        presence.checked_in.stop() if hasattr(presence.checked_in, 'stop') else None

    def header(self, **changes):
        document = dict(dict(user='pm@x', offline=True, device_captured_at='2026-12-02T08:55:00'), **changes)
        body, signature = signed(self.private, rules.CHECK_IN, document)
        fake.local.headers[presence.PENDING_HEADER] = f'{body}.{signature}'

    def test_a_signed_queued_check_in_counts(self):
        self.sign_in('phone')
        self.header()
        self.assertTrue(presence.pending_check_in(datetime.date(2026, 12, 2)))

    def test_what_does_not_count(self):
        day = datetime.date(2026, 12, 2)
        self.sign_in('phone')
        for changes in ({'user': 'other@x'}, {'offline': False}, {'device_captured_at': '2026-12-01T08:55:00'},
                        {'device_captured_at': '2026-12-02T12:00:00'}):
            self.header(**changes)
            self.assertFalse(presence.pending_check_in(day), changes)
        self.header()
        body, _ = fake.local.headers[presence.PENDING_HEADER].split('.')
        _, other = signed(key_pair()[0], rules.CHECK_IN, {'user': 'pm@x'})
        fake.local.headers[presence.PENDING_HEADER] = f'{body}.{other}'
        self.assertFalse(presence.pending_check_in(day))  # another key's signature
        self.header()
        self.sign_in('qr', sid='s2')
        self.assertFalse(presence.pending_check_in(day))  # only the key phone shows it


class AwayToday(Site):
    """D2: sessions end and the day is flagged at once; the key is suspended only when HR confirms."""

    def test_acting_while_away_opens_an_incident_and_ends_the_sessions_but_does_not_suspend(self):
        presence.away_today.return_value = 'on_leave'
        self.sign_in('phone')
        self.refused('away_today', presence.guard, 'submit')
        self.assertEqual(len(fake.db.incidents), 1)
        incident = next(iter(fake.db.incidents.values()))
        self.assertEqual((incident.state, incident.why, incident.user), ('Open', 'on_leave', 'pm@x'))
        self.assertIn(('end_second', 'pm@x'), self.calls)
        self.assertNotIn(('suspend', 'pm@x'), self.calls)
        self.assertIn('pm@x', CLEARED)  # every Frappe session of the person (the job)
        self.assertIsNone(sso.session_device(), 'the browser is revoked at once, in the registry')
        self.assertEqual(fake.db.commits, 2, 'only the two jobs commit, never the refused request')
        self.assertFalse(presence.suspended('pm@x'))
        # acting again the same day adds to the same incident and tells nobody twice
        self.sign_in('phone', sid='sid-2')
        self.refused('away_today', presence.guard, 'approve')
        self.assertEqual(len(fake.db.incidents), 1)
        self.assertEqual(self.calls.count(('tell',)), 1)

    def test_hr_confirms_then_lifts(self):
        presence.away_today.return_value = 'absent'
        self.sign_in('phone')
        self.refused('away_today', presence.guard, 'submit')
        name = next(iter(fake.db.incidents))
        presence.away_today.return_value = None
        with mock.patch.object(presence, 'may_decide_incident', side_effect=lambda doc, user: user != doc.user):
            self.sign_in('phone', user='pm@x', sid='sid-3')
            self.refused('not_allowed', presence.decide_incident, name, 'Suspend', 'acted on leave')  # not oneself
            self.sign_in('phone', user='hr@x', sid='sid-hr')
            self.refused('reason_needed', presence.decide_incident, name, 'Suspend', 'no')
            self.refused('reason_needed', presence.decide_incident, name, 'Suspend', '​' * 5)  # N19
            self.refused('decision_invalid', presence.decide_incident, name, 'Uphold', 'acted on leave')
            self.refused('decided', presence.decide_incident, name, 'Lift', 'no suspension yet')
            presence.decide_incident(name, 'Suspend', 'acted while absent, confirmed')
            self.assertIn(('suspend', 'pm@x'), self.calls)
            self.assertTrue(presence.suspended('pm@x'))
            self.forget_device()
            presence.decide_incident(name, 'Lift', 'spoke with the person, restored')
            self.assertIn(('lift', 'pm@x'), self.calls)
            self.assertFalse(presence.suspended('pm@x'))

    def test_hr_lifts_one_incident_and_the_key_waits_for_the_other(self):
        for name, day in (('INC-1', 1), ('INC-2', 2)):
            fake.db.incidents[name] = Incident(name=name, user='pm@x', day=datetime.date(2026, 12, day), state='Suspended')
        fake.db.incidents['INC-3'] = Incident(name='INC-3', user='other@x', day=datetime.date(2026, 12, 1), state='Suspended')
        with mock.patch.object(presence, 'may_decide_incident', return_value=True):
            for name, lifts in (('INC-1', 0), ('INC-2', 1)):
                self.sign_in('phone', user='hr@x', sid='sid-' + name)
                answer = presence.decide_incident(name, 'Lift', 'spoke with the person, restored')
                self.assertEqual(answer['state'], 'Lifted')
                # the phone hears it when the key stays locked for the other incident
                self.assertEqual(answer.get('key_still_suspended'), True if fake.db.incidents['INC-2'].state == 'Suspended' else None)
                self.assertEqual(self.calls.count(('lift', 'pm@x')), lifts, name)
                self.assertEqual(presence.suspended('pm@x'), not lifts)

    def test_a_lift_keeps_an_administrators_mark(self):
        """The incident is closed, nothing is sent, and the answer says so in a field of its own; also beside a second incident."""
        for name, day in (('INC-1', 1), ('INC-2', 2)):
            fake.db.incidents[name] = Incident(name=name, user='pm@x', day=datetime.date(2026, 12, day), state='Suspended')
        fake.db.marks.update({'M-1': dict(user='pm@x', ended_at=None), 'M-2': dict(user='other@x', ended_at=None)})
        self.addCleanup(fake.db.marks.clear)
        with mock.patch.object(presence, 'may_decide_incident', return_value=True):
            for name, still in (('INC-1', True), ('INC-2', None)):
                self.sign_in('phone', user='hr@x', sid='sid-' + name)
                answer = presence.decide_incident(name, 'Lift', 'spoke with the person, restored')
                self.assertEqual((answer['state'], answer['key_kept_by_admin'], answer.get('key_still_suspended')), ('Lifted', True, still))
                self.assertEqual(fake.db.incidents[name].signin_result, "lift_suspension: not sent, an administrator's block stays")
            self.assertNotIn(('lift', 'pm@x'), self.calls)
            self.assertFalse(presence.suspended('pm@x'), 'no incident is left')
            fake.db.marks['M-1']['ended_at'] = 'now'      # ended: the next lift opens the key as always
            fake.db.incidents['INC-2'].state = 'Suspended'
            self.sign_in('phone', user='hr@x', sid='sid-again')
            answer = presence.decide_incident('INC-2', 'Lift', 'spoke with the person, restored')
            self.assertNotIn('key_kept_by_admin', answer)
            self.assertIn(('lift', 'pm@x'), self.calls)

    def test_what_the_sessions_opened_ends_too_p198(self):
        """Drive, mail and chat: at an incident, at a suspension, and once for a suspended person who goes on asking."""
        from erpnext_drive_integrations.portal import phone_signout
        asked = []
        with mock.patch.object(phone_signout, 'end_everything_later', create=True, side_effect=asked.append), \
                mock.patch.object(presence, 'may_decide_incident', return_value=True):
            presence.away_today.return_value = 'absent'
            self.sign_in('phone')
            self.refused('away_today', presence.guard, 'submit')
            self.assertEqual(asked, ['pm@x'])
            presence.away_today.return_value = None
            name = next(iter(fake.db.incidents))
            for turn in (2, 5):         # suspended, lifted, suspended again
                fake.db.incidents[name].state = 'Open'
                self.sign_in('phone', user='hr@x', sid=f'sid-hr-{turn}')
                presence.decide_incident(name, 'Suspend', 'acted while absent, confirmed')
                self.assertEqual(asked, ['pm@x'] * turn)
                for n in range(3):
                    self.sign_in('phone', sid=f'sid-{turn}-{n}')
                    self.refused('key_suspended', presence.check_request)
                self.assertEqual(asked, ['pm@x'] * (turn + 1), 'not again on each request')
                self.sign_in('phone', user='hr@x', sid=f'sid-lift-{turn}')
                presence.decide_incident(name, 'Lift', 'spoke with the person, restored')
                asked.append('pm@x')    # so that the next turn counts on
        with mock.patch.object(phone_signout, 'end_everything_later', side_effect=OSError('registry')):
            presence.end_what_they_opened('pm@x')       # logged; never in the way of the refusal

    def test_a_cleared_day_passes_and_the_key_is_never_suspended(self):
        presence.away_today.return_value = 'on_leave'
        self.sign_in('phone')
        self.refused('away_today', presence.guard, 'submit')
        name = next(iter(fake.db.incidents))
        with mock.patch.object(presence, 'may_decide_incident', return_value=True):
            self.sign_in('phone', user='hr@x', sid='sid-hr')
            presence.away_today.return_value = None
            presence.decide_incident(name, 'Clear', 'work from home, not asked for')
        self.assertNotIn(('suspend', 'pm@x'), self.calls)
        presence.away_today.return_value = 'on_leave'
        self.sign_in('phone', sid='sid-4')
        presence.guard('submit')  # the rest of the day passes

    def test_a_suspended_person_is_refused_on_every_request_through_any_existing_session(self):
        fake.db.incidents['INC-9'] = Incident(name='INC-9', user='pm@x', day=datetime.date(2026, 12, 2),
                                              state='Suspended')
        self.sign_in('phone')
        self.refused('key_suspended', presence.check_request)
        self.assertIn('pm@x', CLEARED)
        self.assertIsNone(sso.session_device())  # the browser is revoked
        self.sign_in('phone', sid='sid-2')
        self.refused('key_suspended', presence.guard, 'submit')


class SecondDevices(Site):
    def age(self, created_ago, seen_ago):
        now = int(time.time())
        with sso.registry() as db:
            db.execute('UPDATE sessions SET created=?, auth_time=?, last_seen=? WHERE hash=?',
                       (now - created_ago, now - created_ago, now - seen_ago, sso.digest(fake.session.sid)))

    def test_idle_time_and_hard_cap(self):
        self.sign_in('qr')
        self.age(3600, 60)
        presence.check_request()
        self.sign_in('qr', sid='s2')
        self.age(3600, 31 * 60)
        fake.local.login_manager = types.SimpleNamespace(logout=lambda: None)
        self.refused('session_idle', presence.check_request)
        self.sign_in('qr', sid='s3')
        self.age(4 * 3600 + 5, 10)
        self.refused('session_expired', presence.check_request)
        self.sign_in('phone', sid='s4')
        self.age(10 * 3600, 5 * 3600)
        presence.check_request()  # the phone has no idle time here

    def test_one_second_device_at_a_time(self):
        self.sign_in('qr', sid='laptop')
        self.sign_in('phone', sid='phone')
        self.sign_in('tablet', sid='tablet')
        with sso.registry() as db:
            rows = {r['device']: r['revoked'] for r in db.execute(
                'SELECT s.device, b.revoked FROM sessions s JOIN browsers b ON b.id=s.browser')}
        # one browser in this fake: the new second device's own browser is kept, the phone's sign-in is untouched
        self.assertIn('tablet', rows)

    def test_the_network_rule(self):
        SETTINGS['same_network_rule'] = 'yes'
        self.addCleanup(SETTINGS.__setitem__, 'same_network_rule', 'no')
        self.sign_in('qr')
        self.age(60, 10)
        fake.local.login_manager = types.SimpleNamespace(logout=lambda: None)
        self.refused('network_mismatch', presence.check_request)  # no heartbeat from the phone yet
        self.assertIn(('end_second', 'pm@x'), self.calls)
        # the phone beats from the same address (its own sign-in authenticates it; the address is the one we see)
        self.sign_in('phone', sid='phone')
        fake.local.request_ip = '203.0.113.7'
        self.assertEqual(presence.heartbeat('wifi-1')['rule_on'], True)
        self.refused('network_needed', presence.heartbeat, 'x' * 201)
        self.sign_in('qr', sid='laptop2')
        self.age(60, 10)
        presence.check_request()  # together
        fake.local.request_ip = '198.51.100.9'
        self.forget_device()
        self.refused('network_mismatch', presence.check_request)  # apart

    def test_only_the_key_phone_beats_and_every_phone_request_counts(self):
        self.sign_in('qr')
        self.refused('phone_only', presence.heartbeat)
        self.sign_in('phone', sid='p')
        fake.local.request_ip = '198.51.100.20'
        presence.check_request()  # an ordinary request of the phone
        self.assertEqual(presence.phone_beat('pm@x')['address'], '198.51.100.20')

    def test_a_timed_out_second_device_is_ended_at_the_sign_in_service_too(self):
        self.sign_in('qr')
        now = int(time.time())
        with sso.registry() as db:
            db.execute('UPDATE sessions SET last_seen=? WHERE hash=?', (now - 31 * 60, sso.digest(fake.session.sid)))
        self.refused('session_idle', presence.check_request)
        self.assertIn(('end_second', 'pm@x'), self.calls)

    def test_what_a_second_device_opened_ends_before_the_sign_in_services_own_command(self):
        """Idle time and the network rule: afterwards nobody could tell chat. A service that is down is not waited for twice."""
        from erpnext_drive_integrations.portal import phone_signout
        name = 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa'
        for answer, command in ((phone_signout.DONE, True), (phone_signout.OPEN, True), (signin_service.Unavailable('down'), False)):
            for idle in (True, False):
                self.calls.clear()
                self.sign_in('qr', sid=f'{command}{idle}{answer}')
                with sso.registry() as db:
                    db.execute('UPDATE sessions SET last_seen=?, idp=? WHERE hash=?', (int(time.time()) - 31 * 60 * idle, name, sso.digest(fake.session.sid)))

                def there(user, sessions, at, plainly=True):
                    self.calls.append(('opened', user, sessions, plainly))
                    if isinstance(answer, Exception):
                        raise answer
                    return answer
                with mock.patch.object(phone_signout, 'end_there', side_effect=there):
                    self.refused('session_idle', presence.check_request) if idle else presence.end_second_devices('pm@x', 'network-mismatch')
                self.assertEqual([c for c in self.calls if c[0] in ('opened', 'end_second')],
                                 [('opened', 'pm@x', name, False)] + [('end_second', 'pm@x')] * command)

    def test_the_cap_counts_from_the_sign_in_time(self):
        self.assertEqual(sso.auth_time({'auth_time': 100}, 500), 100)
        self.assertEqual(sso.auth_time({'auth_time': 900}, 500), 500, 'never later than now')
        self.assertEqual(sso.auth_time({}, 500), 500)


class TheCheckIn(Site):
    def payload(self, **changes):
        photo = b'jpeg-bytes'
        data = dict(site='SITE-1', request_id='r' * 20, latitude=12.5, longitude=77.25, accuracy_m=10,
                    cue_id=None, cue='blink', cue_result='passed')
        data.update(changes)
        document = {k: data.get(k) for k in rules.CHECK_IN_SIGNED}
        document.update(user='pm@x', photo_sha256=rules.photo_digest(photo))
        data['signed'], data['signature'] = signed(self.private, rules.CHECK_IN, document)
        return data, photo

    def test_online_with_the_servers_cue_once(self):
        self.sign_in('phone')
        cue = presence.issue_cue()
        data, photo = self.payload(cue_id=cue['cue_id'], cue=cue['cue'])
        proof = presence.check_in_proof(data, photo)
        self.assertEqual((proof['key_signed'], proof['cue_offline'], proof['cue']), (1, 0, cue['cue']))
        self.refused('cue_invalid', presence.check_in_proof, data, photo)  # the same cue again

    def test_a_check_in_the_database_undid_may_be_sent_again_with_its_cue(self):
        class Callbacks(list):
            add = list.append

            def run(self):
                while self:
                    self.pop(0)()
        fake.db.after_rollback = Callbacks()
        self.addCleanup(delattr, fake.db, 'after_rollback')
        self.sign_in('phone')
        fake.local.response = {}
        cue = presence.issue_cue()
        data, photo = self.payload(cue_id=cue['cue_id'], cue=cue['cue'])
        presence.check_in_proof(data, photo)
        fake.db.after_rollback.run()  # the database undid the call
        self.assertEqual(presence.check_in_proof(data, photo)['cue_id'], cue['cue_id'], "the app's resend")
        fake.local.response['code'] = 'face_mismatch'  # refused: the cue stays used up
        fake.db.after_rollback.run()
        fake.local.response.clear()
        self.refused('cue_invalid', presence.check_in_proof, data, photo)
        cue = presence.issue_cue()
        data, photo = self.payload(cue_id=cue['cue_id'], cue=cue['cue'])
        fake.local.response.clear()
        presence.check_in_proof(data, photo)
        fake.db.after_rollback.run()
        fake.cache.data['p172:cue:' + cue['cue_id']]['at'] -= 31
        self.refused('cue_expired', presence.check_in_proof, data, photo)  # its own time limit stays

    def test_a_cue_comes_back_for_the_rest_of_its_time_only(self):
        self.sign_in('phone')
        fake.local.response, given = {}, int(time.time())
        for passed, lives in ((0, 90), (20, 70), (89, 1), (90, None), (200, None)):  # 30 seconds and a minute in all
            with self.subTest(passed=passed):
                undone, kept = [], []
                fake.db.after_rollback = types.SimpleNamespace(add=undone.append)
                self.addCleanup(fake.db.__dict__.pop, 'after_rollback', None)
                with mock.patch.object(presence.time, 'time', side_effect=lambda: given):
                    cue = presence.issue_cue()['cue_id']
                    self.assertTrue(presence.take_cue(cue))
                with mock.patch.object(presence.time, 'time', side_effect=lambda: given + passed), mock.patch.object(
                        fake.cache, 'set_value', side_effect=lambda key, value, expires_in_sec=None:
                        kept.append(expires_in_sec)):
                    undone.pop()()
                self.assertEqual(kept, [lives] if lives else [])

    def test_a_cue_that_is_late_or_someone_elses(self):
        self.sign_in('phone', user='hr@x', sid='hr')
        cue = presence.issue_cue()
        self.sign_in('phone')
        data, photo = self.payload(cue_id=cue['cue_id'], cue=cue['cue'])
        self.refused('cue_invalid', presence.check_in_proof, data, photo)
        cue = presence.issue_cue()
        fake.cache.data['p172:cue:' + cue['cue_id']]['at'] -= 31
        data, photo = self.payload(cue_id=cue['cue_id'], cue=cue['cue'])
        self.refused('cue_expired', presence.check_in_proof, data, photo)

    def test_what_the_key_did_not_sign_is_refused(self):
        self.sign_in('phone')
        cue = presence.issue_cue()
        data, photo = self.payload(cue_id=cue['cue_id'], cue=cue['cue'])
        self.refused('signature_mismatch', presence.check_in_proof, dict(data, latitude=12.6), photo)
        self.refused('signature_mismatch', presence.check_in_proof, data, b'another photo')
        _, other = signed(key_pair()[0], rules.CHECK_IN, {})
        self.refused('signature_invalid', presence.check_in_proof, dict(data, signature=other), photo)
        self.refused('signature_needed', presence.check_in_proof, dict(data, signature=None), photo)

    def test_only_from_the_key_phone(self):
        for claim in ('qr', 'tablet', 'apple', None):
            self.sign_in(claim, sid=f's-{claim}')
            self.refused('phone_only', presence.issue_cue)
            data, photo = self.payload()
            self.refused('phone_only', presence.check_in_proof, data, photo)

    def test_offline_with_the_apps_own_cue_recorded(self):
        self.sign_in('phone')
        data, photo = self.payload(offline=True, device_captured_at='2026-12-02T08:55:00', cue='turn_left')
        proof = presence.check_in_proof(data, photo)
        self.assertEqual((proof['cue_offline'], proof['cue'], proof['cue_result']), (1, 'turn_left', 'passed'))
        SETTINGS['check_in_offline_allowed'] = 'no'
        self.addCleanup(SETTINGS.__setitem__, 'check_in_offline_allowed', 'yes')
        self.refused('offline_check_in_off', presence.check_in_proof, data, photo)

    def test_a_late_saves_document_stands_in_for_the_own_signature(self):
        # P217 (S10), BG-S11: verified already (send_token.late_document); what was sent is still compared with it.
        self.sign_in('phone')
        data, photo = self.payload(offline=True, device_captured_at='2026-12-02T08:55:00', cue='turn_left')
        document = {k: data.get(k) for k in rules.CHECK_IN_SIGNED}
        document.update(user='pm@x', photo_sha256=rules.photo_digest(photo))
        bare = {k: v for k, v in data.items() if k not in ('signed', 'signature')}
        self.assertEqual(presence.check_in_proof(bare, photo, document=document)['cue_offline'], 1)
        self.refused('signature_mismatch', presence.check_in_proof, dict(bare, latitude=12.6), photo, document)
        self.refused('signature_mismatch', presence.check_in_proof, bare, b'another photo', document)
        self.refused('signature_needed', presence.check_in_proof, bare, photo)  # neither: refused

    def test_the_key_cannot_be_checked(self):
        self.sign_in('phone')
        data, photo = self.payload()
        with mock.patch.object(signin_service, 'phone_public_key', side_effect=signin_service.Unavailable('down')):
            self.refused('key_check_unavailable', presence.check_in_proof, data, photo)


class WhereItIsChecked(unittest.TestCase):
    """Every verify, approve and pay call of our own modules calls the guard first; the hooks load always."""

    CALLS = {
        'custom_hr/service.py': {'submit_entry': 'submit', 'verify_entry': 'verify', 'hr_confirm': 'approve',
                                 'review_many': 'approve', 'review_entry': 'approve'},
        'custom_hr/attendance_exception.py': {'review': 'approve', 'record_day': 'approve',  # P243 (R18)
                                               'cancel_day': 'approve'},  # P24
        'custom_hr/face_service.py': {'confirm_registration': 'approve'},
        'custom_hr/face_queue.py': {'resolve': 'verify', 'reject': 'verify'},
        'custom_hr/teams.py': {'decide': 'approve'},
        'notifications/approvals.py': {'decide': 'approve', 'amend': 'approve'},  # P238: amend from the phone
        'phone_app/signup.py': {'confirm_identity': 'verify', 'approve': 'approve', 'refuse_request': 'approve',
                                'confirm_rekey': 'approve'},  # P174's re-key: the project manager's confirmation
        # the independent review (H1): vendor onboarding, KYC and bank changes, profile requests, face phone rights
        'onboarding/vendor.py': {'approve': 'approve', 'reject': 'approve'},
        'onboarding/amendment.py': {'approve': 'approve'},
        'custom_hr/pay_privacy.py': {'review_document': 'verify', 'review_request': 'approve'},
        'custom_hr/face_api.py': {'face_phone_lift': 'approve', 'face_unblock': 'approve'},
        # the join's review: deciding work from home with the leave, whatever save set the leave's status
        'custom_hr/work_from_home.py': {'before_submit_leave': 'approve'},
        # P196: an administrator admits a thin-client stick; the other changes of that page call the guard the same way
        'private_network/api.py': {'approve': 'approve', 'remove': 'approve', 'expire': 'approve', 'one_time_key': 'approve'},
        # P234: the admin's page of waiting thin clients, after the admin check and the site's setup
        'private_network/waiting.py': {'approve': 'approve', 'refuse': 'approve'},
        # P2xx (R29): HR's writes for other people from the key phone
        'custom_hr/hr_writes.py': {'leave_apply': 'approve', 'leave_cancel': 'approve', 'attendance_mark': 'approve',
                                   'attendance_correct': 'approve', 'contact_save': 'approve',
                                   'leave_allocate': 'approve', 'allocation_decide': 'approve'},
        # Needs 8, 9, 10 on #225: the admin's people, settings and site setup changes from the key phone
        'custom_hr/admin_phone.py': {'set_role': 'approve', 'set_enabled': 'approve', 'change_setting': 'approve',
                                     'site_change': 'approve'},
        # P416: HR enters a day without attendance; on the computer it is a submit
        'custom_hr/attendance_closing.py': {'enter': 'approve'},
        # P398: the owner and the administrators
        'custom_hr/ownership.py': {'name_owner': 'approve'},
        'custom_hr/administrators.py': {'leave': 'approve', 'pause': 'approve'},
        'custom_hr/owner_recovery.py': {'vote': 'approve'},
        # P414: an outside person gets a new link; an account is released. The yes to a team goes through computer_changes.confirm
        'outside_access/api.py': {'invite_again': 'approve', 'release': 'approve'},
        # P364: a settings change started on the admin's computer, confirmed on the key phone
        'custom_hr/computer_changes.py': {'confirm': 'approve'},
        # Q6 on #383: HR's requests for other people from the key phone
        'custom_hr/hr_requests.py': {'make': 'approve', 'decide': 'approve', 'cancel': 'approve'},
    }
    # The whitelisted decisions that reach a guarded function above (the phone app's calls), by name.
    DELEGATES = {('custom_hr/api.py', n) for n in (
        'verify', 'review', 'hr_confirm', 'review_many', 'attendance_exception_review',
        'attendance_exception_record_day', 'attendance_day_cancel', 'attendance_closing_enter', 'team_request_decide',
        'face_registration_decide', 'face_queue_resolve', 'face_queue_reject', 'presence_incident_decide',
        # needs 8, 9, 10 on #225 (admin_phone; save_site and create_shifts only on the key phone's path)
        'admin_role_set', 'admin_user_enable', 'admin_setting_set', 'save_site', 'create_shifts',
        # Q5/Q6 on #383: the second HR manager's decision on leave days (hr_writes.allocation_decide) and another
        # HR person's decision on a request (hr_requests.decide)
        'hr_leave_allocation_decide', 'hr_request_decide')} | {
        ('notifications/api.py', 'approval_decide'), ('notifications/api.py', 'approval_amend')} | {
        ('phone_app/mobile_signup.py', n) for n in ('confirm_identity', 'approve', 'refuse', 'confirm_rekey')} | {
        # P398: the owner's own calls ask for the key phone and its signature (ownership.signed), not for the day's
        # rules (test_owner_and_administrators.py)
        ('custom_hr/owner_api.py', n) for n in ('owner_confirm', 'owner_mail_confirm', 'administrator_lift')} | {
        ('custom_hr/installed.py', 'installed_confirm'),
        ('custom_hr/api.py', 'person_unblock'),                      # admin_tools.unblock_person, inside the request log
        ('custom_hr/content_guard.py', 'content_change_decide'),     # ownership.signed_owner, inside the request log
        ('custom_hr/mailbox_message.py', 'mailbox_message_decide'),  # ownership.signed_owner, the same way
        ('custom_hr/mailbox_access.py', 'mailbox_change_decide'),    # ownership.signed, the same way
        # P422: no decision about anybody else: the person stops their own sign-in on a computer, from their key phone
        ('private_network/phone_signin.py', 'refuse')}

    # Decided on the administrators' page only, without the key phone, each with the owner's word. P374, P397: approving a
    # website (owner, 27 December 2026: "on the page only"). What stands in its place: administrators only, the never list,
    # the three questions, and a line in the log for every decision (test_web_sites_requests.py; the guide
    # docs/guides/thin-client-web.md and the SOP docs/sop/website-approval.md name it).
    ON_THE_PAGE = {('thinclient_sessions/web_sites_api.py', 'decide')}

    def test_a_decision_on_the_page_only_is_for_administrators(self):
        import ast
        for module, name in self.ON_THE_PAGE:
            text = (ROOT / 'erpnext_drive_integrations' / module).read_text(encoding='utf-8')
            [node] = [n for n in ast.parse(text).body if isinstance(n, ast.FunctionDef) and n.name == name]
            self.assertEqual(ast.unparse(node.body[1]), '_admin()', 'right after the docstring')
            self.assertNotIn('presence.guard(', ast.get_source_segment(text, node), 'guarded now: take it off this list')

    def test_no_whitelisted_decision_is_left_out(self):
        # A call named like a decision is either guarded itself, one of the delegates above or one of the owner's
        # exceptions (ON_THE_PAGE): a new one fails here.
        import ast
        import re
        decision = re.compile(r'^(approve|reject|refuse|decide|review|verify|hr_confirm|confirm_identity|lift|'
                              r'.*_decide|.*_review|.*_lift|.*unblock|.*_resolve|.*_reject|.*_approve|.*_confirm|'
                              r'confirm_.*|review_.*|approve_.*|reject_.*|amend|.*_amend)$')
        app = ROOT / 'erpnext_drive_integrations'
        for path in sorted(app.rglob('*.py')):
            if 'test' in path.name:
                continue
            text = path.read_text(encoding='utf-8')
            module = path.relative_to(app).as_posix()
            for node in ast.parse(text).body:
                if not (isinstance(node, ast.FunctionDef) and decision.match(node.name)
                        and any('whitelist' in ast.unparse(d) for d in node.decorator_list)):
                    continue
                guarded = 'presence.guard(' in (ast.get_source_segment(text, node) or '')
                self.assertTrue(guarded or (module, node.name) in self.DELEGATES | self.ON_THE_PAGE, f'{module}:{node.name}')

    def test_every_decision_calls_the_guard_first(self):
        import ast
        app = ROOT / 'erpnext_drive_integrations'
        for module, functions in self.CALLS.items():
            tree = ast.parse((app / module).read_text(encoding='utf-8'))
            found = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
            for name, action in functions.items():
                body = found[name].body
                # The docstring, the import, S1's `approve_off` check and S10's `presence.decides` may come first.
                statements = [ast.unparse(s) for s in body[:5]]
                self.assertTrue(any(s.startswith(f"presence.guard('{action}'") for s in statements),
                                f'{module}:{name}')

    def test_the_hooks_load_whatever_features_are_switched_off(self):
        hooks = (ROOT / 'erpnext_drive_integrations/hooks.py').read_text(encoding='utf-8')
        self.assertIn('"presence": "erpnext_drive_integrations.custom_hr.presence_hooks"', hooks)
        self.assertIn('if _feature not in _ALWAYS and not _feature_enabled(_feature, _configured):', hooks)
        from erpnext_drive_integrations.custom_hr import presence_hooks as h
        # BG-1b: the send-only token is read first, so the presence check sees the request as its person.
        self.assertEqual(h.auth_hooks, ['erpnext_drive_integrations.custom_hr.send_token.authenticate',
                                        'erpnext_drive_integrations.custom_hr.presence.check_request'])
        for event in ('validate', 'before_update_after_submit', 'before_cancel', 'before_submit'):
            self.assertIn(event, h.doc_events['*'])
        self.assertIn('Submission Queue', h.doc_events)
        self.assertEqual(h.override_whitelisted_methods['frappe.model.workflow.bulk_workflow_approval'],
                         'erpnext_drive_integrations.custom_hr.presence.bulk_workflow_approval')
        for target in [v for e in h.doc_events.values() for v in e.values()] + h.auth_hooks + list(
                h.override_whitelisted_methods.values()):
            module = sys.modules.get(target.rsplit('.', 1)[0]) or __import__(target.rsplit('.', 1)[0], fromlist=['x'])
            self.assertTrue(hasattr(module, target.rsplit('.', 1)[1]), target)

    def test_the_rest_routes_that_run_paying_methods_are_checked(self):
        text = (ROOT / 'erpnext_drive_integrations/notifications/entry_points.py').read_text(encoding='utf-8')
        self.assertIn('presence.check_queueing(doctype,', text)  # bulk submit and update
        self.assertIn("presence.check_queueing(parsed.get('doctype') if isinstance(parsed, dict) else None, 'submit')",
                      text)  # savedocs: a background submit
        self.assertIn('presence.check_import(doc)', text)
        source = (ROOT / 'erpnext_drive_integrations/custom_hr/presence.py').read_text(encoding='utf-8')
        self.assertIn('for doctype, doc_method in entry_points._rest_methods(request.method, request.path):',
                      source.split('def check_request(')[1].split('\ndef ')[0], 'REST methods, whatever the feature')

    def test_every_doctype_defines_what_it_orders(self):
        # The join review (finding 1): the check-in proof fields had been written into the permissions list.
        for path in sorted((ROOT / 'erpnext_drive_integrations').rglob('doctype/*/*.json')):
            data = json.loads(path.read_text(encoding='utf-8'))
            if data.get('doctype') != 'DocType':
                continue
            names = {f.get('fieldname') for f in data.get('fields') or []}
            self.assertEqual([n for n in data.get('field_order') or [] if n not in names], [], str(path))
            self.assertEqual([p for p in data.get('permissions') or [] if 'fieldname' in p], [], str(path))
        entry = json.loads((ROOT / 'erpnext_drive_integrations/custom_hr/doctype/field_attendance_entry/'
                                   'field_attendance_entry.json').read_text(encoding='utf-8'))
        fields = {f['fieldname'] for f in entry['fields']}
        for name in ('key_signed', 'check_in_device', 'cue', 'cue_result', 'cue_offline', 'cue_id', 'own_face_problem'):
            self.assertIn(name, fields)

    def test_no_re_key_while_the_key_is_suspended(self):
        text = (ROOT / 'erpnext_drive_integrations/phone_app/signup.py').read_text(encoding='utf-8')
        body = text.split('def confirm_rekey(')[1].split(chr(10) + 'def ')[0]
        self.assertIn('if person and presence.suspended(person):', body)
        self.assertLess(body.index('presence.suspended('), body.index('_current(doc, version'))

    def test_work_from_home_skips_only_the_fence(self):
        # P174 joined with P172: the check-in and its correction from home carry the same photo, key signature and cue.
        text = (ROOT / 'erpnext_drive_integrations/custom_hr/service.py').read_text(encoding='utf-8')
        body = lambda name: text.split(f'def {name}(')[1].split(chr(10) + 'def ')[0]  # noqa: E731
        capture = body('self_capture')
        self.assertLess(capture.index('photo,proof,own_score=own_photo_proof(data,employee)'),
                        capture.index('return wfh_check_in('))
        self.assertIn('submitted_at=now_datetime(),**proof))', body('wfh_check_in'))
        correct = body('self_correct')
        self.assertLess(correct.index("presence.check_in_proof(data,sent_photo_bytes(data.get('photo')),document=late)"), correct.index('wfh_correct('))
        self.assertIn("_own_from_key_phone('Check out with the phone that holds your key.')", body('self_checkout'))
        self.assertLess(body('self_checkout').index('_own_from_key_phone('), body('self_checkout').index('wfh_check_out('))
        source = (ROOT / 'erpnext_drive_integrations/custom_hr/presence.py').read_text(encoding='utf-8')
        self.assertIn('return bool(wfh.approved_day(employee, day))', source)

    def test_the_payment_apps_paying_calls_and_the_stand_ins(self):
        from erpnext_drive_integrations.custom_hr import presence_hooks as h
        for path, name in presence.PAY_APP_CALLS.items():
            self.assertEqual(h.override_whitelisted_methods[path], 'erpnext_drive_integrations.custom_hr.presence.' + name)
            self.assertTrue(callable(getattr(presence, name)))
        for name in ('bulk_submit_cancel_or_update', 'run_doc_method', 'savedocs', 'data_import_start'):
            self.assertTrue(callable(getattr(presence, name)), name)
        text = (ROOT / 'erpnext_drive_integrations/custom_hr/presence_hooks.py').read_text(encoding='utf-8')
        self.assertIn('.get("notifications", True)) is False:', text, 'the stand-ins only when P118 is off')


class ReviewFixes(Site):
    """The independent review's findings, held."""

    def test_the_payment_apps_calls_need_the_phone(self):
        called = []
        with mock.patch.object(fake, 'get_attr', create=True, new=lambda path: (lambda **k: called.append(k) or 'paid')), \
                mock.patch.object(fake, 'call', create=True, new=lambda fn, **k: fn(**k)):
            self.sign_in('qr')
            self.refused('phone_only', lambda: presence.pay_make_payout_with_razorpayx(auth_id='a', docname='PE-1'))
            self.forget_device()
            self.refused('phone_only', lambda: presence.pay_bulk_pay_and_submit(auth_id='a', docnames='["PE-1"]'))
            self.assertEqual(called, [])
            self.sign_in('phone', sid='p')
            self.assertEqual(presence.pay_bulk_pay_and_submit(auth_id='a', docnames='["PE-1"]'), 'paid')

    def test_a_bulk_update_of_the_state_field_is_a_decision(self):
        self.sign_in('qr')
        with mock.patch.object(presence, '_workflow', return_value=Bag(workflow_state_field='workflow_state')):
            self.refused('phone_only', presence.check_queueing, 'Purchase Order', None, {'workflow_state': 'Approved'})
            self.forget_device()
            presence.check_queueing('Purchase Order', None, {'remarks': 'x'})
        with mock.patch.object(presence, '_workflow', return_value=None):
            self.refused('phone_only', presence.check_queueing, 'Leave Application', None, {'status': 'Approved'})
            self.forget_device()
            self.refused('phone_only', presence.check_queueing, 'Payroll Entry', 'submit_salary_slips')
            self.forget_device()
            presence.check_queueing('ToDo', 'submit')  # a plain submit, any device

    def test_an_import_that_updates_states_or_submits(self):
        self.sign_in('qr')
        with mock.patch.object(presence, '_workflow', return_value=Bag(workflow_state_field='workflow_state')):
            self.refused('phone_only', presence.check_import, Bag(doctype='Data Import', name='DI-1',
                                                                   reference_doctype='Purchase Order',
                                                                   import_type='Update Existing Records'))
        with mock.patch.object(presence, '_workflow', return_value=None):
            self.forget_device()
            self.refused('phone_only', presence.check_import, Bag(doctype='Data Import', name='DI-2',
                                                                   reference_doctype='Payment Entry'))
            self.forget_device()
            presence.check_import(Bag(doctype='Data Import', name='DI-3', reference_doctype='ToDo',
                                      submit_after_import=1))  # a submit: any device, after the check-in

    def test_approvals_without_a_workflow(self):
        def doc(doctype, field, old, new):
            before = None if old is None else Bag({field: old})
            return types.SimpleNamespace(doctype=doctype, name='X', get=lambda k: new if k == field else None,
                                         get_doc_before_save=lambda: before, is_new=lambda: old is None)
        self.assertEqual(presence.field_decision(doc('Leave Application', 'status', 'Open', 'Approved')), 'approve')
        self.assertEqual(presence.field_decision(doc('Expense Claim', 'approval_status', 'Draft', 'Rejected')),
                         'approve')
        self.assertEqual(presence.field_decision(doc('Shift Request', 'status', None, 'Approved')), 'approve')
        self.assertIsNone(presence.field_decision(doc('Leave Application', 'status', 'Approved', 'Approved')))
        self.assertIsNone(presence.field_decision(doc('Leave Application', 'status', None, 'Open')))
        self.sign_in('qr')
        with mock.patch.object(presence, 'workflow_action', return_value=None):
            self.refused('phone_only', presence.on_save, doc('Leave Application', 'status', 'Open', 'Approved'))

    def test_pay_by_the_accounts(self):
        accounts = {'Bank - X': 'Bank', 'Cash - X': 'Cash', 'Debtors - X': 'Receivable'}
        with mock.patch.object(fake, 'get_cached_value', create=True,
                               new=lambda doctype, name, field: accounts.get(name)):
            je = lambda kind, *names: Bag(doctype='Journal Entry', voucher_type=kind,  # noqa: E731
                                           accounts=[Bag(account=n) for n in names])
            self.assertTrue(presence.pays(je('Journal Entry', 'Debtors - X', 'Bank - X')))
            self.assertTrue(presence.pays(je('Contra Entry', 'Cash - X')))
            self.assertFalse(presence.pays(je('Journal Entry', 'Debtors - X')))
        self.assertTrue(presence.pays(Bag(doctype='Purchase Invoice', is_paid=1)))
        self.assertFalse(presence.pays(Bag(doctype='Purchase Invoice', is_paid=0)))

    def test_a_move_is_a_submit_only_when_every_step_between_is_marked(self):
        workflow = Bag(workflow_state_field='s', states=[Bag(state='A'), Bag(state='B')], transitions=[
            Bag(state='A', next_state='B', action='Send', sends_for_approval=1),
            Bag(state='A', next_state='B', action='Approve')])
        doc = types.SimpleNamespace(doctype='X', name='1', get=lambda k: 'B', get_doc_before_save=lambda: Bag(s='A'),
                                    is_new=lambda: False)
        with mock.patch.object(presence, '_workflow', return_value=workflow):
            self.assertEqual(presence.workflow_action(doc), 'approve')

    def test_night_shifts(self):
        self.assertTrue(rules.crosses_midnight('22:00:00', '06:00:00'))
        self.assertTrue(rules.crosses_midnight(datetime.timedelta(hours=22), datetime.timedelta(hours=6)))
        self.assertFalse(rules.crosses_midnight('09:00:00', '18:00:00'))
        presence.day_started_at.stop() if hasattr(presence.day_started_at, 'stop') else None
        with mock.patch.object(presence, '_shift_type', return_value='Night'), \
                mock.patch.object(fake.db, 'get_value', create=True, new=lambda doctype, name, fields=None, **k: (
                    ('22:00:00', '06:00:00') if isinstance(fields, list) else '22:00:00')):
            real = presence.day_started_at.__wrapped__ if hasattr(presence.day_started_at, '__wrapped__') else None
            del real
            from importlib import reload  # the real function, not the Site's stand-in
            import erpnext_drive_integrations.custom_hr.presence as module
            source = module.__dict__['day_started_at']
            original = getattr(source, '_mock_wraps', None)
            del original
        # read straight from the source: the night shift's day is the day it started
        text = (ROOT / 'erpnext_drive_integrations/custom_hr/presence.py').read_text(encoding='utf-8')
        body = text.split('def day_started_at(')[1].split('\ndef ')[0]
        self.assertIn('if rules.crosses_midnight(start, end) and now < rules.day_start(day, end, 0):', body)
        self.assertIn('return yesterday, rules.day_start(yesterday, start,', body)

    def test_an_unmatched_offline_check_in_does_not_count_until_approved(self):
        text = (ROOT / 'erpnext_drive_integrations/custom_hr/presence.py').read_text(encoding='utf-8')
        body = text.split('def checked_in(')[1].split('\ndef ')[0]
        self.assertIn("own_face_problem=['is', 'not set']", body)
        self.assertIn("dict(base, state='Approved')", body)

    def test_a_pending_check_in_counts_only_for_a_while(self):
        self.sign_in('phone')
        document = {'user': 'pm@x', 'offline': True, 'device_captured_at': '2026-12-02T08:55:00'}
        body, signature = signed(self.private, rules.CHECK_IN, document)
        fake.local.headers[presence.PENDING_HEADER] = f'{body}.{signature}'
        day = datetime.date(2026, 12, 2)
        self.assertTrue(presence.pending_check_in(day))
        key = next(k for k in fake.cache.data if k.startswith('p172:pending:'))
        fake.cache.data[key] -= presence.PENDING_MINUTES * 60 + 1
        self.assertFalse(presence.pending_check_in(day), 'it never arrived: it stops counting')

    def test_nobody_exempts_themselves(self):
        with mock.patch('erpnext_drive_integrations.custom_hr.access.is_manager', return_value=True, create=True):
            fake.session = Bag(user='admin@x', sid='x')
            with self.assertRaises(fake.PermissionError):
                presence.check_exemption(Bag(user='admin@x', reason='a promoter'))
            presence.check_exemption(Bag(user='promoter@x', reason='a promoter'))

    def test_own_check_out_from_the_key_phone(self):
        text = (ROOT / 'erpnext_drive_integrations/custom_hr/service.py').read_text(encoding='utf-8')
        self.assertIn("_own_from_key_phone('Check out with the phone that holds your key.')",
                      text.split('def self_checkout(')[1].split('\ndef ')[0])


class SigninService(unittest.TestCase):
    """The adapter to the sign-in service's CONTRACT.md section 8 (p173/signin-devices 16f0edd: the access check of the
    application app-keys-commands), against a fake API."""

    def setUp(self):
        fake.cache = Cache()
        self.sent, self.suspended, self.passing = [], None, True
        test = self

        class Client:
            def user(self, username):
                return {'pk': 42, 'username': username} if username == 'pm@x' else None

            def call(self, method, path, data=None, ok=(200,)):
                test.sent.append((method, path, data))
                if path.startswith('core/applications/app-keys-commands/check_access/?'):
                    from urllib.parse import parse_qs, urlsplit
                    query = {k: v[0] for k, v in parse_qs(urlsplit(path).query).items()}
                    if test.passing and query['action'] == 'suspend':
                        test.suspended = {'since': 'now', 'reason': query['reason']}
                    if test.passing and query['action'] == 'lift_suspension':
                        test.suspended = None
                    return {'passing': test.passing}
                if path == 'core/users/42/':
                    from cryptography.hazmat.primitives import serialization
                    from cryptography.hazmat.primitives.asymmetric import ec
                    der = ec.generate_private_key(ec.SECP256R1()).public_key().public_bytes(
                        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
                    return {'attributes': {'app_keys_suspension': test.suspended, 'app_keys': {
                        '7': {'kind': 'phone', 'credential_id': 'c', 'public_key_spki': base64.b64encode(der).decode()},
                        '8': {'kind': 'tablet', 'public_key_spki': 'AA=='}}}}
                raise AssertionError(path)
        patch = mock.patch.object(signin_service, 'client', return_value=Client())
        patch.start()
        self.addCleanup(patch.stop)

    def test_a_command_is_an_access_check_and_the_suspension_is_confirmed_on_the_person(self):
        self.assertTrue(signin_service.suspend_key('PM@x', '  away  today '))
        method, path, _ = next(row for row in self.sent if 'check_access' in row[1])
        self.assertEqual(method, 'GET')
        self.assertIn('person=42', path)
        self.assertIn('action=suspend', path)
        self.assertIn('reason=away+today', path)
        self.assertEqual(signin_service.suspension('pm@x')['reason'], 'away today')
        self.assertTrue(signin_service.lift_suspension('pm@x', 'restored'))
        self.assertIsNone(signin_service.suspension('pm@x'))
        self.assertTrue(signin_service.end_second_device_sessions('pm@x', 'network-mismatch'))

    def test_a_refusal_or_an_unconfirmed_suspension_is_not_done(self):
        self.passing = False
        with self.assertRaises(signin_service.Refused):
            signin_service.end_second_device_sessions('pm@x', 'idle')
        self.passing = True
        with mock.patch.object(signin_service, 'suspension', return_value=None):
            with self.assertRaises(signin_service.Unavailable):
                signin_service.suspend_key('pm@x', 'away')  # passing, but nothing recorded on the person
        with self.assertRaises(signin_service.Unavailable):
            signin_service.end_second_device_sessions('nobody@x')

    def held(self, answer):
        # The sign-up side's answer whether the key waits for its proof after an undone new phone (sixth review, 1).
        asked = []
        stub = types.ModuleType('erpnext_drive_integrations.phone_app.signup')
        stub.key_on_hold = lambda user, key_pk: asked.append((user, key_pk)) or answer
        patch = mock.patch.dict(sys.modules, {stub.__name__: stub})
        patch.start()
        self.addCleanup(patch.stop)
        package = sys.modules.get('erpnext_drive_integrations.phone_app')
        if package is not None:
            patch = mock.patch.object(package, 'signup', stub, create=True)
            patch.start()
            self.addCleanup(patch.stop)
        return asked

    def test_the_phone_keys_public_key_verifies(self):
        asked = self.held(False)
        key = signin_service.phone_public_key('pm@x')
        self.assertIn('spki', key)
        rules._public_key(key)  # an EC P-256 key
        self.assertEqual(len(asked), 1)

    def test_a_key_waiting_for_its_proof_signs_nothing_sixth_review_1(self):
        asked = self.held(True)
        with self.assertRaises(signin_service.Unavailable):
            signin_service.phone_public_key('pm@x')
        self.assertEqual(asked[0][0], 'pm@x')
        self.assertIsNone(fake.cache.get_value(signin_service._key_cache('pm@x')), 'a held key is never cached')

    def test_nobody_of_a_name_and_two_of_a_name_are_not_the_same(self):
        from erpnext_drive_integrations.phone_app import signup_authentik
        def rows(*names):
            answer = json.dumps({'results': [{'pk': n, 'username': name} for n, name in enumerate(names)]}).encode()
            return signup_authentik.Client('https://x', 't', send=lambda *a: (200, answer))
        logged, after = [], []
        with mock.patch.object(fake, 'log_error', lambda title=None, **_: logged.append(title)), \
                mock.patch.object(fake.db, 'after_commit', Bag(add=after.append), create=True):
            with mock.patch.object(signin_service, 'client', return_value=rows('other@x')):
                self.assertRaises(signin_service.NoAccount, signin_service.person_pk, 'pm@x')
            self.assertEqual(logged, [])
            with mock.patch.object(signin_service, 'client', return_value=rows('pm@x', 'PM@x')):
                for lines in (1, 2, 2):
                    with self.assertRaises(signin_service.Unavailable) as caught:
                        signin_service.person_pk('pm@x')
                    self.assertNotIsInstance(caught.exception, signin_service.NoAccount)
                    self.assertEqual(len(logged), lines, 'the first is rolled back and written again; the second is stored')
                    if lines == 2:
                        [mark() for mark in after]
                    after.clear()

    def test_an_account_of_another_name_is_found_by_the_last_sign_in_only_when_it_is_theirs(self):
        there = {'pk': 7, 'username': 'chief', 'uid': 'subject-7', 'email': 'Pm@x'}
        kept = {'username': 'chief', 'userid': 'subject-7'}
        asked = []

        def look(accounts, row):
            client = Bag(user=lambda name: accounts.get(name), pages=lambda path: asked.append(path) or [
                {'uuid': 'mine', 'user': 7}, {'uuid': 'another', 'user': 8}])
            with mock.patch.object(signin_service, 'client', return_value=client), mock.patch.object(fake.db, 'get_value', lambda *a, **k: row):
                try:
                    return signin_service.person_pk('pm@x'), signin_service.session_names('pm@x')
                except signin_service.Unavailable as error:
                    return type(error).__name__
        self.assertEqual(look({'chief': there}, kept), (7, ['mine']))
        self.assertIn('user__username=chief', asked[-1], 'their sessions too are asked for by the name they have there')
        self.assertEqual(look({'chief': there, 'pm@x': {'pk': 1, 'username': 'pm@x'}}, dict(kept, username='pm@x'))[0], 1, 'the address first')
        self.assertEqual(look({}, None), 'NoAccount')
        self.assertEqual(look({}, {'username': None, 'userid': None}), 'NoAccount')
        # Another name is kept: then nobody says that there is no account, and nobody else's is taken for it.
        for name, accounts, row in (('gone or renamed', {}, kept), ('signed in under the address', {}, dict(kept, username='PM@x')),
                                    ('no name kept', {}, dict(kept, username=None)), ('another subject', {'chief': dict(there, uid='subject-9')}, kept),
                                    ('no subject kept', {'chief': dict(there, uid='')}, dict(kept, userid=None)),
                                    ('another address', {'chief': dict(there, email='other@x')}, kept)):
            with self.subTest(name):
                self.assertEqual(look(accounts, row), 'NotKnown')

    def test_a_kept_key_is_asked_about_at_every_use(self):
        asked, cached = self.held(False), signin_service._key_cache('pm@x')
        key = signin_service.phone_public_key('pm@x')
        self.assertEqual(set(key), {'spki'})
        self.assertEqual(signin_service.phone_public_key('pm@x'), key)
        self.assertEqual(asked, [('pm@x', '7')] * 2, 'with its number, also when it comes from the cache')
        kept = fake.cache.get_value(cached)
        asked = self.held(True)
        fake.cache.set_value(cached, kept)   # a look-up from before the stop writes it back after the stop
        with self.assertRaises(signin_service.KeyHeld):
            signin_service.phone_public_key('pm@x')
        self.assertIsNone(fake.cache.get_value(cached))

    def test_a_key_kept_without_its_number_is_looked_up_anew(self):
        asked, cached = self.held(False), signin_service._key_cache('pm@x')
        fake.cache.set_value(cached, {'spki': 'from before this version'})
        self.assertNotEqual(signin_service.phone_public_key('pm@x')['spki'], 'from before this version')
        self.assertEqual(asked, [('pm@x', '7')])


DECIDED = ('Field Team Request', 'Field Attendance Entry', 'Purchase Order')


class SignedDecisions(Site):
    """P217 (S10), part 1: a verify, approve or pay from the key phone's app carries the phone key's signature over that
    very request. These fail if an unsigned, changed, moved, late, reused or wrongly kinded signature passes; if a
    web page or an Apple sign-in passes while their owner-only switch has its stricter default; or if an unsigned
    decision is refused while the owner's switch `decision_signature` is no (the owner's exception, any site)."""

    METHOD = 'erpnext_drive_integrations.custom_hr.api.verify'

    def setUp(self):
        super().setUp()
        for key, value in (('decision_web_view_unsigned', 'no'),):
            self.addCleanup(SETTINGS.__setitem__, key, SETTINGS[key])
            SETTINGS[key] = value
        self.addCleanup(SETTINGS.__setitem__, 'decision_signature', 'yes')

    def app_request(self, body=b'{"name":"FAE-1","request_id":"rrrrrrrrrrrrrrrrrrrr"}', path=None,
                    request_id='r' * 20, header=None, version=None):
        """The key phone's app (a native token from a phone sign-in), POSTing `body` to `path`."""
        self.sign_in('phone')
        fake.local.cloud_native_binding = _Row(device='phone')
        fake.local.request = types.SimpleNamespace(path=path or '/api/method/' + self.METHOD, method='POST',
                                                   get_data=lambda: body)
        fake.local.form_dict = {'request_id': request_id} if request_id else {}
        if version is not None:
            fake.local.form_dict['version'] = version
        fake.local.headers = {} if header is None else {rules.DECISION_HEADER: header}
        for name in ('p172_passed', presence.SIGNED_DECISION_LOCAL, presence.SIGNED_AGE_LOCAL, presence.NO_RELEASE_LOCAL,
                     presence.NEW_ENTRIES_LOCAL, presence.DECIDES_LOCAL, presence.WINDOW_DOCTYPE_LOCAL):
            if hasattr(fake.local, name):
                delattr(fake.local, name)

    def header(self, body=b'{"name":"FAE-1","request_id":"rrrrrrrrrrrrrrrrrrrr"}', private=None,
               kind=rules.DECISION, **changes):
        document = dict(user='pm@x', method=self.METHOD, request_id='r' * 20, body_sha256=rules.body_digest(body),
                        signed_at='2026-12-02T10:59:30', clock_offset_s=0)
        document.update(changes)
        raw, signature = signed(private or self.private, kind, document)
        return f'{raw}.{signature}'

    def test_a_signed_decision_passes_once(self):
        value = self.header()
        self.app_request(header=value)
        presence.guard('verify')
        presence.guard('approve')  # one check per request: the same signature covers every action in it
        self.app_request(header=value)
        self.refused('signature_used', presence.guard, 'verify')

    def test_a_changed_status_or_reason_of_a_missing_day_is_refused_P416(self):
        method = 'erpnext_drive_integrations.custom_hr.api.attendance_closing_enter'
        sent = dict(name='FMA-1', status='Absent', reason='Asked the supervisor', revision='1', leave_type='', request_id='r' * 20)
        body = json.dumps(sent).encode()
        for change in ({'status': 'Present'}, {'reason': 'Somebody said so'}, {'name': 'FMA-2'}, {'leave_type': 'Casual'}):
            self.app_request(body=json.dumps(dict(sent, **change)).encode(), path='/api/method/' + method,
                             header=self.header(body=body, method=method))
            self.refused('signature_mismatch', presence.guard, 'approve')
        self.app_request(body=body, path='/api/method/' + method)
        self.refused('signature_needed', presence.guard, 'approve')
        self.app_request(body=body, path='/api/method/' + method, header=self.header(body=body, method=method))
        presence.guard('approve')

    def test_a_strict_signature_counts_once_even_with_a_kept_answer_P241(self):
        # pn_join: its answer (a join key) is never kept, so a kept App Request under the same ID never lets it repeat.
        value = self.header()
        with mock.patch.object(fake.db, 'exists', side_effect=lambda doctype, filters=None: doctype == 'App Request'):
            self.app_request(header=value)
            presence.require_signed_decision('approve', strict=True)
            self.app_request(header=value)
            presence.require_signed_decision('approve')  # a decision: the kept answer lets the resend pass
            self.app_request(header=value)
            self.refused('signature_used', lambda: presence.require_signed_decision('approve', strict=True))

    def test_pn_join_through_the_real_signed_decision_P241(self):
        # Review of #360: the join key is made only after the real P217 check passed, and once per signature.
        from erpnext_drive_integrations.custom_hr import app_settings, send_token
        from erpnext_drive_integrations.private_network import phone
        method = 'erpnext_drive_integrations.custom_hr.api.pn_join'
        body = b'{"request_id":"rrrrrrrrrrrrrrrrrrrr"}'
        made = []
        maker = types.SimpleNamespace(
            phone_key=lambda tag, seconds, ephemeral: made.append(seconds) or ('one-time-key-value', '17'),
            expire_phone_key=lambda *a: None)
        values = {'private_network': 'yes', 'private_network_roles': [], 'private_network_key_minutes': 10,
                  'private_network_joins_per_day': 6}
        config = {'phones': {'control_url': 'https://vpn.example.com', 'server_address': '100.100.0.1:443'}}
        for patch in (mock.patch.object(app_settings, 'values', return_value=values),
                      mock.patch.object(phone, '_config', return_value=config),
                      mock.patch.object(phone, '_maker', return_value=maker),
                      mock.patch.object(phone, 'count_join', return_value=1),
                      mock.patch.object(send_token, 'in_use', return_value=False),
                      mock.patch.object(send_token, 'key_mark', return_value='f' * 64),
                      mock.patch.object(send_token, '_sign_in_ends_at',
                                        return_value=NOW[0] + datetime.timedelta(days=1)),
                      mock.patch.object(presence, 'suspended', return_value=False),
                      mock.patch.object(fake, 'get_roles', create=True, return_value=['Employee'])):
            patch.start()
            self.addCleanup(patch.stop)
        self.app_request(body=body, path='/api/method/' + method)
        self.refused('signature_needed', phone.join)
        self.app_request(body=body, path='/api/method/' + method, header=self.header(body=b'{}', method=method))
        self.refused('signature_mismatch', phone.join)
        self.assertEqual(made, [], 'no key without a valid signature')
        value = self.header(body=body, method=method)
        self.app_request(body=body, path='/api/method/' + method, header=value)
        self.assertEqual(phone.join()['key'], 'one-time-key-value')
        self.app_request(body=body, path='/api/method/' + method, header=value)
        self.refused('signature_used', phone.join)
        self.assertEqual(len(made), 1, 'one key per signature')

    def test_the_one_use_mark_outlives_every_time_the_signature_could_still_pass_M5(self):
        kept = []
        real = fake.cache.set
        with mock.patch.object(fake.cache, 'set', side_effect=lambda key, value, ex=None, nx=False:
                               kept.append(ex) or real(key, value, ex=ex, nx=nx)):
            self.app_request(header=self.header())
            presence.guard('verify')
        self.assertEqual(kept, [2 * 120 + 72 * 3600 + 60], 'signed_at may lie a window ahead: twice the window, the '
                         'longest resend time any kind may be set to (P311) and a minute')

    def test_a_decision_refused_after_its_signature_passed_may_be_sent_again_S10(self):
        class Callbacks(list):
            add = list.append

            def run(self):
                while self:
                    self.pop(0)()
        fake.db.after_rollback = Callbacks()
        self.addCleanup(delattr, fake.db, 'after_rollback')
        value = self.header()
        self.app_request(header=value)
        presence.guard('verify')
        fake.db.after_rollback.run()  # the decision was refused: the request is rolled back, nothing kept
        self.app_request(header=value)
        presence.guard('verify')  # the app's automatic resend, the same fingerprint
        fake.db.after_rollback.clear()  # this time it was carried out (committed): the mark stays
        self.app_request(header=value)
        self.refused('signature_used', presence.guard, 'verify')

    def rollbacks(self):
        class Callbacks(list):
            add = list.append

            def run(self):
                while self:
                    self.pop(0)()
        fake.db.after_rollback = Callbacks()
        self.addCleanup(delattr, fake.db, 'after_rollback')
        return fake.db.after_rollback

    def revision_is(self, current):
        meta = types.SimpleNamespace(has_field=lambda field: field == 'revision')
        exists, get_value = fake.db.exists, fake.db.get_value
        for patch in (mock.patch.object(fake, 'get_meta', create=True, new=lambda doctype: meta),
                      mock.patch.object(fake.db, 'exists', side_effect=lambda doctype, *a, **k:
                                        doctype in DECIDED or exists(doctype, *a, **k)),
                      mock.patch.object(fake.db, 'get_value', side_effect=lambda doctype, *a, **k:
                                        current if doctype in DECIDED else get_value(doctype, *a, **k))):
            patch.start()
            self.addCleanup(patch.stop)

    def test_a_lost_approve_and_a_lost_pay_are_resent_by_the_app_and_go_through_once_MD(self):
        # MD, 11 December 2026: approved with the fingerprint, then the network failed; the app resends by itself.
        # P311 (owner and MD, 20 December 2026): a payment only with signal by default; here the owner allows it the
        # most the code lets him, 4 hours.
        rollbacks = self.rollbacks()
        self.revision_is(3)
        SETTINGS['decision_resend_hours_payments'] = 4
        self.addCleanup(SETTINGS.__setitem__, 'decision_resend_hours_payments', 0)
        for action in ('approve', 'pay'):
            request_id = action[0] * 20
            body = action.encode()
            value = self.header(request_id=request_id, body=body)
            self.app_request(header=value, request_id=request_id, body=body)
            presence.guard(action)
            rollbacks.run()  # the server failed mid-way: rolled back, nothing kept
            NOW[0] = datetime.datetime(2026, 12, 2, 14, 0)  # no signal for three hours after the fingerprint
            self.addCleanup(NOW.__setitem__, 0, datetime.datetime(2026, 12, 2, 11, 0))
            self.app_request(header=value, request_id=request_id, body=body, version='3')
            self.refused('decision_too_old', presence.guard, action)  # past the window: only a named document
            rollbacks.run()
            self.app_request(header=value, request_id=request_id, body=body)
            presence.decides('Field Team Request', 'FTR-1')
            self.refused('stale_decision', presence.guard, action)  # and the revision it was decided on
            rollbacks.run()
            self.app_request(header=value, request_id=request_id, body=body, version='3')
            presence.decides('Field Team Request', 'FTR-1')
            presence.guard(action)  # the resend, the same signature, past decision_signature_seconds
            rollbacks.clear()  # carried out this time (committed)
            self.app_request(header=value, request_id=request_id, body=body)
            self.refused('signature_used', presence.guard, action)  # never twice (no kept answer here)
            self.app_request(header=value, request_id='x' * 20, body=body)
            self.refused('signature_mismatch', presence.guard, action)  # another request ID never rides on it
            NOW[0] = datetime.datetime(2026, 12, 2, 11, 0)

    def test_a_resend_after_decision_resend_hours_is_refused_MD(self):
        NOW[0] = datetime.datetime(2026, 12, 3, 11, 0, 31)  # 24 hours and a minute after the fingerprint
        self.addCleanup(NOW.__setitem__, 0, datetime.datetime(2026, 12, 2, 11, 0))
        self.revision_is(3)
        self.app_request(header=self.header(), version='3')
        self.refused('signature_expired', presence.guard, 'verify')
        # P311: `verify` is a team mark, so its own setting decides (decision_resend_hours: calls of no kind).
        SETTINGS['decision_resend_hours'] = 72
        self.addCleanup(SETTINGS.__setitem__, 'decision_resend_hours', 24)
        self.app_request(header=self.header(), version='3')
        self.refused('signature_expired', presence.guard, 'verify')
        # Its own 24 hours (at most 24 since the owner's limits of 21 December 2026): a minute inside them, accepted.
        NOW[0] = datetime.datetime(2026, 12, 3, 10, 58, 30)
        self.app_request(header=self.header(), version='3')
        presence.decides('Field Team Request', 'FTR-1')
        presence.guard('verify')

    def test_each_kind_has_its_own_late_window_on_the_servers_clock_P_next(self):
        # P311 (owner and MD, 20 December 2026): admin settings per kind, never hard-coded; checked here against the server's
        # clock, after the phone's measured clock difference, in the same age check.
        self.addCleanup(NOW.__setitem__, 0, datetime.datetime(2026, 12, 2, 11, 0))
        self.revision_is(3)
        approve = 'erpnext_drive_integrations.notifications.api.approval_decide'
        body = b'{"request_id":"rrrrrrrrrrrrrrrrrrrr"}'

        def sent_after(hours, action, doctype, method=approve, offset=0):
            NOW[0] = datetime.datetime(2026, 12, 2, 10, 59, 30) + datetime.timedelta(hours=hours)
            self.app_request(body=body, path='/api/method/' + method, version='3',
                             header=self.header(body=body, method=method, clock_offset_s=offset))
            presence.decides(doctype, 'PO-1' if doctype == 'Purchase Order' else 'FTR-1')
            return lambda: presence.guard(action)

        # A purchase approval: 4 hours by default.
        sent_after(3.9, 'approve', 'Purchase Order')()
        self.refused('signature_expired', sent_after(4.1, 'approve', 'Purchase Order'))
        # A phone 30 minutes slow (measured): its signature is 30 minutes older on the server's clock.
        self.refused('signature_expired', sent_after(3.9, 'approve', 'Purchase Order', offset=-1800))
        SETTINGS['decision_resend_hours_purchases'] = 8
        self.addCleanup(SETTINGS.__setitem__, 'decision_resend_hours_purchases', 4)
        sent_after(7.9, 'approve', 'Purchase Order')()
        # A payment: only with signal by default (0), whatever the call; within the signature's seconds it passes.
        error = self.refused('signature_expired', sent_after(0.05, 'pay', 'Purchase Order'))
        self.assertIn('needs signal', str(error))
        sent_after(60 / 3600, 'pay', 'Purchase Order')()
        # A call of no kind keeps decision_resend_hours.
        other = 'erpnext_drive_integrations.custom_hr.api.person_block'
        sent_after(23.9, 'approve', 'Field Team Request', method=other)()
        self.refused('signature_expired', sent_after(24.1, 'approve', 'Field Team Request', method=other))
        # P411: an administrator lets a blocked person in again only with signal, whatever is set.
        unblock = 'erpnext_drive_integrations.custom_hr.api.person_unblock'
        self.refused('signature_expired', sent_after(0.05, 'approve', 'Field Team Request', method=unblock))
        sent_after(60 / 3600, 'approve', 'Field Team Request', method=unblock)()
        # A document of no kind takes the fewest hours of any kind (payments' 0): only with signal (fail closed).
        self.refused('signature_expired', sent_after(0.05, 'approve', 'Sales Order'))
        sent_after(60 / 3600, 'approve', 'Sales Order')()

    def test_hr_makes_a_request_within_the_requests_own_kind_P311(self):
        # P311 (Opus review of b69e89b5a): hr_requests.make decides the Employee (no kind) and makes a request of its
        # own kind; a Compensatory Leave Request takes the fewer hours of attendance and leave.
        from erpnext_drive_integrations.custom_hr import hr_requests
        self.addCleanup(NOW.__setitem__, 0, datetime.datetime(2026, 12, 2, 11, 0))
        for key, value in (('decision_resend_hours_leave', 2), ('decision_resend_hours_attendance', 24)):
            self.addCleanup(SETTINGS.__setitem__, key, SETTINGS[key])
            SETTINGS[key] = value
        method = 'erpnext_drive_integrations.custom_hr.api.hr_request_make'
        body = b'{"request_id":"rrrrrrrrrrrrrrrrrrrr"}'

        class Passed(Exception):
            pass

        def made_after(hours, doctype):
            NOW[0] = datetime.datetime(2026, 12, 2, 10, 59, 30) + datetime.timedelta(hours=hours)
            self.app_request(body=body, path='/api/method/' + method,
                             header=self.header(body=body, method=method))

            def make():
                with mock.patch.object(hr_requests, '_fresh', side_effect=Passed):  # past the guard
                    hr_requests.make('EMP-2', doctype, '{}', 'r')
            return make

        error = self.refused('signature_expired', made_after(3, 'Compensatory Leave Request'))
        self.assertIn('too long ago', str(error))
        self.assertRaises(Passed, made_after(3, 'Attendance Request'))
        self.assertRaises(Passed, made_after(1.9, 'Compensatory Leave Request'))

    def test_a_late_decision_never_carries_a_stricter_kind_along_in_the_same_request_P311(self):
        # P311 (fail closed): the signature is checked once per request; a later guard of the same request (a bulk
        # call, a hook that pays) is checked against its own kind with the same age.
        self.addCleanup(NOW.__setitem__, 0, datetime.datetime(2026, 12, 2, 11, 0))
        self.revision_is(3)
        approve = 'erpnext_drive_integrations.notifications.api.approval_decide'
        body = b'{"request_id":"rrrrrrrrrrrrrrrrrrrr"}'

        def request(hours):
            NOW[0] = datetime.datetime(2026, 12, 2, 10, 59, 30) + datetime.timedelta(hours=hours)
            self.app_request(body=body, path='/api/method/' + approve, version='3',
                             header=self.header(body=body, method=approve))
            presence.decides('Purchase Order', 'PO-1')
            presence.guard('approve', 'Purchase Order')

        request(3)  # a purchase, 3 hours late: inside its 4 hours
        self.refused('signature_expired', presence.guard, 'pay', 'Payment Entry')  # the pay it reaches: needs signal
        request(3)
        self.refused('signature_expired', presence.guard, 'verify', 'Sales Order')  # a document of no kind
        request(3)
        presence.guard('approve', 'Leave Application')  # a kind with more hours passes
        request(60 / 3600)
        presence.guard('pay', 'Payment Entry')  # within the signature's own seconds: with signal, it passes

    def test_a_late_resend_over_a_changed_record_is_refused_stale_decision_Q(self):
        # Third review, Q: never over newer server data. Past the window the resend names the revision it decided on;
        # for the document the guard knows, that revision must still be the current one.
        NOW[0] = datetime.datetime(2026, 12, 2, 15, 0)
        self.addCleanup(NOW.__setitem__, 0, datetime.datetime(2026, 12, 2, 11, 0))
        meta = types.SimpleNamespace(has_field=lambda field: field == 'revision')
        for current, outcome in ((4, 'stale_decision'), (3, None)):  # `version`; `revision` below
            with mock.patch.object(fake, 'get_meta', create=True, new=lambda doctype: meta), \
                    mock.patch.object(fake.db, 'exists', side_effect=lambda *a, **k: True), \
                    mock.patch.object(fake.db, 'get_value', side_effect=lambda *a, **k: current):
                self.app_request(header=self.header(), version='3')
                if outcome:
                    self.refused(outcome, presence.require_signed_decision, 'approve', 'Field Team Request', 'FTR-1')
                else:
                    presence.require_signed_decision('approve', 'Field Team Request', 'FTR-1')
        self.revision_is(3)
        self.app_request(header=self.header())
        fake.local.form_dict['revision'] = '3'  # the calls that take `revision`
        presence.require_signed_decision('approve', 'Field Attendance Entry', 'FAE-1')
        self.app_request(header=self.header())  # a late call that names no document is never taken on any string
        fake.local.form_dict['version'] = '3'
        self.refused('decision_too_old', presence.require_signed_decision, 'approve')

    def late(self, **form):
        # A signed decision sent again four hours after the fingerprint: past decision_signature_seconds.
        NOW[0] = datetime.datetime(2026, 12, 2, 15, 0)
        self.addCleanup(NOW.__setitem__, 0, datetime.datetime(2026, 12, 2, 11, 0))
        self.app_request(header=self.header())
        fake.local.form_dict.update(form)

    def stored(self, values):
        # Documents without a `revision` field; `values` answers per field asked for.
        meta = types.SimpleNamespace(has_field=lambda field: False)
        for patch in (mock.patch.object(fake, 'get_meta', create=True, new=lambda doctype: meta),
                      mock.patch.object(fake.db, 'exists', side_effect=lambda *a, **k: True),
                      mock.patch.object(fake.db, 'get_value', side_effect=lambda doctype, name, field='name', *a, **k:
                                        values[field])):
            patch.start()
            self.addCleanup(patch.stop)

    def test_a_late_resend_compares_modified_as_the_app_got_it_fifth_review_5(self):
        moment = datetime.datetime(2026, 12, 2, 10, 0)  # str() drops the zero microseconds; rules.stamp keeps them
        self.stored({'modified': moment})
        # P311: a late approve of a Payment Entry is refused before this check (payments: only with signal).
        self.late()
        presence.decides('Payment Entry', 'DOC-1')
        self.refused('signature_expired', presence.require_signed_decision, 'approve')
        for doctype in ('Phone Sign-up Request', 'Vendor Onboarding'):
            for form in ({'version': '2026-12-02 10:00:00.000000'}, {'modified': '2026-12-02 10:00:00.000000'},
                         {'modified': '2026-12-02T10:00:00'}, {'version': str(moment)}):
                self.late(**form)
                presence.decides(doctype, 'DOC-1')
                presence.require_signed_decision('approve')
            self.late(modified='2026-12-02 10:00:00.000001')
            presence.decides(doctype, 'DOC-1')
            self.refused('stale_decision', presence.require_signed_decision, 'approve')

    def test_a_late_face_decision_compares_what_its_list_handed_out_fifth_review_4(self):
        registered = datetime.datetime(2026, 12, 1, 9, 30, 5, 120000)
        self.stored({'pending_enrolled_at': registered, 'modified': datetime.datetime(2026, 12, 2, 10, 0)})
        self.late(version=str(registered))  # what registrations_to_confirm hands out
        presence.decides('Face Enrolment', 'EMP-1', field='pending_enrolled_at')
        presence.require_signed_decision('approve')
        self.late(version=str(registered + datetime.timedelta(seconds=1)))  # registered again since
        presence.decides('Face Enrolment', 'EMP-1', field='pending_enrolled_at')
        self.refused('stale_decision', presence.require_signed_decision, 'approve')

    def test_a_late_undo_is_never_stale_fifth_review_Q(self):
        self.stored({'modified': datetime.datetime(2026, 12, 2, 14, 0)})
        self.late()  # no revision at all: the request changed since, as an Undo's request does
        presence.decides('Phone Sign-up Request', 'PSU-1', protective=True)
        presence.require_signed_decision('approve')
        self.late()
        presence.decides('Phone Sign-up Request', 'PSU-1')
        self.refused('stale_decision', presence.require_signed_decision, 'approve')

    def test_a_late_resend_says_when_it_was_made_offline_Q8(self):
        # Owner's answer Q8 on #383: a decision sent past the window carries the moment the phone made it.
        self.stored({'modified': datetime.datetime(2026, 12, 2, 14, 0)})
        fake.local.p217_made_offline = None
        self.late()
        presence.decides('Employee', 'EMP-1', protective=True)
        presence.require_signed_decision('approve')
        self.assertEqual(presence.made_offline_at(), '2026-12-02 10:59')  # signed at 10:59:30
        fake.local.p217_made_offline = None
        NOW[0] = datetime.datetime(2026, 12, 2, 11, 0)
        self.app_request(header=self.header())  # within the window: not made offline
        presence.require_signed_decision('approve')
        self.assertIsNone(presence.made_offline_at())

    def test_every_call_in_the_late_resend_table_names_its_document_fifth_review_6(self):
        # Sixth review, 3: per call, the document it names and the field it is compared on, as the table says.
        import re
        root = Path(__file__).resolve().parents[1]
        app = root / 'erpnext_drive_integrations'
        api = (app / 'custom_hr/API.md').read_text(encoding='utf-8')
        section = api.split('#### Late resends of signed decisions', 1)[1].split('\nNo late resend', 1)[0]
        rows = re.findall(r'^\| `([a-z_.]+)` \| ([^|]+) \| ([^|]+) \| [^|]+ \|$', section, re.M)
        self.assertGreaterEqual(len(rows), 19)

        def constant(source, name, module):
            found = re.search(rf'^{name} = (?:["\'](.+?)["\']|rules\.(\w+))$', source, re.M)
            if found and found.group(1):
                return found.group(1)
            rules_module = re.search(r'import (?:[\w, ]+, )?(\w+) as rules', source).group(1)
            other = (app / module.split('.')[0] / f'{rules_module}.py').read_text(encoding='utf-8')
            return re.search(rf'^{found.group(2)} = ["\'](.+?)["\']$', other, re.M).group(1)

        def has_revision(doctype):
            folder = doctype.lower().replace(' ', '_').replace('-', '_')
            files = list(app.glob(f'*/doctype/{folder}/{folder}.json'))
            return bool(files) and '"fieldname": "revision"' in files[0].read_text(encoding='utf-8')

        for path, document, compared in rows:
            module, name = path.rsplit('.', 1)
            source = (app / (module.replace('.', '/') + '.py')).read_text(encoding='utf-8')
            body = re.search(rf'^def {name}\(.*?(?=^def |\Z)', source, re.M | re.S)
            self.assertTrue(body, path)
            call = re.search(r'decides\(([^)]*)\)', body.group(0))
            self.assertTrue(call, path)
            args = [a.strip() for a in call.group(1).split(',')]
            compared = compared.strip().strip('`')
            if compared == 'never stale':
                self.assertIn('protective=True', args, path)
                continue
            self.assertNotIn('protective=True', args, path)
            fields = [a.split('=', 1)[1].strip('\'"') for a in args if a.startswith('field=')]
            if args[0] == 'doctype':  # the document the call is given
                self.assertTrue(document.startswith('the named'), path)
                self.assertEqual((fields, compared), ([], 'modified'), path)
                continue
            doctype = args[0].strip('\'"') if args[0][0] in '\'"' else constant(source, args[0], module)
            self.assertEqual(doctype, document.strip(), path)
            if compared in ('revision', 'modified'):
                self.assertEqual(fields, [], path)
                self.assertEqual(has_revision(doctype), compared == 'revision', path)
            else:
                self.assertEqual(fields, [compared], path)

    def test_every_decided_record_gets_a_revision_b95(self):
        # b95: a row without a revision gave the app nothing to send on a late resend.
        import importlib
        patch = importlib.import_module('erpnext_drive_integrations.custom_hr.patches.revision_never_empty')
        ran = []
        with mock.patch.object(fake.db, 'get_table_columns', create=True,
                               new=lambda doctype: ['name', 'revision'] if doctype != 'Field Team Request' else ['name']), \
                mock.patch.object(fake.db, 'sql', create=True, new=lambda query, *a, **k: ran.append(query)):
            patch.execute()
        self.assertEqual(ran, ["UPDATE `tabField Attendance Entry` SET revision=1 WHERE revision IS NULL OR revision=0",
                               "UPDATE `tabField Attendance Exception` SET revision=1 WHERE revision IS NULL OR "
                               "revision=0"])
        root = Path(__file__).resolve().parents[1]
        self.assertIn('custom_hr.patches.revision_never_empty',
                      (root / 'erpnext_drive_integrations/patches.txt').read_text(encoding='utf-8'))

    def test_the_site_walk_close_carries_its_own_signature_not_a_decisions_b95(self):
        # b95: BoundaryWalk.CLOSE is signed by the boundary signature over the walked points; it is not a decision, so
        # X-Signed-Decision is never asked for it (API.md says so).
        import re
        root = Path(__file__).resolve().parents[1]
        source = (root / 'erpnext_drive_integrations/custom_hr/site_boundary_service.py').read_text(encoding='utf-8')
        close = re.search(r'^def close\(.*?(?=^@|^def |\Z)', source, re.M | re.S).group(0)
        self.assertIn('verify_recording', close)
        for gate in ('guard(', 'require_signed_decision', 'decides('):
            self.assertNotIn(gate, close)
        api = (root / 'erpnext_drive_integrations/custom_hr/API.md').read_text(encoding='utf-8')
        self.assertIn('The site walk\'s close is not a decision', api)

    def test_the_one_use_mark_lasts_the_resend_time_too(self):
        kept = []
        real = fake.cache.set
        with mock.patch.object(fake.cache, 'set', side_effect=lambda key, value, ex=None, nx=False:
                               kept.append(ex) or real(key, value, ex=ex, nx=nx)):
            self.app_request(header=self.header())
            presence.guard('verify')
        self.assertEqual(kept, [2 * 120 + 72 * 3600 + 60], 'a carried-out decision is never carried out again, even '
                         'after the owner raises a kind to its most hours (P311)')

    def test_a_payout_that_went_out_before_a_rollback_is_resent_only_with_the_owners_setting(self):
        # Third review, 3: RazorpayX pays on the Payment Entry's submit, keyed by the entry's name, before the request
        # commits. By default (`pay_resend_after_rollback` no) that pay keeps its mark: the person pays again by hand.
        # With yes, and while the vendor still keys by the entry's name, the resend gets the provider's first payout.
        rollbacks = self.rollbacks()
        payouts = {}

        def provider(entry):  # the provider's idempotency: one payout per key
            payouts.setdefault(entry.name, len(payouts) + 1)

        signed = {}

        def request(doc, request_id):
            body = request_id.encode()
            value = signed.setdefault(request_id, self.header(request_id=request_id, body=body))  # one fingerprint
            self.app_request(header=value, request_id=request_id, body=body)
            with mock.patch.object(presence, 'workflow_action', return_value=None):
                presence.on_submit(doc)
            provider(doc)  # the vendor's on_submit, after ours

        saved = Bag(doctype='Payment Entry', name='PE-7', make_bank_online_payment=1, flags={})
        for setting, vendor, released in (('no', True, False), ('yes', False, False), ('yes', True, True)):
            SETTINGS['pay_resend_after_rollback'] = setting
            self.addCleanup(SETTINGS.__setitem__, 'pay_resend_after_rollback', 'no')
            request_id = (setting + str(vendor))[0:4].ljust(20, 'z')
            with mock.patch.object(presence, 'payout_key_is_entry_name', return_value=vendor):
                request(saved, request_id)
                rollbacks.run()  # e.g. the answer's own save failed after the payout
                if released:
                    request(saved, request_id)
                else:
                    self.app_request(header=signed[request_id], request_id=request_id, body=request_id.encode())
                    with mock.patch.object(presence, 'workflow_action', return_value=None):
                        self.refused('signature_used', presence.on_submit, saved)
            rollbacks.clear()
        self.assertEqual(payouts, {'PE-7': 1}, 'one payout, whatever was resent')
        # A pay with no outside payout (here a Journal Entry) is released after a rollback, the MD's resend.
        request(Bag(doctype='Journal Entry', name='JV-1', voucher_type='Bank Entry', flags={}), 'j' * 20)
        rollbacks.run()
        request(Bag(doctype='Journal Entry', name='JV-1', voucher_type='Bank Entry', flags={}), 'j' * 20)

    def test_a_new_entry_inserted_then_submitted_keeps_its_mark_5(self):
        # Third review, 5: Frappe's flags as they are: `in_insert` is True during an insert's own submit and False
        # for a later `submit()` of the same document in the same request; after_insert notes the entry.
        rollbacks = self.rollbacks()
        SETTINGS['pay_resend_after_rollback'] = 'yes'
        self.addCleanup(SETTINGS.__setitem__, 'pay_resend_after_rollback', 'no')
        entry = Bag(doctype='Payment Entry', name='PE-NEW-1', make_bank_online_payment=1, flags={'in_insert': False})
        body = b'new'
        value = self.header(request_id='n' * 20, body=body)
        self.app_request(header=value, request_id='n' * 20, body=body)
        presence.note_new_entry(entry)  # insert() as a draft
        with mock.patch.object(presence, 'workflow_action', return_value=None), \
                mock.patch.object(presence, 'payout_key_is_entry_name', return_value=True):
            presence.on_submit(entry)  # then submit() in the same request
            rollbacks.run()
            self.app_request(header=value, request_id='n' * 20, body=body)
            self.refused('signature_used', presence.on_submit, entry)

    def test_the_payment_apps_calls_run_under_their_request_id_4(self):
        # Third review, 4: a pay carried out whose answer was lost: the resend gets the first answer, the guard does not
        # run again (never `signature_used`, never "do it again").
        kept, paid = {}, []

        def once(method, request_id, action, content=None, **_):
            if request_id not in kept:
                kept[request_id] = action()
            return kept[request_id]
        from erpnext_drive_integrations.custom_hr import request_log
        with mock.patch.object(request_log, 'once', side_effect=once), \
                mock.patch.object(fake, 'get_attr', create=True, new=lambda path: (lambda **k: paid.append(k) or 'paid')), \
                mock.patch.object(fake, 'call', create=True, new=lambda fn, **k: fn(**k)), \
                mock.patch.object(presence, 'guard', side_effect=lambda *a: paid.append('guard')):
            for _ in range(2):
                self.assertEqual(presence.pay_make_payout_with_razorpayx(auth_id='a', docname='PE-1',
                                                                         request_id='p' * 20), 'paid')
        self.assertEqual(paid, ['guard', {'auth_id': 'a', 'docname': 'PE-1'}], 'paid once; the request ID is ours')

    def test_the_vendors_payout_key_is_read_from_its_source(self):
        # PAYMENT-3, a tripwire: the vendor keys a payout by the Payment Entry's name on the path that pays; if its code
        # changes, every pay keeps its mark.
        api = types.ModuleType('razorpayx_integration.razorpayx_integration.apis.payout')
        maker = types.ModuleType('razorpayx_integration.razorpayx_integration.utils.payout')
        sources = {
            '_set_idempotency_key_header': 'self.payout_headers["X-Payout-Idempotency"] = to_hyphenated(self.source_docname)',
            '_make_payout': 'self._set_idempotency_key_header(json)\nreturn self.post(json=json, headers=self.payout_headers)',
            'pay': 'return self._make_payout(payout_details)',
            'PayoutWithPaymentEntry': '{"source_docname": self.doc.name}'}

        def named(name):
            def method(self, *a):
                return None
            method.__name__ = name
            return method
        api.RazorpayXPayout = type('RazorpayXPayout', (), {n: named(n) for n in ('_set_idempotency_key_header',
                                                                                  '_make_payout')})
        api.RazorpayXCompositePayout = type('RazorpayXCompositePayout', (), {'pay': named('pay')})
        api.RazorpayXLinkPayout = type('RazorpayXLinkPayout', (), {'pay': named('pay')})
        maker.PayoutWithPaymentEntry = type('PayoutWithPaymentEntry', (), {})
        import inspect
        with mock.patch.dict(sys.modules, {api.__name__: api, maker.__name__: maker}), \
                mock.patch.object(inspect, 'getsource', side_effect=lambda obj: sources[obj.__name__]):
            self.assertTrue(presence.payout_key_is_entry_name())
            for key, changed in (('_set_idempotency_key_header', 'self.payout_headers["X-Payout-Idempotency"] = '
                                  'frappe.generate_hash()'),
                                 ('_make_payout', 'return self.post(json=json)'),  # the header no longer set or sent
                                 ('pay', 'return self.post(json=payout_details)'),  # a payout kind around it
                                 ('PayoutWithPaymentEntry', '{"source_docname": frappe.generate_hash()}')):
                kept = sources[key]
                sources[key] = changed
                self.assertFalse(presence.payout_key_is_entry_name(), key)
                sources[key] = kept
        self.assertFalse(presence.payout_key_is_entry_name(), 'not installed: not proven')

    def test_the_new_entry_hook_is_registered_and_does_its_work_5(self):
        # Fourth review, 5: through the hooks as Frappe reads them; fails if the presence_hooks line is removed.
        import importlib
        from erpnext_drive_integrations.custom_hr import presence_hooks as h
        handlers = h.doc_events.get('Payment Entry', {}).get('after_insert')
        handlers = [handlers] if isinstance(handlers, str) else list(handlers or [])
        self.assertEqual(handlers, ['erpnext_drive_integrations.custom_hr.presence.note_new_entry'])
        module, _, function = handlers[0].rpartition('.')
        entry = Bag(doctype='Payment Entry', name='PE-NEW-9', make_bank_online_payment=1, flags={})
        self.app_request()
        self.assertFalse(presence.keep_mark_for(entry))
        getattr(importlib.import_module(module), function)(entry, 'after_insert')
        self.assertTrue(presence.keep_mark_for(entry))

    def test_which_pay_keeps_its_mark(self):
        self.assertTrue(presence.keep_mark_for(Bag(doctype='Payment Entry', make_bank_online_payment=1,
                                                   flags={'in_insert': True})))
        for doc in (Bag(doctype='Payment Entry', make_bank_online_payment=1, flags={}),  # saved before
                    Bag(doctype='Payment Entry', make_bank_online_payment=0, flags={'in_insert': True}),  # no payout
                    Bag(doctype='Journal Entry', flags={'in_insert': True}), Bag(doctype='Payment Entry')):
            self.assertFalse(presence.keep_mark_for(doc))

    def test_a_resend_whose_answer_is_kept_passes_to_its_first_answer(self):
        value = self.header()
        self.app_request(header=value)
        presence.guard('verify')
        self.app_request(header=value)
        with mock.patch.object(fake.db, 'exists', side_effect=lambda doctype, filters=None: doctype == 'App Request'
                               and filters == {'request_id': 'r' * 20, 'user': 'pm@x'}):
            presence.guard('verify')

    def test_p290_an_exempt_decision_is_still_signed(self):
        presence.checked_in.return_value = False
        self.app_request()
        self.refused('signature_needed', presence.guard, 'approve', None, None, None, False)

    def test_unsigned_is_refused_and_submit_is_never_signed(self):
        self.app_request()
        self.refused('signature_needed', presence.guard, 'approve')
        self.app_request(header='no-dot')
        self.refused('signature_needed', presence.guard, 'pay')
        self.app_request()
        presence.guard('submit')

    def test_a_changed_body_another_call_request_or_person_is_refused(self):
        self.app_request(body=b'{"name":"FAE-2"}', header=self.header())
        self.refused('signature_mismatch', presence.guard, 'verify')
        self.app_request(path='/api/method/erpnext_drive_integrations.custom_hr.api.review', header=self.header())
        self.refused('signature_mismatch', presence.guard, 'verify')
        self.app_request(request_id='s' * 20, header=self.header())
        self.refused('signature_mismatch', presence.guard, 'verify')
        self.app_request(request_id=None, header=self.header())
        self.refused('signature_mismatch', presence.guard, 'verify')
        self.app_request(header=self.header(user='hr@x'))
        self.refused('signature_mismatch', presence.guard, 'verify')

    def test_another_kind_or_another_key_is_refused(self):
        for kind in (rules.CHECK_IN, 'late-self-correct', rules.HEARTBEAT):
            self.app_request(header=self.header(kind=kind))
            self.refused('signature_invalid', presence.guard, 'verify')
        self.app_request(header=self.header(private=key_pair()[0]))
        self.refused('signature_invalid', presence.guard, 'verify')

    def test_the_time_window_after_the_clock_difference(self):
        SETTINGS['decision_resend_hours_team_marks'] = 0  # the window alone (the resend time has its own tests)
        self.addCleanup(SETTINGS.__setitem__, 'decision_resend_hours_team_marks', 24)
        self.app_request(header=self.header(signed_at='2026-12-02T10:57:59'))
        self.refused('signature_expired', presence.guard, 'verify')
        self.assertNotIn('reason', fake.local.response, 'too old: no reason, the phone says its own words')
        self.app_request(header=self.header(signed_at='2026-12-02T11:02:01'))
        error = self.refused('signature_expired', presence.guard, 'verify')
        self.assertIn("clock is ahead", str(error), 'P311: a phone clock ahead is said as such, never "needs signal"')
        # P311 (owner's review of b5cff820): the app tells the two apart by this field, never by the sentence.
        self.assertEqual(fake.local.response.get('reason'), presence.CLOCK_AHEAD)
        self.app_request(header=self.header(signed_at='2026-12-02T10:57:59', clock_offset_s=60))  # phone 1 min slow
        presence.guard('verify')
        self.app_request(header=self.header(signed_at='yesterday'))
        self.refused('signature_invalid', presence.guard, 'verify')
        SETTINGS['decision_signature_seconds'] = 600
        self.addCleanup(SETTINGS.__setitem__, 'decision_signature_seconds', 120)
        self.app_request(header=self.header(signed_at='2026-12-02T10:52:00'))
        presence.guard('verify')

    def test_the_key_cannot_be_checked(self):
        self.app_request(header=self.header())
        with mock.patch.object(signin_service, 'phone_public_key', side_effect=signin_service.Unavailable('down')):
            self.refused('key_check_unavailable', presence.guard, 'verify')

    def test_a_web_page_on_the_phone_only_with_its_switch_O3(self):
        self.sign_in('phone')
        self.refused('signature_needed', presence.guard, 'approve')
        SETTINGS['decision_web_view_unsigned'] = 'yes'
        self.sign_in('phone', sid='web-2')
        presence.guard('approve')

    def test_an_apple_sign_in_goes_unsigned_only_while_apple_signin_approvals_is_on_O2(self):
        # The owner, 11 December 2026 on #225: allowed, but only while the existing switch is on, and each such
        # decision recorded for the owner's daily summary; no looser path of its own.
        self.addCleanup(SETTINGS.__setitem__, 'apple_signin_approvals', 'no')
        fake.conf = Bag(cloud_sso_enforced=True, cloud_apple_exception_group='Apple Users')
        claims = {'unformat_device': 'apple', 'groups': ['Apple Users']}
        for sid, switch in (('a1', 'no'), ('a2', 'yes')):
            SETTINGS['apple_signin_approvals'] = switch
            fake.session = Bag(user='pm@x', sid=sid)
            fake.flags.cloud_oidc_claims = dict(claims, sid='o-' + sid, sub='s')
            fake.local.request = types.SimpleNamespace(path='/api/method/x', method='POST',
                                                       cookies=types.SimpleNamespace(get=lambda k, d='': ''))
            with mock.patch.object(sso, 'cookie'):
                sso.on_session_creation(types.SimpleNamespace(user='pm@x'))
            fake.flags.cloud_oidc_claims = None
            self.forget_device()
            with mock.patch.object(presence, 'record_apple') as recorded:
                if switch == 'no':
                    self.refused('signature_needed', presence.require_signed_decision, 'approve')
                    self.assertRaises(Exception, presence.guard, 'approve')
                    recorded.assert_not_called()
                else:
                    presence.guard('approve')
                    recorded.assert_called_once()  # in the owner's daily summary (apple_daily_digest)
            self.forget_device()

    def test_switched_off_by_the_owners_exception_on_any_site(self):
        # O1 (no only on a test site) replaced by the owner's exception (owner, 14 December 2026: "ok"): the setting
        # as it applies (the owner's own save; a write around the page is held, app_settings.values) is obeyed on
        # every tier, and an unsigned decision passes while it is no.
        from erpnext_drive_integrations.custom_hr import app_settings
        self.app_request()
        self.refused('signature_needed', presence.guard, 'verify')  # the default: signed
        SETTINGS['decision_signature'] = 'no'
        for tier in (False, True):
            with mock.patch.object(app_settings, 'test_tier', return_value=tier):
                self.app_request()
                presence.guard('verify')
        SETTINGS['decision_signature'] = 'yes'
        self.app_request()
        self.refused('signature_needed', presence.guard, 'verify')
        with mock.patch.dict('os.environ', {'CLOUD_DEPLOYMENT_TIER': 'test'}):
            fake.conf = Bag(cloud_sso_enforced=True, cloud_test_copy=True)
            self.assertTrue(app_settings.test_tier())
            fake.conf = Bag(cloud_sso_enforced=True, cloud_test_copy='yes')
            self.assertFalse(app_settings.test_tier())

    def test_the_rule_is_pure(self):
        document = dict(user='u', method='m', request_id='r' * 20, body_sha256='b', signed_at='2026-12-02T11:00:00')
        sent = dict(user='u', method='m', request_id='r' * 20, body_sha256='b')
        now = datetime.datetime(2026, 12, 2, 11, 0)
        self.assertIsNone(rules.decision_problem(document, sent, now, 120))
        for key in rules.DECISION_SIGNED:
            self.assertEqual(rules.decision_problem(dict(document, **{key: None}), sent, now, 120),
                             ('signature_mismatch', key))
            self.assertEqual(rules.decision_problem(dict(document, **{key: 7}), dict(sent, **{key: 7}), now, 120),
                             ('signature_mismatch', key), 'only text counts')
        self.assertEqual(rules.decision_problem(dict(document, clock_offset_s='x'), sent, now, 120),
                         ('signature_invalid', 'signed_at'))
        self.assertEqual(rules.body_digest(b''), rules.body_digest(None))
        # The resend time reaches back only: a signature from the future is held to the window.
        for signed_at, problem in (('2026-12-01T11:00:00', None), ('2026-12-01T10:59:59', ('signature_expired',
                                   'signed_at')), ('2026-12-02T11:02:01', ('signature_expired', 'signed_at'))):
            self.assertEqual(rules.decision_problem(dict(document, signed_at=signed_at), sent, now, 120,
                                                    resend_seconds=24 * 3600), problem, signed_at)


class Settings(unittest.TestCase):
    def test_every_setting_has_its_default_range_and_owner(self):
        from erpnext_drive_integrations.custom_hr import app_settings as s
        expected = {'check_in_grace_minutes': (60, 15, 240, False), 'presence_day_start_hour': (9, 0, 23, False),
                    'check_in_cue_seconds': (30, 10, 120, True), 'same_network_check_minutes': (15, 15, 30, False),
                    'second_device_idle_minutes': (30, 15, 60, True), 'second_device_max_hours': (4, 1, 4, True)}
        for key, (default, low, high, owner) in expected.items():
            setting = s.BY_KEY[key]
            self.assertEqual((setting.default, setting.low, setting.high, setting.owner_only),
                             (default, low, high, owner), key)
            with self.assertRaises(s.SettingError):
                s.check(setting, high + 1)
            with self.assertRaises(s.SettingError):
                s.check(setting, low - 1)
        self.assertEqual((s.BY_KEY['same_network_rule'].default, s.BY_KEY['same_network_rule'].owner_only),
                         ('no', False))
        self.assertEqual((s.BY_KEY['check_in_offline_allowed'].default,
                          s.BY_KEY['check_in_offline_allowed'].owner_only), ('yes', True))
        fields = {f['fieldname']: f for f in json.loads((ROOT / 'erpnext_drive_integrations/custom_hr/doctype/'
                                                         'phone_app_settings/phone_app_settings.json').read_text(
            encoding='utf-8'))['fields']}
        for key in list(expected) + ['same_network_rule', 'check_in_offline_allowed']:
            self.assertEqual(bool(fields[key].get('permlevel')), s.BY_KEY[key].owner_only, key)


if __name__ == '__main__':
    unittest.main()
