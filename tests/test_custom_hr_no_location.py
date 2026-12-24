"""custom-hr: one's own check-in without a location, and the smaller server points of 2 December 2026 (the owner's
"go, all as recommended" on the developer's list on #225).

- 1.10: without a location only at a site the admin marked "Poor GPS site" (default off); anywhere else refused with
  `location_needed`, for the check-in, the check-out and a correction, a project manager included.
- 1.11: there, a check-in without a location always needs the selfie, checked against the person's own registered
  face with the live check, whatever "Face check at own check-in" says.
- 1.12: own check-ins without a location in a rolling 7 days open a no-location review (an attendance exception) at
  the admin's limit, for the approver the approval screen names, at most once per person in 7 days.
- 3.5: `captured_by_name`, a full name and never a user ID or mail address.
- 4.5: a day waiting for HR's confirmation waits in the Inbox as `hr_confirm`, once, and is closed when HR decides.
- 4.6: `self_check_out` says `hr_confirmation_required` only when the check-out itself waits.
- 5.9: who may ask for a re-registration.

The services run for real with Frappe and the records faked (the harness of test_custom_hr_face_rules.py); each test
fails without the code it names. The live part runs on the test site.
"""
import ast
import json
import sys
import types
import unittest
from unittest import mock
from datetime import datetime, timedelta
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


def doctype(name):
    return json.loads((HR / f'doctype/{name}/{name}.json').read_text(encoding='utf-8'))


class More(Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from erpnext_drive_integrations.custom_hr import (approval_rules, attendance_exception, exception_rules,
                                                          face_service, teams)
        cls.m.exception, cls.m.rules, cls.m.approval, cls.m.teams = (attendance_exception, exception_rules,
                                                                     approval_rules, teams)
        cls.m.face_service = face_service


# ---------- 1.10 and 1.11: the rule and the site setting ----------

class Rule(More):
    def test_only_at_a_poor_gps_site_and_then_with_the_face_check(self):
        rule = self.m.domain.no_location_rule
        self.assertFalse(rule(False, False), 'with a location: nothing changes')
        self.assertFalse(rule(False, True))
        self.assertTrue(rule(True, True), 'at a poor GPS site: the selfie with the face check')
        self.assertEqual(self.code(lambda: rule(True, False)), 'location_needed')

    def test_the_site_setting_is_off_by_default_and_only_the_admin_sets_it(self):
        site = doctype('field_site')
        field = next(f for f in site['fields'] if f['fieldname'] == 'poor_gps_site')
        self.assertEqual((field['fieldtype'], field['default'], field['label']), ('Check', '0', 'Poor GPS site'))
        self.assertIn('poor_gps_site', site['field_order'])
        self.assertEqual(site['track_changes'], 1, 'every change is logged')
        self.assertEqual([p['role'] for p in site['permissions'] if p.get('write')], ['System Manager'])
        # Needs 10 on #225: the admin is checked on both paths (the key phone's in admin_phone.site_change) before the
        # site is written (_save_site).
        save_site = source('api', 'save_site')
        self.assertLess(save_site.index('admin_phone.site_change('), save_site.index('_save_site(payload)'))
        self.assertLess(save_site.index('require_manager()'), save_site.rindex('_save_site(payload)'))
        # Opus review of #362: the site is written in admin_phone.write_site (the phone's and the computer's path).
        self.assertIn('admin_phone.write_site(', source('api', '_save_site'))
        self.assertIn("if 'poor_gps_site' in p:", source('admin_phone', 'write_site'), 'a client that does not know it leaves it alone')

    def test_bootstrap_tells_the_app(self):
        boot = source('api', 'bootstrap')
        self.assertIn("no_location_allowed=bool(doc.get('poor_gps_site'))", boot)
        self.assertIn("no_location_face_required=bool(doc.get('poor_gps_site'))", boot)

    def test_every_own_path_checks_it_before_anything_is_kept(self):
        for name, before in (('self_capture', 'frappe.get_doc(dict('), ('self_correct', 'doc.add_comment('),
                             ('self_checkout', 'doc.check_out_time=')):
            body = source('service', name)
            self.assertIn('domain.no_location_rule', body, name)
            self.assertLess(body.index('domain.no_location_rule'), body.index(before), name)
        # P172: every own check-in's selfie is checked against the person's own face (no site switch).
        self.assertIn("photo,proof,own_score=own_photo_proof(data,employee)", source('service', 'self_capture'))
        self.assertIn("own_score=face_service.check_own_face(employee,photo)", source('service', 'own_photo_proof'))
        self.assertIn('doc=lock_entry_for_submission(', source('service', 'self_checkout'),
                      'the employee before the entry, as every other writer')
        correct = source('service', 'self_correct')
        self.assertIn('doc.face_score=face_service.check_own_face(doc.employee,photo)', correct)
        self.assertIn('attendance_exception.no_location_check(doc,user)', correct)


class OwnCheckIn(More):
    """The own check-in of someone who is not the site's project manager, run for real."""

    def check_in(self, no_location=1, poor_gps=0, photo=None, optional=1, latitude=None, face=None):
        s, f = self.m.service, self.frappe
        self.patch(s, 'require_user', lambda: 'emp@x')
        f.db.get_value = lambda doctype, filters, field=None, **k: 'EMP-1' if doctype == 'Employee' else None
        f.db.exists = lambda doctype, filters=None, **k: False
        self.patch(s, 'self_sites', lambda user: ['SITE-1'])
        f.get_doc = lambda *a, **k: (Doc(a[0]) if a and isinstance(a[0], dict) else
                                     Row(name='SITE-1', company='C', project='P', latitude=17, longitude=78,
                                         radius_m=500, maximum_accuracy_m=200, self_photo_optional=optional,
                                         poor_gps_site=poor_gps))
        self.patch(s, 'lock_employee', lambda e: Row(name=e, company='C', employee_name='Emp'))
        self.patch(s, 'moment', lambda data, with_gps=False, made=None, window_s=None: (NOW, NOW) if with_gps else NOW)
        self.patch(s, 'shift_details', lambda site, shift, at=None: {'name': 'Day Shift', 'attendance_date': '2026-12-02'})
        self.patch(s, 'shift_now', lambda site, at=None: 'Day Shift')
        self.patch(s, 'mark_offline', lambda doc, data: None)
        self.saved, self.face_checked, self.reviews, self.auto = [], [], [], []
        self.patch(s, 'save', lambda doc: doc.__setitem__('name', 'FAE-1') or self.saved.append(dict(doc)) or doc)
        self.patch(s, 'has_membership', lambda site, user, role, user_role: False)
        self.patch(s, 'approve_without_review', lambda doc, own=False: self.auto.append(doc['location_missing']) or False)
        self.patch(s, 'notify_approvers', lambda *a, **k: None)
        self.patch(s, 'decode_photo', lambda data: '')  # nothing to store in this fake
        fs = self.m.face_service
        self.patch(fs, 'check_own_face', face or (lambda employee, jpeg: self.face_checked.append(employee) or 0.9))
        self.patch(self.m.exception, 'no_location_check', lambda doc, user: self.reviews.append((doc['employee'], user)))
        return s.self_capture(dict(site='SITE-1', request_id='r' * 20, photo=photo, latitude=latitude, longitude=78,
                                   accuracy_m=10, no_location=no_location, gps_captured_at=str(NOW)))

    def test_out_2_the_check_in_passes_its_cue_window_to_both_times(self):
        s = self.m.service
        seen, patch = [], self.patch
        self.patch(s, '_cue_window', lambda data: 17)

        def recorded(module, name, value):
            patch(module, name, (lambda data, with_gps=False, made=None, window_s=None:
                                 seen.append(window_s) or ((NOW, NOW) if with_gps else NOW)) if name == 'moment' else value)
        self.patch = recorded
        try:
            self.code(lambda: self.check_in(no_location=0, latitude=17, photo='data:image/jpeg;base64,AA'))
        finally:
            self.patch = patch
        self.assertEqual(seen, [17, 17], 'the shift time and the capture time both keep the phone time in the window')

    def test_out_2_the_cue_window_is_never_before_the_cue_and_none_without_one(self):
        import time
        s = self.m.service
        from erpnext_drive_integrations.custom_hr import presence
        self.patch(presence, 'applies', lambda: True)
        self.patch(presence, 'setting', lambda key: 30)
        self.frappe.session.user = 'emp@x'
        self.frappe.cached['p172:cue:' + 'c' * 20] = {'user': 'emp@x', 'cue': 'x', 'at': int(time.time()) - 10}
        self.frappe.cached['p172:cue:' + 'o' * 20] = {'user': 'other@x', 'cue': 'x', 'at': int(time.time()) - 10}
        self.frappe.cached['p172:cue:' + 'e' * 20] = {'user': 'emp@x', 'cue': 'x', 'at': int(time.time()) - 300}
        self.assertIn(s._cue_window({'cue_id': 'c' * 20}), (10, 11), 'since the cue was given, not the whole 30 s')
        self.assertEqual(s._cue_window({'cue_id': 'e' * 20}), 30, 'at most check_in_cue_seconds')
        self.assertIn('p172:cue:' + 'c' * 20, self.frappe.cached, 'only read: check_in_proof takes it once')
        for data in ({'cue_id': 'o' * 20}, {'cue_id': 'n' * 20}, {'cue_id': None}, {'cue_id': 'c' * 20, 'offline': 1}):
            self.assertIsNone(s._cue_window(data), data)
        self.patch(presence, 'applies', lambda: False)
        self.assertIsNone(s._cue_window({'cue_id': 'c' * 20}), 'no key-phone rules: no cue, no phone time')
        # The phone's time, or a changed clock_offset_s (it is not signed), never goes before the cue.
        now = datetime(2026, 12, 10, 9, 0, 30)
        window = 10
        cue = now - timedelta(seconds=window)
        for device, offset in ((cue - timedelta(minutes=3), 0), (now, -86400), (now, -10 ** 9), (cue, -1)):
            self.assertGreaterEqual(self.m.domain.kept_online_time(now, device, offset, window), cue, (device, offset))

    def test_out_2_the_phones_own_time_as_sent(self):
        s = self.m.service
        from erpnext_drive_integrations.custom_hr import late_save
        self.patch(late_save, '_zone', lambda: 'Asia/Kolkata')
        device, offset = s._online_device_time({'device_captured_at': '2026-12-10T03:30:00Z', 'clock_offset_s': '4'})
        self.assertEqual((device, offset), (datetime(2026, 12, 10, 9, 0), 4.0), 'a zoned time on the site clock')
        self.assertEqual(s._online_device_time({'device_captured_at': 'soon', 'clock_offset_s': 'x'}), (None, 0))
        for bad in ('inf', '-inf', 'nan', float('inf'), float('nan')):
            self.assertEqual(s._online_device_time({'clock_offset_s': bad}), (None, 0), bad)
        self.assertEqual(s._online_device_time({}), (None, 0))

    def test_without_a_location_at_any_other_site_it_is_refused_and_nothing_kept(self):
        self.assertEqual(self.code(lambda: self.check_in()), 'location_needed')
        self.assertEqual((self.saved, self.face_checked, self.reviews), ([], [], []))

    def test_at_a_poor_gps_site_the_selfie_is_needed_whatever_the_site_says(self):
        self.assertEqual(self.code(lambda: self.check_in(poor_gps=1, optional=1)), 'photo_needed',
                         '"own check-in without a selfie" does not cover a check-in without a location')
        self.assertEqual(self.saved, [])

    def test_at_a_poor_gps_site_the_selfie_is_checked_by_face_and_counted(self):
        out = self.check_in(poor_gps=1, photo='data:image/jpeg;base64,AA')
        self.assertTrue(out['location_missing'])
        self.assertEqual(self.face_checked, ['EMP-1'], 'checked against their own face, though the site does not ask')
        self.assertEqual(self.saved[0]['face_score'], 0.9)
        self.assertEqual(self.auto, [1], 'it goes to an approver (approve_without_review never approves it)')
        self.assertEqual(self.reviews, [('EMP-1', 'emp@x')], 'counted for the no-location review')

    def test_a_face_that_does_not_match_stops_it(self):
        def refuse(employee, jpeg):
            self.m.service.stop('no match', 'own_face_not_matched')
        self.assertEqual(self.code(lambda: self.check_in(poor_gps=1, photo='data:image/jpeg;base64,AA', face=refuse)),
                         'own_face_not_matched')
        self.assertEqual((self.saved, self.reviews), ([], []))

    def test_with_a_location_nothing_is_counted(self):
        out = self.check_in(no_location=0, latitude=17, photo='data:image/jpeg;base64,AA')
        self.assertFalse(out['location_missing'])
        # P172: the selfie is checked at every site now; nothing is counted for the no-location review
        self.assertEqual((self.face_checked, self.reviews), (['EMP-1'], []))
        self.assertEqual(self.code(lambda: self.check_in(no_location=0, latitude=17)), 'photo_needed',
                         'P172: a selfie, always')


class DrawnZoneByCheckIn(More):
    """P298 (Opus review of fd78b039): an own check-in confirms a zone drawn on the map only online, with the server's
    cue and a passed face match, never with a made-up location, and a failed confirmation is undone alone without
    stopping the check-in. self_capture runs for real; only site_zones.confirm_by_check_in is recorded."""
    check_in = OwnCheckIn.check_in

    def run_check_in(self, proof=None, confirm=None, **extra):
        s, f = self.m.service, self.frappe
        from erpnext_drive_integrations.custom_hr import site_zones
        self.confirmed, self.points = [], []
        self.patch(site_zones, 'confirm_by_check_in', confirm or (lambda *a: self.confirmed.append(a)))
        self.patch(f.db, 'savepoint', lambda name: self.points.append(('savepoint', name)))
        self.patch(f.db, 'rollback', lambda save_point=None: self.points.append(('rollback', save_point)))
        self.patch(f, 'log_error', lambda **k: self.points.append(('logged', k.get('title'))))
        if proof is not None:
            self.patch(s, 'own_photo_proof', lambda data, employee: (None, proof, 0.9))
        real = s.self_capture
        self.patch(s, 'self_capture', lambda data: real({**data, **extra}))
        return self.check_in(no_location=0, latitude=17, photo='data:image/jpeg;base64,AA')

    def test_an_online_check_in_with_a_passed_face_match_confirms(self):
        self.assertTrue(self.run_check_in())
        self.assertEqual(self.confirmed, [('SITE-1', 'emp@x', 17, 78, 10, 'FAE-1')], 'with the check-in\'s own name')

    def test_an_offline_check_in_never_confirms(self):
        self.code(lambda: self.run_check_in(offline=1))
        self.assertEqual(self.confirmed, [])
        self.code(lambda: self.run_check_in(proof={'cue_offline': 1, 'own_face_problem': None}))
        self.assertEqual(self.confirmed, [], 'the app\'s own cue (taken without signal)')

    def test_a_face_still_to_be_matched_never_confirms(self):
        self.code(lambda: self.run_check_in(proof={'cue_offline': 0, 'own_face_problem': 'own_face_not_matched'}))
        self.assertEqual(self.confirmed, [])

    def test_a_made_up_location_is_refused_and_confirms_nothing(self):
        self.patch(self.m.service, 'made_up_location', lambda *a: (_ for _ in ()).throw(Refused('made-up')))
        with self.assertRaises(Refused):
            self.run_check_in(mock_location=1)
        self.assertEqual(self.confirmed, [])

    def test_a_failed_confirmation_is_rolled_back_alone_and_the_check_in_stands(self):
        def fails(*a):
            raise RuntimeError('confirmation failed')
        self.assertTrue(self.run_check_in(confirm=fails))
        self.assertEqual(self.points, [('savepoint', 'drawn_zone_confirm'), ('rollback', 'drawn_zone_confirm'),
                                       ('logged', 'Drawn zone not confirmed by the check-in')])
        self.assertEqual(len(self.saved), 1, 'the check-in is kept')


class OwnCheckOut(More):
    def check_out(self, no_location=1, poor_gps=0, approver=False, entry=None, latitude=None):
        s, f = self.m.service, self.frappe
        self.doc = entry or Doc(name='FAE-1', entry_type='Self', captured_by='emp@x', employee='EMP-1', site='SITE-1',
                                check_out_time=None, attendance_status='Present', state='Submitted',
                                check_in_time=NOW - timedelta(hours=8), revision=1, hr_confirmation_required=0)
        self.patch(s, 'require_user', lambda: self.doc['captured_by'])
        self.patch(s, 'lock_entry_for_submission', lambda name: self.doc)
        f.get_doc = lambda *a, **k: Row(name='SITE-1', latitude=17, longitude=78, radius_m=500, maximum_accuracy_m=200,
                                        poor_gps_site=poor_gps)
        self.patch(s, 'has_membership', lambda site, user, role, user_role: approver)
        self.patch(s, 'moment', lambda data, with_gps=False, made=None, window_s=None: (NOW, NOW) if with_gps else NOW)
        self.patch(s, 'save', lambda doc: doc)
        self.patch(s, 'hr_confirmers', lambda site=None, skip=None: ['hr@x'])
        self.told = []
        self.patch(s, 'notify', lambda user, title, doc=None: self.told.append((user, title)))
        return s.self_checkout(dict(name='FAE-1', latitude=latitude, longitude=78, accuracy_m=10,
                                    no_location=no_location))

    def test_without_a_location_only_at_a_poor_gps_site(self):
        self.assertEqual(self.code(lambda: self.check_out()), 'location_needed')
        self.assertIsNone(self.doc.check_out_time, 'nothing was kept')
        counted = []
        self.patch(self.m.exception, 'no_location_check',
                   lambda doc, user, checkout=False: counted.append((doc['name'], checkout)))
        out = self.check_out(poor_gps=1)
        self.assertIn('no location', out['checkout_method'])
        self.assertEqual(counted, [('FAE-1', True)], 'counted towards the 7-day review, with no selfie')
        counted.clear()
        self.check_out(no_location=0, poor_gps=1, latitude=17)
        self.assertEqual(counted, [], 'with a place nothing is counted')

    def test_4_6_hr_only_when_the_check_out_itself_waits(self):
        # A project manager's check-in away from the site, already confirmed by HR; the check-out is inside the fence.
        confirmed = Doc(name='FAE-2', entry_type='Self', captured_by='pm@x', employee='EMP-PM', site='SITE-1',
                        check_out_time=None, attendance_status='Present', state='Approved', revision=3,
                        check_in_time=NOW - timedelta(hours=8), hr_confirmation_required=1, hr_confirmed_by='hr@x',
                        hr_confirmed_at=NOW - timedelta(hours=7))
        out = self.check_out(no_location=0, approver=True, entry=confirmed, latitude=17)
        self.assertEqual((out['hr_confirmation_required'], out['outside_fence']), (False, False))
        self.assertEqual(self.told, [], 'nothing waits')
        self.assertEqual(confirmed.hr_confirmed_by, 'hr@x', 'the confirmation stands')
        away = Doc(confirmed, name='FAE-3', check_out_time=None)
        out = self.check_out(no_location=0, approver=True, entry=away, latitude=17.1)
        self.assertEqual(out['hr_confirmation_required'], True, 'the check-out away from the site waits')


# ---------- 1.12: the no-location review ----------

class Review(More):
    def test_the_setting_default_range_and_check_on_save(self):
        r = self.m.rules
        self.assertEqual(r.settings({})['no_location_review_count'], 3)
        self.assertEqual((r.no_location_review_count(1), r.no_location_review_count('7')), (1, 7))
        for bad in (0, 8, 2.5, True, 'x', float('nan')):
            with self.assertRaises(self.m.domain.RuleError, msg=repr(bad)) as caught:
                r.no_location_review_count(bad)
            self.assertEqual(caught.exception.code, 'no_location_review_count_range')
        settings = doctype('field_attendance_exception_settings')
        field = next(f for f in settings['fields'] if f['fieldname'] == 'no_location_review_count')
        self.assertEqual((field['fieldtype'], int(field['default'])), ('Int', r.NO_LOCATION_DEFAULT))
        self.assertEqual((settings['issingle'], settings['track_changes']), (1, 1), 'changes are logged')
        self.assertEqual([p['role'] for p in settings['permissions'] if p.get('write')], ['System Manager'])

    def test_due_from_the_limit_and_the_values_checked(self):
        r = self.m.rules
        self.assertEqual([r.no_location_review_due(n, 3) for n in (1, 2, 3, 4)], [False, False, True, True])
        values = r.no_location_review('emp@x', 'EMP-1', 'SITE-1', 3, NOW - timedelta(days=7), NOW)
        self.assertEqual((values['captured_by'], values['no_location_check_ins']), ('emp@x', 3))
        for bad in (('', 'EMP-1', 'S', 3), ('u', 'EMP-1', 'S', 0), ('u', 'EMP-1', 'S', -1)):
            with self.assertRaises(self.m.domain.RuleError):
                r.no_location_review(*bad, NOW - timedelta(days=7), NOW)

    def test_reviewed_by_whom_the_approval_screen_names_never_the_person(self):
        r, a = self.m.rules, self.m.approval
        self.assertEqual(a.DEFAULTS['no_location_review'], a.EITHER)
        self.assertEqual(r.SCREEN_ITEM[r.NO_LOCATION_REVIEW], 'no_location_review')
        self.assertTrue(r.may_review('hr@x', r.NO_LOCATION_REVIEW, False, True))
        self.assertFalse(r.may_review('pm@x', r.NO_LOCATION_REVIEW, True, False), 'not named on the screen')
        self.assertFalse(r.may_review('pm@x', r.NO_LOCATION_REVIEW, True, True, 'pm@x'), 'their own check-ins')
        screen = doctype('field_approval_settings')
        field = next(f for f in screen['fields'] if f['fieldname'] == 'no_location_review_approver')
        self.assertEqual((field['options'], field['default'], field['reqd']), ('Project manager\nHR Head\nEither',
                                                                             'Either', 1))
        for title in (r.opened_title(r.NO_LOCATION_REVIEW), r.alert_title(r.NO_LOCATION_REVIEW),
                      r.no_location_detail({'no_location_check_ins': 3}, 'FAX-1')):
            self.assertNotIn('emp@x', title)

    def run_check(self, days, existing=None, limit=None, entry=None, checkout=False):
        """`days`: the names the locking count query finds (own entries with a check-in or check-out without a
        location in the window)."""
        x, f = self.m.exception, self.frappe
        self.queries = []

        def sql(query, values=None, **k):
            self.queries.append((' '.join(query.split()), values))
            if 'tabField Attendance Entry' in query:
                return [(name,) for name in days]
            if 'tabField Attendance Exception' in query:
                return [(existing,)] if existing else []
            return [('EMP-1',)]
        f.db.sql = sql
        f.db.get_value = lambda doctype, filters=None, field=None, **k: 'P'
        self.patch(x, '_stored', lambda: {'no_location_review_count': limit} if limit else {})
        inserted = []
        self.patch(x, '_insert', lambda values: inserted.append(values) or 'FAX-9')
        entry = entry or Row(name='FAE-3', employee='EMP-1', employee_name='Emp', site='SITE-1', project='P',
                             entry_type='Self', location_missing=1)
        return x.no_location_check(entry, 'emp@x', checkout=checkout), inserted

    def test_opened_at_the_limit_over_a_rolling_week(self):
        name, inserted = self.run_check(['FAE-1', 'FAE-3'])
        self.assertEqual((name, inserted), (None, []), 'under the default of 3')
        name, inserted = self.run_check(['FAE-1', 'FAE-2'])
        self.assertEqual(name, 'FAX-9', 'this entry counts though the read did not return it yet')
        lock, (count_query, params), _ = self.queries
        self.assertEqual(lock, ('SELECT name FROM `tabEmployee` WHERE name=%s FOR UPDATE', ('EMP-1',)),
                         'counted under the employee lock')
        self.assertIn("entry_type='Self'", count_query)
        self.assertIn('(location_missing=1 AND check_in_time>=%(since)s) OR (checkout_method LIKE %(out)s', count_query)
        self.assertTrue(count_query.endswith('FOR UPDATE'), 'a locking read sees what was committed meanwhile')
        self.assertEqual(params, {'employee': 'EMP-1', 'since': NOW - timedelta(days=7), 'out': '%, no location%'})
        values = inserted[0]
        self.assertEqual((values['kind'], values['employee'], values['captured_by'], values['no_location_check_ins']),
                         ('No-location review', 'EMP-1', 'emp@x', 3))
        self.assertEqual(self.run_check([], limit=1)[0], 'FAX-9', "the admin's limit")

    def test_check_outs_count_too_and_a_day_counts_once(self):
        # Owner, 2 December 2026: a check-out without a location counts towards the review, with no selfie; a day
        # without a location at both ends is one day, so the default of 3 keeps meaning days a week.
        out = Row(name='FAE-3', employee='EMP-1', site='SITE-1', entry_type='Self', location_missing=1,
                  checkout_method='Self check-out (offline), no location')
        self.assertEqual(self.run_check(['FAE-1', 'FAE-3'], entry=out, checkout=True), (None, []),
                         'its check-in counted it already: 2 days, not 3')
        self.assertEqual(self.run_check(['FAE-1', 'FAE-2'], entry=out, checkout=True)[0], 'FAX-9')
        fenced = Row(out, checkout_method='Self check-out')
        self.assertIsNone(self.run_check(['A', 'B', 'C'], entry=fenced, checkout=True)[0], 'a check-out with a place')

    def test_at_most_one_per_person_in_seven_days(self):
        name, inserted = self.run_check(['A', 'B', 'C'], existing='FAX-1')
        self.assertEqual((name, inserted), ('FAX-1', []))
        self.assertTrue(self.queries[-1][0].endswith('FOR UPDATE'))

    def test_a_check_in_with_a_location_counts_nothing(self):
        x = self.m.exception
        self.assertIsNone(x.no_location_check(Row(employee='EMP-1', entry_type='Self', location_missing=0), 'emp@x'))
        self.assertIsNone(x.no_location_check(Row(employee='EMP-1', entry_type='Team', location_missing=1), 'sup@x'))

    def test_told_to_whom_the_screen_names_never_the_person(self):
        x, t = self.m.exception, self.m.teams
        self.patch(t, 'approvers_for', lambda item, site: ['pm@x', 'hr@x'] if item == 'no_location_review' else [])
        self.frappe.db.get_value = lambda doctype, name, field=None, **k: 'pm@x' if doctype == 'Employee' else None
        doc = Row(kind='No-location review', site='SITE-1', employee='EMP-PM', captured_by='pm@x')
        self.assertEqual(x.people_to_tell(doc), ['hr@x'], "a project manager's own check-ins go to the others")


class ReviewerFallback(More):
    """Review of 2 December 2026: a review the screen gives only to the person it is about goes to the HR Head."""

    def setUp(self):
        super().setUp()
        x, t = self.m.exception, self.m.teams
        self.frappe.db.get_value = lambda doctype, name, field=None, **k: 'pm@x' if doctype == 'Employee' else None
        self.patch(t, 'hr_heads', lambda: ['hr@x'])
        self.patch(t, 'is_project_manager', lambda site, user: user == 'pm@x')
        self.doc = Row(kind='No-location review', site='SITE-1', employee='EMP-PM', captured_by='pm@x', state='Open')

    def screen(self, names):
        t = self.m.teams
        self.patch(t, 'approvers_for', lambda item, site: list(names))
        self.patch(t, 'may_approve', lambda item, site, user: user in names)

    def test_the_only_project_manager_under_review_goes_to_the_hr_head(self):
        x = self.m.exception
        self.screen(['pm@x'])  # the screen says "Project manager" and the site has one, the person themselves
        self.assertEqual(x.people_to_tell(self.doc), ['hr@x'])
        self.assertTrue(x.may_review(self.doc, 'hr@x'))
        self.assertFalse(x.may_review(self.doc, 'pm@x'), 'never their own')
        self.assertFalse(x.may_review(self.doc, 'clerk@x'))

    def test_otherwise_whom_the_screen_names(self):
        x = self.m.exception
        self.screen(['pm@x', 'pm2@x'])
        self.assertEqual(x.people_to_tell(self.doc), ['pm2@x'])
        self.assertFalse(x.may_review(self.doc, 'hr@x'), 'the HR Head only when nobody else is left')
        self.assertTrue(x.may_review(self.doc, 'pm2@x'))


class OwnCorrection(More):
    """A returned own check-in corrected to "no location", run for real."""

    def correct(self, poor_gps, photo=None):
        s, f = self.m.service, self.frappe
        self.doc = Doc(name='FAE-1', entry_type='Self', captured_by='emp@x', employee='EMP-1', site='SITE-1',
                       state='Returned', revision=2, photo='/private/files/old.jpg', location_missing=0,
                       check_in_time=NOW - timedelta(hours=2), review_remarks='where were you')
        self.doc.add_comment = lambda *a, **k: None
        self.patch(s, 'require_user', lambda: 'emp@x')
        self.patch(s, 'lock_entry_for_submission', lambda name: self.doc)
        self.patch(s, 'check_revision', lambda doc, revision: None)
        f.get_doc = lambda *a, **k: Row(name='SITE-1', latitude=17, longitude=78, radius_m=500, maximum_accuracy_m=200,
                                        self_photo_optional=0, poor_gps_site=poor_gps)
        self.patch(s, 'decode_photo', lambda data: '')
        self.patch(s, 'save', lambda doc: doc)
        self.patch(s, 'notify_approvers', lambda *a, **k: None)
        self.patch(s, 'lock_employee', lambda e: Row(name=e))
        self.patch(s, 'moment', lambda data, with_gps=False, made=None, window_s=None: (NOW, NOW) if with_gps else NOW)
        if not hasattr(f.utils, 'escape_html'):
            f.utils.escape_html = lambda text: text
        self.checked, self.counted = [], []
        self.patch(self.m.face_service, 'check_own_face', lambda e, jpeg: self.checked.append(e) or 0.8)
        self.patch(self.m.exception, 'no_location_check', lambda doc, user: self.counted.append(doc['name']))
        return s.self_correct(dict(name='FAE-1', remarks='no fix in the tunnel', no_location=1, photo=photo))

    def test_refused_outside_a_poor_gps_site(self):
        self.assertEqual(self.code(lambda: self.correct(0, photo='data:image/jpeg;base64,AA')), 'location_needed')
        self.assertEqual((self.doc.state, self.checked, self.counted), ('Returned', [], []))

    def test_at_a_poor_gps_site_a_new_selfie_checked_by_face_and_counted(self):
        self.assertEqual(self.code(lambda: self.correct(1)), 'photo_needed', 'the old selfie does not do')
        out = self.correct(1, photo='data:image/jpeg;base64,AA')
        self.assertTrue(out['location_missing'])
        self.assertEqual((self.checked, self.counted, self.doc.face_score), (['EMP-1'], ['FAE-1'], 0.8))


class OldInboxItems(More):
    """The migrate patch: items made before 4.5 for the people who confirm become `hr_confirm`, not lost."""

    def test_relabelled_for_hr_and_left_for_the_others(self):
        from erpnext_drive_integrations.custom_hr.patches import hr_confirm_waiting
        f, s = self.frappe, self.m.service
        written = []
        f.db.table_exists = lambda name: True
        f.db.set_value = lambda doctype, name, values, **k: written.append((name, values))
        f.get_all = lambda doctype, filters=None, fields=None, **k: [
            Row(name='R1', user='hr@x', reference_name='FAE-1'), Row(name='R2', user='pm2@x', reference_name='FAE-1'),
            Row(name='R3', user='hr@x', reference_name='FAE-2')]
        entries = {'FAE-1': Row(state='Submitted', site='SITE-1', hr_confirmation_required=1, hr_confirmed_at=None),
                   'FAE-2': Row(state='Submitted', site='SITE-1', hr_confirmation_required=0, hr_confirmed_at=None)}
        f.db.get_value = lambda doctype, name, fields=None, as_dict=False, **k: entries.get(name)
        self.patch(s, 'may_confirm_away', lambda site, user: user == 'hr@x')
        hr_confirm_waiting.execute()
        self.assertEqual(written, [('R1', {'reason': 'hr_confirm', 'state': 'Waiting for HR'})])

    def test_a_day_without_an_item_gets_one_for_each_confirmer(self):
        # S4 on #225: an approved day whose away check-out was recorded before 4.5 had no item at all (its state made
        # none), and the hourly heal only closes items. The patch makes them, through the real notification service:
        # once per confirmer, never for the person whose day it is, never a second one where an item is open.
        from erpnext_drive_integrations.custom_hr.patches import hr_confirm_waiting
        f, s = self.frappe, self.m.service
        if not hasattr(f, '_'):
            f._ = lambda text: text
        f.session = types.SimpleNamespace(user='Administrator')
        f.UniqueValidationError = type('UniqueValidationError', (Exception,), {})
        # The notification service is loaded on this test's fake Frappe (another test may have loaded it on its
        # own) and put back as it was afterwards.
        from erpnext_drive_integrations import notifications as package
        name = 'erpnext_drive_integrations.notifications.service'
        self.addCleanup(lambda saved=(sys.modules.get(name), getattr(package, 'service', None)): (
            sys.modules.__setitem__(name, saved[0]) if saved[0] else sys.modules.pop(name, None),
            setattr(package, 'service', saved[1]) if saved[1] else None))
        sys.modules.pop(name, None)
        if hasattr(package, 'service'):
            delattr(package, 'service')
        from erpnext_drive_integrations.notifications import service as notifications  # noqa: F401
        # P297: the phone app's home is dropped by the service; its own tests are in test_app_home.py.
        home = types.SimpleNamespace(changed=lambda users=None: None, requesters=lambda doctype, name: [])
        patcher = mock.patch.dict(sys.modules, {'erpnext_drive_integrations.phone_app.home': home})
        patcher.start()
        self.addCleanup(patcher.stop)
        records, jobs = {'R9': Row(name='R9', open_key='decide|Field Attendance Entry|FAE-2|hrh@x')}, []
        entries = [
            Row(name='FAE-1', state='Approved', site='SITE-1', captured_by='pm@x', hr_confirmation_required=1,
                hr_confirmed_at=None),   # its check-out away from the site, recorded before 4.5: no item
            Row(name='FAE-2', state='Submitted', site='SITE-1', captured_by='pm@x', hr_confirmation_required=1,
                hr_confirmed_at=None),   # its check-in item was relabelled: hrh@x has one already
            Row(name='FAE-3', state='Approved', site='SITE-1', captured_by='pm@x', hr_confirmation_required=1,
                hr_confirmed_at=NOW)]    # HR confirmed it: nothing waits
        f.db.table_exists = lambda name: True
        f.db.exists = lambda doctype, filters: any(r.get('open_key') == filters.get('open_key')
                                                   for r in records.values())

        def get_all(doctype, filters=None, fields=None, **k):
            if doctype == 'Notification Record':
                return []
            self.assertEqual(filters, {'hr_confirmation_required': 1, 'state': ['in', ['Submitted', 'Approved']]})
            return entries

        class Insert:
            def __init__(self, values):
                self.values = values

            def insert(self, ignore_permissions=False):
                self.name = f'R{len(records) + 1}'
                records[self.name] = Row(self.values, name=self.name)
                return self
        f.get_all, f.get_doc = get_all, lambda values: Insert(values)
        f.enqueue = lambda method, **job: jobs.append(job)
        self.patch(s, 'hr_confirmers', lambda site, skip=None: [u for u in ('hrh@x', 'hr2@x', 'pm@x') if u != skip])
        hr_confirm_waiting.execute()
        made = sorted((r.reference_name, r.user, r.reason, r.state) for r in records.values() if r.name != 'R9')
        self.assertEqual(made, [('FAE-1', 'hr2@x', 'hr_confirm', 'Waiting for HR'),
                                ('FAE-1', 'hrh@x', 'hr_confirm', 'Waiting for HR'),
                                ('FAE-2', 'hr2@x', 'hr_confirm', 'Waiting for HR')])
        # P299: one job per record (its own job id), each after the commit
        self.assertEqual(len(jobs), 3, 'each sent like any new item (alert or mail), after the commit')
        self.assertTrue(all(job['enqueue_after_commit'] and len(job['records']) == 1 for job in jobs))
        before = dict(records)
        hr_confirm_waiting.execute()
        self.assertEqual(records, before, 'run again: nothing more')
        self.assertIn('hr_confirm_waiting #2026-12-02', (ROOT / 'erpnext_drive_integrations/patches.txt').read_text(
            encoding='utf-8'), 'the line carries a date, so a site that ran the first part runs it again')


# ---------- 3.5: names, never IDs ----------

class Names(More):
    def test_the_full_name_and_never_an_id_or_address(self):
        s, f = self.m.service, self.frappe
        names = {('User', 'sup@x', 'full_name'): 'Ravi Kumar', ('User', 'blank@x', 'full_name'): None,
                 ('User', 'mail@x', 'full_name'): 'mail@x'}
        f.db.get_value = lambda doctype, name, field=None, **k: (
            names.get((doctype, name, field)) if doctype == 'User' else
            ('Old Supervisor' if name == {'user_id': 'blank@x'} else None))
        self.assertEqual(s.person_name('sup@x'), 'Ravi Kumar')
        self.assertEqual(s.person_name('blank@x'), 'Old Supervisor', 'the Employee name without a User name')
        self.assertIsNone(s.person_name('mail@x'), 'never a mail address')
        self.assertIsNone(s.person_name(None))
        rows = s.with_names([Row(captured_by='sup@x'), Row(captured_by='mail@x')])
        self.assertEqual([r['captured_by_name'] for r in rows], ['Ravi Kumar', None])

    def test_on_every_entry_and_queue_row_the_app_reads(self):
        self.assertIn("result['captured_by_name']=service.person_name(doc.captured_by)", source('api', 'entry'))
        for module, name in (('api', 'approvals'), ('api', 'verifications'), ('service', 'hr_confirmations'),
                             ('face_queue', '_rows')):
            self.assertIn('with_names(', source(module, name), name)


SUP, APP, VER = 'Field Supervisor', 'Field Attendance Approver', 'Field Attendance Verifier'
MEMBERS = {'S1': [dict(user='hr@x', team_role='HR Exec'), dict(user='pm@x', team_role='Approver'),
                  dict(user='en@x', team_role='Verifier'), dict(user='lone@x', team_role='Verifier'),
                  dict(user='sup@x', team_role='Supervisor', verifier='en@x'),
                  dict(user='norole@x', team_role='Supervisor')],
           'S2': [dict(user='pm@x', team_role='Supervisor'), dict(user='en@x', team_role='Supervisor', enabled=0)],
           'S3': [dict(user='sup@x', team_role='Approver')]}  # S3 is switched off
MEMBERS['S1'].append(dict(user='old@x', team_role='Supervisor', enabled=0))  # a member row switched off
# Every row as the database holds it: a Field Site's child row, enabled unless it says otherwise.
MEMBER_ROWS = [dict({'parent': site, 'parenttype': 'Field Site', 'enabled': 1, 'verifier': None}, **row)
               for site, rows in MEMBERS.items() for row in rows]
NAMES = {'hr@x': 'Hema HR', 'pm@x': 'Priya PM', 'en@x': 'Esha Engineer', 'sup@x': 'Ravi Kumar', 'boss@x': 'Bina Boss',
         'head@x': 'Hari Head', 'gone@x': 'Gopal Gone'}


class RoleWords(More):
    """NM-1, NP-8, NP-11, NP-14 (on #225, 10 December 2026): beside every other person's name, what they are: Admin
    or HR Head anywhere, else what they are at the row's site from its own member list; nothing for a disabled
    account; each person and each site read once per list."""

    def setUp(self):
        super().setUp()
        f = self.frappe
        f.roles = {'hr@x': {'HR User'}, 'pm@x': {APP, SUP}, 'en@x': {VER}, 'lone@x': {VER}, 'sup@x': {SUP, APP},
                   'boss@x': {'System Manager', 'HR Manager'}, 'head@x': {'HR Manager', 'HR User'},
                   'gone@x': {'System Manager'}, 'old@x': {SUP}}
        self.reads = []

        def get_value(doctype, name, field=None, **k):
            self.reads.append((doctype, name, field))
            if doctype == 'Field Site':
                return int(name in ('S1', 'S2'))
            if doctype == 'User':
                return int(name != 'gone@x') if field == 'enabled' else NAMES.get(name)
            return None

        def members(filters):
            return [Row(r) for r in MEMBER_ROWS if all(r.get(k) == v for k, v in (filters or {}).items())]

        def get_all(doctype, filters=None, fields=None, pluck=None, **k):
            self.reads.append((doctype, tuple(sorted((filters or {}).items()))))
            if doctype != 'Field Site Member':
                return self.other_rows(doctype, filters)
            rows = members(filters)
            return [r[pluck] for r in rows] if pluck else rows
        f.db.get_value, f.get_all = get_value, get_all
        f.db.exists = lambda doctype, filters=None: doctype == 'Field Site Member' and bool(members(filters))
        self.other_rows = lambda doctype, filters: []

    def test_the_first_word_that_applies_at_that_site(self):
        word = self.m.service.role_word
        self.assertEqual([word(u, 'S1') for u in ('hr@x', 'pm@x', 'en@x', 'sup@x')],
                         ['HR Exec', 'Project Manager', 'Engineer', 'Supervisor'])
        self.assertIsNone(word('lone@x', 'S1'), 'an engineer with no supervisor assigned is not one (engineer_at)')
        self.assertIsNone(word('norole@x', 'S1'), 'a member row without the ERPNext role is nothing')
        self.assertEqual(word('pm@x', 'S2'), 'Supervisor', "what they are at this row's site")
        self.assertIsNone(word('sup@x', 'S3'), 'a switched-off site gives no word')
        self.assertIsNone(word('old@x', 'S1'), 'a switched-off member row gives no word')
        self.assertIsNone(word('sup@x'), 'no site: no site word')
        for user in (None, 'Administrator', 'Guest'):
            self.assertIsNone(word(user, 'S1'))

    def test_the_cached_word_agrees_with_the_live_rules(self):
        # role_word reads the member list once; the live helpers ask one question each. Both on the same records.
        from erpnext_drive_integrations.custom_hr import access, app_start
        t, word = self.m.teams, self.m.service.role_word
        users = sorted({r['user'] for r in MEMBER_ROWS})
        for site in ('S1', 'S2', 'S3'):
            for user in users:
                live = app_start.role_words(['HR User'] if t.is_hr_exec(site, user) else (),
                                            approver=t.is_project_manager(site, user),
                                            engineer=access.engineer_at(site, user),
                                            supervisor=access.has_membership(site, user, 'Supervisor', SUP))
                self.assertEqual(word(user, site), live[0] if live else None, (site, user))

    def test_the_organisation_roles_come_first_and_a_disabled_account_gets_none(self):
        word = self.m.service.role_word
        self.assertEqual(word('boss@x', 'S1'), 'Admin')
        self.assertEqual(word('head@x'), 'HR Head', 'no site needed')
        self.assertIsNone(word('hr@x'), 'HR Exec only where a site names them so')
        self.assertIsNone(word('gone@x', 'S1'), 'a disabled account: no word at all, not even Admin')

    def test_one_list_reads_each_person_and_each_site_once(self):
        rows = [Row(site='S1', a='pm@x', b='sup@x', c='pm@x') for _ in range(5)]
        people = {}
        for field in ('a', 'b', 'c'):
            self.m.service.with_names(rows, field, cache=people)
        self.assertEqual([(r['a_role_word'], r['b_role_word'], r['c_name']) for r in rows[:1]],
                         [('Project Manager', 'Supervisor', 'Priya PM')])
        self.assertEqual(sum(1 for r in self.reads if r[0] == 'Field Site Member'), 1, 'the site once')
        self.assertEqual(self.reads.count(('User', 'pm@x', 'enabled')), 1, 'the person once')

    def test_a_row_without_a_site_uses_the_persons_only_site(self):
        s = self.m.service
        self.assertEqual(s.sole_site('en@x'), 'S1', 'a switched-off member row elsewhere does not count')
        self.assertIsNone(s.sole_site('pm@x'), 'two sites: none')
        self.assertEqual(s.sole_site('sup@x'), 'S1', 'a switched-off site does not count')
        rows = s.with_names([Row(user='en@x'), Row(user='pm@x')], 'user', site_of=s.sole_site)
        self.assertEqual([r['user_role_word'] for r in rows], ['Engineer', None])
        self.assertIn('site_of=service.sole_site', source('admin_tools', 'read_face_phones'))

    def test_the_exception_rows_name_every_person(self):
        x = self.m.exception
        row = x.with_people([dict(captured_by='sup@x', rejected_by='pm@x', supervisor='sup@x', reviewed_by='head@x',
                                  action_choice_by='pm@x', site='S1')])[0]
        self.assertEqual([(row[f + '_name'], row[f + '_role_word']) for f in x.PEOPLE],
                         [('Ravi Kumar', 'Supervisor'), ('Priya PM', 'Project Manager'), ('Ravi Kumar', 'Supervisor'),
                          ('Hari Head', 'HR Head'), ('Priya PM', 'Project Manager')])
        self.assertIn('with_people(', source('attendance_exception', 'listing'))
        self.assertIn('with_people(', source('attendance_exception', 'read'))

    def test_the_team_requests_name_every_person_and_only_on_rows_the_caller_sees(self):
        t = self.m.teams
        self.other_rows = lambda doctype, filters: [
            Row(name='R1', site='S1', state='Pending', kind='Change', current_supervisor='sup@x',
                new_supervisor='en@x', requested_by='hr@x', decided_by=None),
            Row(name='R2', site='S2', state='Pending', kind='Change', current_supervisor='pm@x',
                new_supervisor=None, requested_by='boss@x', decided_by=None)] if doctype == t.REQUEST else []
        self.patch(t, 'require_user', lambda: 'pm@x')
        for name in ('is_manager', 'is_hr_head', 'is_hr_exec'):
            self.patch(t, name, lambda *a: False)
        self.patch(t, 'is_project_manager', lambda site, user: site == 'S1')
        self.patch(t, 'may_approve', lambda *a: True)
        found = t.requests()
        self.assertEqual([r['name'] for r in found], ['R1'], "another project's request stays absent")
        self.assertEqual([(found[0][f + '_name'], found[0][f + '_role_word']) for f in t.PEOPLE],
                         [('Ravi Kumar', 'Supervisor'), ('Esha Engineer', 'Engineer'), ('Hema HR', 'HR Exec'),
                          (None, None)])

    def test_the_approvals_name_every_person(self):
        from unittest import mock
        if 'frappe.rate_limiter' not in sys.modules:
            limiter = types.ModuleType('frappe.rate_limiter')
            limiter.rate_limit = lambda **k: (lambda fn: fn)
            sys.modules['frappe.rate_limiter'] = self.frappe.rate_limiter = limiter
            self.addCleanup(sys.modules.pop, 'frappe.rate_limiter', None)
        from erpnext_drive_integrations.custom_hr import api

        class Query:
            def __getattr__(self, name):
                return lambda *a, **k: self

            def run(self, as_dict=False):
                return [Row(name='E1', site='S1', captured_by='sup@x', verified_by='en@x',
                            responsible_supervisor='sup@x', employee='EMP-1')]

        table = mock.MagicMock()
        builder = types.ModuleType('frappe.query_builder')
        builder.DocType = lambda name: table
        self.frappe.qb = types.SimpleNamespace(from_=lambda t: Query())
        self.patch(api, 'require_user', lambda: 'pm@x')
        self.patch(api, 'require_site', lambda site, role=None: Row(name=site))
        self.patch(api, 'can_review', lambda doc, user: True)
        with mock.patch.dict(sys.modules, {'frappe.query_builder': builder}):
            row = api.approvals('S1')[0]
        self.assertEqual([(row[f + '_name'], row[f + '_role_word'])
                          for f in ('captured_by', 'verified_by', 'responsible_supervisor')],
                         [('Ravi Kumar', 'Supervisor'), ('Esha Engineer', 'Engineer'), ('Ravi Kumar', 'Supervisor')])

    def test_the_registrations_name_who_registered_and_who_asked(self):
        text = source('face_service', 'registrations_to_confirm')
        self.assertIn("for field in ('registered_by', 'requested_by'):", text)
        self.assertIn("result['captured_by_role_word']=service.role_word(doc.captured_by,doc.site)", source('api', 'entry'))
        self.assertIn('with_names(records, site=site)', source('api', 'verifications'))


# ---------- 5.9: who asks for a re-registration ----------

class Reregistration(More):
    def ask(self, user, supervisor='sup@x', department='Civil', departments=(), led=(), supervising=False,
            engineer_of=()):
        y, t = self.m.sync, self.m.teams
        self.patch(t, 'marking_departments', lambda site, u: set(departments))
        self.patch(t, 'led_sites', lambda u: set(led))
        self.patch(y, 'site_access', lambda site, role, u: supervising and role == 'Supervisor')
        self.patch(y, 'supervised_users', lambda site, u: list(engineer_of))
        return y.may_request(user, 'SITE-1', supervisor, department)

    def test_the_own_team(self):
        self.assertEqual(self.ask('sup@x', supervising=True, departments={'Civil'}), (None, False))
        self.assertEqual(self.ask('eng@x', engineer_of={'sup@x'}, departments={'Civil'}), (None, False))

    def test_a_engineer_who_leads_the_team(self):
        self.assertEqual(self.ask('eng@x', supervisor='eng@x', led={'SITE-1'}, departments={'Civil'}), (None, False))
        self.assertEqual(self.ask('eng@x', supervisor='eng@x', led=set(), departments=set()),
                         ('not_your_worker', False), 'not leading a team here, no department')

    def test_another_team_of_the_department_flagged_never_another_department(self):
        self.assertEqual(self.ask('sup2@x', supervising=True, departments={'Civil'}), (None, True))
        self.assertEqual(self.ask('sup2@x', supervising=True, departments={'Electrical'}), ('other_department', False))
        self.assertEqual(self.ask('nobody@x'), ('not_your_worker', False))

    def test_a_team_row_offers_the_request_only_where_the_server_takes_it(self):
        # S3 on #225 (2 December 2026): someone who sees every worker (here an approver of another site who is also an
        # engineer) was offered the button on rows the server then refused. `team` now answers it per row, from
        # face_sync.may_ask_reregistration, run for real here on the worker's team supervisor.
        y, t, f = self.m.sync, self.m.teams, self.frappe
        if not hasattr(f, 'whitelist'):
            f.whitelist = lambda **k: (lambda fn: fn)
        if 'frappe.rate_limiter' not in sys.modules:
            limiter = types.ModuleType('frappe.rate_limiter')
            limiter.rate_limit = lambda **k: (lambda fn: fn)
            sys.modules['frappe.rate_limiter'] = f.rate_limiter = limiter
            self.addCleanup(sys.modules.pop, 'frappe.rate_limiter', None)
        from erpnext_drive_integrations.custom_hr import api
        self.patch(api, 'require_user', lambda: 'eng@x')
        self.patch(t, 'may_request', lambda site, user: True)  # sees the whole site's team
        self.patch(api, 'site_access', lambda site, role, user: role == 'Verifier')
        self.patch(api, 'supervised_users', lambda site, user: ['sup@x'])
        self.patch(y, 'supervised_users', lambda site, user: ['sup@x'])
        self.patch(y, 'site_access', lambda site, role, user: False)
        self.patch(t, 'marking_departments', lambda site, user: {'Civil'})
        self.patch(t, 'led_sites', lambda user: set())
        pm = {'anywhere': False}
        self.patch(t, 'project_manager_anywhere', lambda user: pm['anywhere'])
        self.patch(y, 'project_manager_anywhere', lambda user: pm['anywhere'])
        self.patch(api.service, 'shift_details', lambda site, shift: {'attendance_date': '2026-12-02'})
        f.get_doc = lambda *a, **k: Row(name='SITE-1')
        asked = []
        real = y.may_request
        self.patch(y, 'may_request', lambda *a: asked.append(a) or real(*a))

        def rows():
            return [Row(employee=e, supervisor=s, team_supervisor=team, department=d, locked_by=None, captured_by=None,
                        responsible_supervisor=None, state=None, entry=None)
                    for e, s, team, d in (('E1', 'sup@x', 'sup@x', 'Civil'), ('E2', 'sup2@x', 'sup2@x', 'Civil'),
                                          ('E3', 'sup2@x', 'sup2@x', 'Electrical'), ('E4', 'sup@x', 'sup2@x', 'Civil'),
                                          ('E5', 'sup@x', 'sup@x', 'Civil'))]
        f.db.sql = lambda query, values=None, as_dict=False: (
            [Row(total=5, missing=5)] if 'COUNT(*)' in query else rows())
        answer = api.team('SITE-1', 'Day')
        self.assertEqual({w.employee: w.may_ask_reregistration for w in answer['workers']},
                         {'E1': True, 'E2': True, 'E3': False, 'E4': True, 'E5': True},
                         'own team, another team of the department (flagged when asked), never another department')
        self.assertTrue(all('team_supervisor' not in w for w in answer['workers']))
        self.assertEqual(len(asked), 3, 'once per team supervisor and department, not once per row')
        self.assertEqual([a[2] for a in asked], ['sup@x', 'sup2@x', 'sup2@x'],
                         "the worker's team supervisor, as the request reads it (face_service.worker_supervisor)")
        pm['anywhere'] = True
        self.assertFalse(any(w.may_ask_reregistration for w in api.team('SITE-1', 'Day')['workers']),
                         'G1: never a project manager anywhere')

    def test_the_row_and_the_request_share_one_rule(self):
        self.assertIn('face_sync.may_ask_reregistration(user,site,*ask)', source('api', 'team'))
        self.assertIn('may_request(user, site, supervisor, worker_department)',
                      source('face_sync', 'may_ask_reregistration'))
        self.assertIn('may_request(user, site, supervisor, teams.department_of(employee))',
                      source('face_sync', '_request'))
        self.assertIn("frappe.db.get_value('Field Worker Assignment', {'employee': employee}, 'supervisor')",
                      source('face_service', 'worker_supervisor'), 'the request reads the team supervisor')

    def test_the_request_keeps_the_flag_and_tells_the_project_manager(self):
        body = source('face_sync', '_request')
        self.assertLess(body.index('refuse_project_manager(user)'), body.index('may_request('), 'G1 first')
        self.assertIn('other_team=int(other_team)', body)
        self.assertIn("'other_department'", body)
        field = next(f for f in doctype('field_face_reregistration')['fields'] if f['fieldname'] == 'other_team')
        self.assertEqual((field['fieldtype'], field.get('read_only')), ('Check', 1))


# ---------- 4.5: one item for HR in the Inbox ----------

class HrInbox(unittest.TestCase):
    def test_a_day_waiting_for_hr_waits_as_hr_confirm_until_hr_decides(self):
        from erpnext_drive_integrations.notifications import rules
        state = rules.attendance_state
        self.assertEqual(state('Submitted', 1, None), rules.WAITING_FOR_HR)
        self.assertEqual(state('Approved', 1, None), rules.WAITING_FOR_HR, "an approved day's check-out")
        self.assertEqual(state('Approved', 1, NOW), 'Approved', 'confirmed: nothing waits')
        self.assertEqual(state('Rejected', 1, None), 'Rejected')
        self.assertEqual(state('Submitted', 0, None), 'Submitted', 'every other entry as before')
        self.assertEqual(rules.attendance_reason(rules.WAITING_FOR_HR), 'hr_confirm')
        self.assertEqual(rules.attendance_reason('Submitted'), 'approval')
        self.assertTrue(rules.moved_on(rules.WAITING_FOR_HR, state('Approved', 1, NOW)), 'closed when HR decides')

    def test_the_events_and_the_healing_use_it(self):
        text = (ROOT / 'erpnext_drive_integrations/notifications/events.py').read_text(encoding='utf-8')
        self.assertEqual(text.count('rules.attendance_state('), 2, 'made and closed by the same state')
        service = (ROOT / 'erpnext_drive_integrations/notifications/service.py').read_text(encoding='utf-8')
        self.assertIn('rules.attendance_state(row.state', service)


if __name__ == '__main__':
    unittest.main()
