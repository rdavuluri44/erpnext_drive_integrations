"""The automatic check-out job locks as a batch review does (P332 follow-up, 22 December 2026): each due entry's
Employee row first, then the entry, one entry per transaction, so the job never holds two employees' locks and cannot
deadlock with `review_many`. A failing row is rolled back alone and the job goes on; an entry changed between the list
and the lock (its employee too) is re-checked after both locks and skipped. A job timeout stops the job. Real
`custom_hr.checkout`, a fake frappe."""
import sys
import types
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
fake = types.ModuleType('frappe')
fake.db = SimpleNamespace()
utils = types.ModuleType('frappe.utils')
utils.get_datetime = lambda v: v if isinstance(v, datetime) else datetime.fromisoformat(str(v))
utils.now_datetime = datetime.now
fake.utils = utils
sys.modules['frappe'] = fake
sys.modules['frappe.utils'] = utils
timeouts = types.ModuleType('rq.timeouts')
timeouts.JobTimeoutException = type('JobTimeoutException', (Exception,), {})  # rq's own is an Exception too
sys.modules['rq'] = types.ModuleType('rq')
sys.modules['rq.timeouts'] = timeouts
from erpnext_drive_integrations.custom_hr import checkout  # noqa: E402

CHECK_IN = datetime(2026, 11, 6, 7, 0)


class LockOrder(unittest.TestCase):
    def site(self, entries, doc_for):
        steps, logged = [], []
        fake.get_all = lambda *a, **k: [SimpleNamespace(name=f'entry-{c}', employee=f'EMP-{n}')
                                        for n, c in enumerate(entries, 1)]
        fake.get_doc = doc_for
        fake.log_error = lambda **k: (logged.append(k), steps.append(('log',)))
        fake.db.sql = lambda query, values: steps.append(
            ('lock', query.split('`')[1], values if isinstance(values, str) else values[0]))
        fake.db.commit = lambda: steps.append(('commit',))
        fake.db.rollback = lambda: steps.append(('rollback',))
        fake.db.set_value = lambda doctype, name, values: steps.append(('write', name, values['check_out_time']))
        checkout.now_datetime = lambda: CHECK_IN + timedelta(hours=13)
        return steps, logged

    def entry(self, employee, check_out_time=None):
        return SimpleNamespace(employee=employee, state='Submitted', attendance_status='Present',
                               check_in_time=CHECK_IN, check_out_time=check_out_time,
                               auto_checkout_at=CHECK_IN + timedelta(hours=12))

    def test_employee_lock_before_entry_lock_one_entry_per_transaction(self):
        def doc_for(doctype, name):
            if name == 'entry-b':
                raise RuntimeError('row fails')
            # entry-d was checked out by hand between the list and the lock: skipped, not written
            return self.entry({'a': 'EMP-1', 'c': 'EMP-3', 'd': 'EMP-4'}[name[-1]],
                              CHECK_IN if name == 'entry-d' else None)

        steps, logged = self.site('abcd', doc_for)
        self.assertEqual(checkout.close_due_entries(), 2)
        due = CHECK_IN + timedelta(hours=12)
        self.assertEqual(steps, [
            ('commit',),
            ('lock', 'tabEmployee', 'EMP-1'), ('lock', 'tabField Attendance Entry', 'entry-a'),
            ('write', 'entry-a', due), ('commit',),
            ('lock', 'tabEmployee', 'EMP-2'), ('lock', 'tabField Attendance Entry', 'entry-b'), ('rollback',),
            ('log',), ('commit',),  # kept whatever the next row does
            ('lock', 'tabEmployee', 'EMP-3'), ('lock', 'tabField Attendance Entry', 'entry-c'),
            ('write', 'entry-c', due), ('commit',),
            ('lock', 'tabEmployee', 'EMP-4'), ('lock', 'tabField Attendance Entry', 'entry-d'), ('commit',),
        ])
        self.assertEqual(len(logged), 1)
        self.assertEqual(logged[0]['reference_name'], 'entry-b')
        self.assertNotIn('EMP', logged[0]['title'])

    def test_an_entry_moved_to_another_employee_is_skipped(self):
        steps, logged = self.site('ab', lambda doctype, name: self.entry('EMP-2'))  # entry-a was EMP-1's in the list
        self.assertEqual(checkout.close_due_entries(), 1)
        self.assertEqual([s[1] for s in steps if s[0] == 'write'], ['entry-b'])
        self.assertEqual(logged, [])

    def test_a_job_timeout_rolls_back_the_row_and_stops_the_job(self):
        def doc_for(doctype, name):
            if name == 'entry-b':
                raise timeouts.JobTimeoutException('too long')
            return self.entry({'a': 'EMP-1', 'c': 'EMP-3'}[name[-1]])

        steps, logged = self.site('abc', doc_for)
        with self.assertRaises(timeouts.JobTimeoutException):
            checkout.close_due_entries()
        self.assertEqual([s[1] for s in steps if s[0] == 'write'], ['entry-a'])
        self.assertEqual(steps[-1], ('rollback',))
        self.assertEqual(logged, [])


if __name__ == '__main__':
    unittest.main()
