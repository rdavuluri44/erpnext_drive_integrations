"""custom-hr: who moves workers, the face queue's suggestion, a project manager's own check-in away from the site,
the retired "Field Attendance Manager" role and one person per role at a site (owner, 1 December 2026).

- Moving workers: HR and the admin only; a supervisor keeps moving their own team's workers; a project manager (and
  an engineer) is refused.
- The face queue: the project manager approves the worker the server suggested, or rejects the capture; a rejection
  opens an attendance exception (P156) that names the capture.
- A project manager's own check-in: no fence (official work); away from the site or without a location it waits
  for HR or the admin, who confirm or reject it.
- The admin is the System Manager (and Administrator); "Field Attendance Manager" gives nothing.
- A site's project manager cannot also be its supervisor or engineer.

The services run for real with Frappe and the records faked (the harness of test_custom_hr_face_rules.py); each test
fails without the code it names. The live part runs on the test site.
"""
import ast
import json
import sys
import types
import unittest
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))  # the bench has a top-level `tests` package of its own, which wins over ours
from test_custom_hr_face_rules import Base, Doc, NOW, Refused, Row  # noqa: E402

HR = ROOT / 'erpnext_drive_integrations' / 'custom_hr'


def source(module, name):
    text = (HR / f'{module}.py').read_text(encoding='utf-8')
    node = next(n for n in ast.walk(ast.parse(text)) if isinstance(n, ast.FunctionDef) and n.name == name)
    return ast.get_source_segment(text, node)


class More(Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from erpnext_drive_integrations.custom_hr import access, attendance_exception, face_queue
        cls.m.access, cls.m.exception, cls.m.queue = access, attendance_exception, face_queue

    def sentence(self, call):
        self.frappe.local.response.clear()
        try:
            call()
        except (Refused, PermissionError) as error:
            return str(error), self.frappe.local.response.get('code')
        return None, None


# ---------- the admin and HR ----------

class Admin(More):
    def test_the_admin_is_the_system_manager_and_the_old_role_gives_nothing(self):
        a, f = self.m.access, self.frappe
        f.roles = {'sm@x': {'System Manager'}, 'fam@x': {'Field Attendance Manager'}, 'hr@x': {'HR User'},
                   'pm@x': {'Field Attendance Approver'}}
        self.assertTrue(a.is_manager('Administrator'))
        self.assertTrue(a.is_manager('sm@x'))
        self.assertFalse(a.is_manager('fam@x'), 'the retired role is no admin')
        self.assertFalse(hasattr(a, 'MANAGER'))
        self.assertEqual([u for u in ('sm@x', 'fam@x', 'hr@x', 'pm@x', 'Administrator') if a.is_hr_or_admin(u)],
                         ['sm@x', 'hr@x', 'Administrator'])

    def test_the_role_is_no_longer_created_nor_named_in_permissions(self):
        setup = (HR / 'setup.py').read_text(encoding='utf-8')
        roles_line = next(line for line in setup.splitlines() if line.strip().startswith('for name in ('))
        self.assertNotIn('Field Attendance Manager', roles_line)
        for path in sorted(HR.glob('doctype/*/*.json')) + [HR / 'page/field_attendance/field_attendance.json']:
            text = path.read_text(encoding='utf-8')
            self.assertNotIn('"Field Attendance Manager"', text, path.parent.name)
        for path in sorted(HR.glob('*.py')):
            code = [line for line in path.read_text(encoding='utf-8').splitlines() if not line.strip().startswith('#')]
            self.assertNotIn("'Field Attendance Manager'", '\n'.join(code), path.name)
        site = json.loads((HR / 'doctype/field_site/field_site.json').read_text(encoding='utf-8'))
        admin = next(p for p in site['permissions'] if p['role'] == 'System Manager')
        self.assertEqual((admin['write'], admin['create'], admin.get('export')), (1, 1, 1), 'its rights moved over')


# ---------- (a) moving workers ----------

class Moving(More):
    def setUp(self):
        super().setUp()
        s, f = self.m.service, self.frappe
        f.roles = {'hr@x': {'HR Manager'}, 'sm@x': {'System Manager'}, 'pm@x': {'Field Attendance Approver'},
                   'sup@x': {'Field Supervisor'}, 'eng@x': {'Field Attendance Verifier'}}
        self.user = 'sup@x'
        members = {'Supervisor': {'sup@x', 'sup2@x'}, 'Approver': {'pm@x'}, 'Verifier': {'eng@x'}}
        self.patch(s, 'require_user', lambda: self.user)
        self.patch(s, 'site_access', lambda site, role, user: user in (members.get(role, set()) if role else
                                                                      set().union(*members.values())))
        self.patch(s, 'lock_doc', lambda doctype, name: Row(name=name, enabled=1))
        self.patch(s, 'shift_details', lambda site, shift, at=None: {'name': shift, 'attendance_date': '2026-12-01'})
        self.patch(s, 'eligible_supervisor', lambda site, user: True)
        self.patch(s, 'lock_employee', lambda e: None)
        self.base = Doc(supervisor='sup@x', locked_by=None)
        self.patch(s, 'assignment', lambda *a, **k: (self.base, None, {'supervisor': self.base.supervisor}))
        self.saved, self.events = [], []
        self.patch(s, 'save', lambda doc: self.saved.append(dict(doc)) or doc)
        self.patch(s, 'event', lambda *a: self.events.append(a) or Row(name='EV-1'))
        self.patch(s, 'notify', lambda *a, **k: None)
        f.db.sql = lambda *a, **k: []

    def move(self, user, scope='Ongoing'):
        self.user = user
        return self.m.service.transfer(['EMP-1'], 'SITE-1', 'sup2@x', scope, 'Day Shift')

    # P159 (owner, 1 December 2026): "nobody moves workers from one team to other". The HR Exec of the project, the
    # HR Head or the admin asks for a team change, which waits for approval; nothing moves at once.
    def asking(self):
        from erpnext_drive_integrations.custom_hr import teams
        self.patch(teams, 'may_request', lambda site, user: user in ('hrx@x', 'hrh@x', 'sm@x'))
        self.asked = []
        self.patch(teams, 'request', lambda employees, site, destination, remarks='': self.asked.append(
            (employees, site, destination)) or [{'name': 'TR-1', 'state': 'Pending'}])

    def test_a_supervisor_a_project_manager_or_an_engineer_is_refused(self):
        self.asking()
        for user in ('pm@x', 'eng@x', 'sup@x'):
            self.assertEqual(self.sentence(lambda: self.move(user))[1], 'not_allowed', user)
        self.assertEqual((self.saved, self.asked), ([], []), 'nothing moved, nothing asked')

    def test_the_hr_exec_the_hr_head_and_the_admin_ask_and_nothing_moves_yet(self):
        self.asking()
        for user in ('hrx@x', 'hrh@x', 'sm@x'):
            answer = self.move(user)
            self.assertEqual((answer['moved'], answer['requested'], answer['pending']), ([], ['TR-1'], True), user)
        self.assertEqual(self.base.supervisor, 'sup@x', 'the team changes only when the request is approved')
        self.assertEqual(self.saved, [])

    def test_a_move_for_one_shift_is_gone(self):
        self.asking()
        self.assertEqual(self.sentence(lambda: self.move('hrx@x', 'This shift'))[1], 'shift_moves_off')
        self.assertEqual(self.asked, [])

    def test_the_team_screen_offers_the_request_to_hr_not_to_supervisors_or_the_project_manager(self):
        team = source('api', 'team')
        self.assertIn('row.can_transfer = may_move', team)
        self.assertIn('may_move=teams.may_request(site,user)', team)


# ---------- (b) the face queue ----------

class Queue(More):
    def setUp(self):
        super().setUp()
        q = self.m.queue
        self.doc = Doc(name='CAP-1', state='Needs review', site='SITE-1', attendance_date='2026-12-01',
                       captured_by='sup@x', decision='uncertain', candidates=json.dumps(
                           [{'employee': 'EMP-2', 'employee_name': 'Two', 'score': 0.5}]), suggested_employee=None,
                       source=None, server_score=None)
        self.patch(q, 'require_user', lambda: 'pm@x')
        self.patch(q, '_decide', lambda name, user: self.doc)
        self.recorded = []
        self.patch(q, '_record', lambda doc, employee, *a, **k: self.recorded.append((employee, k.get('choice'))) or 'FAE-1')
        self.patch(q, '_drop_photo', lambda doc: None)
        self.patch(q, '_save', lambda doc: doc)

    def test_without_a_suggestion_only_a_rejection(self):
        q = self.m.queue
        self.assertIsNone(q.suggestion(self.doc), 'the closest workers are no suggestion')
        self.assertEqual(self.code(lambda: q.resolve('CAP-1', 'EMP-2')), 'no_suggestion')
        self.assertEqual(self.code(lambda: q.resolve('CAP-1')), 'no_suggestion')
        self.assertEqual(self.recorded, [])

    def test_only_the_suggested_worker_is_approved_and_recorded_as_the_servers_match(self):
        q = self.m.queue
        self.doc.update(suggested_employee='EMP-1', decision='match', candidates=json.dumps(
            [{'employee': 'EMP-1', 'score': 0.71}, {'employee': 'EMP-2', 'score': 0.5}]))
        self.assertEqual(self.code(lambda: q.resolve('CAP-1', 'EMP-2')), 'not_suggested', 'never another by name')
        self.assertEqual(q.resolve('CAP-1', work_mode='Standby')['state'], 'Resolved')
        self.assertEqual(self.recorded, [('EMP-1', ('matched', 0.71))])

    def app_approval(self, device, setting):
        from erpnext_drive_integrations.custom_hr import presence
        self.guarded = []
        self.patch(presence, 'guard', lambda action: self.guarded.append(action))  # the verify rule has its own tests
        self.patch(presence, 'applies', lambda: True)  # a person's own request
        self.patch(presence, 'request_device', lambda: device)
        self.patch(presence, 'setting', lambda key: setting if key == 'face_approve_on_phone' else None)
        self.doc.update(suggested_employee='EMP-1', decision='match', candidates=json.dumps(
            [{'employee': 'EMP-1', 'score': 0.71}]))
        decided = []
        q = self.m.queue
        self.patch(q, '_decide', lambda name, user: decided.append(name) or self.doc)
        self.patch(q, 'photo_seen', lambda name, user: True)  # S10 O10 has its own tests
        return q, decided

    def test_an_approval_from_the_app_is_refused_while_the_setting_is_off_and_nothing_is_read(self):
        # MDD-3b (10 December 2026): `approve_off` before the capture is read or written.
        # Every device: the phone, a tablet, the Apple sign-in route, a computer (None) and a QR sign-in (owner's
        # review, #311). Refused before the verify guard, so a computer never opens a phone request.
        for device in ('phone', 'tablet', 'apple', None, 'qr'):
            q, decided = self.app_approval(device, 'no')
            self.assertEqual(self.code(lambda: q.resolve('CAP-1')), 'approve_off', device)
            self.assertEqual((decided, self.recorded, self.doc.state, self.guarded), ([], [], 'Needs review', []),
                             device)

    def test_with_the_setting_on_the_app_approves_as_before_and_a_resend_is_carried_out(self):
        q, decided = self.app_approval('phone', 'no')
        self.assertEqual(self.code(lambda: q.resolve('CAP-1')), 'approve_off')
        # A refusal keeps nothing (request_log.once: tests/test_request_ids.py "a refused save does not use its id
        # up"); after the admin switches the setting on, the same call is carried out.
        q, decided = self.app_approval('phone', 'yes')
        self.assertEqual(q.resolve('CAP-1')['state'], 'Resolved')
        self.assertEqual(self.recorded, [('EMP-1', ('matched', 0.71))])

    def test_a_rejection_from_the_app_works_while_the_setting_is_off(self):
        q, _ = self.app_approval('phone', 'no')
        self.patch(self.m.service, 'notify', lambda *a, **k: None)
        self.patch(self.m.exception, '_insert', lambda values: 'EXC-1')
        self.frappe.db.get_value = lambda doctype, name, field=None, **k: 'PROJ-1' if field == 'project' else None
        self.assertEqual(q.reject('CAP-1', 'Not the worker')['state'], 'Rejected')

    def test_with_the_setting_on_a_qr_sign_in_still_meets_the_verify_rule(self):
        # With the setting on, the verify rule (presence.require_phone) still refuses a computer for every approval.
        from erpnext_drive_integrations.custom_hr import presence_rules
        q, decided = self.app_approval('qr', 'yes')
        self.assertEqual(q.resolve('CAP-1')['state'], 'Resolved', 'the guard is faked here')
        self.assertEqual(self.guarded, ['verify'])
        self.assertTrue(presence_rules.phone_only_refused('verify', 'qr'))
        self.assertFalse(presence_rules.phone_only_refused('verify', 'phone'))

    def test_a_request_outside_the_presence_rules_is_not_touched_by_the_setting(self):
        q, _ = self.app_approval(None, 'no')
        from erpnext_drive_integrations.custom_hr import presence
        self.patch(presence, 'applies', lambda: False)
        self.assertEqual(q.resolve('CAP-1')['state'], 'Resolved')

    def test_the_code_is_known_offline(self):
        self.assertIn('approve_off', self.m.offline.CODES)

    def test_an_older_capture_the_queue_matched_and_a_synced_one(self):
        q = self.m.queue
        older = Row(decision='match', candidates=[{'employee': 'EMP-3', 'score': 0.6}], source=None)
        self.assertEqual(q.suggestion(older), 'EMP-3')
        self.assertIsNone(q.suggestion(Row(older, source='Phone sync')), 'a synced one without the field: none')
        # A synced capture's suggestion is the server's own match only: a behaviour test in
        # tests/test_custom_hr_face_recheck.py ("the only suggestion is the server's own match").
        self.assertIn('doc.suggested_employee = matched or None', source('face_queue', 'add'))

    def test_a_rejection_opens_an_exception_naming_the_capture_and_the_supervisor_marks_again(self):
        q, e = self.m.queue, self.m.exception
        told, inserted = [], []
        self.patch(self.m.service, 'notify', lambda user, title, doc=None: told.append((user, title)))
        self.patch(e, '_insert', lambda values: inserted.append(values) or 'EXC-1')
        self.frappe.db.get_value = lambda doctype, name, field=None, **k: 'PROJ-1' if field == 'project' else None
        self.doc.update(suggested_employee='EMP-1')
        out = q.reject('CAP-1', 'Not the worker')
        self.assertEqual((out['state'], out['exception']), ('Rejected', 'EXC-1'))
        self.assertEqual(told, [('sup@x', 'A face capture was rejected: mark the worker again')])
        (values,) = inserted
        self.assertEqual((values['kind'], values['face_capture'], values['employee'], values['rejected_by'],
                          values['captured_by'], values['rejection_remarks'], values.get('entry')),
                         ('Rejection', 'CAP-1', 'EMP-1', 'pm@x', 'sup@x', 'Not the worker', None))

    def test_the_lists_say_whether_there_is_a_suggestion_and_supervisors_never_see_it(self):
        q, f = self.m.queue, self.frappe
        f.get_all = lambda *a, **k: [Row(name='CAP-1', state='Needs review', candidates='[]', decision='match',
                                         suggested_employee='EMP-1', source='Phone sync'),
                                     Row(name='CAP-2', state='Needs review', candidates='[]', decision='none',
                                         suggested_employee=None, source=None)]
        f.db.get_value = lambda doctype, name, field=None, **k: 'One' if doctype == 'Employee' else None
        rows = q._rows({}, 10)
        self.assertEqual([(r.suggested_employee, r.suggested_employee_name, r.can_approve) for r in rows],
                         [('EMP-1', 'One', True), (None, None, False)])
        self.assertIn('row.suggested_employee = row.suggested_employee_name = None', source('face_queue', 'mine'))

    def test_the_records(self):
        capture = json.loads((HR / 'doctype/field_face_capture/field_face_capture.json').read_text(encoding='utf-8'))
        field = next(f for f in capture['fields'] if f['fieldname'] == 'suggested_employee')
        self.assertEqual((field['fieldtype'], field['options'], field['read_only']), ('Link', 'Employee', 1))
        exc = json.loads((HR / 'doctype/field_attendance_exception/field_attendance_exception.json')
                         .read_text(encoding='utf-8'))
        field = next(f for f in exc['fields'] if f['fieldname'] == 'face_capture')
        self.assertEqual((field['options'], field['unique'], field['read_only']), ('Field Face Capture', 1, 1))
        from erpnext_drive_integrations.custom_hr import exception_rules
        self.assertIn('face_capture', exception_rules.FIXED)
        self.assertIn('face_capture', self.m.exception.FIELDS)
        for code in ('no_suggestion', 'not_suggested'):
            self.assertIn(code, self.m.offline.CODES)


# ---------- (c) a project manager's own check-in ----------

class OwnCheckIn(More):
    def test_no_fence_for_the_project_manager_but_a_real_accurate_place(self):
        d = self.m.domain
        far = d.approver_own_location(False, 17.1, 78, 10, 17, 78, 500, 200)
        self.assertEqual((far[3], far[4]), (False, True), 'outside: accepted and marked')
        near = d.approver_own_location(False, 17, 78, 10, 17, 78, 500, 200)
        self.assertEqual((near[3], near[4]), (False, False))
        self.assertEqual(d.approver_own_location(True, None, None, None, 17, 78, 500, 200), (None, None, None, True, False))
        self.assertEqual(self.code(lambda: d.approver_own_location(False, 17, 78, 900, 17, 78, 500, 200)),
                         'location_inaccurate')
        self.assertEqual(self.code(lambda: d.own_location(False, 17.1, 78, 10, 17, 78, 500, 200)), 'outside_fence',
                         'everyone else keeps the fence')

    def check_in(self, approver, latitude=17.1, no_location=0, poor_gps=0, photo='data:image/jpeg;base64,AA',
                 outside_zones=None):
        s, f = self.m.service, self.frappe
        self.patch(s, 'require_user', lambda: 'pm@x')
        f.db.get_value = lambda doctype, filters, field=None, **k: 'EMP-PM' if doctype == 'Employee' else None
        f.db.exists = lambda doctype, filters=None, **k: False
        self.patch(s, 'self_sites', lambda user: ['SITE-1'])
        f.get_doc = lambda *a, **k: (Doc(a[0]) if a and isinstance(a[0], dict) else
                                     Row(name='SITE-1', company='C', project='P', latitude=17, longitude=78,
                                         radius_m=500, maximum_accuracy_m=200, self_photo_optional=1,
                                         poor_gps_site=poor_gps, outside_zones=outside_zones))
        self.patch(s, 'lock_employee', lambda e: Row(name=e, company='C', employee_name='PM'))
        self.patch(s, 'moment', lambda data, with_gps=False, window_s=None: (NOW, NOW) if with_gps else NOW)
        self.patch(s, 'shift_details', lambda site, shift, at=None: {'name': 'Day Shift', 'attendance_date': '2026-12-01'})
        self.patch(s, 'shift_now', lambda site, at=None: 'Day Shift')
        self.patch(s, 'mark_offline', lambda doc, data: None)
        self.saved, self.told, self.auto = [], [], []
        self.patch(s, 'save', lambda doc: doc.__setitem__('name', 'FAE-9') or self.saved.append(dict(doc)) or doc)
        self.patch(s, 'has_membership', lambda site, user, role, user_role: approver)
        self.patch(s, 'approve_without_review', lambda doc, own=False: self.auto.append(own) or True)
        self.patch(s, 'hr_confirmers', lambda site=None, skip=None: ['hr@x', 'sm@x'])
        self.patch(s, 'notify', lambda user, title, doc=None: self.told.append((user, title)))
        self.patch(s, 'notify_approvers', lambda *a, **k: self.told.append(('approvers', a[2] if len(a) > 2 else '')))
        from erpnext_drive_integrations.custom_hr import face_service
        # Owner, 2 December 2026 (1.11, and P172 at every site): the selfie is checked against the person's own face.
        self.face_checked = []
        self.patch(face_service, 'check_own_face', lambda employee, jpeg: self.face_checked.append(employee) or 0.9)
        self.patch(s, 'decode_photo', lambda data: '')  # nothing to store in this fake
        from erpnext_drive_integrations.custom_hr import attendance_exception
        self.reviews = []
        self.patch(attendance_exception, 'no_location_check', lambda doc, user: self.reviews.append(doc['employee']))
        return s.self_capture(dict(site='SITE-1', request_id='r' * 20, photo=photo, latitude=latitude, longitude=78,
                                   accuracy_m=10, no_location=no_location, gps_captured_at=str(NOW)))

    def test_away_from_the_site_it_is_accepted_and_waits_for_hr(self):
        self.frappe.local.response.clear()
        try:
            out = self.check_in(approver=True)
        except Exception as error:  # the photo rule of this fake site
            self.fail(f'refused: {error}')
        self.assertEqual((out['outside_fence'], out['hr_confirmation_required']), (True, True))
        self.assertEqual((self.saved[0]['outside_fence'], self.saved[0]['hr_confirmation_required']), (1, 1))
        self.assertEqual(self.auto, [], 'not approved automatically')
        self.assertEqual(self.told, [('hr@x', 'A project manager’s check-in away from the site needs HR’s confirmation'),
                                     ('sm@x', 'A project manager’s check-in away from the site needs HR’s confirmation')])
        for title in {t for _, t in self.told}:
            self.assertNotIn('PM', title, 'no name in the text')

    def test_inside_the_fence_as_today_and_everyone_else_keeps_the_fence(self):
        out = self.check_in(approver=True, latitude=17)
        self.assertEqual((out['outside_fence'], out['hr_confirmation_required']), (False, False))
        self.assertEqual(self.auto, [True], "the site approver's own check-in approves itself as today")
        self.frappe.local.response.clear()
        with self.assertRaises(Refused):
            self.check_in(approver=False)
        self.assertEqual(self.frappe.local.response.get('code'), 'outside_fence')
        # P215: a site saved before P215 (above) keeps refusing; one the admin switched to review keeps it, marked
        # (approve_without_review refuses such an entry: tests/test_site_zones.py).
        self.auto.clear()
        out = self.check_in(approver=False, outside_zones='review')
        self.assertEqual((out['outside_fence'], out['outside_zones'], out['hr_confirmation_required']),
                         (True, True, False))


    def test_a_project_manager_in_a_far_zone_is_not_away(self):
        # P215: inside any approved zone of the site (here a tunnel portal about 5 km away) is at the site.
        portal = [{'center': (17.045, 78.0), 'radius_m': 150.0}]
        self.patch(self.m.service, 'fence_args', lambda site: {'zones': portal, 'margin_m': 25})
        out = self.check_in(approver=True, latitude=17.045)
        self.assertEqual((out['outside_fence'], out['hr_confirmation_required']), (False, False))
        self.assertEqual(self.auto, [True], 'approved by itself, as at the site')
        self.auto.clear()
        out = self.check_in(approver=True, latitude=17.02)
        self.assertEqual((out['outside_fence'], out['hr_confirmation_required']), (True, True), 'between the zones')
    def test_without_a_location_it_waits_for_hr_too(self):
        # Owner, 2 December 2026 (1.10, 1.11): only at a "Poor GPS site", and with the selfie checked by face.
        out = self.check_in(approver=True, latitude=None, no_location=1, poor_gps=1, photo='data:image/jpeg;base64,AA')
        self.assertEqual((out['location_missing'], out['hr_confirmation_required']), (True, True))
        self.assertEqual(self.auto, [])
        self.assertEqual((self.face_checked, self.reviews), (['EMP-PM'], ['EMP-PM']))
        self.assertEqual(self.code(lambda: self.check_in(approver=True, latitude=None, no_location=1)),
                         'location_needed', 'a project manager too, at any other site')

    def entry(self, **kw):
        values = dict(name='FAE-9', employee='EMP-PM', site='SITE-1', state='Submitted', captured_by='pm@x',
                      hr_confirmation_required=1, revision=1, attendance=None)
        values.update(kw)
        return Doc(values)

    def confirm(self, user, decision='Approve', doc=None):
        s, f = self.m.service, self.frappe
        doc = doc or self.entry()
        # P159: the approval screen's default for a project manager's away check-in: the HR Head.
        f.roles = {'hr@x': {'HR Manager'}, 'hr2@x': {'HR Manager'}, 'sm@x': {'System Manager'},
                   'pm2@x': {'Field Attendance Approver'}}
        f.db.get_value = lambda doctype, name, field=None, **k: 'pm@x' if doctype == 'Employee' else None
        self.patch(s, 'require_user', lambda: user)
        self.patch(s, 'lock_entry_for_submission', lambda name: doc)
        self.patch(s, 'lock_employee', lambda e: None)
        self.patch(s, 'existing_attendance', lambda d: False)
        self.patch(s, 'hr_attendance', lambda d: d.update(state='Approved', attendance='ATT-1'))
        self.patch(s, 'save', lambda d: d)
        self.told = []
        self.patch(s, 'notify', lambda u, title, d=None: self.told.append((u, title)))
        from erpnext_drive_integrations.custom_hr import attendance_exception
        self.patch(attendance_exception, 'open_for', lambda d, u: 'EXC-9')
        return s.hr_confirm('FAE-9', decision), doc

    def test_the_hr_head_confirms_or_rejects_it(self):
        out, doc = self.confirm('hr@x')
        self.assertEqual((out['state'], doc.hr_confirmed_by, doc.hr_confirmed_at, doc.reviewed_by),
                         ('Approved', 'hr@x', NOW, 'hr@x'))
        self.assertEqual(self.told, [('pm@x', 'Your check-in away from the site was confirmed')])
        out, doc = self.confirm('hr2@x', 'Reject')
        self.assertEqual((out['state'], out['exception'], doc.hr_confirmed_by), ('Rejected', 'EXC-9', 'hr2@x'))
        self.assertEqual(self.code(lambda: self.confirm('sm@x')), 'not_allowed', 'the admin is no HR Head (P159)')

    def test_nobody_else_decides_it(self):
        self.assertEqual(self.code(lambda: self.confirm('pm2@x')), 'not_allowed', 'another project manager')
        self.frappe.roles = {'pm@x': {'HR User'}}
        self.assertEqual(self.code(lambda: self.confirm('pm@x', doc=self.entry())), 'not_allowed', 'not their own')
        self.assertEqual(self.code(lambda: self.confirm('hr@x', doc=self.entry(hr_confirmation_required=0))),
                         'not_for_hr')
        s = self.m.service
        self.assertIn("if doc.get('hr_confirmation_required'):", source('service', 'may_review'))  # P332: moved
        self.assertIn('may_review(doc,user)', source('service', 'review_entry'))
        self.assertIn("if doc.get('hr_confirmation_required'):", source('service', 'approve_without_review'))
        self.assertIn('hr_confirmation_required == 0', source('api', 'approvals'))
        self.assertTrue(hasattr(s, 'hr_confirmations'))

    def test_the_entry_fields_and_the_calls(self):
        entry = json.loads((HR / 'doctype/field_attendance_entry/field_attendance_entry.json').read_text(encoding='utf-8'))
        fields = {f['fieldname']: f for f in entry['fields']}
        for name, kind in (('outside_fence', 'Check'), ('hr_confirmation_required', 'Check'),
                           ('hr_confirmed_by', 'Link'), ('hr_confirmed_at', 'Datetime')):
            self.assertEqual((fields[name]['fieldtype'], fields[name]['read_only']), (kind, 1), name)
            self.assertIn(name, entry['field_order'])
        api = (HR / 'api.py').read_text(encoding='utf-8')
        self.assertIn("request_log.once('hr_confirm', request_id, lambda: service.hr_confirm(name, decision, remarks, "
                      "revision),", api)
        self.assertIn("@frappe.whitelist(methods=['GET'])\ndef hr_confirmations():", api)


# ---------- one person per role at a site ----------

class TeamMarkZones(More):
    """P215: a team mark (a supervisor's capture, the face queue, an offline team mark) uses the site's zones and its
    outside rule, as an own check-in. service.team_fenced runs for real; the site's zones are given."""
    # A plant at the site's centre and a tunnel portal about 5 km north, as a circle.
    ZONES = [{'points': [(17.0, 78.0), (17.0, 78.002), (17.002, 78.002), (17.002, 78.0)]},
             {'center': (17.045, 78.0), 'radius_m': 150.0}]

    def fenced(self, latitude, outside_zones):
        s = self.m.service
        self.patch(s, 'fence_args', lambda site: {'zones': self.ZONES, 'margin_m': 25})
        site = Row(name='SITE-1', latitude=17.001, longitude=78.001, radius_m=300, maximum_accuracy_m=200,
                   outside_zones=outside_zones)
        return s.team_fenced(dict(latitude=latitude, longitude=78.0, accuracy_m=10), site)

    def test_inside_a_far_zone_is_inside(self):
        for rule in ('review', 'refuse'):
            self.assertEqual(self.fenced(17.0451, rule), (17.0451, 78.0, 10.0, False), rule)

    def test_outside_every_zone_is_kept_for_review(self):
        self.assertEqual(self.fenced(17.02, 'review'), (17.02, 78.0, 10.0, True))

    def test_outside_every_zone_is_refused_under_refuse_and_at_a_site_saved_before(self):
        self.assertEqual(self.code(lambda: self.fenced(17.02, 'refuse')), 'outside_fence')
        self.assertEqual(self.code(lambda: self.fenced(17.02, None)), 'outside_fence', 'nothing loosens on migrate')

    def test_an_entry_outside_every_zone_is_never_approved_by_itself(self):
        s = self.m.service
        self.frappe.db.get_value = lambda *a, **k: 0  # a site that needs no approval
        self.patch(s, 'hand_needs_approval', lambda doc: False)
        self.patch(self.m.domain, 'skips_approval', lambda *a: True)
        made = []
        self.patch(s, 'lock_employee', lambda employee: None)
        self.patch(s, 'hr_attendance', lambda doc: made.append(doc['name']))
        self.patch(s, 'save', lambda doc: doc)
        entry = Doc(name='FAE-1', site='SITE-1', employee='EMP-1', captured_offline=0, revision=1)
        self.assertTrue(s.approve_without_review(Doc(entry)), 'the same entry inside a zone approves itself')
        self.assertFalse(s.approve_without_review(Doc(entry, outside_zones=1)))
        self.assertEqual(made, ['FAE-1'], 'no HR attendance for the one outside every zone')

    def test_a_queue_capture_outside_every_zone_carries_the_mark_to_its_entry(self):
        s, q = self.m.service, self.m.queue
        self.patch(q, 'photo_content', lambda doc: b'jpeg')  # P217 (S10, B2): the photo is no File any more
        entries, approved = {}, []

        def capture(data, actor=None, evidence=None):
            entry = Doc(name='FAE-1', site=data['site'], employee=data['employee'], revision=1)
            entry.set = entry.__setitem__  # Document.set
            s.copy_evidence(entry, evidence)  # the real copy capture makes for a queue capture
            entries[entry['name']] = entry
            return {'name': entry['name']}
        self.patch(s, 'capture', capture)
        self.patch(s, 'submit_entry', lambda name, actor=None: approved.append(s.approve_without_review(entries[name])))
        self.patch(s, 'hand_needs_approval', lambda doc: False)
        self.patch(self.m.domain, 'skips_approval', lambda *a: True)
        self.frappe.db.get_value = lambda *a, **k: 0
        capture_doc = Doc(name='CAP-1', site='SITE-1', shift='Day Shift', capture_id='c' * 20, captured_by='sup@x',
                          candidates='[]', latitude=17.02, longitude=78.0, accuracy_m=10, gps_captured_at=NOW,
                          captured_at=NOW, captured_offline=0, device_captured_at=None, clock_offset_s=0,
                          outside_zones=1)
        self.assertEqual(q._record(capture_doc, 'EMP-1', matched=True), 'FAE-1')
        self.assertEqual((entries['FAE-1']['outside_zones'], entries['FAE-1']['outside_fence']), (1, 1))
        self.assertEqual(approved, [False], 'submitted, and left for the approver')

    def test_every_team_mark_uses_it(self):
        self.assertIn('lat,lon,accuracy,away=team_fenced(data,site)', source('service', 'capture'))
        self.assertIn('copy_evidence(doc,evidence)', source('service', 'capture'))
        self.assertIn('service.team_fenced(payload, site)', source('face_queue', 'add'))
        sync = (HR / 'face_sync.py').read_text(encoding='utf-8')
        self.assertEqual(sync.count('service.team_fenced(item, site)'), 2, 'the sync and a removed member\'s capture')
        self.assertNotIn('domain.validate_location', sync + (HR / 'face_queue.py').read_text(encoding='utf-8'))
        self.assertIn('outside_zones', self.m.queue.EVIDENCE)
        meta = json.loads((HR / 'doctype/field_face_capture/field_face_capture.json').read_text(encoding='utf-8'))
        self.assertIn('outside_zones', meta['field_order'])


class OneRolePerSite(More):
    def test_a_project_manager_cannot_be_a_supervisor_or_engineer_of_the_site(self):
        d = self.m.domain
        rows = [Row(user='pm@x', team_role='Approver', enabled=1), Row(user='pm@x', team_role='Supervisor', enabled=1),
                Row(user='pe@x', team_role='Approver', enabled=1), Row(user='pe@x', team_role='Verifier', enabled=1),
                Row(user='ok@x', team_role='Approver', enabled=1), Row(user='ok@x', team_role='Staff', enabled=1),
                Row(user='off@x', team_role='Approver', enabled=1), Row(user='off@x', team_role='Supervisor', enabled=0)]
        self.assertEqual(d.project_managers_who_mark(rows), ['pe@x', 'pm@x'])
        guards = (HR / 'guards.py').read_text(encoding='utf-8')
        validate = guards.split('class FieldSiteBase(Document):')[1].split('def on_trash')[0]
        self.assertIn('if project_managers_who_mark(self.members):', validate)
        self.assertIn('frappe.throw(PM_ALSO_MARKS)', validate)
        self.assertEqual(d.PM_ALSO_MARKS, 'A project manager approves and does not mark attendance or do HR’s work: '
                                          'the same person cannot be the project manager and a supervisor, engineer '
                                          'or HR Exec of a site.')
        # P159: nor its HR Exec; an HR Exec may also be a supervisor (owner: they mark a few support employees).
        rows = [Row(user='ph@x', team_role='Approver', enabled=1), Row(user='ph@x', team_role='HR Exec', enabled=1),
                Row(user='hs@x', team_role='HR Exec', enabled=1), Row(user='hs@x', team_role='Supervisor', enabled=1)]
        self.assertEqual(d.project_managers_who_mark(rows), ['ph@x'])

    def test_the_read_only_list_of_sites_that_break_it(self):
        s, f = self.m.service, self.frappe
        f.get_all = lambda *a, **k: [Row(parent='S1', user='pm@x', team_role='Approver', enabled=1),
                                     Row(parent='S1', user='pm@x', team_role='Supervisor', enabled=1),
                                     Row(parent='S2', user='pm@x', team_role='Approver', enabled=1),
                                     Row(parent='S2', user='sup@x', team_role='Supervisor', enabled=1)]
        f.db.get_value = lambda doctype, name, field=None, **k: f'{name} name'
        f.db.set_value = lambda *a, **k: self.fail('read only')
        self.assertEqual(s.sites_with_project_managers_who_mark(), [{'site': 'S1', 'site_name': 'S1 name',
                                                                      'users': ['pm@x']}])


if __name__ == '__main__':
    unittest.main()
