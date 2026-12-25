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
TEAM_REQUEST = 'Field Team Request'  # its approved moves change a department with no version row (department_set_by)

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
    # #391 (Opus recheck of 11e3552b): Department keeps its version history, so who added or removed the approver rows
    # that decide a request is traced like the Employee's field (`who_shaped`). ERPNext v16 ships it off.
    from frappe.custom.doctype.property_setter.property_setter import make_property_setter
    for doctype in HISTORY:  # owner's agent's review of c15f519b, 5: Employee and User too
        make_property_setter(doctype, None, 'track_changes', 1, 'Check', for_doctype=True)


# The version histories who approves is read from (`who_shaped`, `approvers_with_source`).
HISTORY = ('Employee', 'User', 'Department')


def history_on():
    """Every history `who_shaped` reads is kept (`track_changes`); else who shaped who approves cannot be told."""
    return all(frappe.get_meta(doctype).track_changes for doctype in HISTORY)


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
    """Whether this user is the employee themselves under any account, only through what HR keeps or the sign-in
    proves: the employee's linked user; the user's login (its verified mail, the User's name) written as a mail on the
    employee's record; or another employee record linked to the user with the same mail or mobile on both records.
    Never the User's own editable fields (`email`, `mobile_no`): a user who copies someone's mobile into their own
    account is not that person (#391, the coordinator after the owner's agent's recheck of 8def14db; affects P174
    and #383)."""
    if not user or not employee:
        return False
    row = frappe.db.get_value('Employee', employee, PERSON, as_dict=True)
    return bool(row) and _is_person(user, row, _linked_records(user))


def own_among(user, employees):
    """Which of these employees are the user themselves: `same_human` for a whole list, in a few reads."""
    linked = list(_linked_records(user))
    return {row['name'] for row in frappe.get_all('Employee', filters={'name': ['in', list(employees)]}, fields=['name'] + PERSON)
            if _is_person(user, row, linked)}


PERSON = ['user_id', 'company_email', 'personal_email', 'prefered_email', 'cell_number']


def _linked_records(user):
    """The employee records linked to this user, read only when asked for."""
    for other in frappe.get_all('Employee', filters={'user_id': user}, pluck='name'):
        yield frappe.db.get_value('Employee', other, ['company_email', 'personal_email', 'cell_number'], as_dict=True) or {}


def _is_person(user, row, linked):
    """The rule of `same_human` for one employee's fields (`PERSON`) and the user's own linked records."""
    if row.get('user_id') == user:
        return True
    mails = {str(m).strip().lower() for m in (row.get('company_email'), row.get('personal_email'),
                                              row.get('prefered_email')) if m}
    if str(user).strip().lower() in mails:
        return True
    theirs = _tail(row.get('cell_number'))
    for mine in linked:
        if ({str(m).strip().lower() for m in (mine.get('company_email'), mine.get('personal_email')) if m} & mails
                or (theirs and theirs == _tail(mine.get('cell_number')))):
            return True
    return False



def _last_change_by(doctype, name, touches, field):
    """Who made the newest change of `field`, in Frappe's version log (`touches(data)` confirms it); None. The
    query asks for that field itself, so other edits never push the change out of view."""
    return (_last_change(doctype, name, touches, field) or {}).get('owner')


def _last_change(doctype, name, touches, field):
    """The version row (`owner`, `creation`) of the newest change of `field`, or None (`_last_change_by`)."""
    import json
    for row in frappe.get_all('Version', filters={'ref_doctype': doctype, 'docname': name,
                                                  'data': ['like', f'%"{field}"%']},
                              fields=['owner', 'data', 'creation'], order_by='creation desc'):
        try:
            data = json.loads(row.get('data') or '{}')
        except ValueError:
            continue
        if touches(data):
            return row
    return None


def _changed(field):
    return lambda data: any(isinstance(c, (list, tuple)) and c and c[0] == field for c in data.get('changed') or ())


def _by_person(who, employee):
    """[who] (a hand from the version log) is the person themselves, under any account."""
    return bool(who) and same_human(who, employee)


def approvers_on_record(employee, field='leave_approver', table='leave_approvers'):
    """The person's approvers as Frappe HR keeps them: the Employee's own [field] (the leave approver; #391 also the
    shift request approver); when none, the [table] rows of their department and every department above it. Never
    the person themselves, and none at all when the person set them themselves (Frappe's version log).

    Who counts follows HRMS's own `get_approvers` (hrms/hr/doctype/department_approver/department_approver.py,
    v16.60.1, the version the site runs): the Employee's field only when that user is enabled; the department rows of
    the employee's department and its ancestors (`lft <= own lft`, `rgt >= own rgt`), disabled departments skipped,
    only enabled users. One difference, kept on purpose (P174): HRMS lists the Employee's own approver and the
    departments' together; here the Employee's own, when set and enabled, is the only one (the department's count
    only when the Employee has none)."""
    return approvers_with_source(employee, field, table)[0]


def approvers_with_source(employee, field='leave_approver', table='leave_approvers'):
    """`approvers_on_record`, with where they came from: (approvers, source); source `field` (the Employee's own
    approver), `rows_count` (the department rows supply them: the field is empty, its user disabled, or set by the
    person themselves), `departments` (then: the department and those above it) and `table`.

    The person's own hand is skipped, nothing else (owner's agent's review of c15f519b, 6; Opus review of 28da603c,
    1): an approver they set in their own field; every department row when they put themselves in that department or
    had any hand on the department path (`_department_path_hands`: a row added, changed or removed, a department
    disabled or moved, a listed approver or their field's user disabled). Otherwise the department's approvers still
    count for an HR person's own request although HR may write Departments."""
    row = frappe.db.get_value('Employee', employee, [field, 'department'], as_dict=True) or {}
    own = row.get(field)
    found = [] if _by_person(field_set_by(employee, field, creator=True), employee) else _enabled([own])
    from_field = bool(found)
    department, chain = row.get('department'), []
    if not found and department:
        chain = _department_and_above(department)
        # Opus review of 28da603c, 1: any hand of the person on the department path (a row they added, changed or
        # removed, a department they disabled or moved, the field's user they disabled) drops the rows: HR decides.
        if not _by_person(field_set_by(employee, 'department', creator=True), employee) and not any(
                _by_person(who, employee) for who in _department_path_hands(department, table, own)):
            rows, _, _ = _row_hands(chain, table)
            found = _enabled(sorted({r.get('approver') for r in rows}))
    # Owner's agent's recheck of 8def14db, 3: whether the rows count follows where the approvers came from (the
    # field supplied them, or not), never a comparison of values.
    source = {'field': own, 'rows_count': not from_field, 'departments': chain,
              'table': table}
    return sorted({u for u in found if u and u not in ('Administrator', 'Guest')
                   and not same_human(u, employee)}), source


def _row_hands(departments, table):
    """The [table] rows of [departments], who added each ({(department, approver): hand}; a row with no history: its
    creator, the row's `owner`) and every hand that added, removed or changed such a row (Department's history, on
    since #391: `install`)."""
    import json
    added, hands = {}, set()
    for department in departments:
        for version in frappe.get_all('Version', filters={'ref_doctype': 'Department', 'docname': department,
                                                          'data': ['like', f'%"{table}"%']},
                                      fields=['owner', 'data'], order_by='creation asc'):
            try:
                data = json.loads(version.get('data') or '{}')
            except ValueError:
                continue
            mine = {key: [entry for entry in data.get(key) or ()
                          if isinstance(entry, (list, tuple)) and entry and entry[0] == table]
                    for key in ('added', 'removed', 'row_changed')}
            if any(mine.values()):
                hands.add(version.get('owner'))
            for entry in mine['added']:
                if len(entry) > 1 and isinstance(entry[1], dict):
                    added[(department, entry[1].get('approver'))] = version.get('owner')
    rows = frappe.get_all('Department Approver', filters={'parent': ['in', departments or ['']], 'parentfield': table},
                          fields=['parent', 'approver', 'owner']) if departments else []
    for row in rows:
        added.setdefault((row.get('parent'), row.get('approver')), row.get('owner'))
    return rows, added, hands


def who_shaped(employee, field='leave_approver', table='leave_approvers'):
    """Everyone who shaped who approves the person (#391: they never decide), from Frappe's version logs:
    - who made the newest change of the Employee's [field] (whatever its value; its maker when set at creation) or of
      its `department` (an approved Field Team Request's move counts too, its asker and decider: `department_set_by`);
    - when the field's user is disabled (so the department's rows count, HRMS's `get_approvers`), who made the newest
      change of that user's `enabled`;
    - while the department's rows supply the approvers: who added, removed or changed [table] rows of those
      departments (Department's history, on since #391: `install`); for a row with no such history yet (made before
      it was on), its creator (the row's `owner`; Frappe may set a child row's owner to its parent's, so rows made
      before this was deployed are not reliably traced: the owner reviews the existing approver rows once at deploy);
    - while the department's rows count: who last changed `disabled` or `parent_department` of the department or any
      department above it, disabled ones included (disabling or moving one changes whose rows count), and who last
      changed `enabled` of a now disabled user listed on their approver rows.
    Department's DocPerm (ERPNext v16, erpnext/setup/doctype/department/department.json): HR User, HR Manager and
    Academics User may write it, so Department write alone says nothing; only the traced hands count."""
    approvers, source = approvers_with_source(employee, field, table)
    rows_supply = source['rows_count'] and bool(approvers)
    # Owner's agent's review of c15f519b, 4: a department set when the Employee was made counts its maker, while that
    # department's rows supply the approvers (otherwise HR decides whatever the department).
    found = {field_set_by(employee, field, creator=True)} | department_set_by(employee, creator=rows_supply)
    user = source['field']
    if user and not _enabled([user]):
        found.add(_last_change_by('User', user, _changed('enabled'), 'enabled'))
    department = frappe.db.get_value('Employee', employee, 'department')
    if department and source['rows_count']:
        found |= _department_path_hands(department, table)
    return {who for who in found if who}


def _department_path_hands(department, table, field_user=None):
    """Every hand that shaped whose department rows count: who last disabled or moved the department or one above it
    (Opus recheck of 128c6612; disabled ones included: disabling one is the change); who last disabled a user listed
    on those rows (Opus recheck of af305ccb; ERPNext v16 also disables a User itself when its Employee leaves Active,
    saved as the one who changed the Employee's status) or [field_user] when disabled; who added, removed or changed
    a row (`_row_hands`)."""
    walk = _department_and_above(department, disabled_too=True)
    found = {_last_change_by('Department', one, _changed(key), key) for one in walk
             for key in ('disabled', 'parent_department')}
    listed = set(frappe.get_all('Department Approver', filters={'parent': ['in', walk or ['']],
                                                                'parentfield': table}, pluck='approver'))
    if field_user:
        listed.add(field_user)
    for one in listed - set(_enabled(sorted(listed))):
        found.add(_last_change_by('User', one, _changed('enabled'), 'enabled'))
    _, added, hands = _row_hands(_department_and_above(department), table)
    return {who for who in found | hands | set(added.values()) if who}


def _department_and_above(department, disabled_too=False):
    """The department and every department above it, disabled ones left out (HRMS's `get_approvers`); [disabled_too]:
    with them (who disabled or moved one shaped who approves: `who_shaped`)."""
    own = frappe.db.get_value('Department', department, ['lft', 'rgt'], as_dict=True)
    if not own:
        return []
    filters = {'lft': ['<=', own.get('lft')], 'rgt': ['>=', own.get('rgt')]}
    if not disabled_too:
        filters['disabled'] = 0
    return frappe.get_all('Department', filters=filters, pluck='name')


def _enabled(users):
    """The enabled users of [users] (HRMS's `get_approvers` lists enabled users only)."""
    users = [u for u in users if u]
    return frappe.get_all('User', filters={'name': ['in', users], 'enabled': 1}, pluck='name') if users else []


def field_set_by(employee, field, creator=False):
    """Who made the newest change of the Employee's [field] (Frappe's version log), or None (#391: one who set the
    approver never decides). [creator]: a field set when the Employee was made has no change in the log; its maker
    (the Employee's `owner`) set it."""
    who = _last_change_by('Employee', employee, _changed(field), field)
    if who or not creator:
        return who
    row = frappe.db.get_value('Employee', employee, [field, 'owner'], as_dict=True) or {}
    return row.get('owner') if row.get(field) else None


def department_set_by(employee, creator=False):
    """Who made the newest change of the Employee's department, as a set: the newest change in the version log, or,
    when it is newer, the newest approved Field Team Request that moved the person to another department, whose
    asker and decider both count (`teams.apply` writes the department without a version row; owner's agent's review
    of b615fc88, 1). An older changer is then no longer a hand: the move replaced their value. [creator]: as
    `field_set_by`."""
    version = _last_change('Employee', employee, _changed('department'), 'department')
    for move in frappe.get_all(TEAM_REQUEST, filters={'employee': employee, 'state': 'Approved'},  # approval_rules.APPROVED
                               fields=['department', 'new_department', 'requested_by', 'decided_by', 'decided_at'],
                               order_by='decided_at desc'):
        if not move.get('new_department') or move.get('new_department') == move.get('department'):
            continue  # no move: this request left the department as it was
        if not version or str(move.get('decided_at') or '') >= str(version.get('creation') or ''):
            return {move.get('requested_by'), move.get('decided_by')}
        break
    if version:
        return {version.get('owner')}
    return {field_set_by(employee, 'department', creator=creator)}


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
