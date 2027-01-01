"""P144 and the owner's decisions of 1 December 2026 ("all as recommended"): 12, 13 and 26.

12. The load test's stand-in for the phone hardware check works only on a marked test copy, only until a time at
    most 8 hours ahead, only for made-up accounts; a made-up phone gets made-up workers only and keeps nothing after
    the run; production refuses the switch, every deploy strips it, and the drift check counts it and the phones.
13. and 26. Pay records are seen by the person, the HR Head (HR Manager) and the admin only, never by HR User or a
    manager through the "reports to" tree; never shared or assigned to anyone else; the Employee pay fields at
    permission level 1; a person reads their own through `my_pay_details`. The hooks load whatever features are on.

Also: custom_hr/permissions.has_permission takes Frappe's `ptype`.

The project's own modules run for real with Frappe faked (the harness of test_custom_hr_face_rules.py). What only a
real site shows (Frappe applying the hooks to lists, forms, shares and dashboards, the property setters, the stand-in
on the test site, the load numbers) is checked on the test site (docs/sop/load-test.md, register HRMS-6).
"""
import base64
import datetime
import json
import os
import sys
import tempfile
import types
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tools'))
sys.path.insert(0, str(ROOT / 'tests'))  # the bench has a top-level `tests` package of its own, which wins over ours
from test_custom_hr_face_rules import NOW, Base, Doc, Refused  # noqa: E402

QA = 'attendance-qa.example.net'
UNTIL = 'custom_hr_face_test_stand_in_until'


def self_signed(curve='p256'):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    key = ec.generate_private_key(ec.SECP384R1() if curve == 'p384' else ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'test')])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(minutes=1))
            .not_valid_after(now + datetime.timedelta(days=1)).sign(key, hashes.SHA256()))
    return cert.public_bytes(serialization.Encoding.DER)


def later(hours):
    return str(NOW + datetime.timedelta(hours=hours))


class Harness(Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.frappe.whitelist = lambda *a, **k: (lambda fn: fn)
        from erpnext_drive_integrations.custom_hr import face_phone, pay_privacy, permissions
        cls.m.phone, cls.m.pay, cls.m.perms = face_phone, pay_privacy, permissions

    def setUp(self):
        super().setUp()
        self.env = os.environ.get('CLOUD_DEPLOYMENT_TIER')
        self.logged = []
        self.frappe.logger = lambda name=None: types.SimpleNamespace(warning=self.logged.append, info=self.logged.append)

    def tearDown(self):
        super().tearDown()
        if self.env is None:
            os.environ.pop('CLOUD_DEPLOYMENT_TIER', None)
        else:
            os.environ['CLOUD_DEPLOYMENT_TIER'] = self.env

    def test_site(self, until=2):
        os.environ['CLOUD_DEPLOYMENT_TIER'] = 'test'
        self.frappe.conf.update(cloud_test_copy=True)
        if until is not None:
            self.frappe.conf[UNTIL] = later(until)


# ---------- 12. the stand-in for the phone hardware check ----------

class StandIn(Harness):
    def test_on_only_on_a_marked_test_copy_until_its_time(self):
        p = self.m.phone
        self.assertFalse(p.test_stand_in_on())
        self.test_site(until=None)
        self.assertFalse(p.test_stand_in_on())  # the test site alone is not enough
        for value in (True, 1, 'yes', later(-1), later(9), later(24 * 30)):
            self.frappe.conf[UNTIL] = value
            self.assertFalse(p.test_stand_in_on(), value)  # a switch, a past time, or more than 8 hours ahead
        self.frappe.conf[UNTIL] = later(7.9)
        self.assertTrue(p.test_stand_in_on())
        self.frappe.conf.pop(UNTIL)
        self.frappe.conf['custom_hr_face_test_stand_in'] = True
        self.assertFalse(p.test_stand_in_on())  # the first true/false form switches nothing on any more
        self.frappe.conf[UNTIL] = later(2)
        os.environ['CLOUD_DEPLOYMENT_TIER'] = 'production'
        self.assertFalse(p.test_stand_in_on())  # never in production, whatever the site config says
        os.environ['CLOUD_DEPLOYMENT_TIER'] = 'test'
        self.frappe.conf['cloud_test_copy'] = False
        self.assertFalse(p.test_stand_in_on())

    def test_only_for_made_up_accounts(self):
        p = self.m.phone
        self.test_site()
        self.assertTrue(p.test_stand_in_for(f'fake-load-supervisor01@{QA}'))
        self.assertTrue(p.test_stand_in_for(f'FAKE-SUPERVISOR@{QA.upper()}'))
        for user in ('real.person@company.example', f'x@{QA}.evil.example', f'{QA}@other.example', '', None):
            self.assertFalse(p.test_stand_in_for(user), user)

    def test_state_for_the_drift_check_is_yes_no_and_a_count(self):
        p = self.m.phone
        self.frappe.db.count = lambda doctype, filters=None: 3 if filters == {'attestation_code': p.STAND_IN_CODE,
                                                                             'state': 'Active'} else 0
        os.environ['CLOUD_DEPLOYMENT_TIER'] = 'production'
        self.frappe.conf[UNTIL] = later(2)
        self.assertEqual(p.test_stand_in_state(), {'tier': 'production', 'switch': True, 'active': False,
                                                   'stand_in_phones': 3})
        self.frappe.conf.clear()
        self.assertFalse(p.test_stand_in_state()['switch'])

    def register(self, user, der):
        p = self.m.phone
        saved = []
        self.patch(p, 'require_user', lambda: user)
        self.patch(p, 'needs_face_part', lambda u: True)
        self.patch(p, 'revoked_for', lambda **kw: False)
        self.patch(p, '_take_challenge', lambda u, d: b'challenge')
        self.patch(p, '_phone', lambda u, d: None)
        self.patch(p, '_save', saved.append)
        self.patch(p, 'answer_state', lambda doc, limits=None: {'phone_state': {'state': doc.state}})
        self.patch(p, 'current_revocations', lambda limits=None: self.fail('a stand-in never reads Google\'s list'))
        self.frappe.get_doc = lambda values: Doc(values)
        chain = json.dumps([base64.b64encode(der).decode()])
        return p.register('a' * 24, chain), saved

    def test_a_made_up_phone_is_registered_and_marked(self):
        p = self.m.phone
        self.test_site()
        answer, saved = self.register(f'fake-load-supervisor01@{QA}', self_signed())
        doc = saved[0]
        self.assertEqual(answer['phone_state'], {'state': 'Active'})
        self.assertEqual((doc.state, doc.face_granted, doc.attestation_code, doc.key_kind),
                         ('Active', 1, p.STAND_IN_CODE, 'EC'))
        self.assertTrue(doc.public_key and len(doc.key_sha256) == 64)
        self.assertTrue(any('test stand-in' in str(line) for line in self.logged))

    def test_a_real_person_still_needs_the_hardware_check_on_the_test_site(self):
        p = self.m.phone
        self.test_site()
        self.patch(p, '_attestation_config', lambda: (_ for _ in ()).throw(Refused('real check reached')))
        with self.assertRaises(Refused) as caught:
            self.register('real.person@company.example', self_signed())
        self.assertIn('real check reached', str(caught.exception))

    def test_off_the_test_site_the_real_check_runs_for_made_up_accounts_too(self):
        p = self.m.phone
        os.environ['CLOUD_DEPLOYMENT_TIER'] = 'production'
        self.frappe.conf.update(cloud_test_copy=True, **{UNTIL: later(2)})
        self.patch(p, '_attestation_config', lambda: (_ for _ in ()).throw(Refused('real check reached')))
        with self.assertRaises(Refused):
            self.register(f'fake-load-supervisor01@{QA}', self_signed())

    def test_a_key_the_server_cannot_seal_to_is_refused(self):
        self.test_site()
        self.frappe.local.response.clear()
        try:
            self.register(f'fake-load-supervisor01@{QA}', self_signed('p384'))
        except Refused:
            pass
        self.assertEqual(self.frappe.local.response.get('code'), 'phone_key_unsupported')


class AfterTheRun(Harness):
    """The review's H1: a made-up phone keeps nothing once the stand-in is off."""

    def phone(self, **kw):
        return Doc(dict(name='PH-1', user=f'fake-load-supervisor01@{QA}', state='Active', face_granted=1,
                        attestation_code=self.m.phone.STAND_IN_CODE, **kw))

    def test_not_allowed_and_refused_outside_the_run(self):
        p = self.m.phone
        doc = self.phone()
        self.assertFalse(p.allowed(doc))
        self.assertEqual(self.code(lambda: p.require_allowed(doc)), 'phone_revoked')
        self.test_site()
        self.assertTrue(p.allowed(doc))
        self.assertIsNone(self.code(lambda: p.require_allowed(doc)))

    def test_its_next_contact_ends_it(self):
        p = self.m.phone
        doc = self.phone()
        self.patch(p, '_phone', lambda user, device: doc)
        ended = []
        self.patch(p, 'end_stand_in', ended.append)
        out = p.contact('a' * 24, user=doc.user)
        self.assertEqual(ended, ['PH-1'])
        self.assertEqual((out.state, out.face_granted), ('Revoked', 0))

    def test_the_sweep_ends_them_while_the_switch_is_off(self):
        p = self.m.phone
        ended = []
        self.patch(p, 'end_stand_in_phones', lambda: ended.append(1) or 0)
        self.patch(p, 'current_revocations', lambda limits=None: set())
        p.sweep()
        self.assertEqual(ended, [1])
        ended.clear()
        self.test_site()
        p.sweep()
        self.assertEqual(ended, [], 'during a run the sweep leaves them')

    def test_ending_them_takes_the_face_part(self):
        p = self.m.phone
        self.frappe.get_all = lambda doctype, filters=None, pluck=None, **kw: ['PH-1', 'PH-2'] \
            if filters == {'attestation_code': p.STAND_IN_CODE, 'state': 'Active'} else []
        self.assertEqual(p.end_stand_in_phones(), 2)
        values = [a for a in self.frappe.set_values if a[0] == p.PHONE]
        self.assertEqual([a[1] for a in values], ['PH-1', 'PH-2'])
        self.assertEqual(values[0][2]['state'], 'Revoked')
        self.assertEqual(values[0][2]['face_granted'], 0)

    def test_made_up_workers_only(self):
        p = self.m.phone

        def get_all(doctype, filters=None, pluck=None, limit=None, **kw):
            if doctype != 'Employee':
                return []
            if 'user_id' in filters:
                self.assertEqual(filters, {'user_id': ['like', f'%@{QA}']})
                return ['EMP-QA']
            self.assertEqual(filters, {'employee_number': ['like', 'P144-LOAD-%']})
            return ['EMP-LOAD']
        self.frappe.get_all = get_all
        self.assertEqual(p.made_up_employee_ids(), {'EMP-QA', 'EMP-LOAD'})
        self.assertEqual(p.made_up_workers(['EMP-QA', 'EMP-REAL', 'EMP-LOAD', 'EMP-SITE']), {'EMP-QA', 'EMP-LOAD'})
        self.assertEqual(p.made_up_workers([]), set())

    def test_the_download_filters_a_stand_in_phone(self):
        body = (ROOT / 'erpnext_drive_integrations' / 'custom_hr' / 'face_phone.py').read_text(encoding='utf-8')
        download = body.split('def download(', 1)[1].split('\ndef ', 1)[0]
        self.assertIn('stand_in_phone(doc)', download)
        # the cursor names made-up only (since the join with P159: within the person's own sites as well)
        self.assertIn("set(made_up_ids) if scope is None else set(scope) & set(made_up_ids)", download)
        self.assertIn("filters.append(['name', 'in', sorted(allowed_ids)", download)
        self.assertIn('touched = [e for e in touched if e in made_up_ids]', download)
        self.assertLess(download.index('made_up_ids = made_up_employee_ids()'), download.index('following = '))
        self.assertIn('standing_list(limits, made_up_only=stand_in)', download)

    def test_a_stand_in_download_pages_through_made_up_workers_only(self):
        p = self.m.phone
        self.test_site()
        doc = Doc(name='PH-1', user=f'fake-load-supervisor01@{QA}', state='Active', face_granted=1,
                  attestation_code=p.STAND_IN_CODE, public_key='x')
        asked = []
        self.patch(p, 'require_user', lambda: doc.user)
        self.patch(p, 'contact', lambda device, user=None: doc)
        self.patch(p, 'answer_state', lambda d, limits=None: {})
        self.patch(p, 'current_version', lambda: 5)
        self.patch(p, 'oldest_version', lambda: 1)
        self.patch(p, 'made_up_employee_ids', lambda: {'EMP-QA'})
        # P159 joined: the phone also holds only its person's sites; the load supervisor's site has both workers
        self.patch(p, 'phone_scope', lambda user: {'EMP-QA', 'EMP-REAL'})
        self.patch(p, 'standing_list', lambda limits, made_up_only=False: [])
        self.patch(p.face_service, 'engine', lambda: types.SimpleNamespace(model_id='m'))
        self.patch(p.face_service, 'all_rules', lambda: {})
        self.patch(p.face_service, 'active_templates', lambda model, employees=None: {
            e: {'employee_name': e, 'registration': [], 'adaptive': []} for e in employees})
        self.patch(p.face_crypto, 'seal', lambda payload, key, aad: asked.append(json.loads(payload)) or 'sealed')
        self.patch(p.face_crypto, 'unb64', lambda value: b'k')

        def get_all(doctype, filters=None, pluck=None, **kw):
            asked.append(filters)
            return ['EMP-QA'] if ['name', 'in', ['EMP-QA']] in filters else ['EMP-REAL', 'EMP-QA']
        self.frappe.get_all = get_all
        out = p.download('a' * 24)
        self.assertIn(['name', 'in', ['EMP-QA']], asked[0])
        self.assertEqual([w['employee'] for w in asked[1]['workers']], ['EMP-QA'])
        self.assertIsNone(out['next'])


class Deploys(unittest.TestCase):
    def setUp(self):
        self.installed = 'frappe' not in sys.modules
        if self.installed:  # this class runs on its own Frappe stand-in once the harness above has removed its own
            sys.modules['frappe'] = types.ModuleType('frappe')
            sys.modules['frappe'].conf = {}
        from erpnext_drive_integrations.operations import bootstrap
        self.b = bootstrap

    def tearDown(self):
        if self.installed:
            sys.modules.pop('frappe', None)

    def test_production_refuses_and_every_deploy_strips(self):
        b = self.b
        self.assertEqual(b.TEST_ONLY_SETTINGS, {'custom_hr_face_test_stand_in', UNTIL})
        with self.assertRaises(RuntimeError):
            b.refuse_test_only({'site_settings': {UNTIL: later(2)}}, 'production')
        b.refuse_test_only({'site_settings': {UNTIL: later(2)}}, 'test')  # a test profile is only stripped
        self.assertEqual(b.strip_test_only({UNTIL: later(2), 'custom_hr_face_test_stand_in': True, 'x': 1}), {'x': 1})
        text = (ROOT / 'erpnext_drive_integrations' / 'operations' / 'bootstrap.py').read_text(encoding='utf-8')
        body = text.split('def configure(', 1)[1]
        self.assertLess(body.index('refuse_test_only(profile, tier)'), body.index("config.update(profile.get('site_settings'"))
        self.assertLess(body.index("config.update(profile.get('site_settings'"), body.index('strip_test_only(config)'))

    def test_the_production_profile_cannot_carry_the_switch(self):
        b = self.b
        with tempfile.TemporaryDirectory() as folder:
            site_config = Path(folder) / 'site_config.json'
            site_config.write_text('{}')
            profile = Path(folder) / 'profile.json'
            profile.write_text(json.dumps({'tier': 'production', 'host_name': 'https://erp.example',
                                           'sso_url': 'https://sso.example', 'issuer': 'https://sso.example/o/',
                                           'site_settings': {UNTIL: later(2)}}))
            old = os.environ.get('CLOUD_DEPLOYMENT_TIER')
            os.environ['CLOUD_DEPLOYMENT_TIER'] = 'production'
            frappe = b.frappe
            saved = getattr(frappe, 'get_site_path', None)
            frappe.get_site_path = lambda name: str(site_config)
            try:
                with self.assertRaises(RuntimeError) as caught:
                    b.configure(str(profile))
            finally:
                if old is None:
                    os.environ.pop('CLOUD_DEPLOYMENT_TIER', None)
                else:
                    os.environ['CLOUD_DEPLOYMENT_TIER'] = old
                if saved is None:
                    del frappe.get_site_path
                else:
                    frappe.get_site_path = saved
            self.assertIn('test-site-only', str(caught.exception))
            self.assertEqual(site_config.read_text(), '{}')  # nothing written


class DriftCheck(unittest.TestCase):
    def setUp(self):
        import drift_check
        self.dc = drift_check
        self.saved = drift_check.run

    def tearDown(self):
        self.dc.run = self.saved

    def fake(self, state):
        calls = []

        def run(args):
            calls.append(args)
            if args[:2] == ['docker', 'ps']:
                return 'prod-erp-backend-1\nother\n'
            return 'some bench line\n' + json.dumps(state) + '\n'
        self.dc.run = run
        return calls

    def entry(self):
        return {'test_only_settings': [{'container': 'prod-erp-backend', 'site': 'erp.example'}]}

    def test_a_switch_or_a_stand_in_phone_on_production_is_drift(self):
        calls = self.fake({'tier': 'production', 'switch': True, 'active': False, 'stand_in_phones': 2})
        problems = []
        rows, drift = self.dc.test_only_settings(self.entry(), problems)
        self.assertEqual(drift, ['erp.example carries the test-only stand-in for the phone hardware check',
                                 'erp.example has 2 phone(s) registered with the test-only stand-in'])
        self.assertEqual((rows[0]['stand_in_switch'], rows[0]['stand_in_phones']), (True, 2))
        self.assertEqual(calls[1][:3], ['docker', 'exec', 'prod-erp-backend-1'])
        self.assertIn(self.dc.STAND_IN_STATE, calls[1])
        self.assertEqual(problems, [])

    def test_the_test_site_is_reported_not_drift(self):
        self.fake({'tier': 'test', 'switch': True, 'active': True, 'stand_in_phones': 40})
        problems = []
        rows, drift = self.dc.test_only_settings(self.entry(), problems)
        self.assertEqual(drift, [])
        self.assertEqual((rows[0]['tier'], rows[0]['stand_in_active'], rows[0]['stand_in_phones']), ('test', True, 40))

    def test_missing_on_production_is_a_problem(self):
        problems = []
        self.dc.test_only_settings({}, problems)
        self.assertEqual(len(problems), 1)
        problems = []
        self.dc.test_only_settings({'tier': 'test'}, problems)
        self.assertEqual(problems, [])

    def test_bad_names(self):
        self.fake({'tier': 'production', 'switch': False, 'active': False, 'stand_in_phones': 0})
        problems = []
        rows, drift = self.dc.test_only_settings({'test_only_settings': [
            {'container': 'prod-erp-backend', 'site': 'erp.example'}, {'container': 'x;rm', 'site': 'erp'}]}, problems)
        self.assertEqual(drift, [])
        self.assertEqual(len(problems), 1)
        self.assertIn('error', rows[1])


class LoadAccounts(Harness):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from erpnext_drive_integrations.custom_hr import load_test
        cls.m.load = load_test

    def test_make_accounts_needs_the_stand_in_and_the_shared_folder_before_anything(self):
        load = self.m.load
        with self.assertRaises(Refused):
            load.make_accounts(2)  # the stand-in is off
        self.test_site()
        self.patch(load, '_site_and_department', lambda: ('QA-SITE', 'QA - X', 'X'))
        self.patch(load, '_nobody_real', lambda site: Doc())
        with self.assertRaises(Refused) as caught:
            load.make_accounts(2, keys_path=os.path.join(tempfile.gettempdir(), 'elsewhere.json'))
        self.assertIn('the folder shared with the host', str(caught.exception))

    def test_load_workers_carry_the_marker(self):
        body = (ROOT / 'erpnext_drive_integrations' / 'custom_hr' / 'load_test.py').read_text(encoding='utf-8')
        self.assertIn("number = f'{face_phone.LOAD_WORKER_NUMBER}{i:02d}'", body)
        self.assertIn('employee_number=number', body)

    def closing(self, users):
        """`remove_keys` with only these users in the database (all of its clean-up: tests/test_load_accounts.py)."""
        load, removed = self.m.load, []
        sys.modules['frappe.utils.password'].remove_encrypted_password = \
            lambda doctype, name, fieldname='password': removed.append((name, fieldname))
        self.frappe.get_all = lambda doctype, filters=None, pluck=None, **kw: \
            users(filters['name'][1]) if doctype == 'User' and filters['name'][0] == 'like' else []
        self.frappe.db.delete = lambda *a: None
        return load, removed

    def test_remove_keys_works_without_the_stand_in(self):
        load, removed = self.closing(lambda like: [f'fake-load-supervisor01@{QA}'])
        self.patch(load.face_phone, 'end_stand_in_phones', lambda: 5)
        out = load.remove_keys()
        self.assertEqual((out['accounts_closed'], out['stand_in_phones_ended'], out['still_open']), (1, 5, 0))
        self.assertEqual(removed, [(f'fake-load-supervisor01@{QA}', 'api_secret')])
        self.assertIn(('User', f'fake-load-supervisor01@{QA}', {'api_key': None, 'enabled': 0}), self.frappe.set_values)

    def test_remove_keys_closes_accounts_of_the_old_domain_on_a_test_copy_only(self):
        old, asked = 'fake-load-supervisor01@attendance-qa.example.invalid', []
        load, _ = self.closing(lambda like: asked.append(like) or ([old] if like.endswith('.invalid') else []))
        self.patch(load.face_phone, 'end_stand_in_phones', lambda: 0)
        self.assertEqual(load.remove_keys()['accounts_closed'], 0, 'not a test copy: the new domain only')
        self.assertEqual(asked, [f'fake-load-supervisor%@{QA}'])
        self.test_site(until=None)
        self.assertEqual(load.remove_keys()['accounts_closed'], 1)
        self.assertIn(('User', old, {'api_key': None, 'enabled': 0}), self.frappe.set_values)


# ---------- 13 and 26. pay records ----------

class PayPrivacy(Harness):
    def setUp(self):
        super().setUp()
        f = self.frappe
        f.db.escape = lambda value: "'" + str(value).replace("'", "''") + "'"
        self.employees = {'pm@x': ['EMP-PM'], 'worker@x': ['EMP-W'], 'nobody@x': [], 'hr@x': ['EMP-HR']}
        f.get_all = lambda doctype, filters=None, pluck=None, **kw: (
            self.employees.get(filters['user_id'], []) if doctype == 'Employee' else [])
        f.roles = {'pm@x': {'Employee'}, 'worker@x': {'Employee'}, 'hr@x': {'HR User', 'Employee'},
                   'head@x': {'HR Manager'}, 'admin@x': {'System Manager'}}
        from erpnext_drive_integrations.custom_hr import access, personal_data
        self.data = personal_data
        # who the owner is: tests/test_personal_data.py
        self.patch(access, 'sees_people', lambda user=None: user in ('Administrator', 'owner@x'))
        from erpnext_drive_integrations.custom_hr import personal_window
        self.patch(personal_window, 'live', lambda user, kind=None: False)   # tests/test_personal_data.py has the window
        f.has_permission = lambda *a, **k: True
        f.db.get_single_value = lambda *a: 0
        self.records = {}
        f.db.get_value = lambda doctype, name, field=None, *a, **k: self.records.get((doctype, name))

    def test_the_lists_agree(self):
        from erpnext_drive_integrations.custom_hr import pay_hooks
        self.assertEqual(pay_hooks.PAY_DOCTYPES, self.m.pay.PAY_DOCTYPES)
        self.assertEqual(set(pay_hooks.permission_query_conditions), set(self.m.pay.PAY_DOCTYPES))
        self.assertEqual(set(pay_hooks.has_permission), set(self.m.pay.PAY_DOCTYPES))
        hooks = (ROOT / 'erpnext_drive_integrations' / 'custom_hr' / 'hooks.py').read_text(encoding='utf-8')
        self.assertNotIn('pay_privacy.query', hooks, 'not behind cloud_features.custom_hr')

    def test_the_pay_doctypes_the_employee_role_reads(self):
        for doctype in ('Salary Slip', 'Salary Structure Assignment', 'Employee Tax Exemption Declaration',
                        'Employee Tax Exemption Proof Submission', 'Employee Benefit Application',
                        'Employee Benefit Claim', 'Employee Benefit Ledger', 'Salary Withholding', 'Employee Incentive',
                        'Retention Bonus', 'Leave Encashment', 'Employee Promotion', 'Employee Other Income',
                        'Payroll Correction', 'Bank Details Change Request'):
            self.assertIn(doctype, self.m.pay.PAY_DOCTYPES)
        for doctype in ('Employee Advance', 'Overtime Slip'):
            self.assertNotIn(doctype, self.m.pay.PAY_DOCTYPES)

    def test_only_the_person_and_the_hr_head(self):
        pay = self.m.pay
        self.assertEqual(pay.SEE_ALL, {'HR Manager'})
        self.assertEqual(pay.query('pm@x', doctype='Salary Slip'), "`tabSalary Slip`.`employee` in ('EMP-PM')")
        self.assertEqual(pay.query('hr@x', doctype='Salary Slip'), "`tabSalary Slip`.`employee` in ('EMP-HR')")
        self.assertEqual(pay.query('nobody@x', doctype='Payroll Correction'), '1=0')
        self.assertEqual(pay.query('admin@x', doctype='Salary Slip'), '1=0', 'no administrator, since 27 December 2026')
        self.assertIs(pay.has_permission(Doc(doctype='Salary Slip', employee='EMP-W'), 'read', 'admin@x'), False)
        for user in ('head@x', 'Administrator', 'owner@x'):
            self.assertEqual(pay.query(user, doctype='Salary Slip'), '', user)
            self.assertIs(pay.has_permission(Doc(doctype='Salary Slip', employee='EMP-W'), 'read', user), True, user)

    def test_hr_user_and_a_manager_cannot_open_or_act(self):
        pay = self.m.pay
        slip = Doc(doctype='Employee Tax Exemption Declaration', employee='EMP-W')
        for user in ('pm@x', 'hr@x'):
            for ptype in ('read', 'write', 'create', 'submit', 'cancel', 'delete'):
                self.assertIs(pay.has_permission(slip, ptype, user), False, (user, ptype))
        self.assertIs(pay.has_permission(slip, 'submit', 'worker@x'), True)  # one's own, as Frappe HR allows
        self.assertIs(pay.has_permission(Doc(doctype='Salary Slip'), 'read', 'worker@x'), False)
        self.assertIs(pay.has_permission(slip, 'read', 'Guest'), False)

    def test_an_odd_employee_name_is_escaped(self):
        self.employees['odd@x'] = ["EMP-'1"]
        self.assertEqual(self.m.pay.query('odd@x', doctype='Salary Slip'), "`tabSalary Slip`.`employee` in ('EMP-''1')")

    def test_shares(self):
        pay = self.m.pay
        self.records[('Salary Slip', 'SS-1')] = 'EMP-W'
        share = lambda **kw: Doc(dict(share_doctype='Salary Slip', share_name='SS-1', **kw))
        for doc in (share(user='pm@x'), share(user='hr@x'), share(user='admin@x'), share(everyone=1), share(user='head@x', everyone=1)):
            with self.assertRaises(PermissionError):
                pay.share_guard(doc)
        for user in ('worker@x', 'head@x'):
            pay.share_guard(share(user=user))
        pay.share_guard(Doc(share_doctype='Task', share_name='T-1', everyone=1))  # not a pay record

    def test_assignments(self):
        pay = self.m.pay
        self.records[('Leave Encashment', 'LE-1')] = 'EMP-W'
        todo = lambda user: Doc(reference_type='Leave Encashment', reference_name='LE-1', allocated_to=user)
        with self.assertRaises(PermissionError):
            pay.assignment_guard(todo('pm@x'))
        pay.assignment_guard(todo('head@x'))
        pay.assignment_guard(todo('worker@x'))
        pay.assignment_guard(Doc(reference_type='Task', reference_name='T', allocated_to='pm@x'))

    def test_a_payslip_from_a_report_s_timesheet_is_refused(self):
        pay = self.m.pay
        self.records[('Timesheet', 'TS-1')] = 'EMP-W'
        self.frappe.session.user = 'pm@x'
        with self.assertRaises(PermissionError):
            pay.make_salary_slip_from_timesheet('TS-1')
        hooks = sys.modules.get('erpnext_drive_integrations.custom_hr.pay_hooks') or __import__(
            'erpnext_drive_integrations.custom_hr.pay_hooks', fromlist=['x'])
        self.assertEqual(hooks.override_whitelisted_methods[
            'hrms.payroll.doctype.salary_slip.salary_slip.make_salary_slip_from_timesheet'],
            'erpnext_drive_integrations.custom_hr.pay_privacy.make_salary_slip_from_timesheet')

    def test_the_sums_of_a_promotion_ask_the_pay_rule_first(self):
        pay, asked = self.m.pay, []
        where = 'hrms.hr.doctype.employee_promotion.employee_promotion'
        names = [where.rsplit('.', n)[0] for n in range(4, 0, -1)] + [where]
        theirs = types.ModuleType(where)
        for call in ('get_current_salary', 'get_revised_salary_details', 'calculate_revised_base'):
            setattr(theirs, call, lambda *a, _call=call: asked.append(_call) or {'ctc': 1})
        live, parse = [], lambda value: json.loads(value) if isinstance(value, str) else value
        promotion = json.dumps({'employee': 'EMP-W', 'revised_base': 1})
        calls = (lambda: pay.get_current_salary('EMP-W', '2030-01-20'), lambda: pay.get_revised_salary_details(promotion), lambda: pay.calculate_revised_base(promotion))
        mock = unittest.mock
        with mock.patch.dict(sys.modules, {**{name: types.ModuleType(name) for name in names}, where: theirs}), \
                mock.patch.object(self.frappe, 'parse_json', parse, create=True), \
                mock.patch.object(pay.personal_window, 'live', lambda user, kind=None: (user, kind) in live):
            for user in ('pm@x', 'hr@x', 'admin@x'):
                self.frappe.session.user = user
                for call in (*calls, lambda: pay.get_revised_salary_details('[]'), lambda: pay.calculate_revised_base('{}')):
                    with self.assertRaises(PermissionError):
                        call()
            self.assertEqual(asked, [])
            live.append(('admin@x', 'pay'))   # the owner opened a window for pay
            for user in ('worker@x', 'head@x', 'admin@x'):
                self.frappe.session.user = user
                self.assertEqual([call() for call in calls], [{'ctc': 1}] * 3, user)
        self.assertEqual(len(asked), 9)
        from erpnext_drive_integrations.custom_hr import pay_hooks
        for call in set(asked):
            self.assertEqual(pay_hooks.override_whitelisted_methods[f'{where}.{call}'], f'erpnext_drive_integrations.custom_hr.pay_privacy.{call}')

    def test_the_employee_counts(self):
        pay = self.m.pay
        passed = []
        notifications = types.ModuleType('frappe.desk.notifications')
        notifications.get_open_count = lambda doctype, name, items=None: passed.append(items) or {'count': []}
        dashboard = types.SimpleNamespace(transactions=[{'label': 'Leave', 'items': ['Leave Application']},
                                                        {'label': 'Payroll', 'items': ['Salary Slip', 'Timesheet']}])
        self.frappe.get_meta = lambda doctype: types.SimpleNamespace(get_dashboard_data=lambda: dashboard)
        saved = {n: sys.modules.get(n) for n in ('frappe.desk', 'frappe.desk.notifications')}
        sys.modules['frappe.desk'], sys.modules['frappe.desk.notifications'] = types.ModuleType('frappe.desk'), notifications
        try:
            self.frappe.session.user = 'pm@x'
            pay.get_open_count('Employee', 'EMP-W')
            pay.get_open_count('Employee', 'EMP-W', json.dumps(['Salary Slip', 'Leave Application']))
            pay.get_open_count('Employee', 'EMP-PM')  # one's own record keeps its counts
            pay.get_open_count('Project', 'P-1')
            self.frappe.session.user = 'head@x'
            pay.get_open_count('Employee', 'EMP-W')
        finally:
            for n, module in saved.items():
                if module is None:
                    sys.modules.pop(n, None)
                else:
                    sys.modules[n] = module
        self.assertEqual(passed, [['Leave Application', 'Timesheet'], ['Leave Application'], None, None, None])

    def test_the_employee_profile_page(self):
        pay = self.m.pay
        page = types.ModuleType('hrms.hr.page.employee_profile.employee_profile')
        page.get_user_employee = lambda: 'EMP-PM'
        page.can_manage_employee = lambda employee: False
        parse = unittest.mock.patch.object(self.frappe, 'parse_json', lambda value: value, create=True)
        parse.start()
        self.addCleanup(parse.stop)
        flags = unittest.mock.patch.object(self.frappe, 'flags', types.SimpleNamespace(get=lambda name: None), create=True)
        flags.start()
        self.addCleanup(flags.stop)
        page.get_profile = lambda employee=None: {
            'private': {'personal': {}, 'bank': {'bank_ac_no': '****1234'}, 'bank_request': {}, 'bank_decided': {}},
            'can_review': {'Bank Details Change Request': True, 'Asset Request': True}}
        page.get_bank_number = lambda employee, request=None: {'bank_ac_no': '0001234'}
        private = lambda *a, **k: {'personal': {}, 'bank': {}, 'bank_request': {}, 'bank_decided': {}}
        page.save_details = lambda values, employee=None: {'private': private(), 'card': {}}
        for call in ('upload_document', 'review_document', 'request_document', 'remove_document', 'review_request'):
            setattr(page, call, private)
        self.records[('Bank Details Change Request', 'BDC-1')] = 'EMP-W'
        names = ('hrms', 'hrms.hr', 'hrms.hr.page', 'hrms.hr.page.employee_profile',
                 'hrms.hr.page.employee_profile.employee_profile')
        saved = {n: sys.modules.get(n) for n in names}
        for n in names[:-1]:
            sys.modules[n] = types.ModuleType(n)
        sys.modules['hrms.hr.page.employee_profile'].employee_profile = page
        sys.modules[names[-1]] = page
        try:
            self.frappe.session.user = 'pm@x'
            other = pay.get_profile('EMP-W')
            own = pay.get_profile()
            with self.assertRaises(PermissionError):
                pay.get_bank_number('EMP-W')
            self.assertEqual(pay.get_bank_number('EMP-PM'), {'bank_ac_no': '0001234'})
            answers = {'save_details': pay.save_details({}, 'EMP-W')['private'],
                       'upload_document': pay.upload_document('ID', '/f', employee='EMP-W'),
                       'review_document': pay.review_document('EMP-W', 'ID', 'Verified'),
                       'request_document': pay.request_document('EMP-W', 'ID'),
                       'remove_document': pay.remove_document('ID', 'EMP-W'),
                       'review_request': pay.review_request('Bank Details Change Request', 'BDC-1', 'Approved')}
            own_upload = pay.upload_document('ID', '/f')  # one's own record, by default
            self.frappe.session.user = 'admin@x'
            self.assertNotIn('private', pay.get_profile('EMP-W'))
            self.frappe.session.user = 'hr@x'
            exec_sees = pay.get_profile('EMP-W')
            self.frappe.session.user = 'head@x'
            self.assertIn('bank', pay.get_profile('EMP-W')['private'])
            self.assertIn('bank', pay.review_document('EMP-W', 'ID', 'Verified'))
        finally:
            for n, module in saved.items():
                if module is None:
                    sys.modules.pop(n, None)
                else:
                    sys.modules[n] = module
        self.assertNotIn('private', other, 'a manager sees no personal data (27 December 2026)')
        for call, answer in answers.items():
            self.assertFalse(any(answer.values()), call)
        self.assertEqual(set(exec_sees['private']), {'personal'}, 'the HR Exec: no pay')
        self.assertIn('bank', own_upload)
        self.assertEqual(set(pay.PROFILE_CALLS), {'get_profile', 'get_bank_number', 'save_details', 'upload_document',
                                                  'review_document', 'request_document', 'remove_document',
                                                  'review_request'})
        self.assertIs(other['can_review']['Bank Details Change Request'], False)
        self.assertIn('bank', own['private'])

    def test_a_correction_on_the_profile_page_is_taken_or_refused_in_words(self):
        pay, mock, saved = self.m.pay, unittest.mock, []
        levels = {'current_address': 2, 'cell_number': 0, 'bank_ac_no': 1}
        rows = {name: types.SimpleNamespace(fieldname=name, label=name, permlevel=level) for name, level in levels.items()}
        # what personal_data.OwnRecord answers while the page is asked: the own personal level, and never the one of the pay
        record = types.SimpleNamespace(get_permlevel_access=lambda kind: [0, 2] if self.frappe.flags.get('own_details') and kind == 'read' else [0])

        class Flags(dict):
            __getattr__, __setattr__ = dict.get, dict.__setitem__

        def may_change(employee):
            if employee != 'EMP-W':
                raise PermissionError('another person')
        page = types.SimpleNamespace(get_user_employee=lambda: 'EMP-W', can_manage_employee=may_change,
                                     save_details=lambda values, employee=None: saved.append((values, self.frappe.flags.get('own_details'))) or {})
        masked = []
        meta = types.SimpleNamespace(get_field=rows.get, get_masked_fields=lambda: masked)
        self.frappe.session.user = 'worker@x'
        with mock.patch.object(pay, '_profile_page', lambda: page), mock.patch.object(self.frappe, 'get_meta', lambda doctype: meta, create=True), \
                mock.patch.object(self.frappe, 'get_doc', lambda *a: record, create=True), mock.patch.object(self.frappe, '_', lambda text: text, create=True), \
                mock.patch.object(self.frappe, 'flags', Flags(), create=True), \
                mock.patch.object(self.frappe, 'parse_json', lambda value: json.loads(value) if isinstance(value, str) else value, create=True):
            good = json.dumps({'current_address': 'Street 2', 'cell_number': '1'})
            pay.save_details(good)
            self.assertEqual(saved, [(good, True)])
            self.assertFalse(self.frappe.flags.get('own_details'), 'only while this call runs')
            with self.assertRaisesRegex(PermissionError, 'bank_ac_no'):
                pay.save_details({'current_address': 'Street 3', 'bank_ac_no': '1'})
            with self.assertRaisesRegex(PermissionError, 'another person'):
                pay.save_details({'current_address': 'Street 3'}, 'EMP-PM')
            self.assertFalse(self.frappe.flags.get('own_details'), 'also after a refusal')
            masked.append(rows['cell_number'])
            with self.assertRaisesRegex(PermissionError, 'cell_number'):
                pay.save_details({'cell_number': '2'})
            self.assertEqual(len(saved), 1, 'nothing of a refused correction is saved')

    def test_an_old_assignment_can_be_closed_and_rules_assign_to_the_hr_head_only(self):
        pay = self.m.pay
        self.records[('Leave Encashment', 'LE-1')] = 'EMP-W'

        class ToDo(Doc):
            def is_new(self):
                return self.get('new', False)

            def has_value_changed(self, field):
                return self.get('changed', False)
        old = ToDo(reference_type='Leave Encashment', reference_name='LE-1', allocated_to='pm@x', status='Open')
        pay.assignment_guard(old)  # an old row saved again is left alone
        pay.assignment_guard(ToDo(old, status='Closed', new=True))
        with self.assertRaises(PermissionError):
            pay.assignment_guard(ToDo(old, changed=True))
        rule = Doc(document_type='Salary Slip', users=[Doc(user='head@x'), Doc(user='hr@x')])
        with self.assertRaises(PermissionError):
            pay.assignment_rule_guard(rule)
        pay.assignment_rule_guard(Doc(document_type='Salary Slip', users=[Doc(user='head@x')]))
        with self.assertRaises(PermissionError):
            pay.assignment_rule_guard(Doc(document_type='Salary Slip', users=[Doc(user='admin@x')]))
        pay.assignment_rule_guard(Doc(document_type='Task', users=[Doc(user='hr@x')]))

    def test_old_shares_and_assignments_are_removed(self):
        pay = self.m.pay
        self.records[('Salary Slip', 'SS-1')] = 'EMP-W'
        deleted = []
        self.frappe.db.delete = lambda doctype, filters: deleted.append((doctype, filters['name']))

        def get_all(doctype, filters=None, fields=None, pluck=None, **kw):
            if doctype == 'Employee':
                return self.employees.get(filters['user_id'], [])
            if doctype == 'DocShare':
                return [Doc(name='SH-1', share_doctype='Salary Slip', share_name='SS-1', user='pm@x', everyone=0),
                        Doc(name='SH-2', share_doctype='Salary Slip', share_name='SS-1', user='worker@x', everyone=0),
                        Doc(name='SH-3', share_doctype='Salary Slip', share_name='SS-1', user=None, everyone=1)]
            if doctype == 'ToDo':
                return [Doc(name='TD-1', reference_type='Salary Slip', reference_name='SS-1', allocated_to='hr@x'),
                        Doc(name='TD-2', reference_type='Salary Slip', reference_name='SS-1', allocated_to='head@x'),
                        Doc(name='TD-3', reference_type='Salary Slip', reference_name='GONE', allocated_to='hr@x')]
            return []
        self.frappe.get_all = get_all
        removed, closed = [], []
        assign_to = types.ModuleType('frappe.desk.form.assign_to')
        self.frappe.LinkValidationError = type('LinkValidationError', (Exception,), {})
        self.frappe.db.set_value = lambda *a, **k: closed.append(a)
        self.frappe.get_doc = lambda doctype, name: types.SimpleNamespace(update_in_reference=lambda: closed.append(name))

        def remove(doctype, name, user, ignore_permissions=False):
            if name == 'GONE':   # Frappe saves no assignment whose record is gone
                raise self.frappe.LinkValidationError
            removed.append((doctype, name, user, ignore_permissions))
        assign_to._remove = remove
        names = ('frappe.desk', 'frappe.desk.form', 'frappe.desk.form.assign_to')
        saved = {n: sys.modules.get(n) for n in names}
        sys.modules['frappe.desk'], sys.modules['frappe.desk.form'] = types.ModuleType('a'), types.ModuleType('b')
        sys.modules['frappe.desk.form.assign_to'] = assign_to
        try:
            self.assertEqual(pay.remove_old_shares(), {'shares': 2, 'assignments': 2})
        finally:
            for n, module in saved.items():
                if module is None:
                    sys.modules.pop(n, None)
                else:
                    sys.modules[n] = module
        self.assertEqual(deleted, [('DocShare', 'SH-1'), ('DocShare', 'SH-3')])
        self.assertEqual(removed, [('Salary Slip', 'SS-1', 'hr@x', True)], 'cancelled the Frappe way, not deleted')
        self.assertEqual(closed, [('ToDo', 'TD-3', 'status', 'Cancelled'), 'TD-3'], 'and closed directly when its record is gone')

    def test_old_assignment_rules_over_pay_are_disabled(self):
        pay = self.m.pay
        rules = {'R-1': Doc(users=[Doc(user='head@x'), Doc(user='hr@x')]), 'R-2': Doc(users=[Doc(user='head@x')])}
        self.frappe.get_all = lambda doctype, filters=None, pluck=None, **kw: sorted(rules) \
            if doctype == 'Assignment Rule' and filters['disabled'] == 0 else []
        self.frappe.get_doc = lambda doctype, name: rules[name]
        self.assertEqual(pay.disable_old_assignment_rules(), 1)
        self.assertIn(('Assignment Rule', 'R-1', 'disabled', 1), self.frappe.set_values)

    def test_the_fields_get_their_levels_and_the_administrators_rights_go_to_the_owner(self):
        from erpnext_drive_integrations.custom_hr import personal_rules as rules
        data, setters, rights, moved = self.data, [], [], []
        property_setter = types.ModuleType('frappe.custom.doctype.property_setter.property_setter')
        property_setter.make_property_setter = lambda *a, **k: setters.append(a[:4])
        permissions = types.ModuleType('frappe.permissions')
        permissions.setup_custom_perms = lambda doctype: None
        permissions.add_permission = lambda doctype, role, permlevel=0, ptype=None: None
        permissions.update_permission_property = lambda d, role, level, ptype, value=None, **k: rights.append((d, role, level, ptype))
        field = types.SimpleNamespace(permlevel=0)
        self.frappe.get_meta = lambda doctype: types.SimpleNamespace(has_field=lambda name: True, get_field=lambda name: field)
        self.frappe.clear_cache = lambda **kw: None
        self.frappe.db.exists = lambda doctype, name=None, *a, **k: doctype in ('DocType', 'Role')
        self.frappe.db.set_value = lambda doctype, name, field, value, **k: moved.append((doctype, name, field, value))
        self.frappe.get_all = lambda doctype, filters=None, pluck=None, **k: (
            ['ROW'] if doctype == 'DocPerm' else [{'name': 'C-' + filters['parent'], 'permlevel': 0}]) if filters.get('role') == 'System Manager' else []
        self.patch(data, 'sync_owner', lambda: None)
        names = ('frappe.custom', 'frappe.custom.doctype', 'frappe.custom.doctype.property_setter',
                 'frappe.custom.doctype.property_setter.property_setter', 'frappe.permissions')
        with unittest.mock.patch.dict(sys.modules, {**{n: types.ModuleType(n) for n in names[:-2]},
                                                    names[-2]: property_setter, names[-1]: permissions}):
            with unittest.mock.patch.object(data, '_show_nowhere', create=True):
                data.setup()
        self.assertEqual({(d, f, level) for d, f, _p, level in setters},
                         {('Employee', f, level) for f, level in rules.EMPLOYEE_LEVELS.items()} | {('User', 'birth_date', 2), ('Access Log', 'page', 2)})
        for each in (*rules.TYPES, 'Employee'):
            self.assertIn(('Custom DocPerm', 'C-' + each, 'role', 'Owner Records'), moved)
        self.assertEqual({r for r in rights if r[1] == 'System Manager'}, {('Employee', 'System Manager', 0, 'read')})
        self.assertEqual({r[2] for r in rights if r[1] == 'HR User'}, {2}, 'the HR Exec: personal data, no pay')
        self.assertEqual({r[2] for r in rights if r[1] == 'HR Manager' and r[0] not in ('Email Queue', *rules.TAX_PAPERS)}, {1, 2})
        self.assertEqual({r[1:] for r in rights if r[0] == 'Email Queue'}, {('HR Manager', 0, 'read')}, 'a payslip that was not sent')

    def test_my_pay_details_is_only_ones_own(self):
        pay = self.m.pay
        asked = []

        def get_all(doctype, filters=None, fields=None, **kw):
            asked.append(filters)
            return [Doc(name='EMP-W', employee_name='W', salary_currency='INR', ctc=1, salary_mode='Bank',
                        bank_name='B', bank_ac_no='123', iban=None)] if filters == {'user_id': 'worker@x'} else []
        self.frappe.get_all = get_all
        self.frappe.session.user = 'worker@x'
        out = pay.my_pay_details()
        self.assertEqual(asked, [{'user_id': 'worker@x'}])
        self.assertEqual(out['employees'][0]['employee'], 'EMP-W')
        self.assertEqual(out['employees'][0]['bank_ac_no'], '123')
        self.frappe.session.user = 'Guest'
        with self.assertRaises(PermissionError):
            pay.my_pay_details()


class PayHooksAlwaysLoad(unittest.TestCase):
    def test_with_field_attendance_switched_off(self):
        import importlib
        saved = {k: sys.modules.get(k) for k in ('frappe', 'erpnext_drive_integrations.hooks')}
        fake = types.ModuleType('frappe')
        fake.conf = {'cloud_features': {'custom_hr': False}}
        sys.modules['frappe'] = fake
        sys.modules.pop('erpnext_drive_integrations.hooks', None)
        try:
            hooks = importlib.import_module('erpnext_drive_integrations.hooks')
            self.assertEqual(hooks.permission_query_conditions['Salary Slip'],
                             'erpnext_drive_integrations.custom_hr.pay_privacy.query')
            self.assertIn('erpnext_drive_integrations.custom_hr.pay_privacy.share_guard',
                          hooks.doc_events['DocShare']['validate'])
            profile = 'hrms.hr.page.employee_profile.employee_profile.'
            for method in ('frappe.desk.notifications.get_open_count',
                           'hrms.payroll.doctype.salary_slip.salary_slip.make_salary_slip_from_timesheet',
                           *(profile + call for call in ('get_profile', 'get_bank_number', 'save_details',
                                                         'upload_document', 'review_document', 'request_document',
                                                         'remove_document', 'review_request'))):
                self.assertTrue(hooks.override_whitelisted_methods[method].startswith(
                    'erpnext_drive_integrations.custom_hr.pay_privacy.'), method)
            self.assertIn('erpnext_drive_integrations.custom_hr.pay_privacy.assignment_rule_guard',
                          hooks.doc_events['Assignment Rule']['validate'])
            self.assertIn('erpnext_drive_integrations.custom_hr.pay_privacy.setup', hooks.after_migrate)
            self.assertNotIn('Field Attendance Entry', hooks.permission_query_conditions)
        finally:
            sys.modules.pop('erpnext_drive_integrations.hooks', None)
            for key, module in saved.items():
                if module is None:
                    sys.modules.pop(key, None)
                else:
                    sys.modules[key] = module


# ---------- custom_hr/permissions.has_permission: Frappe sends `ptype` ----------

class FieldRecordPermissions(Harness):
    def setUp(self):
        super().setUp()
        p = self.m.perms
        self.patch(p, 'is_manager', lambda user: user == 'admin@x')
        self.patch(p, 'site_ids', lambda user, role=None: ['SITE-1'] if user in ('sup@x', 'admin@x') else [])
        self.patch(p, 'entry_access', lambda doc, user: user in ('sup@x', 'admin@x'))
        from erpnext_drive_integrations.custom_hr import attendance_exception
        self.patch(attendance_exception, 'may_see_entry', lambda name, user: False)

    def check(self, doc, user, **kw):
        """As Frappe 16 calls a controller hook: frappe.call(method, doc=doc, ptype=..., user=..., debug=...), which
        passes only the names the function takes."""
        return self.m.perms.has_permission(doc=doc, user=user, **kw)

    def test_frappe_s_keyword_reaches_the_function(self):
        import inspect
        self.assertIn('ptype', inspect.signature(self.m.perms.has_permission).parameters)

    def test_reading_follows_the_sites(self):
        for doctype in ('Field Worker Assignment', 'Field Shift Allocation', 'Field Assignment Event'):
            doc = Doc(doctype=doctype, site='SITE-1')
            for ptype in (None, 'read', 'select', 'print', 'report', 'export'):
                self.assertIs(self.check(doc, 'sup@x', ptype=ptype), True, (doctype, ptype))
                self.assertIs(self.check(doc, 'other@x', ptype=ptype), False, (doctype, ptype))
        self.assertIs(self.check(Doc(doctype='Field Site', name='SITE-1'), 'sup@x', ptype='read'), True)

    def test_nothing_is_written_through_frappe_s_forms(self):
        for doctype in ('Field Attendance Entry', 'Field Worker Assignment', 'Field Shift Allocation',
                        'Field Assignment Event', 'Field Face Capture'):
            doc = Doc(doctype=doctype, site='SITE-1', captured_by='sup@x')
            for ptype in ('write', 'create', 'delete', 'submit', 'cancel', 'amend', 'share', 'email', 'import'):
                for user in ('sup@x', 'admin@x'):
                    self.assertIs(self.check(doc, user, ptype=ptype), False, (doctype, ptype, user))

    def test_the_admin_keeps_the_site_form_only(self):
        site = Doc(doctype='Field Site', name='SITE-1')
        self.assertIs(self.check(site, 'admin@x', ptype='write'), True)
        self.assertIs(self.check(site, 'admin@x', ptype='create'), True)
        for ptype in ('delete', 'submit', 'cancel', 'share'):
            self.assertIs(self.check(site, 'admin@x', ptype=ptype), False, ptype)
        self.assertIs(self.check(site, 'sup@x', ptype='write'), False)

    def test_the_old_keyword_still_counts_and_a_guest_gets_nothing(self):
        doc = Doc(doctype='Field Worker Assignment', site='SITE-1')
        self.assertIs(self.check(doc, 'sup@x', permission_type='write'), False)
        self.assertIs(self.check(doc, 'Guest', ptype='read'), False)


class LoadTool(unittest.TestCase):
    def test_refuses_plain_http_and_never_prints_a_key(self):
        import load_test_field
        with self.assertRaises(SystemExit):
            load_test_field.main(['--base', 'http://test.example', '--keys', 'none.json'])
        text = (ROOT / 'tools' / 'load_test_field.py').read_text(encoding='utf-8')
        self.assertNotIn('print(self.auth', text)
        self.assertNotIn("print(u['api_secret']", text)

    def test_every_non_200_is_an_error_but_the_expected_refusal(self):
        import io
        import load_test_field
        out = io.StringIO()
        load_test_field.report({'face_sync': [(10.0, 200, '200'), (30.0, 500, 'ServerError'), (20.0, 409, 'busy')],
                                'save_capture': [(5.0, 417, 'mark_by_hand_not_open'), (6.0, 417, 'no_team'),
                                                 (7.0, 417, 'face_not_registered'), (8.0, 417, 'photo_needed'),
                                                 (9.0, 417, 'work_mode')]}, out)
        lines = out.getvalue().splitlines()
        self.assertIn('n=  3 errors=  2', lines[0])
        self.assertIn('n=  5 errors=  2', lines[1])

    def test_a_failed_registration_stops_the_run(self):
        import load_test_field

        class FakeClient:
            user, lock = 'u', __import__('threading').Lock()

            def __init__(self):
                self.kinds = []

            def call(self, kind, path, data=None, method='POST'):
                self.kinds.append(kind)
                if kind == 'setup bootstrap':
                    return 200, {'sites': [{'name': 'S', 'supervisor': True, 'shift_now': 'Day'}]}
                return (403, {}) if kind == 'setup register' else (200, {})
        client, failures = FakeClient(), []
        load_test_field.run_supervisor(client, types.SimpleNamespace(wait=lambda timeout=None: 0), '', failures)
        self.assertEqual(failures, ['u'])
        self.assertEqual(client.kinds, ['setup bootstrap', 'setup challenge', 'setup register'])

    def test_the_download_follows_next(self):
        import load_test_field

        class FakeClient:
            user, lock = 'u', __import__('threading').Lock()

            def __init__(self):
                self.downloads = []

            def call(self, kind, path, data=None, method='POST'):
                if kind == 'setup bootstrap':
                    return 200, {'sites': [{'name': 'S', 'supervisor': True, 'shift_now': 'Day'}]}
                if kind == 'face_download':
                    self.downloads.append(data)
                    return 200, {'version': 7, 'next': None if data.get('after') == 'E2' else
                                 ('E1' if not data.get('after') else 'E2')}
                if kind == 'team':
                    return 200, {'workers': []}
                return 200, {}
        client, failures = FakeClient(), []
        load_test_field.run_supervisor(client, types.SimpleNamespace(wait=lambda timeout=None: 0), '', failures)
        self.assertEqual(failures, [])
        self.assertEqual([d.get('after') for d in client.downloads], [None, 'E1', 'E2'])

    def test_a_self_signed_key_the_server_accepts(self):
        import load_test_field
        from erpnext_drive_integrations.custom_hr import face_crypto
        from cryptography import x509
        from cryptography.hazmat.primitives import serialization
        der = base64.b64decode(load_test_field.self_signed_chain()[0])
        spki = x509.load_der_x509_certificate(der).public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
        self.assertEqual(face_crypto.key_kind(spki), 'EC')


if __name__ == '__main__':
    unittest.main()
