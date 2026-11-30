"""The person's own check-in (P122; owner, 29 November 2026): the server chooses the shift, the selfie is a site
setting, a check-in without any location is accepted with a mark and never approves itself, a made-up location is
refused, a returned check-in is corrected on the same entry, and every refusal carries a code.

The rules run for real (domain.py has no Frappe). What the service does with them is read from its source, as the
other custom-hr tests do; it runs for real in `custom_hr/integration_tests.py` on the test site.
"""
import ast
import sys
import unittest
from datetime import datetime, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
HR = ROOT / 'erpnext_drive_integrations' / 'custom_hr'

from erpnext_drive_integrations.custom_hr import domain  # noqa: E402

DAY, NIGHT = ('Day Shift', time(7), time(19)), ('Night Shift', time(19), time(7))


def at(hour, minute=0):
    return datetime(2026, 11, 29, hour, minute)


def code_of(call):
    try:
        call()
    except domain.RuleError as error:
        return error.code
    return None


class Shift(unittest.TestCase):
    def test_the_running_shift(self):
        self.assertEqual(domain.choose_shift(at(9), [DAY, NIGHT]), 'Day Shift')
        self.assertEqual(domain.choose_shift(at(23), [DAY, NIGHT]), 'Night Shift')
        self.assertEqual(domain.choose_shift(at(2), [DAY, NIGHT]), 'Night Shift', 'a night shift runs past midnight')

    def test_from_two_hours_before_a_shift_that_shift(self):
        self.assertEqual(domain.choose_shift(at(16, 59), [DAY, NIGHT]), 'Day Shift')
        self.assertEqual(domain.choose_shift(at(17), [DAY, NIGHT]), 'Night Shift', 'early for the night shift')
        self.assertEqual(domain.choose_shift(at(5), [DAY, NIGHT]), 'Day Shift', 'early for the day shift')
        self.assertEqual(domain.choose_shift(at(4, 59), [DAY, NIGHT]), 'Night Shift')

    def test_between_two_shifts_the_next_one(self):
        office = ('Office', time(9), time(18))
        self.assertEqual(domain.choose_shift(at(3), [office]), 'Office', 'nothing runs: the one that starts next')
        self.assertEqual(domain.choose_shift(at(22), [office]), 'Office')
        self.assertEqual(domain.choose_shift(at(10), [office]), 'Office')

    def test_a_site_without_shifts_is_refused_with_a_code(self):
        self.assertEqual(code_of(lambda: domain.choose_shift(at(9), [])), 'no_shift')


class Selfie(unittest.TestCase):
    def test_a_selfie_unless_the_site_makes_it_optional(self):
        self.assertEqual(code_of(lambda: domain.own_photo_needed(False, False)), 'photo_needed')
        self.assertIsNone(code_of(lambda: domain.own_photo_needed(False, True)))
        self.assertIsNone(code_of(lambda: domain.own_photo_needed(True, False)))

    def test_the_setting_is_off_by_default(self):
        import json
        site = json.loads((HR / 'doctype/field_site/field_site.json').read_text(encoding='utf-8'))
        field = next(f for f in site['fields'] if f['fieldname'] == 'self_photo_optional')
        self.assertEqual((field['fieldtype'], field['default']), ('Check', '0'))
        self.assertIn('self_photo_optional', site['field_order'])


class Location(unittest.TestCase):
    FENCE = (17.0, 78.0, 100.0, 200.0)

    def test_inside_the_fence_as_before(self):
        self.assertEqual(domain.own_location(False, 17, 78, 10, *self.FENCE), (17.0, 78.0, 10.0, False))
        self.assertEqual(code_of(lambda: domain.own_location(False, 17.1, 78, 10, *self.FENCE)), 'outside_fence')
        self.assertEqual(code_of(lambda: domain.own_location(False, 17, 78, 500, *self.FENCE)), 'location_inaccurate')
        self.assertEqual(code_of(lambda: domain.own_location(False, None, None, None, *self.FENCE)), 'location_needed')

    def test_no_location_at_all_is_accepted_with_the_mark_and_keeps_nothing(self):
        self.assertEqual(domain.own_location(True, 12, 34, 5, *self.FENCE), (None, None, None, True),
                         'coordinates sent with "no location" are not kept')

    def test_without_a_location_nobody_approves_it_for_themselves(self):
        self.assertTrue(domain.skips_approval(False, False, False))
        self.assertFalse(domain.skips_approval(False, False, False, location_missing=True),
                         'not even at a site that needs no approval')
        self.assertFalse(domain.skips_approval(False, True, False, own_site_approver=True, location_missing=True),
                         "not even the site's own approver")

    def test_a_made_up_location_is_refused(self):
        self.assertEqual(code_of(lambda: domain.refuse_made_up(True)), 'mock_location')
        self.assertIsNone(code_of(lambda: domain.refuse_made_up(False)))

    def test_what_counts_as_yes(self):
        for yes in (True, 1, '1', 'true', 'True', 'yes'):
            self.assertTrue(domain.flag(yes), yes)
        for no in (False, 0, None, '', '0', 'false', 'no', 2):
            self.assertFalse(domain.flag(no), no)


class Correction(unittest.TestCase):
    def test_only_the_person_corrects_their_own_returned_check_in_with_a_reason(self):
        ok = ('Self', 'a@x', 'a@x', 'Returned', 'I was at the gate')
        self.assertIsNone(code_of(lambda: domain.may_correct(*ok)))
        self.assertEqual(code_of(lambda: domain.may_correct('Team', 'a@x', 'a@x', 'Returned', 'x')), 'not_yours')
        self.assertEqual(code_of(lambda: domain.may_correct('Self', 'b@x', 'a@x', 'Returned', 'x')), 'not_yours')
        self.assertEqual(code_of(lambda: domain.may_correct('Self', 'a@x', 'a@x', 'Submitted', 'x')), 'not_returned')
        self.assertEqual(code_of(lambda: domain.may_correct('Self', 'a@x', 'a@x', 'Returned', '  ')), 'reason_needed')


class Codes(unittest.TestCase):
    def test_every_refusal_in_the_rules_has_a_code_of_its_own(self):
        tree = ast.parse((HR / 'domain.py').read_text(encoding='utf-8'))
        raised = [n.exc for n in ast.walk(tree) if isinstance(n, ast.Raise) and isinstance(n.exc, ast.Call)
                  and getattr(n.exc.func, 'id', '') == 'RuleError']
        self.assertGreater(len(raised), 15)
        uncoded = [ast.unparse(n.args[0]) for n in raised if len(n.args) < 2 and not n.keywords]
        allowed = {'validate_work_mode', 'validate_transfer', 'validate_reviewer'}  # supervisors' screens; later
        owners = {}
        for fn in (n for n in tree.body if isinstance(n, ast.FunctionDef)):
            for n in ast.walk(fn):
                if isinstance(n, ast.Raise) and n.exc in raised:
                    owners[id(n.exc)] = fn.name
        uncoded_outside = [owners.get(id(n)) for n in raised if len(n.args) < 2 and owners.get(id(n)) not in allowed]
        self.assertEqual(uncoded_outside, [], 'a refusal of the own check-in without a code: ' + str(uncoded))

    def test_the_code_reaches_the_answer(self):
        service = (HR / 'service.py').read_text(encoding='utf-8')
        self.assertIn("frappe.local.response['code']=code", service)
        self.assertIn("stop(str(exc),getattr(exc,'code','refused'))", service, 'fail_rule passes the code on')
        for code in ('already_checked_in', 'not_your_site', 'no_employee', 'not_a_site_shift', 'not_yours'):
            self.assertIn(f"'{code}'", service, code)


class Service(unittest.TestCase):
    SERVICE = (HR / 'service.py').read_text(encoding='utf-8')
    API = (HR / 'api.py').read_text(encoding='utf-8')

    def body(self, name):
        return self.SERVICE.split(f'def {name}(')[1].split('\ndef ')[0]

    def test_the_server_chooses_the_shift_and_an_older_app_still_works(self):
        self.assertIn("data.get('shift') or shift_now(site,at)", self.body('self_capture'))
        self.assertIn('shift_now=service.current_shift(doc)', self.API, 'the app can show the shift before sending')
        self.assertIn("'shift':doc.shift", self.body('self_capture'), 'the answer says which shift was taken')

    def test_a_made_up_location_is_refused_everywhere_and_the_attempt_is_kept(self):
        for name in ('self_capture', 'self_correct', 'self_checkout'):
            self.assertIn("domain.flag(data.get('mock_location'))", self.body(name), name)
        made_up = self.body('made_up_location')
        self.assertIn('enqueue_after_commit=False', made_up, 'the note is queued at once, so it survives the refusal')
        self.assertLess(made_up.index('frappe.enqueue('), made_up.index('domain.refuse_made_up'))
        for never in ('frappe.db.commit()', 'frappe.db.rollback()'):
            self.assertNotIn(never, made_up, 'the call never commits or undoes part of its own work')
        self.assertIn('Field Attendance Manager', self.body('note_made_up_location'))

    def test_a_correction_is_the_same_entry_back_to_the_approvers(self):
        body = self.body('self_correct')
        for rule in ('domain.may_correct', 'check_revision(doc,', "doc.state='Submitted'", 'doc.revision+=1',
                     'notify_approvers(', 'add_comment(', 'domain.own_location', 'domain.own_photo_needed'):
            self.assertIn(rule, body, rule)
        self.assertNotIn('approve_without_review', body, 'a corrected entry is never approved without an approver')
        self.assertNotIn('check_in_time=', body, 'the check-in time stays the first one')
        self.assertRegex(self.API, r"@frappe\.whitelist\(methods=\['POST'\]\)\s*def self_correct\(")
        self.assertIn("request_log.once('self_correct'", self.API)

    def test_the_mark_is_on_the_entry_and_in_the_approvers_list(self):
        import json
        entry = json.loads((HR / 'doctype/field_attendance_entry/field_attendance_entry.json').read_text(encoding='utf-8'))
        field = next(f for f in entry['fields'] if f['fieldname'] == 'location_missing')
        self.assertTrue(field.get('read_only'))
        self.assertIn("'location_missing',", self.API.split('def approvals(')[1].split('\ndef ')[0])
        self.assertIn("bool(doc.get('location_missing'))", self.body('approve_without_review'))

    def test_a_refusal_inside_a_bulk_approval_does_not_mark_the_whole_answer(self):
        self.assertIn("frappe.local.response.pop('code',None)", self.body('review_many'))

    def test_saving_a_site_without_the_setting_leaves_it_alone(self):
        self.assertIn("if 'self_photo_optional' in p:", self.API)


if __name__ == '__main__':
    unittest.main()
