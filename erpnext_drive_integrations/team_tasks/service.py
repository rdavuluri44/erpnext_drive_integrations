"""Team tasks (P121): the part that touches the records. Every decision is in rules.py.

`who(user)` works out a person's level and slice from their designation and what onboarding gave them;
`add` and `act` are the only ways a task is made or changed; `rows` reads tasks for the rules to cut.
"""
import base64
import binascii
import datetime
import io

import frappe
from frappe.utils import cint, getdate, now_datetime, nowdate

from erpnext_drive_integrations.team_tasks import rules

TASK = 'Team Task'
FIELDS = ['name', 'title', 'description', 'kind', 'priority', 'state', 'due_date', 'waiting_reason', 'project',
          'department', 'responsible', 'assigned_by', 'needs_proof', 'needs_check', 'completion_note', 'proof_file',
          'completed_by', 'completed_on', 'checked_by', 'checked_on', 'source_app', 'source_doctype', 'source_name',
          'source_key', 'revision', 'creation']
EDITABLE = ('title', 'description', 'kind', 'priority', 'due_date', 'project', 'department', 'needs_proof',
            'needs_check')


def who(user=None):
    """The person the rules decide for: level from the designation, slice from what onboarding gave them.

    - Level: the employee's designation, through `Team Task Level`. A designation nobody listed is a team member.
      A user without an employee record is a team member too. Only `Administrator` is top management by itself.
    - Projects and departments: the rows of the person's `Team Task Scope`. A department head without rows heads
      the department of their employee record.
    - Team: the people whose employee record reports to this person.
    """
    user = user or frappe.session.user
    if not user or user == 'Guest':
        return rules.person(None, rules.NO_LOGIN)
    if user == 'Administrator':
        return rules.person(user, rules.TOP)
    employee = frappe.db.get_value('Employee', {'user_id': user, 'status': 'Active'},
                                   ['name', 'designation', 'department'], as_dict=True)
    level = rules.MEMBER
    if employee and employee.get('designation'):
        label = frappe.db.get_value('Team Task Level', employee['designation'], 'level')
        level = rules.level_of(label) if label else rules.MEMBER
    scope = frappe.get_all('Team Task Scope Item', filters={'parent': user, 'parenttype': 'Team Task Scope'},
                           fields=['project', 'department'])
    projects = {row.get('project') for row in scope if row.get('project')}
    departments = {row.get('department') for row in scope if row.get('department')}
    if level == rules.HEAD and not departments and employee and employee.get('department'):
        departments = {employee['department']}
    team = []
    if employee:
        team = [u for u in frappe.get_all('Employee', filters={'reports_to': employee['name'], 'status': 'Active'},
                                          pluck='user_id') if u]
    return rules.person(user, level, projects, departments, team)


def assignable():
    """The people a task can be given to: active employees with a login whose designation is not 'No login'."""
    no_login = set(frappe.get_all('Team Task Level', filters={'level': rules.LEVEL_LABELS[rules.NO_LOGIN]},
                                  pluck='designation'))
    people = {}
    for row in frappe.get_all('Employee', filters={'status': 'Active'},
                              fields=['user_id', 'employee_name', 'designation', 'department']):
        if row.get('user_id') and row.get('designation') not in no_login:
            people[row['user_id']] = {'user': row['user_id'], 'label': row.get('employee_name') or row['user_id'],
                                      'department': row.get('department')}
    return people


def _clean(row):
    task = dict(row)
    task['due_date'] = getdate(task['due_date']) if task.get('due_date') else None
    task['needs_check'] = bool(cint(task.get('needs_check')))
    task['needs_proof'] = task.get('needs_proof') or ''
    task['revision'] = cint(task.get('revision'))
    return task


def rows(with_done=False):
    """Every task that still counts: not finished, or finished and waiting for its second check. `with_done` adds
    the finished and cancelled ones. The caller cuts them to a person with the rules."""
    states = list(rules.STATES) if with_done else list(rules.PENDING)
    found = frappe.get_all(TASK, filters={'state': ['in', states]}, fields=FIELDS)
    if not with_done:
        found += frappe.get_all(TASK, filters={'state': rules.DONE, 'needs_check': 1}, fields=FIELDS)
    return [_clean(row) for row in found]


def finished_since(day):
    """The tasks finished on or after this day, for the turnaround figures. The caller cuts them to a person with the
    rules."""
    found = frappe.get_all(TASK, filters={'state': rules.DONE, 'completed_on': ['>=', str(day)]}, fields=FIELDS)
    return [_clean(row) for row in found]


def finished(days=30):
    """The tasks finished in the last `days` days (today counted), for the list of finished work. The caller cuts them
    to a person with the rules."""
    return finished_since(today() - datetime.timedelta(days=max(0, cint(days) - 1)))


def names(users):
    """The display name of each user id: the User's full name, else the id itself."""
    wanted = sorted({u for u in users if u})
    if not wanted:
        return {}
    found = {row['name']: row.get('full_name') for row in
             frappe.get_all('User', filters={'name': ['in', wanted]}, fields=['name', 'full_name'])}
    return {u: (found.get(u) or u) for u in wanted}


# A photo given as proof when finishing, re-encoded like the attendance photographs (custom_hr.service.decode_photo):
# at most about 3 MB sent, at most 20 megapixels, kept as a JPEG of at most 1280 pixels a side.
PHOTO_PREFIXES = ('data:image/jpeg;base64', 'data:image/png;base64', 'data:image/webp;base64')


def decode_photo(data):
    if not isinstance(data, str) or len(data) > 4_000_000:
        raise rules.RuleError('bad_value', 'Take a photo smaller than 3 MB.')
    try:
        prefix, encoded = data.split(',', 1)
        if prefix not in PHOTO_PREFIXES:
            raise ValueError()
        raw = base64.b64decode(encoded, validate=True)
        from PIL import Image, ImageOps
        image = Image.open(io.BytesIO(raw))
        if image.width * image.height > 20_000_000 or min(image.size) < 100:
            raise ValueError()
        image.load()
        image = ImageOps.exif_transpose(image).convert('RGB')
        image.thumbnail((1280, 1280))
        out = io.BytesIO()
        image.save(out, format='JPEG', quality=82)
        return out.getvalue()
    except (ValueError, binascii.Error, OSError):
        raise rules.RuleError('bad_value', 'The photo cannot be read. Please take it again.')


def today():
    return getdate(nowdate())


def soon_days():
    """P310: the admin setting `tasks_soon_days` ("due soon" and "this week"), read once per request."""
    local = getattr(frappe, 'local', None)
    found = getattr(local, 'team_tasks_soon_days', None)
    if found is None:
        from erpnext_drive_integrations.custom_hr import app_settings
        found = int(app_settings.value('tasks_soon_days'))
        if local is not None:
            local.team_tasks_soon_days = found
    return found


def _trail(doc, action, by, reason=None, old=None, new=None):
    doc.append('trail', rules.step(action, by, now_datetime(), reason, old, new))


def add(values, user=None, source=None, due_needed=False):
    """Add a task as this person. `source` (app, key and optionally doctype and name) makes it once per key: a second
    call with the same key returns the first task. `due_needed` (the `add` call) asks for a due date, today or later.
    Returns the task's name."""
    user = user or frappe.session.user
    me = who(user)
    if source and source.get('key'):
        existing = frappe.db.get_value(TASK, {'source_key': source['key']}, 'name')
        if existing:
            return existing
    task = {key: values.get(key) for key in EDITABLE}
    task['title'] = (task.get('title') or '').strip()
    task['needs_proof'] = task.get('needs_proof') or ''
    task['needs_check'] = bool(cint(task.get('needs_check')))
    try:
        task['due_date'] = getdate(task['due_date']) if task.get('due_date') else None
    except Exception:
        raise rules.RuleError('bad_value', 'The due date cannot be read.')
    task['responsible'] = values.get('responsible') or None
    if task.get('kind') and task['kind'] not in rules.KINDS:
        raise rules.RuleError('bad_value', 'Unknown kind of task.')
    if task.get('priority') and task['priority'] not in rules.PRIORITIES:
        raise rules.RuleError('bad_value', 'Unknown priority.')
    rules.check_new(me, task, assignable())
    if due_needed:
        rules.check_due_for_new(task['due_date'], today())
    doc = frappe.new_doc(TASK)
    for key, value in task.items():
        if value not in (None, ''):
            doc.set(key, value)
    doc.set('needs_check', 1 if task['needs_check'] else 0)
    doc.set('state', rules.OPEN)
    doc.set('assigned_by', user)
    doc.set('revision', 0)
    if source:
        doc.set('source_app', source.get('app'))
        doc.set('source_key', source.get('key'))
        doc.set('source_doctype', source.get('doctype'))
        doc.set('source_name', source.get('name'))
    _trail(doc, 'added', user)
    if task['responsible']:
        _trail(doc, 'assign', user, new=task['responsible'])
    doc.flags.from_service = True
    doc.insert(ignore_permissions=True)
    return doc.name


def act(name, action, user=None, reason=None, note=None, proof_file=None, to_user=None, due_date=None,
        revision=None, photo=None, own_only=False):
    """Take one action on a task as this person. Raises rules.RuleError when the rules refuse it. Returns the task
    as it is afterwards (for the rules: a plain dict). `own_only` (a send-only token, BG-S4): only on a task this
    person is responsible for, read from the locked task (`send_only` otherwise)."""
    user = user or frappe.session.user
    me = who(user)
    doc = frappe.get_doc(TASK, name, for_update=True)
    task = _clean({key: doc.get(key) for key in FIELDS})
    if own_only and task.get('responsible') != user:
        raise rules.RuleError('send_only', "Another person's task is changed with the app open and unlocked.")
    due = getdate(due_date) if due_date else None
    state = rules.check_action(me, task, action, reason=reason, note=note, has_file=bool(proof_file or photo), to_user=to_user,
                               assignable=assignable() if action == 'assign' else (), due_date=due,
                               revision=revision)
    image = decode_photo(photo) if photo and action == 'done' else None
    now = now_datetime()
    if action == 'assign':
        _trail(doc, 'assign', user, reason, task.get('responsible'), to_user)
        doc.set('responsible', to_user)
    elif action == 'move_due':
        _trail(doc, 'move_due', user, reason, task.get('due_date'), due)
        doc.set('due_date', due)
    else:
        _trail(doc, action, user, reason or note, task.get('state'), state)
    if action == 'wait':
        doc.set('waiting_reason', reason)
    elif action in ('start', 'reopen'):
        doc.set('waiting_reason', None)
    if action == 'done':
        doc.set('completed_by', user)
        doc.set('completed_on', now)
        doc.set('completion_note', note)
        doc.set('proof_file', proof_file)
        if image:
            # Private: Frappe serves a private file only to someone who may read the task it is attached to, and
            # reading a task follows permissions.has_permission (the same slice as rules.can_see).
            from frappe.utils.file_manager import save_file
            stored = save_file(f"task-{doc.name}-{task['revision'] + 1}.jpg", image, TASK, doc.name, is_private=1)
            doc.set('proof_file', stored.file_url)
    elif action == 'confirm':
        doc.set('checked_by', user)
        doc.set('checked_on', now)
    elif action == 'reopen':
        for field in ('completed_by', 'completed_on', 'checked_by', 'checked_on'):
            doc.set(field, None)
    doc.set('state', state)
    doc.set('revision', task['revision'] + 1)
    doc.flags.from_service = True
    doc.save(ignore_permissions=True)
    return _clean({key: doc.get(key) for key in FIELDS})


def get(name, user=None):
    """One task with its trail, for a person who may see it."""
    me = who(user or frappe.session.user)
    doc = frappe.get_doc(TASK, name)
    task = _clean({key: doc.get(key) for key in FIELDS})
    if not rules.can_see(me, task):
        raise rules.RuleError('not_allowed', 'You do not have access to this task.')
    task['trail'] = [{key: row.get(key) for key in ('step', 'by', 'at', 'reason', 'from_value', 'to_value')}
                     for row in (doc.get('trail') or [])]
    return task


def allowed_actions(me, task, people):
    """The actions this person may take on this task now, so a screen shows only buttons that will work. `assign` is
    listed when there is at least one person they could give it to."""
    allowed = []
    for action in rules.ACTIONS:
        try:
            if action == 'assign':
                if any(rules.may_assign_to(me, task, user, set(people)) for user in people) \
                        and task.get('state') in rules.PENDING:
                    allowed.append(action)
                continue
            rules.check_action(me, task, action, reason='-', note='-', has_file=True, due_date=today())
            allowed.append(action)
        except rules.RuleError:
            pass
    return allowed
