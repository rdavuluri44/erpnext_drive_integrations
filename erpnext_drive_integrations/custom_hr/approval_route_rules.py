"""The three approval routes (P118): leave, expense claims and shift requests. No Frappe here: what a route is, how a
stored one is compared with it, and which state an older document belongs in. `approval_routes.py` does the rest.

A route holds no rule about who the approver is: it reads the name in the document (`approver`), and an HR Manager
decides where none is named. A later page that decides who approves what fills in that name.
"""
import hashlib
import json

WAITING, APPROVED, REJECTED, CANCELLED, DRAFT = 'Waiting for approval', 'Approved', 'Rejected', 'Cancelled', 'Draft'
APPROVE, REJECT, SEND, TAKE_BACK = 'Approve', 'Reject', 'Send for approval', 'Take back'
HR = 'HR Manager'
STATE_FIELD = 'workflow_state'
SENDS, WITHDRAWS = 'sends_for_approval', 'withdraws_request'   # notifications/rules.py; a test keeps them equal

ME = 'frappe.session.user'
# Nobody decides their own request: who made it, and the employee it is for.
_NOT_MINE = f"doc.owner != {ME} and frappe.db.get_value('Employee', doc.employee, 'user_id') != {ME}"
_MINE = f"(doc.owner == {ME} or frappe.db.get_value('Employee', doc.employee, 'user_id') == {ME})"


class Kind:
    """One of the three document types, as Frappe HR keeps it."""

    def __init__(self, doctype, approver, status, undecided, role, on_record, header, tables=(), draft=False,
                 never_hr=''):
        self.doctype, self.approver, self.status, self.undecided = doctype, approver, status, undecided
        self.role, self.on_record, self.draft, self.never_hr = role, on_record, draft, never_hr
        self.header, self.tables = header, tables   # what was asked: the approver changes none of it
        self.route = f'{doctype} approval'
        self.first = DRAFT if draft else WAITING


KINDS = {kind.doctype: kind for kind in (
    Kind('Leave Application', 'leave_approver', 'status', 'Open', 'Leave Approver', ('leave_approver', 'leave_approvers'),
         ('employee', 'leave_type', 'from_date', 'to_date', 'half_day', 'half_day_date', 'description', 'posting_date',
          'custom_work_from_home', 'custom_wfh_from_date', 'custom_wfh_to_date'),
         never_hr='doc.custom_work_from_home'),
    Kind('Expense Claim', 'expense_approver', 'approval_status', 'Draft', 'Expense Approver',
         ('expense_approver', 'expense_approvers'),
         ('employee', 'company', 'department', 'project', 'task', 'posting_date', 'is_paid', 'mode_of_payment', 'currency',
          'exchange_rate', 'payable_account', 'bank_or_cash_account', 'cost_center', 'remark'),
         # The approver may lower what is granted on a line (`sanctioned_amount`), nothing else: everything that says what is
         # booked, and where, stays.
         (('expenses', ('expense_date', 'expense_type', 'description', 'amount', 'project', 'cost_center', 'default_account')),
          ('taxes', ('account_head', 'rate', 'tax_amount', 'description', 'cost_center', 'project')),
          ('advances', ('employee_advance', 'allocated_amount', 'advance_account', 'reference_type', 'reference_name', 'exchange_rate'))),
         draft=True),
    # Frappe HR has no role for a shift approver: the step is open to every employee, and its condition to one.
    Kind('Shift Request', 'approver', 'status', 'Draft', 'Employee', ('shift_request_approver', 'shift_request_approver'),
         ('employee', 'shift_type', 'from_date', 'to_date', 'company')),
)}


def _state(state, docstatus, editors, status=None, kind=None):
    more = {'update_field': kind.status, 'update_value': status} if status else {}
    return [dict(state=state, doc_status=docstatus, allow_edit=role, **more) for role in editors]


def _step(state, action, target, role, condition, **marks):
    # Frappe asks for `allow_self_approval` also at a step that decides nothing: only sending and taking back have it.
    return dict(state=state, action=action, next_state=target, allowed=role, allow_self_approval=int(bool(marks)),
                condition=condition, **marks)


def route(doctype):
    """The route as Frappe's Workflow keeps it. One row per state and role: Frappe opens a form for the roles of its
    state's rows, and what each may change is held on the server (`approval_routes.hold`)."""
    kind = KINDS[doctype]
    named = f'doc.{kind.approver} == {ME} and {_NOT_MINE}'
    nobody = f'not doc.{kind.approver} and {_NOT_MINE}' + (f' and not {kind.never_hr}' if kind.never_hr else '')
    editors = list(dict.fromkeys(('Employee', kind.role, 'HR User', HR)))
    states, steps = [], []
    if kind.draft:
        states += _state(DRAFT, '0', editors)
        steps.append(_step(DRAFT, SEND, WAITING, 'Employee', _MINE, **{SENDS: 1}))
    states += _state(WAITING, '0', editors)
    states += _state(APPROVED, '1', [HR], 'Approved', kind)
    states += _state(REJECTED, '0', [HR], 'Rejected', kind)
    states += _state(CANCELLED, '2', [HR])   # no step leads here: Cancel stays Frappe's own button
    for role, condition in ((kind.role, named), (HR, nobody)):
        steps.append(_step(WAITING, APPROVE, APPROVED, role, condition))
        steps.append(_step(WAITING, REJECT, REJECTED, role, condition))
    if kind.draft:
        steps.append(_step(WAITING, TAKE_BACK, DRAFT, 'Employee', _MINE, **{WITHDRAWS: 1}))
    return dict(workflow_name=kind.route, document_type=doctype, workflow_state_field=STATE_FIELD, override_status=0,
                send_email_alert=0, enable_action_confirmation=0, states=states, transitions=steps)


# A column added here makes every stored fingerprint another one: such a release brings a patch that writes them anew.
CHECKED = {'states': ('state', 'doc_status', 'allow_edit', 'update_field', 'update_value', 'evaluate_as_expression',
                      'is_optional_state', 'avoid_status_override', 'message', 'next_action_email_template'),
           'transitions': ('state', 'action', 'next_state', 'allowed', 'allow_self_approval', 'condition', SENDS, WITHDRAWS,
                           'transition_tasks', 'send_email_to_creator')}


def _plain(value):
    return '' if value in (None, 0, False, '0') else str(value).strip()


def differences(doctype, stored):
    """What somebody changed on the stored route, one plain line each; empty: it is the route of this file."""
    wanted, found = route(doctype), []
    for field in ('document_type', 'workflow_state_field', 'override_status', 'send_email_alert'):
        if _plain(wanted[field]) != _plain(stored.get(field)):
            found.append(f'{field}: {stored.get(field)!r}, here {wanted[field]!r}')
    for table, columns in CHECKED.items():
        rows = [tuple(_plain(row.get(each)) for each in columns) for row in wanted[table]]
        have = [tuple(_plain(row.get(each)) for each in columns) for row in stored.get(table) or []]
        found += [f'{table}, only on the site: ' + ' | '.join(each for each in row if each) for row in have if row not in rows]
        found += [f'{table}, missing on the site: ' + ' | '.join(each for each in row if each) for row in rows if row not in have]
        if not found and rows != have:
            found.append(f'{table}: another order')
    return found


def fingerprint(route_or_stored):
    """What a route says, as a short text: kept of what `make` wrote, so a later release knows a route nobody changed."""
    said = [[_plain(route_or_stored.get(field)) for field in ('document_type', 'workflow_state_field', 'override_status', 'send_email_alert')]]
    said += [[[_plain(row.get(each)) for each in columns] for row in route_or_stored.get(table) or []] for table, columns in CHECKED.items()]
    return hashlib.sha256(json.dumps(said).encode()).hexdigest()


def put_right(doctype, row):
    """What a document from before the route needs: (its state, its approval field), each None when it is right. Making
    a workflow, also one that is off, writes a state into every document by its document status alone, so a rejected
    draft would wait again. A draft marked Approved was never submitted, so nothing came of it: it is undecided."""
    kind, status, docstatus = KINDS[doctype], row.get(KINDS[doctype].status), int(row.get('docstatus') or 0)
    field = None
    if docstatus == 2:
        state = CANCELLED
    elif status == 'Rejected':
        state = REJECTED
    elif docstatus == 1:
        state = APPROVED
    else:
        undecided = status in (kind.undecided, None, '')
        state = row.get(STATE_FIELD) if undecided and row.get(STATE_FIELD) in (kind.first, WAITING) else kind.first
        field = None if undecided else kind.undecided
    return (None if state == row.get(STATE_FIELD) else state), field


def as_text(value):
    """A value as it compares: 1, 1.0 and '1.00' are the same, and so are nothing and 0."""
    if value in (None, '', 0, False):
        return ''
    try:
        number = float(value)
        return '' if number == 0 else repr(number)
    except (TypeError, ValueError):
        return str(value).strip()


# A tax with a rate follows the granted total: Frappe HR works its amount out at every save, whatever was sent.
WORKED_OUT = {'tax_amount': 'rate'}


def _cell(row, column):
    if column in WORKED_OUT and as_text(row.get(WORKED_OUT[column])):
        return ''
    return as_text(row.get(column))


def asked(doctype, doc):
    """What was asked, to compare before and after a save by the approver."""
    kind = KINDS[doctype]
    found = {field: as_text(doc.get(field)) for field in kind.header}
    for table, columns in kind.tables:
        found[table] = [tuple(_cell(row, column) for column in columns) for row in doc.get(table) or []]
    return found


def status_of(doctype, state):
    """What Frappe HR's own approval field says in a state."""
    return {APPROVED: 'Approved', REJECTED: 'Rejected'}.get(state, KINDS[doctype].undecided)


def docstatus_of(state):
    return {APPROVED: 1, CANCELLED: 2}.get(state, 0)
