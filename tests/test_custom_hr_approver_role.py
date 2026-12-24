"""The approver's role (P291; custom_hr/approver_role.py) over a small fake Frappe.

Who holds the role Request Approver and for whom (the approvers on record without an HR role, enabled, never
Administrator or Guest; their people and their own records as User Permission rows for the two doctypes only), that a
second sync changes nothing, that the role and the rows go when someone stops being an approver, that rows anyone else
made are never touched, that each grant and removal is logged with the user ID only, the hooks and the rights given,
and that an approved Attendance Request's attendance is cancelled for a role holder only. The decisions themselves
(`may_decide` on the phone and the Desk) are tested in tests/test_custom_hr_hr_requests.py (P291 tests there).
"""
import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
HR = ROOT / 'erpnext_drive_integrations' / 'custom_hr'
COMP, ATT = 'Compensatory Leave Request', 'Attendance Request'


def _match(row, filters):
    for key, want in (filters or {}).items():
        if isinstance(want, list):
            assert want[0] in ('in', 'between'), want
            if not (want[1][0] <= row.get(key) <= want[1][1] if want[0] == 'between' else row.get(key) in want[1]):
                return False
        elif (row.get(key) or 0 if want == 0 else row.get(key)) != want:  # a Check column: 0 when never set
            return False
    return True


class Site:
    def __init__(self):
        self.rows = {'Employee': [], 'User': [], 'Has Role': [], 'User Permission': [], 'Activity Log': [],
                     'Attendance': []}
        self.approvers = {}  # (doctype, employee): [user]
        self.broken = set()  # employees whose approvers cannot be read
        self.cancelled, self.enqueued, self.count = [], [], 0
        self.may_cancel_attendance = False
        f = types.ModuleType('frappe')
        f.flags = types.SimpleNamespace()
        f.flags.get = lambda key: getattr(f.flags, key, None)
        self.after_commit, self.cache, self.roles, self.synced = [], {}, {}, 0
        f.db = types.SimpleNamespace(exists=lambda *a, **k: True, delete=self.delete, escape=lambda v: f"'{v}'",
                                     after_commit=types.SimpleNamespace(add=self.after_commit.append),
                                     )
        f.cache = types.SimpleNamespace(set_value=self.cache.__setitem__, get_value=self.cache.get,
                                        delete_value=lambda key: self.cache.pop(key, None))
        f.get_roles = lambda user: self.roles.get(user, [])
        f.session = types.SimpleNamespace(user='pm@x')
        f.get_all = lambda doctype, filters=None, fields=None, pluck=None: [
            row.get(pluck) if pluck else {k: row.get(k) for k in fields}
            for row in self.rows[doctype] if _match(row, filters)]
        f.get_doc = self.get_doc
        f.delete_doc = lambda doctype, name, ignore_permissions=False: self.delete(doctype, {'name': name})
        f.clear_cache = lambda user=None: None
        f.enqueue = lambda *a, **k: self.enqueued.append((a, k))
        f.has_permission = lambda doctype, ptype, doc=None, user=None: self.may_cancel_attendance
        self.errors = []
        f.log_error = lambda title=None, message=None, **k: self.errors.append((title, message))
        self.frappe = f

    def delete(self, doctype, filters):
        self.rows[doctype] = [row for row in self.rows[doctype] if not _match(row, filters)]

    def get_doc(self, values, name=None):
        site = self
        if isinstance(values, str):
            row = next(r for r in self.rows[values] if r['name'] == name)

            class Stored:
                flags = types.SimpleNamespace(ignore_permissions=False)

                def cancel(self):
                    assert self.flags.ignore_permissions
                    site.cancelled.append(name)
            return Stored()

        class Doc(dict):
            def db_insert(self):
                site.rows[self['doctype']].append(dict(self))

            def insert(self, ignore_permissions=False):
                site.count += 1
                site.rows[self['doctype']].append(dict(self, name=f'UP-{site.count}'))
        return Doc(values)

    def user(self, name, enabled=1, roles=()):
        self.rows['User'].append({'name': name, 'enabled': enabled})
        for role in roles:
            self.rows['Has Role'].append({'parenttype': 'User', 'parent': name, 'role': role})

    def held(self):
        return sorted(r['parent'] for r in self.rows['Has Role'] if r['role'] == 'Request Approver')

    def granted(self, marked=True):
        return sorted((r['user'], r['applicable_for'], r['for_value']) for r in self.rows['User Permission']
                      if bool(r.get('custom_hr_approver_sync')) == marked)


class ApproverRole(unittest.TestCase):
    def setUp(self):
        self.site = site = Site()
        hr_requests = types.SimpleNamespace(
            COMP_OFF=COMP, ATTENDANCE_REQUEST=ATT, _fresh=lambda: None,
            approvers=lambda doctype, employee: (_ for _ in ()).throw(ValueError('Jane Doe')) if employee in site.broken
            else list(site.approvers.get((doctype, employee), [])))
        package = types.ModuleType('erpnext_drive_integrations.custom_hr')
        package.hr_requests = hr_requests
        patch = mock.patch.dict(sys.modules, {
            'frappe': site.frappe, 'erpnext_drive_integrations': types.ModuleType('erpnext_drive_integrations'),
            'erpnext_drive_integrations.custom_hr': package,
            'erpnext_drive_integrations.custom_hr.hr_requests': hr_requests})
        patch.start()
        self.addCleanup(patch.stop)
        spec = importlib.util.spec_from_file_location('approver_role_site', HR / 'approver_role.py')
        self.a = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.a)
        for name, user in (('EMP-1', 'worker@x'), ('EMP-2', 'worker2@x'), ('EMP-3', None), ('EMP-PM', 'pm@x')):
            site.rows['Employee'].append({'name': name, 'user_id': user})
        site.user('pm@x', roles=['Employee'])
        site.user('lead@x')
        site.user('hr@x', roles=['HR User'])
        site.user('gone@x', enabled=0)
        site.user('Administrator')
        site.approvers = {(COMP, 'EMP-1'): ['pm@x', 'hr@x'], (ATT, 'EMP-2'): ['lead@x', 'gone@x', 'Administrator'],
                          (COMP, 'EMP-PM'): ['lead@x']}

    def test_an_approver_on_record_without_hr_gets_the_role_for_their_people_and_own_records_only(self):
        self.a.sync()
        # never an HR Manager, a disabled user or Administrator; an HR User approver too (for Cancel), without rows
        self.assertEqual(self.site.held(), ['hr@x', 'lead@x', 'pm@x'])
        self.assertEqual(self.site.granted(), [
            ('lead@x', ATT, 'EMP-2'), ('lead@x', COMP, 'EMP-PM'),
            ('pm@x', ATT, 'EMP-PM'), ('pm@x', COMP, 'EMP-1'), ('pm@x', COMP, 'EMP-PM')])
        for row in self.site.rows['User Permission']:
            self.assertEqual((row['allow'], row['apply_to_all_doctypes']), ('Employee', 0))
        logs = [row['subject'] for row in self.site.rows['Activity Log']]
        self.assertEqual(logs, ['approver role given: hr@x', 'approver role given: lead@x', 'approver role given: pm@x'])

    def test_one_unreadable_employee_is_logged_by_id_and_everyone_else_is_still_synced(self):
        self.site.broken = {'EMP-2'}  # lead@x and the rest of EMP-2's approvers cannot be read this run
        self.a.sync()
        self.assertEqual(self.site.held(), ['hr@x', 'lead@x', 'pm@x'])  # lead@x still holds it through EMP-PM
        self.assertEqual(self.site.granted(), [
            ('lead@x', COMP, 'EMP-PM'), ('pm@x', ATT, 'EMP-PM'), ('pm@x', COMP, 'EMP-1'), ('pm@x', COMP, 'EMP-PM')])
        self.assertEqual(self.site.errors, [('Request Approver sync: an employee skipped', 'employee=EMP-2 error=ValueError')])
        self.assertNotIn('Jane', repr(self.site.errors))  # the error's own text (it may name someone) is not logged
        self.site.broken = set()
        self.a.sync()  # readable again: the next sync gives the rows back
        self.assertIn(('lead@x', ATT, 'EMP-2'), self.site.granted())

    def test_when_most_employees_are_unreadable_the_sync_stops_before_taking_anything_away(self):
        self.a.sync()
        before = (self.site.held(), self.site.granted(), len(self.site.rows['Activity Log']))
        for broken in ({'EMP-1', 'EMP-2', 'EMP-3', 'EMP-PM'}, {'EMP-1', 'EMP-2', 'EMP-3'}):  # all of 4; more than half
            self.site.broken, self.site.errors = broken, []
            with self.assertRaises(RuntimeError):
                self.a.sync()
            self.assertEqual((self.site.held(), self.site.granted(), len(self.site.rows['Activity Log'])), before)
            self.assertEqual(self.site.errors[-1], ('Request Approver sync stopped: approvers unreadable',
                                                    f'skipped={len(broken)} employees=4'))
        self.site.broken = {'EMP-1', 'EMP-3'}  # exactly half: not a broken read, the sync goes on
        self.a.sync()
        self.assertNotIn(('pm@x', COMP, 'EMP-1'), self.site.granted())

    def test_a_second_sync_changes_nothing(self):
        self.a.sync()
        before = (self.site.held(), self.site.granted(), len(self.site.rows['Activity Log']), self.site.count)
        self.a.sync()
        self.assertEqual((self.site.held(), self.site.granted(), len(self.site.rows['Activity Log']), self.site.count),
                         before)

    def test_no_longer_an_approver_loses_the_role_and_the_rows_others_rows_stay(self):
        self.site.rows['User Permission'].append({'name': 'UP-ADMIN', 'user': 'pm@x', 'allow': 'Employee',
                                                  'for_value': 'EMP-3', 'applicable_for': COMP})
        self.a.sync()
        self.site.approvers[(COMP, 'EMP-1')] = ['lead@x']
        self.a.sync()
        self.assertEqual(self.site.held(), ['lead@x'])
        self.assertNotIn('pm@x', [user for user, _, _ in self.site.granted()])
        self.assertEqual(self.site.granted(marked=False), [('pm@x', COMP, 'EMP-3')])  # made by someone else: kept
        self.assertEqual(self.site.rows['Activity Log'][-1]['subject'], 'approver role taken away: pm@x')

    def test_the_same_row_made_by_someone_else_is_not_made_again(self):
        self.site.rows['User Permission'].append({'name': 'UP-HR', 'user': 'pm@x', 'allow': 'Employee',
                                                  'for_value': 'EMP-1', 'applicable_for': COMP})
        self.a.sync()
        self.assertNotIn(('pm@x', COMP, 'EMP-1'), self.site.granted())
        self.assertIn(('pm@x', COMP, 'EMP-1'), self.site.granted(marked=False))
        # ... and still counts: pm@x sees and may act on EMP-1's comp-off (Opus recheck of c7d72022, 1)
        self.site.roles = {'pm@x': ['Request Approver', 'Employee']}
        self.assertIn("'EMP-1'", self.a.comp_off_query('pm@x'))
        doc = types.SimpleNamespace(doctype=COMP, get={'employee': 'EMP-1'}.get)
        self.assertTrue(self.a.has_permission(doc, 'submit', 'pm@x'))

    def test_on_their_peoples_requests_a_holder_with_the_employee_role_only_reads_and_decides(self):
        # Final Opus review of 2a70e5ed: HRMS gives the role Employee create, share, email, print, export and report;
        # on their people's records the holder keeps only the role's own rights. On their own record: Frappe as before.
        self.a.sync()
        self.site.roles = {'pm@x': ['Request Approver', 'Employee']}
        doc = lambda doctype, employee: types.SimpleNamespace(doctype=doctype, get={'employee': employee}.get)
        allowed = {ptype for ptype in ('read', 'select', 'write', 'submit', 'cancel', 'create', 'share', 'email',
                                       'print', 'export', 'report', 'delete', 'amend', 'import')
                   if self.a.has_permission(doc(COMP, 'EMP-1'), ptype, 'pm@x')}
        self.assertEqual(allowed, {'read', 'select', 'write', 'submit', 'cancel'})
        for ptype in ('create', 'share', 'email', 'print', 'export'):
            self.assertTrue(self.a.has_permission(doc(COMP, 'EMP-PM'), ptype, 'pm@x'), ptype)  # their own: as before
        self.assertFalse(self.a.has_permission(doc(ATT, 'EMP-1'), 'read', 'pm@x'))  # not their shift approvee

    def test_given_hr_manager_the_approver_role_goes(self):
        self.a.sync()
        self.site.rows['Has Role'].append({'parenttype': 'User', 'parent': 'pm@x', 'role': 'HR Manager'})
        self.a.sync()
        self.assertEqual(self.site.held(), ['hr@x', 'lead@x'])

    def test_an_hr_user_approver_holds_the_role_for_cancel_with_no_rows(self):
        # The owner's review of 5d234fad, 1: Frappe HR v16.60.1 gives HR User Submit but not Cancel on Compensatory
        # Leave Request; without the role an HR User approver could not cancel what they approved.
        self.assertEqual(self.a.HR_ROLES, ('HR Manager',))
        self.a.sync()
        self.assertIn('hr@x', self.site.held())
        self.assertNotIn('hr@x', {row['user'] for row in self.site.rows['User Permission']})  # their HR view stays
        self.site.roles = {'hr@x': ['Request Approver', 'HR User']}
        self.assertEqual(self.a.comp_off_query('hr@x'), '')  # not narrowed
        self.assertEqual(self.a.wanted()['hr@x'], {COMP: set(), ATT: set()})

    def test_a_change_queues_one_background_sync_after_the_commit_never_while_syncing_or_migrating(self):
        self.a.changed(None)
        self.assertEqual(self.site.enqueued, [])  # nothing before the commit
        self.site.after_commit.pop()()
        (job,), kwargs = self.site.enqueued[0]
        self.assertEqual(job, self.a.JOB)
        self.assertTrue(kwargs['deduplicate'] and kwargs['job_id'])
        self.assertTrue(self.site.cache[self.a.DIRTY])
        self.site.frappe.flags.in_migrate = True
        self.a.changed(None)
        self.site.frappe.flags.in_migrate = None
        setattr(self.site.frappe.flags, self.a.SYNCING, True)
        self.a.changed(None)
        self.assertEqual(self.site.after_commit, [])

    def test_a_change_marked_while_the_job_runs_is_synced_again(self):
        calls = []

        def sync():
            calls.append(1)
            if len(calls) == 1:
                self.site.cache[self.a.DIRTY] = 1  # committed during the first sync; the queue skipped its job
        self.a.sync = sync
        self.site.cache[self.a.DIRTY] = 1
        self.a.run()
        self.assertEqual(len(calls), 2)
        self.a.run()  # nothing marked: nothing done
        self.assertEqual(len(calls), 2)

        def broken():
            raise RuntimeError('busy')
        self.a.sync = broken
        self.site.cache[self.a.DIRTY] = 1
        with self.assertRaises(RuntimeError):
            self.a.run()
        self.assertTrue(self.site.cache.get(self.a.DIRTY))  # still marked for the next run

    def test_a_holder_sees_only_their_marked_people_and_own_records_nothing_when_none(self):
        # Opus review of dd354e12, 1: lead2@x approves EMP-1's comp-off only and has no Employee record.
        self.site.user('lead2@x')
        self.site.approvers[(COMP, 'EMP-1')] = ['pm@x', 'lead2@x']
        self.a.sync()
        self.site.roles = {'lead2@x': ['Request Approver'], 'pm@x': ['Request Approver', 'Employee'],
                           'hr@x': ['Request Approver', 'HR User']}
        self.assertEqual(self.a.comp_off_query('lead2@x'), "`tabCompensatory Leave Request`.`employee` in ('EMP-1')")
        self.assertEqual(self.a.attendance_request_query('lead2@x'), '1=0')  # no rows for it: nothing, never all
        self.assertEqual(self.a.comp_off_query('pm@x'),
                         "`tabCompensatory Leave Request`.`employee` in ('EMP-1', 'EMP-PM')")
        self.assertEqual(self.a.comp_off_query('hr@x'), '')  # HR is not narrowed here
        self.assertEqual(self.a.comp_off_query('worker@x'), '')  # nor anyone without the role
        doc = lambda doctype, employee: types.SimpleNamespace(doctype=doctype, get={'employee': employee}.get)
        self.assertTrue(self.a.has_permission(doc(COMP, 'EMP-1'), 'submit', 'lead2@x'))
        self.assertFalse(self.a.has_permission(doc(COMP, 'EMP-2'), 'read', 'lead2@x'))
        self.assertFalse(self.a.has_permission(doc(ATT, 'EMP-1'), 'read', 'lead2@x'))
        # rows anyone else gave (all doctypes) do not widen it: only the marked rows count
        self.site.rows['User Permission'].append({'name': 'UP-ALL', 'user': 'lead2@x', 'allow': 'Employee',
                                                  'for_value': 'EMP-2', 'apply_to_all_doctypes': 1})
        self.assertFalse(self.a.has_permission(doc(COMP, 'EMP-2'), 'read', 'lead2@x'))
        self.site.rows['User Permission'][-1]['applicable_for'] = COMP  # both set (REST): still a row for every doctype
        self.assertFalse(self.a.has_permission(doc(COMP, 'EMP-2'), 'read', 'lead2@x'))
        self.assertTrue(self.a.has_permission(doc(COMP, 'EMP-2'), 'read', 'hr@x'))

    def test_an_approved_attendance_requests_attendance_is_cancelled_for_a_role_holder_only(self):
        self.site.rows['Attendance'] = [
            {'name': 'ATT-1', 'employee': 'EMP-2', 'attendance_request': 'AR-1', 'docstatus': 1, 'attendance_date': '2026-12-02'},
            {'name': 'ATT-2', 'employee': 'EMP-2', 'attendance_request': 'AR-2', 'docstatus': 1, 'attendance_date': '2026-12-02'},
            {'name': 'ATT-3', 'employee': 'EMP-2', 'attendance_request': 'AR-1', 'docstatus': 2, 'attendance_date': '2026-12-01'},
            {'name': 'ATT-4', 'employee': 'EMP-2', 'attendance_request': 'AR-1', 'docstatus': 1, 'attendance_date': '2026-12-03'}]
        doc = types.SimpleNamespace(doctype=ATT, name='AR-1', get={
            'employee': 'EMP-2', 'from_date': '2026-12-01', 'to_date': '2026-12-02'}.get)
        self.a.cancel_own_attendance(doc)
        self.assertEqual(self.site.cancelled, ['ATT-1'])
        self.site.may_cancel_attendance = True  # HR: Frappe HR's own on_cancel does it
        self.a.cancel_own_attendance(doc)
        self.assertEqual(self.site.cancelled, ['ATT-1'])


class Shape(unittest.TestCase):
    def test_the_rights_and_the_hooks(self):
        source = (HR / 'approver_role.py').read_text(encoding='utf-8')
        self.assertIn("RIGHTS = ('read', 'write', 'submit', 'cancel')", source)
        for right in ('create', 'delete', 'amend', 'export', 'share'):
            self.assertNotIn(f"'{right}'", source.split('RIGHTS = ')[1].split('\n')[0])
        hooks = (HR / 'hooks.py').read_text(encoding='utf-8')
        changed = '"erpnext_drive_integrations.custom_hr.approver_role.changed"'
        self.assertIn('"Department": {"on_update": ' + changed + ', "on_trash": ' + changed + '}', hooks)
        for doctype, count in (('"Employee": {', 1), ('"User": {', 2)):
            line = next(line for line in hooks.splitlines() if line.strip().startswith(doctype))
            self.assertEqual(line.count(changed), count, doctype)
        for name in ('comp_off_query', 'attendance_request_query', 'has_permission', 'sync'):
            self.assertIn(f'erpnext_drive_integrations.custom_hr.approver_role.{name}', hooks)
        self.assertIn('"before_cancel": ["erpnext_drive_integrations.custom_hr.hr_requests.'
                      'decider_only_cancels", "erpnext_drive_integrations.custom_hr.approver_role.cancel_own_attendance"]',
                      hooks)
        self.assertIn('approver_role.install()', (HR / 'setup.py').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
