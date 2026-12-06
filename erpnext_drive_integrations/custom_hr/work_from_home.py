"""Work from home on a site (P174, part of P172; owner, 2 December 2026). The rules are in `wfh_rules.py`.

How it ties into Frappe HR:
- **Asked with the leave application.** Frappe HR's own **Leave Application** gets a "Work from home" part (custom
  fields, made at migrate): a tick, the first and last work-from-home day (within the leave; the whole leave when
  left empty), and for the approver "Approve the leave only". Frappe HR's own **Attendance Request** with the reason
  "Work From Home" cannot serve: Frappe HR skips every day of approved leave there, and it is an after-the-fact
  correction, not a request decided with the leave.
- **Decided with it, by the approver on record.** The application must name the person's leave approver on record
  (the Employee's leave approver, else one of their department's leave approvers, Frappe HR's own lists), never the
  person. When the leave is submitted as Approved, work from home is Approved only if the one submitting is that
  approver and did not tick "leave only"; an approval by anyone else (HR) with work from home still asked is
  refused (`wfh_approver_only`), so it cannot be approved around the approver. A rejected leave refuses it, a
  cancelled one cancels it. The state fields are written by the server only.
- **Supervisors never have it** (`wfh_not_for_supervisors`): not on the leave application, not through Frappe HR's
  Attendance Request "Work From Home", and not at check-in if they became a supervisor after it was approved.
- **A supervisor's work on a leave day** (approved leave, not a half day on that day): every attendance entry they
  record that day is flagged (`leave_day_flagged`), and the project managers of the site are told once a day.
"""
import frappe
from frappe.utils import getdate, now_datetime

from erpnext_drive_integrations.custom_hr import wfh_rules
from erpnext_drive_integrations.custom_hr.access import SUPERVISOR, holds_role
from erpnext_drive_integrations.custom_hr.domain import RuleError

LEAVE = 'Leave Application'
ENTRY = 'Field Attendance Entry'

# The "Work from home" part of Frappe HR's Leave Application (P174). The state fields are read-only and never copied
# into an amendment: the server writes them (validate and before_submit).
FIELDS = [
    dict(fieldname='custom_wfh_section', label='Work from home', fieldtype='Section Break', insert_after='description',
         collapsible=1, collapsible_depends_on='eval:doc.custom_work_from_home'),
    dict(fieldname='custom_work_from_home', label='Work from home on days of this leave', fieldtype='Check',
         insert_after='custom_wfh_section',
         description='Tick to work from home on the days below; your leave approver decides it with the leave. '
                     'Not for supervisors.'),
    dict(fieldname='custom_wfh_from_date', label='First work-from-home day', fieldtype='Date',
         insert_after='custom_work_from_home', depends_on='eval:doc.custom_work_from_home',
         description='Empty: from the first day of the leave.'),
    dict(fieldname='custom_wfh_to_date', label='Last work-from-home day', fieldtype='Date',
         insert_after='custom_wfh_from_date', depends_on='eval:doc.custom_work_from_home',
         description='Empty: to the last day of the leave.'),
    dict(fieldname='custom_wfh_column', fieldtype='Column Break', insert_after='custom_wfh_to_date'),
    dict(fieldname='custom_wfh_leave_only', label='Approve the leave only, not work from home', fieldtype='Check',
         insert_after='custom_wfh_column', depends_on='eval:doc.custom_work_from_home', no_copy=1,
         description='For the approver.'),
    dict(fieldname='custom_wfh_status', label='Work from home', fieldtype='Select',
         options='\n' + '\n'.join(wfh_rules.STATES[1:]), insert_after='custom_wfh_leave_only', read_only=1, no_copy=1),
    dict(fieldname='custom_wfh_decided_by', label='Work from home decided by', fieldtype='Link', options='User',
         insert_after='custom_wfh_status', read_only=1, no_copy=1),
    dict(fieldname='custom_wfh_decided_at', label='Work from home decided at', fieldtype='Datetime',
         insert_after='custom_wfh_decided_by', read_only=1, no_copy=1),
]


def install():
    """Make the Leave Application fields (on install and every migrate); nothing when Frappe HR is not installed."""
    if not frappe.db.exists('DocType', LEAVE):
        return
    from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
    create_custom_fields({LEAVE: FIELDS}, update=True)


def stop(error):
    from erpnext_drive_integrations.custom_hr.service import stop as service_stop
    service_stop(str(error), error.code, frappe.ValidationError)


def checked(fn, *args):
    try:
        return fn(*args)
    except RuleError as error:
        stop(error)


# ---------- who is who ----------

def employee_user(employee):
    return frappe.db.get_value('Employee', employee, 'user_id') if employee else None


def is_supervisor(user):
    """A supervisor: holds the role Field Supervisor (a real person), is an enabled Supervisor member of a site, or is
    an engineer who leads a team of their own (P159: "an engineer may lead a team, like a supervisor"; `bootstrap`
    calls them a supervisor too)."""
    if not user or user in ('Administrator', 'Guest'):
        return False
    if holds_role(user, SUPERVISOR) or frappe.db.exists(
            'Field Site Member', {'parenttype': 'Field Site', 'user': user, 'team_role': 'Supervisor', 'enabled': 1}):
        return True
    from erpnext_drive_integrations.custom_hr import teams
    return bool(teams.led_sites(user))


def employee_is_supervisor(employee):
    return is_supervisor(employee_user(employee))


def _tail(number):
    digits = ''.join(ch for ch in str(number or '') if ch.isdigit())
    return digits[-10:] if len(digits) >= 10 else None


def same_human(user, employee):
    """Whether this user is the employee themselves under any account: their linked user, another employee record
    linked to the user with the same mail or mobile, or the user's mail address or mobile number on the employee's
    record."""
    if not user or not employee:
        return False
    row = frappe.db.get_value('Employee', employee, ['user_id', 'company_email', 'personal_email', 'prefered_email',
                                                     'cell_number'], as_dict=True)
    if not row:
        return False
    if row.get('user_id') == user:
        return True
    if frappe.db.exists('Employee', {'user_id': user, 'name': employee}):
        return True
    account = frappe.db.get_value('User', user, ['email', 'mobile_no'], as_dict=True) or {}
    mails = {str(m).strip().lower() for m in (row.get('company_email'), row.get('personal_email'),
                                              row.get('prefered_email')) if m}
    if {str(user).lower(), str(account.get('email') or '').lower()} & mails:
        return True
    theirs = _tail(row.get('cell_number'))
    if theirs and theirs == _tail(account.get('mobile_no')):
        return True
    for other in frappe.get_all('Employee', filters={'user_id': user}, pluck='name'):
        mine = frappe.db.get_value('Employee', other, ['company_email', 'personal_email', 'cell_number'],
                                   as_dict=True) or {}
        if ({str(m).strip().lower() for m in (mine.get('company_email'), mine.get('personal_email')) if m} & mails
                or (theirs and theirs == _tail(mine.get('cell_number')))):
            return True
    return False


def _last_change_by(doctype, name, touches, field):
    """Who made the newest change of `field`, in Frappe's version log (`touches(data)` confirms it); None. The
    query asks for that field itself, so other edits never push the change out of view."""
    import json
    for row in frappe.get_all('Version', filters={'ref_doctype': doctype, 'docname': name,
                                                  'data': ['like', f'%"{field}"%']},
                              fields=['owner', 'data'], order_by='creation desc'):
        try:
            data = json.loads(row.get('data') or '{}')
        except ValueError:
            continue
        if touches(data):
            return row.get('owner')
    return None


def _changed(field):
    return lambda data: any(isinstance(c, (list, tuple)) and c and c[0] == field for c in data.get('changed') or ())


def approver_set_by_person(employee, department=None):
    """Whether the person set their own approver on record (an HR user can edit their own Employee record): the
    newest change of the Employee's leave approver, or, when the department's approvers count, of the Employee's
    department, was made by the same human (ERPNext keeps the Employee's versions). Department keeps no versions, so
    its approver list cannot be traced: when it counts and the person may edit Departments, it does not count
    (fail closed; someone else sets their own leave approver on their Employee record)."""
    who = _last_change_by('Employee', employee, _changed('leave_approver'), 'leave_approver')
    if who and same_human(who, employee):
        return True
    if department:
        who = _last_change_by('Employee', employee, _changed('department'), 'department')
        if who and same_human(who, employee):
            return True
        user = employee_user(employee)
        if user and frappe.has_permission('Department', 'write', user=user):
            return True
    return False


def approvers_on_record(employee):
    """The person's leave approvers as Frappe HR keeps them: the Employee's own leave approver; when none, the leave
    approvers of their department (Department Approver rows). Never the person themselves, and none at all when the
    person set them themselves (Frappe's version log)."""
    row = frappe.db.get_value('Employee', employee, ['leave_approver', 'department'], as_dict=True) or {}
    found = [row.get('leave_approver')] if row.get('leave_approver') else []
    department = None
    if not found and row.get('department'):
        department = row.get('department')
        found = frappe.get_all('Department Approver', filters={'parent': department,
                                                               'parentfield': 'leave_approvers'}, pluck='approver')
    if found and approver_set_by_person(employee, department):
        return []
    return sorted({u for u in found if u and u not in ('Administrator', 'Guest') and not same_human(u, employee)})


# ---------- the leave application (doc events) ----------

def validate_leave(doc, method=None):
    """Frappe HR's Leave Application, validate: the work-from-home part is checked, and while the application is a
    draft its state is Requested (whatever was sent: only the server writes it)."""
    if not doc.get('custom_work_from_home'):
        doc.custom_wfh_from_date = doc.custom_wfh_to_date = None
        doc.custom_wfh_leave_only = 0
        if doc.docstatus == 0:
            doc.custom_wfh_status, doc.custom_wfh_decided_by, doc.custom_wfh_decided_at = '', None, None
        return
    checked(wfh_rules.not_for_supervisors, employee_is_supervisor(doc.employee))
    first, last = checked(wfh_rules.wfh_dates, doc.from_date, doc.to_date, doc.get('custom_wfh_from_date'),
                          doc.get('custom_wfh_to_date'))
    doc.custom_wfh_from_date, doc.custom_wfh_to_date = first, last
    checked(wfh_rules.approver_on_record, doc.get('leave_approver'), approvers_on_record(doc.employee),
            same_human(doc.get('leave_approver'), doc.employee))
    if doc.docstatus == 0:
        doc.custom_wfh_status, doc.custom_wfh_decided_by, doc.custom_wfh_decided_at = wfh_rules.REQUESTED, None, None


def before_submit_leave(doc, method=None):
    """Frappe HR's Leave Application, before submit: work from home is decided with the leave, by the one submitting
    it (Frappe HR's approval is the submit with the state Approved or Rejected)."""
    if not doc.get('custom_work_from_home'):
        return
    # P172: deciding work from home is an approval: only on the key phone, after the day's check-in, whatever save
    # set the leave's status before (the join review: an approver could otherwise decide it from a laptop).
    from erpnext_drive_integrations.custom_hr import presence
    presence.guard('approve', doc.doctype, doc.name)
    user = frappe.session.user
    checked(wfh_rules.not_for_supervisors, employee_is_supervisor(doc.employee))
    state = checked(wfh_rules.decide, doc.get('status'), bool(doc.get('custom_wfh_leave_only')), user,
                    approvers_on_record(doc.employee), same_human(user, doc.employee))
    doc.custom_wfh_status, doc.custom_wfh_decided_by, doc.custom_wfh_decided_at = state, user, now_datetime()


def on_cancel_leave(doc, method=None):
    if doc.get('custom_work_from_home') and doc.get('custom_wfh_status') == wfh_rules.APPROVED:
        doc.db_set('custom_wfh_status', wfh_rules.CANCELLED, update_modified=False)
    # The leave is gone: its days are no longer days of leave, so the flags it set are taken back, each with a note on
    # the entry (the flag itself keeps no version).
    for name in frappe.get_all(ENTRY, filters={'leave_application': doc.name, 'leave_day_flagged': 1}, pluck='name'):
        frappe.db.set_value(ENTRY, name, {'leave_day_flagged': 0, 'leave_application': None})
        note(name, f'Leave-day flag taken back: leave application {doc.name} was cancelled.')


def note(entry, text):
    """A note on the entry's timeline, for a change made without a version (frappe.db.set_value)."""
    frappe.get_doc({'doctype': 'Comment', 'comment_type': 'Info', 'reference_doctype': ENTRY,
                    'reference_name': entry, 'content': text}).insert(ignore_permissions=True)


def on_submit_leave(doc, method=None):
    """Frappe HR's Leave Application, on submit: a supervisor's leave approved after they recorded entries on its days
    flags those entries too (not on a half day of leave), and the project managers are told once a day, as for
    entries recorded during the leave."""
    if doc.get('status') != 'Approved':
        return
    user = employee_user(doc.employee)
    if not user or not is_supervisor(user):
        return
    half = getdate(doc.half_day_date) if doc.get('half_day') and doc.get('half_day_date') else None
    rows = frappe.get_all(ENTRY, filters={'captured_by': user,
                                          'attendance_date': ['between', [doc.from_date, doc.to_date]]},
                          fields=['name', 'attendance_date', 'site', 'leave_day_flagged'], order_by='creation asc')
    told = {getdate(r.get('attendance_date')) for r in rows if r.get('leave_day_flagged')}
    for row in rows:
        day = getdate(row.get('attendance_date'))
        if row.get('leave_day_flagged') or day == half or approved_day(doc.employee, day):
            continue
        frappe.db.set_value(ENTRY, row.get('name'), {'leave_day_flagged': 1, 'leave_application': doc.name})
        note(row.get('name'), f'Flagged: recorded by a supervisor on a day of the leave approved later, {doc.name}.')
        if day not in told:
            told.add(day)
            tell_project_managers(frappe._dict(name=row.get('name'), captured_by=user,
                                               attendance_date=row.get('attendance_date'), site=row.get('site'),
                                               leave_day_flagged=1), first=True)


def validate_attendance_request(doc, method=None):
    """Frappe HR's Attendance Request: "Work From Home" is never for a supervisor (P174: their way around the leave
    application's rule)."""
    if doc.get('reason') == 'Work From Home' and employee_is_supervisor(doc.employee):
        checked(wfh_rules.not_for_supervisors, True)


# ---------- the days ----------

def approved_day(employee, day):
    """The leave application whose approved work from home covers this day, or None."""
    if not employee or not day or not frappe.db.exists('DocType', LEAVE):
        return None
    if not frappe.get_meta(LEAVE).has_field('custom_wfh_status'):
        return None
    day = getdate(day)
    rows = frappe.get_all(LEAVE, filters={'employee': employee, 'docstatus': 1, 'status': 'Approved',
                                          'custom_work_from_home': 1, 'custom_wfh_status': wfh_rules.APPROVED,
                                          'custom_wfh_from_date': ['<=', day], 'custom_wfh_to_date': ['>=', day]},
                          fields=['name', 'custom_wfh_from_date', 'custom_wfh_to_date'], limit=5)
    for row in rows:
        if wfh_rules.covers(day, row.get('custom_wfh_from_date'), row.get('custom_wfh_to_date')):
            return row.get('name')
    return None


def on_leave(employee, day):
    """(leave application, half day on that day) of approved leave covering the day, or (None, False)."""
    if not employee or not day or not frappe.db.exists('DocType', LEAVE):
        return None, False
    day = getdate(day)
    rows = frappe.get_all(LEAVE, filters={'employee': employee, 'docstatus': 1, 'status': 'Approved',
                                          'from_date': ['<=', day], 'to_date': ['>=', day]},
                          fields=['name', 'half_day', 'half_day_date'], limit=5)
    full = [r for r in rows if not (r.get('half_day') and r.get('half_day_date')
                                    and getdate(r.get('half_day_date')) == day)]
    if full:
        return full[0].get('name'), False
    return (rows[0].get('name'), True) if rows else (None, False)


def check_in(employee, user, day):
    """At an own check-in: the leave application of an approved work-from-home day, or None. A supervisor is refused
    if one is found (they may have become a supervisor after it was approved)."""
    leave = approved_day(employee, day)
    if leave and is_supervisor(user):
        checked(wfh_rules.not_for_supervisors, True)
    return leave


# ---------- a supervisor's work on a leave day (Field Attendance Entry doc events) ----------

def flag_entry(doc, method=None):
    """Field Attendance Entry, before insert: an entry a supervisor records on a day of their approved leave (not a
    half day; supervisors have no work from home) is flagged."""
    user = doc.get('captured_by')
    if not user or not is_supervisor(user):
        return
    employee = frappe.db.get_value('Employee', {'user_id': user, 'status': 'Active'}, 'name')
    leave, half = on_leave(employee, doc.get('attendance_date'))
    if wfh_rules.leave_day_flag(True, bool(leave), half, bool(approved_day(employee, doc.get('attendance_date')))):
        doc.leave_day_flagged = 1
        doc.leave_application = leave


def tell_project_managers(doc, method=None, first=False):
    """Field Attendance Entry, after insert: the first flagged entry of a supervisor on a day tells the project
    managers of its site (bell and Inbox; no name in the text). `first`: the caller knows it is the first."""
    if not doc.get('leave_day_flagged'):
        return
    earlier = [] if first else frappe.get_all(ENTRY, filters={
        'captured_by': doc.captured_by, 'attendance_date': doc.attendance_date, 'leave_day_flagged': 1,
        'name': ['!=', doc.name]}, pluck='name', limit=1)
    if earlier:
        return
    from erpnext_drive_integrations.custom_hr import face_service
    people = [p for p in face_service.site_approvers(doc.site) if p not in (doc.captured_by, 'Administrator', 'Guest')]
    face_service.tell(people, 'A supervisor is working on a day of approved leave: their work today is flagged',
                      ENTRY, doc.name)
