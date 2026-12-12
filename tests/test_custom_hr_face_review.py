"""custom-hr: the independent review of #218 (P135), one test (or more) per point, each failing without its fix.

The services run for real here (face_service, face_sync, face_phone, face_attempts); only Frappe and the records are
faked. The live part runs on the test site.
"""
import sys
import types
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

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
                                         delete_value=lambda k: frappe.cached.pop(k, None))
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
        from erpnext_drive_integrations.custom_hr import (domain, face_attempts, face_offline, face_phone, face_queue,
                                                          face_service, face_settings, face_sync, service)
        cls.m = types.SimpleNamespace(domain=domain, attempts=face_attempts, offline=face_offline, phone=face_phone,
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


if __name__ == '__main__':
    unittest.main()
