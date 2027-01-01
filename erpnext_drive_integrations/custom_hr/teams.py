"""Teams by department, the HR Exec, team requests and the approval screen on the server (P159; owner, 1 December
2026). The rules themselves are in approval_rules.py.

- **The HR Exec** of a project (the role HR User, named as "HR Exec" on the site's member list) asks for a worker's
  first team and for team changes and registers faces at that project; the **HR Head** (HR Manager) and the admin
  may do the same anywhere. A project manager never does: they approve (owner: approvers never transact).
- **A team request** waits for the approver the approval screen names (the project manager of the project, the HR
  Head, or either; never the person who asked). Approved, the worker's team changes (Field Worker Assignment, with
  a Field Assignment Event as the history); until then nothing changes. A worker without an approved team cannot be
  marked (`service.assignment`, code `no_team`).
- **Marking by department:** a supervisor's or engineer's member rows name the departments they mark for
  (`marking_departments`); `service.capture` lets them mark another team's worker of those departments, flagged.
"""
import frappe

from erpnext_drive_integrations.custom_hr import approval_rules as rules, domain
from erpnext_drive_integrations.custom_hr.access import (APPROVER, HR_EXEC, HR_HEAD_ROLE, HR_ROLES, eligible_supervisor,
                                                         has_membership, holds_role, is_hr_head, is_manager,
                                                         project_manager_anywhere, require_user, works_here)

REQUEST = 'Field Team Request'
ASSIGNMENT = 'Field Worker Assignment'
MARKING_ROLES = ('Supervisor', 'Verifier')
FIELDS = ['name', 'site', 'employee', 'employee_name', 'department', 'new_department', 'kind', 'current_supervisor', 'new_supervisor',
          'machine_required', 'state', 'remarks', 'requested_by', 'requested_at', 'decided_by', 'decided_at',
          'decision_remarks', 'revision']
PEOPLE = ('current_supervisor', 'new_supervisor', 'requested_by', 'decided_by')
ITEM_OF = {rules.SETUP: 'team_setup', rules.CHANGE: 'team_change'}


def cint(value):
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def now_datetime():
    from frappe.utils import now_datetime as now
    return now()


# ---------- the approval screen ----------

def _stored():
    try:
        return frappe.db.get_singles_dict(rules.SETTINGS_DOCTYPE, cast=False) or {}
    except Exception:  # before the migrate that creates the settings: the defaults
        return {}


def settings():
    """Every item's approver in force. A stored value that is somehow not one of the three (written around the form)
    gives way to the default, so an item never has no approver."""
    stored, values = _stored(), {}
    for key in rules.DEFAULTS:  # item by item (P159 review, L2): one bad value never resets the others
        try:
            values[key] = rules.approver(stored.get(rules.field(key)), key)
        except domain.RuleError:
            values[key] = rules.DEFAULTS[key]
    return values


def is_project_manager(site, user):
    """An enabled project manager (Approver) of this enabled site."""
    return bool(site) and has_membership(site, user, 'Approver', APPROVER)


def may_approve(item, site, user):
    """Whether this person approves `item` (approval_rules.ITEMS) at this site, as the screen sets it."""
    if not user or user == 'Guest':
        return False
    return rules.may_decide(settings()[item], is_project_manager(site, user), is_hr_head(user))


def hr_heads():
    users = frappe.get_all('Has Role', filters={'role': HR_HEAD_ROLE, 'parenttype': 'User'}, pluck='parent',
                           distinct=True)
    return sorted(u for u in set(users) if u not in ('Administrator', 'Guest')
                  and works_here(u))


def site_project_managers(site):
    return sorted(set(frappe.get_all('Field Site Member', filters={'parent': site, 'parenttype': 'Field Site',
                                                                   'team_role': 'Approver', 'enabled': 1},
                                     pluck='user'))) if site else []


def approvers_for(item, site):
    """The people who approve `item` at this site, as the screen sets it: whom to tell."""
    setting = settings()[item]
    people = set()
    if setting in (rules.PROJECT_MANAGER, rules.EITHER):
        people |= set(site_project_managers(site))
    if setting in (rules.HR_HEAD, rules.EITHER):
        people |= set(hr_heads())
    return sorted(people)


# ---------- the HR Exec and the HR Head ----------

def is_hr_exec(site, user):
    """The HR Exec of this site: an HR role (HR User or HR Manager), enabled, on an enabled "HR Exec" row of the
    enabled site."""
    if not site or not any(holds_role(user, role) for role in HR_ROLES):
        return False
    return (bool(frappe.db.get_value('User', user, 'enabled')) and bool(frappe.db.get_value('Field Site', site, 'enabled'))
            and bool(frappe.db.exists('Field Site Member', {'parent': site, 'parenttype': 'Field Site', 'user': user,
                                                            'team_role': HR_EXEC, 'enabled': 1})))


def hr_exec_sites(user):
    if not any(holds_role(user, role) for role in HR_ROLES):
        return []
    return frappe.db.sql('''SELECT DISTINCT m.parent FROM `tabField Site Member` m
        JOIN `tabField Site` s ON s.name=m.parent
        WHERE m.user=%s AND m.enabled=1 AND m.team_role=%s AND s.enabled=1''', (user, HR_EXEC), pluck=True)


def hr_sites(user):
    """Where the person does HR's work: every enabled site for the admin and the HR Head, the HR Exec's own."""
    if is_manager(user) or is_hr_head(user):
        return frappe.get_all('Field Site', filters={'enabled': 1}, pluck='name')
    return hr_exec_sites(user)


def may_request(site, user):
    """Who asks for a team setup or change, and registers faces, at this site: its HR Exec, the HR Head or the admin;
    never a project manager (at any site), whatever other roles they hold."""
    if not site or not user or user == 'Guest' or project_manager_anywhere(user):
        return False
    return is_manager(user) or is_hr_head(user) or is_hr_exec(site, user)


may_register_at = may_request  # the same people register faces at the site (owner, 1 December 2026)


# ---------- departments ----------

def marking_departments(site, user):
    """The departments this person marks for at this site: their enabled supervisor and engineer rows' departments."""
    if not site or not user:
        return set()
    return {d for d in frappe.get_all('Field Site Member', filters={
        'parent': site, 'parenttype': 'Field Site', 'user': user, 'enabled': 1,
        'team_role': ['in', list(MARKING_ROLES)]}, pluck='department') if d}


def led_sites(user):
    """The sites where this engineer leads a team of their own (P159: an engineer may lead a team)."""
    from erpnext_drive_integrations.custom_hr.access import member_site_ids
    engineer_at = set(member_site_ids(user, 'Verifier')) if user else set()
    if not engineer_at:
        return set()
    return engineer_at & set(frappe.get_all(ASSIGNMENT, filters={'supervisor': user}, pluck='site'))


def department_of(employee):
    return frappe.db.get_value('Employee', employee, 'department') if employee else None


# ---------- team requests ----------

def pending_for(employee):
    return frappe.db.get_value(REQUEST, {'employee': employee, 'state': rules.PENDING},
                               ['name', 'site', 'kind', 'new_supervisor', 'requested_by'], as_dict=True) \
        if employee else None


def setup_site(employee):
    """The site of a worker's first team that is waiting for approval: where their face may be registered and
    confirmed meanwhile (face_service.worker_site)."""
    row = pending_for(employee)
    return row.site if row and row.kind == rules.SETUP else None


def summary(row, user=None):
    out = {f: row.get(f) for f in FIELDS}
    for f in ('requested_at', 'decided_at'):
        out[f] = str(out[f]) if out.get(f) else None
    out['version'] = cint(row.get('revision'))
    if user:
        out['can_decide'] = (row.get('state') == rules.PENDING and row.get('requested_by') != user
                             and may_approve(ITEM_OF[row.get('kind')], row.get('site'), user))
    return out


def request(employees, site, supervisor, remarks='', machine_required=None, actor=None, initial=False,
            department=None):
    """Ask for a team: a first one for a worker without a team (Setup), or a change (Change), by the site's HR Exec,
    the HR Head or the admin (`initial`: the employee record named the first team; the person saving it must be one
    of them too, review H2). A change may carry the worker's new `department` (one the new supervisor marks for),
    applied when it is approved. `machine_required` is the admin's (review M5): anyone else's request keeps the
    worker's own setting. Locks in one order everywhere (review L4): the employees, then the site, then the
    supervisor's user. Returns each request's summary."""
    from erpnext_drive_integrations.custom_hr import service
    user = actor or require_user()
    if not may_request(site, user):
        service.stop('Only the HR Exec of the project, the HR Head or the admin asks for a team setup or change.',
                     'not_allowed', frappe.PermissionError)
    employees = sorted(set(employees if isinstance(employees, (list, tuple)) else [employees]) - {None, ''})
    if not employees or len(employees) > 100:
        service.stop('Select between 1 and 100 workers.', 'selection_size')
    remarks = str(remarks or '').strip()
    if len(remarks) > rules.REMARKS_LIMIT:
        service.stop('Keep remarks under 2,000 characters.', 'remarks_too_long')
    workers = {employee: service.lock_employee(employee) for employee in employees}
    location = service.lock_doc('Field Site', site) if frappe.db.exists('Field Site', site) else None
    if not location or not location.enabled:
        service.stop('This site is not enabled.', 'site_disabled')
    frappe.db.sql('SELECT name FROM `tabUser` WHERE name=%s FOR UPDATE', (supervisor,))
    if machine_required is not None and not is_manager(user):
        machine_required = None  # only the admin sets it (the employee record's "machine required")
    from erpnext_drive_integrations.custom_hr import age_rules
    if age_rules.app_knows():  # P421: nobody under 18 gets a first team; asked again at the decision (service.enroll_employee)
        age_rules.check_selection([w for w in workers.values()
                                   if not frappe.db.exists(ASSIGNMENT, {'employee': w.name}) and not pending_for(w.name)], user)
    return [_one(workers[employee], location, supervisor, remarks, machine_required, user, department)
            for employee in employees]


def _one(worker, site, supervisor, remarks, machine_required, user, department=None):
    from erpnext_drive_integrations.custom_hr import service
    employee = worker.name
    if worker.company != site.company:
        service.stop('Choose a site of the worker’s company.', 'company_mismatch')
    waiting = pending_for(employee)
    if waiting:
        if waiting.site == site.name and waiting.new_supervisor == supervisor:
            return summary(frappe.get_doc(REQUEST, waiting.name).as_dict(), user)  # the same request again
        service.stop('A team request for this worker is waiting for approval already.', 'request_pending')
    base = frappe.db.get_value(ASSIGNMENT, {'employee': employee}, ['name', 'site', 'supervisor'], as_dict=True)
    if base and base.site != site.name:
        service.stop('This worker is in a team at another project.', 'other_site')
    if not eligible_supervisor(site.name, supervisor):
        service.stop('Choose an enabled supervisor of this site.', 'supervisor_needed')
    new_department = department if department and department != worker.get('department') else None
    if new_department and not base:
        service.stop('Set a new worker’s department on their employee record.', 'no_department')
    service.fail_rule(rules.check_request, new_department or worker.get('department'),
                      marking_departments(site.name, supervisor), base.supervisor if base else None, supervisor)
    if machine_required is None:
        machine_required = worker.get('custom_field_machine_required')
    doc = frappe.get_doc(dict(
        doctype=REQUEST, site=site.name, employee=employee, employee_name=worker.employee_name,
        department=worker.get('department'), new_department=new_department, kind=rules.request_kind(bool(base)),
        current_supervisor=base.supervisor if base else None, new_supervisor=supervisor,
        machine_required=cint(machine_required), state=rules.PENDING, remarks=remarks, requested_by=user,
        requested_at=now_datetime(), revision=1))
    service.save(doc)
    title = 'A team change needs your approval' if base else 'A new worker’s team needs your approval'
    for person in approvers_for(ITEM_OF[doc.kind], site.name):
        if person != user:
            service.notify(person, title, doc)
    return summary(doc.as_dict(), user)


def request_initial(employee, site, supervisor, machine_required=False):
    """The first team named on the employee record when a managed worker is created, imported or activated: asked
    for, never assigned directly (P159), and only by someone who may ask at that site (review H2: anyone else who
    edits Employees is refused, `not_allowed`). Nothing when the worker has a team or a request waiting."""
    if not site or not supervisor or frappe.db.exists(ASSIGNMENT, {'employee': employee}) or pending_for(employee):
        return None
    user = frappe.session.user
    return request([employee], site, supervisor, '', machine_required if is_manager(user) else None, actor=user)[0]


def requests(site=None, state=None):
    """The team requests this person may see: the admin and the HR Head all; a project manager or HR Exec their
    sites'; everyone their own. Waiting ones by default, oldest first, at most 200; `can_decide` says whether they
    may decide each."""
    from erpnext_drive_integrations.custom_hr import service
    user = require_user()
    state = state or rules.PENDING
    if state not in rules.STATES:
        service.stop('Choose Pending, Approved, Rejected or Closed.', 'state_unknown')
    filters = {'state': state}
    if site:
        filters['site'] = site
    rows = frappe.get_all(REQUEST, filters=filters, fields=FIELDS, order_by='requested_at asc', limit=200)
    everything = is_manager(user) or is_hr_head(user)
    found = [summary(row, user) for row in rows
             if everything or row.requested_by == user or is_project_manager(row.site, user)
             or is_hr_exec(row.site, user)]
    people = {}
    for field in PEOPLE:  # NM-1 (on #225, 10 December 2026): `<field>_name` and `<field>_role_word` beside each
        service.with_names(found, field, cache=people)
    return found


def decide(name, decision, remarks='', version=None):
    """Approve or reject a waiting team request: only the approver the screen names, never the person who asked;
    `version` (the revision the person opened) is required (review L3): a request that changed since is not decided
    (`changed`). Approved, the worker's team is set or changed at once. Locks: the employee, then the request (then,
    when approved, the site and the supervisor's user, as `request`; review L4)."""
    # P172: approve only on the key phone, after the day's check-in; nobody away today.
    from erpnext_drive_integrations.custom_hr import presence
    presence.decides(REQUEST, name)
    presence.guard('approve')
    from erpnext_drive_integrations.custom_hr import service
    user = require_user()
    employee = frappe.db.get_value(REQUEST, name, 'employee') if name else None
    if not employee:
        service.stop('This team request was not found.', 'not_found', frappe.DoesNotExistError)
    if version in (None, ''):
        service.stop('Send the version of the request you opened.', 'version_needed')
    service.lock_employee(employee)
    doc = service.lock_doc(REQUEST, name)
    if cint(version) != cint(doc.revision):
        service.stop('This request changed after you opened it. Refresh before deciding.', 'changed',
                     frappe.TimestampMismatchError)
    remarks = service.fail_rule(rules.check_decision, user, doc.requested_by, doc.state, decision,
                                may_approve(ITEM_OF[doc.kind], doc.site, user), remarks)
    if decision == 'Approve':
        apply(doc, user)
    doc.state = rules.APPROVED if decision == 'Approve' else rules.REJECTED
    doc.decided_by, doc.decided_at, doc.decision_remarks = user, now_datetime(), remarks
    doc.revision = cint(doc.revision) + 1
    service.save(doc)
    service.notify(doc.requested_by, f'Team request {"approved" if decision == "Approve" else "rejected"}', doc)
    return summary(doc.as_dict(), user)


def same_decision(answer, name, decision):
    """A repeated request ID must be the same decision of the same request (review L1): the first answer is given
    only when it is about this request and says this decision; otherwise the ID was used for something else."""
    from erpnext_drive_integrations.custom_hr import request_log
    if not isinstance(answer, dict) or not answer.get('repeated'):
        return answer
    expected = rules.APPROVED if decision == 'Approve' else rules.REJECTED
    if answer.get('name') != name or answer.get('state') != expected:
        request_log.refuse(request_log.USED, 'request_id_used')
    return answer


def apply(doc, user):
    """The approved team: a first one (the worker's assignment is made), or a change (the assignment's supervisor,
    and the worker's shift allocations from today, move to the new supervisor; Field Assignment Event keeps the
    history; a new department the request carries is written on the employee record). Checked again: the worker's
    team and the department rule may have changed since the request. The machine setting stays the admin's: a change
    never alters it (review M5)."""
    from erpnext_drive_integrations.custom_hr import service
    name = frappe.db.get_value(ASSIGNMENT, {'employee': doc.employee}, 'name')
    if doc.kind == rules.SETUP:
        if name:
            service.stop('This worker has a team already. Ask for a change instead.', 'already_assigned')
        service.fail_rule(rules.check_request, department_of(doc.employee),
                          marking_departments(doc.site, doc.new_supervisor), None, doc.new_supervisor)
        service.enroll_employee(doc.employee, doc.site, doc.new_supervisor, bool(doc.machine_required), initial=True)
        return
    if not name:
        service.stop('This worker has no team to change.', 'no_team')
    service.lock_doc('Field Site', doc.site)
    frappe.db.sql('SELECT name FROM `tabUser` WHERE name=%s FOR UPDATE', (doc.new_supervisor,))
    base = service.lock_doc(ASSIGNMENT, name)
    if base.site != doc.site or base.supervisor != doc.current_supervisor:
        service.stop('The worker’s team changed after this request was made. Ask again.', 'changed')
    if not eligible_supervisor(doc.site, doc.new_supervisor):
        service.stop('The new supervisor no longer supervises at this site.', 'supervisor_needed')
    service.fail_rule(rules.check_request, doc.get('new_department') or department_of(doc.employee),
                      marking_departments(doc.site, doc.new_supervisor), base.supervisor, doc.new_supervisor)
    if doc.get('new_department'):
        frappe.db.set_value('Employee', doc.employee, 'department', doc.new_department)
    from frappe.utils import nowdate
    for allocation in frappe.get_all('Field Shift Allocation', filters={'employee': doc.employee,
                                                                        'attendance_date': ['>=', nowdate()]},
                                     pluck='name'):
        row = service.lock_doc('Field Shift Allocation', allocation)
        row.supervisor, row.locked_by, row.assigned_by, row.effective_at = doc.new_supervisor, None, user, now_datetime()
        service.save(row)
    previous = base.supervisor
    base.supervisor, base.locked_by, base.lock_reason = doc.new_supervisor, None, ''
    base.assigned_by, base.effective_at = user, now_datetime()
    service.save(base)
    service.event(doc.employee, doc.site, previous, doc.new_supervisor, 'Ongoing', None, None, False,
                  f'Team change {doc.name}, asked by {doc.requested_by}, approved by {user}')
    service.notify(doc.new_supervisor, 'A worker joined your team', base)


# ---------- the Desk list (Frappe's permission hooks) ----------

def _visible_sites(user):
    """None for everything (the admin, the HR Head); else the sites where the person is project manager or HR Exec."""
    from erpnext_drive_integrations.custom_hr.access import member_site_ids
    if is_manager(user) or is_hr_head(user):
        return None
    return set(member_site_ids(user, 'Approver')) | set(hr_exec_sites(user))


def request_query(user=None):
    """Field Team Request in the Desk: the admin and the HR Head every request; a project manager or HR Exec their
    sites'; everyone their own."""
    user = user or frappe.session.user
    sites = _visible_sites(user)
    if sites is None:
        return ''
    own = f"`tab{REQUEST}`.`requested_by`={frappe.db.escape(user)}"
    if not sites:
        return own
    return f"({own} OR `tab{REQUEST}`.`site` IN ({','.join(frappe.db.escape(s) for s in sorted(sites))}))"


def request_permission(doc, ptype=None, user=None, permission_type=None, **kwargs):
    user = user or frappe.session.user
    if not user or user == 'Guest':
        return False
    if (ptype or permission_type) not in (None, 'read', 'select', 'print', 'report', 'export'):
        return False  # made and decided only through Field Attendance
    sites = _visible_sites(user)
    return sites is None or doc.get('requested_by') == user or doc.get('site') in sites


# ---------- a change of a site's project manager (P159, 9) ----------

def tell_project_manager_change(site, removed, added):
    """Every change of a site's project manager alerts the HR Head (owner, 1 December 2026): the HR Heads' bell and
    Inbox (the notification service, `inform`, when it is on) and the admin's alert inbox. The texts name the site's
    change, not the people."""
    from erpnext_drive_integrations.custom_hr import service
    text = 'The project manager of a site was changed'
    people = [p for p in hr_heads() if p != frappe.session.user]
    for person in people:
        service.notify(person, text, frappe._dict(doctype='Field Site', name=site.name))
    if (frappe.conf.get('cloud_features') or {}).get('notifications', True) is not False:
        try:
            from erpnext_drive_integrations.notifications import rules as notice_rules
            from erpnext_drive_integrations.notifications import service as notices
            notices.notify(people, notice_rules.INFORM, 'Field Site', site.name, text=text, site=site.name)
        except Exception:
            frappe.log_error(title='Project manager change not put in the Inbox')
    try:
        from erpnext_drive_integrations.admin_alerts import api as alerts
        if alerts.enabled():
            alerts.upsert('custom_hr', alerts.validate({
                'key': 'site-project-manager:' + ''.join(c for c in str(site.name).lower() if c.isalnum())[:40],
                'severity': 'info', 'state': 'open', 'title': text,
                'detail': f'{len(removed)} removed and {len(added)} added at site {site.name}. Check that it was meant.',
                'link': '/app/field-site/' + str(site.name)}))
    except Exception:  # the alert inbox is the admin's; the bell above already reached the HR Head
        frappe.log_error(title='Project manager change alert not raised')


# ---------- the employee record (review of P159: H1, M1) ----------

def check_employee_change(doc):
    """Called by the Employee's validate, before it is saved:

    - **The department** of a worker in a team changes only to one their supervisor marks for, and never while a
      team request for them waits (H1): a worker whose department moves elsewhere needs a team change first, which
      can carry the new department (`request(..., department=...)`).
    - **Left**: only the HR Exec of the worker's project, the HR Head or the admin sets a field worker to Left (M1);
      that ends their team and removes their face (on_employee_left, face_service.on_employee_update)."""
    from erpnext_drive_integrations.custom_hr import service
    if doc.is_new() or doc.flags.get('team_request'):
        return
    before = frappe.db.get_value('Employee', doc.name, ['department', 'status'], as_dict=True) or frappe._dict()
    base = frappe.db.get_value(ASSIGNMENT, {'employee': doc.name}, ['site', 'supervisor'], as_dict=True)
    waiting = pending_for(doc.name)
    if (before.get('department') or None) != (doc.get('department') or None) and doc.status == 'Active':
        if waiting:
            service.stop('A team request for this worker waits for approval. Decide it before changing the '
                         'department.', 'request_pending')
        if base and doc.get('department') not in marking_departments(base.site, base.supervisor):
            service.stop('The worker’s supervisor does not mark for that department. Ask for a team change to a '
                         'supervisor of the new department; it carries the new department when approved.',
                         'other_department')
    managed = bool(base or waiting or doc.get('custom_field_attendance_required'))
    if doc.status == 'Left' and before.get('status') != 'Left' and managed:
        user = frappe.session.user
        site = base.site if base else (waiting.site if waiting else doc.get('custom_field_initial_site'))
        if not (is_manager(user) or is_hr_head(user) or is_hr_exec(site, user)):
            service.stop('Only the HR Exec of the worker’s project, the HR Head or the admin sets a field worker to '
                         'Left.', 'not_allowed', frappe.PermissionError)


def on_employee_left(doc):
    """A field worker set to Left (M1): their team ends (the assignment goes, a Field Assignment Event keeps the
    history), requests that wait are closed, the first team named on the record is cleared, so that a rehire is a new
    onboarding: a new first team asked for and approved, a new face registered and confirmed. The project manager and
    the HR Head are told; the text names nobody."""
    from erpnext_drive_integrations.custom_hr import service
    name = frappe.db.get_value(ASSIGNMENT, {'employee': doc.name}, 'name')
    site = None
    if name:
        base = service.lock_doc(ASSIGNMENT, name)
        site = base.site
        service.event(doc.name, base.site, base.supervisor, None, 'Ongoing', None, None, False,
                      'Team ended: the employee left')
        frappe.delete_doc(ASSIGNMENT, name, ignore_permissions=True, flags=frappe._dict(field_service=True))
    for request_name in frappe.get_all(REQUEST, filters={'employee': doc.name, 'state': rules.PENDING}, pluck='name'):
        row = service.lock_doc(REQUEST, request_name)
        site = site or row.site
        row.state, row.decided_by, row.decided_at = rules.CLOSED, frappe.session.user, now_datetime()
        row.decision_remarks, row.revision = 'Closed: the employee left', cint(row.revision) + 1
        service.save(row)
    frappe.db.set_value('Employee', doc.name, {'custom_field_initial_site': None, 'custom_field_initial_supervisor': None},
                        update_modified=False)
    if site:
        for person in sorted(set(site_project_managers(site)) | set(hr_heads())):
            if person != frappe.session.user:
                service.notify(person, 'A worker of your project has left', frappe._dict(doctype='Employee',
                                                                                         name=doc.name))
