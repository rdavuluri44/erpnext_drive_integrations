"""The Desk's Inbox and the phone's Inbox tab (P121, step 2), and tasks made from chat messages.

Offline. The grouping rules have no Frappe in them and run for real. The calls and the record readers are the
project's own modules, imported for real, over a stand-in for Frappe kept in memory; the live part is the test site.
"""
import datetime
import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

TODAY = datetime.date(2026, 11, 29)
NOW = datetime.datetime(2026, 11, 29, 9, 0, 0)


class Doc(dict):
    def __init__(self, doctype, store, **values):
        super().__init__(values)
        self.doctype, self.store, self.flags = doctype, store, types.SimpleNamespace(from_service=False)

    name = property(lambda self: self.get('name'))

    def set(self, key, value):
        self[key] = value

    def append(self, key, row):
        self.setdefault(key, []).append(dict(row))

    def insert(self, ignore_permissions=False):
        assert self.flags.from_service, 'only the service writes tasks'
        self['name'] = 'TASK-%05d' % (len(self.store[self.doctype]) + 1)
        self['creation'] = NOW
        self.store[self.doctype][self['name']] = self
        return self


class Site:
    """The parts of Frappe the Inbox uses, over dictionaries. `readable` is what each person may open;
    `admins` may read system alerts; Workflow Actions name the users Frappe's own condition would let act."""

    def __init__(self):
        self.user = 'Guest'
        self.conf = {}
        self.readable, self.admins, self.doctypes, self.titles, self.fields = {}, set(), set(), {}, {}
        self.store = {}

    def match(self, row, filters):
        for key, want in (filters or {}).items():
            have = row.get(key)
            if isinstance(want, (list, tuple)):
                op, value = want
                if op == 'in' and have not in value:
                    return False
                if op == 'is' and value == 'set' and not have:
                    return False
                if op == '>=' and (have is None or str(have)[:19] < str(value)[:19]):
                    return False
            elif have != want and not (want == 1 and have is True):
                return False
        return True

    def get_all(self, doctype, filters=None, fields=None, pluck=None, order_by=None, limit=None, **_):
        found = [dict(row, name=row.get('name', key)) for key, row in self.store.get(doctype, {}).items()
                 if self.match(row, filters)]
        if pluck:
            return [row.get(pluck) for row in found]
        return [{k: row.get(k) for k in fields} for row in found]

    def get_list(self, doctype, filters=None, fields=None, order_by=None, limit_page_length=None):
        rows = self.get_all(doctype, filters, fields=list(fields) + (['users'] if doctype == 'Workflow Action'
                                                                    else []))
        if doctype == 'Workflow Action':
            rows = [r for r in rows if self.user in (r.get('users') or ())]
            for r in rows:
                r.pop('users', None)
        if doctype == 'System Alert' and self.user not in self.admins:
            return []
        return rows

    def get_value(self, doctype, filters, fieldname, as_dict=False):
        if doctype == 'DocType':
            return filters if filters in self.doctypes else None
        if isinstance(filters, str):
            row = self.store.get(doctype, {}).get(filters)
        else:
            row = next((r for r in self.store.get(doctype, {}).values() if self.match(r, filters)), None)
        if row is None:
            return None
        if isinstance(fieldname, (list, tuple)):
            return {key: row.get(key) for key in fieldname}
        return row.get(fieldname)

    def exists(self, doctype, filters=None):
        if doctype == 'DocType':
            return filters in self.doctypes
        return any(self.match(r, filters) for r in self.store.get(doctype, {}).values())

    def has_permission(self, doctype, ptype='read', doc=None):
        if doctype == 'System Alert':
            return self.user in self.admins
        return (doctype, doc) in self.readable.get(self.user, set())


SITE = Site()
frappe = types.ModuleType('frappe')
frappe.session = type('Session', (), {'user': property(lambda self: SITE.user)})()
frappe.conf = type('Conf', (), {'get': lambda self, key, default=None: SITE.conf.get(key, default)})()
frappe.flags = types.SimpleNamespace(in_install=False, in_migrate=False, in_patch=False)
frappe.db = types.SimpleNamespace(get_value=lambda *a, **k: SITE.get_value(*a, **k),
                                  exists=lambda *a, **k: SITE.exists(*a, **k),
                                  set_value=lambda doctype, name, field, value, update_modified=True:
                                  SITE.store[doctype][name].__setitem__(field, value),
                                  escape=lambda value: "'" + str(value).replace("'", "''") + "'")
frappe.get_all = lambda *a, **k: SITE.get_all(*a, **k)
frappe.get_list = lambda *a, **k: SITE.get_list(*a, **k)
frappe.has_permission = lambda *a, **k: SITE.has_permission(*a, **k)
frappe.get_doc = lambda doctype, name, for_update=False: SITE.store[doctype][name]
frappe.new_doc = lambda doctype: Doc(doctype, SITE.store)


class Meta:
    def __init__(self, doctype):
        self.doctype = doctype

    def get_title_field(self):
        return SITE.titles.get(self.doctype, 'name')

    def has_field(self, field):
        return field in SITE.fields.get(self.doctype, ())


frappe.get_meta = Meta
frappe.whitelist = lambda **kw: (lambda fn: fn)
frappe.AuthenticationError = type('AuthenticationError', (Exception,), {})
frappe.PermissionError = type('PermissionError', (Exception,), {})


def _throw(message, exc=Exception):
    raise exc(message)


frappe.throw = _throw
utils = types.ModuleType('frappe.utils')
utils.cint = lambda value: int(value or 0)
utils.getdate = lambda value: value if isinstance(value, datetime.date) else datetime.date.fromisoformat(str(value)[:10])
utils.nowdate = lambda: TODAY.isoformat()
utils.now_datetime = lambda: NOW
utils.strip_html = lambda text: __import__('re').sub(r'<[^>]*>', '', text)
frappe.utils = utils
sessions = types.ModuleType('frappe.sessions')
sessions.get_csrf_token = lambda: 'token-for-' + SITE.user
frappe.sessions = sessions
sys.modules.update({'frappe': frappe, 'frappe.utils': utils, 'frappe.sessions': sessions})
# P297: notices marked read drop the person's phone app home; the home itself is tested in test_app_home.py.
HOMES = []
HOME = types.SimpleNamespace(changed=HOMES.append)
sys.modules['erpnext_drive_integrations.phone_app.home'] = HOME

from erpnext_drive_integrations.team_tasks import api, inbox, inbox_rules, rules  # noqa: E402

D = datetime.timedelta
HEAD, MECH, OTHER, ADMIN, SUP = ('head@example.net', 'mech@example.net', 'other@example.net', 'admin@example.net',
                                 'sup@example.net')


def stamp(days_ago=0, hours=0):
    return NOW - D(days=days_ago, hours=hours)


class Grouping(unittest.TestCase):
    """The rules: what goes where, once each."""

    def test_an_approval_the_service_also_recorded_is_one_line_with_the_services_reason(self):
        found = inbox_rules.decisions(
            approvals=[{'doctype': 'Purchase Order', 'name': 'PO-1', 'state': 'Pending', 'since': stamp(2)}],
            records=[{'doctype': 'Purchase Order', 'name': 'PO-1', 'reason': 'verify', 'state': 'Pending',
                      'since': stamp(2), 'deadline': None, 'site': 'North'}])
        self.assertEqual([(i['key'], i['kind'], i['site']) for i in found], [('Purchase Order/PO-1', 'verify', 'North')])

    def test_deadlines_first_then_the_oldest_with_confirmations_and_unassigned_work_among_them(self):
        found = inbox_rules.decisions(
            approvals=[{'doctype': 'Leave Application', 'name': 'L-new', 'since': stamp(0)},
                       {'doctype': 'Leave Application', 'name': 'L-old', 'since': stamp(5)}],
            records=[{'doctype': 'Expense Claim', 'name': 'E-due', 'since': stamp(1), 'deadline': stamp(-3)}],
            confirm=[{'name': 'T-done', 'title': 'Oil change', 'due_date': TODAY - D(days=1),
                      'completed_on': stamp(1)}],
            unassigned=[{'name': 'T-free', 'title': 'Renew insurance', 'due_date': None},
                        {'name': 'T-done', 'title': 'twice'}])
        self.assertEqual([(i['name'], i['kind']) for i in found],
                         [('T-done', 'confirm'), ('E-due', 'approval'), ('L-old', 'approval'),
                          ('L-new', 'approval'), ('T-free', 'unassigned')])

    def test_alerts_open_the_information_most_serious_first_and_never_clear_by_reading(self):
        found = inbox_rules.notices(
            logs=[{'name': 'N1', 'subject': 'Hello', 'read': 0, 'at': stamp(0)}],
            alerts=[{'name': 'A-warn', 'title': 'Disk', 'severity': 'warning', 'since': stamp(0)},
                    {'name': 'A-crit', 'title': 'Backup failed', 'severity': 'critical', 'since': stamp(1)}])
        self.assertEqual([n['key'] for n in found], ['alert/A-crit', 'alert/A-warn', 'log/N1'])
        self.assertEqual(inbox_rules.read_keys(['alert/A-crit', 'log/N1', 'record/R1', 'log/N1', 7, 'x/y']),
                         {'log': ['N1'], 'record': ['R1']})

    def test_a_notice_record_keeps_its_own_sentence(self):
        # acts-21's check on the test site, 29 November 2026: the notification service's notice carries a sentence
        # (`subject`), and that sentence is its line in the Inbox.
        found = inbox_rules.notices(records=[{'record': 'R9', 'doctype': 'Field Attendance Entry', 'name': 'F-9',
                                              'subject': 'Your check-in was approved', 'at': stamp(0)}])
        self.assertEqual(found[0]['subject'], 'Your check-in was approved')

    def test_a_notice_about_something_waiting_for_me_is_not_repeated_and_a_record_and_a_log_are_one(self):
        found = inbox_rules.notices(
            logs=[{'name': 'N1', 'subject': 'Your leave was approved', 'doctype': 'Leave Application',
                   'docname': 'L-1', 'read': 0, 'at': stamp(1)},
                  {'name': 'N2', 'subject': 'Please approve', 'doctype': 'Purchase Order', 'docname': 'PO-1',
                   'read': 0, 'at': stamp(0)}],
            records=[{'record': 'R1', 'doctype': 'Leave Application', 'name': 'L-1', 'reason': 'approved',
                      'at': stamp(1)},
                     {'record': 'R2', 'doctype': 'Field Attendance Entry', 'name': 'F-1', 'reason': 'approved',
                      'at': stamp(0, 2)},
                     {'record': 'R3', 'doctype': 'Field Attendance Entry', 'name': 'F-2', 'read': True,
                      'at': stamp(0, 1)}],
            waiting={'Purchase Order/PO-1'})
        self.assertEqual([(n['key'], n['name']) for n in found],
                         [('record/R2', 'F-1'), ('log/N1', 'L-1')], 'a read notice has cleared')
        self.assertEqual(found[1]['subject'], 'Your leave was approved')
        self.assertEqual(found[1]['reason'], 'approved', "P325: the log keeps the record's reason (the app's word)")
        read_log = inbox_rules.notices(logs=[{'name': 'N1', 'doctype': 'Leave Application', 'docname': 'L-1',
                                              'read': 1, 'at': stamp(1)}],
                                       records=[{'record': 'R1', 'doctype': 'Leave Application', 'name': 'L-1',
                                                 'at': stamp(1)}])
        self.assertEqual(read_log, [], 'read in the business system: the record about it does not come back')

    def test_a_records_word_goes_to_its_own_notification_only(self):
        # P24: an earlier notification about the same entry ("Attendance approved") must not open as the cancelled day.
        entry = {'doctype': 'Field Attendance Entry', 'docname': 'F-1', 'read': 0, 'at': stamp(1)}
        found = inbox_rules.notices(
            logs=[dict(entry, name='N1', subject='Attendance approved'), dict(entry, name='N2', subject='HR cancelled it')],
            records=[{'record': 'R1', 'doctype': 'Field Attendance Entry', 'name': 'F-1', 'reason': 'day_cancelled',
                      'subject': 'HR cancelled it', 'at': stamp(1)}])
        self.assertEqual({n['key']: n['reason'] for n in found}, {'log/N1': None, 'log/N2': 'day_cancelled'})

    def test_the_dashboards_are_the_sites_own_names_or_neutral_defaults(self):
        self.assertEqual(inbox_rules.dashboard_names([' One ', {'name': 'Two'}, 'One', '', 5]), ['One', 'Two'])
        self.assertEqual(inbox_rules.dashboard_names(None), list(inbox_rules.DEFAULT_DASHBOARDS))
        self.assertEqual(inbox_rules.dashboard_names('Finance'), list(inbox_rules.DEFAULT_DASHBOARDS))
        self.assertEqual(len(inbox_rules.dashboard_names(['x%d' % i for i in range(30)])), inbox_rules.MAX_DASHBOARDS)

    def test_parts_without_a_source_are_examples_and_say_so(self):
        whole = inbox_rules.home('member', False, [], {'groups': {}, 'counts': {}}, [],
                                 dashboards=inbox_rules.example_dashboards(['Finance']), today=TODAY)
        self.assertTrue(whole['cards']['mail']['example'] and whole['cards']['chat']['example'])
        self.assertTrue(all(line.startswith('Example') for line in
                            whole['cards']['mail']['lines'] + whole['cards']['chat']['lines']))
        self.assertTrue(whole['dashboards'][0]['example'])
        self.assertFalse(whole['cards']['approvals']['example'], 'approvals are real')
        self.assertIsNone(whole['team'])
        self.assertEqual(list(whole['headings']), list(inbox_rules.GROUPS))

    def test_the_approvals_card_counts_approvals_only_and_tells_alerts_apart(self):
        decide = inbox_rules.decisions(approvals=[{'doctype': 'X', 'name': '1'}], confirm=[{'name': 'T'}])
        inform = inbox_rules.notices(alerts=[{'name': 'A', 'severity': 'critical'}])
        card = inbox_rules.home('top', True, decide, {}, inform, today=TODAY)['cards']['approvals']
        self.assertEqual((card['count'], card['alerts']), (1, 1))

    def test_the_phones_inbox_has_no_tasks(self):
        answer = inbox_rules.phone_inbox([{'kind': 'approval'}, {'kind': 'confirm'}, {'kind': 'unassigned'}],
                                         [{'unread': True}, {'unread': False}], today=TODAY)
        self.assertNotIn('work', answer)
        self.assertEqual(answer['counts'], {'decide': 1, 'unread': 1})


def done(name, responsible, department, given_days_ago, finished_days_ago, due_days_ago=None, **more):
    task = {'name': name, 'title': name, 'state': rules.DONE, 'project': 'Site 1', 'department': department,
            'responsible': responsible, 'assigned_by': HEAD, 'needs_proof': '', 'needs_check': False,
            'creation': NOW - D(days=given_days_ago), 'completed_on': NOW - D(days=finished_days_ago),
            'due_date': (TODAY - D(days=due_days_ago)) if due_days_ago is not None else None, 'revision': 1}
    task.update(more)
    return task


class Turnaround(unittest.TestCase):
    TASKS = [done('a', MECH, 'Assets', 10, 4, due_days_ago=5),      # one day late, six days
             done('b', MECH, 'Assets', 6, 2, due_days_ago=1),       # on time, four days
             done('c', OTHER, 'Accounts', 3, 1, assigned_by='ceo'),  # no due date: on time, two days
             done('old', MECH, 'Assets', 60, 40, due_days_ago=50)]  # outside the 30 days

    def test_per_person_and_per_department_add_up_to_the_total(self):
        top = rules.person('ceo', rules.TOP)
        speed = rules.turnaround(top, self.TASKS, TODAY)
        self.assertEqual(speed['total'], {'done': 3, 'on_time': 2, 'share_on_time': 67, 'average_days': 4.0})
        self.assertEqual(sum(r['done'] for r in speed['by_person']), 3)
        self.assertEqual(sum(r['done'] for r in speed['by_department']), 3)
        mech = next(r for r in speed['by_person'] if r['user'] == MECH)
        self.assertEqual((mech['done'], mech['on_time'], mech['average_days']), (2, 1, 5.0))

    def test_a_person_gets_the_figures_of_what_they_may_see_only(self):
        head = rules.person(HEAD, rules.HEAD, departments=['Assets'])
        self.assertEqual([r['department'] for r in rules.turnaround(head, self.TASKS, TODAY)['by_department']],
                         ['Assets'])
        member = rules.person(OTHER, rules.MEMBER)
        self.assertEqual(rules.turnaround(member, self.TASKS, TODAY)['total']['done'], 1)


class Calls(unittest.TestCase):
    """The real calls over the stand-in site."""

    def setUp(self):
        # Another test file run in the same process may have left its own stand-in of the home here.
        sys.modules['erpnext_drive_integrations.phone_app.home'] = HOME
        SITE.conf = {}
        SITE.fields = {}
        SITE.doctypes = {'Notification Record', 'System Alert'}
        SITE.admins = {ADMIN}
        SITE.titles = {'Purchase Order': 'supplier_name'}
        SITE.store = {
            'Team Task': {}, 'Team Task Scope Item': {},
            'Team Task Level': {'Assets Manager': {'designation': 'Assets Manager', 'level': 'Department head'},
                                'Foreman': {'designation': 'Foreman', 'level': 'Site supervisor or engineer'}},
            'Employee': {},
            'Workflow Action': {
                'WA1': {'reference_doctype': 'Purchase Order', 'reference_name': 'PO-1', 'workflow_state': 'Pending',
                        'creation': stamp(2), 'status': 'Open', 'users': [MECH, HEAD]},
                'WA2': {'reference_doctype': 'Purchase Order', 'reference_name': 'PO-2', 'workflow_state': 'Pending',
                        'creation': stamp(1), 'status': 'Open', 'users': [MECH]},
                'WA3': {'reference_doctype': 'Purchase Order', 'reference_name': 'PO-3', 'workflow_state': 'Done',
                        'creation': stamp(1), 'status': 'Completed', 'users': [MECH]}},
            'Purchase Order': {'PO-1': {'supplier_name': 'Example Supplier'}, 'PO-2': {}},
            'Notification Record': {
                'R1': {'user': MECH, 'kind': 'decide', 'open_key': 'k1', 'reference_doctype': 'Field Attendance Entry',
                       'reference_name': 'F-1', 'reason': 'verify', 'state': 'Submitted', 'site': 'North',
                       'waiting_since': stamp(1), 'deadline': None},
                'R2': {'user': OTHER, 'kind': 'decide', 'open_key': 'k2', 'reference_doctype': 'Expense Claim',
                       'reference_name': 'E-1', 'reason': 'approval', 'waiting_since': stamp(1)},
                'R3': {'user': MECH, 'kind': 'inform', 'open_key': None, 'reference_doctype': 'Leave Application',
                       'reference_name': 'L-1', 'reason': 'approved', 'state': 'Approved',
                       'waiting_since': stamp(0, 3)},
                'R4': {'user': MECH, 'kind': 'inform', 'open_key': None, 'reference_doctype': 'Leave Application',
                       'reference_name': 'L-old', 'reason': 'approved', 'waiting_since': stamp(45)}},
            'Notification Log': {
                'N1': {'for_user': MECH, 'subject': '<b>Stock</b> is low', 'document_type': 'Item',
                       'document_name': 'Cement', 'read': 0, 'creation': stamp(0, 1)},
                'N2': {'for_user': OTHER, 'subject': 'Not yours', 'document_type': 'Item', 'document_name': 'Sand',
                       'read': 0, 'creation': stamp(0, 1)}},
            'System Alert': {'AL1': {'name': 'AL1', 'title': 'Backup failed', 'severity': 'critical', 'status': 'Open',
                                     'link': 'https://monitor.example.net/d/1', 'last_seen': stamp(0, 1),
                                     'source': 'backup'},
                             'AL2': {'name': 'AL2', 'title': 'Old', 'severity': 'info', 'status': 'Resolved'}},
        }
        for user, name, designation, department, reports_to in [
                (HEAD, 'E2', 'Assets Manager', 'Assets', None), (SUP, 'E4', 'Foreman', 'Assets', 'E2'),
                (MECH, 'E5', 'Mechanic', 'Assets', 'E4'), (OTHER, 'E7', 'Accountant', 'Accounts', None)]:
            SITE.store['Employee'][name] = {'name': name, 'user_id': user, 'employee_name': 'Person ' + name,
                                            'status': 'Active', 'designation': designation,
                                            'department': department, 'reports_to': reports_to}
        everything = {('Purchase Order', 'PO-1'), ('Purchase Order', 'PO-2'), ('Field Attendance Entry', 'F-1'),
                      ('Leave Application', 'L-1'), ('Item', 'Cement')}
        SITE.readable = {MECH: everything - {('Purchase Order', 'PO-2')}, HEAD: set(everything), ADMIN: set()}
        SITE.store['Team Task']['T1'] = {'name': 'T1', 'title': 'Grease the crane', 'state': rules.OPEN,
                                         'due_date': TODAY - D(days=1), 'project': 'Site 1', 'department': 'Assets',
                                         'responsible': MECH, 'assigned_by': HEAD, 'needs_proof': '',
                                         'needs_check': 0, 'revision': 0, 'creation': stamp(3)}
        SITE.store['Team Task']['T2'] = dict(done('T2', MECH, 'Assets', 5, 1, due_days_ago=0))

    def as_user(self, user):
        SITE.user = user

    def test_a_team_member_sees_their_decisions_notices_and_work_and_nothing_of_others(self):
        self.as_user(MECH)
        answer = inbox.home()
        self.assertEqual([(i['kind'], i['name']) for i in answer['decide']],
                         [('approval', 'PO-1'), ('verify', 'F-1')],
                         'PO-2 is no longer readable, PO-3 is finished, E-1 is another person\'s')
        po = answer['decide'][0]
        self.assertEqual((po['title'], po['path']), ('Example Supplier', '/desk/purchase-order/PO-1'))
        self.assertEqual([(n['name'], n['subject']) for n in answer['inform']],
                         [('Cement', 'Stock is low'), ('L-1', '')], 'own only, last 30 days, markup removed')
        self.assertEqual([t['name'] for t in answer['work']['groups']['overdue']], ['T1'])
        self.assertNotIn('to_confirm', answer['work']['groups'], 'confirmations are decisions')
        self.assertEqual(answer['csrf_token'], 'token-for-' + MECH)
        self.assertFalse(answer['can_team'])
        self.assertIsNone(answer['team'])
        self.assertEqual(answer['cards']['approvals'], {'example': False, 'count': 2, 'alerts': 0})
        self.assertEqual([d['name'] for d in answer['dashboards']], list(inbox_rules.DEFAULT_DASHBOARDS))

    def test_the_windows_client_is_told_which_lines_it_may_keep(self):   # P198
        self.as_user(MECH)
        self.assertNotIn('offline', inbox.home(), 'every other caller gets the same answer as before')
        answer = inbox.home(offline='1')
        self.assertEqual(answer['offline']['tasks'], ['T1'], 'own open work; T2 is done')
        self.assertNotIn('PO-1', str(answer['offline']), 'a purchase order carries money')

    def test_system_alerts_reach_only_those_who_may_read_them(self):
        self.as_user(ADMIN)
        answer = inbox.home()
        self.assertEqual([(i['kind'], i['title'], i['url'], i['path']) for i in answer['inform']],
                         [('alert', 'Backup failed', 'https://monitor.example.net/d/1', None)])
        self.assertEqual(answer['cards']['approvals']['alerts'], 1)
        self.as_user(MECH)
        self.assertNotIn('alert', [i['kind'] for i in inbox.home()['inform']])

    def test_a_manager_finds_work_without_a_person_and_work_to_confirm_under_decisions(self):
        SITE.store['Team Task']['T3'] = {'name': 'T3', 'title': 'Renew insurance', 'state': rules.OPEN,
                                         'due_date': TODAY + D(days=3), 'project': 'Site 1', 'department': 'Assets',
                                         'responsible': None, 'assigned_by': 'ceo@example.net', 'needs_proof': '',
                                         'needs_check': 0, 'revision': 0}
        SITE.store['Team Task']['T4'] = dict(done('T4', MECH, 'Assets', 4, 0, due_days_ago=-2), needs_check=1)
        self.as_user(HEAD)
        kinds = [(i['kind'], i['name']) for i in inbox.home()['decide'] if i['doctype'] == 'Team Task']
        self.assertEqual(sorted(kinds), [('confirm', 'T4'), ('unassigned', 'T3')])
        self.as_user(MECH)
        self.assertEqual([i['name'] for i in inbox.home()['decide'] if i['doctype'] == 'Team Task'], [],
                         'a team member confirms nothing and sees no unassigned work')
        self.as_user(HEAD)
        self.assertEqual([i['doctype'] for i in inbox.items()['decide'] if i['doctype'] == 'Team Task'], [],
                         'on the phone, tasks are in the Tasks tab only')

    def test_notices_clear_when_read_and_only_the_persons_own(self):
        SITE.fields = {'Notification Record': ('read_at',)}
        self.as_user(MECH)
        keys = [n['key'] for n in inbox.home()['inform']]
        self.assertEqual(sorted(keys), ['log/N1', 'record/R3'])
        self.assertEqual(inbox.read(keys + ['log/N2', 'alert/AL1'])['marked'], 2, "another person's is untouched")
        self.assertEqual(SITE.store['Notification Log']['N2']['read'], 0)
        self.assertEqual(inbox.home()['inform'], [])
        self.assertEqual(inbox.read('["log/N1"]')['marked'], 1, 'the keys may come as JSON text')
        self.assertEqual(HOMES[-2:], [[MECH], [MECH]], 'the home counts unread notices: dropped at each read')
        HOMES.clear()
        self.assertEqual(inbox.read(['log/N2'])['marked'], 0)
        self.assertEqual(HOMES, [], 'nothing marked: nothing dropped')

    def test_reading_a_notification_reads_the_persons_record_about_the_same_thing_so_no_mail_follows(self):
        # P325: the HR notice (and the project manager change's) is a bell plus an `inform` record, one notice
        # under the bell's key; the 4-hour mail goes only for records without `read_at`.
        SITE.fields = {'Notification Record': ('read_at',)}
        records = SITE.store['Notification Record']
        SITE.store['Notification Log']['N3'] = {'for_user': MECH, 'subject': 'A rejected day', 'read': 0,
                                                'document_type': 'Leave Application', 'document_name': 'L-1',
                                                'creation': stamp(0, 1)}
        records['R5'] = dict(records['R3'], user=OTHER)
        self.as_user(MECH)
        self.assertEqual(inbox.read(['log/N3'])['marked'], 1)
        self.assertEqual((records['R3'].get('read_at'), records['R5'].get('read_at')), (NOW, None),
                         "the person's own record only")
        self.assertEqual(inbox.read(['log/N1'])['marked'], 1, 'a notification without a record reads as before')

    def test_without_a_read_mark_on_the_services_records_only_the_notifications_clear(self):
        self.as_user(MECH)
        self.assertEqual(inbox.read(['log/N1', 'record/R3'])['marked'], 1)
        self.assertEqual([n['key'] for n in inbox.home()['inform']], ['record/R3'])

    def test_a_manager_gets_the_team_view_with_turnaround_and_a_supervisor_with_a_team_too(self):
        self.as_user(HEAD)
        answer = inbox.home()
        self.assertTrue(answer['can_team'])
        self.assertEqual(answer['team']['numbers']['overdue'], 1)
        self.assertEqual([p['label'] for p in answer['team']['by_person']], ['Person E5'])
        self.assertEqual(answer['team']['turnaround']['total']['done'], 1)
        self.as_user(SUP)
        self.assertTrue(inbox.home()['can_team'], 'the mechanic reports to the supervisor')
        self.as_user(OTHER)
        self.assertFalse(inbox.home()['can_team'])

    def test_the_site_names_its_dashboards(self):
        SITE.conf = {'cloud_inbox_dashboards': ['North', 'South']}
        self.as_user(MECH)
        self.assertEqual([(d['name'], d['example']) for d in inbox.home()['dashboards']],
                         [('North', True), ('South', True)])

    def test_the_phones_inbox_tab_carries_decisions_and_notices_without_tasks(self):
        self.as_user(MECH)
        answer = inbox.items()
        self.assertEqual([i['name'] for i in answer['decide']], ['PO-1', 'F-1'])
        self.assertEqual(answer['counts'], {'decide': 2, 'unread': 2}, 'every notice shown is unread')
        self.assertNotIn('work', answer)

    def test_without_the_notification_service_and_the_alert_inbox_the_inbox_still_answers(self):
        SITE.doctypes = set()
        self.as_user(MECH)
        answer = inbox.home()
        self.assertEqual([i['name'] for i in answer['decide']], ['PO-1'])
        self.assertEqual([n['name'] for n in answer['inform']], ['Cement'])

    def test_a_guest_is_sent_to_sign_in(self):
        self.as_user('Guest')
        with self.assertRaises(frappe.AuthenticationError):
            inbox.home()
        with self.assertRaises(frappe.AuthenticationError):
            inbox.items()


class ChatSource(unittest.TestCase):
    """"Make a task" on a chat message: managers only, once per message, and the task links back."""

    ROOM, EVENT = '!abcDEF123:chat.example.net', '$Ev3nt_id-xyz'

    def setUp(self):
        Calls.setUp(self)

    def test_a_manager_makes_one_task_from_a_message_and_it_links_back(self):
        SITE.user = HEAD
        first = api.add('Fix the leak', responsible=MECH, chat_room=self.ROOM, chat_event=self.EVENT, due_date='2026-12-05')
        again = api.add('Fix the leak', responsible=MECH, chat_room=self.ROOM, chat_event=self.EVENT, due_date='2026-12-05')
        self.assertTrue(first['ok'])
        self.assertEqual(first['name'], again['name'], 'the same message makes one task')
        made = SITE.store['Team Task'][first['name']]
        self.assertEqual((made['source_app'], made['source_key']), ('chat', 'chat:' + self.ROOM + '/' + self.EVENT))
        shown = api._out(dict(made), TODAY)
        self.assertEqual(shown['source_chat'], {'room': self.ROOM, 'event': self.EVENT})
        self.assertNotIn('source_key', shown)

    def test_others_and_wrong_identifiers_are_refused(self):
        SITE.user = MECH
        self.assertEqual(api.add('x', chat_room=self.ROOM, chat_event=self.EVENT, due_date='2026-12-05')['code'], 'not_allowed')
        SITE.user = HEAD
        for room, event in [('not-a-room', self.EVENT), (self.ROOM, 'no-dollar'), (self.ROOM, None),
                            ('!a:b.c', '$x<script>')]:
            self.assertEqual(api.add('x', chat_room=room, chat_event=event, due_date='2026-12-05')['code'], 'bad_value', (room, event))

    def test_a_task_without_a_chat_message_is_added_as_before(self):
        SITE.user = HEAD
        self.assertTrue(api.add('Plain task', responsible=MECH, due_date='2026-12-05')['ok'])


class HomeLayout(unittest.TestCase):
    def test_two_columns_and_sizes_that_follow_the_desk(self):
        # Owner, 30 November 2026: dashboards on the left, one below another; approvals, mail, chat and tasks on the
        # right; the Desk's font size must change the home page too.
        base = Path(__file__).resolve().parents[1] / 'erpnext_drive_integrations/public/team_tasks'
        script = (base / 'inbox.js').read_text(encoding='utf-8')
        css = (base / 'inbox.css').read_text(encoding='utf-8')
        self.assertIn("left.append(section('dashboards', HEADINGS.dashboards, null));", script)
        self.assertIn("for (const id of ['decide', 'work', 'inform'])", script)
        self.assertIn('.ph-ib-left .ph-ib-tiles{grid-template-columns:1fr}', css)
        self.assertNotRegex(css, r'font-size:\d+px')

if __name__ == '__main__':
    unittest.main()
