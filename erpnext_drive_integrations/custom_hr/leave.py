"""Leave from the phone (P145; the developer's #225 server needs, S-A, 13 December 2026).

The person asks for leave, reads their own requests and withdraws one that is still open, on Frappe HR's own Leave
Application. Every call runs as the signed-in person (no `ignore_permissions`): Frappe HR's permissions and its own
rules (balance, overlap, blocked days, the leave approver, the work-from-home part of P174) decide again on every
save, as on the web. What these calls add:

- **only the person's own:** the employee is always the caller's own active Employee record, never a value sent;
  reading and withdrawing refuse another person's request (`not_yours`), whatever roles the caller holds (HR works
  on other people's leave in the Desk and through the approvals, not here);
- **once per request ID:** `leave_apply` and `leave_cancel` run through `request_log.once` (P157), so a resend after a
  lost answer never makes a second request; the request ID is kept on its App Request row with the leave's name
  (`reference_name`);
- **the approver on record:** a leave approver sent must be one of the person's approvers on record
  (`leave_approver_invalid`); none sent, Frappe HR's own default (the Employee's leave approver, else the department's
  first) when it is on record, else none;
- **refusals with a code:** Frappe HR's own refusals of a save (overlap, balance, blocked days) answer `leave_refused`
  with Frappe HR's sentence, a permission refusal `not_allowed`, never a bare server error;
- **a late save:** a request made without signal and sent later carries `made_at` and `clock_offset_s`
  (`late_save.stamp`, refused `too_old_to_save` past `late_save_max_days`), kept as `made_on_phone_at`;
- **the admin's switch:** `leave_apply` (Phone App Settings) "no" refuses a new request (`leave_apply_off`); reading
  and withdrawing still work.

The rules that need no Frappe are `fields`, `month_range` and `cancel_action`; they are tested on their own.
"""
import calendar
import re
from datetime import date

import frappe

LEAVE = 'Leave Application'
OPEN, CANCELLED = 'Open', 'Cancelled'
REASON_MAX = 2000
PAGE_MAX = 100
# What the person may set; everything else (employee, company, status, posting date) is the server's or Frappe HR's.
TEXT = ('leave_type', 'leave_approver', 'description')
DATES = ('from_date', 'to_date', 'half_day_date', 'wfh_from_date', 'wfh_to_date')
LIST_FIELDS = ['name', 'employee', 'leave_type', 'from_date', 'to_date', 'total_leave_days', 'half_day', 'half_day_date',
               'description', 'status', 'docstatus', 'leave_approver', 'posting_date', 'modified']
WFH_FIELDS = ['custom_work_from_home', 'custom_wfh_from_date', 'custom_wfh_to_date', 'custom_wfh_status']
MONTH = re.compile(r'(\d{4})-(\d{2})')


class Invalid(ValueError):
    def __init__(self, message, code='leave_invalid'):
        super().__init__(message)
        self.code = code


def _date(value, name):
    if value in (None, ''):
        return None
    try:
        return date.fromisoformat(str(value)).isoformat()
    except ValueError:
        raise Invalid(f'The date {name} cannot be read. Update the app.')


def fields(payload):
    """The Leave Application fields from what the phone sent, checked: only the listed fields, dates as YYYY-MM-DD, a
    half-day date only with a half day, a reason of at most REASON_MAX characters. Frappe HR checks the rest."""
    out = {}
    for name in TEXT:
        value = payload.get(name)
        if value in (None, ''):
            continue
        if not isinstance(value, str):
            raise Invalid(f'The field {name} cannot be read. Update the app.')
        out[name] = value.strip()
    if not out.get('leave_type'):
        raise Invalid('Choose the kind of leave.', 'leave_type_needed')
    if len(out.get('description') or '') > REASON_MAX:
        raise Invalid(f'The reason is longer than {REASON_MAX} characters.')
    found = {name: _date(payload.get(name), name) for name in DATES}
    if not found['from_date'] or not found['to_date']:
        raise Invalid('Choose the first and the last day.', 'leave_dates_needed')
    if found['to_date'] < found['from_date']:
        raise Invalid('The last day is before the first day.', 'leave_dates_invalid')
    out.update(from_date=found['from_date'], to_date=found['to_date'], half_day=1 if _yes(payload.get('half_day')) else 0)
    if out['half_day']:
        # One day of leave: that day is the half day (Frappe HR's own rule); a longer one names it.
        out['half_day_date'] = found['half_day_date'] or (found['from_date'] if found['from_date'] == found['to_date']
                                                          else None)
    if _yes(payload.get('work_from_home')):
        out.update(custom_work_from_home=1, custom_wfh_from_date=found['wfh_from_date'],
                   custom_wfh_to_date=found['wfh_to_date'])
    return out


def _yes(value):
    return value in (1, True) or str(value).strip().lower() in ('1', 'true', 'yes')


def month_range(month):
    """('YYYY-MM-01', 'YYYY-MM-<last>') of a month sent as `YYYY-MM`; Invalid (`month_invalid`) otherwise."""
    found = MONTH.fullmatch(str(month or '').strip())
    if not found or not 1 <= int(found.group(2)) <= 12 or int(found.group(1)) < 2000:
        raise Invalid('The month cannot be read. Send it as YYYY-MM.', 'month_invalid')
    year, number = int(found.group(1)), int(found.group(2))
    return date(year, number, 1).isoformat(), date(year, number, calendar.monthrange(year, number)[1]).isoformat()


def cancel_action(docstatus, status, sent_modified, modified, same=None):
    """What withdrawing a request does: 'cancel' (a draft still Open: discarded, which Frappe HR marks Cancelled),
    'already' (it is withdrawn or cancelled already: answered as done, so a resend after a lost answer is no error).
    Refused: `leave_changed` (it changed since the person read it), `leave_decided` (decided or submitted). [same]
    compares the `modified` sent with the stored one (any form of the same moment); plain text without it."""
    if docstatus == 2 or (docstatus == 0 and status == CANCELLED):
        return 'already'
    same = same or (lambda sent, current: str(sent) == str(current))
    if sent_modified not in (None, '') and not same(sent_modified, modified):
        raise Invalid('This leave request changed meanwhile. Read it again.', 'leave_changed')
    if docstatus == 0 and status == OPEN:
        return 'cancel'
    # OWNER-AGENT: who may cancel an approved (submitted) leave from the phone. Safest default: not the person; their
    # leave approver or HR cancels it (Frappe HR's own Cancel, which needs the cancel permission and the key phone).
    raise Invalid('This leave request is already decided. Ask your leave approver or HR to cancel it.', 'leave_decided')


# ---------- on a site ----------

def stop(error, exc=None):
    from erpnext_drive_integrations.custom_hr import service
    service.stop(str(error), error.code, exc or frappe.ValidationError)


def own_employee(user):
    """(employee, company) of the person's active Employee record; refused `no_employee` without one."""
    row = frappe.db.get_value('Employee', {'user_id': user, 'status': 'Active'}, ['name', 'company'], as_dict=True)
    if not row:
        stop(Invalid('Your user has no active employee record. Ask HR to link it.', 'no_employee'),
             frappe.PermissionError)
    return row.get('name'), row.get('company')


def own_leave(name, employee, lock=False):
    """The person's own Leave Application, read as them. Another person's and one that does not exist get the same
    answer, `not_yours`, so the call never tells whether a name exists. [lock]: read with the row locked until the
    request ends (`for_update`), so an approver's submit cannot slip between the decision and the withdrawal."""
    mine = isinstance(name, str) and bool(name) and frappe.db.get_value(LEAVE, name, 'employee') == employee
    doc = (frappe.get_doc(LEAVE, name, for_update=True) if lock else frappe.get_doc(LEAVE, name)) if mine else None
    if not doc or doc.get('employee') != employee:  # read again: it may have changed between the two reads
        stop(Invalid('This is not your leave request.', 'not_yours'), frappe.PermissionError)
    doc.check_permission('read')
    return doc


def approver(sent, employee):
    """The leave approver of a new request. Sent: only one of the person's approvers on record (P174's
    `approvers_on_record`: the Employee's own, else their department's; never the person, and none when the person set
    them themselves), else `leave_approver_invalid`. Not sent: the Employee's own leave approver when it is one on
    record, else none (Frappe HR decides)."""
    # OWNER-AGENT: the web path is looser: on the Desk the person may pick any leave approver Frappe HR's own check
    # lets through. Decide whether the Desk should get the same rule (a validate hook) or the phone the Desk's.
    from erpnext_drive_integrations.custom_hr import work_from_home
    on_record = work_from_home.approvers_on_record(employee)
    if not sent:
        found = default_approver(employee)
        return found if found in on_record else None
    if sent not in on_record:
        stop(Invalid('This leave approver is not yours on record. Leave it out to use yours.', 'leave_approver_invalid'))
    return sent


def default_approver(employee):
    """Frappe HR's own default for a new request, as its web form fills it (`get_leave_approver`): the Employee's leave
    approver, else the first leave approver of their department (Frappe HR's server does not fill it in itself)."""
    own = frappe.db.get_value('Employee', employee, 'leave_approver')
    if own:
        return own
    department = frappe.db.get_value('Employee', employee, 'department')
    if not department:
        return None
    first = frappe.get_all('Department Approver', filters={'parent': department, 'parentfield': 'leave_approvers'},
                           pluck='approver', order_by='idx asc', limit=1)
    return first[0] if first else None


def saved(write):
    """One save by Frappe HR as the person, its refusals with a code: `leave_changed` (changed meanwhile), `not_allowed`
    (no permission), `leave_refused` (Frappe HR's own rule: overlap, balance, blocked days; its sentence kept)."""
    try:
        return write()
    except (frappe.TimestampMismatchError, frappe.PermissionError, frappe.ValidationError) as error:
        # Unchanged: a refusal that already named its code (work from home's `wfh_*`, P174), and anything that is not
        # a rule's final word (read-only mode 503, a locked document, a rate limit: the phone tries again later).
        # DocumentLockedError is a 417 ValidationError too, yet passing: another save holds the document for now.
        if (frappe.local.response.get('code') or getattr(error, 'http_status_code', 417) not in (403, 417)
                or isinstance(error, frappe.DocumentLockedError)):
            raise
        frappe.clear_messages()  # the sentence once, with its code
        if isinstance(error, frappe.TimestampMismatchError):
            stop(Invalid('This leave request changed meanwhile. Read it again.', 'leave_changed'), frappe.TimestampMismatchError)
        if isinstance(error, frappe.PermissionError):
            stop(Invalid(str(error) or 'You are not allowed to do this. Ask HR.', 'not_allowed'), frappe.PermissionError)
        stop(Invalid(str(error) or 'Frappe HR did not accept this request.', 'leave_refused'))


def answer(doc):
    return {'name': doc.name, 'status': doc.get('status'), 'docstatus': doc.get('docstatus'),
            'modified': str(doc.get('modified')), 'leave_approver': doc.get('leave_approver'),
            'total_leave_days': doc.get('total_leave_days')}


def apply(payload, user):
    # OWNER-AGENT: whether asking for (and withdrawing) leave needs the key phone (presence.guard) or joins the
    # send-only token's calls (send_token.CALLS, with a late-signature kind). Default: neither, as on the web, where a
    # leave request is made on any signed-in device; the open app sends a kept request when signal returns.
    # OWNER-AGENT: confirm on the site that the Employee role creates, reads and writes only its own Leave Application
    # (Employee user permission); these calls rely on Frappe HR's permissions and add the own-employee rule on top.
    from erpnext_drive_integrations.custom_hr import app_settings
    if app_settings.value('leave_apply') != 'yes':
        stop(Invalid('Leave requests in the app are switched off by your company. Ask HR.', 'leave_apply_off'),
             frappe.PermissionError)
    employee, company = own_employee(user)
    try:
        values = fields(payload)
    except Invalid as error:
        stop(error)
    values['leave_approver'] = approver(values.get('leave_approver'), employee)
    doc = frappe.get_doc(dict(values, doctype=LEAVE, employee=employee, company=company, status=OPEN))
    # As the person: their permissions and Frappe HR's validation decide (no ignore_permissions).
    saved(doc.insert)
    return answer(doc)


def cancel(name, modified, user):
    employee, _company = own_employee(user)
    # Locked: the decision below and the discard see the same version (never a leave submitted meanwhile).
    doc = own_leave(name, employee, lock=True)
    from erpnext_drive_integrations.custom_hr import presence
    try:
        action = cancel_action(doc.get('docstatus'), doc.get('status'), modified, doc.get('modified'),
                               lambda sent, current: presence.same_value(sent, current, moment=True))
    except Invalid as error:
        stop(error, frappe.TimestampMismatchError if error.code == 'leave_changed' else None)
    if action == 'cancel':
        # Frappe HR's own way to withdraw a draft: discard (docstatus 2; its on_discard sets the status Cancelled).
        # Writing `status` directly would do nothing for an ordinary employee: it is at permission level 1.
        saved(doc.discard)
        doc.reload()
        if doc.get('docstatus') != 2 or doc.get('status') != CANCELLED:
            stop(Invalid('This leave request could not be withdrawn. Ask your leave approver or HR.', 'leave_refused'))
    return dict(answer(doc), already=action == 'already')


def mine(user, start=0, limit=50):
    """The person's own Leave Applications, newest first, `limit` (1 to PAGE_MAX) from `start`; `more` when the page
    is full (there may be older ones)."""
    employee, _company = own_employee(user)
    start, limit = max(0, frappe.utils.cint(start)), min(PAGE_MAX, max(1, frappe.utils.cint(limit) or 50))
    names = LIST_FIELDS + [f for f in WFH_FIELDS if frappe.get_meta(LEAVE).has_field(f)]
    rows = frappe.get_list(LEAVE, filters={'employee': employee}, fields=names,
                           order_by='from_date desc, creation desc, name desc', limit_start=start, limit_page_length=limit)
    return {'requests': rows, 'start': start, 'limit': limit, 'more': len(rows) >= limit}
