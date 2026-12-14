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
        self.records, self.alert_store, self.alert_writes = {}, {}, []
        self.entries, self.singles, self.saved_entries, self.attendance, self.locked = {}, {}, [], {}, []
        self.employees = {'EMP-1': None}
        f.enqueue = lambda *a, **k: None
        f.UniqueValidationError = type('UniqueValidationError', (Exception,), {})

        def get_value(doctype, filters=None, fields=None, as_dict=False, **kw):
            if doctype == ALERT:
                row = next((d for d in self.alert_store.values() if matches(d, filters)), None)
                return Row(name=row['name'], status=row.get('status')) if row else None
            if doctype == EXCEPTION and isinstance(filters, dict):
                return next((n for n, d in self.exceptions.items() if matches(d, filters)), None)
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
            return []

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
            savepoint=lambda name: None, rollback=lambda **k: None, sql=lambda *a, **k: self.locked.append(a))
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
        self.patch(s, 'approval_access', lambda doc, user: user.startswith('pm'))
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


class Alerts(Base):
    def test_the_project_managers_are_told_with_no_names_and_a_link(self):
        # P159: a rejection's exception is the project manager's (attendance is theirs alone), the one who rejected
        # included; HR is not told, except the project's HR Exec, who records a corrected day.
        answer = self.rejected(remarks='Asha Worker was not on site, Sam Supervisor marked her')
        name = answer['exception']
        told = {user for user, _, ref in self.bells if ref == name}
        self.assertEqual(told, {'pm@x', 'pmhr@x'}, 'the project managers of the site')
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
        for user in ('clerk@x', 'sup@x'):
            self.as_user(user)
            self.assertEqual(self.code(lambda: x.listing()), 'not_allowed', user)
            self.assertEqual(self.code(lambda: x.read(self.name)), 'not_allowed', user)
            self.assertEqual(self.code(lambda: x.review(self.name, 'Process', 'Fixed')), 'not_allowed', user)
        self.as_user('pm@x')
        self.assertEqual([(r['name'], r['can_review']) for r in x.listing()], [(self.name, True)],
                         'the project manager who rejected reviews it')
        for user in ('hr@x', 'admin@x', 'hrx@x'):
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
        self.assertEqual(x.query('admin@x'), '')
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
        self.assertEqual(self.code(lambda: self.review(state='Closed', cause='Supervisor')), 'action_needed')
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
                         ('Rejection\nSupervisor review\nNo-location review', 'Rejection'))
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
        self.assertIn("@frappe.whitelist(methods=['GET'])\ndef attendance_exceptions(site=None, state=None, kind=None):",
                      api)
        self.assertIn("@frappe.whitelist(methods=['GET'])\ndef attendance_exception_detail(name):", api)
        self.assertIn("@frappe.whitelist(methods=['POST'])\ndef attendance_exception_review(name, cause=None, "
                      "action_taken=None, state=None, revision=None, request_id=None,\n"
                      "                                attendance_record=None, correction_reason=None):", api)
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
        guard = (HR / 'guards.py').read_text(encoding='utf-8').split('def validate_attendance(')[1].split('\ndef ')[0]
        self.assertIn('attendance_exception.allows_hr_attendance(', guard)
        self.assertLess(guard.index('allows_hr_attendance('), guard.index('frappe.throw('))

    def test_nothing_creates_attendance(self):
        # P243: every call in the module that names Attendance (as an argument, or as a record's doctype) only
        # reads it, except one get_doc in `record_day`, behind the owner's switch, inserted and submitted as the
        # signed-in person (never past permissions).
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
                if how == 'frappe.db.get_value':
                    continue
                self.assertEqual((function.name, how), ('record_day', 'frappe.get_doc'))
                made.append(function)
        self.assertEqual(len(made), 1)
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
        self.assertEqual(self.code(self.record), 'not_allowed', 'the HR Exec who marked it')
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

if __name__ == '__main__':
    unittest.main()
