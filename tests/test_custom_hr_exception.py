"""custom-hr: no Return, a rejection without a reason, and the attendance exception it opens (P156; owner,
1 December 2026); then the owner's four decisions of the same day: a supervisor review opens an exception too, a
first face registration waits for the project manager, HR links the attendance it recorded after a rejection, and
the engineer's check has no send-back either (Verify or Flag). One test (or more) per point, each failing without
its code.

The services run for real here (service.review_entry and review_many, attendance_exception, exception_rules, and
since the review of P159 (L12) the notification service and the admin alert inbox too); only Frappe and the records
are faked. The live part runs on the test
site in custom_hr/integration_tests.py.
"""
import contextlib
import io
import json
import re
import sys
import types
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
HR = ROOT / 'erpnext_drive_integrations' / 'custom_hr'
NOW = datetime(2026, 12, 1, 9)
EXCEPTION = 'Field Attendance Exception'
FAKED = ('frappe', 'frappe.utils', 'frappe.utils.password', 'frappe.rate_limiter',
         'erpnext_drive_integrations.notifications.service', 'erpnext_drive_integrations.notifications.rules',
         'erpnext_drive_integrations.admin_alerts.api')
RECORD, ALERT = 'Notification Record', 'System Alert'  # the real modules' records, kept in the test's stores
# The people of the tests, by name, so a test can say that none of them is named in an alert.
NAMES = ('Asha Worker', 'Sam Supervisor', 'Pat Manager', 'sup@x', 'pm@x', 'EMP-1')


class Refused(Exception):
    pass


class Changed(Refused):
    pass


class Row(dict):
    __getattr__ = dict.get

    def __setattr__(self, key, value):
        self[key] = value


class Record(Row):
    """A record that inserts and saves into the test's store."""

    def insert(self, **kw):
        store = self['_store']
        prefix = {RECORD: 'rec', ALERT: 'alert'}.get(self.get('doctype'), 'exc')
        self['name'] = self.get('name') or f'{prefix}{len(store) + 1:03d}'
        store[self['name']] = self
        if self.get('_written') is not None:
            self['_written'].append(dict(self))
        return self

    def save(self, **kw):
        self['_saved'] = self.get('_saved', 0) + 1
        if self.get('_written') is not None:
            self['_written'].append(dict(self))
        return self

    def update(self, values=None, **kw):
        dict.update(self, values or {}, **kw)


def fake_frappe():
    frappe = types.ModuleType('frappe')
    frappe.conf, frappe._ = {}, (lambda text: text)
    frappe.local = types.SimpleNamespace(response={})
    frappe.session = types.SimpleNamespace(user='hr@x')
    frappe.PermissionError, frappe.ValidationError, frappe.DoesNotExistError = PermissionError, Refused, LookupError
    frappe.TimestampMismatchError, frappe.AuthenticationError = Changed, PermissionError

    def throw(message, exc=None):
        raise (exc or Refused)(message)

    frappe.throw = throw
    frappe.clear_messages = lambda: None
    frappe.log_error = lambda *a, **kw: None
    frappe._dict = Row
    frappe.roles = {}
    frappe.get_roles = lambda user=None: frappe.roles.get(user or frappe.session.user, set())
    utils = types.ModuleType('frappe.utils')
    utils.get_datetime = lambda value=None: value if isinstance(value, datetime) else (
        datetime.fromisoformat(str(value)) if value else NOW)
    utils.now_datetime = lambda: NOW
    utils.getdate = lambda value=None: value or NOW.date()
    utils.nowdate = lambda: str(NOW.date())
    utils.add_days = lambda d, n: d + timedelta(days=n)
    utils.cint = lambda v: int(v or 0)
    frappe.utils = utils
    return frappe, utils


def matches(record, filters):
    """A record against Frappe-style filters: a value, or ['in', [...]], or ['>=', x]."""
    for key, wanted in (filters or {}).items():
        value = record.get(key)
        if isinstance(wanted, list):
            op, arg = wanted
            if (op == 'in' and value not in arg) or (op == '>=' and (value is None or value < arg)):
                return False
            if op == 'is' and (arg == 'set') != bool(value):
                return False
        elif value != wanted:
            return False
    return True


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.saved = {k: sys.modules.get(k) for k in FAKED}
        cls.frappe, utils = fake_frappe()
        password = types.ModuleType('frappe.utils.password')
        password.encrypt = password.decrypt = lambda value: value
        limiter = types.ModuleType('frappe.rate_limiter')
        limiter.rate_limit = lambda **kw: (lambda fn: fn)
        cls.frappe.whitelist = lambda *a, **k: (lambda fn: fn)
        utils.escape_html = lambda text: str(text)
        utils.get_url = lambda path='': 'https://erp.example' + str(path or '')
        sys.modules.update({'frappe': cls.frappe, 'frappe.utils': utils, 'frappe.utils.password': password,
                            'frappe.rate_limiter': limiter})
        # P297: the phone app's home is dropped by the notification service; its own tests are in test_app_home.py.
        sys.modules['erpnext_drive_integrations.phone_app.home'] = types.SimpleNamespace(
            changed=lambda users=None: None, requesters=lambda doctype, name: [])
        for name in [m for m in sys.modules if m.startswith(('erpnext_drive_integrations.custom_hr',
                                                             'erpnext_drive_integrations.notifications',
                                                             'erpnext_drive_integrations.admin_alerts'))]:
            del sys.modules[name]
        from erpnext_drive_integrations.admin_alerts import api as alerts
        from erpnext_drive_integrations.notifications import service as notices
        cls.alerts, cls.notices = alerts, notices
        from erpnext_drive_integrations.custom_hr import (attendance_exception, domain, exception_rules, face_service,
                                                          service)
        cls.m = types.SimpleNamespace(exc=attendance_exception, rules=exception_rules, domain=domain,
                                      service=service, face_service=face_service)

    @classmethod
    def tearDownClass(cls):
        for key, module in cls.saved.items():
            if module is None:
                sys.modules.pop(key, None)
            else:
                sys.modules[key] = module
        for name in [m for m in sys.modules if m.startswith(('erpnext_drive_integrations.custom_hr',
                                                             'erpnext_drive_integrations.notifications',
                                                             'erpnext_drive_integrations.admin_alerts'))]:
            del sys.modules[name]

    # What the real notification service and alert inbox wrote, read back from the test's stores.
    @property
    def inbox(self):
        """[(sorted users, kind, doctype, name, {reason, site})], one per thing told, in order."""
        groups = {}
        for row in self.records.values():
            key = (row.get('kind'), row.get('reference_doctype'), row.get('reference_name'))
            entry = groups.setdefault(key, [set(), {'reason': row.get('reason'), 'site': row.get('site')}])
            entry[0].add(row.get('user'))
        return [(sorted(users), *key, more) for key, (users, more) in groups.items()]

    @property
    def raised(self):
        """[(source, {key, severity, state, title, detail, link})], one per write of an alert."""
        out = []
        for row in self.alert_writes:
            source, key = row['alert_key'].split(':', 1)
            out.append((source, {'key': key, 'severity': row.get('severity'), 'title': row.get('title'),
                                 'detail': row.get('detail'), 'link': row.get('link'),
                                 'state': 'resolved' if row.get('status') == 'Resolved' else 'open'}))
        return out

    @property
    def resolved(self):
        """[(doctype, name)] whose waiting records were closed, each once."""
        out = []
        for row in self.records.values():
            pair = (row.get('reference_doctype'), row.get('reference_name'))
            if row.get('closed') and pair not in out:
                out.append(pair)
        return out

    def setUp(self):
        f, m = self.frappe, self.m
        f.local.response.clear()
        f.session.user = 'pm@x'
        f.conf = {}
        f.roles = {'hr@x': {'HR Manager'}, 'admin@x': {'System Manager'}, 'pm@x': {'Field Attendance Approver'},
                   'pmhr@x': {'Field Attendance Approver', 'HR Manager'}, 'sup@x': {'Field Supervisor'},
                   'clerk@x': {'Employee'}, 'hrx@x': {'HR User'}}
        self.patched, self.exceptions, self.bells = [], {}, []
        from erpnext_drive_integrations.custom_hr import access
        # Administrators see nothing of people (27 December 2026); the owner does, while an administrator.
        self.patch(access, 'sees_people', lambda user=None: (user or f.session.user) == 'owner@x')
        self.real_paid = m.exc._paid
        self.patch(m.exc, '_paid', lambda employee, day: False)  # payroll not done unless a test says so
        self.records, self.alert_store, self.alert_writes = {}, {}, []
        self.entries, self.singles, self.saved_entries, self.attendance, self.locked = {}, {}, [], {}, []
        self.newest = {}  # P332: an entry's row as the locking read sees it, when newer than the plain one
        self.employees = {'EMP-1': None}
        f.enqueue = lambda *a, **k: None
        f.UniqueValidationError = type('UniqueValidationError', (Exception,), {})

        def get_value(doctype, filters=None, fields=None, as_dict=False, **kw):
            if doctype == ALERT:
                row = next((d for d in self.alert_store.values() if matches(d, filters)), None)
                return Row(name=row['name'], status=row.get('status')) if row else None
            if doctype == EXCEPTION and isinstance(filters, dict):
                return next((n for n, d in self.exceptions.items() if matches(d, filters)), None)
            if doctype == EXCEPTION and isinstance(filters, str) and isinstance(fields, str):
                return (self.exceptions.get(filters) or {}).get(fields)
            if doctype == 'Attendance':
                return self.attendance.get(filters)
            if doctype == 'Field Site':
                return 'PROJ-1'
            if doctype == 'Employee':
                return self.employees.get(filters)
            if doctype == 'User':
                return 1
            if doctype == 'Field Attendance Entry':
                return Row(self.entries.get(filters) or {})
            return None

        def get_all(doctype, filters=None, pluck=None, fields=None, **kw):
            if doctype == 'Has Role':
                roles = set(filters['role'][1])
                return [u for u, held in f.roles.items() if held & roles]
            if doctype == EXCEPTION:
                return [Row(d) for d in self.exceptions.values() if matches(d, filters)]
            if doctype == RECORD:
                return [Row(d) for d in self.records.values() if matches(d, filters)]
            if doctype == 'Field Attendance Entry':  # P332: the plain read of the employees before a batch locks
                return [Row(d) for d in self.entries.values() if matches(d, filters)]
            return []

        def sql(query, values=None, **kw):
            self.locked.append((query, values) if values is not None else (query,))
            if query.startswith('SELECT employee FROM'):  # P332: the entry's employee, read under its lock
                name = values[0]
                return [((self.newest.get(name) or self.entries[name]).get('employee'),)] if name in self.entries else []
            if query.startswith('SELECT verification_flagged'):  # P332: the locking read of an entry's warnings
                name = values[0]
                return [Row(self.newest.get(name) or self.entries[name])] if name in self.entries else []

        def get_doc(arg, name=None):
            if isinstance(arg, dict):
                if arg.get('doctype') == RECORD:
                    return Record(arg, _store=self.records)
                if arg.get('doctype') == ALERT:
                    return Record(arg, _store=self.alert_store, _written=self.alert_writes)
                return Record(arg, _store=self.exceptions, flags=types.SimpleNamespace(field_service=False))
            if arg == EXCEPTION:
                return self.exceptions[name]
            if arg == ALERT:
                return self.alert_store[name]
            raise LookupError(name)

        def set_value(doctype, name, field, value=None, **kw):
            store = {RECORD: self.records, ALERT: self.alert_store}.get(doctype, self.exceptions)
            values = field if isinstance(field, dict) else {field: value}
            store[name].update(values)
            if doctype == RECORD and 'open_key' in values and values['open_key'] is None:
                store[name]['closed'] = True

        f.db = types.SimpleNamespace(
            get_value=get_value, exists=lambda doctype, name=None: (
                name in self.exceptions if doctype == EXCEPTION and isinstance(name, str)
                else any(matches(d, name) for d in self.exceptions.values())
                if doctype == EXCEPTION
                else any(matches(d, name) for d in self.records.values()) if doctype == RECORD else False),
            get_singles_dict=lambda doctype, cast=False: dict(self.singles),
            set_value=set_value,
            savepoint=lambda name: None, rollback=lambda **k: None, sql=sql)
        f.get_all, f.get_doc = get_all, get_doc
        f.db.escape = lambda value: f"'{value}'"
        # P159: the project managers of SITE-1 hold the approver role; the HR Exec of SITE-1 holds HR User; the HR
        # Heads hold HR Manager. The approval screen is the real one (its settings in self.singles).
        from erpnext_drive_integrations.custom_hr import access, teams
        pms = lambda: sorted(u for u, held in f.roles.items() if 'Field Attendance Approver' in held)
        self.patch(teams, 'is_project_manager', lambda site, user: site == 'SITE-1' and user in pms())
        self.patch(teams, 'site_project_managers', lambda site: pms() if site == 'SITE-1' else [])
        self.patch(teams, 'hr_heads', lambda: sorted(u for u, held in f.roles.items() if 'HR Manager' in held))
        self.patch(teams, 'is_hr_exec', lambda site, user: site == 'SITE-1' and 'HR User' in f.roles.get(user, set()))
        self.patch(teams, 'hr_exec_sites', lambda user: ['SITE-1'] if 'HR User' in f.roles.get(user, set()) else [])
        self.patch(access, 'member_site_ids', lambda user, role=None: ['SITE-1'] if user in pms() else [])
        self.patch(access, 'project_manager_anywhere', lambda user: user in pms())
        s = m.service
        self.patch(s, 'require_user', lambda: f.session.user)
        self.patch(m.exc, 'require_user', lambda: f.session.user)
        self.patch(s, 'lock_entry_for_submission', lambda name: self.entries[name])
        # #457 review: site-aware; a project manager approves SITE-1, and SITE-2 only when a test says so.
        self.approves_site2 = set()
        self.patch(s, 'approval_access', lambda doc, user: user.startswith('pm') and (
            doc.get('site') == 'SITE-1' or (doc.get('site') == 'SITE-2' and user in self.approves_site2)))
        self.patch(s, 'save', lambda doc: self.saved_entries.append(dict(doc)))
        self.patch(s, 'notify', lambda user, title, entry=None: self.bells.append((user, title, entry and entry.name)))
        self.patch(s, 'lock_employee', lambda employee: None)
        self.patch(s, 'existing_attendance', lambda doc: None)
        self.patch(s, 'hr_attendance', lambda doc: (doc.__setitem__('state', 'Approved'),
                                                    doc.__setitem__('attendance', 'ATT-1')))
        self.patch(s, 'lock_doc', lambda doctype, name: self.exceptions[name] if doctype == EXCEPTION
                   else self.entries[name])

    def tearDown(self):
        for module, name, value in reversed(self.patched):
            setattr(module, name, value)

    def patch(self, module, name, value):
        self.patched.append((module, name, getattr(module, name)))
        setattr(module, name, value)

    def real_guards(self):
        """The real guards.py, imported on the fakes; every worker has a team (Field Worker Assignment)."""
        from unittest import mock
        document = types.ModuleType('frappe.model.document')
        document.Document = object
        utils = sys.modules['frappe.utils']
        stubs = {'frappe.model': types.ModuleType('frappe.model'), 'frappe.model.document': document}
        patcher = mock.patch.dict(sys.modules, stubs)
        patcher.start()
        self.addCleanup(patcher.stop)
        for name in ('nowdate', 'add_days'):
            if not hasattr(utils, name):
                self.patch(utils, name, lambda *a: None)
        sys.modules.pop('erpnext_drive_integrations.custom_hr.guards', None)
        self.addCleanup(sys.modules.pop, 'erpnext_drive_integrations.custom_hr.guards', None)
        from erpnext_drive_integrations.custom_hr import guards
        base = self.frappe.db.exists
        self.patch(self.frappe.db, 'exists', lambda doctype, filters=None, *a, **k:
                   True if doctype == 'Field Worker Assignment' else base(doctype, filters, *a, **k))
        return guards

    def entry(self, name='FAE-1', state='Submitted', **more):
        doc = Row(doctype='Field Attendance Entry', name=name, state=state, site='SITE-1', project='PROJ-1',
                  employee='EMP-1', employee_name='Asha Worker', attendance_date=date(2026, 11, 30),
                  captured_by='sup@x', responsible_supervisor='sup@x', verification_required=0, verified_by=None,
                  revision=2, review_remarks='', attendance=None, **more)
        self.entries[name] = doc
        return doc

    def code(self, call):
        self.frappe.local.response.clear()
        try:
            call()
        except (Refused, PermissionError, LookupError, self.m.domain.RuleError) as error:
            return getattr(error, 'code', None) or self.frappe.local.response.get('code')
        return None

    def refused(self, call):
        """True when the call is refused, with or without a code."""
        try:
            call()
        except (Refused, PermissionError, LookupError, self.m.domain.RuleError):
            return True
        return False

    def rejected(self, name='FAE-1', remarks=''):
        self.entry(name)
        self.frappe.session.user = 'pm@x'
        return self.m.service.review_entry(name, 'Reject', remarks)


class HrClosedNotice(Base):
    """P325 (owner and MD, 21 December 2026): a day closed at the rejection as the supervisor's mistake tells the HR
    Heads and the site's HR Execs, who may still record it before payroll; once, silently, and never failing the
    rejection."""

    def setUp(self):
        super().setUp()
        f, rows = self.frappe, self.frappe.get_all
        # The HR Execs of SITE-1: every HR User (as `teams.is_hr_exec` in Base); hrx2@x is on the row but not HR.
        f.roles['hrx2@x'] = {'Employee'}
        # SITE-2's HR Exec is hrb@x (HR User too, but no HR Exec of SITE-1).
        f.roles['hrb@x'] = {'HR User'}
        execs = {'SITE-1': ['hrx@x', 'hrx2@x'], 'SITE-2': ['hrb@x']}
        self.patch(f, 'get_all', lambda doctype, filters=None, pluck=None, **kw: (
            list(execs.get(filters.get('parent'), []))
            if doctype == 'Field Site Member' and filters.get('team_role') == 'HR Exec'
            else rows(doctype, filters=filters, pluck=pluck, **kw)))
        from erpnext_drive_integrations.custom_hr import teams
        self.patch(teams, 'is_hr_exec', lambda site, user: user in execs.get(site, []) and 'HR User' in f.roles.get(user, set()))
        self.errors, self.rolled = [], []
        self.patch(f, 'log_error', lambda *a, **kw: self.errors.append(kw.get('title')))
        self.patch(f.db, 'rollback', lambda **kw: self.rolled.append(kw.get('save_point')))

    def told(self):
        """[(user, reason, state, subject)] of the HR notices, and [(user, exception)] of their bells."""
        text = self.m.rules.HR_CLOSED_TEXT
        notes = sorted((r['user'], r.get('reason'), r.get('state'), r.get('subject')) for r in self.records.values()
                       if r.get('kind') == 'inform')
        return notes, sorted((u, n) for u, t, n in self.bells if t == text)

    def reject(self, name='FAE-1', cause='Supervisor'):
        self.entry(name)
        self.frappe.session.user = 'pm@x'
        return self.m.service.review_entry(name, 'Reject', '', cause=cause)

    def test_the_hr_heads_and_the_sites_hr_execs_are_told_once(self):
        name = self.reject()['exception']
        text = self.m.rules.HR_CLOSED_TEXT
        notes, bells = self.told()
        self.assertEqual(notes, [('hr@x', 'supervisor_mistake', 'Closed', text), ('hrx@x', 'supervisor_mistake', 'Closed', text)],
                         'not the rejecting PM, the HR Head who is a PM (pmhr@x), nor an HR Exec row without HR')
        self.assertEqual(bells, [('hr@x', name), ('hrx@x', name)])
        self.assertEqual(self.raised, [], 'no admin alert')
        self.m.service.review_entry('FAE-1', 'Reject', '', cause='Supervisor')
        self.assertEqual(self.told(), (notes, bells), 'a repeated Reject tells nobody again')

    def test_each_sites_hr_exec_is_told_also_when_another_site_has_a_problem_that_day(self):
        self.entry('FAE-A')
        self.frappe.session.user = 'pm@x'
        self.m.service.review_entry('FAE-A', 'Reject', '')  # SITE-1: an open problem for the worker that day
        self.entry('FAE-B')['site'] = 'SITE-2'
        self.approves_site2.add('pm@x')  # the project manager of both sites
        self.m.service.review_entry('FAE-B', 'Reject', '', cause='Supervisor')
        # P325 (owner, 22 December 2026): the notice and record_day look at this exception, so SITE-1's open problem
        # no longer hides SITE-2's HR Exec. Never SITE-1's HR Exec.
        self.assertEqual([n[0] for n in self.told()[0]], ['hr@x', 'hrb@x'])

    def test_the_one_who_rejected_gets_no_bell_for_their_own_rejection(self):
        self.frappe.roles['pmhead@x'] = {'HR Manager'}  # an HR Head who may reject here (approval_access) and is no PM
        self.entry()
        self.frappe.session.user = 'pmhead@x'
        self.m.service.review_entry('FAE-1', 'Reject', '', cause='Supervisor')
        notes, bells = self.told()
        self.assertNotIn('pmhead@x', [n[0] for n in notes] + [b[0] for b in bells])
        self.assertIn('hr@x', [b[0] for b in bells])

    def test_the_people_it_is_about_are_not_told(self):
        self.employees['EMP-1'] = 'hr@x'  # the worker is the HR Head
        self.reject()
        self.assertEqual([n[0] for n in self.told()[0]], ['hrx@x'])

    def test_other_causes_no_cause_and_a_later_close_tell_hr_nothing(self):
        for n, cause in enumerate(('Process', 'Technical', 'Other', None)):
            self.reject(f'FAE-{n}', cause)
        name = self.exceptions[self.m.exc.exception_of('FAE-3')].name
        self.frappe.session.user = 'pm@x'
        self.m.exc.review(name, 'Supervisor', None, 'Closed')
        self.assertEqual(self.told(), ([], []))

    def test_nothing_after_that_days_payroll(self):
        self.patch(self.m.exc, '_paid', lambda employee, day: True)
        self.reject()
        self.assertEqual(self.told(), ([], []))

    # Owner, 22 December 2026 (#225): "The HR Heads are told when no HR Exec of that site may record the day."

    def heads(self):
        """Whom the notice of an open problem reached: the Inbox (silent information) and the bell."""
        text = self.m.rules.HR_HEADS_TEXT
        rows = [r for r in self.records.values() if r.get('subject') == text]
        self.assertEqual({(r.get('kind'), r.get('reason')) for r in rows} - {('inform', None)}, set())
        return sorted(r['user'] for r in rows), sorted(u for u, t, _ in self.bells if t == text)

    def test_the_hr_heads_are_told_of_an_open_problem_only_when_no_hr_exec_of_the_site_may_record(self):
        for name, cause in (('FAE-1', None), ('FAE-2', 'Technical')):
            self.reject(name, cause)
            self.assertEqual(self.heads(), ([], []), 'hrx@x may record it and is told with the project managers')
        self.entries['FAE-1']['captured_by'] = 'hrx@x'  # the site's only HR Exec marked the worker that day
        for name, cause in (('FAE-3', None), ('FAE-4', 'Technical')):  # Open, and Under review
            with self.subTest(cause):
                self.records.clear(), self.bells.clear()
                for _ in range(2):  # a repeated Reject tells nobody again
                    self.reject(name, cause) if name not in self.entries else self.m.service.review_entry(
                        name, 'Reject', '', cause=cause)
                    self.assertEqual(self.heads(), (['hr@x'], ['hr@x']), 'not the HR Head who is a project manager')

    def test_a_site_without_an_hr_exec_or_whose_hr_exec_lost_the_role(self):
        self.entry('FAE-1')['site'] = 'SITE-9'
        self.frappe.session.user = 'pm@x'
        self.patch(self.m.service, 'approval_access', lambda doc, user: user.startswith('pm'))  # SITE-9 too
        self.m.service.review_entry('FAE-1', 'Reject', '')
        self.assertEqual(self.heads()[0], ['hr@x'], 'no HR Exec at all')
        self.records.clear(), self.bells.clear()
        self.frappe.roles['hrx@x'] = {'Employee'}
        self.reject('FAE-2', None)
        self.assertEqual(self.heads()[0], ['hr@x'])

    def test_the_first_hr_exec_who_may_record_ends_the_asking(self):
        from erpnext_drive_integrations.custom_hr import teams
        self.frappe.roles['hrx2@x'] = {'HR User'}
        asked, allows = [], self.m.exc.allows_hr_attendance
        self.patch(self.m.exc, 'allows_hr_attendance', lambda e, d, user, *a, **kw: asked.append(user) or allows(e, d, user, *a, **kw))
        self.patch(teams, 'hr_heads', lambda: self.fail('the HR Heads are not asked'))
        self.reject('FAE-1', None)
        self.assertEqual((asked, self.errors), (['hrx2@x'], []))

    def test_a_second_hr_exec_of_the_site_who_may_record_is_enough(self):
        self.frappe.roles['hrx2@x'] = {'HR User'}
        self.entry('FAE-0')['captured_by'] = 'hrx@x'
        self.reject('FAE-1', None)
        self.assertEqual(self.heads(), ([], []))

    def test_not_an_hr_head_who_marked_the_worker_nor_without_a_worker_nor_after_payroll(self):
        self.frappe.roles['hrx@x'] = {'Employee'}
        self.entry('FAE-0')['captured_by'] = 'hr@x'
        self.reject('FAE-1', None)
        self.assertEqual(self.heads(), ([], []), 'who marked the worker cannot record the day')
        self.entries.clear()
        self.m.exc.open_for_capture(Row(name='FFC-1', site='SITE-1', attendance_date=date(2026, 11, 30),
                                        captured_by='sup@x', remarks='Blurred'), 'pm@x')
        self.assertEqual(self.heads(), ([], []), 'a capture that names nobody: no day to record')
        self.patch(self.m.exc, '_paid', lambda employee, day: True)
        self.reject('FAE-2', None)
        self.assertEqual((self.heads(), self.errors), (([], []), []))

    def test_a_failure_to_tell_the_hr_heads_leaves_the_rejection_saved(self):
        self.frappe.roles['hrx@x'] = {'Employee'}
        notify = self.notices.notify

        def broken(users, kind, *a, **kw):
            if kind == 'inform':
                raise RuntimeError('notification service down')
            return notify(users, kind, *a, **kw)
        self.patch(self.notices, 'notify', broken)
        made = []
        self.patch(self.frappe.db, 'savepoint', made.append)
        self.assertEqual(self.reject('FAE-1', None)['state'], 'Rejected')
        self.assertIn('hr_closed_notice', made)
        self.assertEqual((self.rolled, len(self.errors)), (['hr_closed_notice'], 1), 'its writes undone, logged')

    def test_a_failure_to_tell_leaves_the_rejection_saved(self):
        def broken(*a, **kw):
            raise RuntimeError('notification service down')
        self.patch(self.notices, 'notify', broken)
        answer = self.reject()
        self.assertEqual((answer['state'], self.exceptions[answer['exception']].state), ('Rejected', 'Closed'))
        self.assertEqual((self.rolled, len(self.errors)), (['hr_closed_notice'], 1), 'its writes undone, logged')

    def test_reject_all_makes_one_notice_per_day_and_person(self):
        for n in range(3):
            self.entry(f'FAE-{n}')
        self.m.service.review_many(['FAE-0', 'FAE-1', 'FAE-2'], 'Reject', '', cause='Supervisor')
        notes = self.told()[0]
        self.assertEqual(([n[0] for n in notes].count('hr@x'), [n[0] for n in notes].count('hrx@x')), (3, 3))

    def test_the_text_names_nobody(self):
        text = self.m.rules.HR_CLOSED_TEXT
        for name in NAMES + ('SITE-1', 'PROJ-1', '2026'):
            self.assertNotIn(name, text)


class DrawnZoneAfterARejection(Base):
    """P298 (owner, 22 December 2026): a rejected check-in no longer confirms a zone drawn on the map; asked once, for
    the entry rejected, by either way of rejecting, and a failure of it leaves the rejection as it is."""
    def setUp(self):
        super().setUp()
        from erpnext_drive_integrations.custom_hr import site_zones
        self.asked, self.logged = [], []
        self.patch(site_zones, 'unconfirm_rejected', lambda entry, user: self.asked.append((entry, user)))
        self.patch(self.frappe, 'log_error', lambda **k: self.logged.append(k.get('title')))

    def test_a_rejection_asks_and_an_approval_does_not(self):
        self.rejected()
        self.assertEqual(self.asked, [('FAE-1', 'pm@x')])
        self.m.service.review_entry('FAE-1', 'Reject')
        self.assertEqual(self.asked, [('FAE-1', 'pm@x')] * 2, 'a new rejection request asks again')
        self.entry('FAE-2')
        self.m.service.review_entry('FAE-2', 'Approve')
        self.assertEqual(len(self.asked), 2)

    def test_hr_rejecting_a_check_in_away_from_the_site_asks_too(self):
        self.patch(self.m.service, 'may_confirm_away', lambda site, user: user == 'hr@x')
        for name, decision in (('FAE-1', 'Reject'), ('FAE-2', 'Approve')):
            self.entry(name, hr_confirmation_required=1, entry_type='Self').captured_by = 'pm@x'
            self.frappe.session.user = 'hr@x'
            self.m.service.hr_confirm(name, decision)
        self.m.service.hr_confirm('FAE-1', 'Reject')
        self.assertEqual(self.asked, [('FAE-1', 'hr@x')] * 2, 'and again for a new request')

    def test_a_failure_is_logged_and_the_rejection_stands(self):
        from erpnext_drive_integrations.custom_hr import site_zones

        def broken(entry, user):
            raise RuntimeError('zone')
        self.patch(site_zones, 'unconfirm_rejected', broken)
        self.assertEqual(self.rejected()['state'], 'Rejected')
        self.assertEqual(self.logged, [self.m.service.ZONE_KEPT])

        def no_savepoint(name):
            raise RuntimeError('no savepoint')
        self.patch(self.frappe.db, 'savepoint', no_savepoint)
        self.assertEqual(self.rejected('FAE-2')['state'], 'Rejected')
        self.assertEqual(self.logged, [self.m.service.ZONE_KEPT, self.m.exc.HR_NOT_TOLD, self.m.service.ZONE_KEPT],
                         'also when there is no savepoint; nor does the notice to HR stop it')


class DrawnZoneEndToEnd(Base):
    """P298: the entry is rejected through service.review_entry and the zone it confirmed changes, with nothing between
    them replaced."""
    def test_rejecting_the_check_in_leaves_the_zone_not_confirmed(self):
        from erpnext_drive_integrations.custom_hr import site_zones
        logged = []
        self.patch(self.frappe, 'log_error', lambda **k: logged.append(k.get('title')))
        zone = Record(dict(name='Z1', site='SITE-1', source='drawn', status='Approved', site_confirmed=1,
                           confirmed_by='pm@x', confirmed_on='2026-11-30', confirmed_how='check_in',
                           confirmed_entry='FAE-1', proposed_by='pm@x', proposed_on='2026-11-29'),
                      _store={}, flags=types.SimpleNamespace(field_service=False))
        real, rows = self.frappe.get_doc, self.frappe.get_all
        self.frappe.get_doc = lambda arg, name=None, **k: zone if arg == site_zones.ZONE else real(arg, name)
        self.frappe.get_all = lambda doctype, *a, **k: (['Z1'] if matches(zone, k['filters']) else []) \
            if doctype == site_zones.ZONE else rows(doctype, *a, **k)
        self.rejected('FAE-9')
        self.assertEqual((zone.site_confirmed, logged), (1, []), 'another entry')
        self.assertEqual(self.rejected('FAE-1')['state'], 'Rejected')
        self.assertEqual(logged, [])
        self.assertEqual((zone.site_confirmed, zone.confirmed_by, zone.confirmed_how, zone.confirmed_entry, zone.status),
                         (0, None, None, None, 'Approved'))


class NoReturn(Base):
    def test_return_is_refused_and_changes_nothing(self):
        self.entry()
        self.assertEqual(self.code(lambda: self.m.service.review_entry('FAE-1', 'Return', 'Fix it')), 'return_off')
        self.assertEqual((self.saved_entries, self.exceptions), ([], {}))
        self.assertEqual(self.entries['FAE-1'].state, 'Submitted')

    def test_return_is_refused_in_a_batch_too(self):
        self.entry('FAE-1')
        results = self.m.service.review_many(['FAE-1'], 'Return', 'Fix it')
        self.assertEqual((results[0]['ok'], results[0]['code']), (False, 'refused'))
        self.assertEqual(self.saved_entries, [])

    def test_save_site_no_longer_takes_the_setting(self):
        api = (HR / 'api.py').read_text(encoding='utf-8')
        self.assertNotIn('return_for_correction', api)
        self.assertFalse(hasattr(self.m.service, 'return_allowed'))

    def test_an_old_returned_entry_can_still_be_corrected(self):
        self.assertIsNone(self.code(lambda: self.m.domain.may_correct('Self', 'a@x', 'a@x', 'Returned', 'fixed')))


class DecisionCodes(Base):
    """P158 (S4): every refusal of review, verify and review_many carries a code the app can tell apart."""

    def test_a_changed_entry_answers_changed_at_the_top(self):
        self.entry()
        self.frappe.session.user = 'pm@x'
        self.frappe.local.response.clear()
        with self.assertRaises(Changed):
            self.m.service.review_entry('FAE-1', 'Approve', '', revision=1)
        self.assertEqual(self.frappe.local.response.get('code'), 'changed')
        self.assertEqual(self.saved_entries, [])

    def test_the_other_refusals_of_review(self):
        s = self.m.service
        self.frappe.session.user = 'pm@x'
        self.entry('FAE-1', state='Draft')
        self.assertEqual(self.code(lambda: s.review_entry('FAE-1', 'Approve')), 'not_ready')
        self.entry('FAE-2', state='Verified').verified_by = 'pm@x'
        self.assertEqual(self.code(lambda: s.review_entry('FAE-2', 'Approve')), 'own_record')
        self.entry('FAE-3').captured_by = 'pm@x'
        self.assertEqual(self.code(lambda: s.review_entry('FAE-3', 'Approve')), 'own_record')
        self.frappe.session.user = 'sup2@x'
        self.entry('FAE-4')
        self.assertEqual(self.code(lambda: s.review_entry('FAE-4', 'Approve')), 'not_approver')
        self.frappe.session.user = 'pm@x'
        self.entry('FAE-5')
        self.patch(s, 'existing_attendance', lambda doc: 'ATT-9')
        self.assertEqual(self.code(lambda: s.review_entry('FAE-5', 'Approve')), 'attendance_exists')
        self.assertEqual(self.code(lambda: s.review_remarks('x' * 2001, 'Approve')), 'remarks_too_long')
        self.assertEqual(self.code(lambda: s.review_many([], 'Approve')), 'selection_size')

    def test_the_refusals_of_verify(self):
        s = self.m.service
        self.frappe.session.user = 'eng@x'
        self.entry('FAE-1', state='Pending Verification')
        self.patch(s, 'can_verify', lambda doc, user: False)
        self.assertEqual(self.code(lambda: s.verify_entry('FAE-1', 'Verify')), 'not_allowed')
        self.patch(s, 'can_verify', lambda doc, user: True)
        self.assertEqual(self.code(lambda: s.verify_entry('FAE-1', 'Verify', '', 1)), 'changed')
        self.entry('FAE-2', state='Submitted')
        self.assertEqual(self.code(lambda: s.verify_entry('FAE-2', 'Verify')), 'not_pending')
        self.assertEqual(self.saved_entries, [])

    def test_each_entry_of_a_batch_carries_the_rules_own_code_too(self):
        s = self.m.service
        self.frappe.session.user = 'pm@x'
        self.entry('FAE-1', state='Draft')
        self.entry('FAE-2')
        self.entry('FAE-3')
        results = s.review_many(['FAE-1', {'name': 'FAE-2', 'revision': 1}, 'FAE-3'], 'Approve')
        self.assertEqual([(r['ok'], r['code'], r.get('rule')) for r in results],
                         [(False, 'refused', 'not_ready'), (False, 'changed', 'changed'), (True, 'done', None)],
                         '`code` stays what older apps know; `rule` says which rule')
        self.assertNotIn('code', self.frappe.local.response, 'never at the top of a batch')


    def test_an_entry_outside_every_zone_is_not_approved_in_a_batch(self):
        # P215: it is opened and approved on its own; the batch skips it with its code and changes nothing of it.
        s = self.m.service
        self.frappe.session.user = 'pm@x'
        self.entry('FAE-1', outside_zones=1)
        self.entry('FAE-2')
        results = s.review_many(['FAE-1', 'FAE-2'], 'Approve')
        self.assertEqual([(r['name'], r['ok'], r['code'], r.get('skipped')) for r in results],
                         [('FAE-1', False, 'review_one_by_one', True), ('FAE-2', True, 'done', None)])
        self.assertEqual(self.entries['FAE-1']['state'], 'Submitted')
        self.assertEqual(s.review_entry('FAE-1', 'Approve')['state'], 'Approved', 'on its own it is approved')
        self.assertEqual([(r['ok'], r['code'], r.get('skipped')) for r in s.review_many(['FAE-1'], 'Approve')],
                         [(True, 'done', None)], 'a repeat still gets the repeat answer')

    def test_a_check_out_away_from_the_site_is_not_approved_in_a_batch(self):
        # P313 (owner, 20 Dec 2026): `checkout_outside_fence` is skipped like `outside_zones` and approved on its own.
        s = self.m.service
        self.frappe.session.user = 'pm@x'
        self.entry('FAE-1', checkout_outside_fence=1)
        self.entry('FAE-2')
        results = s.review_many(['FAE-1', 'FAE-2'], 'Approve')
        self.assertEqual([(r['name'], r['ok'], r['code'], r.get('rule'), r.get('skipped')) for r in results],
                         [('FAE-1', False, 'review_one_by_one', 'review_one_by_one', True), ('FAE-2', True, 'done', None, None)])
        self.assertEqual(self.entries['FAE-1']['state'], 'Submitted')
        self.assertEqual(s.review_many(['FAE-1'], 'Reject')[0]['code'], 'done', 'a batch rejection is not held back')
        self.entry('FAE-3', checkout_outside_fence=1)
        self.assertEqual(s.review_entry('FAE-3', 'Approve')['state'], 'Approved', 'on its own it is approved')

    def test_approvals_sends_every_warning_field_the_app_reads(self):
        # P313: the app's WARNING_FIELDS (SheetReview.kt) are all in `approvals`, so its warnings are known.
        import pathlib, re
        root = pathlib.Path(__file__).parents[1]
        app = (root / 'mobile-native/core/src/main/kotlin/com/example/erp/core/SheetReview.kt').read_text(encoding='utf-8')
        fields = re.findall(r'"(\w+)"', re.search(r'WARNING_FIELDS = listOf\((.*?)\)', app, re.S).group(1))
        api = (root / 'erpnext_drive_integrations/custom_hr/api.py').read_text(encoding='utf-8')
        source = re.sub(r'#.*', '', api[api.index('def approvals('):][:3000].split('\n@frappe')[0])
        self.assertEqual([f for f in fields if f"'{f}'" not in source], [])

    def test_a_non_approver_in_a_batch_is_refused_not_skipped(self):
        s = self.m.service
        self.frappe.session.user = 'sup2@x'
        self.entry('FAE-1', outside_zones=1)
        result, = s.review_many(['FAE-1'], 'Approve')
        # The approver rule answers first, as for any entry (P158: code `refused`, rule `not_approver`); the skip,
        # which would tell the entry is outside every zone, is never reached.
        self.assertEqual((result['ok'], result['code'], result['rule'], result.get('skipped')),
                         (False, 'refused', 'not_approver', None), result)
        self.assertEqual(self.entries['FAE-1']['state'], 'Submitted')

    def test_each_entry_may_carry_its_own_decision(self):
        # P315 (owner, 20 Dec 2026): approve these and reject those under one request; the entry's decision wins.
        s = self.m.service
        self.frappe.session.user = 'pm@x'
        for name in ('FAE-1', 'FAE-2', 'FAE-3'):
            self.entry(name)
        results = s.review_many([{'name': 'FAE-1', 'revision': 2, 'decision': 'Approve'},
                                 {'name': 'FAE-2', 'revision': 2, 'decision': 'Reject'}, 'FAE-3'], 'Approve')
        self.assertEqual([(r['name'], r['ok'], r['state']) for r in results],
                         [('FAE-1', True, 'Approved'), ('FAE-2', True, 'Rejected'), ('FAE-3', True, 'Approved')])
        self.assertTrue(results[1].get('exception'), 'a rejection in a batch opens its exception, as on its own')

    def test_without_any_decision_an_entry_is_refused_alone(self):
        s = self.m.service
        self.frappe.session.user = 'pm@x'
        self.entry('FAE-1')
        self.entry('FAE-2')
        results = s.review_many([{'name': 'FAE-1', 'revision': 2}, {'name': 'FAE-2', 'revision': 2, 'decision': 'Approve'}])
        self.assertEqual([(r['ok'], r['code']) for r in results], [(False, 'refused'), (True, 'done')])
        self.assertEqual(self.entries['FAE-1']['state'], 'Submitted')

    def test_a_zone_entry_may_be_rejected_in_a_batch_but_not_approved(self):
        s = self.m.service
        self.frappe.session.user = 'pm@x'
        self.entry('FAE-1', outside_zones=1)
        self.entry('FAE-2', outside_zones=1)
        results = s.review_many([{'name': 'FAE-1', 'decision': 'Reject'}, {'name': 'FAE-2', 'decision': 'Approve'}])
        self.assertEqual([(r['ok'], r['code']) for r in results], [(True, 'done'), (False, 'review_one_by_one')])
        self.assertEqual(self.entries['FAE-2']['state'], 'Submitted')

    def test_a_non_approver_rejecting_an_entry_of_a_batch_is_refused(self):
        # Review of P315: a decision per entry changes nothing of who may decide; a Reject is refused like an Approve.
        s = self.m.service
        self.frappe.session.user = 'sup2@x'
        self.entry('FAE-1')
        result, = s.review_many([{'name': 'FAE-1', 'revision': 2, 'decision': 'Reject'}])
        self.assertEqual((result['ok'], result['code'], result['rule']), (False, 'refused', 'not_approver'), result)
        self.assertEqual(self.entries['FAE-1']['state'], 'Submitted')

    def test_a_list_with_an_entry_of_another_site_is_refused_whole_and_changes_nothing(self):
        # The owner's agent, 20 Dec 2026: with `site`, one site per call is checked on the server too; the caller also
        # approves SITE-2, so the list is refused whole.
        s = self.m.service
        self.frappe.session.user = 'pm@x'
        self.approves_site2.add('pm@x')
        self.entry('FAE-1')
        self.entry('FAE-2')['site'] = 'SITE-2'
        call = lambda: s.review_many([{'name': 'FAE-1', 'revision': 2, 'decision': 'Reject'},
                                      {'name': 'FAE-2', 'revision': 2, 'decision': 'Approve'}], site='SITE-1')
        self.assertEqual(self.code(call), 'mixed_sites')
        self.assertEqual([self.entries[n]['state'] for n in ('FAE-1', 'FAE-2')], ['Submitted', 'Submitted'])
        self.assertEqual(self.saved_entries, [])
        self.assertEqual(self.exceptions, {}, 'no rejection opened anything')
        # The right site, or no site (an older app): decided as before.
        self.assertEqual([r['code'] for r in s.review_many([{'name': 'FAE-1', 'revision': 2, 'decision': 'Approve'}], site='SITE-1')], ['done'])
        self.assertEqual([r['code'] for r in s.review_many([{'name': 'FAE-2', 'revision': 2, 'decision': 'Approve'}])], ['done'])

    def test_an_entry_of_a_site_the_caller_does_not_approve_is_refused_alone(self):
        # #457 review, the main case: pm@x approves SITE-1 only; a SITE-1 sheet carrying a SITE-2 entry decides the
        # rest and refuses that one alone (`not_approver`), never `mixed_sites`, which would tell where it is.
        s = self.m.service
        self.frappe.session.user = 'pm@x'
        self.entry('FAE-1')
        self.entry('FAE-2')['site'] = 'SITE-2'
        self.entry('FAE-3')
        results = s.review_many([{'name': n, 'revision': 2, 'decision': 'Approve'} for n in ('FAE-1', 'FAE-2', 'FAE-3')],
                                site='SITE-1')
        self.assertEqual([(r['name'], r['ok'], r.get('rule')) for r in results],
                         [('FAE-1', True, None), ('FAE-2', False, 'not_approver'), ('FAE-3', True, None)])
        self.assertEqual(self.entries['FAE-2']['state'], 'Submitted')

    def test_with_a_site_an_entry_without_one_and_a_missing_one_are_each_refused_alone(self):
        s = self.m.service
        self.frappe.session.user = 'pm@x'
        self.entry('FAE-1')
        self.entry('FAE-2')['site'] = None
        results = s.review_many([{'name': 'FAE-1', 'revision': 2, 'decision': 'Approve'},
                                 {'name': 'FAE-2', 'revision': 2, 'decision': 'Approve'}], site='SITE-1')
        self.assertEqual([(r['name'], r['ok'], r.get('rule')) for r in results],
                         [('FAE-1', True, None), ('FAE-2', False, 'not_approver')])
        self.assertEqual(self.entries['FAE-2']['state'], 'Submitted')
        self.entry('FAE-1')
        # A missing entry passes the site check and is refused on its own (as Frappe's "not found" would be).
        def lock(name):
            if name not in self.entries:
                raise self.frappe.ValidationError('Field Attendance Entry FAE-404 not found')
            return self.entries[name]
        self.patch(s, 'lock_entry_for_submission', lock)
        result = s.review_many([{'name': 'FAE-1', 'revision': 2, 'decision': 'Approve'}, {'name': 'FAE-404', 'decision': 'Approve'}], site='SITE-1')
        self.assertEqual([(r['name'], r['ok']) for r in result], [('FAE-1', True), ('FAE-404', False)])

    def test_the_site_is_read_again_under_the_entrys_lock(self):
        # The list was checked before the loop; an entry moved to another site since is refused on its own (the
        # caller approves both sites; one it does not approve gives `not_approver`, as above).
        s = self.m.service
        self.frappe.session.user = 'pm@x'
        self.approves_site2.add('pm@x')
        self.entry('FAE-1')
        self.entry('FAE-2')
        real = s.lock_entry_for_submission
        def moved(name):
            doc = real(name)
            if name == 'FAE-2':
                doc['site'] = 'SITE-2'
            return doc
        self.patch(s, 'lock_entry_for_submission', moved)
        results = s.review_many([{'name': 'FAE-1', 'revision': 2, 'decision': 'Approve'},
                                 {'name': 'FAE-2', 'revision': 2, 'decision': 'Approve'}], site='SITE-1')
        self.assertEqual([(r['name'], r['ok'], r.get('rule')) for r in results], [('FAE-1', True, None), ('FAE-2', False, 'mixed_sites')])
        # Its own words: this worker, not the whole list.
        self.assertEqual(results[1]['error'], 'This worker moved to another site. Nothing was decided for this worker. Read the sheet again.')
        self.assertEqual(self.code(lambda: s.review_entry('FAE-2', 'Approve', '', 2, site='SITE-1')), 'mixed_sites')

    def test_a_non_approver_hears_not_approver_never_where_an_entry_is(self):
        # #457 review: the site is compared only for entries the caller may approve, and under the lock only after
        # the permission checks, so `mixed_sites` never tells a non-approver that a name exists at another site.
        s = self.m.service
        self.frappe.session.user = 'sup2@x'
        self.entry('FAE-1')['site'] = 'SITE-2'
        result, = s.review_many([{'name': 'FAE-1', 'revision': 2, 'decision': 'Approve'}], site='SITE-1')
        self.assertEqual((result['ok'], result['rule']), (False, 'not_approver'), result)
        self.assertEqual(self.code(lambda: s.review_entry('FAE-1', 'Approve', '', 2, site='SITE-1')), 'not_approver')
        self.assertEqual(self.entries['FAE-1']['state'], 'Submitted')
        self.assertEqual(self.saved_entries, [])

    def test_the_per_entry_form_still_sends_away_entries_one_by_one(self):
        # P313 + P215 with P315's `{name, revision, decision}`: a batch Approve of an entry checked out away from the
        # site, or outside every zone, is skipped (`review_one_by_one`) and nothing of it changes.
        s = self.m.service
        self.frappe.session.user = 'pm@x'
        self.entry('FAE-1', checkout_outside_fence=1)
        self.entry('FAE-2', outside_zones=1)
        self.entry('FAE-3')
        results = s.review_many([{'name': n, 'revision': 2, 'decision': 'Approve'} for n in ('FAE-1', 'FAE-2', 'FAE-3')],
                                site='SITE-1')
        self.assertEqual([(r['name'], r['ok'], r['code'], r.get('skipped')) for r in results],
                         [('FAE-1', False, 'review_one_by_one', True), ('FAE-2', False, 'review_one_by_one', True),
                          ('FAE-3', True, 'done', None)])
        self.assertEqual([self.entries[n]['state'] for n in ('FAE-1', 'FAE-2')], ['Submitted', 'Submitted'])

    def test_a_non_approver_never_learns_that_an_entry_waits_for_hr(self):
        # #457 review: the HR-confirmation refusal comes after the permission checks.
        s = self.m.service
        self.frappe.session.user = 'sup2@x'
        self.entry('FAE-1', checkout_outside_fence=1, hr_confirmation_required=1)
        self.assertEqual(self.code(lambda: s.review_entry('FAE-1', 'Approve', '', 2)), 'not_approver')
        result, = s.review_many([{'name': 'FAE-1', 'revision': 2, 'decision': 'Approve'}])
        self.assertEqual((result['ok'], result['rule']), (False, 'not_approver'), result)
        self.frappe.session.user = 'pm@x'  # the approver still hears that HR decides it
        self.assertEqual(self.code(lambda: s.review_entry('FAE-1', 'Approve', '', 2)), 'not_allowed')
        self.assertEqual(self.saved_entries, [])

    def test_a_check_out_away_from_the_site_never_reaches_a_batch(self):
        # Pins P315 (review): a check-out away sets hr_confirmation_required, which review_entry refuses in a batch
        # (HR or the admin decide it, through hr_confirm); nothing of the entry changes.
        s = self.m.service
        self.frappe.session.user = 'pm@x'
        self.entry('FAE-1', checkout_outside_fence=1, hr_confirmation_required=1)
        for decision in ('Approve', 'Reject'):
            result, = s.review_many([{'name': 'FAE-1', 'revision': 2, 'decision': decision}])
            self.assertEqual((result['ok'], result['code']), (False, 'not_allowed'), result)
        self.assertEqual(self.entries['FAE-1']['state'], 'Submitted')
        self.assertEqual(self.saved_entries, [])

    def test_a_changed_entry_names_who_decided_it(self):
        s = self.m.service
        self.frappe.session.user = 'pm@x'
        self.entry('FAE-1', state='Approved', reviewed_by='pm2@x', reviewed_at=NOW)
        self.patch(s, 'person_name', lambda user: {'pm2@x': 'Pat Manager'}.get(user))
        result, = s.review_many([{'name': 'FAE-1', 'revision': 1, 'decision': 'Reject'}])
        self.assertEqual((result['code'], result['decided_by_name']), ('changed', 'Pat Manager'))


class BatchSafety(Base):
    """P332 (owner, 21 Dec 2026): M1, every warning the app shows keeps an entry out of a batch approval, read on the
    server under the entry's lock; M2, every batch locks in (employee, entry) order and answers in the request's."""

    # W1 to W10 of the plan: (fields set on the entry, the warning field the server names).
    WARNED = [({'verification_flagged': 1}, 'verification_flagged'), ({'location_missing': 1}, 'location_missing'),
              ({'face_chosen_by': 'by_hand'}, 'face_chosen_by'), ({'face_chosen_by': 'picked'}, 'face_chosen_by'),
              ({'hand_photo_check': 'Does not match'}, 'hand_photo_check'),
              ({'hand_photo_check': 'No clear face'}, 'hand_photo_check'),
              ({'captured_by_removed': 1}, 'captured_by_removed'), ({'other_team_mark': 1}, 'other_team_mark'),
              ({'outside_zones': 1, 'outside_fence': 1}, None), ({'outside_fence': 1}, 'outside_fence'),
              ({'checkout_outside_fence': 1}, 'checkout_outside_fence')]

    def setUp(self):
        super().setUp()
        self.frappe.session.user = 'pm@x'
        self.order = []
        s = self.m.service

        def lock(name):  # the real one reads the employee, then locks it; unknown: refused before any lock
            if name not in self.entries:
                s.stop('Attendance entry was not found.', 'not_found')
            self.order.append((self.entries[name].employee, name))
            return self.entries[name]
        self.patch(s, 'lock_entry_for_submission', lock)

    def test_each_warning_keeps_its_entry_out_and_the_rest_goes_through(self):
        s = self.m.service
        for fields, warning in self.WARNED:
            with self.subTest(fields=fields):
                self.entries.clear()
                self.entry('FAE-1', **fields)
                self.entry('FAE-2')
                warned, clean = s.review_many(['FAE-1', 'FAE-2'], 'Approve')
                want = [warning] if warning else ['outside_fence', 'outside_zones']
                self.assertEqual((warned['ok'], warned['code'], warned['rule'], warned['skipped'], warned['warnings']),
                                 (False, 'review_one_by_one', 'review_one_by_one', True, want))
                self.assertEqual((clean['ok'], clean['code'], 'warnings' in clean), (True, 'done', False))
                self.assertEqual(self.entries['FAE-1'].state, 'Submitted')
                self.assertNotIn('warnings', self.frappe.local.response, 'never at the top of a batch')
                self.assertEqual(s.review_entry('FAE-1', 'Approve')['state'], 'Approved', 'on its own it is approved')

    def test_the_zone_and_check_out_sentences_stay(self):
        s = self.m.service
        self.entry('FAE-1', outside_zones=1, outside_fence=1)
        self.entry('FAE-2', checkout_outside_fence=1)
        self.entry('FAE-3', hand_photo_check='Does not match')
        self.assertEqual([r['error'] for r in s.review_many(['FAE-1', 'FAE-2', 'FAE-3'], 'Approve')],
                         ['Outside every zone of the site: open it and approve it on its own.',
                          'Checked out away from the site: open it and approve it on its own.',
                          'This entry has a warning: open it and approve it on its own.'])

    def test_a_photo_without_a_clear_face_is_never_approved_in_a_batch(self):
        # Owner, 22 December 2026 (#457): from any caller, an older app too, in both forms of the call.
        s = self.m.service
        for names, decision in ((['FAE-1', 'FAE-2'], 'Approve'),
                                ([{'name': n, 'revision': 2, 'decision': 'Approve'} for n in ('FAE-1', 'FAE-2')], None)):
            with self.subTest(decision=decision):
                self.entries.clear()
                self.saved_entries.clear()
                self.entry('FAE-1', hand_photo_check='No clear face')
                self.entry('FAE-2')
                before = dict(self.entries['FAE-1'])
                warned, clean = s.review_many(names, decision) if decision else s.review_many(names)
                self.assertEqual((warned['ok'], warned['code'], warned['skipped'], warned['warnings']),
                                 (False, 'review_one_by_one', True, ['hand_photo_check']))
                self.assertEqual(dict(self.entries['FAE-1']), before, 'nothing of it changed')
                self.assertEqual((clean['code'], [d['name'] for d in self.saved_entries]), ('done', ['FAE-2']))
        options = json.loads((HR / 'doctype/field_attendance_entry/field_attendance_entry.json').read_text(encoding='utf-8'))
        stored = next(f['options'] for f in options['fields'] if f['fieldname'] == 'hand_photo_check').split('\n')
        self.assertLessEqual(set(s.WARNING_VALUES['hand_photo_check']), set(stored), 'the values as they are stored')

    def test_what_is_no_warning_is_approved(self):
        s = self.m.service
        for fields in ({'face_chosen_by': 'matched'}, {'hand_photo_check': 'Matches'},
                       {'hand_photo_check': 'Not checked'}, {'hand_photo_check': ''}, {'outside_fence': 0},
                       {'face_registration_unconfirmed': 1}):
            with self.subTest(fields=fields):
                self.entries.clear()
                self.entry('FAE-1', **fields)
                self.assertEqual(s.review_many(['FAE-1'], 'Approve')[0]['code'], 'done')

    def test_a_mixed_batch_answers_each_on_its_own(self):
        s = self.m.service
        self.entry('FAE-1')
        self.entry('FAE-2', location_missing=1)
        self.entry('FAE-3')
        self.entry('FAE-4', state='Draft')
        self.entry('FAE-5', hr_confirmation_required=1)
        results = s.review_many(['FAE-1', 'FAE-2', {'name': 'FAE-3', 'revision': 1}, 'FAE-4', 'FAE-5'], 'Approve')
        self.assertEqual([(r['name'], r['ok'], r['code'], r['rule'] if not r['ok'] else None, r.get('warnings'))
                          for r in results],
                         [('FAE-1', True, 'done', None, None),
                          ('FAE-2', False, 'review_one_by_one', 'review_one_by_one', ['location_missing']),
                          ('FAE-3', False, 'changed', 'changed', None), ('FAE-4', False, 'refused', 'not_ready', None),
                          ('FAE-5', False, 'not_allowed', 'not_allowed', None)])
        self.assertEqual([self.entries[n].state for n in ('FAE-1', 'FAE-2')], ['Approved', 'Submitted'])
        self.assertEqual({'code', 'warnings'} & set(self.frappe.local.response), set())

    def test_a_batch_rejection_of_warned_entries_is_done(self):
        self.entry('FAE-1', hand_photo_check='Does not match')
        self.entry('FAE-2', other_team_mark=1)
        self.assertEqual([r['code'] for r in self.m.service.review_many(['FAE-1', 'FAE-2'], 'Reject')], ['done', 'done'])

    def test_the_newest_row_decides_never_an_older_read(self):
        # The photo check, a background job, marks the entry after the sheet was read and without a new revision.
        self.entry('FAE-1')
        self.newest['FAE-1'] = dict(self.entries['FAE-1'], hand_photo_check='Does not match')
        result, = self.m.service.review_many([{'name': 'FAE-1', 'revision': 2}], 'Approve')
        self.assertEqual((result['code'], result['warnings']), ('review_one_by_one', ['hand_photo_check']))
        query = next(q for q, *v in self.locked if q.startswith('SELECT verification_flagged'))
        self.assertTrue(query.endswith('FOR UPDATE'), query)

    def test_overlapping_approvals_lock_every_employee_first_in_one_order(self):
        # Review (Opus, 21 Dec): each approval inserts an HR Attendance, whose naming series row Frappe's getseries locks
        # (FOR UPDATE) until the end of the request. So every Employee row of a batch is locked first, sorted, before any
        # series or insert; then the entries in (employee, name) order. Worker X owns e1 and e3, worker Y e2.
        s, f = self.m.service, self.frappe
        real_lock_entry = next(v for _, n, v in self.patched if n == 'lock_entry_for_submission')
        get_value = f.db.get_value
        lock = lambda table, key: f.db.sql(f'SELECT name FROM `tab{table}` WHERE name=%s FOR UPDATE', (key,))
        self.patch(f.db, 'get_value', lambda doctype, name=None, field=None, **kw: self.entries[name].employee
                   if (doctype, field) == ('Field Attendance Entry', 'employee') else get_value(doctype, name, field, **kw))
        self.patch(s, 'lock_entry_for_submission', real_lock_entry)  # reads the employee, locks it, then the entry
        self.patch(s, 'lock_doc', lambda doctype, name: (lock(doctype, name), self.entries[name])[1])
        self.patch(s, 'lock_employee', lambda employee: lock('Employee', employee))
        self.patch(s, 'hr_attendance', lambda doc: (lock('Series', 'HR-ATT-'), doc.__setitem__('state', 'Submitted')))
        self.entry('e1').employee = 'EMP-X'
        self.entry('e2').employee = 'EMP-Y'
        self.entry('e3').employee = 'EMP-X'

        def locks(names):
            self.locked.clear()
            self.assertEqual([r['code'] for r in s.review_many(names, 'Approve')], ['done'] * len(names))
            return [(re.search(r'`tab(\w[\w ]*)`', q).group(1), v[0]) for q, v in self.locked if q.endswith('FOR UPDATE')
                    and not q.startswith(('SELECT verification_flagged', 'SELECT employee FROM'))]

        for names, employees, entries in ((['e1', 'e2', 'e3'], ['EMP-X', 'EMP-Y'], ['e1', 'e3', 'e2']),
                                          (['e2', 'e3'], ['EMP-X', 'EMP-Y'], ['e3', 'e2'])):
            with self.subTest(names=names):
                got = locks(names)
                first = len(employees)
                self.assertEqual(got[:first], [('Employee', e) for e in employees], 'every Employee first, sorted')
                self.assertEqual({k for t, k in got[first:] if t == 'Employee'} - set(employees), set(),
                                 'later only rows the batch already holds')
                self.assertGreater(got.index(('Series', 'HR-ATT-')), first, 'the series only after them')
                self.assertEqual([k for t, k in got if t == 'Field Attendance Entry'], entries)

    def test_an_entry_whose_employee_changed_since_the_first_read_is_refused_as_changed(self):
        # Review (Opus, 22 Dec): the Employee rows are locked from a plain read; an entry moved to another employee
        # meanwhile would lock that row out of order. It is refused (`changed`) before its own Employee lock.
        self.entry('e1').employee = 'EMP-X'
        self.entry('e2').employee = 'EMP-Y'
        self.newest['e1'] = dict(self.entries['e1'], employee='EMP-Z')
        moved, kept = self.m.service.review_many(['e1', 'e2'], 'Approve')
        self.assertEqual((moved['ok'], moved['code'], moved['rule']), (False, 'changed', 'changed'))
        self.assertEqual((kept['ok'], kept['code']), (True, 'done'))
        self.assertEqual(self.order, [('EMP-Y', 'e2')], 'the moved entry took no Employee lock of its own')
        self.assertNotIn(('SELECT name FROM `tabEmployee` WHERE name=%s FOR UPDATE', ('EMP-Z',)), self.locked)

    def test_who_may_review_is_checked_before_any_employee_lock(self):
        # Owner's review (22 Dec): permissions first, then the Employee rows; an entry this person may not review
        # locks nothing and is refused as before.
        self.entry('e1').employee = 'EMP-A'
        self.entry('e2').update(employee='EMP-B', captured_by='pm@x')
        self.entry('e3', hr_confirmation_required=1).employee = 'EMP-C'
        self.entry('e4').update(employee='EMP-D', verified_by='pm@x')
        results = self.m.service.review_many(['e1', 'e2', 'e3', 'e4'], 'Approve')
        self.assertEqual([(r['ok'], r['code'], r.get('rule')) for r in results],
                         [(True, 'done', None), (False, 'refused', 'own_record'),
                          (False, 'not_allowed', 'not_allowed'), (False, 'not_allowed', 'own_record')])
        employees = [v[0] for q, v in self.locked if q.startswith('SELECT name FROM `tabEmployee`')]
        self.assertEqual(employees, ['EMP-A'], 'only the entry this person may review')
        self.assertEqual(self.order, [('EMP-A', 'e1')], 'the refused entries took no lock of their own')
        self.assertEqual({'code', 'warnings'} & set(self.frappe.local.response), set())
        self.frappe.session.user = 'sup@x'  # not an approver: nothing is locked at all
        self.locked.clear()
        self.assertEqual({r['rule'] for r in self.m.service.review_many(['e1'], 'Approve')}, {'not_approver'})
        self.assertEqual([q for q, *v in self.locked if 'FOR UPDATE' in q], [])

    def test_a_non_approver_never_learns_that_an_entry_waits_for_hr(self):
        # Owner's review (#477, as #457): the HR-confirmation refusal comes after the permission checks, in the
        # batch's plain-read check and in the single decision alike.
        s = self.m.service
        self.entry('FAE-1', hr_confirmation_required=1)
        self.frappe.session.user = 'sup2@x'
        self.assertEqual(self.code(lambda: s.review_entry('FAE-1', 'Approve', '', 2)), 'not_approver')
        self.locked.clear()
        result, = s.review_many([{'name': 'FAE-1', 'revision': 2}], 'Approve')
        self.assertEqual((result['ok'], result['code'], result['rule']), (False, 'refused', 'not_approver'), result)
        self.assertEqual([q for q, *v in self.locked if 'FOR UPDATE' in q], [], 'refused before any lock')
        self.frappe.session.user = 'pm@x'  # the approver still hears that HR decides it
        self.assertEqual(self.code(lambda: s.review_entry('FAE-1', 'Approve', '', 2)), 'not_allowed')
        self.assertEqual(s.review_many(['FAE-1'], 'Approve')[0]['rule'], 'not_allowed')
        self.assertEqual(self.saved_entries, [])

    def test_who_may_review_is_checked_again_under_the_entry_lock(self):
        # Second review (22 Dec): the plain read's check is not the last word; an entry changed after it (here the
        # approver became its verifier) is refused by the check `review_entry` makes on the locked entry.
        s = self.m.service
        self.entry('e1')
        lock = s.lock_entry_for_submission

        def changed_then_locked(name):
            self.entries[name].verified_by = 'pm@x'
            return lock(name)
        self.patch(s, 'lock_entry_for_submission', changed_then_locked)
        result, = s.review_many(['e1'], 'Approve')
        self.assertEqual((result['ok'], result['code'], result['rule']), (False, 'not_allowed', 'own_record'))
        self.assertEqual(self.entries['e1'].state, 'Submitted')

    def test_the_answer_keeps_the_requests_order(self):
        for name, employee in (('FAE-1', 'EMP-B'), ('FAE-2', 'EMP-A'), ('FAE-3', 'EMP-A')):
            self.entry(name).employee = employee
        results = self.m.service.review_many(['FAE-3', 'FAE-1', 'FAE-2'], 'Approve')
        self.assertEqual([r['name'] for r in results], ['FAE-3', 'FAE-1', 'FAE-2'])
        self.assertEqual([n for _, n in self.order], ['FAE-2', 'FAE-3', 'FAE-1'])

    def test_duplicates_and_unknown_names(self):
        s = self.m.service
        self.entry('FAE-1')
        results = s.review_many(['FAE-1', 'nope', {'name': 'FAE-1', 'revision': 2}], 'Approve')
        self.assertEqual([(r['name'], r['ok'], r['rule'] if not r['ok'] else None) for r in results],
                         [('FAE-1', True, None), ('nope', False, 'not_found')])
        self.assertEqual(self.order, [('EMP-1', 'FAE-1')], 'the unknown name took no lock')
        self.assertEqual(self.code(lambda: s.review_many(['x%d' % i for i in range(201)], 'Approve')), 'selection_size')

    def test_the_server_refuses_exactly_the_warnings_the_app_reads(self):
        # Drift guard: a new warning in the app (SheetReview.WARNING_FIELDS) needs its server rule here too.
        app = (ROOT / 'mobile-native/core/src/main/kotlin/com/example/erp/core/SheetReview.kt').read_text(encoding='utf-8')
        fields = re.findall(r'"(\w+)"', re.search(r'WARNING_FIELDS = listOf\((.*?)\)', app, re.S).group(1))
        self.assertEqual(sorted(self.m.service.BATCH_WARNINGS), sorted(fields))
        # The values too: the app's words for `face_chosen_by` and `hand_photo_check` (Approvals.cautions, Inbox.kt).
        inbox = (ROOT / 'mobile-native/core/src/main/kotlin/com/example/erp/core/Inbox.kt').read_text(encoding='utf-8')
        cautions = inbox[inbox.index('fun cautions('):][:2000]
        chosen = re.findall(r'"(\w+)" ->', cautions[cautions.index('when (page.chosenBy)'):].split('else ->')[0])
        photo = re.findall(r'page\.photoCheck == "([^"]+)"', cautions)
        self.assertEqual({'face_chosen_by': tuple(chosen), 'hand_photo_check': tuple(photo)}, self.m.service.WARNING_VALUES)


class RejectWithoutReason(Base):
    def test_a_rejection_without_a_remark_is_accepted(self):
        answer = self.rejected(remarks='   ')
        self.assertEqual(answer['state'], 'Rejected')
        self.assertEqual(self.saved_entries[-1]['review_remarks'], '')

    def test_remarks_stay_optional_and_limited(self):
        self.assertEqual(self.m.service.review_remarks('', 'Reject'), '')
        self.assertEqual(self.m.service.review_remarks(' Not on site ', 'Reject'), 'Not on site')
        self.assertTrue(self.refused(lambda: self.m.service.review_remarks('x' * 2001, 'Reject')))

    def test_review_remarks_take_no_return_rule_any_more(self):
        self.assertEqual(self.m.service.review_remarks('', 'Return'), '')


class OneExceptionPerEntry(Base):
    def test_a_rejection_opens_one_and_the_answer_names_it(self):
        answer = self.rejected(remarks='Not on site')
        self.assertEqual(len(self.exceptions), 1)
        exc = self.exceptions[answer['exception']]
        self.assertEqual((exc.entry, exc.site, exc.project, exc.employee, exc.captured_by, exc.rejected_by),
                         ('FAE-1', 'SITE-1', 'PROJ-1', 'EMP-1', 'sup@x', 'pm@x'))
        self.assertEqual((exc.state, exc.revision, exc.rejection_remarks, exc.rejected_at), ('Open', 1, 'Not on site', NOW))
        self.assertTrue(exc.flags.field_service, 'written by the service, not through the form')

    def test_a_repeated_reject_answers_the_same_exception_and_opens_no_second(self):
        first = self.rejected()
        bells = len(self.bells)
        again = self.m.service.review_entry('FAE-1', 'Reject', '')
        self.assertEqual((again['state'], again['exception']), ('Rejected', first['exception']))
        self.assertEqual(len(self.exceptions), 1)
        self.assertEqual(len(self.bells), bells, 'nobody is told twice')

    def test_an_entry_that_already_has_one_gets_no_second(self):
        self.rejected()
        self.entry('FAE-1')  # as if the entry were rejected again by another path
        self.m.service.review_entry('FAE-1', 'Reject', '')
        self.assertEqual(len(self.exceptions), 1)

    def test_each_entry_of_a_batch_rejection_opens_its_own(self):
        self.entry('FAE-1')
        self.entry('FAE-2')
        results = self.m.service.review_many(['FAE-1', 'FAE-2'], 'Reject')
        self.assertEqual([r['ok'] for r in results], [True, True])
        self.assertEqual(sorted(d.entry for d in self.exceptions.values()), ['FAE-1', 'FAE-2'])
        self.assertTrue(all(r['exception'] for r in results))

    def test_an_approval_opens_none(self):
        self.entry()
        answer = self.m.service.review_entry('FAE-1', 'Approve')
        self.assertEqual((answer['state'], self.exceptions), ('Approved', {}))
        self.assertNotIn('exception', answer)


class OneTapClose(Base):
    """P316 (owner, 20 December 2026): a cause given with Reject answers the exception; only Supervisor closes it."""

    def test_each_cause_closes_or_stays_open_without_the_action_taken(self):
        r = self.m.rules
        for cause in r.CAUSES:
            if cause in r.NO_FOLLOW_UP:
                self.assertEqual(r.review_change('Open', 'Closed', cause, ''), ('Closed', cause, ''))
            else:
                with self.assertRaises(self.m.domain.RuleError) as error:
                    r.review_change('Open', 'Closed', cause, '')
                self.assertEqual(error.exception.code, 'action_needed')
        self.assertEqual((r.NO_FOLLOW_UP, r.FOLLOW_UP), (('Supervisor',), ('Process', 'Technical', 'Other')))

    def test_supervisor_at_reject_closes_at_once_and_nobody_waits(self):
        self.entry()
        answer = self.m.service.review_entry('FAE-1', 'Reject', '', cause='Supervisor')
        exc = self.exceptions[answer['exception']]
        self.assertEqual((exc.state, exc.cause, exc.reviewed_by, exc.action_taken or '', exc.closed_at_reject),
                         ('Closed', 'Supervisor', 'pm@x', '', 1), 'marked as closed at the rejection')
        self.assertEqual(([i[1] for i in self.inbox], self.raised), (['inform'], []),
                         'nobody waits for a closed one; HR only learns of it (P325)')

    def test_a_follow_up_cause_at_reject_stays_under_review_until_the_action_is_written(self):
        for n, cause in enumerate(('Process', 'Technical', 'Other')):
            self.entry(f'FAE-{n}')
            self.frappe.session.user = 'pm@x'
            name = self.m.service.review_entry(f'FAE-{n}', 'Reject', '', cause=cause)['exception']
            self.assertEqual((self.exceptions[name].state, self.exceptions[name].cause), ('Under review', cause))
            self.assertFalse(self.exceptions[name].closed_at_reject)
            self.assertEqual(self.code(lambda: self.m.exc.review(name, state='Closed')), 'action_needed')
            self.assertEqual(self.m.exc.review(name, action_taken='Fixed', state='Closed')['state'], 'Closed')
        self.assertTrue(self.inbox, 'the reviewers are told of the open ones')

    def test_without_a_cause_nothing_changes(self):
        exc = self.exceptions[self.rejected()['exception']]
        self.assertEqual((exc.state, exc.get('cause'), exc.get('reviewed_by')), ('Open', None, None))

    def test_a_cause_with_approve_or_unknown_is_refused_and_decides_nothing(self):
        self.entry()
        s = self.m.service
        self.assertEqual(self.code(lambda: s.review_entry('FAE-1', 'Approve', cause='Supervisor')), 'cause_not_for_approve')
        self.assertEqual(self.code(lambda: s.review_entry('FAE-1', 'Reject', cause='Weather')), 'cause_unknown')
        self.assertEqual(self.code(lambda: s.review_many(['FAE-1'], 'Approve', cause='Process')), 'cause_not_for_approve')
        self.assertEqual((self.saved_entries, self.exceptions, self.entries['FAE-1'].state), ([], {}, 'Submitted'))

    def test_a_batch_rejection_answers_each_exception(self):
        self.entry('FAE-1')
        self.entry('FAE-2')
        results = self.m.service.review_many(['FAE-1', 'FAE-2'], 'Reject', '', cause='Supervisor')
        self.assertEqual([r['ok'] for r in results], [True, True])
        self.assertEqual({d.state for d in self.exceptions.values()}, {'Closed'})

    def test_a_batch_cause_goes_with_the_calls_reject_and_never_with_an_entrys_own_approve(self):
        # P315 + P316 merged: the cause belongs to the call's Reject; a sheet row that chose Approve is refused on its
        # own (`cause_not_for_approve`), the rest is decided; a cause with no call decision refuses the whole call.
        self.entry('FAE-1')
        self.entry('FAE-2')
        s = self.m.service
        results = s.review_many([{'name': 'FAE-1', 'revision': 2}, {'name': 'FAE-2', 'revision': 2, 'decision': 'Approve'}],
                                'Reject', '', cause='Supervisor', site='SITE-1')
        self.assertEqual([(r['name'], r['ok'], r.get('rule')) for r in results],
                         [('FAE-1', True, None), ('FAE-2', False, 'cause_not_for_approve')])
        self.assertEqual(self.entries['FAE-2'].state, 'Submitted')
        self.assertEqual(self.code(lambda: s.review_many([{'name': 'FAE-2', 'revision': 2, 'decision': 'Reject'}],
                                                         None, '', cause='Supervisor')), 'cause_not_for_approve')

    def test_a_tapped_choice_is_stored_apart_with_who_and_when(self):
        name = self.rejected()['exception']
        x = self.m.exc
        self.assertEqual(self.code(lambda: x.review(name, 'Technical', None, 'Closed', action_choice='Site rule changed')),
                         'action_choice_unknown')
        self.assertEqual(self.code(lambda: x.review(name, 'Other', None, 'Closed', action_choice='Phone replaced')),
                         'action_choice_unknown')
        answer = x.review(name, 'Technical', None, 'Closed', action_choice='Phone replaced')
        exc = self.exceptions[name]
        self.assertEqual((answer['state'], exc.action_taken), ('Closed', 'Phone replaced'), 'the words close it')
        self.assertEqual((exc.action_choice, exc.action_choice_by, exc.action_choice_at), ('Phone replaced', 'pm@x', NOW))

    def test_a_typed_note_stays_the_action_taken_beside_a_choice(self):
        name = self.rejected()['exception']
        self.m.exc.review(name, 'Process', 'Told the gate guard too', 'Closed', action_choice='Supervisor told')
        exc = self.exceptions[name]
        self.assertEqual((exc.action_taken, exc.action_choice), ('Told the gate guard too', 'Supervisor told'))

    def test_a_typed_note_alone_marks_no_choice(self):
        name = self.rejected()['exception']
        self.m.exc.review(name, 'Technical', 'Phone replaced', 'Closed')
        self.assertIsNone(self.exceptions[name].get('action_choice'))

    def test_an_invisible_note_is_no_note(self):
        r = self.m.rules
        # The same rule as the app's Exceptions.blank: private-use characters or combining marks alone are no note.
        for note in ('\u200b', '\u200b\u200c\u200d\ufeff', ' \u2060 ', '\u00ad', '\ue000\uf8ff', '\u0301\u0302'):
            with self.assertRaises(self.m.domain.RuleError) as error:
                r.review_change('Open', 'Closed', 'Technical', note)
            self.assertEqual(error.exception.code, 'action_needed', repr(note))
        self.assertEqual(r.review_change('Open', 'Closed', 'Technical', '\u200bOk')[2], '\u200bOk')
        name = self.rejected()['exception']
        self.assertEqual(self.code(lambda: self.m.exc.review(name, 'Other', '\u200b\u200b', 'Closed')), 'action_needed')

    def test_a_later_cause_clears_the_choice_of_the_earlier_one(self):
        name = self.rejected()['exception']
        x = self.m.exc
        x.review(name, 'Technical', None, 'Under review', action_choice='Phone replaced')
        self.assertEqual(self.exceptions[name].action_choice, 'Phone replaced')
        x.review(name, 'Process', 'Told the site', 'Under review', revision=self.exceptions[name].revision)
        exc = self.exceptions[name]
        self.assertEqual((exc.cause, exc.action_choice, exc.action_choice_by, exc.action_choice_at), ('Process', None, None, None))

    def test_the_desk_form_never_sets_a_choice(self):
        r = self.m.rules
        with self.assertRaises(self.m.domain.RuleError):
            r.fixed_unchanged({}, {'action_choice': 'Phone replaced'})

    def test_a_desk_save_that_leaves_a_choice_as_it_was_is_accepted(self):
        before = {'action_choice': 'Phone replaced', 'action_choice_by': 'pm@x', 'action_choice_at': NOW}
        self.m.rules.fixed_unchanged(before, dict(before))  # no RuleError

    def test_a_second_reject_with_another_cause_keeps_the_first_answer(self):
        self.entry()
        self.frappe.session.user = 'pm@x'
        name = self.m.service.review_entry('FAE-1', 'Reject', '', cause='Supervisor')['exception']
        self.refused(lambda: self.m.service.review_entry('FAE-1', 'Reject', '', cause='Technical'))
        self.assertEqual(self.m.exc.open_for(self.entries['FAE-1'], 'pm@x', 'Technical'), name)
        exc = self.exceptions[name]
        self.assertEqual((len(self.exceptions), exc.state, exc.cause), (1, 'Closed', 'Supervisor'))

    def test_the_answer_names_the_problems_state_also_on_a_repeat(self):
        self.entry()
        self.frappe.session.user = 'pm@x'
        first = self.m.service.review_entry('FAE-1', 'Reject', '', cause='Supervisor')
        self.assertEqual(first['exception_state'], 'Closed')
        again = self.m.service.review_entry('FAE-1', 'Reject', '', cause='Technical')
        self.assertEqual((again['exception'], again['exception_state']), (first['exception'], 'Closed'),
                         'what the server has, not what the repeat asked for')
        self.entry('FAE-2')
        self.assertEqual(self.m.service.review_entry('FAE-2', 'Reject', '', cause='Other')['exception_state'], 'Under review')

    def log_code(self, log, call):
        log.response.clear()
        self.frappe.local.response.clear()
        try:
            call()
        except Exception as error:  # the real log refuses through the fake Frappe
            return getattr(error, 'code', None) or log.response.get('code') or self.frappe.local.response.get('code')
        raise AssertionError('not refused')

    def test_one_request_id_carries_one_answer(self):
        import request_log_site as site
        from erpnext_drive_integrations.custom_hr import api
        log = site.RealLog(self.frappe).start()
        self.addCleanup(log.stop)
        self.entry()
        self.frappe.session.user = 'pm@x'
        rid = 'p316-reject-000000000001'
        first = api.review('FAE-1', 'Reject', '', None, rid, cause='Supervisor')
        again = api.review('FAE-1', 'Reject', '', None, rid, cause='Supervisor')
        self.assertEqual((again.get('repeated'), again['exception']), (True, first['exception']), 'the stored answer')
        self.assertEqual(self.log_code(log, lambda: api.review('FAE-1', 'Reject', '', None, rid, cause='Technical')),
                         'request_id_mismatch')
        self.assertEqual((self.exceptions[first['exception']].state, self.exceptions[first['exception']].cause),
                         ('Closed', 'Supervisor'))
        self.entry('FAE-2')
        name = self.m.service.review_entry('FAE-2', 'Reject', '')['exception']
        rid = 'p316-choice-000000000001'
        answer = api.attendance_exception_review(name, 'Technical', None, 'Closed', 1, rid, action_choice='Phone replaced')
        again = api.attendance_exception_review(name, 'Technical', None, 'Closed', 1, rid, action_choice='Phone replaced')
        self.assertEqual((again.get('repeated'), again['state']), (True, answer['state']))
        self.assertEqual(self.log_code(log, lambda: api.attendance_exception_review(
            name, 'Technical', None, 'Closed', 1, rid, action_choice='App updated')), 'request_id_mismatch')
        self.assertEqual(self.exceptions[name].action_choice, 'Phone replaced')

    def test_a_day_stays_recordable_while_open_or_closed_at_reject_as_the_supervisors_mistake_before_payroll(self):
        r = self.m.rules
        self.assertTrue(all(r.day_recordable(s, None) for s in r.NOT_CLOSED))
        self.assertTrue(r.day_recordable('Closed', 'Supervisor', closed_at_reject=1))
        self.assertFalse(r.day_recordable('Closed', 'Supervisor', closed_at_reject=0), 'closed by a review')
        self.assertFalse(r.day_recordable('Closed', 'Supervisor', closed_at_reject=1, paid=True), 'payroll done')
        for state in r.NOT_CLOSED:
            self.assertFalse(r.day_recordable(state, None, paid=True), f'{state}: never a paid day (#460 review)')
        for cause in (None, 'Process', 'Technical', 'Other'):
            self.assertFalse(r.day_recordable('Closed', cause, closed_at_reject=1), cause)

    def test_payroll_done_is_hr_writes_own_rule(self):
        from erpnext_drive_integrations.custom_hr import hr_writes
        self.patch(hr_writes, 'payroll_done', lambda employee, first, last=None, locked=False: (employee, first))
        self.assertEqual(self.real_paid('EMP-1', date(2026, 11, 30)), ('EMP-1', date(2026, 11, 30)))

    def test_the_desk_form_never_marks_closed_at_reject(self):
        with self.assertRaises(self.m.domain.RuleError):
            self.m.rules.fixed_unchanged({}, {'closed_at_reject': 1})

    def test_hr_may_record_the_day_after_supervisor_at_reject_until_payroll(self):
        self.paid = False
        self.patch(self.m.exc, '_paid', lambda employee, day: self.paid)
        self.entry()
        self.frappe.session.user = 'pm@x'
        self.m.service.review_entry('FAE-1', 'Reject', '', cause='Supervisor')
        day = date(2026, 11, 30)
        self.assertTrue(self.m.exc.allows_hr_attendance('EMP-1', day, 'hr@x'))
        self.paid = True
        self.assertFalse(self.m.exc.allows_hr_attendance('EMP-1', day, 'hr@x'), 'a submitted salary slip covers it')

    def test_the_detail_names_the_follow_up_causes(self):
        name = self.rejected()['exception']
        self.frappe.session.user = 'hr@x'
        detail = self.m.exc.read(name)
        self.assertEqual(detail['follow_up_causes'], ['Process', 'Technical', 'Other'])
        self.assertEqual(detail['action_choices'], {
            'Technical': ['Phone camera cleaned or fixed', 'GPS / location switched on', 'App updated', 'Phone replaced'],
            'Process': ['Site rule changed', 'Supervisor told']})


class Alerts(Base):
    def test_the_project_managers_are_told_with_no_names_and_a_link(self):
        # P159: a rejection's exception is the project manager's (attendance is theirs alone), the one who rejected
        # included; HR is not told, except the project's HR Exec, who records a corrected day (here the site has none,
        # so the HR Head gets the notice of HrClosedNotice).
        answer = self.rejected(remarks='Asha Worker was not on site, Sam Supervisor marked her')
        name = answer['exception']
        told, opened = {user: title for user, title, ref in self.bells if ref == name}, self.m.rules.OPENED_TITLE
        self.assertEqual(told, {'pm@x': opened, 'pmhr@x': opened, 'hr@x': self.m.rules.HR_HEADS_TEXT},
                         'the project managers of the site')
        texts = [title for _, title, ref in self.bells if ref == name]
        source, alert = self.raised[0]
        self.assertEqual((source, alert['severity'], alert['state']), ('custom_hr', 'warning', 'open'))
        self.assertEqual(alert['link'], '/app/field-attendance-exception/' + name)
        self.assertRegex(alert['key'], r'^[a-z0-9._:-]{1,80}$')
        texts += [alert['title'], alert['detail']]
        for text in texts:
            for who in NAMES:
                self.assertNotIn(who, text)
        self.assertIn(name, alert['detail'])

    def test_the_exception_waits_in_the_inbox_of_the_reviewers(self):
        name = self.rejected()['exception']
        users, kind, doctype, docname, more = self.inbox[0]
        # The real notification service gives the person whose action caused it no Inbox item: the project manager
        # who rejected has the exception in their bell and list, the other project manager in the Inbox.
        self.assertEqual((users, kind, doctype, docname), (['pmhr@x'], 'decide', EXCEPTION, name))
        self.assertEqual(more['reason'], 'verify')
        from erpnext_drive_integrations.notifications import rules as notice_rules
        self.assertEqual(notice_rules.about(EXCEPTION), 'attendance', 'the phone says "Attendance waiting"')

    def test_with_the_notification_service_off_the_bell_and_the_alert_still_tell(self):
        self.frappe.conf = {'cloud_features': {'notifications': False}}
        self.rejected()
        self.assertEqual(self.inbox, [])
        self.assertTrue(self.bells and self.raised)

    def test_a_broken_alert_inbox_does_not_undo_the_rejection(self):
        def broken(source, alert):
            raise RuntimeError('inbox down')
        self.patch(self.alerts, 'upsert', broken)
        self.assertEqual(self.rejected()['state'], 'Rejected')
        self.assertEqual(len(self.exceptions), 1)


class Reviewers(Base):
    def setUp(self):
        super().setUp()
        self.name = self.rejected()['exception']

    def as_user(self, user):
        self.frappe.session.user = user

    def test_the_project_manager_reviews_a_rejection_and_hr_only_reads(self):
        # P159 (owner, 1 December 2026): "in the matters of attendance PM is the only authority".
        x = self.m.exc
        for user in ('clerk@x', 'sup@x', 'admin@x'):
            self.as_user(user)
            self.assertEqual(self.code(lambda: x.listing()), 'not_allowed', user)
            self.assertEqual(self.code(lambda: x.read(self.name)), 'not_allowed', user)
            self.assertEqual(self.code(lambda: x.review(self.name, 'Process', 'Fixed')), 'not_allowed', user)
        self.as_user('pm@x')
        self.assertEqual([(r['name'], r['can_review']) for r in x.listing()], [(self.name, True)],
                         'the project manager who rejected reviews it')
        for user in ('hr@x', 'owner@x', 'hrx@x'):
            self.as_user(user)
            self.assertEqual([(r['name'], r['can_review']) for r in x.listing()], [(self.name, False)], user)
            self.assertEqual(self.code(lambda: x.review(self.name, 'Process', 'Fixed')), 'not_allowed', user)
            self.assertTrue(x.has_permission(self.exceptions[self.name], 'read', user))
            self.assertFalse(x.has_permission(self.exceptions[self.name], 'write', user))
        self.assertEqual(x.read(self.name)['causes'], ['Supervisor', 'Process', 'Technical', 'Other'])
        self.as_user('pm@x')
        self.assertEqual(x.review(self.name, 'Process', 'Fixed')['reviewed_by'], 'pm@x')

    def test_the_marker_and_the_worker_themself_never_review_it(self):
        self.employees['EMP-1'] = 'pm@x'
        self.as_user('pm@x')
        self.assertEqual(self.code(lambda: self.m.exc.review(self.name, 'Other', 'x')), 'not_allowed')
        self.employees['EMP-1'] = None
        self.exceptions[self.name]['captured_by'] = 'pmhr@x'
        self.as_user('pmhr@x')
        self.assertEqual(self.code(lambda: self.m.exc.review(self.name, 'Other', 'x')), 'not_allowed')

    def test_who_sees_them_follows_the_sites(self):
        x = self.m.exc
        self.assertEqual(x.query('owner@x'), '')
        self.assertEqual(x.query('admin@x'), '1=0', 'no administrator')
        self.assertEqual(x.query('hr@x'), '', 'the HR Head sees every project')
        self.assertIn("'SITE-1'", x.query('pm@x'))
        self.assertIn("'SITE-1'", x.query('hrx@x'))
        self.assertEqual(x.query('clerk@x'), '1=0')
        other = dict(self.exceptions[self.name], site='SITE-2')
        self.assertFalse(x.may_see(other, 'pm@x'), 'another project')

    def test_there_is_no_review_roles_setting_any_more(self):
        self.singles = {'review_roles': 'Field Supervisor', 'reminder_days': 99}
        self.assertEqual(self.m.exc.settings(), {'reminder_days': 3, 'no_location_review_count': 3})


class Review(Base):
    def setUp(self):
        super().setUp()
        self.name = self.rejected()['exception']
        self.frappe.session.user = 'pm@x'

    def review(self, **kw):
        return self.m.exc.review(self.name, kw.get('cause'), kw.get('action'), kw.get('state'), kw.get('revision'))

    def test_closing_needs_a_cause_and_the_action_taken(self):
        self.assertEqual(self.code(lambda: self.review(state='Closed', action='Retrained')), 'cause_needed')
        self.assertEqual(self.code(lambda: self.review(state='Closed', cause='Technical')), 'action_needed')
        self.assertEqual(self.exceptions[self.name].state, 'Open', 'a refused close changes nothing')
        answer = self.review(state='Closed', cause='Supervisor', action='Retrained the supervisor', revision=1)
        self.assertEqual((answer['state'], answer['cause'], answer['reviewed_by'], answer['revision']),
                         ('Closed', 'Supervisor', 'pm@x', 2))
        self.assertEqual(self.resolved, [(EXCEPTION, self.name)], 'its Inbox items close')
        self.assertEqual(self.raised[-1][1]['state'], 'resolved', 'its admin alert is resolved')

    def test_a_first_review_puts_it_under_review_and_keeps_what_is_not_sent(self):
        self.assertEqual(self.review(cause='Technical')['state'], 'Under review')
        answer = self.review(action='The phone clock was wrong; fixed')
        self.assertEqual((answer['cause'], answer['state']), ('Technical', 'Under review'))
        self.assertEqual(self.review(state='Closed')['state'], 'Closed', 'cause and action recorded before')

    def test_a_closed_exception_is_final(self):
        self.review(state='Closed', cause='Process', action='Changed the shift list')
        self.assertEqual(self.code(lambda: self.review(action='more')), 'exception_closed')

    def test_a_review_on_an_older_revision_is_refused(self):
        self.review(cause='Other')
        self.assertEqual(self.code(lambda: self.review(cause='Process', revision=1)), 'changed')
        self.assertEqual(self.exceptions[self.name].cause, 'Other')

    def test_unknown_values_are_refused(self):
        self.assertEqual(self.code(lambda: self.review(cause='Weather')), 'cause_unknown')
        self.assertEqual(self.code(lambda: self.review(state='Open')), 'state_unknown')
        self.assertEqual(self.code(lambda: self.review(action='x' * 2001)), 'action_too_long')
        self.assertEqual(self.code(lambda: self.m.exc.read('nope')), 'not_found')
        self.assertEqual(self.code(lambda: self.m.exc.listing(state='Maybe')), 'state_unknown')

    def test_the_desk_form_changes_only_the_review(self):
        doc = self.exceptions[self.name]
        before = Row(doc)
        changed = Record(doc, rejected_by='someone@x')
        changed.get_doc_before_save = lambda: before
        changed.is_new = lambda: False
        self.assertTrue(self.refused(lambda: self.m.exc.desk_review(changed)), 'what the rejection wrote is fixed')
        good = Record(doc, cause='Supervisor', action_taken='Talked to the team', state='Closed')
        good.get_doc_before_save = lambda: before
        good.is_new = lambda: False
        self.m.exc.desk_review(good)
        self.assertEqual((good.state, good.reviewed_by, good.revision), ('Closed', 'pm@x', 2))
        no_cause = Record(doc, cause=None, state='Closed')
        no_cause.get_doc_before_save = lambda: before
        no_cause.is_new = lambda: False
        self.assertTrue(self.refused(lambda: self.m.exc.desk_review(no_cause)))
        self.frappe.session.user = 'hr@x'
        self.assertTrue(self.refused(lambda: self.m.exc.desk_review(good)), 'HR cannot decide a rejection (P159)')

    def test_reminders_after_the_set_days(self):
        x = self.m.exc
        self.assertEqual(x.remind(), 0, 'not yet')
        self.exceptions[self.name]['opened_at'] = NOW - timedelta(days=3)
        before = len(self.bells)
        self.assertEqual(x.remind(), 1)
        self.assertEqual(self.exceptions[self.name]['last_reminder_at'], NOW)
        titles = [t for _, t, _ in self.bells[before:]]
        self.assertTrue(titles and all('3 days' in t for t in titles))
        self.assertEqual(x.remind(), 0, 'once every set number of days')
        self.singles = {'reminder_days': 1}
        self.exceptions[self.name]['last_reminder_at'] = NOW - timedelta(days=1)
        self.assertEqual(x.remind(), 1)


class Settings(Base):
    def test_reminder_days_default_and_range(self):
        r = self.m.rules
        self.assertEqual(r.reminder_days(None), 3)
        self.assertEqual(r.reminder_days(''), 3)
        self.assertEqual((r.reminder_days(1), r.reminder_days('14')), (1, 14))
        for bad in (0, 15, 2.5, True, 'x', float('nan'), float('inf')):
            with self.assertRaises(self.m.domain.RuleError, msg=repr(bad)) as caught:
                r.reminder_days(bad)
            self.assertEqual(caught.exception.code, 'reminder_days_range')

    def test_who_reviews_is_no_setting_any_more(self):
        r = self.m.rules
        self.assertEqual(r.settings({}), {'reminder_days': 3, 'no_location_review_count': 3})
        self.assertEqual(r.settings({'review_roles': 'HR Manager'}), {'reminder_days': 3, 'no_location_review_count': 3},
                         'an old value is ignored')
        for gone in ('DEFAULT_REVIEW_ROLES', 'check_review_roles', 'parse_roles', 'NEVER_REVIEW'):
            self.assertFalse(hasattr(r, gone), gone)
        # P159: a rejection is the project manager's; a supervisor review is whom the approval screen names.
        self.assertTrue(r.may_review('pm@x', 'Rejection', True, False))
        self.assertFalse(r.may_review('hr@x', 'Rejection', False, True), 'the screen never gives HR a rejection')
        self.assertTrue(r.may_review('hr@x', 'Supervisor review', False, True))
        self.assertFalse(r.may_review('pm@x', 'Supervisor review', True, False), 'not named on the screen')
        self.assertFalse(r.may_review('pm@x', 'Rejection', True, False, 'pm@x'), 'one of the people it is about')

    def test_the_settings_doctype_ships_the_same_defaults_and_is_checked_on_save(self):
        data = json.loads((HR / 'doctype/field_attendance_exception_settings/'
                                'field_attendance_exception_settings.json').read_text(encoding='utf-8'))
        fields = {f['fieldname']: f for f in data['fields']}
        self.assertEqual((data['issingle'], data['track_changes']), (1, 1))
        self.assertNotIn('review_roles', fields)
        self.assertEqual(data['field_order'], ['reminder_days', 'no_location_review_count'])
        self.assertEqual(int(fields['reminder_days']['default']), self.m.rules.REMINDER_DAYS_DEFAULT)
        self.assertEqual(int(fields['no_location_review_count']['default']), self.m.rules.NO_LOCATION_DEFAULT)
        controller = (HR / 'doctype/field_attendance_exception_settings/'
                           'field_attendance_exception_settings.py').read_text(encoding='utf-8')
        self.assertIn("stored = {s['key']: self.get(s['key']) for s in exception_rules.SETTINGS}", controller)
        self.assertIn('values = exception_rules.settings(stored)', controller)
        self.assertEqual([p['role'] for p in data['permissions'] if p.get('write')], ['System Manager'])
        readme = (HR / 'README.md').read_text(encoding='utf-8')
        self.assertIn('`reminder_days`', readme)
        self.assertIn('`no_location_review_count`', readme)
        self.assertNotIn('`review_roles`', readme)


class Records(unittest.TestCase):
    def test_the_exception_doctype(self):
        data = json.loads((HR / 'doctype/field_attendance_exception/field_attendance_exception.json')
                          .read_text(encoding='utf-8'))
        fields = {f['fieldname']: f for f in data['fields']}
        self.assertEqual((data['module'], data['track_changes']), ('Custom HR', 1))
        self.assertEqual(fields['entry']['unique'], 1, 'one per entry, also in the database')
        self.assertNotIn('reqd', fields['entry'], 'a supervisor review has no entry')
        self.assertEqual((fields['kind']['options'], fields['kind']['default']),
                         ('Rejection\nSupervisor review\nNo-location review\nApproved day cancelled', 'Rejection'))
        from erpnext_drive_integrations.custom_hr import exception_rules
        self.assertEqual(tuple(fields['kind']['options'].split('\n')), exception_rules.KINDS)
        self.assertIn('Approved day cancelled', fields['correction_reason']['depends_on'], "HR's reason shows in the Desk")
        self.assertEqual(fields['attendance_record']['options'], 'Attendance')
        for name in ('kind', 'supervisor', 'window_from', 'window_to', 'hand_marks', 'team_marks',
                     'hand_mark_percent', 'no_location_check_ins', 'opened_at'):
            self.assertEqual(fields[name].get('read_only'), 1, name)
        for name in ('attendance_record', 'correction_reason'):
            self.assertFalse(fields[name].get('read_only'), 'set in the review: ' + name)
        self.assertEqual(fields['cause']['options'], '\nSupervisor\nProcess\nTechnical\nOther')
        self.assertEqual(fields['state']['options'], 'Open\nUnder review\nClosed')
        for name in ('site', 'cause', 'state'):
            self.assertEqual(fields[name].get('in_standard_filter'), 1, name)
        for name in ('entry', 'site', 'project', 'employee', 'captured_by', 'rejected_by', 'rejected_at',
                     'rejection_remarks', 'reviewed_by', 'reviewed_at', 'revision'):
            self.assertEqual(fields[name].get('read_only'), 1, name)
        self.assertEqual(sorted(p['role'] for p in data['permissions']),
                         ['Field Attendance Approver', 'HR Manager', 'HR User', 'System Manager'])
        for p in data['permissions']:
            self.assertFalse(p.get('create') or p.get('delete'), 'only a rejection opens one; nobody deletes one')
        self.assertEqual(set(data['field_order']), set(fields))

    def test_hooks_and_calls(self):
        hooks = (HR / 'hooks.py').read_text(encoding='utf-8')
        for part in ('"Field Attendance Exception": "erpnext_drive_integrations.custom_hr.attendance_exception.query"',
                     'has_permission["Field Attendance Exception"] = '
                     '"erpnext_drive_integrations.custom_hr.attendance_exception.has_permission"',
                     '"erpnext_drive_integrations.custom_hr.attendance_exception.remind"'):
            self.assertIn(part, hooks)
        api = (HR / 'api.py').read_text(encoding='utf-8')
        self.assertIn("@frappe.whitelist(methods=['GET'])\ndef attendance_exceptions(site=None, state=None, kind=None, cancelled_days=None):",
                      api)
        self.assertIn("@frappe.whitelist(methods=['GET'])\ndef attendance_exception_detail(name):", api)
        self.assertIn("@frappe.whitelist(methods=['POST'])\ndef attendance_exception_review(name, cause=None, "
                      "action_taken=None, state=None, revision=None, request_id=None,\n"
                      "                                attendance_record=None, correction_reason=None, action_choice=None):", api)
        self.assertIn("request_log.once('attendance_exception_review', request_id,", api)
        docs = (HR / 'API.md').read_text(encoding='utf-8')
        for call in ('attendance_exceptions', 'attendance_exception_detail', 'attendance_exception_review'):
            self.assertIn(f'### `{call}`', docs)

    def test_the_sops_are_listed_and_say_no_return_and_no_reason(self):
        sops = ROOT / 'docs' / 'sop'
        self.assertTrue((sops / 'attendance-exception-review.md').exists())
        self.assertIn('attendance-exception-review.md', (sops / 'README.md').read_text(encoding='utf-8'))
        approval = (sops / 'attendance-approval.md').read_text(encoding='utf-8')
        self.assertNotIn('Return for correction** appears', approval)




class SupervisorReview(Base):
    """Owner, 1 December 2026: a supervisor who marked many workers by hand opens an exception too."""

    def open(self, **more):
        values = dict(supervisor='sup@x', site='SITE-1', hand_marks=6, team_marks=20, percent=30,
                      window_from=NOW - timedelta(days=7), window_to=NOW)
        values.update(more)
        return self.m.exc.open_supervisor_review(**values)

    def test_it_opens_one_with_no_entry_and_tells_whom_the_screen_names_without_names(self):
        self.frappe.roles['sup@x'] = {'Field Supervisor', 'HR Manager'}
        name = self.open()
        doc = self.exceptions[name]
        self.assertEqual((doc.kind, doc.get('entry'), doc.supervisor, doc.site, doc.project, doc.state),
                         ('Supervisor review', None, 'sup@x', 'SITE-1', 'PROJ-1', 'Open'))
        self.assertEqual((doc.hand_marks, doc.team_marks, doc.hand_mark_percent, doc.opened_at), (6, 20, 30.0, NOW))
        self.assertEqual(self.locked[0][1], ('sup@x',), 'two reviews of one supervisor wait for each other')
        told = {user for user, _, ref in self.bells if ref == name}
        self.assertEqual(told, {'hr@x', 'pm@x', 'pmhr@x'}, 'the screen: either; not the supervisor under review')
        source, alert = self.raised[0]
        self.assertEqual((alert['title'], alert['link']), ('Supervisor review: an exception to review',
                                                           '/app/field-attendance-exception/' + name))
        for text in [t for _, t, _ in self.bells] + [alert['title'], alert['detail']]:
            for who in NAMES:
                self.assertNotIn(who, text)
        self.assertIn('6 of 20', alert['detail'])
        self.assertEqual(self.inbox[0][3], name)

    def test_at_most_one_per_supervisor_in_seven_days(self):
        first = self.open()
        self.assertEqual(self.open(hand_marks=8), first)
        self.assertEqual(len(self.exceptions), 1)
        self.exceptions[first]['opened_at'] = NOW - timedelta(days=7, seconds=1)
        self.assertNotEqual(self.open(), first, 'a new seven days, a new review')
        self.assertNotEqual(self.open(supervisor='other@x'), first)
        self.assertEqual(len(self.exceptions), 3)

    def test_values_that_cannot_be_right_are_refused(self):
        for more in (dict(hand_marks=-1), dict(hand_marks=21), dict(team_marks='x'), dict(percent=101),
                     dict(percent=True), dict(window_from=NOW, window_to=NOW - timedelta(days=1)),
                     dict(supervisor=''), dict(site=None)):
            with self.assertRaises(self.m.domain.RuleError, msg=repr(more)) as caught:
                self.open(**more)
            self.assertEqual(caught.exception.code, 'supervisor_review_invalid')
        self.assertEqual(self.exceptions, {})

    def test_it_is_listed_by_kind_read_and_closed_the_same_way(self):
        name = self.open()
        rejection = self.rejected()['exception']
        self.frappe.session.user = 'hr@x'
        x = self.m.exc
        self.assertEqual([r['name'] for r in x.listing(kind='Supervisor review')], [name])
        self.assertEqual([r['name'] for r in x.listing(kind='Rejection')], [rejection])
        self.assertEqual(self.code(lambda: x.listing(kind='Other')), 'kind_unknown')
        detail = x.read(name)
        self.assertEqual((detail['kind'], detail['entry_details'], detail['supervisor']),
                         ('Supervisor review', None, 'sup@x'))
        self.assertEqual(self.code(lambda: x.review(name, state='Closed', action_taken='Talked to them')),
                         'cause_needed')
        self.assertEqual(self.code(lambda: x.review(name, 'Supervisor', 'x', attendance_record='ATT-1',
                                                    correction_reason='did work')), 'correction_not_for_kind')
        closed = x.review(name, 'Supervisor', 'Retrained on the face check', 'Closed')
        self.assertEqual((closed['kind'], closed['state']), ('Supervisor review', 'Closed'))

    def test_the_supervisor_under_review_never_reviews_it(self):
        self.frappe.roles['sup@x'] = {'Field Supervisor', 'HR Manager'}
        name = self.open()
        self.frappe.session.user = 'sup@x'
        self.assertEqual(self.code(lambda: self.m.exc.review(name, 'Other', 'x')), 'not_allowed')

    def test_the_approval_screen_decides_who_reviews_it(self):
        name = self.open()
        x = self.m.exc
        self.singles = {'supervisor_review_approver': 'HR Head'}
        self.assertTrue(x.may_review(self.exceptions[name], 'hr@x'))
        self.assertFalse(x.may_review(self.exceptions[name], 'pm@x'))
        self.singles = {'supervisor_review_approver': 'Project manager'}
        self.assertFalse(x.may_review(self.exceptions[name], 'hr@x'))
        self.assertTrue(x.may_review(self.exceptions[name], 'pm@x'))
        self.singles = {'supervisor_review_approver': 'Nobody'}
        self.assertTrue(x.may_review(self.exceptions[name], 'pm@x'), 'an unknown value gives way to the default')


class AttendanceAfterRejection(Base):
    """Owner, 1 December 2026: a rejected day is not counted. When HR finds the worker did work, HR records the
    attendance in its own Attendance screen with the reason, and the exception links to it."""

    def setUp(self):
        super().setUp()
        self.name = self.rejected()['exception']
        self.frappe.session.user = 'pm@x'
        self.attendance = {'ATT-1': Row(employee='EMP-1', attendance_date=date(2026, 11, 30), docstatus=1),
                           'ATT-2': Row(employee='EMP-2', attendance_date=date(2026, 11, 30), docstatus=1),
                           'ATT-3': Row(employee='EMP-1', attendance_date=date(2026, 11, 29), docstatus=1),
                           'ATT-4': Row(employee='EMP-1', attendance_date=date(2026, 11, 30), docstatus=2)}

    def link(self, record, reason='The site log shows the worker on duty'):
        return self.m.exc.review(self.name, attendance_record=record, correction_reason=reason)

    def test_the_attendance_of_the_same_employee_and_day_is_linked_with_its_reason(self):
        answer = self.link('ATT-1')
        self.assertEqual((answer['attendance_record'], answer['correction_reason']),
                         ('ATT-1', 'The site log shows the worker on duty'))
        self.assertEqual(self.saved_entries[-1]['state'], 'Rejected', 'the entry itself stays rejected')

    def test_a_wrong_missing_or_cancelled_record_or_no_reason_is_refused(self):
        for record, reason, code in (('ATT-2', 'x', 'attendance_mismatch'), ('ATT-3', 'x', 'attendance_mismatch'),
                                     ('ATT-9', 'x', 'attendance_not_found'), ('ATT-4', 'x', 'attendance_cancelled'),
                                     ('ATT-1', '  ', 'correction_reason_needed'),
                                     ('ATT-1', 'x' * 501, 'correction_reason_too_long')):
            self.assertEqual(self.code(lambda: self.link(record, reason)), code, record)
        self.assertIsNone(self.exceptions[self.name].get('attendance_record'))

    def test_a_draft_is_refused_on_both_callers_and_an_older_link_to_one_keeps_the_exception_open(self):
        # Review of the P325 follow-up (22 December 2026): once the exception is closed nobody may submit the draft.
        self.attendance['ATT-1']['docstatus'] = 0
        self.assertEqual(self.code(lambda: self.link('ATT-1')), 'attendance_not_submitted')
        doc = self.exceptions[self.name]

        def desk(**changes):
            form = Record(doc, **changes)
            before = Row(doc)
            form.get_doc_before_save, form.is_new = (lambda: before), (lambda: False)
            return self.code(lambda: self.m.exc.desk_review(form))
        self.assertEqual(desk(attendance_record='ATT-1', correction_reason='x'), 'attendance_not_submitted')
        doc.update(attendance_record='ATT-1', correction_reason='Linked before this rule')
        close = lambda **k: self.m.exc.review(self.name, cause='Supervisor', state='Closed', **k)
        self.assertEqual(self.code(close), 'attendance_not_submitted')
        self.assertEqual(desk(cause='Supervisor', state='Closed'), 'attendance_not_submitted')
        self.assertEqual(doc['state'], 'Open', 'still open, so HR may submit the draft')
        self.attendance['ATT-5'] = Row(self.attendance['ATT-1'], docstatus=1)
        self.assertIsNone(desk(attendance_record='ATT-5'), 'the link is replaced')
        self.assertIsNone(desk(attendance_record=None), 'or removed')
        self.attendance['ATT-1']['docstatus'] = 1
        self.assertEqual(close()['state'], 'Closed', 'or HR submitted it')

    def test_hr_may_record_that_day_by_hand_while_the_exception_is_open(self):
        x = self.m.exc
        day = date(2026, 11, 30)
        self.assertTrue(x.allows_hr_attendance('EMP-1', day, 'hr@x'), 'the HR Head')
        self.assertTrue(x.allows_hr_attendance('EMP-1', day, 'hrx@x'), 'the HR Exec of the site')
        self.assertFalse(x.allows_hr_attendance('EMP-1', date(2026, 11, 29), 'hr@x'), 'another day')
        self.assertFalse(x.allows_hr_attendance('EMP-2', day, 'hr@x'), 'another worker')
        self.assertFalse(x.allows_hr_attendance('EMP-1', day, 'pm@x'), 'a project manager approves, never records')
        self.assertFalse(x.allows_hr_attendance('EMP-1', day, 'pmhr@x'), 'not even with the HR role')
        self.assertFalse(x.allows_hr_attendance('EMP-1', day, 'admin@x'), 'the admin is no HR')
        self.exceptions[self.name]['state'] = 'Closed'
        self.assertFalse(x.allows_hr_attendance('EMP-1', day, 'hr@x'), 'a closed exception allows nothing more')
        self.paid = False
        self.patch(x, '_paid', lambda employee, day_: self.paid)
        self.exceptions[self.name]['cause'] = 'Supervisor'
        self.assertFalse(x.allows_hr_attendance('EMP-1', day, 'hr@x'), "closed as the supervisor's mistake by a review")
        self.exceptions[self.name]['closed_at_reject'] = 1
        self.exceptions[self.name]['cause'] = 'Technical'
        self.assertFalse(x.allows_hr_attendance('EMP-1', day, 'hr@x'), 'nor with a follow-up cause')
        self.exceptions[self.name]['cause'] = 'Supervisor'
        self.assertTrue(x.allows_hr_attendance('EMP-1', day, 'hr@x'), "P316: closed at the rejection as the supervisor's mistake")
        self.paid = True
        self.assertFalse(x.allows_hr_attendance('EMP-1', day, 'hr@x'), 'not once payroll for that day is done')
        self.paid = False
        self.assertFalse(x.allows_hr_attendance('EMP-1', day, 'pm@x'), 'still never a project manager')
        self.assertFalse(x.allows_hr_attendance('EMP-1', day, 'admin@x'), 'still not the admin')
        guard = (HR / 'guards.py').read_text(encoding='utf-8').split('def validate_attendance(')[1].split('\ndef ')[0]
        self.assertIn('attendance_exception.hr_attendance_refusal(', guard)
        self.assertLess(guard.index('hr_attendance_refusal('), guard.index('frappe.throw('))

    def test_nothing_creates_attendance(self):
        # P243: every call in the module that names Attendance (as an argument, or as a record's doctype) only
        # reads it, except one get_doc in `record_day`, behind the owner's switch, and two in `cancel_day` (P24: the
        # approved day it cancels, and the Half Day it records), all as the signed-in person (never past permissions).
        import ast
        source = (HR / 'attendance_exception.py').read_text(encoding='utf-8')

        def names_attendance(call):
            for arg in list(call.args) + [k.value for k in call.keywords]:
                if isinstance(arg, ast.Constant) and arg.value == 'Attendance':
                    return True
                if isinstance(arg, ast.Dict) and any(isinstance(v, ast.Constant) and v.value == 'Attendance'
                                                     for v in arg.values):
                    return True
            return False

        tree = ast.parse(source)
        for node in tree.body:  # no module-level name for the doctype, which a call could use instead of the text
            if isinstance(node, (ast.Assign, ast.AnnAssign)) and isinstance(node.value, ast.Constant):
                self.assertNotEqual(node.value.value, 'Attendance', ast.unparse(node))
        hr_table = re.compile(r'(?<!Field )\bAttendance\b(?! Entry| Exception)')
        for call in (n for n in ast.walk(tree) if isinstance(n, ast.Call) and ast.unparse(n.func) == 'frappe.db.sql'):
            for text in (n.value for n in ast.walk(call) if isinstance(n, ast.Constant) and isinstance(n.value, str)):
                self.assertIsNone(hr_table.search(text), text)
        made = []
        for function in (n for n in tree.body if isinstance(n, ast.FunctionDef)):
            for call in (n for n in ast.walk(function) if isinstance(n, ast.Call) and names_attendance(n)):
                how = ast.unparse(call.func)
                if how in ('frappe.db.get_value', 'frappe.get_all'):  # reads
                    continue
                self.assertEqual(how, 'frappe.get_doc', function.name)
                made.append(function)
        self.assertEqual([f.name for f in made], ['record_day', 'cancel_day', 'cancel_day'])
        cancel = ast.get_source_segment(source, made[1])
        self.assertLess(cancel.index('_cancel_refusal(doc, user)'), cancel.index("frappe.get_doc('Attendance'"))
        self.assertNotIn('ignore_permissions', cancel)
        body = ast.get_source_segment(source, made[0])
        self.assertLess(body.index('record_day_on()'), body.index("'doctype': 'Attendance'"))
        made_part = body.split("'doctype': 'Attendance'", 1)[1].split('attendance_record = attendance.name', 1)[0]
        self.assertIn('attendance.insert()', made_part)
        self.assertIn('attendance.submit()', made_part)
        self.assertNotIn('ignore_permissions', made_part)
        self.assertNotIn('attendance.flags', body)

    def test_the_desk_form_checks_the_link_too(self):
        doc = self.exceptions[self.name]
        before = Row(doc)
        changed = Record(doc, attendance_record='ATT-2', correction_reason='x')
        changed.get_doc_before_save = lambda: before
        changed.is_new = lambda: False
        self.assertTrue(self.refused(lambda: self.m.exc.desk_review(changed)))
        good = Record(doc, attendance_record='ATT-1', correction_reason='The work log shows it')
        good.get_doc_before_save = lambda: before
        good.is_new = lambda: False
        self.m.exc.desk_review(good)
        self.assertEqual(good.attendance_record, 'ATT-1')


class RecordDay(Base):
    """P243 (R18): HR records the exception's worked day from the key phone, only while the admin switch is on, as
    the signed-in person; or links one already recorded. These fail if the switch is ignored, if a project manager or
    someone outside HR may do it, if a refused call leaves an Attendance or a link, or if no Activity Log is written."""

    def setUp(self):
        super().setUp()
        self.name = self.rejected()['exception']
        self.on, self.made, self.logged = True, [], []
        self.patch(self.m.exc, 'record_day_on', lambda: self.on)
        self.attendance = {'ATT-1': Row(employee='EMP-1', attendance_date=date(2026, 11, 30), docstatus=1)}
        f, base = self.frappe, self.frappe.get_doc
        test = self

        class Attendance(Row):
            def insert(self, **kw):
                test.assertNotIn('ignore_permissions', kw, 'as the signed-in person')
                self['name'] = f'ATT-NEW{len(test.made) + 1}'
                test.made.append(self)
                test.attendance[self['name']] = Row(employee=self['employee'],
                                                    attendance_date=self['attendance_date'], docstatus=0)
                return self

            def submit(self):
                test.attendance[self['name']]['docstatus'] = 1

        def get_doc(arg, name=None):
            if isinstance(arg, dict) and arg.get('doctype') == 'Attendance':
                return Attendance(arg)
            if isinstance(arg, dict) and arg.get('doctype') == 'Activity Log':
                return types.SimpleNamespace(insert=lambda **kw: self.logged.append(arg))
            return base(arg, name)

        self.patch(f, 'get_doc', get_doc)
        base_value = f.db.get_value
        self.employee_locks = []
        self.patch(self.m.service, 'lock_employee', self.employee_locks.append)

        def get_value(doctype, filters=None, fields=None, as_dict=False, **kw):
            if doctype == EXCEPTION and isinstance(filters, str):
                self.assertTrue(kw.get('for_update'), 'the link is read again under the lock')
                return self.exceptions[filters].get(fields)
            if doctype == 'Attendance' and isinstance(filters, dict):
                self.assertTrue(kw.get('for_update'), 'the check for that day locks')
                self.assertEqual(self.employee_locks[-1:], ['EMP-1'], 'the employee is locked before the check')
                name = next((n for n, a in self.attendance.items() if a['employee'] == filters['employee']
                             and a['attendance_date'] == filters['attendance_date'] and a['docstatus'] < 2), None)
                return Row(name=name, docstatus=self.attendance[name]['docstatus']) if name else None
            return base_value(doctype, filters, fields, as_dict, **kw)

        self.patch(f.db, 'get_value', get_value)
        self.attendance = {'ATT-1': Row(employee='EMP-1', attendance_date=date(2026, 11, 29), docstatus=1)}
        f.session.user = 'hrx@x'

    def record(self, status='Present', reason='The site log shows the worker on duty', **kw):
        return self.m.exc.record_day(self.name, status, reason, kw.get('revision', 1), kw.get('attendance_record'))

    def test_hr_records_the_day_and_it_is_linked(self):
        answer = self.record(revision=1)
        self.assertEqual([(a['employee'], a['attendance_date'], a['status']) for a in self.made],
                         [('EMP-1', date(2026, 11, 30), 'Present')])
        self.assertEqual(self.attendance['ATT-NEW1']['docstatus'], 1, 'submitted')
        self.assertEqual((answer['attendance_record'], answer['correction_reason'], answer['revision']),
                         ('ATT-NEW1', 'The site log shows the worker on duty', 2))
        self.assertEqual(answer['state'], 'Open', 'the project manager still reviews it')
        self.assertEqual(self.logged[0]['reference_name'], self.name)
        self.assertEqual(self.logged[0]['user'], 'hrx@x')

    def test_a_day_cancelled_while_this_waited_is_not_recorded(self):
        base = self.frappe.db.get_value  # P24: only the locking read, after the Employee row, shows the cancel
        self.patch(self.frappe.db, 'get_value', lambda doctype, filters=None, fields=None, as_dict=False, **kw:
                   Row(state='Cancelled') if doctype == 'Field Attendance Entry' and kw.get('for_update') and self.employee_locks
                   else base(doctype, filters, fields, as_dict, **kw))
        self.assertEqual(self.code(lambda: self.record(revision=1)), 'not_allowed')
        self.assertEqual((self.made, self.logged, self.exceptions[self.name].get('attendance_record')), ([], [], None))

    def test_an_office_worker_without_an_account_is_saved_as_inactive(self):
        """Only the HR Head links accounts (27 December 2026): until then the record of an office worker is Inactive, and asks for no site."""
        guards = self.real_guards()
        self.patch(guards, 'eligible_supervisor', lambda site, supervisor: False)

        def save(**values):
            doc = Row(name='NEW', is_new=lambda: True, flags=Row(), custom_field_attendance_required=0, date_of_birth='1990-01-02', **values)
            guards.validate_employee(doc)
            return doc['custom_field_attendance_required']
        self.assertEqual(save(status='Inactive', user_id=None), 0)
        self.assertEqual(save(status='Active', user_id='new@x'), 0, 'the HR Head links the account and sets Active in one save')
        with self.assertRaises(Exception) as caught:
            save(status='Active', user_id=None)
        self.assertIn('Field Site and Field Supervisor', str(caught.exception))

    def test_a_slip_submitted_while_this_waited_is_seen_also_without_an_assignment(self):
        # P24 review: a person's own rejected check-in; without a Field Worker Assignment the submit asks nothing.
        exists, guards = self.frappe.db.exists, self.real_guards()
        self.patch(self.frappe.db, 'exists', exists)  # real_guards gives everybody an assignment
        asked, sql = [], self.frappe.db.sql

        def slips(query, values=None, **kw):
            if 'tabSalary Slip' not in query:
                return sql(query, values, **kw)
            asked.append((query.endswith('LOCK IN SHARE MODE'), list(self.employee_locks)))
            return [Row(name='SS-1')]
        self.patch(self.frappe.db, 'sql', slips)
        guards.before_submit_attendance(Row(employee='EMP-1', attendance_date=date(2026, 11, 30), status='Present', flags=Row()))
        self.assertEqual(asked, [], 'the submit does not ask for this person')
        self.assertEqual(self.code(lambda: self.record(revision=1)), 'payroll_done')
        self.assertEqual(asked, [(True, ['EMP-1'])], 'a locking read, after the employee is locked')
        self.assertEqual((self.made, self.logged, self.exceptions[self.name].get('attendance_record')), ([], [], None))

    def test_two_sites_one_day_each_sites_hr_exec_records_their_own(self):
        # P325 (owner, 22 December 2026, #225): "Pass the exception from record_day, and accept any matching exception
        # in the Desk guard." SITE-1 has the open problem of setUp; SITE-2's day was closed at the rejection.
        from erpnext_drive_integrations.custom_hr import teams
        pairs = {('SITE-1', 'hrx@x'), ('SITE-2', 'hrb@x')}
        self.frappe.roles['hrb@x'] = {'HR User'}
        self.patch(teams, 'is_hr_exec', lambda site, user: (site, user) in pairs)
        self.patch(teams, 'hr_exec_sites', lambda user: sorted(s for s, u in pairs if u == user))
        entry = self.entry('FAE-2')
        entry['site'] = 'SITE-2'
        other = self.m.exc.open_for(entry, 'pm@x', 'Supervisor')
        self.assertEqual(self.exceptions[other].state, 'Closed')
        day, x = date(2026, 11, 30), self.m.exc
        self.frappe.session.user = 'hrb@x'
        self.assertEqual(self.code(lambda: self.record(revision=1)), 'not_allowed', "not SITE-1's problem")
        self.assertEqual(x.record_day(other, 'Present', 'The site log shows the worker on duty', 1)['attendance_record'],
                         'ATT-NEW1')
        self.assertEqual([(u, x.allows_hr_attendance('EMP-1', day, u, paid=False)) for u in ('hrx@x', 'hrb@x', 'pm@x')],
                         [('hrx@x', True), ('hrb@x', True), ('pm@x', False)], 'the Desk guard: any matching exception')
        self.assertEqual([x.allows_hr_attendance('EMP-1', day, 'hrb@x', paid=False, exception=n) for n in (self.name, other)],
                         [False, True], 'record_day: that exception only')

    def second_site(self):
        """SITE-2's exception for the same worker and day, beside SITE-1's of setUp (entry FAE-1)."""
        self.entry('FAE-2')['site'] = 'SITE-2'
        return self.m.exc.open_for(self.entries['FAE-2'], 'pm@x')

    def test_a_rejected_face_capture_counts_as_having_marked_the_worker(self):
        # Owner, 22 December 2026 (#225): "A rejected face capture counts as having marked that worker for the own-mark
        # rule." The worker the phone named, or the one the server recognised; both when they differ.
        other, x, day = self.second_site(), self.m.exc, date(2026, 11, 30)
        guards, base = self.real_guards(), self.frappe.db.exists
        taken = dict(state='Rejected', captured_by='hr@x', attendance_date=day, site='SITE-3')
        capture = Row()
        self.patch(self.frappe.db, 'exists', lambda doctype, filters=None, *a, **k: matches(capture, filters)
                   if doctype == 'Field Face Capture' else base(doctype, filters, *a, **k))
        self.frappe.session.user = 'hr@x'
        desk = lambda: guards.validate_attendance(Row(employee='EMP-1', attendance_date=day, status='Present',
                                                      is_new=lambda: True, flags=types.SimpleNamespace(field_service=False)))
        for named in ({'claimed_employee': 'EMP-1'}, {'suggested_employee': 'EMP-1'},
                      {'claimed_employee': 'EMP-2', 'suggested_employee': 'EMP-1'}):
            with self.subTest(named):
                capture.clear(), capture.update(taken, **named)
                self.assertEqual(self.code(lambda: x.record_day(other, 'Present', 'The site log shows them on duty', 1)),
                                 'own_record')
                self.assertEqual(self.code(desk), 'own_record', 'the Desk')
                self.assertFalse(x.read(other)['can_record_day'], 'not offered')
        self.assertEqual(self.made, [])
        for change in ({'state': 'Needs review'}, {'captured_by': 'sup@x'}, {'attendance_date': date(2026, 11, 29)},
                       {'claimed_employee': 'EMP-2'}, {'claimed_employee': None}):
            with self.subTest(change):
                capture.clear(), capture.update(taken, claimed_employee='EMP-1'), capture.update(change)
                self.assertTrue(x.allows_hr_attendance('EMP-1', day, 'hr@x'))

    def test_who_marked_or_verified_the_worker_at_one_site_records_that_day_through_no_exception(self):
        # Review of #484 (22 December 2026): "refuse a person who captured or verified any of that worker's entries on
        # that day, whichever exception they use": the app's call, the offer, the Desk guard and the notice to HR.
        other, x, day = self.second_site(), self.m.exc, date(2026, 11, 30)
        guards = self.real_guards()
        desk = lambda: guards.validate_attendance(Row(employee='EMP-1', attendance_date=day, status='Present',
                                                      is_new=lambda: True, flags=types.SimpleNamespace(field_service=False)))
        record = lambda: x.record_day(other, 'Present', 'The site log shows the worker on duty', 1)
        self.frappe.roles['hr2@x'] = {'HR Manager'}
        for field in ('captured_by', 'verified_by'):
            with self.subTest(field):
                before = self.entries['FAE-1'][field]
                self.entries['FAE-1'][field] = 'hr@x'  # SITE-1's entry; SITE-2's exception names sup@x only
                self.frappe.session.user = 'hr@x'
                self.assertEqual(self.code(record), 'own_record')
                self.assertEqual(self.code(desk), 'own_record', 'the Desk')
                for act in (record, desk):  # the owner's words, 22 December 2026 (#225)
                    with self.assertRaisesRegex(PermissionError, '^You marked or checked this worker on that day, so you '
                                                'cannot record the day yourself. Ask another HR person to record it.$'):
                        act()
                self.assertFalse(x.read(other)['can_record_day'], 'not offered')
                self.exceptions[other].update(state='Closed', cause='Supervisor', closed_at_reject=1)
                self.assertEqual(x.hr_to_tell(self.exceptions[other]), ['hr2@x'], 'nor told')
                self.exceptions[other].update(state='Open', cause=None, closed_at_reject=0)
                self.entries['FAE-1']['attendance_date'] = date(2026, 11, 29)
                self.assertTrue(x.allows_hr_attendance('EMP-1', day, 'hr@x'), 'another day of theirs does not count')
                self.entries['FAE-1'].update(attendance_date=day, employee='EMP-2')
                self.assertTrue(x.allows_hr_attendance('EMP-1', day, 'hr@x'), 'nor another worker')
                self.entries['FAE-1'].update({'employee': 'EMP-1', field: before})
        self.assertEqual(self.made, [])
        self.entries['FAE-1']['captured_by'] = 'hr@x'
        self.frappe.session.user = 'hr2@x'
        self.assertIsNone(self.code(desk), 'another HR person on the Desk')
        self.assertEqual(record()['attendance_record'], 'ATT-NEW1', 'and on the phone')

    def test_record_day_asks_about_its_own_exception_when_another_site_matches(self):
        # hr@x marked the worker in SITE-1's exception: refused there (`own_record`), although
        # SITE-2's exception matches them. Fails when record_day stops passing `exception=`.
        self.second_site()
        self.exceptions[self.name]['captured_by'] = 'hr@x'
        self.frappe.session.user = 'hr@x'
        self.assertTrue(self.m.exc.allows_hr_attendance('EMP-1', date(2026, 11, 30), 'hr@x'), "SITE-2's matches")
        self.assertEqual(self.code(lambda: self.record(revision=1)), 'own_record')
        self.assertEqual(self.made, [])

    def test_hr_who_marked_or_checked_the_rejected_entry_itself_reads_the_owners_sentence(self):
        # Second review, 22 December 2026: the exception names its capturer, so they got `not_allowed` and never the
        # owner's words. Whoever is not HR for the site, a project manager and the worker keep `not_allowed`.
        doc, x, day = self.exceptions[self.name], self.m.exc, date(2026, 11, 30)
        guards = self.real_guards()
        desk = lambda: guards.validate_attendance(Row(employee='EMP-1', attendance_date=day, status='Present',
                                                      is_new=lambda: True, flags=types.SimpleNamespace(field_service=False)))
        words = '^You marked or checked this worker on that day, so you cannot record the day yourself. '
        for field in ('captured_by', 'verified_by'):
            for user in ('hrx@x', 'hr@x'):
                with self.subTest(field, user=user):
                    self.entries['FAE-1'].update(captured_by='sup@x', verified_by=None)
                    self.entries['FAE-1'][field] = user
                    doc['captured_by'] = self.entries['FAE-1']['captured_by']
                    self.frappe.session.user = user
                    for act in (self.record, desk):
                        self.assertEqual(self.code(act), 'own_record')
                        with self.assertRaisesRegex(PermissionError, words):
                            act()
                    self.assertFalse(x.read(self.name)['can_record_day'])
        for user in ('pmhr@x', 'sup@x', 'clerk@x'):
            doc['captured_by'] = user
            self.assertEqual(x.hr_attendance_refusal('EMP-1', day, user), 'not_allowed', user)
        self.assertEqual(self.made, [])

    def test_hrs_own_rejected_face_capture_never_lets_them_record_their_own_day(self):
        # Their own face check-in: they are the worker and the one who marked. The Desk says why; the phone records
        # no rejected face capture's day for anybody.
        doc = self.exceptions[self.name]
        doc.update(entry=None, face_capture='FFC-1', captured_by='hrx@x')
        self.entries.clear()
        self.patch(self.m.exc, 'concerned', lambda d: (d.get('captured_by'), 'hrx@x', None))
        refusal = lambda: self.m.exc.hr_attendance_refusal('EMP-1', date(2026, 11, 30), 'hrx@x')
        self.assertEqual(refusal(), 'own_record')
        self.assertEqual(self.code(self.record), 'not_allowed', 'the phone')
        doc['captured_by'] = 'sup@x'
        self.assertEqual(refusal(), 'not_allowed', 'the worker, marked by someone else')
        self.assertEqual(self.made, [])

    def test_everyone_told_of_a_day_closed_as_the_supervisors_mistake_can_record_it(self):
        # P325: the notice and the permission never drift apart.
        exc = self.exceptions[self.name]
        exc['state'], exc['cause'], exc['closed_at_reject'] = 'Closed', 'Supervisor', 1
        rows = self.frappe.get_all
        self.patch(self.frappe, 'get_all', lambda doctype, filters=None, pluck=None, **kw: (
            ['hrx@x'] if doctype == 'Field Site Member' else rows(doctype, filters=filters, pluck=pluck, **kw)))
        told = self.m.exc.hr_to_tell(exc)
        self.assertEqual(told, ['hr@x', 'hrx@x'])
        for person in told:
            exc['attendance_record'] = None
            self.attendance = {k: v for k, v in self.attendance.items() if not k.startswith('ATT-NEW')}
            self.frappe.session.user = person
            answer = self.record(revision=exc.get('revision'))
            self.assertEqual(answer['attendance_record'], f'ATT-NEW{told.index(person) + 1}', person)

    def test_hr_still_records_the_day_of_a_rejection_closed_as_the_supervisors_mistake(self):
        # P316 (owner, 21 December 2026): "The supervisor's mistake" at Reject closes it at once; HR can still
        # record a day the worker really worked, as before P316. Closed with any other cause: refused as before.
        self.paid = False
        self.patch(self.m.exc, '_paid', lambda employee, day: self.paid)
        exc = self.exceptions[self.name]
        exc['state'], exc['cause'], exc['closed_at_reject'] = 'Closed', 'Other', 1
        self.assertEqual(self.code(lambda: self.record(revision=1)), 'not_allowed')
        exc['cause'], exc['closed_at_reject'] = 'Supervisor', 0
        self.assertEqual(self.code(lambda: self.record(revision=1)), 'not_allowed', 'closed by a review, not at Reject')
        exc['closed_at_reject'] = 1
        self.paid = True
        self.assertEqual(self.code(lambda: self.record(revision=1)), 'payroll_done', 'payroll for that day is done')
        self.assertEqual(self.made, [])
        self.paid = False
        self.frappe.session.user = 'pm@x'
        self.assertEqual(self.code(lambda: self.record(revision=1)), 'not_allowed', 'never a project manager')
        self.frappe.session.user = 'hrx@x'
        answer = self.record(revision=1)
        self.assertEqual((answer['attendance_record'], answer['state']), ('ATT-NEW1', 'Closed'))

    def test_a_paid_day_is_never_offered_or_recorded_even_while_open(self):
        self.paid = True
        self.patch(self.m.exc, '_paid', lambda employee, day: self.paid)
        self.assertFalse(self.m.exc.may_record_day(self.exceptions[self.name], 'hrx@x'), 'not offered')
        self.assertEqual(self.code(lambda: self.record(revision=1)), 'payroll_done')
        self.assertEqual(self.made, [])

    def test_a_paid_day_is_told_only_to_hr_who_may_record(self):
        # #460 review: permission first; a project manager who sees the exception never learns a salary slip covers it.
        self.patch(self.m.exc, '_paid', lambda employee, day: True)
        self.assertTrue(self.m.exc.may_see(self.exceptions[self.name], 'pm@x'), 'sees it')
        self.frappe.session.user = 'pm@x'
        self.assertEqual(self.code(lambda: self.record(revision=1)), 'not_allowed')
        self.frappe.session.user = 'hrx@x'
        self.assertEqual(self.code(lambda: self.record(revision=1)), 'payroll_done')
        self.assertEqual(self.made, [])

    def test_hr_links_a_day_already_recorded(self):
        self.frappe.session.user = 'hr@x'
        self.attendance['ATT-1']['attendance_date'] = date(2026, 11, 30)
        self.assertEqual(self.record(status=None, attendance_record='ATT-1')['attendance_record'], 'ATT-1')
        self.assertEqual(self.made, [])

    def test_a_day_already_recorded_is_offered_never_made_twice(self):
        self.attendance['ATT-1']['attendance_date'] = date(2026, 11, 30)
        self.assertEqual(self.code(self.record), 'attendance_exists')
        self.assertEqual((self.frappe.local.response.get('attendance_record'),
                          self.frappe.local.response.get('attendance_docstatus')), ('ATT-1', 1))
        self.attendance['ATT-1']['docstatus'] = 0
        with self.assertRaises(Refused) as refused:
            self.record()
        self.assertIn('Submit it in HR', str(refused.exception))
        self.assertEqual((self.frappe.local.response.get('code'),
                          self.frappe.local.response.get('attendance_docstatus')), ('attendance_exists', 0))
        self.attendance['ATT-1']['docstatus'] = 2
        self.assertEqual(self.record()['attendance_record'], 'ATT-NEW1', 'a cancelled one does not count')
        self.assertEqual(len(self.made), 1)

    def test_a_draft_is_not_linked(self):
        self.attendance['ATT-1'].update(attendance_date=date(2026, 11, 30), docstatus=0)
        self.assertEqual(self.code(lambda: self.record(status=None, attendance_record='ATT-1')),
                         'attendance_not_submitted')
        self.assertIsNone(self.exceptions[self.name].get('attendance_record'))

    def test_concerned_hr_another_kind_or_a_capture_exception_is_refused(self):
        doc = self.exceptions[self.name]
        doc['captured_by'] = 'hrx@x'
        self.assertEqual(self.code(self.record), 'own_record', 'the HR Exec who marked it')
        doc['captured_by'] = 'sup@x'
        doc['kind'] = 'Supervisor review'
        self.assertEqual(self.code(self.record), 'not_allowed', 'not a rejection')
        doc['kind'] = 'Rejection'
        doc['face_capture'] = 'FFC-1'
        self.assertEqual(self.code(self.record), 'not_allowed', 'the worker is only the server\'s suggestion')
        doc['employee'] = None
        self.assertEqual(self.code(self.record), 'not_allowed', 'no worker named')
        self.assertEqual(self.made, [])

    def test_the_switch_off_refuses_before_anything(self):
        self.on = False
        self.assertEqual(self.code(self.record), 'record_day_off')
        self.assertEqual((self.made, self.exceptions[self.name].get('attendance_record')), ([], None))

    def test_only_hr_of_the_site_never_a_project_manager(self):
        for user in ('pm@x', 'pmhr@x', 'admin@x', 'sup@x', 'clerk@x'):
            self.frappe.session.user = user
            self.assertEqual(self.code(self.record), 'not_allowed', user)
        self.assertEqual(self.made, [])

    def test_refusals_keep_nothing(self):
        cases = ((dict(status='Absent'), 'status_unknown'), (dict(reason='  '), 'correction_reason_needed'),
                 (dict(reason='x' * 501), 'correction_reason_too_long'), (dict(revision=7), 'changed'),
                 (dict(status=None, attendance_record='ATT-9'), 'attendance_not_found'),
                 (dict(revision=None), 'version_needed'), (dict(attendance_record='ATT-1'), 'status_or_record'))
        for kw, code in cases:
            self.assertEqual(self.code(lambda: self.record(**kw)), code, kw)
        self.assertEqual((self.made, self.exceptions[self.name].get('attendance_record')), ([], None))
        self.record()
        self.assertEqual(self.code(lambda: self.record(revision=2)), 'already_linked', 'read again under the lock')
        self.exceptions[self.name]['state'] = 'Closed'
        self.exceptions[self.name]['attendance_record'] = None
        self.assertEqual(self.code(self.record), 'not_allowed', 'a closed exception allows nothing more')

    def test_the_detail_tells_the_app(self):
        self.assertTrue(self.m.exc.read(self.name)['can_record_day'])
        self.frappe.session.user = 'pm@x'
        self.assertFalse(self.m.exc.read(self.name)['can_record_day'])
        self.frappe.session.user = 'hrx@x'
        self.on = False
        self.assertFalse(self.m.exc.read(self.name)['can_record_day'])


class CapturePhoto(Base):
    """P243 (R17): a rejected face capture's photo, for whoever may review its open exception, on the key phone;
    never cached, every view in the Access Log; nothing once the exception is closed."""

    JPEG = b'\xff\xd8\xff\xe0' + b'jpeg'

    def setUp(self):
        super().setUp()
        from erpnext_drive_integrations.custom_hr import admin_tools, face_queue
        self.fq, f = face_queue, self.frappe
        self.exceptions['EXC-9'] = Record(name='EXC-9', kind='Rejection', face_capture='FFC-1', site='SITE-1',
                                          state='Open', employee='EMP-1', captured_by='sup@x', revision=1,
                                          rejected_by='pm@x', _store=self.exceptions)
        self.capture = Row(name='FFC-1', state='Rejected', photo='fq-x.jpg')
        self.phone, self.content, self.views = True, self.JPEG, []
        self.patch(admin_tools, 'require_phone', lambda: None if self.phone else self.m.service.stop(
            'Only your phone can do this.', 'phone_only', PermissionError))
        self.patch(face_queue, 'photo_content', lambda doc: self.content if doc is self.capture else None)
        base_get, base_exists = f.get_doc, f.db.exists
        self.patch(f, 'get_doc', lambda arg, name=None: self.capture if arg == face_queue.QUEUE and name == 'FFC-1'
                   else base_get(arg, name))
        self.patch(f.db, 'exists', lambda doctype, name=None: name == 'FFC-1' if doctype == face_queue.QUEUE
                   else base_exists(doctype, name))
        access = types.ModuleType('frappe.core.doctype.access_log.access_log')
        access.make_access_log = lambda **kw: self.views.append((kw, f.session.user))
        wrappers = types.ModuleType('werkzeug.wrappers')

        class Response:
            def __init__(self, body, status=200, mimetype=None):
                self.body, self.status, self.mimetype, self.headers = body, status, mimetype, {}

        wrappers.Response = Response
        modules = {'frappe.core': types.ModuleType('frappe.core'),
                   'frappe.core.doctype': types.ModuleType('frappe.core.doctype'),
                   'frappe.core.doctype.access_log': types.ModuleType('frappe.core.doctype.access_log'),
                   'frappe.core.doctype.access_log.access_log': access,
                   'werkzeug': types.ModuleType('werkzeug'), 'werkzeug.wrappers': wrappers}
        self.saved_modules = {k: sys.modules.get(k) for k in modules}
        sys.modules.update(modules)
        f.session.user = 'pm@x'

    def tearDown(self):
        for key, module in self.saved_modules.items():
            if module is None:
                sys.modules.pop(key, None)
            else:
                sys.modules[key] = module
        super().tearDown()

    def photo(self, name='EXC-9'):
        return self.m.exc.capture_photo(name)

    def test_the_reviewer_gets_it_streamed_and_logged(self):
        answer = self.photo()
        self.assertEqual((answer.body, answer.mimetype), (self.JPEG, 'image/jpeg'))
        self.assertEqual(answer.headers['Cache-Control'], 'no-store, private')
        self.assertEqual(answer.headers['X-Content-Type-Options'], 'nosniff')
        self.assertTrue(answer.headers['Content-Disposition'].startswith('inline'))
        self.assertEqual(self.views, [(dict(doctype=EXCEPTION, document='EXC-9', method='attendance_exception_photo',
                                            file_type='jpeg'), 'pm@x')])

    def test_nobody_else_and_never_when_closed(self):
        self.phone = False
        self.assertEqual(self.code(self.photo), 'phone_only')
        self.phone = True
        for user in ('hr@x', 'hrx@x', 'sup@x', 'clerk@x', 'admin@x'):
            self.frappe.session.user = user
            self.assertEqual(self.code(self.photo), 'not_allowed', user)
        self.frappe.roles['wk@x'] = {'Field Attendance Approver'}
        self.employees['EMP-1'] = 'wk@x'
        self.frappe.session.user = 'wk@x'
        self.assertEqual(self.code(self.photo), 'not_allowed', 'the worker, even as a project manager')
        self.employees['EMP-1'] = None
        self.frappe.session.user = 'pm@x'
        self.exceptions['EXC-9']['site'] = 'SITE-2'
        self.assertEqual(self.code(self.photo), 'not_allowed', 'another site\'s exception')
        self.exceptions['EXC-9']['site'] = 'SITE-1'
        self.frappe.session.user = 'pm@x'
        self.assertEqual(self.code(lambda: self.photo('nope')), 'not_allowed')
        self.capture['state'] = 'Needs review'
        self.assertEqual(self.code(self.photo), 'not_allowed', 'a waiting capture: face_queue_photo')
        self.capture['state'] = 'Rejected'
        self.exceptions['EXC-9']['state'] = 'Closed'
        self.assertEqual(self.code(self.photo), 'not_allowed')
        self.assertEqual(self.views, [])

    def test_the_project_manager_who_rejected_it_may_open_it(self):
        self.assertEqual(self.exceptions['EXC-9']['rejected_by'], 'pm@x')
        self.assertEqual(self.photo().body, self.JPEG)

    def test_no_photo_without_its_access_log(self):
        def broken(**kw):
            raise RuntimeError('queue down')

        sys.modules['frappe.core.doctype.access_log.access_log'].make_access_log = broken
        with self.assertRaises(RuntimeError):
            self.photo()

    def test_no_photo_once_its_copy_is_gone(self):
        for content in (None, b'not an image'):
            self.content = content
            self.assertEqual(self.code(self.photo), 'no_photo')
        self.assertEqual(self.views, [])

    def test_the_call_counts_views_under_the_face_queue_setting(self):
        api = (HR / 'api.py').read_text(encoding='utf-8')
        call = api.split('def attendance_exception_photo(', 1)[0].rsplit('@frappe.whitelist', 1)[1]
        self.assertIn("(methods=['GET'])", call)
        self.assertIn("@face_settings.limited('queue_photo_per_hour', methods=('GET',))", call)


class EngineerCheck(Base):
    """Owner, 1 December 2026: no send-back in the engineer's check either: Verify, or Flag with a remark; either way
    the entry goes on to the project manager, marked when flagged."""

    def setUp(self):
        super().setUp()
        self.told = []
        self.patch(self.m.service, 'can_verify', lambda doc, user: True)
        self.patch(self.m.service, 'notify_approvers',
                   lambda doc, user, title='Attendance ready for review': self.told.append((doc.name, title)))
        self.frappe.session.user = 'eng@x'
        self.entry(state='Pending Verification')['verification_required'] = 1

    def verify(self, decision, remarks=''):
        return self.m.service.verify_entry('FAE-1', decision, remarks)

    def test_verify_with_or_without_a_remark_goes_on_to_the_project_manager(self):
        answer = self.verify('Verify')
        self.assertEqual((answer['state'], answer['flagged']), ('Verified', False))
        entry = self.entries['FAE-1']
        self.assertEqual((entry.verified_by, entry.verification_method, entry.verification_flagged),
                         ('eng@x', 'Manual', 0))
        self.assertEqual(self.told, [('FAE-1', 'Attendance ready for review')])

    def test_a_flag_needs_a_remark_and_is_marked_for_the_project_manager(self):
        self.assertEqual(self.code(lambda: self.verify('Flag', '  ')), 'reason_needed')
        self.assertEqual(self.entries['FAE-1'].state, 'Pending Verification')
        answer = self.verify('Flag', 'The photo is dark; check the face')
        entry = self.entries['FAE-1']
        self.assertEqual((answer['state'], answer['flagged'], entry.verification_flagged, entry.verification_remarks),
                         ('Verified', True, 1, 'The photo is dark; check the face'))
        self.assertEqual(self.told, [('FAE-1', 'Attendance flagged by the engineer: please review')])
        self.assertEqual(self.verify('Flag', 'again')['state'], 'Verified', 'a repeat answers the same')

    def test_return_is_refused_and_no_path_sets_returned(self):
        self.assertEqual(self.code(lambda: self.verify('Return', 'Fix it')), 'return_off')
        self.assertEqual(self.code(lambda: self.verify('Maybe')), 'decision_unknown')
        self.assertEqual(self.entries['FAE-1'].state, 'Pending Verification')
        for path in (HR / 'service.py', HR / 'face_queue.py', HR / 'face_sync.py', HR / 'api.py'):
            text = path.read_text(encoding='utf-8').replace(' ', '')
            self.assertNotIn("state='Returned'", text, path.name)
            self.assertNotIn("'state':'Returned'", text, path.name)

    def test_the_flag_is_on_the_record_and_in_the_answers(self):
        entry = json.loads((HR / 'doctype/field_attendance_entry/field_attendance_entry.json')
                           .read_text(encoding='utf-8'))
        fields = {f['fieldname']: f for f in entry['fields']}
        for name in ('verification_flagged', 'verification_remarks'):
            self.assertEqual(fields[name].get('read_only'), 1, name)
            self.assertIn(name, entry['field_order'])
        api = (HR / 'api.py').read_text(encoding='utf-8')
        self.assertIn("'verification_flagged','verification_remarks']", api)
        self.assertIn("'hand_photo_mismatch',\n        'verification_flagged',", api)  # approvals, beside P155's fields
        page = (ROOT / 'erpnext_drive_integrations/public/custom_hr/field.js').read_text(encoding='utf-8')
        self.assertIn("decide('Flag')", page)
        self.assertNotIn("decide('Return')", page)


class FirstRegistration(Base):
    """Owner, 1 December 2026: a first face registration waits for the project manager's approval, like a second one;
    until then nothing of it is matched and the worker counts as not registered."""

    def test_a_first_registration_is_named_and_waits(self):
        fs = self.m.face_service
        self.assertEqual(fs.first_or(None, 'EMP-1'), 'first', 'no confirmed face: a first registration')
        self.patch(fs, 'has_confirmed_face', lambda employee: True)
        self.assertIsNone(fs.first_or(None, 'EMP-1'), 'again after a model change, with a face in use: as before')
        self.assertEqual(fs.first_or('reregistration', 'EMP-1'), 'reregistration')

    def test_registering_again_while_the_first_waits_keeps_it_a_first(self):
        fs = self.m.face_service
        self.assertTrue(fs.waiting_first(Row(awaiting_confirmation=1, pending_kind='first')))
        self.assertFalse(fs.waiting_first(Row(awaiting_confirmation=1, pending_kind='reregistration')))
        self.assertFalse(fs.waiting_first(None))
        enrol = (HR / 'face_service.py').read_text(encoding='utf-8').split('def enrol(')[1].split('\ndef ')[0]
        self.assertIn('(FIRST, None) if waiting_first(existing) else checked(', enrol)
        self.assertLess(enrol.index('first_or(kind, worker.name)'), enrol.index('second = kind is not None'))

    def test_only_the_project_manager_of_the_site_decides_never_the_registrar(self):
        # Owner, 1 December 2026 ("4=ok"): every kind (first, second, look-alike, re-registration, after a deletion)
        # is confirmed by the project manager of the worker's site only; never HR, never the registrar.
        fs = self.m.face_service
        self.assertFalse(hasattr(fs, 'PM_ONLY'), 'every kind is the project manager\'s: no list of exceptions')
        self.patch(fs, 'worker_site', lambda employee: 'SITE-1')
        from erpnext_drive_integrations.custom_hr import teams
        self.patch(teams, 'is_project_manager', lambda site, user: user in ('pm@x', 'pmhr@x') and site == 'SITE-1')
        self.patch(fs, 'is_manager', lambda user: user in ('fam@x', 'admin@x'))
        self.frappe.roles = {'hr@x': {'HR Manager'}, 'admin@x': {'System Manager'}}
        for kind in ('first', 'second', 'look_alike', 'reregistration', 'after_deletion', None):
            self.assertTrue(fs.may_confirm('EMP-1', 'pm@x', 'sup@x', kind), kind)
            for other in ('hr@x', 'fam@x', 'admin@x'):
                self.assertFalse(fs.may_confirm('EMP-1', other, 'sup@x', kind), (other, kind))
            self.assertFalse(fs.may_confirm('EMP-1', 'pmhr@x', 'pmhr@x', kind), 'never the person who registered it')
        self.patch(fs, 'worker_site', lambda employee: None)
        for user in ('fam@x', 'hr@x', 'admin@x', 'pm@x'):
            self.assertFalse(fs.may_confirm('EMP-1', user, 'sup@x', 'first'), 'no site: nobody decides')

    def test_the_project_manager_is_told(self):
        fs = self.m.face_service
        told = []
        self.patch(fs, 'worker_site', lambda employee: 'SITE-1')
        self.patch(fs, 'site_approvers', lambda site: ['pm@x'])
        self.patch(fs, 'tell', lambda people, title, *a, **k: told.append((people, title)))
        fs.notify_confirmers('EMP-1', 'sup@x', 'first')
        self.assertEqual(told, [(['pm@x'], 'A first face registration needs your approval')])


class PayrollAtSubmit(Base):
    """#460 review: a field worker's day saved as a draft before payroll and submitted after a salary slip covers it is
    refused at the submit (guards.before_submit_attendance, hooked on Attendance before_submit)."""

    def setUp(self):
        super().setUp()
        self.guards = self.real_guards()
        from erpnext_drive_integrations.custom_hr import hr_writes
        self.paid = False
        self.patch(hr_writes, 'payroll_done', lambda employee, first, last=None, locked=False: self.paid)

    def draft(self, **more):
        doc = Row(dict(doctype='Attendance', employee='EMP-1', attendance_date=date(2026, 11, 30), status='Present'), **more)
        doc['flags'] = types.SimpleNamespace(field_service=False)
        return doc

    def test_a_draft_saved_before_payroll_and_submitted_after_is_refused(self):
        doc = self.draft()
        self.guards.before_submit_attendance(doc)  # before payroll: submitted
        self.paid = True
        self.assertEqual(self.code(lambda: self.guards.before_submit_attendance(doc)), 'payroll_done')

    def test_approved_field_entries_keep_their_own_path(self):  # leave days: DeskDrafts
        self.paid = True
        self.guards.before_submit_attendance(self.draft(custom_field_entry='FAE-1'))

    def test_it_is_hooked_on_submit_and_on_submit_after(self):
        # before_submit, and on_submit as presence_hooks does: a save with ignore_validate skips before_submit.
        line = next(l for l in (HR / 'hooks.py').read_text(encoding='utf-8').splitlines() if l.strip().startswith('"Attendance":'))
        for event in ('before_submit', 'on_submit'):
            self.assertRegex(line, rf'"{event}": \[?"erpnext_drive_integrations\.custom_hr\.guards\.before_submit_attendance"')

    def test_a_worker_who_is_no_field_worker_is_never_refused(self):
        self.paid = True
        self.patch(self.frappe.db, 'exists', lambda doctype, filters=None, *a, **k: False)
        base_value = self.frappe.db.get_value
        self.patch(self.frappe.db, 'get_value', lambda doctype, filters=None, fields=None, *a, **k:
                   0 if (doctype, fields) == ('Employee', 'custom_field_attendance_required') else base_value(doctype, filters, fields, *a, **k))
        self.guards.before_submit_attendance(self.draft(employee='EMP-OFFICE'))  # no refusal


class DeskDrafts(Base):
    """Follow-up of #484 (owner's agent, 22 December 2026): who submits or changes a draft Attendance is asked what its
    creator is asked, and a Half Day with a leave type is a leave day only under an approved leave application."""
    DAY = date(2026, 11, 30)

    def setUp(self):
        super().setUp()
        self.guards = self.real_guards()
        self.m.exc.open_for(self.entry(), 'pm@x')
        self.entries['FAE-1'].update(captured_by='sup@x', verified_by='marker@x')
        self.frappe.roles.update({'marker@x': {'HR Manager'}, 'hr2@x': {'HR Manager'}})
        self.leaves = []
        base_all, base_exists = self.frappe.get_all, self.frappe.db.exists
        self.patch(self.frappe, 'get_all', lambda doctype, *a, **k:
                   [Row(x) for x in self.leaves if self.covers(x, k['filters'])] if doctype == 'Leave Application'
                   else base_all(doctype, *a, **k))
        self.patch(self.frappe.db, 'exists', lambda doctype, *a, **k:
                   doctype == 'DocType' or base_exists(doctype, *a, **k))

    @staticmethod
    def covers(leave, asked):
        day = asked['from_date'][1]
        return (all(leave[f] == asked[f] for f in ('employee', 'docstatus', 'status'))
                and leave['from_date'] <= day <= leave['to_date'])

    def desk(self, user, before=None, new=False, **more):
        """The code of the guard's refusal (`uncoded` without one), None when it lets the save through."""
        doc = Row(dict(doctype='Attendance', employee='EMP-1', attendance_date=self.DAY, status='Present', docstatus=0), **more)
        stored = dict(doc, **(before or {}))
        doc.update(is_new=lambda: new, has_value_changed=lambda f: stored.get(f) != doc.get(f),
                   flags=Row(field_service=more.get('service', False), ignore_validate=more.get('ignore_validate')))
        self.frappe.session.user = user
        try:
            save = lambda: self.guards.validate_attendance(doc)
            return self.code(save) or ('uncoded' if self.refused(save) else None)
        finally:
            self.frappe.session.user = 'hr@x'

    def test_who_marked_the_worker_never_submits_someone_elses_draft(self):
        self.assertEqual(self.desk('marker@x', docstatus=1), 'own_record')
        self.assertIsNone(self.desk('hr2@x', docstatus=1), 'another HR person submits it')
        self.assertEqual(self.desk('pm@x', docstatus=1), 'uncoded', 'nor anyone who may not create it')
        self.assertIsNone(self.desk('marker@x', docstatus=1, service=True), "the approval's own record")

    def test_nor_changes_whose_day_which_day_or_what_it_says(self):
        for before in ({'employee': 'EMP-2'}, {'attendance_date': date(2026, 11, 29)}, {'status': 'Absent'}):
            with self.subTest(before):
                self.assertEqual(self.desk('marker@x', before), 'own_record')
                self.assertIsNone(self.desk('hr2@x', before), 'another HR person changes it')
        self.assertIsNone(self.desk('marker@x', {'late_entry': 1}), 'nothing of the day changed')

    def test_a_draft_submitted_after_payroll_still_says_payroll_done(self):
        # The draft's question leaves payroll out: before_submit_attendance refuses with its own code (PayrollAtSubmit).
        self.patch(self.m.exc, '_paid', lambda employee, day: True)
        self.assertIsNone(self.desk('hr2@x', docstatus=1))
        self.assertEqual(self.desk('hr2@x', new=True), 'uncoded', 'a new one is refused as before')

    def test_a_half_day_with_a_leave_type_needs_an_approved_leave_of_that_day(self):
        half = dict(new=True, status='Half Day', leave_type='Casual Leave')
        leave = dict(name='HR-LAP-1', employee='EMP-1', docstatus=1, status='Approved', half_day=1,
                     half_day_date=self.DAY, from_date=self.DAY, to_date=self.DAY)
        self.assertEqual(self.desk('marker@x', **half), 'own_record', 'no leave application')
        for wrong in ({'docstatus': 0}, {'status': 'Rejected'}, {'employee': 'EMP-2'}, {'to_date': date(2026, 11, 29), 'from_date': date(2026, 11, 29)}):
            with self.subTest(wrong):
                self.leaves = [dict(leave, **wrong)]
                self.assertEqual(self.desk('marker@x', **half), 'own_record')
        self.assertIsNone(self.desk('hr2@x', **half), 'an HR person who may record the day')
        self.leaves = [leave]
        self.assertIsNone(self.desk('hr2@x', **half), 'a leave day needs no problem')

    def test_the_attendance_tool_after_a_cancel_is_asked_like_the_desk(self):
        """The day is unmarked again, so HRMS's tool inserts and submits a new one (v16.60.2, lines 200 to 218)."""
        tool = lambda user, status: (self.desk(user, new=True, status=status)
                                     or self.desk(user, docstatus=1, status=status))
        for status in ('Present', 'Absent', 'Half Day', 'Work From Home'):
            with self.subTest(status):
                self.assertEqual(tool('marker@x', status), 'own_record')
                self.assertIsNone(tool('hr2@x', status), 'another HR person, while the problem is open')
        self.exceptions.clear()
        self.assertEqual(tool('hr2@x', 'Present'), 'uncoded', 'nobody without a problem')

    def test_on_leave_by_hand_without_a_leave_or_a_problem_says_what_to_do(self):
        said = 'No approved leave covers this day. Apply for the leave and have it approved: the day\'s attendance is then made by itself.'
        self.exceptions.clear()
        for status, words in (('On Leave', said), ('Present', 'Approved field attendance must be changed through the '
                                                              'field attendance review process.')):
            doc = Row(employee='EMP-1', attendance_date=self.DAY, status=status, leave_type='Casual Leave', docstatus=0,
                      is_new=lambda: True, flags=Row())
            self.frappe.session.user = 'hr2@x'
            with self.assertRaises(PermissionError) as refusal:
                self.guards.validate_attendance(doc)
            self.assertEqual(str(refusal.exception), words)

    def test_a_half_day_of_leave_made_again_by_hand_follows_the_two_rules(self):
        """Review of P325: cancelled, then made again with its leave type and the other half Present."""
        from erpnext_drive_integrations.custom_hr import hr_writes
        paid = set()
        self.patch(hr_writes, 'payroll_done', lambda employee, first, last=None, locked=False: employee in paid)
        self.leaves = [dict(name='HR-LAP-1', employee='EMP-1', docstatus=1, status='Approved', half_day=1,
                            half_day_date=self.DAY, from_date=self.DAY, to_date=self.DAY)]
        half = dict(status='Half Day', leave_type='Casual Leave', half_day_status='Present')
        ways = {'new': dict(new=True), 'submitted': dict(docstatus=1), 'changed': dict(before={'half_day_status': 'Absent'})}
        for way, how in ways.items():
            with self.subTest(way):
                self.assertEqual(self.desk('marker@x', **how, **half), 'own_record')
                self.assertEqual(self.desk('sup@x', **how, **half), 'own_record')
                self.assertIsNone(self.desk('hr2@x', **how, **half), 'another HR person, before payroll')
        self.assertIsNone(self.desk('marker@x', {'late_entry': 1}, **half), 'nothing of the day changed')
        self.assertIsNone(self.desk('marker@x', docstatus=1, service=True, **half), "the approval's own record")
        paid.add('EMP-1')
        for way, how in ways.items():
            with self.subTest(way, paid=True):
                self.assertEqual(self.desk('hr2@x', **how, **half), 'payroll_done')
        submit = lambda **flags: self.code(lambda: self.guards.before_submit_attendance(
            Row(half, employee='EMP-1', attendance_date=self.DAY, flags=Row(flags))))
        self.assertEqual(submit(), 'payroll_done')
        self.assertIsNone(submit(ignore_validate=True), "Frappe HR's leave approval, as it makes the day")

    def test_on_leave_is_free_of_the_two_rules_only_under_an_approved_leave_of_the_whole_day(self):
        """Owner, 22 December 2026, on #495 (P325)."""
        from erpnext_drive_integrations.custom_hr import hr_writes
        self.patch(hr_writes, 'payroll_done', lambda employee, first, last=None, locked=False: True)
        away = dict(status='On Leave', leave_type='Casual Leave')
        ways = {'new': dict(new=True), 'submitted': dict(docstatus=1), 'changed to it': dict(before={'status': 'Present'})}
        paid = lambda: self.code(lambda: self.guards.before_submit_attendance(
            Row(away, employee='EMP-1', attendance_date=self.DAY)))
        leave = dict(name='HR-LAP-1', employee='EMP-1', docstatus=1, status='Approved', half_day=0, half_day_date=None,
                     from_date=date(2026, 11, 29), to_date=date(2026, 12, 1))
        half = dict(half_day=1, half_day_date=self.DAY)
        for why, leaves in (('none', []), ('cancelled later', [dict(leave, docstatus=2, status='Cancelled')]),
                            ('cancelled, status kept', [dict(leave, docstatus=2)]),
                            ('not approved yet', [dict(leave, docstatus=0, status='Open')]),
                            ("someone else's", [dict(leave, employee='EMP-2')]), ('half of this day', [dict(leave, **half)])):
            self.leaves = leaves
            for way, how in ways.items():
                with self.subTest(why, way=way):
                    self.assertEqual(self.desk('marker@x', **how, **away), 'own_record')
            self.assertIsNone(self.desk('hr2@x', docstatus=1, **away), 'an HR person who may record the day')
            self.assertEqual(paid(), 'payroll_done', why)
        for why, leaves in (('the whole day', [leave]), ('half of another day', [dict(leave, half_day=1, half_day_date=date(2026, 12, 1))]),
                            ('half and whole', [dict(leave, **half), leave])):
            self.leaves = leaves
            for way, how in ways.items():
                with self.subTest(why, way=way):
                    self.assertIsNone(self.desk('marker@x', **how, **away))
            self.assertIsNone(paid(), why)

    def test_a_half_day_without_its_leave_is_checked_for_payroll_too(self):
        from erpnext_drive_integrations.custom_hr import hr_writes
        self.patch(hr_writes, 'payroll_done', lambda employee, first, last=None, locked=False: True)
        doc = Row(employee='EMP-1', attendance_date=self.DAY, status='Half Day', leave_type='Casual Leave')
        self.assertEqual(self.code(lambda: self.guards.before_submit_attendance(doc)), 'payroll_done')
        self.leaves = [dict(name='HR-LAP-1', employee='EMP-1', docstatus=1, status='Approved', half_day=1,
                            half_day_date=self.DAY, from_date=self.DAY, to_date=self.DAY)]
        doc['flags'] = Row(ignore_validate=True)  # a leave approval's own submit
        self.assertIsNone(self.code(lambda: self.guards.before_submit_attendance(doc)))
        self.leaves = []
        self.assertEqual(self.code(lambda: self.guards.before_submit_attendance(doc)), 'payroll_done', 'the flag alone frees nothing')

    def test_the_guides_queries_list_the_drafts_nobody_can_submit(self):
        import sqlite3
        guide = (ROOT / 'docs/guides/field-attendance.md').read_text(encoding='utf-8')
        linked, left = [q for q in guide.split('```sql')[1].split('```')[0].split(';') if 'SELECT' in q]
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.executescript("""
            CREATE TABLE `tabAttendance` (name, employee, attendance_date, status, leave_type, docstatus, custom_field_entry);
            CREATE TABLE `tabEmployee` (name, custom_field_attendance_required);
            CREATE TABLE `tabField Worker Assignment` (employee);
            CREATE TABLE `tabLeave Application` (employee, docstatus, status, from_date, to_date, half_day, half_day_date);
            CREATE TABLE `tabField Attendance Exception` (name, kind, employee, attendance_date, state, cause, closed_at_reject, attendance_record);
            INSERT INTO `tabEmployee` VALUES ('FIELD', 1), ('TEAM', 0), ('OFFICE', 0);
            INSERT INTO `tabField Worker Assignment` VALUES ('TEAM');
            INSERT INTO `tabLeave Application` VALUES ('FIELD', 1, 'Approved', '2026-11-05', '2026-11-05', 1, '2026-11-05'),
                ('FIELD', 1, 'Approved', '2026-11-06', '2026-11-06', 0, NULL), ('FIELD', 2, 'Cancelled', '2026-11-09', '2026-11-09', 0, NULL);
            INSERT INTO `tabField Attendance Exception` VALUES
                ('open', 'Rejection', 'FIELD', '2026-11-01', 'Open', NULL, 0, NULL),
                ('closed', 'Rejection', 'FIELD', '2026-11-02', 'Closed', 'Process', 0, 'LINKED'),
                ('at-reject', 'Rejection', 'FIELD', '2026-11-03', 'Closed', 'Supervisor', 1, NULL);
            INSERT INTO `tabAttendance` VALUES
                ('OPEN', 'FIELD', '2026-11-01', 'Present', NULL, 0, NULL), ('LINKED', 'FIELD', '2026-11-02', 'Present', NULL, 0, NULL),
                ('AT-REJECT', 'FIELD', '2026-11-03', 'Present', NULL, 0, NULL), ('NONE', 'TEAM', '2026-11-04', 'Present', '', 0, ''),
                ('LEAVE', 'FIELD', '2026-11-06', 'On Leave', 'Casual', 0, NULL), ('HALF-OK', 'FIELD', '2026-11-05', 'Half Day', 'Casual', 0, NULL),
                ('HALF', 'FIELD', '2026-11-07', 'Half Day', 'Casual', 0, NULL), ('DONE', 'FIELD', '2026-11-08', 'Present', NULL, 1, NULL),
                ('AWAY', 'FIELD', '2026-11-09', 'On Leave', 'Casual', 0, NULL), ('AWAY-HALF', 'FIELD', '2026-11-05', 'On Leave', 'Casual', 0, NULL),
                ('DESK', 'OFFICE', '2026-11-04', 'Present', NULL, 0, NULL);
        """)
        self.assertEqual([r[0] for r in db.execute(linked)], ['LINKED'])
        self.assertEqual(sorted(r[0] for r in db.execute(left)), ['AWAY', 'AWAY-HALF', 'HALF', 'LINKED', 'NONE'])


class OtherHalf(Base):
    """P325 (owner, 22 December 2026): the other half of a submitted Half Day follows the two rules too, on both of
    HRMS's ways to write it (v16.60.2): the attendance tool's one UPDATE, reached through the overridden call, and an
    approved Attendance Request's `db_set`. Each test goes through our hooks.py, so it fails when nothing is hooked."""
    DAY = date(2026, 11, 30)
    TOOL = 'hrms.hr.doctype.employee_attendance_tool.employee_attendance_tool'

    def setUp(self):
        super().setUp()
        from unittest import mock
        from erpnext_drive_integrations.custom_hr import hooks, hr_writes, work_from_home
        self.patch(work_from_home, 'same_human', lambda user, employee: False)
        self.guards, self.hooks, self.paid = self.real_guards(), hooks, set()
        self.entry()
        self.entries['FAE-1'].update(captured_by='sup@x', verified_by='marker@x')
        self.patch(hr_writes, 'payroll_done', lambda employee, first, last=None, locked=False: employee in self.paid)
        self.days = {e: self.half(e) for e in ('EMP-1', 'EMP-2')}
        self.written = []

        def original(employee_list, status, date, mark_half_day=False, half_day_status=None, half_day_employee_list=None):
            self.written.append((employee_list, status))
            for employee in json.loads(half_day_employee_list or '[]') if mark_half_day else []:
                self.days[employee].update(half_day_status=half_day_status, modify_half_day_status=0)

        module = types.ModuleType(self.TOOL)
        module.mark_employee_attendance = original
        parts = self.TOOL.split('.')
        stubs = {'.'.join(parts[:n]): types.ModuleType('.'.join(parts[:n])) for n in range(1, len(parts))}
        patcher = mock.patch.dict(sys.modules, dict(stubs, **{self.TOOL: module}))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.original, self.may_write = original, True

        def has_permission(doctype, ptype, throw=False):
            if not self.may_write:
                raise PermissionError(ptype)

        def get_list(doctype, filters, fields, limit):
            self.assertEqual((doctype, limit), ('Attendance', 0))
            return [Row({f: d.get(f) for f in fields}) for d in self.days.values()
                    if all(d[k] in v[1] if isinstance(v, list) else str(d[k]) == str(v) for k, v in filters.items())]

        for name, value in (('call', lambda fn, **k: fn(**{a: v for a, v in k.items() if a != 'cmd'})),
                            ('parse_json', lambda v: json.loads(v) if isinstance(v, str) else v),
                            ('has_permission', has_permission), ('get_list', get_list)):
            had = hasattr(self.frappe, name)
            if not had:
                setattr(self.frappe, name, None)
                self.addCleanup(delattr, self.frappe, name)
            self.patch(self.frappe, name, value)

    def half(self, employee, **more):
        return Row(dict(doctype='Attendance', name=f'ATT-{employee}', employee=employee, employee_name=f'Name {employee}',
                        attendance_date=self.DAY, status='Half Day', half_day_status='Absent', docstatus=1), **more)

    def answer(self, user, call):
        """(code, sentence) of a refusal, None when it went through."""
        self.frappe.session.user = user
        self.frappe.local.response.clear()
        try:
            call()
        except (Refused, PermissionError) as error:
            return self.frappe.local.response.get('code'), str(error)

    def tool(self, user, employees=('EMP-1', 'EMP-2'), value='Present'):
        """The tool as its screen calls it: Frappe runs what hooks.py puts in place of HRMS's function."""
        ours = getattr(self.hooks, 'override_whitelisted_methods', {}).get(self.TOOL + '.mark_employee_attendance')
        run = getattr(self.guards, ours.rsplit('.', 1)[1]) if ours else self.original
        return self.answer(user, lambda: self.frappe.call(
            run, employee_list='["EMP-3"]', status='Present', date=str(self.DAY), mark_half_day=bool(employees),
            half_day_status=value, half_day_employee_list=json.dumps(list(employees)), cmd=self.TOOL))

    def db_set(self, user, employee, **values):
        """Frappe's Document.db_set: the values on the document, `before_change`, then the database."""
        stored = self.days[employee]
        doc, old = Row(stored), Row(stored)
        doc.update(values)
        doc.get_doc_before_save = lambda: old
        ours = self.hooks.doc_events['Attendance'].get('before_change')

        def write():
            if ours:
                getattr(self.guards, ours.rsplit('.', 1)[1])(doc, 'before_change')
            stored.update(values)
        return self.answer(user, write)

    def request(self, user, employee='EMP-1', **more):
        return self.db_set(user, employee, half_day_status='Present', attendance_request='HR-ARQ-1', **more)

    def halves(self):
        return [d['half_day_status'] for d in self.days.values()]

    def test_every_name_of_the_tools_function_reaches_ours(self):
        """HRMS v16.60.2: only its own test module imports the function (searched in its whole source)."""
        ours = {self.TOOL + '.mark_employee_attendance',
                'hrms.hr.doctype.employee_attendance_tool.test_employee_attendance_tool.mark_employee_attendance'}
        self.assertEqual(self.hooks.override_whitelisted_methods,
                         dict.fromkeys(ours, 'erpnext_drive_integrations.custom_hr.guards.mark_employee_attendance'))

    def test_the_tool_refuses_who_marked_the_worker_by_name_and_marks_nobody(self):
        for user in ('marker@x', 'sup@x'):  # verified, captured
            code, sentence = self.tool(user)
            self.assertEqual(code, 'own_record')
            self.assertTrue(sentence.startswith(self.m.domain.OWN_MARK) and sentence.endswith(': Name EMP-1'), sentence)
        self.assertEqual((self.halves(), self.written), (['Absent', 'Absent'], []), 'nobody, the full days neither')
        self.assertIsNone(self.tool('marker@x', ['EMP-2']), 'the others, marked again without that person')
        self.assertIsNone(self.tool('hr@x'), 'another HR person')
        self.assertEqual(self.halves(), ['Present', 'Present'])

    def test_the_tool_refuses_a_paid_day_of_a_field_worker(self):
        self.paid = {'EMP-2'}
        code, sentence = self.tool('hr@x')
        self.assertEqual((code, sentence.endswith(': Name EMP-2')), ('payroll_done', True), sentence)
        self.assertEqual(self.halves(), ['Absent', 'Absent'])
        self.patch(self.frappe.db, 'exists', lambda *a, **k: False)  # no team: as before_submit_attendance
        self.assertIsNone(self.tool('hr@x'))

    def test_the_tool_asks_only_where_a_half_day_changes(self):
        self.paid = {'EMP-1', 'EMP-2'}
        self.assertIsNone(self.tool('marker@x', value='Absent'), 'the same value again')
        self.assertIsNone(self.tool('marker@x', []), 'full days only')
        self.assertEqual(self.written, [('["EMP-3"]', 'Present')] * 2, "HRMS's own call runs with what it was sent")
        self.days['EMP-1']['status'] = 'Present'
        self.assertIsNone(self.tool('marker@x', ['EMP-1']))

    def test_a_half_day_leave_does_not_open_the_worked_half(self):
        self.days['EMP-1'].update(leave_type='Casual Leave', leave_application='HR-LAP-1', modify_half_day_status=1)
        self.assertEqual(self.tool('marker@x')[0], 'own_record')
        self.assertEqual(self.request('marker@x')[0], 'own_record')
        self.assertIsNone(self.tool('hr@x'))

    def test_who_may_not_write_attendance_learns_nothing_of_payroll(self):
        self.paid, self.may_write = {'EMP-1'}, False
        self.assertEqual(self.tool('clerk@x'), (None, 'write'))

    def test_an_approved_request_follows_the_two_rules(self):
        self.assertEqual(self.request('marker@x'), ('own_record', self.m.domain.OWN_RECORD))
        self.paid = {'EMP-2'}
        self.assertEqual(self.request('hr@x', 'EMP-2')[0], 'payroll_done')
        self.assertEqual(self.halves(), ['Absent', 'Absent'], 'refused before it is stored')
        self.assertIsNone(self.request('hr@x'), 'another person approves it')
        self.assertEqual(self.halves(), ['Present', 'Absent'])

    def test_a_request_for_the_full_day_over_a_half_day_follows_them_too(self):
        """Owner, 22 December 2026: HRMS then changes `status` and leaves the other half as it was."""
        full = lambda user, employee, status: self.db_set(user, employee, status=status, attendance_request='HR-ARQ-1')
        for status in ('Present', 'Work From Home'):
            with self.subTest(status):
                self.assertEqual(full('marker@x', 'EMP-1', status), ('own_record', self.m.domain.OWN_RECORD))
                self.paid = {'EMP-2'}
                self.assertEqual(full('hr@x', 'EMP-2', status)[0], 'payroll_done')
                self.assertEqual([d['status'] for d in self.days.values()], ['Half Day', 'Half Day'], 'nothing stored')
        self.assertIsNone(full('hr@x', 'EMP-1', 'Present'), 'another person approves it')
        self.assertEqual(self.days['EMP-1']['status'], 'Present')

    def test_a_leave_approval_and_other_writes_keep_their_own_paths(self):
        self.paid = {'EMP-1'}
        self.assertIsNone(self.db_set('marker@x', 'EMP-1', status='On Leave', half_day_status=None, leave_type='Casual Leave',
                                      leave_application='HR-LAP-0'), 'a leave of the whole day')
        self.days['EMP-1'] = self.half('EMP-1')
        self.assertIsNone(self.db_set('marker@x', 'EMP-1', shift='Day'), 'not the other half')
        self.assertIsNone(self.db_set('marker@x', 'EMP-1', half_day_status='Present', leave_type='Casual Leave',
                                      leave_application='HR-LAP-1'), "Frappe HR's leave approval")
        self.days['EMP-1'] = self.half('EMP-1', status='Absent', half_day_status=None)
        self.assertIsNone(self.db_set('marker@x', 'EMP-1', status='Half Day', half_day_status='Absent'), 'no Half Day before')


class HandCancel(Base):
    """P325 (owner, 22 December 2026): cancelling a submitted day by hand follows the own-mark and payroll rules; the
    cancels HRMS makes itself go on. Through our hooks.py, with the calls of HRMS v16.60.2 and Frappe v16.63.1."""
    DAY = date(2026, 11, 30)

    def setUp(self):
        super().setUp()
        from erpnext_drive_integrations.custom_hr import hooks, hr_writes, work_from_home
        self.patch(work_from_home, 'same_human', lambda user, employee: (user, employee) == ('self@x', 'EMP-1'))
        self.guards, self.paid, self.sources = self.real_guards(), set(), {}
        self.handler, self.link_handler = (getattr(self.guards, hooks.doc_events['Attendance'][event].rsplit('.', 1)[1])
                                           for event in ('before_cancel', 'before_validate'))
        self.entry()
        self.entries['FAE-1'].update(captured_by='sup@x', verified_by='marker@x')
        self.patch(hr_writes, 'payroll_done', lambda employee, first, last=None, locked=False: employee in self.paid)
        self.frappe.flags = Row()
        self.addCleanup(delattr, self.frappe, 'flags')
        base = self.frappe.db.exists
        ask = {'in': lambda have, want: have in want, '<=': lambda have, want: have <= want, '>=': lambda have, want: have >= want}

        def exists(doctype, filters=None, *a, **k):
            if doctype not in ('Attendance Request', 'Leave Application'):
                return base(doctype, filters, *a, **k)
            row = self.sources.get((doctype, filters['name']))
            return bool(row) and all(ask[v[0]](row[f], v[1]) if isinstance(v, list) else row[f] == v
                                     for f, v in filters.items())
        self.patch(self.frappe.db, 'exists', exists)
        value = self.frappe.db.get_value  # so that a guard which reads the docstatus alone fails here
        self.patch(self.frappe.db, 'get_value', lambda doctype, name=None, *a, **k: (
            self.sources[(doctype, name)]['docstatus'] if (doctype, name) in self.sources else value(doctype, name, *a, **k)))
        self.day = self.stored()

    def source(self, doctype='Attendance Request', name='HR-ARQ-1', **more):
        self.sources[(doctype, name)] = row = Row(dict(
            name=name, employee='EMP-1', from_date=self.DAY, to_date=self.DAY, docstatus=1), **more)
        return row

    def stored(self, employee='EMP-1', **more):
        return Row(dict(doctype='Attendance', employee=employee, attendance_date=self.DAY, status='Present', docstatus=1), **more)

    def cancel(self, user, day=None, sent=None, **flags):
        """Frappe's cancel of a stored day, with the values a caller sends: the refusal's code, None when cancelled."""
        day = self.day if day is None else day
        doc = Row(dict(day, docstatus=2, **(sent or {})), flags=Row(flags))
        doc['get_doc_before_save'], self.sent = lambda: day, doc
        self.frappe.session.user = user
        run = lambda: self.handler(doc, 'before_cancel')
        refused = self.code(run) or ('uncoded' if self.refused(run) else None)
        if not refused:
            day['docstatus'] = 2
        return refused

    def test_who_marked_the_worker_cancels_no_day_and_another_person_does(self):
        for status in ('Present', 'Absent', 'Half Day', 'On Leave', 'Work From Home'):
            with self.subTest(status):
                day = self.stored(status=status)
                for user in ('sup@x', 'marker@x'):  # captured, verified
                    self.assertEqual(self.cancel(user, day), 'own_record')
                self.assertEqual(day['docstatus'], 1)
                self.assertIsNone(self.cancel('hr@x', day), 'another HR person, payroll not done')

    def test_nobody_makes_changes_or_cancels_their_own_day(self):
        """P416 (owner, 29 December 2026): whoever they are; what the check-in and a request make keeps its own way."""
        self.assertEqual(self.cancel('self@x'), 'own_record')
        self.assertEqual(self.cancel('self@x', self.stored(employee='EMP-2')), None, "another person's")
        self.frappe.session.user = 'self@x'
        self.assertIsNone(self.save(), 'made')
        self.assertIsNone(self.save(self.stored(employee='EMP-1'), employee='EMP-2'), 'given to another worker')
        for flag in ('field_service', 'ignore_permissions'):
            self.assertIsNotNone(self.save(flags={flag: True}), flag)
        self.frappe.session.user = 'hr@x'
        self.assertIsNotNone(self.save(), 'another person')

    def test_nobody_cancels_a_field_workers_day_after_its_payroll(self):
        self.paid = {'EMP-1'}
        for user in ('hr@x', 'hrx@x', 'Administrator'):
            self.assertEqual(self.cancel(user), 'payroll_done')
        self.patch(self.frappe.db, 'exists', lambda *a, **k: False)  # office staff: the owner's Sunday list
        self.assertIsNone(self.cancel('hr@x'))

    def test_the_stored_day_decides_not_what_the_caller_sends(self):
        self.source(name='HR-ARQ-9', docstatus=2)  # a request in the middle of its own cancel
        self.frappe.flags.currently_saving = [('Attendance Request', 'HR-ARQ-9')]
        for sent in ({'employee': 'EMP-2'}, {'attendance_date': date(2026, 1, 1)}, {'attendance_request': 'HR-ARQ-9'}):
            with self.subTest(sent):
                self.assertEqual(self.cancel('marker@x', sent=sent), 'own_record')
        approved = self.stored(custom_field_entry='FAE-1')
        for sent in ({}, {'custom_field_entry': None}):
            self.assertEqual(self.cancel('hr@x', approved, sent), 'uncoded', 'an approved field entry, as before')
        with self.assertRaises(Refused) as refused:  # P24, text 23
            self.handler(Row(approved, flags=Row(ignore_permissions=True), get_doc_before_save=lambda: approved), 'before_cancel')
        self.assertEqual(str(refused.exception), 'This day was approved from the site. HR cancels it on the approved day itself, '
                                                 'with "Cancel this day".')

    def test_the_words_of_the_own_mark_refusal_are_the_agreed_ones(self):
        self.cancel('marker@x')
        with self.assertRaises(PermissionError) as refused:
            self.frappe.session.user = 'marker@x'
            self.handler(Row(self.day, flags=Row(), get_doc_before_save=lambda: self.day), 'before_cancel')
        self.assertEqual(str(refused.exception), 'You marked or checked this worker on that day, so you cannot cancel the day '
                                                 'yourself. Ask another HR person to cancel it.')

    def test_the_cancel_of_an_attendance_request_goes_on(self):
        self.paid, day, request = {'EMP-1'}, self.stored(attendance_request='HR-ARQ-1'), self.source()
        self.assertEqual(self.cancel('marker@x', day), 'own_record', 'the day alone, by hand')
        # HRMS's on_cancel: the request is stored as cancelled first, and Frappe is still saving it
        self.frappe.flags.currently_saving, request['docstatus'] = [('Attendance Request', 'HR-ARQ-1')], 2
        self.assertIsNone(self.cancel('marker@x', day))
        request['docstatus'], day['docstatus'] = 1, 1
        self.assertIsNone(self.cancel('marker@x', day, ignore_permissions=True), 'approver_role.cancel_own_attendance')

    def test_a_request_not_being_cancelled_now_or_not_of_that_day_frees_nothing(self):
        """Second review: a discarded draft is stored with docstatus 2 as well, and a link says nothing by itself."""
        day, now = self.stored(attendance_request='HR-ARQ-1'), [('Attendance Request', 'HR-ARQ-1')]
        for why, saving, more in (
                ('discarded, or cancelled, some time ago', [], {'docstatus': 2}),
                ('another one is being cancelled', [('Attendance Request', 'HR-ARQ-2')], {'docstatus': 2}),
                ('its save is not a cancel', now, {}),
                ("another employee's", now, {'docstatus': 2, 'employee': 'EMP-2'}),
                ('it ends the day before', now, {'docstatus': 2, 'from_date': date(2026, 11, 1), 'to_date': date(2026, 11, 29)}),
                ('it starts the day after', now, {'docstatus': 2, 'from_date': date(2026, 12, 1), 'to_date': date(2026, 12, 9)})):
            with self.subTest(why):
                self.source(**more)
                self.frappe.flags.currently_saving, self.paid = saving, set()
                self.assertEqual(self.cancel('marker@x', day), 'own_record')
                self.paid = {'EMP-1'}
                self.assertEqual(self.cancel('hr@x', day), 'payroll_done')

    def test_a_leave_approved_over_a_holiday_goes_on(self):
        self.paid = {'EMP-1'}  # leave_application.py, lines 308 to 311: ignore_permissions, then cancel
        self.assertIsNone(self.cancel('marker@x', ignore_permissions=True))

    def test_the_desks_cancel_all_of_the_request_or_leave_goes_on(self):
        for field, doctype in (('attendance_request', 'Attendance Request'), ('leave_application', 'Leave Application')):
            with self.subTest(doctype):
                day = self.stored(**{field: 'SOURCE-1'})
                self.source(doctype, 'SOURCE-1')
                for root in ((doctype, 'SOURCE-2'), ('Task', 'SOURCE-1'), None):
                    self.frappe.flags.cancel_all_root = root
                    self.assertEqual(self.cancel('marker@x', day), 'own_record', root)
                self.frappe.flags.cancel_all_root = (doctype, 'SOURCE-1')
                # Frappe skips a root that is not submitted, so only the day would be cancelled
                for why, more in (('draft', {'docstatus': 0}), ('discarded or cancelled', {'docstatus': 2}),
                                  ("another employee's", {'employee': 'EMP-2'}), ('another day', {'to_date': date(2026, 11, 29)})):
                    self.source(doctype, 'SOURCE-1', **more)
                    self.assertEqual(self.cancel('marker@x', day), 'own_record', why)
                self.source(doctype, 'SOURCE-1')
                self.assertIsNone(self.cancel('marker@x', day))
                self.assertEqual(self.cancel('marker@x', self.stored()), 'own_record', 'a day of no request')

    def save(self, before=None, flags=None, **values):
        """Frappe's before_validate of a day, before HRMS's own validate: the saved draft, None when it is refused."""
        doc = Row(self.stored(docstatus=0), get_doc_before_save=lambda: before, flags=Row(flags or {}), **values)
        return None if self.refused(lambda: self.link_handler(doc, 'before_validate')) else doc

    def amendable(self, *days):
        """The cancelled days Frappe finds by name."""
        by_name = {d['name']: d for d in days}
        self.patch(self.frappe.db, 'get_value', lambda doctype, name, fields, as_dict=False: (
            Row({f: by_name[name].get(f) for f in fields}) if name in by_name else None))

    def test_nobody_sets_the_request_or_leave_of_a_day_by_hand(self):
        self.amendable(self.stored(name='ATT-1', attendance_request='HR-ARQ-1', docstatus=2))
        draft, save = self.stored(docstatus=0), self.save
        for field in ('attendance_request', 'leave_application'):
            with self.subTest(field):
                self.assertIsNone(save(**{field: 'X-1'}), 'a new day')
                self.assertIsNone(save(draft, **{field: 'X-1'}), 'planted on a draft')
                self.assertIsNone(save(Row(draft, **{field: 'X-2'}), **{field: 'X-1'}), 'changed on a draft')
                self.assertIsNone(save(amended_from='ATT-1', **{field: 'X-1'}), 'planted on an amended copy')
                self.assertIsNone(save(amended_from='ATT-9', **{field: 'X-1'}), 'an amended copy of nothing')
                self.assertEqual(save(Row(draft, **{field: 'X-1'}), **{field: 'X-1'})[field], 'X-1', 'as stored')
                self.assertIsNone(save(Row(draft, **{field: 'X-1'})).get(field), 'taken off')
                self.assertEqual(save(flags={'ignore_permissions': True}, **{field: 'X-1'})[field], 'X-1', "HRMS's own insert")
        self.assertIsNotNone(save(), 'a day of its own')
        self.assertEqual(save(amended_from='ATT-1', attendance_request='HR-ARQ-1')['attendance_request'], 'HR-ARQ-1',
                         "the Desk's Amend and the phone's correction copy what the cancelled day had")

    def test_a_day_moved_to_another_worker_or_date_loses_its_request_and_leave(self):
        """Third review: a stored amended copy kept its link when it was moved, and the request then freed it."""
        both = {'attendance_request': 'HR-ARQ-1', 'leave_application': 'HR-LAP-1'}
        self.amendable(self.stored(name='ATT-1', docstatus=2, **both))
        copy = Row(self.stored(docstatus=0), amended_from='ATT-1', **both)
        for moved in ({'employee': 'EMP-2'}, {'attendance_date': date(2026, 12, 1)}, {'attendance_date': '2026-12-01'}):
            for why, before in (('a stored copy moved later', copy), ('the date or worker put right before the first save', None)):
                with self.subTest(why, **moved):
                    doc = self.save(before, amended_from='ATT-1', **both, **moved)
                    self.assertIsNotNone(doc, 'saved: HR cannot clear a read-only field')
                    self.assertEqual((doc['attendance_request'], doc['leave_application']), (None, None))
        kept = self.save(copy, amended_from='ATT-1', **both, attendance_date='2026-11-30')
        self.assertEqual(kept['attendance_request'], 'HR-ARQ-1', 'the same day, as the form sends it')

    def test_a_cancelled_day_stays_the_day_it_was(self):
        sent = {'employee': 'EMP-2', 'attendance_date': date(2026, 12, 1), 'attendance_request': 'HR-ARQ-9', 'leave_application': 'L-9'}
        self.assertIsNone(self.cancel('hr@x', sent=sent))
        self.assertEqual([self.sent.get(f) for f in sent], ['EMP-1', self.DAY, None, None])

    def test_an_approvers_cancel_is_not_stopped_by_a_copy_that_was_moved(self):
        """The approver holds no Attendance Cancel: whatever our code leaves of the request's days, HRMS's `on_cancel`
        would then fail to cancel for them."""
        from erpnext_drive_integrations.custom_hr import approver_role
        self.amendable(self.stored(name='ATT-1', attendance_request='HR-ARQ-1', docstatus=2))
        days = {'ATT-2': self.stored(name='ATT-2', attendance_request='HR-ARQ-1'),
                'ATT-3': Row(self.save(amended_from='ATT-1', attendance_request='HR-ARQ-1', attendance_date=date(2026, 12, 1)),
                             name='ATT-3', docstatus=1)}

        def linked(doctype, filters=None, pluck=None):
            span = (filters.get('attendance_date') or ['between', [date.min, date.max]])[1]
            return [d['name'] for d in days.values() if span[0] <= d['attendance_date'] <= span[1]
                    and all(d.get(f) == v for f, v in filters.items() if f != 'attendance_date')]
        self.patch(self.frappe, 'get_all', linked)
        self.patch(self.frappe, 'get_doc', lambda doctype, name: types.SimpleNamespace(
            flags=Row(), cancel=lambda: days[name].update(docstatus=2)))
        self.frappe.has_permission = lambda *a, **k: False
        self.addCleanup(delattr, self.frappe, 'has_permission')
        approver_role.cancel_own_attendance(Row(self.source(), doctype='Attendance Request'))
        self.assertEqual(linked('Attendance', {'employee': 'EMP-1', 'attendance_request': 'HR-ARQ-1', 'docstatus': 1}), [],
                         "HRMS's on_cancel finds nothing left to cancel")
        self.assertEqual([d['docstatus'] for d in days.values()], [2, 1], 'the moved day is no day of the request')

    def test_the_lists_bulk_cancel_cancels_the_others_and_names_the_refused(self):
        """Frappe's `_bulk_action`: each day on its own; one refused is rolled back and answered as failed."""
        self.paid = {'EMP-3'}
        days = {e: self.stored(e) for e in ('EMP-1', 'EMP-2', 'EMP-3', 'EMP-4')}
        failed = [e for e, day in days.items() if self.cancel('marker@x', day)]
        self.assertEqual(failed, ['EMP-1', 'EMP-3'])
        self.assertEqual([d['docstatus'] for d in days.values()], [1, 2, 1, 2])


class SentAgain(Base):
    """A rejection is final at `submit` too (follow-up of #484): the real submit_entry on the fakes."""

    def setUp(self):
        super().setUp()
        from erpnext_drive_integrations.custom_hr import presence
        s = self.m.service
        self.patch(presence, 'guard', lambda act: None)
        for name, value in (('site_access', lambda *a: True), ('engineer_leads', lambda *a: False),
                            ('verifier_for', lambda *a: None), ('approve_without_review', lambda doc: False),
                            ('notify_approvers', lambda *a: None)):
            self.patch(s, name, value)
        self.patch(self.m.domain, 'verification_needed', lambda *a: False)
        self.frappe.session.user = 'sup@x'

    def sent(self, state):
        return self.entry(state=state, attendance_status='Present', photo='/private/files/a.jpg', check_in_time=NOW)

    def test_a_rejected_entry_is_not_sent_again(self):
        doc = self.sent('Rejected')
        doc['verified_by'] = 'eng@x'
        self.assertEqual(self.code(lambda: self.m.service.submit_entry('FAE-1')), 'rejected_final')
        with self.assertRaisesRegex(Refused, 'was rejected. A rejection is final.'):
            self.m.service.submit_entry('FAE-1')
        with self.assertRaises(Refused):  # the face queue and the phones' synced marks submit in the marker's name
            self.m.service.submit_entry('FAE-1', actor='sup@x')
        self.assertEqual((doc['state'], doc['verified_by'], self.saved_entries), ('Rejected', 'eng@x', []))

    def test_a_draft_and_an_old_returned_one_are_sent_and_a_repeat_answers_as_before(self):
        for state, answer in (('Draft', 'Submitted'), ('Returned', 'Submitted'), ('Submitted', 'Submitted'), ('Approved', 'Approved'),
                              ('Cancelled', 'Cancelled')):  # P24: never decided anew
            with self.subTest(state):
                self.sent(state)
                self.assertEqual(self.m.service.submit_entry('FAE-1'), {'name': 'FAE-1', 'state': answer})


class CancelDay(Base):
    """P24 (owner, 22 December 2026, #225): HR cancels a wrong approved day. The real cancel_day, exception_rules, guards
    and hr_writes; HRMS's Attendance is faked with our hooks of hooks.py around it."""
    DAY = date(2026, 11, 30)
    WHY = 'He was at the other site'

    def setUp(self):
        super().setUp()
        from erpnext_drive_integrations.custom_hr import hooks, hr_writes, work_from_home
        test, f, base, base_value = self, self.frappe, self.frappe.get_doc, self.frappe.db.get_value
        self.guards, self.paid, self.logged, self.refuse, self.keeps = self.real_guards(), set(), [], None, None
        self.w = hr_writes
        events = hooks.doc_events['Attendance']
        self.patch(hr_writes, 'payroll_done', lambda employee, first, last=None, locked=False: employee in self.paid)
        self.patch(hr_writes, 'offline_at', lambda: None)
        self.patch(work_from_home, 'same_human', lambda user, employee: user == self.employees.get(employee))
        self.patch(work_from_home, 'on_leave', lambda employee, day: (None, False))
        f.flags = Row()
        self.addCleanup(delattr, f, 'flags')
        f.DocumentLockedError = type('DocumentLockedError', (Refused,), {})
        self.addCleanup(delattr, f, 'DocumentLockedError')

        class Attendance(Row):
            def ours(self, event):
                getattr(test.guards, events[event].rsplit('.', 1)[1])(self, event)

            def is_new(self):
                return not self.get('name')

            def has_value_changed(self, field):
                return True

            def get_doc_before_save(self):
                return self.get('_stored')

            def reload(self):
                return self

            def insert(self, **kw):
                test.assertEqual((kw, self['flags'].get('ignore_permissions')), ({}, None), 'as the signed-in person')
                self['docstatus'] = 0
                self.ours('before_validate')
                self.ours('validate')
                if test.refuse == 'insert':
                    raise Refused('Attendance for employee EMP-1 is already marked')
                self['name'] = f'ATT-NEW{len(test.days)}'
                test.days[self['name']] = self
                self['status'] = test.keeps or self['status']
                return self

            def submit(self):
                self['docstatus'] = 1
                self.ours('before_submit')

            def cancel(self):
                test.assertIsNone(self['flags'].get('ignore_permissions'), 'as the signed-in person')
                self['_stored'] = Row(self)
                self['docstatus'] = 2
                self.ours('before_cancel')

        def get_doc(arg, name=None, for_update=False):
            if isinstance(arg, dict) and arg.get('doctype') == 'Attendance':
                return Attendance(arg, flags=Row())
            if isinstance(arg, dict) and arg.get('doctype') == 'Activity Log':
                return types.SimpleNamespace(insert=lambda **kw: self.logged.append(arg))
            if arg == 'Attendance':
                self.assertTrue(for_update, 'the day as it is under its lock')
                return self.days[name]
            return base(arg, name)

        def get_value(doctype, filters=None, fields=None, as_dict=False, **kw):
            if doctype == 'Field Attendance Entry' and kw.get('for_update'):
                return Row(self.newest.get(filters) or self.entries[filters])
            return base_value(doctype, filters, fields, as_dict, **kw)
        self.patch(f, 'get_doc', get_doc)
        self.patch(f.db, 'get_value', get_value)
        self.Attendance, self.employees['EMP-1'] = Attendance, 'worker@x'
        self.approved()
        f.session.user = 'hrx@x'

    def approved(self, name='FAE-1', **more):
        """An approved day with the HR Attendance its approval made."""
        entry = self.entry(name, state='Approved', attendance_status='Present', shift='Day')
        entry.update({'reviewed_by': 'pm@x', 'review_remarks': 'seen', 'photo': '/private/files/a.jpg', 'check_in_time': NOW,
                      'attendance': 'ATT-1', 'verified_by': 'eng@x'}, **more)
        self.days = {'ATT-1': self.Attendance(name='ATT-1', doctype='Attendance', employee='EMP-1', attendance_date=self.DAY,
                                              shift='Day', company='CO', status='Present', docstatus=1, project='PROJ-1',
                                              custom_field_entry=name, custom_field_project='PROJ-1', flags=Row())}
        return entry

    def act(self, user='hrx@x', what='not_there', cause='Supervisor', reason=WHY, revision=2, name='FAE-1'):
        self.frappe.session.user = user
        return self.m.exc.cancel_day(name, what, cause, reason, revision)

    def nothing_done(self, why=None):
        self.assertEqual((self.entries['FAE-1']['state'], self.entries['FAE-1']['revision'], self.saved_entries, self.exceptions,
                          self.bells, self.logged), ('Approved', 2, [], {}, [], []), why)

    def no(self, code, text=None, **asked):
        """Refused with this code (and words) before anything is cancelled."""
        before = {n: d['docstatus'] for n, d in self.days.items()}
        self.assertEqual(self.code(lambda: self.act(**asked)), code, asked)
        self.assertEqual({n: d['docstatus'] for n, d in self.days.items()}, before, asked)
        self.nothing_done(asked)
        if text:
            with self.assertRaises((Refused, PermissionError)) as refused:
                self.act(**asked)
            self.assertEqual(str(refused.exception), text)

    def test_the_worker_was_not_there(self):
        answer = self.act()
        self.assertEqual(self.days['ATT-1']['docstatus'], 2)
        self.assertEqual(list(self.days), ['ATT-1'], 'no new attendance')
        entry, [name] = self.entries['FAE-1'], list(self.exceptions)
        self.assertEqual((entry['state'], entry['revision'], len(self.saved_entries)), ('Cancelled', 3, 1))
        self.assertEqual([entry[f] for f in ('reviewed_by', 'review_remarks', 'photo', 'check_in_time', 'verified_by', 'attendance')],
                         ['pm@x', 'seen', '/private/files/a.jpg', NOW, 'eng@x', 'ATT-1'], 'the approval, photo and times stay')
        self.assertEqual(answer, {'name': 'FAE-1', 'state': 'Cancelled', 'revision': 3, 'attendance': 'ATT-1',
                                  'attendance_record': None, 'exception': name})
        self.assertEqual((self.logged[0]['user'], self.logged[0]['reference_name']), ('hrx@x', 'FAE-1'))
        for part in ('ATT-1', name, self.WHY):
            self.assertIn(part, self.logged[0]['content'])

    def test_the_worker_worked_half_a_day(self):
        answer = self.act(what='half_day', cause='Process')
        old, new = self.days['ATT-1'], self.days[answer['attendance_record']]
        self.assertEqual((old['docstatus'], new['docstatus'], new['status']), (2, 1, 'Half Day'))
        self.assertEqual([new.get(f) for f in ('employee', 'attendance_date', 'shift', 'company', 'project', 'custom_field_project')],
                         ['EMP-1', self.DAY, 'Day', 'CO', 'PROJ-1', 'PROJ-1'])
        self.assertIsNone(new.get('custom_field_entry'), "HR's own day, not one the site approved")
        self.assertEqual(self.exceptions[answer['exception']]['attendance_record'], new['name'])

    def test_the_exception_opens_closed_and_waits_for_nobody(self):
        doc = self.exceptions[self.act(cause='Technical')['exception']]
        self.assertEqual({f: doc.get(f) for f in ('kind', 'state', 'entry', 'site', 'employee', 'attendance_date', 'captured_by',
                                                  'cause', 'correction_reason', 'reviewed_by', 'reviewed_at', 'rejected_by')},
                         dict(kind='Approved day cancelled', state='Closed', entry='FAE-1', site='SITE-1', employee='EMP-1',
                              attendance_date=self.DAY, captured_by='sup@x', cause='Technical', correction_reason=self.WHY,
                              reviewed_by='hrx@x', reviewed_at=NOW, rejected_by=None))
        self.assertEqual([kind for _, kind, *_ in self.inbox], ['inform'], "the worker's silent notice; no decision")
        self.assertEqual((self.raised, self.m.exc.remind()), ([], 0), 'no alert or reminder')
        for user in ('pm@x', 'hr@x', 'owner@x'):
            self.frappe.session.user = user
            self.assertEqual([r['name'] for r in self.m.exc.listing(state='Closed', kind='Approved day cancelled')], [doc.name])
            self.assertFalse(self.m.exc.has_permission(doc, 'write', user), 'nobody changes it afterwards')
        self.frappe.session.user = 'pm@x'
        self.assertEqual(self.code(lambda: self.m.exc.review(doc.name, 'Other', 'changed')), 'exception_closed')
        self.assertFalse(self.m.exc.may_record_day(doc, 'hr@x'))
        self.assertFalse(self.m.exc.allows_hr_attendance('EMP-1', self.DAY, 'hr@x', paid=False), 'the day is not recorded again')

    def test_who_is_told_and_in_the_agreed_words(self):
        self.act()
        told = 'HR corrected an approved attendance day. You have nothing to do.'
        self.assertEqual(self.bells, [
            ('worker@x', 'HR cancelled one of your attendance days. Open it to see which. If this is wrong, tell HR.', 'FAE-1'),
            ('pm@x', told, 'FAE-1'), ('sup@x', told, 'FAE-1')])
        # The word the phone app opens the worker's notice by; only the worker's, not the marker's or the approver's.
        self.assertEqual([(r['user'], r['kind'], r['reason'], r['reference_name'], r['state'], r['subject'])
                          for r in self.records.values()],
                         [('worker@x', 'inform', 'day_cancelled', 'FAE-1', 'Cancelled', self.bells[0][1])])
        self.records.clear()
        self.bells.clear()
        self.approved(captured_by='worker@x', reviewed_by='hr@x')  # their own check-in, confirmed by this HR person
        self.exceptions.clear()
        self.act('hr@x', what='half_day')
        self.assertEqual(self.bells, [('worker@x', 'HR changed one of your attendance days to a Half Day. Open it to see which. '
                                                   'If this is wrong, tell HR.', 'FAE-1')], 'each person once, never who did it')
        self.assertEqual([r['subject'] for r in self.records.values()], [self.bells[0][1]])
        self.records.clear()
        self.bells.clear()
        self.approved()
        self.exceptions.clear()
        self.employees['EMP-1'] = None
        self.act()
        self.assertEqual([b[0] for b in self.bells], ['pm@x', 'sup@x'], 'a worker without the app')
        self.assertFalse(self.records)

    def test_a_failing_notice_never_undoes_the_cancel(self):
        def broken(*a, **kw):
            raise RuntimeError('notification service down')
        self.patch(self.notices, 'notify', broken)
        marked, rolled, errors = [], [], []
        self.patch(self.frappe.db, 'savepoint', marked.append)
        self.patch(self.frappe.db, 'rollback', lambda **kw: rolled.append(kw.get('save_point')))
        self.patch(self.frappe, 'log_error', lambda *a, **kw: errors.append(kw.get('title')))
        self.assertEqual(self.act()['state'], 'Cancelled')
        self.assertEqual((marked[-1:], rolled, len(errors)), (['cancelled_day_notice'], ['cancelled_day_notice'], 1),
                         'only its own writes undone, logged')
        self.assertEqual([b[0] for b in self.bells], ['worker@x', 'pm@x', 'sup@x'], 'everybody is still told')

    def test_a_savepoint_that_cannot_be_made_never_undoes_the_cancel(self):
        def broken(name):
            if name == 'cancelled_day_notice':
                raise RuntimeError('no savepoint')
        rolled, errors = [], []
        self.patch(self.frappe.db, 'savepoint', broken)
        self.patch(self.frappe.db, 'rollback', lambda **kw: rolled.append(kw.get('save_point')))
        self.patch(self.frappe, 'log_error', lambda *a, **kw: errors.append(kw.get('title')))
        self.assertEqual(self.act()['state'], 'Cancelled')
        self.assertEqual((rolled, len(errors), self.records), ([], 1, {}), 'nothing to go back to: no record written, logged')
        self.assertEqual([b[0] for b in self.bells], ['worker@x', 'pm@x', 'sup@x'], 'everybody is still told')

    def inbox_of(self, user, logs):
        """(notices, unread on the phone's home) of the real `team_tasks.inbox.items` and `phone_app.home`, for a person
        without any read right on the Desk; only the task list and the person's level are stood in."""
        import importlib
        f, u = self.frappe, sys.modules['frappe.utils']
        kept = {n: m for n, m in sys.modules.items() if n.startswith(('erpnext_drive_integrations.team_tasks',
                                                                       'erpnext_drive_integrations.phone_app'))}
        def restore():
            for name in [n for n in sys.modules if n.startswith(('erpnext_drive_integrations.team_tasks',
                                                                 'erpnext_drive_integrations.phone_app'))]:
                del sys.modules[name]
            sys.modules.update(kept)
        for name in kept:
            del sys.modules[name]
        base = f.get_all

        def get_all(doctype, filters=None, fields=None, **kw):
            if doctype == 'Notification Log':
                return [Row({k: d.get(k) for k in fields}) for d in logs if d['for_user'] == filters['for_user']]
            if doctype == RECORD:
                filters = {k: v for k, v in filters.items() if k != 'waiting_since'}
                return [Row(d) for d in self.records.values() if matches(d, filters)]
            return base(doctype, filters=filters, fields=fields, **kw)
        stood = {'get_all': get_all, 'get_list': lambda *a, **k: [], 'has_permission': lambda *a, **k: False,
                 'get_meta': lambda doctype: types.SimpleNamespace(has_field=lambda field: field in ('subject', 'read_at'),
                                                                   get_title_field=lambda: 'name'),
                 'cache': types.SimpleNamespace(), 'get_cached_doc': lambda *a: Row()}
        missing = object()
        before = {name: getattr(f, name, missing) for name in stood}
        exists, count = f.db.exists, getattr(f.db, 'count', missing)
        try:
            for name, value in stood.items():
                setattr(f, name, value)
            f.db.exists = lambda doctype, name=None: name == RECORD if doctype == 'DocType' else exists(doctype, name)
            f.db.count = lambda doctype, filters: sum(1 for d in logs if d['for_user'] == filters['for_user'] and not d['read'])
            f.session.user = user
            inbox = importlib.import_module('erpnext_drive_integrations.team_tasks.inbox')
            home = importlib.import_module('erpnext_drive_integrations.phone_app.home')
            inbox._me = lambda: {'user': user, 'level': inbox.rules.MEMBER, 'team': set(), 'departments': set()}
            inbox.service = types.SimpleNamespace(today=lambda: NOW.date(), rows=lambda: [], soon_days=lambda: 3)
            return inbox.items()['inform'], home._own(user)['alerts']['unread']
        finally:
            f.db.exists = exists
            for target, values in ((f, before), (f.db, {'count': count})):
                for name, value in values.items():
                    delattr(target, name) if value is missing else setattr(target, name, value)
            restore()

    def logs(self):
        return [dict(name=f'N{n}', for_user=user, subject=text, document_type='Field Attendance Entry', document_name=name,
                     read=0, creation=NOW) for n, (user, text, name) in enumerate(self.bells)]

    def test_the_worker_without_a_read_right_finds_the_notice_in_the_inbox(self):
        self.act()
        found, unread = self.inbox_of('worker@x', self.logs())
        self.assertEqual([(n['doctype'], n['name'], n['reason'], n['title'], n['path']) for n in found],
                         [('Field Attendance Entry', 'FAE-1', 'day_cancelled', self.bells[0][1], None)],
                         'the word the app opens it by; nothing opens on the Desk')
        self.assertEqual(unread, len(found), "the home's bell and the Inbox say the same")
        self.assertEqual(self.m.exc.own_cancelled('FAE-1', 'worker@x')['name'], 'FAE-1')

    def test_no_other_notice_about_an_entry_reaches_them(self):
        self.act()
        earlier = dict(self.logs()[0], name='N9', subject='Attendance approved')  # their own check-in, approved before
        found, _ = self.inbox_of('worker@x', [earlier, *self.logs()])
        self.assertEqual([n['key'] for n in found], ['log/N0'], 'the earlier notice does not borrow the word')
        self.assertEqual(self.inbox_of('sup@x', self.logs())[0], [], 'who marked it: no word, no right, no notice')
        # The same record in another person's hands, or of a day that is not cancelled, opens nothing.
        for change in ({'employee': 'EMP-1', 'state': 'Approved'}, {'employee': 'EMP-2', 'state': 'Cancelled'}):
            self.entries['FAE-1'].update(change)
            self.assertEqual(self.inbox_of('worker@x', self.logs())[0], [], change)

    def test_only_hr_of_the_site_who_did_not_mark_or_check(self):
        only = 'Only the HR Exec of this site or the HR Head can cancel an approved day.'
        self.frappe.roles['other@x'] = {'HR User'}
        from erpnext_drive_integrations.custom_hr import teams
        exec_of = teams.is_hr_exec
        self.patch(teams, 'is_hr_exec', lambda site, user: user != 'other@x' and exec_of(site, user))
        for user in ('pm@x', 'pmhr@x', 'admin@x', 'sup@x', 'clerk@x', 'other@x'):  # pmhr@x: a project manager who is HR too
            self.no('not_allowed', only, user=user)
        self.employees['EMP-1'] = 'hrx@x'
        mine = 'This is your own day, so you cannot cancel it. Ask another HR person to cancel it.'
        self.no('own_record', mine)
        self.entries['FAE-1']['captured_by'] = 'hrx@x'  # their own check-in: still said as their own day
        self.no('own_record', mine)
        self.approved()
        self.employees['EMP-1'] = None
        own = ('You marked or checked this worker on that day, so you cannot cancel the day yourself. Ask another HR person to '
               'cancel it.')
        for field in ('captured_by', 'verified_by'):  # of this entry, or of another one of that day at another site
            for name in ('FAE-1', 'FAE-2'):
                with self.subTest(field, entry=name):
                    self.approved()
                    self.entry('FAE-2', state='Rejected')['site'] = 'SITE-2'
                    self.entries[name][field] = 'hrx@x'
                    self.no('own_record', own)
        self.approved()
        del self.entries['FAE-2']
        self.assertEqual(self.act('hr@x')['state'], 'Cancelled', 'the HR Head')
        self.approved()
        self.exceptions.clear()
        self.assertEqual(self.act('hrx@x')['state'], 'Cancelled', "the site's HR Exec")

    def test_not_after_payroll(self):
        self.paid = {'EMP-1'}
        for what in ('not_there', 'half_day'):
            self.no('payroll_done', str(self.w.PAYROLL_DONE), what=what)

    def test_what_why_and_a_reason_are_needed(self):
        for reason in (None, '', '  ', '\u200b'):
            self.no('reason_needed', 'Write why the day is cancelled.', reason=reason)
        self.no('reason_too_long', reason='x' * 501)
        self.no('cause_unknown', cause=None)
        self.no('cause_unknown', cause='Weather')
        self.no('what_unknown', what=None)
        self.no('what_unknown', what='Present')
        self.assertEqual(self.act(reason='x' * 500)['state'], 'Cancelled')

    def test_a_day_that_changed_is_not_cancelled(self):
        text = 'This day changed after you opened it. Open it again.'
        for revision in (1, 3, None, ''):
            self.no('changed', text, revision=revision)
        for change in ({'status': 'On Leave'}, {'status': 'Half Day'}, {'docstatus': 2}, {'custom_field_entry': 'FAE-9'}):
            with self.subTest(change):  # a leave approved later writes on the same Attendance
                self.approved()
                self.days['ATT-1'].update(change)
                self.no('changed', text)
        self.approved(attendance=None)
        self.no('changed', text)
        self.approved()
        self.assertEqual(self.act(revision='2')['revision'], 3, 'as the app sends it, a text')

    def test_of_two_shifts_on_one_date_only_the_one_named_is_cancelled(self):
        first = self.days['ATT-1']
        second = self.approved('FAE-2', shift='Night', attendance='ATT-2')
        self.days = {'ATT-1': first, 'ATT-2': self.Attendance(self.days['ATT-1'], name='ATT-2', shift='Night')}
        answer = self.act(name='FAE-2', what='half_day')
        self.assertEqual((second['state'], self.days['ATT-2']['docstatus'], self.days[answer['attendance_record']]['shift']),
                         ('Cancelled', 2, 'Night'))
        self.assertEqual((self.entries['FAE-1']['state'], self.entries['FAE-1']['revision'], first['docstatus'], first['status']),
                         ('Approved', 2, 1, 'Present'), 'the other shift stays')

    def test_two_hr_people_at_once_make_one_cancel(self):
        # The second read the entry before it waited for the first: the locking read shows what the first one wrote.
        self.newest['FAE-1'] = Row(self.entries['FAE-1'], state='Cancelled', revision=3)
        self.no('changed')
        self.newest.clear()
        self.act()
        self.assertEqual(self.code(lambda: self.act('hr@x', revision=3)), 'changed')
        self.assertEqual((len(self.exceptions), len(self.logged), len(self.saved_entries)), (1, 1, 1))

    def test_the_call_does_it_once_per_request_id(self):
        import request_log_site as site
        from erpnext_drive_integrations.custom_hr import api
        log = site.RealLog(self.frappe).start()
        self.addCleanup(log.stop)
        call = lambda what: api.attendance_day_cancel('FAE-1', what, 'Supervisor', self.WHY, 2, 'p24-cancel-000000000001')
        first, again = call('not_there'), call('not_there')
        self.assertEqual((first['state'], again.get('repeated'), again['exception']), ('Cancelled', True, first['exception']))
        log.response.clear()
        with self.assertRaises((Refused, PermissionError)) as refused:
            call('half_day')
        self.assertEqual(getattr(refused.exception, 'code', None) or log.response.get('code')
                         or self.frappe.local.response.get('code'), 'request_id_mismatch')
        self.assertEqual((len(self.exceptions), len(self.logged), len(self.saved_entries), list(self.days)), (1, 1, 1, ['ATT-1']))

    def test_the_employee_is_locked_before_the_entry(self):
        # P332's order, with the real lock_entry_for_submission: only the row locks are stood in.
        s, f = self.m.service, self.frappe
        real, get_value = next(v for _, n, v in self.patched if n == 'lock_entry_for_submission'), f.db.get_value
        self.patch(f.db, 'get_value', lambda doctype, name=None, field=None, *a, **kw: self.entries[name].employee
                   if (doctype, field) == ('Field Attendance Entry', 'employee') else get_value(doctype, name, field, *a, **kw))
        self.patch(s, 'lock_entry_for_submission', real)
        self.patch(s, 'lock_doc', lambda doctype, name: (self.locked.append((f'`tab{doctype}` FOR UPDATE', (name,))), self.entries[name])[1])
        self.act()
        self.assertEqual([(re.search(r'`tab(.+?)`', q).group(1), v[0]) for q, v in self.locked if q.endswith('FOR UPDATE')],
                         [('Employee', 'EMP-1'), ('Field Attendance Entry', 'FAE-1')])

    def test_the_worker_is_not_marked_again_for_the_shift(self):
        # `capture` itself, as the marker's phone sends it.
        self.act()
        from erpnext_drive_integrations.custom_hr import approval_rules, teams
        s, before = self.m.service, len(self.saved_entries)
        self.frappe.session.user = 'sup@x'
        for name, value in (('refuse_project_manager', lambda user: None), ('require_site', lambda name: Row(name='SITE-1')),
                            ('site_access', lambda site, role, user: role == 'Supervisor'),
                            ('lock_employee', lambda employee: Row(name=employee, department='Site')),
                            ('moment', lambda data: NOW), ('supervised_users', lambda *a: {'sup@x'}), ('key', lambda *a: 'KEY'),
                            ('shift_details', lambda *a: {'attendance_date': self.DAY, 'name': 'Day'}),
                            ('assignment', lambda *a, **k: (None, None, {'supervisor': 'sup@x'}))):
            self.patch(s, name, value)
        self.patch(teams, 'marking_departments', lambda *a: {'Site'})
        self.patch(approval_rules, 'mark_scope', lambda *a: None)
        self.entries['FAE-1']['request_id'] = 'first-mark-of-the-day'
        for state, words in (('Approved', 'already been submitted'), ('Cancelled', 'already been submitted')):
            self.entries['FAE-1']['state'] = state
            with self.assertRaisesRegex(Refused, words):
                s.capture(dict(site='SITE-1', employee='EMP-1', shift='Day', name='FAE-1', request_id='r' * 20, capture_id='c' * 20,
                               revision=3))
        self.assertEqual((self.entries['FAE-1']['state'], len(self.saved_entries)), ('Cancelled', before))

    def test_an_older_problem_of_the_entry_does_not_record_the_day_again(self):
        # HR refused its check-out: that problem is open and lets HR record the day, until the entry's day is cancelled.
        may = lambda: self.m.exc.allows_hr_attendance('EMP-1', self.DAY, 'hr@x', paid=False)
        first = self.exceptions[self.m.exc.open_for(self.entries['FAE-1'], 'pm@x')]
        self.assertEqual((first['state'], may()), ('Open', True))
        self.act()
        self.assertFalse(may())
        self.assertFalse(self.m.exc.may_record_day(first, 'hr@x'))
        other = self.entry('FAE-2', state='Rejected')  # another entry of that day, rejected, is asked on its own
        self.m.exc.open_for(other, 'pm@x')
        self.assertTrue(may())

    # Where P24 meets the P325 follow-ups (#512, #513).

    def nobody_of_hr_told(self, why=None):
        texts = (self.m.rules.HR_HEADS_TEXT, self.m.rules.HR_CLOSED_TEXT)
        self.assertEqual([b for b in self.bells if b[1] in texts], [], why)
        self.assertEqual([r for r in self.records.values() if r.get('subject') in texts], [], why)

    def test_a_cancel_starts_none_of_the_notices_to_hr_and_tells_the_worker_once(self):
        """The closed exception of a cancel is no rejected day to record: neither the notice of a day closed as the
        supervisor's mistake nor the one to the HR Heads, whose site here has no HR Exec on record at all."""
        asked, tell = [], self.m.exc.tell_hr
        self.patch(self.m.exc, 'tell_hr', lambda doc: asked.append(doc.kind) or tell(doc))
        for cause in self.m.rules.CAUSES:
            for what in ('not_there', 'half_day'):
                with self.subTest(cause, what=what):
                    self.approved()
                    self.exceptions.clear(), self.records.clear(), self.bells.clear()
                    self.act('hr@x', what=what, cause=cause)
                    self.assertEqual(self.m.exc.remind(), 0)
                    self.nobody_of_hr_told()
                    self.assertEqual(asked, [], 'only a rejection asks who of HR is told')
                    self.assertEqual([r['user'] for r in self.records.values()], ['worker@x'])
                    self.assertEqual([b[0] for b in self.bells].count('worker@x'), 1)
        self.m.exc.open_for(self.entry('FAE-2', state='Rejected'), 'pm@x')
        self.assertEqual((asked, [b[0] for b in self.bells if b[1] == self.m.rules.HR_HEADS_TEXT]), (['Rejection'], ['hr@x']),
                         'a rejection still asks and tells')

    def test_a_cancelled_day_is_no_open_problem_to_tell_hr_of(self):
        # HR refused its check-out: that problem stays open beside the cancelled day, but nobody may record it any more.
        exc = self.m.exc
        first = self.exceptions[exc.open_for(self.entries['FAE-1'], 'pm@x')]
        self.assertEqual([b[0] for b in self.bells if b[1] == self.m.rules.HR_HEADS_TEXT], ['hr@x'], 'before the cancel')
        self.act()
        self.assertEqual(first['state'], 'Open')
        self.records.clear(), self.bells.clear()
        exc.tell_hr(first)
        self.nobody_of_hr_told('open')
        first.update(state='Closed', cause='Supervisor', closed_at_reject=1)
        exc.tell_hr(first)
        self.nobody_of_hr_told("closed as the supervisor's mistake")
        self.assertEqual(exc.hr_to_tell(first), [])

    def test_who_marked_a_cancelled_day_is_not_sent_to_another_hr_person(self):
        """`own_record` says that another HR person records the day: untrue once the day is cancelled."""
        self.entries['FAE-1']['captured_by'] = 'hrx@x'
        self.m.exc.open_for(self.entries['FAE-1'], 'pm@x')
        why = lambda: self.m.exc.hr_attendance_refusal('EMP-1', self.DAY, 'hrx@x', paid=False)
        self.assertEqual(why(), 'own_record')
        self.act('hr@x')
        self.assertEqual(why(), 'not_allowed')

    def test_an_earlier_check_or_a_rejected_capture_counts_as_marking_here_too(self):
        words = self.guards.CANCEL_BY_ANOTHER
        base, held = self.frappe.db.exists, {}

        def exists(doctype, filters=None, *a, **k):
            if doctype == 'Field Attendance Earlier Verifier':
                return held.get('checked') == (filters['entry'][1], filters['user'])
            if doctype == 'Field Face Capture':
                return 'capture' in held and matches(held['capture'], filters)
            return base(doctype, filters, *a, **k)
        self.patch(self.frappe.db, 'exists', exists)
        held['checked'] = (['FAE-1'], 'hrx@x')
        self.no('own_record', words)
        for field in ('claimed_employee', 'suggested_employee'):
            held.clear()
            held['capture'] = Row(state='Rejected', captured_by='hrx@x', attendance_date=self.DAY, **{field: 'EMP-1'})
            with self.subTest(field):
                self.no('own_record', words)
        held['capture']['state'] = 'Pending'
        self.assertEqual(self.act()['state'], 'Cancelled', 'a capture that still waits is no mark')

    def test_the_workers_notice_read_in_frappes_bell_is_read(self):
        """#512 finds the record by document and sentence, so the bell and the record carry one sentence here."""
        self.act()
        [record], logs, base = list(self.records.values()), self.logs(), self.frappe.get_all
        self.patch(self.frappe, 'get_all', lambda doctype, filters=None, **kw: [Row(d) for d in logs if matches(d, filters)]
                   if doctype == 'Notification Log' else base(doctype, filters=filters, **kw))
        logs.append(dict(logs[0], name='N9', subject='Attendance approved', read=1))
        self.notices.read_with_bell('worker@x')
        self.assertIsNone(record.get('read_at'), 'another notice of that day read')
        logs[0]['read'] = 1
        self.notices.read_with_bell('worker@x')
        self.assertTrue(record.get('read_at'), 'read in the bell: no mail follows')

    def test_a_refused_half_day_leaves_nothing(self):
        """Each refusal raises, so Frappe rolls the request back, the cancelled attendance too; nothing here commits."""
        for refuse, keeps, code in (('insert', None, 'refused'), (None, 'On Leave', 'status_changed')):
            with self.subTest(code):
                self.approved()
                self.refuse, self.keeps = refuse, keeps
                self.assertEqual(self.code(lambda: self.act(what='half_day')), code)
                self.nothing_done()

    def test_days_that_are_not_this_acts(self):
        for more in ({'attendance_status': 'Absent'}, {'work_from_home': 1}):
            self.approved(**more)
            self.no('not_cancellable')
        for state in ('Draft', 'Submitted', 'Verified', 'Pending Verification', 'Rejected', 'Cancelled'):
            self.approved(state=state)
            self.assertEqual(self.code(lambda: self.act()), 'changed', state)
            self.assertEqual((self.days['ATT-1']['docstatus'], self.exceptions), (1, {}), state)

    def test_an_entry_whose_check_out_hr_refused_has_an_exception_already(self):
        first = self.m.exc.open_for(self.entries['FAE-1'], 'hr@x')
        name = self.act()['exception']
        self.assertNotEqual(name, first)
        self.assertEqual((self.exceptions[first]['kind'], self.exceptions[first]['entry']), ('Rejection', 'FAE-1'), 'left as it was')
        self.assertIsNone(self.exceptions[name]['entry'], 'unique in the database')

    def test_nothing_brings_the_day_back(self):
        self.act()
        s = self.m.service
        self.frappe.session.user = 'pm@x'
        for decision in ('Approve', 'Reject'):
            self.assertEqual(self.code(lambda: s.review_entry('FAE-1', decision)), 'not_ready')
        self.assertEqual(self.entries['FAE-1']['state'], 'Cancelled')
        from erpnext_drive_integrations.custom_hr import checkout, presence
        self.entries['FAE-1'].update(entry_type='Self', captured_by='worker@x', check_out_time=None)
        self.patch(s, '_own_from_key_phone', lambda text: None)
        self.frappe.session.user = 'worker@x'
        self.assertEqual(self.code(lambda: s.self_checkout({'name': 'FAE-1'})), 'no_open_check_in', 'a late check-out')
        for source in ((HR / 'checkout.py').read_text(encoding='utf-8'),):
            self.assertNotIn('Cancelled', source, 'the automatic check-out names the states it closes')
        asked = []
        self.patch(self.frappe.db, 'exists', lambda doctype, filters=None: asked.append(filters) or False)
        self.patch(presence, 'pending_check_in', lambda day: False)
        presence.checked_in('EMP-1', self.DAY)
        self.assertIn('Cancelled', asked[0]['state'][1], 'not a check-in of today')

    def test_a_cancelled_day_is_not_decided_from_a_page_or_sheet_opened_before(self):
        """Alone (`review_entry`) and in the one step (`review_many`): with the revision of before the cancel, and without one."""
        self.act()
        s, made = self.m.service, []
        self.patch(s, 'hr_attendance', made.append)
        self.frappe.session.user = 'pm@x'
        self.saved_entries.clear()
        now = lambda: (dict(self.entries['FAE-1']), {n: d['docstatus'] for n, d in self.days.items()}, len(self.exceptions), len(self.bells))
        before = now()
        self.assertEqual((before[0]['state'], before[0]['revision']), ('Cancelled', 3))
        for decision in ('Approve', 'Reject'):
            for revision, code in ((2, 'changed'), (None, 'not_ready')):
                with self.subTest(decision=decision, revision=revision):
                    self.assertEqual(self.code(lambda: s.review_entry('FAE-1', decision, '', revision)), code)
                    one = {'name': 'FAE-1', 'decision': decision, **({'revision': revision} if revision else {})}
                    for result, in (s.review_many([one]), s.review_many([{k: v for k, v in one.items() if k != 'decision'}], decision)):
                        self.assertEqual((result['ok'], result['code'], result['rule'], result.get('state')),
                                         (False, 'changed', code, 'Cancelled') if revision else (False, 'refused', code, None))
                    self.assertEqual((now(), self.saved_entries, made), (before, [], []))



class ClosedList(Base):
    """P24: the list of problems for apps that do and do not know the kind Approved day cancelled, and its newest first."""

    def setUp(self):
        super().setUp()
        base = self.frappe.get_all

        def get_all(doctype, filters=None, fields=None, order_by=None, limit=None, **kw):
            rows = base(doctype, filters=filters, fields=fields, **kw)
            if doctype == EXCEPTION:
                field, way = order_by.split()
                rows = sorted(rows, key=lambda d: d[field], reverse=way == 'desc')[:limit]
            return rows
        self.patch(self.frappe, 'get_all', get_all)
        self.frappe.session.user = 'hr@x'

    def problem(self, name, kind='Rejection', state='Closed', days=0):
        self.exceptions[name] = Row(name=name, kind=kind, state=state, site='SITE-1', employee='EMP-1',
                                    opened_at=NOW - timedelta(days=days))

    def names(self, **asked):
        return [r['name'] for r in self.m.exc.listing(**asked)]

    def test_an_older_app_gets_no_cancelled_day(self):
        self.problem('new', 'Approved day cancelled')
        self.problem('old', days=2)
        self.assertEqual(self.names(state='Closed'), ['old'], 'it could not read the list')
        for yes in (1, '1', 'true'):
            self.assertEqual(self.names(state='Closed', cancelled_days=yes), ['new', 'old'])
        self.assertEqual(self.names(state='Closed', cancelled_days='0'), ['old'])
        self.assertEqual(self.names(state='Closed', kind='Approved day cancelled'), ['new'], 'who asks for the kind knows it')
        self.assertEqual(self.names(state='Closed', kind='Rejection', cancelled_days=1), ['old'])

    def test_a_day_cancelled_today_is_in_the_list_after_more_than_200_closed_ones(self):
        for n in range(230):
            self.problem(f'old{n:03d}', days=230 - n)
        self.problem('today', 'Approved day cancelled')
        found = self.names(state='Closed', cancelled_days=1)
        self.assertEqual((found[:2], len(found)), (['today', 'old229'], 200))

    def test_what_is_open_stays_oldest_first(self):
        self.problem('b', state='Open', days=1)
        self.problem('a', state='Under review', days=5)
        self.assertEqual(self.names(), ['a', 'b'])
        self.assertEqual(self.names(state='Open'), ['b'])


class OpenDays(Base):
    """P24 (owner, 23 December 2026, #225): the approved days HR opens to cancel one, and the cancelled day its worker
    opens from the notice. Worker, site, date, shift and state only: never the photo or the place."""
    DAY, ROW = date(2026, 11, 30), {'name', 'revision', 'employee', 'employee_name', 'site', 'site_label', 'shift', 'attendance_date', 'state'}

    def setUp(self):
        super().setUp()
        test, f, base = self, self.frappe, self.frappe.get_all
        self.asked, self.days, self.records_of = [], {}, {}

        def get_all(doctype, filters=None, fields=None, pluck=None, **kw):
            if doctype == 'Attendance':
                return [Row({k: d.get(k) for k in fields}) for d in test.days.values() if matches(d, filters)]
            if doctype == 'Employee':
                rows = [d for d in test.people() if matches(d, filters)]
                return [d[pluck] for d in rows] if pluck else [Row({k: d.get(k) for k in fields}) for d in rows]
            if doctype != 'Field Attendance Entry':
                return base(doctype, filters=filters, fields=fields, pluck=pluck, **kw)
            test.asked.append((filters, fields, kw))
            rows = [d for d in test.entries.values()
                    if matches(dict(d, attendance_date=str(d['attendance_date'])), filters)]
            rows.sort(key=lambda d: (d['site'], d['employee_name'], d['name']))
            return [Row({k: d.get(k) for k in fields}) for d in rows]
        self.patch(f, 'get_all', get_all)
        value = f.db.get_value
        self.patch(f.db, 'get_value', lambda doctype, name=None, fields=None, as_dict=False, **kw: next(
            (Row(d) for d in self.people() if d['name'] == name), None) if doctype == 'Employee' and isinstance(fields, list)
            else value(doctype, name, fields, as_dict, **kw))
        self.employees['EMP-1'] = 'worker@x'
        self.day('FAE-1')
        self.day('FAE-2', site='SITE-2')
        f.roles['nosite@x'] = {'HR User'}
        from erpnext_drive_integrations.custom_hr import teams
        self.exec_sites = next(v for m, n, v in self.patched if m is teams and n == 'hr_exec_sites')  # the real one
        self.patch(teams, 'hr_exec_sites', lambda user: ['SITE-1'] if user == 'hrx@x' else [])
        f.session.user = 'hrx@x'

    def people(self):
        return [Row({'name': name, 'user_id': user, **self.records_of.get(name, {})}) for name, user in self.employees.items()]

    def day(self, name, site='SITE-1', **more):
        doc = self.entry(name, state='Approved', attendance_status='Present', work_from_home=0, shift='Day Shift')
        doc.update({'site': site, 'photo': '/private/files/a.jpg', 'latitude': 17.1, 'longitude': 78.1, 'accuracy_m': 5,
                    'check_in_time': NOW, 'remarks': 'r', 'review_remarks': 'seen', 'reviewed_by': 'pm@x',
                    'attendance': 'ATT-' + name}, **more)
        self.days['ATT-' + name] = Row(name='ATT-' + name, custom_field_entry=name, docstatus=1, status='Present')
        return doc

    def listed(self, user='hrx@x', **asked):
        self.frappe.session.user = user
        return self.m.exc.approved_days(**{'day': '2026-11-30', **asked})

    def names(self, *a, **k):
        return [r['name'] for r in self.listed(*a, **k)['days']]

    def test_hr_sees_the_approved_days_of_their_sites_only(self):
        self.assertEqual(self.names(), ['FAE-1'])
        self.assertEqual(self.names(site='SITE-1'), ['FAE-1'])
        self.assertEqual(self.names('hr@x'), ['FAE-1', 'FAE-2'], 'the HR Head')
        self.assertEqual(self.names('hr@x', site='SITE-2'), ['FAE-2'])

    def test_nobody_else_opens_the_list(self):
        only = 'Only the HR Exec of this site or the HR Head can cancel an approved day.'
        # pmhr@x: a project manager who is HR Head too; nosite@x: HR without a site.
        for user, asked in (*((u, {}) for u in ('pm@x', 'pmhr@x', 'admin@x', 'sup@x', 'clerk@x', 'worker@x', 'nosite@x')),
                            ('hrx@x', {'site': 'SITE-2'})):
            with self.subTest(user, **asked):
                self.assertEqual(self.code(lambda: self.listed(user, **asked)), 'not_allowed')
                with self.assertRaisesRegex(PermissionError, only):
                    self.listed(user, **asked)
        self.assertEqual(self.asked, [], 'refused before any day is read')

    def test_the_answer_holds_the_agreed_things_and_nothing_else(self):
        answer = self.listed()
        self.assertEqual(set(answer), {'days', 'more'})
        self.assertEqual(answer['days'], [dict(name='FAE-1', revision=2, employee='EMP-1', employee_name='Asha Worker',
                                               site='SITE-1', site_label='PROJ-1', shift='Day Shift', attendance_date=self.DAY,
                                               state='Approved')])
        self.assertEqual(set(self.asked[0][1]) | {'site_label'}, self.ROW | {'attendance'}, 'nothing else is read')

    def test_two_days_of_one_worker_on_one_date_are_told_apart_by_the_shift(self):
        # The recorded name of the shift: nothing is looked up, so a Shift Type that is gone still shows; without one: None.
        self.day('FAE-2', shift='Night Shift')
        self.day('FAE-3', shift=None)
        self.assertEqual([(r['name'], r['employee'], r['attendance_date'], r['shift']) for r in self.listed()['days']],
                         [('FAE-1', 'EMP-1', self.DAY, 'Day Shift'), ('FAE-2', 'EMP-1', self.DAY, 'Night Shift'),
                          ('FAE-3', 'EMP-1', self.DAY, None)])

    def test_a_day_a_later_leave_changed_is_not_listed(self):
        # The cancel would answer "This day changed after you opened it. Open it again." at every try.
        for change in ({'status': 'On Leave'}, {'status': 'Half Day'}, {'docstatus': 2}, {'docstatus': 0}, {'custom_field_entry': 'FAE-9'}):
            with self.subTest(change):
                self.day('FAE-1')
                self.day('FAE-3')
                self.days['ATT-FAE-1'].update(change)
                self.assertEqual(self.names(), ['FAE-3'])
        self.day('FAE-1', attendance=None)
        self.assertEqual(self.names(), ['FAE-3'])

    def test_hr_does_not_find_their_own_day(self):
        self.employees['EMP-2'] = 'other@x'
        self.day('FAE-3', employee='EMP-2')
        self.assertEqual(self.names(), ['FAE-1', 'FAE-3'])
        self.employees['EMP-1'] = 'hrx@x'
        self.assertEqual(self.names(), ['FAE-3'], 'the linked user')
        self.assertEqual(self.names('hr@x', site='SITE-1'), ['FAE-1', 'FAE-3'], 'another HR person does')
        # As `same_human`, under any account: a mail on the record, or the mobile of a second record of theirs.
        self.employees.update({'EMP-1': None, 'EMP-9': 'hrx@x'})
        self.records_of = {'EMP-1': {'company_email': 'HRX@x '}}
        self.assertEqual(self.names(), ['FAE-3'])
        self.records_of = {'EMP-1': {'cell_number': '+91 90000 00001'}, 'EMP-9': {'cell_number': '9000000001'}}
        self.assertEqual(self.names(), ['FAE-3'])
        from erpnext_drive_integrations.custom_hr import work_from_home
        self.assertEqual([work_from_home.same_human('hrx@x', e) for e in ('EMP-1', 'EMP-2')], [True, False], 'the same rule')

    def test_a_page_is_full_also_when_days_were_left_out(self):
        for n in range(3, 7):
            self.day(f'FAE-{n}')
        self.days['ATT-FAE-3']['status'] = 'On Leave'
        pages = [self.listed(start=start, limit=2) for start in (0, 2)]
        self.assertEqual([([r['name'] for r in p['days']], p['more']) for p in pages],
                         [(['FAE-1', 'FAE-4'], True), (['FAE-5', 'FAE-6'], False)])

    def test_a_switched_off_membership_or_site_opens_nothing(self):
        # The real teams.hr_exec_sites, its SQL run on a small database.
        import sqlite3
        from erpnext_drive_integrations.custom_hr import teams
        self.patch(teams, 'hr_exec_sites', self.exec_sites)
        self.patch(teams, 'holds_role', lambda user, role: role in self.frappe.roles.get(user, set()))
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.executescript('CREATE TABLE `tabField Site Member` (parent, user, enabled, team_role);'
                         'CREATE TABLE `tabField Site` (name, enabled);')

        def sql(query, values=None, pluck=False, **kw):
            rows = db.execute(query.replace('%s', '?'), values).fetchall()
            return [row[0] for row in rows] if pluck else rows
        self.patch(self.frappe.db, 'sql', sql)
        for membership, site, role, names in ((1, 1, 'HR Exec', ['FAE-1']), (0, 1, 'HR Exec', None), (1, 0, 'HR Exec', None),
                                              (1, 1, 'Supervisor', None)):
            with self.subTest(membership=membership, site=site, role=role):
                db.executescript('DELETE FROM `tabField Site Member`; DELETE FROM `tabField Site`;')
                db.execute('INSERT INTO `tabField Site Member` VALUES (?, ?, ?, ?)', ('SITE-1', 'hrx@x', membership, role))
                db.execute('INSERT INTO `tabField Site` VALUES (?, ?)', ('SITE-1', site))
                for asked in ({}, {'site': 'SITE-1'}):
                    if names:
                        self.assertEqual(self.names(**asked), names)
                    else:
                        self.assertEqual(self.code(lambda: self.listed(**asked)), 'not_allowed')

    def test_only_days_the_cancel_can_take_back(self):
        for more in ({'state': 'Submitted'}, {'state': 'Cancelled'}, {'state': 'Rejected'}, {'attendance_status': 'Absent'},
                     {'work_from_home': 1}, {'attendance_date': date(2026, 11, 29)}):
            with self.subTest(more):
                self.day('FAE-1', **more)
                self.assertEqual(self.names(), [])

    def test_one_day_is_asked_for_never_a_later_one(self):
        for day in (None, '', '2026-12-02'):
            self.assertEqual(self.code(lambda: self.listed(day=day)), 'day_invalid', day)
        self.assertTrue(self.refused(lambda: self.listed(day='yesterday')))

    def test_it_is_paged(self):
        for n in range(3, 6):
            self.day(f'FAE-{n}')
        pages = [self.listed(start=start, limit=2) for start in (0, 2, 4)]
        self.assertEqual([([r['name'] for r in p['days']], p['more']) for p in pages],
                         [(['FAE-1', 'FAE-3'], True), (['FAE-4', 'FAE-5'], False), ([], False)])
        for asked in ({'start': -1}, {'limit': 0}, {'limit': 51}, {'limit': 'all'}):
            self.assertEqual(self.code(lambda: self.listed(**asked)), 'paging_invalid', asked)

    def test_the_worker_opens_their_own_cancelled_day_only(self):
        self.day('FAE-1', state='Cancelled')
        opened = lambda user, name='FAE-1': (setattr(self.frappe.session, 'user', user), self.m.exc.cancelled_day(name))[1]
        self.assertEqual(opened('worker@x'), dict(name='FAE-1', revision=2, employee='EMP-1', employee_name='Asha Worker',
                                                  site='SITE-1', site_label='PROJ-1', attendance_date=self.DAY, shift='Day Shift', state='Cancelled'))
        self.assertEqual(set(opened('worker@x')), self.ROW)
        self.day('FAE-1', state='Cancelled', shift=None)
        self.assertIsNone(opened('worker@x')['shift'])
        self.day('FAE-1', state='Cancelled')
        for user in ('other@x', 'sup@x', 'pm@x', 'hr@x', 'hrx@x', 'admin@x'):  # HR reads it on its exception
            self.assertEqual(self.code(lambda: opened(user)), 'not_allowed', user)
        for state in ('Draft', 'Submitted', 'Verified', 'Approved', 'Rejected', 'Returned'):
            self.day('FAE-1', state=state)
            self.assertEqual(self.code(lambda: opened('worker@x')), 'not_allowed', state)
        for name in ('FAE-9', None, '', ['name', 'like', '%']):  # an unknown name says the same: nothing to learn from it
            self.assertEqual(self.code(lambda: opened('worker@x', name)), 'not_allowed', name)
        self.day('FAE-1', state='Cancelled')
        self.employees['EMP-1'] = None
        self.assertEqual(self.code(lambda: opened('worker@x')), 'not_allowed', 'a worker without an account')

    def test_the_photo_and_the_place_open_to_hr_only_after_the_cancel(self):
        # `entry` and `entry_photo` ask may_see_entry for HR: no exception yet, so an approved day in the list stays shut.
        for user in ('hrx@x', 'hr@x'):
            self.assertFalse(self.m.exc.may_see_entry('FAE-1', user))

    def test_the_calls_are_reads(self):
        source = (HR / 'api.py').read_text(encoding='utf-8')
        for name in ('attendance_days_approved', 'attendance_day_cancelled'):
            self.assertRegex(source, r"@frappe\.whitelist\(methods=\['GET'\]\)\ndef " + name)


class HalfDayTold(Base):
    """P24 (owner, 23 December 2026, #225): `my_attendance`, `team` and `entry` say whether a cancelled day is now a Half Day:
    one value, to the people who read the row already. The real query on a small database."""

    def setUp(self):
        super().setUp()
        import sqlite3
        from erpnext_drive_integrations.custom_hr import api
        self.api, self.asked, self.f = api, [], self.frappe
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.executescript('CREATE TABLE `tabField Attendance Entry` (name, employee, attendance_date, shift);'
                              'CREATE TABLE `tabAttendance` (employee, attendance_date, shift, status, docstatus, custom_field_entry);')
        self.patch(self.f.db, 'sql', self.sql)
        self.team_rows = []

    def sql(self, query, values=None, as_dict=False, pluck=False):
        if 'tabField Worker Assignment' in query:
            return [Row(total=len(self.team_rows), missing=0)] if 'COUNT(*)' in query else [Row(r) for r in self.team_rows]
        self.asked.append(values['names'])
        found = self.db.execute(query.replace('%(names)s', f"({','.join('?' * len(values['names']))})"), values['names']).fetchall()
        return found

    def add(self, name, shift='Day', state='Cancelled', day='2026-11-30', **attendance):
        self.db.execute('INSERT INTO `tabField Attendance Entry` VALUES (?, ?, ?, ?)', (name, 'EMP-1', day, shift))
        a = {'employee': 'EMP-1', 'attendance_date': day, 'on_shift': shift, 'status': 'Half Day', 'docstatus': 1,
             'custom_field_entry': None, **attendance}
        self.db.execute('INSERT INTO `tabAttendance` VALUES (?, ?, ?, ?, ?, ?)', tuple(a.values()))
        return Row(name=name, state=state)

    def told(self, *rows):
        return {r['name']: r['half_day'] for r in self.m.exc.tell_half_day(list(rows))}

    def test_a_half_day_not_counted_or_something_else_decides(self):
        # HR's Half Day of the other shift has no entry: nobody is told that the night is not counted.
        self.assertEqual(self.told(self.add('HALF'), self.add('NIGHT', shift='Night', docstatus=2)), {'HALF': True, 'NIGHT': None})
        by_hand = {'on_shift': None}  # hr_writes.attendance_mark, a leave and the Desk record a day without a shift
        approved = {'on_shift': 'Other', 'custom_field_entry': 'FAE-9'}  # the worker's other shift of the date changes nothing
        for want, cases in (
                (False, ({'docstatus': 2}, {'docstatus': 0}, {'status': 'Absent'}, {'status': 'Absent', **by_hand}, approved,
                         {**approved, 'status': 'Present'}, {'on_shift': 'Other', 'status': 'Absent'},
                         {'on_shift': 'Other', 'status': 'Present', 'docstatus': 2}, {'employee': 'EMP-2'}, {'attendance_date': '2026-11-29'})),
                (None, ({'status': 'Present', **by_hand}, by_hand, {'on_shift': ''}, {'status': 'On Leave', **by_hand}, {'status': 'Present'},
                        {'status': 'On Leave'}, {'status': 'Work From Home', **by_hand}, {'on_shift': 'Other'},
                        {'on_shift': 'Other', 'status': 'Present'}, {'on_shift': 'Other', 'status': 'Present', 'custom_field_entry': ''},
                        {'on_shift': 'Other', 'status': 'On Leave'}, {'status': 'Present', 'custom_field_entry': 'FAE-9'}))):
            for more in cases:
                with self.subTest(more):
                    self.db.executescript('DELETE FROM `tabAttendance`; DELETE FROM `tabField Attendance Entry`;')
                    self.assertEqual(self.told(self.add('FAE-1', **more)), {'FAE-1': want})

    def test_a_half_day_hr_corrected_to_present_is_not_called_uncounted(self):
        row = self.add('FAE-1')
        self.assertEqual(self.told(row), {'FAE-1': True})
        self.db.execute("UPDATE `tabAttendance` SET docstatus=2")
        self.db.execute("INSERT INTO `tabAttendance` VALUES ('EMP-1', '2026-11-30', 'Day', 'Present', 1, NULL)")
        self.assertEqual(self.told(row), {'FAE-1': None})

    def test_any_other_state_has_no_value_and_nothing_is_read(self):
        for state in ('Draft', 'Submitted', 'Verified', 'Approved', 'Rejected', 'Returned', None):
            self.assertEqual(self.told(self.add('FAE-1', state=state)), {'FAE-1': None}, state)
        self.assertEqual(self.asked, [])

    def test_my_attendance_says_it(self):
        self.patch(self.api, 'require_user', lambda: 'worker@x')
        self.employees['EMP-1'] = 'worker@x'
        rows = [self.add('FAE-1'), self.add('FAE-2', day='2026-11-29', docstatus=2), self.add('FAE-3', state='Approved')]
        self.patch(self.f.db, 'get_value', lambda *a, **k: 'EMP-1')
        self.patch(self.f, 'get_all', lambda *a, **k: rows)
        self.assertEqual([(r['name'], r['half_day']) for r in self.api.my_attendance()],
                         [('FAE-1', True), ('FAE-2', False), ('FAE-3', None)])

    def test_my_team_says_it_only_where_the_entry_may_be_opened(self):
        api = self.api
        for name, value in (('require_user', lambda: 'sup@x'), ('require_site', lambda site: Row(name=site)),
                            ('site_access', lambda site, role, user: role == 'Supervisor'), ('supervised_users', lambda site, user: [])):
            self.patch(api, name, value)
        for name, value in (('may_request', lambda site, user: False), ('marking_departments', lambda site, user: {'Civil'}),
                            ('project_manager_anywhere', lambda user: False)):
            self.patch(api.teams, name, value)
        self.patch(api.service, 'shift_details', lambda site, shift: {'attendance_date': '2026-11-30'})
        from unittest import mock
        import erpnext_drive_integrations.custom_hr as package
        faces = types.SimpleNamespace(may_ask_reregistration=lambda *a: False)
        with mock.patch.object(package, 'face_sync', faces, create=True):
            self.team_answer(api)

    def team_answer(self, api):
        self.patch(self.f, 'get_all', lambda *a, **k: [])
        self.team_rows = [Row(employee=f'E{n}', department='Civil', supervisor='sup@x', entry=self.add(f'FAE-{n}', **more).name,
                              state=state, captured_by=by, responsible_supervisor=by)
                          for n, state, by, more in ((1, 'Cancelled', 'sup@x', {}), (2, 'Cancelled', 'sup@x', {'day': '2026-11-29', 'docstatus': 2}),
                                                     (3, 'Cancelled', 'sup2@x', {}), (4, 'Approved', 'sup@x', {}))]
        self.assertEqual([(w.employee, w.entry, w.half_day) for w in api.team('SITE-1', 'Day')['workers']],
                         [('E1', 'FAE-1', True), ('E2', 'FAE-2', False), ('E3', None, None), ('E4', 'FAE-4', None)])
        self.assertEqual(self.asked, [['FAE-1', 'FAE-2']], "another supervisor's entry is not even read")

    def test_an_entry_says_it_to_whoever_may_open_it(self):
        api = self.api
        self.patch(api, 'require_user', lambda: 'sup@x')
        for name in ('person_name', 'role_word', 'ready_for_approval'):
            self.patch(api.service, name, lambda *a: None)
        doc = self.add('FAE-1')
        self.patch(self.f, 'get_doc', lambda *a: doc)
        self.patch(api, 'seen_by', lambda doc: True)
        self.assertIs(api.entry('FAE-1')['half_day'], True)
        self.db.execute("UPDATE `tabAttendance` SET docstatus=2")
        self.assertIs(api.entry('FAE-1')['half_day'], False)
        self.db.execute("UPDATE `tabAttendance` SET docstatus=1, status='Present', shift=NULL")
        self.assertIsNone(api.entry('FAE-1')['half_day'])
        self.asked.clear()
        self.patch(api, 'seen_by', lambda doc: False)
        self.assertTrue(self.refused(lambda: api.entry('FAE-1')))
        self.assertEqual(self.asked, [])


class EarlierVerifiers(Base):
    """P325 (owner's agent, 22 December 2026, on #484): whoever verified an earlier version of an entry is kept when it
    is sent again and its verifier is cleared, so they neither record that day nor approve it. The entry's real
    controller runs at every save here, as Frappe runs it."""
    DAY, EARLIER = date(2026, 11, 30), 'Field Attendance Earlier Verifier'
    PATHS = ('erpnext_drive_integrations.custom_hr.doctype.field_attendance_entry.field_attendance_entry',
             'erpnext_drive_integrations.custom_hr.patches.earlier_verifiers')

    def setUp(self):
        super().setUp()
        self.guards = self.real_guards()
        import importlib
        for path in self.PATHS:
            sys.modules.pop(path, None)
            self.addCleanup(sys.modules.pop, path, None)
        controller, self.patch_module = (importlib.import_module(path) for path in self.PATHS)

        class Entry(Row, controller.FieldAttendanceEntry):
            def get_doc_before_save(self):
                return self['_before']

        def entry(name='FAE-1', **more):
            doc = Entry(self.entry(name, **more), flags=types.SimpleNamespace(field_service=False))
            doc['_before'] = Row(doc)
            self.entries[name] = doc
            return doc

        def save(doc):
            doc.flags.field_service = True
            if doc.doctype == self.EARLIER:
                self.earlier.append((doc.entry, doc.user))
                return
            doc.validate()
            doc.on_update()
            doc['_before'] = Row(doc)

        self.kept, self.earlier = entry, []
        from erpnext_drive_integrations.custom_hr import presence
        s = self.m.service
        for name, value in (('save', save), ('site_access', lambda *a: True), ('engineer_leads', lambda *a: False),
                            ('verifier_for', lambda *a: None), ('approve_without_review', lambda doc: False),
                            ('notify_approvers', lambda *a: None)):
            self.patch(s, name, value)
        self.patch(self.m.domain, 'verification_needed', lambda *a: False)
        self.patch(presence, 'guard', lambda act: None)
        base = self.frappe.db.exists

        def exists(doctype, filters=None, *a, **k):
            if doctype != self.EARLIER:
                return base(doctype, filters, *a, **k)
            return any(entry in filters['entry'][1] and user == filters['user'] for entry, user in self.earlier)
        self.patch(self.frappe.db, 'exists', exists)

    def sent_again(self, *verifiers):
        """FAE-1, verified by each of these in turn, returned and sent again after each."""
        doc = self.kept(attendance_status='Present', photo='/private/files/a.jpg', check_in_time=NOW)
        for user in verifiers:
            doc.update(state='Verified', verified_by=user)
            self.m.service.save(doc)
            doc['state'] = 'Returned'
            self.frappe.session.user = 'sup@x'
            self.assertEqual(self.m.service.submit_entry('FAE-1')['state'], 'Submitted')
            self.assertIsNone(doc.verified_by, 'the new version is checked anew')
        return doc

    def test_every_earlier_verifier_is_kept_once(self):
        doc = self.sent_again('hr@x', 'eng@x', 'hr@x')
        self.assertEqual(self.earlier, [('FAE-1', 'hr@x'), ('FAE-1', 'eng@x')])
        doc.update(verified_by='eng2@x')
        self.m.service.save(doc)
        doc.update(verified_by='eng3@x')  # replaced without being cleared: kept too
        self.m.service.save(doc)
        self.assertEqual(self.earlier[2:], [('FAE-1', 'eng2@x')])

    def test_an_earlier_verifier_records_that_day_nowhere(self):
        self.frappe.roles['hr2@x'] = {'HR Manager'}
        name = self.m.exc.open_for(self.sent_again('hr@x', 'eng@x'), 'pm@x', 'Supervisor')
        x = self.m.exc
        self.assertEqual(x.hr_attendance_refusal('EMP-1', self.DAY, 'hr@x', False, name), 'own_record', 'on the phone')
        self.frappe.session.user = 'hr@x'
        attendance = Row(employee='EMP-1', attendance_date=self.DAY, status='Present', is_new=lambda: True,
                         flags=types.SimpleNamespace(field_service=False))
        self.assertEqual(self.code(lambda: self.guards.validate_attendance(attendance)), 'own_record', 'the Desk')
        self.assertEqual(x.hr_to_tell(self.exceptions[name]), ['hr2@x'], 'nor told')
        self.assertIsNone(x.hr_attendance_refusal('EMP-1', self.DAY, 'hr2@x', False, name), 'another HR person')

    def test_nor_approves_the_entry_alone_or_in_a_batch(self):
        from erpnext_drive_integrations.custom_hr import api
        s, doc = self.m.service, self.sent_again('pm@x')
        self.frappe.session.user = 'pm@x'
        self.assertEqual(self.code(lambda: s.review_entry('FAE-1', 'Approve')), 'own_record')
        self.assertEqual(s.review_many(['FAE-1'], 'Approve')[0]['rule'], 'own_record')
        for decision in ('Approve', 'Reject'):
            with self.assertRaisesRegex(PermissionError, 'You checked an earlier version of this entry'):
                s.review_entry('FAE-1', decision)
        doc['verified_by'] = 'pm@x'  # its verifier now: the words they had
        with self.assertRaisesRegex(PermissionError, 'A different approver must review this verified record'):
            s.review_entry('FAE-1', 'Approve')
        doc['verified_by'] = None
        self.patch(api, 'approval_access', lambda doc, user: True)
        self.assertEqual((api.can_review(doc, 'pm@x'), api.can_review(doc, 'pm2@x')), (False, True), 'nor offered')
        self.frappe.session.user = 'pm2@x'
        self.assertEqual(s.review_entry('FAE-1', 'Approve')['state'], 'Approved', 'another project manager')

    def test_the_patch_gives_the_lost_ones_back_from_the_history_once(self):
        data = lambda *changes: json.dumps({'changed': [list(c) for c in changes]})
        versions = [Row(docname='FAE-1', data=data(('state', 'Submitted', 'Verified'), ('verified_by', '', 'hr@x'))),
                    Row(docname='FAE-1', data=data(('verified_by', 'hr@x', ''), ('state', 'Returned', 'Draft'))),
                    Row(docname='FAE-1', data=data(('verified_by', 'hr@x', ''))),  # verified again later
                    Row(docname='FAE-1', data=data(('verified_by', 'eng@x', 'gone@x'), ('verified_by', 'gone@x', ''))),
                    Row(docname='FAE-GONE', data=data(('verified_by', 'eng@x', '')))]
        asked, base = [], self.frappe.db.exists
        self.patch(self.frappe, 'get_all', lambda doctype, filters=None, **kw: asked.append((doctype, filters)) or versions)
        self.patch(self.frappe.db, 'exists', lambda doctype, name=None, *a: name not in ('gone@x', 'FAE-GONE')
                   if doctype in ('User', 'Field Attendance Entry') else base(doctype, name))
        for given in (2, 0):  # run again, nothing changes: only what it writes is counted
            said = io.StringIO()
            with contextlib.redirect_stdout(said):
                self.patch_module.execute()
            self.assertEqual(self.earlier, [('FAE-1', 'hr@x'), ('FAE-1', 'eng@x')])
            self.assertIn(f'{given} given back from the version history, 2 skipped', said.getvalue())
            self.assertNotIn('@x', said.getvalue())
        self.assertEqual((asked[0][0], asked[0][1]['ref_doctype']), ('Version', 'Field Attendance Entry'))
        self.assertIn('erpnext_drive_integrations.custom_hr.patches.earlier_verifiers',
                      (ROOT / 'erpnext_drive_integrations/patches.txt').read_text(encoding='utf-8').split('[post_model_sync]')[1])

    def test_nobody_edits_or_deletes_them(self):
        import importlib
        path = 'erpnext_drive_integrations.custom_hr.doctype.field_attendance_earlier_verifier.field_attendance_earlier_verifier'
        sys.modules.pop(path, None)
        self.addCleanup(sys.modules.pop, path, None)
        row = importlib.import_module(path).FieldAttendanceEarlierVerifier()
        row.flags = types.SimpleNamespace(field_service=False)
        for change in (row.validate, row.on_trash):
            with self.assertRaises(PermissionError):
                change()
        shape = json.loads((HR / 'doctype/field_attendance_earlier_verifier/field_attendance_earlier_verifier.json')
                           .read_text(encoding='utf-8'))
        self.assertEqual((shape['permissions'], {f['fieldname']: (f['fieldtype'], f['options']) for f in shape['fields']}),
                         ([], {'entry': ('Link', 'Field Attendance Entry'), 'user': ('Link', 'User')}),
                         'nobody has a right on it; a Link: a renamed account stays')


if __name__ == '__main__':
    unittest.main()
