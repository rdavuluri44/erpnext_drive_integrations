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
  `changed`, `busy`, `own_document`, `not_allowed`, `refused` (ERPNext's own sentence);
* show the whole document with its lines and attachments (`document`), and amend a cancelled one (`amend_once`) so
  a mistaken decision is put right from the phone (P238).

The amount of every money document type is sent (P238): the defaults in `rules.AMOUNTS`, extended by the admin in
Notification Service Settings (`approval_amounts`, checked on save by `check_settings`).

Nobody approves their own document (owner, 1 December 2026): see `owners_of`. Here it is checked before the
decision; `guard_own_approval` checks the same on every save, so the Desk's buttons, ERPNext's bulk approval and a
direct save of the state field are held to it too.

Only ERPNext's and Frappe HR's document types are decided here (`rules.APPROVAL_APPS`). Our own modules' documents
(attendance, its exceptions, face registrations, team assignments, tasks) have calls and rules of their own and are
refused (`own_screen`), even when an admin attaches a workflow to one of them. The Desk keeps ERPNext's own workflow
buttons.
"""
import json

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


def raised_for_someone(doc, user):
    """Q11 (owner's answer on #383, 15 December 2026): the HR person who asked for a leave on someone's behalf (who made
    it, `owner`) never decides it. Its own plain code (`raised_by_you`) before `own_document`, which also covers it."""
    return (doc.doctype == 'Leave Application' and bool(user) and doc.get('owner') == user
            and _employee_user(doc.get('employee')) != user)


def _actions(doc, user, read=None):
    """The workflow's actions this person may take now, in the workflow's order; none on their own document. An action towards
    the approval is left out when they are not shown every amount they would sign for (`_unsigned`); a reject stays. `read`: `_amount`'s answer,
    when the caller has it."""
    if _own(doc, user):
        return []
    moves = {}
    for transition in _my_transitions(doc):
        if transition.get('action'):
            moves.setdefault(transition.get('action'), []).append(transition)
    forward = [action for action in moves if _forward(doc, moves[action])]
    problem = _unsigned(doc, read) if forward else None
    if problem and problem[1]:
        _tell_unread(doc.doctype)
    return [action for action in moves if not (problem and action in forward)]


def _forward(doc, moves):
    workflow = workflow_of(doc.doctype)
    return bool(workflow) and rules.moves_forward(moves, workflow.get('transitions'), workflow.get('states'))


def _unsigned(doc, read=None):
    """Why this person cannot sign for the amounts of this document, as (sentence, whether their rights are the reason), or None
    when they are shown every one: the document's own amount with its currency, and each of `rules.amounts_shown`."""
    amount, currency, money = read or _amount(doc)
    shown = rules.amounts_shown(doc.doctype, doc.get) if doc.doctype in rules.BOTH_AMOUNTS else ()
    hidden = any(doc.meta.get_field(name) and not _may_read_field(doc, name) for name in shown)
    if not hidden and (not money or (amount is not None and currency is not None)):
        return None
    if not hidden and amount is None and _read_amount(doc)[0] is not None:   # a 0 on lines that carry value
        return (_('The amount reads 0 while its lines carry value or cannot be read by you, so it cannot be approved here.'),
                any(value is rules.UNREAD for value in _line_values(doc)))
    return _('You cannot see every amount here, so you cannot approve this. The administrators were told.'), True


def _tell_unread(doctype):
    """The administrators hear of it once a day for each type. A job of its own: reading and a refusal keep nothing they write."""
    try:
        key = f'approval_unread:{doctype}'
        if not frappe.cache.get_value(key):
            frappe.enqueue(__name__ + '.alert_unread', queue='short', enqueue_after_commit=False, doctype=doctype)
            frappe.cache.set_value(key, 1, expires_in_sec=86400)
    except Exception:  # noqa: BLE001 - the alert never changes what the person gets
        pass


def alert_unread(doctype):
    from erpnext_drive_integrations.custom_hr import app_settings
    app_settings.alert('approval-amounts-unread-' + ''.join(c if c.isascii() and c.isalnum() else '-' for c in doctype.lower())[:50],
                       f'An approver cannot see every amount of {doctype}'[:140],
                       'They can only reject. Let their role read every amount of this document type, or name another approver.')


def refuse_unsigned(doc):
    """At a computer: a move towards the approval by a person who is not shown every amount is not sent to their phone, which would
    refuse it too. It only chooses the sentence: without it the computer refuses as before."""
    problem = None
    try:
        before, workflow = doc.get_doc_before_save(), workflow_of(doc.doctype)
        if before and workflow and _decided_here(doc.doctype):
            old, new = _state(before, workflow), _state(doc, workflow)
            if _forward(doc, [t for t in workflow.get('transitions') or [] if (t.get('state'), t.get('next_state')) == (old, new)]):
                problem = _unsigned(before)
    except Exception:  # noqa: BLE001
        return
    if problem:
        if problem[1]:
            _tell_unread(doc.doctype)
        _refuse(problem[0], 'amount_missing', frappe.PermissionError)


def _my_transitions(doc):
    """The workflow's transitions this person may take now, as Frappe gives them (by role and condition)."""
    from frappe.model.workflow import get_transitions
    try:
        return list(get_transitions(doc) or [])
    except frappe.ValidationError:
        frappe.clear_messages()
        return []


def _may_read_field(doc, field):
    """Field-level permission (Frappe's perm levels): a field the person may not read is not shown."""
    check = getattr(doc, 'has_permlevel_access_to', None)
    return bool(check and check(field))


def _setting(field):
    """One of the admin's settings in Notification Service Settings, or None before the migrate made it."""
    try:
        return frappe.get_cached_doc(service.SETTINGS).get(field)
    except Exception:  # noqa: BLE001 - the record type may not exist before the migrate
        return None


def amount_table():
    """The amount field of every money document type (P238): the defaults with the admin's lines. A stored line that
    cannot be read is logged and the defaults apply: a setting never stops the approvals."""
    try:
        return rules.with_fixed(rules.amounts(_setting('approval_amounts')))
    except rules.RuleError as error:
        frappe.log_error(f'Approval amounts ignored: {error}', 'Notification Service Settings')
        return rules.amounts()


def amend_doctypes():
    """The document types amended from the phone. A stored list that cannot be used (it names a payment type; payments
    are amended on the Desk only, owner, 16 December 2026) is logged and nothing is amended: this one fails closed."""
    try:
        return rules.amend_doctypes(_setting('approval_amend_doctypes'))
    except rules.RuleError as error:
        frappe.log_error(f'Amend list ignored: {error}', 'Notification Service Settings')
        return ()


def _amount(doc):
    """`_read_amount`, with an amount of exactly 0 on a document whose lines carry value given as missing
    (`rules.empty_amount`): the app shows no "0.00" for it and `decide` refuses (`amount_missing`)."""
    amount, currency, money = _read_amount(doc)
    if money and rules.empty_amount(amount, _line_values(doc)):
        return None, currency, True
    return amount, currency, money


def _line_values(doc):
    """The value columns of the document's lines (`rules.VALUE_COLUMNS`, Currency), read lazily; a table or column
    the person may not read gives `rules.UNREAD` (counted as value) and is not read."""
    check = getattr(doc, 'has_permlevel_access_to', None)
    for table_field in doc.meta.get_table_fields():
        name = table_field.get('fieldname')
        columns = [field for field in frappe.get_meta(table_field.get('options')).fields
                   if field.get('fieldtype') == 'Currency' and field.get('fieldname') in rules.VALUE_COLUMNS]
        rows = doc.get(name) or ()
        if columns and not _may_read_field(doc, name):   # whether or not it has lines: that is not told either
            yield rules.UNREAD
            continue
        for column in columns:
            if not (check and check(column.get('fieldname'), df=column)):
                yield rules.UNREAD
                continue
            for row in rows:
                yield row.get(column.get('fieldname'))


def _read_amount(doc):
    """(amount, currency, money): `money` is true for a money document type (P238), so the app knows an amount is
    missing (a field the person may not read, or one the type lacks) rather than not expected. A currency field the
    person may not read gives no currency (never the company's in its place: a dollar amount would read as rupees);
    the company's currency is used only when the type has no currency field or it is empty. A type the table marks as
    carrying no money (`rules.NOT_MONEY`, `Type: -`) is not money. Any other workflow type is judged from its fields
    (`rules.judged_amount`), failing closed: money with any Currency field in its header or lines; its amount only
    from a single header field of `rules.AMOUNT_NAMES`, in the currency that field's own `options` names."""
    table = amount_table()
    if doc.doctype in table and table[doc.doctype] is None:
        if doc.doctype in rules.NOT_MONEY:
            return None, None, False
        # Any other "-" line (stored before the save check, or for a type that gained a Currency field since) is
        # judged from the fields at every read; a built-in money type keeps its built-in field.
        table = {name: entry for name, entry in table.items() if name != doc.doctype}
        if doc.doctype in rules.AMOUNTS:
            table[doc.doctype] = rules.AMOUNTS[doc.doctype]
    field, currency_field = rules.amount_field(doc.doctype, table)
    field = rules.purpose_field(doc.doctype, field, rules.purpose_of(doc))
    if doc.doctype not in table:
        header, children = _field_types(doc.meta)
        field, money = rules.judged_amount(header, children, doc.doctype in rules.PAY_DOCTYPES)
        if not field or not _may_read_field(doc, field):
            return None, None, money
        amount = rules.amount_text(doc.get(field), doc.precision(field))
        return amount, _field_currency(doc, doc.meta.get_field(field), strict=True), True
    if field and '.' in field:   # the sum of the lines (Material Request)
        amount, currency = _lines_sum(doc, field)
        return amount, currency, True
    if not field or not doc.meta.has_field(field) or not _may_read_field(doc, field):
        return None, None, bool(field)
    amount = rules.amount_text(doc.get(field), doc.precision(field))
    if currency_field and doc.meta.has_field(currency_field):
        if not _may_read_field(doc, currency_field):
            return amount, None, True  # never another currency in its place: the app does not decide on it
        currency = doc.get(currency_field)
    else:
        currency = None
    currency = currency or (doc.get('company') and frappe.get_cached_value('Company', doc.company, 'default_currency'))
    return amount, currency or None, True


def _field_types(meta):
    """(the header's (fieldname, fieldtype) pairs, the fieldtypes of every child table's fields)."""
    children = [field.get('fieldtype') for table_field in meta.get_table_fields()
                for field in frappe.get_meta(table_field.get('options')).fields]
    return [(field.get('fieldname'), field.get('fieldtype')) for field in meta.fields], children


def _lines_sum(doc, field):
    """A `table.column` amount: (the lines' column summed exactly and shown to the field's decimals, its currency),
    or (None, None) when the person may not read the table or the column (Frappe's perm levels, as the parent's
    access decides for its lines). The currency is the one the column's `options` give on every line
    (`_field_currency`, strict); no lines: the company's; a line whose currency cannot be read or is empty, or lines
    in two currencies: none (not decided)."""
    table, column = field.split('.', 1)
    table_field = doc.meta.get_field(table)
    if not table_field or not _may_read_field(doc, table):
        return None, None
    column_field = frappe.get_meta(table_field.get('options')).get_field(column)
    check = getattr(doc, 'has_permlevel_access_to', None)
    if not column_field or not (check and check(column, df=column_field)):
        return None, None
    rows = doc.get(table) or []
    found = {_field_currency(row, column_field, parent=doc, strict=True) for row in rows}
    currency = _company_currency(doc) if not rows else found.pop() if len(found) == 1 else None
    return rules.lines_total([row.get(column) for row in rows], doc.precision(column, table)), currency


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


def _both_amounts(doc):
    """What was claimed and what is granted, for a type where they may differ, and what else is booked (`rules.amounts_shown`),
    shaped as the fields of the whole document. One the person may not read is left out."""
    found = []
    for name in rules.amounts_shown(doc.doctype, doc.get) if doc.doctype in rules.BOTH_AMOUNTS else ():
        field = doc.meta.get_field(name)
        if field and _may_read_field(doc, name):
            found.append({**_column(field, doc.doctype), 'value': rules.amount_text(doc.get(name) or 0, doc.precision(name)),
                          'currency': _field_currency(doc, field)})
    return found


def view(doc, user):
    """What the app's screen shows for one approval, as the person may see it now."""
    amount, currency, money = read = _amount(doc)
    actions = _actions(doc, user, read)
    waiting = _waiting(doc.doctype, doc.name)
    mine = [row.get('waiting_since') for row in waiting if row.get('user') == user]
    facts = _both_amounts(doc)
    return {
        **({'facts': facts} if facts else {}),
        'doctype': doc.doctype, 'name': doc.name, 'about': rules.about(doc.doctype), 'title': _title(doc),
        'state': _state(doc), 'version': rules.stamp(doc.modified), 'sent_by': _person(doc.owner),
        'since': rules.stamp(min(mine)) if mine else None, 'amount': amount, 'currency': currency, 'money': money,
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


def _target(workflow, moves):
    """The state the person's action leads to (the last of their own transitions for it, as Frappe's
    `apply_workflow` takes it: its loop keeps the last match), and that state's document status ('0', '1' or '2')."""
    if not moves:
        return None, None
    target = moves[-1].get('next_state')
    status = next((row.get('doc_status') for row in workflow.get('states') or [] if row.get('state') == target), None)
    return target, str(status) if status is not None else None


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
    if raised_for_someone(doc, user):
        _refuse(_('You asked for this leave for them, so someone else decides it.'), 'raised_by_you',
                frappe.PermissionError)
    if _own(doc, user):
        _refuse(_('You cannot approve your own document.'), 'own_document', frappe.PermissionError)
    moves = [t for t in _my_transitions(doc) if t.get('action') == action]
    target, target_status = _target(workflow, moves)
    # Also for an older app or another client of our approval calls: what a person is not shown they cannot sign for.
    problem = _unsigned(doc) if _forward(doc, moves) else None
    if problem:
        if problem[1]:
            _tell_unread(doctype)
        _refuse(problem[0], 'amount_missing', frappe.PermissionError)
    if not moves:
        _refuse(_('You cannot take this action on this document now.'), 'not_allowed', frappe.PermissionError)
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


# ---------- the whole document, and putting a mistaken decision right (P238) ----------

LAYOUT = ('Section Break', 'Column Break', 'Tab Break', 'HTML', 'Button', 'Fold', 'Heading', 'Image', 'Password')
TABLES = ('Table', 'Table MultiSelect')
NUMBERS = ('Currency', 'Float', 'Percent')


def _shown(field):
    """A field the document's printed form shows: not hidden, not left off the print, not layout or a password."""
    return not (field.get('hidden') or field.get('print_hide')) and field.get('fieldtype') not in LAYOUT


def _value(doc, field):
    """A field's value for the app: numbers as exact decimal text, Check as true or false, Int as a whole number,
    everything else as text; None when empty (or blanked because the person may not read it)."""
    value = doc.get(field.get('fieldname'))
    if value is None or value == '':
        return None
    kind = field.get('fieldtype')
    if kind in NUMBERS:
        return rules.amount_text(value, doc.precision(field.get('fieldname')))
    if kind == 'Check':
        return bool(value)
    if kind == 'Int':
        return int(value)
    return str(value)


def _column(field, doctype):
    name = field.get('fieldname')
    return {'field': name, 'label': rules.BOTH_AMOUNTS.get(doctype, {}).get(name) or field.get('label') or name,
            'type': field.get('fieldtype')}


def _company_currency(doc):
    return doc.get('company') and frappe.get_cached_value('Company', doc.company, 'default_currency') or None


def _field_currency(row, field, parent=None, strict=False):
    """The currency of one Currency field, from its `options` as Frappe's form reads it: a field of the row or of its
    document (`currency`, `paid_to_account_currency`, a line's `account_currency`), or `Company:company:default_currency`;
    the company's currency when the options or the named field are empty. A currency field the person may not read
    gives None, never another currency in its place. `strict` (an amount the app decides on): None where the options
    or the field they name give nothing, never the company's currency by guess; a link path
    (`Company:company:default_currency`, `Account:paid_from:account_currency`) still reads the record it names."""
    options = str(field.get('options') or '').strip() if field else ''
    owner = parent if parent is not None else row
    fallback = None if strict else _company_currency(owner)
    if ':' in options:
        target_type, link, target = (options.split(':') + ['', ''])[:3]
        holder = row if row.meta.has_field(link) else owner
        if holder.meta.has_field(link) and not _may_read_field(holder, link):
            return None   # a link the person may not read: no currency, never another in its place
        value = holder.get(link)
        return (value and target and frappe.get_cached_value(target_type, value, target)) or fallback
    for holder in (row, parent):
        if options and holder is not None and holder.meta.has_field(options):
            if not _may_read_field(holder, options):
                return None
            return holder.get(options) or fallback
    return fallback


def _cell(doc, field):
    """(value, truncated): a text longer than `rules.DOCUMENT_TEXT` characters is cut there."""
    value = _value(doc, field)
    if isinstance(value, str) and field.get('fieldtype') not in NUMBERS and len(value) > rules.DOCUMENT_TEXT:
        return value[:rules.DOCUMENT_TEXT], True
    return value, False


def _size(part):
    return len(json.dumps(part, default=str))


def document(doctype, name):
    """The whole document for the approval page (P238): the fields its printed form shows, its tables (items, taxes)
    with their lines, and its attachments, read as the signed-in person: only a document they may open here (as
    `approval`), with Frappe's own field-level read permissions applied to the header and the lines. Every Currency
    value carries its own currency (`_field_currency`). Bounded: a text is cut at `rules.DOCUMENT_TEXT` characters
    (`truncated`), a table at `rules.DOCUMENT_ROWS` lines or when the answer would pass `rules.DOCUMENT_BYTES` (`more`)."""
    user = _me()
    doc = _open(doctype, name, user)
    # Before the blanking below (it empties a table the person may not read), so the amount is judged as `approval`
    # and `approval_decide` judge it.
    amount, currency, money = _amount(doc)
    doc.apply_fieldlevel_read_permissions()
    fields, table_fields = [], []
    for field in doc.meta.fields:
        if not _shown(field):
            continue
        if field.get('fieldtype') in TABLES:
            table_fields.append(field)
            continue
        value, cut = _cell(doc, field)
        if value is None:
            continue
        item = {**_column(field, doc.doctype), 'value': value}
        if field.get('fieldtype') == 'Currency':
            item['currency'] = _field_currency(doc, field)
        if cut:
            item['truncated'] = True
        fields.append(item)
    budget = rules.DOCUMENT_BYTES - _size(fields)
    tables = []
    for field in table_fields:
        columns = [f for f in frappe.get_meta(field.get('options')).fields
                   if _shown(f) and f.get('fieldtype') not in TABLES]
        rows = doc.get(field.get('fieldname')) or []
        table = {**_column(field, doc.doctype), 'columns': [_column(c, field.get('options')) for c in columns], 'rows': [], 'currencies': [],
                 'truncated': [], 'more': len(rows) > rules.DOCUMENT_ROWS}
        for index, row in enumerate(rows[:rules.DOCUMENT_ROWS]):
            values, currencies, cuts = {}, {}, []
            for column in columns:
                value, cut = _cell(row, column)
                if value is None:
                    continue
                values[column.get('fieldname')] = value
                if column.get('fieldtype') == 'Currency':
                    currencies[column.get('fieldname')] = _field_currency(row, column, doc)
                if cut:
                    cuts.append({'row': index, 'field': column.get('fieldname')})
            budget -= _size(values) + _size(currencies) + _size(cuts)
            if budget < 0:
                table['more'] = True
                break
            table['rows'].append(values)
            table['currencies'].append(currencies)
            table['truncated'] += cuts
        tables.append(table)
    if money and amount is None:
        # As `approval`: no amount, so no header total reading 0 either (the page never shows "0.00" for it).
        fields = [item for item in fields if not (item['type'] == 'Currency' and rules.is_zero(item['value']))]
    built_in, purpose = rules.amount_field(doc.doctype)[0], rules.purpose_of(doc)
    if purpose == 'Rejected' and doc.doctype in rules.BOTH_AMOUNTS:   # nothing is booked
        gone = set(rules.BOTH_AMOUNTS[doc.doctype]) - set(rules.amounts_shown(doc.doctype, doc.get))
        fields = [item for item in fields if item['field'].removeprefix('base_') not in gone]
    fields = [item for item in fields if not (item['field'] in rules.EXTRA_AMOUNTS.get(doc.doctype, ()) and rules.is_zero(item['value']))]
    if purpose != rules.FROM_ADVANCE and rules.purpose_field(doc.doctype, built_in, purpose) != built_in:
        # ERPNext's own total left empty for this purpose (Manufacture, Repack: `rules.PURPOSE_AMOUNTS`): its "0.00"
        # is never shown as if it were the amount (owner's agent, 16 December 2026).
        fields = [item for item in fields if not (item['field'] == built_in and rules.is_zero(item['value']))]
    files = frappe.get_all('File', filters={'attached_to_doctype': doctype, 'attached_to_name': name, 'is_folder': 0},
                           fields=['name', 'file_name', 'file_url', 'file_size', 'is_private'], order_by='creation asc')
    return {'doctype': doctype, 'name': doc.name, 'title': _title(doc), 'state': _state(doc),
            'docstatus': doc.docstatus, 'version': rules.stamp(doc.modified), 'amount': amount, 'currency': currency,
            'money': money, 'amended_from': doc.get('amended_from') or None, 'fields': fields, 'tables': tables,
            'attachments': [{'name': f.get('name'), 'file_name': f.get('file_name'), 'file_url': f.get('file_url'),
                             'size': f.get('file_size'), 'private': bool(f.get('is_private'))} for f in files]}


def amend(doctype, name, version, reason):
    """Put a mistaken decision right (P238): a cancelled document is amended into a new draft, as Frappe's Amend
    button does (`frappe.copy_doc` keeping every field, the lines' links to their orders and receipts included; then,
    as the Desk's amend does: the name cleared, `amended_from` set to the cancelled one, `amendment_date` set to
    today, `cancel_reason` and the workflow state cleared, so the draft gets the next `-1` name and the first state),
    as the
    signed-in person: Frappe checks their amend and create permission. Never a delete; a submitted document is
    cancelled first through its workflow (`approval_decide`). Like a decision: on the key phone after the day's
    check-in, signed (`presence.guard`), on the version the person saw, with a reason kept in the Activity Log and as
    a comment on the new draft. Only the document types of `approval_amend_doctypes`."""
    from erpnext_drive_integrations.custom_hr import presence
    presence.decides(doctype, name)
    # As `decide`: the guard names no document, so a second device's refusal is the same whether or not the document
    # exists, and no phone request is made for it (an amend has nothing to confirm on the phone).
    presence.guard('approve')
    user = _me()
    reason = ' '.join(str(reason or '').split())
    low, high = rules.AMEND_REASON
    if len(reason) < low:
        _refuse(_('Write why the document is amended.'), 'reason_needed')
    if version in (None, ''):
        _refuse(_('Open the document again before amending.'), 'version_needed')
    if not doctype or str(doctype).lower() not in {kind.lower() for kind in amend_doctypes()}:
        _refuse(_('This kind of document is not amended in the app.'), 'amend_off', frappe.PermissionError)
    # The DocType's own name from here on, whatever capitals were sent or listed (Frappe's names keep their capitals).
    doctype = frappe.get_cached_value('DocType', doctype, 'name') or doctype
    doc = _lock(doctype, name, user)
    if rules.stale(version, None, rules.stamp(doc.modified), None):
        _too_late('changed', doc)
    if doc.docstatus != 2:
        _refuse(_('Only a cancelled document is amended. Cancel it first.'), 'not_cancelled')
    if not (frappe.has_permission(doctype, 'amend', doc, user=user)
            and frappe.has_permission(doctype, 'create', user=user)):
        _refuse(_('You may not amend this document.'), 'not_allowed', frappe.PermissionError)
    why = _who_amends(doc, user)
    if why == rules.AMEND_APPROVER:
        _refuse(_('You approved this document or would approve it, so you cannot amend it. Its maker or a colleague '
                  'of theirs amends it.'), why, frappe.PermissionError)
    if why:
        _refuse(_('Only the person who made this document, or a colleague in their department and project, can amend '
                  'it.'), why, frappe.PermissionError)
    # Not a locking read: `amended_from` has no index, so a locking read would scan and lock the whole table. A second
    # amend of the same document waits at `_lock` (the cancelled document) and then sees the first draft here; a
    # draft made meanwhile is caught by the taken `-1` name (`DuplicateEntryError`).
    if frappe.db.get_value(doctype, {'amended_from': name}, 'name'):
        _already_amended(doctype, name, user)
    new = frappe.copy_doc(doc)
    new.amended_from, new.docstatus = doc.name, 0
    if new.meta.has_field('amendment_date'):
        new.set('amendment_date', frappe.utils.today())
    if new.meta.has_field('cancel_reason'):
        new.set('cancel_reason', None)
    workflow = workflow_of(doctype)
    if workflow and workflow.get('workflow_state_field'):
        new.set(workflow.workflow_state_field, None)  # the workflow gives the draft its first state
    try:
        new.insert()
    except frappe.DuplicateEntryError as error:
        if frappe.db.get_value(doctype, {'amended_from': name}, 'name'):
            _already_amended(doctype, name, user)  # another amend made the draft meanwhile
        _refuse(_plain(error) or _('ERPNext refused the amendment.'), 'refused')
    except frappe.PermissionError as error:
        _refuse(_plain(error) or _('You may not amend this document.'), 'not_allowed', frappe.PermissionError)
    except frappe.ValidationError as error:
        _refuse(_plain(error) or _('ERPNext refused the amendment.'), 'refused')
    reason = reason[:high]
    new.add_comment('Comment', _('Amended from {0} on the phone: {1}').format(doc.name, reason))
    frappe.get_doc({'doctype': 'Activity Log', 'subject': f'Amended on the phone: {doctype} {name} to {new.name}'[:140],
                    'content': reason, 'operation': '', 'status': 'Success', 'user': user,
                    'reference_doctype': doctype, 'reference_name': name}).insert(ignore_permissions=True)
    return {'code': 'done', 'doctype': doctype, 'name': new.name, 'amended_from': doc.name,
            'state': _state(new, workflow), 'version': rules.stamp(new.modified)}


def _department(user):
    return user and frappe.db.get_value('Employee', {'user_id': user, 'status': 'Active'}, 'department')


def _project_fields(doctype):
    return [field.get('fieldname') for field in frappe.get_meta(doctype).fields
            if field.get('fieldtype') == 'Link' and field.get('options') == 'Project']


def _projects(doc):
    """Every project the document names: each Link to Project in its header and in its lines, whatever the field is
    called (`project`, `parent_project`, ...), so a type an admin adds is not let through for a field we did not
    expect."""
    found = {doc.get(name) for name in _project_fields(doc.doctype)}
    for field in frappe.get_meta(doc.doctype).fields:
        if field.get('fieldtype') in TABLES and field.get('options'):
            names = _project_fields(field.get('options'))
            for row in doc.get(field.get('fieldname')) or []:
                found.update(row.get(name) for name in names)
    return {project for project in found if project}


def _approved_by(doc):
    """Who approved the document or any earlier version it was amended from (as `owners_of` walks them): everyone who
    moved a version's workflow state (ERPNext's workflow comments) other than that version's maker, and the people
    Frappe HR's approver fields name on it."""
    meta = frappe.get_meta(doc.doctype)
    approver_fields = [field for field in rules.APPROVER_FIELDS if meta.has_field(field)]
    people, version, seen = set(), doc, set()
    while version and version.get('name') not in seen and len(seen) <= AMENDED_DEPTH:
        seen.add(version.get('name'))
        found = {row.get('owner') for row in frappe.get_all(
            'Comment', filters={'reference_doctype': doc.doctype, 'reference_name': version.get('name'),
                                'comment_type': 'Workflow'}, fields=['owner'])}
        found.update(version.get(field) for field in approver_fields)
        found.discard(version.get('owner'))
        people |= found
        previous = version.get('amended_from')
        version = previous and frappe.db.get_value(doc.doctype, previous,
                                                   ['name', 'owner', 'amended_from', *approver_fields], as_dict=True)
    return {person for person in people if person}


def _who_amends(doc, user):
    """`rules.amend_refusal` for this document and person (`_approved_by`, `_projects`). A person is in a project
    when the project's Users table lists them."""
    maker = doc.get('owner')
    if user == maker:
        return None
    approved_by = _approved_by(doc)
    workflow = workflow_of(doc.doctype)
    in_projects = all(frappe.db.exists('Project User', {'parent': project, 'user': user}) for project in _projects(doc))
    return rules.amend_refusal(user, maker, approved_by, frappe.get_roles(user),
                               rules.deciding_roles(workflow.get('transitions') if workflow else ()),
                               _department(maker), _department(user), in_projects)


def _already_amended(doctype, name, user):
    """Refused `already_amended`; the answer names the draft (`amended`) only when the person may read it."""
    later = frappe.db.get_value(doctype, {'amended_from': name}, 'name')
    readable = later and frappe.has_permission(doctype, 'read', later, user=user)
    response = getattr(getattr(frappe, 'local', None), 'response', None)
    if readable and isinstance(response, dict):
        response['amended'] = later
    _refuse(_('This document was amended already: {0}.').format(later) if readable
            else _('This document was amended already.'), 'already_amended')


def amend_once(doctype, name, version, reason, request_id=None):
    """`amend`, carried out once per request ID (required); the same ID for another document is refused
    (`request_id_mismatch`)."""
    if not request_id:
        _refuse(_('Missing request identifier. Open the document again.'), 'request_id_needed')
    answer = request_log.once('approval_amend', request_id, lambda: amend(doctype, name, version, reason),
                              content={'doctype': doctype, 'name': name})
    if answer.get('repeated') and (str(answer.get('doctype') or '').lower(), answer.get('amended_from')) != (
            str(doctype or '').lower(), name):
        _refuse(_('This request identifier was used for another document.'), 'request_id_mismatch')
    return answer


def check_settings(settings):
    """On save of Notification Service Settings (P238): every amount line the admin wrote names a document type of
    the business apps, a number field (Currency or Float) and, when given, a link to Currency; every type in the
    amend list is such a type, can be submitted, and is not a payment (`rules.amend_doctypes`). The defaults are not checked (an app may not be installed)."""
    try:
        table = rules.amounts(settings.get('approval_amounts'))
        for doctype in rules.fixed_lines(settings.get('approval_amounts')):
            frappe.throw(_('The amount of {0} is fixed, because it is what people sign for. Take its line out.').format(doctype))
        amendable = rules.amend_doctypes(settings.get('approval_amend_doctypes'))
    except rules.RuleError as error:
        frappe.throw(str(error))
    for doctype, entry in table.items():
        if entry is None:   # carries no money: refused for a type with a Currency field anywhere
            if doctype not in rules.NOT_MONEY:
                header, children = _field_types(_business_meta(doctype))
                if rules.judged_amount(header, children)[1]:
                    frappe.throw(_('{0} carries amounts, so it cannot be marked as a type without money.')
                                 .format(doctype))
            continue
        field, currency = entry
        if rules.AMOUNTS.get(doctype) == (field, currency):
            continue
        meta = _business_meta(doctype)
        number = meta.get_field(field)
        if not number or number.fieldtype not in ('Currency', 'Float'):
            frappe.throw(_('{0} has no amount field {1}.').format(doctype, field))
        link = currency and meta.get_field(currency)
        if currency and not (link and link.fieldtype == 'Link' and link.options == 'Currency'):
            frappe.throw(_('{0} has no currency field {1} (a link to Currency).').format(doctype, currency))
    if amendable is not rules.AMEND_DOCTYPES:
        for doctype in amendable:
            if not _business_meta(doctype).is_submittable:
                frappe.throw(_('{0} is never submitted, so it is never amended.').format(doctype))


def _business_meta(doctype):
    if not frappe.db.exists('DocType', doctype) or not _decided_here(doctype):
        frappe.throw(_('{0} is not a document type of the business apps.').format(doctype))
    return frappe.get_meta(doctype)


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
