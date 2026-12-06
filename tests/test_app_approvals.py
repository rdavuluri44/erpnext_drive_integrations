"""Other approvals in the phone app (P118), on a small fake site: the real `notifications.approvals`, `api`, `rules`
and `custom_hr.request_log` modules, a fake frappe, a fake App Request store and a fake two-level ERPNext workflow.

These checks fail if a person could approve their own document (by the app, the Desk's buttons or a direct save of
the state), take an action the workflow does not give them at the state the document is in, decide on a document
that changed or was decided since they opened it, see a document or a field they may not read, get an amount from
anywhere but the document as it is now, have one request ID carried out twice or used for another decision, or get
a server error when two approvers decide at once; and if "what waits for me" lost its Desk link (point 4.1).
"""
import datetime
import json
import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
RECORD, LOG = 'Notification Record', 'App Request'
SECRET = 'the-test-site-secret'


class Row(dict):
    __getattr__ = dict.get


fake = types.ModuleType('frappe')
fake.ValidationError = type('ValidationError', (Exception,), {})
fake.TimestampMismatchError = type('TimestampMismatchError', (fake.ValidationError,), {})
fake.UniqueValidationError = type('UniqueValidationError', (fake.ValidationError,), {})
fake.PermissionError = type('PermissionError', (Exception,), {})
fake.AuthenticationError = type('AuthenticationError', (Exception,), {})
fake.DuplicateEntryError = type('DuplicateEntryError', (Exception,), {})
fake.QueryDeadlockError = type('QueryDeadlockError', (Exception,), {})
fake.QueryTimeoutError = type('QueryTimeoutError', (Exception,), {})
fake.session = types.SimpleNamespace(user='pm@x')
fake.local = types.SimpleNamespace(response={})
fake.flags = Row()
fake.conf = {}
fake.whitelist = lambda **_: (lambda f: f)
fake._ = lambda s: s


def throw(message, error=None):
    raise (error or fake.ValidationError)(message)


fake.throw = throw
sys.modules['frappe'] = fake
workflow_module = types.ModuleType('frappe.model.workflow')
password_module = types.ModuleType('frappe.utils.password')
password_module.get_encryption_key = lambda: SECRET
utils_module = types.ModuleType('frappe.utils')
NAMES = {'buyer@x': 'Asha Buyer', 'pm@x': 'Pat Manager', 'cfo@x': 'Chris Finance', 'emp@x': 'Eli Worker'}
utils_module.get_fullname = lambda user: NAMES.get(user, user)
utils_module.strip_html = lambda text: text.replace('<b>', '').replace('</b>', '')
utils_module.cint = lambda value: int(value or 0)
fake.utils = utils_module
sys.modules['frappe.utils'], sys.modules['frappe.utils.password'] = utils_module, password_module
sys.modules['frappe.model'], sys.modules['frappe.model.workflow'] = types.ModuleType('frappe.model'), workflow_module

from erpnext_drive_integrations.custom_hr import domain  # noqa: E402
from erpnext_drive_integrations.notifications import api, approvals, entry_points, rules, setup  # noqa: E402


class Calls:
    """Frappe's own whitelisted calls, as fakes that only record that they ran (the entry points call them after
    their check)."""

    def __init__(self):
        self.ran = []
        record = self.ran.append
        client = types.ModuleType('frappe.client')
        for name in ('insert', 'insert_many', 'save', 'submit', 'bulk_update'):
            setattr(client, name, lambda *a, _n=name, **k: record((_n, a)) or 'ok')
        client.cancel = lambda doctype, name: record(('cancel', (doctype, name))) or 'ok'
        client.set_value = lambda doctype, name, fieldname, value=None: record(('set_value', (doctype, name))) or 'ok'
        save = types.ModuleType('frappe.desk.form.save')
        save.savedocs = lambda doc, action: record(('savedocs', action)) or 'ok'
        save.cancel = lambda *a: record(('form_cancel', a)) or 'ok'
        linked_with = types.ModuleType('frappe.desk.form.linked_with')
        linked_with.cancel_all_linked_docs = lambda docs, **k: record(('cancel_all', docs)) or 'ok'
        self.overflow = False
        delete_doc = types.ModuleType('frappe.model.delete_doc')
        delete_doc.LinkedDocumentsOverflow = type('LinkedDocumentsOverflow', (Exception,), {})

        def keep_currently_linked(docs, action, root_doctype, root_name, ignore=None, limit=None):
            if self.overflow:
                raise delete_doc.LinkedDocumentsOverflow()
            return docs
        linked_with.keep_currently_linked, linked_with.deduplicated = keep_currently_linked, lambda docs: docs
        linked_with.MAX_LINKED_DOCUMENTS_LISTED = 500
        linked_with.get_linked_doctypes = lambda doctype: {'Purchase Order': {}} if doctype == 'Supplier' else {}
        sys.modules[delete_doc.__name__] = delete_doc
        bulk = types.ModuleType('frappe.desk.doctype.bulk_update.bulk_update')
        bulk.submit_cancel_or_update_docs = lambda *a: record(('bulk', a)) or 'queued'
        handler = types.ModuleType('frappe.handler')
        handler.run_doc_method = lambda method, **k: record(('run_doc_method', method, k)) or 'ok'
        form = types.ModuleType('frappe.desk.form')
        form.save, form.linked_with = save, linked_with
        bulk_package = types.ModuleType('frappe.desk.doctype.bulk_update')
        bulk_package.bulk_update = bulk
        fake.client, fake.handler = client, handler
        model = types.ModuleType('frappe.model')
        model.__path__ = []
        sys.modules.setdefault('frappe.model', model)
        for module in (client, save, linked_with, bulk, handler, form, bulk_package):
            sys.modules[module.__name__] = module
        for name in ('frappe.desk', 'frappe.desk.doctype'):
            sys.modules[name] = types.ModuleType(name)

T0 = datetime.datetime(2026, 12, 1, 9, 0, 0, 120000)
V0 = '2026-12-01 09:00:00.120000'
RID, RID2 = 'r' * 24, 's' * 24

# A two-level purchase approval: the project manager first, then finance; sending, withdrawing and cancelling; and
# approvals in one step that start in their waiting state.
WORKFLOWS = {
    'Purchase Order': Row(name='PO Approval', workflow_state_field='workflow_state', states=[
        Row(state='Draft', doc_status=0), Row(state='Pending', doc_status=0), Row(state='Checked', doc_status=0),
        Row(state='Approved', doc_status=1), Row(state='Rejected', doc_status=0), Row(state='Withdrawn', doc_status=0),
        Row(state='Cancelled', doc_status=2)], transitions=[
        Row(state='Draft', action='Send', next_state='Pending', who={'buyer@x'}, allowed='Purchase User',
            sends_for_approval=1),
        Row(state='Pending', action='Approve', next_state='Checked', who={'pm@x'}, allowed='Projects Manager'),
        Row(state='Pending', action='Reject', next_state='Rejected', who={'pm@x'}, allowed='Projects Manager'),
        Row(state='Pending', action='Withdraw', next_state='Withdrawn', who={'buyer@x'}, allowed='Purchase User',
            withdraws_request=1),
        Row(state='Checked', action='Approve', next_state='Approved', who={'cfo@x'}, allowed='Accounts Manager'),
        Row(state='Approved', action='Cancel', next_state='Cancelled', who={'cfo@x', 'buyer@x'},
            allowed='Accounts Manager')]),
    'Payment Entry': Row(name='Payment Approval', workflow_state_field='workflow_state', states=[
        Row(state='Draft', doc_status=0), Row(state='Pending', doc_status=0), Row(state='Approved', doc_status=1)],
        transitions=[Row(state='Pending', action='Approve', next_state='Approved', who={'pm@x', 'cfo@x', 'emp@x'})]),
    'Expense Claim': Row(name='Expense Approval', workflow_state_field='workflow_state', states=[
        Row(state='Draft', doc_status=0), Row(state='Pending', doc_status=0), Row(state='Approved', doc_status=1)],
        transitions=[Row(state='Pending', action='Approve', next_state='Approved', who={'pm@x', 'emp@x'})]),
    'Leave Application': Row(name='Leave Approval', workflow_state_field='workflow_state', states=[
        Row(state='Open', doc_status=0), Row(state='Pending', doc_status=0), Row(state='Approved', doc_status=1)],
        transitions=[Row(state='Pending', action='Approve', next_state='Approved', who={'pm@x'})]),
    'Field Worker Assignment': Row(name='Our module', workflow_state_field='workflow_state', states=[], transitions=[]),
}
MODULES = {'Purchase Order': 'Buying', 'Payment Entry': 'Accounts', 'Expense Claim': 'HR',
           'Leave Application': 'HR', 'Sales Order': 'Selling', 'Field Worker Assignment': 'Custom HR'}
APPS = {'Buying': 'erpnext', 'Accounts': 'erpnext', 'HR': 'hrms', 'Selling': 'erpnext',
        'Custom HR': 'erpnext_drive_integrations'}


class Meta:
    def __init__(self, doctype, fields):
        self.doctype, self.fields = doctype, fields
        self.queue_in_background = doctype in QUEUED

    def has_field(self, name):
        return name in self.fields

    def get_title_field(self):
        return 'title' if 'title' in self.fields else 'name'


QUEUED = set()


class Doc(Row):
    """A document as Frappe gives it, with the few methods the module uses."""
    hidden = set()      # fields the signed-in person may not read (perm levels)

    @property
    def meta(self):
        return Meta(self.doctype, set(self) - {'doctype', 'name', 'owner', 'modified', 'modified_by', 'docstatus'})

    def precision(self, field):
        return 2

    def has_permlevel_access_to(self, field):
        return field not in Doc.hidden

    def get_doc_before_save(self):
        return self.get('_before')

    def as_dict(self):
        return {k: v for k, v in self.items() if k != '_before'}


def po(**more):
    return Doc(dict(doctype='Purchase Order', name='PO-1', owner='buyer@x', modified=T0, modified_by='buyer@x',
                    docstatus=0, workflow_state='Pending', grand_total=12500.5, currency='INR', company='C1',
                    title='Cement, 200 bags'), **more)


class Site:
    """Documents, who may read them, the workflow, the waiting records, the App Request store and comments."""

    def __init__(self):
        self.docs = {('Purchase Order', 'PO-1'): po(),
                     ('Leave Application', 'HR-LAP-1'): Doc(
                         doctype='Leave Application', name='HR-LAP-1', owner='hr@x', modified=T0, modified_by='hr@x',
                         docstatus=0, workflow_state='Pending', employee='EMP-PM', title='Leave, 2 days'),
                     ('Payment Entry', 'PE-1'): Doc(
                         doctype='Payment Entry', name='PE-1', owner='acc@x', modified=T0, modified_by='acc@x',
                         docstatus=0, workflow_state='Pending', paid_amount=4200, paid_from_account_currency=None,
                         company='C1', party_type='Employee', party='EMP-E'),
                     ('Expense Claim', 'EXP-1'): Doc(
                         doctype='Expense Claim', name='EXP-1', owner='hr@x', modified=T0, modified_by='hr@x',
                         docstatus=0, workflow_state='Pending', total_claimed_amount='980.4', company='C1',
                         employee='EMP-E')}
        self.employees = {'EMP-PM': 'pm@x', 'EMP-E': 'emp@x'}
        self.readable = {(u, n) for u in ('pm@x', 'cfo@x', 'emp@x')
                         for n in ('PO-1', 'HR-LAP-1', 'PE-1', 'EXP-1', 'PO-0')}
        self.records = [self.record('pm@x', 'Purchase Order', 'PO-1'), self.record('cfo@x', 'Purchase Order', 'PO-1'),
                        self.record('pm@x', 'Field Attendance Entry', 'FAE-1'),
                        self.record('pm@x', 'Leave Application', 'HR-LAP-1', T0 + datetime.timedelta(hours=1))]
        self.log, self.comments, self.applied, self.locked, self.errors = {}, [], [], [], []
        self.lock_error = None
        self.record_queries = []
        Doc.hidden = set()
        QUEUED.clear()
        Site.current = self
        fake.session.user, fake.local.response, fake.flags = 'pm@x', {}, Row()
        fake.message_log = ['an earlier message']
        fake.clear_messages = lambda: setattr(fake, 'message_log', [])
        fake.db = types.SimpleNamespace(exists=self.exists, get_value=self.get_value, set_value=self.set_value,
                                        sql=self.sql, get_single_value=self.single, set_single_value=self.set_single)
        fake.get_doc, fake.get_all = self.get_doc, self.get_all
        fake.has_permission = lambda doctype, ptype, name, user: (user, name) in self.readable
        fake.get_cached_value = self.cached
        fake.get_cached_doc = lambda doctype, name: next(w for w in WORKFLOWS.values() if w.name == name)
        fake.log_error = lambda *a: self.errors.append(a)
        workflow_module.get_workflow_name = lambda doctype: WORKFLOWS[doctype].name if doctype in WORKFLOWS else None
        workflow_module.get_transitions = self.get_transitions
        workflow_module.apply_workflow = self.apply_workflow
        self.hr_settings = {}

    @staticmethod
    def record(user, doctype, name, since=T0):
        return Row(name=f'NR-{user}-{name}', user=user, kind='decide', reference_doctype=doctype, reference_name=name,
                   open_key=user + name, waiting_since=since)

    def cached(self, doctype, name, field):
        if doctype == 'DocType':
            return MODULES.get(name)
        if doctype == 'Module Def':
            return APPS.get(name)
        if doctype == 'Company':
            return 'INR'
        raise AssertionError((doctype, name, field))

    def exists(self, doctype, name):
        if doctype == 'DocType':
            return name == 'HR Settings' and self.hr_settings is not None
        return (doctype, name) in self.docs

    def get_value(self, doctype, name, fields, as_dict=False):
        if doctype == 'Employee':
            return self.employees.get(name)
        if doctype == LOG:
            row = next((r for r in self.log.values() if r.request_id == name['request_id']), None)
            return Row({f: row.get(f) for f in fields}) if row else None
        doc = self.docs.get((doctype, name))
        if doc is None:
            return None
        return Row({f: doc.get(f) for f in fields}) if as_dict else doc.get(fields)

    def set_value(self, doctype, name, values, update_modified=True):
        assert doctype == LOG
        self.log[name].update(values)

    def sql(self, query, values, as_dict=False):
        return [r for r in self.log.values() if r.request_id == values[0]]

    def single(self, doctype, field):
        return self.hr_settings.get(field)

    def set_single(self, doctype, field, value):
        self.hr_settings[field] = value

    def get_doc(self, doctype, name=None, for_update=False):
        if isinstance(doctype, dict):  # the App Request row
            site, values = self, doctype

            class Entry:
                flags = types.SimpleNamespace()

                def insert(self, ignore_permissions=False):
                    self.name = f'AR{len(site.log) + 1}'
                    site.log[self.name] = Row(values, name=self.name, outcome=None)
                    return self
            return Entry()
        if for_update:
            self.locked.append(name)
            if self.lock_error:
                raise self.lock_error('Record has changed since last read')
        return Doc(self.docs[(doctype, name)])

    def get_all(self, doctype, filters=None, fields=None, order_by=None, limit=None, pluck=None):
        if doctype == 'Workflow':
            return [d for d in WORKFLOWS if WORKFLOWS[d].get('active', True)] if pluck == 'document_type' else \
                [w.name for w in WORKFLOWS.values()]
        if doctype == 'Comment':
            rows = [c for c in self.comments if c.reference_name == filters['reference_name']]
            return sorted(rows, key=lambda c: c.creation, reverse=True)[:limit]
        assert doctype == RECORD, doctype

        def holds(row, key, want):
            have = row.get(key)
            if want == ['is', 'set']:
                return have is not None
            if isinstance(want, list) and want[0] == 'in':
                return have in want[1]
            if isinstance(want, list) and want[0] == '>=':
                return rules.stamp(have) >= want[1]
            return have == want
        self.record_queries.append(filters)
        rows = [r for r in self.records if all(holds(r, k, v) for k, v in filters.items())]
        return sorted(rows, key=lambda r: (r.waiting_since, r.name))[:limit]

    def get_transitions(self, doc):
        """As ERPNext: the transitions from the state the document is in, for the signed-in person's roles."""
        flow = WORKFLOWS[doc.doctype]
        return [Row(action=t.action, next_state=t.next_state) for t in flow.transitions
                if t.state == doc.workflow_state and fake.session.user in t.who]

    def apply_workflow(self, doc, action):
        """As ERPNext: the transition, then a save that runs the document's validate hooks (our guard), a comment
        written by whoever acted, and a submission that waits in the queue for a queue_in_background type."""
        stored = self.docs[(doc['doctype'], doc['name'])]
        flow = WORKFLOWS[stored.doctype]
        transition = next(t for t in flow.transitions if t.state == stored.workflow_state and t.action == action)
        status = next(s.doc_status for s in flow.states if s.state == transition.next_state)
        approvals.guard_own_approval(Doc(stored, workflow_state=transition.next_state, docstatus=status,
                                         _before=Doc(stored)))
        if status in (1, 2) and status != stored.docstatus and stored.doctype in QUEUED:
            self.applied.append((fake.session.user, stored.name, action, 'queued'))
            return Doc(stored)
        stored.update(workflow_state=transition.next_state, docstatus=status,
                      modified=stored.modified + datetime.timedelta(minutes=30), modified_by=fake.session.user)
        self.comments.append(Row(reference_name=stored.name, owner=fake.session.user, creation=stored.modified))
        self.applied.append((fake.session.user, stored.name, action))
        return Doc(stored)


def code():
    return fake.local.response.get('code')


def decide(name='PO-1', action='Approve', version=V0, state='Pending', request_id=RID, doctype='Purchase Order'):
    """The call as a request: when it is refused, Frappe rolls the request back, and with it the request log's row."""
    try:
        return api.approval_decide(doctype, name, action, version=version, state=state, request_id=request_id)
    except Exception:
        log = Site.current.log
        for key in [k for k, row in log.items() if row.outcome is None]:
            del log[key]
        raise


class WhatTheScreenShows(unittest.TestCase):
    def test_one_approval_with_the_amount_from_the_document_and_the_actions_this_person_may_take(self):
        Site()
        self.assertEqual(api.approval('Purchase Order', 'PO-1'), {
            'doctype': 'Purchase Order', 'name': 'PO-1', 'about': 'purchase', 'title': 'Cement, 200 bags',
            'state': 'Pending', 'version': V0, 'sent_by': {'user': 'buyer@x', 'name': 'Asha Buyer'}, 'since': V0,
            'amount': '12500.50', 'currency': 'INR', 'actions': ['Approve', 'Reject'], 'own': False,
            'path': '/desk/purchase-order/PO-1', 'others': [{'user': 'cfo@x', 'name': 'Chris Finance'}]})

    def test_the_second_level_sees_no_action_until_the_first_has_decided(self):
        Site()
        fake.session.user = 'cfo@x'
        self.assertEqual(api.approval('Purchase Order', 'PO-1')['actions'], [], 'finance acts after the check')
        fake.session.user = 'pm@x'
        decide()
        fake.session.user = 'cfo@x'
        view = api.approval('Purchase Order', 'PO-1')
        self.assertEqual((view['state'], view['actions']), ('Checked', ['Approve']))
        self.assertEqual(decide(version=view['version'], state='Checked', request_id=RID2)['state'], 'Approved')

    def test_payment_without_its_own_currency_takes_the_companys(self):
        Site()
        view = api.approval('Payment Entry', 'PE-1')
        self.assertEqual((view['about'], view['amount'], view['currency']), ('payment', '4200.00', 'INR'))

    def test_a_field_the_person_may_not_read_is_not_shown(self):
        Site()
        Doc.hidden = {'grand_total', 'title'}
        view = api.approval('Purchase Order', 'PO-1')
        self.assertEqual((view['amount'], view['currency'], view['title']), (None, None, 'PO-1'))

    def test_the_list_leaves_out_attendance_and_what_the_person_may_no_longer_read(self):
        site = Site()
        site.readable.discard(('pm@x', 'HR-LAP-1'))
        answer = api.approvals()
        self.assertEqual([(i['doctype'], i['name']) for i in answer['items']], [('Purchase Order', 'PO-1')])
        self.assertFalse(answer['more'])
        self.assertEqual(answer['items'][0]['mark'], rules.mark(SECRET, 'pm@x', 'Purchase Order', 'PO-1'),
                         'the same mark as the phone alert')

    def test_one_item_that_cannot_be_shown_does_not_break_the_list(self):
        site = Site()

        def broken(doc):
            if doc.name == 'PO-1':
                raise RuntimeError('a workflow condition that fails')
            return []
        workflow_module.get_transitions = broken
        answer = api.approvals()
        self.assertEqual([i['name'] for i in answer['items']], ['HR-LAP-1'])
        self.assertEqual(len(site.errors), 1, 'logged')

    def test_our_own_modules_are_left_out_in_the_query_itself(self):
        site = Site()
        api.approvals()
        self.assertEqual(site.record_queries[0]['reference_doctype'],
                         ['in', ['Expense Claim', 'Leave Application', 'Payment Entry', 'Purchase Order']])

    def test_pages_follow_each_other_without_a_gap_or_a_repeat(self):
        site = Site()
        site.records = []
        for n in range(rules.APPROVALS_LIMIT * 2 + 5):
            name = f'PO-{n + 10:03d}'
            site.docs[('Purchase Order', name)] = po(name=name)
            site.readable.add(('pm@x', name))
            site.records.append(site.record('pm@x', 'Purchase Order', name, T0 + datetime.timedelta(seconds=n // 3)))
        seen, after = [], None
        while True:
            page = api.approvals(after=after)
            seen += [i['name'] for i in page['items']]
            if not page['more']:
                self.assertIsNone(page['next'])
                break
            after = page['next']
        self.assertEqual(seen, sorted(seen))
        self.assertEqual(len(seen), len(set(seen)))
        self.assertEqual(len(seen), rules.APPROVALS_LIMIT * 2 + 5)
        with self.assertRaises(fake.ValidationError):
            api.approvals(after='not a marker')
        self.assertEqual(code(), 'after_invalid')

    def test_the_list_stops_at_one_hundred_and_says_there_are_more(self):
        site = Site()
        site.records = []
        for n in range(rules.APPROVALS_LIMIT + 1):
            name = f'PO-{n + 10}'
            site.docs[('Purchase Order', name)] = po(name=name)
            site.readable.add(('pm@x', name))
            site.records.append(site.record('pm@x', 'Purchase Order', name, T0 + datetime.timedelta(seconds=n)))
        answer = api.approvals()
        self.assertEqual((len(answer['items']), answer['more']), (rules.APPROVALS_LIMIT, True))

    def test_on_ones_own_document_no_action_and_nobody_else_is_named(self):
        Site()
        view = api.approval('Leave Application', 'HR-LAP-1')
        self.assertEqual((view['own'], view['actions'], view['others']), (True, [], []),
                         "the employee's own leave, whatever the workflow allows")
        self.assertIsNone(view['amount'], 'leave has no amount')

    def test_a_missing_document_and_one_the_person_may_not_read_answer_the_same(self):
        Site()
        fake.session.user = 'stranger@x'
        for name in ('PO-1', 'PO-404'):
            fake.local.response = {}
            with self.assertRaises(fake.PermissionError):
                api.approval('Purchase Order', name)
            self.assertEqual(code(), 'not_allowed')

    def test_our_own_modules_documents_are_never_decided_here(self):
        Site()
        for doctype, expected in (('Field Attendance Entry', 'own_screen'), ('Field Worker Assignment', 'own_screen'),
                                  ('Sales Order', 'no_workflow')):
            with self.assertRaises(fake.ValidationError):
                api.approval(doctype, 'X-1')
            self.assertEqual(code(), expected, doctype)

    def test_a_guest_is_turned_away(self):
        Site()
        fake.session.user = 'Guest'
        with self.assertRaises(fake.AuthenticationError):
            api.approvals()


class Deciding(unittest.TestCase):
    def test_a_decision_on_what_the_person_saw_is_carried_out_once_under_a_lock(self):
        site = Site()
        answer = decide()
        self.assertEqual(answer, {'code': 'done', 'doctype': 'Purchase Order', 'name': 'PO-1', 'action': 'Approve',
                                  'state': 'Checked', 'version': '2026-12-01 09:30:00.120000', 'request_id': RID})
        self.assertEqual(site.locked, ['PO-1'], 'a second approver waits for the first')
        again = decide()
        self.assertEqual(again, dict(answer, repeated=True), 'the first answer, again')
        self.assertEqual(site.applied, [('pm@x', 'PO-1', 'Approve')], 'carried out once')

    def test_a_refused_decision_uses_no_id_and_the_resend_is_carried_out_once(self):
        site = Site()
        site.docs[('Purchase Order', 'PO-1')]['modified'] = T0 + datetime.timedelta(minutes=1)
        with self.assertRaises(fake.TimestampMismatchError):
            decide()
        self.assertEqual(site.log, {}, 'a refused call keeps nothing')
        site.docs[('Purchase Order', 'PO-1')]['modified'] = T0   # the person refreshed and sends again
        fake.local.response = {}
        self.assertEqual(decide()['code'], 'done')
        self.assertEqual(decide()['repeated'], True)
        self.assertEqual(len(site.applied), 1)

    def test_the_same_id_for_another_document_or_action_is_refused(self):
        site = Site()
        decide()
        for other in (dict(name='PE-1', doctype='Payment Entry'), dict(action='Reject')):
            fake.local.response = {}
            with self.assertRaises(fake.ValidationError):
                decide(**other)
            self.assertEqual(code(), 'request_id_mismatch', other)
        self.assertEqual(len(site.applied), 1)

    def test_version_and_request_id_are_required(self):
        site = Site()
        with self.assertRaises(fake.ValidationError):
            decide(request_id=None)
        self.assertEqual(code(), 'request_id_needed')
        fake.local.response = {}
        with self.assertRaises(fake.ValidationError):
            decide(version=None)
        self.assertEqual(code(), 'version_needed')
        self.assertEqual(site.applied, [])

    def test_someone_else_decided_first(self):
        site = Site()
        site.readable.add(('acc@x', 'PO-1'))
        decide()                                     # the project manager checks it
        fake.session.user, fake.local.response = 'cfo@x', {}
        with self.assertRaises(fake.TimestampMismatchError):
            decide(action='Approve', request_id=RID2)  # finance still had the screen from before the check
        self.assertEqual(code(), 'decided')
        self.assertEqual(fake.local.response['now'], {
            'state': 'Checked', 'version': '2026-12-01 09:30:00.120000',
            'decided_by': {'user': 'pm@x', 'name': 'Pat Manager'}, 'decided_at': '2026-12-01 09:30:00.120000'})
        self.assertEqual(fake.message_log, [], "Frappe's own messages are not sent with the refusal")
        self.assertEqual(len(site.applied), 1, 'the late decision did nothing')

    def test_a_document_changed_since_it_was_opened_is_not_decided(self):
        site = Site()
        site.docs[('Purchase Order', 'PO-1')].update(modified=T0 + datetime.timedelta(minutes=5), grand_total=99999)
        with self.assertRaises(fake.TimestampMismatchError):
            decide()
        self.assertEqual(code(), 'changed')
        self.assertEqual(site.applied, [])

    def test_two_approvers_at_once_get_busy_not_a_server_error(self):
        site = Site()
        for error in (fake.QueryDeadlockError, fake.QueryTimeoutError):
            site.lock_error, fake.local.response = error, {}
            with self.assertRaises(fake.DuplicateEntryError):
                decide()
            self.assertEqual(code(), 'busy')
        self.assertEqual(site.applied, [])

    def test_nobody_approves_their_own_document(self):
        site = Site()
        cases = (('Leave Application', 'HR-LAP-1', 'pm@x'),   # their own leave
                 ('Expense Claim', 'EXP-1', 'emp@x'),         # their own expense claim
                 ('Payment Entry', 'PE-1', 'emp@x'))          # a payment to themselves
        for doctype, name, user in cases:
            fake.session.user, fake.local.response = user, {}
            with self.assertRaises(fake.PermissionError):
                decide(doctype=doctype, name=name, request_id=('t' + name.replace('-', '')).ljust(20, 'x'))
            self.assertEqual(code(), 'own_document', name)
        self.assertEqual(site.applied, [], 'even when the workflow would let them')

    def test_whoever_made_an_earlier_amended_version_does_not_decide_it_either(self):
        site = Site()
        site.docs[('Purchase Order', 'PO-0')] = po(name='PO-0', owner='pm@x', amended_from=None)
        site.docs[('Purchase Order', 'PO-1')]['amended_from'] = 'PO-0'
        with self.assertRaises(fake.PermissionError):
            decide()
        self.assertEqual(code(), 'own_document')

    def test_an_action_the_workflow_does_not_give_this_person_is_refused(self):
        site = Site()
        with self.assertRaises(fake.PermissionError):
            decide(action='Cancel')
        self.assertEqual(code(), 'not_allowed')
        fake.local.response = {}
        with self.assertRaises(fake.ValidationError):
            decide(action='  ')
        self.assertEqual(code(), 'action_missing')
        self.assertEqual(site.applied, [])

    def test_erpnext_refusing_comes_back_with_its_sentence_in_plain_text(self):
        site = Site()

        def refuse(doc, action):
            raise fake.ValidationError('<b>Budget</b> exceeded for this cost centre.')
        workflow_module.apply_workflow = refuse
        with self.assertRaises(fake.ValidationError) as caught:
            decide()
        self.assertEqual((str(caught.exception), code()), ('Budget exceeded for this cost centre.', 'refused'))
        self.assertEqual(site.applied, [])

    def test_a_save_that_lost_the_race_inside_erpnext_is_changed(self):
        Site()

        def late(doc, action):
            raise fake.TimestampMismatchError('Document has been modified after you have opened it')
        workflow_module.apply_workflow = late
        with self.assertRaises(fake.TimestampMismatchError):
            decide()
        self.assertEqual(code(), 'changed')

    def test_a_submission_in_the_background_is_answered_queued(self):
        site = Site()
        QUEUED.add('Leave Application')
        site.docs[('Leave Application', 'HR-LAP-1')]['employee'] = 'EMP-E'
        answer = decide(doctype='Leave Application', name='HR-LAP-1')
        self.assertEqual((answer['code'], answer['state'], answer['next_state']), ('queued', 'Pending', 'Approved'))
        self.assertEqual(site.applied, [('pm@x', 'HR-LAP-1', 'Approve', 'queued')])


class QueuedCancel(unittest.TestCase):
    def test_a_cancellation_in_the_background_is_answered_queued(self):
        site = Site()
        QUEUED.add('Purchase Order')
        site.docs[('Purchase Order', 'PO-1')].update(workflow_state='Approved', docstatus=1)
        fake.session.user = 'cfo@x'
        answer = decide(action='Cancel', state='Approved')
        self.assertEqual((answer['code'], answer['state'], answer['next_state']), ('queued', 'Approved', 'Cancelled'))


class TheSaveGuard(unittest.TestCase):
    """The same rules for every way a state or a document status is moved: the Desk's buttons, bulk approval, a
    direct save, an API submit or cancel."""

    def save(self, user, before, after, doctype='Purchase Order', owner='buyer@x', docstatus=(0, 0), **more):
        fake.session.user = user
        old = Doc(po(doctype=doctype, owner=owner, workflow_state=before, docstatus=docstatus[0]), **more)
        new = Doc(old, workflow_state=after, docstatus=docstatus[1], _before=old)
        approvals.guard_own_approval(new)

    def refused(self, expected, *args, **more):
        fake.local.response = {}
        with self.assertRaises(fake.PermissionError):
            self.save(*args, **more)
        self.assertEqual(code(), expected)

    def test_ones_own_document_cannot_be_decided(self):
        Site()
        self.refused('own_document', 'buyer@x', 'Pending', 'Checked')
        self.refused('own_document', 'emp@x', 'Pending', 'Approved', doctype='Expense Claim', employee='EMP-E',
                     docstatus=(0, 1))

    def test_a_workflow_that_starts_in_its_waiting_state_has_no_free_first_move(self):
        """Payment Entry starts at Draft, but Leave starts at Open and Expense at Draft with no sending step: a move
        out of the first state is a decision unless it is marked."""
        Site()
        self.refused('own_document', 'pm@x', 'Open', 'Pending', doctype='Leave Application', employee='EMP-PM')
        self.refused('own_document', 'emp@x', 'Draft', 'Pending', doctype='Expense Claim', employee='EMP-E')

    def test_sending_withdrawing_cancelling_and_undoing_are_allowed(self):
        Site()
        self.save('buyer@x', 'Draft', 'Pending')                                  # marked "Sends for approval"
        self.save('buyer@x', 'Pending', 'Withdrawn')                              # marked "Withdraws the request"
        self.save('buyer@x', 'Approved', 'Cancelled', docstatus=(1, 2))           # into a cancelled state
        self.save('buyer@x', 'Pending', 'Draft')                                  # back into the first state
        self.save('buyer@x', 'Pending', 'Pending')

    def test_the_saves_erpnext_makes_inside_a_request_are_not_touched(self):
        """A gain or loss Journal Entry, a payroll accrual, Attendance from a leave request: inserted and submitted
        by the code, by the person whose request it is, without moving a workflow state."""
        Site()
        self.save('buyer@x', 'Draft', 'Draft', docstatus=(0, 1))        # their own document, submitted by the code
        self.save('buyer@x', 'Approved', 'Approved', docstatus=(1, 2))  # and cancelled by the code

    def test_someone_else_new_documents_and_system_work_are_not_checked(self):
        Site()
        self.save('pm@x', 'Pending', 'Checked')
        fake.session.user = 'buyer@x'
        approvals.guard_own_approval(po(_before=None))
        for flag in ('in_migrate', 'in_patch', 'in_install', 'in_import'):
            fake.flags = Row({flag: True})
            self.save('buyer@x', 'Pending', 'Checked', docstatus=(0, 1))
        fake.flags = Row()
        self.save('Administrator', 'Checked', 'Checked', owner='Administrator', docstatus=(0, 1))

    def test_a_document_type_without_a_workflow_costs_nothing(self):
        Site()
        fake.session.user = 'buyer@x'
        approvals.guard_own_approval(Doc(doctype='ToDo', name='T1', owner='buyer@x', status='Closed', docstatus=1,
                                         _before=Doc(doctype='ToDo', name='T1', owner='buyer@x', status='Open',
                                                     docstatus=0)))


class EntryPoints(unittest.TestCase):
    """Submitting or cancelling beside the workflow, where the person's own request names the document."""

    def setUp(self):
        self.site = Site()
        self.calls = Calls()   # Payroll Entry has no workflow here
        self.site.docs[('Purchase Order', 'PO-1')]['docstatus'] = 0

    def refused(self, call, *args, **kwargs):
        fake.local.response = {}
        with self.assertRaises(fake.PermissionError):
            call(*args, **kwargs)
        self.assertEqual(code(), 'not_through_workflow')
        self.assertEqual(self.calls.ran, [], "Frappe's own call never ran")

    def test_submitting_or_cancelling_beside_the_workflow_is_refused(self):
        self.refused(entry_points.client_submit, {'doctype': 'Purchase Order', 'name': 'PO-1'})
        self.refused(entry_points.form_savedocs, json.dumps({'doctype': 'Purchase Order', 'name': 'PO-1',
                                                             'docstatus': 1}), 'Submit')
        self.refused(entry_points.client_set_value, 'Purchase Order', 'PO-1', 'docstatus', 1)
        self.refused(entry_points.client_set_value, 'Purchase Order', 'PO-1', json.dumps({'docstatus': 1}))
        self.refused(entry_points.run_doc_method, 'submit', dt='Purchase Order', dn='PO-1')
        self.refused(entry_points.client_insert, {'doctype': 'Purchase Order', 'docstatus': 1})  # born submitted
        self.site.docs[('Purchase Order', 'PO-1')]['docstatus'] = 1
        self.refused(entry_points.client_cancel, 'Purchase Order', 'PO-1')
        self.refused(entry_points.form_cancel, 'Purchase Order', 'PO-1')
        self.refused(entry_points.cancel_all_linked_docs, json.dumps([{'doctype': 'Purchase Order', 'name': 'PO-1'}]))

    def test_the_forms_update_on_a_draft_submits_it_and_is_refused(self):
        self.refused(entry_points.form_savedocs, json.dumps({'doctype': 'Purchase Order', 'name': 'PO-1',
                                                             'docstatus': 0}), 'Update')

    def test_cancelling_all_linked_documents_checks_the_root_first(self):
        self.site.docs[('Purchase Order', 'PO-1')]['docstatus'] = 1
        self.refused(entry_points.cancel_all_linked_docs, docs=json.dumps([]), root_doctype='Purchase Order',
                     root_name='PO-1')
        self.site.docs[('Purchase Order', 'PO-1')]['docstatus'] = 0
        self.assertEqual(entry_points.cancel_all_linked_docs(docs='[]', root_doctype='Purchase Order',
                                                             root_name='PO-1'), 'ok')
        self.assertEqual(self.calls.ran, [('cancel_all', '[]')], 'everything passed on to Frappe')

    def test_cancel_all_without_a_list_is_refused_when_a_linked_type_has_a_cancel_step(self):
        linked = types.ModuleType('frappe.desk.form.linked_with')
        linked.get_linked_doctypes = lambda doctype: {'Purchase Order': {}} if doctype == 'Supplier' else {}
        linked.cancel_all_linked_docs = sys.modules['frappe.desk.form.linked_with'].cancel_all_linked_docs
        sys.modules['frappe.desk.form.linked_with'] = linked
        sys.modules['frappe.desk.form'].linked_with = linked
        self.refused(entry_points.cancel_all_linked_docs, docs=None, root_doctype='Supplier', root_name='S1')
        self.assertEqual(entry_points.cancel_all_linked_docs(docs=None, root_doctype='Item', root_name='I1'), 'ok')

    def test_cancel_all_past_the_listing_cap_is_refused_like_a_discovery(self):
        self.calls.overflow = True
        self.refused(entry_points.cancel_all_linked_docs, docs='[]', root_doctype='Supplier', root_name='S1')
        self.assertEqual(entry_points.cancel_all_linked_docs(docs='[]', root_doctype='Item', root_name='I1'), 'ok')
        self.calls.overflow = False
        self.assertEqual(entry_points.cancel_all_linked_docs(docs='[]', root_doctype='Supplier', root_name='S1'), 'ok',
                         'within the cap every document is checked by name instead')

    def test_document_methods_that_submit_what_they_make_run_with_their_switch_off(self):
        WORKFLOWS['Material Request'] = WORKFLOWS['Expense Claim']
        WORKFLOWS['Stock Entry'] = WORKFLOWS['Expense Claim']
        MODULES['Material Request'] = MODULES['Stock Entry'] = 'Buying'
        told = []
        fake.msgprint = lambda message, **k: told.append(message)
        try:
            plan = {'doctype': 'Production Plan', 'name': 'PP-1', 'submit_material_request': 1}
            entry_points.run_doc_method('make_material_request', docs=json.dumps(plan))
            sent = json.loads(self.calls.ran[-1][2]['docs'])
            self.assertEqual((sent['name'], sent['submit_material_request']), ('PP-1', 0))
            self.site.docs[('Production Plan', 'PP-2')] = Doc(doctype='Production Plan', name='PP-2',
                                                              submit_material_request=1, modified=T0)
            entry_points.run_doc_method('make_material_request', dt='Production Plan', dn='PP-2')
            sent = self.calls.ran[-1][2]
            self.assertEqual((sent['dt'], json.loads(sent['docs'])['submit_material_request']), (None, 0),
                             'called by name: sent whole, with the switch off')
            entry_points.run_doc_method('make_stock_entry_for_semi_fg_item',
                                        docs=json.dumps({'doctype': 'Job Card', 'name': 'JC-1'}),
                                        args=json.dumps({'auto_submit': 1}))
            self.assertEqual(json.loads(self.calls.ran[-1][2]['args']), {'auto_submit': False})
            self.assertEqual(len(told), 3)
        finally:
            for name in ('Material Request', 'Stock Entry'):
                WORKFLOWS.pop(name)
                MODULES.pop(name)
        entry_points.run_doc_method('make_material_request', docs=json.dumps(plan))
        self.assertEqual(json.loads(self.calls.ran[-1][2]['docs']) if isinstance(self.calls.ran[-1][2]['docs'], str)
                         else self.calls.ran[-1][2]['docs'], plan, 'not gated: passed on unchanged')

    def rest(self, method, path, form=None, json_body=None, user='pm@x'):
        fake.session.user = user
        fake.request = types.SimpleNamespace(method=method, path=path, get_json=lambda silent=True: json_body)
        fake.form_dict = form or {}
        return entry_points.check_rest()

    def test_v2_run_doc_method_and_mcp_are_checked(self):
        self.refused(self.rest, 'POST', '/api/v2/method/run_doc_method',
                     json_body={'method': 'submit', 'document': {'doctype': 'Purchase Order', 'name': 'PO-1'}})
        self.refused(self.rest, 'POST', '/api/v2/method/run_doc_method',
                     json_body={'method': 'submit', 'document': json.dumps({'doctype': 'Purchase Order',
                                                                            'name': 'PO-1'})})
        # A document sent whole that is not in the database: checked as a new one (0 to 1).
        self.refused(self.rest, 'POST', '/api/v2/method/run_doc_method',
                     json_body={'method': 'submit', 'document': {'doctype': 'Purchase Order', 'name': 'new-po-1'}})
        self.refused(self.rest, 'POST', '/api/v2/method/run_doc_method',
                     json_body={'method': 'submit', 'document': {'doctype': 'Purchase Order'}})
        call = {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call'}
        self.refused(self.rest, 'POST', '/api/v2/mcp', json_body=dict(call, params={
            'name': 'call_document_method', 'arguments': {'doctype': 'Purchase Order', 'name': 'PO-1',
                                                          'method': 'submit'}}))
        self.refused(self.rest, 'POST', '/api/v2/mcp', json_body=[dict(call, params={
            'name': 'create_document', 'arguments': {'doctype': 'Purchase Order', 'data': {'docstatus': 1}}})])
        self.refused(self.rest, 'POST', '/api/v2/mcp', json_body=dict(call, params={
            'name': 'update_document', 'arguments': {'doctype': 'Purchase Order', 'name': 'PO-1',
                                                     'data': {'docstatus': 1}}}))
        self.rest('POST', '/api/v2/mcp', json_body=dict(call, params={
            'name': 'update_document', 'arguments': {'doctype': 'Purchase Order', 'name': 'PO-1',
                                                     'data': {'title': 'Cement'}}}))
        self.rest('POST', '/api/v2/method/run_doc_method',
                  json_body={'method': 'get_items', 'document': {'doctype': 'Purchase Order', 'name': 'PO-1'}})

    def test_v2_fixed_run_doc_method_refuses_methods_that_would_submit_a_gated_type(self):
        WORKFLOWS['Material Request'] = WORKFLOWS['Stock Entry'] = WORKFLOWS['Expense Claim']
        MODULES['Material Request'] = MODULES['Stock Entry'] = 'Buying'
        route = '/api/v2/method/run_doc_method'
        try:
            for body in ({'method': 'make_material_request',
                          'document': {'doctype': 'Production Plan', 'name': 'PP-1', 'submit_material_request': 1}},
                         {'method': 'make_stock_entry_for_semi_fg_item',
                          'document': json.dumps({'doctype': 'Job Card', 'name': 'JC-1'}),
                          'kwargs': {'auto_submit': 1}}):
                fake.local.response = {}
                with self.assertRaises(fake.PermissionError) as caught:
                    self.rest('POST', route, json_body=body)
                self.assertEqual(code(), 'not_through_workflow')
                self.assertIn('Use the button in the Desk', str(caught.exception))
            # The switch off, or a type without such a workflow: left to Frappe.
            self.rest('POST', route, json_body={'method': 'make_material_request', 'document': {
                'doctype': 'Production Plan', 'name': 'PP-1', 'submit_material_request': 0}})
            self.rest('POST', route, json_body={'method': 'make_stock_entry_for_semi_fg_item', 'document': {
                'doctype': 'Job Card', 'name': 'JC-1'}, 'kwargs': {'auto_submit': 0}})
        finally:
            for name in ('Material Request', 'Stock Entry'):
                WORKFLOWS.pop(name)
                MODULES.pop(name)
        self.rest('POST', route, json_body={'method': 'make_material_request', 'document': {
            'doctype': 'Production Plan', 'name': 'PP-1', 'submit_material_request': 1}})
        self.rest('POST', route, json_body={'method': 'make_material_request', 'document': {
            'doctype': 'Production Plan', 'name': 'PP-1', 'submit_material_request': 1}}, user='Administrator')

    def test_a_job_card_method_on_the_other_rest_routes_is_refused_when_it_would_submit(self):
        """v2's /document/.../method/<m>, v1's run_method and MCP's call_document_method run Frappe's own
        document-method runners: refused with the Desk sentence when the switch is on and Stock Entry is gated."""
        WORKFLOWS['Stock Entry'] = WORKFLOWS['Material Request'] = WORKFLOWS['Expense Claim']
        MODULES['Stock Entry'] = MODULES['Material Request'] = 'Stock'
        self.site.docs[('Production Plan', 'PP-9')] = Doc(doctype='Production Plan', name='PP-9',
                                                          submit_material_request=1)
        call = {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call'}
        cases = [
            ('POST', '/api/v2/document/Job Card/JC-1/method/make_stock_entry_for_semi_fg_item', None,
             {'auto_submit': 1}),
            ('POST', '/api/v2/document/Job Card/JC/26/1/method/make_stock_entry_for_semi_fg_item', None,
             {'auto_submit': 'true'}),
            ('POST', '/api/resource/Job Card/JC-1', {'run_method': 'make_stock_entry_for_semi_fg_item',
                                                     'auto_submit': 1}, None),
            ('POST', '/api/v2/mcp', None, dict(call, params={'name': 'call_document_method', 'arguments': {
                'doctype': 'Job Card', 'name': 'JC-1', 'method': 'make_stock_entry_for_semi_fg_item',
                'args': {'auto_submit': 1}}})),
            ('POST', '/api/v2/document/Production Plan/PP-9/method/make_material_request', None, {}),  # as stored
        ]
        try:
            for method, path, form, body in cases:
                fake.local.response = {}
                with self.assertRaises(fake.PermissionError) as caught:
                    self.rest(method, path, form=form, json_body=body)
                self.assertEqual(code(), 'not_through_workflow', path)
                self.assertIn('Use the button in the Desk', str(caught.exception))
            # The switch off, or another method: left to Frappe.
            self.rest('POST', '/api/v2/document/Job Card/JC-1/method/make_stock_entry_for_semi_fg_item',
                      json_body={'auto_submit': 0})
            self.rest('POST', '/api/resource/Job Card/JC-1', form={'run_method': 'get_items'})
            self.rest('POST', '/api/v2/mcp', json_body=dict(call, params={
                'name': 'call_document_method', 'arguments': {'doctype': 'Job Card', 'name': 'JC-1',
                                                              'method': 'make_stock_entry_for_semi_fg_item',
                                                              'args': {'auto_submit': 0}}}))
            self.site.docs[('Production Plan', 'PP-9')]['submit_material_request'] = 0
            self.rest('POST', '/api/v2/document/Production Plan/PP-9/method/make_material_request', json_body={})
        finally:
            for name in ('Stock Entry', 'Material Request'):
                WORKFLOWS.pop(name)
                MODULES.pop(name)
        self.rest('POST', '/api/v2/document/Job Card/JC-1/method/make_stock_entry_for_semi_fg_item',
                  json_body={'auto_submit': 1})   # Stock Entry without such a workflow

    def test_v1_reads_its_body_as_frappe_does(self):
        v1 = types.ModuleType('frappe.api.v1')
        v1.get_request_form_data = lambda: {'docstatus': 1}       # a non-JSON body Frappe still reads
        sys.modules['frappe.api'], sys.modules['frappe.api.v1'] = types.ModuleType('frappe.api'), v1
        sys.modules['frappe.api'].v1 = v1
        try:
            self.refused(self.rest, 'PUT', '/api/resource/Purchase Order/PO-1')
        finally:
            del sys.modules['frappe.api'], sys.modules['frappe.api.v1']

    def test_a_name_with_a_slash(self):
        self.site.docs[('Purchase Order', 'PO/26/001')] = po(name='PO/26/001')
        self.refused(self.rest, 'POST', '/api/v2/document/Purchase Order/PO/26/001/method/submit')

    def test_after_sign_in_only(self):
        """It runs as an auth hook: an API-key Administrator is signed in and passes; a caller who is not signed in
        learns nothing about the document."""
        self.rest('POST', '/api/resource/Purchase Order', form={'docstatus': 1}, user='Administrator')
        fake.local.response = {}
        with self.assertRaises(fake.PermissionError):
            self.rest('POST', '/api/resource/Purchase Order', form={'docstatus': 1}, user='Guest')
        self.assertEqual(code(), 'not_allowed')
        self.rest('POST', '/api/resource/Purchase Order', form={'title': 'a draft'}, user='Guest')

    def test_a_bulk_submit_of_twenty_is_refused_before_anything_is_queued(self):
        names = []
        for n in range(20):
            name = f'PO-B{n}'
            self.site.docs[('Purchase Order', name)] = po(name=name)
            names.append(name)
        self.refused(entry_points.bulk_submit_cancel_or_update, 'Purchase Order', json.dumps(names), 'submit')

    def test_a_rest_post_born_submitted_is_refused(self):
        for path in ('/api/resource/Purchase Order', '/api/v2/document/Purchase Order'):
            fake.request = types.SimpleNamespace(method='POST', path=path)
            fake.form_dict = {'doctype': 'Purchase Order', 'docstatus': 1}
            self.refused(entry_points.check_rest)
        fake.request = types.SimpleNamespace(method='POST', path='/api/resource/Purchase Order/PO-1')
        fake.form_dict = {'run_method': 'submit'}
        self.refused(entry_points.check_rest)
        fake.request = types.SimpleNamespace(method='POST', path='/api/v2/document/Purchase Order/PO-1/method/submit')
        fake.form_dict = {}
        self.refused(entry_points.check_rest)
        fake.request = types.SimpleNamespace(method='PUT', path='/api/resource/Purchase Order/PO-1')
        fake.form_dict = {'data': json.dumps({'docstatus': 1})}
        self.refused(entry_points.check_rest)

    def test_what_is_left_alone(self):
        ep = entry_points
        self.assertEqual(ep.client_save({'doctype': 'Purchase Order', 'name': 'PO-1', 'docstatus': 0}), 'ok')
        self.assertEqual(ep.client_insert({'doctype': 'Purchase Order'}), 'ok')               # a draft
        self.assertEqual(ep.client_submit({'doctype': 'Payroll Entry', 'name': 'HR-PRUN-1'}), 'ok')   # no workflow
        self.assertEqual(ep.client_cancel('Payroll Entry', 'HR-PRUN-1'), 'ok')
        self.site.docs[('Expense Claim', 'EXP-1')]['docstatus'] = 1
        self.assertEqual(ep.client_cancel('Expense Claim', 'EXP-1'), 'ok', 'no cancel transition: a plain Cancel')
        self.assertEqual(ep.form_savedocs(json.dumps({'doctype': 'Purchase Order', 'name': 'PO-1', 'docstatus': 0}),
                                          'Save'), 'ok')
        self.assertEqual(ep.run_doc_method('get_items', dt='Purchase Order', dn='PO-1'), 'ok')
        fake.request = types.SimpleNamespace(method='GET', path='/api/resource/Purchase Order/PO-1')
        fake.form_dict = {}
        ep.check_rest()
        fake.session.user = 'Administrator'
        self.assertEqual(ep.client_submit({'doctype': 'Purchase Order', 'name': 'PO-1'}), 'ok')
        self.assertEqual(len(self.calls.ran), 8)


class HeldCalls(unittest.TestCase):
    """Owner, 1 December 2026: the Bank Reconciliation Tool and ERPNext's other calls that make and submit a document
    make a draft for a document type under a workflow with a submitted state; Data Import does not submit one."""

    def setUp(self):
        import inspect
        self.site = Site()
        self.made, self.told = [], []
        WORKFLOWS['Journal Entry'] = WORKFLOWS['Expense Claim']   # a submitted state: Approved
        MODULES['Journal Entry'] = 'Accounts'
        fake.flags.currently_saving = []
        fake.msgprint = lambda message, **k: self.told.append(message)
        utils_module.get_link_to_form = lambda doctype, name: f'<a>{name}</a>'
        fake.get_attr = lambda path: getattr(sys.modules[path.rsplit('.', 1)[0]], path.rsplit('.', 1)[1])
        fake.call = lambda fn, **kw: fn(**{k: v for k, v in kw.items() if k in inspect.signature(fn).parameters})
        self.site.docs[('Bank Transaction', 'BT-1')] = Doc(doctype='Bank Transaction', name='BT-1', unallocated=10)
        for n in ('BT-2', 'BT-4', 'BT-5'):
            self.site.docs[('Bank Transaction', n)] = Doc(doctype='Bank Transaction', name=n)
        tool = types.ModuleType(entry_points.BANK_TOOL)
        made, site = self.made, self.site

        def make(doctype, name, nested=None, docstatus=0):
            """As ERPNext: insert (unless it is born submitted), submit (Frappe puts the document in
            currently_saving, then runs the before_submit hooks), then match the bank transaction."""
            doc = Doc(doctype=doctype, name=name, docstatus=docstatus)
            if docstatus == 0:
                site.docs[(doctype, name)] = Doc(doc, docstatus=0)
                made.append((name, 'inserted'))
            fake.flags.currently_saving.append((doctype, name))
            entry_points.hold_submit(doc)
            if nested:                       # on_submit makes and submits another document
                make(*nested)
            fake.flags.currently_saving.remove((doctype, name))
            made.append((name, 'submitted'))
            return doc

        def journal(bank_transaction_name, entry_type=None, allow_edit=None):
            make('Journal Entry', 'JV-' + bank_transaction_name)
            return Doc(doctype='Bank Transaction', name=bank_transaction_name, matched=True)

        def payment(bank_transaction_name, party=None, company_bank_account=None):
            made.append(('company_bank_account', company_bank_account))
            make('Payment Entry', 'PE-' + bank_transaction_name, nested=('Journal Entry', 'JV-gain'))
            return Doc(doctype='Bank Transaction', name=bank_transaction_name, matched=True)

        def transfer(bank_transaction_name, posting_date, reference_date, reference_no, paid_from, paid_to):
            pe = make('Payment Entry', 'PE-' + bank_transaction_name)
            return {'transaction': {'name': bank_transaction_name}, 'payment_entry': pe}

        def bulk_transfer(bank_transaction_names, bank_account):
            return [transfer(n, 'd', 'd', 'r', 'a', bank_account) for n in bank_transaction_names]

        def payment_and_reconcile(bank_transaction_name, payment_entry_doc):
            make('Payment Entry', payment_entry_doc.get('name'), docstatus=payment_entry_doc.get('docstatus', 0))
            return {'transaction': {}, 'payment_entry': {}}

        tool.create_journal_entry_bts, tool.create_payment_entry_bts = journal, payment
        tool.create_internal_transfer, tool.create_bulk_internal_transfer = transfer, bulk_transfer
        tool.create_payment_entry_and_reconcile = payment_and_reconcile
        sys.modules[entry_points.BANK_TOOL] = tool
        request = types.ModuleType('erpnext.accounts.doctype.payment_request.payment_request')
        def make_payment_request(dt=None, dn=None, submit_doc=None):
            if not submit_doc:
                return (dt, dn)
            return make('Journal Entry', 'PR-1')
        request.make_payment_request = make_payment_request
        sys.modules[request.__name__] = request

    def tearDown(self):
        WORKFLOWS.pop('Journal Entry', None)
        MODULES.pop('Journal Entry', None)
        for name in (entry_points.BANK_TOOL, 'erpnext.accounts.doctype.payment_request.payment_request'):
            sys.modules.pop(name, None)
        fake.flags = Row()

    def test_a_journal_entry_under_a_workflow_is_a_draft_and_the_desk_gets_the_transaction(self):
        answer = entry_points.bank_journal_entry(bank_transaction_name='BT-1', entry_type='Bank Entry', cmd='x')
        self.assertEqual((answer['doctype'], answer['name'], answer['waits_for_approval'], answer['entry']),
                         ('Bank Transaction', 'BT-1', True, {'doctype': 'Journal Entry', 'name': 'JV-BT-1'}),
                         'the bank transaction, as ERPNext answers it, with the held entry beside it')
        self.assertEqual(self.made, [('JV-BT-1', 'inserted')], 'inserted as a draft, never submitted or matched')
        self.assertEqual(self.told, [entry_points.WAITS + ' <a>JV-BT-1</a>'], 'the Desk shows a link to the draft')
        self.assertIsNone(getattr(fake.flags, 'approval_held_entries', None), 'the hold ends with the call')
        self.assertEqual(fake.flags.currently_saving, [], 'the held save is taken off the list Frappe keeps')

    def test_a_nested_entry_is_never_held_inside_a_submission_that_goes_through(self):
        """A payment of a type without a workflow, whose submission makes a gain or loss Journal Entry (under a
        workflow): the payment is submitted whole, the nested entry with it; nothing is half submitted."""
        WORKFLOWS.pop('Payment Entry')
        try:
            answer = entry_points.bank_payment_entry(bank_transaction_name='BT-2', party='S1',
                                                     company_bank_account='Bank - C1')
        finally:
            WORKFLOWS['Payment Entry'] = WORKFLOWS['Expense Claim']
        self.assertTrue(answer.get('matched'))
        self.assertEqual(self.made, [('company_bank_account', 'Bank - C1'), ('PE-BT-2', 'inserted'),
                                     ('JV-gain', 'inserted'), ('JV-gain', 'submitted'), ('PE-BT-2', 'submitted')],
                         'company_bank_account passed on; the nested entry is submitted inside the payment')

    def test_internal_transfers_one_and_in_bulk_keep_the_shape_the_banking_screen_reads(self):
        one = entry_points.bank_internal_transfer(bank_transaction_name='BT-1', posting_date='d', reference_date='d',
                                                  reference_no='r', paid_from='a', paid_to='b')
        self.assertEqual((one['transaction']['name'], one['payment_entry']['name'], one['waits_for_approval']),
                         ('BT-1', 'PE-BT-1', True))
        bulk = entry_points.bank_bulk_internal_transfer(bank_transaction_names=json.dumps(['BT-4', 'BT-5']),
                                                        bank_account='Bank')
        self.assertEqual([(a['transaction']['name'], a['payment_entry']['name'], a['waits_for_approval'])
                          for a in bulk], [('BT-4', 'PE-BT-4', True), ('BT-5', 'PE-BT-5', True)],
                         'one held entry does not stop the others')
        self.assertEqual(len(self.told), 3)

    def test_an_entry_sent_already_submitted_is_refused_clearly(self):
        with self.assertRaises(fake.PermissionError):
            entry_points.bank_payment_entry_and_reconcile(
                bank_transaction_name='BT-1', payment_entry_doc={'name': 'PE-NEW', 'docstatus': 1})
        self.assertEqual(code(), 'not_through_workflow')
        self.assertNotIn(('PE-NEW', 'inserted'), self.made)

    def test_frappes_mapper_calls_by_position(self):
        """`make_mapped_doc` calls `method(source_name)`: the wrapper binds it to ERPNext's own names."""
        answer = entry_points.payment_request('Sales Order', 'SO-1')
        self.assertEqual(answer, ('Sales Order', 'SO-1'))

    def test_a_gated_subcontracting_order_is_saved_as_a_draft_not_failed(self):
        order = types.ModuleType('erpnext.buying.doctype.purchase_order.purchase_order')
        got = []

        def make_subcontracting_order(source_name, target_doc=None, save=False, submit=False, notify=False):
            got.append((source_name, save, submit))
            return Doc(doctype='Subcontracting Order', name='SCO-1')
        order.make_subcontracting_order = make_subcontracting_order
        sys.modules[order.__name__] = order
        WORKFLOWS['Subcontracting Order'] = WORKFLOWS['Expense Claim']
        MODULES['Subcontracting Order'] = 'Buying'
        try:
            answer = entry_points.subcontracting_order('PO-1', None, True, True)   # positional, as the mapper may
            self.assertEqual(got, [('PO-1', True, False)], 'saved, not submitted: no "Submit Action Failed"')
            self.assertEqual(answer.name, 'SCO-1')
            self.assertEqual(self.told, [entry_points.WAITS_DOC + ' <a>SCO-1</a>'])
            entry_points.subcontracting_order('PO-1')                              # no submit asked: as ERPNext
            self.assertEqual(got[-1], ('PO-1', False, False))
        finally:
            WORKFLOWS.pop('Subcontracting Order')
            MODULES.pop('Subcontracting Order')
            sys.modules.pop(order.__name__)

    def test_a_split_batch_keeps_its_repack_entry_as_a_draft_and_answers_the_batch(self):
        batch = types.ModuleType('erpnext.stock.doctype.batch.batch')
        WORKFLOWS['Stock Entry'] = WORKFLOWS['Expense Claim']
        MODULES['Stock Entry'] = 'Stock'
        site, made = self.site, self.made

        def split_batch(batch_no, item_code, warehouse, qty, new_batch_id=None):
            site.docs[('Batch', 'B-NEW')] = Doc(doctype='Batch', name='B-NEW')
            entry = Doc(doctype='Stock Entry', name='STE-1', docstatus=0,
                        items=[Row(s_warehouse='W'), Row(t_warehouse='W', batch_no='B-NEW')])
            site.docs[('Stock Entry', 'STE-1')] = entry
            made.append(('STE-1', 'inserted'))
            fake.flags.currently_saving.append(('Stock Entry', 'STE-1'))
            entry_points.hold_submit(entry)
            made.append(('STE-1', 'submitted'))
            return 'B-NEW'
        batch.split_batch = split_batch
        sys.modules[batch.__name__] = batch
        try:
            self.assertEqual(entry_points.split_batch(batch_no='B-1', item_code='I', warehouse='W', qty=1), 'B-NEW')
            self.assertEqual(self.made, [('STE-1', 'inserted')], 'the Repack entry waits for its approval')
        finally:
            WORKFLOWS.pop('Stock Entry')
            MODULES.pop('Stock Entry')
            sys.modules.pop(batch.__name__)

    def test_erpnexts_own_http_methods_are_kept(self):
        methods = {name: allowed for _, name, *_, allowed in entry_points.WRAPPED}
        self.assertIsNone(methods['subcontracting_order'], 'any method, GET included, as ERPNext allows')
        self.assertIsNone(methods['raw_material_request'])
        self.assertEqual(methods['bank_journal_entry'], ['POST', 'PUT'])

    def test_a_payment_request_made_and_submitted_for_the_person_is_a_draft(self):
        self.site.docs[('Journal Entry', 'PR-1')] = Doc(doctype='Journal Entry', name='PR-1', docstatus=0)
        answer = entry_points.payment_request(dt='Sales Order', dn='SO-1', submit_doc=1)
        self.assertEqual((answer['name'], answer['waits_for_approval']), ('PR-1', True))

    def test_the_hold_is_only_for_the_wrapped_calls(self):
        entry_points.hold_submit(Doc(doctype='Journal Entry', name='JV-9', docstatus=0))   # no hold: nothing happens

    def test_submit_after_import_is_refused_for_a_document_type_under_a_workflow(self):
        with self.assertRaises(fake.PermissionError):
            entry_points.check_data_import(Row(reference_doctype='Purchase Order', submit_after_import=1))
        self.assertEqual(code(), 'not_through_workflow')
        entry_points.check_data_import(Row(reference_doctype='Purchase Order', submit_after_import=0))
        entry_points.check_data_import(Row(reference_doctype='Sales Order', submit_after_import=1))  # no workflow

    def test_a_document_status_column_of_one_fails_its_row(self):
        """The importer inserts or saves a row with docstatus 1: Frappe runs before_submit."""
        fake.flags.in_import = True
        with self.assertRaises(fake.PermissionError):
            entry_points.refuse_import_submit(po(docstatus=1))
        self.assertEqual(code(), 'not_through_workflow')
        entry_points.refuse_import_submit(Doc(doctype='Sales Order', name='SO-1', docstatus=1))   # no workflow
        fake.flags.in_migrate = True
        entry_points.refuse_import_submit(po(docstatus=1))   # fixtures at a migrate are not checked
        fake.flags = Row()
        entry_points.refuse_import_submit(po(docstatus=1))   # outside an import: the entry points decide

    def test_an_import_saved_before_the_rule_is_checked_again_at_start(self):
        started = []
        module = types.ModuleType('frappe.core.doctype.data_import.data_import')
        module.form_start_import = started.append
        package = types.ModuleType('frappe.core.doctype.data_import')
        package.data_import = module
        for name in ('frappe.core', 'frappe.core.doctype'):
            sys.modules[name] = types.ModuleType(name)
        sys.modules[package.__name__], sys.modules[module.__name__] = package, module
        imports = {'DI-1': Row(reference_doctype='Purchase Order', submit_after_import=1),
                   'DI-2': Row(reference_doctype='Purchase Order', submit_after_import=0)}
        fake.get_doc = lambda doctype, name=None, for_update=False: imports[name]
        with self.assertRaises(fake.PermissionError):
            entry_points.data_import_start('DI-1')
        entry_points.data_import_start('DI-2')
        self.assertEqual(started, ['DI-2'])


class Setup(unittest.TestCase):
    def setUp(self):
        self.site = Site()
        self.fields, self.marked = {}, []
        custom_field = types.ModuleType('frappe.custom.doctype.custom_field.custom_field')
        custom_field.create_custom_fields = lambda fields, update=False: self.fields.update(fields)
        for name in ('frappe.custom', 'frappe.custom.doctype', 'frappe.custom.doctype.custom_field',
                     'frappe.custom.doctype.property_setter'):
            sys.modules[name] = types.ModuleType(name)
        sys.modules[custom_field.__name__] = custom_field
        self.tracking = []
        property_setter = types.ModuleType('frappe.custom.doctype.property_setter.property_setter')
        property_setter.make_property_setter = lambda *a, **k: self.tracking.append((a, k))
        sys.modules[property_setter.__name__] = property_setter
        fake.logger = lambda name: types.SimpleNamespace(info=lambda *a: None)
        fake.clear_cache = lambda: None
        made = self.fields

        def exists(doctype, name):
            if doctype == 'Custom Field':
                return bool(made)
            return self.site.exists(doctype, name)
        fake.db.exists = exists
        fake.db.set_value = lambda doctype, name, field, value, update_modified=True: self.marked.append(
            (doctype, name, field, value))
        flows = {'Old': Row(name='Old', states=[Row(state='Draft', doc_status=0, allow_edit='Employee'),
                                                  Row(state='Pending', doc_status=0, allow_edit='Approver'),
                                                  Row(state='Approved', doc_status=1)],
                            transitions=[Row(name='T1', state='Draft', next_state='Pending', allowed='Employee'),
                                         Row(name='T2', state='Pending', next_state='Approved', allowed='Approver'),
                                         Row(name='T3', state='Draft', next_state='Approved', allowed='Employee')])}
        fake.get_doc = lambda doctype, name=None, for_update=False: flows[name]
        fake.get_all = lambda doctype, pluck=None, **_: list(flows)

    def test_the_marks_are_made_and_existing_sending_steps_ticked_once(self):
        fake.get_meta = lambda doctype: Meta(doctype, set())
        self.assertEqual(setup.install(), {'marked': ['Old: Draft -> Pending'], 'switched': []})
        self.assertEqual([f['fieldname'] for f in self.fields['Workflow Transition']],
                         ['sends_for_approval', 'withdraws_request'])
        self.assertEqual(self.marked, [('Workflow Transition', 'T1', 'sends_for_approval', 1)],
                         'not the step straight to Approved, which is a decision')
        self.assertEqual(setup.install(), {'marked': [], 'switched': []}, 'only when the marks are first made')
        self.assertEqual(self.tracking, [(('Workflow', None, 'track_changes', 1, 'Check'), {'for_doctype': True})] * 2,
                         'every change to a workflow is kept in its history')

    def test_saving_a_workflow_refuses_a_mark_that_would_let_a_person_decide(self):
        flow = WORKFLOWS['Purchase Order']
        flow.states[0]['allow_edit'] = 'Purchase User'
        setup.check_marks(Row(states=flow.states, transitions=flow.transitions))
        wrong = flow.transitions + [Row(state='Pending', action='Approve', next_state='Checked', sends_for_approval=1)]
        with self.assertRaises(fake.ValidationError):
            setup.check_marks(Row(states=flow.states, transitions=wrong))

    def test_frappe_hrs_self_approval_blocks_are_switched_on_at_migrate_and_kept_on(self):
        fake.get_meta = lambda doctype: Meta(doctype, set(setup.SELF_APPROVAL_BLOCKS))
        self.site.hr_settings = {'prevent_self_leave_approval': 0}
        self.assertEqual(setup.install_self_approval_blocks(), list(setup.SELF_APPROVAL_BLOCKS))
        self.assertEqual(self.site.hr_settings, {f: 1 for f in setup.SELF_APPROVAL_BLOCKS})
        self.assertEqual(setup.install_self_approval_blocks(), [], 'nothing to do the second time')
        settings = Doc(doctype='HR Settings', name='HR Settings', prevent_self_leave_approval=0,
                       prevent_self_expense_approval=1)
        with self.assertRaises(fake.PermissionError):
            setup.keep_self_approval_blocks(settings)
        fake.flags = Row(in_migrate=True)
        setup.keep_self_approval_blocks(settings)
        fake.flags = Row()
        setup.keep_self_approval_blocks(Doc(settings, prevent_self_leave_approval=1))

    def test_a_version_without_the_fields_is_left_alone(self):
        fake.get_meta = lambda doctype: Meta(doctype, set())
        self.assertEqual(setup.install_self_approval_blocks(), [])
        self.assertEqual(self.site.hr_settings, {})


class Rules(unittest.TestCase):
    def test_amounts_are_decimal_text(self):
        self.assertEqual(rules.amount_text(12500.5, 2), '12500.50')
        self.assertEqual(rules.amount_text('0.005', 2), '0.01')
        self.assertEqual(rules.amount_text(7, 0), '7')
        self.assertIsNone(rules.amount_text(None))
        self.assertEqual(rules.amount_field('Stock Entry'), (None, None))

    def test_stale(self):
        self.assertIsNone(rules.stale('v1', 'Pending', 'v1', 'Pending'))
        self.assertEqual(rules.stale('v1', 'Pending', 'v2', 'Approved'), 'decided')
        self.assertEqual(rules.stale('v1', 'Pending', 'v2', 'Pending'), 'changed')
        self.assertEqual(rules.stale('v1', None, 'v2', 'Approved'), 'changed')

    def test_what_a_documents_own_person_may_do(self):
        flow = WORKFLOWS['Purchase Order']
        may = lambda old, new: rules.own_person_may(old, new, 'Draft', flow.transitions, flow.states)  # noqa: E731
        self.assertTrue(may('Draft', 'Pending'))
        self.assertTrue(may('Pending', 'Withdrawn'))
        self.assertTrue(may('Approved', 'Cancelled'))
        self.assertTrue(may('Checked', 'Draft'))
        self.assertFalse(may('Pending', 'Checked'))
        self.assertFalse(may('Checked', 'Approved'))
        leave = WORKFLOWS['Leave Application']
        self.assertFalse(rules.own_person_may('Pending', 'Approved', 'Open', leave.transitions, leave.states))

    def test_which_changes_of_document_status_the_workflow_makes(self):
        po_flow, leave = WORKFLOWS['Purchase Order'], WORKFLOWS['Leave Application']
        refused = rules.docstatus_change_refused
        self.assertTrue(refused(0, 1, po_flow.states, po_flow.transitions), 'a submitted state: the workflow submits')
        self.assertTrue(refused(1, 2, po_flow.states, po_flow.transitions), 'a cancel transition: the workflow cancels')
        self.assertFalse(refused(1, 2, leave.states, leave.transitions), 'no cancel transition: a plain Cancel')
        self.assertFalse(refused(0, 0, po_flow.states, po_flow.transitions))
        self.assertFalse(refused(2, 0, po_flow.states, po_flow.transitions), 'amending is not checked here')

    def test_the_document_method_routes(self):
        self.assertEqual(rules.rest_doc_method('POST', '/api/v2/document/Job Card/JC-1/method/make_x'),
                         ('Job Card', 'JC-1', 'make_x'))
        self.assertEqual(rules.rest_doc_method('GET', '/api/v2/document/Job%20Card/JC/26/1/method/make_x'),
                         ('Job Card', 'JC/26/1', 'make_x'))
        self.assertIsNone(rules.rest_doc_method('PUT', '/api/v2/document/Job Card/JC-1/method/make_x'))
        self.assertIsNone(rules.rest_doc_method('POST', '/api/v2/document/Job Card/JC-1'))

    def test_the_rest_routes(self):
        target = rules.rest_target
        self.assertEqual(target('POST', '/api/resource/Purchase%20Order'), ('Purchase Order', None, 'insert', 'v1'))
        self.assertEqual(target('PUT', '/api/resource/Purchase Order/PO-1'), ('Purchase Order', 'PO-1', 'update', 'v1'))
        self.assertEqual(target('POST', '/api/resource/Purchase Order/PO-1'), ('Purchase Order', 'PO-1', 'update', 'v1'))
        self.assertEqual(target('GET', '/api/resource/Purchase Order/PO-1'), ('Purchase Order', 'PO-1', 'read', 'v1'))
        self.assertEqual(target('POST', '/api/v1/resource/Purchase Order'), ('Purchase Order', None, 'insert', 'v1'))
        self.assertEqual(target('PATCH', '/api/v2/document/Purchase Order/PO-1'),
                         ('Purchase Order', 'PO-1', 'update', 'v2'))
        self.assertEqual(target('POST', '/api/v2/document/Purchase Order/PO-1/method/submit'),
                         ('Purchase Order', 'PO-1', 'submit', 'v2'))
        self.assertEqual(target('POST', '/api/v2/document/Purchase Order/PO-1/method/cancel'),
                         ('Purchase Order', 'PO-1', 'cancel', 'v2'))
        # A name that holds "/".
        self.assertEqual(target('PUT', '/api/resource/Purchase Order/PO/26/001'),
                         ('Purchase Order', 'PO/26/001', 'update', 'v1'))
        self.assertEqual(target('POST', '/api/v2/document/Purchase Order/PO/26/001/method/submit'),
                         ('Purchase Order', 'PO/26/001', 'submit', 'v2'))
        self.assertEqual(target('PUT', '/api/v2/document/Purchase Order/PO%2F26%2F001'),
                         ('Purchase Order', 'PO/26/001', 'update', 'v2'))
        for method, path in (('POST', '/api/method/frappe.client.save'), ('DELETE', '/api/resource/Purchase Order/PO-1'),
                             ('POST', '/app/purchase-order'), ('GET', '/api/resource/Purchase Order'),
                             ('POST', '/api/v2/document/Purchase Order/PO-1/method/get_items')):
            self.assertIsNone(target(method, path), (method, path))

    def test_the_marks_an_admin_may_set(self):
        flow = WORKFLOWS['Purchase Order']
        flow.states[0]['allow_edit'] = 'Purchase User'
        self.assertEqual(rules.marks_refused(flow.states, flow.transitions), [])
        wrong = [Row(state='Pending', action='Approve', next_state='Checked', sends_for_approval=1),
                 Row(state='Draft', action='Approve', next_state='Approved', sends_for_approval=1),
                 Row(state='Checked', action='Approve', next_state='Approved', withdraws_request=1)]
        self.assertEqual([(t.state, t.next_state) for t, _ in rules.marks_refused(flow.states, wrong)],
                         [('Pending', 'Checked'), ('Draft', 'Approved'), ('Checked', 'Approved')])
        # Into an end state, or a state only the sender moves on from: refused.
        states = [Row(state='Draft', doc_status=0), Row(state='Parked', doc_status=0), Row(state='Ready', doc_status=0),
                  Row(state='Done', doc_status=1)]
        end = [Row(state='Draft', next_state='Parked', allowed='Employee', sends_for_approval=1)]
        own_only = [Row(state='Draft', next_state='Ready', allowed='Employee', sends_for_approval=1),
                    Row(state='Ready', next_state='Done', allowed='Employee')]
        for transitions in (end, own_only):
            self.assertEqual(len(rules.marks_refused(states, transitions)), 1, transitions)
        good = [Row(state='Draft', next_state='Ready', allowed='Employee', sends_for_approval=1),
                Row(state='Ready', next_state='Done', allowed='Approver')]
        states[0] = Row(states[0], allow_edit='Employee')
        self.assertEqual(rules.marks_refused(states, good), [])
        other_role = [Row(good[0], allowed='Clerk'), good[1]]
        self.assertEqual([s for _, s in rules.marks_refused(states, other_role)],
                         ['Sends for approval only on a step taken by the role that edits the first state.'])
        edited = [Row(states[0], allow_edit='Employee')] + states[1:]
        self.assertEqual([t.next_state for t in rules.sending_transitions(edited, end + good)], ['Ready'],
                         'the first migrate ticks only a step into a state someone else decides')
        self.assertEqual(rules.sending_transitions(edited, own_only), [])

    def test_the_desk_link(self):
        self.assertEqual(rules.desk_path('Purchase Order', 'PO/2026/1'), '/desk/purchase-order/PO%2F2026%2F1')


class AttendanceReview(unittest.TestCase):
    """Point 4.3 of the app's list, for attendance: one's own entry or submission is refused (`own_record`). The
    revision, the request ID and `review_many`'s per-entry answers are covered by `tests/test_request_ids.py`."""

    def test_ones_own_entry_or_submission_is_refused(self):
        for actor, captured_by, employee_user in (('pm@x', 'pm@x', 'w@x'), ('pm@x', 'sup@x', 'pm@x')):
            with self.assertRaises(domain.RuleError) as caught:
                domain.validate_reviewer(actor, captured_by, employee_user, True)
            self.assertEqual(caught.exception.code, 'own_record')
        domain.validate_reviewer('pm@x', 'sup@x', 'w@x', True)


if __name__ == '__main__':
    unittest.main()
