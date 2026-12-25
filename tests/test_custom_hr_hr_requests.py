"""HR's requests for other people from the key phone (Q6 on #383; custom_hr/hr_requests.py).

The rules without Frappe: the fields of a Compensatory Leave Request, an Attendance Request and a Shift Assignment, the
reason, what cancelling does, when two requests share a day. Then the calls' shape (each write a signed decision
guarded first, POST, once per request ID, the hooks, the contract) and the calls as they run over a small fake Frappe,
one test per rule: HR only, never one's own record (under any account) nor an owner's, the maker never decides, no
duplicate, payroll done, field workers, work from home only on approved days, the `modified` check. The live part
(Frappe HR's own permissions and rules) runs on the test site.
"""
import ast
import importlib.util
import json
import sys
import types
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
HR = ROOT / 'erpnext_drive_integrations' / 'custom_hr'
sys.path.insert(0, str(ROOT))

sys.modules.setdefault('frappe', types.ModuleType('frappe'))
_spec = importlib.util.spec_from_file_location('hr_requests_rules', HR / 'hr_requests.py')
r = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(r)

COMP, ATT, SHIFT = r.COMP_OFF, r.ATTENDANCE_REQUEST, r.SHIFT
TODAY = '2026-12-14'


def code(fn, *args):
    try:
        fn(*args)
    except r.Invalid as error:
        return error.code
    raise AssertionError('not refused')


class Fields(unittest.TestCase):
    def test_comp_off_takes_the_kind_the_worked_days_and_a_half_day_within(self):
        got = r.fields_of(COMP, dict(leave_type=' Comp Off ', work_from_date='2026-12-06', work_end_date='2026-12-07',
                                     employee='X', docstatus=1), TODAY)
        self.assertEqual(got, dict(leave_type='Comp Off', work_from_date='2026-12-06', work_end_date='2026-12-07',
                                   half_day=0))
        one = dict(leave_type='Comp Off', work_from_date='2026-12-06', work_end_date='2026-12-06', half_day=1)
        self.assertEqual(r.fields_of(COMP, one, TODAY)['half_day_date'], '2026-12-06')
        self.assertEqual(code(r.fields_of, COMP, dict(one, leave_type=''), TODAY), 'leave_type_needed')
        self.assertEqual(code(r.fields_of, COMP, dict(one, work_end_date='2026-12-15'), TODAY), 'day_invalid')
        self.assertEqual(code(r.fields_of, COMP, dict(one, work_end_date='2026-12-05'), TODAY), 'dates_invalid')
        self.assertEqual(code(r.fields_of, COMP, dict(one, work_end_date='2026-12-08'), TODAY), 'dates_invalid')
        self.assertEqual(code(r.fields_of, COMP, dict(one, work_from_date=None), TODAY), 'dates_needed')

    def test_an_attendance_request_is_on_duty_or_work_from_home_never_in_the_future(self):
        sent = dict(kind='On Duty', from_date='2026-12-10', to_date='2026-12-11', include_holidays=1, shift='Night')
        self.assertEqual(r.fields_of(ATT, sent, TODAY), dict(reason='On Duty', from_date='2026-12-10',
                                                              to_date='2026-12-11', include_holidays=0, half_day=0))
        self.assertEqual(r.fields_of(ATT, dict(sent, kind='Work From Home'), TODAY)['reason'], 'Work From Home')
        self.assertEqual(code(r.fields_of, ATT, dict(sent, kind='Holiday'), TODAY), 'kind_unknown')
        self.assertEqual(code(r.fields_of, ATT, dict(sent, to_date='2026-12-15'), TODAY), 'day_invalid')
        self.assertEqual(code(r.fields_of, ATT, dict(sent, half_day=1), TODAY), 'dates_invalid')

    def test_a_shift_takes_its_type_a_start_and_an_optional_end(self):
        got = r.fields_of(SHIFT, dict(shift_type='Night', start_date='2027-01-01'), TODAY)
        self.assertEqual(got, dict(shift_type='Night', start_date='2027-01-01', end_date=None, status='Active'))
        self.assertEqual(code(r.fields_of, SHIFT, dict(start_date='2027-01-01'), TODAY), 'shift_type_needed')
        self.assertEqual(code(r.fields_of, SHIFT, dict(shift_type='Night', start_date='2027-01-02',
                                                       end_date='2027-01-01'), TODAY), 'dates_invalid')
        self.assertEqual(code(r.fields_of, SHIFT, dict(shift_type=5, start_date='2027-01-01'), TODAY), 'hr_invalid')

    def test_another_kind_or_no_dict_is_refused(self):
        self.assertEqual(code(r.fields_of, 'Salary Slip', {}, TODAY), 'kind_unknown')
        self.assertEqual(code(r.fields_of, COMP, ['x'], TODAY), 'hr_invalid')
        self.assertEqual(code(r.fields_of, ATT, dict(kind='On Duty', from_date='12/10/2026', to_date='2026-12-11'),
                              TODAY), 'hr_invalid')


class Rules(unittest.TestCase):
    def test_the_reason_is_five_to_a_thousand_characters(self):
        self.assertEqual(r.reason_of('  worked Sunday  '), 'worked Sunday')
        self.assertEqual(code(r.reason_of, 'abc'), 'reason_needed')
        self.assertEqual(code(r.reason_of, None), 'reason_needed')
        self.assertEqual(code(r.reason_of, 'x' * 1001), 'reason_too_long')
        self.assertEqual(code(r.reason_of, 12345), 'hr_invalid')

    def test_what_cancelling_does(self):
        self.assertEqual([r.step(s) for s in (0, 1, 2)], ['withdraw', 'cancel', 'already'])

    def test_two_spans_overlap_when_they_share_a_day_and_an_open_shift_runs_on(self):
        self.assertTrue(r.overlaps(('2026-12-01', '2026-12-05'), ('2026-12-05', '2026-12-09')))
        self.assertFalse(r.overlaps(('2026-12-01', '2026-12-04'), ('2026-12-05', '2026-12-09')))
        self.assertEqual(r.span(SHIFT, {'start_date': '2027-01-01', 'end_date': None}), ('2027-01-01', r.OPEN_END))
        self.assertEqual(r.span(ATT, {'from_date': '2026-12-01', 'to_date': None}), ('2026-12-01', '2026-12-01'))


class Shape(unittest.TestCase):
    WRITES = ('make', 'decide', 'cancel')
    CALLS = ('hr_request_make', 'hr_request_decide', 'hr_request_cancel')

    def test_every_write_is_a_signed_decision_guarded_first(self):
        tree = ast.parse((HR / 'hr_requests.py').read_text(encoding='utf-8'))
        found = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
        for name in self.WRITES:
            body = [ast.unparse(s) for s in found[name].body]
            self.assertTrue(body[2].startswith('presence.decides('), name)
            if name == 'make':  # P311: make names its request's type for the hours, then the guard
                self.assertEqual(body[3], 'presence.window_document(doctype)', name)
                self.assertEqual(body[4], "presence.guard('approve')", name)
            else:
                self.assertEqual(body[3], "presence.guard('approve')", name)
            self.assertLess(body.index("presence.guard('approve')"),
                            next(i for i, s in enumerate(body) if 'require_hr' in s or 'require_user' in s), name)

    def test_no_business_document_skips_permissions(self):
        source = (HR / 'hr_requests.py').read_text(encoding='utf-8')
        # None here: the Activity Log line is written by #383's `hr_writes.log` (the one place that skips permissions).
        self.assertEqual(source.count('ignore_permissions=True'), 0)
        self.assertNotIn("'doctype': 'Activity Log'", source.replace("'doctype': 'Activity Log'}", '').split('def made_by')[0])
        self.assertRegex(source, r'\blog,')

    def test_writes_with_post_once_per_request_id(self):
        source = (HR / 'api.py').read_text(encoding='utf-8')
        for name in self.CALLS:
            self.assertIn(f"@frappe.whitelist(methods=['POST'])\ndef {name}(", source)
            self.assertIn(f"request_log.once('{name}', request_id,", source)

    def test_the_desk_hooks_are_registered(self):
        hooks = (HR / 'hooks.py').read_text(encoding='utf-8')
        h = 'erpnext_drive_integrations.custom_hr.hr_requests.'
        line = {d: next(x for x in hooks.splitlines() if x.strip().startswith(f'"{d}":')) for d in (COMP, ATT, SHIFT)}
        w = 'erpnext_drive_integrations.custom_hr.hr_writes.'
        self.assertIn(f'"before_submit": ["{h}maker_never_submits", "{h}submit_rules"]', line[ATT])
        # #383's own comp-off hooks stay with ours: its starts-after check and its leave given on submit.
        self.assertIn(f'"before_submit": ["{h}maker_never_submits", "{h}submit_rules", "{w}comp_off_starts"]', line[COMP])
        self.assertIn(f'"on_submit": "{w}comp_off_done"', line[COMP])
        for doctype in (COMP, ATT):
            self.assertRegex(line[doctype], rf'"validate": (\[[^\]]*)?"{h}owner_only_edits"')
        self.assertIn(f'"before_submit": "{h}maker_never_submits"', line[SHIFT])
        for doctype in (COMP, ATT):  # #391 (a): the approver rule on the Desk's Discard too
            self.assertIn(f'"before_discard": "{h}decider_only_discards"', line[doctype])
            self.assertIn(f'"on_discard": "{h}logged_discard"', line[doctype])
            self.assertIn(f'"on_trash": "{h}never_deleted"', line[doctype])
        self.assertNotIn('before_discard', line[SHIFT])
        self.assertIn(f'"validate": ["{h}owner_only_edits", "{h}mark_kept"]', line[SHIFT])
        for doctype in (COMP, ATT, SHIFT):  # owner's agent's review of c15f519b, 2 and 3
            self.assertRegex(line[doctype], rf'"validate": \[[^\]]*"{h}mark_kept"')
        for doctype in (COMP, ATT):  # owner, 17 December 2026: no maker without an employee record, at the insert
            self.assertIn(f'"before_insert": "{h}maker_has_employee"', line[doctype])
            self.assertNotRegex(line[doctype], rf'"validate": \[[^\]]*maker_has_employee')
        self.assertNotIn('maker_has_employee', line[SHIFT])
        for doctype in (COMP, ATT):
            self.assertRegex(line[doctype], rf'"before_cancel": \[?"{h}decider_only_cancels"')
        self.assertNotIn('before_cancel', line[SHIFT])
        self.assertIn(f'"before_validate": "{h}shift_sent"', line[ATT])  # before HRMS fills an empty shift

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


class Missing(Refused):
    http_status_code = 404


def _match(row, filters):
    for key, want in filters.items():
        have = row.get(key)
        if isinstance(want, list):
            op, value = want
            if op == 'like':
                text, part = str(have or ''), value.strip('%')
                if not (part in text if value.startswith('%') else text.startswith(value.rstrip('%'))):
                    return False
                continue
            if op == 'is':
                if bool(have) != (value == 'set'):
                    return False
                continue
            if op == 'in':
                if have not in value:
                    return False
                continue
            if isinstance(value, int):  # a department's lft / rgt
                have, value = (have, value) if have is not None else (None, value)
            else:
                have = None if have is None else str(have)
            ok = {'<': lambda: have is not None and have < value, '<=': lambda: have is not None and have <= value,
                  '>=': lambda: have is not None and have >= value}[op]()
            if not ok:
                return False
        elif have != want:
            return False
    return True


class Site:
    """One fake site's documents and the Frappe calls hr_requests makes on them."""

    def __init__(self, test):
        self.docs, self.logs, self.count, self.locks = {}, [], 0, []
        self.refuse = None  # a Frappe HR rule refusing the save
        frappe = types.ModuleType('frappe')
        frappe.ValidationError, frappe.PermissionError, frappe.TimestampMismatchError = Refused, Denied, Changed
        frappe.DocumentLockedError, frappe.DoesNotExistError = Locked, Missing
        frappe.local = types.SimpleNamespace(response={})
        frappe.parse_json = json.loads
        frappe.clear_messages = lambda: None
        frappe.utils = types.SimpleNamespace(nowdate=lambda: TODAY)
        self.single = {}
        self.defaults = {}
        frappe.db = types.SimpleNamespace(get_value=self.get_value, exists=self.exists, set_value=self.set_value, sql=self.sql,
                                          get_default=lambda key: self.defaults.get(key),
                                          get_single_value=lambda doctype, field: self.single.get((doctype, field)))
        frappe.conf = {'custom_hr_owners': [{'user': 'owner@x'}]}
        def get_all(doctype, filters=None, fields=None, pluck=None, order_by=None):
            rows = [row.get(pluck) if pluck else {f: row.get(f) for f in fields} for row in self.rows(doctype)
                    if _match(row, filters or {})]
            return rows[::-1] if order_by and 'desc' in order_by else rows  # rows are kept in the order made
        frappe.get_all = get_all
        self.readable = None  # None: HR may read every Employee
        frappe.has_permission = lambda doctype, ptype, doc=None, user=None: (
            self.readable is None or doc in self.readable) if self.find(doctype, doc) else (_ for _ in ()).throw(Missing(doc))
        self.before_submit, self.before_discard, self.on_discard, self.locked = [], [], [], False
        self.before_cancel, self.before_insert, self.validate = [], [], []
        frappe.flags = types.SimpleNamespace(get=lambda key: test.flags.get(key))
        frappe.session = types.SimpleNamespace(user='hr@x')
        frappe.get_doc = self.get_doc
        self.marked = True  # the phone-made mark is on (migrated)
        self.untracked = set()  # doctypes whose change history is switched off
        frappe.get_meta = lambda doctype: types.SimpleNamespace(has_field=lambda field: self.marked,
                                                                track_changes=int(doctype not in self.untracked))
        self.frappe = frappe

    def put(self, **values):
        values.setdefault('docstatus', 0)
        values.setdefault('modified', '2026-12-10 10:00:00')
        self.docs[(values['doctype'], values['name'])] = dict(values)

    def rows(self, doctype):
        return [d for (t, _), d in self.docs.items() if t == doctype]

    def find(self, doctype, which):
        if isinstance(which, dict):
            return next((row for row in self.rows(doctype) if _match(row, which)), None)
        return self.docs.get((doctype, which))

    def exists(self, doctype, which=None):
        row = self.find(doctype, which)
        return row and row['name']

    def get_value(self, doctype, which, fields='name', as_dict=False):
        row = self.find(doctype, which)
        if not row:
            return None
        return {f: row.get(f) for f in fields} if isinstance(fields, list) else row.get(fields)

    def sql(self, query, values=(), as_dict=False):
        """hr_writes._locked's share-mode read of the salary slips (hr_writes.not_paid)."""
        assert '`tabSalary Slip`' in query and query.endswith('LOCK IN SHARE MODE'), query
        employee, docstatus, last, first = values
        return [{'name': r['name']} for r in self.rows('Salary Slip') if (r['employee'], r['docstatus']) == (employee, docstatus)
                and r['start_date'] <= last and r['end_date'] >= first]

    def set_value(self, doctype, name, field, value, update_modified=True):
        self.docs[(doctype, name)][field] = value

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
                    site.put(name=f'LOG-{len(site.logs)}', **dict(self))
                    return
                if site.refuse:
                    raise Refused(site.refuse)
                self.creation = '2026-12-14 09:00:00'  # Frappe sets it before before_insert and validate
                for hook in site.before_insert + site.validate:
                    hook(self)
                site.count += 1
                self.name = f'NEW-{site.count}'
                self.docstatus, self.modified = 0, '2026-12-14 09:00:00'
                self.owner = site.frappe.session.user
                site.docs[(self.doctype, self.name)] = dict(self)

            def stored(self, **values):
                if site.refuse:
                    raise Refused(site.refuse)
                self.update(values, modified='2026-12-14 09:30:00')
                site.docs[(self.doctype, self.name)] = dict(self)

            def submit(self):
                if site.locked:
                    raise Locked('Document locked')
                for hook in site.before_submit:
                    hook(self)
                self.moved(1)

            def cancel(self):
                for hook in site.before_cancel:
                    hook(self)
                self.moved(2)

            def moved(self, docstatus):
                """What Frappe's submit and cancel do: save as the one acting (`modified_by`) and, the doctype
                tracking changes, write a Version row with the docstatus change."""
                before = self.docstatus or 0
                self.stored(docstatus=docstatus, modified_by=site.frappe.session.user)
                site.put(doctype='Version', name=f'VER-{len(site.rows("Version")) + 1}', ref_doctype=self.doctype,
                         docname=self.name, owner=site.frappe.session.user,
                         data=json.dumps({'changed': [['docstatus', before, docstatus]]}))

            def delete(self):
                raise AssertionError('a request is never deleted: rejected and withdrawn ones are kept')

            def discard(self):
                for hook in site.before_discard:
                    hook(self)
                self.stored(docstatus=2)
                for hook in site.on_discard:
                    hook(self)

            def add_comment(self, comment_type, text):
                site.put(doctype='Comment', name=f'COM-{len(site.rows("Comment")) + 1}', comment_type=comment_type,
                         reference_doctype=self.doctype, reference_name=self.name, content=text,
                         owner=site.frappe.session.user)

            def reload(self):
                dict.update(self, site.docs[(self.doctype, self.name)])

        return Doc(values)


class Calls(unittest.TestCase):
    """make, decide and cancel as they run; hr@x and hr2@x are HR, worker@x is EMP-1."""

    COMP_JSON = json.dumps(dict(leave_type='Comp Off', work_from_date='2026-12-06', work_end_date='2026-12-06'))
    ATT_JSON = json.dumps(dict(kind='On Duty', from_date='2026-12-10', to_date='2026-12-11'))
    SHIFT_JSON = json.dumps(dict(shift_type='Night', start_date='2027-01-01'))

    def setUp(self):
        self.flags = {}
        self.offline = None  # Q8: when the phone says a write was made, if it was sent late
        self.site = site = Site(self)
        site.put(doctype='Employee', name='EMP-1', company='Co', status='Active', user_id='worker@x')
        site.put(doctype='Employee', name='EMP-HR', company='Co', status='Active', user_id='hr@x')
        site.put(doctype='Employee', name='EMP-HR-MAIL', company='Co', status='Active', personal_email='hr@x')
        site.put(doctype='Employee', name='EMP-HR-PHONE', company='Co', status='Active', cell_number='9000000009')
        site.put(doctype='Employee', name='EMP-HR2', company='Co', status='Active', user_id='hr2@x')
        site.put(doctype='Employee', name='EMP-HR-ALT', company='Co', status='Active', user_id='hr-alt@x',
                 personal_email='hr@x')
        site.put(doctype='Employee', name='EMP-OWN', company='Co', status='Active', user_id='owner@x')
        for user in ('hr3@x', 'boss@x', 'pm@x', 'lead@x'):  # every decider has an Employee record (no_employee)
            site.put(doctype='Employee', name=f'EMP-{user}', company='Co', status='Active', user_id=user)
        for row in site.rows('Employee'):  # every fixture link was stamped by the Administrator (hr_writes.stamp_link)
            if row.get('user_id'):
                row.update(custom_user_link_stamp=row['user_id'], custom_user_link_by='Administrator')
        self.me = ['hr@x']
        self.decided, self.wfh = [], set()
        self.hr = ['hr@x', 'hr2@x', 'hr3@x', 'hr-alt@x', 'boss@x']
        self.on_record = {}  # (employee, Frappe HR's approver field): the approvers on record (#391, option (a))
        self.shaped = {}  # (employee, approver field): who shaped who approves (work_from_home.who_shaped)
        self.history = True  # Employee, User and Department keep their version history (work_from_home.history_on)
        self.roles = {'boss@x': ['HR Manager']}
        self.app = {}  # the other settings (presence.setting), e.g. hr_link_stamp_since
        self.trusted = []  # the owner's hr_link_trusted_users (named accounts; empty by default: the Administrator only)
        site.frappe.get_roles = lambda user: self.roles.get(user, ['HR User'])

        def stop(message, code='refused', exc=None):
            site.frappe.local.response['code'] = code
            raise (exc or Refused)(message)

        def same_human(user, employee):
            row = site.find('Employee', employee) or {}
            return (row.get('user_id') == user or user in (row.get('personal_email'),)
                    or (user == 'hr@x' and row.get('cell_number') == '9000000009'))

        def lock_employee(employee):
            site.locks.append(employee)

        presence = types.SimpleNamespace(
            guard=lambda action: self.decided.append(action),
            decides=lambda doctype, name, field=None, protective=False: self.decided.append((doctype, name, protective)),
            window_document=lambda doctype: None,  # P311: the hours only (tests/test_presence_gates.py)
            same_value=lambda sent, current, moment=False: sent is not None and str(sent) == str(current),
            made_offline_at=lambda: self.offline, setting=lambda key: list(self.trusted) if key == 'hr_link_trusted_users' else self.app.get(key))
        modules = {
            'frappe': site.frappe,
            'erpnext_drive_integrations': types.ModuleType('erpnext_drive_integrations'),
            'erpnext_drive_integrations.custom_hr': types.SimpleNamespace(
                app_settings=types.SimpleNamespace(EVERYONE_ROLES=frozenset({'All', 'Guest', 'Desk User', 'Employee'})),
                presence=presence, service=types.SimpleNamespace(stop=stop, lock_employee=lock_employee),
                request_log=types.SimpleNamespace(in_progress=lambda: stop('Still being carried out.', 'in_progress')),
                work_from_home=types.SimpleNamespace(
                    same_human=same_human, field_set_by=lambda e, field, creator=False: (
                        # who set the user link: the Administrator unless a test says otherwise
                        (site.find('Employee', e) or {}).get('linked_by', 'Administrator') if site.find('Employee', e)
                        else None), history_on=lambda: self.history, approved_day=lambda e, d: 'LA-WFH' if (e, d) in self.wfh else None,
                    approvers_on_record=lambda e, field='leave_approver', table='leave_approvers': list(
                        self.on_record.get((e, field), [])),
                    who_shaped=lambda e, field='leave_approver', table='leave_approvers': set(
                        self.shaped.get((e, field), ())))),
            'erpnext_drive_integrations.custom_hr.access': types.SimpleNamespace(
                is_hr=lambda user: user in self.hr, hr_people=lambda: list(self.hr),
                is_manager=lambda user: user == 'Administrator' or 'System Manager' in site.frappe.get_roles(user), require_user=lambda: self.me[0],
                OWNERS_KEY='custom_hr_owners', ADMIN_ROLE='System Manager', HR_ROLES=frozenset({'HR Manager', 'HR User'}),
                holds_role=lambda user, role: user != 'Administrator' and role in site.frappe.get_roles(user)),
            # P398: who the owner is (ownership.py) is tested in test_owner_and_administrators.py; here only its answer.
            'erpnext_drive_integrations.custom_hr.ownership': types.SimpleNamespace(
                users=lambda: [e['user'] for e in site.frappe.conf['custom_hr_owners'] if isinstance(e, dict)]),
        }
        modules['erpnext_drive_integrations.custom_hr'].ownership = modules['erpnext_drive_integrations.custom_hr.ownership']
        patch = mock.patch.dict(sys.modules, modules)
        patch.start()
        self.addCleanup(patch.stop)
        # #383's helpers are the real module (hr_requests uses them), over the same fake Frappe.
        writes_spec = importlib.util.spec_from_file_location('erpnext_drive_integrations.custom_hr.hr_writes', HR / 'hr_writes.py')
        writes = importlib.util.module_from_spec(writes_spec)
        sys.modules['erpnext_drive_integrations.custom_hr.hr_writes'] = writes
        modules['erpnext_drive_integrations.custom_hr'].hr_writes = writes
        writes_spec.loader.exec_module(writes)
        spec = importlib.util.spec_from_file_location('hr_requests_site', HR / 'hr_requests.py')
        self.r = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.r)
        site.before_submit = [self.r.maker_never_submits, self.r.submit_rules]  # as hooks.py registers them
        site.before_discard = [self.r.decider_only_discards]
        site.before_cancel = [self.r.decider_only_cancels]
        site.before_insert = [self.r.maker_has_employee]
        site.validate = [self.r.mark_kept]
        site.on_discard = [self.r.logged_discard]
        self.department_writers = set()  # who may write Departments: never consulted (HR may write them in ERPNext)
        reads = site.frappe.has_permission
        site.frappe.has_permission = lambda doctype, ptype, doc=None, user=None: (
            user in self.department_writers if doctype == 'Department' else reads(doctype, ptype, doc, user))

    def linked(self, name, user, by='Administrator', **values):
        """An Employee record linked to [user], its link stamped by [by] (as hr_writes.stamp_link writes it)."""
        values.setdefault('status', 'Active')
        self.site.put(doctype='Employee', name=name, company='Co', user_id=user, custom_user_link_stamp=user,
                      custom_user_link_by=by, **values)

    def as_user(self, user):
        setattr(self.site.frappe.local, self.r.TRACED, {})  # a new request
        self.me[0] = user
        self.site.frappe.session.user = user

    def refused(self, fn, *args):
        self.site.frappe.local.response = {}
        with self.assertRaises(Refused):
            fn(*args)
        return self.site.frappe.local.response.get('code')

    def made(self, doctype=COMP, payload=None, employee='EMP-1'):
        return self.r.make(employee, doctype, payload or {COMP: self.COMP_JSON, ATT: self.ATT_JSON, SHIFT: self.SHIFT_JSON}[doctype],
                           'Asked at the office')

    # -- making --

    def test_each_kind_is_made_as_a_draft_for_the_other_employee_and_logged(self):
        for doctype in (COMP, ATT, SHIFT):
            got = self.made(doctype)
            doc = self.site.docs[(doctype, got['name'])]
            self.assertEqual((doc['employee'], doc['company'], doc['docstatus'], doc['owner']), ('EMP-1', 'Co', 0, 'hr@x'))
            self.assertEqual(self.site.logs[-1]['subject'], f'hr-phone: request made {got["name"]}')
            self.assertIn('Asked at the office', self.site.logs[-1]['content'])
        self.assertEqual(self.site.docs[(COMP, 'NEW-1')]['reason'], 'Asked at the office')
        self.assertEqual(self.site.docs[(ATT, 'NEW-2')]['explanation'], 'Asked at the office')
        self.assertEqual(self.decided[:2], [('Employee', 'EMP-1', True), 'approve'])
        self.assertIn('EMP-1', self.site.locks)

    def test_only_hr_makes_decides_or_cancels(self):
        self.as_user('worker2@x')
        self.assertEqual(self.refused(self.made), 'not_allowed')
        self.site.put(doctype=COMP, name='C-1', employee='EMP-1', work_from_date='2026-12-06', owner='hr2@x')
        self.assertEqual(self.refused(self.r.decide, COMP, 'C-1', 'approve', '2026-12-10 10:00:00', 'Checked it'), 'not_allowed')
        self.assertEqual(self.refused(self.r.cancel, COMP, 'C-1', '2026-12-10 10:00:00', 'Not needed'), 'not_allowed')

    def test_another_kind_is_refused(self):
        self.assertEqual(self.refused(self.r.make, 'EMP-1', 'Salary Slip', '{}', 'Asked at the office'), 'kind_unknown')
        self.assertEqual(self.refused(self.r.cancel, 'Salary Slip', 'SS-1', 'x', 'Not needed'), 'kind_unknown')

    def test_own_record_under_any_account_is_refused_both_ways(self):
        self.site.put(doctype=SHIFT, name='S-OWN', employee='EMP-HR', start_date='2027-01-01', owner='hr2@x')
        for employee in ('EMP-HR', 'EMP-HR-MAIL', 'EMP-HR-PHONE'):
            self.assertEqual(self.refused(self.made, COMP, None, employee), 'own_record', employee)
        self.assertEqual(self.refused(self.r.decide, SHIFT, 'S-OWN', 'approve', '2026-12-10 10:00:00', 'Checked it'), 'own_record')
        self.assertEqual(self.refused(self.r.cancel, SHIFT, 'S-OWN', '2026-12-10 10:00:00', 'Not needed'), 'own_record')

    def test_the_owners_record_is_refused_for_every_write(self):
        self.assertEqual(self.refused(self.made, SHIFT, None, 'EMP-OWN'), 'owner_record')
        self.site.put(doctype=SHIFT, name='S-O', employee='EMP-OWN', start_date='2027-01-01', owner='hr2@x')
        self.assertEqual(self.refused(self.r.decide, SHIFT, 'S-O', 'approve', '2026-12-10 10:00:00', 'Checked it'), 'owner_record')
        self.assertEqual(self.refused(self.r.cancel, SHIFT, 'S-O', '2026-12-10 10:00:00', 'Not needed'), 'owner_record')

    def test_no_duplicate_same_employee_and_days(self):
        self.made(COMP)
        self.assertEqual(self.refused(self.made, COMP), 'duplicate')
        self.made(ATT)
        self.assertEqual(self.refused(self.made, ATT, json.dumps(dict(kind='On Duty', from_date='2026-12-11',
                                                                      to_date='2026-12-12'))), 'duplicate')
        self.made(SHIFT)  # open-ended: a later shift shares its days
        self.assertEqual(self.refused(self.made, SHIFT, json.dumps(dict(shift_type='Day', start_date='2027-03-01'))),
                         'duplicate')
        # Another employee, other days, or a cancelled one do not count.
        self.site.put(doctype='Employee', name='EMP-2', company='Co', status='Active', user_id='worker2@x')
        self.assertTrue(self.made(COMP, None, 'EMP-2')['name'])
        self.site.docs[(COMP, 'NEW-1')]['docstatus'] = 2
        self.assertTrue(self.made(COMP)['name'])

    def test_several_shifts_on_one_date_follow_frappe_hrs_own_setting(self):
        later = json.dumps(dict(shift_type='Day', start_date='2027-03-01'))
        first = self.made(SHIFT)['name']  # open-ended
        self.assertEqual(self.refused(self.made, SHIFT, later), 'duplicate')  # setting off (or unset): refused
        self.site.single[('HR Settings', 'allow_multiple_shift_assignments')] = 1
        second = self.made(SHIFT, later)['name']  # on: left to Frappe HR's own rules
        self.as_user('hr2@x')
        self.assertEqual(self.r.decide(SHIFT, second, 'approve', '2026-12-14 09:00:00', 'Checked it')['docstatus'], 1)
        self.site.single[('HR Settings', 'allow_multiple_shift_assignments')] = 0
        self.assertEqual(self.refused(self.r.decide, SHIFT, first, 'approve', '2026-12-14 09:00:00', 'Checked it'), 'duplicate')
        # Other kinds never follow it.
        self.site.single[('HR Settings', 'allow_multiple_shift_assignments')] = 1
        self.as_user('hr@x')
        self.made(COMP)
        self.assertEqual(self.refused(self.made, COMP), 'duplicate')

    def test_payroll_done_is_refused_for_every_write_on_those_days(self):
        self.site.put(doctype=ATT, name='A-1', employee='EMP-1', from_date='2026-12-02', to_date='2026-12-02', owner='hr2@x')
        self.site.put(doctype=ATT, name='A-2', employee='EMP-1', from_date='2026-12-03', to_date='2026-12-03', owner='hr2@x', docstatus=1)
        self.site.put(doctype='Salary Slip', name='SS-0', employee='EMP-1', docstatus=0, start_date='2026-12-01', end_date='2026-12-31')
        self.assertTrue(self.made(ATT)['name'])  # a draft slip does not block
        self.site.docs.pop((ATT, 'NEW-1'))
        self.site.put(doctype='Salary Slip', name='SS-1', employee='EMP-1', docstatus=1, start_date='2026-12-01', end_date='2026-12-31')
        self.assertEqual(self.refused(self.made, ATT), 'payroll_done')
        self.assertEqual(self.refused(self.r.decide, ATT, 'A-1', 'approve', '2026-12-10 10:00:00', 'Checked it'), 'payroll_done')
        self.assertEqual(self.refused(self.r.cancel, ATT, 'A-2', '2026-12-10 10:00:00', 'Not needed'), 'payroll_done')
        self.assertTrue(self.made(SHIFT)['name'])  # a shift from next year is not paid
        # Withdrawing or rejecting a draft changes no paid day.
        self.as_user('hr2@x')
        self.assertFalse(self.r.cancel(ATT, 'A-1', '2026-12-10 10:00:00', 'Not needed')['already'])

    def test_payroll_is_read_after_the_employee_is_locked(self):
        # P24 review: a locking read before the wait would hold the slips while waiting, and miss what came meanwhile.
        self.site.put(doctype=ATT, name='A-1', employee='EMP-1', from_date='2026-12-02', to_date='2026-12-02', owner='hr2@x')
        seen, sql = [], self.site.frappe.db.sql
        self.site.frappe.db.sql = lambda *a, **k: seen.append(list(self.site.locks)) or sql(*a, **k)
        for write in (lambda: self.r.decide(ATT, 'A-1', 'approve', '2026-12-10 10:00:00', 'Checked it'), lambda: self.made(ATT)):
            self.site.locks.clear()
            seen.clear()
            write()
            self.assertEqual(seen[:1], [['EMP-1']])

    def test_a_day_off_for_holiday_work_is_not_refused_after_payroll(self):
        # It adds leave from after the worked days and changes no paid day; Frappe HR needs submitted attendance anyway.
        self.site.put(doctype='Salary Slip', name='SS-1', employee='EMP-1', docstatus=1, start_date='2026-12-01', end_date='2026-12-31')
        name = self.made(COMP)['name']
        self.as_user('hr2@x')
        self.assertEqual(self.r.decide(COMP, name, 'approve', '2026-12-14 09:00:00', 'Worked on Sunday')['docstatus'], 1)
        self.assertEqual(self.r.cancel(COMP, name, '2026-12-14 09:30:00', 'Entered twice')['docstatus'], 2)
        self.assertEqual(self.refused(self.made, ATT), 'payroll_done')  # an attendance request still is

    def test_a_field_worker_gets_no_attendance_request(self):
        self.site.put(doctype='Field Worker Assignment', name='FWA-1', employee='EMP-1')
        self.assertEqual(self.refused(self.made, ATT), 'field_managed')
        self.assertTrue(self.made(SHIFT)['name'])

    def test_work_from_home_only_on_approved_work_from_home_days(self):
        wfh = json.dumps(dict(kind='Work From Home', from_date='2026-12-10', to_date='2026-12-11'))
        self.wfh.add(('EMP-1', '2026-12-10'))
        self.assertEqual(self.refused(self.made, ATT, wfh), 'wfh_not_approved')
        self.wfh.add(('EMP-1', '2026-12-11'))
        self.assertEqual(self.site.docs[(ATT, self.made(ATT, wfh)['name'])]['reason'], 'Work From Home')

    def test_frappe_hrs_refusal_comes_with_its_code_and_sentence(self):
        self.site.refuse = 'No holiday on these days'
        self.assertEqual(self.refused(self.made, COMP), 'refused')
        self.assertEqual(self.site.logs, [])

    # -- deciding --

    def test_the_maker_never_decides_under_any_account(self):
        name = self.made(COMP)['name']
        for user in ('hr@x', 'hr-alt@x'):  # hr-alt@x's employee record carries hr@x's mail
            self.as_user(user)
            for decision in ('approve', 'reject'):
                self.assertEqual(self.refused(self.r.decide, COMP, name, decision, '2026-12-14 09:00:00', 'Checked it'),
                                 'raised_by_you', (user, decision))
        self.assertEqual(self.site.docs[(COMP, name)]['docstatus'], 0)

    # -- who decides (#391, P283, option (a), decided by the owner, 16 December 2026) --

    def test_the_approver_on_record_decides_a_request_hr_made(self):
        self.on_record = {('EMP-1', 'leave_approver'): ['pm@x'], ('EMP-1', 'shift_request_approver'): ['lead@x']}
        comp, att = self.made(COMP)['name'], self.made(ATT)['name']
        self.as_user('pm@x')  # the leave approver, not HR
        self.assertEqual(self.refused(self.r.decide, ATT, att, 'approve', '2026-12-14 09:00:00', 'Checked it'),
                         'not_allowed')  # the shift request approver's; pm@x is no HR: nothing tells
        self.assertEqual(self.r.decide(COMP, comp, 'approve', '2026-12-14 09:00:00', 'Checked it')['docstatus'], 1)
        self.as_user('lead@x')
        self.assertEqual(self.r.decide(ATT, att, 'reject', '2026-12-14 09:00:00', 'Not on duty')['decision'], 'reject')
        self.assertEqual(self.site.docs[(ATT, att)]['docstatus'], 2)

    def test_the_maker_never_decides_even_as_the_approver_on_record(self):
        self.on_record = {('EMP-1', 'leave_approver'): ['hr@x', 'pm@x']}
        name = self.made(COMP)['name']  # hr@x makes it; pm@x is also on record
        for decision in ('approve', 'reject'):
            self.assertEqual(self.refused(self.r.decide, COMP, name, decision, '2026-12-14 09:00:00', 'Checked it'),
                             'raised_by_you')
        self.as_user('pm@x')
        self.assertEqual(self.r.decide(COMP, name, 'approve', '2026-12-14 09:00:00', 'Checked it')['docstatus'], 1)
        self.as_user('hr@x')
        self.on_record = {('EMP-1', 'shift_request_approver'): ['hr-alt@x']}  # hr@x under another account, alone
        self.assertEqual(self.refused(self.made, ATT), 'you_are_their_approver')
        self.assertFalse(self.site.rows(ATT))

    def test_no_approver_on_record_another_hr_person_decides(self):
        comp, att = self.made(COMP)['name'], self.made(ATT)['name']
        self.as_user('worker2@x')  # neither HR nor an approver on record
        self.assertEqual(self.refused(self.r.decide, COMP, comp, 'approve', '2026-12-14 09:00:00', 'Checked it'),
                         'not_allowed')
        self.as_user('hr2@x')
        self.assertEqual(self.r.decide(COMP, comp, 'approve', '2026-12-14 09:00:00', 'Checked it')['docstatus'], 1)
        self.assertEqual(self.r.decide(ATT, att, 'approve', '2026-12-14 09:00:00', 'Checked it')['docstatus'], 1)

    def test_another_hr_person_is_refused_when_an_approver_is_on_record(self):
        self.on_record = {('EMP-1', 'leave_approver'): ['pm@x'], ('EMP-1', 'shift_request_approver'): ['lead@x']}
        comp, att = self.made(COMP)['name'], self.made(ATT)['name']
        for user in ('hr2@x', 'boss@x'):  # an HR User and an HR Manager
            self.as_user(user)
            for doctype, name in ((COMP, comp), (ATT, att)):
                for decision in ('approve', 'reject'):
                    self.assertEqual(self.refused(self.r.decide, doctype, name, decision, '2026-12-14 09:00:00',
                                                  'Checked it'), 'not_their_approver', (user, doctype, decision))
        self.assertEqual((self.site.docs[(COMP, comp)]['docstatus'], self.site.docs[(ATT, att)]['docstatus']), (0, 0))

    def test_a_caller_neither_hr_nor_the_approver_gets_the_same_answer_with_or_without_one(self):
        comp = self.made(COMP)['name']
        self.as_user('worker2@x')
        none = self.refused(self.r.decide, COMP, comp, 'approve', '2026-12-14 09:00:00', 'Checked it')
        self.on_record = {('EMP-1', 'leave_approver'): ['pm@x']}
        some = self.refused(self.r.decide, COMP, comp, 'approve', '2026-12-14 09:00:00', 'Checked it')
        self.assertEqual((none, some), ('not_allowed', 'not_allowed'))

    def test_an_hr_person_who_set_themselves_as_the_approver_is_refused_for_both_fields(self):
        for doctype, field in ((COMP, 'leave_approver'), (ATT, 'shift_request_approver')):
            self.setUp()
            self.site.docs[('Employee', 'EMP-1')][field] = 'hr2@x'
            self.on_record = {('EMP-1', field): ['hr2@x']}
            self.shaped = {('EMP-1', field): {'hr2@x'}}  # hr2@x wrote themselves into the field
            name = self.made(doctype)['name']
            self.as_user('hr2@x')
            for decision in ('approve', 'reject'):
                self.assertEqual(self.refused(self.r.decide, doctype, name, decision, '2026-12-14 09:00:00',
                                              'Checked it'), 'self_appointed_approver', (doctype, decision))
            self.as_user('hr3@x')  # nobody else on record: HR decides, never the one who set themselves
            self.assertEqual(self.r.decide(doctype, name, 'approve', '2026-12-14 09:00:00', 'Checked it')['docstatus'], 1)

    def test_hr_who_cleared_the_approver_field_is_refused(self):
        name = self.made(COMP)['name']
        self.shaped = {('EMP-1', 'leave_approver'): {'hr2@x'}}  # hr2@x emptied it: nobody on record, HR would decide
        self.as_user('hr2@x')
        self.assertEqual(self.refused(self.r.decide, COMP, name, 'approve', '2026-12-14 09:00:00', 'Checked it'),
                         'self_appointed_approver')
        self.as_user('hr3@x')
        self.assertEqual(self.r.decide(COMP, name, 'approve', '2026-12-14 09:00:00', 'Checked it')['docstatus'], 1)

    def test_hr_who_moved_the_person_to_another_department_is_refused(self):
        name = self.made(ATT)['name']
        self.shaped = {('EMP-1', 'shift_request_approver'): {'hr2@x'}}  # moved the person's department
        self.as_user('hr2@x')
        self.assertEqual(self.refused(self.r.decide, ATT, name, 'reject', '2026-12-14 09:00:00', 'Checked it'),
                         'self_appointed_approver')

    def test_every_hr_person_may_write_departments_and_nobody_is_on_record_hr_decides(self):
        self.department_writers = set(self.hr)  # ERPNext v16: HR User and HR Manager write Departments
        name = self.made(COMP)['name']
        self.as_user('hr2@x')
        self.assertEqual(self.r.decide(COMP, name, 'approve', '2026-12-14 09:00:00', 'Checked it')['docstatus'], 1)

    def test_an_hr_manager_listed_in_the_department_rows_decides(self):
        self.department_writers = set(self.hr)
        self.on_record = {('EMP-1', 'leave_approver'): ['boss@x']}  # from the rows; someone else added them
        name = self.made(COMP)['name']
        self.as_user('boss@x')
        self.assertEqual(self.r.decide(COMP, name, 'approve', '2026-12-14 09:00:00', 'Checked it')['docstatus'], 1)

    def test_one_who_added_themselves_to_the_department_rows_is_refused(self):
        self.on_record = {('EMP-1', 'leave_approver'): ['hr2@x', 'pm@x']}
        self.shaped = {('EMP-1', 'leave_approver'): {'hr2@x'}}  # Department's history: hr2@x added their own row
        name = self.made(COMP)['name']
        self.as_user('hr2@x')
        self.assertEqual(self.refused(self.r.decide, COMP, name, 'approve', '2026-12-14 09:00:00', 'Checked it'),
                         'self_appointed_approver')
        self.as_user('pm@x')
        self.assertEqual(self.r.decide(COMP, name, 'approve', '2026-12-14 09:00:00', 'Checked it')['docstatus'], 1)

    def test_nobody_else_could_decide_is_refused_at_the_make(self):
        self.hr = ['hr@x']  # a one-HR company, nobody on record
        for doctype in (COMP, ATT, SHIFT):
            self.assertEqual(self.refused(self.made, doctype), 'no_one_else_decides', doctype)
        self.hr = ['hr@x', 'hr2@x']
        self.shaped = {('EMP-1', 'leave_approver'): {'hr2@x'}}  # the only other HR person shaped who approves
        self.assertEqual(self.refused(self.made, COMP), 'no_one_else_decides')
        self.assertEqual(self.made(SHIFT)['docstatus'], 0)  # a shift: hr2@x decides it
        self.on_record = {('EMP-1', 'leave_approver'): ['pm@x']}  # an approver on record decides
        self.assertEqual(self.made(COMP)['docstatus'], 0)

    def test_own_and_owner_records_say_so_before_nobody_else(self):
        self.site.put(doctype=COMP, name='C-OWN', employee='EMP-HR', work_from_date='2026-12-06',
                      work_end_date='2026-12-06', owner='hr2@x')
        self.site.put(doctype=COMP, name='C-OWNER', employee='EMP-OWN', work_from_date='2026-12-06',
                      work_end_date='2026-12-06', owner='hr2@x')
        self.hr = ['hr@x']  # nobody else could decide either one
        self.assertEqual(self.r.why_not_yours(self.site.get_doc(COMP, 'C-OWN'), 'hr@x'), 'own_record')
        self.assertEqual(self.r.why_not_yours(self.site.get_doc(COMP, 'C-OWNER'), 'hr@x'), 'owner_record')

    def test_a_waiting_request_nobody_else_can_decide_says_so(self):
        name = self.made(COMP)['name']
        self.assertEqual(self.r.outcome(COMP, name)['why_not'], 'raised_by_you')  # hr2@x and others can decide it
        self.hr = ['hr@x']  # the others left HR
        got = self.r.outcome(COMP, name)
        self.assertEqual((got['you_decide'], got['why_not']), (False, 'no_one_else_decides'))

    def test_a_request_is_never_deleted_wherever_it_was_made(self):
        name = self.made(ATT)['name']
        self.assertEqual(self.refused(self.r.never_deleted, self.site.get_doc(ATT, name)), 'not_allowed')
        self.site.put(doctype=ATT, name='A-DESK', employee='EMP-1', from_date='2026-12-01', to_date='2026-12-01',
                      owner='worker@x')
        self.as_user('worker@x')  # the person's own Desk draft too (owner, 17 December 2026): withdraw it instead
        self.assertEqual(self.refused(self.r.never_deleted, self.site.get_doc(ATT, 'A-DESK')), 'not_allowed')
        self.site.get_doc(ATT, 'A-DESK').discard()
        self.assertEqual(self.site.logs[-1]['subject'], 'hr-phone: request withdrawn A-DESK')

    def test_the_approver_rule_holds_for_desk_made_requests(self):
        # Owner, 17 December 2026: point 1 of his agent's review of c15f519b, every request of the two kinds.
        self.on_record = {('EMP-1', 'leave_approver'): ['hr3@x'], ('EMP-1', 'shift_request_approver'): ['hr3@x']}
        self.site.put(doctype=COMP, name='C-DESK', employee='EMP-1', work_from_date='2026-12-06',
                      work_end_date='2026-12-06', owner='worker@x')
        self.site.put(doctype=ATT, name='A-DESK', employee='EMP-1', from_date='2026-12-01', to_date='2026-12-01',
                      owner='hr2@x')
        self.assertIsNone(self.r.made_by(self.site.get_doc(COMP, 'C-DESK')))
        for user, doctype, name, code in (('hr@x', COMP, 'C-DESK', 'not_their_approver'),
                                          ('boss@x', ATT, 'A-DESK', 'not_their_approver'),
                                          ('hr2@x', ATT, 'A-DESK', 'raised_by_you')):
            self.as_user(user)
            self.assertEqual(self.refused(self.site.get_doc(doctype, name).submit), code, (user, name))
            if user != 'hr2@x':  # the maker's discard is a withdraw
                self.assertEqual(self.refused(self.site.get_doc(doctype, name).discard), code, (user, name))
        self.as_user('hr@x')
        self.assertEqual(self.r.outcome(COMP, 'C-DESK')['why_not'], 'not_their_approver')
        self.as_user('hr3@x')
        self.site.get_doc(COMP, 'C-DESK').submit()
        self.as_user('hr@x')  # the Desk's Cancel: the one who decides only
        self.assertEqual(self.refused(self.site.get_doc(COMP, 'C-DESK').cancel), 'not_their_approver')
        self.as_user('hr3@x')
        self.site.get_doc(COMP, 'C-DESK').cancel()
        self.site.get_doc(ATT, 'A-DESK').discard()  # a reject by the approver, logged as the phone's
        self.assertEqual(self.r.outcome(ATT, 'A-DESK')['state'], 'rejected')
        self.assertEqual((self.site.docs[(COMP, 'C-DESK')]['docstatus'], self.site.docs[(ATT, 'A-DESK')]['docstatus']),
                         (2, 2))

    def test_an_amended_request_counts_as_made_here(self):
        name = self.made(COMP)['name']
        self.site.put(doctype=COMP, name=f'{name}-1', employee='EMP-1', work_from_date='2026-12-06',
                      work_end_date='2026-12-06', owner='hr3@x', amended_from=name)
        amended = self.site.get_doc(COMP, f'{name}-1')
        self.assertEqual(self.r.made_by(amended), 'hr@x')
        self.assertEqual(self.refused(self.r.maker_never_submits, amended), 'raised_by_you')  # hr@x, the first maker
        self.assertEqual(self.refused(self.r.never_deleted, amended), 'not_allowed')

    def test_a_desk_discard_by_the_maker_is_a_logged_withdraw_by_the_decider_a_reject(self):
        first, second = self.made(COMP)['name'], self.made(COMP, json.dumps(dict(
            leave_type='Comp Off', work_from_date='2026-12-01', work_end_date='2026-12-01')))['name']
        self.site.get_doc(COMP, first).discard()  # the maker, on the Desk
        self.as_user('boss@x')
        self.site.get_doc(COMP, second).discard()  # an HR Manager who decides it (nobody on record): a reject
        for name, user, state in ((first, 'hr@x', 'withdrawn'), (second, 'boss@x', 'rejected')):
            line = self.site.logs[-1 if name == second else -2]
            self.assertEqual((line['subject'], line['user']), (f'hr-phone: request {state} {name}', user))
            self.assertEqual(self.r.outcome(COMP, name)['state'], state)
        # the phone's withdraw writes its own line, once (the Desk's hook skips it)
        third = self.made(COMP, json.dumps(dict(leave_type='Comp Off', work_from_date='2026-11-20',
                                                work_end_date='2026-11-20')))['name']
        count = len(self.site.logs)
        self.r.cancel(COMP, third, '2026-12-14 09:00:00', 'Not needed')
        self.assertEqual(len(self.site.logs), count + 1)

    def test_the_desk_submit_and_discard_follow_the_approver_rule(self):
        self.on_record = {('EMP-1', 'leave_approver'): ['pm@x'], ('EMP-1', 'shift_request_approver'): ['lead@x']}
        comp, att = self.made(COMP)['name'], self.made(ATT)['name']
        for user, doctype, name in (('hr2@x', COMP, comp), ('hr2@x', ATT, att), ('pm@x', ATT, att)):
            self.as_user(user)  # another HR person or the wrong approver, on the Desk's Submit
            self.assertEqual(self.refused(self.site.get_doc(doctype, name).submit), 'not_their_approver'
                             if user == 'hr2@x' else 'not_allowed', (user, doctype))
        self.as_user('hr2@x')  # an HR User's Discard is a reject: refused
        self.assertEqual(self.refused(self.site.get_doc(COMP, comp).discard), 'not_their_approver')
        self.as_user('worker@x')  # the person it is for discards it on the Desk: refused (Opus review of 28da603c, 2)
        self.assertEqual(self.refused(self.site.get_doc(ATT, att).discard), 'own_record')
        self.as_user('pm@x')
        self.site.get_doc(COMP, comp).submit()
        self.as_user('lead@x')
        self.site.get_doc(ATT, att).discard()
        self.assertEqual((self.site.docs[(COMP, comp)]['docstatus'], self.site.docs[(ATT, att)]['docstatus']), (1, 2))

    def test_the_maker_withdraws_an_hr_manager_by_role_does_not(self):
        self.on_record = {('EMP-1', 'leave_approver'): ['pm@x']}
        first, second = self.made(COMP)['name'], self.made(COMP, json.dumps(dict(
            leave_type='Comp Off', work_from_date='2026-12-01', work_end_date='2026-12-01')))['name']
        self.assertEqual(self.r.cancel(COMP, first, '2026-12-14 09:00:00', 'Not needed')['outcome'], 'withdrawn')
        self.as_user('boss@x')
        self.assertEqual(self.refused(self.r.cancel, COMP, second, '2026-12-14 09:00:00', 'Not needed'), 'not_allowed')
        self.assertEqual(self.refused(self.site.get_doc(COMP, second).discard), 'not_their_approver')  # on the Desk
        self.assertEqual(self.site.docs[(COMP, second)]['docstatus'], 0)

    def test_an_approved_request_is_cancelled_only_by_the_one_who_decides_it(self):
        self.on_record = {('EMP-1', 'leave_approver'): ['hr3@x']}
        name = self.made(COMP)['name']
        self.as_user('hr3@x')
        modified = self.r.decide(COMP, name, 'approve', '2026-12-14 09:00:00', 'Checked it')['modified']
        for user, code in (('hr@x', 'raised_by_you'), ('hr-alt@x', 'raised_by_you'), ('hr2@x', 'not_their_approver'),
                           ('boss@x', 'not_their_approver'), ('worker@x', 'own_record'), ('pm@x', 'not_allowed')):
            self.as_user(user)  # the maker under any account, another HR person, an HR Manager, the person
            self.assertEqual(self.refused(self.r.cancel, COMP, name, modified, 'Not needed'), code, user)
        for user, code in (('hr@x', 'raised_by_you'), ('hr2@x', 'not_their_approver'), ('worker@x', 'own_record')):
            self.as_user(user)  # the Desk's Cancel (before_cancel): the same rule
            self.assertEqual(self.refused(self.site.get_doc(COMP, name).cancel), code, user)
        self.assertEqual(self.site.docs[(COMP, name)]['docstatus'], 1)
        self.as_user('hr3@x')
        self.assertEqual(self.r.cancel(COMP, name, modified, 'Not needed')['outcome'], 'cancelled')

    def test_a_cancel_that_changes_whose_or_which_days_is_refused_for_everybody(self):
        """P325, third review: Frappe stores the caller's own values before HRMS's on_cancel looks up the days by them."""
        rows = {ATT: dict(employee='EMP-1', company='Co', from_date=date(2026, 12, 1), to_date=date(2026, 12, 2), half_day=0),
                'Leave Application': dict(employee='EMP-1', from_date=date(2026, 12, 1), to_date=date(2026, 12, 2)),
                COMP: dict(employee='EMP-1', company='Co', work_from_date=date(2026, 12, 1), work_end_date=date(2026, 12, 2))}
        hooks = (HR / 'hooks.py').read_text(encoding='utf-8')
        self.assertRegex(hooks, r'"Leave Application": \{.*"before_cancel": "[a-z_.]*hr_requests\.cancelled_as_stored"')
        for doctype, stored in rows.items():
            handler = self.r.cancelled_as_stored if doctype == 'Leave Application' else self.r.decider_only_cancels
            first, last = [f for f in stored if f.endswith('_date')]
            for user in ('hr@x', 'pm@x', 'Administrator'):
                self.as_user(user)
                for change in ({'employee': 'EMP-2'}, {first: '2026-11-01'}, {last: '2026-12-31'}):
                    doc = self.site.new(dict(stored, doctype=doctype, name='R-1', docstatus=2, **change))
                    doc['get_doc_before_save'] = lambda: stored
                    with self.subTest(doctype, user=user, **change):
                        self.site.frappe.local.response = {}
                        with self.assertRaisesRegex(Refused, 'Not permitted'):
                            handler(doc)
            same = self.site.new(dict(stored, doctype=doctype, name='R-1', docstatus=2, **{first: '2026-12-01'}))
            same['get_doc_before_save'] = lambda: stored
            self.r.cancelled_as_stored(same)  # as the form sends it: dates as text

    def test_an_approver_on_record_without_an_hr_role_cancels_on_the_phone(self):
        # Opus review of 28da603c, 4: everything in the app; Frappe's own Cancel permission still decides on a site.
        self.on_record = {('EMP-1', 'leave_approver'): ['pm@x']}
        name = self.made(COMP)['name']
        self.as_user('pm@x')
        modified = self.r.decide(COMP, name, 'approve', '2026-12-14 09:00:00', 'Checked it')['modified']
        self.as_user('lead@x')  # neither HR nor the approver
        self.assertEqual(self.refused(self.r.cancel, COMP, name, modified, 'Not needed'), 'not_allowed')
        self.as_user('pm@x')
        self.assertEqual(self.r.cancel(COMP, name, modified, 'Not needed')['outcome'], 'cancelled')

    def test_p291_a_role_holder_decides_reads_and_cancels_only_their_own_people(self):
        # P291 (the approver's role): pm@x, no HR role, holds Request Approver and is EMP-1's leave approver only.
        self.roles['pm@x'] = ['Request Approver', 'Employee']
        self.site.put(doctype='Employee', name='EMP-2', company='Co', status='Active', user_id='worker2@x')
        self.site.put(doctype='Employee', name='EMP-PM', company='Co', status='Active', user_id='pm@x')
        self.on_record = {('EMP-1', 'leave_approver'): ['pm@x'], ('EMP-2', 'leave_approver'): ['lead@x'],
                          ('EMP-PM', 'leave_approver'): ['lead@x']}
        mine, other, own = (self.made(COMP, None, e)['name'] for e in ('EMP-1', 'EMP-2', 'EMP-PM'))
        self.on_record[('EMP-PM', 'leave_approver')] = ['pm@x']  # never so on a site (approvers_on_record): own_record holds anyway
        self.as_user('pm@x')
        self.assertTrue(self.r.outcome(COMP, mine)['you_decide'])  # the role lets the phone read the outcome
        self.assertEqual(self.r.outcome(COMP, other)['why_not'], 'not_allowed')
        self.assertEqual(self.refused(self.r.decide, COMP, other, 'approve', '2026-12-14 09:00:00', 'Checked it'),
                         'not_allowed')
        self.assertEqual(self.refused(self.r.decide, COMP, own, 'approve', '2026-12-14 09:00:00', 'Checked it'),
                         'own_record')
        modified = self.r.decide(COMP, mine, 'approve', '2026-12-14 09:00:00', 'Checked it')['modified']
        self.as_user('hr2@x')  # HR is still refused while an approver is on record
        self.assertEqual(self.refused(self.r.cancel, COMP, mine, modified, 'Not needed'), 'not_their_approver')
        self.on_record[('EMP-1', 'leave_approver')] = ['lead@x']  # pm@x is no longer the approver
        self.as_user('pm@x')
        self.assertEqual(self.refused(self.r.cancel, COMP, mine, modified, 'Not needed'), 'not_allowed')
        self.on_record[('EMP-1', 'leave_approver')] = ['pm@x']
        self.assertEqual(self.r.cancel(COMP, mine, modified, 'Not needed')['outcome'], 'cancelled')

    def test_p291_without_hr_or_the_role_the_outcome_is_refused(self):
        name = self.made(COMP)['name']
        self.as_user('lead@x')
        self.roles['lead@x'] = ['Employee']
        self.assertEqual(self.refused(self.r.outcome, COMP, name), 'not_allowed')

    def test_the_approvers_own_submit_does_not_count_as_changing_the_request(self):
        # #419 review: Frappe's submit sets modified_by and writes a Version row (docstatus 0 -> 1); the one who
        # approved is still the one who cancels.
        self.on_record = {('EMP-1', 'leave_approver'): ['hr3@x']}
        name = self.made(COMP)['name']
        self.as_user('hr3@x')
        modified = self.r.decide(COMP, name, 'approve', '2026-12-14 09:00:00', 'Checked it')['modified']
        stored = self.site.docs[(COMP, name)]
        self.assertEqual((stored['docstatus'], stored['modified_by']), (1, 'hr3@x'))
        self.assertTrue(any(v['docname'] == name and v['owner'] == 'hr3@x' for v in self.site.rows('Version')))
        self.assertIsNone(self.r.shaped_by(self.site.get_doc(COMP, name), 'hr3@x'))
        self.version(COMP, name, 'boss@x', 'description')  # a third person's row after the submit is ignored
        self.assertEqual(self.r.editors(self.site.get_doc(COMP, name)), set())
        self.assertIsNone(self.r.shaped_by(self.site.get_doc(COMP, name), 'boss@x'))
        self.assertEqual(self.r.cancel(COMP, name, modified, 'Not needed')['outcome'], 'cancelled')

    def test_a_broken_history_row_counts_its_writer_as_a_changer_never_a_server_error(self):
        name = self.made(COMP)['name']
        self.site.put(doctype='Version', name='VER-BAD-1', ref_doctype=COMP, docname=name, owner='boss@x', data='{not json')
        self.site.put(doctype='Version', name='VER-BAD-2', ref_doctype=COMP, docname=name, owner='hr3@x', data='[1, 2]')
        self.version(COMP, name, 'hr2@x', 'reason')  # rows after a broken one are still read
        self.assertEqual(self.r.editors(self.site.get_doc(COMP, name)), {'boss@x', 'hr3@x', 'hr2@x'})
        self.as_user('boss@x')
        self.assertEqual(self.refused(self.r.decide, COMP, name, 'approve', '2026-12-14 09:00:00', 'Checked it'),
                         'raised_by_you')

    def test_an_amended_copys_draft_edits_count_past_its_first_row(self):
        # An amend's first Version row changes docstatus 2 -> 0 (from the cancelled copy), not 0 -> 1: edits go on counting.
        self.site.put(doctype=COMP, name='C-AM', employee='EMP-1', owner='hr2@x', amended_from='C-OLD', modified_by='hr2@x')
        self.site.put(doctype='Version', name='VER-AM-1', ref_doctype=COMP, docname='C-AM', owner='hr2@x',
                      data=json.dumps({'changed': [['name', 'C-OLD', 'C-AM'], ['docstatus', 2, 0]]}))
        self.version(COMP, 'C-AM', 'hr3@x', 'work_from_date')
        self.assertEqual(self.r.editors(self.site.get_doc(COMP, 'C-AM')), {'hr3@x'})
        self.assertIsNotNone(self.r.shaped_by(self.site.get_doc(COMP, 'C-AM'), 'hr3@x'))

    def test_with_a_requests_own_history_switched_off_nobody_decides_that_kind(self):
        # Who changed the draft is read from the request's own history (`editors`): fail closed while it is off.
        comp, shift, att = self.made(COMP)['name'], self.made(SHIFT)['name'], self.made(ATT)['name']
        self.site.untracked = {COMP, SHIFT}
        self.as_user('hr2@x')
        self.assertEqual(self.refused(self.r.decide, COMP, comp, 'approve', '2026-12-14 09:00:00', 'Checked it'),
                         'history_off')
        self.assertEqual(self.refused(self.r.decide, SHIFT, shift, 'approve', '2026-12-14 09:00:00', 'Checked it'),
                         'history_off')
        self.assertEqual(self.refused(self.site.get_doc(SHIFT, shift).submit), 'history_off')  # the Desk too
        self.assertEqual(self.refused(self.made, SHIFT), 'history_off')
        self.r.decide(ATT, att, 'approve', '2026-12-14 09:00:00', 'Checked it')  # its own history is kept

    def test_an_edit_made_while_the_request_was_a_draft_still_counts_after_its_submit(self):
        name = self.made(ATT)['name']
        self.version(ATT, name, 'hr2@x', 'to_date')  # hr2 changed the draft
        self.site.docs[(ATT, name)]['modified_by'] = 'hr2@x'
        self.as_user('hr3@x')
        modified = self.r.decide(ATT, name, 'approve', '2026-12-14 09:00:00', 'Checked it')['modified']
        self.version(ATT, name, 'hr2@x', 'description')  # a row after the submit is not a draft edit
        self.assertEqual(self.r.editors(self.site.get_doc(ATT, name)), {'hr2@x'})
        self.as_user('hr2@x')
        self.assertIsNotNone(self.r.shaped_by(self.site.get_doc(ATT, name), 'hr2@x'))
        self.assertIsNotNone(self.refused(self.r.cancel, ATT, name, modified, 'Not needed'))
        self.assertEqual(self.site.docs[(ATT, name)]['docstatus'], 1)
        self.as_user('hr3@x')  # the one who approved it
        self.assertEqual(self.r.cancel(ATT, name, modified, 'Not needed')['outcome'], 'cancelled')

    def test_with_nobody_on_record_another_hr_person_cancels_never_the_maker(self):
        name = self.made(ATT)['name']
        self.as_user('hr2@x')
        modified = self.r.decide(ATT, name, 'approve', '2026-12-14 09:00:00', 'Checked it')['modified']
        self.as_user('hr-alt@x')
        self.assertEqual(self.refused(self.r.cancel, ATT, name, modified, 'Not needed'), 'raised_by_you')
        self.as_user('hr3@x')
        self.site.get_doc(ATT, name).cancel()  # the Desk's Cancel by another HR person
        self.assertEqual(self.site.docs[(ATT, name)]['docstatus'], 2)

    def test_the_phone_made_mark_is_set_by_the_make_only_and_never_changed(self):
        name = self.made(COMP)['name']
        self.assertEqual(self.site.docs[(COMP, name)][self.r.MARK], 'hr@x')
        self.assertIsNone(getattr(self.site.frappe.flags, self.r.MAKING))
        self.site.logs.clear()  # the mark alone says who made it
        for key in [k for k in self.site.docs if k[0] == 'Activity Log']:
            del self.site.docs[key]
        self.assertEqual(self.r.made_by(self.site.get_doc(COMP, name)), 'hr@x')
        self.site.put(doctype=COMP, name='C-AMEND', employee='EMP-1', owner='hr2@x', amended_from=name)
        self.assertEqual(self.r.made_by(self.site.get_doc(COMP, 'C-AMEND')), 'hr@x')  # the amend chain reads it
        self.as_user('hr2@x')
        fresh = self.site.new(dict(doctype=COMP, employee='EMP-1', **{self.r.MARK: 'hr2@x'}))
        self.assertEqual(self.refused(self.r.mark_kept, fresh), 'not_allowed')  # set by anything but the make
        self.r.mark_kept(self.site.new(dict(doctype=COMP, employee='EMP-1', amended_from=name, **{self.r.MARK: 'hr@x'})))
        stored = self.site.get_doc(COMP, name)
        stored.get_doc_before_save = lambda: dict(self.site.docs[(COMP, name)])
        stored[self.r.MARK] = 'hr2@x'
        self.assertEqual(self.refused(self.r.mark_kept, stored), 'not_allowed')  # changed
        stored[self.r.MARK] = None
        self.assertEqual(self.refused(self.r.mark_kept, stored), 'not_allowed')  # cleared
        stored[self.r.MARK] = 'hr@x'
        self.r.mark_kept(stored)

    def test_migrate_backfills_the_mark_from_the_activity_log(self):
        self.site.marked = False
        name = self.made(SHIFT)['name']
        self.assertNotIn(self.r.MARK, self.site.docs[(SHIFT, name)])
        self.site.put(doctype='DocType', name=SHIFT)
        made = types.ModuleType('frappe.custom.doctype.custom_field.custom_field')
        made.create_custom_fields = lambda fields, update=False: self.flags.setdefault('fields', fields)
        with mock.patch.dict(sys.modules, {'frappe.custom.doctype.custom_field.custom_field': made}):
            self.r.install()
        self.assertEqual(self.flags['fields'], {SHIFT: [self.r.MARK_FIELD]})
        self.assertEqual((self.site.docs[(SHIFT, name)][self.r.MARK], self.site.docs[(SHIFT, name)]['modified']),
                         ('hr@x', '2026-12-14 09:00:00'))

    def test_with_a_history_switched_off_nobody_decides_an_approver_kind(self):
        comp, shift = self.made(COMP)['name'], self.made(SHIFT)['name']
        self.history = False
        self.as_user('hr2@x')
        self.assertEqual(self.refused(self.r.decide, COMP, comp, 'approve', '2026-12-14 09:00:00', 'Checked it'),
                         'history_off')
        self.assertEqual(self.r.outcome(COMP, comp)['why_not'], 'history_off')
        self.assertEqual(self.refused(self.site.get_doc(COMP, comp).submit), 'history_off')
        self.assertEqual(self.refused(self.made, ATT), 'history_off')
        self.r.decide(SHIFT, shift, 'approve', '2026-12-14 09:00:00', 'Checked it')  # a shift reads no history

    def use_real_work_from_home(self):
        """The real work_from_home (approvers_on_record, who_shaped) over this fake site's rows and Version log."""
        package = sys.modules['erpnext_drive_integrations.custom_hr']
        package.wfh_rules = types.SimpleNamespace(STATES=['', 'Requested'])
        sys.modules['erpnext_drive_integrations.custom_hr.access'].SUPERVISOR = 'Field Supervisor'
        extra = {'frappe.utils': types.SimpleNamespace(getdate=str, now_datetime=str),
                 'erpnext_drive_integrations.custom_hr.domain': types.SimpleNamespace(RuleError=ValueError)}
        patch = mock.patch.dict(sys.modules, extra)
        patch.start()
        self.addCleanup(patch.stop)
        spec = importlib.util.spec_from_file_location('erpnext_drive_integrations.custom_hr.work_from_home',
                                                      HR / 'work_from_home.py')
        real = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(real)
        package.work_from_home = real
        return real

    def changed_by(self, doctype, name, owner, **data):
        self.site.put(doctype='Version', name=f'V-{len(self.site.rows("Version")) + 1}', ref_doctype=doctype,
                      docname=name, owner=owner, data=json.dumps(data))

    def test_a_self_added_row_approver_also_in_the_persons_own_field_never_decides(self):
        # Owner's agent's recheck of 8def14db, 3, through the real tracing: the person P (worker@x) set their own field
        # to Z (hr3@x), so the field is skipped; Z is the only row approver of P's department and added that row
        # themselves. Z never decides; nobody else is on record, so another HR person does.
        real = self.use_real_work_from_home()
        site = self.site
        for user in ('hr3@x', 'hr2@x'):
            site.put(doctype='User', name=user, email=user, enabled=1)
        site.put(doctype='Department', name='Ops', lft=1, rgt=2, disabled=0)
        site.docs[('Employee', 'EMP-1')].update(department='Ops', leave_approver='hr3@x', owner='Administrator')
        site.put(doctype='Department Approver', name='DA-1', parent='Ops', parentfield='leave_approvers',
                 approver='hr3@x', owner='hr3@x')
        self.changed_by('Employee', 'EMP-1', 'worker@x', changed=[['leave_approver', None, 'hr3@x']])
        self.changed_by('Department', 'Ops', 'hr3@x', added=[['leave_approvers', {'approver': 'hr3@x'}]])
        approvers, source = real.approvers_with_source('EMP-1', *self.r.APPROVER[COMP])
        self.assertEqual((approvers, source['rows_count']), (['hr3@x'], True))  # from the rows, not the field
        self.assertIn('hr3@x', real.who_shaped('EMP-1', *self.r.APPROVER[COMP]))
        self.assertEqual(self.r.approvers(COMP, 'EMP-1'), [])
        name = self.made(COMP)['name']
        self.as_user('hr3@x')
        self.assertEqual(self.refused(self.r.decide, COMP, name, 'approve', '2026-12-14 09:00:00', 'Checked it'),
                         'self_appointed_approver')
        self.as_user('hr2@x')
        self.assertEqual(self.r.decide(COMP, name, 'approve', '2026-12-14 09:00:00', 'Checked it')['docstatus'], 1)

    def test_a_team_request_that_moves_a_worker_into_the_approvers_department_counts_its_asker_and_decider(self):
        # Owner's agent's review of b615fc88, 1: teams.apply writes the department with no version row. hr3@x, a row
        # approver of Ops, asks for the team change that moves the worker from Site into Ops (boss@x approves it) and
        # becomes the worker's approver on record; hr3@x never decides. hr2@x changed the department earlier, before
        # the move replaced that value, and is not refused for it.
        real = self.use_real_work_from_home()
        site = self.site
        for user in ('hr3@x', 'hr2@x', 'boss@x'):
            site.put(doctype='User', name=user, email=user, enabled=1)
        site.put(doctype='Department', name='Ops', lft=1, rgt=2, disabled=0)
        site.put(doctype='Department', name='Site', lft=3, rgt=4, disabled=0)
        site.docs[('Employee', 'EMP-1')].update(department='Ops', owner='Administrator')
        site.put(doctype='Department Approver', name='DA-1', parent='Ops', parentfield='leave_approvers',
                 approver='hr3@x', owner='Administrator')
        site.put(doctype='Version', name='V-OLD', ref_doctype='Employee', docname='EMP-1', owner='hr2@x',
                 creation='2026-12-10 09:00:00', data=json.dumps({'changed': [['department', 'Ops', 'Site']]}))
        site.put(doctype='Field Team Request', name='FTR-1', employee='EMP-1', state='Approved', department='Site',
                 new_department='Ops', requested_by='hr3@x', decided_by='boss@x', decided_at='2026-12-12 09:00:00')
        self.assertEqual(real.approvers_on_record('EMP-1', *self.r.APPROVER[COMP]), ['hr3@x'])
        shaped = real.who_shaped('EMP-1', *self.r.APPROVER[COMP])
        self.assertTrue({'hr3@x', 'boss@x'} <= shaped)
        self.assertNotIn('hr2@x', shaped)
        name = self.made(COMP)['name']
        self.as_user('hr3@x')
        self.assertEqual(self.refused(self.r.decide, COMP, name, 'approve', '2026-12-14 09:00:00', 'Checked it'),
                         'self_appointed_approver')
        self.as_user('hr2@x')
        self.assertEqual(self.r.decide(COMP, name, 'approve', '2026-12-14 09:00:00', 'Checked it')['docstatus'], 1)
        # The department approver who decided the move (another asked) is a hand too.
        site.docs[('Field Team Request', 'FTR-1')].update(requested_by='boss@x', decided_by='hr3@x')
        self.assertIn('hr3@x', real.who_shaped('EMP-1', *self.r.APPROVER[COMP]))
        # A request that left the department as it was is no move; a newer change in the history wins over the move.
        site.docs[('Field Team Request', 'FTR-1')].update(department='Ops')
        self.assertEqual(real.department_set_by('EMP-1'), {'hr2@x'})
        site.docs[('Field Team Request', 'FTR-1')].update(department='Site')
        site.put(doctype='Version', name='V-NEW', ref_doctype='Employee', docname='EMP-1', owner='hr2@x',
                 creation='2026-12-13 09:00:00', data=json.dumps({'changed': [['department', 'Site', 'Ops']]}))
        self.assertEqual(real.department_set_by('EMP-1'), {'hr2@x'})

    def test_a_copied_mobile_on_ones_own_user_is_not_the_person(self):
        # The real same_human (#391, after the recheck of 8def14db): HR joins accounts on the Employee record only.
        self.use_real_work_from_home()
        self.site.docs[('Employee', 'EMP-1')].update(cell_number='+91 98765 43210')
        self.site.put(doctype='User', name='copy@x', email='copy@x', mobile_no='9876543210')
        self.linked('EMP-COPY', 'copy@x')
        self.hr.append('copy@x')
        name = self.made(COMP)['name']
        self.as_user('copy@x')  # no own_record refusal and no block: an HR person like any other
        self.assertIsNone(self.r.outcome(COMP, name)['why_not'])
        self.assertEqual(self.r.decide(COMP, name, 'approve', '2026-12-14 09:00:00', 'Checked it')['docstatus'], 1)
        self.as_user('worker@x')  # the person's linked user still is the person
        self.assertTrue(sys.modules['erpnext_drive_integrations.custom_hr'].work_from_home.same_human('worker@x', 'EMP-1'))

    def test_an_hr_user_without_an_employee_record_neither_makes_nor_decides(self):
        # Owner, 17 December 2026: without an Employee record linked to the user nobody can tell whose own request
        # it is. Phone and Desk; the admin is exempt; a shift too since the review of b615fc88 (asking for one already
        # needed another HR person with a record that counts).
        self.hr.append('nobody@x')
        comp, shift = self.made(COMP)['name'], self.made(SHIFT)['name']
        self.as_user('nobody@x')
        self.assertEqual(self.refused(self.made, ATT), 'no_employee')
        self.assertEqual(self.refused(self.r.decide, COMP, comp, 'approve', '2026-12-14 09:00:00', 'Checked it'),
                         'no_employee')
        self.assertEqual(self.r.outcome(COMP, comp)['why_not'], 'no_employee')
        self.assertEqual(self.refused(self.site.get_doc(COMP, comp).submit), 'no_employee')  # the Desk's Submit
        desk = self.site.new(dict(doctype=ATT, employee='EMP-1'))
        self.assertEqual(self.refused(self.r.maker_has_employee, desk), 'no_employee')  # the Desk's insert
        self.assertEqual(self.refused(self.r.decide, SHIFT, shift, 'approve', '2026-12-14 09:00:00', 'Checked it'),
                         'no_employee')
        self.as_user('hr2@x')  # an HR person whose record counts decides it
        self.r.decide(SHIFT, shift, 'approve', '2026-12-14 09:00:00', 'Checked it')
        self.assertTrue(self.r.has_employee('Administrator'))  # the only exemption
        self.assertEqual(self.r.has_employee('worker@x'), True)

    def test_a_system_manager_without_an_employee_record_is_not_exempt(self):
        # Owner's agent, 17 December 2026, 09:44: a System Manager + HR User second account of H, with no Employee
        # record, never approves H's own request.
        self.hr.append('h-admin@x')
        self.roles['h-admin@x'] = ['HR User', 'System Manager']
        name = self.made(COMP, employee='EMP-HR2')['name']  # H is hr2@x
        self.as_user('h-admin@x')
        self.assertFalse(self.r.has_employee('h-admin@x'))
        self.assertEqual(self.refused(self.r.decide, COMP, name, 'approve', '2026-12-14 09:00:00', 'Checked it'),
                         'no_employee')
        self.assertEqual(self.refused(self.site.get_doc(COMP, name).submit), 'no_employee')
        self.assertEqual(self.site.docs[(COMP, name)]['docstatus'], 0)

    def test_an_old_record_sharing_a_mail_never_lets_a_stranger_withdraw_or_discard(self):
        # Owner's agent, 17 December 2026: joining only refuses more; it never grants a withdraw (`asked_it`).
        self.linked('EMP-OLD', 'stranger@x', status='Left',
                      personal_email='hr@x')
        self.hr.append('stranger@x')
        name = self.made(COMP)['name']
        self.as_user('stranger@x')
        self.assertTrue(self.r.is_maker(self.site.get_doc(COMP, name), 'stranger@x'))  # joined: refused as the maker
        self.assertEqual(self.refused(self.r.cancel, COMP, name, '2026-12-14 09:00:00', 'Not needed'), 'not_allowed')
        self.assertEqual(self.refused(self.site.get_doc(COMP, name).discard), 'raised_by_you')
        self.assertEqual(self.refused(self.r.decide, COMP, name, 'approve', '2026-12-14 09:00:00', 'Checked it'),
                         'raised_by_you')
        self.assertEqual(self.site.docs[(COMP, name)]['docstatus'], 0)

    def test_each_decide_reads_who_approves_afresh(self):
        # Owner's agent's follow-up: two calls in one test without a new sign-in; the approver changes in between.
        name = self.made(COMP)['name']
        self.as_user('hr2@x')
        self.on_record = {('EMP-1', 'leave_approver'): ['hr3@x']}
        self.assertEqual(self.refused(self.r.decide, COMP, name, 'approve', '2026-12-14 09:00:00', 'Checked it'),
                         'not_their_approver')
        self.on_record = {('EMP-1', 'leave_approver'): ['hr2@x']}  # no as_user: only `_fresh` forgets the first read
        self.assertEqual(self.r.decide(COMP, name, 'approve', '2026-12-14 09:00:00', 'Checked it')['docstatus'], 1)

    def test_a_desk_insert_runs_the_employee_check_as_frappe_does(self):
        # Opus review of f16f53f5, 1: Frappe sets `creation` before before_insert and validate; the check still runs.
        self.hr.append('nobody@x')
        self.as_user('nobody@x')
        desk = self.site.new(dict(doctype=COMP, employee='EMP-1', work_from_date='2026-12-06', work_end_date='2026-12-06'))
        self.assertEqual(self.refused(desk.insert), 'no_employee')
        self.assertFalse(any(k[0] == COMP for k in self.site.docs))
        self.as_user('hr2@x')
        self.site.new(dict(doctype=COMP, employee='EMP-1')).insert()
        self.site.new(dict(doctype=SHIFT, employee='EMP-1')).insert()  # a shift is not concerned
        self.as_user('nobody@x')
        self.site.new(dict(doctype=SHIFT, employee='EMP-1')).insert()

    def test_no_employee_record_in_every_place_and_order(self):
        self.hr = ['hr@x', 'hr2@x']
        del self.site.docs[('Employee', 'EMP-HR2')]
        self.assertEqual(self.refused(self.made, COMP), 'no_one_else_decides')  # the only other HR has no record
        self.hr.append('hr3@x')
        comp, att = self.made(COMP)['name'], self.made(ATT)['name']
        self.as_user('hr2@x')  # Desk Discard and Cancel by an HR user with no record
        self.assertEqual(self.refused(self.site.get_doc(COMP, comp).discard), 'no_employee')
        self.as_user('hr3@x')
        self.r.decide(ATT, att, 'approve', '2026-12-14 09:00:00', 'Checked it')
        self.as_user('hr2@x')
        self.assertEqual(self.refused(self.site.get_doc(ATT, att).cancel), 'no_employee')
        del self.site.docs[('Employee', 'EMP-pm@x')]
        del self.site.docs[('Employee', 'EMP-lead@x')]
        self.on_record = {('EMP-1', 'leave_approver'): ['pm@x']}
        self.as_user('pm@x')  # the approver on record, not HR, with no record
        self.assertEqual(self.refused(self.r.decide, COMP, comp, 'approve', '2026-12-14 09:00:00', 'Checked it'),
                         'no_employee')
        self.as_user('lead@x')  # neither HR nor the approver, with no record: not_allowed first
        self.assertEqual(self.refused(self.r.decide, COMP, comp, 'approve', '2026-12-14 09:00:00', 'Checked it'),
                         'not_allowed')

    def test_an_employee_record_linked_by_its_own_user_does_not_count(self):
        # hr2@x stamped EMP-FAKE's link to itself: it never counts, even for a trusted account.
        del self.site.docs[('Employee', 'EMP-HR2')]
        self.trusted = ['hr2@x']
        self.site.put(doctype='User', name='hr2@x', enabled=1)
        self.linked('EMP-FAKE', 'hr2@x', by='hr2@x')
        name = self.made(COMP)['name']
        self.as_user('hr2@x')
        self.assertFalse(self.r.has_employee('hr2@x'))
        self.assertEqual(self.refused(self.r.decide, COMP, name, 'approve', '2026-12-14 09:00:00', 'Checked it'),
                         'link_untrusted')
        self.assertEqual(self.r.outcome(COMP, name)['why_not'], 'link_untrusted')

    def test_a_shift_assignment_is_decided_only_with_a_counting_link_as_its_asking_needs(self):
        # Owner's agent's review of b615fc88: asking needs another HR person with a counting link; deciding checks it.
        shift = self.made(SHIFT)['name']
        self.linked('EMP-B', 'b@x', by='hr2@x')  # stamped by an HR User nobody named
        self.hr.append('b@x')
        self.as_user('b@x')
        self.assertEqual(self.refused(self.r.decide, SHIFT, shift, 'approve', '2026-12-14 09:00:00', 'Checked it'),
                         'link_untrusted')
        self.assertEqual(self.r.outcome(SHIFT, shift)['why_not'], 'link_untrusted')
        self.assertEqual(self.refused(self.site.get_doc(SHIFT, shift).submit), 'link_untrusted')  # the Desk too
        self.as_user('hr2@x')  # linked by the Administrator
        self.assertEqual(self.r.decide(SHIFT, shift, 'approve', '2026-12-14 09:00:00', 'Checked it')['docstatus'], 1)

    def test_a_history_switched_off_stops_a_desk_insert(self):
        # Opus recheck of f378f0b5, 3.
        self.history = False
        self.as_user('hr2@x')
        self.assertEqual(self.refused(self.site.new(dict(doctype=ATT, employee='EMP-1')).insert), 'history_off')

    def trust(self, *users):
        self.trusted = list(users)
        for user in users:
            self.site.put(doctype='User', name=user, enabled=1)
        self.r._fresh()

    def test_a_link_counts_only_with_a_stamp_of_today_by_a_named_enabled_account(self):
        # Owner's agent's review of 0b557e1a, 1 and 2.
        self.linked('EMP-B', 'b@x', by='hr2@x')  # stamped by an HR User nobody named
        self.hr.append('b@x')
        name = self.made(COMP)['name']
        self.as_user('b@x')
        self.assertEqual(self.refused(self.r.decide, COMP, name, 'approve', '2026-12-14 09:00:00', 'Checked it'),
                         'link_untrusted')
        self.trust('boss@x')
        self.site.docs[('Employee', 'EMP-B')]['custom_user_link_by'] = 'boss@x'  # the HR Head links it again
        self.assertIsNone(self.r.employee_refusal('b@x'))
        self.site.docs[('Employee', 'EMP-B')]['user_id'] = 'b2@x'  # written around validate: the stamp is stale
        self.r._fresh()
        self.assertEqual(self.r.employee_refusal('b2@x').code, 'link_untrusted')
        self.site.docs[('Employee', 'EMP-B')]['user_id'] = 'b@x'
        self.site.docs[('User', 'boss@x')]['enabled'] = 0  # the HR Head left: their links stop counting
        self.r._fresh()
        self.assertEqual(self.r.employee_refusal('b@x').code, 'link_untrusted')
        self.site.docs[('User', 'boss@x')]['enabled'] = 1
        self.trust()  # the owner takes them off the list
        self.assertEqual(self.r.employee_refusal('b@x').code, 'link_untrusted')
        self.trust('boss@x')
        self.roles['boss@x'] = ['HR User']  # roles do not matter, only the named account
        self.assertIsNone(self.r.employee_refusal('b@x'))

    def test_a_record_made_before_the_stamp_keeps_its_history_until_linked_again(self):
        self.app['hr_link_stamp_since'] = '2026-12-18 00:00:00'
        self.trust('boss@x')
        self.site.put(doctype='Employee', name='EMP-OLDLINK', company='Co', status='Active', user_id='old@x',
                      owner='boss@x', creation='2026-01-01 00:00:00')  # made by the HR Head with the link
        self.assertIsNone(self.r.employee_refusal('old@x'))
        self.site.put(doctype='Employee', name='EMP-SELF', company='Co', status='Active', user_id='self@x',
                      owner='self@x', creation='2026-01-01 00:00:00')
        self.assertEqual(self.r.employee_refusal('self@x').code, 'link_untrusted')  # self-link through the maker
        self.site.put(doctype='Employee', name='EMP-NEW', company='Co', status='Active', user_id='new@x',
                      owner='boss@x', creation='2026-12-19 00:00:00')  # made after the stamp, written around it
        self.assertEqual(self.r.employee_refusal('new@x').code, 'link_untrusted')
        self.r._fresh()
        self.changed_by('Employee', 'EMP-OLDLINK', 'hr2@x', changed=[['user_id', 'x@x', 'old@x']])
        self.r._fresh()
        self.assertEqual(self.r.employee_refusal('old@x').code, 'link_untrusted')  # an untrusted change in its history

    def test_a_trusted_maker_whose_link_was_set_later_without_a_stamp_does_not_count(self):
        # Owner's agent's review of 0b557e1a, 1: the HR Head made the record; a link written later around validate
        # (history off, db_set, SQL) leaves no stamp: never counted.
        self.app['hr_link_stamp_since'] = '2026-12-18 00:00:00'
        self.trust('boss@x')
        self.site.put(doctype='Employee', name='EMP-E', company='Co', status='Active', owner='boss@x',
                      creation='2026-12-19 00:00:00')
        self.site.docs[('Employee', 'EMP-E')]['user_id'] = 'p2@x'
        self.assertEqual(self.r.employee_refusal('p2@x').code, 'link_untrusted')

    def test_an_hr_head_who_linked_many_staff_leaves_everyone_working(self):
        # Owner's agent, 17 December 2026: the HR Head H (boss@x) linked every staff record. H asks for S (EMP-1) with
        # approver M (hr3@x); M decides H's own request too.
        self.trust('boss@x')
        for row in self.site.rows('Employee'):
            if row.get('user_id') and row['name'] != 'EMP-boss@x':
                row['custom_user_link_by'] = 'boss@x'
        self.on_record = {('EMP-1', 'leave_approver'): ['hr3@x']}
        self.as_user('boss@x')
        name = self.made(COMP)['name']
        self.as_user('hr3@x')
        self.assertEqual(self.r.decide(COMP, name, 'approve', '2026-12-14 09:00:00', 'Checked it')['docstatus'], 1)
        self.as_user('hr2@x')  # H's own request, made by another HR person, decided by H's approver M
        own = self.made(COMP, None, 'EMP-boss@x')['name']
        self.as_user('hr3@x')
        self.assertEqual(self.r.decide(COMP, own, 'approve', '2026-12-14 09:00:00', 'Checked it')['docstatus'], 1)

    def test_an_approver_on_record_without_a_record_is_refused_and_reported(self):
        name = self.made(COMP)['name']
        self.on_record = {('EMP-1', 'leave_approver'): ['pm9@x']}  # set after the make (it would refuse it then)
        self.site.docs[('Employee', 'EMP-1')]['leave_approver'] = 'pm9@x'
        self.as_user('pm9@x')
        self.assertEqual(self.refused(self.r.decide, COMP, name, 'approve', '2026-12-14 09:00:00', 'Checked it'),
                         'no_employee')
        self.assertIn('pm9@x', self.r.release_report()['approvers_refused'])

    def test_the_release_report_lists_everything_to_put_right(self):
        self.app['hr_link_stamp_since'] = '2026-12-18 00:00:00'
        self.trust('pl@x')
        self.linked('EMP-B', 'b@x', by='hr2@x')
        self.site.put(doctype='Employee', name='EMP-OLDLINK', company='Co', status='Active', user_id='old@x',
                      owner='Administrator', creation='2026-01-01 00:00:00')
        for user, role in (('hr2@x', 'HR User'), ('sys@x', 'System Manager'), ('hr3@x', 'HR User')):
            self.site.put(doctype='Has Role', name=f'HR-{user}', parent=user, parenttype='User', role=role)
            self.site.put(doctype='User', name=user, enabled=1)
        got = self.r.release_report()
        self.assertEqual((got['untrusted_links'], got['unstamped_links'], got['without_employee']),
                         (['EMP-B'], ['EMP-OLDLINK'], ['pl@x', 'sys@x']))
        self.assertEqual(got['staff_untrusted_count'], 1)  # b@x holds no admin or HR role
        self.assertEqual(got['approvers_refused'], [])

    def test_who_approves_is_traced_once_per_request(self):
        # Owner's agent's recheck of 8def14db, 5: an outcome asks about every candidate; the version logs are read once.
        real = self.use_real_work_from_home()
        calls = []
        for fn in ('approvers_on_record', 'who_shaped'):
            original = getattr(real, fn)
            setattr(real, fn, lambda *a, _fn=fn, _o=original: calls.append(_fn) or _o(*a))
        name = self.made(COMP)['name']
        self.as_user('hr2@x')
        calls.clear()
        self.r.outcome(COMP, name)
        self.assertEqual(sorted(calls), ['approvers_on_record', 'who_shaped'])
        self.r.outcome(COMP, name)  # a new call reads again
        self.assertEqual(len(calls), 4)

    def test_the_real_approvers_on_record_and_who_shaped_over_version_rows(self):
        real = self.use_real_work_from_home()
        site = self.site
        for user in ('hr3@x', 'lead@x', 'hr2@x', 'boss@x'):
            site.put(doctype='User', name=user, email=user, enabled=1)
        site.put(doctype='Department', name='Ops', lft=2, rgt=3, disabled=0)
        site.put(doctype='Department', name='All', lft=1, rgt=4, disabled=0)
        site.docs[('Employee', 'EMP-1')].update(department='Ops', shift_request_approver='lead@x', owner='Administrator')
        site.put(doctype='Department Approver', name='DA-1', parent='All', parentfield='leave_approvers',
                 approver='hr3@x', owner='Administrator')
        site.put(doctype='Department Approver', name='DA-2', parent='Ops', parentfield='shift_request_approver',
                 approver='hr2@x', owner='Administrator')
        # hr2@x added the leave row on the department above; boss@x set the shift request approver.
        self.changed_by('Department', 'All', 'hr2@x', added=[['leave_approvers', {'approver': 'hr3@x'}]])
        self.changed_by('Employee', 'EMP-1', 'boss@x', changed=[['shift_request_approver', None, 'lead@x']])
        self.assertEqual(real.approvers_on_record('EMP-1', *self.r.APPROVER[COMP]), ['hr3@x'])
        self.assertEqual(real.approvers_on_record('EMP-1', *self.r.APPROVER[ATT]), ['lead@x'])  # the field first
        self.assertIn('hr2@x', real.who_shaped('EMP-1', *self.r.APPROVER[COMP]))
        self.assertEqual(real.who_shaped('EMP-1', *self.r.APPROVER[ATT]), {'boss@x'})
        comp, att = self.made(COMP)['name'], self.made(ATT)['name']
        self.as_user('hr2@x')  # added the approver row: never decides it
        self.assertEqual(self.refused(self.r.decide, COMP, comp, 'approve', '2026-12-14 09:00:00', 'Checked it'),
                         'self_appointed_approver')
        self.as_user('boss@x')  # set the shift request approver
        self.assertEqual(self.r.outcome(ATT, att)['why_not'], 'self_appointed_approver')
        self.as_user('hr3@x')  # the approver on record decides
        self.assertEqual(self.r.decide(COMP, comp, 'approve', '2026-12-14 09:00:00', 'Checked it')['docstatus'], 1)
        # The field user disabled: the department's shift rows count, and whoever disabled the user shaped it.
        site.docs[('User', 'lead@x')]['enabled'] = 0
        self.changed_by('User', 'lead@x', 'hr3@x', changed=[['enabled', 1, 0]])
        self.assertEqual(real.approvers_on_record('EMP-1', *self.r.APPROVER[ATT]), ['hr2@x'])
        self.assertTrue({'hr3@x', 'boss@x'} <= real.who_shaped('EMP-1', *self.r.APPROVER[ATT]))

    def test_two_accounts_are_never_joined_by_their_own_mobile_or_mail(self):
        # Owner's agent's recheck of 8def14db, 4: a user edits their own mobile; placeholders are shared. Only HR's
        # Employee records join two accounts (hr-alt@x: an Employee whose mail is hr@x).
        self.site.put(doctype='User', name='hr@x', email='hr@x', mobile_no='+91 90000 11111')
        self.site.put(doctype='User', name='copy@x', email='copy@x', mobile_no='9000011111')
        self.linked('EMP-COPY', 'copy@x')
        self.assertFalse(self.r.same_person('hr@x', 'copy@x'))
        self.assertTrue(self.r.same_person('hr@x', 'hr-alt@x'))
        name = self.made(COMP)['name']
        self.hr.append('copy@x')
        self.as_user('copy@x')  # a copied mobile neither blocks nor joins: they decide as any other HR person
        self.assertEqual(self.r.decide(COMP, name, 'approve', '2026-12-14 09:00:00', 'Checked it')['docstatus'], 1)

    def test_the_outcome_says_whether_you_decide_a_waiting_request(self):
        self.on_record = {('EMP-1', 'leave_approver'): ['pm@x']}
        comp, shift = self.made(COMP)['name'], self.made(SHIFT)['name']
        got = self.r.outcome(COMP, comp)
        self.assertEqual((got['state'], got['you_decide'], got['why_not']), ('waiting', False, 'raised_by_you'))
        self.as_user('hr2@x')
        self.assertEqual(self.r.outcome(COMP, comp)['why_not'], 'not_their_approver')
        self.assertEqual((self.r.outcome(SHIFT, shift)['you_decide'], self.r.outcome(SHIFT, shift)['why_not']), (True, None))
        self.r.decide(SHIFT, shift, 'approve', '2026-12-14 09:00:00', 'Checked it')
        self.assertNotIn('you_decide', self.r.outcome(SHIFT, shift))

    def test_another_hr_person_approves_once_with_the_modified_they_saw(self):
        name = self.made(SHIFT)['name']
        self.as_user('hr2@x')
        self.assertEqual(self.refused(self.r.decide, SHIFT, name, 'approve', '2026-12-13 09:00:00', 'Checked it'), 'changed')
        self.assertEqual(self.refused(self.r.decide, SHIFT, name, 'maybe', '2026-12-14 09:00:00', 'Checked it'), 'decision_unknown')
        got = self.r.decide(SHIFT, name, 'approve', '2026-12-14 09:00:00', 'Checked it')
        self.assertEqual((got['decision'], got['docstatus']), ('approve', 1))
        self.assertEqual(self.site.logs[-1]['subject'], f'hr-phone: request approved {name}')
        self.assertIn((SHIFT, name, False), self.decided)
        self.assertEqual(self.refused(self.r.decide, SHIFT, name, 'approve', got['modified'], 'Checked it'), 'not_pending')

    def test_approving_checks_for_a_duplicate_again(self):
        self.site.put(doctype=ATT, name='A-1', employee='EMP-1', from_date='2026-12-10', to_date='2026-12-10', owner='worker@x')
        self.site.put(doctype=ATT, name='A-2', employee='EMP-1', from_date='2026-12-10', to_date='2026-12-11', owner='worker@x', docstatus=1)
        self.assertEqual(self.refused(self.r.decide, ATT, 'A-1', 'approve', '2026-12-10 10:00:00', 'Checked it'), 'duplicate')

    def test_a_rejected_request_is_kept_with_its_reason_for_the_employee(self):
        name = self.made(ATT)['name']
        self.as_user('hr2@x')
        self.assertEqual(self.r.outcome(ATT, name)['state'], 'waiting')
        got = self.r.decide(ATT, name, 'reject', '2026-12-14 09:00:00', 'Not on duty that day')
        self.assertEqual((got['decision'], got['docstatus']), ('reject', 2))
        self.assertEqual(self.site.docs[(ATT, name)]['docstatus'], 2)  # kept: Frappe's Discard
        comment = self.site.rows('Comment')[-1]
        self.assertEqual((comment['reference_name'], comment['comment_type'], comment['content']),
                         (name, 'Comment', 'Rejected by HR. Reason: Not on duty that day'))
        self.assertEqual(self.site.logs[-1]['subject'], f'hr-phone: request rejected {name}')
        self.assertEqual({k: self.r.outcome(ATT, name)[k] for k in ('state', 'reason')},
                         {'state': 'rejected', 'reason': 'Not on duty that day'})
        # A look-alike comment by someone who is not HR is never read as the outcome.
        self.site.put(doctype='Comment', name='COM-X', comment_type='Comment', reference_doctype=ATT, reference_name=name,
                      content='Withdrawn by HR. Reason: fake', owner='worker@x')
        self.assertEqual(self.r.outcome(ATT, name)['state'], 'rejected')
        self.assertEqual(self.refused(self.r.decide, ATT, name, 'approve', got['modified'], 'Checked it'), 'not_pending')

    # -- cancelling --

    def test_a_draft_is_withdrawn_and_a_submitted_one_cancelled_once(self):
        name = self.made(COMP)['name']
        self.assertEqual(self.refused(self.r.cancel, COMP, name, 'old', 'Not needed'), 'changed')
        got = self.r.cancel(COMP, name, '2026-12-14 09:00:00', 'Not needed')
        self.assertEqual((got['already'], got['docstatus']), (False, 2))
        self.assertEqual(self.r.outcome(COMP, name)['state'], 'withdrawn')
        self.assertTrue(self.r.cancel(COMP, name, 'any', 'Not needed')['already'])
        self.site.put(doctype=SHIFT, name='S-1', employee='EMP-1', start_date='2027-01-01', owner='hr2@x', docstatus=1)
        got = self.r.cancel(SHIFT, 'S-1', '2026-12-10 10:00:00', 'Shift not needed')
        self.assertEqual((got['already'], got['docstatus']), (False, 2))
        self.assertEqual({k: self.r.outcome(SHIFT, 'S-1')[k] for k in ('state', 'reason')},
                         {'state': 'cancelled', 'reason': 'Shift not needed'})
        self.assertTrue(self.r.cancel(SHIFT, 'S-1', 'any', 'Shift not needed')['already'])
        # Read permission comes first, so a missing request answers as one HR may not read (`not_allowed`): see below.
        self.assertEqual(self.refused(self.r.cancel, SHIFT, 'S-9', 'any', 'Shift not needed'), 'not_allowed')

    def test_only_the_one_who_asked_withdraws(self):
        name = self.made(SHIFT)['name']
        self.as_user('hr2@x')  # another HR User: not allowed, and told what to do instead
        self.assertEqual(self.refused(self.r.cancel, SHIFT, name, '2026-12-14 09:00:00', 'Not needed'), 'not_allowed')
        self.assertEqual(self.site.docs[(SHIFT, name)]['docstatus'], 0)
        self.as_user('hr-alt@x')  # the one who asked, under another account: only the very account withdraws
        self.assertEqual(self.refused(self.r.cancel, SHIFT, name, '2026-12-14 09:00:00', 'Not needed'), 'not_allowed')
        self.as_user('hr@x')
        self.assertEqual(self.r.cancel(SHIFT, name, '2026-12-14 09:00:00', 'Not needed')['docstatus'], 2)
        self.as_user('hr@x')
        other = self.made(SHIFT, json.dumps(dict(shift_type='Day', start_date='2027-01-01', end_date='2027-01-02')))['name']
        self.as_user('boss@x')  # an HR Manager: no longer by role (owner's agent's review of c15f519b, 3)
        self.assertEqual(self.refused(self.r.cancel, SHIFT, other, '2026-12-14 09:00:00', 'Not needed'), 'not_allowed')
        self.as_user('hr@x')
        self.assertEqual(self.r.cancel(SHIFT, other, '2026-12-14 09:00:00', 'Not needed')['docstatus'], 2)
        self.assertIn('Not needed', self.site.logs[-1]['content'])

    # -- the Desk and the bulk paths --

    def test_the_maker_never_submits_a_comp_off_or_attendance_request_on_any_path(self):
        # The Desk's form, the list's bulk Submit (submit_cancel_or_update_docs) and an import all call doc.submit(),
        # so this before_submit hook runs for each; made on the phone or on the Desk alike.
        self.site.put(doctype=COMP, name='C-DESK', employee='EMP-1', owner='hr@x')
        self.site.put(doctype=ATT, name='A-DESK', employee='EMP-1', owner='hr@x')
        phone = self.site.get_doc(ATT, self.made(ATT)['name'])
        for doc in (self.site.get_doc(COMP, 'C-DESK'), self.site.get_doc(ATT, 'A-DESK'), phone):
            for user in ('hr@x', 'hr-alt@x'):  # the maker under any account
                self.as_user(user)
                self.assertEqual(self.refused(self.r.maker_never_submits, doc), 'raised_by_you', (doc.name, user))
            self.as_user('hr2@x')
            self.r.maker_never_submits(doc)  # another HR person
        # The employee's own request, submitted by HR, passes; setup work and the Administrator are not people deciding.
        self.site.put(doctype=ATT, name='A-OWN', employee='EMP-1', owner='worker@x')
        self.r.maker_never_submits(self.site.get_doc(ATT, 'A-OWN'))
        self.as_user('hr@x')
        self.flags['in_patch'] = True
        self.r.maker_never_submits(self.site.get_doc(COMP, 'C-DESK'))
        self.flags.clear()
        self.as_user('Administrator')
        self.r.maker_never_submits(self.site.get_doc(COMP, 'C-DESK'))

    def test_a_shift_made_here_is_never_submitted_by_its_maker_desk_shifts_follow_frappe(self):
        doc = self.site.get_doc(SHIFT, self.made(SHIFT)['name'])
        self.assertEqual(self.refused(self.r.maker_never_submits, doc), 'raised_by_you')
        self.as_user('hr2@x')
        self.r.maker_never_submits(doc)
        # The Desk's own shift and the Shift Assignment Tool's (made and submitted by the same HR person) pass.
        self.as_user('hr@x')
        self.site.put(doctype=SHIFT, name='S-TOOL', employee='EMP-1', owner='hr@x')
        self.r.maker_never_submits(self.site.get_doc(SHIFT, 'S-TOOL'))


    # -- the Opus review of Q6 --

    def version(self, doctype, name, user, *fields):
        self.site.put(doctype='Version', name=f'VER-{len(self.site.rows("Version")) + 1}', ref_doctype=doctype, docname=name,
                      owner=user, data=json.dumps({'changed': [[f, 'old', 'new'] for f in fields]}))

    def test_edited_by_a_submitted_by_a(self):
        # Whoever changed what a request asks for shaped it: they never submit it, on the Desk or on the phone.
        name = self.made(COMP)['name']  # hr@x made it
        self.version(COMP, name, 'hr2@x', 'work_from_date')
        self.version(COMP, name, 'boss@x', 'description')  # any field counts: one that shapes pay may not be listed
        for user in ('hr2@x', 'hr@x', 'boss@x'):
            self.as_user(user)
            self.assertEqual(self.refused(self.r.maker_never_submits, self.site.get_doc(COMP, name)), 'raised_by_you', user)
        self.as_user('hr3@x')
        self.r.maker_never_submits(self.site.get_doc(COMP, name))
        # Who saved it last counts too, when that is not its owner.
        other = self.made(ATT)['name']
        self.site.docs[(ATT, other)]['modified_by'] = 'hr2@x'
        self.as_user('hr2@x')
        self.assertEqual(self.refused(self.r.maker_never_submits, self.site.get_doc(ATT, other)), 'raised_by_you')

    def test_approve_on_the_phone_after_editing_on_the_desk(self):
        name = self.made(ATT)['name']
        self.version(ATT, name, 'hr2@x', 'to_date')
        self.as_user('hr2@x')
        self.assertEqual(self.refused(self.r.decide, ATT, name, 'approve', '2026-12-14 09:00:00', 'Checked it'), 'raised_by_you')
        self.assertEqual(self.refused(self.r.decide, ATT, name, 'reject', '2026-12-14 09:00:00', 'Checked it'), 'raised_by_you')
        self.as_user('boss@x')
        self.assertEqual(self.r.decide(ATT, name, 'approve', '2026-12-14 09:00:00', 'Checked it')['docstatus'], 1)

    def test_employee_changed_to_the_submitter(self):
        # The person a request is for never submits it, under any account, on every path.
        self.site.put(doctype=ATT, name='A-SELF', employee='EMP-HR2', from_date='2026-12-10', to_date='2026-12-10',
                      reason='On Duty', owner='hr@x')
        self.as_user('hr2@x')
        self.assertEqual(self.refused(self.r.maker_never_submits, self.site.get_doc(ATT, 'A-SELF')), 'own_record')
        self.site.put(doctype=COMP, name='C-SELF', employee='EMP-HR-MAIL', work_from_date='2026-12-06',
                      work_end_date='2026-12-06', owner='hr2@x')
        self.as_user('hr@x')  # EMP-HR-MAIL carries hr@x's mail
        self.assertEqual(self.refused(self.r.maker_never_submits, self.site.get_doc(COMP, 'C-SELF')), 'own_record')

    def test_only_the_owner_changes_what_a_waiting_draft_asks_for(self):
        name = self.made(ATT)['name']
        before = self.site.get_doc(ATT, name)

        def saving(**change):
            doc = self.site.get_doc(ATT, name)
            doc.update(change)
            doc['get_doc_before_save'] = lambda: before
            return doc
        self.as_user('hr2@x')
        for change in ({'from_date': '2026-12-09'}, {'employee': 'EMP-HR2'}, {'reason': 'Work From Home'},
                       {'explanation': 'Other words'}, {'half_day': 1}, {'owner': 'hr2@x'}):
            self.assertEqual(self.refused(self.r.owner_only_edits, saving(**change)), 'not_allowed', change)
        self.r.owner_only_edits(saving(description='a note'))  # not what it asks for
        self.as_user('hr@x')
        self.r.owner_only_edits(saving(from_date='2026-12-09'))  # its owner
        self.as_user('hr2@x')
        before['docstatus'] = 1
        self.r.owner_only_edits(saving(from_date='2026-12-09'))  # not a waiting draft
        before['docstatus'] = 0
        self.as_user('Administrator')
        self.r.owner_only_edits(saving(from_date='2026-12-09'))

    def test_a_non_owner_turning_on_include_holidays_is_refused(self):
        # It shapes pay (the holidays become attendance days), so it is part of what the request asks for.
        name = self.made(ATT)['name']
        doc = self.site.get_doc(ATT, name)
        before = self.site.get_doc(ATT, name)
        doc.update(include_holidays=1)
        doc['get_doc_before_save'] = lambda: before
        self.as_user('hr2@x')
        self.assertEqual(self.refused(self.r.owner_only_edits, doc), 'not_allowed')

    def test_an_owner_rewrite_then_the_maker_submitting_is_refused(self):
        name = self.made(COMP)['name']  # hr@x made it on the phone; our Activity Log line names hr@x
        before = self.site.get_doc(COMP, name)
        rewrite = self.site.get_doc(COMP, name)
        rewrite.update(owner='hr3@x')
        rewrite['get_doc_before_save'] = lambda: before
        self.assertEqual(self.refused(self.r.owner_only_edits, rewrite), 'not_allowed')  # even by its owner
        # Had it slipped through (no Version row records an owner change), the maker still never submits it.
        self.site.docs[(COMP, name)]['owner'] = 'hr3@x'
        self.assertEqual(self.refused(self.r.maker_never_submits, self.site.get_doc(COMP, name)), 'raised_by_you')
        self.assertTrue(self.r.is_maker(self.site.get_doc(COMP, name), 'hr-alt@x'))  # under any account
        # Shifts made on the phone are guarded the same way; the Desk's own follow Frappe.
        shift = self.made(SHIFT)['name']
        before = self.site.get_doc(SHIFT, shift)
        moved = self.site.get_doc(SHIFT, shift)
        moved.update(owner='hr3@x')
        moved['get_doc_before_save'] = lambda: before
        self.assertEqual(self.refused(self.r.owner_only_edits, moved), 'not_allowed')
        self.site.put(doctype=SHIFT, name='S-DESK', employee='EMP-1', start_date='2027-02-01', owner='hr@x')
        desk = self.site.get_doc(SHIFT, 'S-DESK')
        desk.update(owner='hr3@x')
        desk['get_doc_before_save'] = lambda: self.site.get_doc(SHIFT, 'S-DESK')
        self.r.owner_only_edits(desk)

    def test_change_and_submit_in_one_desk_call_on_a_phone_made_shift(self):
        name = self.made(SHIFT)['name']
        self.as_user('hr2@x')
        changed = self.site.get_doc(SHIFT, name)
        changed.update(shift_type='Day', docstatus=1)
        changed['get_doc_before_save'] = lambda: self.site.get_doc(SHIFT, name)
        self.assertEqual(self.refused(self.r.maker_never_submits, changed), 'raised_by_you')
        same = self.site.get_doc(SHIFT, name)
        same.update(docstatus=1, modified='2026-12-14 10:00:00', modified_by='hr2@x')  # what Frappe sets at a submit
        same['get_doc_before_save'] = lambda: self.site.get_doc(SHIFT, name)
        self.r.maker_never_submits(same)
        # A comp-off or attendance request changed in its submit too.
        att = self.made(ATT)['name']
        both = self.site.get_doc(ATT, att)
        both.update(to_date='2026-12-12')
        both['get_doc_before_save'] = lambda: self.site.get_doc(ATT, att)
        self.assertEqual(self.refused(self.r.maker_never_submits, both), 'raised_by_you')

    def saved_as(self, doctype, name, user, before_changes=None, **change):
        """[name] as [user] saves or submits it with [change], against the stored copy (with [before_changes])."""
        if before_changes:
            self.site.docs[(doctype, name)].update(before_changes)
        doc = self.site.get_doc(doctype, name)
        doc.update(change)
        doc['get_doc_before_save'] = lambda: self.site.get_doc(doctype, name)
        doc['flags'] = types.SimpleNamespace()
        self.as_user(user)
        return doc

    def test_a_set_shift_changed_by_a_non_owner_is_refused_an_empty_one_filled_by_frappe_passes(self):
        name = self.made(ATT)['name']
        # Saving: a non-owner changing an already-set shift.
        self.assertEqual(self.refused(self.r.owner_only_edits, self.saved_as(ATT, name, 'hr2@x', {'shift': 'Night'}, shift='Day')),
                         'not_allowed')
        # Submitting: the same change carried by the submit.
        self.assertEqual(self.refused(self.r.maker_never_submits, self.saved_as(ATT, name, 'hr2@x', None, shift='Day', docstatus=1)),
                         'raised_by_you')

    def run_save(self, doc, filled_by_hrms=None):
        """Frappe's order: before_validate (our `shift_sent`), then HRMS's validate_shifts filling an empty shift, then
        our validate (`owner_only_edits`) and, for a submit, before_submit (`maker_never_submits`)."""
        self.r.shift_sent(doc)
        if filled_by_hrms and not doc.get('shift'):
            doc['shift'] = filled_by_hrms
        if doc.get('docstatus') == 1:
            self.r.maker_never_submits(doc)
        else:
            self.r.owner_only_edits(doc)

    def test_a_shift_sent_over_an_empty_one_by_a_non_owner_is_refused_hrms_filling_it_passes(self):
        name = self.made(ATT)['name']  # saved with an empty shift
        save = self.saved_as(ATT, name, 'hr2@x', None, shift='Night')
        self.assertEqual(self.refused(self.run_save, save), 'not_allowed')
        submit = self.saved_as(ATT, name, 'hr2@x', None, shift='Night', docstatus=1)
        with self.assertRaises(Refused) as refused:
            self.run_save(submit)
        self.assertIn('You changed this request', str(refused.exception))
        # HRMS filling the empty shift after our before_validate passes, at a save and at a submit.
        self.run_save(self.saved_as(ATT, name, 'hr2@x', None), filled_by_hrms='Day')
        self.run_save(self.saved_as(ATT, name, 'hr2@x', None, docstatus=1), filled_by_hrms='Day')
        # The owner setting a shift passes.
        self.run_save(self.saved_as(ATT, name, 'hr@x', None, shift='Night'))

    def test_overtime_type_and_shift_location_changed_by_a_non_owner_are_refused(self):
        name = self.made(SHIFT)['name']
        for change in ({'overtime_type': 'Double'}, {'shift_location': 'Site 2'}, {'company': 'Other Co'},
                       {'shift_schedule_assignment': 'SSA-1'}):
            self.assertEqual(self.refused(self.r.owner_only_edits, self.saved_as(SHIFT, name, 'hr2@x', None, **change)),
                             'not_allowed', change)
        self.r.owner_only_edits(self.saved_as(SHIFT, name, 'hr@x', None, overtime_type='Double'))  # its owner

    def test_a_phone_made_shift_is_never_submitted_on_the_desk_by_the_person_it_is_for(self):
        name = self.made(SHIFT, None, 'EMP-HR2')['name']  # hr@x asked for a shift for hr2@x
        self.as_user('hr2@x')
        self.assertEqual(self.refused(self.r.maker_never_submits, self.site.get_doc(SHIFT, name)), 'own_record')
        self.as_user('hr3@x')
        self.r.maker_never_submits(self.site.get_doc(SHIFT, name))

    def test_one_who_only_changed_it_is_told_so(self):
        name = self.made(COMP)['name']
        self.version(COMP, name, 'hr2@x', 'description')
        self.as_user('hr2@x')
        with self.assertRaises(Refused) as editor:
            self.r.maker_never_submits(self.site.get_doc(COMP, name))
        self.assertIn('You changed this request', str(editor.exception))
        self.as_user('hr@x')
        with self.assertRaises(Refused) as maker:
            self.r.maker_never_submits(self.site.get_doc(COMP, name))
        self.assertIn('You made this request', str(maker.exception))

    def test_approving_a_desk_made_draft_follows_the_rules_of_making_one(self):
        def draft(name, doctype=ATT, **values):
            self.site.put(doctype=doctype, name=name, employee='EMP-1', owner='worker@x', **values)
            return self.refused(self.r.decide, doctype, name, 'approve', '2026-12-10 10:00:00', 'Checked it')
        self.assertEqual(draft('A-FUT', from_date='2026-12-14', to_date='2026-12-15', reason='On Duty'), 'day_invalid')
        self.assertEqual(draft('C-FUT', COMP, work_from_date='2026-12-15', work_end_date='2026-12-15'), 'day_invalid')
        self.assertEqual(draft('A-WFH', from_date='2026-12-01', to_date='2026-12-01', reason='Work From Home'), 'wfh_not_approved')
        self.site.put(doctype='Salary Slip', name='SS-1', employee='EMP-1', docstatus=1, start_date='2026-11-01', end_date='2026-11-30')
        self.assertEqual(draft('A-PAID', from_date='2026-11-03', to_date='2026-11-03', reason='On Duty'), 'payroll_done')
        # The hook itself, as the Desk and the bulk Submit call it.
        self.assertEqual(self.refused(self.r.submit_rules, self.site.get_doc(ATT, 'A-PAID')), 'payroll_done')
        self.site.put(doctype='Field Worker Assignment', name='FWA-1', employee='EMP-1')
        self.assertEqual(draft('A-FIELD', from_date='2026-12-02', to_date='2026-12-02', reason='On Duty'), 'field_managed')
        for name in ('A-FUT', 'A-WFH', 'A-PAID', 'A-FIELD'):
            self.assertEqual(self.site.docs[(ATT, name)]['docstatus'], 0, name)
        # Setup work is not a person deciding.
        self.flags['in_migrate'] = True
        self.r.submit_rules(self.site.get_doc(ATT, 'A-FIELD'))

    def test_the_outcome_is_the_servers_own_record(self):
        name = self.made(ATT)['name']
        self.as_user('hr2@x')
        self.r.decide(ATT, name, 'reject', '2026-12-14 09:00:00', 'Not on duty that day')
        # A look-alike Comment by an HR person, and our own Comment edited, change nothing.
        self.site.put(doctype='Comment', name='COM-HR', comment_type='Comment', reference_doctype=ATT, reference_name=name,
                      content='Withdrawn by HR. Reason: something else', owner='boss@x')
        for row in self.site.rows('Comment'):
            if row['content'].startswith('Rejected'):
                row['content'] = 'Rejected by HR. Reason: edited later'
        self.assertEqual({k: self.r.outcome(ATT, name)[k] for k in ('state', 'reason')},
                         {'state': 'rejected', 'reason': 'Not on duty that day'})

    def test_a_locked_document_is_a_busy_answer_the_phone_sends_again(self):
        name = self.made(SHIFT)['name']
        self.as_user('hr2@x')
        self.site.locked = True
        self.assertEqual(self.refused(self.r.decide, SHIFT, name, 'approve', '2026-12-14 09:00:00', 'Checked it'), 'in_progress')
        self.assertEqual(self.site.docs[(SHIFT, name)]['docstatus'], 0)
        self.site.locked = False
        self.assertEqual(self.r.decide(SHIFT, name, 'approve', '2026-12-14 09:00:00', 'Checked it')['docstatus'], 1)

    def test_read_permission_first_so_nothing_is_revealed(self):
        self.linked('EMP-OLD', 'old@x', status='Left')
        self.site.put(doctype='Salary Slip', name='SS-1', employee='EMP-1', docstatus=1, start_date='2026-12-01', end_date='2026-12-31')
        self.readable = set()
        self.site.readable = self.readable
        for employee in ('EMP-1', 'EMP-OLD', 'EMP-NONE', None):  # paid, inactive, missing, nothing: one answer
            self.assertEqual(self.refused(self.made, ATT, None, employee), 'not_allowed', employee)
        self.site.readable = {'EMP-1'}
        self.assertEqual(self.refused(self.made, ATT), 'payroll_done')  # readable: now the real rule answers

    def test_a_missing_request_and_one_the_caller_may_not_read_get_the_same_answer(self):
        # `found` checks read permission before it says anything about existence (as #383's may_read_doc does).
        self.site.put(doctype=SHIFT, name='S-1', employee='EMP-1', start_date='2027-01-01', owner='hr2@x', docstatus=0)
        self.site.put(doctype=COMP, name='C-1', employee='EMP-1', owner='hr2@x', docstatus=0)
        self.site.readable = set()  # HR may read neither
        calls = (lambda name, doctype=SHIFT: self.r.outcome(doctype, name),
                 lambda name, doctype=SHIFT: self.r.cancel(doctype, name, 'any', 'Not needed'),
                 lambda name, doctype=SHIFT: self.r.decide(doctype, name, 'approve', 'any', None))
        for call in calls:
            answers = []
            for name in ('S-1', 'S-9', '', None):  # unreadable, missing, empty, nothing
                self.site.frappe.local.response = {}
                with self.assertRaises(Refused) as caught:
                    call(name)
                answers.append((self.site.frappe.local.response.get('code'), str(caught.exception)))
            self.assertEqual(set(answers), {('not_allowed', 'You may not act for this person.')}, answers)
        # Readable, the real answers come back: a missing one is still refused, the same way (it cannot be read).
        self.site.readable = {'S-1', 'C-1'}
        self.assertEqual(self.r.outcome(SHIFT, 'S-1')['doctype'], SHIFT)
        self.assertEqual(self.refused(self.r.outcome, SHIFT, 'S-9'), 'not_allowed')
        # The kind is checked first and says nothing about any record.
        self.assertEqual(self.refused(self.r.outcome, 'Salary Slip', 'S-1'), 'kind_unknown')

    def test_a_write_sent_late_keeps_its_maker_and_its_outcome_readable(self):
        # #383's log adds "(phone says made offline at ...)" to the line (Q8): the maker and the reason still read back.
        self.offline = '2026-12-14 08:00:00'
        name = self.made(COMP)['name']
        self.assertIn('made offline at', self.site.logs[-1]['subject'])
        self.assertEqual(self.refused(self.r.decide, COMP, name, 'approve', '2026-12-14 09:00:00', 'Fine reason'), 'raised_by_you')  # still the maker
        self.as_user('hr2@x')
        self.r.decide(COMP, name, 'reject', '2026-12-14 09:00:00', 'Not worked on')
        got = self.r.outcome(COMP, name)
        self.assertEqual((got['state'], got['reason']), ('rejected', 'Not worked on'))

    def test_a_shift_made_late_keeps_its_maker_when_the_owner_differs(self):
        # The "(phone says made offline at ...)" line is not an exact `request made <name>` subject: made_by must
        # still find the maker, even after someone rewrote the document's owner (Opus review, P391).
        self.offline = '2026-12-14 08:00:00'
        name = self.made(SHIFT)['name']
        self.assertIn('made offline at', self.site.logs[-1]['subject'])
        self.site.docs[(SHIFT, name)]['owner'] = 'hr3@x'  # the owner is not the logged maker (hr@x)
        doc = self.site.get_doc(SHIFT, name)
        self.assertEqual(self.r.made_by(doc), 'hr@x')
        self.as_user('hr@x')
        self.assertEqual(self.refused(self.r.maker_never_submits, doc), 'raised_by_you')
        before = self.site.get_doc(SHIFT, name)
        edit = self.site.get_doc(SHIFT, name)
        edit.update(start_date='2027-02-01')
        edit['get_doc_before_save'] = lambda: before
        self.as_user('hr2@x')
        self.assertEqual(self.refused(self.r.owner_only_edits, edit), 'not_allowed')


if __name__ == '__main__':
    unittest.main()
