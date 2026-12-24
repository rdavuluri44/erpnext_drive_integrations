"""custom-hr: on-phone (offline) face attendance, the server side (P135; MD's decisions, confirmed by the owner on
30 November 2026).

The rules run on plain values (face_settings.py, face_offline.py, face_crypto.py); the services are read from their
source where a live site would be needed (that part is run on the test site). No face model and no database here.
"""
import ast
import json
import math
import sys
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))  # the repository, so the file also runs as a script
HR = ROOT / 'erpnext_drive_integrations' / 'custom_hr'

_frappe = sys.modules.setdefault('frappe', types.ModuleType('frappe'))
if not hasattr(_frappe, 'conf'):
    _frappe.conf = {}
from erpnext_drive_integrations.custom_hr import face, face_crypto, face_offline, face_settings  # noqa: E402
from erpnext_drive_integrations.custom_hr.domain import RuleError  # noqa: E402

NOW = datetime(2026, 11, 30, 12, 0)


def rules(**overrides):
    values = dict(face_settings.DEFAULTS, live_ok=0.80, live_floor=0.30)
    values.update(overrides)
    return values


def source(name):
    return (HR / f'{name}.py').read_text(encoding='utf-8')


def function(module, name):
    text = source(module)
    node = next(n for n in ast.walk(ast.parse(text)) if isinstance(n, ast.FunctionDef) and n.name == name)
    return ast.get_source_segment(text, node)


class Settings(unittest.TestCase):
    def test_the_defaults_the_owner_and_the_md_set(self):
        d = face_settings.DEFAULTS
        self.assertEqual((d['reregistration_attempts'], d['reregistration_days'], d['reregistration_min_hours'],
                          d['attempt_window_minutes']), (3, 7, 1, 10))
        self.assertEqual((d['picks_before_block'], d['failed_checks_mark_by_hand']), (5, 5))
        self.assertNotIn('failed_checks_minutes', d, 'P155: failed checks in a row, no minutes window')
        self.assertEqual((d['days_without_sync_stop'], d['days_without_contact_wipe']), (2, 7))
        self.assertNotIn('supervisor_watch_percent', d, 'P155: one supervisor review, not two')
        self.assertEqual((d['hand_marks_before_reregistration'], d['hand_mark_review_percent']), (3, 10))
        self.assertEqual((d['adaptive_templates'], d['resembles_floor']), (3, 0.30))
        self.assertEqual((d['identify_per_hour'], d['capture_per_hour'], d['enrol_per_hour']), (120, 120, 40))

    def test_one_match_line_between_the_servers_and_the_trials(self):
        line = face_settings.DEFAULTS['match_line']
        self.assertEqual(line, 0.45, 'the owner, 1 December 2026: "use 0.45 for both"')
        self.assertGreater(line, 0.39, 'above the closest synthetic stranger of the trial (docs/face-trial.md)')
        self.assertEqual(face.DEFAULTS['match'], line, 'face.py takes the default from the one place')
        self.assertEqual(face.settings()['match'], line)

    def test_every_default_lies_in_its_range_and_the_security_numbers_are_owner_only(self):
        for s in face_settings.SETTINGS:
            self.assertTrue(s.low <= s.default <= s.high, s.key)
        self.assertEqual(set(face_settings.OWNER_ONLY), {'match_line', 'match_margin', 'resembles_floor',
                                                         'adaptive_templates', 'days_without_sync_stop',
                                                         'days_without_contact_wipe', 'attestation_list_max_days',
                                                         'face_count_window_days',  # P310, the owner's agent on #458
                                                         'report_close_margin'})
        self.assertGreaterEqual(face_settings.BY_KEY['match_line'].low, 0.38, 'never below the trial’s danger zone')

    def test_values_out_of_range_are_refused_not_clamped(self):
        for stored in ({'match_line': 0.2}, {'match_line': 0.9}, {'reregistration_attempts': 1}, {'picks_before_block': 0},
                       {'hand_mark_review_percent': 101}, {'match_line': 'abc'}, {'reregistration_days': 2.5},
                       {'match_line': float('nan')}, {'adaptive_templates': 11}, {'identify_per_hour': 5}):
            with self.assertRaises(face_settings.SettingError, msg=stored):
                face_settings.resolve(stored)

    def test_the_rules_between_settings(self):
        with self.assertRaisesRegex(face_settings.SettingError, 'below the match line'):
            face_settings.resolve({'resembles_floor': 0.40, 'match_line': 0.40})
        with self.assertRaisesRegex(face_settings.SettingError, 'stop face marking before it wipes'):
            face_settings.resolve({'days_without_sync_stop': 3, 'days_without_contact_wipe': 2})

    def test_only_the_owner_changes_a_security_number(self):
        previous = dict(face_settings.DEFAULTS)
        with self.assertRaisesRegex(face_settings.SettingError, 'only the owner'):
            face_settings.validate(dict(previous, match_line=0.48), previous, owner=False)
        self.assertEqual(face_settings.validate(dict(previous, match_line=0.48), previous, owner=True)['match_line'], 0.48)
        # HR may change the operational numbers
        self.assertEqual(face_settings.validate(dict(previous, picks_before_block=4), previous, owner=False)
                         ['picks_before_block'], 4)

    def test_the_older_site_config_line_is_read_until_the_doctype_holds_one(self):
        self.assertEqual(face_settings.resolve({}, {'match': 0.41})['match_line'], 0.41)
        self.assertEqual(face_settings.resolve({}, {'match': 0.40})['match_line'], 0.45, 'the old default gives way')
        self.assertEqual(face_settings.resolve({'match_line': '0.44'}, {'match': 0.41})['match_line'], 0.44)
        self.assertEqual(face_settings.resolve({}, {'match': 0.1})['match_line'], face_settings.DEFAULTS['match_line'],
                         'an older value out of range is ignored, not used')
        self.assertEqual(face_settings.resolve({}, {'margin': 0.08})['match_margin'], 0.08)

    def test_the_doctype_mirrors_the_settings(self):
        definition = json.loads((HR / 'doctype/field_face_settings/field_face_settings.json').read_text(encoding='utf-8'))
        self.assertEqual((definition['issingle'], definition['track_changes']), (1, 1))
        fields = {f['fieldname']: f for f in definition['fields'] if f['fieldtype'] != 'Section Break'}
        self.assertEqual(set(fields), set(face_settings.BY_KEY))
        for key, s in face_settings.BY_KEY.items():
            self.assertEqual(float(fields[key]['default']), s.default, key)
            self.assertEqual(fields[key].get('permlevel', 0), 1 if s.owner_only else 0, key)
            self.assertIn(f'{s.low} to {s.high}', fields[key]['description'], key)
        writers = {(p['role'], p.get('permlevel', 0)) for p in definition['permissions'] if p.get('write')}
        self.assertIn(('System Manager', 1), writers)
        self.assertNotIn(('HR Manager', 1), writers)
        controller = (HR / 'doctype/field_face_settings/field_face_settings.py').read_text(encoding='utf-8')
        self.assertIn('face_settings.validate(stored, previous, is_owner(), held)', controller)  # P141: the owner is named on the server

    def test_settings_are_put_in_force_at_migrate_and_read_by_the_server(self):
        self.assertIn('face_settings.materialise()', source('setup'))
        rules_source = function('face_service', 'rules')
        self.assertIn("match=settings['match_line'], margin=settings['match_margin']", rules_source)

    def test_the_readme_lists_every_setting_with_its_default_and_range(self):
        readme = (HR / 'README.md').read_text(encoding='utf-8')
        for s in face_settings.SETTINGS:
            self.assertIn(f'`{s.key}`', readme, s.key)


def at(minutes):
    return NOW - timedelta(minutes=minutes)


class Attempts(unittest.TestCase):
    def standing(self, failures=(), picks=(), checks=(), **kw):
        return face_offline.standing(NOW, [at(m) for m in failures], [at(m) for m in picks],
                                     [at(m) for m in checks], rules(), **kw)

    def test_three_attempts_in_seven_days_the_last_an_hour_after_the_first_open_re_registration(self):
        s = self.standing(failures=(3 * 24 * 60, 24 * 60, 30))
        self.assertEqual(s['attempts'], 3)
        self.assertTrue(s['reregistration_open'])

    def test_tries_within_ten_minutes_are_one_attempt(self):
        s = self.standing(failures=(40, 38, 35, 31))
        self.assertEqual(s['attempts'], 1)
        self.assertFalse(s['reregistration_open'])

    def test_three_attempts_within_the_hour_do_not_open_it_and_say_when_one_could(self):
        s = self.standing(failures=(50, 30, 5))
        self.assertEqual(s['attempts'], 3)
        self.assertFalse(s['reregistration_open'])
        self.assertEqual(s['next_counts_at'], at(5) + timedelta(minutes=10))
        self.assertEqual(s['next_counts_in_minutes'], 5)
        self.assertEqual(s['reregistration_earliest_at'], at(50) + timedelta(hours=1))

    def test_attempts_older_than_the_window_or_before_a_recognition_do_not_count(self):
        self.assertEqual(self.standing(failures=(8 * 24 * 60, 30))['attempts'], 1)
        self.assertEqual(self.standing(failures=(3000, 2000, 30), cleared_at=at(100))['attempts'], 1)

    def test_picks_count_since_the_last_registration_and_block_at_the_limit(self):
        s = self.standing(picks=(9000, 5000, 3000, 2000, 30))
        self.assertTrue(s['pick_blocked'])
        self.assertFalse(self.standing(picks=(9000, 5000, 3000, 2000, 30), reset_at=at(9500 - 600))['pick_blocked'])
        self.assertFalse(self.standing(picks=(9000, 5000, 3000, 2000, 30), reset_at=at(2500))['pick_blocked'])

    def test_five_failed_checks_in_a_row_mean_mark_by_hand(self):
        # P155: in a row, with no minutes window (they were 10 minutes before)
        self.assertTrue(self.standing(checks=(9, 7, 5, 3, 1))['mark_by_hand'])
        self.assertTrue(self.standing(checks=(3 * 24 * 60, 15, 7, 5, 3))['mark_by_hand'], 'days apart still in a row')
        self.assertFalse(self.standing(checks=(7, 5, 3, 1))['mark_by_hand'])

    def test_the_numbers_are_settings(self):
        s = face_offline.standing(NOW, [at(200), at(100), at(1)], [], [], rules(reregistration_attempts=4))
        self.assertFalse(s['reregistration_open'])
        self.assertEqual(s['attempts_needed'], 4)

    def test_the_hand_marks_window_is_the_setting_p310(self):
        # Three hand marks 10, 9 and 1 days ago: outside the default 7 days two do not count; with 14 all three do.
        marks = [at(m * 24 * 60) for m in (10, 9, 1)]
        self.assertFalse(face_offline.standing(NOW, [], [], [], rules(), hand_marks=marks)['reregistration_open'])
        self.assertTrue(face_offline.standing(NOW, [], [], [], rules(face_count_window_days=14),
                                              hand_marks=marks)['reregistration_open'])
        self.assertEqual(face_offline.phone_limits(rules(face_count_window_days=14))['face_count_window_days'], 14)


class Picks(unittest.TestCase):
    def test_the_sops_table(self):
        r = rules()
        self.assertEqual(face_offline.pick_outcome(0.5, r), 'match')
        self.assertEqual(face_offline.pick_outcome(0.35, r), 'resembles')
        self.assertEqual(face_offline.pick_outcome(0.2, r), 'no_match')
        self.assertEqual(face_offline.pick_outcome(None, r), 'no_match')
        self.assertEqual(face_offline.pick_outcome(0.9, r, other_worker=True), 'other_worker')
        #                      accepted, to the PM, HR too, failed attempt
        self.assertEqual(face_offline.pick_effect('match'), (True, False, False, True))
        self.assertEqual(face_offline.pick_effect('resembles'), (True, False, False, True))
        self.assertEqual(face_offline.pick_effect('no_match'), (False, True, False, True))
        self.assertEqual(face_offline.pick_effect('other_worker'), (False, True, True, False))

    def test_whether_a_matching_pick_is_a_failed_attempt_is_one_named_switch(self):
        # The owner, 1 December 2026: every picked name counts as a failed attempt, a match included.
        self.assertIs(face_offline.MATCHING_PICK_IS_A_FAILED_ATTEMPT, True)
        self.assertEqual(source('face_offline').count('MATCHING_PICK_IS_A_FAILED_ATTEMPT'), 2, 'defined and used once')
        v = face_offline.recheck(claim('picked', 'A', picked_score=0.5), {'decision': 'none', 'score': 0.5}, rules())
        self.assertEqual((v['record'], v['failed_attempt'], v['pick']), (True, True, True))

    def test_the_phones_claim_is_checked(self):
        claim = face_offline.phone_claim({'phone': {'recognised': 'EMP-1', 'score': 0.61, 'live': 0.93}})
        self.assertEqual((claim['how'], claim['employee'], claim['score']), ('recognised', 'EMP-1', 0.61))
        claim = face_offline.phone_claim({'phone': {'recognised': 'EMP-2', 'picked': 'EMP-1', 'picked_score': 0.2}})
        self.assertEqual((claim['how'], claim['employee'], claim['recognised']), ('picked', 'EMP-1', 'EMP-2'))
        for bad in ({}, {'phone': {}}, {'phone': {'picked': 'A', 'by_hand': 'A'}}, {'phone': {'recognised': 'A', 'x': 1}},
                    {'phone': {'recognised': 'A', 'score': 2}}, {'phone': {'recognised': 'A', 'score': True}},
                    {'phone': {'recognised': 7}}):
            with self.assertRaises(RuleError, msg=bad):
                face_offline.phone_claim(bad)


def claim(how, employee, recognised=None, picked_score=None):
    return {'how': how, 'employee': employee, 'recognised': recognised if how != 'recognised' else employee,
            'score': None, 'picked_score': picked_score, 'live': None, 'model_id': 'm'}


class ReCheck(unittest.TestCase):
    r = rules()

    def test_phone_and_server_agree_on_a_recognition(self):
        v = face_offline.recheck(claim('recognised', 'A'), {'decision': 'match', 'employee': 'A', 'score': 0.6,
                                                             'registration_score': 0.55, 'live': 0.95}, self.r)
        self.assertEqual((v['result'], v['record'], v['to_pm'], v['clears'], v['chosen_by']),
                         ('agrees', True, False, True, 'matched'))
        self.assertTrue(v['adaptive'], 'a strong, live match updates the face')

    def test_no_self_update_unless_strong_live_and_close_to_the_registration(self):
        base = {'decision': 'match', 'employee': 'A', 'registration_score': 0.55, 'live': 0.95}
        for server in (dict(base, score=0.45), dict(base, score=0.6, live=None), dict(base, score=0.6, live=0.7),
                       dict(base, score=0.6, registration_score=0.39)):
            v = face_offline.recheck(claim('recognised', 'A'), server, self.r)
            self.assertTrue(v['record'], server)
            self.assertFalse(v['adaptive'], server)

    def test_disagreement_goes_to_the_project_manager_and_another_worker_to_hr(self):
        v = face_offline.recheck(claim('recognised', 'A'), {'decision': 'uncertain', 'employee': None, 'score': 0.41}, self.r)
        self.assertEqual((v['result'], v['record'], v['to_pm'], v['hr'], v['reason']),
                         ('disagrees', False, True, False, 'server_disagrees'))
        v = face_offline.recheck(claim('recognised', 'A'), {'decision': 'match', 'employee': 'B', 'score': 0.2}, self.r)
        self.assertEqual((v['to_pm'], v['hr'], v['reason']), (True, True, 'other_worker_recognised'))

    def test_a_picked_name_by_the_table_and_it_never_changes_a_face(self):
        cases = [(0.5, 0.5, ('agrees', True, False, True)), (0.33, 0.35, ('agrees', True, False, True)),
                 (0.1, 0.2, ('agrees', False, True, True)), (0.5, 0.1, ('disagrees', False, True, True))]
        for phone, server, expected in cases:
            v = face_offline.recheck(claim('picked', 'A', picked_score=phone),
                                     {'decision': 'none', 'employee': None, 'score': server}, self.r)
            self.assertEqual((v['result'], v['record'], v['to_pm'], v['failed_attempt']), expected, (phone, server))
            self.assertFalse(v['adaptive'])
            self.assertFalse(v['clears'])
            self.assertTrue(v['pick'])

    def test_another_worker_recognised_and_a_different_name_picked(self):
        v = face_offline.recheck(claim('picked', 'A', recognised='B', picked_score=0.5),
                                 {'decision': 'none', 'employee': None, 'score': 0.5}, self.r)
        self.assertEqual((v['record'], v['to_pm'], v['hr'], v['reason']), (False, True, True, 'other_worker_recognised'))
        v = face_offline.recheck(claim('picked', 'A', picked_score=0.5),
                                 {'decision': 'match', 'employee': 'B', 'score': 0.5}, self.r)
        self.assertEqual((v['record'], v['hr']), (False, True))

    def test_a_blocked_pick_and_a_mark_by_hand_go_to_the_project_manager(self):
        v = face_offline.recheck(claim('picked', 'A', picked_score=0.6), {'decision': 'none', 'score': 0.6}, self.r,
                                 pick_blocked=True)
        self.assertEqual((v['record'], v['to_pm'], v['reason']), (False, True, 'pick_blocked'))
        v = face_offline.recheck(claim('by_hand', 'A'), {'decision': 'match', 'employee': 'A', 'score': 0.9}, self.r)
        self.assertEqual((v['result'], v['record'], v['to_pm'], v['reason']), ('by_hand', False, True, 'marked_by_hand'))


class SelfUpdate(unittest.TestCase):
    def test_up_to_the_limit_the_oldest_replaced_first(self):
        items = []
        for i in range(5):
            items = face_offline.add_adaptive(items, [float(i), 1.0], f'2026-11-2{i}', 3)
        self.assertEqual([row['at'] for row in items], ['2026-11-22', '2026-11-23', '2026-11-24'])
        self.assertEqual(face_offline.add_adaptive(items, [1.0, 0.0], 'x', 0), [], 'the setting 0 switches it off')

    def test_the_registration_is_never_touched(self):
        add = function('face_service', 'add_adaptive')
        self.assertNotIn("'templates':", add.split('frappe.db.set_value')[1], 'only the self-update field is written')
        self.assertIn("'adaptive_templates'", add)
        recheck = function('face_offline', 'recheck')
        picked = recheck.split('# A picked name.')[1]
        self.assertNotIn('adaptive=True', picked)

    def test_matching_uses_registration_and_self_update_templates(self):
        self.assertIn("json.loads(decrypt(row.templates)) + [a['template'] for a in adaptive_of(row)]",
                      function('face_service', 'templates_of'))


class Watch(unittest.TestCase):
    """P155 (owner, 1 December 2026): one supervisor review, not two. The older picks watch is gone; the review of
    marks by hand (and picked names) in a rolling 7 days replaces it (tests/test_custom_hr_face_rules.py)."""

    def test_the_picks_watch_is_replaced_by_the_review(self):
        self.assertFalse(hasattr(face_offline, 'watch_exceeded'))
        self.assertNotIn('def watch(', source('face_sync'))
        self.assertNotIn('watch(', function('face_sync', 'after_pick'))
        self.assertEqual(face_offline.week_key(datetime(2026, 11, 30)), '2026-w49')

    def test_the_review_opens_an_exception(self):
        due = function('face_sync', 'supervisor_review_due')
        self.assertIn('attendance_exception.open_supervisor_review(', due)
        self.assertNotIn('text = ', due)

class OfflineTime(unittest.TestCase):
    def test_a_capture_some_days_old_is_accepted_but_marked_for_the_project_manager(self):
        device = NOW - timedelta(days=2)
        captured, gps, old = face_offline.offline_time(NOW, device, 0, device, 4)
        self.assertEqual((captured, old), (device, True))
        captured, gps, old = face_offline.offline_time(NOW, NOW - timedelta(hours=3), 30, NOW - timedelta(hours=3), 4)
        self.assertFalse(old)
        self.assertEqual(captured, NOW - timedelta(hours=3) + timedelta(seconds=30))

    def test_too_old_future_or_stale_location_is_refused(self):
        for device, gps, code in ((NOW - timedelta(days=5), NOW - timedelta(days=5), 'offline_too_old'),
                                  (NOW + timedelta(hours=1), NOW + timedelta(hours=1), 'time_future'),
                                  (NOW - timedelta(hours=1), NOW - timedelta(hours=2), 'location_old'),
                                  (None, NOW, 'time_needed')):
            with self.assertRaises(RuleError) as refused:
                face_offline.offline_time(NOW, device, 0, gps, 4)
            self.assertEqual(refused.exception.code, code)


class WipeReason(unittest.TestCase):
    """TM-S6 (owner, 6 December 2026): the phone is told why it wipes."""

    def state(self, granted, revoked):
        rules = {'days_without_sync_stop': 2, 'days_without_contact_wipe': 7}
        return face_offline.phone_state(granted, revoked, None, '2026-12-06 10:00:00', rules)

    def test_removed_phone_role_ended_and_kept(self):
        self.assertEqual((self.state(True, True)['wipe'], self.state(True, True)['wipe_reason']), (True, 'phone_removed'))
        self.assertEqual((self.state(False, True)['wipe'], self.state(False, True)['wipe_reason']),
                         (True, 'phone_removed'))
        self.assertEqual((self.state(False, False)['wipe'], self.state(False, False)['wipe_reason']),
                         (True, 'role_ended'))
        self.assertEqual((self.state(True, False)['wipe'], self.state(True, False)['wipe_reason']), (False, None))


class Deletion(unittest.TestCase):
    def test_only_two_reasons(self):
        self.assertEqual(face_offline.deletion_reason('employment_ended'), 'employment_ended')
        self.assertEqual(face_offline.deletion_reason('Wrong face found'), 'wrong_face')
        for bad in ('The worker withdrew consent', '', None, 'wrong'):
            with self.assertRaises(RuleError) as refused:
                face_offline.deletion_reason(bad)
            self.assertEqual(refused.exception.code, 'deletion_reason')

    def test_withdraw_blocks_a_wrong_face_records_who_and_tells_hr_and_the_pm(self):
        withdraw = function('face_service', 'withdraw')
        self.assertIn('face_offline.deletion_reason', withdraw)
        self.assertIn("block_face(employee, user, remarks) if code == 'wrong_face'", withdraw)
        self.assertIn("end_consent(employee, 'Ended',", withdraw)
        self.assertIn('hr_managers() + site_approvers(', withdraw)
        enrol = function('face_service', 'enrol')
        self.assertLess(enrol.index('blocked_faces('), enrol.index('enrolled_templates('))
        self.assertIn("'face_blocked'", enrol)
        self.assertIn("'hr_identity_check_needed'", enrol)
        self.assertIn("'employment_ended'", function('face_service', 'on_employee_update'))

    def test_re_registration_needs_an_open_request_and_the_failed_photos(self):
        enrol = function('face_service', 'enrol')
        self.assertIn('face_offline.registration_kind', enrol)
        self.assertIn("'reregistration_not_open'", function('face_offline', 'registration_kind'))
        self.assertIn('failed_probes(worker.name)', enrol)
        self.assertIn('face_offline.reregistration_photos_check', enrol)
        self.assertIn("'not_same_person'", function('face_offline', 'reregistration_photos_check'))
        confirm = function('face_service', 'may_confirm')
        # Owner, 1 December 2026: every kind is the project manager's only (no HR manager, no manager role).
        self.assertIn('return bool(site and teams.is_project_manager(site, user))', confirm)
        for other in ('CONFIRMER_ROLE', 'is_manager', 'get_roles'):
            self.assertNotIn(other, confirm)
        request = function('face_sync', '_request')
        self.assertIn("if not standing_now['reregistration_open']:", request)
        self.assertIn("'reregistration_not_open'", request)
        self.assertIn('may_request(user, site, supervisor, teams.department_of(employee))', request)
        self.assertIn('supervised_users(site, user)', function('face_sync', 'may_request'))


class Codes(unittest.TestCase):
    def test_every_face_refusal_carries_a_known_code(self):
        found = set()
        for module in ('face', 'face_service', 'face_phone', 'face_sync', 'face_offline'):
            text = source(module)
            self.assertNotIn('frappe.throw(', text.replace('frappe.throw(message', ''), module)
            for node in ast.walk(ast.parse(text)):
                if isinstance(node, ast.Call):
                    name = getattr(node.func, 'id', None) or getattr(node.func, 'attr', None)
                    if name in ('refuse', 'RuleError') and len(node.args) >= 2 and isinstance(node.args[1], ast.Constant):
                        found.add(node.args[1].value)
        unknown = found - set(face_offline.CODES)
        self.assertFalse(unknown, f'codes missing from face_offline.CODES and API.md: {sorted(unknown)}')
        api_doc = (HR / 'API.md').read_text(encoding='utf-8')
        for code in face_offline.CODES:
            self.assertIn(f'`{code}`', api_doc, code)


class Endpoints(unittest.TestCase):
    def test_writes_are_post_and_reads_get(self):
        tree = ast.parse(source('face_api'))
        methods = {n.name: ast.unparse(n.decorator_list[0]) for n in tree.body if isinstance(n, ast.FunctionDef)
                   and n.decorator_list}
        for name in ('face_phone_challenge', 'face_phone_register', 'face_phone_revoke', 'face_sync', 'face_download',
                     'face_phone_lift', 'face_unblock',
                     'face_reregistration_request'):
            self.assertIn("methods=['POST']", methods[name], name)
        for name in ('face_phone_status', 'face_standing', 'face_addon_manifest', 'face_addon_file'):
            self.assertIn("methods=['GET']", methods[name], name)

    def test_face_data_only_to_an_attested_phone_that_still_needs_it(self):
        download = function('face_phone', 'download')
        self.assertLess(download.index('if not allowed(doc):'), download.index('active_templates('))
        self.assertIn('face_crypto.seal(', download)
        register = function('face_phone', 'register')
        self.assertIn('attestation.verify(', register)
        self.assertIn('_take_challenge(user, device_id)', register)
        self.assertIn('face_crypto.key_can_receive(certificates[0])', register)
        self.assertIn("'phone_not_attested'", register)
        self.assertIn('needs_face_part(user)', function('face_phone', 'contact'))
        take = function('face_phone', '_take_challenge')
        self.assertLess(take.index('delete_value'), take.index('if not value'), 'a challenge is used once')

    def test_a_sync_sent_twice_counts_nothing_twice(self):
        self.assertIn("request_log.once('face_sync', request_id", function('face_sync', 'sync'))
        self.assertIn("frappe.db.get_value(QUEUE, {'capture_id': capture_id}", function('face_sync', '_capture'))
        # P158: a withdrawn hand mark (its ID moved aside) does not count as the same attempt; the behaviour is tested
        # in tests/test_custom_hr_face_recheck.py.
        self.assertIn("if attempt_id and frappe.db.exists(LOG, {'attempt_id': attempt_id, 'withdrawn': 0}):",
                      function('face_attempts', 'record'))
        attempt = json.loads((HR / 'doctype/field_face_attempt/field_face_attempt.json').read_text(encoding='utf-8'))
        self.assertTrue(next(f for f in attempt['fields'] if f['fieldname'] == 'attempt_id')['unique'])

    def test_the_new_records_are_written_only_by_the_service_and_hide_face_numbers(self):
        for name in ('field_face_phone', 'field_face_attempt', 'field_face_change', 'field_face_reregistration',
                     'blocked_face'):
            folder = HR / 'doctype' / name
            definition = json.loads((folder / f'{name}.json').read_text(encoding='utf-8'))
            self.assertFalse(any(p.get(k) for p in definition['permissions'] for k in ('write', 'create', 'delete')),
                             name)
            self.assertIn('ControlledDocument', (folder / f'{name}.py').read_text(encoding='utf-8'))
            for field in definition['fields']:
                if field['fieldname'] in ('templates', 'probe'):
                    self.assertEqual((field['permlevel'], field['hidden']), (1, 1), name)
        enrolment = {f['fieldname']: f for f in json.loads((HR / 'doctype/field_face_enrolment/field_face_enrolment.json')
                                                           .read_text(encoding='utf-8'))['fields']}
        self.assertEqual(enrolment['adaptive_templates']['permlevel'], 1)


class Crypto(unittest.TestCase):
    """The face download format (API.md), sealed and opened as the phone would."""

    def setUp(self):
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ec, rsa
        self.ser = serialization
        self.rsa = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.ec = ec.generate_private_key(ec.SECP256R1())

    def spki(self, key):
        return key.public_key().public_bytes(self.ser.Encoding.DER, self.ser.PublicFormat.SubjectPublicKeyInfo)

    def test_rsa_and_ec_round_trip(self):
        for key, alg in ((self.rsa, face_crypto.RSA_ALG), (self.ec, face_crypto.EC_ALG)):
            envelope = face_crypto.seal(b'{"workers":[]}', self.spki(key), b'aad-1')
            self.assertEqual((envelope['format'], envelope['alg']), (face_crypto.FORMAT, alg))
            self.assertEqual(face_crypto.open_sealed(envelope, key), b'{"workers":[]}')
            self.assertEqual(len(face_crypto.unb64(envelope['nonce'])), 12)

    def test_tampering_or_another_context_fails(self):
        from cryptography.exceptions import InvalidTag
        envelope = face_crypto.seal(b'secret numbers', self.spki(self.ec), b'phone-1|7|')
        ciphertext = face_crypto.unb64(envelope['ciphertext'])  # one bit flipped: always a change
        for change in ({'aad': face_crypto.b64(b'phone-2|7|')},
                       {'ciphertext': face_crypto.b64(bytes([ciphertext[0] ^ 1]) + ciphertext[1:])}):
            with self.assertRaises(InvalidTag):
                face_crypto.open_sealed(dict(envelope, **change), self.ec)

    def test_only_keys_we_can_seal_to(self):
        from cryptography.hazmat.primitives.asymmetric import ec, rsa
        for key in (rsa.generate_private_key(public_exponent=65537, key_size=1024), ec.generate_private_key(ec.SECP384R1())):
            with self.assertRaises(face_crypto.KeyUnsupported):
                face_crypto.seal(b'x', self.spki(key), b'')
        with self.assertRaises(face_crypto.KeyUnsupported):
            face_crypto.load_public_key(b'not a key')

    def test_templates_are_float32_little_endian(self):
        template = [math.sin(i) for i in range(512)]
        packed = face_crypto.pack_template(template)
        self.assertEqual(len(face_crypto.unb64(packed)), 2048)
        self.assertTrue(all(abs(a - b) < 1e-6 for a, b in zip(face_crypto.unpack_template(packed), template)))


# ---- certificates with a KeyDescription, for the key-purpose check ----

def _len(n):
    if n < 0x80:
        return bytes([n])
    body = n.to_bytes((n.bit_length() + 7) // 8, 'big')
    return bytes([0x80 | len(body)]) + body


def tlv(tag, content):
    return tag + _len(len(content)) + content


def integer(v):
    return tlv(b'\x02', v.to_bytes(max(1, (v.bit_length() + 8) // 8), 'big', signed=True))


def explicit(number, inner):
    return tlv(bytes([0xA0 | number]), inner)


def key_description(purposes, paddings=(), digests=()):
    hardware = [explicit(1, tlv(b'\x31', b''.join(integer(p) for p in purposes)))]
    if digests:
        hardware.append(explicit(5, tlv(b'\x31', b''.join(integer(d) for d in digests))))
    if paddings:
        hardware.append(explicit(6, tlv(b'\x31', b''.join(integer(p) for p in paddings))))
    return tlv(b'\x30', integer(200) + tlv(b'\x0a', b'\x01') + integer(200) + tlv(b'\x0a', b'\x01')
               + tlv(b'\x04', b'challenge') + tlv(b'\x04', b'') + tlv(b'\x30', b'') + tlv(b'\x30', b''.join(hardware)))


def leaf(key, description):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.x509.oid import NameOID
    from erpnext_drive_integrations.custom_hr import attestation
    name = x509.Name([x509.NameAttribute(NameOID.SERIAL_NUMBER, 'leaf')])
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(3)
            .not_valid_before(datetime(2026, 1, 1, tzinfo=timezone.utc))
            .not_valid_after(datetime(2036, 1, 1, tzinfo=timezone.utc))
            .add_extension(x509.UnrecognizedExtension(attestation.KEY_DESCRIPTION_OID, description), critical=False)
            .sign(key if hasattr(key, 'sign') else key, hashes.SHA256()))
    return cert.public_bytes(serialization.Encoding.DER)


class KeyPurposes(unittest.TestCase):
    """attestation.verify does not check what the key may do; the face download needs a key that can open it."""

    def test_an_rsa_key_must_decrypt_with_oaep_and_sha256(self):
        from cryptography.hazmat.primitives.asymmetric import rsa
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.assertEqual(face_crypto.key_can_receive(leaf(key, key_description((1,), paddings=(2,), digests=(4,)))),
                         (True, None))
        self.assertFalse(face_crypto.key_can_receive(leaf(key, key_description((2, 3))))[0], 'a signing key')
        self.assertFalse(face_crypto.key_can_receive(leaf(key, key_description((1,), paddings=(1,), digests=(4,))))[0])

    def test_an_ec_key_must_agree_keys(self):
        from cryptography.hazmat.primitives.asymmetric import ec
        key = ec.generate_private_key(ec.SECP256R1())
        self.assertEqual(face_crypto.key_can_receive(leaf(key, key_description((6,)))), (True, None))
        self.assertFalse(face_crypto.key_can_receive(leaf(key, key_description((2, 3))))[0])
        self.assertFalse(face_crypto.key_can_receive(b'not a certificate')[0])

    def test_googles_sample_chain_holds_a_signing_key_and_is_refused(self):
        from cryptography import x509
        from cryptography.hazmat.primitives import serialization
        text = (ROOT / 'tests' / 'attestation' / 'google-sample-ec-tee-chain.txt').read_text(encoding='utf-8')
        first = text[text.index('-----BEGIN CERTIFICATE-----'):text.index('-----END CERTIFICATE-----') + 25]
        der = x509.load_pem_x509_certificate(first.encode()).public_bytes(serialization.Encoding.DER)
        ok, why = face_crypto.key_can_receive(der)
        self.assertFalse(ok)
        self.assertIn('key agreement', why)


if __name__ == '__main__':
    unittest.main()
