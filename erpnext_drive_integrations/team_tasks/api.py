"""Team tasks (P121): the calls the Desk and the phone app use. One set for both, so they show the same numbers.

Every call answers for the signed-in person only. A refusal by the rules is an answer, not an error:
`{"ok": false, "code": "...", "message": "..."}` with a code the screens can tell apart
(`not_allowed`, `changed`, `wrong_state`, `reason_needed`, `proof_needed`, `unassigned`, `date_needed`,
`title_needed`, `place_needed`, `bad_value`, `unknown_action`).
"""
import re

import frappe

from erpnext_drive_integrations.team_tasks import rules, service

# A chat message a task is made from (owner, 29 November 2026: "Make a task" on a chat message, for managers): the
# room's and the event's Matrix identifiers, as the chat server writes them.
CHAT_ROOM = re.compile(r'![A-Za-z0-9._~=+/-]{1,255}:[A-Za-z0-9.-]{1,255}(:[0-9]{1,5})?')
CHAT_EVENT = re.compile(r'\$[A-Za-z0-9._~=+/:-]{1,255}')


def _me():
    user = frappe.session.user
    if not user or user == 'Guest':
        frappe.throw('Please sign in again.', frappe.AuthenticationError)
    return service.who(user)


def _out(task, today, me=None, people=None):
    out = dict(task)
    out['due_date'] = task['due_date'].isoformat() if task.get('due_date') else None
    for key in ('completed_on', 'checked_on'):
        if key in out:
            out[key] = str(out[key]) if out[key] else None
    out['days_late'] = rules.days_late(task, today)
    out['due_soon'] = rules.due_soon(task, today)
    out['waits_for_check'] = rules.waits_for_check(task)
    key = out.pop('source_key', None)
    out.pop('creation', None)
    if task.get('source_app') == 'chat' and key and key.startswith('chat:'):
        room, _, event = key[5:].partition('/')
        out['source_chat'] = {'room': room, 'event': event}
    if me is not None:
        out['can'] = service.allowed_actions(me, task, people or {})
    return out


def _refused(error):
    return {'ok': False, 'code': error.code, 'message': str(error)}


@frappe.whitelist(methods=['GET'])
def mine():
    """My tasks in their groups, what waits for my confirmation, and what I gave to others."""
    me, today = _me(), service.today()
    tasks = service.rows()
    people = service.assignable()
    result = rules.my_tasks(me, tasks, today)
    return {'ok': True, 'level': me['level'], 'today': today.isoformat(), 'counts': result['counts'],
            'groups': {key: [_out(t, today, me, people) for t in found] for key, found in result['groups'].items()},
            'given_by_me': [_out(t, today, me, people) for t in rules.given_by_me(me, tasks)]}


@frappe.whitelist(methods=['GET'])
def board(project=None, department=None, person=None):
    """The team board, cut to my level and the chosen filters. An empty text for a filter means "none": head-office
    work for `project`, no department for `department`, unassigned for `person`."""
    me, today = _me(), service.today()
    people = service.assignable()
    result = rules.board(me, service.rows(), today, project=project, department=department, user=person)
    result['tasks'] = [_out(t, today, me, people) for t in result['tasks']]
    for row in result['by_person']:
        row['label'] = (people.get(row['user']) or {}).get('label') or row['user'] or 'Unassigned'
    result.update(ok=True, today=today.isoformat(),
                  scope={'projects': sorted(me['projects']), 'departments': sorted(me['departments'])})
    return result


@frappe.whitelist(methods=['GET'])
def task(name):
    """One task with its trail and the actions I may take on it now."""
    me, today = _me(), service.today()
    try:
        found = service.get(name)
    except rules.RuleError as error:
        return _refused(error)
    trail = found.pop('trail')
    out = _out(found, today, me, service.assignable())
    out['trail'] = [dict(row, at=str(row['at']) if row.get('at') else None) for row in trail]
    return {'ok': True, 'task': out}


@frappe.whitelist(methods=['GET'])
def people():
    """The people I may give a task to."""
    me = _me()
    everyone = service.assignable()
    probe = {'assigned_by': me['user']}
    return {'ok': True, 'people': sorted((p for user, p in everyone.items()
                                          if rules.may_assign_to(me, probe, user, set(everyone))),
                                         key=lambda p: p['label'])}


def chat_source(me, room, event):
    """The source of a task made from a chat message, or a refusal. Only managers make tasks from chat messages;
    the same message makes one task (a second call returns the first)."""
    if me['level'] not in rules.MANAGERS:
        raise rules.RuleError('not_allowed', 'Only a manager can make a task from a chat message.')
    if not (isinstance(room, str) and CHAT_ROOM.fullmatch(room) and isinstance(event, str)
            and CHAT_EVENT.fullmatch(event)):
        raise rules.RuleError('bad_value', 'That chat message cannot be found.')
    return {'app': 'chat', 'key': 'chat:' + room + '/' + event}


@frappe.whitelist(methods=['POST'])
def add(title, description=None, kind=None, priority=None, due_date=None, project=None, department=None,
        responsible=None, needs_proof=None, needs_check=None, chat_room=None, chat_event=None):
    """Add a task: for myself, or for someone I may give tasks to. Managers may leave it unassigned. With
    `chat_room` and `chat_event` a manager makes the task from that chat message; the task links back to it."""
    me = _me()
    try:
        source = chat_source(me, chat_room, chat_event) if (chat_room or chat_event) else None
        name = service.add({'title': title, 'description': description, 'kind': kind, 'priority': priority,
                            'due_date': due_date, 'project': project, 'department': department,
                            'responsible': responsible, 'needs_proof': needs_proof, 'needs_check': needs_check},
                           source=source)
    except rules.RuleError as error:
        return _refused(error)
    return {'ok': True, 'name': name}


@frappe.whitelist(methods=['POST'])
def act(name, action, reason=None, note=None, proof_file=None, to_user=None, due_date=None, revision=None):
    """Take one action on a task: start, wait, done, confirm, reopen, cancel, assign, move_due. Send the `revision`
    the screen showed: a task that changed since is refused with `changed`."""
    me = _me()
    try:
        after = service.act(name, action, reason=reason, note=note, proof_file=proof_file, to_user=to_user,
                            due_date=due_date, revision=revision)
    except rules.RuleError as error:
        return _refused(error)
    return {'ok': True, 'task': _out(after, service.today(), me, service.assignable())}
