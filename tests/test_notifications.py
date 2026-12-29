"""The notification service's rules (P108): kinds, channels, one record per person and thing, and reminders.

Offline; the rules have no Frappe in them. Owner, 27 November 2026: approvals alert round the clock; a waiting
decision is reminded every 4 hours, but only between 07:00 and 21:00; alerts carry no content.
"""
import datetime
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from erpnext_drive_integrations.notifications import rules  # noqa: E402


def at(day, hour, minute=0):
    return datetime.datetime(2026, 11, day, hour, minute)


class Channels(unittest.TestCase):
    def test_a_decision_goes_to_the_phone_and_information_to_the_inbox_only(self):
        self.assertEqual(rules.channels(rules.DECIDE, has_phone=True), ['phone'])
        for has_phone in (True, False):
            self.assertEqual(rules.channels(rules.INFORM, has_phone=has_phone), ['inbox'],
                             'information is read in the Inbox and nowhere else: no chat room, no mail, no phone')

    def test_work_goes_to_the_phone_with_the_normal_sound_and_only_a_decision_rings(self):
        self.assertEqual(rules.channels(rules.WORK, has_phone=True), ['phone'])
        self.assertEqual(rules.channels(rules.WORK, has_phone=False), ['mail'])
        self.assertEqual(rules.phone_fields(rules.DECIDE), {'needs': 'decide', 'sound': 'ring'})
        self.assertEqual(rules.phone_fields(rules.WORK), {'needs': 'work', 'sound': 'normal'})
        self.assertEqual(rules.phone_fields(rules.INFORM), {'needs': 'inform', 'sound': 'silent'})
        self.assertEqual([kind for kind in rules.KINDS if rules.phone_fields(kind)['sound'] == 'ring'],
                         ['decide'], 'only a decision rings')
        with self.assertRaises(rules.RuleError):
            rules.phone_fields('urgent')

    def test_work_and_decisions_stay_open_and_information_does_not(self):
        self.assertEqual([rules.waits(kind) for kind in (rules.DECIDE, rules.WORK, rules.INFORM)],
                         [True, True, False])
        with self.assertRaises(rules.RuleError):
            rules.waits('urgent')

    def test_mail_is_the_fallback(self):
        self.assertEqual(rules.channels(rules.DECIDE, has_phone=False), ['mail'])

    def test_a_notice_is_mailed_once_unread_after_four_hours_in_day_hours(self):
        due = rules.notice_mail_due
        self.assertFalse(due(at(27, 12, 59), at(27, 9)))
        self.assertTrue(due(at(27, 13), at(27, 9)))
        self.assertFalse(due(at(27, 13), at(27, 9), read_at=at(27, 10)), 'read in the Inbox')
        self.assertFalse(due(at(27, 13), at(27, 9), mailed_at=at(27, 13)), 'mailed once')
        self.assertFalse(due(at(27, 21), at(27, 9)), 'never from 21:00')
        self.assertFalse(due(at(29, 9, 1), at(27, 9)), 'not when older than two days')
        rows = [dict(user='a@x', waiting_since=at(27, 9, 30), name='2'), dict(user='a@x', waiting_since=at(27, 9),
                                                                             name='1'),
                dict(user='b@x', waiting_since=at(27, 12), name='3')]
        self.assertEqual({u: [r['name'] for r in rs] for u, rs in rules.notices_to_mail(at(27, 14), rows).items()},
                         {'a@x': ['1', '2']}, 'per person, oldest first; b@x has waited only 2 hours')

    def test_an_unknown_kind_is_refused(self):
        with self.assertRaises(rules.RuleError):
            rules.channels('urgent', True)

    def test_one_record_per_kind_thing_and_person(self):
        key = rules.record_key(rules.DECIDE, 'Leave Application', 'HR-LAP-0001', 'a@example.net')
        self.assertEqual(key, rules.record_key(rules.DECIDE, 'Leave Application', 'HR-LAP-0001', 'a@example.net'))
        self.assertNotEqual(key, rules.record_key(rules.DECIDE, 'Leave Application', 'HR-LAP-0001', 'b@example.net'))
        self.assertNotEqual(key, rules.record_key(rules.INFORM, 'Leave Application', 'HR-LAP-0001', 'a@example.net'))
        for bad in (('decide', '', 'x', 'u'), ('decide', 'd', '', 'u'), ('decide', 'd', 'x', ''), ('other', 'd', 'x', 'u')):
            with self.assertRaises(rules.RuleError):
                rules.record_key(*bad)


class Reminders(unittest.TestCase):
    def test_four_hours_after_it_started_waiting_inside_the_day(self):
        self.assertEqual(rules.next_reminder(at(27, 9)), at(27, 13))
        self.assertEqual(rules.next_reminder(at(27, 16, 59)), at(27, 20, 59))

    def test_what_starts_at_night_is_first_reminded_at_seven(self):
        self.assertEqual(rules.next_reminder(at(27, 22)), at(28, 7), '22:00 + 4 h is 02:00: wait for 07:00')
        self.assertEqual(rules.next_reminder(at(27, 23, 30)), at(28, 7))
        self.assertEqual(rules.next_reminder(at(28, 1)), at(28, 7))

    def test_four_hours_later_wins_when_that_is_after_seven(self):
        self.assertEqual(rules.next_reminder(at(28, 5)), at(28, 9), 'whichever is later: 07:00 or four hours on')
        self.assertEqual(rules.next_reminder(at(28, 3)), at(28, 7))

    def test_nothing_is_sent_from_nine_in_the_evening(self):
        self.assertEqual(rules.next_reminder(at(27, 17)), at(28, 7), '17:00 + 4 h is 21:00, which is already night')
        self.assertEqual(rules.next_reminder(at(27, 18)), at(28, 7))

    def test_after_a_reminder_the_next_one_is_four_hours_on(self):
        self.assertEqual(rules.next_reminder(at(27, 22), last_reminder=at(28, 7)), at(28, 11))
        self.assertEqual(rules.next_reminder(at(27, 22), last_reminder=at(28, 19)), at(29, 7))

    def test_due_only_inside_the_day_and_only_when_the_time_has_come(self):
        started = at(27, 9)
        self.assertFalse(rules.reminder_due(at(27, 12, 59), started))
        self.assertTrue(rules.reminder_due(at(27, 13), started))
        self.assertTrue(rules.reminder_due(at(27, 20, 59), started), 'late, but still before 21:00')
        self.assertFalse(rules.reminder_due(at(27, 21), started), 'never at or after 21:00')
        self.assertFalse(rules.reminder_due(at(28, 6, 59), started), 'never before 07:00')
        self.assertTrue(rules.reminder_due(at(28, 7), started))
        self.assertFalse(rules.reminder_due(at(27, 14), started, last_reminder=at(27, 13)), 'already reminded')

    def test_a_reminder_says_how_many_wait_and_for_how_long_and_nothing_else(self):
        summary = rules.reminder_summary(at(28, 15, 30), [at(28, 9), at(28, 7, 15), at(27, 22)])
        self.assertEqual(summary, {'count': 3, 'oldest_hours': 17})
        self.assertEqual(set(summary), {'count', 'oldest_hours'}, 'no reference to any single thing')
        self.assertIsNone(rules.reminder_summary(at(28, 15), []))

    def test_decided_things_are_kept_ninety_days_and_waiting_ones_always(self):
        now = at(28, 12)
        self.assertFalse(rules.expired(now, None), 'what still waits is never removed')
        self.assertFalse(rules.expired(now, now - datetime.timedelta(days=90)))
        self.assertTrue(rules.expired(now, now - datetime.timedelta(days=90, minutes=1)))


class Marks(unittest.TestCase):
    def test_the_sort_of_thing_is_a_short_code_and_unknown_things_get_none(self):
        self.assertEqual([rules.about(d) for d in (rules.ATTENDANCE, 'Payment Entry', 'Purchase Order',
                                                   'Purchase Invoice', 'Material Request', 'Leave Application',
                                                   'Expense Claim', 'Stock Entry')],
                         ['attendance', 'payment', 'purchase', 'purchase', 'purchase', 'leave', 'petty_cash', 'store'])
        self.assertIsNone(rules.about('Some Other Document'))
        self.assertLessEqual(set(rules.ABOUT.values()),
                             {'attendance', 'payment', 'purchase', 'leave', 'petty_cash', 'store', 'machinery', 'task',
                              'signup', 'face', 'mail'})
        self.assertEqual(rules.about('Phone Sign-up Request'), 'signup')  # P82
        self.assertEqual(rules.about('Field Face Enrolment'), 'face')  # P290: the app's About.FACE
        self.assertEqual(rules.about('Mail Sending'), 'mail')  # P182

    def test_a_mark_is_stable_keyed_and_different_for_every_person_and_thing(self):
        one = rules.mark('secret', 'pm@x', 'Purchase Order', 'PO-1')
        self.assertEqual(one, rules.mark('secret', 'pm@x', 'Purchase Order', 'PO-1'), 'the alert and its removal')
        self.assertRegex(one, r'^[0-9a-f]{32}$')
        for other in (rules.mark('another', 'pm@x', 'Purchase Order', 'PO-1'),
                      rules.mark('secret', 'dir@x', 'Purchase Order', 'PO-1'),
                      rules.mark('secret', 'pm@x', 'Purchase Invoice', 'PO-1'),
                      rules.mark('secret', 'pm@x', 'Purchase Order', 'PO-2'),
                      rules.mark('secret', 'pm@x', 'Purchase Order\nPO', '-1')):
            self.assertNotEqual(one, other)
        self.assertNotIn('PO-1', one)
        self.assertEqual(one, rules.mark(b'secret', 'pm@x', 'Purchase Order', 'PO-1'))
        with self.assertRaises(rules.RuleError):
            rules.mark('', 'pm@x', 'Purchase Order', 'PO-1')

    def test_the_waiting_things_come_oldest_first_with_their_marks(self):
        rows = [{'reference_doctype': 'Leave Application', 'reference_name': 'L-2', 'reason': 'approval',
                 'waiting_since': at(28, 9), 'deadline': at(29, 18), 'site': None, 'state': 'Open'},
                {'reference_doctype': rules.ATTENDANCE, 'reference_name': 'FAE-1', 'reason': 'verify',
                 'waiting_since': at(27, 22), 'site': 'S1'}]
        items = rules.waiting_items(rows, lambda row: 'm-' + row['reference_name'])
        self.assertEqual(items, [
            {'mark': 'm-FAE-1', 'reason': 'verify', 'about': 'attendance', 'doctype': rules.ATTENDANCE,
             'docname': 'FAE-1', 'site': 'S1', 'waiting_since': '2026-11-27 22:00:00', 'deadline': None,
             'path': '/desk/field-attendance-entry/FAE-1', 'state': ''},
            {'mark': 'm-L-2', 'reason': 'approval', 'about': 'leave', 'doctype': 'Leave Application',
             'docname': 'L-2', 'site': None, 'waiting_since': '2026-11-28 09:00:00',
             'deadline': '2026-11-29 18:00:00', 'path': '/desk/leave-application/L-2', 'state': 'Open'}])
        self.assertEqual(rules.waiting_items([], None), [])
        move = rules.waiting_items([{'reference_doctype': 'Phone Sign-up Request', 'reference_name': 'PSU-1',
                                     'reason': 'verify', 'state': 'Approved', 'waiting_since': at(28, 9)}],
                                   lambda row: 'm')
        self.assertEqual((move[0]['reason'], move[0]['about'], move[0]['state']), ('verify', 'signup', 'Approved'),
                         'P230: the app tells a move from an identity check by the state')


class Timings(unittest.TestCase):
    """The service's operational choices are admin settings with defaults and limits (working agreements, 30 November
    2026)."""

    def test_empty_settings_are_the_defaults(self):
        self.assertEqual(rules.timing({}), rules.DEFAULT)
        self.assertEqual(rules.timing({'reminder_hours': None, 'day_start': ''}), rules.DEFAULT)
        self.assertEqual((rules.DEFAULT.day_start, rules.DEFAULT.day_end, rules.DEFAULT.reminder_hours),
                         (datetime.time(7), datetime.time(21), 4))
        self.assertEqual((rules.DEFAULT.notice_mail_after_hours, rules.DEFAULT.notice_mail_within_days,
                          rules.DEFAULT.keep_days, rules.DEFAULT.notice_mail), (4, 2, 90, True))

    def test_values_outside_their_limits_are_refused_with_a_sentence(self):
        for values in ({'reminder_hours': 0}, {'reminder_hours': 25}, {'notice_mail_after_hours': 49},
                       {'notice_mail_within_days': 15}, {'keep_days': 29}, {'reminder_hours': 'often'},
                       {'day_start': '25:00'}, {'day_start': '09:00', 'day_end': '13:00'},
                       {'day_start': '21:00', 'day_end': '07:00'},
                       {'notice_mail_after_hours': 48, 'notice_mail_within_days': 2}):
            with self.assertRaises(rules.RuleError, msg=values) as caught:
                rules.timing(values)
            self.assertTrue(str(caught.exception).endswith('.'))

    def test_frappe_time_fields_and_text_are_read(self):
        t = rules.timing({'day_start': datetime.timedelta(hours=6, minutes=30), 'day_end': '22:00:00',
                          'notice_mail': 0, 'keep_days': '120'})
        self.assertEqual((t.day_start, t.day_end, t.notice_mail, t.keep_days),
                         (datetime.time(6, 30), datetime.time(22), False, 120))
        self.assertEqual(rules.timing({'day_end': '00:00'}).day_end, datetime.time(0, 0))   # until midnight

    def test_the_settings_change_what_is_sent(self):
        t = rules.timing({'day_start': '06:00', 'day_end': '23:00', 'reminder_hours': 2,
                          'notice_mail_after_hours': 1, 'notice_mail_within_days': 1})
        start = datetime.datetime(2026, 11, 27, 6, 0)
        self.assertEqual(rules.next_reminder(start, t=t), datetime.datetime(2026, 11, 27, 8, 0))
        self.assertTrue(rules.reminder_due(datetime.datetime(2026, 11, 27, 22, 30), start,
                                           datetime.datetime(2026, 11, 27, 20, 30), t))
        self.assertFalse(rules.reminder_due(datetime.datetime(2026, 11, 27, 22, 30), start,
                                            datetime.datetime(2026, 11, 27, 20, 30)))     # the default day ends at 21:00
        made = datetime.datetime(2026, 11, 27, 9, 0)
        self.assertTrue(rules.notice_mail_due(datetime.datetime(2026, 11, 27, 10, 0), made, t=t))
        self.assertFalse(rules.notice_mail_due(datetime.datetime(2026, 11, 28, 10, 0), made, t=t))   # older than 1 day
        off = rules.timing({'notice_mail': False})
        self.assertFalse(rules.notice_mail_due(datetime.datetime(2026, 11, 27, 14, 0), made, t=off))
        self.assertTrue(rules.expired(datetime.datetime(2026, 12, 31), datetime.datetime(2026, 11, 27),
                                      rules.timing({'keep_days': 30})))


if __name__ == '__main__':
    unittest.main()
