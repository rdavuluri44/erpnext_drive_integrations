"""HR's everyday work for other people from the key phone (P2xx; the developer's R29, 14 December 2026).

HR (HR Manager, HR User: `hr` of the start answer) asks for leave for an employee and withdraws or cancels it, marks
or corrects an office employee's day, and changes an employee's emergency contact and addresses. Every call runs as
the signed-in HR person (no `ignore_permissions` on the business document), so Frappe HR's own permissions and rules
decide again, exactly as on the Desk. What these calls add:

- **HR only, never one's own record** (`not_allowed`, `own_record`): one's own leave is the person's own path (P237);
- **a signed decision** (`presence.guard('approve')`, P217): the key phone, one fingerprint, `X-Signed-Decision`;
- **a reason** of 5 to 1,000 characters, written with the act in the Activity Log;
- **once per request ID** (`request_log.once`, in custom_hr/api.py);
- **never over newer data**: a change of an existing document sends the `modified` it showed (`changed`);
- **the field rules stay** (owner, 1 December 2026): a field worker's attendance comes only from the site's marking
  and its approvals (`guards.validate_attendance`; a rejected day only through the exception's `record_day`, behind
  the owner's switch). These calls refuse a field worker first, in words (`field_managed`), and the guard still
  decides at the save;
- **payroll done, fail closed** (money): a day a submitted Salary Slip covers is never marked, corrected, asked for or
  cancelled here (`payroll_done`) until the owner says otherwise;
- **what was saved is what was asked**: a day Frappe HR saved with another status is refused (`status_changed`);
- **safe fields only** on the Employee: CONTACT_FIELDS. Never bank, pay, salary, role, user or status. The mobile
  number and the personal mail (owner's answers Q3 and Q13 on #383, 15 December 2026): HR may change them; a mobile
  another active Employee already has is refused (`mobile_taken`: one number, one person, compared by its last ten
  digits as `work_from_home.same_human` does), and a changed mobile is no longer verified (the number check compares
  the number on record, `phone_app.number_check.verified`), so the person verifies the new number at once;
- **never the owner's records** (Q10): an employee who is one of the owners named in `custom_hr_owners` (by
  `same_human`) is refused (`owner_record`);
- **HR's attendance marking is the owner's switch** (Q4): `hr_attendance_on_phone`, no by default (`hr_attendance_off`);
  Work From Home only on a day of an approved work-from-home request (P174, `wfh_not_approved`);
- **leave balances** (Q5): `leave_allocate` makes and submits a Leave Allocation as HR; Frappe HR's own rules decide
  (overlap, the leave type's limits);
- **made offline** (Q8): a write the phone sent late (its fingerprint older than `decision_signature_seconds`) says
  "made offline at <time>" in its Activity Log line and its answer (`made_offline_at`).

The rules that need no Frappe (`leave_fields`, `allocation_fields`, `day`, `status_of`, `reason_of`, `contact_changes`,
`tail`, `leave_step`) are tested on their own (tests/test_custom_hr_hr_writes.py).
"""
import json
import re
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

import frappe

LEAVE = 'Leave Application'
ALLOCATION = 'Leave Allocation'
ADJUSTMENT = 'Leave Adjustment'
ATTENDANCE = 'Attendance'
EMPLOYEE = 'Employee'
OPEN, CANCELLED = 'Open', 'Cancelled'
REASON_MIN, REASON_MAX = 5, 1000
DESCRIPTION_MAX = 2000
# The statuses HR may mark for an office employee (owner's answer Q4 on #383): On Leave comes only from an approved
# leave; Work From Home only on an approved work-from-home day (`wfh_approved`).
STATUSES = ('Present', 'Absent', 'Half Day', 'Work From Home')
WFH = 'Work From Home'
# The Employee fields HR may change from the phone, with their longest value. The mobile and the personal mail: the
# owner's answer Q3 on #383 (15 December 2026).
CONTACT_FIELDS = {'person_to_be_contacted': 140, 'emergency_phone_number': 140, 'relation': 140,
                  'current_address': 1000, 'permanent_address': 1000, 'cell_number': 20, 'personal_email': 140}
MOBILE, MAIL = 'cell_number', 'personal_email'
# The owner-only switch for HR marking and correcting days from the phone (Q4), no by default.
MARK_SWITCH = 'hr_attendance_on_phone'
ALLOCATION_MAX_DAYS = 366
ACTIVITY = 'hr-phone'


class Invalid(ValueError):
    def __init__(self, message, code='hr_invalid'):
        super().__init__(message)
        self.code = code


# ---------- the rules (no Frappe) ----------

def _date(value, name):
    if value in (None, ''):
        return None
    try:
        return date.fromisoformat(str(value)).isoformat()
    except ValueError:
        raise Invalid(f'The date {name} cannot be read. Update the app.')


def _yes(value):
    return value in (1, True) or str(value).strip().lower() in ('1', 'true', 'yes')


def reason_of(value):
    """HR's reason for the act, trimmed: 5 to 1,000 characters (`reason_needed`, `reason_too_long`)."""
    text = str(value or '').strip() if isinstance(value, (str, type(None))) else None
    if text is None:
        raise Invalid('The reason cannot be read. Update the app.')
    if len(text) < REASON_MIN:
        raise Invalid('Say why, in at least 5 characters.', 'reason_needed')
    if len(text) > REASON_MAX:
        raise Invalid('Keep the reason under 1,000 characters.', 'reason_too_long')
    return text


def leave_fields(payload):
    """The Leave Application fields HR may set for an employee, checked: kind, first and last day, a half day (its day
    within the leave), the leave's own description, an optional leave approver. Frappe HR checks the rest."""
    if not isinstance(payload, dict):
        raise Invalid('The request cannot be read. Update the app.')
    out = {}
    for name in ('leave_type', 'leave_approver', 'description'):
        value = payload.get(name)
        if value in (None, ''):
            continue
        if not isinstance(value, str):
            raise Invalid(f'The field {name} cannot be read. Update the app.')
        out[name] = value.strip()
    if not out.get('leave_type'):
        raise Invalid('Choose the kind of leave.', 'leave_type_needed')
    if len(out.get('description') or '') > DESCRIPTION_MAX:
        raise Invalid(f'The leave\'s reason is longer than {DESCRIPTION_MAX} characters.')
    start, end = _date(payload.get('from_date'), 'from_date'), _date(payload.get('to_date'), 'to_date')
    if not start or not end:
        raise Invalid('Choose the first and the last day.', 'leave_dates_needed')
    if end < start:
        raise Invalid('The last day is before the first day.', 'leave_dates_invalid')
    out.update(from_date=start, to_date=end, half_day=1 if _yes(payload.get('half_day')) else 0)
    if out['half_day']:
        half = _date(payload.get('half_day_date'), 'half_day_date') or (start if start == end else None)
        if not half or not start <= half <= end:
            raise Invalid('Choose the half day within the leave.', 'leave_dates_invalid')
        out['half_day_date'] = half
    return out


def day(value, today):
    """The attendance day as YYYY-MM-DD, never after [today] (`day_invalid`)."""
    found = _date(value, 'attendance_date')
    if not found:
        raise Invalid('Choose the day.', 'day_invalid')
    if found > today:
        raise Invalid('A day in the future cannot be marked.', 'day_invalid')
    return found


def status_of(value):
    if value not in STATUSES:
        raise Invalid('Choose Present, Absent, Half Day or Work From Home.', 'status_unknown')
    return value


def contact_changes(values, current):
    """The contact fields that change: only CONTACT_FIELDS, as text, trimmed, within their length; a field sent empty
    is cleared. Refused: another field (`field_not_allowed`), a value that is no text. Empty: nothing to change."""
    if not isinstance(values, dict) or not values:
        raise Invalid('Nothing to change was sent. Update the app.')
    out = {}
    for name, value in values.items():
        if name not in CONTACT_FIELDS:
            raise Invalid('Only the emergency contact and the addresses can be changed here.', 'field_not_allowed')
        if value is None:
            value = ''
        if not isinstance(value, str):
            raise Invalid(f'The field {name} cannot be read. Update the app.')
        value = value.strip()
        if len(value) > CONTACT_FIELDS[name]:
            raise Invalid(f'The field {name} is longer than {CONTACT_FIELDS[name]} characters.', 'too_long')
        if name == MOBILE and value and not (re.fullmatch(r'[+0-9 ()-]+', value)
                                             and 10 <= sum(ch.isdigit() for ch in value) <= 15):
            raise Invalid('The mobile number needs 10 to 15 digits.', 'mobile_invalid')
        if name == MAIL and value and not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', value):
            raise Invalid('The mail address cannot be used. Check it.', 'email_invalid')
        if value != (current.get(name) or '').strip():
            out[name] = value
    return out


def tail(number):
    """A mobile number's last ten digits, the rule `work_from_home._tail` matches people by; None under ten digits."""
    digits = ''.join(ch for ch in str(number or '') if ch.isdigit())
    return digits[-10:] if len(digits) >= 10 else None


def allocation_fields(payload):
    """The Leave Allocation fields HR sets (Q5): the kind of leave, the period (first and last day), the days given
    (more than 0, at most ALLOCATION_MAX_DAYS, halves allowed). Frappe HR checks the rest (overlap, the kind's limit)."""
    if not isinstance(payload, dict):
        raise Invalid('The request cannot be read. Update the app.')
    kind = payload.get('leave_type')
    if not isinstance(kind, str) or not kind.strip():
        raise Invalid('Choose the kind of leave.', 'leave_type_needed')
    start, end = _date(payload.get('from_date'), 'from_date'), _date(payload.get('to_date'), 'to_date')
    if not start or not end:
        raise Invalid('Choose the first and the last day of the period.', 'leave_dates_needed')
    if end < start:
        raise Invalid('The last day is before the first day.', 'leave_dates_invalid')
    given = payload.get('new_leaves_allocated')
    try:
        days = Decimal(str(given)) if not isinstance(given, bool) and given not in (None, '') else None
    except InvalidOperation:
        days = None
    if days is None or not days.is_finite() or days <= 0 or days > ALLOCATION_MAX_DAYS or (days * 2) % 1:
        raise Invalid(f'Give between half a day and {ALLOCATION_MAX_DAYS} days, in halves.', 'days_invalid')
    return {'leave_type': kind.strip(), 'from_date': start, 'to_date': end, 'new_leaves_allocated': float(days)}


def leave_step(docstatus, status):
    """What cancelling a leave does: 'already' (cancelled already: answered as done, so a lost answer's resend is no
    error), 'withdraw' (an Open draft: Frappe HR's discard), 'cancel' (submitted: Frappe's Cancel). A draft that is no
    longer Open (decided, not submitted) is refused `leave_decided`."""
    if docstatus == 2 or (docstatus == 0 and status == CANCELLED):
        return 'already'
    if docstatus == 1:
        return 'cancel'
    if status == OPEN:
        return 'withdraw'
    raise Invalid('This leave request was decided but not submitted. Ask its leave approver.', 'leave_decided')


# ---------- on a site ----------

def stop(error, exc=None):
    from erpnext_drive_integrations.custom_hr import service
    service.stop(str(error), error.code, exc or frappe.ValidationError)


def checked(fn, *args):
    try:
        return fn(*args)
    except Invalid as error:
        stop(error)


def require_hr():
    """The signed-in HR person, or `not_allowed`."""
    from erpnext_drive_integrations.custom_hr.access import is_hr, require_user
    user = require_user()
    if not is_hr(user):
        stop(Invalid('Only HR does this.', 'not_allowed'), frappe.PermissionError)
    return user


NO_READ = Invalid('You may not act for this person.', 'not_allowed')


def may_read(employee):
    """Frappe's read permission on the Employee first (owner's agent's review of #383, as #391), so nothing tells
    whether someone exists, is active, is HR's own or the owner's record: one refusal (`not_allowed`) for a missing
    record, one HR may not read, and an empty one."""
    may_read_doc(EMPLOYEE, employee)


def may_read_doc(doctype, name):
    """`may_read` for the document a call decides (an allocation, a leave, a day): read permission before any
    existence check, one refusal (`not_allowed`) for a missing, unreadable or empty name."""
    try:
        allowed = isinstance(name, str) and bool(name) and frappe.has_permission(doctype, 'read', doc=name)
    except frappe.DoesNotExistError:
        allowed = False
    if not allowed:
        frappe.clear_messages()
        stop(NO_READ, frappe.PermissionError)


def other_employee(employee, user):
    """(name, company) of the active employee HR acts for, read permission first (`may_read`); never HR's own record
    (`own_record`)."""
    may_read(employee)
    row = frappe.db.get_value(
        EMPLOYEE, employee, ['name', 'company', 'status', 'user_id'], as_dict=True)
    if not row or row.get('status') != 'Active':
        stop(Invalid('This employee is not found or not active.', 'not_found'), frappe.DoesNotExistError)
    not_own(row.get('name'), user)
    return row.get('name'), row.get('company')


def field_managed(employee):
    """A field worker: attendance only from the site's marking (guards.validate_attendance's own test)."""
    return bool(frappe.db.exists('Field Worker Assignment', {'employee': employee})
                or frappe.db.get_value(EMPLOYEE, employee, 'custom_field_attendance_required'))


FIELD_MANAGED = Invalid('This worker\'s attendance comes from the site\'s marking. Use Attendance exceptions.',
                        'field_managed')


def unchanged(sent, current):
    from erpnext_drive_integrations.custom_hr import presence
    if not presence.same_value(sent, current, moment=True):
        stop(Invalid('This changed meanwhile. Read it again.', 'changed'), frappe.TimestampMismatchError)


def saved(write):
    """One save by Frappe as HR; its refusals with a code: `changed`, `not_allowed` (no permission), `refused` (a rule
    of Frappe HR's, its sentence kept). Anything else (a lock, read-only mode) passes unchanged: the phone tries again."""
    try:
        return write()
    except (frappe.TimestampMismatchError, frappe.PermissionError, frappe.ValidationError) as error:
        if (frappe.local.response.get('code') or getattr(error, 'http_status_code', 417) not in (403, 417)
                or isinstance(error, frappe.DocumentLockedError)):
            raise
        frappe.clear_messages()
        if isinstance(error, frappe.TimestampMismatchError):
            stop(Invalid('This changed meanwhile. Read it again.', 'changed'), frappe.TimestampMismatchError)
        if isinstance(error, frappe.PermissionError):
            stop(Invalid(str(error) or 'You are not allowed to do this.', 'not_allowed'), frappe.PermissionError)
        stop(Invalid(str(error) or 'Frappe HR did not accept this.', 'refused'))


def offline_at():
    """Q8: when the phone made this write, if it was sent late (its fingerprint older than the signature window), else
    None (`presence.made_offline_at`)."""
    from erpnext_drive_integrations.custom_hr import presence
    return presence.made_offline_at()


def answered(values):
    """A write's answer, with `made_offline_at` when the phone sent it late (Q8)."""
    late = offline_at()
    return dict(values, made_offline_at=late) if late else values


def log(user, doctype, name, what, reason):
    late = offline_at()
    if late:
        what = f'{what} (phone says made offline at {late})'
    frappe.get_doc({'doctype': 'Activity Log', 'subject': f'{ACTIVITY}: {what} {name}'[:140],
                    'content': f'{what} {doctype} {name} by {user}: {reason}'[:2000], 'operation': '',
                    'status': 'Success', 'user': user, 'reference_doctype': doctype,
                    'reference_name': name}).insert(ignore_permissions=True)


def own(employee, user):
    """HR's own record under any account (`work_from_home.same_human`: the linked user, or a record matched by mail or
    mobile), so an unlinked or second record of HR's own is refused too."""
    # Owner's answer Q13 on #383: a mobile match alone counts; a mobile is one person's (`mobile_taken`).
    from erpnext_drive_integrations.custom_hr import work_from_home
    return bool(user and employee and work_from_home.same_human(user, employee))


def owners_record(employee):
    """Q10: the employee is the owner (P398, ownership.py; any of their accounts, by
    `work_from_home.same_human`)."""
    from erpnext_drive_integrations.custom_hr import ownership, work_from_home
    return bool(employee) and any(work_from_home.same_human(user, employee) for user in ownership.users())


def not_own(employee, user):
    if own(employee, user):
        stop(Invalid('This is your own record, or your Employee record shares its mobile or mail. Another HR person can '
                     'do this.',
                     'own_record'), frappe.PermissionError)
    if owners_record(employee):
        stop(Invalid('This is the owner\'s record. HR does not change it.', 'owner_record'), frappe.PermissionError)


def moved_from(doc):
    """{employee, user, by} of the record that this new employee record continues (administrators.TransferKeepsAccount); None outside a
    transfer to another company."""
    moved = getattr(getattr(frappe, 'local', None), 'personal_transfer', None)
    return moved if moved and doc.is_new() else None


def mobile_taken(employee, number, same=None):
    """Q13: another active Employee has this mobile (its last ten digits): one number belongs to one person. `same`: the record this
    one continues (a transfer to another company), which is the same person."""
    # ponytail: reads every active employee's mobile; a cell_number index (or a stored tail) when there are many thousands.
    mine = tail(number)
    return bool(mine) and any(tail(other.get(MOBILE)) == mine and other.get('name') != (same or employee) for other in frappe.get_all(
        EMPLOYEE, filters={'status': 'Active', 'name': ['!=', employee]}, fields=['name', MOBILE]))


MOBILE_TAKEN = Invalid('Another active employee has this mobile number. One number belongs to one person.', 'mobile_taken')


MAIL_TAKEN = Invalid('Another employee or user already has this mail address. One address belongs to one person.',
                    'mail_taken')
SIGN_IN_MAIL = Invalid('This mail belongs to an existing sign-in; link that sign-in to the employee first.', 'mail_taken')
CHANGED_NOTICE = ('Your contact details were changed',
                  'Your contact details in the company system were changed by HR. If you did not ask for this, tell HR '
                  'at once.')


def mail_taken(employee, user, mail, same=None):
    """M2 (the MD's no-duplication rule): another active Employee has this address as its personal or company mail,
    or a User other than the employee's own has it ('sign_in': link that sign-in first); compared without case."""
    # ponytail: reads every active employee's mails, as mobile_taken.
    mine = str(mail or '').strip().lower()
    if not mine:
        return False
    for other in frappe.get_all(EMPLOYEE, filters={'status': 'Active', 'name': ['!=', employee]},
                                fields=['name', MAIL, 'company_email']):
        if other.get('name') != (same or employee) and mine in {str(other.get(f) or '').strip().lower() for f in (MAIL, 'company_email')}:
            return True
    if any(name != user for name in frappe.get_all('User', filters={'email': mine}, pluck='name')):
        return 'sign_in'
    return False


def one_number_one_person(doc, method=None):
    """Employee, validate (MD's rule "no duplication allowed", Q13 on #383): every path (the Desk, an import, the phone)
    refuses a mobile another active Employee has, by its last ten digits, and a personal mail another active employee
    or another user has (`mail_taken`); checked only when the mobile or mail changes, or the record becomes Active, so
    older records are not blocked on other edits."""
    # ponytail: two saves at the same moment can both pass (no lock, no unique index), and frappe.db.set_value skips
    # this hook; a stored, unique last-ten-digits column would close both if that ever happens.
    same = (moved_from(doc) or {}).get('employee')
    active = doc.get('status') == 'Active'
    revived = active and doc.has_value_changed('status')
    number = doc.get(MOBILE)
    if number and active and (revived or doc.has_value_changed(MOBILE)) and mobile_taken(doc.name, number, same):
        stop(MOBILE_TAKEN)
    mail = doc.get(MAIL)
    taken = mail and active and (revived or doc.has_value_changed(MAIL)) and mail_taken(doc.name, doc.get('user_id'), mail, same)
    if taken:
        stop(SIGN_IN_MAIL if taken == 'sign_in' else MAIL_TAKEN)


def tell_contact_changed(doc, method=None):
    """Employee, validate (M2 of the review of #383): a changed mobile or personal mail is told to the person at their
    old addresses (old personal mail, company mail, their user's mail), so a change they did not ask for is seen. No new
    value, no name, no reason. Not when the person changes their own record, nor at install, migrate or patch. The mail
    is queued with the save (rolled back with it)."""
    flags = frappe.flags
    before = doc.get_doc_before_save() if hasattr(doc, 'get_doc_before_save') else None
    if (not before or flags.get('in_install') or flags.get('in_migrate') or flags.get('in_patch')
            or not (doc.has_value_changed(MOBILE) or doc.has_value_changed(MAIL))
            or (doc.get('user_id') and doc.get('user_id') == frappe.session.user)):
        return
    to = {str(m).strip().lower() for m in (before.get(MAIL), before.get('company_email'),
                                            doc.get('user_id') and frappe.db.get_value('User', doc.get('user_id'), 'email'))
          if m and '@' in str(m)}
    if to:
        try:
            frappe.sendmail(recipients=sorted(to), subject=CHANGED_NOTICE[0], message=CHANGED_NOTICE[1], delayed=True)
        except Exception as error:  # noqa: BLE001 - the notice never stops the save (review of #383, 6); the error is logged
            from erpnext_drive_integrations.custom_hr import request_log
            if request_log.undone(error):   # the save was undone: it does not go on
                raise
            frappe.log_error(title='hr-phone: contact change notice not queued')


def maker_never_approves(doc, method=None):
    """Leave Application, validate and before submit (Q11 on #383): the person who made a leave for someone else
    never approves it, on the Desk either (the phone's `approval_decide` refuses it first). Only a move to Approved
    (or submitting it Approved) by the document's owner who is not the employee's own user."""
    from erpnext_drive_integrations.notifications import approvals
    if (doc.get('status') != 'Approved' or (method != 'before_submit' and not doc.has_value_changed('status'))
            or _setup_work()):  # M3: an import is checked; installs, migrations, patches and Administrator are not
        return
    if approvals.raised_for_someone(doc, frappe.session.user):
        stop(Invalid('You asked for this leave for them, so someone else approves it.', 'raised_by_you'),
             frappe.PermissionError)


YOUR_OWN_APPROVAL = Invalid('You are their leave approver. Ask another approver to be set first, or let the person ask '
                            'themselves.', 'you_are_their_approver')


def not_their_approver(doc, method=None):
    """Leave Application, validate (M1 of the review of #383): nobody (HR, a project manager) makes a leave for someone
    whose leave approver they are, on any path, since they would then decide their own request."""
    user = frappe.session.user
    if (doc.is_new() and not _setup_work() and doc.get('leave_approver') == user
            and frappe.db.get_value(EMPLOYEE, doc.get('employee'), 'user_id') != user):
        stop(YOUR_OWN_APPROVAL, frappe.PermissionError)


def _setup_run():
    """An install, a migration or a patch running (not the Administrator or a scheduled job)."""
    flags = frappe.flags
    return bool(flags.get('in_install') or flags.get('in_migrate') or flags.get('in_patch'))


def _setup_work():
    """Installs, migrations, patches and the Administrator: not people deciding (M3: an import is checked)."""
    flags = frappe.flags
    return bool(flags.get('in_install') or flags.get('in_migrate') or flags.get('in_patch')
                or frappe.session.user in ('Administrator', None))


def marking_on():
    """Q4: the owner's switch for HR marking and correcting days from the phone (no by default)."""
    from erpnext_drive_integrations.custom_hr import presence
    if presence.setting(MARK_SWITCH) != 'yes':
        stop(Invalid('Marking days on the phone is switched off by the owner. Use the Attendance screen on the computer.',
                     'hr_attendance_off'), frappe.PermissionError)


def wfh_approved(employee, day_, status):
    """Q4: Work From Home only on a day of an approved work-from-home request (P174's records)."""
    from erpnext_drive_integrations.custom_hr import work_from_home
    if status == WFH and not work_from_home.approved_day(employee, day_):
        stop(Invalid('This day has no approved work-from-home request, so it cannot be marked Work From Home.',
                     'wfh_not_approved'))


PAYROLL_DONE = Invalid('Payroll for these days is done (a submitted salary slip covers them), so they are not changed '
                       'here. Ask the owner.', 'payroll_done')


def payroll_done(employee, first, last=None, locked=False):
    """A submitted Salary Slip of the employee covers a day from [first] to [last] (money: fail closed). `locked`: the
    newest committed slips (`_locked`), for a write that may have waited for a lock since its first read."""
    # Owner's answers Q9 and Q14 on #383: refused once a submitted slip covers the day (the pay is put right in the next
    # payroll); a draft slip does not block.
    covering = {'employee': employee, 'docstatus': 1, 'start_date': ['<=', str(last or first)], 'end_date': ['>=', str(first)]}
    return bool(_locked('Salary Slip', covering, ['name']) if locked else frappe.db.exists('Salary Slip', covering))


def not_paid(employee, first, last=None):
    if payroll_done(employee, first, last, locked=True):
        stop(PAYROLL_DONE)


def kept_status(doc, asked):
    """The status Frappe HR saved; refused (`status_changed`, the whole request rolls back) when it is not the one HR
    asked for (HRMS may turn a day into On Leave or Half Day)."""
    doc.reload()
    if doc.get('status') != asked:
        stop(Invalid(f'The company system saved this day as {doc.get("status")}, not {asked}, so nothing was changed. '
                     'Read the person again.', 'status_changed'))
    return doc.get('status')


def parsed(value):
    try:
        return frappe.parse_json(value) if isinstance(value, str) else value
    except ValueError:
        stop(Invalid('The request cannot be read. Update the app.'))


# Each write is a signed decision (P217): the key phone, the fingerprint, guarded first (tests/test_presence_gates.py).
# A late resend (past `decision_signature_seconds`, within `decision_resend_hours`) of a change is judged against the
# document's `modified` the phone sent (`presence.decides` without a field: `stale_check` compares `modified`). A
# create overwrites no document: it is named `protective` so its late resend passes; `request_log.once` answers a
# repeat with the first answer, and Frappe HR's own rules (overlap, a day recorded already) decide again at the insert.
# Owner's answers Q8 and Q12 on #383: confirmed (24 hours, the same request ID, never two).

def leave_apply(employee, payload, reason):
    from erpnext_drive_integrations.custom_hr import presence
    presence.decides(EMPLOYEE, employee, protective=True)
    presence.guard('approve')
    return ask_leave(require_hr(), employee, parsed(payload), reason)


def ask_leave(user, employee, payload, reason):
    """HR asks for a leave for someone, after the guard of its caller (`leave_apply`; P416, attendance_closing.enter)."""
    employee, company = other_employee(employee, user)
    values = checked(leave_fields, payload)
    why = checked(reason_of, reason)
    not_paid(employee, values['from_date'], values['to_date'])
    from erpnext_drive_integrations.custom_hr import work_from_home
    on_record = work_from_home.approvers_on_record(employee)
    sent = values.get('leave_approver')
    if sent and sent not in on_record:
        stop(Invalid('This leave approver is not the employee\'s on record. Leave it out to use theirs.',
                     'leave_approver_invalid'))
    if not sent:
        theirs = frappe.db.get_value(EMPLOYEE, employee, 'leave_approver')
        values.pop('leave_approver', None)
        if theirs in on_record:
            values['leave_approver'] = theirs
    if values.get('leave_approver') == user:
        stop(YOUR_OWN_APPROVAL, frappe.PermissionError)  # M1, in its own words; not_their_approver on every path
    doc = frappe.get_doc(dict(values, doctype=LEAVE, employee=employee, company=company, status=OPEN))
    saved(doc.insert)  # as HR: Frappe HR's permissions and rules (balance, overlap, blocked days) decide
    log(user, LEAVE, doc.name, 'leave asked for', why)
    return answered({'name': doc.name, 'status': doc.get('status'), 'docstatus': doc.get('docstatus'),
                     'modified': str(doc.get('modified')), 'total_leave_days': doc.get('total_leave_days')})


def leave_allocate(employee, payload, reason):
    """Q5: HR gives an employee days of a kind of leave for a period: a Leave Allocation made and submitted as HR, so
    Frappe HR's permissions and rules (an overlapping allocation, the kind's limits) decide. Not checked against payroll:
    an allocation changes no day a salary slip paid (owner's answer Q5 on #383)."""
    from erpnext_drive_integrations.custom_hr import presence
    presence.decides(EMPLOYEE, employee, protective=True)
    presence.guard('approve')
    user = require_hr()
    employee, company = other_employee(employee, user)
    values = checked(allocation_fields, parsed(payload))
    why = checked(reason_of, reason)
    marked = bool(rule_limit())  # every phone allocation while the rule is on: its later days are held to it too
    if marked and not migrated():
        stop(NOT_READY)  # deployed before migrate: fail closed, never an allocation outside the rule
    from erpnext_drive_integrations.custom_hr import service
    service.lock_employee(employee)  # two HR people at once wait here, so both never count the same total
    # The same counted total as the ledger rule: every day given to the employee in this period, every kind.
    pending = needs_second(counted(employee, values['from_date'], values['to_date']) + values['new_leaves_allocated'])
    doc = frappe.get_doc(dict(values, doctype=ALLOCATION, employee=employee, company=company,
                              **({WAITS: 1, PENDING: int(pending)} if marked else {WAITS: 0})))
    saved(doc.insert)  # as HR: Frappe HR's permissions and rules decide; `keep_second_mark` counts again (carried days)
    pending = bool(marked and doc.get(PENDING))
    if not pending:
        saved(doc.submit)
    what = f'leave given: {values["new_leaves_allocated"]:g} days of {values["leave_type"]}'
    log(user, ALLOCATION, doc.name, what + (', waiting for a second HR manager' if pending else ''), why)
    return answered({'name': doc.name, 'docstatus': doc.get('docstatus'), 'leave_type': values['leave_type'],
                     'new_leaves_allocated': doc.get('new_leaves_allocated'), 'pending_second': pending,
                     'modified': str(doc.get('modified')), 'from_date': values['from_date'], 'to_date': values['to_date']})


SECOND_SWITCH = 'leave_allocation_second_approver_days'
BUSY = Invalid("This employee's leave changed at the same moment. Try again.", 'try_again')


def desk_words(hook):
    """A Desk-facing hook (Opus review of #383, follow-up): a clash with another request at the same moment (MariaDB's
    deadlock or "Record has changed since last read", Frappe's QueryDeadlockError; or a lock wait timeout, its
    QueryTimeoutError: `request_log._busy`) reaches a person on the Desk as a
    plain sentence. On every call from the phone app (`request_log.native`: it sends `X-App-Version`; the signed
    decisions, `approval_decide` through `apply_workflow` included) it stays the raw error, so the phone's call answers
    "busy" or resends by itself, never a final refusal."""
    def wrapped(doc, method=None):
        from erpnext_drive_integrations.custom_hr import request_log
        try:
            return hook(doc, method)
        except request_log._busy():
            if request_log.native():
                raise
            stop(BUSY)
    wrapped.__name__, wrapped.__doc__, wrapped.__wrapped__ = hook.__name__, hook.__doc__, hook
    return wrapped


HR_MANAGER = 'HR Manager'


def rule_limit():
    """The owner's `leave_allocation_second_approver_days`; 0: off."""
    from erpnext_drive_integrations.custom_hr import presence
    return int(presence.setting(SECOND_SWITCH) or 0)


# Frappe HR 16.62 gives a month's earned leave unrounded (20 / 12): a sum of such days ends in a tail that is no day.
TAIL = 0.000001


def needs_second(days):
    """Q5 (the owner's agent on #383): more days than `leave_allocation_second_approver_days` (0: off) need a second,
    different HR Manager. `days` is the employee's counted total (`counted`) with the new days."""
    limit = rule_limit()
    return bool(limit) and float(days or 0) > limit + TAIL


def _shift(day, years):
    try:
        return day.replace(year=day.year + years)
    except ValueError:  # 29 February: the wider side (28 February back, 1 March forward)
        return day.replace(year=day.year + years, day=28) + timedelta(days=int(years > 0))


def window(from_date, to_date):
    """The window the limit is counted in (sixth and seventh Opus rechecks of #383): every 12 months that touch the
    allocation, from the earlier of its first day and its last day less a year plus a day, to the later of its last
    day and its first day plus a year less a day. Nobody can edit it (a Leave Period or a Fiscal Year can be); a yearly
    allocation starting on its leave year's first day does not pick up last year's or next year's; monthly ones add up
    whichever order they are made in."""
    first, last = date.fromisoformat(str(from_date)[:10]), date.fromisoformat(str(to_date)[:10])
    return (str(min(first, _shift(last, -1) + timedelta(days=1))),
            str(max(last, _shift(first, 1) - timedelta(days=1))))


def counted(employee, from_date, to_date):
    """The employee's days given so far that count towards the limit (Opus rechecks of #383): every positive Leave
    Ledger Entry, whatever its `transaction_type` (an allocation, a Leave Adjustment that allocates, anything Frappe
    HR adds later), of every kind of leave, whose period overlaps the rolling window (`window`) ending at `to_date`
    (carried-forward days too: on the safe side), and earned leave still to come. So 10 + 10 + 10 in
    separate short periods, or Casual 10 + Sick 10 + Privilege 10, need the second approver from the point the total
    is above the setting. Frappe HR deletes a cancelled document's entries, so they no longer count."""
    if not (from_date and to_date):
        return 0.0  # Frappe reports the missing date in its own words
    start, end = window(from_date, to_date)
    rows = _locked('Leave Ledger Entry', filters={
        'employee': employee, 'docstatus': 1,
        'from_date': ['<=', end], 'to_date': ['>=', start]}, fields=['leaves'])
    return (sum(float(row.get('leaves') or 0) for row in rows if float(row.get('leaves') or 0) > 0)
            + earned_to_come(employee, start, end))


def _locked(doctype, filters, fields, parent_doctype=None):
    """A locking read (eighth Opus recheck of #383, 1), taken after the employee's lock. At REPEATABLE READ a plain read
    answers from the snapshot the request took early, so two submits at the same moment would each count the old
    total; a locking read (`LOCK IN SHARE MODE`, as `request_log._earlier`) reads the newest committed rows, or with
    MariaDB's snapshot isolation is refused "Record has changed" (the request is rolled back). Every row Q5 counts is
    read this way. Frappe 16's `get_all` has no `for_update` (tried on the test ERPNext), hence plain SQL: the table,
    columns and operators are this module's own constants; only the values come from documents, as parameters.
    `parent_doctype` (a child table's, as `get_all` takes it) is accepted and not needed; any other keyword is a
    TypeError."""
    where, values = [], []
    for key, want in filters.items():
        op, value = want if isinstance(want, list) else ('=', want)
        if op not in ('=', '<=', '>='):
            raise ValueError(op)
        where.append(f'`{key}` {op} %s')
        values.append(value)
    columns = ', '.join(f'`{field}`' for field in fields)
    return frappe.db.sql(f'SELECT {columns} FROM `tab{doctype}` WHERE {" AND ".join(where)} LOCK IN SHARE MODE',
                         tuple(values), as_dict=True)


def _given_to(allocation):
    """The days given so far to one allocation (positive entries, carried-forward ones left out, as Frappe HR's
    `get_existing_leave_count`)."""
    return sum(float(row.get('leaves') or 0) for row in _locked('Leave Ledger Entry', filters={
        'transaction_type': ALLOCATION, 'transaction_name': allocation, 'docstatus': 1, 'is_carry_forward': 0},
        fields=['leaves']) if float(row.get('leaves') or 0) > 0)


def _annual(policy, leave_type):
    """A Leave Policy's `annual_allocation` for one kind of leave (as Frappe HR's `get_annual_allocation_from_policy`)."""
    if not policy:
        return 0.0
    return float(frappe.db.get_value('Leave Policy Detail', {'parent': policy, 'leave_type': leave_type},
                                     'annual_allocation') or 0)


def earned_to_come(employee, start, end):
    """Earned leave not given yet (fifth Opus recheck of #383, 1), for every submitted allocation of the employee that
    overlaps the window: its Earned Leave Schedule rows not attempted yet, and the failed ones not allocated yet (a
    retry gives them later); without a schedule, an earned-leave kind's policy `annual_allocation` minus what it has
    been given (Frappe HR's scheduler caps it there too)."""
    total = 0.0
    for row in _locked(ALLOCATION, filters={'employee': employee, 'docstatus': 1, 'from_date': ['<=', end],
                                                   'to_date': ['>=', start]},
                              fields=['name', 'leave_type', 'leave_policy']):
        schedule = _locked('Earned Leave Schedule', filters={'parent': row.get('name'), 'parenttype': ALLOCATION},
                                  fields=['number_of_leaves', 'attempted', 'failed', 'is_allocated'],
                                  parent_doctype=ALLOCATION)
        if schedule:
            total += sum(float(r.get('number_of_leaves') or 0) for r in schedule
                         if not r.get('attempted') or (r.get('failed') and not r.get('is_allocated')))
        elif row.get('leave_policy') and frappe.db.get_value('Leave Type', row.get('leave_type'), 'is_earned_leave'):
            total += max(_annual(row.get('leave_policy'), row.get('leave_type')) - _given_to(row.get('name')), 0)
    return total


def _lock(employee):
    """Two people at the same moment wait here (Opus recheck of #383, 4), so both never count the same total. The
    hooks' lock: the Employee row only, never refusing a former employee (`service.lock_employee` on the phone).
    Taken after the allocation's own row where there is one (Frappe locks it first when it saves or submits), and
    before the locking reads (`_locked`)."""
    if employee:
        frappe.db.sql('SELECT name FROM `tabEmployee` WHERE name=%s FOR UPDATE', (employee,))


def over(doc):
    """Whether an allocation's days take its employee's counted total above the setting."""
    if not (doc.get('from_date') and doc.get('to_date')):
        return False  # Frappe reports the missing date in its own words
    return needs_second(counted(doc.get('employee'), doc.get('from_date'), doc.get('to_date')) + _given(doc))


def _given(doc):
    """The days an allocation's submit writes to the ledger: the new days and the carried-forward ones."""
    return float(doc.get('new_leaves_allocated') or 0) + float(doc.get('unused_leaves') or 0)


# The mark of an allocation made on the phone while the rule is on (review of #383, 2), copied into an amendment and
# never taken off. Since the third Opus recheck the rule holds for every allocation, marked or not (the Desk works as
# the phone does); the mark stays as the record of where it was made.
WAITS = 'custom_waits_second_approver'
# A draft under the rule whose counted total is above the setting: the phone's waiting list reads only these (Opus
# recheck of #383, 5), so a draft amendment within the setting is not shown. Counted again at every save of a draft.
PENDING = 'custom_second_approver_pending'
ALLOCATION_FIELDS = [dict(fieldname=WAITS, label='Made on the phone under the second-approver rule', fieldtype='Check',
                          read_only=1, insert_after='new_leaves_allocated'),
                     dict(fieldname=PENDING, label='Waits for a second HR manager', fieldtype='Check', read_only=1,
                          no_copy=1, insert_after=WAITS)]
TOP_UP = Invalid('Leave days above the limit are not added to a given allocation, by "Allocate leaves" or a Leave '
                 'Adjustment. Cancel the allocation and amend it with the larger amount, so a second HR manager '
                 'approves it.', 'not_allowed')
NO_START = Invalid('Give these days with a start date inside the allocation.', 'not_allowed')
NO_ALLOCATION = Invalid('These leave days belong to no leave allocation.', 'not_found')
LOCKED_DRAFT = Invalid('Only the HR person who made this draft changes its days, kind of leave, period or employee. '
                       'Approve or reject it as it is.', 'not_allowed')
# What decides the days of an allocation: nobody but its owner changes them on a draft while the rule is on.
DECIDING = ('new_leaves_allocated', 'leave_type', 'from_date', 'to_date', 'employee', 'carry_forward')
# Set by an allocation's before_submit once its own check passed, cleared by its on_submit: the entries of that submit
# pass the ledger rule. Set by a Compensatory Leave Request's before_submit for its employee and kind (Frappe HR's
# `create_additional_leave_ledger_entry` marks nothing on the entry), cleared by its on_submit.
SUBMITTING = 'hr_phone_allocation_submitting'
COMP_OFF = 'hr_phone_comp_off_submitting'
# Set by a Leave Policy Assignment's before_submit once its own check passed, cleared by its on_submit: the allocations
# Frappe HR makes inside that submit pass (fourth Opus recheck of #383, 2 and 4).
ASSIGNMENT = 'hr_phone_assignment_submitting'
POLICY_ASSIGNMENT = 'Leave Policy Assignment'
ASSIGNMENT_MAKER = Invalid('These leave days are above the limit. Save the assignment; another HR manager submits it.',
                           'raised_by_you')
PANEL_MAKER = Invalid('These leave days are above the limit. Create this assignment by hand and save it; another HR '
                      'manager submits it.', 'raised_by_you')
LINKED = Invalid('A leave allocation is linked to a leave policy assignment only by that assignment. Leave the policy, '
                 'the assignment and the earned-leave schedule empty.', 'not_allowed')
FROM_ASSIGNMENT = Invalid('This allocation came from a leave policy assignment. Cancel the assignment and make a new '
                          'one.', 'not_allowed')
FORGED = Invalid('These leave days do not match their leave allocation (employee, kind of leave or dates). Open the '
                 'allocation again and retry.', 'not_allowed')
CHANGED_IT = Invalid('You changed this draft, so another HR manager approves it.', 'raised_by_you')
OWNER_CHANGED = Invalid('Who made this draft cannot be changed.', 'not_allowed')
ASSIGNMENT_DRAFT = Invalid('Only the HR person who made this assignment changes its policy, employee or dates. Submit it '
                           'as it is, or ask them.', 'not_allowed')
ASSIGNMENT_DECIDING = ('leave_policy', 'employee', 'assignment_based_on', 'leave_period', 'effective_from',
                       'effective_to', 'carry_forward')
MAKER_APPROVES = Invalid('You asked for these leave days, so another HR manager approves them.', 'raised_by_you')
NOT_READY = Invalid('Leave days cannot be given on the phone until the company system is updated. Ask the admin.',
                    'second_approver_not_ready')


def install():
    """The Leave Allocation's mark and the Employee's link stamp (#391) on install and every migrate, with the time
    the stamp started (STAMP_SINCE, the owner-only setting, written once and never moved by a later migrate);
    nothing when Frappe HR is not installed. The time goes into a settings version in the same step: on a new site
    Frappe saves every settings page before this runs, so a version without it is there already, and beside that one
    the time would count as written around the page (P403): not used, reported, and set again by every migrate."""
    if not frappe.db.exists('DocType', ALLOCATION):
        return
    from erpnext_drive_integrations.migrate_steps import own_fields
    own_fields({ALLOCATION: ALLOCATION_FIELDS, EMPLOYEE: LINK_FIELDS})
    from erpnext_drive_integrations.custom_hr import app_settings, presence
    if not presence.setting(STAMP_SINCE):
        since = str(frappe.utils.now())[:19]
        frappe.db.set_single_value('Phone App Settings', STAMP_SINCE, since)
        app_settings.record_version('Install or migrate', official={STAMP_SINCE: since})


def migrated():
    """Whether migrate made the Leave Allocation's fields (`install`)."""
    meta = frappe.get_meta(ALLOCATION)
    return meta.has_field(WAITS) and meta.has_field(PENDING)


def makers(doc):
    """Everyone who had a hand in a draft (Q6 review on #383: Frappe 16 lets an update rewrite `owner`, and no Version
    records it): its `owner`, and the stored `owner` and `modified_by`; every user with a Version row on it, whatever
    field they changed; and the user on our own server-written Activity Log line for an allocation made on the phone."""
    made, changed = _hands(doc)
    return made | changed


def _hands(doc):
    """`makers` in two parts: who made the draft (its owner, the stored owner, our Activity Log line's user) and who
    changed it (the stored `modified_by`, every Version row's user)."""
    doctype, name = doc.get('doctype') or ALLOCATION, doc.get('name')
    made, changed = {doc.get('owner')}, set()
    if name:
        stored = frappe.db.get_value(doctype, name, ['owner', 'modified_by'], as_dict=True) or {}
        made.add(stored.get('owner'))
        changed.add(stored.get('modified_by'))
        changed |= set(frappe.get_all('Version', filters={'ref_doctype': doctype, 'docname': name}, pluck='owner'))
        made |= {row.get('user') for row in frappe.get_all(
            'Activity Log', filters={'reference_doctype': doctype, 'reference_name': name}, fields=['user', 'subject'])
            if str(row.get('subject') or '').startswith(f'{ACTIVITY}: leave given')}
    keep = lambda users: {user for user in users if user and user not in ('Administrator', 'Guest')}  # noqa: E731
    return keep(made), keep(changed)


def is_maker(doc, user):
    """Whether `user` had a hand in the draft under any account (`makers`): one of them; a user who is an employee of
    one of them, or whose employee one of them is (`work_from_home.same_human`, both ways: a sign-in without an
    employee record whose login is a mail on the other's employee record). Never by the User's own `email` or
    `mobile_no` (#391, 17 December 2026: a user edits their own mobile; a copied number would make two people one)."""
    return bool(user) and any(_same_person(maker, user) for maker in makers(doc))


def _same_person(owner, user):
    if not user or not owner or user == owner:
        return bool(user and user == owner)
    from erpnext_drive_integrations.custom_hr import work_from_home
    return any(work_from_home.same_human(one, theirs) for one, other in ((user, owner), (owner, user))
               for theirs in frappe.get_all(EMPLOYEE, filters={'user_id': other}, pluck='name'))


def second_approver(doc, user, maker=MAKER_APPROVES):
    """An allocation's (or a Leave Policy Assignment's) second approver: an HR Manager who is not its maker
    (`raised_by_you`) and not the employee it gives days to, nor the owner's (`own_record`, `owner_record`)."""
    made, changed = _hands(doc)
    if user and any(_same_person(one, user) for one in made):
        stop(maker, frappe.PermissionError)
    if user and any(_same_person(one, user) for one in changed):
        stop(CHANGED_IT, frappe.PermissionError)  # changed it only: in its own words, the same code
    if HR_MANAGER not in frappe.get_roles(user):
        stop(Invalid('Only an HR manager approves leave days.', 'not_allowed'), frappe.PermissionError)
    not_own(doc.get('employee'), user)


@desk_words
def second_approver_only(doc, method=None):
    """Leave Allocation, before submit: any allocation whose counted total (`counted`) with its days is above the
    setting is submitted only by its second approver, on the phone and on the Desk alike (the Desk's own and a Leave
    Policy Assignment's included; within the setting they pass); installs, migrations, patches, the scheduler and the
    Administrator excepted, and a Compensatory Leave Request's own. Then the ledger entries of this submit pass the
    ledger rule (`SUBMITTING`)."""
    setattr(frappe.flags, SUBMITTING, None)  # a flag left by an earlier submit that failed never carries over
    if _setup_work() or not rule_limit() or _comp_off(doc):
        return
    if doc.get('leave_policy_assignment') and getattr(frappe.flags, ASSIGNMENT, None) == doc.get('leave_policy_assignment'):
        setattr(frappe.flags, SUBMITTING, doc.get('name'))  # made inside its assignment's submit: judged there
        return
    _lock(doc.get('employee'))
    if over(doc):
        second_approver(doc, frappe.session.user)
    setattr(frappe.flags, SUBMITTING, doc.get('name'))


@desk_words
def assignment_rule(doc, method=None):
    """Leave Policy Assignment, before submit (fourth Opus recheck of #383, 2 and 4): judged at the assignment. Its
    projected total is every policy detail's `annual_allocation` (an earned-leave kind at its full annual amount) plus
    `counted` over its effective period; above the setting, the assignment is submitted only by a second approver (its
    owner is the maker: "Save the assignment; another HR manager submits it."). Then the allocations Frappe HR makes
    inside this submit pass (`ASSIGNMENT`), and the scheduler's earned-leave additions later are exempt as setup work:
    their full amount was approved here. The Leave Control Panel submits assignments, so they pass here too."""
    setattr(frappe.flags, ASSIGNMENT, None)  # a flag left by an earlier submit that failed never carries over
    if _setup_work() or not rule_limit():
        return
    _lock(doc.get('employee'))
    projected = 0.0
    for row in _locked('Leave Policy Detail', filters={'parent': doc.get('leave_policy'), 'parenttype': 'Leave Policy'},
                              fields=['annual_allocation', 'leave_type'], parent_doctype='Leave Policy'):
        projected += float(row.get('annual_allocation') or 0)
        if doc.get('carry_forward') and frappe.db.get_value('Leave Type', row.get('leave_type'), 'is_carry_forward'):
            projected += _carried(doc.get('employee'), row.get('leave_type'), doc.get('effective_from'))
    if needs_second(counted(doc.get('employee'), doc.get('effective_from'), doc.get('effective_to')) + projected):
        second_approver(doc, frappe.session.user, PANEL_MAKER if _from_panel() else ASSIGNMENT_MAKER)
    setattr(frappe.flags, ASSIGNMENT, doc.get('name'))


def _carried(employee, leave_type, day):
    """The unused days Frappe HR would carry forward into an allocation from `day` (its own
    `get_carry_forwarded_leaves`, as the allocation's `set_total_leaves_allocated` uses)."""
    from hrms.hr.doctype.leave_allocation.leave_allocation import get_carry_forwarded_leaves
    return float(get_carry_forwarded_leaves(employee, leave_type, day, carry_forward=1) or 0)


def _from_panel():
    """Whether this request is Frappe HR's Leave Control Panel (`allocate_leave`, a document method call)."""
    form = getattr(frappe, 'form_dict', None) or {}
    return 'Leave Control Panel' in str(form.get('dt') or '') + str(form.get('docs') or '') + str(form.get('doctype') or '')


def assignment_draft(doc, method=None):
    """Leave Policy Assignment, validate (fifth Opus recheck of #383, 3): while the rule is on, nobody but a draft's
    owner changes what decides its days; setup work exempt."""
    before = doc.get_doc_before_save() if hasattr(doc, 'get_doc_before_save') else None
    _owner_kept(before, doc)
    if (before and before.get('docstatus') == 0 and rule_limit() and not _setup_work()
            and frappe.session.user != doc.get('owner')
            and any(str(before.get(key) or '') != str(doc.get(key) or '') for key in ASSIGNMENT_DECIDING)):
        stop(ASSIGNMENT_DRAFT, frappe.PermissionError)


def _owner_kept(before, doc):
    """A draft's `owner` is never changed (Frappe 16's update writes it, unrecorded), also while the setting is 0, so
    the rule cannot be sidestepped before it is turned on; setup work and the Administrator exempt."""
    if (before and before.get('docstatus') == 0 and not _setup_work()
            and str(before.get('owner') or '') != str(doc.get('owner') or '')):
        stop(OWNER_CHANGED, frappe.PermissionError)


def _schedule(doc):
    return [(str(r.get('allocation_date')), str(r.get('number_of_leaves'))) for r in (doc.get('earned_leave_schedule') or [])]


def assignment_links(doc, method=None):
    """Leave Allocation, before insert and validate (fifth Opus recheck of #383, 2): an allocation that sets
    `leave_policy_assignment`, `leave_policy` or `earned_leave_schedule` rows is made only inside that assignment's own
    approved submit (`ASSIGNMENT`), so nobody borrows an approved assignment's pass or its earned-leave exemption.
    Setup work exempt; while the rule is off, as before."""
    if _setup_work() or not rule_limit():
        return
    before = None if doc.get('__islocal') or method == 'before_insert' else (
        doc.get_doc_before_save() if hasattr(doc, 'get_doc_before_save') else None)
    old = before or {}
    changed = (str(old.get('leave_policy_assignment') or '') != str(doc.get('leave_policy_assignment') or '')
               or str(old.get('leave_policy') or '') != str(doc.get('leave_policy') or '')
               or _schedule(old) != _schedule(doc)) if before else bool(
        doc.get('leave_policy_assignment') or doc.get('leave_policy') or doc.get('earned_leave_schedule'))
    if changed and not (doc.get('leave_policy_assignment')
                        and getattr(frappe.flags, ASSIGNMENT, None) == doc.get('leave_policy_assignment')):
        stop(FROM_ASSIGNMENT if doc.get('leave_policy_assignment') and doc.get('amended_from') else LINKED,
             frappe.PermissionError)


def assignment_done(doc, method=None):
    """Leave Policy Assignment, on submit: its allocations are made; the next allocation is judged again."""
    setattr(frappe.flags, ASSIGNMENT, None)


def submitted(doc, method=None):
    """Leave Allocation, on submit: its entries are written; the next entry is judged again."""
    setattr(frappe.flags, SUBMITTING, None)


def _comp_off(doc):
    """Whether Frappe HR is writing a Compensatory Leave Request's days for this employee and kind right now."""
    return getattr(frappe.flags, COMP_OFF, None) == (doc.get('employee'), doc.get('leave_type'))


def comp_off_starts(doc, method=None):
    """Compensatory Leave Request, before submit: Frappe HR adds its days to an allocation of this employee and kind."""
    setattr(frappe.flags, COMP_OFF, (doc.get('employee'), doc.get('leave_type')))


def comp_off_done(doc, method=None):
    """Compensatory Leave Request, on submit: its days are written."""
    setattr(frappe.flags, COMP_OFF, None)


@desk_words
def keep_second_mark(doc, method=None):
    """Leave Allocation, validate: the mark is never taken off; while the rule is on, nobody but a draft's owner changes
    what decides its days (`DECIDING`; a save, or a save and submit at once); every draft is counted again (`PENDING`,
    the phone's waiting list)."""
    before = doc.get_doc_before_save() if hasattr(doc, 'get_doc_before_save') else None
    if before and before.get(WAITS) and not doc.get(WAITS) and not _setup_work():
        stop(Invalid('This leave allocation is under the second-approver rule.', 'not_allowed'), frappe.PermissionError)
    _owner_kept(before, doc)
    if (before and before.get('docstatus') == 0 and rule_limit() and not _setup_work()
            and frappe.session.user != doc.get('owner')
            and any(str(before.get(key) or '') != str(doc.get(key) or '') for key in DECIDING)):
        stop(LOCKED_DRAFT, frappe.PermissionError)
    if rule_limit():  # every draft, the Desk's too: the phone's waiting list reads it
        if doc.get('docstatus') == 0:
            _lock(doc.get('employee'))  # after the allocation's own row (Frappe's order), before the locking reads
            doc.set(PENDING, int(over(doc)))
        else:
            doc.set(PENDING, 0)


def refresh_pending(doc, method=None):
    """Leave Ledger Entry, after insert: the employee's drafts are counted again, so one that went above the setting
    later is on the waiting list (Opus recheck of #383, 5). A cancelled document's entries are deleted without hooks:
    a draft may then stay listed, and `allocation_decide` counts again."""
    if _setup_run() or not (rule_limit() and float(doc.get('leaves') or 0) > 0 and migrated()):
        return  # a migration, a patch or an install: nothing queued (an admin import or the scheduler still is)
    # After the commit, in the background: never holding other drafts' rows inside the writer's transaction.
    frappe.enqueue('erpnext_drive_integrations.custom_hr.hr_writes.recount_drafts', employee=doc.get('employee'),
                   enqueue_after_commit=True)


RECOUNT_TRIES = 3


def recount_drafts(employee, attempt=1):
    """The employee's drafts counted again (`refresh_pending`'s job, in the background, one transaction that the job
    commits): each under its own row's lock with a fresh count, never taking the Employee row. A deadlock or a lock
    wait timeout rolls it back and queues it again after the rollback, at most twice more (`attempt`); never during a
    migration, a patch or an install (it re-raises: a migration's own writes are never undone here)."""
    from erpnext_drive_integrations.custom_hr import request_log
    try:
        _recount(employee)
    except request_log._busy():
        if _setup_run():
            raise
        frappe.db.rollback()
        if attempt < RECOUNT_TRIES:
            frappe.enqueue('erpnext_drive_integrations.custom_hr.hr_writes.recount_drafts', employee=employee,
                           attempt=attempt + 1, enqueue_after_commit=True)


def _recount(employee):
    if not (rule_limit() and migrated()):
        return
    for name in frappe.get_all(ALLOCATION, filters={'employee': employee, 'docstatus': 0}, pluck='name'):
        row = frappe.db.get_value(ALLOCATION, name, ['name', 'employee', 'from_date', 'to_date', 'new_leaves_allocated',
                                                     'unused_leaves', 'docstatus', PENDING], as_dict=True, for_update=True)
        if row and row.get('docstatus') == 0:
            now = int(over(row))
            if now != int(row.get(PENDING) or 0):
                frappe.db.set_value(ALLOCATION, name, PENDING, now, update_modified=False)


def carry_second_mark(doc, method=None):
    """Leave Allocation, before insert: an amendment of a marked allocation is marked too (cancel and amend)."""
    if doc.get('amended_from') and frappe.db.get_value(ALLOCATION, doc.get('amended_from'), WAITS):
        doc.set(WAITS, 1)


@desk_words
def ledger_rule(doc, method=None):
    """Leave Ledger Entry, before insert: the one place every way of giving days passes (a submit, Frappe HR's "Allocate
    leaves" by the Desk or the REST method route, an update after submit, a Leave Adjustment). Every positive entry,
    whatever its `transaction_type`, that takes the employee's counted total (`counted`, over its allocation's period:
    a Leave Adjustment's through its `leave_allocation`; another kind's own period) above the setting is refused for
    everyone (`not_allowed`: larger amounts go through cancel and amend, so a second HR manager approves them), unless
    it is written by the submit of an allocation whose before_submit has just passed (`second_approver_only`) or by a
    Compensatory Leave Request. An entry whose allocation does not exist is refused (`not_found`). Expiries,
    reductions and cancellations take days away. Before migrate: only an entry above the setting is refused
    (`second_approver_not_ready`)."""
    if float(doc.get('leaves') or 0) <= 0 or _setup_work() or not rule_limit():
        return
    kind, name = doc.get('transaction_type'), doc.get('transaction_name')
    if kind == ALLOCATION:
        link = name
    elif kind == ADJUSTMENT:  # Frappe HR's Leave Adjustment: its allocation is its `leave_allocation`
        link = frappe.db.get_value(ADJUSTMENT, name, 'leave_allocation') if name else None
    else:  # anything else that gives days: its own period
        link = None
    period = frappe.db.get_value(ALLOCATION, link, ['name', 'employee', 'leave_type', 'from_date', 'to_date',
                                                    'leave_policy_assignment'], as_dict=True) if link else (
        None if kind in (ALLOCATION, ADJUSTMENT) else {'employee': doc.get('employee'), 'leave_type': doc.get('leave_type'),
                                                       'from_date': doc.get('from_date'), 'to_date': doc.get('to_date')})
    if not period:
        stop(NO_ALLOCATION, frappe.PermissionError)
    # Before any pass (sixth Opus recheck of #383, 1): the entry's employee and kind are its allocation's own, as stored
    # (a document method call sends the document from the browser, so `employee` could be another one's).
    if (str(doc.get('employee') or '') != str(period.get('employee') or '')
            or str(doc.get('leave_type') or '') != str(period.get('leave_type') or '')
            or (link and str(doc.get('to_date') or '9999')[:10] > str(period.get('to_date') or '')[:10])):
        stop(FORGED, frappe.PermissionError)  # and its dates within the allocation's (seventh recheck, 4)
    if link and str(doc.get('from_date') or '')[:10] < str(period.get('from_date') or '')[:10]:
        # "Allocate leaves" without a date writes today's: a future allocation's top-up, in its own words.
        stop(NO_START, frappe.PermissionError)
    employee = period.get('employee')
    _lock(employee)
    if _comp_off(doc):
        return
    if not needs_second(counted(employee, period.get('from_date'), period.get('to_date'))
                        + float(doc.get('leaves') or 0)):
        return
    if not migrated():
        stop(NOT_READY)
    if kind == ALLOCATION and getattr(frappe.flags, SUBMITTING, None) == link:
        return
    if kind == ALLOCATION and _approved_earned(link, float(doc.get('leaves') or 0)):
        return
    stop(FROM_ASSIGNMENT if period.get('leave_policy_assignment') else TOP_UP, frappe.PermissionError)


def _retrying():
    """Whether this request is Frappe HR's "Retry failed allocations" (the Leave Allocation form's `frappe.call` with
    `doc`: `run_doc_method`, `method` `retry_failed_allocations`)."""
    form = getattr(frappe, 'form_dict', None) or {}
    return form.get('method') == 'retry_failed_allocations' and 'run_doc_method' in str(form.get('cmd') or '')


def _approved_earned(allocation, leaves):
    """Frappe HR's earned-leave retry (`retry_failed_allocations`, that request only) of an allocation made by a
    submitted Leave Policy Assignment, of an earned-leave kind, while what it was given, this entry and its schedule
    rows not attempted yet stay within all its schedule rows (the amount approved at the assignment): a failed row is
    never given twice ("Allocate leaves" first, then the retry)."""
    if not _retrying():
        return False
    row = frappe.db.get_value(ALLOCATION, allocation, ['leave_policy_assignment', 'leave_type'], as_dict=True) or {}
    if not (row.get('leave_policy_assignment')
            and frappe.db.get_value(POLICY_ASSIGNMENT, row.get('leave_policy_assignment'), 'docstatus') == 1
            and frappe.db.get_value('Leave Type', row.get('leave_type'), 'is_earned_leave')):
        return False
    schedule = _locked('Earned Leave Schedule', filters={'parent': allocation, 'parenttype': ALLOCATION},
                              fields=['number_of_leaves', 'attempted'], parent_doctype=ALLOCATION)
    approved = sum(float(r.get('number_of_leaves') or 0) for r in schedule)
    to_come = sum(float(r.get('number_of_leaves') or 0) for r in schedule if not r.get('attempted'))
    return bool(schedule) and leaves > 0 and _given_to(allocation) + leaves + to_come <= approved + TAIL


def allocation_decide(name, decision, modified, reason):
    """Q5: a second HR Manager approves (submits) or rejects (Frappe's Discard: the draft is kept, cancelled, with the
    reason as a comment HR can read on the allocation) a leave allocation held for
    them (WAITS), as a signed decision with a reason; never its maker under any account (`raised_by_you`), never one's
    own or the owner's record."""
    from erpnext_drive_integrations.custom_hr import presence
    presence.decides(ALLOCATION, name)
    presence.guard('approve')
    user = require_hr()
    if decision not in ('approve', 'reject'):
        stop(Invalid('Choose approve or reject. Update the app.', 'decision_unknown'))
    may_read_doc(ALLOCATION, name)
    if not (isinstance(name, str) and name and frappe.db.exists(ALLOCATION, name)):
        stop(Invalid('This leave allocation is not found.', 'not_found'), frappe.DoesNotExistError)
    doc = frappe.get_doc(ALLOCATION, name, for_update=True)  # the allocation's row first, as Frappe's own submit
    _lock(doc.get('employee'))  # then the employee, before the locking reads
    doc.check_permission('read')
    why = checked(reason_of, reason)
    if doc.get('docstatus') == 0:
        waiting = over(doc)  # counted again: the stored mark may be stale either way
        if migrated() and int(waiting) != int(doc.get(PENDING) or 0):
            frappe.db.set_value(ALLOCATION, name, PENDING, int(waiting), update_modified=False)
    if doc.get('docstatus') != 0 or not waiting:
        stop(Invalid('This leave allocation is not waiting for a second HR manager.', 'not_pending'))
    second_approver(doc, user)
    unchanged(modified, doc.get('modified'))
    what = f'{doc.get("new_leaves_allocated"):g} days of {doc.get("leave_type")} for {doc.get("employee")}'
    if decision == 'approve':
        saved(doc.submit)
        log(user, ALLOCATION, doc.name, f'leave days approved: {what}', why)
    else:
        log(user, ALLOCATION, doc.name, f'leave days rejected: {what}', why)
        saved(doc.discard)  # kept, not deleted (HR research): Frappe's Discard, its write permission decides
        doc.add_comment('Comment', f'Rejected: {why}')  # HR can read why on the allocation (only HR reads allocations)
        if migrated():
            frappe.db.set_value(ALLOCATION, name, PENDING, 0, update_modified=False)
    return answered({'name': name, 'decision': decision, 'docstatus': 1 if decision == 'approve' else 2, 'reason': why})


def leave_cancel(name, modified, reason):
    from erpnext_drive_integrations.custom_hr import presence
    presence.decides(LEAVE, name)
    presence.guard('approve')
    user = require_hr()
    may_read_doc(LEAVE, name)
    if not (isinstance(name, str) and name and frappe.db.exists(LEAVE, name)):
        stop(Invalid('This leave request is not found.', 'not_found'), frappe.DoesNotExistError)
    doc = frappe.get_doc(LEAVE, name, for_update=True)
    doc.check_permission('read')
    not_own(doc.get('employee'), user)
    why = checked(reason_of, reason)
    step = checked(leave_step, doc.get('docstatus'), doc.get('status'))
    if step != 'already':
        unchanged(modified, doc.get('modified'))
        not_paid(doc.get('employee'), doc.get('from_date'), doc.get('to_date'))
        saved(doc.discard if step == 'withdraw' else doc.cancel)
        doc.reload()
        log(user, LEAVE, doc.name, 'leave withdrawn' if step == 'withdraw' else 'leave cancelled', why)
    return answered({'name': doc.name, 'status': doc.get('status'), 'docstatus': doc.get('docstatus'),
                     'modified': str(doc.get('modified')), 'already': step == 'already'})


def attendance_mark(employee, attendance_date, status, reason):
    from erpnext_drive_integrations.custom_hr import presence
    presence.decides(EMPLOYEE, employee, protective=True)
    presence.guard('approve')
    marking_on()
    user = require_hr()
    employee, company = other_employee(employee, user)
    when = checked(day, attendance_date, frappe.utils.nowdate())
    status = checked(status_of, status)
    why = checked(reason_of, reason)
    if field_managed(employee):
        stop(FIELD_MANAGED, frappe.PermissionError)
    wfh_approved(employee, when, status)
    from erpnext_drive_integrations.custom_hr import service
    service.lock_employee(employee)  # two HR people at once wait here
    not_paid(employee, when)
    existing = frappe.db.get_value(ATTENDANCE, {'employee': employee, 'attendance_date': when, 'docstatus': ['<', 2]},
                                   'name', for_update=True)
    if existing:
        frappe.local.response['attendance_record'] = existing
        stop(Invalid(f'This day already has an attendance record ({existing}). Correct that one.', 'attendance_exists'))
    doc = frappe.get_doc({'doctype': ATTENDANCE, 'employee': employee, 'attendance_date': when, 'status': status,
                          'company': company})
    saved(doc.insert)  # as HR: Frappe HR's permissions and guards.validate_attendance decide
    saved(doc.submit)
    kept = kept_status(doc, status)
    log(user, ATTENDANCE, doc.name, f'day marked {kept}', why)
    return answered({'name': doc.name, 'status': kept, 'attendance_date': when, 'docstatus': doc.get('docstatus')})


def attendance_correct(name, status, modified, reason):
    from erpnext_drive_integrations.custom_hr import presence
    presence.decides(ATTENDANCE, name)
    presence.guard('approve')
    marking_on()
    user = require_hr()
    may_read_doc(ATTENDANCE, name)
    if not (isinstance(name, str) and name and frappe.db.exists(ATTENDANCE, name)):
        stop(Invalid('This attendance day is not found.', 'not_found'), frappe.DoesNotExistError)
    old = frappe.get_doc(ATTENDANCE, name, for_update=True)
    old.check_permission('read')
    not_own(old.employee, user)
    status = checked(status_of, status)
    why = checked(reason_of, reason)
    if old.docstatus != 1:
        stop(Invalid('Only a submitted day can be corrected here.', 'not_submitted'))
    if old.get('custom_field_entry') or field_managed(old.employee):
        stop(FIELD_MANAGED, frappe.PermissionError)
    unchanged(modified, old.get('modified'))
    not_paid(old.employee, old.get('attendance_date'))
    if old.status == status:
        stop(Invalid('This day already has this status.', 'nothing_to_do'))
    wfh_approved(old.employee, old.get('attendance_date'), status)
    saved(old.cancel)  # Frappe's own correction: cancel, then the amended copy
    new = frappe.copy_doc(old)
    new.amended_from, new.status = old.name, status
    saved(new.insert)
    saved(new.submit)
    kept = kept_status(new, status)
    log(user, ATTENDANCE, new.name, f'day corrected {old.status} to {kept}', why)
    return answered({'name': new.name, 'amended_from': old.name, 'status': kept, 'docstatus': new.get('docstatus')})


def contact(employee):
    """The safe fields of an employee's record, read as HR (Frappe's read permission decides)."""
    user = require_hr()
    may_read(employee)
    doc = frappe.get_doc(EMPLOYEE, employee)
    doc.check_permission('read')
    is_own, is_owners = own(doc.name, user), owners_record(doc.name)
    linked = doc.get('user_id') or ''
    setter, how = link_setter(doc.name)
    others = sorted(set(frappe.get_all(EMPLOYEE, filters={'user_id': linked}, pluck='name')) - {doc.name}) if linked else []
    # #391 (reviews of 4e59b676 and 0b557e1a): what the HR Head checks before linking again, and whether they may
    # (any status, as `relink`).
    return dict({f: doc.get(f) or '' for f in CONTACT_FIELDS}, employee=doc.name,
                employee_name=doc.get('employee_name'), modified=str(doc.get('modified')),
                own=is_own, owner_record=is_owners, user_id=linked, linked_by=setter or '', link_source=how or '',
                link_counts=bool(linked) and link_counts(doc.name, linked),
                user_enabled=bool(linked) and bool(frappe.db.get_value('User', linked, 'enabled')),
                user_other_records=others,
                may_relink=bool(linked) and not is_own and not is_owners and trusted_linker(user))


# ---------- whose link of a staff record to its user counts (#391; owner, 17 December 2026, option (b)) ----------
#
# The owner's agent's review of 0b557e1a, 1 and 2: the link is stamped on the server (`stamp_link`, Employee validate:
# the linked value and who set it, in two read-only fields only the server writes); it counts only when the stamp
# equals today's `user_id` and the stamper is a trusted account: the Administrator, the owner, or one the owner named in
# `hr_link_trusted_users` (named accounts, never roles), enabled. A write that skips validate leaves a stale stamp and
# fails closed. Records that existed before the stamp (STAMP_SINCE) keep the history reading until re-linked;
# release_report lists them.

TRUSTED_USERS = 'hr_link_trusted_users'  # the owner's setting (app_settings): named accounts; empty by default
STAMP, STAMPED_BY = 'custom_user_link_stamp', 'custom_user_link_by'
STAMP_SINCE = 'hr_link_stamp_since'  # the owner-only setting: when the stamp was installed (set once by `install`)
LINK_FIELDS = [dict(fieldname=STAMP, label='User link as set', fieldtype='Data', read_only=1, no_copy=1,
                    insert_after='user_id', description='Written by the server when the User ID is set.'),
               dict(fieldname=STAMPED_BY, label='User link set by', fieldtype='Link', options='User', read_only=1,
                    no_copy=1, insert_after=STAMP)]
LINK_NOT_TRUSTED = Invalid('Only the HR Head or the admin links a staff record to its user.', 'not_allowed')
NO_USER_LINKED = Invalid('This staff record has no user linked. Ask the admin to set this person\'s user first.',
                        'no_user_linked')


def trusted_linker(user):
    """Whether a link [user] sets counts: the Administrator (since 27 December 2026 only commands on the server), the owner, who
    names the others, or an enabled account the owner named in `hr_link_trusted_users`."""
    if user == 'Administrator':
        return True
    if not user:
        return False
    from erpnext_drive_integrations.custom_hr import owner_rules, ownership, presence
    return ((user in set(presence.setting(TRUSTED_USERS) or ()) or owner_rules.among(user, ownership.users()))
            and bool(frappe.db.get_value('User', user, 'enabled')))


def stamp_link(doc, method=None):
    """Employee, validate (every save: the Desk, REST, an import, a job): when `user_id` changes the stamp becomes the
    new value and the session user; otherwise the stored stamp is kept, whatever was sent."""
    before = doc.get_doc_before_save() if callable(getattr(doc, 'get_doc_before_save', None)) else None
    old = before or {}
    changed = before is None or str(old.get('user_id') or '') != str(doc.get('user_id') or '')
    if changed:
        linked, moved = doc.get('user_id') or '', moved_from(doc)
        doc.set(STAMP, linked)
        # A transfer to another company takes the link along as it was set.
        doc.set(STAMPED_BY, (moved and moved['user'] == linked and moved['by'] or frappe.session.user) if linked else None)
    else:
        doc.set(STAMP, old.get(STAMP))
        doc.set(STAMPED_BY, old.get(STAMPED_BY))


RENAME_REFUSED = Invalid('This account is on the owner\'s list of accounts that link staff records, so it is not '
                        'renamed or deleted. Ask the owner to take it off the list first.', 'not_allowed')


def trusted_rename(doc, method=None, old=None, new=None, merge=False):
    """User, before rename (a merge too) and on trash: an account on the owner's `hr_link_trusted_users` is neither
    renamed, taken over by renaming another to its name, nor deleted, by anyone, the Administrator too (#391: a rename
    would carry the trust; owner's agent's review of b615fc88: a name left on the list after its account was renamed
    away or deleted would trust a new account made under that name). The owner takes it off the list first."""
    from erpnext_drive_integrations.custom_hr import presence
    names = {old, new} if old or new else {doc.get('name')}
    if names & set(presence.setting(TRUSTED_USERS) or ()):
        stop(RENAME_REFUSED, frappe.PermissionError)


def link_setter(employee):
    """(setter, how) of [employee]'s user link: `stamp`, its server stamp when it equals the value the record holds
    now; (None, `changed`) when the stamp holds another value or a newer write skipped it; for a record made before
    the stamp (STAMP_SINCE) with no stamp yet, its history: `history`, the newest Version that changed `user_id`, when
    it set today's value, else `maker`, the record's maker; a record made after it with no stamp: (None, `unstamped`);
    (None, None) when nothing is linked."""
    row = frappe.db.get_value(EMPLOYEE, employee, ['user_id', 'owner', 'creation', STAMP, STAMPED_BY],
                              as_dict=True) or {}
    linked = row.get('user_id')
    if not linked:
        return None, None
    if row.get(STAMP):
        return (row.get(STAMPED_BY), 'stamp') if row.get(STAMP) == linked else (None, 'changed')
    from erpnext_drive_integrations.custom_hr import presence
    since = presence.setting(STAMP_SINCE)
    if not since or str(row.get('creation') or '') >= str(since):
        return None, 'unstamped'
    for version in frappe.get_all('Version', filters={'ref_doctype': EMPLOYEE, 'docname': employee,
                                                      'data': ['like', '%"user_id"%']},
                                  fields=['owner', 'data'], order_by='creation desc'):
        try:
            data = json.loads(version.get('data') or '{}')
        except ValueError:
            continue
        change = next((c for c in data.get('changed') or () if isinstance(c, (list, tuple)) and len(c) >= 3
                       and c[0] == 'user_id'), None)
        if change is not None:
            return (version.get('owner'), 'history') if change[2] == linked else (None, 'changed')
    return row.get('owner'), 'maker'


def link_counts(employee, user):
    """Whether [employee]'s link to [user] counts: its setter (`link_setter`) is trusted now (`trusted_linker`) and is
    not [user] (a link to oneself never counts)."""
    setter, _how = link_setter(employee)
    return bool(setter) and setter != user and trusted_linker(setter)


def relink(employee, modified, reason, user_id=None):
    """The HR Head (a trusted linker who also holds an HR role: both are needed, owner's agent's review of b615fc88; an
    account without an HR role links in the Desk) stamps a staff record's link to its user again, from the key phone: the same
    user, stamped under their name (STAMP, STAMPED_BY), with a Comment and the Activity Log line. Any status (a Left
    record too, owner's agent, 17 December 2026); never their own record or an owner's. Written with the stamp fields
    only, so no other rule of the record runs again (ERPNext disables a Left employee's user at every save)."""
    from erpnext_drive_integrations.custom_hr import presence
    presence.decides(EMPLOYEE, employee)
    presence.guard('approve')
    user = require_hr()
    if not trusted_linker(user):
        stop(LINK_NOT_TRUSTED, frappe.PermissionError)
    may_read(employee)
    if not frappe.db.exists(EMPLOYEE, employee):
        stop(Invalid('This employee is not found.', 'not_found'), frappe.DoesNotExistError)
    not_own(employee, user)
    why = checked(reason_of, reason)
    doc = frappe.get_doc(EMPLOYEE, employee, for_update=True)
    unchanged(modified, doc.get('modified'))
    doc.check_permission('write')  # Frappe's write permission on the staff record decides
    linked = doc.get('user_id')
    if not linked:
        stop(NO_USER_LINKED)
    if str(user_id or '') != str(linked):  # the account the page showed (Opus review of 4e59b676, 2)
        stop(Invalid('This changed meanwhile. Read it again, then decide.', 'changed'), frappe.TimestampMismatchError)
    frappe.db.set_value(EMPLOYEE, employee, {STAMP: linked, STAMPED_BY: user})
    doc.add_comment('Comment', text=f'Link to its user set again by {user}. Reason: {why}')
    log(user, EMPLOYEE, employee, 'link set again', why)
    return answered({'employee': employee, 'user_id': linked})


def contact_save(employee, modified, values, reason):
    from erpnext_drive_integrations.custom_hr import presence
    presence.decides(EMPLOYEE, employee)
    presence.guard('approve')
    user = require_hr()
    employee, _company = other_employee(employee, user)
    why = checked(reason_of, reason)
    doc = frappe.get_doc(EMPLOYEE, employee, for_update=True)
    unchanged(modified, doc.get('modified'))
    changes = checked(contact_changes, parsed(values),
                      {f: doc.get(f) for f in CONTACT_FIELDS})
    if not changes:
        stop(Invalid('Nothing changed.', 'nothing_to_do'))
    if changes.get(MOBILE) and mobile_taken(employee, changes[MOBILE]):
        stop(MOBILE_TAKEN)  # before the save, in its own words; one_number_one_person decides on every other path
    taken = changes.get(MAIL) and mail_taken(employee, doc.get('user_id'), changes[MAIL])
    if taken:
        stop(SIGN_IN_MAIL if taken == 'sign_in' else MAIL_TAKEN)
    doc.update(changes)
    saved(doc.save)  # as HR: Frappe's write permission decides
    if MOBILE in changes or MAIL in changes:
        not_own(employee, user)  # the new mobile or mail must not make it HR's own or the owner's record (rolls back)
    log(user, EMPLOYEE, doc.name, 'contact changed: ' + ', '.join(sorted(changes)), why)
    # Q3: a changed mobile is not verified any more (number_check.verified compares the number on record): the person
    # verifies the new one with the number check.
    return answered({'employee': doc.name, 'modified': str(doc.get('modified')), 'changed': sorted(changes),
                     'number_check_needed': MOBILE in changes and bool(changes[MOBILE])})
