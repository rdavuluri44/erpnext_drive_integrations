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
import unittest.mock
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
fake.DoesNotExistError = type('DoesNotExistError', (fake.ValidationError,), {})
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
utils_module.today = lambda: '2026-12-13'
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


# The fake's field types by name (a field not named here is Data); computed Currency fields are read-only.
CURRENCY_FIELDS = {'grand_total', 'base_grand_total', 'paid_amount', 'total_debit', 'total_amount',
                   'total_claimed_amount', 'advance_amount', 'incentive_amount', 'total_costing_amount',
                   'total_billing_amount', 'encashment_amount', 'amount'}
READ_ONLY_FIELDS = {'total_costing_amount', 'total_billing_amount', 'encashment_amount', 'base_grand_total'}
OPTIONS = {'grand_total': 'currency', 'base_grand_total': 'Company:company:default_currency', 'amount': 'paid_currency',
           'paid_amount': 'Account:paid_from:account_currency',
           'itinerary': 'Travel Itinerary', 'items': 'Material Request Item', 'taxes': 'Purchase Taxes and Charges'}
TABLE_FIELDS = {'itinerary', 'items', 'taxes'}
# What a document names (w1j): the links by field name, and the fields of the records and lines they are found in.
LINKS = {'project': 'Project', 'parent_project': 'Project', 'department': 'Department', 'cost_center': 'Cost Center',
         'write_off_cost_center': 'Cost Center', 'supplier': 'Supplier', 'customer': 'Customer', 'employee': 'Employee',
         'field_site': 'Field Site', 'party': 'party_type'}
NAMED = {'Project': 'project_name', 'Department': 'department_name', 'Cost Center': 'cost_center_name',
         'Supplier': 'supplier_name', 'Customer': 'customer_name', 'Employee': 'employee_name',
         'Field Site': 'site_name', 'Lead': 'lead_name'}


class Meta:
    def __init__(self, doctype, fields):
        self.doctype, self.names = doctype, {getattr(f, 'get', None) and f.get('fieldname') or f for f in fields}
        self.fields = [f if not isinstance(f, str) else Row(
            fieldname=f, fieldtype='Currency' if f in CURRENCY_FIELDS else 'Table' if f in TABLE_FIELDS
            else 'Dynamic Link' if f == 'party' else 'Link' if f in LINKS else 'Data',
            read_only=int(f in READ_ONLY_FIELDS), options=OPTIONS.get(f) or LINKS.get(f)) for f in fields]
        self.queue_in_background = doctype in QUEUED

    def get_table_fields(self):
        return [f for f in self.fields if f.get('fieldtype') in ('Table', 'Table MultiSelect')]

    def get_field(self, name):
        return next((f for f in self.fields if f.get('fieldname') == name), None)

    def has_field(self, name):
        return name in self.names

    def get_title_field(self):
        return 'title' if 'title' in self.names else 'name'


QUEUED = set()


class Doc(Row):
    """A document as Frappe gives it, with the few methods the module uses."""
    hidden = set()      # fields the signed-in person may not read (perm levels)

    @property
    def meta(self):
        return Meta(self.doctype, set(self) - {'doctype', 'name', 'owner', 'modified', 'modified_by', 'docstatus'})

    def precision(self, field, parentfield=None):
        return 2

    def has_permlevel_access_to(self, field, df=None):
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
        self.amenders, self.creators = {'cfo@x', 'pm@x'}, {'cfo@x'}
        # P238, who amends: roles, departments (from Employee) and the Users table of each project.
        self.roles = {'buyer@x': {'Purchase User'}, 'pm@x': {'Projects Manager'}, 'cfo@x': {'Accounts Manager'}}
        self.departments, self.project_users, self.inactive = {}, set(), set()
        fake.get_roles = lambda user=None: sorted(self.roles.get(user, ()))
        self.settings, self.files, self.activity, self.notes, self.lookups = Row(), [], [], [], []
        # What a document names (w1j): each right asked for, and who holds which one (person, right, type, ID).
        self.asked, self.linked = [], set()
        fake.has_permission = lambda doctype, ptype, name=None, user=None: (
            self.may_link(user, ptype, doctype, name) if doctype in NAMED else user in self.amenders if ptype == 'amend' else user in self.creators if ptype == 'create'
            else (user, getattr(name, 'name', name)) in self.readable)
        fake.get_cached_value = self.cached
        fake.get_cached_doc = lambda doctype, name=None: self.settings if doctype == 'Notification Service Settings' \
            else next(w for w in WORKFLOWS.values() if w.name == name)
        fake.copy_doc = self.copy_doc
        fake.log_error = lambda *a: self.errors.append(a)
        workflow_module.get_workflow_name = lambda doctype: WORKFLOWS[doctype].name if doctype in WORKFLOWS else None
        workflow_module.get_transitions = self.get_transitions
        workflow_module.apply_workflow = self.apply_workflow
        self.hr_settings = {}

    def may_link(self, user, ptype, doctype, name):
        self.asked.append((ptype, doctype, name))
        if (doctype, name) not in self.docs:   # as Frappe, which reads the record to judge it
            fake.message_log.append(f'{doctype} {name} not found')
            raise fake.DoesNotExistError(name)
        return bool({(user, ptype, doctype, name), (user, 'read', doctype, name)} & self.linked)   # as Frappe

    @staticmethod
    def record(user, doctype, name, since=T0):
        return Row(name=f'NR-{user}-{name}', user=user, kind='decide', reference_doctype=doctype, reference_name=name,
                   open_key=user + name, waiting_since=since)

    def cached(self, doctype, name, field):
        if doctype == 'DocType' and field == 'name':   # the database finds a DocType without regard to capitals
            return next((kind for kind in MODULES if kind.lower() == str(name).lower()), None)
        if doctype == 'DocType':
            return MODULES.get(name)
        if doctype == 'Module Def':
            return APPS.get(name)
        if doctype == 'Company':
            return 'INR'
        if doctype == 'Account' and field == 'account_currency':
            return {'Cash AED - C1': 'AED'}.get(name)
        raise AssertionError((doctype, name, field))

    def exists(self, doctype, name):
        if doctype == 'Project User':
            return (name['parent'], name['user']) in self.project_users
        if doctype == 'DocType':
            return name == 'HR Settings' and self.hr_settings is not None
        return (doctype, name) in self.docs

    def get_value(self, doctype, name, fields, as_dict=False, for_update=False):
        if doctype == 'Employee' and isinstance(name, dict):
            assert name.get('status') == 'Active' and fields == 'department', (name, fields)
            return None if name['user_id'] in self.inactive else self.departments.get(name['user_id'])
        if isinstance(name, dict) and doctype != LOG:  # the amended copy of a document
            self.lookups.append(for_update)
            return next((d.name for (t, _), d in self.docs.items() if t == doctype
                         and d.get('amended_from') == name['amended_from']), None)
        if doctype == 'Employee' and fields != 'employee_name':
            return self.employees.get(name)
        if doctype == LOG:
            row = next((r for r in self.log.values() if all(r.get(k) == v for k, v in name.items())), None)
            if row and not as_dict:
                return row.get(fields)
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
        if isinstance(doctype, dict) and doctype['doctype'] == 'Activity Log':
            return types.SimpleNamespace(insert=lambda ignore_permissions=False: self.activity.append(doctype))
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
        stored = self.docs[(doctype, name)]
        return type(stored)(stored)

    def get_all(self, doctype, filters=None, fields=None, order_by=None, limit=None, pluck=None):
        if doctype == 'Workflow':
            return [d for d in WORKFLOWS if WORKFLOWS[d].get('active', True)] if pluck == 'document_type' else \
                [w.name for w in WORKFLOWS.values()]
        if doctype == 'File':
            return [f for f in self.files if f['attached_to_name'] == filters['attached_to_name']]
        if doctype == 'Comment':
            rows = [c for c in self.comments if c.reference_name == filters['reference_name']
                    and c.get('comment_type', filters.get('comment_type')) == filters.get('comment_type')]
            return sorted(rows, key=lambda c: c.creation, reverse=True)[:limit]
        if doctype == 'Field Site':
            assert pluck == 'name', 'only which sites there are; the right to open one is asked for by itself'
            return [name for (kind, name), site in self.docs.items()
                    if kind == doctype and site.get('project') == filters['project']][:limit]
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

    def copy_doc(self, doc, ignore_no_copy=True):
        """As Frappe: a new document without its name; `insert` names it as Frappe names an amendment."""
        assert ignore_no_copy is True, 'every field is kept, no_copy ones too, as the Desk amends'
        site = self

        class New(Doc):
            __setattr__ = dict.__setitem__

            def insert(self):
                if self.get('fail'):
                    throw(self.fail)
                if self.get('race'):
                    raise fake.DuplicateEntryError('taken')
                self['name'] = self['amended_from'] + '-1'
                self['owner'], self['modified'] = fake.session.user, T0 + datetime.timedelta(hours=2)
                self['workflow_state'] = self.get('workflow_state') or 'Draft'
                site.docs[(self.doctype, self.name)] = Doc(self)
                return self

            def set(self, field, value):
                self[field] = value

            def add_comment(self, kind, text):
                site.notes.append((self.name, kind, text))
        return New({k: v for k, v in doc.items() if k not in ('name', 'owner', 'modified')})

    def get_transitions(self, doc):
        """As ERPNext: the transitions from the state the document is in, for the signed-in person's roles."""
        flow = WORKFLOWS[doc.doctype]
        return [Row({k: v for k, v in t.items() if k != 'who'}) for t in flow.transitions
                if t.state == doc.workflow_state and fake.session.user in t.who]

    def apply_workflow(self, doc, action):
        """As ERPNext: the transition, then a save that runs the document's validate hooks (our guard), a comment
        written by whoever acted, and a submission that waits in the queue for a queue_in_background type."""
        stored = self.docs[(doc['doctype'], doc['name'])]
        flow = WORKFLOWS[stored.doctype]
        transition = [t for t in flow.transitions if t.state == stored.workflow_state and t.action == action
                      and fake.session.user in t.who][-1]   # the person's own, the last match, as ERPNext takes it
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
            'amount': '12500.50', 'currency': 'INR', 'money': True, 'actions': ['Approve', 'Reject'], 'own': False,
            'path': '/desk/purchase-order/PO-1', 'others': [{'user': 'cfo@x', 'name': 'Chris Finance'}],
            'project': None, 'project_label': None, 'project_count': None, 'project_labels': [],
            'project_partial': None, 'cost_center_partial': None, 'site': None, 'site_label': None, 'department': None, 'cost_center': None, 'party_label': None, 'due_at': None})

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


class WhatItIsFor(unittest.TestCase):
    """w1j: the project, site, department, cost centre and party of a document, by their names. These fail if one of
    several projects stood for all, "none" were said over a hidden project, a name came to a person without the right
    to it, an ID were sent as a name, or a fault here took the item out of the list."""
    LINES = {'Material Request Item': ['project', 'cost_center', 'party_type', 'party', 'supplier'],
             'Purchase Taxes and Charges': ['project', 'cost_center']}
    NOTHING = {'project': None, 'project_label': None, 'project_count': None, 'project_labels': [],
               'project_partial': None, 'cost_center_partial': None, 'site': None, 'site_label': None, 'department': None, 'cost_center': None, 'party_label': None, 'due_at': None}

    def setUp(self):
        self.site = Site()
        for doctype, name, label in (
                ('Project', 'PRJ-1', 'Bypass'), ('Project', 'PRJ-2', 'Canal'), ('Project', 'PRJ-3', 'Depot'),
                ('Department', 'Stores - C1', 'Stores'), ('Cost Center', 'Main - C1', 'Main'),
                ('Cost Center', 'Plant - C1', 'Plant'), ('Supplier', 'SUP-1', 'Cement Co'),
                ('Customer', 'CUS-1', 'Road Office'), ('Employee', 'EMP-E', 'Eli Worker'), ('Lead', 'L-1', 'A lead')):
            self.site.docs[(doctype, name)] = Row({NAMED[doctype]: label})
            right = 'select' if doctype in ('Project', 'Department', 'Cost Center') else 'read'
            self.site.linked.add(('pm@x', right, doctype, name))
        previous = getattr(fake, 'get_meta', None)
        fake.get_meta = lambda doctype: Meta(doctype, self.LINES.get(doctype) or [NAMED[doctype]])
        self.addCleanup(setattr, fake, 'get_meta', previous)
        self.addCleanup(setattr, Doc, 'hidden', set())

    def view(self, *lines, **fields):
        """The order with these header fields and lines, as the project manager opens it."""
        self.site.docs[('Purchase Order', 'PO-1')] = po(**fields, items=[Row(line) for line in lines])
        return api.approval('Purchase Order', 'PO-1')

    def projects(self, *lines, **fields):
        view = self.view(*lines, **fields)
        return tuple(view[f] for f in ('project', 'project_label', 'project_count', 'project_labels'))

    def test_one_project_in_the_header_or_only_in_the_lines_is_named(self):
        one = ('PRJ-1', 'Bypass', 1, [])
        self.assertEqual(self.projects(project='PRJ-1'), one)
        self.assertEqual(self.projects({'project': 'PRJ-1'}, {'project': 'PRJ-1'}, project=None), one)
        self.assertEqual(self.projects({'project': 'PRJ-1'}, project='PRJ-1'), one, 'the same one, once')
        self.assertEqual(self.projects(parent_project='PRJ-1'), one, 'whatever the field is called')

    def partial(self, *lines, **fields):
        view = self.view(*lines, **fields)
        return view['project_label'], view['project_partial'], view['cost_center'], view['cost_center_partial']

    def test_a_document_only_partly_for_one_is_never_said_to_be_wholly_for_it(self):
        both, blank = {'project': 'PRJ-1', 'cost_center': 'Main - C1'}, {'project': None, 'cost_center': ''}
        self.assertEqual(self.partial(both, both), ('Bypass', False, 'Main', False), 'every line is named')
        self.assertEqual(self.partial(both, blank), ('Bypass', True, 'Main', True))
        self.assertEqual(self.partial(dict(both, cost_center=None), dict(both, project=None)),
                         ('Bypass', True, 'Main', True), 'each by its own field')
        self.assertEqual(self.partial(both, dict(both, project=None)), ('Bypass', True, 'Main', False))
        self.assertEqual(self.partial(both, both, project=None, cost_center=None), ('Bypass', False, 'Main', False),
                         'a blank header over lines that are all named')
        self.assertEqual(self.partial(project='PRJ-1', cost_center='Main - C1'), ('Bypass', False, 'Main', False),
                         'no line at all')

    def test_the_headers_project_covers_its_blank_lines_a_cost_centre_does_not(self):
        named, blank = {'project': 'PRJ-1', 'cost_center': 'Main - C1'}, {'project': None, 'cost_center': None}
        for lines in ((blank,), (named, blank)):
            self.assertEqual(self.partial(*lines, project='PRJ-1', cost_center='Main - C1'),
                             ('Bypass', False, 'Main', True), 'ERPNext books a blank line to the header\'s project')
            self.assertEqual(self.view(*lines, project='PRJ-1')['project_count'], 1)
        self.assertEqual(self.partial(named, blank, project=None)[:2], ('Bypass', True), 'no header project to cover it')
        view = self.view({'project': 'PRJ-2'}, blank, project='PRJ-1')
        self.assertEqual((view['project_count'], view['project_partial']), (2, False), 'a line for another: several')

    def test_partly_is_said_only_beside_one_name_the_person_sees(self):
        view = self.view({'project': 'PRJ-1'}, {'project': 'PRJ-2'}, {'project': None})
        self.assertEqual((view['project_count'], view['project_partial']), (2, False), 'several: counted, no more')
        view = self.view({'project': None})
        self.assertEqual((view['project_count'], view['project_partial']), (0, False), 'none: said as none')
        leave = api.approval('Leave Application', 'HR-LAP-1')
        self.assertEqual((leave['project_partial'], leave['cost_center_partial']), (None, None), 'no place for one')
        lines = {'project': 'PRJ-1', 'cost_center': 'Main - C1'}, {'project': None, 'cost_center': None}
        self.site.linked.clear()
        self.assertEqual(self.partial(*lines), (None, False, None, False), 'a name this person may not see')
        Doc.hidden = {'project', 'cost_center'}
        self.assertEqual(self.partial(*lines), (None, None, None, None), 'fields this person may not read')

    def test_a_tax_row_is_no_line_of_the_document(self):
        named, tax = {'project': 'PRJ-1', 'cost_center': 'Main - C1'}, Row(project=None, cost_center=None)
        self.assertEqual(self.partial(named, taxes=[tax]), ('Bypass', False, 'Main', False),
                         'a blank tax row is no blank line: the lines are all named')
        self.assertEqual(self.partial(taxes=[Row(named)]), ('Bypass', True, None, False),
                         'named by a tax row alone: the project partly, the cost centre not at all')
        plant = {'project': 'PRJ-1', 'cost_center': 'Plant - C1'}
        self.assertEqual(self.partial(plant, plant, taxes=[Row(named)], cost_center=None)[2:], ('Plant', False),
                         "a tax row's cost centre does not speak against the lines")
        self.assertEqual(self.partial(plant, taxes=[Row(named)], cost_center='Plant - C1')[2:], ('Plant', False))

    def test_two_projects_in_the_lines_are_counted_and_named_never_only_the_first(self):
        self.assertEqual(self.projects({'project': 'PRJ-1'}, {'project': 'PRJ-2'}, {'project': 'PRJ-1'}),
                         (None, None, 2, ['Bypass', 'Canal']))
        self.assertEqual(self.projects({'project': 'PRJ-1'}, project='PRJ-2'), (None, None, 2, ['Canal', 'Bypass']),
                         'the header first, then the lines')
        self.site.linked.discard(('pm@x', 'select', 'Project', 'PRJ-2'))
        self.assertEqual(self.projects({'project': 'PRJ-1'}, {'project': 'PRJ-2'}, {'project': 'PRJ-3'}),
                         (None, None, 3, ['Bypass', 'Depot']), 'all are counted; only those the person may see are named')

    def test_the_names_of_many_projects_stop_at_the_most_sent(self):
        lines = []
        for n in range(rules.PROJECT_NAMES + 5):
            self.site.docs[('Project', f'P{n}')] = Row(project_name=f'Road {n}')
            self.site.linked.add(('pm@x', 'select', 'Project', f'P{n}'))
            lines.append({'project': f'P{n}'})
        found = self.projects(*lines)
        self.assertEqual((found[2], len(found[3])), (rules.PROJECT_NAMES + 5, rules.PROJECT_NAMES))

    def test_no_project_counts_zero_only_where_the_type_has_a_place_for_one(self):
        none = (None, None, 0, [])
        self.assertEqual(self.projects({'project': None}, {'project': ''}, project=None), none)
        self.assertEqual(self.projects(), none, 'a place in the lines alone, and no line yet')
        self.site.docs[('Purchase Order', 'PO-1')] = po(project=None)
        self.assertEqual(api.approval('Purchase Order', 'PO-1')['project_count'], 0, 'a place in the header alone')
        leave = api.approval('Leave Application', 'HR-LAP-1')
        self.assertEqual((leave['project'], leave['project_label'], leave['project_count'], leave['project_labels']),
                         (None, None, None, []), 'a leave request has no place for a project: nothing is said of it')
        self.assertEqual(self.site.errors, [])

    def test_a_project_the_person_may_not_see_is_counted_but_not_named(self):
        self.site.linked.clear()
        self.assertEqual(self.projects(project='PRJ-1'), (None, None, 1, []))
        self.assertNotIn('Bypass', json.dumps(self.view(project='PRJ-1')))

    def test_a_project_field_the_person_may_not_read_is_not_called_none(self):
        for hidden in ('project', 'items'):   # the header's field and the lines' column, or the whole table
            Doc.hidden = {hidden}
            for lines in ((), ({'project': 'PRJ-1'},)):
                self.assertEqual(self.projects(*lines, project=None), (None, None, None, []), (hidden, lines))

    def test_a_hidden_header_project_alone_is_not_called_none(self):
        self.addCleanup(setattr, self, 'LINES', self.LINES)
        self.LINES = {'Material Request Item': ['cost_center']}   # the lines have no place for a project
        self.assertEqual(self.projects({}, project=None)[2], 0, 'readable and blank')
        Doc.hidden = {'project'}
        for project in (None, 'PRJ-1'):
            self.assertEqual(self.projects({}, project=project), (None, None, None, []), project)

    def test_a_hidden_project_column_alone_is_not_called_none(self):
        self.assertEqual(self.projects({'project': None})[2], 0, 'readable and blank; the header has no place for one')
        Doc.hidden = {'project'}
        for project in (None, 'PRJ-1'):
            self.assertEqual(self.projects({'project': project}), (None, None, None, []), project)

    def test_a_party_behind_a_hidden_field_is_not_named(self):
        header, line = {'party_type': 'Supplier', 'party': 'SUP-1'}, {'party_type': 'Supplier', 'party': 'SUP-1'}
        for hidden in ('party', 'party_type'):
            Doc.hidden = set()
            self.assertEqual(self.view(**header)['party_label'], 'Cement Co')
            self.assertEqual(self.view(line)['party_label'], 'Cement Co')
            Doc.hidden = {hidden}
            self.assertIsNone(self.view(**header)['party_label'], f"the header's {hidden}")
            self.assertIsNone(self.view(line)['party_label'], f"the lines' {hidden}")
        Doc.hidden = {'items'}
        self.assertIsNone(self.view(line)['party_label'], 'the whole table')

    def test_the_right_asked_for_each_record(self):
        self.view(project='PRJ-1', department='Stores - C1', cost_center='Main - C1', supplier='SUP-1')
        self.assertEqual(sorted(self.site.asked), [
            ('read', 'Supplier', 'SUP-1'), ('select', 'Cost Center', 'Main - C1'),
            ('select', 'Department', 'Stores - C1'), ('select', 'Project', 'PRJ-1')])

    def test_department_and_cost_centre_only_where_the_header_and_the_lines_agree(self):
        main, plant, blank = {'cost_center': 'Main - C1'}, {'cost_center': 'Plant - C1'}, {'cost_center': None}
        for lines, found in (((plant,) * 9, (None, False)), ((main, plant), (None, False)), ((plant, blank), (None, False)),
                             ((main, main), ('Main', False)), ((main, blank), ('Main', True)), ((), ('Main', False))):
            view = self.view(*lines, department='Stores - C1', cost_center='Main - C1')
            self.assertEqual((view['cost_center'], view['cost_center_partial']), found, lines)
            self.assertEqual(view['department'], 'Stores', 'each by its own field')
        self.LINES = {'Material Request Item': ['department']}
        self.site.docs[('Department', 'Yard - C1')] = Row(department_name='Yard')
        self.site.linked.add(('pm@x', 'select', 'Department', 'Yard - C1'))
        self.assertIsNone(self.view({'department': 'Yard - C1'}, department='Stores - C1')['department'])
        self.assertEqual(self.view({'department': 'Yard - C1'}, department=None)['department'], 'Yard')
        del self.LINES
        view = self.view({'cost_center': 'Plant - C1'}, {'cost_center': 'Plant - C1'}, cost_center=None)
        self.assertEqual(view['cost_center'], 'Plant')
        view = self.view({'cost_center': 'Plant - C1'}, {'cost_center': 'Main - C1'})
        self.assertIsNone(view['cost_center'], 'several: none, never the first')
        view = self.view(cost_center='Main - C1', write_off_cost_center='Plant - C1')
        self.assertEqual(view['cost_center'], 'Main', "an invoice's write-off cost centre is not what it is for")
        self.site.linked.clear()
        view = self.view(department='Stores - C1', cost_center='Main - C1')
        self.assertEqual((view['department'], view['cost_center']), (None, None), 'no right: no name')

    def test_the_party_from_the_header_else_from_lines_that_agree(self):
        for fields, name in (({'supplier': 'SUP-1'}, 'Cement Co'), ({'customer': 'CUS-1'}, 'Road Office'),
                             ({'party_type': 'Employee', 'party': 'EMP-E'}, 'Eli Worker')):
            self.assertEqual(self.view(**fields)['party_label'], name, fields)
        line = {'party_type': 'Supplier', 'party': 'SUP-1'}
        self.assertEqual(self.view(line, {'party_type': None, 'party': None})['party_label'], 'Cement Co')
        self.assertIsNone(self.view(line, {'party_type': 'Customer', 'party': 'CUS-1'})['party_label'], 'two parties')
        self.assertIsNone(self.view({'supplier': 'SUP-1'})['party_label'], "a line's own supplier is not the party")
        Doc.hidden = {'supplier'}
        self.assertIsNone(self.view(supplier='SUP-1')['party_label'], 'a field the person may not read')

    def test_a_party_the_person_may_not_read_is_null_and_the_item_still_opens(self):
        self.site.linked.discard(('pm@x', 'read', 'Supplier', 'SUP-1'))
        self.site.linked.add(('pm@x', 'select', 'Supplier', 'SUP-1'))   # only its name in a list: not enough here
        view = self.view(project='PRJ-1', supplier='SUP-1')
        self.assertEqual((view['party_label'], view['project_label'], view['actions']),
                         (None, 'Bypass', ['Approve', 'Reject']))
        self.assertEqual(self.site.errors, [], 'no right is no fault')

    def test_no_raw_id_is_ever_sent_as_a_label(self):
        for name in (None, '', '  ', 'someone@example.com'):
            self.site.docs[('Project', 'PRJ-1')]['project_name'] = name
            self.site.docs[('Supplier', 'SUP-1')]['supplier_name'] = name
            view = self.view(project='PRJ-1', supplier='SUP-1')
            self.assertEqual((view['project'], view['project_label'], view['project_count'], view['party_label']),
                             ('PRJ-1', None, 1, None), name)
        self.assertIsNone(self.view(party_type='Lead', party='L-1')['party_label'], 'a type we have no name field for')
        self.assertEqual(self.site.docs[('Project', 'PRJ-2')]['project_name'], 'Canal')
        self.assertEqual(self.projects({'project': 'PRJ-1'}, {'project': 'PRJ-2'}), (None, None, 2, ['Canal']))

    def test_a_name_field_on_a_higher_level_is_not_sent(self):
        meta = fake.get_meta
        fake.get_meta = lambda doctype: meta(doctype) if doctype != 'Supplier' else Meta(doctype, [
            Row(fieldname='supplier_name', fieldtype='Data', permlevel=1)])
        view = self.view(project='PRJ-1', supplier='SUP-1')
        self.assertEqual((view['party_label'], view['project_label']), (None, 'Bypass'))

    def test_a_link_to_a_record_that_is_gone_leaves_the_other_names(self):
        self.site.records = []
        for n in range(3):
            name = f'PO-{n + 10}'
            self.site.docs[('Purchase Order', name)] = po(name=name, project='PRJ-1', supplier='SUP-GONE')
            self.site.readable.add(('pm@x', name))
            self.site.records.append(self.site.record('pm@x', 'Purchase Order', name))
        items = api.approvals()['items']
        self.assertEqual([(i['project_label'], i['project_count'], i['party_label']) for i in items],
                         [('Bypass', 1, None)] * 3)
        self.assertEqual(self.site.errors, [], 'no Error Log row for each item')
        self.assertEqual(self.site.asked.count(('read', 'Supplier', 'SUP-GONE')), 1, 'remembered')
        self.assertEqual(fake.message_log, [], "Frappe's own message does not reach the person")
        self.assertEqual(self.projects(project='PRJ-GONE'), (None, None, 1, []), 'tied to one, never "none"')

    def test_a_fault_in_the_context_never_drops_the_item_from_the_list(self):
        self.site.docs[('Purchase Order', 'PO-1')] = po(project='PRJ-1', supplier='SUP-1')
        allowed = fake.has_permission

        def broken(doctype, ptype, name=None, user=None):
            if doctype == 'Supplier':
                fake.message_log.append('SUP-1 is broken')
                raise RuntimeError('SUP-1 is broken')
            return allowed(doctype, ptype, name, user=user)
        fake.has_permission = broken
        api.approval('Purchase Order', 'PO-1')
        self.assertEqual(fake.message_log, [], "what Frappe collected on the way does not reach the person")
        self.site.errors.clear()
        items = {item['name']: item for item in api.approvals()['items']}
        self.assertEqual(set(items), {'PO-1', 'HR-LAP-1'})
        self.assertEqual({field: items['PO-1'][field] for field in self.NOTHING}, self.NOTHING)
        self.assertEqual((items['PO-1']['amount'], items['PO-1']['actions']), ('12500.50', ['Approve', 'Reject']))
        self.assertEqual(len(self.site.errors), 1)
        self.assertIn('Purchase Order', self.site.errors[0][0])
        for word in ('PO-1', 'PRJ-1', 'SUP-1', 'Bypass'):
            self.assertNotIn(word, str(self.site.errors), 'the type only')

    def test_the_site_only_when_the_project_has_exactly_one(self):
        def site_of(**fields):
            view = self.view(**fields)
            return view['site'], view['site_label']
        self.assertEqual(site_of(project='PRJ-1'), (None, None), 'no site')
        self.site.docs[('Field Site', 'h4sh')] = Row(project='PRJ-1', site_name='Site A')
        self.assertEqual(site_of(project='PRJ-1'), (None, None), 'one the person may not open')
        self.site.linked.add(('pm@x', 'read', 'Field Site', 'h4sh'))
        self.assertEqual(site_of(project='PRJ-1'), ('h4sh', 'Site A'))
        self.assertEqual(site_of(project='PRJ-1', field_site=None), ('h4sh', 'Site A'),
                         "a blank link of the document's own: the project's one site")
        self.assertEqual(site_of(project='PRJ-2'), (None, None), "another project's")
        view = self.view({'project': 'PRJ-1'}, {'project': 'PRJ-2'})
        self.assertEqual((view['site'], view['site_label']), (None, None), 'two projects: no guess')
        self.site.docs[('Field Site', 'h5sh')] = Row(project='PRJ-1', site_name='Site B', enabled=0)
        self.assertEqual(site_of(project='PRJ-1'), (None, None), 'two sites, one switched off: no guess')
        self.assertEqual(site_of(project='PRJ-1', field_site='h4sh'), ('h4sh', 'Site A'), "the document's own link")
        self.LINES = {'Material Request Item': ['field_site']}
        view = self.view({'field_site': 'h5sh'}, project='PRJ-1', field_site='h4sh')
        self.assertEqual((view['site'], view['site_label']), (None, None), 'its own links name two sites: no guess')

    def test_when_it_is_due_is_the_waiting_records_deadline(self):
        self.assertIsNone(self.view()['due_at'])
        self.site.records[0]['deadline'] = T0 + datetime.timedelta(days=1)
        self.site.records[1]['deadline'] = T0   # someone else's
        self.assertEqual(self.view()['due_at'], '2026-12-02 09:00:00.120000')

    def test_a_list_asks_for_each_name_once(self):
        self.site.records = []
        for n in range(20):
            name = f'PO-{n + 10}'
            self.site.docs[('Purchase Order', name)] = po(name=name, project='PRJ-1', supplier='SUP-1',
                                                          items=[Row(project='PRJ-1', cost_center='Main - C1')])
            self.site.readable.add(('pm@x', name))
            self.site.records.append(self.site.record('pm@x', 'Purchase Order', name))
        items = api.approvals()['items']
        self.assertEqual({(i['project_label'], i['party_label'], i['cost_center']) for i in items},
                         {('Bypass', 'Cement Co', 'Main')})
        self.assertEqual(len(items), 20)
        self.assertEqual(len(self.site.asked), 3, 'one question for each name, not one for each document')


class Deciding(unittest.TestCase):
    def test_money_is_never_approved_without_its_amount_but_may_be_rejected(self):
        # P238 (the owner's agent, 14 December 2026): also for an older app or any other client.
        site = Site()
        Doc.hidden = {'grand_total'}
        with self.assertRaises(fake.PermissionError):
            decide()
        self.assertEqual((code(), site.applied), ('amount_missing', []))
        fake.local.response = {}
        self.assertEqual(decide(action='Reject', request_id=RID2)['code'], 'done', 'a reject needs no amount')
        Doc.hidden = set()
        site = Site()
        site.docs[('Purchase Order', 'PO-1')]['currency'] = None
        site.docs[('Purchase Order', 'PO-1')]['company'] = None
        with self.assertRaises(fake.PermissionError):
            decide()
        self.assertEqual(code(), 'amount_missing', 'no currency either')

    def test_which_moves_go_forward(self):
        flow = WORKFLOWS['Purchase Order']
        forward = {(t.state, t.action): rules.moves_forward([t], flow.transitions, flow.states)
                   for t in flow.transitions}
        self.assertEqual(forward, {('Draft', 'Send'): False, ('Pending', 'Approve'): True,
                                   ('Pending', 'Reject'): False, ('Pending', 'Withdraw'): False,
                                   ('Checked', 'Approve'): True, ('Approved', 'Cancel'): False})
        self.assertFalse(rules.moves_forward([], flow.transitions, flow.states))
        marked = Row(state='Draft', action='Submit', next_state='Approved', sends_for_approval=1)
        self.assertTrue(rules.moves_forward([marked], flow.transitions, flow.states),
                        'into a submitted state is forward whatever its marks')

    def test_two_own_transitions_for_one_action_the_last_is_taken_as_frappe_does(self):
        WORKFLOWS['Purchase Order'].transitions.extend([
            Row(state='Pending', action='Approve', next_state='Approved', who={'pm@x'}, allowed='Projects Manager'),
            Row(state='Pending', action='Approve', next_state='Checked', who={'pm@x'}, allowed='Projects Manager')])
        self.addCleanup(lambda: WORKFLOWS['Purchase Order'].transitions.__delitem__(slice(-2, None)))
        Site()
        QUEUED.add('Purchase Order')   # a submit would wait in the queue: only the target's status tells
        answer = decide()
        self.assertEqual((answer['code'], answer['state']), ('done', 'Checked'),
                         'the last match (a draft state), not the first (a submitted one) that would say queued')

    def test_the_persons_own_transition_decides_when_two_share_an_action(self):
        # Frappe allows two "Submit" from Draft for other roles: the employee's only sends, the manager's approves.
        WORKFLOWS['Purchase Order'].transitions.extend([
            Row(state='Draft', action='Submit', next_state='Pending', who={'emp@x'}, allowed='Employee',
                sends_for_approval=1),
            Row(state='Draft', action='Submit', next_state='Approved', who={'pm@x'}, allowed='Projects Manager')])
        self.addCleanup(lambda: WORKFLOWS['Purchase Order'].transitions.__delitem__(slice(-2, None)))
        site = Site()
        site.docs[('Purchase Order', 'PO-1')]['workflow_state'] = 'Draft'
        Doc.hidden = {'grand_total'}
        self.addCleanup(setattr, Doc, 'hidden', set())
        with self.assertRaises(fake.PermissionError):
            decide(action='Submit', state='Draft')
        self.assertEqual((code(), site.applied), ('amount_missing', []), "the manager's submit approves")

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

    def test_a_leave_rule_clash_inside_the_workflow_stays_busy_on_the_phone(self):
        # #383 follow-up: a Q5 hook (hr_writes.desk_words) clashing inside apply_workflow. From the phone app
        # (X-App-Version) it keeps the raw error, which approval_decide answers "busy", never a final refusal.
        from erpnext_drive_integrations.custom_hr import hr_writes
        site = Site()

        def hook(doc, method=None):
            raise fake.QueryDeadlockError('Record has changed since last read')
        guarded = hr_writes.desk_words(hook)
        workflow_module.apply_workflow = lambda doc, action: guarded(doc)
        fake.get_request_header = lambda name: '2.0.0' if name == 'X-App-Version' else None
        self.addCleanup(lambda: delattr(fake, 'get_request_header'))
        fake.local.response = {}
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

    def test_hr_who_asked_for_a_leave_for_someone_does_not_decide_it(self):
        # Q11 (owner's answer on #383): HR made HR-LAP-1 for EMP-PM; its own plain code.
        site = Site()
        site.readable.add(('hr@x', 'HR-LAP-1'))
        fake.session.user, fake.local.response = 'hr@x', {}
        with self.assertRaises(fake.PermissionError):
            decide(doctype='Leave Application', name='HR-LAP-1', request_id='tHRLAP1raised'.ljust(20, 'x'))
        self.assertEqual(code(), 'raised_by_you')
        self.assertEqual(site.applied, [])
        self.assertFalse(approvals.raised_for_someone(site.docs[('Leave Application', 'HR-LAP-1')], 'pm@x'))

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
        seen = []  # P325: the root is known to the documents' own hooks while Frappe cancels, and only then
        linked = sys.modules['frappe.desk.form.linked_with']
        with unittest.mock.patch.object(linked, 'cancel_all_linked_docs', lambda **k: seen.append(fake.flags.cancel_all_root)):
            for docstatus in (1, 0, 2):  # Frappe skips a root that is a draft, discarded or cancelled: not named
                self.site.docs[('Item', 'I1')] = Row(docstatus=docstatus)
                entry_points.cancel_all_linked_docs(docs=None, root_doctype='Item', root_name='I1')
            entry_points.cancel_all_linked_docs(docs='[]')
        self.assertEqual((seen, fake.flags.cancel_all_root), ([('Item', 'I1'), None, None, None], None))

        def fails(**k):
            seen.append(fake.flags.cancel_all_root)
            raise fake.ValidationError('refused')
        self.site.docs[('Item', 'I1')] = Row(docstatus=1)
        with unittest.mock.patch.object(linked, 'cancel_all_linked_docs', fails), self.assertRaises(fake.ValidationError):
            entry_points.cancel_all_linked_docs(docs=None, root_doctype='Item', root_name='I1')
        self.assertEqual((seen[-1], fake.flags.cancel_all_root), (('Item', 'I1'), None), 'cleared when Frappe refuses')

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
        self.assertEqual(rules.amount_field('Leave Application'), (None, None))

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


class MoneyDocuments(unittest.TestCase):
    """P238: the amount and currency of every money document type, from a list the admin extends."""

    def test_every_money_type_by_default_and_the_admins_lines_on_top(self):
        table = rules.amounts('')
        for doctype in ('Payment Entry', 'Journal Entry', 'Stock Entry', 'Sales Invoice', 'Employee Advance'):
            self.assertIn(doctype, table)
        table = rules.amounts('# petty cash\nPetty Cash Voucher: total, currency\nStock Entry: total_outgoing_value\n')
        self.assertEqual(table['Petty Cash Voucher'], ('total', 'currency'))
        self.assertEqual(table['Stock Entry'], ('total_outgoing_value', None), 'a default is changed')
        self.assertEqual(table['Purchase Order'], ('grand_total', 'currency'), 'the others stay')
        for bad in ('Petty Cash Voucher', 'Petty Cash Voucher: Total', ': total', 'X: a, b, c', 'X: drop table'):
            with self.assertRaises(rules.RuleError):
                rules.amounts(bad)
        with self.assertRaises(rules.RuleError):
            rules.amounts('\n'.join(f'T{n}: total' for n in range(rules.AMOUNT_LINES + 1)))

    def test_a_store_entry_shows_its_amount_in_the_companys_currency(self):
        site = Site()
        MODULES['Stock Entry'], WORKFLOWS['Stock Entry'] = 'Buying', WORKFLOWS['Payment Entry']
        try:
            site.docs[('Stock Entry', 'STE-1')] = Doc(doctype='Stock Entry', name='STE-1', owner='acc@x', modified=T0,
                                                      docstatus=0, workflow_state='Pending', total_amount='1500.125',
                                                      company='C1')
            site.readable.add(('pm@x', 'STE-1'))
            view = api.approval('Stock Entry', 'STE-1')
            self.assertEqual((view['about'], view['amount'], view['currency'], view['money']),
                             ('store', '1500.13', 'INR', True))
        finally:
            del MODULES['Stock Entry'], WORKFLOWS['Stock Entry']

    def test_a_manufacture_or_repack_entry_shows_the_value_received_never_an_empty_total(self):
        # The owner's agent, 16 December 2026: ERPNext leaves `total_amount` empty (stored 0) for these purposes.
        site = Site()
        MODULES['Stock Entry'], WORKFLOWS['Stock Entry'] = 'Buying', WORKFLOWS['Payment Entry']
        try:
            for purpose in ('Manufacture', 'Repack'):
                site.docs[('Stock Entry', 'STE-1')] = Doc(
                    doctype='Stock Entry', name='STE-1', owner='acc@x', modified=T0, docstatus=0,
                    workflow_state='Pending', purpose=purpose, total_amount=0, total_incoming_value='84000.5',
                    total_outgoing_value='80000', company='C1')
                site.readable.add(('pm@x', 'STE-1'))
                view = api.approval('Stock Entry', 'STE-1')
                self.assertEqual((view['amount'], view['currency'], view['money']), ('84000.50', 'INR', True), purpose)
            site.docs[('Stock Entry', 'STE-1')]['purpose'] = 'Material Transfer'
            self.assertEqual(api.approval('Stock Entry', 'STE-1')['amount'], '0.00', 'other purposes keep total_amount')
            site.settings['approval_amounts'] = 'Stock Entry: total_outgoing_value'
            site.docs[('Stock Entry', 'STE-1')]['purpose'] = 'Manufacture'
            self.assertEqual(api.approval('Stock Entry', 'STE-1')['amount'], '80000.00', "an admin's field stays")
        finally:
            del MODULES['Stock Entry'], WORKFLOWS['Stock Entry']
        self.assertEqual(rules.purpose_field('Stock Entry', 'total_amount', 'Repack'), 'total_incoming_value')
        self.assertEqual(rules.purpose_field('Stock Entry', 'total_amount', 'Material Issue'), 'total_amount')
        self.assertEqual(rules.purpose_field('Purchase Order', 'grand_total', 'Manufacture'), 'grand_total')

    def test_a_zero_amount_on_lines_that_carry_value_is_missing_and_never_approved(self):
        line = types.SimpleNamespace(fields=[Row(fieldname=name, fieldtype='Currency') for name in (
            'amount', 'price_list_rate', 'last_purchase_rate', 'discount_amount')] + [Row(fieldname='qty')])
        with unittest.mock.patch.object(fake, 'get_meta', lambda doctype: line, create=True):
            site = Site()
            site.docs[('Purchase Order', 'PO-1')].update(grand_total=0, items=[Row(amount=None, qty=3),
                                                                               Row(amount='62.5')])
            view = api.approval('Purchase Order', 'PO-1')
            self.assertEqual((view['amount'], view['money']), (None, True), 'not "0.00" on a valuable document')
            with self.assertRaisesRegex(fake.PermissionError, 'reads 0 while its lines carry value or cannot be read'):
                decide()
            self.assertEqual((code(), site.applied), ('amount_missing', []))
            fake.local.response = {}
            self.assertEqual(decide(action='Reject', request_id=RID2)['code'], 'done', 'a reject needs no amount')
            # A real 0: free items, a 100% discount. Rates and discounts are not the value.
            site = Site()
            site.docs[('Purchase Order', 'PO-1')].update(grand_total=0, items=[Row(
                amount=0, qty=3, price_list_rate='450', last_purchase_rate='440', discount_amount='450')])
            self.assertEqual(api.approval('Purchase Order', 'PO-1')['amount'], '0.00', 'a real 0 is shown')
            self.assertEqual(decide()['code'], 'done', 'and decided')
            # A value column the person may not read counts as value, unread: no amount, not decided.
            site = Site()
            site.docs[('Purchase Order', 'PO-1')].update(grand_total=0, items=[Row(amount=0, qty=3)])
            Doc.hidden = {'amount'}
            self.assertEqual(api.approval('Purchase Order', 'PO-1')['amount'], None, 'fails closed')
            with self.assertRaisesRegex(fake.PermissionError, 'reads 0'):
                decide()
            self.assertEqual(code(), 'amount_missing')
            Doc.hidden = {'items'}
            self.assertEqual(api.approval('Purchase Order', 'PO-1')['amount'], None, 'nor the table')
            Doc.hidden = set()
        self.assertFalse(rules.empty_amount('0.01', iter(['5'])))
        self.assertFalse(rules.empty_amount(None, iter(['5'])), 'missing already')
        self.assertTrue(rules.empty_amount('0.00', iter([None, '0', '-1'])))
        self.assertTrue(rules.empty_amount('0.00', iter([rules.UNREAD])))

    def test_an_admin_line_adds_a_type_and_a_stored_line_that_cannot_be_read_keeps_the_defaults(self):
        site = Site()
        site.settings['approval_amounts'] = 'Leave Application: leave_cost, currency'
        site.docs[('Leave Application', 'HR-LAP-1')].update(leave_cost=300, currency='USD', company='C1')
        view = api.approval('Leave Application', 'HR-LAP-1')
        self.assertEqual((view['amount'], view['currency'], view['money']), ('300.00', 'USD', True))
        Doc.hidden = {'currency'}
        view = api.approval('Leave Application', 'HR-LAP-1')
        self.assertEqual((view['amount'], view['currency'], view['money']), ('300.00', None, True),
                         'a currency the person may not read is never replaced by the company\'s: the app refuses')
        Doc.hidden = set()
        site.docs[('Leave Application', 'HR-LAP-1')]['currency'] = None
        self.assertEqual(api.approval('Leave Application', 'HR-LAP-1')['currency'], 'INR', "an empty one: the company's")
        site.settings['approval_amounts'] = 'not a line'
        view = api.approval('Leave Application', 'HR-LAP-1')
        self.assertEqual((view['amount'], view['money']), (None, False))
        self.assertEqual(len(site.errors), 1, 'logged')

    def test_any_workflow_type_is_judged_from_its_fields_and_fails_closed(self):
        site = Site()
        fake.get_meta = lambda doctype: types.SimpleNamespace(fields=[
            Row(fieldname='from_city', fieldtype='Data'), Row(fieldname='fare', fieldtype='Currency')])
        new = {'Leave Encashment': dict(encashment_amount='900', company='C1'),   # read-only amounts only
               'Travel Request': dict(purpose='Site visit', itinerary=[Row(fare=500)]),   # money only in the lines
               'Employee Incentive': dict(incentive_amount='2500', company='C1'),   # one typed, unnamed amount
               'Task': dict(subject='Pour slab', total_costing_amount=900),   # on the default list of no money
               'Gate Pass': dict(vehicle='TN-01'),   # no Currency field anywhere
               'Salary Slip': dict(company='C1'),   # a paying type
               'Bonus Note': dict(base_grand_total='120', currency='USD', company='C1'),
               'Petty Note': dict(grand_total='75.5', currency='USD', company='C1'),
               'Cash Note': dict(amount='40', paid_currency='EUR', company='C1'),
               'Mixed Note': dict(grand_total='1', base_grand_total='1', currency='USD', company='C1'),
               'Ledger Note': dict(paid_amount='60', paid_from='Cash AED - C1', company='C1'),
               'Bare Note': dict(grand_total='9', company='C1')}
        try:
            for doctype, fields in new.items():
                MODULES[doctype], WORKFLOWS[doctype] = 'HR', WORKFLOWS['Expense Claim']
                site.docs[(doctype, 'N-' + doctype)] = Doc(doctype=doctype, name='N-' + doctype, owner='acc@x',
                                                           modified=T0, docstatus=0, workflow_state='Pending', **fields)
                site.readable.add(('pm@x', 'N-' + doctype))

            def shown(doctype):
                view = api.approval(doctype, 'N-' + doctype)
                return view['amount'], view['currency'], view['money']
            self.assertEqual(shown('Leave Encashment'), (None, None, True), 'read-only amounts are money too')
            self.assertEqual(shown('Travel Request'), (None, None, True), 'a Currency field in the lines is money')
            self.assertEqual(shown('Employee Incentive'), (None, None, True), 'no named amount: money, blocked')
            self.assertEqual(shown('Task'), (None, None, False), 'the default list of types without money')
            self.assertEqual(shown('Gate Pass'), (None, None, False), 'no Currency field anywhere')
            self.assertEqual(shown('Salary Slip'), (None, None, True), 'a paying type')
            self.assertEqual(shown('Bonus Note'), ('120.00', 'INR', True), "base_grand_total: the company's currency")
            self.assertEqual(shown('Petty Note'), ('75.50', 'USD', True), 'grand_total: its currency field')
            self.assertEqual(shown('Cash Note'), ('40.00', 'EUR', True), "the currency its field's options name")
            self.assertEqual(shown('Mixed Note'), (None, None, True), 'two named amounts: the admin chooses')
            self.assertEqual(shown('Ledger Note'), ('60.00', 'AED', True), 'a link path: the account\'s currency')
            self.assertEqual(shown('Bare Note'), ('9.00', None, True), 'options naming nothing: no currency guessed')
            site.docs[('Ledger Note', 'N-Ledger Note')]['paid_from'] = None
            self.assertEqual(shown('Ledger Note'), ('60.00', None, True), 'an empty link: no currency guessed')
            Doc.hidden = {'paid_currency'}
            self.assertEqual(shown('Cash Note'), ('40.00', None, True), 'a currency the person may not read: none')
            Doc.hidden = {'grand_total'}
            self.assertEqual(shown('Petty Note'), (None, None, True), 'a hidden amount: the app blocks')
            Doc.hidden = set()
            site.settings['approval_amounts'] = 'Leave Encashment: -\nGate Pass: -\nTask: total_costing_amount'
            self.assertEqual(shown('Leave Encashment'), (None, None, True),
                             'a stored "-" line is judged at every read: it has amounts, so it is money')
            self.assertEqual(shown('Gate Pass'), (None, None, False), 'no amounts anywhere: no money')
            self.assertEqual(shown('Task')[2], True, "the admin's line takes a type off the default list")
        finally:
            for doctype in new:
                del MODULES[doctype], WORKFLOWS[doctype]

    def test_the_rule_alone(self):
        judge = rules.judged_amount
        self.assertEqual(judge([('total', 'Currency'), ('x', 'Currency')], []), ('total', True))
        self.assertEqual(judge([('total', 'Data')], ['Data']), (None, False))
        self.assertEqual(judge([], ['Currency']), (None, True))
        self.assertEqual(judge([], [], paying=True), (None, True))
        self.assertIsNone(rules.amounts('Gate Pass: -')['Gate Pass'])
        for money in ('Sales Order', 'Journal Entry', 'Payment Entry', 'Salary Slip', 'payroll entry'):
            with self.assertRaises(rules.RuleError, msg=money):
                rules.amounts(f'{money}: -')

    def test_a_material_request_shows_its_lines_summed_exactly_to_the_fields_decimals(self):
        site = Site()
        MODULES['Material Request'], WORKFLOWS['Material Request'] = 'Buying', WORKFLOWS['Payment Entry']
        line = types.SimpleNamespace(fields=[Row(fieldname='amount', fieldtype='Currency', permlevel=1,
                                                 options='Company:company:default_currency')])
        line.get_field = lambda name: next((f for f in line.fields if f.fieldname == name), None)
        fake.get_meta = lambda doctype: line
        try:
            site.docs[('Material Request', 'MR-1')] = Doc(
                doctype='Material Request', name='MR-1', owner='acc@x', modified=T0, docstatus=0,
                workflow_state='Pending', company='C1',
                items=[Doc(doctype='Material Request Item', amount=v) for v in ('0.1', '0.2', None, '1200.456')])
            site.readable.add(('pm@x', 'MR-1'))
            view = api.approval('Material Request', 'MR-1')
            self.assertEqual((view['amount'], view['currency'], view['money']), ('1200.76', 'INR', True),
                             "the exact sum of the lines, in the company's currency")
            Doc.hidden = {'amount'}
            view = api.approval('Material Request', 'MR-1')
            self.assertEqual((view['amount'], view['money']), (None, True), 'lines the person may not read: blocked')
            Doc.hidden = {'items'}
            self.assertEqual(api.approval('Material Request', 'MR-1')['amount'], None, 'nor the table')
            Doc.hidden = set()
            self.assertEqual(rules.lines_total(['0.1', '0.2']), '0.30', 'no floating-point error')
            line.fields[0]['options'] = 'currency'   # a line's own currency field: as its options name it
            items = site.docs[('Material Request', 'MR-1')]['items']
            for row in items:
                row['currency'] = 'USD'
            self.assertEqual(api.approval('Material Request', 'MR-1')['currency'], 'USD')
            items[0]['currency'] = 'EUR'
            view = api.approval('Material Request', 'MR-1')
            self.assertEqual((view['currency'], view['money']), (None, True), 'two currencies: none, not decided')
            for row in items:
                row['currency'] = 'USD'
            Doc.hidden = {'currency'}
            view = api.approval('Material Request', 'MR-1')
            self.assertEqual((view['currency'], view['money']), (None, True), 'a line currency hidden: none')
            Doc.hidden = set()
            items[1]['currency'] = None
            self.assertEqual(api.approval('Material Request', 'MR-1')['currency'], None, 'one empty, others USD: none')
            site.docs[('Material Request', 'MR-1')]['items'] = []
            self.assertEqual(api.approval('Material Request', 'MR-1')['currency'], 'INR', "no lines: the company's")
        finally:
            del MODULES['Material Request'], WORKFLOWS['Material Request']

    def test_a_money_type_is_never_read_as_one_without_money(self):
        site = Site()
        MODULES['Stock Entry'], WORKFLOWS['Stock Entry'] = 'Buying', WORKFLOWS['Payment Entry']
        try:
            site.docs[('Stock Entry', 'STE-1')] = Doc(doctype='Stock Entry', name='STE-1', owner='acc@x', modified=T0,
                                                      docstatus=0, workflow_state='Pending', total_amount='10',
                                                      company='C1')
            site.readable.add(('pm@x', 'STE-1'))
            site.settings['approval_amounts'] = 'Stock Entry: -'   # stored before the check, or written around it
            self.assertEqual(api.approval('Stock Entry', 'STE-1')['money'], True)
            self.assertEqual(len(site.errors), 1, 'the stored line is logged and the defaults apply')
            with unittest.mock.patch.object(approvals, 'amount_table',
                                            return_value=dict(rules.AMOUNTS, **{'Stock Entry': None})):
                view = api.approval('Stock Entry', 'STE-1')
                self.assertEqual((view['amount'], view['money']), ('10.00', True), 'the second guard')
        finally:
            del MODULES['Stock Entry'], WORKFLOWS['Stock Entry']
        for doctype in rules.NOT_MONEY:
            self.assertIsNone(rules.amounts('')[doctype])

    def test_a_journal_entry_shows_its_amount(self):
        site = Site()
        MODULES['Journal Entry'], WORKFLOWS['Journal Entry'] = 'Accounts', WORKFLOWS['Payment Entry']
        try:
            site.docs[('Journal Entry', 'JV-1')] = Doc(doctype='Journal Entry', name='JV-1', owner='acc@x', modified=T0,
                                                       docstatus=0, workflow_state='Pending', total_debit='7000',
                                                       company='C1')
            site.readable.add(('pm@x', 'JV-1'))
            view = api.approval('Journal Entry', 'JV-1')
            self.assertEqual((view['amount'], view['currency'], view['money']), ('7000.00', 'INR', True))
        finally:
            del MODULES['Journal Entry'], WORKFLOWS['Journal Entry']

    def test_a_money_document_whose_amount_the_person_may_not_read_says_so(self):
        Site()
        Doc.hidden = {'grand_total'}
        view = api.approval('Purchase Order', 'PO-1')
        self.assertEqual((view['amount'], view['money']), (None, True), 'the app refuses: the amount is missing')


ITEM_FIELDS = [Row(fieldname='item_code', label='Item', fieldtype='Link'),
               Row(fieldname='qty', label='Quantity', fieldtype='Float'),
               Row(fieldname='rate', label='Rate', fieldtype='Currency', options='currency'),
               Row(fieldname='cost_center', label='Cost Center', fieldtype='Link', print_hide=1),
               Row(fieldname='margin', label='Margin', fieldtype='Currency', options='Company:company:default_currency'),
               Row(fieldname='fee', label='Fee', fieldtype='Currency', options='fee_currency'),
               Row(fieldname='description', label='Description', fieldtype='Text Editor')]
PO_FIELDS = [Row(fieldname='supplier', label='Supplier', fieldtype='Link'),
             Row(fieldname='section_items', fieldtype='Section Break'),
             Row(fieldname='items', label='Items', fieldtype='Table', options='Purchase Order Item'),
             Row(fieldname='grand_total', label='Grand Total', fieldtype='Currency', options='currency'),
             Row(fieldname='base_grand_total', label='Grand Total (Company Currency)', fieldtype='Currency',
                 options='Company:company:default_currency'),
             Row(fieldname='is_subcontracted', label='Subcontracted', fieldtype='Check'),
             Row(fieldname='total_qty', label='Lines', fieldtype='Int'),
             Row(fieldname='remarks', label='Remarks', fieldtype='Small Text'),
             Row(fieldname='internal', label='Internal', fieldtype='Data', hidden=1)]


class WholeDocument(Doc):
    @property
    def meta(self):
        meta = Meta(self.doctype, PO_FIELDS)
        meta.has_field = ({f.fieldname for f in PO_FIELDS} | {'title', 'currency', 'company'}).__contains__
        return meta

    def apply_fieldlevel_read_permissions(self):
        for row in [self] + list(self.get('items') or []):
            for field in Doc.hidden:
                if field in row:
                    row[field] = None


class TheWholeDocument(unittest.TestCase):
    """P238: the approval page's "Show the whole document": header, lines and attachments, as the person may read."""

    def setUp(self):
        self.site = Site()
        fake.get_meta = lambda doctype: types.SimpleNamespace(fields=ITEM_FIELDS)
        self.site.docs[('Purchase Order', 'PO-1')] = WholeDocument(po(
            supplier='Cement Co', is_subcontracted=0, total_qty=2, remarks=None, internal='x', currency='USD',
            base_grand_total=1040000,
            items=[Doc(item_code='CEM', qty=200, rate='62.5', cost_center='Main', margin=5, fee=1,
                       fee_currency='EUR'),
                   Doc(item_code='SAND', qty=1.5, rate=1000, cost_center='Main', margin=None)]))
        self.site.files = [{'name': 'F1', 'file_name': 'quote.pdf', 'file_url': '/private/files/quote.pdf',
                            'file_size': 2048, 'is_private': 1, 'attached_to_name': 'PO-1'}]

    def test_no_zero_total_on_the_page_where_the_approval_shows_no_amount(self):
        columns = ITEM_FIELDS + [Row(fieldname='amount', label='Amount', fieldtype='Currency', options='currency')]
        fake.get_meta = lambda doctype: types.SimpleNamespace(fields=columns)
        doc = self.site.docs[('Purchase Order', 'PO-1')]
        doc.update(grand_total=0, base_grand_total=0)
        for row in doc['items']:
            row['amount'] = 0
        for hidden, value in ((set(), '1500'), ({'amount'}, 0)):   # a value in the lines, or one the person may not read
            Doc.hidden = hidden
            doc['items'][1]['amount'] = value
            view, page = api.approval('Purchase Order', 'PO-1'), api.approval_document('Purchase Order', 'PO-1')
            self.assertEqual((view['amount'], page['amount'], page['money']), (None, None, True), hidden)
            self.assertEqual([f['field'] for f in page['fields'] if f['type'] == 'Currency'], [], 'no "0.00" total')
        Doc.hidden = set()
        doc['items'][1]['amount'] = 0
        page = api.approval_document('Purchase Order', 'PO-1')
        self.assertEqual((page['amount'], [f['value'] for f in page['fields'] if f['field'] == 'grand_total']),
                         ('0.00', ['0.00']), 'a real 0 is shown as 0')

    def test_a_manufacture_or_repack_page_never_shows_erpnexts_empty_total_as_its_amount(self):
        # The owner's agent, 16 December 2026: ERPNext's own "Total Amount 0.00" header is not the amount here.
        class StockEntry(WholeDocument):
            meta = Doc.meta
        MODULES['Stock Entry'], WORKFLOWS['Stock Entry'] = 'Buying', WORKFLOWS['Payment Entry']
        try:
            for purpose, given, amount, total in (('Manufacture', 0, '84000.50', []), ('Repack', 0, '84000.50', []),
                                                  ('Manufacture', '10', '84000.50', ['10.00']),
                                                  ('Material Transfer', 0, '0.00', ['0.00'])):
                self.site.docs[('Stock Entry', 'STE-1')] = StockEntry(
                    doctype='Stock Entry', name='STE-1', owner='acc@x', modified=T0, docstatus=0,
                    workflow_state='Pending', purpose=purpose, total_amount=given, total_incoming_value='84000.5',
                    company='C1')
                self.site.readable.add(('pm@x', 'STE-1'))
                page = api.approval_document('Stock Entry', 'STE-1')
                self.assertEqual((page['amount'], [f['value'] for f in page['fields'] if f['field'] == 'total_amount']),
                                 (amount, total), purpose)
        finally:
            del MODULES['Stock Entry'], WORKFLOWS['Stock Entry']

    def test_a_table_the_person_may_not_read_never_gives_a_zero_on_the_page(self):
        columns = ITEM_FIELDS + [Row(fieldname='amount', label='Amount', fieldtype='Currency', options='currency')]
        fake.get_meta = lambda doctype: types.SimpleNamespace(fields=columns)
        doc = self.site.docs[('Purchase Order', 'PO-1')]
        doc.update(grand_total=0, base_grand_total=0)
        Doc.hidden = {'items'}
        for lines in ([Doc(item_code='CEM', amount='1500')], []):   # with lines or without: the same answer
            doc['items'] = lines
            view, page = api.approval('Purchase Order', 'PO-1'), api.approval_document('Purchase Order', 'PO-1')
            self.assertEqual((view['amount'], page['amount'], page['money']), (None, None, True), len(lines))
            self.assertEqual([f['field'] for f in page['fields'] if f['type'] == 'Currency'], [], 'no "0.00" total')
            with self.assertRaisesRegex(fake.PermissionError, 'cannot be read by you'):
                decide(request_id=f'{RID}-{len(lines)}')
            self.assertEqual(code(), 'amount_missing')
        Doc.hidden = set()

    def test_header_lines_and_attachments_with_exact_numbers(self):
        answer = api.approval_document('Purchase Order', 'PO-1')
        self.assertEqual(answer['fields'], [
            {'field': 'supplier', 'label': 'Supplier', 'type': 'Link', 'value': 'Cement Co'},
            {'field': 'grand_total', 'label': 'Grand Total', 'type': 'Currency', 'value': '12500.50',
             'currency': 'USD'},
            {'field': 'base_grand_total', 'label': 'Grand Total (Company Currency)', 'type': 'Currency',
             'value': '1040000.00', 'currency': 'INR'},
            {'field': 'is_subcontracted', 'label': 'Subcontracted', 'type': 'Check', 'value': False},
            {'field': 'total_qty', 'label': 'Lines', 'type': 'Int', 'value': 2}], 'no hidden, layout or empty field')
        [items] = answer['tables']
        self.assertEqual([c['field'] for c in items['columns']],
                         ['item_code', 'qty', 'rate', 'margin', 'fee', 'description'], 'not what the print leaves out')
        self.assertEqual(items['rows'], [{'item_code': 'CEM', 'qty': '200.00', 'rate': '62.50', 'margin': '5.00',
                                          'fee': '1.00'},
                                         {'item_code': 'SAND', 'qty': '1.50', 'rate': '1000.00'}])
        self.assertEqual(items['currencies'], [{'rate': 'USD', 'margin': 'INR', 'fee': 'EUR'}, {'rate': 'USD'}],
                         "each amount in its own field's currency: the document's, the company's, the line's own")
        self.assertEqual((items['more'], items['truncated']), (False, []))
        self.assertEqual(answer['attachments'], [{'name': 'F1', 'file_name': 'quote.pdf', 'size': 2048,
                                                  'file_url': '/private/files/quote.pdf', 'private': True}])
        self.assertEqual((answer['amount'], answer['currency'], answer['money'], answer['version'], answer['state'],
                          answer['docstatus']), ('12500.50', 'USD', True, V0, 'Pending', 0))

    def test_a_currency_the_person_may_not_read_is_null_never_another(self):
        Doc.hidden = {'currency'}
        answer = api.approval_document('Purchase Order', 'PO-1')
        currencies = {f['field']: f.get('currency') for f in answer['fields']}
        self.assertEqual((currencies['grand_total'], currencies['base_grand_total']), (None, 'INR'))
        self.assertEqual(answer['tables'][0]['currencies'][1], {'rate': None})
        self.assertIsNone(answer['currency'])

    def test_long_texts_are_cut_and_said_so(self):
        doc = self.site.docs[('Purchase Order', 'PO-1')]
        doc['remarks'] = 'r' * (rules.DOCUMENT_TEXT + 1)
        doc['items'][1]['description'] = '<p>' + 'd' * rules.DOCUMENT_TEXT + '</p>'
        answer = api.approval_document('Purchase Order', 'PO-1')
        [remarks] = [f for f in answer['fields'] if f['field'] == 'remarks']
        self.assertEqual((len(remarks['value']), remarks['truncated']), (rules.DOCUMENT_TEXT, True))
        [items] = answer['tables']
        self.assertEqual(len(items['rows'][1]['description']), rules.DOCUMENT_TEXT)
        self.assertEqual(items['truncated'], [{'row': 1, 'field': 'description'}])
        self.assertNotIn('truncated', answer['fields'][0])

    def test_the_answer_stays_under_its_size(self):
        self.site.docs[('Purchase Order', 'PO-1')]['items'] = [
            Doc(item_code=f'X{n}', description='d' * rules.DOCUMENT_TEXT) for n in range(rules.DOCUMENT_ROWS)]
        with unittest.mock.patch.object(rules, 'DOCUMENT_BYTES', 200_000):   # the real bound is 3.5 MB
            answer = api.approval_document('Purchase Order', 'PO-1')
        [items] = answer['tables']
        self.assertTrue(items['more'])
        self.assertLess(len(items['rows']), rules.DOCUMENT_ROWS)
        self.assertEqual(len(items['rows']), len(items['currencies']))
        self.assertLess(len(json.dumps(answer)), 200_000 + 10_000, 'the bound holds, the header and the rest included')

    def test_fields_the_person_may_not_read_are_left_out_in_the_header_and_the_lines(self):
        Doc.hidden = {'grand_total', 'margin'}
        answer = api.approval_document('Purchase Order', 'PO-1')
        self.assertNotIn('grand_total', [f['field'] for f in answer['fields']])
        self.assertEqual([sorted(r) for r in answer['tables'][0]['rows']], [['fee', 'item_code', 'qty', 'rate'], ['item_code', 'qty', 'rate']])
        self.assertEqual((answer['amount'], answer['money']), (None, True))

    def test_only_a_document_the_person_may_open(self):
        fake.session.user = 'stranger@x'
        with self.assertRaises(fake.PermissionError):
            api.approval_document('Purchase Order', 'PO-1')
        self.assertEqual(code(), 'not_allowed')
        with self.assertRaises(fake.ValidationError):
            api.approval_document('Field Worker Assignment', 'X-1')
        self.assertEqual(code(), 'own_screen')

    def test_a_long_table_is_cut_and_says_so(self):
        self.site.docs[('Purchase Order', 'PO-1')]['items'] = [Doc(item_code='X', qty=1)] * (rules.DOCUMENT_ROWS + 1)
        [items] = api.approval_document('Purchase Order', 'PO-1')['tables']
        self.assertEqual((len(items['rows']), items['more']), (rules.DOCUMENT_ROWS, True))


def amend(name='PO-0', version=V0, reason='Wrong supplier chosen', request_id=RID, doctype='Purchase Order'):
    try:
        return api.approval_amend(doctype, name, version=version, reason=reason, request_id=request_id)
    except Exception:
        log = Site.current.log
        for key in [k for k, row in log.items() if row.outcome is None]:
            del log[key]
        raise


class Amending(unittest.TestCase):
    """P238: a mistaken decision is put right from the phone: the cancelled document is amended, never deleted."""

    def setUp(self):
        self.site = Site()
        # Made by cfo@x here, so these tests are about the maker; who else may amend is tested in AmendingWho.
        self.site.docs[('Purchase Order', 'PO-0')] = po(name='PO-0', docstatus=2, workflow_state='Cancelled',
                                                        owner='cfo@x')
        fake.session.user = 'cfo@x'

    def test_a_cancelled_document_is_amended_once_into_a_draft_with_the_reason_kept(self):
        answer = amend(reason='  Wrong   supplier chosen ')
        self.assertEqual(answer, {'code': 'done', 'doctype': 'Purchase Order', 'name': 'PO-0-1', 'amended_from': 'PO-0',
                                  'state': 'Draft', 'version': '2026-12-01 11:00:00.120000', 'request_id': RID})
        new = self.site.docs[('Purchase Order', 'PO-0-1')]
        self.assertEqual((new.docstatus, new.amended_from, new.owner, new.grand_total), (0, 'PO-0', 'cfo@x', 12500.5))
        self.assertEqual(self.site.docs[('Purchase Order', 'PO-0')].docstatus, 2, 'the cancelled one stays')
        self.assertEqual(self.site.notes, [('PO-0-1', 'Comment', 'Amended from PO-0 on the phone: Wrong supplier chosen')])
        [log] = self.site.activity
        self.assertEqual((log['user'], log['reference_name'], log['content']), ('cfo@x', 'PO-0', 'Wrong supplier chosen'))
        self.assertEqual(amend(), dict(answer, repeated=True), 'the resend gets the first answer')
        self.assertEqual(len(self.site.activity), 1)
        fake.local.response = {}
        with self.assertRaises(fake.ValidationError):
            amend(request_id=RID2)
        self.assertEqual(code(), 'already_amended')
        self.assertNotIn('amended', fake.local.response, 'the draft is named only to someone who may read it')
        self.site.readable.add(('cfo@x', 'PO-0-1'))
        fake.local.response = {}
        with self.assertRaises(fake.ValidationError):
            amend(request_id=RID2)
        self.assertEqual((code(), fake.local.response['amended']), ('already_amended', 'PO-0-1'))

    def test_the_draft_keeps_the_lines_links_and_clears_what_the_desk_clears(self):
        self.site.docs[('Purchase Order', 'PO-0')].update(
            amendment_date='2026-12-01', cancel_reason='typo', items=[Row(item_code='CEM', material_request='MR-1',
                                                                          material_request_item='MRI-1')])
        amend()
        new = self.site.docs[('Purchase Order', 'PO-0-1')]
        self.assertEqual(new['items'], [Row(item_code='CEM', material_request='MR-1', material_request_item='MRI-1')])
        self.assertEqual((new.amendment_date, new.cancel_reason, new.workflow_state), ('2026-12-13', None, 'Draft'),
                         "as the Desk: today's amendment date, no cancel reason, the first state")
        self.assertIs(self.site.lookups[0], False, 'no locking read: it would scan and lock the whole table')

    def test_two_amends_at_once_the_second_is_already_amended(self):
        self.site.docs[('Purchase Order', 'PO-0')]['race'] = True
        self.site.docs[('Purchase Order', 'PO-0-1')] = po(name='PO-0-1', amended_from=None)
        real, reads = self.site.get_value, []

        def draft_appears_meanwhile(doctype, name, fields, as_dict=False, for_update=False):
            if isinstance(name, dict) and doctype == 'Purchase Order':
                reads.append(for_update)
                if len(reads) == 2:   # the read after the insert failed: the other amend's draft is there now
                    self.site.docs[('Purchase Order', 'PO-0-1')]['amended_from'] = 'PO-0'
            return real(doctype, name, fields, as_dict, for_update)
        fake.db.get_value = draft_appears_meanwhile
        with self.assertRaises(fake.ValidationError):
            amend()
        self.assertEqual(code(), 'already_amended')
        self.assertEqual(self.site.activity, [])
        self.assertNotIn(True, reads, 'never a locking read of the whole table')

    def test_a_taken_name_without_an_earlier_amendment_is_erpnexts_refusal(self):
        self.site.docs[('Purchase Order', 'PO-0')]['race'] = True
        with self.assertRaises(fake.ValidationError) as caught:
            amend()
        self.assertEqual((code(), str(caught.exception)), ('refused', 'taken'))

    def test_the_amended_draft_is_the_amenders_own_document(self):
        amend()
        self.site.readable.add(('cfo@x', 'PO-0-1'))
        view = api.approval('Purchase Order', 'PO-0-1')
        self.assertEqual((view['own'], view['actions']), (True, []))
        fake.local.response = {}
        with self.assertRaises(fake.PermissionError):
            decide(name='PO-0-1', state='Draft', version=view['version'], action='Send', request_id=RID2)
        self.assertEqual(code(), 'own_document')

    def test_the_same_id_for_another_document_is_refused(self):
        amend()
        self.site.docs[('Purchase Order', 'PO-9')] = po(name='PO-9', docstatus=2, workflow_state='Cancelled')
        self.site.readable.add(('cfo@x', 'PO-9'))
        with self.assertRaises(fake.ValidationError):
            amend(name='PO-9')
        self.assertEqual(code(), 'request_id_mismatch')

    def test_what_is_refused(self):
        cases = ((dict(name='PO-1'), 'not_cancelled'), (dict(reason=' no '), 'reason_needed'),
                 (dict(version=None), 'version_needed'), (dict(request_id=None), 'request_id_needed'),
                 (dict(version='2026-12-01 08:00:00.000000'), 'changed'),
                 (dict(doctype='Payment Entry', name='PE-1'), 'amend_off'), (dict(doctype=None), 'amend_off'))
        for given, expected in cases:
            fake.local.response = {}
            with self.assertRaises(Exception):
                amend(**given)
            self.assertEqual(code(), expected, given)
        self.assertEqual(len(self.site.docs), 5, 'nothing made')

    def test_who_may_amend_follows_the_document_types_permissions(self):
        fake.session.user = 'pm@x'   # may amend, but not create a Purchase Order
        with self.assertRaises(fake.PermissionError):
            amend()
        self.assertEqual(code(), 'not_allowed')
        self.site.amenders.discard('cfo@x')   # may create, but not amend
        fake.session.user, fake.local.response = 'cfo@x', {}
        with self.assertRaises(fake.PermissionError):
            amend()
        self.assertEqual(code(), 'not_allowed')
        fake.session.user, fake.local.response = 'stranger@x', {}
        with self.assertRaises(fake.PermissionError):
            amend()
        self.assertEqual(code(), 'not_allowed', 'nor a document they may not read')

    def test_erpnext_refusing_the_draft_comes_back_with_its_sentence(self):
        self.site.docs[('Purchase Order', 'PO-0')]['fail'] = 'Supplier <b>Cement Co</b> is disabled'
        with self.assertRaises(fake.ValidationError) as caught:
            amend()
        self.assertEqual((code(), str(caught.exception)), ('refused', 'Supplier Cement Co is disabled'))
        self.assertEqual(self.site.activity, [])

    def test_the_admin_chooses_the_types(self):
        self.assertIn('Purchase Order', rules.amend_doctypes(''))
        self.assertNotIn('Payment Entry', rules.amend_doctypes(None), 'payments are amended on the Desk only (owner, 16 December 2026)')
        self.assertEqual(rules.amend_doctypes('none'), ())
        self.assertEqual(rules.amend_doctypes('Purchase Order\nPurchase Order\n'), ('Purchase Order',))
        for payment in rules.AMEND_NOT_YET:
            with self.assertRaises(rules.RuleError):
                rules.amend_doctypes(f'Purchase Order\n{payment}')
        with self.assertRaises(rules.RuleError):
            rules.amend_doctypes('payment entry')
        for payroll in ('Payroll Entry', 'Salary Slip'):   # every paying type of the presence gates
            self.assertIn(payroll, rules.AMEND_NOT_YET)
            with self.assertRaises(rules.RuleError):
                rules.amend_doctypes(payroll)
        self.site.settings['approval_amend_doctypes'] = 'purchase order'
        self.assertEqual(amend(request_id=RID2)['code'], 'done', 'the list is read without regard to capitals')
        self.site.docs.pop(('Purchase Order', 'PO-0-1'))
        self.site.settings['approval_amend_doctypes'] = ''
        answer = amend(doctype='purchase order', request_id='0f8a0b1c-2d3e-4f50-8a6b-7c8d9e0f1a2b')
        self.assertEqual((answer['code'], answer['doctype']), ('done', 'Purchase Order'), "the DocType's own name")
        self.site.docs.pop(('Purchase Order', 'PO-0-1'))
        self.site.settings['approval_amend_doctypes'] = 'Purchase Order\nPayment Entry'
        fake.local.response = {}
        with self.assertRaises(fake.PermissionError):
            amend()
        self.assertEqual((code(), len(self.site.errors)), ('amend_off', 1), 'a stored payment closes amending, logged')
        fake.local.response = {}
        self.site.settings['approval_amend_doctypes'] = 'none'
        with self.assertRaises(fake.PermissionError):
            amend()
        self.assertEqual(code(), 'amend_off')


class AmendingWho(unittest.TestCase):
    """P238, the owner's rule (14 December 2026): the maker; or a colleague in the maker's department and in the
    document's project who may create that type anyway (no project: the department alone); never anyone who approved
    or would approve it. These fail if an approver, an outsider or a colleague outside the project amends."""

    def setUp(self):
        self.site = Site()
        self.site.docs[('Purchase Order', 'PO-0')] = po(name='PO-0', docstatus=2, workflow_state='Cancelled',
                                                        project='PRJ-1')
        people = ('buyer@x', 'mate@x', 'far@x', 'out@x', 'boss@x', 'cfo@x')
        self.site.readable |= {(u, 'PO-0') for u in people}
        self.site.amenders |= set(people)
        self.site.creators |= set(people)
        self.site.roles.update({'mate@x': {'Purchase User'}, 'far@x': {'Purchase User'}, 'out@x': {'Purchase User'},
                                'boss@x': {'Purchase User', 'Accounts Manager'}})
        self.site.departments.update({'buyer@x': 'Purchase', 'mate@x': 'Purchase', 'far@x': 'Purchase',
                                      'out@x': 'Stores', 'boss@x': 'Purchase', 'cfo@x': 'Purchase'})
        self.site.project_users |= {('PRJ-1', u) for u in ('mate@x', 'out@x', 'boss@x', 'cfo@x')}
        link = lambda name: Row(fieldname=name, fieldtype='Link', options='Project')   # noqa: E731
        self.metas = {'Purchase Order': [link('project'), Row(fieldname='items', fieldtype='Table',
                                                               options='Purchase Order Item'),
                                         Row(fieldname='supplier', fieldtype='Link', options='Supplier')],
                      'Purchase Order Item': [link('project')]}
        fake.get_meta = lambda doctype: types.SimpleNamespace(
            fields=self.metas[doctype], has_field=lambda f: any(x.fieldname == f for x in self.metas[doctype]))

    def try_as(self, user, request_id=RID):
        fake.session.user, fake.local.response = user, {}
        try:
            return amend(request_id=request_id)
        except fake.PermissionError:
            return code()

    def test_the_maker_amends(self):
        self.assertEqual(self.try_as('buyer@x')['name'], 'PO-0-1')

    def test_a_colleague_of_the_same_department_and_project_amends_and_becomes_the_maker(self):
        answer = self.try_as('mate@x')
        new = self.site.docs[('Purchase Order', 'PO-0-1')]
        self.assertEqual((answer['code'], new.owner, new.amended_from), ('done', 'mate@x', 'PO-0'))

    def test_outside_the_project_or_the_department_is_refused(self):
        self.assertEqual(self.try_as('far@x'), rules.AMEND_NOT_COLLEAGUE, 'same department, not in the project')
        self.assertEqual(self.try_as('out@x'), rules.AMEND_NOT_COLLEAGUE, 'in the project, another department')
        self.site.departments.pop('buyer@x')
        self.assertEqual(self.try_as('mate@x'), rules.AMEND_NOT_COLLEAGUE, 'a maker without a department')
        self.assertEqual(self.site.activity, [])

    def test_a_project_named_only_in_the_lines_counts_and_without_one_the_department_is_enough(self):
        doc = self.site.docs[('Purchase Order', 'PO-0')]
        doc.pop('project')
        doc['items'] = [Row(item_code='CEM', project='PRJ-1'), Row(item_code='SAND', project='PRJ-2')]
        self.site.project_users.add(('PRJ-2', 'far@x'))
        self.assertEqual(self.try_as('far@x'), rules.AMEND_NOT_COLLEAGUE, 'in one of the two projects only')
        doc['items'] = [Row(item_code='CEM')]
        self.assertEqual(self.try_as('far@x')['code'], 'done', 'no project: the same department')

    def test_whoever_approved_or_would_approve_never_amends(self):
        self.assertEqual(self.try_as('cfo@x'), rules.AMEND_APPROVER, 'a deciding role of the workflow')
        self.assertEqual(self.try_as('boss@x'), rules.AMEND_APPROVER, 'a colleague who holds a deciding role too')
        self.site.comments.append(Row(reference_name='PO-0', comment_type='Workflow', owner='mate@x', creation=T0))
        self.assertEqual(self.try_as('mate@x'), rules.AMEND_APPROVER, 'moved its state once')
        self.site.comments.append(Row(reference_name='PO-0', comment_type='Workflow', owner='buyer@x', creation=T0))
        self.assertEqual(self.try_as('buyer@x')['code'], 'done', "the maker's own sending is no approval")

    def test_frappe_hrs_approver_field_names_an_approver(self):
        self.metas['Purchase Order'].append(Row(fieldname='expense_approver', fieldtype='Link', options='User'))
        self.site.docs[('Purchase Order', 'PO-0')]['expense_approver'] = 'mate@x'
        self.assertEqual(self.try_as('mate@x'), rules.AMEND_APPROVER)

    def test_the_leave_approver_alone_is_an_approver(self):
        self.metas['Purchase Order'].append(Row(fieldname='leave_approver', fieldtype='Link', options='User'))
        self.site.docs[('Purchase Order', 'PO-0')]['leave_approver'] = 'mate@x'
        self.assertEqual(self.try_as('mate@x'), rules.AMEND_APPROVER)

    def test_whoever_approved_an_earlier_version_is_an_approver_of_this_one(self):
        self.metas['Purchase Order'].append(Row(fieldname='expense_approver', fieldtype='Link', options='User'))
        self.site.docs[('Purchase Order', 'PO-00')] = po(name='PO-00', docstatus=2, owner='buyer@x')
        self.site.docs[('Purchase Order', 'PO-0')]['amended_from'] = 'PO-00'
        self.site.comments.append(Row(reference_name='PO-00', comment_type='Workflow', owner='buyer@x', creation=T0))
        self.assertEqual(self.try_as('mate@x')['code'], 'done', "the earlier maker's own sending is no approval")
        self.site.docs.pop(('Purchase Order', 'PO-0-1'))
        self.site.comments.append(Row(reference_name='PO-00', comment_type='Workflow', owner='mate@x', creation=T0))
        self.assertEqual(self.try_as('mate@x', RID2), rules.AMEND_APPROVER, 'moved the earlier version\'s state')
        self.site.comments.pop()
        self.site.docs[('Purchase Order', 'PO-00')]['expense_approver'] = 'mate@x'
        self.assertEqual(self.try_as('mate@x', RID2), rules.AMEND_APPROVER, "named the earlier version's approver")

    def test_an_inactive_colleague_is_no_colleague(self):
        self.site.inactive.add('mate@x')
        self.assertEqual(self.try_as('mate@x'), rules.AMEND_NOT_COLLEAGUE)

    def test_a_project_link_by_another_name_counts(self):
        self.metas['Purchase Order'][0] = Row(fieldname='parent_project', fieldtype='Link', options='Project')
        doc = self.site.docs[('Purchase Order', 'PO-0')]
        doc['parent_project'] = doc.pop('project')
        self.assertEqual(self.try_as('far@x'), rules.AMEND_NOT_COLLEAGUE, 'not in the project, whatever its field')
        self.assertEqual(self.try_as('mate@x')['code'], 'done')

    def test_the_rule_alone(self):
        rule = rules.amend_refusal
        self.assertIsNone(rule('a', 'a', {'a'}, ['Boss'], {'Boss'}, None, None, False), 'the maker always')
        self.assertEqual(rule('b', 'a', set(), ['User'], {'Boss'}, 'D', 'D', True), None)
        self.assertEqual(rule('b', 'a', set(), ['User'], {'Boss'}, 'D', 'E', True), rules.AMEND_NOT_COLLEAGUE)
        self.assertEqual(rule('b', 'a', {'b'}, ['User'], set(), 'D', 'D', True), rules.AMEND_APPROVER)
        self.assertEqual(rules.deciding_roles(WORKFLOWS['Purchase Order'].transitions),
                         {'Projects Manager', 'Accounts Manager'}, 'sending and withdrawing decide nothing')


class TheSettingsPage(unittest.TestCase):
    """P238: what an admin writes is checked against the site on save."""

    def setUp(self):
        self.site = Site()
        fields = {'Leave Application': {'leave_cost': Row(fieldtype='Currency'),
                                        'currency': Row(fieldtype='Link', options='Currency'),
                                        'employee': Row(fieldtype='Link', options='Employee')}}
        fake.get_meta = lambda doctype: types.SimpleNamespace(
            is_submittable=doctype != 'Sales Order', get_field=fields.get(doctype, {}).get)
        self.site.exists = lambda doctype, name: doctype == 'DocType' and name in MODULES
        fake.db.exists = self.site.exists

    def check(self, **values):
        approvals.check_settings(Row(values))

    def test_good_lines_pass_and_the_defaults_are_not_checked(self):
        self.check(approval_amounts='Leave Application: leave_cost, currency',
                   approval_amend_doctypes='Leave Application\nPurchase Order')
        self.check()
        self.check(approval_amounts='Leave Application: -')   # a type without money: only the type is checked

    def test_a_type_with_amounts_anywhere_is_never_marked_as_without_money(self):
        MODULES['Travel Request'] = 'HR'
        self.addCleanup(MODULES.pop, 'Travel Request')
        metas = {'Travel Request': [Row(fieldname='purpose', fieldtype='Data'),
                                    Row(fieldname='itinerary', fieldtype='Table', options='Travel Itinerary')],
                 'Travel Itinerary': [Row(fieldname='fare', fieldtype='Currency')]}
        fake.get_meta = lambda doctype: types.SimpleNamespace(
            fields=metas[doctype], is_submittable=True,
            get_table_fields=lambda: [f for f in metas[doctype] if f.fieldtype == 'Table'])
        with self.assertRaises(fake.ValidationError):
            self.check(approval_amounts='Travel Request: -')   # money only in its lines
        with self.assertRaises(fake.ValidationError):
            self.check(approval_amounts='Material Request: -')   # a built-in money type
        metas['Travel Itinerary'] = [Row(fieldname='from_city', fieldtype='Data')]
        self.check(approval_amounts='Travel Request: -')   # no Currency field anywhere: accepted

    def test_bad_lines_are_refused_with_a_sentence(self):
        for values in (dict(approval_amounts='Leave Application: employee'),
                       dict(approval_amounts='Leave Application: leave_cost, money_kind'),
                       dict(approval_amounts='Leave Application: leave_cost, employee'),
                       dict(approval_amend_doctypes='Purchase Order\nJournal Entry'),
                       dict(approval_amend_doctypes='Payment Order'),
                       dict(approval_amounts='Field Worker Assignment: total'),
                       dict(approval_amounts='No Such Type: total'), dict(approval_amounts='No Such Type: -'),
                       dict(approval_amounts='Sales Order: -'), dict(approval_amounts='Journal Entry: -'),
                       dict(approval_amounts='Payment Entry: -'), dict(approval_amounts='Salary Slip: -'),
                       dict(approval_amounts='Leave Application'),
                       dict(approval_amend_doctypes='Sales Order'),
                       dict(approval_amend_doctypes='Field Worker Assignment')):
            with self.assertRaises(fake.ValidationError, msg=values):
                self.check(**values)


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
