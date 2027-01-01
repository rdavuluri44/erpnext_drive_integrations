"""P417: the rules of the day closing of papers, and that every path is wired to them. What needs a real Frappe and ERPNext (a refused save, the marks, who
sees the list, the job) is tried on a real site by tools/new_site/papers.py. Written with AI assistance (Claude)."""
import json
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

from erpnext_drive_integrations.custom_hr import app_settings, closing_rules
from erpnext_drive_integrations.day_closing import hooks, rules as r

APP = Path(__file__).resolve().parents[1] / 'erpnext_drive_integrations'
FRIDAY, SATURDAY = date(2027, 1, 1), date(2027, 1, 2)
SUNDAYS = {date(2027, 1, 3), date(2027, 1, 10)}


class Age(unittest.TestCase):
    def test_five_days_ago_is_taken_and_six_are_not(self):
        self.assertFalse(r.too_old(FRIDAY, FRIDAY + timedelta(days=5), 5))
        self.assertTrue(r.too_old(FRIDAY, FRIDAY + timedelta(days=6), 5))
        self.assertFalse(r.too_old(FRIDAY, FRIDAY - timedelta(days=3), 5), 'a day to come')

    def test_when_the_age_counts(self):
        bill = r.BY_NAME['Purchase Invoice']
        self.assertTrue(r.must_be_young(True, False, bill), 'its first entry, or a changed day')
        self.assertTrue(r.must_be_young(False, True, bill), 'an old draft that is submitted')
        self.assertFalse(r.must_be_young(False, False, bill), 'an old draft is saved as before')

    def test_a_receipt_waiting_for_inspection_is_never_too_old(self):
        receipt = r.BY_NAME['Purchase Receipt']
        self.assertFalse(r.must_be_young(False, True, receipt), 'entered in time, submitted 30 days after its arrival')
        self.assertTrue(r.must_be_young(True, False, receipt), 'its first entry counts')
        self.assertEqual(receipt.state, r.WAITING, 'listed as waiting, never as missing')

    def test_a_corrected_copy_stands_for_the_cancelled_paper_it_names(self):
        first = dict(docstatus=2, day=FRIDAY, party='A')
        self.assertTrue(r.keeps_its_day(first, FRIDAY, 'A'))
        for original, day, party in ((None, FRIDAY, 'A'), (dict(first, docstatus=1), FRIDAY, 'A'), (first, SATURDAY, 'A'), (first, FRIDAY, 'B')):
            self.assertFalse(r.keeps_its_day(original, day, party), (original, day, party))
        self.assertTrue(r.keeps_its_day(dict(docstatus=2, day=FRIDAY), FRIDAY, None), 'a stock entry has no party')

    def test_nothing_a_request_can_send_opens_the_limit(self):
        code = (APP / 'day_closing/service.py').read_text(encoding='utf-8')
        self.assertNotIn("doc.get('is_consolidated')", code)
        self.assertIn("doc.flags.get('is_consolidated')", code)

    def test_a_wrong_arrival_is_corrected_after_the_limit(self):
        """The save itself is tried on the real site (tools/new_site/papers.py): refused without the word, taken with it."""
        code = (APP / 'day_closing/service.py').read_text(encoding='utf-8')
        self.assertIn('doc.flags.old_day_allowed = True', code)
        self.assertEqual(code.count('old_day_allowed'), 2, 'nothing else gives the word')

    def test_goods_added_later_count_from_that_day(self):
        """The save itself is tried on the real site (tools/new_site/papers.py): taken without the word, refused with it."""
        code = (APP / 'day_closing/service.py').read_text(encoding='utf-8')
        self.assertIn('doc.flags.day_counts_as_new = True', code)
        self.assertEqual(code.count('day_counts_as_new'), 2, 'nothing else gives the word')
        self.assertTrue(r.must_be_young(True, False, r.BY_NAME['Purchase Receipt']))

    def test_what_has_no_limit(self):
        self.assertFalse(r.BY_NAME['Leave Application'].limited)
        self.assertNotIn('Journal Entry', r.BY_NAME, 'month end, depreciation, deferred income and payroll make these')


class Noon(unittest.TestCase):
    def test_noon_of_the_next_working_day(self):
        self.assertEqual(r.settled_by(FRIDAY, 12), datetime(2027, 1, 2, 12))
        self.assertEqual(r.settled_by(SATURDAY, 12, SUNDAYS), datetime(2027, 1, 4, 12), 'Saturday, when Sunday is off')
        self.assertEqual(r.settled_by(SATURDAY, 12), datetime(2027, 1, 3, 12), 'the setting is off, or there is no list')
        self.assertEqual(app_settings.BY_KEY[closing_rules.NEXT_WORKING_DAY].default, 'no', 'noon of the next day: owner, 30 December 2026')
        off = {FRIDAY + timedelta(days=n) for n in range(30)}
        self.assertEqual(r.settled_by(FRIDAY, 12, off), datetime(2027, 1, 2, 12), 'a list with nothing but days off')

    def test_the_attendance_closing_waits_for_the_same_day(self):
        told = closing_rules.head_told_from
        self.assertEqual(told(SATURDAY, datetime(2027, 1, 3, 9), 12, SUNDAYS), datetime(2027, 1, 4, 12))
        self.assertEqual(told(SATURDAY, datetime(2027, 1, 3, 9), 12), datetime(2027, 1, 3, 12))
        self.assertEqual(told(FRIDAY, datetime(2027, 1, 2, 13), 12, SUNDAYS), datetime(2027, 1, 4, 12), 'made after noon on Saturday')


class List(unittest.TestCase):
    def test_what_is_still_open(self):
        paper = dict(docstatus=0, day=FRIDAY)
        self.assertTrue(r.still_open(paper, FRIDAY))
        for gone in (None, dict(paper, docstatus=1), dict(paper, docstatus=2), dict(paper, day=SATURDAY), dict(paper, day=None), dict(paper, status='Approved')):
            self.assertFalse(r.still_open(gone, FRIDAY), gone)
        self.assertTrue(r.still_open(dict(paper, status='Open'), FRIDAY), 'a leave nobody decided')

    def test_the_texts_name_no_person_and_no_amount(self):
        self.assertEqual([r.list_text(1), r.list_text(3), r.noon_text(1), r.noon_text(3)], [
            'A paper is not finished.', '3 papers are not finished.', 'A paper is still not finished.', '3 papers are still not finished.'])
        self.assertEqual(r.too_old_text('Posting Date', 5), "Posting Date is more than 5 days ago. Use today's date.")
        self.assertEqual(r.too_old_text('Arrival Date', 1, True), 'Arrival Date is more than 1 day ago. Ask the person who may correct it.')

    def test_hr_until_payroll_or_the_limit(self):
        missing = dict(state=closing_rules.MISSING, settled_by=None)
        self.assertIsNone(closing_rules.why_not(missing, True, True, True, None, False))
        self.assertEqual(closing_rules.why_not(missing, True, True, True, None, False, True), 'too_old_to_enter')
        self.assertEqual(app_settings.BY_KEY[closing_rules.HR_UNTIL].default, closing_rules.UNTIL_PAYROLL)


class Wired(unittest.TestCase):
    def test_every_paper_with_a_limit_is_checked_and_no_other(self):
        self.assertEqual(set(hooks.doc_events), {'Purchase Receipt', 'Purchase Invoice', 'Sales Invoice', 'Payment Entry', 'Delivery Note', 'Stock Entry'})
        for events in hooks.doc_events.values():
            self.assertEqual(events, {'validate': hooks.S + 'check', 'before_cancel': hooks.S + 'cancelled'})
        self.assertEqual((hooks.permission_query_conditions, hooks.has_permission), ({r.PAPER: hooks.S + 'query'}, {r.PAPER: hooks.S + 'has_permission'}))
        self.assertIn('"ignore_links_on_delete"', (APP / 'hooks.py').read_text(encoding='utf-8'))

    def test_nobody_writes_a_row_and_only_the_administrator_says_who_sees_it(self):
        def read(name):
            return json.loads((APP / f'day_closing/doctype/{name}/{name}.json').read_text(encoding='utf-8'))
        self.assertEqual(read('unfinished_paper')['permissions'], [{'role': 'Desk User', 'read': 1, 'report': 1}])
        self.assertTrue(all(field.get('read_only') for field in read('unfinished_paper')['fields']))
        kinds = read('unfinished_paper_type')
        self.assertEqual([row['role'] for row in kinds['permissions']], ['System Manager'])
        self.assertTrue(kinds['track_changes'])
        self.assertNotIn('delete', kinds['permissions'][0])


if __name__ == '__main__':
    unittest.main()
