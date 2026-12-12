"""custom-hr: the owner's decisions of 1 December 2026 on #218 (after the legal opinion).

- G1: a project manager at any site is one at every site: no team marking, no face registration, no face files on
  their phone, at any site, whatever other roles they hold.
- G4: marks a supervisor (or engineer) took offline before being removed from the site, or before becoming a project
  manager, are accepted, not refused: they wait in the project manager's face queue (`supervisor_removed`), with who
  made them, and nothing of them counts.
- Q5: a project manager's own check-out away from the site, or without a location, is accepted like their check-in:
  marked, and HR or the admin confirm it, also on a day already approved.

(Q1, no face switch, is tests/test_custom_hr_face_switch.py.) The services run for real with Frappe and the records
faked (the harness of test_custom_hr_face_rules.py); each test fails without the code it names. The live part runs on
the test site.
"""
import ast
import json
import sys
import unittest
from types import SimpleNamespace
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))  # the bench has a top-level `tests` package of its own, which wins over ours
from test_custom_hr_face_rules import Base, Doc, NOW, Refused, Row, rules  # noqa: E402

HR = ROOT / 'erpnext_drive_integrations' / 'custom_hr'


def source(module, name):
    text = (HR / f'{module}.py').read_text(encoding='utf-8')
    node = next(n for n in ast.walk(ast.parse(text)) if isinstance(n, ast.FunctionDef) and n.name == name)
    return ast.get_source_segment(text, node)


class More(Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from erpnext_drive_integrations.custom_hr import access, attendance_exception, face_phone, face_queue
        cls.m.access, cls.m.exception, cls.m.phone, cls.m.queue = access, attendance_exception, face_phone, face_queue

    def pm_at(self, *users):
        """These users are an enabled project manager (Approver member) of an enabled site."""
        a = self.m.access
        for user in users:
            self.frappe.roles.setdefault(user, set()).add(a.APPROVER)
        self.patch(a, 'member_site_ids', lambda user, role=None: ['SITE-2'] if user in users and role in (None, 'Approver') else [])


# ---------- G1: a project manager anywhere is one everywhere ----------

class ProjectManagerEverywhere(More):
    def test_the_rule(self):
        a = self.m.access
        self.pm_at('pm@x')
        self.assertTrue(a.project_manager_anywhere('pm@x'))
        self.assertFalse(a.project_manager_anywhere('sup@x'))
        self.assertFalse(a.project_manager_anywhere(None))
        self.assertEqual(self.code(lambda: a.refuse_project_manager('pm@x')), 'not_allowed')
        self.assertIsNone(self.code(lambda: a.refuse_project_manager('sup@x')))

    def test_the_rule_reads_real_memberships(self):
        body = source('access', 'project_manager_anywhere')
        self.assertIn("member_site_ids(user, 'Approver')", body)

    def test_no_team_mark_anywhere(self):
        s = self.m.service
        self.pm_at('pm@x')
        self.patch(s, 'require_user', lambda: 'pm@x')
        self.patch(s, 'require_site', lambda name, role=None: self.fail('refused before the site is read'))
        self.assertEqual(self.code(lambda: s.capture({'site': 'SITE-1', 'employee': 'EMP-1'})), 'not_allowed')
        # the face queue's record of a capture taken earlier, decided by the project manager, is not this rule's
        self.assertIn('if not evidence:refuse_project_manager(user)', source('service', 'capture'))

    def test_no_face_capture_identification_or_reregistration_request(self):
        q, fs, sync = self.m.queue, self.m.fs, self.m.sync
        self.pm_at('pm@x')
        self.patch(q, 'require_user', lambda: 'pm@x')
        self.patch(q, 'require_site', lambda name, role=None: self.fail('refused first'))
        self.assertEqual(self.code(lambda: q.add({'site': 'SITE-1'})), 'not_allowed')
        self.patch(fs, 'require_site', lambda name, role=None: self.fail('refused first'))
        self.assertEqual(self.code(lambda: fs.require_face_taker('SITE-1', 'pm@x')), 'not_allowed')
        self.patch(sync, 'require_user', lambda: 'pm@x')
        self.assertEqual(self.code(lambda: sync._request('EMP-1', 'the face no longer matches')), 'not_allowed')

    def test_no_face_registration_even_holding_hr_or_admin(self):
        fs, f = self.m.fs, self.frappe
        self.pm_at('pm@x', 'hrpm@x', 'smpm@x')
        f.roles['hrpm@x'].add('HR Manager')
        f.roles['smpm@x'].add('System Manager')
        f.db.get_value = lambda *a, **k: None  # the worker is nobody's own record
        for user in ('pm@x', 'hrpm@x', 'smpm@x'):
            self.assertEqual(self.code(lambda: fs.require_registrar('EMP-1', user)), 'not_allowed', user)
        f.roles['hr@x'] = {'HR Manager'}
        self.assertIsNone(self.code(lambda: fs.require_registrar('EMP-1', 'hr@x')), 'HR registers as before')

    def test_marks_are_final_only_for_a_hardware_verdict_no_phone_can_turn_around(self):
        # TM-W1 (10 December 2026): `marks_final` beside `phone_not_attested`, so the supervisor is told at once, only
        # for an unlocked or modified phone, no hardware key or a revoked key.
        p, f = self.m.phone, self.frappe
        final = lambda doc: (self.code(lambda: p.require_allowed(doc)), f.local.response.get('marks_final'))
        self.patch(p, 'stand_in_phone', lambda doc: False)

        def phone(code=None, **v):
            return SimpleNamespace(**dict(dict(state='Active', face_granted=1), **v),
                                   get=lambda k, d=None: code if k == 'attestation_code' else d)
        for code in sorted(p.FINAL_CODES):
            self.assertEqual(final(phone(code, state='Refused')), ('phone_not_attested', True), code)
        for code in ('not_yet_valid', 'expired', 'patch_level', 'untrusted_root', 'package_mismatch',
                     'signature_mismatch', 'challenge_mismatch', 'key_unsupported', None):
            self.assertEqual(final(phone(code, state='Refused')), ('phone_not_attested', None), code)
        self.assertEqual(final(phone(state='Revoked')), ('phone_revoked', None), 'HR can lift a removal')
        self.assertEqual(final(phone(face_granted=0)), ('face_part_not_granted', None), 'a role can come back')
        self.assertEqual(final(phone()), (None, None), 'an allowed phone is not refused')
        # register: the verdict's own code decides.
        from erpnext_drive_integrations.custom_hr import attestation
        self.pm_at('pm@x')
        for name, value in (('require_user', lambda: 'sup@x'), ('_device_id', lambda value: value),
                            ('needs_face_part', lambda user: True), ('revoked_for', lambda **k: False),
                            ('_chain', lambda chain: [b'leaf']), ('_take_challenge', lambda user, device: b'c'),
                            ('test_stand_in_for', lambda user: False), ('_attestation_config', lambda: {}),
                            ('current_revocations', lambda: set()), ('_phone', lambda user, device: None)):
            self.patch(p, name, value)
        for name, value in (('enqueue', lambda *a, **k: None),
                            ('get_doc', lambda values: Doc(dict(values, attested_at=None, modified=None, is_new=lambda: True)))):
            had = getattr(f, name, None)
            setattr(f, name, value)
            self.addCleanup(lambda name=name, had=had: setattr(f, name, had) if had else delattr(f, name))
        for code in ('device_unlocked', 'boot_state', 'root_of_trust_missing', 'security_level', 'revoked',
                     'not_yet_valid', 'expired', 'patch_level', 'untrusted_root', 'package_mismatch',
                     'signature_mismatch', 'challenge_mismatch'):
            verdict = SimpleNamespace(ok=False, code=code, security_level=None, verified_boot_state=None,
                                      device_locked=False, os_patch_level=None, package=None)
            self.patch(attestation, 'verify', lambda certificates, verdict=verdict, **k: verdict)
            self.assertEqual((self.code(lambda: p.register('DEV-1', [])), f.local.response.get('marks_final')),
                             ('phone_not_attested', True if code in p.FINAL_CODES else None), code)
        self.patch(p, 'needs_face_part', lambda user: False)
        self.assertEqual((self.code(lambda: p.register('DEV-1', [])), f.local.response.get('marks_final')),
                         ('face_part_not_granted', None))
        self.assertEqual((self.code(lambda: p.challenge('DEV-1')), f.local.response.get('marks_final')),
                         ('face_part_not_granted', None))

    def test_no_face_files(self):
        p = self.m.phone
        self.pm_at('both@x')
        self.frappe.roles['both@x'].update({'Field Supervisor', 'HR Manager'})
        self.patch(p, 'site_ids', lambda user, role=None: ['SITE-1'])
        self.assertFalse(p.needs_face_part('both@x'))

    def test_the_release_list_of_people_who_manage_and_mark(self):
        s, f = self.m.service, self.frappe
        rows = [Row(parent='A', user='pm@x', team_role='Approver', enabled=1),
                Row(parent='B', user='pm@x', team_role='Supervisor', enabled=1),
                Row(parent='B', user='sup@x', team_role='Supervisor', enabled=1),
                Row(parent='C', user='pm2@x', team_role='Approver', enabled=1),
                Row(parent='OFF', user='pm2@x', team_role='Verifier', enabled=1)]
        f.get_all = lambda doctype, **k: (rows if doctype == 'Field Site Member' else ['A', 'B', 'C'])
        self.assertEqual(s.project_managers_who_mark_anywhere(),
                         [{'user': 'pm@x', 'approver_at': ['A'], 'marks_at': ['B']}])


# ---------- G4: marks of someone removed since go to the project manager ----------

class RemovedSupervisor(More):
    def test_a_phone_whose_role_was_withdrawn(self):
        p = self.m.phone
        gone = Doc(state='Active', face_granted=0, revoked_reason=p.ROLE_GONE, revoked_at=NOW)
        self.assertTrue(p.role_withdrawn(gone))
        self.assertFalse(p.role_withdrawn(Doc(gone, state='Revoked')), 'a lost or stolen phone stays refused')
        self.assertFalse(p.role_withdrawn(Doc(gone, face_granted=1)))
        self.assertFalse(p.role_withdrawn(Doc(gone, revoked_reason='Google revoked the phone’s attestation key.')))
        self.assertIn('revoked_reason=ROLE_GONE', source('face_phone', 'contact'))

    def test_its_last_sync_brings_captures_and_no_attempts(self):
        sync, p = self.m.sync, self.m.phone
        body = source('face_sync', 'sync')
        self.assertIn('last_upload = face_phone.role_withdrawn(phone)', body)
        self.assertLess(body.index('if not last_upload:'), body.index('face_phone.require_allowed(phone)'))
        self.patch(sync.face_service, 'all_rules', lambda: rules())
        self.patch(p, 'answer_state', lambda doc, limits=None: {'phone_state': 'wipe'})
        self.patch(p, 'current_version', lambda: 7)
        out = sync._sync(Doc(name='PH-1'), 'gone@x', [], [{'attempt_id': 'a' * 20}], NOW, False, last_upload=True)
        self.assertEqual(out['attempts'], [{'attempt_id': 'a' * 20, 'result': 'refused', 'code': 'face_part_not_granted'}])

    def test_who_counts_as_removed_from_a_site(self):
        sync, f = self.m.sync, self.frappe
        phone = Doc(state='Active', face_granted=1)
        members = {'SITE-1': [Row(enabled=0, modified=NOW)], 'SITE-2': []}
        f.db.get_value = lambda doctype, name, field=None, **k: 1 if doctype == 'Field Site' else None
        f.get_all = lambda doctype, filters=None, **k: members.get(filters['parent'], []) if doctype == 'Field Site Member' else []
        f.get_doc = lambda doctype, name=None: Row(name=name)
        self.assertEqual(sync.removed_from('SITE-1', 'gone@x', phone).name, 'SITE-1', 'a switched-off row of theirs')
        self.assertIsNone(sync.removed_from('SITE-2', 'gone@x', phone), 'never a member, phone still marking')
        self.assertIsNone(sync.removed_from(None, 'gone@x', phone))
        gone = Doc(state='Active', face_granted=0, revoked_reason=self.m.phone.ROLE_GONE, revoked_at=NOW)
        f.db.exists = lambda doctype, filters=None, **k: doctype == 'Field Attendance Entry'
        self.assertEqual(sync.removed_from('SITE-2', 'gone@x', gone).name, 'SITE-2', 'row deleted, but marked here')
        f.db.exists = lambda *a, **k: False
        self.assertIsNone(sync.removed_from('SITE-2', 'gone@x', gone), 'never marked here')
        f.db.get_value = lambda *a, **k: 0
        self.assertIsNone(sync.removed_from('SITE-1', 'gone@x', phone), 'a site switched off')

    def test_the_removal_bounds_the_captures(self):
        sync, f = self.m.sync, self.frappe
        gone = Doc(state='Active', face_granted=0, revoked_reason=self.m.phone.ROLE_GONE, revoked_at=NOW)
        self.assertEqual(sync.removal_bound(Row(name='SITE-1'), 'gone@x', gone), NOW)
        f.get_all = lambda doctype, **k: [Row(modified=NOW - timedelta(hours=2)), Row(modified=NOW - timedelta(hours=5))]
        self.assertEqual(sync.removal_bound(Row(name='SITE-1'), 'gone@x', Doc(state='Active', face_granted=1)),
                         NOW - timedelta(hours=2))
        f.get_all = lambda doctype, **k: []
        self.assertIsNone(sync.removal_bound(Row(name='SITE-1'), 'gone@x', Doc(state='Active', face_granted=1)))

    def removed_capture(self, captured_at, bound=NOW, server=None):
        sync, s, fs, q = self.m.sync, self.m.service, self.m.fs, self.m.queue
        self.saved, self.told = [], []
        self.patch(s, 'decode_photo', lambda photo: b'jpeg')
        self.patch(fs, 'points_for', lambda *a: None)
        # P215: a team mark's place goes through domain.team_location (the site's zones and its outside rule).
        self.patch(s, 'fail_rule', lambda rule, *a, **k: (17, 78, 10, False) if rule.__name__ == 'team_location'
                   else rule(*a, **k))
        self.patch(fs, 'checked', lambda rule, *a: (captured_at, None, False) if rule.__name__ == 'offline_time' else None)
        self.patch(sync, 'removal_bound', lambda site, user, phone: bound)
        self.patch(s, 'shift_details', lambda site, shift, at=None: {'name': 'Day Shift', 'attendance_date': '2026-12-01'})
        self.patch(fs, 'live_step_passed', lambda site, step: 0)
        self.patch(q, '_save', lambda doc: self.saved.append(dict(doc)) or doc)
        self.patch(q, 'keep_photo', lambda doc, photo: None)
        self.patch(q, 'tell_approvers', lambda doc, user: self.told.append(user))
        self.patch(sync, '_server_view', lambda *a: (server or {'decision': 'match', 'employee': 'EMP-1', 'score': 0.7}, None))
        self.frappe.get_doc = lambda values, *a: Doc(values, name='FFC-9')
        claim = {'employee': 'EMP-1', 'recognised': 'EMP-1', 'how': 'recognised', 'score': 0.7, 'picked_score': None}
        site = Row(name='SITE-1', latitude=17, longitude=78, radius_m=100, maximum_accuracy_m=200)
        callbacks = []
        self.frappe.db.after_commit = SimpleNamespace(add=callbacks.append)  # what Frappe runs after the commit
        self.frappe.local.face_recheck_queued = None
        self.patch(sync, '_job_status', lambda job_id: None)
        out = sync._removed_capture({'photo': 'x', 'offline': True}, claim, 'c' * 20, 'gone@x',
                                    Doc(name='PH-1', synced_up_to=NOW - timedelta(days=1)), site, rules(), None)
        for callback in callbacks:
            callback()
        self.checking = (out, list(self.frappe.queued))
        if out.get('state') != 'Checking':
            return out
        # P158 6(b): the server's re-check runs in the background; run the job's decision as the worker would.
        self.frappe.queued.clear()
        doc = Doc(self.saved[-1], name='FFC-9')
        kept = {}
        for args in self.frappe.set_values:  # written with db.set_value, so the capture's history keeps no copy
            if args[0] == 'Field Face Capture' and isinstance(args[2], dict):
                kept.update(args[2])
        return sync._decide_removed(doc, json.loads(kept['phone_claim'])['claim'],
                                    server or {'decision': 'match', 'employee': 'EMP-1', 'score': 0.7})

    def test_a_capture_taken_before_the_removal_waits_for_the_project_manager(self):
        out = self.removed_capture(NOW - timedelta(hours=3))
        arrived, queued = self.checking
        self.assertEqual((arrived['state'], arrived['reason']), ('Checking', 'supervisor_removed'),
                         'P158 6(b): the sync answers at once; the re-check follows in the background')
        self.assertEqual([m for m, kw in queued], ['erpnext_drive_integrations.custom_hr.face_sync.drain_site'])
        last = self.saved[-1]
        self.assertEqual((last['state'], last['reason'], last['captured_by'], last['suggested_employee'], last['result']),
                         ('Needs review', 'supervisor_removed', 'gone@x', 'EMP-1', 'agrees'))
        self.assertIn('no longer marks attendance at this site', last['note'])
        self.assertEqual((out['state'], out['reason']), ('Needs review', 'supervisor_removed'))
        self.assertEqual(self.told, ['gone@x'], 'the site’s project managers are told')
        self.assertEqual(self.frappe.queued, [], 'nothing of it counts: no attempt, pick or hand mark')

    def test_one_taken_after_the_removal_is_refused(self):
        self.assertEqual(self.code(lambda: self.removed_capture(NOW - timedelta(hours=1), bound=NOW - timedelta(hours=2))),
                         'not_allowed')
        self.assertEqual(self.code(lambda: self.removed_capture(NOW - timedelta(hours=1), bound=None)), 'not_allowed')

    def test_capture_routes_a_removed_person_there(self):
        body = source('face_sync', '_capture')
        self.assertIn('site = removed_from(site_name, user, phone)', body)
        self.assertIn('return _removed_capture(', body)
        self.assertLess(body.index('removed_from('), body.index('require_site(site_name)'))
        self.assertIn('not last_upload and', body)

    def test_the_project_managers_decision_records_it_in_their_name_marked(self):
        record = source('face_queue', '_record')
        self.assertIn("evidence['removed_member'] = doc.get('reason') == 'supervisor_removed'", record)
        capture = source('service', 'capture')
        self.assertIn("removed=bool(evidence and evidence.get('removed_member'))", capture)
        self.assertIn('if not (supervisor_access or verifier_access or removed):', capture)
        self.assertIn('if not (can_capture_own_team or can_capture_subteam or removed or other_team):', capture)
        self.assertIn('doc.captured_by_removed=cint(removed)', capture)
        submit = source('service', 'submit_entry')
        self.assertIn("removed = bool(doc.get('captured_by_removed'))", submit)
        self.assertIn('if engineer_capture and not removed and not own_engineer_team:', submit)


# ---------- Q5: a project manager's check-out away from the site ----------

class OwnCheckOut(More):
    def check_out(self, approver, latitude=17.1, no_location=0, entry=None, poor_gps=0, outside_zones=None):
        s, f = self.m.service, self.frappe
        self.doc = entry or Doc(name='FAE-9', entry_type='Self', captured_by='pm@x', employee='EMP-PM', site='SITE-1',
                                check_out_time=None, attendance_status='Present', state='Approved',
                                check_in_time=NOW - timedelta(hours=8), revision=2, hr_confirmation_required=0,
                                hr_confirmed_by=None, hr_confirmed_at=None)
        self.patch(s, 'require_user', lambda: 'pm@x')
        self.patch(s, 'lock_entry_for_submission', lambda name: self.doc)  # the employee, then the entry
        f.get_doc = lambda *a, **k: Row(name='SITE-1', latitude=17, longitude=78, radius_m=500, maximum_accuracy_m=200,
                                        poor_gps_site=poor_gps, outside_zones=outside_zones)
        self.patch(s, 'has_membership', lambda site, user, role, user_role: approver)
        self.patch(s, 'moment', lambda data, with_gps=False: (NOW, NOW) if with_gps else NOW)
        self.patch(s, 'save', lambda doc: doc)
        self.patch(s, 'hr_confirmers', lambda site=None, skip=None: ['hr@x'])
        self.told = []
        self.patch(s, 'notify', lambda user, title, doc=None: self.told.append((user, title)))
        from erpnext_drive_integrations.custom_hr import attendance_exception
        self.counted = []  # owner, 2 December 2026: a check-out without a location counts towards the review
        self.patch(attendance_exception, 'no_location_check',
                   lambda doc, user, checkout=False: self.counted.append((doc['name'], checkout)))
        return s.self_checkout(dict(name='FAE-9', latitude=latitude, longitude=78, accuracy_m=10, no_location=no_location))

    def test_away_from_the_site_it_is_accepted_and_waits_for_hr(self):
        out = self.check_out(approver=True)
        self.assertEqual((out['outside_fence'], out['hr_confirmation_required']), (True, True))
        self.assertEqual((self.doc.checkout_outside_fence, self.doc.hr_confirmation_required, self.doc.state),
                         (1, 1, 'Approved'))
        self.assertIn('outside the fence', self.doc.checkout_method)
        self.assertEqual(self.told, [('hr@x', 'A project manager’s check-out away from the site needs HR’s confirmation')])

    def test_without_a_location_too_and_a_confirmed_check_in_waits_again(self):
        entry = Doc(name='FAE-9', entry_type='Self', captured_by='pm@x', employee='EMP-PM', site='SITE-1',
                    check_out_time=None, attendance_status='Present', state='Approved', revision=3,
                    check_in_time=NOW - timedelta(hours=8), hr_confirmation_required=1, hr_confirmed_by='hr@x',
                    hr_confirmed_at=NOW - timedelta(hours=7))
        self.assertEqual(self.code(lambda: self.check_out(approver=True, latitude=None, no_location=1, entry=entry)),
                         'location_needed', 'owner, 2 December 2026: without a location only at a "Poor GPS site"')
        self.assertIsNone(entry.check_out_time, 'nothing was kept')
        out = self.check_out(approver=True, latitude=None, no_location=1, entry=entry, poor_gps=1)
        self.assertEqual(out['hr_confirmation_required'], True)
        self.assertEqual(self.counted, [('FAE-9', True)], "a project manager's check-out counts too")
        self.assertEqual((entry.hr_confirmed_by, entry.hr_confirmed_at), (None, None), 'the check-out waits for HR')
        self.assertEqual(self.told, [('hr@x', 'A project manager’s check-out without a location needs HR’s confirmation')])

    def test_inside_the_fence_as_today_and_everyone_else_keeps_the_fence(self):
        out = self.check_out(approver=True, latitude=17)
        self.assertEqual((out['outside_fence'], out['hr_confirmation_required']), (False, False))
        self.assertEqual(self.told, [])
        self.assertEqual(self.code(lambda: self.check_out(approver=False)), 'outside_fence')

    def test_zones_at_the_check_out(self):
        # P215: a tunnel portal about 5 km away is one of the site's approved zones.
        portal = [{'points': [(17.0, 78.0), (17.0, 78.002), (17.002, 78.002), (17.002, 78.0)]},
                  {'center': (17.045, 78.0), 'radius_m': 150.0}]
        self.patch(self.m.service, 'fence_args', lambda site: {'zones': portal, 'margin_m': 25})
        out = self.check_out(approver=True, latitude=17.045)
        self.assertEqual((out['outside_fence'], out['hr_confirmation_required']), (False, False),
                         'a project manager in a far zone is at the site')
        self.assertIsNotNone(self.check_out(approver=False, latitude=17.045)['check_out_time'])
        self.assertEqual(self.code(lambda: self.check_out(approver=False, latitude=17.02, outside_zones='review')),
                         'outside_fence', 'a check-out outside every zone is refused, also at a review site')

    def confirm(self, user, decision='Approve', doc=None):
        s, f = self.m.service, self.frappe
        # P159: the approval screen's default for a project manager's away check-in or check-out: the HR Head.
        f.roles = {'hr@x': {'HR Manager'}, 'hr2@x': {'HR Manager'}, 'sm@x': {'System Manager'}}
        f.db.get_value = lambda doctype, name, field=None, **k: 'pm@x' if doctype == 'Employee' else None
        self.patch(s, 'require_user', lambda: user)
        self.patch(s, 'lock_entry_for_submission', lambda name: doc)
        self.patch(s, 'hr_attendance', lambda d: self.fail('the HR attendance stands'))
        self.patch(s, 'save', lambda d: d)
        self.told = []
        self.patch(s, 'notify', lambda u, title, d=None: self.told.append((u, title)))
        self.patch(self.m.exception, 'open_for', lambda d, u: 'EXC-9')
        return s.hr_confirm('FAE-9', decision)

    def approved_day(self):
        return Doc(name='FAE-9', employee='EMP-PM', site='SITE-1', state='Approved', captured_by='pm@x',
                   hr_confirmation_required=1, hr_confirmed_at=None, revision=4, attendance='ATT-1')

    def test_hr_confirms_the_check_out_of_an_approved_day(self):
        doc = self.approved_day()
        out = self.confirm('hr@x', doc=doc)
        self.assertEqual((out['state'], out['checkout_confirmed'], doc.hr_confirmed_by, doc.hr_confirmed_at),
                         ('Approved', True, 'hr@x', NOW))
        self.assertEqual(self.told, [('pm@x', 'Your check-out away from the site was confirmed')])
        again = self.confirm('hr@x', doc=doc)
        self.assertEqual(again['state'], 'Approved', 'a repeat answers the same')

    def test_a_rejected_check_out_keeps_the_day_and_opens_an_exception(self):
        doc = self.approved_day()
        self.assertEqual(self.code(lambda: self.confirm('sm@x', 'Reject', doc=self.approved_day())), 'not_allowed',
                         'the admin is no HR Head (P159)')
        out = self.confirm('hr2@x', 'Reject', doc=doc)
        self.assertEqual((out['state'], out['exception'], out['checkout_confirmed'], doc.attendance),
                         ('Approved', 'EXC-9', False, 'ATT-1'))
        self.assertEqual(self.told, [('pm@x', 'Your check-out away from the site was not accepted: HR puts the day right')])

    def test_the_rule_and_the_list(self):
        d = self.m.domain
        d.may_hr_confirm('hr@x', True, True, 'Approved', 'pm@x', 'pm@x', checkout_only=True)
        with self.assertRaises(d.RuleError):
            d.may_hr_confirm('hr@x', True, True, 'Approved', 'pm@x', 'pm@x')
        s, f = self.m.service, self.frappe
        f.roles = {'hr@x': {'HR Manager'}}
        self.patch(s, 'require_user', lambda: 'hr@x')
        calls = []

        def get_all(doctype, filters=None, **k):
            calls.append(filters)
            return [Row(name='FAE-1', state=filters['state'], captured_by='pm@x', employee='EMP-PM',
                        check_in_time=str(NOW - timedelta(hours=1 if filters['state'] == 'Approved' else 2)))]
        f.get_all = get_all
        rows = s.hr_confirmations()
        self.assertEqual([(r.state, r.checkout_only) for r in rows], [('Submitted', False), ('Approved', True)])
        self.assertEqual(calls[1], {'hr_confirmation_required': 1, 'state': 'Approved', 'hr_confirmed_at': ['is', 'not set']})

    def test_the_entry_fields(self):
        entry = json.loads((HR / 'doctype/field_attendance_entry/field_attendance_entry.json').read_text(encoding='utf-8'))
        fields = {f['fieldname']: f for f in entry['fields']}
        for name in ('checkout_outside_fence', 'captured_by_removed'):
            self.assertEqual((fields[name]['fieldtype'], fields[name]['read_only']), ('Check', 1), name)
            self.assertIn(name, entry['field_order'])
        self.assertIn("fields+=['checkout_outside_fence','captured_by_removed']", source('api', 'entry'))


if __name__ == '__main__':
    unittest.main()
