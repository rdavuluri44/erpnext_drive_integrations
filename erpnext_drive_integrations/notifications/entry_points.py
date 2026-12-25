"""A document under a workflow is submitted or cancelled through its workflow (P118, decided on the review).

Checked where a person's own request names the document, never on the saves the system makes inside that request:
ERPNext, Frappe HR and the payment apps submit and cancel documents of their own inside a user's request (a gain or
loss Journal Entry, a payroll accrual, Attendance from a leave or shift request, a payout), and those stay untouched.

The rule (`rules.docstatus_change_refused`), on a document type with an active workflow:

* a submission (document status 0 to 1, also a new document inserted already submitted) is refused when the workflow
  has a submitted state: the workflow's action submits it;
* a cancellation (1 to 2) is refused only when the workflow has a transition into a cancelled state (as Frappe's own
  `can_cancel_document`); without one, a plain Cancel is how the document is cancelled.

The entry points: Frappe's whitelisted calls that submit, cancel or save a document (`override_whitelisted_methods`
in `hooks.py`; each checks the document or every document named, then calls Frappe's own with the same arguments),
and the REST routes, checked in an `auth_hooks` entry, after Frappe has signed the caller in: `/api/resource` and
`/api/v1/resource` (the body read as Frappe reads it, and `run_method`), `/api/v2/document` (with `/method/submit`
and `/method/cancel`; a name may hold "/"), v2's fixed `/api/v2/method/run_doc_method`, and the MCP endpoint
`/api/v2/mcp` (`call_document_method` submit or cancel; `create_document` and `update_document` carrying
`docstatus`). The workflow's own calls (`apply_workflow`, `bulk_workflow_approval`) are not entry points here: they
are the way. Patches, migrations and the Administrator are not checked; a caller who is not signed in is answered
`not_allowed`.

Tools that would submit documents for a person are held to the same rule (owner, 1 December 2026, "all as
recommended"; P118's fifth review):

* **The Bank Reconciliation Tool** and ERPNext's other user-facing calls that make and submit a document
  (`WRAPPED`: a payment request, a raw material request, a stock entry, a subcontracting order, an asset transfer,
  a project budget, a proforma invoice) make it as a **draft** when its document type has an active workflow with a
  submitted state: their own code runs, and only the submit of the outermost document is held back (`hold_submit`);
  a document submitted inside another's submission is left alone, so nothing is half submitted. The answer keeps the
  shape the screen expects, says the document waits for approval, and the Desk shows a link to the draft. A bank
  transaction is matched once its entry is approved.
* **Data Import** cannot submit such documents: "Submit after import" is refused (`check_data_import`, on save and
  at start), and a "Document Status" column of 1 fails its row (`refuse_import_submit`).
"""
import json

import frappe
from frappe import _

from erpnext_drive_integrations.notifications import approvals, rules

REFUSED = 'Submit or cancel this document through its approval.'


def _parse(value):
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return value
    return value


def _docstatus(value):
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def check(doctype, old_docstatus, new_docstatus):
    """Refuse a change of document status that the workflow of this document type must make."""
    if not doctype or approvals._system_work():
        return
    old, new = _docstatus(old_docstatus), _docstatus(new_docstatus)
    if old == new:
        return
    workflow = approvals.workflow_of(doctype)
    if workflow and rules.docstatus_change_refused(old, new, workflow.get('states'), workflow.get('transitions')):
        approvals._refuse(_(REFUSED), 'not_through_workflow', frappe.PermissionError)


def _stored(doctype, name):
    return _docstatus(frappe.db.get_value(doctype, name, 'docstatus')) if doctype and name else 0


def check_doc(doc, new_docstatus=None):
    """A document as a request sends it (a dict or JSON): its new status against the one stored (0 when new)."""
    doc = _parse(doc) or {}
    if not isinstance(doc, dict):
        return
    new = doc.get('docstatus') if new_docstatus is None else new_docstatus
    if new is None:
        return
    check(doc.get('doctype'), _stored(doc.get('doctype'), doc.get('name')), new)


def check_named(doctype, name, new_docstatus):
    check(doctype, _stored(doctype, name), new_docstatus)


# The whitelisted calls. Each takes what Frappe's own takes, checks, then calls Frappe's own.

@frappe.whitelist(methods=['POST', 'PUT'])
def client_insert(doc=None):
    check_doc(doc)
    from frappe import client
    return client.insert(doc)


@frappe.whitelist(methods=['POST', 'PUT'])
def client_insert_many(docs=None):
    for doc in _parse(docs) or []:
        check_doc(doc)
    from frappe import client
    return client.insert_many(docs)


@frappe.whitelist(methods=['POST', 'PUT'])
def client_save(doc):
    check_doc(doc)
    from frappe import client
    return client.save(doc)


@frappe.whitelist(methods=['POST', 'PUT'])
def client_submit(doc):
    check_doc(doc, 1)
    from frappe import client
    return client.submit(doc)


@frappe.whitelist(methods=['POST', 'PUT'])
def client_cancel(doctype, name):
    check_named(doctype, name, 2)
    from frappe import client
    return client.cancel(doctype, name)


@frappe.whitelist(methods=['POST', 'PUT'])
def client_set_value(doctype, name, fieldname, value=None):
    values = _parse(fieldname)
    new = values.get('docstatus') if isinstance(values, dict) else (value if values == 'docstatus' else None)
    if new is not None:
        check_named(doctype, name, new)
    from frappe import client
    return client.set_value(doctype, name, fieldname, value)


@frappe.whitelist(methods=['POST', 'PUT'])
def client_bulk_update(docs):
    for doc in _parse(docs) or []:
        if isinstance(doc, dict) and doc.get('docstatus') is not None:
            check_named(doc.get('doctype'), doc.get('docname') or doc.get('name'), doc.get('docstatus'))
    from frappe import client
    return client.bulk_update(docs)


@frappe.whitelist(methods=['POST', 'PUT'])
def form_savedocs(doc, action):
    # Frappe's own map: "Update" on a draft submits it.
    target = {'Save': 0, 'Submit': 1, 'Update': 1, 'Cancel': 2}.get(action)
    check_doc(doc, target)
    if target == 1:  # P172: a type that submits in the background queues it here, where no hook sees it
        from erpnext_drive_integrations.custom_hr import presence
        parsed = _parse(doc)
        presence.check_queueing(parsed.get('doctype') if isinstance(parsed, dict) else None, 'submit')
    from frappe.desk.form import save
    return save.savedocs(doc, action)


@frappe.whitelist(methods=['POST', 'PUT'])
def form_cancel(doctype=None, name=None, workflow_state_fieldname=None, workflow_state=None):
    check_named(doctype, name, 2)
    from frappe.desk.form import save
    return save.cancel(doctype, name, workflow_state_fieldname, workflow_state)


@frappe.whitelist(methods=['POST', 'PUT'])
def bulk_submit_cancel_or_update(doctype, docnames, action='submit', data=None, task_id=None):
    """Every document named is checked before Frappe runs or queues any of them."""
    target = {'submit': 1, 'cancel': 2}.get(str(action or '').lower())
    names = _parse(docnames) or []
    values = _parse(data) or {}
    if target is None and isinstance(values, dict) and values.get('docstatus') is not None:
        target = values.get('docstatus')
    if target is not None:
        for name in names:
            check_named(doctype, name, target)
    # P172: 20 or more documents are saved in a background job, where no request is checked: a payment document's bulk
    # submit is a pay, any other a submit, and data that sets the workflow's state field a decision, checked here.
    from erpnext_drive_integrations.custom_hr import presence
    presence.check_queueing(doctype, 'submit' if target == 1 or str(action or '').lower() == 'submit' else None,
                            values if isinstance(values, dict) else None)
    from frappe.desk.doctype.bulk_update import bulk_update
    return bulk_update.submit_cancel_or_update_docs(doctype, docnames, action, data, task_id)


# Document methods that make and submit other documents: for a gated type, called with their own submit switch off,
# so what they make stays a draft (no hold inside their loops). (document type, method): (made type, how).
SUBMIT_SWITCHES = {
    ('Production Plan', 'make_material_request'): ('Material Request', 'doc_field', 'submit_material_request'),
    ('Job Card', 'make_stock_entry_for_semi_fg_item'): ('Stock Entry', 'argument', 'auto_submit'),
}
SWITCHED_OFF = 'What it makes was saved as a draft and waits for its approval.'
USE_THE_DESK = ('What this makes needs its approval, so it is not submitted from here. Use the button in the Desk: '
                'there it is saved as a draft for its approval.')


def _on(value):
    """A switch as a request sends it: 1, "1", true, "true", "yes" or "on"."""
    return str(value).strip().lower() in ('1', 'true', 'yes', 'on')


def switch_on(method, doctype, document=None, kwargs=None, name=None):
    """Whether a document method would submit what it makes of a gated type (`SUBMIT_SWITCHES`): its argument from
    the call's keyword arguments, or its field from the document sent whole or, when only named, as stored."""
    switch = SUBMIT_SWITCHES.get((doctype, method))
    if not switch or not gated(switch[0]):
        return False
    made, how, field = switch
    if how == 'argument':
        values = _parse(kwargs)
        return isinstance(values, dict) and _on(values.get(field))
    document = _parse(document)
    if isinstance(document, dict) and field in document:
        return _on(document.get(field))
    name = name or (document.get('name') if isinstance(document, dict) else None)
    return bool(name) and _on(frappe.db.get_value(doctype, name, field))


def _switch_off(method, docs, dt, dn, args):
    """(docs, dt, dn, args) with the submit switch off when the method makes a gated document type."""
    doc = _parse(docs)
    doctype = doc.get('doctype') if isinstance(doc, dict) else dt
    switch = SUBMIT_SWITCHES.get((doctype, method))
    if not switch or not gated(switch[0]):
        return docs, dt, dn, args, False
    made, how, field = switch
    if how == 'argument':
        values = _parse(args) if args else {}
        values = dict(values) if isinstance(values, dict) else {}
        if not _on(values.get(field)):
            return docs, dt, dn, args, False
        values[field] = False
        return docs, dt, dn, json.dumps(values), True
    if not isinstance(doc, dict):
        # Called by name: Frappe would load it; send it whole instead, with the switch off (its `modified` keeps
        # Frappe's check that it is the latest).
        doc = frappe.get_doc(dt, dn).as_dict()
    if not _on(doc.get(field)):
        return docs, dt, dn, args, False
    return json.dumps(dict(doc, **{field: 0}), default=str), None, None, args, True


@frappe.whitelist(allow_guest=True)
def run_doc_method(method, docs=None, dt=None, dn=None, arg=None, args=None):
    """As Frappe's own, which a guest may call: Frappe's inner call still checks the document method's own whitelist
    and guest flag."""
    target = {'submit': 1, 'cancel': 2}.get(str(method or ''))
    if target is not None:
        doc = _parse(docs)
        if isinstance(doc, dict):
            check_named(doc.get('doctype'), doc.get('name'), target)
        else:
            check_named(dt, dn, target)
    _parsed = _parse(docs)
    from erpnext_drive_integrations.custom_hr import presence
    presence.check_queueing(_parsed.get('doctype') if isinstance(_parsed, dict) else dt, method)  # P172
    docs, dt, dn, args, switched = _switch_off(method, docs, dt, dn, args or arg)
    from frappe import handler
    answer = handler.run_doc_method(method, docs=docs, dt=dt, dn=dn, arg=None if switched else arg, args=args)
    if switched:
        frappe.msgprint(_(SWITCHED_OFF), indicator='orange', alert=True)
    return answer


def _check_linked_doctypes(root_doctype):
    """Cancel All without a list: Frappe finds the linked documents in a background job, where no request names them.
    Refused when the root or any document type that links to it has a workflow with a cancel step."""
    if approvals._system_work():
        return
    from frappe.desk.form.linked_with import get_linked_doctypes
    for doctype in [root_doctype, *(get_linked_doctypes(root_doctype) or {})]:
        workflow = approvals.workflow_of(doctype)
        if workflow and rules.docstatus_change_refused(1, 2, workflow.get('states'), workflow.get('transitions')):
            approvals._refuse(_(REFUSED), 'not_through_workflow', frappe.PermissionError)


def _overflows(docs, root_doctype, root_name, ignore_doctypes_on_cancel_all):
    """Whether Frappe would hand this Cancel All to its discovery job: more links than it lists (its own
    `keep_currently_linked` raising `LinkedDocumentsOverflow`)."""
    from frappe.desk.form import linked_with
    from frappe.model.delete_doc import LinkedDocumentsOverflow
    try:
        linked_with.keep_currently_linked(
            linked_with.deduplicated(_parse(docs) or []), 'cancel', root_doctype, root_name,
            _parse(ignore_doctypes_on_cancel_all) or [], limit=linked_with.MAX_LINKED_DOCUMENTS_LISTED)
    except LinkedDocumentsOverflow:
        return True
    return False


@frappe.whitelist()
def cancel_all_linked_docs(docs=None, ignore_doctypes_on_cancel_all=None, root_doctype=None, root_name=None):
    """Every document Frappe would cancel (the linked ones and the root), checked before Frappe cancels any of them
    or queues the job that does."""
    if root_doctype and root_name:
        check_named(root_doctype, root_name, 2)
    if docs is None and root_doctype:
        _check_linked_doctypes(root_doctype)
    elif root_doctype and root_name and _overflows(docs, root_doctype, root_name, ignore_doctypes_on_cancel_all):
        _check_linked_doctypes(root_doctype)
    for doc in _parse(docs) or []:
        if isinstance(doc, dict):
            check_named(doc.get('doctype'), doc.get('name'), 2)
    from frappe.desk.form import linked_with
    # Frappe cancels a submitted root last, with its links: a day cancelled with its request is not one cancelled by hand
    # (P325, custom_hr/guards.py). Any other root it skips without a word.
    submitted = root_doctype and root_name and frappe.db.get_value(root_doctype, root_name, 'docstatus') == 1
    frappe.flags.cancel_all_root = (root_doctype, root_name) if submitted else None
    try:
        return linked_with.cancel_all_linked_docs(docs=docs, ignore_doctypes_on_cancel_all=ignore_doctypes_on_cancel_all,
                                                  root_doctype=root_doctype, root_name=root_name)
    finally:
        frappe.flags.cancel_all_root = None


# Calls that make a document and submit it for the person: the Bank Reconciliation Tool, and ERPNext's and Frappe
# HR's other user-facing ones (owner, 1 December 2026; P118's fifth review). For a document type with an active
# workflow that has a submitted state, the document is made by their own code as a draft; only its submit is held
# back. The bulk bank calls run once per bank transaction, so one held entry does not stop the others.
WAITS = 'The entry was made as a draft and waits for its approval. Match the bank transaction once it is approved.'
WAITS_DOC = 'It was made as a draft and waits for its approval.'
NEW_SUBMITTED = 'This document would be made already submitted; it must go through its approval. Save it as a draft.'


class HeldForApproval(Exception):
    """Raised in `before_submit` while a wrapped call runs, for the document its workflow must submit. Nothing of the
    submission is written; the draft the call inserted stays."""


def _saving():
    return list(getattr(frappe.flags, 'currently_saving', None) or [])


def hold_submit(doc, method=None):
    """`before_submit`, on every document: while a wrapped call runs for the person, the outermost document whose type
    has an active workflow with a submitted state is not submitted: it stays a draft for its approval. A document
    submitted inside another one's submission (a gain or loss entry inside a payment) is left alone, so nothing is
    half submitted. A document that would be inserted already submitted is refused."""
    held = getattr(frappe.flags, 'approval_held_entries', None)
    if held is None:
        return
    workflow = approvals.workflow_of(doc.doctype)
    if not workflow or not rules.docstatus_change_refused(0, 1, workflow.get('states'), workflow.get('transitions')):
        return
    base = getattr(frappe.flags, 'approval_hold_base', None) or []
    me = (doc.doctype, doc.name)
    if any(entry != me and entry not in base for entry in _saving()):
        return  # inside another document's submission
    if not doc.name or not frappe.db.exists(doc.doctype, doc.name):
        approvals._refuse(_(NEW_SUBMITTED), 'not_through_workflow', frappe.PermissionError)
    held.append({'doctype': doc.doctype, 'name': doc.name})
    raise HeldForApproval(doc.name)


def _tell(entry, sentence):
    """The Desk shows it at once, with a link to the draft."""
    from frappe.utils import get_link_to_form
    frappe.msgprint(_(sentence) + ' ' + get_link_to_form(entry['doctype'], entry['name']), indicator='orange',
                    alert=True)


def _held_answer(entry, shape, bank_transaction=None, key=None):
    """The answer the caller's screen expects, for an entry held as a draft."""
    if shape == 'bank':
        _tell(entry, WAITS)
        transaction = frappe.get_doc('Bank Transaction', bank_transaction).as_dict() if bank_transaction else {}
        if key is None:   # the calls that answer the bank transaction itself
            return dict(transaction, waits_for_approval=True, entry=entry)
        return {'transaction': transaction, key: frappe.get_doc(entry['doctype'], entry['name']).as_dict(),
                'waits_for_approval': True, 'entry': entry}
    _tell(entry, WAITS_DOC)
    if shape == 'split_batch':
        return _split_batch_answer(entry)
    draft = frappe.get_doc(entry['doctype'], entry['name'])
    if shape == 'name':
        return draft.name
    if shape == 'none':
        return None
    return dict(draft.as_dict(), waits_for_approval=True, entry=entry)


def held_call(call, shape='doc', bank_transaction=None, key=None):
    """Run one wrapped call; when its document is held for approval, answer as the screen expects."""
    saving, held_before, base_before = _saving(), getattr(frappe.flags, 'approval_held_entries', None), getattr(
        frappe.flags, 'approval_hold_base', None)
    frappe.flags.approval_held_entries, frappe.flags.approval_hold_base = [], saving
    try:
        return call()
    except HeldForApproval:
        entries = list(frappe.flags.approval_held_entries or [])
        return _held_answer(entries[0], shape, bank_transaction, key) if entries else None
    finally:
        frappe.flags.approval_held_entries, frappe.flags.approval_hold_base = held_before, base_before
        if hasattr(frappe.flags, 'currently_saving'):
            frappe.flags.currently_saving = saving   # the held save never reached its end


BANK = 'erpnext.accounts.doctype.bank_reconciliation_tool.bank_reconciliation_tool.'
BANK_TOOL = BANK.rstrip('.')
POST = ['POST', 'PUT']
ANY = None          # ERPNext's own `@frappe.whitelist()`: every method, GET included
# (Frappe's dotted path, our name, how the answer looks, the bank transaction argument, the list argument of a bulk
# call, the key of the entry in the answer, the HTTP methods ERPNext's own allows)
WRAPPED = [
    (BANK + 'create_journal_entry_bts', 'bank_journal_entry', 'bank', 'bank_transaction_name', None, None, POST),
    (BANK + 'create_payment_entry_bts', 'bank_payment_entry', 'bank', 'bank_transaction_name', None, None, POST),
    (BANK + 'create_internal_transfer', 'bank_internal_transfer', 'bank', 'bank_transaction_name', None,
     'payment_entry', POST),
    (BANK + 'create_bulk_internal_transfer', 'bank_bulk_internal_transfer', 'bank', None, 'bank_transaction_names',
     'payment_entry', POST),
    (BANK + 'create_bank_entry_and_reconcile', 'bank_entry_and_reconcile', 'bank', 'bank_transaction_name', None,
     'journal_entry', POST),
    (BANK + 'create_bulk_bank_entry_and_reconcile', 'bank_bulk_entry_and_reconcile', 'bank', None,
     'bank_transactions', 'journal_entry', POST),
    (BANK + 'create_payment_entry_and_reconcile', 'bank_payment_entry_and_reconcile', 'bank', 'bank_transaction_name',
     None, 'payment_entry', POST),
    (BANK + 'create_bulk_payment_entry_and_reconcile', 'bank_bulk_payment_entry_and_reconcile', 'bank', None,
     'bank_transaction_names', 'payment_entry', POST),
    ('erpnext.accounts.doctype.payment_request.payment_request.make_payment_request', 'payment_request', 'doc',
     None, None, None, POST),
    ('erpnext.selling.doctype.sales_order.sales_order.make_raw_material_request', 'raw_material_request', 'doc',
     None, None, None, ANY),
    ('erpnext.stock.doctype.stock_entry.stock_entry_utils.make_stock_entry', 'stock_entry', 'doc', None, None, None,
     ANY),
    ('erpnext.buying.doctype.purchase_order.purchase_order.make_subcontracting_order', 'subcontracting_order',
     'subcontracting', None, None, None, ANY),
    ('erpnext.assets.doctype.asset.asset.transfer_asset', 'asset_transfer', 'none', None, None, None, POST),
    ('erpnext.projects.doctype.project.costing.project_budgets.create_project_budget', 'project_budget', 'name',
     None, None, None, POST),
    ('erpnext.selling.doctype.proforma_invoice.proforma_invoice.make_proforma_invoice', 'proforma_invoice', 'name',
     None, None, None, ANY),
    ('erpnext.stock.doctype.batch.batch.split_batch', 'split_batch', 'split_batch', None, None, None, POST),
]


def gated(doctype):
    """Whether a document type's workflow submits it: an active workflow with a submitted state."""
    workflow = approvals.workflow_of(doctype)
    return bool(workflow and rules.docstatus_change_refused(0, 1, workflow.get('states'), workflow.get('transitions')))


def _arguments(function, args, kwargs):
    """The call's arguments by name, also when they came by position (Frappe's mapper calls `method(source_name)`
    and `method(*args)`)."""
    import inspect
    try:
        bound = inspect.signature(function).bind_partial(*args).arguments if args else {}
    except TypeError:
        frappe.throw(_('These arguments do not fit {0}.').format(getattr(function, '__name__', function)))
    return dict(kwargs, **bound)


def _subcontracting(call, values):
    """ERPNext's `make_subcontracting_order` catches any error around its own submit and writes "Submit Action
    Failed" on the order. So for a gated Subcontracting Order it is not held: it is called with `submit` off (saved
    instead), which leaves a clean draft, and the person is told it waits for approval."""
    if not (values.get('submit') and gated('Subcontracting Order')):
        return call(values)
    order = call(dict(values, submit=False, save=True))
    if order is not None and getattr(order, 'name', None):
        _tell({'doctype': order.doctype, 'name': order.name}, WAITS_DOC)
    return order


def _split_batch_answer(entry):
    """`split_batch` answers the new batch's name, saved before its Repack Stock Entry: read from the held entry."""
    stock_entry = frappe.get_doc(entry['doctype'], entry['name'])
    rows = [row for row in stock_entry.get('items') or [] if row.get('t_warehouse')]
    bundle = rows[0].get('serial_and_batch_bundle') if rows else None
    return (rows[0].get('batch_no') if rows else None) or (
        bundle and frappe.db.get_value('Serial and Batch Entry', {'parent': bundle}, 'batch_no'))


def _wrapper(path, shape, bank_arg, bulk_arg, key):
    def call(*args, **kwargs):
        function = frappe.get_attr(path)
        values = _arguments(function, args, kwargs)

        def original(given):
            return frappe.call(function, **given)
        if shape == 'subcontracting':
            return _subcontracting(original, values)
        if bulk_arg:
            out = []
            for name in _parse(values.get(bulk_arg)) or []:
                answer = held_call(lambda name=name: original(dict(values, **{bulk_arg: [name]})), shape, name, key)
                out.extend(answer if isinstance(answer, list) else [answer])
            return out
        return held_call(lambda: original(values), shape, values.get(bank_arg) if bank_arg else None, key)
    return call


for _path, _name, _shape, _bank_arg, _bulk_arg, _key, _methods in WRAPPED:
    _function = _wrapper(_path, _shape, _bank_arg, _bulk_arg, _key)
    _function.__name__ = _name
    _function.__doc__ = f'{_path}, with the submit held back for a document under a workflow (P118).'
    globals()[_name] = (frappe.whitelist(methods=_methods) if _methods else frappe.whitelist())(_function)


def refuse_import_submit(doc, method=None):
    """`before_submit`, during a Data Import: a document of a type whose workflow submits it is not submitted by the
    import, also not through a "Document Status" column (owner, 1 December 2026). The row fails with this sentence."""
    flags = frappe.flags
    if not flags.in_import or flags.in_migrate or flags.in_install or flags.in_patch:
        return
    workflow = approvals.workflow_of(doc.doctype)
    if workflow and rules.docstatus_change_refused(0, 1, workflow.get('states'), workflow.get('transitions')):
        approvals._refuse(_(IMPORT_SUBMIT_REFUSED).format(_(doc.doctype)), 'not_through_workflow',
                          frappe.PermissionError)


IMPORT_SUBMIT_REFUSED = ('{0} is submitted through its approval: the import cannot submit it. Import it as a draft '
                         '(Document Status 0, and "Submit after import" unticked).')


# Data Import (Frappe): "Submit after import" is off for a document type its workflow submits.
DATA_IMPORT_REFUSED = ('"Submit after import" is off for {0}: its documents are submitted through their approval. '
                       'Untick it; the imported documents stay drafts.')


def check_data_import(doc, method=None):
    """Data Import, on save: refuse "Submit after import" for a document type with an active workflow that has a
    submitted state (owner, 1 December 2026)."""
    if not doc.get('submit_after_import') or not doc.get('reference_doctype'):
        return
    workflow = approvals.workflow_of(doc.reference_doctype)
    if workflow and rules.docstatus_change_refused(0, 1, workflow.get('states'), workflow.get('transitions')):
        approvals._refuse(_(DATA_IMPORT_REFUSED).format(_(doc.reference_doctype)), 'not_through_workflow',
                          frappe.PermissionError)


@frappe.whitelist(methods=['POST'])
def data_import_start(data_import):
    """Frappe's "Start Import", checked again for an import saved before this rule."""
    doc = frappe.get_doc('Data Import', data_import)
    check_data_import(doc)
    from erpnext_drive_integrations.custom_hr import presence
    presence.check_import(doc)  # P172: the import runs in a job; checked here, in the request that starts it
    from frappe.core.doctype.data_import import data_import as module
    return module.form_start_import(data_import)


def _json_body():
    request = getattr(frappe, 'request', None)
    try:
        body = request.get_json(silent=True) if request is not None else None
    except Exception:  # noqa: BLE001
        body = None
    return body if body is not None else dict(frappe.form_dict or {})


def _v1_body():
    """v1's body as Frappe reads it (`frappe.api.v1.get_request_form_data`: the JSON body or the `data` field, also
    for other content types), with the query's fields beside it (`run_method`)."""
    values = dict(frappe.form_dict or {})
    try:
        from frappe.api.v1 import get_request_form_data
        data = get_request_form_data()
    except Exception:  # noqa: BLE001 - not a v1 request body
        data = _parse(values.get('data'))
    if isinstance(data, dict):
        values.update(data)
    return values


def _doc_method_intent(method, docs=None, dt=None, dn=None):
    """`run_doc_method` with `submit` or `cancel`: the document named, or sent whole (v1's `docs`, v2's `document`).
    A document sent whole with no name, or one not in the database, is a new one (status 0)."""
    target = {'submit': 1, 'cancel': 2}.get(str(method or ''))
    if target is None:
        return []
    doc = _parse(docs)
    if isinstance(doc, dict):
        name = doc.get('name')
        if not name or not frappe.db.exists(doc.get('doctype'), name):
            return [(doc.get('doctype'), None, target)]
        return [(doc.get('doctype'), name, target)]
    return [(dt, dn, target)]


MCP_DOCUMENT_TOOLS = ('call_document_method', 'create_document', 'update_document')


def _mcp_intents(body):
    """Frappe's MCP endpoint: JSON-RPC `tools/call` of `call_document_method` (submit, cancel), and of
    `create_document` / `update_document` carrying `docstatus`. A batch is a list."""
    intents = []
    for message in body if isinstance(body, list) else [body]:
        if not isinstance(message, dict) or message.get('method') != 'tools/call':
            continue
        params = message.get('params') or {}
        tool, arguments = params.get('name'), params.get('arguments') or {}
        if tool not in MCP_DOCUMENT_TOOLS or not isinstance(arguments, dict):
            continue
        doctype, name = arguments.get('doctype'), arguments.get('name') or arguments.get('docname')
        if tool == 'call_document_method':
            intents += _doc_method_intent(arguments.get('method'), dt=doctype, dn=name)
            continue
        fields = _parse(arguments.get('data') or arguments.get('doc') or arguments.get('values')) or arguments
        if isinstance(fields, dict) and fields.get('docstatus') is not None:
            intents.append((doctype, name if tool == 'update_document' else None, fields.get('docstatus')))
    return intents


def rest_intents(method, path):
    """What a REST call would do to a document's status: (document type, name or None for a new one, new status)."""
    path = str(path or '').split('?', 1)[0].rstrip('/')
    if str(method or '').upper() == 'POST' and path == '/api/v2/method/run_doc_method':
        body = _json_body()
        return _doc_method_intent(body.get('method'), body.get('document'))
    if str(method or '').upper() == 'POST' and path == '/api/v2/mcp':
        return _mcp_intents(_json_body())
    target = rules.rest_target(method, path)
    if not target:
        return []
    doctype, name, kind, version = target
    if kind in ('submit', 'cancel'):
        return [(doctype, name, 1 if kind == 'submit' else 2)]
    body = _v1_body() if version == 'v1' else _json_body()
    if not isinstance(body, dict):
        return []
    if kind in ('read', 'update') and version == 'v1' and body.get('run_method') in ('submit', 'cancel'):
        return [(doctype, name, 1 if body.get('run_method') == 'submit' else 2)]
    if kind in ('insert', 'update') and body.get('docstatus') is not None:
        return [(doctype, name, body.get('docstatus'))]
    return []


def _v2_switched_method(method, path):
    """A REST call of a document method that would submit what it makes of a gated type (`SUBMIT_SWITCHES` with the
    switch on), on the routes that call Frappe's own document-method runners, which no override reaches: v2's fixed
    `/api/v2/method/run_doc_method` (method, document, kwargs), v2's `/document/<doctype>/<name>/method/<method>`
    (its arguments are the body), v1's `/resource/<doctype>/<name>` with `run_method` (its arguments are the body),
    and the MCP tool `call_document_method` (doctype, name, method, args)."""
    path = str(path or '').split('?', 1)[0].rstrip('/')
    upper = str(method or '').upper()
    if upper == 'POST' and path == '/api/v2/method/run_doc_method':
        body = _json_body()
        if not isinstance(body, dict):
            return False
        document = _parse(body.get('document'))
        doctype = document.get('doctype') if isinstance(document, dict) else None
        return switch_on(body.get('method'), doctype, document, body.get('kwargs'))
    if upper == 'POST' and path == '/api/v2/mcp':
        body = _json_body()
        for message in body if isinstance(body, list) else [body]:
            if not isinstance(message, dict) or message.get('method') != 'tools/call':
                continue
            params = message.get('params') or {}
            arguments = params.get('arguments') or {}
            if params.get('name') == 'call_document_method' and isinstance(arguments, dict) and switch_on(
                    arguments.get('method'), arguments.get('doctype'), None, arguments.get('args'),
                    name=arguments.get('name') or arguments.get('docname')):
                return True
        return False
    target = rules.rest_doc_method(upper, path)
    if target:
        doctype, name, doc_method = target
        body = _json_body()
        return switch_on(doc_method, doctype, None, body if isinstance(body, dict) else {}, name=name)
    target = rules.rest_target(upper, path)
    if target and target[3] == 'v1' and target[2] in ('read', 'update'):
        body = _v1_body()
        run_method = body.get('run_method')
        if run_method and run_method not in ('submit', 'cancel'):
            return switch_on(run_method, target[0], None, body, name=target[1])
    return False


def _rest_methods(method, path):
    """The document methods a REST call runs, as (document type, method): v2's `/document/<doctype>/<name>/method/<m>`,
    v2's fixed `run_doc_method`, v1's `run_method`, and the MCP tool `call_document_method` (P172: the paying ones are
    checked)."""
    path = str(path or '').split('?', 1)[0].rstrip('/')
    upper = str(method or '').upper()
    found = []
    if upper == 'POST' and path == '/api/v2/method/run_doc_method':
        body = _json_body()
        if isinstance(body, dict):
            document = _parse(body.get('document'))
            found.append((document.get('doctype') if isinstance(document, dict) else None, body.get('method')))
        return found
    if upper == 'POST' and path == '/api/v2/mcp':
        body = _json_body()
        for message in body if isinstance(body, list) else [body]:
            if isinstance(message, dict) and message.get('method') == 'tools/call':
                params = message.get('params') or {}
                arguments = params.get('arguments') or {}
                if params.get('name') == 'call_document_method' and isinstance(arguments, dict):
                    found.append((arguments.get('doctype'), arguments.get('method')))
        return found
    target = rules.rest_doc_method(upper, path)
    if target:
        return [(target[0], target[2])]
    target = rules.rest_target(upper, path)
    if target and target[3] == 'v1' and target[2] in ('read', 'update'):
        run_method = _v1_body().get('run_method')
        if run_method:
            found.append((target[0], run_method))
    return found


def check_rest():
    """An `auth_hooks` entry, so it runs after Frappe has signed the caller in by token, API key or cookie: the REST
    routes and v2's fixed `run_doc_method` and MCP routes that insert, save, submit or cancel a document. A caller who
    is not signed in learns nothing about the document (`not_allowed`); the Administrator is not checked."""
    request = getattr(frappe, 'request', None)
    if request is None:
        return
    intents = rest_intents(request.method, request.path)
    switched = _v2_switched_method(request.method, request.path)
    methods = _rest_methods(request.method, request.path)
    if not intents and not switched and not methods:
        return
    if frappe.session.user in (None, '', 'Guest'):
        approvals._refuse(_('Please sign in again.'), 'not_allowed', frappe.PermissionError)
    if switched and not approvals._system_work():
        # v2's fixed route calls Frappe's own run_doc_method, which no override reaches, and a body rewritten here
        # may not be what it reads: refused, with the way that works.
        approvals._refuse(_(USE_THE_DESK), 'not_through_workflow', frappe.PermissionError)
    # P172: the paying document methods through REST are checked by presence.check_request, which loads always.
    for doctype, name, new in intents:
        if name:
            check_named(doctype, name, new)
        else:
            check(doctype, 0, new)


# Frappe's own bell (P325). It marks a notification read with a plain database write, so no document event runs; these
# two calls are Frappe's only way to do it. In 16.60.2 the bell calls only "all"; from 16.63.1 also the single one.

def _bell_read(name=None):
    if frappe.flags.read_only:  # a site in read-only mode: Frappe's own marks nothing either
        return
    frappe.db.savepoint('bell_read')
    try:
        from erpnext_drive_integrations.notifications import service
        service.read_with_bell(frappe.session.user, name)
        service._home_changed([frappe.session.user])  # the phone app's home counts the unread notices
    except Exception:  # never undoes Frappe's own mark; the notice only stays unread in the Inbox
        frappe.db.rollback(save_point='bell_read')
        frappe.log_error(title='Notices not marked read with the bell')


@frappe.whitelist()
def bell_mark_as_read(docname=None):
    from frappe.desk.doctype.notification_log import notification_log
    notification_log.mark_as_read(docname)
    if docname:
        _bell_read(docname)


@frappe.whitelist()
def bell_mark_all_as_read():
    from frappe.desk.doctype.notification_log import notification_log
    notification_log.mark_all_as_read()
    _bell_read()
