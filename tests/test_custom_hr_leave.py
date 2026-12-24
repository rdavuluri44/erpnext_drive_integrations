"""Leave from the phone and paging for the person's records (P145, P237; S-A on #225, 13 December 2026).

The rules of custom_hr/leave.py run without Frappe (`fields`, `month_range`, `cancel_action`). Then the real calls of
custom_hr/api.py (`leave_apply`, `leave_cancel`, `my_leave`, `my_attendance` with `month`, `team` with `offset`) over a
small fake Frappe and the real request log on its in-memory table (tests/request_log_site.py): the employee is always
the caller's own, a resend makes one request, a late save is kept with its time, another person's request is refused.
The live part (Frappe HR's own permissions and rules) runs on the test site.
"""
import importlib.util
import json
import sys
import types
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

NOW = datetime(2026, 12, 13, 12, 0, 0)


class Refused(Exception):
    pass


class Denied(Exception):
    pass


class Changed(Exception):
    pass


class Row(dict):
    __getattr__ = dict.get


def fake_frappe():
    frappe = types.ModuleType('frappe')
    frappe.conf, frappe._ = {}, (lambda text: text)
    frappe.local = types.SimpleNamespace(response={})
    frappe.session = types.SimpleNamespace(user='person@x')
    frappe.ValidationError, frappe.PermissionError, frappe.TimestampMismatchError = Refused, Denied, Changed
    frappe.AuthenticationError = frappe.DoesNotExistError = Refused

    class Locked(Refused):  # Frappe's DocumentLockedError: a 417 ValidationError subclass
        http_status_code = 417
    frappe.DocumentLockedError = Locked
    frappe.whitelist = lambda **kw: (lambda fn: fn)
    frappe.parse_json = json.loads
    frappe._dict = Row

    def throw(message, exc=None):
        raise (exc or Refused)(message)

    frappe.throw = throw
    frappe.cleared = []
    frappe.clear_messages = lambda: frappe.cleared.append(True)
    utils = types.ModuleType('frappe.utils')
    utils.now_datetime = lambda: NOW
    utils.nowdate = lambda: str(NOW.date())
    utils.get_datetime = lambda v: v if isinstance(v, datetime) else datetime.fromisoformat(str(v))
    utils.getdate = lambda v=None: NOW.date()
    utils.cint = lambda v: int(v or 0)
    utils.add_days = lambda value, days: value + timedelta(days=days)
    password = types.ModuleType('frappe.utils.password')
    password.decrypt = password.encrypt = lambda v: v
    limiter = types.ModuleType('frappe.rate_limiter')
    limiter.rate_limit = lambda **kw: (lambda fn: fn)
    frappe.utils, frappe.rate_limiter = utils, limiter
    sys.modules.update({'frappe': frappe, 'frappe.utils': utils, 'frappe.utils.password': password,
                        'frappe.rate_limiter': limiter})
    return frappe


frappe = fake_frappe()
from erpnext_drive_integrations.custom_hr import api, app_settings, contract, leave, request_log, work_from_home  # noqa: E402

HR = ROOT / 'erpnext_drive_integrations' / 'custom_hr'


def invalid(fn, *args):
    try:
        fn(*args)
    except leave.Invalid as error:
        return error.code
    raise AssertionError('not refused')


class Fields(unittest.TestCase):
    """leave.fields: what the phone may set, checked; no Frappe."""

    def sent(self, **extra):
        return dict(dict(leave_type='Casual Leave', from_date='2026-12-20', to_date='2026-12-22'), **extra)

    def test_only_the_listed_fields_are_taken(self):
        out = leave.fields(self.sent(employee='EMP-OTHER', status='Approved', docstatus=1, company='Other',
                                     description='  family  ', leave_approver='boss@x'))
        self.assertEqual(out, dict(leave_type='Casual Leave', from_date='2026-12-20', to_date='2026-12-22', half_day=0,
                                   description='family', leave_approver='boss@x'))

    def test_a_half_day(self):
        self.assertEqual(leave.fields(self.sent(from_date='2026-12-20', to_date='2026-12-20', half_day='1'))
                         ['half_day_date'], '2026-12-20', 'one day of leave: that day is the half day')
        self.assertEqual(leave.fields(self.sent(half_day=1, half_day_date='2026-12-21'))['half_day_date'], '2026-12-21')
        self.assertNotIn('half_day_date', leave.fields(self.sent(half_day=0, half_day_date='2026-12-21')),
                         'no half-day date without a half day')

    def test_work_from_home(self):
        out = leave.fields(self.sent(work_from_home=True, wfh_from_date='2026-12-21'))
        self.assertEqual((out['custom_work_from_home'], out['custom_wfh_from_date'], out['custom_wfh_to_date']),
                         (1, '2026-12-21', None))
        self.assertNotIn('custom_work_from_home', leave.fields(self.sent(work_from_home=0)))

    def test_bad_values_are_refused_with_their_code(self):
        self.assertEqual(invalid(leave.fields, self.sent(leave_type='')), 'leave_type_needed')
        self.assertEqual(invalid(leave.fields, self.sent(leave_type=5)), 'leave_invalid')
        self.assertEqual(invalid(leave.fields, self.sent(to_date=None)), 'leave_dates_needed')
        self.assertEqual(invalid(leave.fields, self.sent(from_date='20-12-2026')), 'leave_invalid')
        self.assertEqual(invalid(leave.fields, self.sent(to_date='2026-12-19')), 'leave_dates_invalid')
        self.assertEqual(invalid(leave.fields, self.sent(description='x' * 2001)), 'leave_invalid')
        leave.fields(self.sent(description='x' * 2000))


class Month(unittest.TestCase):
    def test_a_month_is_its_first_and_last_day(self):
        self.assertEqual(leave.month_range('2026-12'), ('2026-12-01', '2026-12-31'))
        self.assertEqual(leave.month_range('2028-02'), ('2028-02-01', '2028-02-29'))
        for bad in ('2026-13', '2026-1', '12-2026', 'x', '', None, '1999-12'):
            self.assertEqual(invalid(leave.month_range, bad), 'month_invalid', bad)


class Withdraw(unittest.TestCase):
    def test_what_withdrawing_does(self):
        act = leave.cancel_action
        self.assertEqual(act(0, 'Open', None, 'M1'), 'cancel')
        self.assertEqual(act(0, 'Open', 'M1', 'M1'), 'cancel')
        self.assertEqual(act(0, 'Open', 'T1', 'M1', lambda sent, current: True), 'cancel', 'the same moment in another form')
        self.assertEqual(act(0, 'Cancelled', 'M0', 'M1'), 'already', 'a resend after a lost answer is no error')
        self.assertEqual(act(2, 'Approved', None, 'M1'), 'already')
        self.assertEqual(invalid(act, 0, 'Open', 'M0', 'M1'), 'leave_changed')
        for docstatus, status in ((1, 'Approved'), (1, 'Rejected'), (0, 'Approved'), (0, 'Rejected')):
            self.assertEqual(invalid(act, docstatus, status, None, 'M1'), 'leave_decided', (docstatus, status))


class Leave(dict):
    """A Leave Application as Frappe HR keeps it, recording what the call does with it."""
    __getattr__ = dict.get

    def __setattr__(self, key, value):
        self[key] = value

    def insert(self, ignore_permissions=False):
        assert not ignore_permissions, 'as the person'
        self['name'], self['docstatus'], self['modified'] = f'HR-LAP-{len(Site.made) + 1}', 0, 'M1'
        Site.made.append(self)
        return self

    def save(self, ignore_permissions=False):
        assert not ignore_permissions, 'as the person'
        self['saved'] = self.get('saved', 0) + 1

    def discard(self):
        # Frappe's discard of a draft (level-0 write only); HRMS's on_discard sets the status Cancelled.
        self['discarded'] = self.get('discarded', 0) + 1
        refusal = self.get('refuse')
        if refusal:
            raise refusal
        self['docstatus'] = 2
        if not self.get('no_on_discard'):
            self['status'] = 'Cancelled'

    def reload(self):
        self['reloaded'] = self.get('reloaded', 0) + 1

    def check_permission(self, ptype):
        self.setdefault('checked', []).append(ptype)


class Site(unittest.TestCase):
    made = []

    def setUp(self):
        spec = importlib.util.spec_from_file_location('request_log_site', Path(__file__).with_name('request_log_site.py'))
        site = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(site)
        frappe.local.response.clear()
        Site.made = []
        self.stored = {}
        self.docs = {}
        self.employees = {'person@x': Row(name='EMP-1', company='C1')}
        frappe.session.user = 'person@x'

        def get_value(doctype, filters, fields=None, as_dict=False):
            if doctype == 'Employee' and isinstance(filters, dict):
                return self.employees.get(filters.get('user_id'))
            if doctype == 'Employee':
                return {'leave_approver': self.own_approver, 'department': 'DEPT-1'}.get(fields)
            if doctype == 'Leave Application' and fields == 'employee':
                return (self.docs.get(filters) or {}).get('employee')
            return None
        frappe.db = types.SimpleNamespace(get_value=get_value)

        self.locked = []

        def get_doc(values, name=None, for_update=False):
            if isinstance(values, dict):
                return Leave(values)
            if for_update:
                self.locked.append(name)
            return self.docs[name]
        frappe.get_doc = get_doc
        self.log = site.RealLog(frappe).start()
        self.addCleanup(self.log.stop)
        self.on_record = ['boss@x', 'deputy@x']
        self.own_approver = 'boss@x'
        # Department Approver rows as Frappe keeps them: (parent, parentfield, idx, approver), stored out of order.
        self.department_rows = [('DEPT-1', 'leave_approvers', 2, 'second@x'), ('DEPT-1', 'expense_approvers', 1, 'spend@x'),
                                ('DEPT-1', 'leave_approvers', 1, 'first@x'), ('DEPT-2', 'leave_approvers', 1, 'other@x')]

        def get_all(doctype, filters=None, pluck=None, order_by=None, limit=None, **kw):
            if doctype != 'Department Approver':
                return []
            rows = [r for r in self.department_rows if (r[0], r[1]) == (filters['parent'], filters['parentfield'])]
            assert order_by == 'idx asc', 'the first approver is by row order'
            rows.sort(key=lambda r: r[2])
            return [r[3] for r in rows][:limit]
        frappe.get_all = get_all
        for patch in (mock.patch.object(app_settings, '_stored', lambda: (self.stored, [])),
                      mock.patch.object(work_from_home, 'approvers_on_record', lambda employee: list(self.on_record)),
                      mock.patch.object(api, 'require_user', lambda: frappe.session.user)):
            patch.start()
            self.addCleanup(patch.stop)

    def code(self, fn, *args, **kwargs):
        frappe.local.response.clear()
        self.log.response.clear()
        try:
            fn(*args, **kwargs)
        except (Refused, Denied, Changed):
            return self.log.response.get('code') or frappe.local.response.get('code')
        raise AssertionError('not refused')

    def payload(self, **extra):
        return dict(dict(leave_type='Casual Leave', from_date='2026-12-20', to_date='2026-12-22',
                         request_id='leave-request-00000001'), **extra)

    # ---------- asking ----------

    def test_a_request_is_made_for_the_persons_own_employee_as_them(self):
        out = api.leave_apply(self.payload(employee='EMP-OTHER', status='Approved'))
        (doc,) = Site.made
        self.assertEqual((doc['doctype'], doc['employee'], doc['company'], doc['status']),
                         ('Leave Application', 'EMP-1', 'C1', 'Open'), 'never the employee or state sent')
        self.assertEqual(doc['leave_approver'], 'boss@x', "the Employee's own leave approver when none is sent")
        self.assertEqual((out['name'], out['status'], out['docstatus'], out['request_id']),
                         ('HR-LAP-1', 'Open', 0, 'leave-request-00000001'))

    def test_a_resend_makes_one_request_and_other_content_is_refused(self):
        first = api.leave_apply(self.payload())
        again = api.leave_apply(self.payload())
        self.assertEqual(len(Site.made), 1)
        self.assertTrue(again.get('repeated'))
        self.assertEqual(again['name'], first['name'])
        self.assertEqual(self.code(api.leave_apply, self.payload(to_date='2026-12-23')), 'request_id_mismatch')

    def test_a_resend_kept_later_with_another_time_is_a_repeat(self):
        # The app sends at once, gets no answer, keeps it and sends it later with made_at and clock_offset_s.
        first = api.leave_apply(self.payload())
        later = api.leave_apply(self.payload(made_at=(NOW - timedelta(minutes=5)).isoformat(), clock_offset_s=3))
        self.assertTrue(later.get('repeated'))
        self.assertEqual(later['name'], first['name'])
        self.assertEqual(len(Site.made), 1)

    def test_a_late_request_is_kept_with_its_time_and_a_too_old_one_is_refused(self):
        made_at = (NOW - timedelta(days=2)).isoformat()
        api.leave_apply(self.payload(made_at=made_at, clock_offset_s=60))
        (row,) = self.log.by_id('leave-request-00000001')
        self.assertEqual(row.made_on_phone_at, NOW - timedelta(days=2) + timedelta(seconds=60))
        self.assertEqual(self.code(api.leave_apply, self.payload(request_id='leave-request-00000002',
                                                                 made_at=(NOW - timedelta(days=8)).isoformat())),
                         'too_old_to_save')
        self.assertEqual(len(Site.made), 1)

    def test_refused_without_an_employee_record_when_switched_off_or_unreadable(self):
        self.stored['leave_apply'] = 'no'
        self.assertEqual(self.code(api.leave_apply, self.payload()), 'leave_apply_off')
        self.stored.clear()
        self.assertEqual(self.code(api.leave_apply, self.payload(from_date='soon', request_id='leave-request-00000002')),
                         'leave_invalid')
        self.employees.clear()
        self.assertEqual(self.code(api.leave_apply, self.payload(request_id='leave-request-00000003')), 'no_employee')
        self.assertEqual(Site.made, [])

    def test_every_write_needs_a_request_id_from_the_phone_app(self):
        headers = {'X-App-Version': '1.4.0'}
        frappe.get_request_header = lambda key, default=None: headers.get(key, default)
        self.addCleanup(delattr, frappe, 'get_request_header')
        self.log.headers.update(headers)
        self.assertEqual(self.code(api.leave_apply, self.payload(request_id=None)), 'request_id_needed')
        self.docs['HR-LAP-9'] = Leave(name='HR-LAP-9', employee='EMP-1', status='Open', docstatus=0, modified='M1')
        self.assertEqual(self.code(api.leave_cancel, 'HR-LAP-9', modified='M1'), 'request_id_needed')
        self.assertEqual(Site.made, [])
        self.assertNotIn('saved', self.docs['HR-LAP-9'])

    def test_the_row_names_the_request_it_made(self):
        api.leave_apply(self.payload())
        (row,) = self.log.by_id('leave-request-00000001')
        self.assertEqual((row.reference_doctype, row.reference_name), ('Leave Application', 'HR-LAP-1'))

    def test_only_an_approver_on_record_is_taken(self):
        api.leave_apply(self.payload(leave_approver='deputy@x'))
        self.assertEqual(Site.made[0]['leave_approver'], 'deputy@x')
        for n, sent in enumerate(('friend@x', 'person@x')):
            self.assertEqual(self.code(api.leave_apply, self.payload(leave_approver=sent,
                                                                     request_id=f'leave-request-0000001{n}')),
                             'leave_approver_invalid', sent)
        self.on_record = ['deputy@x']
        api.leave_apply(self.payload(request_id='leave-request-00000030'))
        self.assertIsNone(Site.made[1]['leave_approver'],
                          "none sent and the Employee's own is not on record: left for Frappe HR to decide")
        self.on_record = []  # the person set their approver themselves: none counts
        self.assertEqual(self.code(api.leave_apply, self.payload(leave_approver='boss@x',
                                                                 request_id='leave-request-00000020')),
                         'leave_approver_invalid')
        self.assertEqual(len(Site.made), 2)

    def test_none_sent_takes_the_departments_first_approver_as_frappe_hrs_form_does(self):
        # No leave approver on the Employee: the department's first (by row order), when it is on record.
        self.own_approver = None
        self.on_record = ['first@x', 'second@x']
        api.leave_apply(self.payload())
        self.assertEqual(Site.made[0]['leave_approver'], 'first@x')
        self.on_record = []  # set by the person themselves: none
        api.leave_apply(self.payload(request_id='leave-request-00000040'))
        self.assertIsNone(Site.made[1]['leave_approver'])

    def test_a_named_code_and_a_passing_error_go_through_unchanged(self):
        class Unavailable(Refused):
            http_status_code = 503  # read-only mode, a locked document: the phone tries again later
        original = Leave.insert
        try:
            def wfh(doc, ignore_permissions=False):
                frappe.local.response['code'] = 'wfh_not_for_supervisors'
                raise Refused('Work from home is not for supervisors.')
            Leave.insert = wfh
            self.assertEqual(self.code(api.leave_apply, self.payload(request_id='leave-request-00000060')),
                             'wfh_not_for_supervisors')

            def busy(doc, ignore_permissions=False):
                raise Unavailable('The site is in read-only mode.')
            Leave.insert = busy
            frappe.local.response.clear()
            with self.assertRaises(Unavailable):
                api.leave_apply(self.payload(request_id='leave-request-00000061'))
            self.assertNotEqual(frappe.local.response.get('code'), 'leave_refused')

            def locked(doc, ignore_permissions=False):
                raise frappe.DocumentLockedError('This document is locked by another save. Try again.')
            Leave.insert = locked
            frappe.local.response.clear()
            with self.assertRaises(frappe.DocumentLockedError):
                api.leave_apply(self.payload(request_id='leave-request-00000062'))
            self.assertNotEqual(frappe.local.response.get('code'), 'leave_refused', 'a locked document is tried again')
        finally:
            Leave.insert = original

    def test_frappe_hrs_own_refusals_come_with_a_code(self):
        class Overlap(Refused):
            pass
        original = Leave.insert
        for n, (raised, code) in enumerate(((Overlap('Employee has already applied for leave on these days.'), 'leave_refused'),
                                            (Denied('No permission for Leave Application'), 'not_allowed'))):
            def insert(doc, ignore_permissions=False, raised=raised):
                raise raised
            Leave.insert = insert
            try:
                frappe.cleared.clear()
                self.assertEqual(self.code(api.leave_apply, self.payload(request_id=f'leave-request-0000005{n}')), code)
                self.assertTrue(frappe.cleared, 'the sentence once: earlier messages cleared')
            finally:
                Leave.insert = original

    # ---------- withdrawing ----------

    def test_the_person_withdraws_their_own_open_request(self):
        self.docs['HR-LAP-9'] = Leave(name='HR-LAP-9', employee='EMP-1', status='Open', docstatus=0, modified='M1')
        out = api.leave_cancel('HR-LAP-9', modified='M1', request_id='leave-cancel-0000001')
        doc = self.docs['HR-LAP-9']
        # Discarded (Frappe HR's own withdrawal; `status` is at permission level 1, so it is never written directly).
        self.assertEqual((doc['status'], doc['docstatus'], doc['discarded'], doc.get('saved'), doc['checked']),
                         ('Cancelled', 2, 1, None, ['read']))
        self.assertEqual((out['status'], out['already']), ('Cancelled', False))
        again = api.leave_cancel('HR-LAP-9', modified='M1', request_id='leave-cancel-0000001')
        self.assertTrue(again.get('repeated'))
        self.assertEqual(doc['discarded'], 1, 'once')
        self.assertEqual(self.locked, ['HR-LAP-9'], 'read locked (for_update) before deciding')
        (row,) = self.log.by_id('leave-cancel-0000001')
        self.assertEqual((row.reference_doctype, row.reference_name), ('Leave Application', 'HR-LAP-9'))

    def test_a_withdrawal_that_did_not_take_is_refused(self):
        self.docs['HR-LAP-4'] = Leave(name='HR-LAP-4', employee='EMP-1', status='Open', docstatus=0, modified='M1',
                                      no_on_discard=True)
        self.assertEqual(self.code(api.leave_cancel, 'HR-LAP-4', modified='M1', request_id='leave-cancel-0000008'),
                         'leave_refused')
        self.docs['HR-LAP-3'] = Leave(name='HR-LAP-3', employee='EMP-1', status='Open', docstatus=0, modified='M1',
                                      refuse=Denied('No permission'))
        self.assertEqual(self.code(api.leave_cancel, 'HR-LAP-3', modified='M1', request_id='leave-cancel-0000009'),
                         'not_allowed')

    def test_modified_in_another_form_of_the_same_moment_is_the_same(self):
        self.docs['HR-LAP-2'] = Leave(name='HR-LAP-2', employee='EMP-1', status='Open', docstatus=0,
                                      modified=datetime(2026, 12, 13, 10, 0, 0, 500000))
        out = api.leave_cancel('HR-LAP-2', modified='2026-12-13 10:00:00.500000', request_id='leave-cancel-0000010')
        self.assertEqual(out['status'], 'Cancelled')

    def test_another_persons_a_decided_or_a_changed_request_is_refused(self):
        self.docs['HR-LAP-8'] = Leave(name='HR-LAP-8', employee='EMP-2', status='Open', docstatus=0, modified='M1')
        self.docs['HR-LAP-7'] = Leave(name='HR-LAP-7', employee='EMP-1', status='Approved', docstatus=1, modified='M1')
        self.docs['HR-LAP-6'] = Leave(name='HR-LAP-6', employee='EMP-1', status='Open', docstatus=0, modified='M2')
        self.assertEqual(self.code(api.leave_cancel, 'HR-LAP-8', request_id='leave-cancel-0000002'), 'not_yours')
        self.assertEqual(self.code(api.leave_cancel, 'HR-LAP-404', request_id='leave-cancel-0000005'), 'not_yours',
                         'a made-up name gets the same answer: nothing tells whether it exists')
        self.assertEqual(self.code(api.leave_cancel, ['HR-LAP-6'], request_id='leave-cancel-0000006'), 'not_yours',
                         'a name that is no plain text')
        self.docs['HR-LAP-5'] = Leave(name='HR-LAP-5', employee='EMP-2', status='Open', docstatus=0, modified='M1')
        read = frappe.db.get_value
        frappe.db.get_value = lambda doctype, filters, fields=None, as_dict=False: (
            'EMP-1' if filters == 'HR-LAP-5' else read(doctype, filters, fields, as_dict))
        self.assertEqual(self.code(api.leave_cancel, 'HR-LAP-5', request_id='leave-cancel-0000007'), 'not_yours',
                         'the document read is checked again: it changed between the two reads')
        frappe.db.get_value = read
        self.assertEqual(self.code(api.leave_cancel, 'HR-LAP-7', request_id='leave-cancel-0000003'), 'leave_decided')
        self.assertEqual(self.code(api.leave_cancel, 'HR-LAP-6', modified='M1', request_id='leave-cancel-0000004'),
                         'leave_changed')
        self.assertTrue(all('saved' not in d and 'discarded' not in d for d in self.docs.values()))

    # ---------- reading ----------

    def test_my_leave_reads_only_my_own_in_pages_as_me(self):
        asked = []
        frappe.get_meta = lambda doctype: types.SimpleNamespace(has_field=lambda f: f == 'custom_wfh_status')
        frappe.get_list = lambda doctype, **kw: asked.append((doctype, kw)) or [Row(name='A')] * kw['limit_page_length']
        out = api.my_leave(start='50', limit='500')
        ((doctype, kw),) = asked
        self.assertEqual((doctype, kw['filters'], kw['limit_start'], kw['limit_page_length']),
                         ('Leave Application', {'employee': 'EMP-1'}, 50, 100), 'own only, at most 100 a page')
        self.assertIn('custom_wfh_status', kw['fields'])
        self.assertNotIn('custom_wfh_from_date', kw['fields'], 'a field the site lacks is not asked')
        self.assertEqual((out['start'], out['limit'], out['more']), (50, 100, True))
        self.assertTrue(kw['order_by'].endswith('name desc'), 'name last: pages stay stable')


class Paging(unittest.TestCase):
    def setUp(self):
        frappe.local.response.clear()
        frappe.db = types.SimpleNamespace(get_value=lambda *a, **k: 'EMP-1')
        patch = mock.patch.object(api, 'require_user', lambda: 'person@x')
        patch.start()
        self.addCleanup(patch.stop)

    def test_my_attendance_by_month_and_unchanged_without(self):
        asked = []
        frappe.get_all = lambda doctype, **kw: asked.append(kw) or []
        api.my_attendance()
        api.my_attendance(month='2026-11')
        old, month = asked
        self.assertEqual((old['filters'], old['limit']), ({'entry_type': 'Self', 'employee': 'EMP-1'}, 100))
        self.assertEqual((month['filters']['attendance_date'], month['limit']),
                         (['between', ['2026-11-01', '2026-11-30']], 500))
        self.assertEqual(month['fields'], old['fields'])
        with self.assertRaises(Refused):
            api.my_attendance(month='November')
        self.assertEqual(frappe.local.response.get('code'), 'month_invalid')

    def test_team_reads_the_next_500_from_offset(self):
        queries = []
        total = {'n': 1203}

        def sql(query, values=None, as_dict=False):
            queries.append(query)
            if 'COUNT(*)' in query:
                return [Row(total=total['n'], missing=0)]
            start = int(query.rsplit('OFFSET', 1)[1])
            return [Row(employee=f'E{i}', supervisor='sup@x', team_supervisor='sup@x', department='Civil')
                    for i in range(start, min(start + 500, total['n']))]
        frappe.db = types.SimpleNamespace(sql=sql)
        frappe.get_doc = lambda *a, **k: Row(name='SITE-1')
        frappe.get_all = lambda *a, **k: []
        stubs = dict(require_site=lambda site: Row(name=site), site_access=lambda site, role, user: role == 'Approver',
                     supervised_users=lambda site, user: [])
        for name, value in stubs.items():
            patch = mock.patch.object(api, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        for module, name, value in ((api.teams, 'may_request', lambda site, user: False),
                                    (api.teams, 'marking_departments', lambda site, user: set()),
                                    (api.teams, 'project_manager_anywhere', lambda user: True),
                                    (api.service, 'shift_details', lambda site, shift: {'attendance_date': '2026-12-13'})):
            patch = mock.patch.object(module, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        sync = types.ModuleType('face_sync')
        sync.may_ask_reregistration = lambda *a: False
        patch = mock.patch.dict(sys.modules, {'erpnext_drive_integrations.custom_hr.face_sync': sync})
        patch.start()
        self.addCleanup(patch.stop)
        import erpnext_drive_integrations.custom_hr as package
        patch = mock.patch.object(package, 'face_sync', sync, create=True)
        patch.start()
        self.addCleanup(patch.stop)
        first = api.team('SITE-1', 'Day')
        self.assertEqual((len(first['workers']), first['truncated'], first['offset'], first['next_offset']),
                         (500, True, 0, 500), 'an older app that sends no offset gets the first 500, as before')
        second = api.team('SITE-1', 'Day', offset='500')
        self.assertEqual((second['workers'][0]['employee'], second['next_offset']), ('E500', 1000))
        last = api.team('SITE-1', 'Day', offset=1000)
        self.assertEqual((len(last['workers']), last['truncated'], last['next_offset']), (203, False, None))
        self.assertIn('ORDER BY e.employee_name, a.employee LIMIT 500 OFFSET 1000', queries[-1],
                      'a stable order, so a page never repeats or skips a worker')
        api.team('SITE-1', 'Day', offset='-5')
        self.assertTrue(queries[-1].endswith('OFFSET 0'), 'a negative offset is the start')


class Unassigned(unittest.TestCase):
    def test_unassigned_still_answers_its_first_500(self):
        queries = []

        def sql(query, values=None, as_dict=False):
            queries.append(query)
            return [Row(name='E1', employee_name='A')] if as_dict else [(1,)]
        frappe.db = types.SimpleNamespace(sql=sql, get_value=lambda *a, **k: 'C1')
        frappe.get_all = lambda *a, **k: []
        for name, value in (('require_user', lambda: 'admin@x'), ('is_manager', lambda user: True)):
            patch = mock.patch.object(api, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        out = api.unassigned('A', site='SITE-1')
        self.assertEqual(([w['name'] for w in out['workers']], out['total'], out['truncated']), (['E1'], 1, False))
        self.assertTrue(queries[0].endswith('ORDER BY e.employee_name LIMIT 500'))


class Contract(unittest.TestCase):
    def test_the_new_calls_read_with_get_and_write_with_post(self):
        source = (HR / 'api.py').read_text(encoding='utf-8')
        for name, method in (('leave_apply', "['POST']"), ('leave_cancel', "['POST']"), ('my_leave', "['GET']"),
                             ('my_attendance', "['GET']")):
            self.assertIn(f"@frappe.whitelist(methods={method})\ndef {name}(", source)

    def test_the_fingerprint_is_renewed(self):
        self.assertEqual(contract.compute(), contract.FINGERPRINT)


if __name__ == '__main__':
    unittest.main()
