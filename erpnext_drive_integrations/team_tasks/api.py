"""Team tasks (P121): the calls the Desk and the phone app use. One set for both, so they show the same numbers.

Every call answers for the signed-in person only. A refusal by the rules is an answer, not an error:
`{"ok": false, "code": "...", "message": "..."}` with a code the screens can tell apart
(`not_allowed`, `changed`, `wrong_state`, `reason_needed`, `proof_needed`, `unassigned`, `date_needed`,
`title_needed`, `place_needed`, `bad_value`, `unknown_action`; a late save's `too_old_to_save`, `time_future`,
`time_invalid`, `clock_invalid` and `online_only`; under the phone's send-only token `send_only`,
`signature_needed`, `signature_invalid`, `signature_mismatch` and `key_check_unavailable`).
"""
import hashlib
import re

import frappe

from erpnext_drive_integrations.team_tasks import rules, service

# A chat message a task is made from (owner, 29 November 2026: "Make a task" on a chat message, for managers): the
# room's and the event's Matrix identifiers, as the chat server writes them.
# With the server's name (rooms up to version 11), or the 43 characters of a hash alone (version 12).
CHAT_ROOM = re.compile(r'!(?:[A-Za-z0-9._~=+/-]{1,255}:[A-Za-z0-9.-]{1,255}(:[0-9]{1,5})?|[A-Za-z0-9_-]{43})')
CHAT_EVENT = re.compile(r'\$[A-Za-z0-9._~=+/:-]{1,255}')


def _me():
    user = frappe.session.user
    if not user or user == 'Guest':
        frappe.throw('Please sign in again.', frappe.AuthenticationError)
    return service.who(user)


PEOPLE_FIELDS = ('responsible', 'assigned_by', 'completed_by', 'checked_by')


def _named(tasks, trails=()):
    """Put a display name next to every user id: `<field>_name` on each task, `by_name` on each trail step. Only for
    tasks the caller already sees."""
    found = service.names([t.get(f) for t in tasks for f in PEOPLE_FIELDS]
                          + [row.get('by') for trail in trails for row in trail])
    for t in tasks:
        for f in PEOPLE_FIELDS:
            t[f + '_name'] = found.get(t.get(f)) if t.get(f) else None
    for trail in trails:
        for row in trail:
            row['by_name'] = found.get(row.get('by')) if row.get('by') else None
    return tasks


def _out(task, today, me=None, people=None):
    out = dict(task)
    out['due_date'] = task['due_date'].isoformat() if task.get('due_date') else None
    for key in ('completed_on', 'checked_on'):
        if key in out:
            out[key] = str(out[key]) if out[key] else None
    out['days_late'] = rules.days_late(task, today)
    out['due_soon'] = rules.due_soon(task, today, service.soon_days())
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
    result = rules.my_tasks(me, tasks, today, service.soon_days())
    return {'ok': True, 'level': me['level'], 'today': today.isoformat(), 'counts': result['counts'],
            'groups': {key: _named([_out(t, today, me, people) for t in found])
                       for key, found in result['groups'].items()},
            'given_by_me': _named([_out(t, today, me, people) for t in rules.given_by_me(me, tasks)])}


@frappe.whitelist(methods=['GET'])
def board(project=None, department=None, person=None):
    """The team board, cut to my level and the chosen filters. An empty text for a filter means "none": head-office
    work for `project`, no department for `department`, unassigned for `person`."""
    me, today = _me(), service.today()
    people = service.assignable()
    result = rules.board(me, service.rows(), today, project=project, department=department, user=person,
                         soon_days=service.soon_days())
    result['tasks'] = _named([_out(t, today, me, people) for t in result['tasks']])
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
    visible = _trail_visible(frappe.session.user)
    out['trail'] = [dict(row, at=str(row['at']) if row.get('at') else None) for row in trail] if visible else []
    out['trail_hidden'] = not visible
    _named([out], [out['trail']])
    return {'ok': True, 'task': out}


def _trail_visible(user):
    """Who sees a task's trail (P141, the admin setting `trace_visible_to`): `admin` (the default) only the admin,
    `all` everyone who sees the task. Applied here, so the app's hiding of it is not the only protection."""
    try:
        from erpnext_drive_integrations.custom_hr import app_settings
        from erpnext_drive_integrations.custom_hr.access import is_manager
    except ImportError:  # the field-attendance module is not installed: the trail stays as before
        return True
    return app_settings.value('trace_visible_to') == 'all' or is_manager(user)


@frappe.whitelist(methods=['GET'])
def finished(scope='mine', days=30, start=0, limit=50):
    """Finished tasks of the last `days` days, newest finished first, `limit` of them from `start`. `mine`: the ones
    I was responsible for or gave; `team`: every one my level lets me see, as on the board."""
    me, today = _me(), service.today()
    if scope not in ('mine', 'team'):
        return {'ok': False, 'code': 'bad_value', 'message': 'Unknown list.'}
    try:
        days, start, limit = int(days), int(start), int(limit)
    except (TypeError, ValueError):
        return {'ok': False, 'code': 'bad_value', 'message': 'Unknown page.'}
    days, start, limit = min(max(days, 1), 366), max(start, 0), min(max(limit, 1), 200)
    found = [t for t in service.finished(days) if rules.can_see(me, t) and (scope == 'team' or rules.own(me, t))]
    found.sort(key=lambda t: (str(t.get('completed_on') or ''), t.get('name') or ''), reverse=True)
    return {'ok': True, 'today': today.isoformat(), 'scope': scope, 'days': days, 'start': start, 'limit': limit,
            'total': len(found), 'tasks': _named([_out(t, today) for t in found[start:start + limit]])}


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


class _Refused(Exception):
    def __init__(self, error):
        super().__init__(str(error))
        self.error = error


# Late saves (owner, 6 December 2026, OUT-1 item 3; custom_hr/late_save.py): a task write kept on the phone without
# signal may be sent later with `made_at` and `clock_offset_s`. A checker's decision (confirm, reopen) is online only.
ONLINE_ONLY = ('confirm', 'reopen')


def _late(method, request_id, made_at, clock_offset_s, action=None):
    """(the late save's corrected time or None, a refusal answer or None). A decision sent with `made_at` is refused
    (`online_only`); a time too old, in the future or unreadable is refused with late_save's code, as the rules'
    refusals here are: an answer, not an error. A resend whose first answer is kept is not judged again."""
    from erpnext_drive_integrations.custom_hr import late_save
    from erpnext_drive_integrations.custom_hr.domain import RuleError
    if not late_save.sent(made_at):
        return None, None
    if action in ONLINE_ONLY:
        return None, _refused(rules.RuleError(late_save.ONLINE_ONLY, late_save.ONLINE_ONLY_MESSAGE))
    try:
        return late_save.when(method, request_id, made_at, clock_offset_s), None
    except RuleError as error:
        return None, _refused(rules.RuleError(error.code, str(error)))


def _late_content(content, made_at, clock_offset_s):
    """What the call was sent, with the late save's time when there is one (a resend with another time is another
    request). Left as before without one, so the fingerprints of earlier writes do not change."""
    from erpnext_drive_integrations.custom_hr import late_save
    if late_save.sent(made_at):
        return dict(content, made_at=made_at, clock_offset_s=clock_offset_s)
    return content


def _unsigned(method, values, request_id, made_at, clock_offset_s, late_signed, late_signature):
    """Under a send-only token (BG-S6), the refusal answer for a write without the phone key's valid signature from
    when it was saved (`signature_needed`, `signature_invalid`, `signature_mismatch`, `key_check_unavailable`), or
    None. The signature is checked against what is sent with the request ID and the late save's time; it is never part
    of the request's content (BG-S5: the same request whichever credential sends it). Without the token: None."""
    from erpnext_drive_integrations.custom_hr import request_log, send_token
    if not send_token.in_use():
        return None
    content = dict(values, request_id=request_log.given(request_id), made_at=made_at, clock_offset_s=clock_offset_s)
    problem = send_token.late_signature_problem(method, content, late_signed, late_signature)
    return _refused(rules.RuleError(problem[0], problem[1])) if problem else None


def _once(method, request_id, values, run, made=None):
    """The app's request ID (P103, as for attendance): the same ID sent again answers the first answer and changes
    nothing, so a retry after a lost answer never makes a second task; the same ID with other content is refused.
    A refused call keeps nothing, so the ID can be sent again once the person corrected what was wrong.

    P157: the content's fingerprint is kept beside the ID (request_log), and the same ID with other content is
    refused with `request_id_mismatch`; without the argument the `X-Request-ID` header is the ID. Rows kept before
    carry the shortened fingerprint in the call's name and are still compared."""
    from erpnext_drive_integrations.custom_hr import request_log
    request_id = request_log.given(request_id)
    if not request_id:
        if request_log.native():  # the phone app always sends one (owner, 1 December 2026)
            request_log.refuse(request_log.NEEDED, 'request_id_needed')
        try:
            return run()
        except _Refused as refused:
            return _refused(refused.error)
    frappe.db.savepoint('team_task_request')
    try:
        return request_log.once(method, request_id, run, content=values, made_on_phone_at=made)
    except _Refused as refused:
        frappe.db.rollback(save_point='team_task_request')
        return _refused(refused.error)


@frappe.whitelist(methods=['POST'])
def add(title, description=None, kind=None, priority=None, due_date=None, project=None, department=None,
        responsible=None, needs_proof=None, needs_check=None, chat_room=None, chat_event=None, request_id=None,
        made_at=None, clock_offset_s=None, late_signed=None, late_signature=None):
    """Add a task: for myself, or for someone I may give tasks to. Managers may leave it unassigned. With
    `chat_room` and `chat_event` a manager makes the task from that chat message; the task links back to it. The
    due date is required and may not be in the past (today is allowed). `made_at` and `clock_offset_s`: a task made
    on the phone without signal and sent later (late_save). With a send-only token (BG-S4, BG-S6) only a task for
    myself (`responsible` is me, no chat message), signed by the phone key when it was saved (`late_signed`,
    `late_signature`); else `send_only` or the signature's code."""
    me = _me()
    from erpnext_drive_integrations.custom_hr import send_token
    if not send_token.task_add_allowed(responsible, chat_room, chat_event):
        return _refused(rules.RuleError(send_token.SEND_ONLY, 'A task for someone else is given with the app open '
                                                               'and unlocked.'))
    values = {'title': title, 'description': description, 'kind': kind, 'priority': priority,
              'due_date': due_date, 'project': project, 'department': department,
              'responsible': responsible, 'needs_proof': needs_proof, 'needs_check': needs_check}
    problem = _unsigned('team_tasks.add', dict(values, chat_room=chat_room, chat_event=chat_event),
                        request_id, made_at, clock_offset_s, late_signed, late_signature)
    if problem:
        return problem
    made, refused = _late('team_tasks.add', request_id, made_at, clock_offset_s)
    if refused:
        return refused

    def run():
        try:
            source = chat_source(me, chat_room, chat_event) if (chat_room or chat_event) else None
            return {'ok': True, 'name': service.add(values, source=source, due_needed=True)}
        except rules.RuleError as error:
            raise _Refused(error)
    return _once('team_tasks.add', request_id, _late_content(dict(values, chat_room=chat_room, chat_event=chat_event),
                                                             made_at, clock_offset_s), run, made)


@frappe.whitelist(methods=['POST'])
def act(name, action, reason=None, note=None, proof_file=None, to_user=None, due_date=None, revision=None,
        photo=None, request_id=None, made_at=None, clock_offset_s=None, late_signed=None, late_signature=None):
    """Take one action on a task: start, wait, done, confirm, reopen, cancel, assign, move_due. Send the `revision`
    the screen showed: a task that changed since is refused with `changed`. With `done`, `photo` (a base64 data URL
    of a JPEG, PNG or WebP picture) is the proof: re-encoded and kept as a private file on the task. `made_at` and
    `clock_offset_s`: an action taken on the phone without signal and sent later (late_save); never a checker's
    confirm or reopen (`online_only`). With a send-only token (BG-S4, BG-S6) only `start`, `wait` and `done` on a
    task I am responsible for (else `send_only`), signed by the phone key when it was saved (`late_signed`,
    `late_signature`)."""
    me = _me()
    from erpnext_drive_integrations.custom_hr import send_token
    if not send_token.task_action_allowed(action):  # BG-S4: only the responsible person's own steps
        return _refused(rules.RuleError(send_token.SEND_ONLY, 'This is done with the app open and unlocked.'))
    problem = _unsigned('team_tasks.act', {'name': name, 'action': action, 'reason': reason, 'note': note,
                                           'proof_file': proof_file, 'to_user': to_user, 'due_date': due_date,
                                           'revision': revision, 'photo': photo},
                        request_id, made_at, clock_offset_s, late_signed, late_signature)
    if problem:
        return problem
    made, refused = _late('team_tasks.act', request_id, made_at, clock_offset_s, action)
    if refused:
        return refused
    own_only = send_token.in_use()

    def run():
        try:
            after = service.act(name, action, reason=reason, note=note, proof_file=proof_file, to_user=to_user,
                                due_date=due_date, revision=revision, photo=photo, own_only=own_only)
        except rules.RuleError as error:
            raise _Refused(error)
        return {'ok': True, 'task': _named([_out(after, service.today(), me, service.assignable())])[0]}
    content = {'name': name, 'action': action, 'reason': reason, 'note': note, 'proof_file': proof_file,
               'to_user': to_user, 'due_date': due_date, 'revision': revision,
               # the photo's own fingerprint (P157 review): a resend with another proof photo is another request
               'photo': hashlib.sha256(str(photo).encode()).hexdigest() if photo else None}
    return _once('team_tasks.act', request_id, _late_content(content, made_at, clock_offset_s), run, made)
