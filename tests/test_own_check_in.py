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


class KeptOnlineTime(unittest.TestCase):
    """OUT-2 (10 December 2026): an online own check-in sent again after its first send never arrived keeps the time
    the phone took it, but only inside the window its server cue already proves."""

    def test_the_phones_time_inside_the_cue_window_and_never_outside(self):
        from datetime import datetime, timedelta
        now = datetime(2026, 12, 10, 9, 0, 30)
        taken = now - timedelta(seconds=25)
        self.assertEqual(domain.kept_online_time(now, taken, 0, 30), taken)
        self.assertEqual(domain.kept_online_time(now, taken - timedelta(seconds=5), 5, 30), taken, 'with the offset')
        self.assertEqual(domain.kept_online_time(now, now - timedelta(hours=2), 0, 30), now - timedelta(seconds=30),
                         'never before the cue could have been given')
        self.assertEqual(domain.kept_online_time(now, now + timedelta(hours=2), 0, 30), now, 'never after it arrived')
        self.assertEqual(domain.kept_online_time(now, taken, 10 ** 9, 30), now)
        for offset in (True, 'x', float('nan'), None):
            self.assertEqual(domain.kept_online_time(now, taken, offset, 30), taken, offset)
        self.assertEqual(domain.kept_online_time(now, taken, 0, None), now, 'without a cue window: now, as before')
        self.assertEqual(domain.kept_online_time(now, None, 0, 30), now, 'without a time: now, as before')
        self.assertEqual(domain.corrected_time(now, False, taken, 0, 30), taken)
        self.assertEqual(domain.corrected_time(now, False, taken, 0), now, 'callers without a window are unchanged')
        gps = taken - timedelta(minutes=4)
        self.assertEqual(domain.capture_time(now, gps, False, taken, 0, timedelta(minutes=5), 30), (taken, gps),
                         'the location is judged against the time it was taken')


class Selfie(unittest.TestCase):
    def test_a_selfie_unless_the_site_makes_it_optional(self):
        self.assertEqual(code_of(lambda: domain.own_photo_needed(False, False)), 'photo_needed')
        self.assertIsNone(code_of(lambda: domain.own_photo_needed(False, True)))
        self.assertIsNone(code_of(lambda: domain.own_photo_needed(True, False)))

    def test_the_setting_is_gone(self):
        # P172 (owner, 2 December 2026): photo self check-in everywhere; the site setting is removed.
        import json
        site = json.loads((HR / 'doctype/field_site/field_site.json').read_text(encoding='utf-8'))
        self.assertNotIn('self_photo_optional', {f['fieldname'] for f in site['fields']})
        self.assertNotIn('self_photo_optional', site['field_order'])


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
        allowed = {'validate_work_mode', 'validate_transfer'}  # supervisors' screens; later (validate_reviewer: P158)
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
        self.assertIn('return self_answer(doc)', self.body('self_capture'))
        self.assertIn("'shift':doc.shift", self.body('self_answer'), 'the answer says which shift was taken')

    def test_a_made_up_location_is_refused_everywhere_and_the_attempt_is_kept(self):
        for name in ('self_capture', 'self_correct', 'self_checkout'):
            self.assertIn("domain.flag(data.get('mock_location'))", self.body(name), name)
        made_up = self.body('made_up_location')
        self.assertIn('enqueue_after_commit=False', made_up, 'the note is queued at once, so it survives the refusal')
        self.assertLess(made_up.index('frappe.enqueue('), made_up.index('domain.refuse_made_up'))
        for never in ('frappe.db.commit()', 'frappe.db.rollback()'):
            self.assertNotIn(never, made_up, 'the call never commits or undoes part of its own work')
        # The admin is the System Manager; the role "Field Attendance Manager" is retired (owner, 1 December 2026).
        self.assertIn("'role': 'System Manager'", self.body('note_made_up_location'))
        self.assertNotIn('Field Attendance Manager', self.body('note_made_up_location'))

    def test_a_team_mark_with_a_made_up_location_is_refused_too(self):
        # P136: the app sends `mock_location` on a team mark too and tells the supervisor the server refuses it.
        capture = self.body('capture')
        self.assertIn("if not evidence and domain.flag(data.get('mock_location')):made_up_location(site,worker,user,team=True)",
                      capture)
        self.assertLess(capture.index("data.get('mock_location')"), capture.index('decode_photo('),
                        'refused before anything of the mark is kept')
        queue = (HR / 'face_queue.py').read_text(encoding='utf-8').split('def add(')[1].split('\ndef ')[0]
        self.assertIn("if domain.flag(payload.get('mock_location')):", queue)
        self.assertIn('service.made_up_location(site, None, user, team=True)', queue)
        # P135 moved the photo's storing into face_queue.keep_photo, called from add
        self.assertLess(queue.index("payload.get('mock_location')"), queue.index('keep_photo('))

    def test_a_correction_is_the_same_entry_back_to_the_approvers(self):
        body = self.body('self_correct')
        for rule in ('domain.may_correct', 'check_revision(doc,', "doc.state='Submitted'", 'doc.revision+=1',
                     'notify_approvers(', 'add_comment(', 'own_fenced(data,site)', 'domain.own_photo_needed'):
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

    def test_saving_a_site_ignores_the_removed_setting(self):
        self.assertNotIn("doc.self_photo_optional=", self.API)  # P172: a client that still sends it is ignored


class Refused(Exception):
    pass


class Row(dict):
    __getattr__ = dict.get


def fake_frappe():
    """Just enough frappe to run the made-up-location refusal of a team mark for real (P136)."""
    import types
    frappe = types.ModuleType('frappe')
    frappe.conf, frappe._ = {}, (lambda text: text)
    frappe.local = types.SimpleNamespace(response={})
    frappe.session = types.SimpleNamespace(user='supervisor@x')
    frappe.PermissionError, frappe.ValidationError = PermissionError, Refused
    frappe.queued, frappe.notes = [], []

    def throw(message, exc=None):
        raise (exc or Refused)(message)

    frappe.throw = throw
    frappe.enqueue = lambda method, **kw: frappe.queued.append((method, kw))
    utils = types.ModuleType('frappe.utils')
    for name in ('get_datetime', 'getdate', 'now_datetime', 'nowdate'):
        setattr(utils, name, lambda *a: datetime(2026, 11, 30, 9))
    utils.cint = lambda v: int(v or 0)
    frappe.utils = utils
    sys.modules['frappe'], sys.modules['frappe.utils'] = frappe, utils
    return frappe


class TeamMarkRefusal(unittest.TestCase):
    """P136: the service runs for real here; only Frappe and the records are faked."""

    @classmethod
    def setUpClass(cls):
        cls.saved = {k: sys.modules.get(k) for k in ('frappe', 'frappe.utils')}
        cls.frappe = fake_frappe()
        for name in [m for m in sys.modules if m.startswith('erpnext_drive_integrations.custom_hr.')
                     and not m.endswith('.domain')]:
            del sys.modules[name]
        from erpnext_drive_integrations.custom_hr import service
        cls.service = service

    @classmethod
    def tearDownClass(cls):
        for key, module in cls.saved.items():
            if module is None:
                sys.modules.pop(key, None)
            else:
                sys.modules[key] = module

    def setUp(self):
        import types
        f, s = self.frappe, self.service
        f.queued.clear()
        f.notes.clear()
        f.local.response.clear()
        site = Row(name='SITE-1', day_shift='Day Shift', night_shift=None)
        s.require_user = lambda: 'supervisor@x'
        s.refuse_project_manager = lambda user: None  # G1: not a project manager anywhere (test_custom_hr_pm_everywhere)
        s.require_site = lambda name: site
        s.site_access = lambda site_name, role, user: role == 'Supervisor'
        s.lock_employee = lambda employee: Row(name=employee, user_id=None, employee_name='Worker One')

        def must_not_run(*args, **kwargs):
            raise AssertionError('the mark went on after the refusal')
        s.shift_details = s.assignment = s.decode_photo = s.save = must_not_run
        values = {('Employee', 'EMP-1', 'employee_name'): 'Worker One',
                  ('User', 'supervisor@x', 'full_name'): 'Sam Super'}
        f.db = types.SimpleNamespace(get_value=lambda dt, name, field, **kw: values.get((dt, name, field)),
                                     exists=lambda dt, name=None: True, sql=lambda *a, **k: [])
        f.get_all = lambda dt, filters=None, pluck=None, **kw: (['pm@x', 'supervisor@x'] if dt == 'Field Site Member'
                                                                 else ['hr@x'])
        f.get_doc = lambda values: types.SimpleNamespace(insert=lambda **kw: f.notes.append(values))

    def mark(self, **extra):
        return self.service.capture(dict(site='SITE-1', employee='EMP-1', shift='Day Shift', request_id='r' * 20,
                                         capture_id='c' * 20, photo='data:image/jpeg;base64,AAAA', latitude=1,
                                         longitude=2, accuracy_m=5, **extra))

    def test_refused_with_the_code_of_the_own_check_in(self):
        for reported in (True, 1, 'true'):
            self.frappe.local.response.clear()
            with self.assertRaises(Refused) as refused:
                self.mark(mock_location=reported)
            self.assertIn('made-up location', str(refused.exception))
            self.assertEqual(self.frappe.local.response.get('code'), 'mock_location')

    def test_the_note_is_queued_before_the_refusal_and_names_the_phone(self):
        with self.assertRaises(Refused):
            self.mark(mock_location=True)
        (method, kw), = self.frappe.queued
        self.assertEqual(method, 'erpnext_drive_integrations.custom_hr.service.note_made_up_location')
        self.assertFalse(kw['enqueue_after_commit'], 'the note survives the refusal')
        self.assertEqual((kw['site'], kw['employee'], kw['user'], kw['team']),
                         ('SITE-1', 'EMP-1', 'supervisor@x', True))
        self.assertEqual(self.service.note_made_up_location('SITE-1', 'EMP-1', 'supervisor@x', team=True), 2)
        self.assertEqual([n['for_user'] for n in self.frappe.notes], ['hr@x', 'pm@x'], 'never the supervisor')
        self.assertEqual(self.frappe.notes[0]['subject'], 'Team attendance refused: the phone of Sam Super reported '
                                                          'a made-up location while marking Worker One')

    def test_a_capture_without_a_worker_names_the_site(self):
        self.assertEqual(self.service.note_made_up_location('SITE-1', None, 'supervisor@x', team=True), 2)
        self.assertEqual((self.frappe.notes[0]['document_type'], self.frappe.notes[0]['document_name']),
                         ('Field Site', 'SITE-1'))
        self.assertNotIn('while marking', self.frappe.notes[0]['subject'])

    def test_the_own_check_in_note_is_unchanged(self):
        self.assertEqual(self.service.note_made_up_location('SITE-1', 'EMP-1', 'emp@x'), 3)
        self.assertEqual(self.frappe.notes[0]['subject'],
                         'Check-in refused: the phone of Worker One reported a made-up location')
        self.assertEqual(self.service.note_made_up_location('SITE-1', None, 'emp@x'), 0, 'an own check-in names a person')

    def test_a_mark_without_the_flag_goes_on(self):
        for reported in (None, False, 0, 'false'):
            with self.assertRaises(AssertionError):
                self.mark(mock_location=reported)
        self.assertEqual(self.frappe.queued, [])


if __name__ == '__main__':
    unittest.main()

