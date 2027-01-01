"""custom-hr: the independent review of #218 (P135), one test (or more) per point, each failing without its fix.

The services run for real here (face_service, face_sync, face_phone, face_attempts); only Frappe and the records are
faked. The live part runs on the test site.
"""
import pickle
import sys
import types
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
NOW = datetime(2026, 11, 30, 9)


class Refused(Exception):
    pass


class Row(dict):
    __getattr__ = dict.get

    def get(self, key, default=None):
        return dict.get(self, key, default)


def parse(value=None, *rest):
    if value is None:
        return NOW
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value))  # raises ValueError on bad text, as dateutil's ParserError does


def fake_frappe():
    frappe = types.ModuleType('frappe')
    frappe.conf, frappe._ = {}, (lambda text: text)
    frappe.local = types.SimpleNamespace(response={})
    frappe.session = types.SimpleNamespace(user='sup@x')
    frappe.PermissionError, frappe.ValidationError, frappe.DoesNotExistError = PermissionError, Refused, LookupError
    frappe.TimestampMismatchError = Refused
    frappe.queued, frappe.cached, frappe.set_values, frappe.notes = [], {}, [], []

    def throw(message, exc=None):
        raise (exc or Refused)(message)

    frappe.throw = throw
    frappe.enqueue = lambda method, **kw: frappe.queued.append((method, kw))
    frappe.cache = types.SimpleNamespace(get_value=lambda k: frappe.cached.get(k),
                                         set_value=lambda k, v, **kw: frappe.cached.__setitem__(k, v),
                                         delete_value=lambda k: frappe.cached.pop(k, None),
                                         make_key=lambda k: k, ttl=lambda k: frappe.ttl if k in frappe.cached else -2,
                                         set=lambda k, v, ex=None, nx=False: frappe.lives.append((ex, nx))
                                         or frappe.cached.setdefault(k, pickle.loads(v)))
    frappe.ttl, frappe.lives = 600, []
    frappe.clear_messages = lambda: None
    frappe.log_error = lambda **kw: None
    frappe._dict = Row
    frappe.get_roles = lambda user=None: frappe.roles.get(user, set())
    frappe.roles = {}
    utils = types.ModuleType('frappe.utils')
    utils.get_datetime = parse
    utils.now_datetime = lambda: NOW
    utils.getdate = lambda value=None: (value.date() if isinstance(value, datetime) else value) if value else NOW.date()
    utils.nowdate = lambda: str(NOW.date())
    utils.add_days = lambda d, n: d + timedelta(days=n)
    utils.add_to_date = lambda d, hours=0, **kw: d + timedelta(hours=hours)
    utils.cint = lambda v: int(v or 0)
    password = types.ModuleType('frappe.utils.password')
    password.encrypt = password.decrypt = lambda value: value
    frappe.utils = utils
    sys.modules.update({'frappe': frappe, 'frappe.utils': utils, 'frappe.utils.password': password})
    return frappe


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.saved = {k: sys.modules.get(k) for k in ('frappe', 'frappe.utils', 'frappe.utils.password')}
        cls.frappe = fake_frappe()
        for name in [m for m in sys.modules if m.startswith('erpnext_drive_integrations.custom_hr')]:
            del sys.modules[name]
        from erpnext_drive_integrations.custom_hr import (age_rules, domain, face_attempts, face_offline, face_phone, face_queue,
                                                          face_service, face_settings, face_sync, service)
        cls.m = types.SimpleNamespace(age=age_rules, domain=domain, attempts=face_attempts, offline=face_offline, phone=face_phone,
                                      queue=face_queue, face_service=face_service, settings=face_settings,
                                      sync=face_sync, service=service)

    @classmethod
    def tearDownClass(cls):
        for key, module in cls.saved.items():
            if module is None:
                sys.modules.pop(key, None)
            else:
                sys.modules[key] = module
        for name in [m for m in sys.modules if m.startswith('erpnext_drive_integrations.custom_hr')]:
            del sys.modules[name]

    def setUp(self):
        f = self.frappe
        for store in (f.queued, f.cached, f.set_values, f.notes):
            store.clear()
        f.local.response.clear()
        f.roles = {}
        self.patched = []
        self.patch(self.m.age, 'problem', lambda date_of_birth: None)  # the people of these tests are adults (P421)
        self.written = []
        f.db = types.SimpleNamespace(get_value=lambda *a, **k: None, exists=lambda *a, **k: False,
                                     set_value=lambda *a, **k: f.set_values.append(a), savepoint=lambda name: None,
                                     rollback=lambda **k: None, commit=lambda: None, count=lambda *a, **k: 0)
        f.get_all = lambda *a, **k: []

    def tearDown(self):
        for module, name, value in reversed(self.patched):
            setattr(module, name, value)

    def patch(self, module, name, value):
        self.patched.append((module, name, getattr(module, name)))
        setattr(module, name, value)

    def code(self, call):
        self.frappe.local.response.clear()
        try:
            call()
        except (Refused, PermissionError, self.m.domain.RuleError) as error:
            return getattr(error, 'code', None) or self.frappe.local.response.get('code')
        return None


class RegistrationDecision(Base):
    """A7 on #212 (owner, 1 December 2026): a decision on a face registration is made on the one the person opened,
    and a repeat with the same request ID gets the first answer."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.real_may_confirm = staticmethod(cls.m.face_service.may_confirm)

    def waiting(self, since):
        fs, f = self.m.face_service, self.frappe
        doc = Row(name='EMP-1', awaiting_confirmation=1, pending_kind='second', reregistration=None,
                  pending_enrolled_by='sup@x', pending_enrolled_at=since, pending_model_id='m', pending_angle_count=3,
                  pending_templates='t', templates='old')
        doc.update = lambda values: dict.update(doc, values)
        f.db.exists = lambda *a, **k: True
        f.get_doc = lambda *a, **k: doc
        f.session.user = 'pm@x'
        self.patch(fs, 'require_user', lambda: 'pm@x')
        self.patch(fs, 'may_confirm', lambda *a, **k: True)
        self.patch(fs, 'worker_site', lambda employee: 'SITE-1')
        self.patch(fs, 'save_doc', lambda d: self.written.append(dict(d)))
        self.patch(fs, 'changed', lambda *a, **k: None)
        self.patch(self.m.service, 'notify', lambda *a, **k: None)
        return doc

    def test_a_confirmed_re_registration_replaces_the_earlier_face_without_a_removal(self):
        # The owner, 1 December 2026: "re-registration ... doesn't involve removal of face but registering removes
        # earlier phase in the backend automatically".
        fs, f = self.m.face_service, self.frappe
        doc = self.waiting(datetime(2026, 12, 1, 10, 0, 5))
        doc.update(dict(pending_kind='reregistration', reregistration='RR-1', templates='old face',
                        adaptive_templates='old self-updates', adaptive_count=2, model_id='m', angle_count=3,
                        pending_templates='new face'))
        f.db.get_value = lambda doctype, name, field, **k: 'eng@x' if doctype == fs.REREGISTRATION else None
        changed = []
        self.patch(fs, 'changed', lambda employee, *a, **k: changed.append(employee))
        for name in ('delete_templates', 'end_consent', 'block_face', 'withdraw'):
            self.patch(fs, name, lambda *a, _n=name, **k: self.fail(f'{_n}: a re-registration removes nothing'))
        self.assertEqual(fs.confirm_registration('EMP-1', 'Confirm', 'checked in person')['record_removed'], False)
        (saved,) = self.written
        self.assertEqual((saved['templates'], saved['adaptive_templates'], saved['adaptive_count']), ('new face', '', 0))
        self.assertEqual((saved['awaiting_confirmation'], saved['pending_templates']), (0, ''))
        self.assertEqual(changed, ['EMP-1'], 'the phones get the new face')
        self.assertIn((fs.REREGISTRATION, 'RR-1'), [a[:2] for a in f.set_values])

    def test_a_worker_without_a_site_is_refused_and_nobody_decides(self):
        # Owner, 1 December 2026 ("4=ok"): only the project manager of the worker's site confirms; without a site
        # nobody else decides in their place.
        fs = self.m.face_service
        self.waiting(datetime(2026, 12, 1, 10, 0, 5))
        self.patch(fs, 'may_confirm', type(self).real_may_confirm)
        self.patch(fs, 'worker_site', lambda employee: None)
        self.patch(fs, 'site_ids', lambda user, role=None: ['SITE-1'] if user == 'pm@x' else [])
        self.frappe.local.response.clear()
        with self.assertRaises(Refused) as refused:
            fs.confirm_registration('EMP-1', 'Confirm', 'ok')
        self.assertEqual(self.frappe.local.response.get('code'), 'worker_has_no_site')
        self.assertEqual(str(refused.exception), 'This worker has no site, so no project manager can confirm the '
                                                 'face. Assign the worker to a site first.')
        self.assertEqual(self.written, [], 'nothing saved')
        # The permission comes first (the coordinator, 1 December 2026): someone who is no project manager, or the
        # person who registered the face, learns nothing about the worker's site.
        for user in ('hr@x', 'sup@x'):
            self.patch(fs, 'require_user', lambda u=user: u)
            self.assertEqual(self.code(lambda: fs.confirm_registration('EMP-1', 'Confirm', 'ok')), 'not_allowed', user)
        self.patch(fs, 'site_ids', lambda user, role=None: ['SITE-1'])
        self.assertEqual(self.code(lambda: fs.confirm_registration('EMP-1', 'Confirm', 'ok')), 'not_allowed',
                         'the registrar, though a project manager elsewhere')

    def test_an_hr_manager_neither_confirms_nor_sees_the_list(self):
        fs, f = self.m.face_service, self.frappe
        doc = self.waiting(datetime(2026, 12, 1, 10, 0, 5))
        self.patch(fs, 'may_confirm', type(self).real_may_confirm)
        self.patch(fs, 'require_user', lambda: 'hr@x')
        self.patch(fs, 'site_access', lambda site, role, user: user == 'pm@x' and role == 'Approver')
        from erpnext_drive_integrations.custom_hr import teams
        self.patch(teams, 'is_project_manager', lambda site, user: user == 'pm@x')  # P159: the site's member
        f.roles = {'hr@x': {'HR Manager'}}
        self.assertEqual(self.code(lambda: fs.confirm_registration('EMP-1', 'Confirm', 'ok')), 'not_allowed')
        f.get_all = lambda *a, **k: [Row(employee='EMP-1', site='SITE-1', pending_kind=kind,
                                         pending_enrolled_by='sup@x', reregistration=None)
                                     for kind in ('second', 'first', None)]
        self.assertEqual(fs.registrations_to_confirm()['registrations'], [], 'an HR manager sees none')
        self.patch(fs, 'require_user', lambda: 'pm@x')
        found = fs.registrations_to_confirm()['registrations']
        self.assertEqual(len(found), 3, 'the project manager sees them all')
        # NP-8, NM-1: who registered (and who asked, none here) by name and role word beside the user ID.
        self.assertEqual({(r['registered_by_role_word'], r['requested_by_name'], r['requested_by_role_word'])
                          for r in found}, {(None, None, None)})
        self.assertIn('registered_by_name', found[0])
        self.assertEqual(doc['awaiting_confirmation'], 1)

    def test_a_registration_that_changed_since_it_was_opened_is_not_decided(self):
        fs = self.m.face_service
        self.waiting(datetime(2026, 12, 1, 10, 0, 5))
        self.assertEqual(self.code(lambda: fs.confirm_registration('EMP-1', 'Confirm', 'ok', '2026-12-01 09:58:00')),
                         'changed')
        self.assertEqual(self.written, [], 'nothing saved')

    def test_the_registration_opened_is_decided_and_no_version_decides_as_before(self):
        fs = self.m.face_service
        for version in ('2026-12-01 10:00:05', None, ''):
            self.written.clear()
            self.waiting(datetime(2026, 12, 1, 10, 0, 5))
            self.assertEqual(fs.confirm_registration('EMP-1', 'Confirm', 'ok', version)['decision'], 'Confirm')
            self.assertEqual(len(self.written), 1, version)

    def test_text_that_is_no_time_is_not_the_registration_opened(self):
        self.assertFalse(self.m.face_service.same_registration(datetime(2026, 12, 1, 10), 'yesterday'))

    def test_the_endpoint_carries_the_request_id_and_the_list_gives_the_version(self):
        api = (ROOT / 'erpnext_drive_integrations/custom_hr/api.py').read_text(encoding='utf-8')
        self.assertIn("request_log.once('face_registration_decide', request_id,", api)
        self.assertIn("confirm_registration(employee,decision,reason,version)", api)
        source = (ROOT / 'erpnext_drive_integrations/custom_hr/face_service.py').read_text(encoding='utf-8')
        self.assertIn("'version': str(row.pending_enrolled_at) if row.pending_enrolled_at else None,", source)


class FacePartRoles(Base):
    """The MD and the owner, 1 December 2026: project managers get no face files; supervisors and engineers of an
    enabled site, HR and the admin do."""

    def test_a_project_manager_gets_no_face_files(self):
        from erpnext_drive_integrations.custom_hr import access
        p = self.m.phone
        self.patch(p, 'is_manager', lambda user: False)
        # Supervisor memberships: sup@x and both@x. Engineers with a supervisor assigned: eng@x.
        self.patch(p, 'site_ids', lambda user, role=None: ['SITE-1'] if user in ('sup@x', 'both@x') else [])
        self.patch(p, 'engineer_anywhere', lambda user: user == 'eng@x')
        # P159: no HR Exec here, and no engineer who leads a team of their own.
        from erpnext_drive_integrations.custom_hr import teams
        self.patch(teams, 'hr_exec_sites', lambda user: [])
        self.patch(p, 'member_site_ids', lambda user, role=None: [])
        # G1 (owner, 1 December 2026): a project manager (an approver member) at any site gets no face files, whatever
        # other roles they hold; holding the approver role without being any site's project manager changes nothing.
        self.patch(p, 'project_manager_anywhere', lambda user: user in ('pm@x', 'both@x', 'hrpm@x'))
        self.frappe.roles = {'pm@x': {access.APPROVER}, 'sup@x': {access.SUPERVISOR}, 'eng@x': {access.VERIFIER},
                             'hr@x': {'HR Manager'}, 'both@x': {access.APPROVER, access.SUPERVISOR},
                             'lone@x': {access.VERIFIER}, 'hrpm@x': {'HR Manager', access.APPROVER},
                             'role@x': {access.APPROVER, access.SUPERVISOR}}
        for user in ('pm@x', 'both@x', 'hrpm@x'):
            self.assertFalse(p.needs_face_part(user), user)
        self.patch(p, 'site_ids', lambda user, role=None: ['SITE-1'] if user in ('sup@x', 'role@x') else [])
        for user in ('sup@x', 'eng@x', 'hr@x', 'role@x'):
            self.assertTrue(p.needs_face_part(user), user)
        # P158 (R7): an engineer whom no supervisor is assigned to is no engineer yet: no face files, as bootstrap
        # answers verifier false.
        self.assertFalse(p.needs_face_part('lone@x'))

    def test_the_engineer_line_uses_the_one_rule_of_access(self):
        source = (ROOT / 'erpnext_drive_integrations/custom_hr/face_phone.py').read_text(encoding='utf-8')
        body = source.split('def needs_face_part(')[1].split('\ndef ')[0]
        self.assertIn("return bool(site_ids(user, 'Supervisor')) or engineer_anywhere(user)", body)
        api = (ROOT / 'erpnext_drive_integrations/custom_hr/api.py').read_text(encoding='utf-8')
        self.assertIn('verifier=marks and engineer_at(name,user)', api)  # G1: no engineer flag for a PM anywhere
        access_source = (ROOT / 'erpnext_drive_integrations/custom_hr/access.py').read_text(encoding='utf-8')
        self.assertIn("return any(engineer_at(site, user) for site in member_site_ids(user, 'Verifier'))", access_source)
        self.assertIn('return bool(supervised_users(site, user))', access_source)


class Point1PendingReregistration(Base):
    def test_a_pending_re_registration_stays_one_with_its_request(self):
        kind = self.m.offline.registration_kind
        self.assertEqual(kind('m', 'm', True, 'reregistration', None, 'REQ-1', None), ('reregistration', 'REQ-1'))
        self.assertEqual(self.code(lambda: kind('m', 'm', True, 'reregistration', None, None, None)),
                         'reregistration_not_open')
        self.assertEqual(kind('m', 'm', True, 'after_deletion', None, None, None), ('after_deletion', None))
        self.assertEqual(self.code(lambda: kind('m', 'm', True, None, None, None, None)), 'reregistration_not_open',
                         'never a plain second registration without a request')
        self.assertEqual(kind('m', 'm', False, None, 'REQ-2', None, None), ('reregistration', 'REQ-2'))
        self.assertEqual(kind(None, 'm', False, None, None, None, 'wrong_face'), ('after_deletion', None))
        self.assertEqual(kind('old', 'm', False, None, None, None, None), (None, None))

    def test_enrol_while_a_re_registration_waits_keeps_its_kind_request_and_photo_check(self):
        fs, f = self.m.face_service, self.frappe
        enrolment = Row(model_id='m', awaiting_confirmation=1, pending_kind='reregistration', reregistration='REQ-1',
                        templates='[[1.0, 0.0]]')

        def get_value(doctype, name, fields=None, as_dict=False, **kw):
            if doctype == 'Employee' and as_dict:
                return Row(name='EMP-1', employee_name='One', status='Active')
            if doctype == fs.ENROLMENT and as_dict:
                return enrolment
            return None
        f.db.get_value, f.db.exists = get_value, lambda *a, **k: True
        for name, value in (('require_user', lambda: 'sup@x'),
                            ('require_registrar', lambda e, u: None), ('live_step_passed', lambda s, l: 1),
                            ('worker_site', lambda e: 'SITE-1'), ('engine', lambda: Row(model_id='m')),
                            ('rules', lambda: self.m.face_service.face.settings({'minimum_angles': 1})),
                            ('read', lambda model, photo: ([1.0, 0.0], 0.99)), ('blocked_faces', lambda m: {}),
                            ('failed_probes', lambda e: [])):
            self.patch(fs, name, value)
        consent = {'accepted': True, 'identity_checked': True, 'agreement_version': '2026-12-5', 'language': 'English'}
        self.assertEqual(self.code(lambda: fs.enrol('EMP-1', ['p'], consent)), 'reregistration_needs_photo',
                         'the second enrolment goes through the same gate and the same photo check')


class Point2PhotoNeeded(Base):
    def test_no_server_checked_photo_no_re_registration(self):
        check = self.m.offline.reregistration_photos_check
        self.assertEqual(self.code(lambda: check([], -1, 0.42)), 'reregistration_needs_photo')
        self.assertEqual(self.code(lambda: check([[1.0]], 0.3, 0.42)), 'not_same_person')
        self.assertIsNone(self.code(lambda: check([[1.0]], 0.5, 0.42)))

    def test_offline_attempts_never_count_towards_re_registration_and_lie_after_the_last_sync(self):
        s = self.m.sync
        self.patch(s, 'own_worker', lambda site, user, employee, shift=None: True)
        self.patch(self.m.face_service, 'worker_site', lambda e: 'SITE-1')
        self.patch(s, '_mark_by_hand_notice', lambda *a: None)
        recorded = []
        self.patch(self.m.attempts, 'record', lambda *a, **k: recorded.append(a) or True)
        limits = dict(self.m.settings.DEFAULTS)
        ok = s._attempt({'attempt_id': 'a' * 20, 'employee': 'EMP-1', 'device_at': '2026-11-30T08:00:00',
                         'clock_offset_s': 0}, 'sup@x', limits, set(), floor=NOW - timedelta(hours=3))
        self.assertEqual(ok['result'], 'counted')
        self.assertIs(recorded[0][3], False, 'a phone attempt is not a failure for the re-registration rule')
        old = s._attempt({'attempt_id': 'b' * 20, 'employee': 'EMP-1', 'device_at': '2026-11-28T08:00:00',
                          'clock_offset_s': 0}, 'sup@x', limits, set(), floor=NOW - timedelta(hours=3))
        self.assertEqual(old['code'], 'attempt_too_old')
        self.assertEqual(len(recorded), 1)


class Point3OwnTeam(Base):
    def test_another_teams_worker_counts_nothing_and_shows_nothing(self):
        s, fs = self.m.sync, self.m.face_service
        self.patch(fs, 'worker_site', lambda e: 'SITE-1')
        self.patch(fs, 'recordable', lambda site, user, employees, shift=None: set())
        self.patch(self.m.attempts, 'record', lambda *a, **k: self.fail('nothing may be counted'))
        touched = set()
        result = s._attempt({'attempt_id': 'a' * 20, 'employee': 'EMP-9', 'device_at': '2026-11-30T08:00:00'},
                            'sup@x', dict(self.m.settings.DEFAULTS), touched)
        self.assertEqual((result['code'], touched), ('not_your_worker', set()))
        self.patch(s, 'require_site', lambda name: Row(name='SITE-1'))
        self.patch(s, 'site_access', lambda site, role, user: True)
        self.frappe.db.exists = lambda *a, **k: True
        item = dict(capture_id='c' * 20, site='SITE-1', shift='Day Shift', phone={'picked': 'EMP-9'})
        result = s._guarded(item, 'sup@x', Row(name='PHONE-1'), dict(self.m.settings.DEFAULTS), None, touched)
        self.assertEqual((result['code'], touched), ('not_your_worker', set()))


class Point4RevokedPhone(Base):
    def setUp(self):
        super().setUp()
        p = self.m.phone
        self.patch(p, 'needs_face_part', lambda user: True)
        self.patch(p, 'require_user', lambda: 'sup@x')

    def test_a_removed_person_cannot_register_again_until_lifted(self):
        self.frappe.db.exists = lambda doctype, filters=None, **k: bool(
            filters and filters.get('user') == 'sup@x' and filters.get('revoked_kind') == 'manual')
        self.assertTrue(self.m.phone.revoked_for(user='sup@x'))
        self.assertEqual(self.code(lambda: self.m.phone.register('d' * 20, ['AAAA'])), 'phone_revoked',
                         'a new install ID does not get round it')

    def test_a_removed_key_cannot_register_on_another_device(self):
        self.frappe.db.exists = lambda doctype, filters=None, **k: bool(filters and filters.get('key_sha256') == 'k1')
        self.assertTrue(self.m.phone.revoked_for(key_sha256='k1'))
        self.assertFalse(self.m.phone.revoked_for(key_sha256='k2'))

    def test_lifting_needs_hr_and_a_reason(self):
        p = self.m.phone
        self.patch(p, 'is_manager', lambda user: False)
        self.assertEqual(self.code(lambda: p.lift('PHONE-1', 'because it was found again')), 'not_allowed')
        self.frappe.roles = {'sup@x': {'HR Manager'}}
        self.assertEqual(self.code(lambda: p.lift('PHONE-1', 'short')), 'lift_reason')


class Point5RevocationList(Base):
    def test_no_list_or_an_old_one_refuses_registration_and_alerts(self):
        p = self.m.phone
        self.assertFalse(self.m.offline.list_fresh(None, NOW, 3))
        self.assertFalse(self.m.offline.list_fresh(NOW - timedelta(days=4), NOW, 3))
        self.assertTrue(self.m.offline.list_fresh(NOW - timedelta(days=2), NOW, 3))
        alerts = []
        self.patch(p, 'alert', lambda *a, **k: alerts.append(a))
        self.patch(p, 'revocation_list', lambda: {'fetched_at': NOW - timedelta(days=5), 'serials': set()})
        self.patch(self.m.face_service, 'all_rules', lambda: dict(self.m.settings.DEFAULTS))
        self.assertIsNone(p.current_revocations())
        self.assertTrue(alerts)
        for name, value in (('needs_face_part', lambda u: True), ('require_user', lambda: 'sup@x'),
                            ('_chain', lambda c: [b'x']), ('_take_challenge', lambda u, d: b'c'),
                            ('_attestation_config', lambda: {})):
            self.patch(p, name, value)
        self.assertEqual(self.code(lambda: p.register('d' * 20, ['AAAA'])), 'attestation_list_stale')

    def test_a_registration_the_database_undid_may_be_sent_again_with_its_challenge(self):
        p, f, undone = self.m.phone, self.frappe, []
        f.db.after_rollback = types.SimpleNamespace(add=undone.append)
        self.patch(p, 'require_user', lambda: 'sup@x')
        self.patch(p, 'needs_face_part', lambda u: True)
        given = p.challenge('d' * 20)['challenge']
        taken = p._take_challenge('sup@x', 'd' * 20)
        self.assertEqual(self.code(lambda: p._take_challenge('sup@x', 'd' * 20)), 'challenge_expired', 'used once')
        f.local.response.clear()
        undone.pop(0)()  # the database undid the call
        self.assertEqual(list(f.cached.values()), [given])
        self.assertEqual(p._take_challenge('sup@x', 'd' * 20), taken, "the app's resend")
        f.local.response['code'] = 'phone_not_attested'  # refused: it stays used up
        undone.pop(0)()
        self.assertEqual(f.cached, {})
        f.local.response.clear()
        p.challenge('d' * 20)
        p._take_challenge('sup@x', 'd' * 20)
        newer = p.challenge('d' * 20)['challenge']
        undone.pop(0)()
        self.assertEqual(list(f.cached.values()), [newer], 'never over a newer one')

    def test_a_challenge_comes_back_for_the_rest_of_its_time_only(self):
        p, f, clock = self.m.phone, self.frappe, [1000.0]
        self.addCleanup(setattr, f, 'ttl', 600)
        for left, passed, lives in ((600, 0, 600), (100, 0, 100), (100, 30, 70), (100, 99, 1), (100, 100, None),
                                    (100, 500, None)):
            with self.subTest(left=left, passed=passed), mock.patch.object(p.time, 'monotonic', side_effect=lambda: clock[0]):
                undone, f.ttl = [], left
                f.lives.clear()
                f.cached.clear()
                f.db.after_rollback = types.SimpleNamespace(add=undone.append)
                f.cached[p._challenge_key('sup@x', 'd' * 20)] = 'eA=='
                p._take_challenge('sup@x', 'd' * 20)
                clock[0] += passed
                undone.pop()()
                self.assertEqual((f.lives, len(f.cached)), ([(lives, True)], 1) if lives else ([], 0))

    def test_the_sweep_removes_a_phone_whose_chain_google_revoked(self):
        p, f = self.m.phone, self.frappe
        self.patch(p, 'current_revocations', lambda limits=None: {'0c03'})
        self.patch(p, 'needs_face_part', lambda u: True)
        self.patch(p, 'end_stand_in_phones', lambda: 0)  # P144: the stand-in phones' own sweep is tested elsewhere
        f.get_all = lambda *a, **k: [Row(name='PHONE-1', user='sup@x', face_granted=1, chain_serials='["0c03", "0b02"]'),
                                     Row(name='PHONE-2', user='sup@x', face_granted=1, chain_serials='["0d04"]')]
        f.db.get_value = lambda *a, **k: 1
        p.sweep()
        revoked = [a for a in f.set_values if a[0] == p.PHONE and a[2].get('state') == 'Revoked']
        self.assertEqual([a[1] for a in revoked], ['PHONE-1'])
        self.assertEqual(revoked[0][2]['revoked_kind'], 'attestation')

    def test_the_maximum_age_is_an_owner_only_setting(self):
        s = self.m.settings.BY_KEY['attestation_list_max_days']
        self.assertEqual((s.default, s.low, s.high, s.owner_only), (3, 1, 14, True))


class Point6BadTime(Base):
    def test_text_that_is_no_time_refuses_that_capture_only(self):
        s, fs = self.m.sync, self.m.face_service
        self.patch(s, 'require_site', lambda name: Row(name='SITE-1', latitude=1, longitude=2, radius_m=100))
        self.patch(s, 'site_access', lambda site, role, user: True)
        self.patch(s, 'own_worker', lambda *a, **k: True)
        self.patch(fs, 'live_step_passed', lambda site, step: 0)
        self.patch(self.m.service, 'decode_photo', lambda photo: b'jpeg')
        self.patch(self.m.service, 'fail_rule', lambda fn, *a, **k: (1, 2, 5, False) if k else (1, 2, 5))  # P215: team_fenced
        self.patch(self.m.service, 'fence_args', lambda site: {})
        self.frappe.db.exists = lambda *a, **k: True
        item = dict(capture_id='c' * 20, site='SITE-1', shift='Day Shift', photo='x', phone={'recognised': 'EMP-1'},
                    device_captured_at='not a time', gps_captured_at='2026-11-30T08:00:00')
        result = s._guarded(item, 'sup@x', Row(name='PHONE-1'), dict(self.m.settings.DEFAULTS), None, set())
        self.assertEqual((result['result'], result['code']), ('refused', 'capture_invalid'))


class Point7Minor(Base):
    def test_only_hr_or_the_admin_remove_a_face_and_an_ended_employment_must_have_ended(self):
        # Owner, 1 December 2026: "HR and Admin only can do that", for either reason.
        allowed = self.m.offline.deletion_allowed
        today = date(2026, 11, 30)
        for code in ('wrong_face', 'employment_ended'):
            self.assertEqual(self.code(lambda: allowed(code, False, 'Left', None, today)), 'not_allowed', code)
        self.assertIsNone(self.code(lambda: allowed('wrong_face', True, 'Active', None, today)))
        self.assertEqual(self.code(lambda: allowed('employment_ended', True, 'Active', None, today)),
                         'employment_not_ended')
        self.assertEqual(self.code(lambda: allowed('employment_ended', True, 'Active', date(2026, 12, 5), today)),
                         'employment_not_ended')
        self.assertIsNone(self.code(lambda: allowed('employment_ended', True, 'Active', date(2026, 11, 30), today)))
        self.assertIsNone(self.code(lambda: allowed('employment_ended', True, 'Left', None, today)))

    def test_the_one_who_asked_for_a_re_registration_cannot_confirm_it(self):
        fs = self.m.face_service
        self.patch(fs, 'worker_site', lambda e: 'SITE-1')
        from erpnext_drive_integrations.custom_hr import teams
        self.patch(teams, 'is_project_manager', lambda site, user: True)  # P159: the site's member
        self.assertTrue(fs.may_confirm('EMP-1', 'pm@x', 'sup@x', 'reregistration', 'eng@x'))
        self.assertFalse(fs.may_confirm('EMP-1', 'pm@x', 'sup@x', 'reregistration', 'pm@x'))

    def test_a_blocked_face_is_lifted_only_by_an_hr_manager_with_a_reason_and_the_pm_is_told(self):
        fs, f = self.m.face_service, self.frappe
        self.patch(fs, 'require_user', lambda: 'hr@x')
        self.assertEqual(self.code(lambda: fs.unblock_face('BF-1', 'checked in person twice')), 'not_allowed')
        f.roles = {'hr@x': {'HR Manager'}}
        self.assertEqual(self.code(lambda: fs.unblock_face('BF-1', 'short')), 'unblock_reason')
        doc = Row(name='BF-1', employee='EMP-1', state='Blocked', templates='[[1.0]]')
        doc.update = dict.update.__get__(doc)
        f.db.exists = lambda *a, **k: True
        f.get_doc = lambda doctype, name: doc
        saved, told = [], []
        self.patch(fs, 'save_doc', lambda d: saved.append(dict(d)))
        self.patch(fs, 'worker_site', lambda e: 'SITE-1')
        self.patch(fs, 'site_approvers', lambda site: ['pm@x'])
        self.patch(fs, 'hr_managers', lambda: ['hr@x'])
        self.patch(fs, 'tell', lambda people, title, *a, **k: told.append(sorted(set(people) - {k.get('skip')})))
        self.assertEqual(fs.unblock_face('BF-1', 'checked in person twice')['state'], 'Unblocked')
        self.assertEqual((saved[0]['templates'], saved[0]['unblocked_by'], saved[0]['unblock_reason']),
                         ('', 'hr@x', 'checked in person twice'))
        self.assertEqual(told, [['pm@x']])


class Point8ClearAndDownload(Base):
    def test_the_cleared_moment_never_moves_back(self):
        a, f = self.m.attempts, self.frappe
        f.db.exists = lambda *a, **k: True
        f.db.get_value = lambda *a, **k: NOW
        a.clear('EMP-1', NOW - timedelta(days=1))
        self.assertEqual(f.set_values, [], 'an older capture synced late does not move it back')
        a.clear('EMP-1', NOW + timedelta(minutes=5))
        self.assertEqual(len(f.set_values), 1)

    def test_a_recognition_clears_only_once_recorded(self):
        # The synced side is a behaviour test now (tests/test_custom_hr_face_recheck.py, "a recognition whose
        # recording is refused clears nothing"); the online check never clears by count.
        import inspect
        self.assertNotIn('clear_count(', inspect.getsource(self.m.face_service.identify))

    def test_the_download_is_a_post_and_records_the_version_delivered(self):
        api = (ROOT / 'erpnext_drive_integrations/custom_hr/face_api.py').read_text(encoding='utf-8')
        self.assertIn("@frappe.whitelist(methods=['POST'])\ndef face_download(", api)
        import inspect
        download = inspect.getsource(self.m.phone.download)
        self.assertIn("frappe.db.set_value(PHONE, doc.name, {'face_version': target, 'face_scope': mark}", download)
        self.assertNotIn("'face_version', since", download)


class Point9MatchLine(Base):
    def test_the_old_default_gives_way_and_a_chosen_value_stays(self):
        resolve = self.m.settings.resolve
        self.assertEqual(resolve({}, {'match': 0.40})['match_line'], 0.45)
        self.assertEqual(resolve({}, {'match': 0.41})['match_line'], 0.41)
        self.assertEqual(resolve({'match_line': 0.40}, {'match': 0.40})['match_line'], 0.40,
                         'a value set on the settings screen is the admin’s')


class P290Deadlock(Base):
    """P290 (owner, 17 December 2026, decision (a) on #225): every first registration waits for the project manager
    (P156), and checking in needs a confirmed face, so a fresh site's project manager could confirm nobody. Deciding a
    first registration needs no check-in today while the deciding person has no confirmed face of their own; the real
    presence guard runs here, with only the device, the signature and the day's start stood in."""

    def setUp(self):
        super().setUp()
        from erpnext_drive_integrations.custom_hr import presence, send_token
        fs, f = self.m.face_service, self.frappe
        self.presence = presence
        self.pm_face = False
        self.kind = 'first'
        self.look_alike_of = None
        self.own_consents = []  # the project manager's own Biometric Consent rows
        self.employees = {'pm@x': ('EMP-PM', 'Active')}  # employee and status by user (the real employee_of reads these)
        doc = Row(name='EMP-SUP', awaiting_confirmation=1, reregistration=None, pending_enrolled_by='hr@x',
                  pending_enrolled_at=datetime(2026, 11, 30, 8), pending_model_id='m', pending_angle_count=1,
                  pending_templates='new face', templates='', consent='CONSENT-1')
        doc.update = lambda values: dict.update(doc, values)
        self.doc = doc

        def get_value(doctype, name, field=None, **k):
            if doctype == fs.ENROLMENT and field == ['pending_kind', 'consent', 'pending_enrolled_by']:
                return Row(pending_kind=self.kind, consent='CONSENT-1', pending_enrolled_by='hr@x')
            if doctype == fs.CONSENT and field == 'look_alike_of':
                return self.look_alike_of
            if doctype == 'Employee' and isinstance(name, dict):
                found = self.employees.get(name.get('user_id'))
                return found[0] if found and found[1] == name.get('status') else None
            return None

        def matches(row, filters):
            for key, wanted in filters.items():
                value = row.get(key)
                if isinstance(wanted, list) and wanted[0] == 'in':
                    if value not in wanted[1]:
                        return False
                elif isinstance(wanted, list):  # ['like', '%registration rejected%']
                    if wanted[1].strip('%') not in str(value or ''):
                        return False
                elif value != wanted:
                    return False
            return True

        def exists(doctype, filters=None, *a, **k):
            if doctype == fs.CONSENT and isinstance(filters, dict):  # own_face_refused
                return any(matches(row, filters) for row in self.own_consents)
            if isinstance(filters, dict):  # has_confirmed_face(the project manager's own employee)
                return self.pm_face and filters.get('employee') == 'EMP-PM'
            return True
        f.db.get_value, f.db.exists = get_value, exists
        doc['pending_kind'] = self.kind
        f.get_doc = lambda *a, **k: doc
        f.session.user = 'pm@x'
        f.local.request = object()  # a person's own request: the rules apply
        f.flags = Row()
        for name in ('p172_passed', 'p217_signed'):
            if hasattr(f.local, name):
                delattr(f.local, name)
        self.patch(fs, 'require_user', lambda: 'pm@x')
        self.patch(fs, 'may_confirm', lambda *a, **k: True)
        self.patch(fs, 'worker_site', lambda employee: 'SITE-1')
        from erpnext_drive_integrations.custom_hr import teams
        self.patch(teams, 'is_project_manager', lambda site, user: user == 'pm@x')
        self.patch(fs, 'save_doc', lambda d: self.written.append(dict(d)))
        self.patch(fs, 'changed', lambda *a, **k: None)
        self.patch(self.m.service, 'notify', lambda *a, **k: None)
        self.patch(send_token, 'in_use', lambda: False)
        self.patch(presence, 'suspended', lambda user: False)
        self.patch(presence, 'exempt', lambda user: False)
        self.patch(presence, 'away_today', lambda employee, day: None)
        self.patch(presence, 'require_phone', lambda *a, **k: None)
        self.patch(presence, 'require_signed_decision', lambda *a, **k: None)
        self.patch(presence, 'request_device', lambda: 'phone')
        self.patch(presence, 'setting', {'check_in_grace_minutes': 60, 'presence_day_start_hour': 6}.get)
        self.patch(presence, 'checked_in', lambda employee, day: False)  # no check-in today
        self.patch(presence, 'day_started_at', lambda employee, now: (now.date(), now - timedelta(hours=3)))

    def tearDown(self):
        super().tearDown()
        self.frappe.local.request = None

    def decide(self, decision='Confirm'):
        self.doc.update(dict(awaiting_confirmation=1, pending_kind=self.kind, templates=''))
        for name in ('p172_passed',):
            if hasattr(self.frappe.local, name):
                delattr(self.frappe.local, name)
        return self.code(lambda: self.m.face_service.confirm_registration('EMP-SUP', decision, 'seen in person'))

    def test_a_fresh_site_project_manager_without_a_face_confirms_a_first_registration(self):
        self.assertIsNone(self.decide('Confirm'))
        self.assertEqual(len(self.written), 1, 'the supervisor’s face is in use')
        self.assertEqual(self.written[0]['templates'], 'new face')
        self.assertIn(('Biometric Consent', 'CONSENT-1', {'registration_state': 'Confirmed', 'decided_by': 'pm@x',
                                                          'decided_at': NOW}), self.frappe.set_values)

    def test_a_reject_is_exempt_too(self):
        self.patch(self.m.face_service, 'delete_templates', lambda employee: True)
        self.patch(self.m.face_service, 'end_consent', lambda *a, **k: None)
        self.assertIsNone(self.decide('Reject'))
        self.assertEqual(self.frappe.set_values[0][2]['registration_state'], 'Rejected')

    def test_once_the_project_managers_own_face_is_confirmed_check_in_first_again(self):
        self.pm_face = True
        self.assertEqual(self.decide('Confirm'), 'no_check_in')
        self.assertEqual(self.written, [], 'nothing decided')

    def test_a_first_look_alike_keeps_check_in_first(self):
        # P125: registered anyway although it looked like another employee's face; its pending_kind stays 'first'.
        self.look_alike_of = 'EMP-OTHER'
        self.assertEqual(self.decide('Confirm'), 'no_check_in')
        self.assertEqual(self.written, [])

    def test_a_decider_whose_own_face_was_found_wrong_keeps_check_in_first(self):
        self.own_consents = [Row(employee='EMP-PM', status='Ended', end_code='wrong_face')]
        self.assertEqual(self.decide('Confirm'), 'no_check_in')

    def test_a_decider_whose_own_first_registration_was_rejected_keeps_check_in_first(self):
        for row in (Row(employee='EMP-PM', status='Ended', registration_state='Rejected'),
                    Row(employee='EMP-PM', status='Ended', end_reason='First registration rejected: not him')):
            self.own_consents = [row]
            self.assertEqual(self.decide('Confirm'), 'no_check_in', row)
        self.own_consents = [Row(employee='EMP-PM', status='Replaced', end_reason='Enrolled again')]
        self.assertIsNone(self.decide('Confirm'), 'registered again while waiting is no refusal')

    def test_a_decider_whose_own_second_registration_was_rejected_keeps_check_in_first(self):
        # Second Opus recheck: a rejection of any kind (an after-deletion registration of a rehired project manager).
        self.own_consents = [Row(employee='EMP-PM', status='Ended', end_reason='Second registration rejected: not him')]
        self.assertEqual(self.decide('Confirm'), 'no_check_in')

    def test_a_rehire_on_a_new_employee_record_keeps_check_in_first(self):
        # The wrong face sits on the person's earlier Employee record (same user), not on today's.
        self.own_consents = [Row(employee='EMP-PM-OLD', status='Ended', end_code='wrong_face')]
        self.assertIsNone(self.decide('Confirm'), 'another person’s record counts for nothing')
        self.written.clear()
        self.frappe.get_all = lambda doctype, filters=None, pluck=None, **k: (
            ['EMP-PM-OLD', 'EMP-PM'] if doctype == 'Employee' and filters == {'user_id': 'pm@x'} else [])
        self.assertEqual(self.decide('Confirm'), 'no_check_in')

    def test_every_rejection_is_marked_whatever_its_kind(self):
        self.patch(self.m.face_service, 'delete_templates', lambda employee: True)
        self.patch(self.m.face_service, 'end_consent', lambda *a, **k: None)
        self.patch(self.presence, 'checked_in', lambda employee, day: True)
        self.kind = 'after_deletion'
        self.assertIsNone(self.decide('Reject'))
        self.assertEqual(self.frappe.set_values[-1][:2], ('Biometric Consent', 'CONSENT-1'))
        self.assertEqual(self.frappe.set_values[-1][2]['registration_state'], 'Rejected')

    def test_a_non_decider_learns_nothing_from_the_check_in_answer(self):
        # Second Opus recheck: someone who may not decide gets the same `no_check_in` for a first, a first look-alike
        # and any other kind, so the answer never tells whether such a registration waits.
        self.patch(self.m.face_service, 'may_confirm', lambda *a, **k: False)
        for kind, look_alike in (('first', None), ('first', 'EMP-OTHER'), ('second', None)):
            self.kind, self.look_alike_of = kind, look_alike
            self.assertEqual(self.decide('Confirm'), 'no_check_in', (kind, look_alike))
            self.assertTrue(self.m.face_service.check_in_needed('EMP-SUP'))
        self.assertEqual(self.written, [])

    def test_a_disabled_employee_gets_no_exemption(self):
        # The real presence.employee_of: only an Active employee record counts.
        self.employees = {'pm@x': ('EMP-PM', 'Left')}
        self.assertEqual(self.decide('Confirm'), 'no_check_in')

    def test_any_other_kind_of_registration_keeps_check_in_first(self):
        # 'look_alike' is the kind of a look-alike that replaces a face in use; a first look-alike is tested above.
        for kind in ('second', 'reregistration', 'after_deletion', 'look_alike', 'model_change'):
            self.kind = kind
            self.assertEqual(self.decide('Confirm'), 'no_check_in', kind)
        self.assertEqual(self.written, [])

    def test_without_an_employee_record_there_is_no_exemption(self):
        self.patch(self.presence, 'employee_of', lambda user: None)
        self.assertEqual(self.decide('Confirm'), 'no_check_in')

    def test_other_approvals_stay_gated_in_the_same_request(self):
        self.assertIsNone(self.decide('Confirm'))
        self.assertNotIn('approve', getattr(self.frappe.local, 'p172_passed', set()) or set(),
                         'the exempt pass is not remembered for the rest of the request')
        self.frappe.local.response.clear()
        self.assertEqual(self.code(lambda: self.presence.guard('approve')), 'no_check_in')

    def test_only_this_call_leaves_the_check_in_out(self):
        app = ROOT / 'erpnext_drive_integrations'
        found = [path.relative_to(app).as_posix() for path in sorted(app.rglob('*.py'))
                 if 'check_in=' in path.read_text(encoding='utf-8') and 'test' not in path.name]
        self.assertEqual(found, ['custom_hr/face_service.py', 'custom_hr/presence.py'])
        source = (app / 'custom_hr/face_service.py').read_text(encoding='utf-8')
        self.assertEqual(source.count('check_in='), 1)
        self.assertIn("presence.guard('approve', check_in=check_in_needed(employee))", source)


class P290HrList(Base):
    """P290: HR's list of every first registration: HR only, the HR Head every site, an HR Exec their sites; newest
    first, paged; the state in words the app reads; names beside the user IDs; never templates or photographs."""

    def setUp(self):
        super().setUp()
        fs, f = self.m.face_service, self.frappe
        self.asked = []
        rows = [Row(name='C3', employee='EMP-3', employee_name='Three', registration_site='qndsirq6it',
                    accepted_at=datetime(2026, 12, 3), recorded_by='hr@x', closest_other_score=0.31,
                    registration_state='Waiting', status='Active'),
                Row(name='C2', employee='EMP-2', employee_name='Two', registration_site='qndsirq6it',
                    accepted_at=datetime(2026, 12, 2), recorded_by='hr@x', closest_other_score=None,
                    registration_state='Waiting', status='Replaced'),
                Row(name='C1', employee='EMP-1', employee_name='One', registration_site='7f3kq0x2ab',
                    accepted_at=datetime(2026, 12, 1), recorded_by='hr@x', closest_other_score=0.12,
                    registration_state='Confirmed', status='Active', decided_by='pm@x',
                    decided_at=datetime(2026, 12, 1, 12))]

        def get_all(doctype, filters=None, fields=None, order_by=None, limit_start=0, limit_page_length=0, **k):
            self.asked.append((doctype, filters, fields, order_by, limit_start, limit_page_length))
            return rows[limit_start:limit_start + limit_page_length]
        f.get_all = get_all
        labels = {'qndsirq6it': 'Site A', '7f3kq0x2ab': 'Site B'}  # Field Site names are hashes; site_name is the label
        f.db.get_value = lambda doctype, name, field=None, **k: labels.get(name) if (doctype, field) == ('Field Site', 'site_name') else None
        f.roles = {'head@x': {'HR Manager'}, 'exec@x': {'HR User'}, 'pm@x': {'Field Attendance Approver'}}
        self.patch(fs, 'site_ids', lambda user, role=None: ['qndsirq6it'] if (user, role) == ('exec@x', 'HR Exec') else [])
        self.patch(self.m.service, 'person_name', lambda user: {'hr@x': 'Hr Person', 'pm@x': 'Pm Person'}.get(user))
        self.patch(self.m.service, 'role_word', lambda user, site=None, cache=None: None)

    def as_user(self, user):
        self.patch(self.m.face_service, 'require_user', lambda: user)

    def test_only_hr_reads_it(self):
        for user in ('pm@x', 'sup@x'):
            self.as_user(user)
            self.assertEqual(self.code(lambda: self.m.face_service.registrations_list()), 'not_allowed', user)
        self.assertEqual(self.asked, [], 'nothing read')

    def test_the_hr_head_sees_every_site_newest_first_with_the_states(self):
        self.as_user('head@x')
        got = self.m.face_service.registrations_list(0, 2)
        (doctype, filters, fields, order, start, length), = self.asked
        self.assertEqual((doctype, filters, order, start, length),
                         ('Biometric Consent', {'registration_kind': 'first'}, 'accepted_at desc, name desc', 0, 3))
        self.assertFalse({'templates', 'pending_templates', 'photo'} & set(fields))
        self.assertEqual([(r['employee'], r['state']) for r in got['registrations']],
                         [('EMP-3', 'waiting'), ('EMP-2', 'stopped')])
        self.assertTrue(got['more'])
        self.assertEqual(got['registrations'][0]['registered_by_name'], 'Hr Person')
        self.assertEqual([(r['site'], r['site_label']) for r in got['registrations']],
                         [('qndsirq6it', 'Site A'), ('qndsirq6it', 'Site A')])
        last = self.m.face_service.registrations_list(2, 2)
        self.assertEqual([(r['state'], r['decided_by_name'], r['closest_other_score']) for r in last['registrations']],
                         [('confirmed', 'Pm Person', 0.12)])
        self.assertFalse(last['more'])

    def test_an_hr_exec_sees_their_projects_sites_only(self):
        self.as_user('exec@x')
        self.m.face_service.registrations_list()
        self.assertEqual(self.asked[0][1], {'registration_kind': 'first', 'registration_site': ['in', ['qndsirq6it']]})
        self.patch(self.m.face_service, 'site_ids', lambda user, role=None: [])
        self.m.face_service.registrations_list()
        self.assertEqual(self.asked[1][1]['registration_site'], ['in', ['']], 'no site: nothing')

    def test_a_page_out_of_bounds_is_refused(self):
        self.as_user('head@x')
        for start, limit in ((-1, 20), (0, 0), (0, 51), ('x', 20)):
            self.assertEqual(self.code(lambda: self.m.face_service.registrations_list(start, limit)), 'paging_invalid')


class P290Alerts(Base):
    """P290 (owner's agent on #225, 17 December 2026): a waiting first face registration rings, as an approval, on the
    phones of the project managers who may confirm it, and nobody else's; deciding it closes the alerts."""

    def setUp(self):
        super().setUp()
        import importlib
        from erpnext_drive_integrations.notifications import service as notices
        notices = importlib.reload(notices)  # bound to this class's fake Frappe, not an earlier test's
        self.notices = notices
        self.told, self.closed = [], []
        self.patch(notices, 'notify', lambda users, kind, doctype, name, **k: self.told.append(
            (sorted(users), kind, doctype, name, k.get('reason'), k.get('state'))) or ['R'])
        self.patch(notices, 'resolve', lambda doctype, name, state=None: self.closed.append((doctype, name)) or 1)
        self.kept = []
        self.patch(notices, 'close_others', lambda doctype, name, keep: self.kept.append((name, sorted(keep))) or 0)
        fs = self.m.face_service
        self.registrar = 'hr@x'
        self.waiting = {'EMP-1': 'first'}  # the waiting registrations by worker: their kind
        self.frappe.db.get_value = lambda doctype, name, field=None, **k: Row(
            awaiting_confirmation=1, pending_kind=self.waiting[name], pending_enrolled_by=self.registrar) \
            if doctype == fs.ENROLMENT and name in self.waiting else None
        self.patch(fs, 'hr_managers', lambda: [])
        self.patch(fs, 'worker_site', lambda employee: 'SITE-1')
        self.patch(fs, 'site_approvers', lambda site: ['pm1@x', 'pm2@x', 'hr@x', 'worker@x'])
        # may_confirm: the site's project managers, never the person who registered it nor the worker.
        self.patch(fs, 'may_confirm', lambda employee, user, enrolled_by, kind=None, requested_by=None:
                   user in ('pm1@x', 'pm2@x') and user != enrolled_by)
        self.patch(fs, 'tell', lambda *a, **k: None)

    def test_a_first_registration_rings_each_project_manager_who_may_confirm_it(self):
        self.m.face_service.notify_confirmers('EMP-1', 'hr@x', 'first')
        self.assertEqual(self.told, [(['pm1@x', 'pm2@x'], 'decide', 'Field Face Enrolment', 'EMP-1', 'approval', 'first')])

    def test_nobody_who_cannot_confirm_it_is_alerted(self):
        self.registrar = 'pm2@x'
        self.m.face_service.notify_confirmers('EMP-1', 'pm2@x', 'first')  # registered by a project manager (refused
        self.assertEqual(self.told[0][0], ['pm1@x'])                         # elsewhere): never told of their own
        self.patch(self.m.face_service, 'may_confirm', lambda *a, **k: False)
        self.told.clear()
        self.m.face_service.notify_confirmers('EMP-1', 'hr@x', 'first')
        self.assertEqual(self.told, [([], 'decide', 'Field Face Enrolment', 'EMP-1', 'approval', 'first')])
        self.assertEqual(self.kept[-1], ('EMP-1', []), 'whoever was alerted before loses it')

    def test_the_alerts_follow_who_may_decide(self):
        # Opus review: a project manager leaves the site: the next run closes their alert and keeps the other's.
        fs = self.m.face_service
        fs.alert_confirmers('EMP-1')
        self.assertEqual(self.kept[-1], ('EMP-1', ['pm1@x', 'pm2@x']))
        self.patch(fs, 'site_approvers', lambda site: ['pm1@x', 'worker@x'])
        fs.alert_confirmers('EMP-1')
        self.assertEqual(self.kept[-1], ('EMP-1', ['pm1@x']))
        self.assertEqual(self.told[-1][0], ['pm1@x'])

    def test_a_move_or_a_member_change_runs_them_again(self):
        fs, ran = self.m.face_service, []
        self.patch(fs, 'alert_confirmers', lambda employee, user=None, site=None: ran.append(employee))
        self.patch(fs, 'waiting_firsts', lambda site=None: ['EMP-1'] if site in (None, 'SITE-1') else [])
        fs.on_assignment_change(Row(employee='EMP-1'))
        fs.on_assignment_change(Row(employee='EMP-2'))  # nothing waits for this worker
        fs.on_site_update(Row(name='SITE-1'))
        fs.on_site_update(Row(name='SITE-9'))  # the worker's own site is not this one
        self.assertEqual(ran, ['EMP-1', 'EMP-1'])
        hooks = (ROOT / 'erpnext_drive_integrations/custom_hr/hooks.py').read_text(encoding='utf-8')
        for event in ('after_insert', 'on_update', 'after_delete'):
            self.assertIn(f'"{event}": "erpnext_drive_integrations.custom_hr.face_service.on_assignment_change"', hooks)
        self.assertIn('"Field Site": {"on_update": "erpnext_drive_integrations.custom_hr.face_service.on_site_update"}', hooks)

    def test_the_hourly_check_runs_a_waiting_faces_alerts_again(self):
        ran, closed = [], []
        self.patch(self.m.face_service, 'alert_confirmers', lambda employee, user=None, site=None: ran.append(employee))
        self.patch(self.m.face_service, 'waiting_firsts', lambda site=None: ['EMP-1'])
        self.patch(self.notices, 'state_now', lambda doctype, name: 'first')
        self.patch(self.notices, '_close', lambda rows, doctype, name: closed.append(name) or 0)
        self.frappe.get_all = lambda doctype, **k: [Row(name='R1', user='pm9@x', kind='decide', reason='approval',
                                                        reference_doctype='Field Face Enrolment', reference_name='EMP-1',
                                                        state='first')]
        self.notices.heal()
        self.assertEqual(ran, ['EMP-1'])
        self.assertEqual(closed, [], 'a waiting face is not closed by the state check')

    def test_the_hourly_check_alerts_a_waiting_face_without_any_record(self):
        # Opus recheck: the alert was missed (or nobody could decide it when it was registered): the hourly run alerts
        # who may decide it now, here the HR Head for a site's only project manager.
        fs = self.m.face_service
        self.waiting['EMP-PM'] = 'first'
        self.patch(fs, 'waiting_firsts', lambda site=None: ['EMP-PM'])
        self.patch(fs, 'site_approvers', lambda site: ['pmonly@x'])
        self.patch(fs, 'hr_managers', lambda: ['head@x'])
        self.patch(fs, 'may_confirm', lambda employee, user, enrolled_by, kind=None, requested_by=None: user == 'head@x')
        self.frappe.get_all = lambda doctype, **k: []  # no open record of any kind
        self.notices.heal()
        self.assertEqual(self.told, [(['head@x'], 'decide', 'Field Face Enrolment', 'EMP-PM', 'approval', 'first')])

    def test_no_face_alerts_when_custom_hr_is_off(self):
        ran = []
        self.patch(self.m.face_service, 'alert_confirmers', lambda employee, user=None, site=None: ran.append(employee))
        self.patch(self.m.face_service, 'waiting_firsts', lambda site=None: ['EMP-1'])
        self.frappe.get_all = lambda doctype, **k: []
        self.frappe.conf = {'cloud_features': {'field': False}}
        try:
            self.notices.heal()
        finally:
            self.frappe.conf = {}
        self.assertEqual(ran, [])

    def test_other_kinds_keep_the_bell_only(self):
        for kind in ('second', 'reregistration', 'after_deletion', 'model_change', None):
            self.m.face_service.notify_confirmers('EMP-1', 'hr@x', kind)
        self.assertEqual(self.told, [])

    def test_no_alert_when_the_notification_service_is_off(self):
        self.frappe.conf = {'cloud_features': {'notifications': False}}
        try:
            self.m.face_service.notify_confirmers('EMP-1', 'hr@x', 'first')
        finally:
            self.frappe.conf = {}
        self.assertEqual(self.told, [])

    def test_deciding_closes_the_alerts(self):
        fs, f = self.m.face_service, self.frappe
        doc = Row(name='EMP-1', awaiting_confirmation=1, pending_kind='first', reregistration=None,
                  pending_enrolled_by='hr@x', pending_enrolled_at=datetime(2026, 12, 1, 10), pending_model_id='m',
                  pending_angle_count=1, pending_templates='t', templates='', consent='C-1')
        doc.update = lambda values: dict.update(doc, values)
        f.db.exists = lambda *a, **k: True
        f.get_doc = lambda *a, **k: doc
        self.patch(fs, 'require_user', lambda: 'pm1@x')
        self.patch(fs, 'save_doc', lambda d: None)
        self.patch(fs, 'changed', lambda *a, **k: None)
        self.patch(self.m.service, 'notify', lambda *a, **k: None)
        fs.confirm_registration('EMP-1', 'Confirm', 'seen')
        self.assertEqual(self.closed, [('Field Face Enrolment', 'EMP-1')])

    def linked_site(self):
        """Frappe's delete as it is on the site: refused (LinkExistsError) while a Notification Record's reference
        still points at the registration, as `check_if_doc_is_dynamically_linked` does without `force`."""
        fs, f = self.m.face_service, self.frappe
        f.LinkExistsError = type('LinkExistsError', (Exception,), {})
        self.records = [Row(name='NR-1', reference_doctype=fs.ENROLMENT, reference_name='EMP-1', resolved_at=None),
                        Row(name='NR-2', reference_doctype=fs.ENROLMENT, reference_name='EMP-1', resolved_at=NOW),
                        Row(name='NR-3', reference_doctype=fs.ENROLMENT, reference_name='EMP-2', resolved_at=None),
                        Row(name='NR-4', reference_doctype='Employee', reference_name='EMP-1', resolved_at=None)]
        self.deleted, self.order = [], []
        enrolments = {'EMP-1'}

        def delete(doctype, filters):
            self.order.append(('records', doctype))
            self.records[:] = [r for r in self.records if doctype != 'Notification Record'
                               or any(r.get(k) != v for k, v in filters.items())]

        def delete_doc(doctype, name, **kw):
            self.assertFalse(kw.get('force'), 'no link check is skipped')
            if any(r.reference_doctype == doctype and r.reference_name == name for r in self.records):
                raise f.LinkExistsError(f'{doctype} {name} is linked with Notification Record')
            enrolments.discard(name)
            self.deleted.append((doctype, name))

        f.db.delete = delete
        f.db.exists = lambda doctype, name=None, *a, **k: doctype == fs.ENROLMENT and name in enrolments
        f.delete_doc = delete_doc
        self.patch(fs, 'changed', lambda *a, **k: None)
        self.patch(self.notices, 'resolve', lambda doctype, name, state=None: self.closed.append((doctype, name))
                   or self.order.append(('closed', doctype)) or 1)

    def test_deleting_a_face_with_an_alert_removes_its_records_first(self):
        # Found on the test site, 20 December 2026 (face_queue_integration_tests): since P290 a waiting first face has
        # a Notification Record about its registration, and Frappe refused to delete the registration.
        fs = self.m.face_service
        self.linked_site()
        self.assertTrue(fs.delete_templates('EMP-1'))
        self.assertEqual(self.deleted, [(fs.ENROLMENT, 'EMP-1')])
        self.assertEqual(self.closed, [(fs.ENROLMENT, 'EMP-1')], 'the alert is closed and leaves the phones')
        self.assertEqual(self.order, [('closed', fs.ENROLMENT), ('records', 'Notification Record')])
        self.assertEqual(sorted(r.name for r in self.records), ['NR-3', 'NR-4'],
                         "another worker's alert and the records about the Employee stay")

    def test_a_worker_who_leaves_with_a_waiting_first_face_loses_it(self):
        fs = self.m.face_service
        self.linked_site()
        self.patch(fs, 'end_consent', lambda *a, **k: None)
        fs.on_employee_update(Row(name='EMP-1', status='Left'))
        self.assertEqual(self.deleted, [(fs.ENROLMENT, 'EMP-1')])

    def test_the_hourly_check_keeps_a_waiting_one_and_closes_a_decided_one(self):
        rows = {'EMP-1': Row(awaiting_confirmation=1, pending_kind='first'),
                'EMP-2': Row(awaiting_confirmation=0, pending_kind=None),
                'EMP-3': Row(awaiting_confirmation=1, pending_kind='second')}
        self.frappe.db.get_value = lambda doctype, name, fields=None, **k: rows.get(name)
        state = self.notices.state_now
        self.assertEqual([state('Field Face Enrolment', n) for n in ('EMP-1', 'EMP-2', 'EMP-3', 'EMP-9')],
                         ['first', None, None, None])
        from erpnext_drive_integrations.notifications import rules as notice_rules
        self.assertEqual(notice_rules.about('Field Face Enrolment'), 'face')


class P290SolePm(Base):
    """P290 (owner, 17 December 2026, on #225): the first face of a site's only project manager is decided by the HR
    Head, with the full gate; in that one case only."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.real_worker_site = staticmethod(cls.m.face_service.worker_site)

    def setUp(self):
        super().setUp()
        fs, f = self.m.face_service, self.frappe
        from erpnext_drive_integrations.custom_hr import teams
        self.approvers = ['pmonly@x']
        self.patch(fs, 'worker_site', lambda employee: 'SITE-1')
        self.patch(fs, 'site_approvers', lambda site: list(self.approvers))
        self.patch(teams, 'is_project_manager', lambda site, user: user in self.approvers)
        users = {'EMP-PM': 'pmonly@x', 'EMP-W': 'worker@x', 'EMP-HEAD': 'head@x'}
        f.db.get_value = lambda doctype, name, field=None, **k: users.get(name) if (doctype, field) == ('Employee', 'user_id') else None
        f.roles = {'head@x': {'HR Manager'}, 'exec@x': {'HR User'}}

    def may(self, employee, user, kind='first', registrar='hr@x'):
        return self.m.face_service.may_confirm(employee, user, registrar, kind)

    def test_the_hr_head_decides_the_sole_project_managers_first_face(self):
        self.assertTrue(self.may('EMP-PM', 'head@x'))
        self.assertFalse(self.may('EMP-PM', 'exec@x'), 'an HR Exec is not the HR Head')
        self.assertFalse(self.may('EMP-PM', 'pmonly@x'), 'nobody decides their own face')
        self.assertFalse(self.may('EMP-PM', 'head@x', registrar='head@x'), 'nor the face they registered')

    def test_with_p285_a_project_managers_own_face_is_at_the_site_where_they_serve(self):
        # P285 (#410): a staff member's face belongs to their staff site, so the sole project manager's own first face
        # has a site and the HR Head path is reached through the real worker_site (no team assignment of their own).
        fs, f = self.m.face_service, self.frappe
        self.patched = [p for p in self.patched if p[1] != 'worker_site']
        setattr(fs, 'worker_site', type(self).real_worker_site)
        from erpnext_drive_integrations.custom_hr import teams
        self.patch(teams, 'setup_site', lambda employee: None)
        self.patch(fs, 'staff_rows', lambda sites=None, user=None: [Row(employee='EMP-PM', site='SITE-1')] if user == 'pmonly@x' else [])
        users = {'EMP-PM': 'pmonly@x'}
        f.db.get_value = lambda doctype, name, field=None, **k: users.get(name) if (doctype, field) == ('Employee', 'user_id') else None
        self.assertEqual(fs.worker_site('EMP-PM'), 'SITE-1')
        self.assertTrue(self.may('EMP-PM', 'head@x'))
        self.assertFalse(self.may('EMP-PM', 'pmonly@x'))

    def test_only_for_that_worker_and_that_kind(self):
        self.assertFalse(self.may('EMP-W', 'head@x'), 'any other worker: the project manager decides')
        for kind in ('second', 'reregistration', 'after_deletion', 'look_alike', 'model_change', None):
            self.assertFalse(self.may('EMP-PM', 'head@x', kind=kind), kind)

    def test_a_second_project_manager_on_the_site_removes_the_exception(self):
        self.approvers = ['pm2@x', 'pmonly@x']
        self.assertFalse(self.may('EMP-PM', 'head@x'))
        self.assertTrue(self.may('EMP-PM', 'pm2@x'), 'the other project manager decides it')

    def test_the_list_gives_the_hr_head_the_sites_name(self):
        fs, f = self.m.face_service, self.frappe
        self.patch(fs, 'require_user', lambda: 'head@x')
        f.get_all = lambda doctype, **k: [Row(employee='EMP-PM', employee_name='Only Manager', site='qndsirq6it',
                                              pending_kind='first', pending_enrolled_by='hr@x', reregistration=None,
                                              consent=None, pending_enrolled_at=None, angle_count=0)] \
            if doctype == fs.ENROLMENT else []
        self.patch(fs, 'worker_site', lambda employee: 'qndsirq6it')
        self.patch(fs, 'site_approvers', lambda site: ['pmonly@x'])
        users = {'EMP-PM': 'pmonly@x'}
        f.db.get_value = lambda doctype, name, field=None, **k: (
            users.get(name) if (doctype, field) == ('Employee', 'user_id')
            else 'Site One' if (doctype, field) == ('Field Site', 'site_name') else None)
        self.patch(self.m.service, 'person_name', lambda user: None)
        self.patch(self.m.service, 'role_word', lambda user, site=None, cache=None: None)
        (row,) = fs.registrations_to_confirm()['registrations']
        self.assertEqual((row['site'], row['site_label'], row['may_decide']), ('qndsirq6it', 'Site One', True))

    def test_the_hr_head_gets_the_full_gate(self):
        # check_in_needed: the HR Head is never exempt from the day's check-in, with or without a face of their own.
        fs, f = self.m.face_service, self.frappe
        f.session.user = 'head@x'
        waiting = Row(pending_kind='first', consent=None, pending_enrolled_by='hr@x')
        f.db.get_value = lambda doctype, name, field=None, **k: (
            waiting if doctype == fs.ENROLMENT else ('pmonly@x' if (doctype, field) == ('Employee', 'user_id') else None))
        from erpnext_drive_integrations.custom_hr import presence
        self.patch(presence, 'employee_of', lambda user: 'EMP-HEAD')
        self.assertTrue(fs.may_confirm('EMP-PM', 'head@x', 'hr@x', 'first'))
        self.assertTrue(fs.check_in_needed('EMP-PM'))

    def test_the_hr_head_is_alerted_only_in_that_case(self):
        fs = self.m.face_service
        told = []
        from erpnext_drive_integrations.notifications import service as notices
        self.patch(notices, 'notify', lambda users, *a, **k: told.append(sorted(users)))
        self.patch(notices, 'close_others', lambda *a: 0)
        self.patch(fs, 'hr_managers', lambda: ['head@x'])
        users = {'EMP-PM': 'pmonly@x', 'EMP-W': 'worker@x'}
        self.frappe.db.get_value = lambda doctype, name, field=None, **k: (
            Row(awaiting_confirmation=1, pending_kind='first', pending_enrolled_by='hr@x') if doctype == fs.ENROLMENT
            else users.get(name) if (doctype, field) == ('Employee', 'user_id') else None)
        fs.alert_confirmers('EMP-PM')
        fs.alert_confirmers('EMP-W')
        self.assertEqual(told, [['head@x'], ['pmonly@x']])


class P290SiteApprovers(Base):
    """Opus review answers: a disabled user is nobody's project manager; a disabled site has none."""

    def test_disabled_users_and_sites_do_not_count(self):
        fs, f = self.m.face_service, self.frappe
        enabled = {'pm1@x': 1, 'pm2@x': 0}
        site_on = {'SITE-1': 1, 'SITE-OFF': 0}
        f.get_all = lambda doctype, filters=None, pluck=None, **k: ['pm1@x', 'pm2@x'] if doctype == 'Field Site Member' else []
        f.db.get_value = lambda doctype, name, field=None, **k: (
            site_on.get(name) if doctype == 'Field Site' else enabled.get(name) if doctype == 'User' else None)
        self.assertEqual(fs.site_approvers('SITE-1'), ['pm1@x'], 'a second project manager whose user is disabled')
        self.assertEqual(fs.site_approvers('SITE-OFF'), [])
        self.assertEqual(fs.site_approvers(None), [])
        # So the only enabled project manager's first face goes to the HR Head.
        self.patch(fs, 'worker_site', lambda employee: 'SITE-1')
        self.assertTrue(fs.hr_head_decides('SITE-1', 'pm1@x', 'head@x', 'first') is False)  # head@x holds no role here
        f.roles = {'head@x': {'HR Manager'}}
        self.assertTrue(fs.hr_head_decides('SITE-1', 'pm1@x', 'head@x', 'first'))


if __name__ == '__main__':
    unittest.main()
