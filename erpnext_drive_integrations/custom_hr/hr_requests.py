"""HR's requests for other people from the key phone (Q6, agreed with the owner's agent on #383 as its own pull request).

HR (HR Manager, HR User) makes, for another employee, a Compensatory Leave Request (a day off for holiday work), an
Attendance Request (on duty, or work from home on approved days) or a Shift Assignment, as a draft; it is approved
(Frappe's Submit) or rejected (the draft kept, discarded with Frappe's Discard, the reason a Comment on
it); HR withdraws a draft (the one who asked for it) or the one who decides it cancels a submitted one. Every
call runs as the signed-in HR person (no `ignore_permissions` on the business document), so Frappe HR's own
permissions and rules (holidays worked, overlaps, the shift's limits) decide again, exactly as on the Desk. What these
calls add, the rules of #383 for HR's work for others:

- **HR only, never one's own record** (`not_allowed`, `own_record`, `work_from_home.same_human`: the linked user, or
  your Employee record shares its mobile or mail with it), and **never the owners' records** (`owner_record`, `custom_hr_owners`);
- **a signed decision** (`presence.guard('approve')`, P217): the key phone, one fingerprint, `X-Signed-Decision`;
- **a reason** of 5 to 1,000 characters, written with the act in the Activity Log;
- **once per request ID** (`request_log.once`, in custom_hr/api.py); a lost answer is resent by the phone for 24 hours;
- **never over newer data**: deciding or cancelling sends the `modified` it showed (`changed`);
- **who decides** (#391, P283, option (a), decided by the owner, 16 December 2026): a Compensatory Leave Request is
  decided by the person's leave approver on record, an Attendance Request by their shift request approver on record
  (`approvers`: Frappe HR's own fields, the Employee's, else their department's), and nobody else
  (`not_their_approver`); only when the person has none on record, HR (HR Manager, HR User). A Shift Assignment: HR.
  The maker who is the person's only approver on record may not ask for them (`you_are_their_approver`). This is the
  phone's decide; the Desk keeps Frappe's own Submit permission with the hooks below;
- **the maker never decides** (`raised_by_you`): the person who made a request, under any account (both ways), never
  approves or rejects it; a Compensatory Leave Request or an Attendance Request is never submitted by its maker on any
  path (the Desk, the list's bulk Submit, an import); a Shift Assignment made here is never submitted by its maker
  (the Desk's own shifts and the Shift Assignment Tool follow Frappe: the owner's choice to tighten);
- **rejected, withdrawn and cancelled requests are kept** with their reason (a Comment on the document and the
  Activity Log line); `hr_request_outcome` reads it back. A Comment is read as far as its document is (Frappe's
  `Comment.has_permission`): the employee can read why on a Compensatory Leave Request and an Attendance Request (the
  roles Employee and Employee Self Service read their own); on a Shift Assignment only with the role Employee
  (Employee Self Service has no read on it), else HR can read why. No permission is widened;
- **withdrawing** a waiting request: only the one who asked for it (under any account; `not_allowed`); cancelling an
  approved one, and every Desk Submit, Cancel or Discard of these two kinds wherever made (the owner, 17 December
  2026), only by the one who decides it (owner's agent's review of c15f519b, 3: no HR Manager by role); none is
  deleted;
- **the phone-made mark** (`custom_made_on_phone_by`, read-only, set by `make` only, backfilled at migrate from the
  Activity Log line, which stays as more evidence: `made_by`);
- **after the Opus review of Q6:** the maker is everyone who shaped the request (its owner, anyone who changed what it
  asks for in its Version log, who saved it last) under any account; on a waiting draft only its owner changes what it
  asks for (`owner_only_edits`); the person it is for never submits it (`own_record`); the rules of making one hold at
  every submit (`submit_rules`); Frappe's read permission on the Employee comes first in `make` (`not_allowed`); a
  locked document is the busy answer `in_progress`; the outcome is read from our own Activity Log line;
- **no duplication** (`duplicate`): one employee's request of a kind that overlaps another one not cancelled is refused;
  shifts follow Frappe HR's own HR Settings `allow_multiple_shift_assignments` (on: several shifts on one date allowed);
- **payroll done, fail closed** (`payroll_done`): no Attendance Request or Shift Assignment made, approved or cancelled
  on days a submitted Salary Slip covers (withdrawing or rejecting a draft changes no paid day). A day off for holiday
  work is not checked: it adds leave from after the worked days and changes no paid day (Frappe HR needs submitted
  attendance on those days anyway);
- **field workers stay with the site's marking** (`field_managed`): no Attendance Request for them;
- **work from home only on approved days** (`wfh_not_approved`, Q4 of #383): an Attendance Request "Work From Home" only
  when every day is a day of an approved work-from-home request.

Compensatory leave has no second-approver limit (the holidays worked cap it; Frappe HR checks them at the save).

The rules that need no Frappe (`fields_of`, `reason_of`, `step`, `overlaps`) are tested on their own
(tests/test_custom_hr_hr_requests.py).
"""
import json
import re
from datetime import date

import frappe

from erpnext_drive_integrations.custom_hr.hr_writes import (  # noqa: F401  (#383's helpers, one copy)
    ACTIVITY, EMPLOYEE, FIELD_MANAGED, HR_MANAGER, NO_READ, PAYROLL_DONE, REASON_MAX, REASON_MIN, Invalid, _date,
    _setup_work, _yes, checked, field_managed, log, may_read, not_own, other_employee, owners_record, parsed, reason_of,
    require_hr, stop, unchanged)
from erpnext_drive_integrations.custom_hr import hr_writes

COMP_OFF = 'Compensatory Leave Request'
ATTENDANCE_REQUEST = 'Attendance Request'
SHIFT = 'Shift Assignment'
KINDS = (COMP_OFF, ATTENDANCE_REQUEST, SHIFT)
# Each kind's first and last day (a Shift Assignment without an end runs on).
SPAN = {COMP_OFF: ('work_from_date', 'work_end_date'), ATTENDANCE_REQUEST: ('from_date', 'to_date'),
        SHIFT: ('start_date', 'end_date')}
ON_DUTY, WFH = 'On Duty', 'Work From Home'
MADE = 'request made'
OPEN_END = '9999-12-31'


# ---------- the rules (no Frappe) ----------


def _text(payload, name):
    value = payload.get(name)
    if value in (None, ''):
        return None
    if not isinstance(value, str):
        raise Invalid(f'The field {name} cannot be read. Update the app.')
    return value.strip() or None


def kind_of(doctype):
    if doctype not in KINDS:
        raise Invalid('This kind of request is not handled here. Update the app.', 'kind_unknown')
    return doctype


def _days(payload, first, last, today=None, open_end=False):
    start, end = _date(payload.get(first), first), _date(payload.get(last), last)
    if not start or (not end and not open_end):
        raise Invalid('Choose the first and the last day.', 'dates_needed')
    if end and end < start:
        raise Invalid('The last day is before the first day.', 'dates_invalid')
    if today and (end or start) > today:
        raise Invalid('Days in the future cannot be asked for here.', 'day_invalid')
    return start, end


def _half(payload, start, end):
    if not _yes(payload.get('half_day')):
        return {'half_day': 0}
    half = _date(payload.get('half_day_date'), 'half_day_date') or (start if start == end else None)
    if not half or not start <= half <= end:
        raise Invalid('Choose the half day within the days.', 'dates_invalid')
    return {'half_day': 1, 'half_day_date': half}


def fields_of(doctype, payload, today):
    """The fields HR may set on a request of this kind, checked; Frappe HR checks the rest at the save.

    Compensatory Leave Request: `leave_type`, `work_from_date`, `work_end_date` (worked already: not after [today]),
    a half day within. Attendance Request: `from_date`, `to_date` (not after [today]: Frappe marks the days at once), a
    half day within, `kind` On Duty or Work From Home (its `reason`). Shift Assignment: `shift_type`, `start_date`, an
    optional `end_date`."""
    if not isinstance(payload, dict):
        raise Invalid('The request cannot be read. Update the app.')
    kind_of(doctype)
    if doctype == COMP_OFF:
        kind = _text(payload, 'leave_type')
        if not kind:
            raise Invalid('Choose the kind of leave.', 'leave_type_needed')
        start, end = _days(payload, 'work_from_date', 'work_end_date', today)
        return dict(leave_type=kind, work_from_date=start, work_end_date=end, **_half(payload, start, end))
    if doctype == ATTENDANCE_REQUEST:
        why = payload.get('kind')
        if why not in (ON_DUTY, WFH):
            raise Invalid('Choose On duty or Work from home.', 'kind_unknown')
        start, end = _days(payload, 'from_date', 'to_date', today)
        return dict(reason=why, from_date=start, to_date=end, include_holidays=0, **_half(payload, start, end))
    shift = _text(payload, 'shift_type')
    if not shift:
        raise Invalid('Choose the shift.', 'shift_type_needed')
    start, end = _days(payload, 'start_date', 'end_date', open_end=True)
    return dict(shift_type=shift, start_date=start, end_date=end, status='Active')


def span(doctype, values):
    """A request's (first, last) day as YYYY-MM-DD; an open-ended shift lasts to OPEN_END."""
    first, last = SPAN[doctype]
    start = str(values.get(first) or '')[:10]
    return start, str(values.get(last) or '')[:10] or (OPEN_END if doctype == SHIFT else start)


def overlaps(one, other):
    """Whether two (first, last) spans share a day."""
    return one[0] <= other[1] and other[0] <= one[1]


def step(docstatus):
    """What cancelling does: 'withdraw' a draft (kept: Frappe's Discard, its Write permission decides), 'cancel' a
    submitted one (Frappe's Cancel), 'already' when it was closed already (answered as done, so a lost answer's resend is
    no error)."""
    return {0: 'withdraw', 1: 'cancel'}.get(docstatus, 'already')


# ---------- on a site ----------


def same_person(user, other):
    """[user] and [other] are one human: the same account, or one is the same human as the other's employee record
    (`work_from_home.same_human`, both ways). Two user accounts are never matched by their own mail or mobile fields
    (owner's agent's recheck of 8def14db, 4: a user edits their own mobile, and shared placeholder numbers would make
    strangers one person, blocking an approver); HR's Employee records join them (see the guide)."""
    if not user or not other:
        return False
    if user == other:
        return True
    from erpnext_drive_integrations.custom_hr import work_from_home
    return any(work_from_home.same_human(one, theirs) for one, two in ((user, other), (other, user))
               for theirs in frappe.get_all(EMPLOYEE, filters={'user_id': two}, pluck='name'))


# The lasting mark of a request made on the phone (owner's agent's review of c15f519b, 2): set by `make` only, read-only,
# never changed (`mark_kept`); backfilled at migrate from our Activity Log line (`install`). It is no_copy: an amend starts empty
# (or carries the same value, which `mark_kept` allows) and `made_by` follows `amended_from`.
MARK = 'custom_made_on_phone_by'
MARK_FIELD = dict(fieldname=MARK, label='Made on the phone by', fieldtype='Link', options='User', read_only=1,
                  no_copy=1, insert_after='amended_from')
MAKING = 'hr_requests_making'
MARK_REFUSED = Invalid('Who made this request is set by the phone and cannot be changed. Nothing was changed.', 'not_allowed')


def install():
    """The mark on each kind (on install and every migrate), backfilled where our `request made` line names a maker and
    the mark is empty (no `modified` change); nothing when Frappe HR is not installed."""
    kinds = [doctype for doctype in KINDS if frappe.db.exists('DocType', doctype)]
    if not kinds:
        return
    from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
    create_custom_fields({doctype: [MARK_FIELD] for doctype in kinds}, update=True)
    for doctype in kinds:
        for name in sorted(set(frappe.get_all('Activity Log', filters={
                'reference_doctype': doctype, 'subject': ['like', f'{ACTIVITY}: {MADE}%']}, pluck='reference_name'))):
            who = _made_line(doctype, name)
            if who and frappe.db.exists(doctype, name) and not frappe.db.get_value(doctype, name, MARK):
                frappe.db.set_value(doctype, name, MARK, who, update_modified=False)


def _marked(doctype):
    return frappe.get_meta(doctype).has_field(MARK)


def mark_kept(doc, method=None):
    """Compensatory Leave Request, Attendance Request, Shift Assignment, validate: the mark is set only by `make` (or
    the same value the request it amends holds, if an amend carries it) and never changed, on any path. Setup work and the Administrator
    excepted."""
    if doc.doctype not in KINDS or _setup_work():
        return
    before, mark = _before(doc), doc.get(MARK) or None
    if before is not None:
        if (before.get(MARK) or None) != mark:
            stop(MARK_REFUSED, frappe.PermissionError)
        return
    if not mark or getattr(frappe.flags, MAKING, None) == mark:
        return
    if doc.get('amended_from') and frappe.db.get_value(doc.doctype, doc.get('amended_from'), MARK) == mark:
        return
    stop(MARK_REFUSED, frappe.PermissionError)


def maker_has_employee(doc, method=None):
    """Compensatory Leave Request, Attendance Request, before insert (the Desk, REST, an import, the phone): its maker
    has an Employee record linked to their user (`has_employee`; owner, 17 December 2026). Setup work and the admin
    excepted (the Administrator only). Before insert, not validate: an insert only (Frappe sets `creation` before both, so it tells nothing)."""
    if doc.doctype not in APPROVER or _setup_work():
        return
    history_kept(doc.doctype)  # Opus recheck of f378f0b5, 3: a self-linked record is told only while it is kept
    refusal = employee_refusal(frappe.session.user)
    if refusal:
        stop(refusal, frappe.PermissionError)


def made_by(doc):
    """Who made the request on the phone: its mark (`MARK`), else our own server-written Activity Log line
    (`hr-phone: request made <name>`, kept as more evidence and for requests made before the mark), following the
    request it amends (`amended_from`); kept even when someone rewrites the document's `owner` (Opus recheck of Q6, 1)."""
    # Opus recheck of ec0b6161, 3: an amended request counts as made where the one it amends was (`amended_from`).
    marked = _marked(doc.doctype)
    name, seen = doc.get('name'), set()
    while name and name not in seen and len(seen) < 50:
        seen.add(name)
        here = name == doc.get('name')
        mark = (doc.get(MARK) if here else frappe.db.get_value(doc.doctype, name, MARK)) if marked else None
        who = mark or _made_line(doc.doctype, name)
        if who:
            return who
        name = doc.get('amended_from') if here else frappe.db.get_value(doc.doctype, name, 'amended_from')
    return None


def _made_line(doctype, name):
    """The maker our own `request made` Activity Log line names for [name], or None."""
    # The line is ours alone (`log` writes it as the server); a write the phone sent late carries "(phone says made
    # offline at ...)" after `request made` (`hr_writes.log`, Q8), so the subject is matched by its start and its end.
    head = f'{ACTIVITY}: {MADE}'
    for row in frappe.get_all('Activity Log', filters={'reference_doctype': doctype, 'reference_name': name,
                                                       'subject': ['like', f'{head}%']},
                              fields=['subject', 'user'], order_by='creation asc'):
        subject = str(row.get('subject') or '')
        if subject.startswith(head) and (subject.endswith(f' {name}') or len(subject) >= 140):
            return row.get('user')
    return None


def asked_it(doc, user):
    """Whether [user] is the request's actual maker: its owner or the one its mark (or our log line) names, the very
    account (owner's agent, 17 December 2026). What grants a withdraw; never `same_person`, so an old record sharing a
    number never lets a stranger withdraw or discard a draft. `is_maker`, which refuses, stays wide."""
    return bool(user) and user in {doc.get('owner'), made_by(doc)}


def is_maker(doc, user):
    """The one who made the request under any account: its owner, and the one our Activity Log names as its maker
    (`same_person`). Who may withdraw it."""
    # Not hr_writes.is_maker: that one reads the hands on a leave allocation (`makers`); a request's maker is the one our
    # own `request made` Activity Log line names (`made_by`), and who changed it is `editors`.
    return same_person(user, doc.get('owner')) or same_person(user, made_by(doc))


# What decides a request (and so its pay): changed on a waiting draft only by its owner (`owner_only_edits`; `owner`
# itself never changes on a draft). `shift`: HRMS's own `validate_shifts` fills it in on an Attendance Request, so
# it counts as changed only when its stored value was set and differs (FILLED_BY_FRAPPE, `_differs`), so HRMS filling an
# empty one passes and anyone changing a set one is caught.
DECIDING = {COMP_OFF: ('employee', 'company', 'work_from_date', 'work_end_date', 'half_day', 'half_day_date',
                       'leave_type', 'reason'),
            ATTENDANCE_REQUEST: ('employee', 'company', 'from_date', 'to_date', 'half_day', 'half_day_date', 'reason',
                                 'explanation', 'include_holidays', 'shift'),
            SHIFT: ('employee', 'company', 'shift_type', 'start_date', 'end_date', 'status', 'overtime_type',
                    'shift_location', 'shift_schedule_assignment')}
FILLED_BY_FRAPPE = ('shift',)


def editors(doc):
    """Everyone but the owner who shaped a request while it was a draft, as stored (never the save under way): whoever
    wrote a row of its Version log before its submit, whatever field it changed (Opus recheck of Q6, 2: a field that
    shapes pay may not be in DECIDING), and who saved it last (`modified_by`) while it is still a draft. Frappe's
    submit itself sets `modified_by` and writes a Version row (docstatus 0 -> 1; all three doctypes track changes in
    HRMS v16), so the one who decided it is not counted as having shaped it and may still cancel it (#419 review)."""
    if not doc.get('name'):
        return set()
    found = set()
    for row in frappe.get_all('Version', filters={'ref_doctype': doc.doctype, 'docname': doc.name},
                              fields=['owner', 'data'], order_by='creation asc'):
        try:
            data = json.loads(row.get('data') or '{}')
        except ValueError:
            data = None
        if not isinstance(data, dict):
            # A broken history row cannot tell what it changed: its writer counts as one who changed the draft (a
            # refusal, `changed_by_you`, never a server error; fail closed), and the rows after it are still read.
            found.add(row.get('owner'))
            continue
        changed = data.get('changed') or []
        if any(isinstance(change, (list, tuple)) and list(change)[:3] == ['docstatus', 0, 1] for change in changed):
            break  # the submit: it and every row after it came after the draft
        found.add(row.get('owner'))
    stored = frappe.db.get_value(doc.doctype, doc.name, ['modified_by', 'docstatus'], as_dict=True) or {}
    if not stored.get('docstatus'):
        found.add(stored.get('modified_by'))
    return {who for who in found if who and who != doc.get('owner')}


def shaped_by(doc, user):
    """The maker in the wide sense (Opus review of Q6): its owner or the maker our log names, or anyone who changed it,
    under any account. Never approves, rejects or submits it. The refusal in its own words (RAISED_BY_YOU for the
    maker, CHANGED_BY_YOU for one who only changed it), or None."""
    if is_maker(doc, user):
        return RAISED_BY_YOU
    if any(same_person(user, other) for other in editors(doc)):
        return CHANGED_BY_YOU
    return None


# The Comment each closing leaves on the document (read as far as the document is: see the module's notes); `outcome`
# reads it back.
OUTCOMES = {'rejected': 'Rejected by HR. Reason: ', 'withdrawn': 'Withdrawn by HR. Reason: ',
            'cancelled': 'Cancelled by HR. Reason: '}
NOT_YOURS = Invalid('Only the HR person who asked for this can withdraw it. If you decide it, reject it instead.',
                    'not_allowed')
RAISED_BY_YOU = Invalid('You made this request, so another person decides it.', 'raised_by_you')
CHANGED_BY_YOU = Invalid('You changed this request, so another person decides it.', 'raised_by_you')
NOT_THEIR_APPROVER = Invalid('This person\'s approver on record decides this request.', 'not_their_approver')
SELF_APPOINTED = Invalid('You changed who approves for this person, so another person decides this request.',
                         'self_appointed_approver')
ONLY_HR = Invalid('Only HR does this.', 'not_allowed')
NO_ONE_ELSE = Invalid('Nobody else can decide this request yet: have an approver set for this person first.',
                      'no_one_else_decides')
HISTORY_OFF = Invalid('Who decides this cannot be checked now: the change history of employees, users, departments or '
                      'requests is switched off. Ask the admin to switch it on again.', 'history_off')
NO_EMPLOYEE = Invalid('Your user has no employee record. Ask HR.', 'no_employee')
LINK_UNTRUSTED = Invalid('Your employee record\'s link must be set by the HR Head or the admin.', 'link_untrusted')
YOUR_OWN_APPROVAL = Invalid('You are this person\'s only approver on record, so you cannot ask for them. Ask another '
                            'HR person to ask, or have another approver set first.', 'you_are_their_approver')

# Who decides a request HR made (#391, P283, option (a), decided by the owner, 16 December 2026): the person's approver
# on record, as Frappe HR keeps it (the Employee's field, else their department's Department Approver rows of that
# table: HRMS's `get_approvers`). Attendance Request has no approver of its own in HRMS; its nearest, the shift request
# approver, is used. A Shift Assignment is not here: HR decides it.
APPROVER = {COMP_OFF: ('leave_approver', 'leave_approvers'),
            ATTENDANCE_REQUEST: ('shift_request_approver', 'shift_request_approver')}


def self_appointed(doctype, employee, user):
    """[user] shaped who approves the person, under any account (Opus rechecks of ec0b6161 and 11e3552b): the
    traced hands of `work_from_home.who_shaped` (the Employee's approver field or department, the approver user's
    `enabled`, the department rows that supply the approvers; Department's history is on since #391)."""
    if doctype not in APPROVER or not user:
        return False
    return any(same_person(user, who) for who in _traced(doctype, employee)[1])


def approvers(doctype, employee):
    """The person's approvers on record for [doctype] (`work_from_home.approvers_on_record`: never the person, none
    when they set them themselves), without one who set themselves (`self_appointed`); [] for a Shift Assignment or
    when none is on record."""
    if doctype not in APPROVER:
        return []
    return [one for one in _traced(doctype, employee)[0] if not self_appointed(doctype, employee, one)]


TRACED = 'hr_requests_traced'


def _traced(doctype, employee):
    """(approvers on record, who shaped them) for [employee]'s [doctype], read once per request (owner's agent's
    recheck of 8def14db, 5: `why_not_yours` asks for every candidate, and each reads the version logs). Kept in
    `frappe.local`, which Frappe makes anew for every request and job; each call below starts it afresh (`_fresh`)."""
    cache = _cache()
    key = (employee, *APPROVER[doctype])
    if key not in cache:
        from erpnext_drive_integrations.custom_hr import work_from_home
        cache[key] = (work_from_home.approvers_on_record(employee, *APPROVER[doctype]),
                      work_from_home.who_shaped(employee, *APPROVER[doctype]))
    return cache[key]


def _cache():
    cache = getattr(frappe.local, TRACED, None)
    if cache is None:
        cache = {}
        setattr(frappe.local, TRACED, cache)
    return cache


def _fresh():
    setattr(frappe.local, TRACED, {})


def not_deciding(doc, user):
    """Why [user] does not decide [doc], or None: the approver on record decides; anyone else not HR gets `not_allowed`
    whether or not an approver exists (nothing tells); HR gets `not_their_approver` when one is on record or when they
    set themselves as the approver; else HR decides. The maker is refused apart, in its own words (`shaped_by`). Nobody
    decides while a history who approves is read from is off (`history_off`, fail closed), nor without an Employee
    record whose link counts (`employee_refusal`; every kind, a Shift Assignment too)."""
    if not _history_on(doc.doctype):
        return HISTORY_OFF
    on_record = approvers(doc.doctype, doc.get('employee'))
    # Owner's agent's review of b615fc88: a Shift Assignment's decider needs a counting link too, as asking for one
    # needs another HR person with one (`someone_else`).
    linked = employee_refusal(user)
    if user in on_record:
        return linked
    from erpnext_drive_integrations.custom_hr.access import is_hr
    if not is_hr(user):
        return ONLY_HR  # before no_employee: nothing tells anyone else more
    if linked:
        return linked
    if self_appointed(doc.doctype, doc.get('employee'), user):
        return SELF_APPOINTED
    return NOT_THEIR_APPROVER if on_record else None


def candidates(doctype, employee):
    """Who could decide a request of [doctype] for [employee]: its approvers on record, else every HR person."""
    from erpnext_drive_integrations.custom_hr.access import hr_people
    return approvers(doctype, employee) or hr_people()


def someone_else(doctype, employee, maker):
    """At the make: somebody but [maker] (any account) could decide it, neither the person nor one who shaped who
    approves."""
    # ponytail: one version-log read per HR person when nobody is on record; fine for a company's HR team.
    return any(not same_person(maker, one) and not hr_writes.own(employee, one) and has_employee(one)
               and not self_appointed(doctype, employee, one) for one in candidates(doctype, employee))


def has_employee(user):
    """Owner, 17 December 2026 (#391): a person makes or decides these requests only with an Employee record linked
    to their user (any status: an old record still joins, which can only refuse more); without one nobody can tell
    whose own request it is. `employee_refusal` says why not."""
    return employee_refusal(user) is None


def employee_refusal(user):
    """None, or why [user] has no Employee record that counts: `no_employee` (none linked), `link_untrusted` (none
    whose link counts: its server stamp is not today's value, or its stamper is neither the Administrator nor an
    enabled account the owner named in `hr_link_trusted_users`, or is the user themselves; `hr_writes.link_counts`;
    owner, 17 December 2026, option (b)).
    Only the user Administrator is exempt (owner's agent, 17 December 2026, 09:44: not the System Manager role). Read
    once per request (`_traced`'s cache)."""
    if not user:
        return NO_EMPLOYEE
    if user == 'Administrator':
        return None
    cache = _cache()
    key = ('employee', user)
    if key not in cache:
        records = frappe.get_all(EMPLOYEE, filters={'user_id': user}, pluck='name')
        cache[key] = (NO_EMPLOYEE if not records else None if any(
            hr_writes.link_counts(one, user) for one in records) else LINK_UNTRUSTED)
    return cache[key]


def release_report():
    """Before #391 reaches a site (the owner's release condition, 17 December 2026), by id only:
    `untrusted_links`, the Employee records whose link does not count (`hr_writes.link_counts`); `unstamped_links`,
    those resting on the history or their maker (made before the stamp: link them again on purpose);
    `without_employee`, the enabled admin, HR and trusted accounts with no Employee record; `approvers_refused`, the
    approvers on record (Employee leave and shift request approvers, Department approver rows) with no record or an
    untrusted link; `staff_untrusted_count`, how many of the untrusted links are ordinary staff (no admin or HR role),
    whose own requests will be refused `link_untrusted` until linked again.
    `bench --site <site> execute erpnext_drive_integrations.custom_hr.hr_requests.release_report`. Trust follows the
    owner's list and the account being enabled now: when an HR Head leaves, the links they set show up here."""
    from erpnext_drive_integrations.custom_hr import presence
    from erpnext_drive_integrations.custom_hr.access import ADMIN_ROLE, HR_ROLES
    rows = frappe.get_all(EMPLOYEE, filters={'user_id': ['is', 'set']}, fields=['name', 'user_id'])
    untrusted = [r for r in rows if not hr_writes.link_counts(r.get('name'), r.get('user_id'))]
    unstamped = sorted(r.get('name') for r in rows if hr_writes.link_setter(r.get('name'))[1] in ('history', 'maker'))
    holders = set(frappe.get_all('Has Role', filters={'role': ['in', sorted(HR_ROLES | {ADMIN_ROLE})],
                                                      'parenttype': 'User'}, pluck='parent'))
    trusted = set(presence.setting(hr_writes.TRUSTED_USERS) or ())
    enabled = set(frappe.get_all('User', filters={'name': ['in', sorted(holders | trusted) or ['']], 'enabled': 1},
                                 pluck='name')) - {'Administrator', 'Guest'}
    linked = set(frappe.get_all(EMPLOYEE, filters={'user_id': ['in', sorted(enabled) or ['']]}, pluck='user_id'))
    approvers = set()
    for field in ('leave_approver', 'shift_request_approver'):
        approvers |= set(frappe.get_all(EMPLOYEE, filters={field: ['is', 'set']}, pluck=field))
    approvers |= set(frappe.get_all('Department Approver', filters={
        'parentfield': ['in', ['leave_approvers', 'shift_request_approver']]}, pluck='approver'))
    approvers -= {None, '', 'Administrator', 'Guest'}
    _fresh()
    refused = sorted(one for one in approvers if employee_refusal(one))
    staff = sum(1 for r in untrusted if r.get('user_id') not in holders)
    return {'untrusted_links': sorted(r.get('name') for r in untrusted), 'unstamped_links': unstamped,
            'without_employee': sorted(enabled - linked), 'approvers_refused': refused,
            'staff_untrusted_count': staff}


def may_decide(doc, user):
    refusal = not_deciding(doc, user)
    if refusal:
        stop(refusal, frappe.PermissionError)


def decider_only(doc, user):
    """Only the one who decides [doc] (`may_decide`), never one who shaped it (`shaped_by`): its approve, reject and
    cancel on every path."""
    refusal = shaped_by(doc, user)
    if refusal:
        stop(refusal, frappe.PermissionError)
    may_decide(doc, user)


def _history_on(doctype):
    """Owner's agent's review of c15f519b, 5: the Employee, User and Department histories who approves is read from are
    kept (`work_from_home.history_on`); a Shift Assignment reads none. Every kind's own history is kept too: who changed
    the draft is read from it (`editors`), so with it off nobody decides (fail closed, Opus recheck of 8b6cdb05)."""
    if not frappe.get_meta(doctype).track_changes:
        return False
    if doctype not in APPROVER:
        return True
    from erpnext_drive_integrations.custom_hr import work_from_home
    return work_from_home.history_on()


def history_kept(doctype):
    if not _history_on(doctype):
        stop(HISTORY_OFF, frappe.PermissionError)


def not_paid(employee, first, last, doctype=None):
    """A submitted Salary Slip of the employee covers a day from [first] to [last] (money: fail closed; a draft slip
    does not block, Q9 and Q14 of #383). A day off for holiday work ([doctype] COMP_OFF) is not checked: it adds leave
    from after the worked days and changes no paid day (the check itself is `hr_writes.not_paid`)."""
    if doctype != COMP_OFF:
        hr_writes.not_paid(employee, first, last)


def wfh_days(employee, first, last):
    """Q4 of #383: Work From Home only on days of an approved work-from-home request (P174), every day of the span."""
    from datetime import timedelta
    from erpnext_drive_integrations.custom_hr import work_from_home
    one, end = date.fromisoformat(first), date.fromisoformat(last)
    while one <= end:
        if not work_from_home.approved_day(employee, one.isoformat()):
            stop(Invalid(f'{one.isoformat()} has no approved work-from-home request, so it cannot be asked as Work From '
                         'Home.', 'wfh_not_approved'))
        one += timedelta(days=1)


MULTIPLE_SHIFTS = 'allow_multiple_shift_assignments'  # HR Settings (HRMS's `validate_same_date_multiple_shifts`)


def no_duplicate(doctype, employee, values, exclude=None):
    """No other request of this kind for the employee, not cancelled, that shares a day (`duplicate`). Shift
    Assignments follow Frappe HR's own setting: while HR Settings allows several shifts on one date, overlapping ones
    are left to Frappe HR's own rules (overlapping timings are still refused there)."""
    if doctype == SHIFT and frappe.db.get_single_value('HR Settings', MULTIPLE_SHIFTS) in (1, '1', True):
        return
    first, last = SPAN[doctype]
    mine = span(doctype, values)
    for row in frappe.get_all(doctype, filters={'employee': employee, 'docstatus': ['<', 2]},
                              fields=['name', first, last]):
        if row.get('name') != exclude and overlaps(mine, span(doctype, row)):
            stop(Invalid(f'This person already has such a request for these days ({row.get("name")}).', 'duplicate'))


def saved(write):
    """One save by Frappe as HR (`hr_writes.saved`: `changed`, `not_allowed`, `refused`, Frappe HR's sentence kept). Here a
    document another save holds (`DocumentLockedError`) is also the busy answer `in_progress`: the phone keeps the
    request and sends it again by itself."""
    try:
        return hr_writes.saved(write)
    except frappe.DocumentLockedError:
        frappe.clear_messages()
        from erpnext_drive_integrations.custom_hr import request_log
        request_log.in_progress()


def found(doctype, name):
    """The request, read permission first (`hr_writes.may_read_doc`): a request the caller may not read and one that is
    not there get the same answer (`not_allowed`), so nothing tells whether it exists."""
    checked(kind_of, doctype)
    hr_writes.may_read_doc(doctype, name)
    return frappe.get_doc(doctype, name, for_update=True)


def answer(doc, **more):
    return dict({'name': doc.name, 'doctype': doc.doctype, 'docstatus': doc.get('docstatus'),
                 'modified': str(doc.get('modified'))}, **more)


# Each write is a signed decision (P217), guarded first (tests/test_presence_gates.py). A make overwrites no document:
# `protective`, so its late resend passes (the request ID answers a repeat, the duplicate rule and Frappe HR decide
# again); a decide or a cancel is judged against the `modified` the phone sent.

def make(employee, doctype, payload, reason):
    """HR makes a request of [doctype] for another employee, as a draft that the person's approver on record decides
    (HR when they have none)."""
    from erpnext_drive_integrations.custom_hr import presence
    presence.decides(EMPLOYEE, employee, protective=True)
    presence.window_document(doctype)  # P311: the request's own kind too (leave for a Compensatory Leave Request)
    presence.guard('approve')
    _fresh()
    user = require_hr()
    employee, company = other_employee(employee, user)
    values = checked(fields_of, doctype, parsed(payload), frappe.utils.nowdate())
    why = checked(reason_of, reason)
    first, last = span(doctype, values)
    not_paid(employee, first, last, doctype)
    history_kept(doctype)
    if doctype in APPROVER and employee_refusal(user):
        stop(employee_refusal(user), frappe.PermissionError)
    on_record = approvers(doctype, employee)
    if on_record and all(same_person(user, one) for one in on_record):
        stop(YOUR_OWN_APPROVAL, frappe.PermissionError)  # the maker never decides: nobody else could
    if not someone_else(doctype, employee, user):
        stop(NO_ONE_ELSE, frappe.PermissionError)  # Opus recheck of 11e3552b, 2: never a request nobody can decide
    if doctype == ATTENDANCE_REQUEST:
        if field_managed(employee):
            stop(FIELD_MANAGED, frappe.PermissionError)
        if values['reason'] == WFH:
            wfh_days(employee, first, last)
        values['explanation'] = why
    if doctype == COMP_OFF:
        values['reason'] = why
    from erpnext_drive_integrations.custom_hr import service
    service.lock_employee(employee)  # two HR people at once wait here, so both never pass the duplicate rule
    no_duplicate(doctype, employee, values)
    mark = {MARK: user} if _marked(doctype) else {}
    doc = frappe.get_doc(dict(values, doctype=doctype, employee=employee, company=company, **mark))
    setattr(frappe.flags, MAKING, user)  # `mark_kept`: only this insert sets the mark
    try:
        saved(doc.insert)  # as HR: Frappe HR's permissions and rules decide
    finally:
        setattr(frappe.flags, MAKING, None)
    log(user, doctype, doc.name, MADE, why)
    return answer(doc)


def decide(doctype, name, decision, modified, reason):
    """The person's approver on record (HR when they have none: `may_decide`) approves (Frappe's Submit) or rejects
    (the draft kept, discarded, with the reason as a Comment) a waiting request; never its maker under any account,
    never one's own or an owner's record."""
    from erpnext_drive_integrations.custom_hr import presence
    presence.decides(doctype, name)
    presence.guard('approve')
    _fresh()
    from erpnext_drive_integrations.custom_hr.access import require_user
    user = require_user()  # HR, or the person's approver on record: `may_decide`
    doc = found(doctype, name)
    may_decide(doc, user)
    if decision not in ('approve', 'reject'):
        stop(Invalid('Choose approve or reject. Update the app.', 'decision_unknown'))
    why = checked(reason_of, reason)
    if doc.get('docstatus') != 0:
        stop(Invalid('This request was decided meanwhile.', 'not_pending'))
    not_own(doc.get('employee'), user)
    refusal = shaped_by(doc, user)
    if refusal:
        stop(refusal, frappe.PermissionError)
    unchanged(modified, doc.get('modified'))
    if decision == 'approve':
        first, last = span(doctype, doc)
        not_paid(doc.get('employee'), first, last, doctype)
        from erpnext_drive_integrations.custom_hr import service
        service.lock_employee(doc.get('employee'))
        no_duplicate(doctype, doc.get('employee'), doc, exclude=doc.name)
        saved(doc.submit)  # as HR: Frappe's Submit permission and Frappe HR's rules decide
        log(user, doctype, doc.name, 'request approved', why)
        return answer(doc, decision=decision)
    closed(doc, 'rejected', user, why)
    return answer(doc, decision=decision)


def cancel(doctype, name, modified, reason):
    """HR withdraws a draft (kept, discarded; only the one who asked for it, under any account) or the one who decides
    it cancels a submitted request (Frappe's Cancel; `decider_only`: never one who shaped it, the approver on record,
    HR when none); `already` when it was. The reason stays on the document as a Comment."""
    from erpnext_drive_integrations.custom_hr import presence
    presence.decides(doctype, name)
    presence.guard('approve')
    _fresh()
    from erpnext_drive_integrations.custom_hr.access import require_user
    user = require_user()  # Opus review of 28da603c, 4: the approver on record needs no HR role (`decider_only`)
    doc = found(doctype, name)
    not_own(doc.get('employee'), user)
    why = checked(reason_of, reason)
    what = step(doc.get('docstatus'))
    if what == 'already':
        return answer(doc, already=True)
    unchanged(modified, doc.get('modified'))
    if what == 'withdraw':  # a draft never counted for pay: withdrawing it changes no paid day
        if not asked_it(doc, user):
            stop(NOT_YOURS, frappe.PermissionError)  # owner's agent's review of c15f519b, 3: no HR Manager by role
        closed(doc, 'withdrawn', user, why)
        return answer(doc, already=False, outcome='withdrawn')
    decider_only(doc, user)
    first, last = span(doctype, doc)
    not_paid(doc.get('employee'), first, last, doctype)
    saved(doc.cancel)
    doc.reload()
    closed(doc, 'cancelled', user, why, discard=False)
    return answer(doc, already=False, outcome='cancelled')


def closed(doc, outcome, user, why, discard=True):
    """A request rejected or withdrawn (its draft kept: Frappe's Discard, docstatus 2, Write permission decides) or
    cancelled: the reason as a Comment on the document (whoever reads the document reads it) and the Activity Log line."""
    if discard:
        frappe.flags.hr_requests_closing = doc.name  # the phone writes its own line: `logged_discard` skips it
        try:
            saved(doc.discard)
        finally:
            frappe.flags.hr_requests_closing = None
        doc.reload()
    doc.add_comment('Comment', text=OUTCOMES[outcome] + why)
    log(user, doc.doctype, doc.name, f'request {outcome}', why)


def outcome(doctype, name):
    """Where a request stands, read by HR or by an approver on record holding the role Request Approver (P291; their
    own people's only: Frappe's read permission, `found`): `waiting`, `approved`, or for a closed one `rejected`,
    `withdrawn`, `cancelled` with its `reason`, from the server's own newest closing Activity Log line (`hr-phone:
    request <outcome> <name>`), never from a Comment anyone can add or edit; else `closed`."""
    _fresh()
    user = hr_or_approver()
    doc = found(doctype, name)
    status = doc.get('docstatus')
    out = {'name': doc.name, 'doctype': doctype, 'docstatus': status, 'modified': str(doc.get('modified')),
           'state': {0: 'waiting', 1: 'approved'}.get(status, 'closed'), 'reason': None}
    if status == 0:
        why = why_not_yours(doc, user)
        return dict(out, you_decide=why is None, why_not=why)
    if status != 2:
        return out
    for row in frappe.get_all('Activity Log', filters={'reference_doctype': doctype, 'reference_name': doc.name,
                                                       'subject': ['like', f'{ACTIVITY}: request %']},
                              fields=['subject', 'content', 'user'], order_by='creation desc'):
        for state in OUTCOMES:
            what = f'request {state}'
            head = re.compile(rf'{re.escape(what)}(?: \(phone says made offline at [^)]*\))? {re.escape(doctype)} '
                              rf'{re.escape(doc.name)} by {re.escape(str(row.get("user")))}: ', re.S)
            content = str(row.get('content') or '')
            subject = str(row.get('subject') or '')
            found_head = head.match(content)
            if subject.startswith(f'{ACTIVITY}: {what}') and (subject.endswith(f' {doc.name}') or len(subject) >= 140) and found_head:
                return dict(out, state=state, reason=content[found_head.end():])
    return out


def hr_or_approver():
    """The signed-in HR person, or a holder of the role Request Approver (P291, `approver_role.ROLE`), else
    `not_allowed`."""
    from erpnext_drive_integrations.custom_hr.access import holds_role, is_hr, require_user
    user = require_user()
    if not (is_hr(user) or holds_role(user, 'Request Approver')):
        stop(ONLY_HR, frappe.PermissionError)
    return user


def why_not_yours(doc, user):
    """A waiting request: None when [user] may decide it, else the refusal's code the decide would answer
    (`own_record`, `owner_record`, `raised_by_you`, `not_their_approver`, `self_appointed_approver`, `not_allowed`),
    so the phone never asks for a fingerprint the server then refuses; `no_one_else_decides` instead when nobody at all
    could decide it (no approver on record or HR person who did not make or shape it)."""
    why = _refusal_code(doc, user)
    if why in ('own_record', 'owner_record', HISTORY_OFF.code, NO_EMPLOYEE.code, LINK_UNTRUSTED.code):
        return why  # Opus recheck of 128c6612: the person's own or an owner's record says so first
    if why and not any(_refusal_code(doc, one) is None for one in candidates(doc.doctype, doc.get('employee'))
                       if not same_person(user, one)):
        return NO_ONE_ELSE.code
    return why


def _refusal_code(doc, user):
    if hr_writes.own(doc.get('employee'), user):
        return 'own_record'
    if owners_record(doc.get('employee')):
        return 'owner_record'
    refusal = shaped_by(doc, user) or not_deciding(doc, user)
    return refusal.code if refusal else None


# ---------- every path (doc events) ----------


MAKER_CHECKED = (COMP_OFF, ATTENDANCE_REQUEST)
OWNER_ONLY = Invalid('Only the person who made this request changes what it asks for. Approve or reject it as it is.',
                     'not_allowed')
OWN_REQUEST = Invalid('This request is for you, so another person submits it.', 'own_record')
FUTURE = Invalid('Days in the future cannot be asked for here.', 'day_invalid')


def _before(doc):
    return doc.get_doc_before_save() if callable(getattr(doc, 'get_doc_before_save', None)) else None


def _differs(before, doc, keys):
    """Whether a field of [keys] changed; one Frappe HR fills in itself (FILLED_BY_FRAPPE) only when its stored value
    was set (HRMS fills an empty one, never a set one)."""
    return any(str(before.get(key) or '') != str(doc.get(key) or '')
               and (key not in FILLED_BY_FRAPPE or str(before.get(key) or '')) for key in keys)


SHIFT_SENT = 'hr_requests_shift_sent'


def _flag(doc):
    return bool(getattr(getattr(doc, 'flags', None), SHIFT_SENT, False))


def shift_sent(doc, method=None):
    """Attendance Request, before validate (third Opus recheck of Q6): runs before HRMS's `validate_shifts` fills an
    empty `shift`, so a `shift` someone other than the owner sends over an empty saved one is told apart from HRMS's
    own fill: marked in `doc.flags` (a save: `owner_only_edits` refuses it; a submit: `_changed_in_submit` counts it).
    The owner's own shift, and HRMS's fill after this hook, pass. Setup work and the Administrator excepted."""
    if (_setup_work() or not doc.get('name') or not doc.get('shift') or frappe.session.user == doc.get('owner')
            or doc.get('__islocal')):
        return
    if not frappe.db.get_value(ATTENDANCE_REQUEST, doc.name, 'shift'):
        setattr(doc.flags, SHIFT_SENT, True)


def owner_only_edits(doc, method=None):
    """Compensatory Leave Request, Attendance Request, Shift Assignment, validate (Opus review of Q6, as #383's
    allocations): on a waiting draft nobody rewrites its `owner` (Frappe 16 lets a client send it, and no Version row
    records it), and nobody but its owner changes what decides it (DECIDING, without the fields Frappe HR fills in
    itself). A Shift Assignment only when it was made on the phone: the Desk's own follow Frappe. Setup work and the
    Administrator excepted."""
    before = _before(doc)
    if not before or before.get('docstatus') != 0 or doc.doctype not in DECIDING or _setup_work():
        return
    if doc.doctype == SHIFT and not made_by(doc):
        return
    if str(before.get('owner') or '') != str(doc.get('owner') or ''):
        stop(OWNER_ONLY, frappe.PermissionError)
    if frappe.session.user != doc.get('owner') and doc.get('docstatus') == 0 and _flag(doc):
        stop(OWNER_ONLY, frappe.PermissionError)  # a shift sent over an empty one at a save (`shift_sent`)
    if frappe.session.user != doc.get('owner') and _differs(before, doc, DECIDING[doc.doctype]):
        stop(OWNER_ONLY, frappe.PermissionError)


def submit_rules(doc, method=None):
    """Compensatory Leave Request, Attendance Request, before submit (every path: the Desk, the bulk Submit, a
    workflow, an import, the phone's decide): the rules of making one hold at its approval too (the MD's rule that the
    app and the web work the same; Q4). An Attendance Request: never a field worker's (`field_managed`), Work From Home
    only on approved work-from-home days (`wfh_not_approved`), no future day, never on days payroll is done
    (`payroll_done`). A Compensatory Leave Request: no future worked day. Setup work and the Administrator excepted."""
    if _setup_work() or doc.doctype not in MAKER_CHECKED:
        return
    first, last = span(doc.doctype, doc)
    if last > frappe.utils.nowdate():
        stop(FUTURE)
    if doc.doctype == ATTENDANCE_REQUEST:
        if field_managed(doc.get('employee')):
            stop(FIELD_MANAGED, frappe.PermissionError)
        if doc.get('reason') == WFH:
            wfh_days(doc.get('employee'), first, last)
        not_paid(doc.get('employee'), first, last, doc.doctype)


def maker_never_submits(doc, method=None):
    """Compensatory Leave Request, Attendance Request, Shift Assignment, before submit (every `submit`: the Desk's form,
    the list's bulk Submit `submit_cancel_or_update_docs` and its background job, `frappe.client.submit`, a workflow,
    an import that submits): a Compensatory Leave Request or an Attendance Request is never submitted by the one who
    made it or changed what it asks for, under any account (`raised_by_you`; the MD's rule that the app and the web work
    the same, Q11), nor by the person it is for (`own_record`, `same_human`). A Shift
    Assignment the same, only when it was made here (its Activity Log line): the Desk's own and the Shift Assignment Tool's
    follow Frappe (the owner's choice to tighten). Setup work and the Administrator are not people deciding."""
    if _setup_work() or not doc.get('name'):
        return
    # Opus recheck of Q6, 3: a change made in the submit itself (one Desk call) makes the submitter its maker.
    before = _before(doc)
    if before and before.get('docstatus') == 0 and _changed_in_submit(before, doc):
        stop(CHANGED_BY_YOU, frappe.PermissionError)
    if doc.doctype not in MAKER_CHECKED:
        if not made_by(doc):
            return  # a Desk shift or the Shift Assignment Tool's: Frappe's own ways
        owner_only_edits(doc)
    from erpnext_drive_integrations.custom_hr import work_from_home
    if work_from_home.same_human(frappe.session.user, doc.get('employee')):
        stop(OWN_REQUEST, frappe.PermissionError)
    refusal = shaped_by(doc, frappe.session.user)
    if refusal:
        stop(refusal, frappe.PermissionError)
    # #391 (a): the approver on record, on the Desk and REST too, made anywhere; a shift made on the phone: HR whose
    # own link counts (the review of b615fc88), as on the phone.
    may_decide(doc, frappe.session.user)


def decider_only_discards(doc, method=None):
    """Compensatory Leave Request, Attendance Request, made anywhere (owner, 17 December 2026), before discard (the Desk's Discard,
    `frappe.client`, the phone's reject and withdraw): a withdraw by the one who asked for it (under any account), else
    a reject, only by the one who decides it (`decider_only`; owner's agent's review of c15f519b, 3: an HR Manager no
    longer withdraws by role). Setup work and the Administrator excepted."""
    if _setup_work() or doc.doctype not in APPROVER or not doc.get('name'):
        return
    if asked_it(doc, frappe.session.user):
        return
    from erpnext_drive_integrations.custom_hr import work_from_home
    if work_from_home.same_human(frappe.session.user, doc.get('employee')):
        stop(OWN_REQUEST, frappe.PermissionError)  # Opus review of 28da603c, 2
    decider_only(doc, frappe.session.user)


# Whose days a cancelled leave takes with it (HRMS v16.60.2, leave_application.py `cancel_attendance`).
LEAVE_DAYS = ('employee', 'from_date', 'to_date')


def cancelled_as_stored(doc, method=None):
    """Leave Application, Compensatory Leave Request, Attendance Request, before cancel, for everybody (P325): a cancel
    changes nothing of whose and which days it is about. Frappe takes the caller's own values with a cancel and stores
    them before `on_cancel`, where HRMS looks up the days to cancel by them; who decides the request is read from them
    too (`decider_only`). The Desk and the phone send what is stored."""
    before = _before(doc)
    if before and _differs(before, doc, DECIDING.get(doc.doctype, LEAVE_DAYS)):
        stop(Invalid('Not permitted', 'not_allowed'), frappe.PermissionError)


def decider_only_cancels(doc, method=None):
    """Compensatory Leave Request, Attendance Request, made anywhere, before cancel (the Desk's Cancel, the list's bulk
    Cancel, `frappe.client.cancel`, the phone's cancel; owner's agent's review of c15f519b, 3): only the one who
    decides it (`decider_only`), never the person it is for (`own_record`). Setup work and the Administrator
    excepted; as it is stored (`cancelled_as_stored`) for them too."""
    cancelled_as_stored(doc)
    if _setup_work() or doc.doctype not in APPROVER or not doc.get('name'):
        return
    from erpnext_drive_integrations.custom_hr import work_from_home
    if work_from_home.same_human(frappe.session.user, doc.get('employee')):
        stop(OWN_REQUEST, frappe.PermissionError)
    decider_only(doc, frappe.session.user)


def logged_discard(doc, method=None):
    """Compensatory Leave Request, Attendance Request, made anywhere, on discard on the Desk (Opus recheck of ec0b6161,
    4): a Comment and the same Activity Log line as the phone's withdraw (by the one who asked for it, an employee
    too) or reject (by the one who decides it), so `hr_request_outcome` reads it. The phone's own close writes its line
    itself."""
    if _setup_work() or doc.doctype not in APPROVER or getattr(frappe.flags, 'hr_requests_closing', None) == doc.name:
        return
    user = frappe.session.user
    outcome = 'withdrawn' if asked_it(doc, user) else 'rejected'
    why = 'Discarded on the computer; no reason given there.'
    doc.add_comment('Comment', text=f'{outcome.capitalize()} on the computer by {user}. ' + why)
    log(user, doc.doctype, doc.name, f'request {outcome}', why)


DELETE_REFUSED = Invalid('A request cannot be deleted. Withdraw it instead.', 'not_allowed')


def never_deleted(doc, method=None):
    """Compensatory Leave Request, Attendance Request, on trash (Opus recheck of ec0b6161, 2): a request is never
    deleted, on any path, wherever it was made (owner, 17 December 2026: the approver rule on Desk-made requests too);
    withdrawing it keeps it with its reason. Frappe HR v16.60.1 gives delete on both doctypes to System Manager, HR
    Manager, HR User and Employee (their DocPerm JSON), so without this anyone of those could remove it."""
    if _setup_work() or doc.doctype not in APPROVER:
        return
    stop(DELETE_REFUSED, frappe.PermissionError)


# What Frappe itself sets at a submit, and `flags` (the document's own marks, never a field).
SUBMIT_SETS = {'docstatus', 'modified', 'modified_by', 'creation', 'idx', '_user_tags', '_comments', '_assign',
               '_liked_by', '_seen', 'flags'}


def _changed_in_submit(before, doc):
    """Whether this submit carries a change of a field (anything but what Frappe itself sets at a submit; a field
    Frappe HR fills in itself only when its stored value was set: `_differs`)."""
    # Child tables are not compared: these three doctypes have none of their own. A custom child table added to one
    # later would need its rows compared here too.
    if _flag(doc):
        return True  # a shift sent over an empty one in this submit (`shift_sent`), not HRMS's own fill
    old, new = _values(before), _values(doc)
    names = {key for key in set(old) | set(new)
             if not key.startswith('__') and key not in SUBMIT_SETS
             and not isinstance(new.get(key, old.get(key)), (list, dict)) and not callable(new.get(key, old.get(key)))}
    return _differs(old, new, names)


def _values(doc):
    """A document's fields as a dict (a Frappe Document's `as_dict`)."""
    return doc.as_dict() if callable(getattr(doc, 'as_dict', None)) else dict(doc)
