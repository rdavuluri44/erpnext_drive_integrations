"""HR's work for other people from the key phone (P2xx, R29; custom_hr/hr_writes.py).

The rules without Frappe: the leave fields HR may set, the day and status of a marked day, the reason, the contact
fields that may change, what cancelling a leave does. Then the calls' shape: each write a signed decision guarded
first, read with GET and written with POST, kept once per request ID, and the contract renewed. The live part
(Frappe HR's own permissions and rules, guards.validate_attendance) runs on the test site.
"""
import ast
import importlib.util
import json
import sys
import re
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
HR = ROOT / 'erpnext_drive_integrations' / 'custom_hr'
sys.path.insert(0, str(ROOT))

sys.modules.setdefault('frappe', types.ModuleType('frappe'))
from erpnext_drive_integrations.custom_hr import owner_rules  # noqa: E402
_spec = importlib.util.spec_from_file_location('hr_writes_rules', HR / 'hr_writes.py')
w = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(w)


def code(fn, *args):
    try:
        fn(*args)
    except w.Invalid as error:
        return error.code
    raise AssertionError('not refused')


class LeaveFields(unittest.TestCase):
    def sent(self, **extra):
        return dict(dict(leave_type='Casual Leave', from_date='2026-12-20', to_date='2026-12-22'), **extra)

    def test_only_the_listed_fields_are_taken(self):
        got = w.leave_fields(self.sent(employee='HR-EMP-9', status='Approved', company='X', description=' ill '))
        self.assertEqual(got, dict(leave_type='Casual Leave', from_date='2026-12-20', to_date='2026-12-22',
                                   half_day=0, description='ill'))

    def test_a_half_day_is_a_day_of_the_leave(self):
        self.assertEqual(w.leave_fields(self.sent(to_date='2026-12-20', half_day=1))['half_day_date'], '2026-12-20')
        self.assertEqual(w.leave_fields(self.sent(half_day='1', half_day_date='2026-12-21'))['half_day_date'],
                         '2026-12-21')
        self.assertEqual(code(w.leave_fields, self.sent(half_day=1)), 'leave_dates_invalid')
        self.assertEqual(code(w.leave_fields, self.sent(half_day=1, half_day_date='2026-12-25')), 'leave_dates_invalid')

    def test_bad_values_are_refused_with_their_code(self):
        self.assertEqual(code(w.leave_fields, self.sent(leave_type='')), 'leave_type_needed')
        self.assertEqual(code(w.leave_fields, self.sent(to_date=None)), 'leave_dates_needed')
        self.assertEqual(code(w.leave_fields, self.sent(to_date='2026-12-19')), 'leave_dates_invalid')
        self.assertEqual(code(w.leave_fields, self.sent(from_date='20/12/2026')), 'hr_invalid')
        self.assertEqual(code(w.leave_fields, self.sent(leave_type=5)), 'hr_invalid')
        self.assertEqual(code(w.leave_fields, self.sent(description='x' * 2001)), 'hr_invalid')
        self.assertEqual(code(w.leave_fields, ['not', 'a', 'dict']), 'hr_invalid')


class Day(unittest.TestCase):
    def test_a_day_up_to_today_with_a_known_status(self):
        self.assertEqual(w.day('2026-12-14', '2026-12-14'), '2026-12-14')
        self.assertEqual(code(w.day, '2026-12-15', '2026-12-14'), 'day_invalid')
        self.assertEqual(code(w.day, '', '2026-12-14'), 'day_invalid')
        for status in w.STATUSES:
            self.assertEqual(w.status_of(status), status)
        self.assertNotIn('On Leave', w.STATUSES)
        for bad in ('On Leave', 'present', None):
            self.assertEqual(code(w.status_of, bad), 'status_unknown')


class Reason(unittest.TestCase):
    def test_five_to_a_thousand_characters_trimmed(self):
        self.assertEqual(w.reason_of('  came late  '), 'came late')
        self.assertEqual(code(w.reason_of, ' abc '), 'reason_needed')
        self.assertEqual(code(w.reason_of, None), 'reason_needed')
        self.assertEqual(code(w.reason_of, 'x' * 1001), 'reason_too_long')
        self.assertEqual(code(w.reason_of, 12345), 'hr_invalid')


class Contact(unittest.TestCase):
    NOW = {'relation': 'Brother', 'current_address': 'Old street 1', 'person_to_be_contacted': None}

    def test_only_the_safe_fields_that_change(self):
        got = w.contact_changes({'relation': ' Brother ', 'current_address': 'New street 2', 'person_to_be_contacted': None},
                                self.NOW)
        self.assertEqual(got, {'current_address': 'New street 2'})
        self.assertEqual(w.contact_changes({'current_address': ''}, self.NOW), {'current_address': ''})
        self.assertEqual(w.contact_changes({'relation': 'Brother'}, self.NOW), {})

    def test_the_mobile_and_the_personal_mail_are_checked(self):
        # Q3 (owner's answer on #383): HR may change them; the mobile has 10 to 15 digits, the mail one @ and a dot.
        self.assertEqual(w.contact_changes({'cell_number': '+91 98765-43210', 'personal_email': 'a@b.in'}, {}),
                         {'cell_number': '+91 98765-43210', 'personal_email': 'a@b.in'})
        self.assertEqual(w.contact_changes({'cell_number': ''}, {'cell_number': '9876543210'}), {'cell_number': ''})
        for bad in ('12345', '98765x43210', '1' * 16):
            self.assertEqual(code(w.contact_changes, {'cell_number': bad}, {}), 'mobile_invalid', bad)
        for bad in ('a@b', 'a b@c.in', 'nobody'):
            self.assertEqual(code(w.contact_changes, {'personal_email': bad}, {}), 'email_invalid', bad)

    def test_the_tail_is_the_last_ten_digits(self):
        self.assertEqual(w.tail('+91 98765 43210'), '9876543210')
        self.assertEqual(w.tail('09876543210'), '9876543210')
        self.assertIsNone(w.tail('12345'))
        self.assertIsNone(w.tail(None))

    def test_never_money_identity_or_access(self):
        for field in ('bank_ac_no', 'ctc', 'user_id', 'status', 'company',
                      'department', 'leave_approver', 'date_of_joining'):
            self.assertNotIn(field, w.CONTACT_FIELDS)
            self.assertEqual(code(w.contact_changes, {field: 'x'}, {}), 'field_not_allowed')

    def test_bad_values(self):
        self.assertEqual(code(w.contact_changes, {}, {}), 'hr_invalid')
        self.assertEqual(code(w.contact_changes, {'relation': 5}, {}), 'hr_invalid')
        self.assertEqual(code(w.contact_changes, {'relation': 'x' * 141}, {}), 'too_long')


class Allocation(unittest.TestCase):
    def sent(self, **extra):
        return dict(dict(leave_type=' Casual Leave ', from_date='2027-01-01', to_date='2027-12-31',
                         new_leaves_allocated='12'), **extra)

    def test_kind_period_and_days_in_halves(self):
        self.assertEqual(w.allocation_fields(self.sent(employee='X', carry_forward=1)),
                         {'leave_type': 'Casual Leave', 'from_date': '2027-01-01', 'to_date': '2027-12-31',
                          'new_leaves_allocated': 12.0})
        self.assertEqual(w.allocation_fields(self.sent(new_leaves_allocated=1.5))['new_leaves_allocated'], 1.5)

    def test_bad_values_are_refused_with_their_code(self):
        self.assertEqual(code(w.allocation_fields, self.sent(leave_type='')), 'leave_type_needed')
        self.assertEqual(code(w.allocation_fields, self.sent(to_date='')), 'leave_dates_needed')
        self.assertEqual(code(w.allocation_fields, self.sent(to_date='2026-12-31')), 'leave_dates_invalid')
        for bad in (0, -1, '0.3', 367, 'NaN', 'Infinity', 'many', None, True):
            self.assertEqual(code(w.allocation_fields, self.sent(new_leaves_allocated=bad)), 'days_invalid', bad)
        self.assertEqual(code(w.allocation_fields, 'x'), 'hr_invalid')


class LeaveStep(unittest.TestCase):
    def test_what_cancelling_does(self):
        self.assertEqual(w.leave_step(0, 'Open'), 'withdraw')
        self.assertEqual(w.leave_step(1, 'Approved'), 'cancel')
        self.assertEqual(w.leave_step(1, 'Rejected'), 'cancel')
        self.assertEqual(w.leave_step(2, 'Approved'), 'already')
        self.assertEqual(w.leave_step(0, 'Cancelled'), 'already')
        self.assertEqual(code(w.leave_step, 0, 'Approved'), 'leave_decided')


class Shape(unittest.TestCase):
    WRITES = ('leave_apply', 'leave_allocate', 'allocation_decide', 'leave_cancel', 'attendance_mark', 'attendance_correct', 'contact_save',
              'relink')

    def test_every_write_is_a_signed_decision_guarded_first(self):
        tree = ast.parse((HR / 'hr_writes.py').read_text(encoding='utf-8'))
        found = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
        for name in self.WRITES:
            first = [ast.unparse(s) for s in found[name].body[:4]]
            self.assertIn("presence.guard('approve')", first, name)
            self.assertLess(first.index("presence.guard('approve')"),
                            next(i for i, s in enumerate(found[name].body) if 'require_hr' in ast.unparse(s)), name)

    def test_no_business_document_skips_permissions(self):
        source = (HR / 'hr_writes.py').read_text(encoding='utf-8')
        # Only the Activity Log line is written past permissions (#391's re-link checks write permission itself).
        self.assertEqual(source.count('ignore_permissions=True'), 1)
        self.assertIn("'doctype': 'Activity Log'", source)

    def test_reads_with_get_writes_with_post_once_per_request_id(self):
        source = (HR / 'api.py').read_text(encoding='utf-8')
        self.assertIn("@frappe.whitelist(methods=['GET'])\ndef hr_employee_contact(", source)
        for name in ('hr_leave_apply', 'hr_leave_allocate', 'hr_leave_allocation_decide', 'hr_leave_cancel', 'hr_attendance_mark', 'hr_attendance_correct',
                     'hr_employee_contact_save', 'hr_employee_relink'):
            self.assertIn(f"@frappe.whitelist(methods=['POST'])\ndef {name}(", source)
            self.assertIn(f"request_log.once('{name}', request_id,", source)

    def test_every_path_hooks_are_registered(self):
        hooks = (HR / 'hooks.py').read_text(encoding='utf-8')
        employee = next(line for line in hooks.splitlines() if line.strip().startswith('"Employee":'))
        leave = next(line for line in hooks.splitlines() if line.strip().startswith('"Leave Application":'))
        for name in ('one_number_one_person', 'tell_contact_changed', 'stamp_link'):  # #391: the server stamps the link
            self.assertRegex(employee, rf'"validate": \[[^\]]*"erpnext_drive_integrations\.custom_hr\.hr_writes\.{name}"')
        for event, name in (('validate', 'maker_never_approves'), ('before_submit', 'maker_never_approves'),
                            ('validate', 'not_their_approver')):
            self.assertRegex(leave, rf'"{event}": \[[^\]]*"erpnext_drive_integrations\.custom_hr\.hr_writes\.{name}"')

    def test_the_fingerprint_is_renewed(self):
        spec = importlib.util.spec_from_file_location('contract_now', HR / 'contract.py')
        contract = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(contract)
        self.assertEqual(contract.compute(), contract.FINGERPRINT)


# ---------- the real calls over a small fake Frappe ----------

class Refused(Exception):
    http_status_code = 417


class Denied(Refused):
    http_status_code = 403


class Changed(Refused):
    pass


class Locked(Refused):
    pass


class Clash(Exception):
    """MariaDB's deadlock or "Record has changed since last read" (Frappe's QueryDeadlockError)."""


class Missing(Refused):
    http_status_code = 404


def _match(row, filters):
    for key, want in filters.items():
        have = row.get(key)
        if isinstance(want, list):
            op, value = want
            ok = {'!=': lambda: have != value, '<': lambda: have is not None and have < value, '<=': lambda: have is not None and str(have) <= value,
                  '>=': lambda: have is not None and str(have) >= value, 'in': lambda: have in value,
                  'like': lambda: value.strip('%') in str(have or '')}[op]()
            if not ok:
                return False
        elif have != want:
            return False
    return True


class Site:
    """The documents of one fake site, and the Frappe calls hr_writes makes on them."""

    def __init__(self):
        self.docs, self.logs, self.count = {}, [], 0
        self.turn_status = None  # HRMS saving a day with another status
        self.refuse_insert = None  # a Frappe HR rule refusing the insert
        frappe = types.ModuleType('frappe')
        frappe.ValidationError, frappe.PermissionError, frappe.TimestampMismatchError = Refused, Denied, Changed
        frappe.QueryDeadlockError = Clash
        frappe.DocumentLockedError, frappe.DoesNotExistError = Locked, Missing
        frappe.local = types.SimpleNamespace(response={})
        frappe.parse_json = __import__('json').loads
        frappe.clear_messages = lambda: None
        frappe.utils = types.SimpleNamespace(nowdate=lambda: '2026-12-14')
        self.locks, self.set_values, self.before_submit, self.comments, self.no_write = [], [], [], [], set()
        self.before_cancel = []
        frappe.db = types.SimpleNamespace(get_value=self.get_value, exists=self.exists,
                                          sql=self.sql, commit=lambda: self.locks.append('commit'),
                                          set_value=self.set_value, get_default=lambda key: self.defaults.get(key))
        self.defaults = {}
        frappe.conf = {'custom_hr_owners': [{'user': 'owner@x', 'sub': 's-1'}]}
        self.reads = []  # (doctype, locking read or not)
        frappe.get_all = lambda doctype, filters=None, fields=None, pluck=None, **more: self.reads.append(
            (doctype, bool(more.get('for_update')))) or [
            r.get(pluck) if pluck else {f: r.get(f) for f in fields} for r in self.rows(doctype)
            if _match({k: (str(v).lower() if k == 'email' else v) for k, v in r.items()}, filters or {})]
        self.mails = []
        frappe.flags = types.SimpleNamespace(get=lambda key: False)
        self.fields = {}
        frappe.get_meta = lambda doctype: types.SimpleNamespace(
            has_field=lambda field: field in self.fields.get(doctype, {'custom_waits_second_approver', 'custom_second_approver_pending'}))
        frappe.session = types.SimpleNamespace(user='hr@x')
        frappe.sendmail = lambda **mail: self.mails.append(mail)
        self.queued = []
        frappe.enqueue = lambda method, **kw: self.queued.append((method, kw))
        frappe.get_doc = self.get_doc
        self.readable = None  # None: HR may read every Employee
        frappe.has_permission = lambda doctype, ptype, doc=None, user=None: (
            self.readable is None or doc in self.readable) if self.find(doctype, doc) else (_ for _ in ()).throw(Missing(doc))
        frappe.copy_doc = lambda doc: self.new(dict((k, v) for k, v in doc.items() if k not in ('name', 'docstatus', 'modified')))
        self.frappe = frappe

    def put(self, **values):
        values.setdefault('docstatus', 0)
        values.setdefault('modified', '2026-12-10 10:00:00')
        self.docs[(values['doctype'], values['name'])] = dict(values)

    def sql(self, query, values=(), as_dict=False):
        """The Employee lock, and hr_writes._locked's share-mode reads (their filters read back from the query)."""
        if 'FROM `tabEmployee`' in query and query.rstrip().endswith('FOR UPDATE'):
            self.locks.append(values[0])
            return [(values[0],)]
        assert query.rstrip().endswith('LOCK IN SHARE MODE'), query
        doctype = re.search(r'FROM `tab(.+?)`', query).group(1)
        fields = re.findall(r'`(\w+)`', query.split(' FROM ')[0])
        filters = {}
        for (key, op), value in zip(re.findall(r'`(\w+)` (<=|>=|=) %s', query), values):
            filters[key] = value if op == '=' else [op, value]
        self.reads.append((doctype, True))
        return [{f: r.get(f) for f in fields} for r in self.rows(doctype) if _match(r, filters)]

    def set_value(self, doctype, name, field, value=None, update_modified=True):
        for key, one in (field.items() if isinstance(field, dict) else [(field, value)]):
            self.set_values.append((doctype, name, key, one))
            self.docs[(doctype, name)][key] = one

    def rows(self, doctype):
        return [d for (t, _), d in self.docs.items() if t == doctype]

    def find(self, doctype, which):
        if isinstance(which, dict):
            return next((r for r in self.rows(doctype) if _match(r, which)), None)
        return self.docs.get((doctype, which))

    def exists(self, doctype, which=None):
        row = self.find(doctype, which)
        return row and row['name']

    def get_value(self, doctype, which, fields='name', as_dict=False, for_update=False):
        row = self.find(doctype, which)
        if not row:
            return None
        if isinstance(fields, list):
            return {f: row.get(f) for f in fields}
        return row.get(fields)

    def get_doc(self, first, name=None, for_update=False):
        if isinstance(first, dict):
            return self.new(first)
        row = self.docs.get((first, name))
        if not row:
            raise Missing(name)
        return self.new(dict(row))

    def new(self, values):
        site = self

        class Doc(dict):
            def __getattr__(self, key):
                return self.get(key)

            def __setattr__(self, key, value):
                self[key] = value

            def check_permission(self, ptype):
                pass

            def insert(self, ignore_permissions=False):
                if self.doctype == 'Activity Log':
                    site.logs.append(dict(self))
                    site.docs[('Activity Log', f'LOG-{len(site.logs)}')] = dict(self, name=f'LOG-{len(site.logs)}')
                    return
                if site.refuse_insert:
                    raise Refused(site.refuse_insert)
                site.count += 1
                self.name = self.get('name') or f'NEW-{site.count}'
                self.docstatus, self.modified = 0, '2026-12-14 09:00:00'
                self.owner = self.get('owner') or site.frappe.session.user
                site.docs[(self.doctype, self.name)] = dict(self)

            def stored(self, **values):
                self.update(values, modified='2026-12-14 09:30:00')
                site.docs[(self.doctype, self.name)] = dict(self)

            def submit(self):
                for hook in site.before_submit:  # Frappe's before_submit hooks, where a test registers them
                    hook(self)
                self.stored(docstatus=1, status=site.turn_status or self.status)

            def cancel(self):
                if self.docstatus != 1:  # Frappe cancels only a submitted document
                    raise Refused('Cannot cancel a draft.')
                for hook in site.before_cancel:
                    hook(self)
                self.stored(docstatus=2)

            def set(self, key, value):
                self[key] = value

            def delete(self):
                site.docs.pop((self.doctype, self.name))

            def discard(self):
                if self.docstatus != 0:  # Frappe's Discard: drafts only, with write permission
                    raise Refused('Only draft documents can be discarded')
                if (self.doctype, self.name) in site.no_write:
                    raise Denied('No permission to write')
                self.stored(docstatus=2, status='Cancelled')

            def add_comment(self, comment_type, text):
                site.comments.append((self.doctype, self.name, comment_type, text))

            def save(self):
                self.stored()

            def reload(self):
                key = (self.doctype, self.name)
                self.clear()
                dict.update(self, site.docs[key])

        return Doc(values)


class Calls(unittest.TestCase):
    """leave_apply, leave_cancel, attendance_mark, attendance_correct, contact and contact_save as they run."""

    def setUp(self):
        self.site = site = Site()
        site.put(doctype='Employee', name='EMP-1', company='Co', status='Active', user_id='worker@x',
                 company_email='worker@x', cell_number='9000000001', leave_approver='boss@x', relation='Mother',
                 current_address='Street 1')
        site.put(doctype='Employee', name='EMP-HR', company='Co', status='Active', user_id='hr@x')
        site.put(doctype='Employee', name='EMP-HR2', company='Co', status='Active', user_id=None,
                 personal_email='hr@x')
        site.put(doctype='Employee', name='EMP-HR3', company='Co', status='Active', user_id=None, cell_number='+91 90000 00009')
        site.put(doctype='Employee', name='EMP-OWN', company='Co', status='Active', user_id='owner@x', cell_number='9000000077')
        self.decided = []
        self.settings = {'hr_attendance_on_phone': 'yes', 'leave_allocation_second_approver_days': 0}
        self.me, self.roles = ['hr@x'], {}
        site.frappe.get_roles = lambda user: self.roles.get(user, ['HR User'])
        self.late = None
        self.native = False  # a call from the phone app (X-App-Version)
        self.wfh_days = set()
        self.on_record = {}

        def stop(message, code='refused', exc=None):
            site.frappe.local.response['code'] = code
            raise (exc or Refused)(message)

        def same_human(user, employee):
            row = site.find('Employee', employee) or {}
            return (row.get('user_id') == user or user in (row.get('personal_email'), row.get('company_email'))
                    or (user == 'hr@x' and str(row.get('cell_number') or '').replace(' ', '')[-10:] == '9000000009'))

        presence = types.SimpleNamespace(
            guard=lambda action: self.decided.append(action),
            decides=lambda doctype, name, field=None, protective=False: self.decided.append((doctype, name, field, protective)),
            same_value=lambda sent, current, moment=False: sent is not None and str(sent) == str(current),
            setting=lambda key: self.settings.get(key, [] if key == 'hr_link_trusted_users' else None),
            made_offline_at=lambda: self.late)
        modules = {
            'frappe': site.frappe,
            'erpnext_drive_integrations': types.ModuleType('erpnext_drive_integrations'),
            'erpnext_drive_integrations.custom_hr': types.SimpleNamespace(
                app_settings=types.SimpleNamespace(EVERYONE_ROLES=frozenset({'All', 'Guest', 'Desk User', 'Employee'})),
                presence=presence, service=types.SimpleNamespace(stop=stop, lock_employee=lambda e: site.locks.append(e)),
                request_log=types.SimpleNamespace(native=lambda: self.native, _busy=lambda: (Clash,),
                                                  undone=lambda error: type(error).__name__ == 'QueryDeadlockError'),
                work_from_home=types.SimpleNamespace(same_human=same_human, field_set_by=lambda e, f, creator=False: (
                    next((v['owner'] for v in reversed(site.rows('Version')) if v.get('docname') == e), None)
                    or (site.find('Employee', e) or {}).get('owner')), approvers_on_record=lambda e: self.on_record.get(e, ['boss@x']),
                                                     approved_day=lambda e, d: 'LA-WFH' if (e, d) in self.wfh_days else None)),
            'erpnext_drive_integrations.custom_hr.access': types.SimpleNamespace(
                is_hr=lambda user: user == 'hr@x' or bool(self.roles.get(user)), require_user=lambda: self.me[0], OWNERS_KEY='custom_hr_owners',
                holds_role=lambda user, role: user != 'Administrator' and role in site.frappe.get_roles(user)),
            # P398: who the owner is (ownership.py) is tested in test_owner_and_administrators.py; here only its answer.
            'erpnext_drive_integrations.custom_hr.ownership': types.SimpleNamespace(
                users=lambda: [e['user'] for e in site.frappe.conf['custom_hr_owners'] if isinstance(e, dict)]),
        }
        modules['erpnext_drive_integrations.custom_hr'].ownership = modules['erpnext_drive_integrations.custom_hr.ownership']
        modules['erpnext_drive_integrations.custom_hr'].owner_rules = modules['erpnext_drive_integrations.custom_hr.owner_rules'] = owner_rules
        patch = mock.patch.dict(sys.modules, modules)
        patch.start()
        self.addCleanup(patch.stop)
        spec = importlib.util.spec_from_file_location('hr_writes_site', HR / 'hr_writes.py')
        self.w = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.w)

    def refused(self, fn, *args):
        self.site.frappe.local.response = {}
        with self.assertRaises(Refused):
            fn(*args)
        return self.site.frappe.local.response.get('code')

    LEAVE = '{"leave_type": "Casual Leave", "from_date": "2026-12-20", "to_date": "2026-12-21"}'

    def test_leave_is_asked_for_the_other_employee_with_their_approver_and_logged(self):
        got = self.w.leave_apply('EMP-1', self.LEAVE, 'Asked at the office')
        doc = self.site.docs[('Leave Application', got['name'])]
        self.assertEqual((doc['employee'], doc['company'], doc['status'], doc['leave_approver']), ('EMP-1', 'Co', 'Open', 'boss@x'))
        self.assertEqual(self.decided[:2], [('Employee', 'EMP-1', None, True), 'approve'])
        self.assertIn('Asked at the office', self.site.logs[-1]['content'])

    def test_own_record_under_any_account_is_refused(self):
        for employee in ('EMP-HR', 'EMP-HR2', 'EMP-HR3'):
            self.assertEqual(self.refused(self.w.leave_apply, employee, self.LEAVE, 'Asked at the office'), 'own_record', employee)
            self.assertEqual(self.refused(self.w.attendance_mark, employee, '2026-12-14', 'Present', 'Came in'), 'own_record')
            self.assertTrue(self.w.contact(employee)['own'], employee)
        self.assertFalse(self.w.contact('EMP-1')['own'])

    def test_read_permission_first_so_nothing_is_revealed(self):
        # Owner's agent's review of #383: missing, unreadable, inactive, HR's own, the owner's, or nothing: one answer.
        self.site.put(doctype='Employee', name='EMP-OLD', company='Co', status='Left', user_id='old@x')
        self.site.readable = set()
        for employee in ('EMP-1', 'EMP-OLD', 'EMP-HR', 'EMP-OWN', 'EMP-NONE', None, ''):
            self.assertEqual(self.refused(self.w.leave_apply, employee, self.LEAVE, 'Asked at the office'), 'not_allowed', employee)
            self.assertEqual(self.refused(self.w.leave_allocate, employee, self.ALLOCATE, 'Asked at the office'), 'not_allowed', employee)
            self.assertEqual(self.refused(self.w.attendance_mark, employee, '2026-12-14', 'Present', 'Came in'), 'not_allowed', employee)
            self.assertEqual(self.refused(self.w.contact_save, employee, '2026-12-10 10:00:00', '{"relation": "Father"}', 'Asked'), 'not_allowed', employee)
            self.assertEqual(self.refused(self.w.contact, employee), 'not_allowed', employee)
        self.site.readable = {'EMP-HR', 'EMP-OWN', 'EMP-1'}  # readable: now the real rules answer
        self.assertEqual(self.refused(self.w.leave_apply, 'EMP-HR', self.LEAVE, 'Asked at the office'), 'own_record')
        self.assertEqual(self.refused(self.w.leave_apply, 'EMP-OWN', self.LEAVE, 'Asked at the office'), 'owner_record')
        self.assertEqual(self.w.leave_apply('EMP-1', self.LEAVE, 'Asked at the office')['status'], 'Open')

    def test_read_permission_first_for_the_decided_documents_too(self):
        # Missing, unreadable or empty: one answer, before anything tells whether the document exists.
        self.site.put(doctype='Leave Allocation', name='LAL-1', employee='EMP-1', docstatus=1)
        self.site.put(doctype='Leave Application', name='LA-1', employee='EMP-1', from_date='2026-12-20', to_date='2026-12-21',
                      status='Open', docstatus=0)
        self.site.put(doctype='Attendance', name='ATT-1', employee='EMP-1', attendance_date='2026-12-03', status='Present', docstatus=1)
        self.site.readable = set()
        for suffix in ('1', 'NONE', None, ''):
            name = lambda prefix: prefix + suffix if suffix else suffix
            self.assertEqual(self.refused(self.w.allocation_decide, name('LAL-'), 'approve', '2026-12-10 10:00:00', 'Checked it'), 'not_allowed', suffix)
            self.assertEqual(self.refused(self.w.leave_cancel, name('LA-'), 'old', 'Not needed'), 'not_allowed', suffix)
            self.assertEqual(self.refused(self.w.attendance_correct, name('ATT-'), 'Present', '2026-12-10 10:00:00', 'Was away'), 'not_allowed', suffix)
        self.site.readable = {'LAL-1', 'LA-1', 'ATT-1'}  # readable: now the real rules answer
        self.assertEqual(self.refused(self.w.allocation_decide, 'LAL-1', 'approve', '2026-12-10 10:00:00', 'Checked it'), 'not_pending')
        self.assertEqual(self.refused(self.w.leave_cancel, 'LA-1', 'old', 'Not needed'), 'changed')
        self.assertEqual(self.refused(self.w.attendance_correct, 'ATT-1', 'Present', '2026-12-10 10:00:00', 'Was away'), 'nothing_to_do')

    def test_frappe_hrs_refusal_comes_with_its_code_and_sentence(self):
        self.site.refuse_insert = 'Overlapping leave'
        self.assertEqual(self.refused(self.w.leave_apply, 'EMP-1', self.LEAVE, 'Asked at the office'), 'refused')

    def test_a_day_is_marked_and_a_second_one_refused(self):
        got = self.w.attendance_mark('EMP-1', '2026-12-14', 'Absent', 'Phoned in sick')
        self.assertEqual((got['status'], got['docstatus']), ('Absent', 1))
        self.assertIn('marked Absent', self.site.logs[-1]['subject'])
        self.assertEqual(self.refused(self.w.attendance_mark, 'EMP-1', '2026-12-14', 'Present', 'Phoned in sick'), 'attendance_exists')
        self.assertEqual(self.site.frappe.local.response['attendance_record'], got['name'])

    def test_a_field_worker_is_refused(self):
        self.site.put(doctype='Field Worker Assignment', name='FWA-1', employee='EMP-1')
        self.assertEqual(self.refused(self.w.attendance_mark, 'EMP-1', '2026-12-14', 'Present', 'Came in'), 'field_managed')

    def test_a_day_saved_with_another_status_is_refused(self):
        self.site.turn_status = 'On Leave'
        self.assertEqual(self.refused(self.w.attendance_mark, 'EMP-1', '2026-12-14', 'Present', 'Came in'), 'status_changed')

    def test_payroll_done_is_refused_for_every_write_on_those_days(self):
        self.site.put(doctype='Salary Slip', name='SS-1', employee='EMP-1', docstatus=1, start_date='2026-12-01', end_date='2026-12-31')
        self.site.put(doctype='Attendance', name='ATT-9', employee='EMP-1', attendance_date='2026-12-03', status='Present', docstatus=1)
        self.site.put(doctype='Leave Application', name='LA-9', employee='EMP-1', from_date='2026-12-04', to_date='2026-12-05',
                      status='Approved', docstatus=1)
        self.assertEqual(self.refused(self.w.attendance_mark, 'EMP-1', '2026-12-14', 'Present', 'Came in'), 'payroll_done')
        self.assertEqual(self.refused(self.w.attendance_correct, 'ATT-9', 'Absent', '2026-12-10 10:00:00', 'Was away'), 'payroll_done')
        self.assertEqual(self.refused(self.w.leave_apply, 'EMP-1', self.LEAVE, 'Asked at the office'), 'payroll_done')
        self.assertEqual(self.refused(self.w.leave_cancel, 'LA-9', '2026-12-10 10:00:00', 'Came to work'), 'payroll_done')

    def test_a_slip_submitted_while_the_write_waited_for_a_lock_is_seen(self):
        # P24 review: at REPEATABLE READ a plain read answers from the snapshot taken before the wait.
        self.site.put(doctype='Salary Slip', name='SS-1', employee='EMP-1', docstatus=1, start_date='2026-12-01', end_date='2026-12-31')
        exists = self.site.frappe.db.exists
        self.site.frappe.db.exists = lambda doctype, which=None: None if doctype == 'Salary Slip' else exists(doctype, which)
        self.assertFalse(self.w.payroll_done('EMP-1', '2026-12-14'), 'the old snapshot')
        self.assertEqual(self.refused(self.w.attendance_mark, 'EMP-1', '2026-12-14', 'Present', 'Came in'), 'payroll_done')
        self.assertEqual(self.site.locks, ['EMP-1'], 'asked after the employee is locked')
        # A slip of another month does not count.
        self.site.docs[('Salary Slip', 'SS-1')].update(start_date='2026-11-01', end_date='2026-11-30')
        self.assertEqual(self.w.attendance_mark('EMP-1', '2026-12-14', 'Present', 'Came in')['status'], 'Present')

    def test_a_correction_saved_with_another_status_is_refused(self):
        self.site.put(doctype='Attendance', name='ATT-1', employee='EMP-1', attendance_date='2026-12-03', status='Present', docstatus=1)
        self.site.turn_status = 'Half Day'
        self.assertEqual(self.refused(self.w.attendance_correct, 'ATT-1', 'Absent', '2026-12-10 10:00:00', 'Was away'), 'status_changed')

    def test_a_draft_slip_or_one_ending_the_day_before_does_not_block(self):
        self.site.put(doctype='Salary Slip', name='SS-2', employee='EMP-1', docstatus=0, start_date='2026-12-01', end_date='2026-12-31')
        self.site.put(doctype='Salary Slip', name='SS-3', employee='EMP-1', docstatus=1, start_date='2026-11-20', end_date='2026-12-19')
        self.assertTrue(self.w.leave_apply('EMP-1', self.LEAVE, 'Asked at the office')['name'])  # the leave starts 20 Dec
        self.assertEqual(self.refused(self.w.leave_apply, 'EMP-1',
                                      '{"leave_type": "Casual Leave", "from_date": "2026-12-19", "to_date": "2026-12-19"}',
                                      'Asked at the office'), 'payroll_done')

    def test_a_day_is_corrected_by_cancel_and_amend_only_when_unchanged(self):
        self.site.put(doctype='Attendance', name='ATT-1', employee='EMP-1', attendance_date='2026-12-03', status='Present', docstatus=1)
        self.assertEqual(self.refused(self.w.attendance_correct, 'ATT-1', 'Absent', '2026-12-09 10:00:00', 'Was away'), 'changed')
        self.assertEqual(self.refused(self.w.attendance_correct, 'ATT-1', 'Present', '2026-12-10 10:00:00', 'Was away'), 'nothing_to_do')
        got = self.w.attendance_correct('ATT-1', 'Absent', '2026-12-10 10:00:00', 'Was away')
        self.assertEqual((got['status'], got['amended_from']), ('Absent', 'ATT-1'))
        self.assertEqual(self.site.docs[('Attendance', 'ATT-1')]['docstatus'], 2)
        self.assertIn(('Attendance', 'ATT-1', None, False), self.decided)

    def test_a_correction_asks_the_guard_of_a_cancel_and_changes_nothing_when_refused(self):
        """P325: the correction cancels the day first, so guards.before_cancel_attendance refuses who marked or verified
        the worker that day (at a site, before they came to the office); its sentence and code reach the phone."""
        self.site.put(doctype='Attendance', name='ATT-1', employee='EMP-1', attendance_date='2026-12-03', status='Present', docstatus=1)
        text = 'You marked or checked this worker on that day, so you cannot cancel the day yourself. Ask another HR person to cancel it.'
        self.assertIn(''.join(text.split()), ''.join((HR / 'guards.py').read_text(encoding='utf-8').replace("'", '').split()))

        def guard(doc):
            self.assertEqual(doc.name, 'ATT-1')
            self.site.frappe.local.response['code'] = 'own_record'
            raise Denied(text)
        self.site.before_cancel.append(guard)
        with self.assertRaises(Denied) as refused:
            self.w.attendance_correct('ATT-1', 'Absent', '2026-12-10 10:00:00', 'Was away')
        self.assertEqual((str(refused.exception), self.site.frappe.local.response['code']), (text, 'own_record'))
        self.assertEqual([(d['name'], d['docstatus']) for d in self.site.rows('Attendance')], [('ATT-1', 1)])

    def test_a_leave_is_withdrawn_or_cancelled_and_a_repeat_is_already_done(self):
        self.site.put(doctype='Leave Application', name='LA-1', employee='EMP-1', from_date='2026-12-20', to_date='2026-12-21',
                      status='Open', docstatus=0)
        self.assertEqual(self.refused(self.w.leave_cancel, 'LA-1', 'old', 'Not needed'), 'changed')
        got = self.w.leave_cancel('LA-1', '2026-12-10 10:00:00', 'Not needed')
        self.assertEqual((got['status'], got['already']), ('Cancelled', False))
        self.assertTrue(self.w.leave_cancel('LA-1', 'any', 'Not needed')['already'])
        self.assertIn(('Leave Application', 'LA-1', None, False), self.decided)

    def test_contact_save_writes_only_the_safe_fields_that_changed(self):
        got = self.w.contact_save('EMP-1', '2026-12-10 10:00:00', '{"current_address": "Street 2", "relation": "Mother"}', 'Moved house')
        self.assertEqual(got['changed'], ['current_address'])
        self.assertEqual(self.site.docs[('Employee', 'EMP-1')]['current_address'], 'Street 2')
        self.assertEqual(self.refused(self.w.contact_save, 'EMP-1', '2026-12-10 10:00:00', '{"cell_number": "1"}', 'Moved house'), 'changed')
        self.assertEqual(self.refused(self.w.contact_save, 'EMP-1', '2026-12-14 09:30:00', '{"bank_ac_no": "1"}', 'Moved house'), 'field_not_allowed')
        self.assertEqual(self.refused(self.w.contact_save, 'EMP-1', '2026-12-14 09:30:00', '{"relation": "Mother"}', 'Moved house'), 'nothing_to_do')

    # ---------- the owner's answers on #383 (15 December 2026) ----------

    def test_q3_a_new_mobile_and_mail_are_saved_and_the_number_check_is_needed(self):
        got = self.w.contact_save('EMP-1', '2026-12-10 10:00:00', '{"cell_number": "+91 98765 43210", "personal_email": "w@home.in"}', 'New phone')
        self.assertEqual((got['changed'], got['number_check_needed']), (['cell_number', 'personal_email'], True))
        self.assertEqual(self.site.docs[('Employee', 'EMP-1')]['cell_number'], '+91 98765 43210')
        got = self.w.contact_save('EMP-1', '2026-12-14 09:30:00', '{"personal_email": "w2@home.in"}', 'New mail')
        self.assertFalse(got['number_check_needed'])

    def test_q13_a_mobile_another_active_employee_has_is_refused(self):
        # EMP-HR3 has +91 90000 00009: the same last ten digits in another form.
        self.assertEqual(self.refused(self.w.contact_save, 'EMP-1', '2026-12-10 10:00:00', '{"cell_number": "0 9000000009"}', 'New phone'), 'mobile_taken')
        self.assertEqual(self.site.docs[('Employee', 'EMP-1')]['cell_number'], '9000000001')
        # An employee who left does not hold the number any more.
        self.assertEqual(self.refused(self.w.contact_save, 'EMP-1', '2026-12-10 10:00:00', '{"cell_number": "+919000000077"}', 'New phone'), 'mobile_taken')
        self.site.docs[('Employee', 'EMP-OWN')]['status'] = 'Left'
        self.assertTrue(self.w.contact_save('EMP-1', '2026-12-10 10:00:00', '{"cell_number": "+919000000077"}', 'New phone')['number_check_needed'])

    def test_q13_a_mobile_that_makes_it_hrs_own_record_is_refused_after_the_save(self):
        # HR's own mobile (on no active record now): the saved record would be HR's own (same_human), so it rolls back.
        self.site.docs[('Employee', 'EMP-HR3')]['status'] = 'Left'
        self.assertEqual(self.refused(self.w.contact_save, 'EMP-1', '2026-12-10 10:00:00', '{"cell_number": "9000000009"}', 'New phone'), 'own_record')

    def test_q10_the_owners_record_is_refused_for_every_write(self):
        self.assertEqual(self.refused(self.w.leave_apply, 'EMP-OWN', self.LEAVE, 'Asked at the office'), 'owner_record')
        self.assertEqual(self.refused(self.w.leave_allocate, 'EMP-OWN', self.ALLOCATE, 'New year'), 'owner_record')
        self.assertEqual(self.refused(self.w.attendance_mark, 'EMP-OWN', '2026-12-14', 'Present', 'Came in'), 'owner_record')
        self.assertEqual(self.refused(self.w.contact_save, 'EMP-OWN', '2026-12-10 10:00:00', '{"relation": "Son"}', 'Moved house'), 'owner_record')
        self.site.put(doctype='Attendance', name='ATT-O', employee='EMP-OWN', attendance_date='2026-12-03', status='Present', docstatus=1)
        self.assertEqual(self.refused(self.w.attendance_correct, 'ATT-O', 'Absent', '2026-12-10 10:00:00', 'Was away'), 'owner_record')
        self.site.put(doctype='Leave Application', name='LA-O', employee='EMP-OWN', status='Open', docstatus=0)
        self.assertEqual(self.refused(self.w.leave_cancel, 'LA-O', '2026-12-10 10:00:00', 'Not needed'), 'owner_record')
        self.assertTrue(self.w.contact('EMP-OWN')['owner_record'])
        self.assertFalse(self.w.contact('EMP-1')['owner_record'])

    def test_q4_marking_and_correcting_follow_the_owners_switch(self):
        self.settings['hr_attendance_on_phone'] = 'no'
        self.assertEqual(self.refused(self.w.attendance_mark, 'EMP-1', '2026-12-14', 'Present', 'Came in'), 'hr_attendance_off')
        self.site.put(doctype='Attendance', name='ATT-1', employee='EMP-1', attendance_date='2026-12-03', status='Present', docstatus=1)
        self.assertEqual(self.refused(self.w.attendance_correct, 'ATT-1', 'Absent', '2026-12-10 10:00:00', 'Was away'), 'hr_attendance_off')
        self.assertEqual(self.site.rows('Activity Log'), [])

    def test_q4_work_from_home_only_on_an_approved_work_from_home_day(self):
        self.assertEqual(self.refused(self.w.attendance_mark, 'EMP-1', '2026-12-14', 'Work From Home', 'At home'), 'wfh_not_approved')
        self.site.put(doctype='Attendance', name='ATT-1', employee='EMP-1', attendance_date='2026-12-03', status='Present', docstatus=1)
        self.assertEqual(self.refused(self.w.attendance_correct, 'ATT-1', 'Work From Home', '2026-12-10 10:00:00', 'At home'), 'wfh_not_approved')
        self.wfh_days |= {('EMP-1', '2026-12-14'), ('EMP-1', '2026-12-03')}
        self.assertEqual(self.w.attendance_mark('EMP-1', '2026-12-14', 'Work From Home', 'At home')['status'], 'Work From Home')
        self.assertEqual(self.w.attendance_correct('ATT-1', 'Work From Home', '2026-12-10 10:00:00', 'At home')['status'], 'Work From Home')

    ALLOCATE = '{"leave_type": "Casual Leave", "from_date": "2027-01-01", "to_date": "2027-12-31", "new_leaves_allocated": 12}'

    def test_q5_leave_days_are_given_submitted_and_logged(self):
        got = self.w.leave_allocate('EMP-1', self.ALLOCATE, 'New year balance')
        doc = self.site.docs[('Leave Allocation', got['name'])]
        self.assertEqual((doc['employee'], doc['company'], doc['leave_type'], doc['new_leaves_allocated'], doc['docstatus']),
                         ('EMP-1', 'Co', 'Casual Leave', 12.0, 1))
        self.assertEqual(self.decided[:2], [('Employee', 'EMP-1', None, True), 'approve'])
        self.assertIn('leave given: 12 days of Casual Leave', self.site.logs[-1]['subject'])
        self.assertNotIn('made_offline_at', got)
        self.site.refuse_insert = 'Overlapping allocation'
        self.assertEqual(self.refused(self.w.leave_allocate, 'EMP-1', self.ALLOCATE, 'New year balance'), 'refused')
        self.assertEqual(self.refused(self.w.leave_allocate, 'EMP-HR', self.ALLOCATE, 'New year balance'), 'own_record')

    def test_q5_no_payroll_check_on_an_allocation(self):
        self.site.put(doctype='Salary Slip', name='SS-1', employee='EMP-1', docstatus=1, start_date='2027-01-01', end_date='2027-01-31')
        self.assertTrue(self.w.leave_allocate('EMP-1', self.ALLOCATE, 'New year balance')['name'])

    def test_q8_a_write_sent_late_says_made_offline_in_the_log_and_the_answer(self):
        self.late = '2026-12-14 08:05'
        got = self.w.leave_apply('EMP-1', self.LEAVE, 'Asked at the office')
        self.assertEqual(got['made_offline_at'], '2026-12-14 08:05')
        self.assertIn('(phone says made offline at 2026-12-14 08:05)', self.site.logs[-1]['subject'])
        self.assertIn('(phone says made offline at 2026-12-14 08:05)', self.site.logs[-1]['content'])

    # ---------- every path (coordinator, 15 December 2026: the MD's "no duplication allowed"; Q11 on the Desk) ----------

    def employee(self, before=None, **values):
        doc = self.site.new(dict(dict(doctype='Employee', name='EMP-1', status='Active', user_id='worker@x'), **values))
        old = dict(dict(doc), **(before or {})) if before is not None else None
        doc.has_value_changed = lambda field: old is None or old.get(field) != doc.get(field)
        doc.get_doc_before_save = lambda: old
        return doc

    def test_every_save_of_a_taken_mobile_is_refused(self):
        hook = self.w.one_number_one_person
        self.assertEqual(self.refused(hook, self.employee(cell_number='+91 9000000077')), 'mobile_taken')
        self.assertEqual(self.refused(hook, self.employee({'cell_number': '1'}, cell_number='09000000077')), 'mobile_taken')
        hook(self.employee({}, cell_number='9000000077'))  # unchanged: older records not blocked
        hook(self.employee(cell_number='9000000055'))  # nobody else has it
        hook(self.employee(cell_number=''))
        hook(self.employee(name='EMP-OWN', cell_number='9000000077'))  # its own number
        # S4: a record made Active again is checked; a record that is not active is not.
        self.assertEqual(self.refused(hook, self.employee({'status': 'Left'}, cell_number='9000000077')), 'mobile_taken')
        hook(self.employee({'cell_number': '1'}, status='Left', cell_number='9000000077'))

    def test_every_save_of_a_taken_mail_is_refused(self):
        # M2: another active employee's personal or company mail, or another user's, in any case; the own user's passes.
        self.site.docs[('Employee', 'EMP-OWN')]['company_email'] = 'owner@co.in'
        self.site.put(doctype='User', name='x@co.in', email='x@co.in')
        self.site.put(doctype='User', name='worker@x', email='worker@home.in')
        hook = self.w.one_number_one_person
        self.assertEqual(self.refused(hook, self.employee(personal_email='Owner@Co.in')), 'mail_taken')
        self.assertEqual(self.refused(hook, self.employee({'personal_email': ''}, personal_email='owner@co.in')), 'mail_taken')
        self.assertEqual(self.refused(hook, self.employee({'personal_email': ''}, personal_email='x@co.in')), 'mail_taken')
        hook(self.employee({'personal_email': ''}, personal_email='worker@home.in'))
        # S5: the owner's mail through the phone's call is refused too, before anything is saved.
        self.assertEqual(self.refused(self.w.contact_save, 'EMP-1', '2026-12-10 10:00:00', '{"personal_email": "owner@co.in"}', 'New mail'), 'mail_taken')
        self.assertEqual(self.site.docs[('Employee', 'EMP-1')].get('personal_email'), None)

    def test_a_changed_mobile_or_mail_is_told_at_the_old_addresses(self):
        # M2: no new value, no name, no reason; not for the person's own change, not for a new record.
        self.site.put(doctype='User', name='worker@x', email='Worker@Co.in')
        self.site.frappe.session = types.SimpleNamespace(user='hr@x')
        tell = self.w.tell_contact_changed
        tell(self.employee({'personal_email': 'old@home.in', 'company_email': 'w@co.in'}, personal_email='new@home.in', company_email='w@co.in'))
        [mail] = self.site.mails
        self.assertEqual(mail['recipients'], ['old@home.in', 'w@co.in', 'worker@co.in'])
        self.assertEqual(mail['message'], self.w.CHANGED_NOTICE[1])
        self.assertNotIn('new@home.in', mail['message'] + mail['subject'])
        tell(self.employee({'relation': 'Son'}, relation='Mother'))            # another field: nothing
        tell(self.employee(cell_number='9000000055'))                           # a new record: nothing
        self.site.frappe.session.user = 'worker@x'
        tell(self.employee({'cell_number': '9000000001'}, cell_number='9000000055'))  # their own change: nothing
        self.assertEqual(len(self.site.mails), 1)

    def leave(self, owner='hr@x', status='Approved', before='Open', employee='EMP-1', approver=None, new=False):
        doc = self.site.new(dict(doctype='Leave Application', name='LA-1', owner=owner, status=status, employee=employee,
                                 leave_approver=approver))
        doc.has_value_changed = lambda field: field == 'status' and before != status
        doc.is_new = lambda: new
        return doc

    def approvals(self):
        # S5: the real raised_for_someone of notifications/approvals.py, over this fake site.
        self.site.frappe._ = lambda text: text
        fakes = {'erpnext_drive_integrations.custom_hr.request_log': types.SimpleNamespace(),
                 'erpnext_drive_integrations.notifications.rules': types.SimpleNamespace(),
                 'erpnext_drive_integrations.notifications.service': types.SimpleNamespace()}
        sys.modules['erpnext_drive_integrations.custom_hr'].request_log = fakes['erpnext_drive_integrations.custom_hr.request_log']
        package = types.SimpleNamespace(rules=fakes['erpnext_drive_integrations.notifications.rules'],
                                        service=fakes['erpnext_drive_integrations.notifications.service'])
        patch = mock.patch.dict(sys.modules, dict(fakes, **{'erpnext_drive_integrations.notifications': package}))
        patch.start()
        self.addCleanup(patch.stop)
        spec = importlib.util.spec_from_file_location('approvals_real', ROOT / 'erpnext_drive_integrations/notifications/approvals.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        package.approvals = module
        return module

    def test_the_maker_never_approves_on_the_desk_either(self):
        self.approvals()
        self.site.frappe.flags = types.SimpleNamespace(get=lambda key: False)
        self.site.frappe.session = types.SimpleNamespace(user='hr@x')
        hook = self.w.maker_never_approves
        # The Desk's approval: the save with status Approved (validate), then the submit (before_submit).
        self.assertEqual(self.refused(hook, self.leave(), 'validate'), 'raised_by_you')
        self.assertEqual(self.refused(hook, self.leave(before='Approved'), 'before_submit'), 'raised_by_you')
        hook(self.leave(before='Approved'), 'validate')    # no move to Approved
        hook(self.leave(status='Rejected'), 'validate')    # a rejection is not an approval
        hook(self.leave(owner='boss@x'), 'validate')       # someone else made it
        hook(self.leave(owner='boss@x'), 'before_submit')
        hook(self.leave(employee='EMP-HR'), 'validate')    # HR's own leave: Frappe HR's self-approval rule
        # M3: an import is checked; install, migrate, patch and Administrator are not.
        self.site.frappe.flags = types.SimpleNamespace(get=lambda key: key == 'in_import')
        self.assertEqual(self.refused(hook, self.leave(), 'validate'), 'raised_by_you')
        self.site.frappe.flags = types.SimpleNamespace(get=lambda key: key == 'in_migrate')
        hook(self.leave(), 'validate')
        self.site.frappe.flags = types.SimpleNamespace(get=lambda key: False)
        self.site.frappe.session.user = 'Administrator'
        hook(self.leave(owner='Administrator'), 'validate')

    def test_nobody_makes_a_leave_for_someone_whose_approver_they_are(self):
        # M1: on every path (not_their_approver) and on the phone in its own words (leave_apply).
        self.site.frappe.flags = types.SimpleNamespace(get=lambda key: False)
        self.site.frappe.session = types.SimpleNamespace(user='hr@x')
        hook = self.w.not_their_approver
        self.assertEqual(self.refused(hook, self.leave(status='Open', approver='hr@x', new=True)), 'you_are_their_approver')
        hook(self.leave(status='Open', approver='boss@x', new=True))
        hook(self.leave(status='Open', approver='hr@x', new=False))           # an existing leave: not this rule
        hook(self.leave(status='Open', approver='hr@x', new=True, employee='EMP-HR'))  # their own leave
        self.site.frappe.session.user = 'pm@x'                                  # a project manager alike
        self.assertEqual(self.refused(hook, self.leave(status='Open', approver='pm@x', new=True, owner='pm@x')), 'you_are_their_approver')
        self.site.docs[('Employee', 'EMP-1')]['leave_approver'] = 'hr@x'
        self.on_record['EMP-1'] = ['hr@x']
        self.assertEqual(self.refused(self.w.leave_apply, 'EMP-1', self.LEAVE, 'Asked at the office'), 'you_are_their_approver')
        self.on_record['EMP-1'] = ['boss@x', 'hr@x']
        self.assertEqual(self.refused(self.w.leave_apply, 'EMP-1',
                                      '{"leave_type": "Casual Leave", "from_date": "2026-12-20", "to_date": "2026-12-21", "leave_approver": "hr@x"}',
                                      'Asked at the office'), 'you_are_their_approver')
        self.assertEqual(self.site.rows('Leave Application'), [])

    # ---------- Q5's second approver (the owner's agent on #383, 15 December 2026; its Opus review) ----------

    def held(self):
        self.settings['leave_allocation_second_approver_days'] = 10
        got = self.w.leave_allocate('EMP-1', self.ALLOCATE, 'New year balance')  # 12 days, made by hr@x
        self.assertEqual((got['docstatus'], got['pending_second']), (0, True))
        self.assertEqual(self.site.docs[('Leave Allocation', got['name'])][self.w.WAITS], 1)
        return got['name'], got['modified']

    def as_user(self, user, *roles):
        self.site.frappe.session.user = self.me[0] = user
        self.roles[user] = list(roles)

    def test_q5_off_by_default_an_allocation_is_submitted_at_once(self):
        got = self.w.leave_allocate('EMP-1', self.ALLOCATE, 'New year balance')
        self.assertEqual((got['docstatus'], got['pending_second']), (1, False))
        self.assertEqual(self.site.docs[('Leave Allocation', got['name'])][self.w.WAITS], 0)

    def test_q5_above_the_setting_it_waits_for_a_second_hr_manager(self):
        name, modified = self.held()
        self.assertIn('waiting for a second HR manager', self.site.logs[-1]['subject'])
        # The maker never approves it, even as an HR Manager, by the call or on the Desk.
        self.roles['hr@x'] = ['HR Manager']
        self.assertEqual(self.refused(self.w.allocation_decide, name, 'approve', modified, 'Checked it'), 'raised_by_you')
        self.assertEqual(self.refused(self.w.second_approver_only, self.site.get_doc('Leave Allocation', name)), 'raised_by_you')
        # An HR User only: refused on the phone and on the Desk.
        self.as_user('hrm@x', 'HR User')
        self.assertEqual(self.refused(self.w.allocation_decide, name, 'approve', modified, 'Checked it'), 'not_allowed')
        self.assertEqual(self.refused(self.w.second_approver_only, self.site.get_doc('Leave Allocation', name)), 'not_allowed')
        self.as_user('hrm@x', 'HR Manager')
        self.assertEqual(self.refused(self.w.allocation_decide, name, 'approve', 'old', 'Checked it'), 'changed')
        self.assertEqual(self.refused(self.w.allocation_decide, name, 'maybe', modified, 'Checked it'), 'decision_unknown')
        self.w.second_approver_only(self.site.get_doc('Leave Allocation', name))  # the second approver may submit it
        got = self.w.allocation_decide(name, 'approve', modified, 'Checked it')
        self.assertEqual((got['decision'], self.site.docs[('Leave Allocation', name)]['docstatus']), ('approve', 1))
        self.assertIn('leave days approved: 12 days of Casual Leave for EMP-1', self.site.logs[-1]['subject'])
        self.assertIn(('Leave Allocation', name, None, False), self.decided)
        self.assertEqual(self.refused(self.w.allocation_decide, name, 'approve', '2026-12-14 09:30:00', 'Again'), 'not_pending')

    def test_q5_a_second_account_of_the_maker_or_the_employee_never_approves(self):
        name, modified = self.held()
        self.site.docs[('Employee', 'EMP-HR')]['personal_email'] = 'hrb@x'  # hrb@x is the maker under another account
        self.as_user('hrb@x', 'HR Manager')
        self.assertEqual(self.refused(self.w.allocation_decide, name, 'approve', modified, 'Checked it'), 'raised_by_you')
        self.assertEqual(self.refused(self.w.second_approver_only, self.site.get_doc('Leave Allocation', name)), 'raised_by_you')
        # B approving days for themself: the employee's own user.
        self.as_user('worker@x', 'HR Manager')
        self.assertEqual(self.refused(self.w.allocation_decide, name, 'approve', modified, 'Checked it'), 'own_record')
        self.assertEqual(self.refused(self.w.second_approver_only, self.site.get_doc('Leave Allocation', name)), 'own_record')

    def test_q5_a_second_hr_manager_may_reject_and_small_allocations_pass(self):
        name, modified = self.held()
        self.as_user('hrm@x', 'HR Manager')
        got = self.w.allocation_decide(name, 'reject', modified, 'Too many days')
        self.assertEqual((got['decision'], got['docstatus'], got['reason']), ('reject', 2, 'Too many days'))
        kept = self.site.docs[('Leave Allocation', name)]  # kept, not deleted: Frappe's Discard
        self.assertEqual((kept['docstatus'], kept[self.w.PENDING]), (2, 0))  # off the waiting list (docstatus 0 only)
        self.assertEqual(self.site.comments, [('Leave Allocation', name, 'Comment', 'Rejected: Too many days')])
        self.assertIn('leave days rejected: 12 days of Casual Leave for EMP-1', self.site.logs[-1]['subject'])
        self.assertIn('Too many days', self.site.logs[-1]['content'])
        self.assertEqual(self.refused(self.w.allocation_decide, name, 'approve', kept['modified'], 'Again'), 'not_pending')
        name, modified = self.held()  # without write permission, Frappe's Discard refuses: nothing kept as rejected
        self.site.no_write.add(('Leave Allocation', name))
        self.as_user('hrm@x', 'HR Manager')
        self.refused(self.w.allocation_decide, name, 'reject', modified, 'Too many days')
        self.assertEqual(self.site.docs[('Leave Allocation', name)]['docstatus'], 0)
        self.site.no_write.clear()
        self.as_user('hr@x', 'HR User')
        small = '{"leave_type": "Casual Leave", "from_date": "2027-01-01", "to_date": "2027-12-31", "new_leaves_allocated": 10}'
        self.assertEqual(self.w.leave_allocate('EMP-1', small, 'New year balance')['docstatus'], 1)

    YEAR = ('2027-01-01', '2027-12-31')

    def ledger(self, allocation, leaves, employee='EMP-1', leave_type='Casual Leave', kind='Leave Allocation', **more):
        # Its dates: those of its allocation as stored (a Leave Adjustment's through its leave_allocation), else the year.
        link = allocation if kind == 'Leave Allocation' else (self.site.find('Leave Adjustment', allocation) or {}).get('leave_allocation')
        stored = self.site.find('Leave Allocation', link) or {} if link else {}
        more.setdefault('from_date', stored.get('from_date') or self.YEAR[0])
        more.setdefault('to_date', stored.get('to_date') or self.YEAR[1])
        return self.site.new(dict(doctype='Leave Ledger Entry', transaction_type=kind, transaction_name=allocation,
                                  leaves=leaves, docstatus=1, employee=employee, leave_type=leave_type, **more))

    def given(self, allocation, leaves, period=YEAR, employee='EMP-1'):
        self.site.count += 1
        self.site.put(doctype='Leave Ledger Entry', name=f'LLE-{self.site.count}', transaction_type='Leave Allocation',
                      transaction_name=allocation, leaves=leaves, docstatus=1, employee=employee, is_carry_forward=0,
                      from_date=period[0], to_date=period[1])

    def allocation(self, name, days, owner='hr@x', marked=0, leave_type='Casual Leave', period=YEAR, **more):
        self.site.put(doctype='Leave Allocation', name=name, employee='EMP-1', leave_type=leave_type, owner=owner,
                      new_leaves_allocated=float(days), from_date=period[0], to_date=period[1],
                      **{self.w.WAITS: marked}, **more)
        doc = self.site.get_doc('Leave Allocation', name)
        doc.get_doc_before_save = lambda: None  # a new document
        return doc

    def submit(self, doc, *entries):
        """An allocation's submit as Frappe runs it: before_submit, its ledger entries, on_submit."""
        self.w.second_approver_only(doc)
        for leaves in entries:
            self.w.ledger_rule(self.ledger(doc['name'], leaves, leave_type=doc.get('leave_type')))
            self.given(doc['name'], leaves, (doc['from_date'], doc['to_date']))
        self.w.submitted(doc)

    def test_q5_desk_allocations_follow_the_rule_too(self):
        # Second Opus recheck of #383, 2: the same rule on the Desk. Within the setting, a Leave Policy Assignment's or the
        # Desk's allocation passes; above it, every allocation a person submits needs the second approver.
        self.settings['leave_allocation_second_approver_days'] = 10
        self.submit(self.allocation('LAL-P', 8, leave_policy_assignment='LPA-1'), 8.0)
        desk = self.allocation('LAL-D', 6)
        self.w.keep_second_mark(desk)
        self.assertEqual(desk[self.w.PENDING], 1)  # 14, unmarked: on the phone's waiting list too
        self.assertEqual(self.refused(self.w.second_approver_only, desk), 'raised_by_you')
        self.assertIsNone(self.site.frappe.flags.hr_phone_allocation_submitting)
        self.as_user('hrm@x', 'HR Manager')
        self.site.docs[('Leave Allocation', 'LAL-D')][self.w.PENDING] = 1
        self.assertEqual(self.w.allocation_decide('LAL-D', 'approve', '2026-12-10 10:00:00', 'Checked it')['decision'], 'approve')
        self.assertEqual(self.refused(self.w.ledger_rule, self.ledger('LAL-P', 6.0)), 'not_allowed')  # top-up of any
        # Setup work stays exempt: migrations, patches, the scheduler (Administrator).
        self.site.frappe.session.user = 'Administrator'
        self.w.second_approver_only(self.allocation('LAL-S', 30))
        self.w.ledger_rule(self.ledger('LAL-P', 6.0))

    def test_q5_a_leave_adjustment_gives_days_too(self):
        # Frappe HR's Leave Adjustment (Allocate) writes a positive entry with transaction_type "Leave Adjustment"; its
        # allocation is its leave_allocation. Counted, and refused above the setting like any top-up.
        self.settings['leave_allocation_second_approver_days'] = 10
        self.submit(self.allocation('LAL-1', 8), 8.0)
        self.site.put(doctype='Leave Adjustment', name='LADJ-1', leave_allocation='LAL-1', employee='EMP-1')
        self.w.ledger_rule(self.ledger('LADJ-1', 2.0, kind='Leave Adjustment'))  # 10: within
        self.site.count += 1
        self.site.put(doctype='Leave Ledger Entry', name='LLE-ADJ', transaction_type='Leave Adjustment', transaction_name='LADJ-1',
                      leaves=2.0, docstatus=1, employee='EMP-1', from_date='2027-03-01', to_date='2027-12-31')
        self.assertEqual(self.w.counted('EMP-1', *self.YEAR), 10.0)  # every positive entry counts, whatever its kind
        self.assertEqual(self.refused(self.w.ledger_rule, self.ledger('LADJ-1', 1.0, kind='Leave Adjustment')), 'not_allowed')
        # Even while LAL-1 itself is being submitted: only the allocation's own entries pass.
        self.site.frappe.flags.hr_phone_allocation_submitting = 'LAL-1'
        self.assertEqual(self.refused(self.w.ledger_rule, self.ledger('LADJ-1', 1.0, kind='Leave Adjustment')), 'not_allowed')
        self.w.ledger_rule(self.ledger('LADJ-1', -3.0, kind='Leave Adjustment'))  # Reduce: takes days away
        # Any other kind of entry that gives days: its own period.
        self.assertEqual(self.refused(self.w.ledger_rule, self.ledger('X-1', 1.0, kind='Something New',
                                                                         from_date='2027-01-01', to_date='2027-12-31')), 'not_allowed')
        self.w.ledger_rule(self.ledger('X-1', 1.0, kind='Something New', from_date='2028-01-01', to_date='2028-12-31'))

    def test_q5_an_entry_for_no_allocation_is_refused(self):
        self.settings['leave_allocation_second_approver_days'] = 10
        self.assertEqual(self.refused(self.w.ledger_rule, self.ledger('LAL-GONE', 1.0)), 'not_found')
        self.assertEqual(self.refused(self.w.ledger_rule, self.ledger('LADJ-GONE', 1.0, kind='Leave Adjustment')), 'not_found')
        self.site.frappe.session.user = 'Administrator'  # setup work: as before
        self.w.ledger_rule(self.ledger('LAL-GONE', 1.0))

    def test_q5_a_waiting_draft_is_changed_only_by_its_owner(self):
        name, _ = self.held()  # 12 days by hr@x
        before = dict(self.site.docs[('Leave Allocation', name)])
        self.as_user('hrm@x', 'HR Manager')
        for key, value in (('new_leaves_allocated', 20.0), ('leave_type', 'Sick Leave'), ('from_date', '2027-02-01'),
                           ('to_date', '2027-06-30'), ('employee', 'EMP-OWN'), ('carry_forward', 1)):
            doc = self.site.new(dict(before, **{key: value}))
            doc.get_doc_before_save = lambda: before
            self.assertEqual(self.refused(self.w.keep_second_mark, doc), 'not_allowed', key)
        doc = self.site.new(dict(before, description='A note'))  # other fields: as Frappe allows
        doc.get_doc_before_save = lambda: before
        self.w.keep_second_mark(doc)
        self.as_user('hr@x', 'HR Manager')  # its owner may
        doc = self.site.new(dict(before, new_leaves_allocated=11.0))
        doc.get_doc_before_save = lambda: before
        self.w.keep_second_mark(doc)

    def test_q5_two_at_the_same_moment_wait_for_the_employee(self):
        self.settings['leave_allocation_second_approver_days'] = 10
        self.w.leave_allocate('EMP-1', self.ALLOCATE, 'New year balance')
        self.assertEqual(self.site.locks, ['EMP-1'])  # service.lock_employee before counting
        self.site.locks.clear()
        self.w.second_approver_only(self.allocation('LAL-L', 2))
        self.w.ledger_rule(self.ledger('LAL-L', 2.0))
        self.assertEqual(self.site.locks, ['EMP-1', 'EMP-1'])

    def test_q5_a_stale_or_other_flag_never_lets_days_through(self):
        # An allocation's submit that failed after its before_submit leaves its flag; the next before_submit clears it,
        # also when that one is refused.
        self.settings['leave_allocation_second_approver_days'] = 10
        self.submit(self.allocation('LAL-A', 10), 10.0)
        self.site.frappe.flags.hr_phone_allocation_submitting = 'LAL-A'  # left behind by an error
        self.assertEqual(self.refused(self.w.second_approver_only, self.allocation('LAL-B', 5)), 'raised_by_you')
        self.assertIsNone(self.site.frappe.flags.hr_phone_allocation_submitting)
        self.assertEqual(self.refused(self.w.ledger_rule, self.ledger('LAL-A', 5.0)), 'not_allowed')
        self.site.frappe.flags.hr_phone_allocation_submitting = 'LAL-B'  # another allocation's flag
        self.assertEqual(self.refused(self.w.ledger_rule, self.ledger('LAL-A', 5.0)), 'not_allowed')

    def test_q5_a_stale_waiting_mark_is_counted_again(self):
        # Opus recheck of #383, 5: a draft that went above the setting later is listed (refresh_pending) and decided.
        self.settings['leave_allocation_second_approver_days'] = 10
        draft = self.allocation('LAL-W', 6)
        self.w.keep_second_mark(draft)
        self.site.docs[('Leave Allocation', 'LAL-W')][self.w.PENDING] = draft[self.w.PENDING]
        self.assertEqual(draft[self.w.PENDING], 0)
        self.as_user('hrm@x', 'HR Manager')
        self.assertEqual(self.refused(self.w.allocation_decide, 'LAL-W', 'approve', '2026-12-10 10:00:00', 'Checked it'), 'not_pending')
        self.submit(self.allocation('LAL-O', 8, owner='boss@x'), 8.0)  # another allocation: 14 now
        self.w.refresh_pending(self.ledger('LAL-O', 8.0))
        self.assertEqual(self.site.queued[-1], ('erpnext_drive_integrations.custom_hr.hr_writes.recount_drafts',
                                                {'employee': 'EMP-1', 'enqueue_after_commit': True}))
        self.assertEqual(self.site.docs[('Leave Allocation', 'LAL-W')][self.w.PENDING], 0)  # not inside this transaction
        self.w.recount_drafts('EMP-1')  # the job, after the commit
        self.assertEqual(self.site.docs[('Leave Allocation', 'LAL-W')][self.w.PENDING], 1)
        self.site.docs[('Leave Allocation', 'LAL-W')][self.w.PENDING] = 0  # stale the other way: decide counts again
        self.assertEqual(self.w.allocation_decide('LAL-W', 'approve', '2026-12-10 10:00:00', 'Checked it')['decision'], 'approve')

    def test_q5_splitting_ten_and_ten_and_ten_with_a_limit_of_ten(self):
        # Every later day that takes the total above the setting is refused for everyone, whatever path gives it (a
        # top-up: Frappe HR's "Allocate leaves" on the Desk or the REST method route, an update after submit; all
        # insert a Leave Ledger Entry, where this rule stands). Larger amounts go through cancel and amend.
        self.settings['leave_allocation_second_approver_days'] = 10
        ten = '{"leave_type": "Casual Leave", "from_date": "2027-01-01", "to_date": "2027-12-31", "new_leaves_allocated": 10}'
        got = self.w.leave_allocate('EMP-1', ten, 'New year balance')
        name = got['name']
        self.assertEqual((got['docstatus'], got['pending_second'], self.site.docs[('Leave Allocation', name)][self.w.WAITS]), (1, False, 1))
        self.submit(self.site.get_doc('Leave Allocation', name), 10.0)  # its own submit: 10, within the setting
        for user, roles in (('hr@x', ['HR Manager']), ('hrm@x', ['HR Manager']), ('hrm@x', ['HR User']), ('worker@x', ['HR Manager'])):
            self.as_user(user, *roles)
            self.site.frappe.local.response = {}
            with self.assertRaises(Refused) as refused:
                self.w.ledger_rule(self.ledger(name, 10.0))  # 20: nobody tops up alone, not even another HR Manager
            self.assertEqual(self.site.frappe.local.response['code'], 'not_allowed', user)
            self.assertIn('Cancel the allocation and amend it with the larger amount, so a second HR manager', str(refused.exception))
        self.assertEqual(self.refused(self.w.ledger_rule, self.ledger(name, 0.5)), 'not_allowed')
        self.w.ledger_rule(self.ledger(name, -5.0))  # an expiry or a cancellation takes days away: no check
        self.site.frappe.flags.hr_phone_allocation_submitting = 'LAL-OTHER'  # another allocation's submit: no pass
        self.assertEqual(self.refused(self.w.ledger_rule, self.ledger(name, 10.0)), 'not_allowed')
        # Cancel and amend to 30: the amendment is marked and waits; its maker never submits it, the second approver does.
        for key in [k for k, row in self.site.docs.items() if row.get('transaction_name') == name]:
            del self.site.docs[key]  # Frappe HR deletes a cancelled allocation's ledger entries
        self.as_user('hr@x', 'HR Manager')
        amended = self.allocation('LAL-A', 30, amended_from=name)
        self.w.carry_second_mark(amended)
        self.w.keep_second_mark(amended)
        self.assertEqual((amended[self.w.WAITS], amended[self.w.PENDING]), (1, 1))
        self.assertEqual(self.refused(self.submit, amended, 30.0), 'raised_by_you')
        self.as_user('hrm@x', 'HR Manager')
        self.submit(amended, 30.0)  # the second approver's submit: its entries pass
        self.assertEqual(self.refused(self.w.ledger_rule, self.ledger('LAL-A', 1.0)), 'not_allowed')  # flag cleared
        self.settings['leave_allocation_second_approver_days'] = 0
        self.w.ledger_rule(self.ledger(name, 10.0))  # the rule off: as before

    def test_q5_the_limit_counts_across_allocations(self):
        # Opus recheck of #383, 2: every positive allocation entry of the employee whose period overlaps, every kind,
        # marked or not; 10 + 10 + 10 in separate windows, or Casual 10 + Sick 10 + Privilege 10.
        self.settings['leave_allocation_second_approver_days'] = 25
        self.submit(self.allocation('LAL-1', 10, period=('2027-01-01', '2027-04-30')), 10.0)
        self.submit(self.allocation('LAL-2', 10, leave_type='Sick Leave', period=('2027-05-01', '2027-08-31')), 10.0)
        self.given('LAL-OLD', 50.0, ('2026-01-01', '2026-12-31'))  # last year's period: not counted
        self.given('LAL-OTHER', 50.0, employee='EMP-HR')         # another employee: not counted
        self.given('LAL-1', -4.0)                                  # taken days: not subtracted (the safe side)
        self.assertEqual(self.w.counted('EMP-1', *self.YEAR), 20.0)
        five = '{"leave_type": "Privilege Leave", "from_date": "2027-01-01", "to_date": "2027-12-31", "new_leaves_allocated": 5}'
        six = five.replace('"new_leaves_allocated": 5', '"new_leaves_allocated": 6')
        small = self.w.leave_allocate('EMP-1', five, 'Balance')
        self.assertEqual((small['docstatus'], small['pending_second']), (1, False))  # 25: within the setting
        self.given(small['name'], 5.0)
        got = self.w.leave_allocate('EMP-1', six, 'Balance')  # 31: waits, though 6 alone is far below the setting
        self.assertEqual((got['docstatus'], got['pending_second']), (0, True))
        self.assertEqual(self.site.docs[('Leave Allocation', got['name'])][self.w.PENDING], 1)
        self.assertEqual(self.refused(self.w.ledger_rule, self.ledger('LAL-1', 1.0)), 'not_allowed')  # its year: 26
        self.assertEqual(self.refused(self.w.ledger_rule, self.ledger(small['name'], 1.0)), 'not_allowed')
        third = self.allocation('LAL-3', 6, marked=1, leave_type='Privilege Leave')
        self.assertEqual(self.refused(self.w.second_approver_only, third), 'raised_by_you')

    def test_q5_a_draft_within_the_limit_is_not_on_the_waiting_list(self):
        # Opus recheck of #383, 5: the phone lists only drafts counted above the setting (custom_second_approver_pending).
        self.settings['leave_allocation_second_approver_days'] = 10
        draft = self.allocation('LAL-D', 8, marked=1, amended_from='LAL-X')
        self.w.keep_second_mark(draft)
        self.assertEqual(draft[self.w.PENDING], 0)
        draft['new_leaves_allocated'] = 12.0
        self.w.keep_second_mark(draft)
        self.assertEqual(draft[self.w.PENDING], 1)
        draft['docstatus'] = 1
        self.w.keep_second_mark(draft)  # submitted: no longer waiting
        self.assertEqual(draft[self.w.PENDING], 0)
        [_, pending] = self.w.ALLOCATION_FIELDS
        self.assertEqual((pending['fieldname'], pending['read_only'], pending['no_copy']), (self.w.PENDING, 1, 1))

    def test_q5_compensatory_leave_is_not_refused(self):
        # Frappe HR's Compensatory Leave Request adds its days to an existing allocation with
        # create_additional_leave_ledger_entry, which marks nothing: our before_submit and on_submit around it.
        self.settings['leave_allocation_second_approver_days'] = 10
        self.submit(self.allocation('LAL-C', 10, leave_type='Compensatory Off'), 10.0)
        request = self.site.new(dict(doctype='Compensatory Leave Request', employee='EMP-1', leave_type='Compensatory Off'))
        self.w.comp_off_starts(request)
        self.w.ledger_rule(self.ledger('LAL-C', 2.0, leave_type='Compensatory Off'))
        self.w.second_approver_only(self.allocation('LAL-C2', 4, leave_type='Compensatory Off'))  # a new one it makes
        self.assertEqual(self.refused(self.w.ledger_rule, self.ledger('LAL-C', 2.0, leave_type='Casual Leave')), 'not_allowed')
        self.site.put(doctype='Leave Allocation', name='LAL-CH', employee='EMP-HR', leave_type='Compensatory Off', owner='boss@x',
                      new_leaves_allocated=1.0, from_date='2027-01-01', to_date='2027-12-31')
        self.assertEqual(self.refused(self.w.ledger_rule, self.ledger('LAL-CH', 11.0, employee='EMP-HR', leave_type='Compensatory Off')),
                         'not_allowed')  # another employee's allocation: not this request's days
        self.w.comp_off_done(request)
        self.assertEqual(self.refused(self.w.ledger_rule, self.ledger('LAL-C', 2.0, leave_type='Compensatory Off')), 'not_allowed')

    def test_q5_fail_closed_before_migrate(self):
        self.settings['leave_allocation_second_approver_days'] = 10
        self.site.fields[self.w.ALLOCATION] = set()
        self.assertEqual(self.refused(self.w.leave_allocate, 'EMP-1', self.ALLOCATE, 'New year balance'), 'second_approver_not_ready')
        self.assertEqual(self.site.rows('Leave Allocation'), [])
        # The ledger rule does not stop every allocation: within the setting it passes, above it not ready.
        self.allocation('LAL-M', 8)
        self.w.ledger_rule(self.ledger('LAL-M', 8.0))
        self.given('LAL-M', 8.0)
        self.assertEqual(self.refused(self.w.ledger_rule, self.ledger('LAL-M', 3.0)), 'second_approver_not_ready')
        self.settings['leave_allocation_second_approver_days'] = 0
        self.assertEqual(self.w.leave_allocate('EMP-1', self.ALLOCATE, 'New year balance')['docstatus'], 1)  # off: as before

    def test_391_the_hr_head_links_a_staff_record_again_from_the_phone(self):
        # Owner, 17 December 2026, option (b); the owner's agent's review of 0b557e1a: named, enabled accounts only.
        self.settings['hr_link_trusted_users'] = ['boss@x']
        self.site.put(doctype='User', name='boss@x', enabled=1)
        self.site.put(doctype='User', name='worker@x', enabled=1)
        self.site.docs[('Employee', 'EMP-1')].update(user_id='worker@x', custom_user_link_stamp='worker@x',
                                                     custom_user_link_by='hr9@x')
        modified = self.site.docs[('Employee', 'EMP-1')]['modified']
        self.assertFalse(self.w.link_counts('EMP-1', 'worker@x'))  # stamped by an account nobody named
        read = self.w.contact('EMP-1')  # what the page shows before linking again
        self.assertEqual({k: read[k] for k in ('user_id', 'linked_by', 'link_source', 'link_counts', 'user_enabled',
                                               'user_other_records', 'may_relink')},
                         {'user_id': 'worker@x', 'linked_by': 'hr9@x', 'link_source': 'stamp', 'link_counts': False,
                          'user_enabled': True, 'user_other_records': [], 'may_relink': False})  # hr@x is not named
        self.assertEqual(self.refused(self.w.relink, 'EMP-1', modified, 'Link checked', 'worker@x'), 'not_allowed')
        # Owner's agent's review of b615fc88: the phone's re-link needs both, a named account and an HR role.
        self.as_user('boss@x')  # named, no HR role
        self.assertEqual(self.refused(self.w.relink, 'EMP-1', modified, 'Link checked', 'worker@x'), 'not_allowed')
        self.as_user('boss@x', 'HR Manager')
        self.assertTrue(self.w.contact('EMP-1')['may_relink'])
        self.assertEqual(self.refused(self.w.relink, 'EMP-1', '2026-01-01 00:00:00', 'Link checked', 'worker@x'), 'changed')
        self.assertEqual(self.refused(self.w.relink, 'EMP-1', modified, 'Link checked', 'someone@x'), 'changed')
        self.assertEqual(self.refused(self.w.relink, 'EMP-1', modified, ''), 'reason_needed')
        got = self.w.relink('EMP-1', modified, 'Link checked at the office', 'worker@x')
        self.assertEqual(got, {'employee': 'EMP-1', 'user_id': 'worker@x'})
        row = self.site.docs[('Employee', 'EMP-1')]
        self.assertEqual((row['custom_user_link_stamp'], row['custom_user_link_by']), ('worker@x', 'boss@x'))
        self.assertTrue(self.w.link_counts('EMP-1', 'worker@x'))
        self.assertIn('Link checked at the office', self.site.logs[-1]['content'])
        self.assertIn('approve', self.decided)
        # A Left record is put right too (may_relink and relink agree on status).
        self.site.docs[('Employee', 'EMP-L')] = dict(doctype='Employee', name='EMP-L', company='Co', status='Left',
                                                     user_id='left@x', modified=modified)
        self.assertTrue(self.w.contact('EMP-L')['may_relink'])
        self.assertEqual(self.w.relink('EMP-L', modified, 'Link checked', 'left@x')['user_id'], 'left@x')
        self.site.docs[('Employee', 'EMP-2')] = dict(doctype='Employee', name='EMP-2', company='Co', status='Active',
                                                     user_id=None, modified=modified)
        self.assertEqual(self.refused(self.w.relink, 'EMP-2', modified, 'Link checked', ''), 'no_user_linked')
        self.site.docs[('Employee', 'EMP-B')] = dict(doctype='Employee', name='EMP-B', company='Co', status='Active',
                                                     user_id='boss@x', modified=modified)
        self.assertEqual(self.refused(self.w.relink, 'EMP-B', modified, 'Link checked', 'boss@x'), 'own_record')
        self.assertEqual(self.refused(self.w.relink, 'EMP-OWN', modified, 'Link checked', 'owner@x'), 'owner_record')
        self.assertFalse(self.w.contact('EMP-B')['may_relink'])
        self.assertTrue(self.w.trusted_linker('Administrator'))
        self.site.docs[('User', 'boss@x')]['enabled'] = 0  # a disabled account never counts
        self.assertFalse(self.w.trusted_linker('boss@x'))
        self.assertFalse(self.w.link_counts('EMP-1', 'worker@x'))
        self.site.docs[('User', 'boss@x')]['enabled'] = 1
        self.roles['boss@x'] = ['HR User']  # a role changes nothing: the owner names accounts
        self.assertTrue(self.w.trusted_linker('boss@x'))
        self.settings['hr_link_trusted_users'] = []
        self.assertFalse(self.w.trusted_linker('boss@x'))

    def test_391_a_trusted_account_is_neither_renamed_nor_deleted_while_on_the_list(self):
        # Owner's agent's review of b615fc88: no name stays on the list after its account is gone, so a new account
        # made under that name is never trusted; the Administrator too must have the owner take it off first.
        self.settings['hr_link_trusted_users'] = ['boss@x']
        user = self.site.new(dict(doctype='User', name='boss@x'))
        for who in ('hr@x', 'Administrator'):
            self.as_user(who)
            for old, new in (('boss@x', 'boss2@x'), ('fake@x', 'boss@x')):  # renaming it away, or another onto it
                self.assertEqual(self.refused(self.w.trusted_rename, user, 'before_rename', old, new, True),
                                 'not_allowed')
            self.assertEqual(self.refused(self.w.trusted_rename, user, 'on_trash'), 'not_allowed')  # deleting it
            self.w.trusted_rename(user, 'before_rename', 'plain@x', 'plain2@x', False)  # anyone else: Frappe's rules
            self.w.trusted_rename(self.site.new(dict(doctype='User', name='plain@x')), 'on_trash')
        self.settings['hr_link_trusted_users'] = []  # taken off the list by the owner: Frappe's rules again
        self.w.trusted_rename(user, 'before_rename', 'boss@x', 'boss2@x', False)
        self.w.trusted_rename(user, 'on_trash')

    def test_391_install_sets_the_cut_off_once(self):
        written = []
        self.site.frappe.db.set_single_value = lambda doctype, key, value: (written.append((doctype, key, value)),
                                                                             self.settings.__setitem__(key, value))
        self.site.frappe.utils = types.SimpleNamespace(now=lambda: '2026-12-18 09:00:00.123456', nowdate=lambda: '2026-12-18')
        self.site.put(doctype='DocType', name='Leave Allocation')
        fields = types.ModuleType('erpnext_drive_integrations.migrate_steps')
        fields.own_fields = lambda spec: None
        from erpnext_drive_integrations.custom_hr import app_settings
        with mock.patch.dict(sys.modules, {fields.__name__: fields}), \
                mock.patch.object(app_settings, 'record_version', create=True) as recorded:
            self.w.install()
            self.site.frappe.utils = types.SimpleNamespace(now=lambda: '2027-01-05 10:00:00', nowdate=lambda: '2027-01-05')
            self.w.install()  # a later migrate does not move it
        recorded.assert_called_once_with('Install or migrate', official={'hr_link_stamp_since': '2026-12-18 09:00:00'})
        self.assertEqual(written, [('Phone App Settings', 'hr_link_stamp_since', '2026-12-18 09:00:00')])

    def test_391_the_server_stamps_every_link(self):
        employee = self.site.new(dict(doctype='Employee', name='EMP-N', user_id='n@x', custom_user_link_stamp='fake',
                                      custom_user_link_by='Administrator'))
        employee.get_doc_before_save = lambda: None  # a new record: whatever was sent, the server stamps
        self.w.stamp_link(employee)
        self.assertEqual((employee['custom_user_link_stamp'], employee['custom_user_link_by']), ('n@x', 'hr@x'))
        before = dict(employee)
        employee.get_doc_before_save = lambda: before
        employee.update(custom_user_link_stamp='n@x', custom_user_link_by='Administrator')  # a client sends a stamp
        self.w.stamp_link(employee)
        self.assertEqual(employee['custom_user_link_by'], 'hr@x')  # kept as stored
        employee['user_id'] = 'm@x'
        self.as_user('boss@x', 'HR Manager')
        self.w.stamp_link(employee)
        self.assertEqual((employee['custom_user_link_stamp'], employee['custom_user_link_by']), ('m@x', 'boss@x'))
        employee['user_id'] = None
        before = dict(employee, user_id='m@x')
        self.w.stamp_link(employee)
        self.assertEqual((employee['custom_user_link_stamp'], employee['custom_user_link_by']), ('', None))
        # The record's own history (made before the stamp) is read only for records made before it.
        self.settings['hr_link_stamp_since'] = '2026-12-18 00:00:00'
        self.site.docs[('Employee', 'EMP-P')] = dict(doctype='Employee', name='EMP-P', user_id='p@x', owner='boss@x',
                                                     creation='2026-01-01 00:00:00')
        self.assertEqual(self.w.link_setter('EMP-P'), ('boss@x', 'maker'))
        self.site.docs[('Employee', 'EMP-P')]['creation'] = '2026-12-19 00:00:00'
        self.assertEqual(self.w.link_setter('EMP-P'), (None, 'unstamped'))
        self.site.docs[('Employee', 'EMP-P')].update(custom_user_link_stamp='q@x', custom_user_link_by='boss@x')
        self.assertEqual(self.w.link_setter('EMP-P'), (None, 'changed'))  # a stale stamp fails closed

    def test_q5_a_copied_mobile_never_makes_two_accounts_one_maker(self):
        # #391 (17 December 2026): the User's own mail and mobile join nobody; a copied number is not the maker.
        self.settings['leave_allocation_second_approver_days'] = 10
        self.site.put(doctype='User', name='hrx@x', email='same@co.in', mobile_no='+91 90000 00042')
        self.site.put(doctype='User', name='hry@x', email='other@co.in', mobile_no='9000000042')
        self.as_user('hrx@x', 'HR Manager')
        name = self.w.leave_allocate('EMP-1', self.ALLOCATE, 'New year balance')['name']
        modified = self.site.docs[('Leave Allocation', name)]['modified']
        self.as_user('hry@x', 'HR Manager')  # the maker's mobile copied into their own User: another person
        self.assertFalse(self.w._same_person('hrx@x', 'hry@x'))
        self.assertEqual(self.w.allocation_decide(name, 'approve', modified, 'Checked it')['docstatus'], 1)

    def test_q5_the_maker_is_found_from_either_side(self):
        # Opus recheck of #383, 3: a second sign-in with no employee record (hrz@x) whose address is the personal mail
        # on the approver's employee record (EMP-Q of hrq@x): the same person, whichever of the two made it.
        self.settings['leave_allocation_second_approver_days'] = 10
        self.site.put(doctype='Employee', name='EMP-Q', company='Co', status='Active', user_id='hrq@x', personal_email='hrz@x')
        for maker, approver in (('hrz@x', 'hrq@x'), ('hrq@x', 'hrz@x')):
            self.as_user(maker, 'HR Manager')
            name = self.w.leave_allocate('EMP-1', self.ALLOCATE, 'New year balance')['name']
            modified = self.site.docs[('Leave Allocation', name)]['modified']
            self.as_user(approver, 'HR Manager')
            self.assertEqual(self.refused(self.w.allocation_decide, name, 'approve', modified, 'Checked it'), 'raised_by_you', maker)
        self.as_user('hrm@x', 'HR Manager')  # someone else may
        self.assertEqual(self.w.allocation_decide(name, 'approve', modified, 'Checked it')['decision'], 'approve')

    def test_q5_a_draft_is_changed_only_by_its_owner_while_the_rule_is_on(self):
        # Fourth Opus recheck of #383, 1: a draft within the setting, edited by someone else to go above it.
        self.settings['leave_allocation_second_approver_days'] = 10
        before = dict(self.allocation('LAL-E', 5))  # by hr@x, within the setting
        self.as_user('hrm@x', 'HR Manager')
        for docstatus in (0, 1):  # a separate save; a save and submit in one request
            doc = self.site.new(dict(before, new_leaves_allocated=20.0, docstatus=docstatus))
            doc.get_doc_before_save = lambda: before
            self.assertEqual(self.refused(self.w.keep_second_mark, doc), 'not_allowed', docstatus)
        self.settings['leave_allocation_second_approver_days'] = 0  # off: as Frappe allows
        doc = self.site.new(dict(before, new_leaves_allocated=20.0))
        doc.get_doc_before_save = lambda: before
        self.w.keep_second_mark(doc)

    def test_q5_short_periods_one_after_another_are_added_up(self):
        # Sixth and seventh Opus rechecks of #383, 3 and 1: every 12 months that touch the allocation, never its own
        # dates. Monthly 30 with a limit of 30: from the second month on; a yearly one does not pick up last year's.
        self.settings['leave_allocation_second_approver_days'] = 30
        self.submit(self.allocation('LAL-JAN', 30, period=('2027-01-01', '2027-01-31')), 30.0)
        feb = self.allocation('LAL-FEB', 30, period=('2027-02-01', '2027-02-28'))
        self.assertEqual(self.refused(self.w.second_approver_only, feb), 'raised_by_you')
        self.assertEqual(self.w.window('2027-02-01', '2027-02-28'), ('2026-03-01', '2028-01-31'))
        self.assertEqual(self.w.window('2028-01-01', '2028-12-31'), ('2028-01-01', '2028-12-31'))
        self.assertEqual(self.w.window('2026-07-01', '2028-06-30'), ('2026-07-01', '2028-06-30'))  # longer: all of it
        self.assertEqual(self.w.window('2028-02-29', '2028-02-29'), ('2027-03-01', '2029-02-28'))
        self.assertEqual(self.w.counted('EMP-1', '2028-01-01', '2028-12-31'), 0.0)  # next leave year: a fresh count
        self.w.second_approver_only(self.allocation('LAL-2028', 30, period=('2028-01-01', '2028-12-31')))

    def test_q5_monthly_allocations_made_latest_first_add_up(self):
        # Seventh Opus recheck of #383, 1: December first, then November: the second needs the second approver.
        self.settings['leave_allocation_second_approver_days'] = 30
        self.submit(self.allocation('LAL-DEC', 30, period=('2027-12-01', '2027-12-31')), 30.0)
        nov = self.allocation('LAL-NOV', 30, period=('2027-11-01', '2027-11-30'))
        self.assertEqual(self.refused(self.w.second_approver_only, nov), 'raised_by_you')

    def test_q5_an_allocation_without_dates_is_left_to_frappe(self):
        # Seventh Opus recheck of #383, 3: no date, no count: Frappe reports the missing field in its own words.
        self.settings['leave_allocation_second_approver_days'] = 10
        self.assertEqual((self.w.counted('EMP-1', None, '2027-12-31'), self.w.counted('EMP-1', '2027-01-01', '')), (0.0, 0.0))
        doc = self.allocation('LAL-ND', 50, period=('', '2027-12-31'))
        self.assertFalse(self.w.over(doc))
        self.w.second_approver_only(doc)

    def assignment(self, name='LPA-1', owner='hr@x'):
        self.site.put(doctype='Leave Policy Detail', name=f'{name}-D1', parent='POL-1', parenttype='Leave Policy', annual_allocation=12.0)
        self.site.put(doctype='Leave Policy Detail', name=f'{name}-D2', parent='POL-1', parenttype='Leave Policy', annual_allocation=6.0)
        self.site.put(doctype='Leave Policy Assignment', name=name, employee='EMP-1', leave_policy='POL-1', owner=owner,
                      effective_from='2027-01-01', effective_to='2027-12-31')
        return self.site.get_doc('Leave Policy Assignment', name)

    def test_q5_a_leave_policy_assignment_is_judged_as_a_whole(self):
        # Fourth Opus recheck of #383, 2 and 4: the projected total (12 + 6, earned leave at its full annual amount)
        # with the counted days; above the setting, saved by one HR manager and submitted by another.
        self.settings['leave_allocation_second_approver_days'] = 15
        lpa = self.assignment()
        self.site.frappe.local.response = {}
        with self.assertRaises(Refused) as refused:
            self.w.assignment_rule(lpa)
        self.assertEqual(self.site.frappe.local.response['code'], 'raised_by_you')
        self.assertIn('Save the assignment; another HR manager submits it.', str(refused.exception))
        self.as_user('hrm@x', 'HR User')
        self.assertEqual(self.refused(self.w.assignment_rule, lpa), 'not_allowed')
        self.as_user('hrm@x', 'HR Manager')
        self.w.assignment_rule(lpa)  # the second HR manager submits it: Frappe HR makes its allocations inside
        for name, days in (('LAL-L1', 12), ('LAL-L2', 6)):
            self.submit(self.allocation(name, days, owner='hrm@x', leave_policy_assignment='LPA-1'), float(days))
        self.w.assignment_done(lpa)
        self.assertIsNone(self.site.frappe.flags.hr_phone_assignment_submitting)
        self.assertEqual(self.w.counted('EMP-1', *self.YEAR), 18.0)
        # The scheduler's earned leave later (Administrator): approved at the assignment.
        self.site.frappe.session.user = 'Administrator'
        self.w.ledger_rule(self.ledger('LAL-L1', 1.0))
        # Outside the assignment's submit its allocations follow the allocation rule again.
        self.as_user('hrm@x', 'HR Manager')
        self.assertEqual(self.refused(self.w.second_approver_only,
                                      self.allocation('LAL-L3', 2, owner='hrm@x', leave_policy_assignment='LPA-1')), 'raised_by_you')

    def test_q5_a_leave_policy_assignment_within_the_limit_passes(self):
        self.settings['leave_allocation_second_approver_days'] = 20
        lpa = self.assignment()
        self.w.assignment_rule(lpa)  # 18: its maker submits it
        self.submit(self.allocation('LAL-L1', 12, leave_policy_assignment='LPA-1'), 12.0)
        self.submit(self.allocation('LAL-L2', 6, leave_policy_assignment='LPA-1'), 6.0)
        self.w.assignment_done(lpa)
        self.assertEqual(self.w.counted('EMP-1', *self.YEAR), 18.0)

    def order(self):
        """The order of the locks taken: ('employee', name), ('allocation', name)."""
        order = []
        sql, get_doc, get_value = self.site.frappe.db.sql, self.site.frappe.get_doc, self.site.frappe.db.get_value
        self.site.frappe.db.sql = lambda query, values=(), as_dict=False: (
            order.append(('employee', values[0])) if 'FROM `tabEmployee`' in query else None) or sql(query, values, as_dict)
        self.site.frappe.get_doc = lambda first, name=None, for_update=False: (
            order.append(('allocation', name)) if for_update else None) or get_doc(first, name, for_update)
        self.site.frappe.db.get_value = lambda doctype, which, fields='name', as_dict=False, for_update=False: (
            order.append(('allocation', which)) if for_update else None) or get_value(doctype, which, fields, as_dict)
        return order

    def test_q5_deciding_locks_the_allocation_then_the_employee(self):
        # Opus review of #383 (follow-up): Frappe's own order, the allocation's row first, then the Employee.
        name, modified = self.held()
        order = self.order()
        self.as_user('hrm@x', 'HR Manager')
        self.w.allocation_decide(name, 'approve', modified, 'Checked it')
        self.assertEqual(order[:2], [('allocation', name), ('employee', 'EMP-1')])

    def test_q5_the_hooks_lock_in_frappes_order(self):
        self.settings['leave_allocation_second_approver_days'] = 10
        order = self.order()
        draft = self.allocation('LAL-K', 2)
        self.w.keep_second_mark(draft)  # a draft: the Employee, Frappe holding the allocation's row
        self.assertEqual(order, [('employee', 'EMP-1')])
        order.clear()
        submitted = self.site.new(dict(draft, docstatus=1))
        self.w.keep_second_mark(submitted)  # submitted: no lock, nothing counted
        self.assertEqual((order, submitted[self.w.PENDING]), ([], 0))
        # The background recount: each draft under its own row's lock, one transaction, never the Employee.
        self.allocation('LAL-K2', 11)
        self.site.locks.clear()
        self.w.recount_drafts('EMP-1')
        self.assertEqual(order, [('allocation', 'LAL-K'), ('allocation', 'LAL-K2')])
        self.assertEqual(self.site.locks, [])  # no Employee lock, no commit of its own
        self.assertEqual(self.site.docs[('Leave Allocation', 'LAL-K2')][self.w.PENDING], 1)  # 11 over 10

    def test_q5_a_clash_reads_plainly_on_the_desk_and_stays_an_error_on_the_phone(self):
        self.settings['leave_allocation_second_approver_days'] = 10
        counted = self.w.counted

        def clash(*args):
            raise Clash('Record has changed since last read')
        self.w.counted = clash
        draft = self.allocation('LAL-Q', 2)
        for hook, doc in ((self.w.keep_second_mark, draft), (self.w.second_approver_only, draft),
                          (self.w.ledger_rule, self.ledger('LAL-Q', 2.0)), (self.w.assignment_rule, self.assignment())):
            self.site.frappe.local.response = {}
            with self.assertRaises(Refused) as refused:
                hook(doc)
            self.assertEqual((str(refused.exception), self.site.frappe.local.response['code']),
                             ("This employee's leave changed at the same moment. Try again.", 'try_again'), hook.__name__)
        self.w.counted = counted
        # From the phone app (X-App-Version), the clash only inside a hook during the submit: the raw error stays.
        self.native = True
        self.site.before_submit.append(self.w.second_approver_only)
        over, calls = self.w.over, []

        def over_in_the_hook(doc):
            calls.append(doc.get('name'))
            if len(calls) > self.calm:
                raise Clash('Record has changed since last read')
            return over(doc)
        self.w.over = over_in_the_hook
        self.calm = 0  # leave_allocate counts with `counted` itself; only the hook's `over` clashes
        with self.assertRaises(Clash):
            self.w.leave_allocate('EMP-1', '{"leave_type": "Casual Leave", "from_date": "2027-01-01", "to_date": "2027-12-31", "new_leaves_allocated": 5}', 'New year balance')
        self.assertEqual(len(calls), 1)
        self.w.over = over
        name, modified = self.held()  # 12 days, waiting
        self.w.over, calls[:], self.calm = over_in_the_hook, [], 1  # allocation_decide's own count; then the hook's
        self.as_user('hrm@x', 'HR Manager')
        with self.assertRaises(Clash):
            self.w.allocation_decide(name, 'approve', modified, 'Checked it')
        self.assertEqual(calls, [name, name])
        self.native = False  # the same submit from the Desk: the sentence
        calls[:] = []
        self.site.frappe.local.response = {}
        with self.assertRaises(Refused):
            self.w.allocation_decide(name, 'approve', modified, 'Checked it')
        self.assertEqual(self.site.frappe.local.response['code'], 'try_again')

    def test_q5_a_lock_wait_timeout_reads_plainly_on_the_desk_too(self):
        self.settings['leave_allocation_second_approver_days'] = 10

        class Timeout(Exception):
            """Frappe's QueryTimeoutError (innodb_lock_wait_timeout)."""
        sys.modules['erpnext_drive_integrations.custom_hr'].request_log._busy = lambda: (Clash, Timeout)

        def wait(*args):
            raise Timeout('Lock wait timeout exceeded')
        self.w.over = wait
        draft = self.allocation('LAL-T', 2)
        self.site.frappe.local.response = {}
        with self.assertRaises(Refused):
            self.w.second_approver_only(draft)
        self.assertEqual(self.site.frappe.local.response['code'], 'try_again')
        self.native = True  # the phone keeps the raw error
        with self.assertRaises(Timeout):
            self.w.second_approver_only(draft)

    def test_q5_the_recount_tries_again_after_a_clash(self):
        self.settings['leave_allocation_second_approver_days'] = 10
        self.allocation('LAL-R1', 11)
        steps = []  # rollback and enqueue in one list: the rollback comes first
        self.site.frappe.db.rollback = lambda: steps.append('rollback')
        self.site.frappe.enqueue = lambda method, **kw: steps.append(('enqueue', kw.get('attempt'), kw.get('enqueue_after_commit')))

        def clash(*args):
            raise Clash('Deadlock found when trying to get lock')
        over, self.w.over = self.w.over, clash
        for attempt in (1, 2, 3):
            steps.clear()
            self.w.recount_drafts('EMP-1', attempt)
            self.assertEqual(steps, ['rollback'] if attempt == 3 else ['rollback', ('enqueue', attempt + 1, True)])
        # During a migration, a patch or an install: re-raised, never rolled back (the migration's writes stay).
        flags = self.site.frappe.flags
        try:
            for running in ('in_migrate', 'in_patch', 'in_install'):
                steps.clear()
                self.site.frappe.flags = types.SimpleNamespace(get=lambda key, running=running: key == running)
                with self.assertRaises(Clash):
                    self.w.recount_drafts('EMP-1', 1)
                self.w.refresh_pending(self.ledger('LAL-R1', 1.0))  # and nothing is queued then
                self.assertEqual(steps, [], running)
        finally:
            self.site.frappe.flags = flags
        # The Administrator (an admin import) and the scheduler still queue the recount.
        self.w.over = over
        steps.clear()
        self.site.frappe.session.user = 'Administrator'
        self.w.refresh_pending(self.ledger('LAL-R1', 1.0))
        self.assertEqual(steps, [('enqueue', None, True)])
        self.w.recount_drafts('EMP-1', 2)
        self.assertEqual(self.site.docs[('Leave Allocation', 'LAL-R1')][self.w.PENDING], 1)

    def test_q5_locked_reads_take_known_operators_and_keywords_only(self):
        self.assertEqual(self.w._locked('Leave Ledger Entry', {'employee': 'EMP-1'}, ['leaves'], parent_doctype='X'), [])
        with self.assertRaises(ValueError):
            self.w._locked('Leave Ledger Entry', {'employee': ['!=', 'EMP-1']}, ['leaves'])
        with self.assertRaises(TypeError):
            self.w._locked('Leave Ledger Entry', {'employee': 'EMP-1'}, ['leaves'], limit=1)

    def earned(self, name='LAL-EL', schedule=None, given=3.0):
        """A submitted earned-leave allocation of 30 a year, made by the approved assignment LPA-1; `given` days so far."""
        self.site.put(doctype='Leave Type', name='Earned Leave', is_earned_leave=1)
        self.site.put(doctype='Leave Policy Detail', name='POL-E-D1', parent='POL-E', leave_type='Earned Leave', annual_allocation=30.0)
        self.site.put(doctype='Leave Policy Assignment', name='LPA-1', employee='EMP-1', leave_policy='POL-E', docstatus=1)
        self.allocation(name, given, leave_type='Earned Leave', leave_policy='POL-E', leave_policy_assignment='LPA-1')
        self.site.docs[('Leave Allocation', name)]['docstatus'] = 1
        self.given(name, given)
        for i, (days, attempted, *failed) in enumerate(schedule or []):
            self.site.put(doctype='Earned Leave Schedule', name=f'ELS-{i}', parent=name, parenttype='Leave Allocation',
                          number_of_leaves=days, attempted=attempted, failed=int(bool(failed and failed[0])), is_allocated=0)

    def test_q5_earned_leave_still_to_come_is_counted(self):
        # Fifth Opus recheck of #383, 1: an earned-leave assignment of 30 under a limit of 30, then 27 Casual in April.
        self.settings['leave_allocation_second_approver_days'] = 30
        self.earned()  # no schedule: 30 a year, 3 given so far, 27 to come
        self.assertEqual(self.w.counted('EMP-1', *self.YEAR), 30.0)
        april = self.allocation('LAL-APR', 27, period=('2027-04-01', '2027-04-30'))
        self.assertEqual(self.refused(self.w.second_approver_only, april), 'raised_by_you')
        # With a schedule: only the rows not attempted yet are still to come.
        self.site.docs.clear()
        self.setUp()
        self.settings['leave_allocation_second_approver_days'] = 30
        self.earned(schedule=[(2.5, 1), (2.5, 0), (2.5, 0)])
        self.assertEqual(self.w.counted('EMP-1', *self.YEAR), 8.0)

    def test_q5_an_approved_assignments_earned_leave_retry_passes(self):
        # Sixth and seventh Opus rechecks of #383, 2: only Frappe HR's retry_failed_allocations request, only for an
        # earned-leave kind of a submitted assignment, and never above the amount its schedule rows approved.
        self.settings['leave_allocation_second_approver_days'] = 10
        self.earned(given=10.0, schedule=[(10.0, 1, False), (2.5, 1, True), (2.5, 0)])  # 15 approved; 10 given
        self.assertEqual(self.w.counted('EMP-1', *self.YEAR), 15.0)  # 10 given + 2.5 failed + 2.5 to come
        retry = self.ledger('LAL-EL', 2.5, leave_type='Earned Leave')
        self.assertEqual(self.refused(self.w.ledger_rule, retry), 'not_allowed')  # not the retry request
        self.site.frappe.form_dict = {'cmd': 'run_doc_method', 'method': 'retry_failed_allocations', 'docs': '{}'}
        self.w.ledger_rule(retry)  # 10 + 2.5 + 2.5 to come = 15: the failed row's retry
        self.assertEqual(self.refused(self.w.ledger_rule, self.ledger('LAL-EL', 3.0, leave_type='Earned Leave')), 'not_allowed')
        self.site.docs[('Leave Policy Assignment', 'LPA-1')]['docstatus'] = 0  # not submitted: no pass
        self.assertEqual(self.refused(self.w.ledger_rule, retry), 'not_allowed')
        # An ordinary kind from a submitted assignment: a top-up has no allowance.
        self.site.docs[('Leave Policy Assignment', 'LPA-1')]['docstatus'] = 1
        self.allocation('LAL-CAS', 12, leave_policy='POL-E', leave_policy_assignment='LPA-1')
        self.site.put(doctype='Earned Leave Schedule', name='ELS-C', parent='LAL-CAS', parenttype='Leave Allocation',
                      number_of_leaves=5.0, attempted=1, failed=1, is_allocated=0)
        self.site.frappe.local.response = {}
        with self.assertRaises(Refused) as refused:
            self.w.ledger_rule(self.ledger('LAL-CAS', 1.0))
        self.assertIn('Cancel the assignment and make a new one.', str(refused.exception))

    def test_q5_the_tail_of_a_sum_of_unrounded_days_is_no_day(self):
        month = 20 / 12   # what Frappe HR 16.62 gives a month, not rounded
        days = sum([month] * 12)
        self.settings['leave_allocation_second_approver_days'] = 20
        for total, wanted in ((days, False), (20 + 4e-15, False), (20.001, True)):
            self.assertIs(self.w.needs_second(total), wanted, total)
        self.settings['leave_allocation_second_approver_days'] = 10
        self.earned(given=sum([month] * 9), schedule=[(month, 1, False)] * 9 + [(month, 1, True)] * 3)
        self.site.frappe.form_dict = {'cmd': 'run_doc_method', 'method': 'retry_failed_allocations', 'docs': '{}'}
        self.w.ledger_rule(self.ledger('LAL-EL', 3 * month + 4e-15, leave_type='Earned Leave'))
        self.assertEqual(self.refused(self.w.ledger_rule, self.ledger('LAL-EL', 3 * month + 0.01, leave_type='Earned Leave')), 'not_allowed')

    def test_q5_the_counting_reads_are_locking_reads(self):
        # Eighth Opus recheck of #383, 1: after the employee's lock, every row Q5 counts is read with a locking read, so
        # two submits at the same moment never both count the old total (REPEATABLE READ, see request_log._earlier).
        self.settings['leave_allocation_second_approver_days'] = 100
        self.earned(given=10.0, schedule=[(10.0, 1, False), (2.5, 1, True)])
        self.site.frappe.form_dict = {'cmd': 'run_doc_method', 'method': 'retry_failed_allocations'}
        self.site.reads.clear()
        self.w.second_approver_only(self.allocation('LAL-R', 5))
        self.w.ledger_rule(self.ledger('LAL-R', 5.0))
        self.w.assignment_rule(self.assignment('LPA-9'))
        self.settings['leave_allocation_second_approver_days'] = 10
        self.w.ledger_rule(self.ledger('LAL-EL', 2.5, leave_type='Earned Leave'))  # the retry: _approved_earned's reads
        counted = {'Leave Ledger Entry', 'Leave Allocation', 'Earned Leave Schedule', 'Leave Policy Detail'}
        seen = [read for read in self.site.reads if read[0] in counted]
        self.assertEqual({doctype for doctype, _ in seen}, counted)
        self.assertTrue(all(locking for _, locking in seen), seen)

    def test_q5_only_the_retry_request_gets_the_allowance(self):
        # Eighth Opus recheck of #383, 3: the form's run_doc_method with method retry_failed_allocations, nothing else
        # (the API v2 document-method route is refused too: see the upgrade notes).
        self.settings['leave_allocation_second_approver_days'] = 10
        self.earned(given=10.0, schedule=[(10.0, 1, False), (2.5, 1, True)])
        retry = self.ledger('LAL-EL', 2.5, leave_type='Earned Leave')
        for form in ({'cmd': 'run_doc_method', 'method': 'allocate_leaves_manually'},
                     {'cmd': 'frappe.client.save', 'method': 'retry_failed_allocations'},
                     {'method': 'retry_failed_allocations'}):
            self.site.frappe.form_dict = form
            self.assertEqual(self.refused(self.w.ledger_rule, retry), 'not_allowed', form)
        self.site.frappe.form_dict = {'cmd': 'run_doc_method', 'method': 'retry_failed_allocations'}
        self.w.ledger_rule(retry)

    def test_q5_a_future_allocations_top_up_without_a_start_date(self):
        # Eighth Opus recheck of #383, 2: "Allocate leaves" without from_date writes today's date: refused, in its words.
        self.settings['leave_allocation_second_approver_days'] = 10
        doc = self.allocation('LAL-FUT', 2, period=('2027-01-01', '2027-12-31'))
        self.w.second_approver_only(doc)  # its own submit's flag: only the dates can refuse
        with self.assertRaises(Refused) as refused:
            self.w.ledger_rule(self.ledger('LAL-FUT', 1.0, from_date='2026-12-14'))
        self.assertEqual(str(refused.exception), 'Give these days with a start date inside the allocation.')
        self.assertEqual(self.site.frappe.local.response['code'], 'not_allowed')

    def test_q5_a_failed_row_is_never_given_twice(self):
        # Seventh Opus recheck of #383, 2: "Allocate leaves" gives the failed Yearly row's 30, then the retry: refused.
        self.settings['leave_allocation_second_approver_days'] = 10
        self.earned(given=0.0, schedule=[(30.0, 1, True)])
        self.given('LAL-EL', 30.0)  # "Allocate leaves" for 30 (passed as setup work, say)
        self.site.frappe.form_dict = {'cmd': 'run_doc_method', 'method': 'retry_failed_allocations', 'docs': '{}'}
        self.assertEqual(self.refused(self.w.ledger_rule, self.ledger('LAL-EL', 30.0, leave_type='Earned Leave')), 'not_allowed')

    def test_q5_the_entry_matches_its_allocation(self):
        # Sixth Opus recheck of #383, 1: before any pass, the entry's employee and kind are its allocation's own.
        self.settings['leave_allocation_second_approver_days'] = 10
        doc = self.allocation('LAL-F', 2)
        self.w.second_approver_only(doc)  # its own submit's flag is set
        for forged in (dict(employee='EMP-OWN'), dict(leave_type='Sick Leave')):
            self.assertEqual(self.refused(self.w.ledger_rule, self.ledger('LAL-F', 1.0, **forged)), 'not_allowed', forged)
        self.site.put(doctype='Leave Adjustment', name='LADJ-F', leave_allocation='LAL-F', employee='EMP-1')
        self.assertEqual(self.refused(self.w.ledger_rule, self.ledger('LADJ-F', 1.0, kind='Leave Adjustment', employee='EMP-OWN')), 'not_allowed')
        request = self.site.new(dict(doctype='Compensatory Leave Request', employee='EMP-OWN', leave_type='Casual Leave'))
        self.w.comp_off_starts(request)  # a comp-off of the forged employee: no pass either
        self.assertEqual(self.refused(self.w.ledger_rule, self.ledger('LAL-F', 1.0, employee='EMP-OWN')), 'not_allowed')
        self.w.comp_off_done(request)
        for dates in (dict(from_date='2026-12-31'), dict(to_date='2028-01-01')):  # outside its allocation's dates
            self.assertEqual(self.refused(self.w.ledger_rule, self.ledger('LAL-F', 1.0, **dates)), 'not_allowed', dates)
        self.site.locks.clear()
        self.w.ledger_rule(self.ledger('LAL-F', 2.0))  # its own employee and kind
        self.assertEqual(self.site.locks, ['EMP-1'])  # the allocation's employee, as stored

    def test_q5_assignment_links_are_set_only_by_that_assignment(self):
        # Fifth Opus recheck of #383, 2: nobody borrows an approved assignment's pass or its earned-leave exemption.
        self.settings['leave_allocation_second_approver_days'] = 10
        for links in ({'leave_policy_assignment': 'LPA-1'}, {'leave_policy': 'POL-1'},
                      {'earned_leave_schedule': [{'allocation_date': '2027-02-01', 'number_of_leaves': 2.5}]}):
            doc = self.site.new(dict(doctype='Leave Allocation', employee='EMP-1', **links))
            self.assertEqual(self.refused(self.w.assignment_links, doc, 'before_insert'), 'not_allowed', links)
            doc.get_doc_before_save = lambda: None
            self.assertEqual(self.refused(self.w.assignment_links, doc, 'validate'), 'not_allowed', links)
        # Added later on the Desk to an allocation without them.
        before = dict(self.allocation('LAL-X', 5))
        doc = self.site.new(dict(before, leave_policy_assignment='LPA-1'))
        doc.get_doc_before_save = lambda: before
        self.assertEqual(self.refused(self.w.assignment_links, doc, 'validate'), 'not_allowed')
        # Inside that assignment's own approved submit; an unchanged one later; setup work; the rule off.
        self.site.frappe.flags.hr_phone_assignment_submitting = 'LPA-1'
        made = self.site.new(dict(doctype='Leave Allocation', employee='EMP-1', leave_policy_assignment='LPA-1', leave_policy='POL-1'))
        self.w.assignment_links(made, 'before_insert')
        self.site.frappe.flags.hr_phone_assignment_submitting = None
        made.get_doc_before_save = lambda: dict(made)
        self.w.assignment_links(made, 'validate')
        self.site.frappe.flags.hr_phone_assignment_submitting = 'LPA-2'  # another assignment's submit
        doc = self.site.new(dict(doctype='Leave Allocation', employee='EMP-1', leave_policy_assignment='LPA-1'))
        self.assertEqual(self.refused(self.w.assignment_links, doc, 'before_insert'), 'not_allowed')
        self.site.frappe.session.user = 'Administrator'
        self.w.assignment_links(doc, 'before_insert')

    def test_q5_an_assignment_draft_is_changed_only_by_its_owner(self):
        self.settings['leave_allocation_second_approver_days'] = 10
        before = dict(self.assignment())  # by hr@x
        self.as_user('hrm@x', 'HR Manager')
        for key, value in (('leave_policy', 'POL-2'), ('employee', 'EMP-OWN'), ('assignment_based_on', 'Joining Date'),
                           ('leave_period', 'LP-2'), ('effective_from', '2026-07-01'), ('effective_to', '2028-12-31'),
                           ('carry_forward', 1)):
            doc = self.site.new(dict(before, **{key: value}))
            doc.get_doc_before_save = lambda: before
            self.assertEqual(self.refused(self.w.assignment_draft, doc), 'not_allowed', key)
        doc = self.site.new(dict(before, docstatus=1))  # submitted as it is
        doc.get_doc_before_save = lambda: before
        self.w.assignment_draft(doc)
        self.as_user('hr@x', 'HR Manager')  # its owner
        doc = self.site.new(dict(before, effective_to='2027-06-30'))
        doc.get_doc_before_save = lambda: before
        self.w.assignment_draft(doc)

    def test_q5_the_leave_control_panel_names_its_path(self):
        self.settings['leave_allocation_second_approver_days'] = 15
        self.site.frappe.form_dict = {'docs': '{"doctype": "Leave Control Panel"}', 'method': 'allocate_leave'}
        with self.assertRaises(Refused) as refused:
            self.w.assignment_rule(self.assignment())
        self.assertIn('Create this assignment by hand and save it; another HR manager submits it.', str(refused.exception))

    def test_q5_editing_a_leave_period_changes_nothing(self):
        # Sixth Opus recheck of #383, 3: the window cannot be edited; Leave Periods and Fiscal Years play no part.
        self.settings['leave_allocation_second_approver_days'] = 30
        self.site.put(doctype='DocType', name='Leave Period')
        self.site.put(doctype='Leave Period', name='LP-1', is_active=1, from_date='2027-01-01', to_date='2027-12-31')
        self.submit(self.allocation('LAL-JAN', 30, period=('2027-01-01', '2027-01-31')), 30.0)
        before = self.w.counted('EMP-1', '2027-02-15', '2027-02-15')
        self.site.docs[('Leave Period', 'LP-1')].update(from_date='2027-02-01', to_date='2027-02-28', is_active=0)
        self.site.put(doctype='Leave Period', name='LP-2', is_active=1, from_date='2027-02-10', to_date='2027-02-20')
        self.assertEqual((before, self.w.counted('EMP-1', '2027-02-15', '2027-02-15')), (30.0, 30.0))
        feb = self.allocation('LAL-FEB', 5, period=('2027-02-15', '2027-02-15'))
        self.assertEqual(self.refused(self.w.second_approver_only, feb), 'raised_by_you')

    def test_q5_an_assignment_counts_what_it_carries_forward(self):
        # Sixth Opus recheck of #383, 4: projected = the annual amounts plus the days Frappe HR would carry forward.
        self.settings['leave_allocation_second_approver_days'] = 20
        self.site.put(doctype='Leave Type', name='Casual Leave', is_carry_forward=1)
        self.site.put(doctype='Leave Type', name='Sick Leave', is_carry_forward=0)
        lpa = self.assignment()  # 12 + 6
        self.site.docs[('Leave Policy Detail', 'LPA-1-D1')]['leave_type'] = 'Casual Leave'
        self.site.docs[('Leave Policy Detail', 'LPA-1-D2')]['leave_type'] = 'Sick Leave'
        asked = []
        self.w._carried = lambda employee, leave_type, day: asked.append((employee, leave_type, day)) or 4.0
        self.w.assignment_rule(lpa)  # no carry-forward on the assignment: 18
        lpa['carry_forward'] = 1
        self.assertEqual(self.refused(self.w.assignment_rule, lpa), 'raised_by_you')  # 18 + 4 carried: 22
        self.assertEqual(asked, [('EMP-1', 'Casual Leave', '2027-01-01')])  # only the kind that carries forward

    def test_q5_an_amended_assignment_allocation_names_the_way_out(self):
        self.settings['leave_allocation_second_approver_days'] = 10
        doc = self.site.new(dict(doctype='Leave Allocation', employee='EMP-1', leave_policy_assignment='LPA-1',
                                 leave_policy='POL-1', amended_from='LAL-OLD'))
        with self.assertRaises(Refused) as refused:
            self.w.assignment_links(doc, 'before_insert')
        self.assertIn('This allocation came from a leave policy assignment. Cancel the assignment and make a new one.',
                      str(refused.exception))

    def test_q5_the_owner_of_a_draft_is_never_rewritten(self):
        # Q6 review on #383: Frappe 16's update writes `owner` unrecorded; while the rule is on, a draft's is kept.
        self.settings['leave_allocation_second_approver_days'] = 10
        for hook, before in ((self.w.keep_second_mark, dict(self.allocation('LAL-O', 5))),
                             (self.w.assignment_draft, dict(self.assignment('LPA-O')))):
            doc = self.site.new(dict(before, owner='boss@x'))  # the maker hands it to someone else
            doc.get_doc_before_save = lambda before=before: before
            self.site.frappe.local.response = {}
            with self.assertRaises(Refused) as refused:
                hook(doc)
            self.assertEqual((str(refused.exception), self.site.frappe.local.response['code']),
                             ('Who made this draft cannot be changed.', 'not_allowed'), hook.__name__)
            self.site.frappe.session.user = 'Administrator'  # setup work: as Frappe allows
            hook(doc)
            self.as_user('hr@x', 'HR Manager')
        # Also while the setting is 0: the rule cannot be sidestepped before someone turns it on.
        self.settings['leave_allocation_second_approver_days'] = 0
        for hook, before in ((self.w.keep_second_mark, dict(self.allocation('LAL-O0', 5))),
                             (self.w.assignment_draft, dict(self.assignment('LPA-O0')))):
            doc = self.site.new(dict(before, owner='boss@x'))
            doc.get_doc_before_save = lambda before=before: before
            self.assertEqual(self.refused(hook, doc), 'not_allowed', hook.__name__)
            same = self.site.new(dict(before, description='A note'))  # any other change: as Frappe allows
            same.get_doc_before_save = lambda before=before: before
            hook(same)

    def test_q5_anyone_who_had_a_hand_in_the_draft_cannot_approve_it(self):
        # Q6 review on #383: every user with a Version row, the stored modified_by, and our Activity Log's maker.
        name, modified = self.held()  # made by hr@x on the phone: our "leave given" line names hr@x
        self.as_user('hrm@x', 'HR Manager')
        self.site.put(doctype='Version', name='VER-1', ref_doctype='Leave Allocation', docname=name, owner='hrm@x')
        self.site.frappe.local.response = {}
        with self.assertRaises(Refused) as refused:  # changed it only: in its own words, the same code
            self.w.allocation_decide(name, 'approve', modified, 'Checked it')
        self.assertEqual((str(refused.exception), self.site.frappe.local.response['code']),
                         ('You changed this draft, so another HR manager approves it.', 'raised_by_you'))
        del self.site.docs[('Version', 'VER-1')]
        self.site.docs[('Leave Allocation', name)]['modified_by'] = 'hrm@x'  # saved it last (a description, say)
        self.assertEqual(self.refused(self.w.allocation_decide, name, 'approve', modified, 'Checked it'), 'raised_by_you')
        # The owner rewritten in the database (to hrm@x) and modified_by a third user: only the Activity Log line still
        # names hr@x, so hr@x never approves, and in the maker's own words.
        self.site.docs[('Leave Allocation', name)].update(owner='hrm@x', modified_by='boss@x')
        self.as_user('hr@x', 'HR Manager')
        self.site.frappe.local.response = {}
        with self.assertRaises(Refused) as refused:
            self.w.allocation_decide(name, 'approve', modified, 'Checked it')
        self.assertEqual((str(refused.exception), self.site.frappe.local.response['code']),
                         (str(self.w.MAKER_APPROVES), 'raised_by_you'))
        self.assertEqual(self.w.makers(self.site.get_doc('Leave Allocation', name)), {'hr@x', 'hrm@x', 'boss@x'})
        # The two-person path: someone who had no hand in it approves.
        self.site.docs[('Leave Allocation', name)].update(owner='hr@x', modified_by='hr@x')
        self.as_user('hrn@x', 'HR Manager')
        self.assertEqual(self.w.allocation_decide(name, 'approve', modified, 'Checked it')['decision'], 'approve')

    def test_q5_the_mark_is_never_taken_off_and_an_amendment_keeps_it(self):
        name, _ = self.held()
        doc = self.site.get_doc('Leave Allocation', name)
        before = dict(doc)
        doc[self.w.WAITS] = 0
        doc.get_doc_before_save = lambda: before
        self.assertEqual(self.refused(self.w.keep_second_mark, doc), 'not_allowed')
        # Cancel and amend: the amendment is marked too (and the field is copied, no_copy off).
        amended = self.site.new(dict(doctype='Leave Allocation', amended_from=name, employee='EMP-1'))
        self.w.carry_second_mark(amended)
        self.assertEqual(amended[self.w.WAITS], 1)
        plain = self.site.new(dict(doctype='Leave Allocation', employee='EMP-1'))
        self.w.carry_second_mark(plain)
        self.assertNotIn(self.w.WAITS, plain)

    def test_q5_the_hooks_are_registered(self):
        hooks = (HR / 'hooks.py').read_text(encoding='utf-8')
        found = {}
        exec(compile(hooks, 'hooks.py', 'exec'), found)
        for doctype, event, name in (('Leave Allocation', 'before_insert', 'carry_second_mark'),
                                     ('Leave Allocation', 'before_insert', 'assignment_links'),
                                     ('Leave Allocation', 'validate', 'keep_second_mark'),
                                     ('Leave Allocation', 'validate', 'assignment_links'),
                                     ('Leave Policy Assignment', 'validate', 'assignment_draft'),
                                     ('Leave Allocation', 'before_submit', 'second_approver_only'),
                                     ('Leave Allocation', 'on_submit', 'submitted'),
                                     ('Leave Policy Assignment', 'before_submit', 'assignment_rule'),
                                     ('Leave Policy Assignment', 'on_submit', 'assignment_done'),
                                     ('Compensatory Leave Request', 'before_submit', 'comp_off_starts'),
                                     ('Compensatory Leave Request', 'on_submit', 'comp_off_done'),
                                     ('Leave Ledger Entry', 'before_insert', 'ledger_rule'),
                                     ('Leave Ledger Entry', 'after_insert', 'refresh_pending'),
                                     # #391: a listed trusted account is neither renamed nor deleted (review S3)
                                     ('User', 'before_rename', 'trusted_rename'),
                                     ('User', 'on_trash', 'trusted_rename')):
            handlers = found['doc_events'][doctype][event]
            self.assertIn(f'erpnext_drive_integrations.custom_hr.hr_writes.{name}', [handlers] if isinstance(handlers, str) else handlers)
        self.assertNotIn('manual_addition', (ROOT / 'erpnext_drive_integrations/notifications/entry_points.py').read_text(encoding='utf-8'))
        self.assertIn('hr_writes.install()', (HR / 'setup.py').read_text(encoding='utf-8'))
        [field, _] = self.w.ALLOCATION_FIELDS
        self.assertEqual((field['fieldname'], field['read_only'], field.get('no_copy', 0)), (self.w.WAITS, 1, 0))

    def test_contact_notice_skips_setup_and_never_stops_the_save(self):
        self.site.frappe.session = types.SimpleNamespace(user='hr@x')
        changed = lambda: self.employee({'personal_email': 'old@home.in'}, personal_email='new@home.in')  # noqa: E731
        for flag in ('in_install', 'in_migrate', 'in_patch'):
            self.site.frappe.flags = types.SimpleNamespace(get=lambda key, flag=flag: key == flag)
            self.w.tell_contact_changed(changed())
        self.assertEqual(self.site.mails, [])
        self.site.frappe.flags = types.SimpleNamespace(get=lambda key: False)
        self.w.tell_contact_changed(changed())
        self.assertIs(self.site.mails[-1]['delayed'], True)
        errors = []
        self.site.frappe.log_error = lambda **kw: errors.append(kw)
        self.site.frappe.sendmail = lambda **mail: (_ for _ in ()).throw(OSError('no mail queue'))
        self.w.tell_contact_changed(changed())  # no exception: the save goes on
        self.assertEqual(errors[0]['title'], 'hr-phone: contact change notice not queued')
        self.site.frappe.QueryDeadlockError = type('QueryDeadlockError', (Exception,), {})
        self.site.frappe.sendmail = lambda **mail: (_ for _ in ()).throw(self.site.frappe.QueryDeadlockError())
        with self.assertRaises(self.site.frappe.QueryDeadlockError):   # the save was undone: it does not go on
            self.w.tell_contact_changed(changed())
        self.assertEqual(len(errors), 1)

    def test_a_mail_of_an_unlinked_sign_in_is_refused_with_its_own_sentence(self):
        self.site.put(doctype='User', name='other@co.in', email='other@co.in')
        with self.assertRaises(Refused) as refused:
            self.w.contact_save('EMP-1', '2026-12-10 10:00:00', '{"personal_email": "other@co.in"}', 'New mail')
        self.assertEqual(self.site.frappe.local.response['code'], 'mail_taken')
        self.assertIn('link that sign-in to the employee first', str(refused.exception))


if __name__ == '__main__':
    unittest.main()
