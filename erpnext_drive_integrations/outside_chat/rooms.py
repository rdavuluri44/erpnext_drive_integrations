"""The outside rooms on the chat server (P178): the Frappe side of the room rules in `rules.py`.

Built on the chat rooms module's bot (`chat_rooms.matrix.Bot`): the same bot, the same token, no admin right, and
the business system only ever calls the chat server. So a member's message is not pushed to us: a run every
minute reads what was written in each outside room since the last run (`pull`).

* `sync` (hourly, and after the admin changes a room or its list): every room on the admin's list exists, is
  named as an outside room, and holds exactly the people on its list. Only the bot can invite. Anyone found in a
  room who was never on its list is removed and reported to the admin inbox as critical. A listed person who left,
  joined a project or changed department is taken off the list and out of the room, and reported.
* `pull` (every minute): a listed member's text in an outsider's thread is saved in the log and sent to the
  outsider under the department's name. Anything else typed in the room is not sent, and the bot says so there.
  Second part: a member's edit or removal of their own message inside the window changes or removes it for the
  outsider (after the window the bot says a correction must be sent); a line `!move <department>` in a thread
  moves the thread (`service.move_thread`) and is never sent to the outsider.
* `tell`: the room is told about a message the business system sent by itself (an alert, a consent, a move).
* `post_inbound`: an outsider's message goes into their one thread of the room; the thread's first line says who
  Telegram says they are, the verified number and what the business system knows.

A room is found by its fixed address (`#outside-<record name>`), which the chat server reserves for the bot, and
is used only when the bot itself made it.
"""
import frappe
from frappe.utils import get_datetime, now_datetime

from erpnext_drive_integrations.chat_rooms import rules as chat_rules
from erpnext_drive_integrations.chat_rooms import sync as chat_sync
from erpnext_drive_integrations.chat_rooms.matrix import ChatError
from erpnext_drive_integrations.outside_chat import files, rules, service

# Members may write; only the bot invites, removes, renames or changes the rules. No calls in an outside room.
LEVELS = dict(chat_rules.MEMBER_LEVELS, events={})
REMOVED_REASON = 'Not on the outside room\'s list'
PAGE = 100
PULL_AFTER = 'outside-chat:pull-after'   # the room that gave no answer; the next run begins after it


def bot():
    """The chat rooms module's bot, or None when chat is not set up on this site."""
    return chat_sync.bot()


def _set(room, values):
    frappe.db.set_value(rules.ROOM, room, values, update_modified=False)


# ---------- the rooms follow the admin's list ----------

def sync():
    if not service.feature_on():
        return None
    chat = bot()
    if not chat:
        return None
    done = {'created': 0, 'invited': 0, 'removed': 0, 'intruders': 0, 'taken_off_list': 0, 'renamed': 0,
            'failed': 0, 'not_signed_in_yet': 0, 'without_chat_name': 0}
    for room in service.rooms_list():
        try:
            _sync_room(chat, room, done)
        except (ChatError, chat_rules.RuleError, rules.OutsideChatError) as error:
            done['failed'] += 1
            frappe.log_error(title='Outside room not updated', message='%s: %s' % (room['name'], error))
    return done


def _take_off(room, row, reason, done):
    frappe.db.set_value(rules.MEMBER, row, {'enabled': 0, 'removed_reason': reason, 'removed_at': now_datetime()})
    done['taken_off_list'] += 1
    service.alert('member-%s' % row, 'warning', 'Outside chat: a member was taken off a room\'s list',
                  f'Room "{room["label"]}": a listed member was taken off the list and out of the room '
                  f'({reason.lower()}). Add them again in the list if they should still answer outsiders.',
                  '/desk/outside-chat-member/' + row)


def _sync_room(chat, room, done):
    rows = frappe.get_all(rules.MEMBER, filters={'room': room['name']},
                          fields=['name', 'user', 'enabled', 'department_when_added'])
    people = {row['user']: service.person(row['user']) for row in rows}
    listed = [row for row in rows if row.get('enabled')] if room['enabled'] else []
    names, dropped, waiting = rules.wanted_members(listed, people)
    for row, reason in dropped:
        _take_off(room, row, reason, done)
    done['without_chat_name'] += len(waiting)
    members = []
    for name in names:
        if chat.exists(chat_rules.user_id(name, chat.server)):
            members.append(name)
        else:
            done['not_signed_in_yet'] += 1
    title = rules.ROOM_NAME.format(label=room['label'])
    room_id = room.get('matrix_room_id')
    if not room_id:
        alias = rules.alias(room['name'])
        room_id = chat.room_id(alias)
        if room_id and chat.creator(room_id) != chat.user_id:
            service.alert('room-not-ours-%s' % room['name'], 'critical',
                          'Outside chat: a room address is held by a room the bot did not make',
                          f'The address for the outside room "{room["label"]}" points to a room someone else made. '
                          'Nothing is posted there. Remove that address on the chat server, then save the room again.')
            raise rules.OutsideChatError('The room address is taken by a room the bot did not make.', 'room_not_ours')
        made = not room_id
        if made:
            if not room['enabled']:
                return
            room_id = chat.create_room(alias, title, rules.ROOM_TOPIC, LEVELS,
                                       [chat_rules.user_id(name, chat.server) for name in members])
            done['created'] += 1
            done['invited'] += len(members)
        _set(room['name'], {'matrix_room_id': room_id, 'pull_position': chat.position(room_id)})
        if made:
            return
    elif not room.get('pull_position'):
        _set(room['name'], {'pull_position': chat.position(room_id)})
    states = chat.states(room_id)
    invite, remove = chat_rules.membership_changes(members, sorted(states), chat.user_id)
    # Someone still only invited although their account exists: make the invitation again, so it is accepted.
    again = [who for who, state in sorted(states.items()) if state == 'invite' and who not in remove]
    ever = {people[row['user']].get('chat_name') for row in rows}
    intruders = [who for who in remove if rules.chat_name_of(who, chat.server) not in ever]
    for who in remove + again:
        chat.remove(room_id, who, REMOVED_REASON)
    for who in invite + again:
        chat.invite(room_id, who)
    done['invited'] += len(invite) + len(again)
    done['removed'] += len(remove)
    if intruders:
        done['intruders'] += len(intruders)
        _intruder(room, len(intruders), 'was in the room and has been removed')
    if chat.name(room_id) != title:
        chat.rename(room_id, title)
        done['renamed'] += 1


def _intruder(room, count, what):
    service.alert('intruder-%s' % room['name'], 'critical', 'Outside chat: someone not on the list in an outside room',
                  f'Room "{room["label"]}": {count} chat account(s) not on the room\'s member list {what}. Members '
                  'come only from the list in the business system. Find out how they got in (the chat server\'s own '
                  'admin tools) and what they saw. See the SOP "Communicating with outsiders through the company bot".')


# ---------- an outsider's message into the room ----------

def _room_id(room):
    row = service._room(room)
    if not row or not row.get('matrix_room_id'):
        raise rules.OutsideChatError('The outside room is not made on the chat server yet.', 'room_not_made')
    return row['matrix_room_id']


def post_inbound(doc):
    """Put one saved message of an outsider into their thread; answers the chat server's ID of it. The thread's
    first line is posted the first time. A repeat posts nothing twice (the chat server keeps one per key)."""
    chat = bot()
    if not chat:
        raise rules.OutsideChatError('Chat is not set up on this site.', 'chat_not_configured')
    if not doc.thread or not doc.room:
        raise rules.OutsideChatError('The message has no thread.', 'room_not_made')
    room_id = _room_id(doc.room)
    root = _root(chat, room_id, doc.thread)
    text = doc.text if int(doc.version or 1) == 1 else rules.EDITED.format(text=doc.text)
    event = chat.send(room_id, 'oc-' + doc.name, rules.thread_content(text, root))
    if not event:
        raise rules.OutsideChatError('The chat server gave no ID for the message.', 'chat_failed')
    return event


def _root(chat, room_id, thread):
    """The first line of an outsider's thread in the room, posted the first time it is needed: who Telegram says
    they are, the verified number and what the business system knows. Answers the chat server's ID of it."""
    thread = frappe.get_doc(rules.THREAD, thread, for_update=True)
    if not thread.root_event:
        who = frappe.db.get_value(rules.CONTACT, thread.outsider,
                                  ['shown_name', 'username', 'number', 'match_state', 'parties'], as_dict=True)
        title = rules.thread_title(who.get('shown_name'), who.get('number'), who.get('match_state'),
                                   rules.parties_from(who.get('parties')), who.get('username'))
        thread.root_event = chat.send(room_id, 'oc-root-' + thread.name, {'msgtype': 'm.text', 'body': title})
        if not thread.root_event:
            raise rules.OutsideChatError('The chat server gave no ID for the thread.', 'chat_failed')
        service._save(thread)
    return thread.root_event


def tell(room, text, key, thread=None):
    """Tell the members about a message the business system sent by itself: in the outsider's thread, or in the
    room when there is none (nobody to write to on Telegram). Unlike `notice` it fails loudly, so the job tries
    again. A repeat posts nothing twice."""
    chat = bot()
    if not chat:
        raise rules.OutsideChatError('Chat is not set up on this site.', 'chat_not_configured')
    room_id = _room_id(room)
    content = rules.thread_content(text, _root(chat, room_id, thread)) if thread else {'body': text}
    if not chat.send(room_id, key, dict(content, msgtype='m.notice')):
        raise rules.OutsideChatError('The chat server gave no ID for the message.', 'chat_failed')


def notice(room, text, key, thread=None, chat=None):
    """The bot's own word to the members, in a thread or in the room. Never important enough to fail anything. True: said, or
    there is nothing to wait for. None: the chat server refused it. False: it gave no answer at all."""
    try:
        chat = chat or bot()
        root = thread and frappe.db.get_value(rules.THREAD, thread, 'root_event')
        content = rules.thread_content(text, root) if root else {'body': text}
        chat.send(_room_id(room), key, dict(content, msgtype='m.notice'))
    except ChatError as error:
        return False if error.status is None else None
    except (rules.OutsideChatError, AttributeError):
        pass
    return True


# ---------- what members wrote ----------

def pull():
    """Every minute: read what was written in each outside room since the last run, save a member's message to an
    outsider in the log. A job of its own sends it, so a slow Telegram keeps no room unread. A room's place is saved
    with its messages, so nothing is read twice; a message already in the log (by the chat server's ID) is never taken again. At a room without any answer the
    reading stops, so a silent chat server holds the worker for one wait only; the next run begins after that room, so a
    room that is silent by itself keeps no other back."""
    if not service.feature_on():
        return None
    chat = bot()
    if not chat:
        return None
    values = service.settings()
    done = {'taken': 0, 'refused': 0, 'failed': 0, 'changed': 0, 'moved': 0}
    listed = [room for room in service.rooms_list()
              if room['enabled'] and room.get('matrix_room_id') and room.get('pull_position')]
    silent = service.marked(PULL_AFTER)
    start = next((at + 1 for at, room in enumerate(listed) if room['name'] == silent), 0)
    for room in listed[start:] + listed[:start]:
        people = set()
        try:
            _pull_room(chat, room, values, done, people)
            for contact in sorted(people):
                service._queue(contact)
        except ChatError as error:
            frappe.db.rollback()
            done['failed'] += 1
            frappe.log_error(title='Outside room not read', message='%s: %s' % (room['name'], error))
            if error.status is None:
                frappe.db.commit()
                service.mark(PULL_AFTER, room['name'], 86400)
                break
        except service.telegram.too_long():
            service.mark(PULL_AFTER, room['name'], 86400)
            raise
        frappe.db.commit()
    return done


def _members(room):
    """The room's listed members now, as {chat name: user}."""
    out = {}
    for user in frappe.get_all(rules.MEMBER, filters={'room': room, 'enabled': 1}, pluck='user'):
        who = service.person(user)
        if who['enabled'] and who['chat_name'] and not who['project_staff']:
            out[who['chat_name']] = user
    return out


def _pull_room(chat, room, values, done, people):
    """`people` gets the outsiders something may now wait for."""
    position, left = room['pull_position'], values['pull_events_per_run']
    members = _members(room['name'])
    while left > 0:
        events, after = chat.messages(room['matrix_room_id'], position, min(PAGE, left), rules.ROOM_TYPES)
        for event in events:
            _member_event(chat, room, members, event, values, done, people)
        left -= len(events)
        if after == position:
            break
        position = after
        if not events:
            break
    if position != room['pull_position']:
        _set(room['name'], {'pull_position': position})


THREAD_FIELDS = ['name', 'outsider', 'state']
TARGET_FIELDS = ['name', 'thread', 'written_by', 'at', 'kind', 'version']


def _member_event(chat, room, members, event, values, done, people):
    found = rules.room_event(event, chat.user_id)
    if not found or frappe.db.exists(rules.MESSAGE, {'matrix_event_id': found['event_id']}):
        return
    key = 'oc-n-' + found['event_id']
    thread, target, change = None, None, found['how'] in ('edit', 'delete')
    if change:
        # The message being edited or removed: one a member sent to an outsider from this room, as first sent.
        target = found['root'] and frappe.db.get_value(
            rules.MESSAGE, {'matrix_event_id': found['root'], 'room': room['name'], 'direction': rules.OUT,
                            'kind': ['in', [rules.KIND_MESSAGE, rules.KIND_FILE]], 'version': 1}, TARGET_FIELDS, as_dict=True)
        thread = target and frappe.db.get_value(rules.THREAD, target.get('thread'), THREAD_FIELDS, as_dict=True)
    elif found['how'] == 'thread':
        thread = frappe.db.get_value(rules.THREAD, {'room': room['name'], 'root_event': found['root']},
                                     THREAD_FIELDS, as_dict=True)

    def say(text):
        done['refused'] += 1
        notice(room['name'], text, key, thread and thread.get('name'), chat)

    user = members.get(rules.chat_name_of(found['sender'], chat.server))
    if thread:
        people.add(thread.get('outsider'))
    if found['how'] == 'delete' and target and target.get('kind') == rules.KIND_FILE and _wrote(target, found, chat):
        # Also by somebody who has left the room's list: it only closes something.
        return _file_change(found, target, target['written_by'], say, done)
    if found['how'] == 'delete' and not (user and target):
        return   # a removal of something that never went to an outsider, or by nobody on the list: nothing to do
    if not user:
        _intruder(room, 1, 'wrote in the room; the message was not sent to anyone')
        return say(rules.NOT_A_MEMBER)
    if change:
        return _change(room, found, target, user, values, say, done)
    if not thread:
        return say(rules.NOT_IN_THREAD)
    command = rules.room_command(found['text']) if found['text_message'] else None
    if command:
        return _command(room, found, thread, command, user, say, done, chat)
    if thread.get('state') == rules.MOVED:
        return say(rules.THREAD_CLOSED)
    if found['file']:
        code = _file(room, thread, found, user)
        return say(rules.FILE_REFUSED[code]) if code else _answered(thread, done)
    if not found['text_message']:
        return say(rules.ONLY_TEXT_OUT)
    try:
        text = rules.outgoing(room['label'], found['text'], values['text_max_chars'])
    except rules.OutsideChatError as error:
        return say(str(error) if error.code in ('text_too_long', 'file_attach_again') else rules.ONLY_TEXT_OUT)
    contact = frappe.get_doc(rules.CONTACT, thread.get('name') and thread.get('outsider'))
    service.send_text(contact, text, room=room['name'], thread=thread.get('name'), kind=rules.KIND_MESSAGE,
                      written_by=user, matrix_event_id=found['event_id'])
    _answered(thread, done)


def _answered(thread, done):
    doc = frappe.get_doc(rules.THREAD, thread.get('name'), for_update=True)
    doc.last_out_at, doc.waiting_since = now_datetime(), None
    service._save(doc)
    done['taken'] += 1


def _file(room, thread, found, user):
    """A file for the outsider: None when its message waits to be sent, else why not. A fault with one file stops nothing else."""
    frappe.db.savepoint('outside_file')
    try:
        files.send(room, thread, found, user)
    except rules.OutsideChatError as error:
        return error.code
    except service.telegram.too_long():
        raise
    except Exception as error:  # noqa: BLE001 - its text may hold a file's name
        if isinstance(error, tuple(kind for kind in (getattr(frappe, 'QueryDeadlockError', None), getattr(frappe, 'QueryTimeoutError', None)) if kind)):
            raise       # a busy database: the next minute reads the room again
        frappe.db.rollback(save_point='outside_file')
        frappe.log_error(title='Outside chat: a file was not sent', message=type(error).__name__)
        return 'file_attach_again'
    return None


def _wrote(target, found, chat):
    """Whether who removed the message wrote it, by their chat name: on the room's list or not."""
    name = target.get('written_by') and service.person(target['written_by'])['chat_name']
    return bool(name) and name == rules.chat_name_of(found['sender'], chat.server)


def _file_change(found, target, user, say, done):
    """A member deleted the message of a file they sent: at any time, not only inside the window, it is taken back."""
    if found['how'] != 'delete':
        return say(rules.ONLY_TEXT_EDIT)
    if target.get('written_by') != user:
        return say(rules.CHANGE_REFUSED['edit_not_writer'])
    files.withdrawn(frappe.db.get_value(rules.MESSAGE, target['name'], 'file_link'), user, found['event_id'])
    done['changed'] += 1


def _change(room, found, target, user, values, say, done):
    """A member edited or removed a message. Inside the window, and by its writer, it is changed or removed for
    the outsider; otherwise nothing changes for the outsider and the bot says why in the thread."""
    if target and target.get('kind') == rules.KIND_FILE:
        return _file_change(found, target, user, say, done)
    window = values['member_edit_minutes']
    last = service.last_version(target['name']) if target else None
    minutes = (now_datetime() - get_datetime(target['at'])).total_seconds() / 60 if target else 0
    code = rules.change_problem(bool(target), bool(target) and target.get('written_by') == user,
                                bool(last) and last.get('kind') == rules.KIND_DELETED, minutes, window)
    if code:
        return say(rules.CHANGE_REFUSED[code].format(minutes=window))
    if found['how'] == 'delete':
        service.delete_for_outsider(last, user, found['event_id'])
    else:
        if found['file'] or not found['text_message']:
            return say(rules.ONLY_TEXT_EDIT)
        try:
            text = rules.outgoing(room['label'], found['text'], values['text_max_chars'])
        except rules.OutsideChatError as error:
            return say(str(error) if error.code == 'text_too_long' else rules.ONLY_TEXT_EDIT)
        service.edit_for_outsider(last, text, user, found['event_id'])
    done['changed'] += 1


def _command(room, found, thread, command, user, say, done, chat):
    """A line that starts with `!` in a thread: a command to the bot, never sent to the outsider."""
    if command.get('command') != 'move':
        return say(rules.COMMAND_UNKNOWN)
    try:
        moved = service.move_thread(thread.get('name'), command['target'], user, command['take'], found['event_id'])
    except rules.OutsideChatError as error:
        return say(str(error))
    done['moved'] += 1
    notice(room['name'], rules.MOVED_AWAY.format(new=moved['label'], who=service.person_name(user)),
           'oc-n-' + found['event_id'], thread.get('name'), chat)
