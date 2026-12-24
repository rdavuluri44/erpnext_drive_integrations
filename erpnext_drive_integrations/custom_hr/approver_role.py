"""The approver's role (P291; the owner's option 1 on #391, 17 December 2026).

#391 makes the person's approver on record the one who decides a Compensatory Leave Request (their leave approver) or
an Attendance Request (their shift request approver). Frappe HR v16.60.1 gives Submit and Cancel on these two doctypes
only to HR Manager and HR User (and System Manager on Attendance Request), so a project manager who is someone's
approver on record but has no HR role could not decide or cancel. This module gives them a small role, automatically,
and only for their own people:

- **the role** `Request Approver` (`ROLE`): read, write, submit and cancel on the two doctypes, nothing else (no
  create, delete, amend, report, import, export, share or print). Write is there only because Frappe asks for it on
  every Submit and Cancel (`Document._save` checks write first) and on a Discard (the reject); what a draft asks for
  stays its owner's to change (`hr_requests.owner_only_edits`), and a request is never deleted (`never_deleted`);
- **their own people only**: User Permission rows on Employee for these two doctypes only (`applicable_for`), one per
  person they approve on record and one per Employee record of their own (so they still see their own requests; they
  never decide them: `hr_requests.maker_never_submits`, `decider_only_cancels`, `decider_only_discards` say
  `own_record`). Every row this module makes carries `custom_hr_approver_sync`; rows anyone else made are never
  touched. Frappe narrows by such rows only where some exist for the doctype, and adds rows that apply to every
  doctype, so the rows alone are not the limit (Opus review of dd354e12, 1 and 3): for a holder without HR Manager,
  HR User or System Manager, `comp_off_query`, `attendance_request_query` and `has_permission` (hooks.py) allow only
  the employees of their own marked rows and their own Employee records, nothing when there are none (fail closed),
  on the list, the form, REST, reports and the phone's read alike;
- **who holds it**: every enabled user who is an approver on record for somebody (`hr_requests.approvers`: never the
  person themselves, never one who shaped who approves them) and does not hold HR Manager (an HR User approver holds
  it for Cancel, which Frappe HR v16.60.1 does not give HR User on Compensatory Leave Request, with no rows: `HR_ROLES`);
  never Administrator or Guest. The role and the rows are given and taken away together by `sync`:
  at every migrate, daily, and in the background after a change of an Employee, a Department (its Department Approver
  rows are saved with it) or a User (`changed` marks it to do after the commit; `run` syncs again while marked, so a
  change during a running sync is not lost). Each grant and removal is one Activity Log line with the user ID only.
  The approvers of employees who left keep it (their requests can still be cancelled by them);
- **the decision itself** is not the role's: the Desk's hooks and the phone's calls still ask `hr_requests.may_decide`
  at every Submit, Cancel and Discard, so a role or a row left over for a moment (before the background sync) decides
  nothing;
- **an approved Attendance Request's attendance**: Frappe HR's own cancel cancels the Attendance it made
  (`AttendanceRequest.on_cancel`), which needs Attendance's Cancel; the role holds none. After `decider_only` has
  passed, `cancel_own_attendance` cancels exactly those Attendance records first, as Frappe HR made them (with
  `ignore_permissions`, as Frappe HR's `create_or_update_attendance` submits them); our Attendance guard still refuses
  one linked to field evidence.
"""
import frappe

from erpnext_drive_integrations.custom_hr.hr_requests import ATTENDANCE_REQUEST, COMP_OFF

ROLE = 'Request Approver'
DOCTYPES = (COMP_OFF, ATTENDANCE_REQUEST)
RIGHTS = ('read', 'write', 'submit', 'cancel')
# The owner's review of 5d234fad, 1: Frappe HR v16.60.1 gives HR User Submit but not Cancel on Compensatory Leave
# Request, so only HR Manager is left out. An HR User approver holds the role for its Cancel, without rows: rows would
# narrow their HR view of the two doctypes, and every Cancel still asks `hr_requests.may_decide`.
HR_ROLES = ('HR Manager',)
HR_USER = 'HR User'
NEVER = ('Administrator', 'Guest')
MARK = 'custom_hr_approver_sync'
MARK_FIELD = dict(fieldname=MARK, label='Given with the role Request Approver', fieldtype='Check', read_only=1,
                  insert_after='applicable_for')
SYNCING = 'custom_hr_approver_syncing'
JOB = 'erpnext_drive_integrations.custom_hr.approver_role.run'
DIRTY = 'custom_hr_approver_role_dirty'
UNLIMITED = ('HR Manager', 'HR User', 'System Manager')


def install():
    """At install and every migrate: the role, its rights on the two doctypes, the mark on User Permission, then a
    full `sync`."""
    if not all(frappe.db.exists('DocType', doctype) for doctype in DOCTYPES):
        return
    if not frappe.db.exists('Role', ROLE):
        frappe.get_doc(dict(doctype='Role', role_name=ROLE, desk_access=1)).insert(ignore_permissions=True)
    from frappe.permissions import add_permission, update_permission_property
    for doctype in DOCTYPES:
        if not frappe.db.exists('Custom DocPerm', {'parent': doctype, 'role': ROLE, 'permlevel': 0}):
            add_permission(doctype, ROLE, 0)  # copies the standard rules first, then adds this role (read only)
        for right in RIGHTS:
            update_permission_property(doctype, ROLE, 0, right, 1, validate=False)
    from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
    create_custom_fields({'User Permission': [MARK_FIELD]}, update=True)
    sync()


def wanted():
    """{user: {doctype: {employee, ...}}}: who should hold the role, and for whom. An approver on record of anyone
    (`hr_requests.approvers`), enabled, without HR Manager, never Administrator or Guest; their people per doctype plus
    their own Employee records (to read their own requests). An HR User approver: the role with no rows (`HR_ROLES`)."""
    from erpnext_drive_integrations.custom_hr import hr_requests
    hr_requests._fresh()  # #391's per-request trace cache: read afresh for this sync
    people = {}
    # ponytail: every employee's approvers on every sync (version-log reads); fine for a company, per-employee diff if slow.
    employees, skipped = frappe.get_all('Employee', pluck='name'), 0
    for employee in employees:
        try:
            found = {doctype: hr_requests.approvers(doctype, employee) for doctype in DOCTYPES}
        except Exception as error:  # one unreadable employee never stops a migrate or the sync of everyone else
            # Keys and ids only: the error's text or traceback may carry names. Skipped this run, so its approvers
            # get no rows for this employee until the next sync (fail closed: rights lost, never gained).
            frappe.log_error(title=f'{ROLE} sync: an employee skipped',
                             message=f'employee={employee} error={type(error).__name__}')
            skipped += 1
            continue
        for doctype, users in found.items():
            for user in users:
                people.setdefault(user, {d: set() for d in DOCTYPES})[doctype].add(employee)
    if employees and (skipped == len(employees) or (len(employees) >= 4 and skipped > len(employees) / 2)):
        # Not one bad record but a broken read (for example a field renamed by an HRMS upgrade): stop before `sync`
        # takes anything away, so the migrate fails loudly and nobody loses the role (Opus review of 24026f68).
        frappe.log_error(title=f'{ROLE} sync stopped: approvers unreadable',
                         message=f'skipped={skipped} employees={len(employees)}')
        raise RuntimeError(f'{ROLE} sync stopped: the approvers of {skipped} of {len(employees)} employees could not '
                           'be read; nothing was changed. See the Error Log.')
    users = sorted(people)
    hr = set(frappe.get_all('Has Role', filters={'parenttype': 'User', 'parent': ['in', users or ['']],
                                                  'role': ['in', list(HR_ROLES)]}, pluck='parent'))
    enabled = set(frappe.get_all('User', filters={'name': ['in', users or ['']], 'enabled': 1}, pluck='name'))
    keep = {user: rows for user, rows in people.items() if user in enabled and user not in hr and user not in NEVER}
    hr_users = set(frappe.get_all('Has Role', filters={'parenttype': 'User', 'parent': ['in', sorted(keep) or ['']],
                                                        'role': HR_USER}, pluck='parent'))
    for user in hr_users:
        keep[user] = {d: set() for d in DOCTYPES}
    for user, rows in keep.items():
        if user in hr_users:
            continue
        mine = set(frappe.get_all('Employee', filters={'user_id': user}, pluck='name'))
        for doctype in DOCTYPES:
            rows[doctype] |= mine
    return keep


def sync():
    """Give the role and its rows to everyone `wanted` names, take both away from everyone else; idempotent (a second
    run changes nothing). Runs as the system: setup work, never a person deciding."""
    want = wanted()
    holders = set(frappe.get_all('Has Role', filters={'parenttype': 'User', 'role': ROLE}, pluck='parent'))
    setattr(frappe.flags, SYNCING, True)
    try:
        for user in sorted(set(want) - holders):
            frappe.get_doc(dict(doctype='Has Role', parenttype='User', parentfield='roles', parent=user,
                                role=ROLE)).db_insert()
            _log(user, 'given')
        for user in sorted(holders - set(want)):
            frappe.db.delete('Has Role', {'parenttype': 'User', 'parent': user, 'role': ROLE})
            _log(user, 'taken away')
        have = {(row.get('user'), row.get('applicable_for'), row.get('for_value')): row.get('name')
                for row in frappe.get_all('User Permission', filters={MARK: 1},
                                          fields=['name', 'user', 'applicable_for', 'for_value'])}
        need = {(user, doctype, employee) for user, rows in want.items() for doctype, people in rows.items()
                for employee in people}
        # The same row made by someone else already narrows alike (Frappe refuses a duplicate): left as it is.
        others = {(row.get('user'), row.get('applicable_for'), row.get('for_value'))
                  for row in frappe.get_all('User Permission', filters={'user': ['in', sorted(want) or ['']],
                                                                        'allow': 'Employee', MARK: 0},
                                            fields=['user', 'applicable_for', 'for_value'])}
        for key in sorted(set(have) - need):
            frappe.delete_doc('User Permission', have[key], ignore_permissions=True)
        for user, doctype, employee in sorted(need - set(have) - others):
            frappe.get_doc({'doctype': 'User Permission', 'user': user, 'allow': 'Employee', 'for_value': employee,
                            'applicable_for': doctype, 'apply_to_all_doctypes': 0, MARK: 1}).insert(ignore_permissions=True)
        for user in sorted(holders ^ set(want)):
            frappe.clear_cache(user=user)
    finally:
        setattr(frappe.flags, SYNCING, None)


def _log(user, what):
    """One Activity Log line per grant or removal: the user ID only."""
    frappe.get_doc({'doctype': 'Activity Log', 'subject': f'approver role {what}: {user}'[:140],
                    'content': f'The role {ROLE} {what} for {user} (approver on record).', 'operation': '',
                    'status': 'Success', 'user': user}).insert(ignore_permissions=True)


def changed(doc, method=None):
    """Employee (on update), Department and User (on update and on trash): after the commit, marks a sync to do and
    queues `run` (one queued or running at a time). Not while `sync` itself runs."""
    if getattr(frappe.flags, SYNCING, None) or frappe.flags.get('in_install') or frappe.flags.get('in_migrate'):
        return
    frappe.db.after_commit.add(_queue)


def _queue():
    frappe.cache.set_value(DIRTY, 1)
    frappe.enqueue(JOB, queue='short', job_id='custom_hr_approver_role_sync', deduplicate=True)


def run():
    """The background job: `sync` again while a change is marked (Opus review of dd354e12, 2: a change committed while
    this job runs is skipped by the queue, so its mark makes this job sync once more)."""
    # ponytail: a change marked between the last check and the job's end waits for the next change or the daily sync.
    for _ in range(10):
        if not frappe.cache.get_value(DIRTY):
            return
        frappe.cache.delete_value(DIRTY)
        try:
            sync()
        except Exception:
            frappe.cache.set_value(DIRTY, 1)  # the change stays marked for the next job or the daily sync
            raise  # Frappe's job runner commits at its end; no commit here (tests/test_request_ids.py)


def _limited(user):
    """A holder of the role whose roles give no wider read: the role's rights reach only their own people."""
    roles = set(frappe.get_roles(user))
    return ROLE in roles and not roles & set(UNLIMITED) and user not in NEVER


def _people(user, doctype):
    """The employees a limited holder may see requests of [doctype] for: their rows on Employee for [doctype] only
    (marked ones, and the same row someone else made, which `sync` leaves in place: Opus recheck of c7d72022, 1) and
    own Employee records; rows for every doctype never widen it."""
    rows = frappe.get_all('User Permission', filters={'user': user, 'allow': 'Employee', 'applicable_for': doctype,
                                                      'apply_to_all_doctypes': 0},
                          pluck='for_value')
    return set(rows) | set(frappe.get_all('Employee', filters={'user_id': user}, pluck='name'))


def _query(doctype, user):
    user = user or frappe.session.user
    if not _limited(user):
        return ''
    people = sorted(_people(user, doctype))
    if not people:
        return '1=0'
    return f"`tab{doctype}`.`employee` in ({', '.join(frappe.db.escape(one) for one in people)})"


def comp_off_query(user=None, **kwargs):
    return _query(COMP_OFF, user)


def attendance_request_query(user=None, **kwargs):
    return _query(ATTENDANCE_REQUEST, user)


# What a limited holder may do on their people's requests (final Opus review of 2a70e5ed): the role's own rights.
# HRMS gives the role Employee create, share, email, print, export and report on both doctypes, and Frappe joins the
# holder's rows for their people with the Employee's own row, so without this a project manager holding both could
# make, share, mail or print their people's requests (a draft made in a team member's name then waits for nobody).
ON_PEOPLE = ('read', 'select', 'write', 'submit', 'cancel')


def has_permission(doc, ptype=None, user=None, **kwargs):
    """Controller permission (it can only refuse): a limited holder, only their own people's and own requests; on
    their own Employee records Frappe's rules as before, on their people's only `ON_PEOPLE`."""
    user = user or frappe.session.user
    if not _limited(user):
        return True
    employee = doc.get('employee')
    if employee in set(frappe.get_all('Employee', filters={'user_id': user}, pluck='name')):
        return True
    return employee in _people(user, doc.doctype) and (ptype or 'read') in ON_PEOPLE


def cancel_own_attendance(doc):
    """Attendance Request, before cancel, after `hr_requests.decider_only` passed: a decider without Attendance's Cancel
    (the role's holder) has the Attendance records Frappe HR made for this request cancelled first, the records Frappe
    HR's own `on_cancel` would cancel (then it finds none). HR and anyone with Attendance's Cancel go Frappe HR's way."""
    if doc.doctype != ATTENDANCE_REQUEST or frappe.has_permission('Attendance', 'cancel'):
        return
    for name in frappe.get_all('Attendance', filters={
            'employee': doc.get('employee'), 'attendance_request': doc.name, 'docstatus': 1,
            'attendance_date': ['between', [doc.get('from_date'), doc.get('to_date')]]}, pluck='name'):
        attendance = frappe.get_doc('Attendance', name)
        attendance.flags.ignore_permissions = True  # as Frappe HR made it; the decider was checked just before
        attendance.cancel()
