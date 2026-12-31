"""P416: the rules of the daily attendance closing, and that every path is wired to them. What needs a real Frappe (who may enter, two
people at once, leave, payroll, the late mark) is tried on a real site by tools/new_site/closing.py."""
import json
import re
import unittest
from datetime import date, datetime, time
from pathlib import Path

from erpnext_drive_integrations.custom_hr import closing_rules as r

ROOT = Path(__file__).resolve().parents[1]
HR = ROOT / 'erpnext_drive_integrations/custom_hr'
DAY = date(2026, 12, 28)
MORNING, EVENING, NIGHT = ('Morning', time(8), time(16)), ('Evening', time(16), time(23)), ('Night', time(22), time(6))


def at(day, hour, minute=0):
    return datetime(2026, 12, day, hour, minute)


class When(unittest.TestCase):
    def test_after_the_last_shift_a_night_shift_counts_for_the_day_it_began(self):
        self.assertEqual(r.day_ends(DAY, [MORNING, EVENING]), at(28, 23))
        self.assertEqual(r.day_ends(DAY, [NIGHT, MORNING]), at(29, 6))
        self.assertEqual(r.day_ends(DAY, [('Round', time(8), time(8))]), at(29, 8))
        self.assertEqual(r.day_ends(DAY, []), at(29, 0), 'no shift: midnight')

    def test_in_the_morning_and_never_before_the_last_shift_is_over_for_its_hours(self):
        night = lambda hour, minute=0: [MORNING, ('Night', time(22), time(hour, minute))]
        self.assertEqual(r.closes_at(DAY, [MORNING], 2, 9), at(29, 9), 'a day shift: not the same evening')
        self.assertEqual(r.closes_at(DAY, [MORNING, EVENING], 2, 9), at(29, 9), 'not at one in the night')
        self.assertEqual(r.closes_at(DAY, [], 2, 9), at(29, 9), 'no shift')
        self.assertEqual(r.closes_at(DAY, night(6), 2, 9), at(29, 9))
        self.assertEqual(r.closes_at(DAY, night(7), 2, 9), at(29, 9), 'over exactly then')
        self.assertEqual(r.closes_at(DAY, night(7, 30), 2, 9), at(29, 9, 30))
        self.assertEqual(r.closes_at(DAY, night(10, 30), 2, 9), at(29, 12, 30))
        self.assertEqual(r.closes_at(DAY, night(6), 2, 7), at(29, 8), 'an earlier morning still waits for the hours')
        self.assertEqual(r.closes_at(DAY, night(6), 0, 5), at(29, 6))

    def test_a_day_is_closed_once_and_a_missed_run_is_made_up(self):
        due = lambda now, closed=(): r.days_to_close(now, date(2026, 12, 26), set(closed), [MORNING], 2, 9)
        self.assertEqual(due(at(27, 8, 59)), [], 'the evening and the night before')
        self.assertEqual(due(at(27, 9)), [date(2026, 12, 26)], 'a Saturday, on Sunday morning')
        self.assertEqual(due(at(29, 9)), [date(2026, 12, d) for d in (26, 27, 28)])
        self.assertEqual(due(at(29, 9), [date(2026, 12, 26), DAY]), [date(2026, 12, 27)])
        self.assertEqual(due(at(29, 9), [date(2026, 12, d) for d in (26, 27, 28)]), [], 'listed before the update: not again')

    def test_nothing_before_the_first_day(self):
        self.assertEqual(r.days_to_close(at(29, 18), date(2026, 12, 29), set(), [MORNING], 2, 9), [])

    def test_the_hr_head_the_next_day_and_never_before_hr_had_time(self):
        self.assertEqual(r.head_told_from(DAY, at(29, 9), 12), at(29, 12))
        self.assertEqual(r.head_told_from(DAY, at(29, 11, 30), 12), at(29, 12), 'a night shift that ended at 9:30')
        self.assertEqual(r.head_told_from(DAY, at(29, 12), 12), at(30, 12))
        self.assertEqual(r.head_told_from(DAY, at(29, 12, 30), 12), at(30, 12), 'a night shift that ended at 10:30')
        self.assertEqual(r.head_told_from(DAY, at(30, 9), 12), at(31, 12), 'a list made late after a stop')

    def test_the_morning_is_always_before_the_hr_heads_hour(self):
        from erpnext_drive_integrations.custom_hr import app_settings as a
        morning, head = a.BY_KEY[r.FROM_HOUR], a.BY_KEY[r.HEAD_HOUR]
        self.assertEqual((morning.default, morning.low, morning.high, morning.phone), (9, 5, 11, False))
        self.assertEqual((head.default, head.low, head.high), (12, 12, 23))
        self.assertLess(morning.high, head.low, 'no two values that may be saved contradict each other')
        for value in ('9.5', '9:30'):
            with self.assertRaises(a.SettingError):
                a.check(morning, value)


class Members(unittest.TestCase):
    """The member list as it stood when the shift began, from Frappe's saved versions of the site."""
    now = {'r1': ('kept@x', 1), 'r2': ('new@x', 1), 'r3': ('off@x', 0), 'r4': ('renamed@x', 1)}

    def test_taken_back_through_the_history(self):
        row = lambda name, user, enabled=1: ['members', {'name': name, 'user': user, 'enabled': enabled}]
        changes = [{'removed': [row('r9', 'gone@x')], 'changed': [['site_name', 'A', 'B']]},
                   {'added': [row('r2', 'new@x')], 'row_changed': [['members', 2, 'r3', [['enabled', 1, 0]]]]},
                   {'row_changed': [['members', 3, 'r4', [['user', 'first@x', 'renamed@x']]], ['assets', 0, 'r1', [['enabled', 0, 1]]]]}]
        self.assertEqual(r.members_then(self.now, []), {'kept@x', 'new@x', 'renamed@x'}, 'nothing changed since')
        self.assertEqual(r.members_then(self.now, changes[:1]), {'kept@x', 'new@x', 'renamed@x', 'gone@x'}, 'taken off since')
        self.assertEqual(r.members_then(self.now, changes), {'kept@x', 'gone@x', 'off@x', 'first@x'})
        self.assertEqual(self.now['r3'], ('off@x', 0), 'the rows of now stay as they are')

    def test_an_old_name_that_is_no_user_and_a_history_that_cannot_be_read(self):
        renamed = [{'row_changed': [['members', 3, 'r4', [['user', 'First Person', 'renamed@x']]]]}]
        self.assertIn('renamed@x', r.members_then(self.now, renamed, lambda user: '@' in user))
        broken = [None, {'removed': [['members', {'name': 'r9', 'user': 'gone@x', 'enabled': 'x'}]], 'added': ['members', 5]}]
        with self.assertRaises((TypeError, ValueError, KeyError, AttributeError)):
            r.members_then(self.now, broken)
        self.assertEqual(r.members_any(self.now, broken), {'kept@x', 'new@x', 'renamed@x', 'gone@x'})

    def test_who_was_new_then(self):
        self.assertTrue(r.new_then(DAY, at(28, 11), date(2020, 1, 1)), 'the record was made that day')
        self.assertTrue(r.new_then(DAY, at(1, 0), date(2026, 12, 20)), 'joined this month')
        self.assertFalse(r.new_then(DAY, at(27, 23), date(2020, 1, 1)) or r.new_then(DAY, at(1, 0), None))

    def test_a_row_put_on_and_taken_off_since_was_never_there_and_one_written_anew_was(self):
        row = ['members', {'name': 'r9', 'user': 'short@x', 'enabled': 1}]
        self.assertNotIn('short@x', r.members_then(self.now, [{'removed': [row]}, {'added': [row]}]))
        anew = {'removed': [['members', {'name': 'old', 'user': 'new@x', 'enabled': 1}]], 'added': [['members', {'name': 'r2', 'user': 'new@x', 'enabled': 1}]]}
        self.assertEqual(r.members_then(self.now, [anew]), r.members_then(self.now, []))


class WhoseSite(unittest.TestCase):
    starts = {'A': at(28, 8), 'B': at(28, 9), 'NONE': None}

    def site(self, *history, named=None):
        return r.site_on(DAY, history, self.starts, named)

    def test_where_the_team_belonged_when_the_first_shift_began(self):
        self.assertEqual(self.site((at(1, 0), 'A')), 'A')
        self.assertEqual(self.site((at(1, 0), 'A'), (at(28, 7, 30), 'B')), 'B', 'moved before work began')
        self.assertEqual(self.site((at(1, 0), 'A'), (at(28, 12), 'B')), 'A', 'moved at noon')
        self.assertEqual(self.site((at(1, 0), 'A'), (at(29, 0), 'B')), 'A', 'moved the day after')
        self.assertEqual(self.site((at(28, 11), 'A')), 'A', 'the first team, that day')
        self.assertEqual(self.site((at(1, 0), 'NONE'), (at(28, 12), 'A')), 'A')

    def test_without_a_team_the_site_on_the_record(self):
        self.assertEqual(self.site(named='A'), 'A')
        self.assertEqual(self.site((at(29, 0), 'B'), named='A'), 'A')
        self.assertIsNone(self.site())

    def test_who_was_to_work(self):
        self.assertTrue(r.employed_on(DAY, 'Active', date(2026, 12, 28), None))
        self.assertFalse(r.employed_on(DAY, 'Active', date(2026, 12, 29), None))
        self.assertTrue(r.employed_on(DAY, 'Left', date(2026, 1, 1), DAY), 'the last day')
        self.assertFalse(r.employed_on(DAY, 'Left', date(2026, 1, 1), date(2026, 12, 27)))
        self.assertFalse(r.employed_on(DAY, 'Left', None, None))
        self.assertFalse(r.employed_on(DAY, 'Inactive', None, None))


class TheDayNow(unittest.TestCase):
    def test_nothing_is_missing_never_absent(self):
        self.assertEqual(r.judge(), dict(state='missing', waits_for=None, status=None, settled_by=None))
        source = (HR / 'attendance_closing.py').read_text(encoding='utf-8')
        self.assertNotIn('ABSENT', source, 'the machine marks nobody absent')

    def test_a_draft_or_returned_mark_was_never_sent(self):
        waits = {state: r.entry_waits(state, False) for state in ('Draft', 'Returned', 'Cancelled', 'Rejected', 'Pending Verification', 'Submitted', 'Verified', 'Approved')}
        self.assertEqual({k: v for k, v in waits.items() if v}, {'Pending Verification': 'verification', 'Submitted': 'approval', 'Verified': 'approval'})
        self.assertEqual(r.entry_waits('Submitted', True), 'hr_confirmation')

    def test_what_settles_it(self):
        day = lambda **k: (lambda d: (d['state'], d['status'], d['settled_by']))(r.judge(**k))
        self.assertEqual(day(attendance=dict(name='A', status='Absent'), by_hr='A'), ('settled', 'Absent', 'hr'))
        self.assertEqual(day(attendance=dict(name='A', status='Present', custom_field_entry='E')), ('settled', 'Present', 'mark'))
        self.assertEqual(day(attendance=dict(name='A', status='On Leave', leave_application='L')), ('settled', 'On Leave', 'leave'))
        self.assertEqual(day(attendance=dict(name='A', status='Work From Home')), ('settled', 'Present', 'other'))
        self.assertEqual(day(leave='L'), ('settled', 'On Leave', 'leave'))
        self.assertEqual(day(day_off=True), ('settled', None, 'other'))
        self.assertEqual(day(waits='approval', day_off=True), ('waiting', None, None), 'worked on a day off: still decided')

    def why(self, now=None, **changed):
        known = dict(hr=True, allowed_here=True, employed=True, own=None, paid=False)
        return r.why_not(now or r.judge(), **{**known, **changed})

    def test_who_may_enter(self):
        self.assertIsNone(self.why())
        self.assertEqual(self.why(hr=False), 'look_only')
        self.assertEqual(self.why(own='own_record'), 'own_record')
        self.assertEqual(self.why(employed=False), 'not_active')
        self.assertEqual(self.why(paid=True), 'payroll_done')
        self.assertEqual(self.why(allowed_here=False), 'computer_only')
        self.assertEqual(self.why(r.judge(waits='approval')), 'waiting')
        self.assertEqual(self.why(r.judge(leave='L')), 'settled')

    def test_the_day_of_hr_and_ones_own_workers(self):
        heads, hr = {'head'}, {'head', 'exec', 'exec2'}
        who = lambda user, mine=False, hr_person=None, heads=heads, hr=hr: r.another_hr(user, mine, hr_person, heads, hr)
        self.assertIsNone(who('exec'), 'a worker')
        self.assertEqual(who('exec', mine=True), 'own_record', 'a worker they marked, or of their own team')
        self.assertEqual(who('exec', mine=True, hr={'exec'}, heads=set()), 'nobody_else')
        self.assertEqual(who('exec2', hr_person='exec'), 'own_record', 'an HR Exec does not enter another one')
        self.assertIsNone(who('head', hr_person='exec'))
        self.assertIsNone(who('exec', hr_person='head'), 'the day of the HR Head: any other HR person')
        self.assertEqual(who('head', mine=True, hr_person='head'), 'own_record')
        self.assertEqual(who('head', mine=True, hr_person='head', hr={'head'}), 'nobody_else')
        self.assertEqual(who('exec2', hr_person='exec', heads=set(), hr={'exec', 'exec2'}), 'nobody_else', 'no HR Head')

    def test_a_request_or_leave_that_wrote_over_hrs_entry_is_not_hrs_any_more(self):
        day = lambda status: r.judge(attendance=dict(name='A', status=status), by_hr='A', entered='Absent')['settled_by']
        self.assertEqual((day('Absent'), day('Present')), ('hr', 'other'))

    def test_hr_puts_only_its_own_entry_right(self):
        mine = r.judge(attendance=dict(name='A', status='Absent'), by_hr='A')
        self.assertIsNone(self.why(mine))
        self.assertEqual(self.why(mine, paid=True), 'payroll_done')
        self.assertEqual(self.why(r.judge(attendance=dict(name='A', status='Absent'), by_hr='B')), 'settled')


class TheList(unittest.TestCase):
    def test_open_rows_and_unseen_late_marks_without_a_choice(self):
        self.assertTrue(r.shown('missing', None, False) and r.shown('waiting', '', False) and r.shown('settled', None, True))
        self.assertFalse(r.shown('settled', None, False) or r.shown('missing', 'late', False) or r.shown('waiting', 'missing', True))
        self.assertTrue(r.late_open({'late_entry': 'E'}))
        self.assertFalse(r.late_open({'late_entry': 'E', 'late_seen_at': 'now'}) or r.late_open({}))

    def test_the_numbers_of_a_day(self):
        row = lambda state, late=None, day='2026-12-28': dict(day=day, site='A', site_label='Site A', closed_at='x', state=state, late_mark=late)
        got = r.summaries([row('missing'), row('missing'), row('waiting'), row('settled', {'seen': False}), row('settled', {'seen': True}), row('missing', day='2026-12-27')])
        self.assertEqual([(d['day'], d['missing'], d['waiting'], d['late']) for d in got], [('2026-12-27', 1, 0, 0), ('2026-12-28', 2, 1, 1)])

    def test_a_notice_names_nobody_and_every_field_is_documented(self):
        self.assertEqual(r.list_text('Site A', '28-Dec-26', 3, 1), 'Site A, 28-Dec-26: 3 without attendance, 1 waiting for approval.')
        section = (HR / 'API.md').read_text(encoding='utf-8').split('### The daily attendance closing')[1].split('\n### ')[0]
        for word in ('name revision day employee employee_name site site_label state waits_for status settled_by settled_by_name settled_at reason head_told_at late_mark left_out '
                     'may_enter why_not supervisor_name days rows more hr statuses leave_types').split() + [
                     r.LOOK_ONLY, r.OWN, r.NOBODY_ELSE, r.PAID, r.NOT_ACTIVE, r.COMPUTER_ONLY, r.VERIFICATION, r.APPROVAL, r.HR_CONFIRMATION, r.FACE_CHECK]:
            self.assertIn(f'`{word}`', section)
        source = (HR / 'attendance_closing.py').read_text(encoding='utf-8')
        for code in set(re.findall(r"service\.stop\([^)]*?'([a-z_]+)'(?:, frappe\.\w+)?\)", source, re.S)):
            self.assertIn(f'`{code}`', section)


class Wired(unittest.TestCase):
    def body(self, module, name):
        return (HR / module).read_text(encoding='utf-8').split(f'def {name}(')[1].split('\ndef ')[0]

    def test_every_way_a_mark_is_sent_asks_for_the_late_mark_before_anybody_decides(self):
        for name, later in (('submit_entry', "mark_verified(doc, user, 'Engineer capture')"), ('self_capture', 'notify_hr_confirmers(doc,user)'),
                            ('wfh_check_in', 'approve_without_review(doc,own_site_approver)'), ('self_correct', 'notify_approvers('), ('wfh_correct', 'notify_approvers(')):
            body = self.body('service.py', name)
            self.assertEqual(body.count('attendance_closing.late(doc)'), 1, name)
            self.assertLess(body.index('attendance_closing.late(doc)'), body.index(later), name)

    def test_the_phone_only_with_the_owners_word(self):
        body = self.body('attendance_closing.py', 'enter')
        self.assertLess(body.index('_allowed_here()'), body.index('presence.guard('))
        from erpnext_drive_integrations.custom_hr import app_settings as a
        setting = a.BY_KEY['attendance_closing_on_phone']
        self.assertEqual((setting.default, setting.owner_only), ('no', True))
        with self.assertRaises(a.SettingError) as refused:
            a.validate({'attendance_closing_on_phone': 'yes'}, owner=False)
        self.assertEqual(refused.exception.code, 'owner_only')
        for key, low, high in (('attendance_closing_hours', 0, 12), ('attendance_closing_from_hour', 5, 11), ('attendance_closing_head_hour', 12, 23)):
            for value in (low - 1, high + 1):
                with self.assertRaises(a.SettingError):
                    a.validate({key: value}, owner=True)

    def test_the_hr_heads_do_not_wait_for_the_long_look_and_only_a_look_that_ran_counts(self):
        body = self.body('attendance_closing.py', 'run')
        self.assertLess(body.index('_tell_heads(now)'), body.index('_add_later('))
        self.assertLess(body.index('if not daily or not known:'), body.index('set_default(LOOKED'))
        self.assertIn('daily = now.hour >= from_hour and (', body, 'and nobody hears of an addition at night')

    def test_the_person_is_locked_before_the_row(self):
        body = self.body('attendance_closing.py', '_locked_row')
        self.assertLess(body.index('FOR UPDATE'), body.index('service.lock_doc('))

    def test_who_entered_it_and_why_are_hrs_to_read(self):
        source = (HR / 'setup.py').read_text(encoding='utf-8')
        for field in ('custom_entered_by_hr', 'custom_entry_reason', 'custom_closing_row'):
            self.assertIn(f"dict(fieldname='{field}',permlevel=1,", source)
        fields = {f['fieldname']: f for f in json.loads((HR / 'doctype/field_missing_attendance/field_missing_attendance.json').read_text(encoding='utf-8'))['fields']}
        for field in ('entered_by', 'late_seen_by', 'supervisor', 'reason'):
            self.assertEqual(fields[field]['permlevel'], 1, field)

    def test_nobody_makes_or_cancels_their_own_attendance(self):
        self.assertIn('_refuse_own(doc.employee', self.body('guards.py', 'before_validate_attendance'))
        self.assertIn('_refuse_own(old.employee)', self.body('guards.py', 'before_cancel_attendance'))
        self.assertIn('hr_writes.own(row.employee', self.body('guards.py', '_check_other_halves'))

    def test_hr_asks_for_a_leave_the_same_way_everywhere(self):
        self.assertIn('return ask_leave(require_hr(), employee, parsed(payload), reason)', self.body('hr_writes.py', 'leave_apply'))
        self.assertIn('hr_writes.ask_leave(', self.body('attendance_closing.py', '_ask_leave'))

    def test_the_records_are_written_by_the_server_only(self):
        for name in ('field_missing_attendance', 'field_day_closing'):
            data = json.loads((HR / f'doctype/{name}/{name}.json').read_text(encoding='utf-8'))
            for rule in data['permissions']:
                self.assertFalse({'write', 'create', 'delete', 'submit', 'cancel', 'share', 'export'} & set(rule), rule)
                self.assertIn(rule['role'], ('HR User', 'HR Manager', 'Field Attendance Approver'))
            self.assertTrue(all(field.get('read_only') for field in data['fields']))
            self.assertIn('(ControlledDocument)', (HR / f'doctype/{name}/{name}.py').read_text(encoding='utf-8'))
        fields = json.loads((HR / 'doctype/field_missing_attendance/field_missing_attendance.json').read_text(encoding='utf-8'))
        [reason] = [f for f in fields['fields'] if f['fieldname'] == 'reason']
        self.assertEqual(reason['permlevel'], 1)
        self.assertNotIn('Field Attendance Approver', [p['role'] for p in fields['permissions'] if p.get('permlevel') == 1])


if __name__ == '__main__':
    unittest.main()
