"""Team tasks (P121): every decision, without Frappe.

Who sees a task, who may do what to it, which state follows which, what "done" asks for, what is overdue, and the
numbers of the board. The service and the calls only fetch records and apply these rules, so the Desk and the phone
cannot disagree.

A task is a dict: name, title, state, due_date (date or None), project, department, responsible, assigned_by,
needs_proof ('', 'Note' or 'File'), needs_check (bool), checked_by, completed_by, revision (int).
A person is a dict: user, level, projects (set), departments (set), team (set of users who report to them).
"""
import datetime

from erpnext_drive_integrations.custom_hr import app_settings

TOP, HEAD, PM, SUPERVISOR, MEMBER, NO_LOGIN = 'top', 'head', 'pm', 'supervisor', 'member', 'none'
# The pre-defined levels of the escalation matrix, highest first. Every designation maps to one of them.
LEVELS = (TOP, HEAD, PM, SUPERVISOR, MEMBER, NO_LOGIN)
LEVEL_LABELS = {TOP: 'Top management', HEAD: 'Department head', PM: 'Project manager',
                SUPERVISOR: 'Site supervisor or engineer', MEMBER: 'Team member', NO_LOGIN: 'No login'}
MANAGERS = (TOP, HEAD, PM)

OPEN, WORKING, WAITING, DONE, CANCELLED = 'Open', 'In progress', 'Waiting', 'Done', 'Cancelled'
STATES = (OPEN, WORKING, WAITING, DONE, CANCELLED)
PENDING = (OPEN, WORKING, WAITING)
KINDS = ('Request', 'Maintenance', 'Filing', 'Renewal', 'Recurring job', 'Alert')
PRIORITIES = ('Low', 'Medium', 'High', 'Urgent')
PROOFS = ('', 'Note', 'File')

# action -> (states it is allowed from, state it leads to; None keeps the state)
ACTIONS = {
    'start': ((OPEN, WAITING), WORKING),
    'wait': ((OPEN, WORKING), WAITING),
    'done': (PENDING, DONE),
    'confirm': ((DONE,), None),
    'reopen': ((DONE, CANCELLED), OPEN),
    'cancel': (PENDING, CANCELLED),
    'assign': (PENDING, None),
    'move_due': (PENDING, None),
}
NEEDS_REASON = ('wait', 'reopen', 'cancel', 'move_due')
SOON_DAYS = app_settings.DEFAULTS['tasks_soon_days']  # P310: the one setting's default; the saved setting decides


class RuleError(Exception):
    """A refusal with a code the Desk and the app can tell apart, and a sentence for the person."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def level_of(label):
    """The level for a label as an admin picks it ('Department head') or a code ('head'). Unknown: team member."""
    for code, text in LEVEL_LABELS.items():
        if label in (code, text):
            return code
    return MEMBER


def person(user, level=MEMBER, projects=(), departments=(), team=()):
    return {'user': user, 'level': level if level in LEVELS else MEMBER, 'projects': set(projects or ()),
            'departments': set(departments or ()), 'team': set(team or ()) - {user}}


# --- who sees what -------------------------------------------------------------------------------------------------

def own(who, task):
    """A task is the person's own when they are responsible for it or gave it."""
    return bool(who['user']) and who['user'] in (task.get('responsible'), task.get('assigned_by'))


def in_slice(who, task):
    """The part of everyone's tasks this person's level opens, their own tasks aside.

    Top management: everything. A department head: their departments in every project. A project manager: every
    department in their projects. A person at one of these three levels who was also given projects or departments
    sees both together. A supervisor or engineer: the tasks of the people who report to them. A team member: nothing
    more. A designation without a login: nothing at all.
    """
    level = who['level']
    if level == TOP:
        return True
    if level in MANAGERS and (
            (task.get('department') and task.get('department') in who['departments'])
            or (task.get('project') and task.get('project') in who['projects'])):
        return True
    if level in MANAGERS + (SUPERVISOR,) and task.get('responsible') and task.get('responsible') in who['team']:
        return True
    return False


def can_see(who, task):
    if who['level'] == NO_LOGIN or not who['user']:
        return False
    return own(who, task) or in_slice(who, task)


def visible(who, tasks):
    return [t for t in tasks if can_see(who, t)]


# --- who may do what -----------------------------------------------------------------------------------------------

def manages(who, task):
    """May this person direct the task: give it to someone, move its date, cancel, confirm, reopen."""
    if who['level'] == NO_LOGIN:
        return False
    return who['user'] == task.get('assigned_by') or in_slice(who, task)


def may_assign_to(who, task, to_user, assignable):
    """A manager gives a task to any person in `assignable` (the people with a login); a supervisor to their team or
    themselves; anyone else only to themselves, and only a task they gave themselves (`assigned_by` is them)."""
    if to_user not in assignable:
        return False
    if who['level'] in MANAGERS and manages(who, task):
        return True
    if who['level'] == SUPERVISOR and manages(who, task):
        return to_user == who['user'] or to_user in who['team']
    return to_user == who['user'] and who['user'] == task.get('assigned_by')


def check_action(who, task, action, reason=None, note=None, has_file=False, to_user=None, assignable=(),
                 due_date=None, revision=None):
    """Raise RuleError unless this person may take this action on this task now. Returns the state that follows."""
    if action not in ACTIONS:
        raise RuleError('unknown_action', 'This action is not known.')
    if not can_see(who, task):
        raise RuleError('not_allowed', 'You do not have access to this task.')
    if revision is not None and int(revision) != int(task.get('revision') or 0):
        raise RuleError('changed', 'This task changed since you opened it. Open it again.')
    allowed_from, leads_to = ACTIONS[action]
    if task.get('state') not in allowed_from:
        raise RuleError('wrong_state', 'A task that is "%s" cannot take this step.' % task.get('state'))
    if action in NEEDS_REASON and not (reason or '').strip():
        raise RuleError('reason_needed', 'Please give the reason.')
    is_responsible = bool(who['user']) and who['user'] == task.get('responsible')
    if action in ('start', 'wait', 'done'):
        if not task.get('responsible'):
            raise RuleError('unassigned', 'This task has no person yet. Assign it first.')
        if not (is_responsible or manages(who, task)):
            raise RuleError('not_allowed', 'Only the responsible person or a manager of this task may do this.')
        if action == 'done':
            if task.get('needs_proof') == 'Note' and not (note or '').strip():
                raise RuleError('proof_needed', 'Finishing this task needs a note of what was done.')
            if task.get('needs_proof') == 'File' and not has_file:
                raise RuleError('proof_needed', 'Finishing this task needs a file or a photo.')
    elif action == 'assign':
        if not may_assign_to(who, task, to_user, set(assignable)):
            raise RuleError('not_allowed', 'You cannot give this task to that person.')
    elif action == 'confirm':
        if not task.get('needs_check'):
            raise RuleError('wrong_state', 'This task needs no second check.')
        if task.get('checked_by'):
            raise RuleError('wrong_state', 'This task was already confirmed.')
        if not manages(who, task) or who['user'] == task.get('completed_by'):
            raise RuleError('not_allowed', 'A second person who manages this task confirms it.')
    elif action == 'move_due':
        if not isinstance(due_date, datetime.date):
            raise RuleError('date_needed', 'Please give the new due date.')
        if not manages(who, task) or (is_responsible and who['user'] != task.get('assigned_by')
                                      and who['level'] != TOP):
            raise RuleError('not_allowed', 'The due date is moved by the person who gave the task or a manager.')
    elif not manages(who, task):  # reopen, cancel
        raise RuleError('not_allowed', 'Only the person who gave the task or a manager of it may do this.')
    return leads_to or task.get('state')


def check_new(who, task, assignable):
    """May this person add this task? Anyone with a login adds one for themselves; giving it to someone else, or
    leaving it unassigned for a department, follows the same rule as assigning."""
    if who['level'] == NO_LOGIN or not who['user']:
        raise RuleError('not_allowed', 'You cannot add tasks.')
    if not (task.get('title') or '').strip():
        raise RuleError('title_needed', 'A task needs a title.')
    if task.get('needs_proof') not in PROOFS:
        raise RuleError('bad_value', 'Unknown kind of proof.')
    probe = dict(task, assigned_by=who['user'])
    to_user = task.get('responsible')
    if to_user:
        if not may_assign_to(who, probe, to_user, set(assignable)):
            raise RuleError('not_allowed', 'You cannot give a task to that person.')
    elif who['level'] not in MANAGERS + (SUPERVISOR,):
        raise RuleError('not_allowed', 'A task you add needs a person. Managers may leave it unassigned.')
    if not to_user and not (task.get('department') or task.get('project')):
        raise RuleError('place_needed', 'An unassigned task needs a department or a project, so someone sees it.')


def check_due_for_new(due, today):
    """A task added through the calls always has a due date, today or later (owner, 30 November 2026)."""
    if not isinstance(due, datetime.date):
        raise RuleError('date_needed', 'Please give the due date.')
    if due < today:
        raise RuleError('date_needed', 'The due date cannot be in the past.')


# --- dates ---------------------------------------------------------------------------------------------------------

def days_late(task, today):
    due = task.get('due_date')
    if task.get('state') not in PENDING or not due or due >= today:
        return 0
    return (today - due).days


def due_soon(task, today, soon_days=SOON_DAYS):
    due = task.get('due_date')
    return task.get('state') in PENDING and bool(due) and today <= due < today + datetime.timedelta(days=soon_days)


def waits_for_check(task):
    return task.get('state') == DONE and bool(task.get('needs_check')) and not task.get('checked_by')


# --- the numbers ---------------------------------------------------------------------------------------------------

def _count(tasks, today, soon_days=SOON_DAYS):
    pending = [t for t in tasks if t.get('state') in PENDING]
    return {'open': len(pending), 'due_soon': sum(1 for t in pending if due_soon(t, today, soon_days)),
            'overdue': sum(1 for t in pending if days_late(t, today))}


def my_tasks(who, tasks, today, soon_days=SOON_DAYS):
    """The person's own list in the groups both screens show. `tasks` may hold anything: only theirs are used."""
    mine = [t for t in tasks if who['user'] and t.get('responsible') == who['user']]
    week_end = today + datetime.timedelta(days=soon_days)
    groups = {'overdue': [], 'today': [], 'this_week': [], 'later': [], 'to_confirm': []}
    for t in mine:
        if t.get('state') not in PENDING:
            continue
        due = t.get('due_date')
        if due and due < today:
            groups['overdue'].append(t)
        elif due == today:
            groups['today'].append(t)
        elif due and due < week_end:
            groups['this_week'].append(t)
        else:
            groups['later'].append(t)
    groups['to_confirm'] = [t for t in tasks if waits_for_check(t) and can_see(who, t) and manages(who, t)
                            and t.get('completed_by') != who['user']]
    far = datetime.date.max
    for key in groups:
        groups[key].sort(key=lambda t: (t.get('due_date') or far, t.get('name') or ''))
    return {'groups': groups, 'counts': dict(_count(mine, today, soon_days), to_confirm=len(groups['to_confirm']))}


def given_by_me(who, tasks):
    return [t for t in tasks if who['user'] and t.get('assigned_by') == who['user']
            and t.get('responsible') != who['user'] and (t.get('state') in PENDING or waits_for_check(t))]


def board(who, tasks, today, project=None, department=None, user=None, soon_days=SOON_DAYS):
    """The team board for this person: only what their level opens, cut by the chosen filters.

    Returns the four numbers, the grid (projects by departments; for one department, projects by people), the bars
    by person and what needs this person. Every figure is counted from the same list, so they agree.
    """
    seen = [t for t in visible(who, tasks) if t.get('state') in PENDING or waits_for_check(t)]
    if project is not None:
        seen = [t for t in seen if (t.get('project') or '') == project]
    if department is not None:
        seen = [t for t in seen if (t.get('department') or '') == department]
    if user is not None:
        seen = [t for t in seen if (t.get('responsible') or '') == user]
    pending = [t for t in seen if t.get('state') in PENDING]
    unassigned = [t for t in pending if not t.get('responsible')]
    to_confirm = [t for t in seen if waits_for_check(t) and manages(who, t) and t.get('completed_by') != who['user']]

    one_department = department is not None or (who['level'] == HEAD and len(who['departments']) == 1
                                                and len({t.get('department') for t in pending}) <= 1)
    column_of = (lambda t: t.get('responsible') or '') if one_department else (lambda t: t.get('department') or '')
    rows, columns, cells = [], [], {}
    for t in pending:
        r, c = t.get('project') or '', column_of(t)
        if r not in rows:
            rows.append(r)
        if c not in columns:
            columns.append(c)
        cell = cells.setdefault((r, c), {'open': 0, 'overdue': 0})
        cell['open'] += 1
        cell['overdue'] += 1 if days_late(t, today) else 0
    rows.sort(key=lambda r: (r == '', r))
    columns.sort(key=lambda c: (c == '', c))

    people = {}
    for t in pending:
        p = people.setdefault(t.get('responsible') or '', {'user': t.get('responsible') or '', 'open': 0,
                                                           'due_soon': 0, 'overdue': 0})
        p['open'] += 1
        p['due_soon'] += 1 if due_soon(t, today, soon_days) else 0
        p['overdue'] += 1 if days_late(t, today) else 0
    by_person = sorted(people.values(), key=lambda p: (p['user'] != '', -p['overdue'], -p['open'], p['user']))

    numbers = _count(seen, today, soon_days)
    numbers.update(unassigned=len(unassigned), to_confirm=len(to_confirm),
                   needs_me=len(unassigned) + len(to_confirm))
    return {'level': who['level'], 'numbers': numbers,
            'grid': {'columns_are': 'people' if one_department else 'departments', 'rows': rows, 'columns': columns,
                     'cells': [{'row': r, 'column': c, 'open': v['open'], 'overdue': v['overdue']}
                               for (r, c), v in sorted(cells.items())]},
            'by_person': by_person,
            'tasks': sorted(seen, key=lambda t: (-days_late(t, today), t.get('due_date') or datetime.date.max,
                                                 t.get('name') or ''))}


TURNAROUND_DAYS = 30


def _day(value):
    if isinstance(value, datetime.datetime):
        return value.date()
    if isinstance(value, datetime.date):
        return value
    if value:
        try:
            return datetime.date.fromisoformat(str(value)[:10])
        except ValueError:
            return None
    return None


def turnaround(who, tasks, today, days=TURNAROUND_DAYS):
    """How fast work is finished, for what this person may see (owner, 29 November 2026: "turnaround times").

    Counts the tasks finished in the last `days` days, per person and per department: how many, how many on time
    (finished on or before the due date; a task without a due date counts as on time), the share on time in
    percent, and the average number of days from given to done. The rows add up to the total."""
    since = today - datetime.timedelta(days=days)
    done = []
    for t in visible(who, tasks):
        finished = _day(t.get('completed_on'))
        if t.get('state') != DONE or not finished or finished < since or finished > today:
            continue
        given = _day(t.get('creation')) or finished
        due = t.get('due_date')
        done.append((t, max(0, (finished - given).days), not due or finished <= due))

    def summary(rows):
        count = len(rows)
        on_time = sum(1 for row in rows if row[2])
        return {'done': count, 'on_time': on_time,
                'share_on_time': round(100 * on_time / count) if count else None,
                'average_days': round(sum(row[1] for row in rows) / count, 1) if count else None}

    def by(field, label):
        groups = {}
        for row in done:
            groups.setdefault(row[0].get(field) or '', []).append(row)
        out = [dict({label: name}, **summary(rows)) for name, rows in groups.items()]
        return sorted(out, key=lambda r: (-r['done'], r[label]))

    return {'days': days, 'since': since.isoformat(), 'total': summary(done),
            'by_person': by('responsible', 'user'), 'by_department': by('department', 'department')}


def step(action, by, at, reason=None, old=None, new=None):
    """One line of a task's trail: who did what, when and why."""
    return {'step': action, 'by': by, 'at': at, 'reason': (reason or '').strip() or None,
            'from_value': None if old is None else str(old), 'to_value': None if new is None else str(new)}
