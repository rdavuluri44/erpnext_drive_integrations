"""Other approvals in the phone app (P118): payments, purchases, leave, petty cash, the store and any other ERPNext
or Frappe HR document under a workflow.

The app shows the actions each workflow has (owner, 28 November 2026). ERPNext's own workflow decides who may act,
by role and by the workflow's conditions; these calls stand in front of it so the app can:

* list what waits for the person, with what its screen shows (`listing`), from the same waiting records as the
  numbers of "what waits for me" (`service.waiting`), so the two agree;
* open one item (`read`): its title, who sent it, since when, the amount from the document as it is now (never from
  an alert), the state, the version (`modified`) and the actions this person may take;
* decide it (`decide_once`) on the version the person saw, once per request ID (the request log of P103), with an
  answer the app can tell apart: `done`, `queued`, `decided` (someone else decided first: who, when, the state now),
  `changed`, `busy`, `own_document`, `not_allowed`, `refused` (ERPNext's own sentence).

Nobody approves their own document (owner, 1 December 2026): see `owners_of`. Here it is checked before the
decision; `guard_own_approval` checks the same on every save, so the Desk's buttons, ERPNext's bulk approval and a
direct save of the state field are held to it too.

Only ERPNext's and Frappe HR's document types are decided here (`rules.APPROVAL_APPS`). Our own modules' documents
(attendance, its exceptions, face registrations, team assignments, tasks) have calls and rules of their own and are
refused (`own_screen`), even when an admin attaches a workflow to one of them. The Desk keeps ERPNext's own workflow
buttons.
"""
import frappe
from frappe import _

from erpnext_drive_integrations.custom_hr import request_log
from erpnext_drive_integrations.notifications import rules, service

AMENDED_DEPTH = 20   # earlier versions of an amended document looked at for who made them


def _me():
    user = frappe.session.user
    if not user or user == 'Guest':
        frappe.throw(_('Please sign in again.'), frappe.AuthenticationError)
    return user


def _refuse(message, code, exc=None):
    """A refusal the app tells apart by `code`, without the messages Frappe collected on the way."""
    frappe.clear_messages()
    request_log.refuse(message, code, exc)


def workflow_of(doctype):
    """The document type's active workflow (Frappe's own, cached), or None."""
    from frappe.model.workflow import get_workflow_name
    name = get_workflow_name(doctype)
    return frappe.get_cached_doc('Workflow', name) if name else None


def _decided_here(doctype):
    """Whether the app decides this document type here: one of ERPNext's or Frappe HR's."""
    module = frappe.get_cached_value('DocType', doctype, 'module')
    app = module and frappe.get_cached_value('Module Def', module, 'app_name')
    return app in rules.APPROVAL_APPS


def _why_not(doctype, name, user):
    """Why this person cannot open this approval here, as (sentence, code, error), or None when they can. A document
    that does not exist and one the person may not read answer the same, so nobody learns what exists."""
    if not doctype or not name:
        return _('Choose the document to open.'), 'not_found', None
    if not _decided_here(doctype):
        return _('This is decided in its own screen.'), 'own_screen', None
    if not workflow_of(doctype):
        return _('This document has no approval.'), 'no_workflow', None
    if not frappe.db.exists(doctype, name) or not frappe.has_permission(doctype, 'read', name, user=user):
        return _('You may not open this document.'), 'not_allowed', frappe.PermissionError
    return None


def _open(doctype, name, user):
    problem = _why_not(doctype, name, user)
    if problem:
        _refuse(*problem)
    return frappe.get_doc(doctype, name)


def _lock(doctype, name, user):
    """The document, locked for this decision: a second approver waits here until the first has decided. Under
    MariaDB 11.8 (`innodb_snapshot_isolation`) the waiting one may instead be refused by the database, or its wait
    may run out; it is then answered `busy` (409), and after a refresh it sees who decided."""
    problem = _why_not(doctype, name, user)
    if problem:
        _refuse(*problem)
    try:
        return frappe.get_doc(doctype, name, for_update=True)
    except request_log._busy():
        _busy()


def _busy():
    _refuse(_('Someone else is deciding this right now. Refresh in a moment.'), 'busy', frappe.DuplicateEntryError)


def _state(doc, workflow=None):
    workflow = workflow or workflow_of(doc.doctype)
    field = workflow and workflow.workflow_state_field
    return (doc.get(field) if field else None) or ''


def _employee_user(employee):
    return employee and frappe.db.get_value('Employee', employee, 'user_id')


def owners_of(doc):
    """Everyone a document belongs to, who may therefore never decide it (owner, 1 December 2026): who made it, or
    any earlier version it was amended from; the employee it is for (a leave application, an expense claim; an
    Employee record itself); and the employee it pays (a payment to party type Employee)."""
    people = {doc.get('owner')}
    if doc.doctype == 'Employee':
        people.add(doc.get('user_id'))
    else:
        people.add(_employee_user(doc.get('employee')))
    if doc.get('party_type') == 'Employee':
        people.add(_employee_user(doc.get('party')))
    previous, seen = doc.get('amended_from'), set()
    while previous and previous not in seen and len(seen) < AMENDED_DEPTH:
        seen.add(previous)
        earlier = frappe.db.get_value(doc.doctype, previous, ['owner', 'amended_from'], as_dict=True)
        if not earlier:
            break
        people.add(earlier.get('owner'))
        previous = earlier.get('amended_from')
    return {person for person in people if person}


def _own(doc, user):
    return rules.own_document(user, owners_of(doc))


def _actions(doc, user):
    """The workflow's actions this person may take now, in the workflow's order; none on their own document."""
    if _own(doc, user):
        return []
    from frappe.model.workflow import get_transitions
    try:
        transitions = get_transitions(doc)
    except frappe.ValidationError:
        frappe.clear_messages()
        return []
    actions = []
    for transition in transitions or []:
        action = transition.get('action')
        if action and action not in actions:
            actions.append(action)
    return actions


def _may_read_field(doc, field):
    """Field-level permission (Frappe's perm levels): a field the person may not read is not shown."""
    check = getattr(doc, 'has_permlevel_access_to', None)
    return bool(check and check(field))


def _amount(doc):
    field, currency_field = rules.amount_field(doc.doctype)
    if not field or not doc.meta.has_field(field) or not _may_read_field(doc, field):
        return None, None
    currency = (currency_field and doc.meta.has_field(currency_field) and doc.get(currency_field)) or (
        doc.get('company') and frappe.get_cached_value('Company', doc.company, 'default_currency'))
    return rules.amount_text(doc.get(field), doc.precision(field)), currency or None


def _title(doc):
    try:
        field = doc.meta.get_title_field()
    except Exception:  # noqa: BLE001 - a document type without a title field
        field = None
    if field and field != 'name' and _may_read_field(doc, field) and doc.get(field):
        return str(doc.get(field))
    return str(doc.name)


def _person(user):
    return {'user': user, 'name': frappe.utils.get_fullname(user) if user else None}


def _waiting(doctype, name):
    """Who this thing waits for now: the open records of the notification service."""
    return frappe.get_all(service.RECORD, filters={'kind': rules.DECIDE, 'reference_doctype': doctype,
                                                    'reference_name': name, 'open_key': ['is', 'set']},
                          fields=['user', 'waiting_since'])


def view(doc, user):
    """What the app's screen shows for one approval, as the person may see it now."""
    actions = _actions(doc, user)
    waiting = _waiting(doc.doctype, doc.name)
    mine = [row.get('waiting_since') for row in waiting if row.get('user') == user]
    amount, currency = _amount(doc)
    return {
        'doctype': doc.doctype, 'name': doc.name, 'about': rules.about(doc.doctype), 'title': _title(doc),
        'state': _state(doc), 'version': rules.stamp(doc.modified), 'sent_by': _person(doc.owner),
        'since': rules.stamp(min(mine)) if mine else None, 'amount': amount, 'currency': currency,
        'actions': actions, 'own': _own(doc, user), 'path': rules.desk_path(doc.doctype, doc.name),
        # Who else may decide it: only for a person who may decide it themselves (P118, point 3).
        'others': [_person(row.get('user')) for row in waiting if actions and row.get('user') != user]}


def decided_doctypes():
    """The document types the app decides here: those with an active workflow, of the allowed apps."""
    names = frappe.get_all('Workflow', filters={'is_active': 1}, pluck='document_type')
    return sorted({name for name in names if name and _decided_here(name)})


def listing(after=None):
    """The approvals waiting for the signed-in person (the business apps' documents), oldest first, each as `view`
    gives it, with the mark its phone alert carried; at most 100, then `more` and `next` (the `after` of the next
    page). One item that cannot be shown (a workflow condition that fails, a document gone) is logged and left out;
    the others are still answered."""
    user = _me()
    try:
        start = rules.after_cursor(after)
    except rules.RuleError as error:
        _refuse(str(error), 'after_invalid')
    doctypes = decided_doctypes()
    if not doctypes:
        return {'items': [], 'more': False, 'next': None}
    filters = {'user': user, 'kind': rules.DECIDE, 'open_key': ['is', 'set'], 'reference_doctype': ['in', doctypes]}
    if start:
        filters['waiting_since'] = ['>=', start[0]]
    rows = frappe.get_all(service.RECORD, filters=filters,
                          fields=['name', 'reference_doctype', 'reference_name', 'waiting_since'],
                          order_by='waiting_since asc, name asc', limit=rules.LIST_SCAN + 1)
    if start:
        rows = [row for row in rows if (rules.stamp(row.get('waiting_since')), row.get('name') or '') > start]
    items, more, last = [], len(rows) > rules.LIST_SCAN, None
    for row in rows[:rules.LIST_SCAN]:
        doctype, name = row.get('reference_doctype'), row.get('reference_name')
        if len(items) == rules.APPROVALS_LIMIT:
            more = True
            break
        last = row
        try:
            if _why_not(doctype, name, user):
                frappe.clear_messages()
                continue  # a document the person may no longer open is left out
            item = view(frappe.get_doc(doctype, name), user)
        except Exception:  # noqa: BLE001 - one bad item never breaks the person's list
            frappe.clear_messages()
            frappe.log_error(f'Approval list: {doctype} {name} could not be shown', 'Approvals in the app')
            continue
        item['mark'] = service._mark(user, doctype, name)
        items.append(item)
    return {'items': items, 'more': more,
            'next': rules.cursor(last.get('waiting_since'), last.get('name')) if more and last else None}


def read(doctype, name):
    user = _me()
    return view(_open(doctype, name, user), user)


def _last_decision(doctype, name):
    """Who last moved the document's workflow state, and when: the comment ERPNext's workflow writes on each
    transition (its author is who acted); the last change of the document when there is none."""
    rows = frappe.get_all('Comment', filters={'reference_doctype': doctype, 'reference_name': name,
                                              'comment_type': 'Workflow'},
                          fields=['owner', 'creation'], order_by='creation desc', limit=1)
    if rows:
        return rows[0].get('owner'), rows[0].get('creation')
    values = frappe.db.get_value(doctype, name, ['modified', 'modified_by'], as_dict=True) or {}
    return values.get('modified_by'), values.get('modified')


def _now(doc):
    """What the document is now, for a person whose decision came too late: from the document as it was locked
    for this decision (or read again after ERPNext found it changed)."""
    who, when = _last_decision(doc.doctype, doc.name)
    return {'state': _state(doc), 'version': rules.stamp(doc.modified), 'decided_by': _person(who),
            'decided_at': rules.stamp(when)}


def _too_late(code, doc):
    frappe.clear_messages()
    response = getattr(getattr(frappe, 'local', None), 'response', None)
    if isinstance(response, dict):
        response['now'] = _now(doc)
    sentence = (_('Someone else decided this first. Refresh to see it now.') if code == 'decided'
                else _('This document changed after you opened it. Refresh before deciding.'))
    request_log.refuse(sentence, code, frappe.TimestampMismatchError)


def _target(workflow, state, action):
    """The state this action leads to from `state`, and that state's document status ('0', '1' or '2')."""
    for transition in workflow.get('transitions') or []:
        if transition.get('state') == state and transition.get('action') == action:
            target = transition.get('next_state')
            status = next((row.get('doc_status') for row in workflow.get('states') or []
                           if row.get('state') == target), None)
            return target, str(status) if status is not None else None
    return None, None


def _plain(text):
    try:
        from frappe.utils import strip_html
        return strip_html(str(text)).strip()
    except Exception:  # noqa: BLE001
        return str(text)


def decide(doctype, name, action, version, state=None):
    """Take one of the workflow's actions on the document, as the signed-in person, on the version they saw.
    `decide_once` checks the request ID and carries this out once."""
    # P172: approve only on the key phone, after the day's check-in; nobody away today.
    from erpnext_drive_integrations.custom_hr import presence
    presence.decides(doctype, name)
    presence.guard('approve')
    user = _me()
    action = str(action or '').strip()
    if not action:
        _refuse(_('Choose what to do.'), 'action_missing')
    if version in (None, ''):
        _refuse(_('Open the document again before deciding.'), 'version_needed')
    doc = _lock(doctype, name, user)
    workflow = workflow_of(doctype)
    state_now = _state(doc, workflow)
    late = rules.stale(version, state, rules.stamp(doc.modified), state_now)
    if late:
        _too_late(late, doc)
    if _own(doc, user):
        _refuse(_('You cannot approve your own document.'), 'own_document', frappe.PermissionError)
    if action not in _actions(doc, user):
        _refuse(_('You cannot take this action on this document now.'), 'not_allowed', frappe.PermissionError)
    target, target_status = _target(workflow, state_now, action)
    from frappe.model.workflow import apply_workflow
    try:
        done = apply_workflow(doc.as_dict(), action)
    except frappe.TimestampMismatchError:
        _too_late('changed', frappe.get_doc(doctype, name))
    except request_log._busy():
        _busy()
    except frappe.PermissionError as error:
        _refuse(_plain(error) or _('You cannot take this action on this document now.'), 'not_allowed',
                frappe.PermissionError)
    except frappe.ValidationError as error:
        _refuse(_plain(error) or _('ERPNext refused this action.'), 'refused')
    answer = {'code': 'done', 'doctype': doctype, 'name': name, 'action': action, 'state': _state(done, workflow),
              'version': rules.stamp(done.modified)}
    if (target_status == '1' and done.docstatus == 0) or (target_status == '2' and done.docstatus == 1):
        # A document type that submits or cancels in the background (`queue_in_background`): ERPNext queued it.
        # Its state moves when the job has run; the app refreshes later.
        answer.update(code='queued', state=state_now, next_state=target)
    return answer


def decide_once(doctype, name, action, version, state=None, request_id=None):
    """`decide`, carried out once per request ID. Both the version the person saw and a request ID are required:
    this call is new, so no older app sends it without them. A request ID used before for another document or another
    action is refused (`request_id_mismatch`), never answered with that other decision."""
    if not request_id:
        _refuse(_('Missing request identifier. Open the document again.'), 'request_id_needed')
    answer = request_log.once('approval_decide', request_id, lambda: decide(doctype, name, action, version, state))
    if answer.get('repeated') and (answer.get('doctype'), answer.get('name'), answer.get('action')) != (
            doctype, name, str(action or '').strip()):
        _refuse(_('This request identifier was used for another decision.'), 'request_id_mismatch')
    return answer


def _system_work():
    flags = frappe.flags
    return bool(flags.in_install or flags.in_migrate or flags.in_patch or flags.in_import
                or frappe.session.user in ('Administrator', None))


def guard_own_approval(doc, method=None):
    """Every save of a document under a workflow that can move its state (validate, before submit, before update
    after submit, before cancel), compared with the document before the save: the people it belongs to (`owners_of`)
    may move its state only through a transition marked "Sends for approval" or "Withdraws the request", into a
    cancelled state, or back into the first state (an undo). Every other move is a decision on their own document
    (`own_document`; owner, 1 December 2026): the Desk's workflow buttons, ERPNext's bulk approval, a direct save of
    the state field and this app's call alike. A save that does not move the state (the documents ERPNext and Frappe
    HR submit inside a request) is not touched. Submitting or cancelling beside the workflow is checked where the
    person's request names the document (`entry_points`). Patches, installs, migrations, imports and the
    Administrator are not checked."""
    if _system_work():
        return
    workflow = workflow_of(doc.doctype)
    if not workflow or not workflow.get('workflow_state_field'):
        return
    before = doc.get_doc_before_save() if hasattr(doc, 'get_doc_before_save') else None
    if not before:
        return  # a new document: the workflow gives it its first state
    field = workflow.workflow_state_field
    states, transitions = workflow.get('states') or [], workflow.get('transitions') or []
    first = states[0].get('state') if states else None
    if (not rules.own_person_may(before.get(field), doc.get(field), first, transitions, states)
            and _own(doc, frappe.session.user)):
        _refuse(_('You cannot approve your own document.'), 'own_document', frappe.PermissionError)
