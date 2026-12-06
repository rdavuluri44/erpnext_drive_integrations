"""Who approves what, teams by department, and team requests (P159; owner, 1 December 2026), without Frappe.

**Who approves (the approval screen, Field Approval Settings).** The admin chooses, for each item below, whether the
project manager of the project, the HR Head, or either of them approves it. What the owner fixed stays in the code
and is not on the screen: approving attendance (and everything that decides a day's attendance: a rejection, the
review of a rejection's exception) and confirming a face registration are the project manager's alone ("attendance
is the exclusive authority of PM because PM runs the project"). Three rules hold whatever is chosen: every item has
an approver ("no approval" cannot be chosen), nobody approves their own request, and every change to the screen is
logged (the doctype tracks its changes).

**Teams by department.** A worker belongs to one ERPNext department (Employee.department). A supervisor or engineer
marks for the departments their member rows of the project name. They mark their own team as before; a worker of
another supervisor's team in one of their departments is marked too, as a normal face mark (never a hand mark, and
not counted towards any hand-marking limit), and the entry is flagged for the project manager, as a hand mark is,
until the worker's team is matched again. Another department is refused.

**Team requests.** The HR Exec of the project (and the HR Head or the admin) asks for a worker's first team or a
change of team; the approver the screen names decides it. Until then nothing changes: the worker stays in their old
team, and a new worker with no approved team cannot be marked.
"""
from erpnext_drive_integrations.custom_hr.domain import RuleError

SETTINGS_DOCTYPE = 'Field Approval Settings'
PROJECT_MANAGER, HR_HEAD, EITHER = 'Project manager', 'HR Head', 'Either'
APPROVERS = (PROJECT_MANAGER, HR_HEAD, EITHER)

# The items on the screen: (key, what it is, default). The owner's defaults (1 December 2026).
ITEMS = (
    ('team_setup', 'Setting up a worker’s first team (the HR Exec asks)', EITHER),
    ('team_change', 'Changing a worker’s team (the HR Exec asks)', EITHER),
    ('away_check_in', 'A project manager’s own check-in or check-out away from the site, or without a location',
     HR_HEAD),
    ('supervisor_review', 'A supervisor review: a supervisor who marked many workers by hand (the share of hand marks)',
     EITHER),
    # Owner, 2 December 2026 (the developer's 1.12 on #225): reviewed the same way as a supervisor review.
    ('no_location_review', 'A no-location review: a person who checked in without a location many times in 7 days',
     EITHER),
)
DEFAULTS = {key: default for key, _, default in ITEMS}
# Fixed in the code, shown on the screen for reference only.
FIXED = (
    ('attendance', 'Approving or rejecting attendance, and reviewing the exception a rejection opens', PROJECT_MANAGER),
    ('face_registration', 'Confirming a face registration or re-registration', PROJECT_MANAGER),
)


def field(key):
    return f'{key}_approver'


def approver(value, key):
    """One item's approver as saved: one of the three; empty means the default; anything else is refused."""
    value = str(value or '').strip()
    if not value:
        return DEFAULTS[key]
    if value not in APPROVERS:
        raise RuleError(f'Choose {", ".join(APPROVERS[:-1])} or {APPROVERS[-1]}.', 'approver_unknown')
    return value


def settings(stored=None):
    """Every item's approver in force: the stored value checked, an empty one meaning its default."""
    stored = stored or {}
    return {key: approver(stored.get(field(key)), key) for key in DEFAULTS}


def may_decide(setting, project_manager, hr_head):
    """Whether a person may approve an item set to `setting`: the project manager of the project, the HR Head, or
    either. Nobody else, whatever the setting (an unknown value counts as its strictest reading: nobody)."""
    if setting == PROJECT_MANAGER:
        return bool(project_manager)
    if setting == HR_HEAD:
        return bool(hr_head)
    if setting == EITHER:
        return bool(project_manager or hr_head)
    return False


# ---------- teams by department ----------

OWN, OTHER_TEAM = 'own', 'other_team'
OTHER_DEPARTMENT = ('This worker belongs to another department. You mark only the workers of your own departments.')
NOT_YOURS = 'This worker is no longer assigned to you. Refresh your team.'


def mark_scope(own_team, worker_department, marker_departments):
    """Whom a supervisor or engineer may mark at their project (P159): their own team (`OWN`); a worker of another
    team in one of their departments (`OTHER_TEAM`, flagged for the project manager); never another department
    (`other_department`), not even one of their own team whose department changed since the team was approved
    (review of P159, H1). Without departments on both sides only their own team, as before (`not_your_team`)."""
    departments = {d for d in (marker_departments or ()) if d}
    if own_team:
        if worker_department and departments and worker_department not in departments:
            raise RuleError(OTHER_DEPARTMENT, 'other_department')
        return OWN
    if worker_department and worker_department in departments:
        return OTHER_TEAM
    if worker_department and departments:
        raise RuleError(OTHER_DEPARTMENT, 'other_department')
    raise RuleError(NOT_YOURS, 'not_your_team')


SETUP, CHANGE = 'Setup', 'Change'
KINDS = (SETUP, CHANGE)
PENDING, APPROVED, REJECTED, CLOSED = 'Pending', 'Approved', 'Rejected', 'Closed'
STATES = (PENDING, APPROVED, REJECTED, CLOSED)  # Closed: without a decision, when the employee left
DECISIONS = ('Approve', 'Reject')
REMARKS_LIMIT = 2000


def request_kind(has_team):
    return CHANGE if has_team else SETUP


def check_request(worker_department, destination_departments, current_supervisor, destination):
    """A team request: the worker has a department, the new supervisor marks for it at this project, and it is a
    change (the worker is not in that supervisor's team already). Teams never cross departments."""
    if not destination:
        raise RuleError('Choose the supervisor of the worker’s team.', 'supervisor_needed')
    if not worker_department:
        raise RuleError('Set the worker’s department in their employee record first.', 'no_department')
    if worker_department not in {d for d in (destination_departments or ()) if d}:
        raise RuleError('This supervisor does not mark for the worker’s department at this project. Teams never '
                        'cross departments.', 'other_department')
    if destination == current_supervisor:
        raise RuleError('The worker is already in this supervisor’s team.', 'same_team')


def check_decision(user, requested_by, state, decision, allowed, remarks=''):
    """Deciding a team request: only an approver the screen names, never the person who asked, only while it waits,
    Approve or Reject. Returns the remarks, checked."""
    if not allowed:
        raise RuleError('You do not approve team changes at this project.', 'not_allowed')
    if user == requested_by:
        raise RuleError('You cannot approve your own request.', 'own_request')
    if state != PENDING:
        raise RuleError('This request has already been decided.', 'already_decided')
    if decision not in DECISIONS:
        raise RuleError('Choose Approve or Reject.', 'decision_unknown')
    remarks = str(remarks or '').strip()
    if len(remarks) > REMARKS_LIMIT:
        raise RuleError(f'Keep remarks under {REMARKS_LIMIT:,} characters.', 'remarks_too_long')
    return remarks
