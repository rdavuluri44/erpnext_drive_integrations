"""Two one-off steps for chat before a release (P146; owner, 1 December 2026). Both look only, unless `apply=1`.

* `apply_chat_names(path)`: the chat names the sign-in service holds (written by `integrations/chat/chat_names.py`
  as {mail address: chat name}) go onto the matching User records, where the chat rooms read them. Never written,
  only counted:
  - a User that already has a chat name (a different one is a `conflict`: a chat address cannot be renamed);
  - a name another User already has, or one the list gives to two addresses (`conflict`, `duplicate_name`);
  - a name the chat server already has an account for (`chat_account_exists`): it may belong to someone whose
    account was deleted from the sign-in service, so an admin checks it by hand (docs/sop/chat-names.md).
  Writing needs the chat server, to make that last check. Every name written leaves a comment on the User record.

      bench --site <site> execute erpnext_drive_integrations.chat_rooms.names.apply_chat_names \\
          --kwargs '{"path": "/home/frappe/chat-names.json"}'                       # look only
      ... --kwargs '{"path": "/home/frappe/chat-names.json", "apply": 1}'           # write

* `close_notices_rooms()`: the per-person Notices rooms made before 29 November 2026, when notices moved to the
  Inbox (C8: closed on the test site in the launch round, P144; refused anywhere else). Everyone is taken out, the
  bot leaves, and the room's address is removed last, so a run that stops half-way finds the room again. A refusal
  counts as done only when the room confirms the person (or the bot) is no longer in it. Its messages stay on the
  chat server.

      bench --site <site> execute erpnext_drive_integrations.chat_rooms.names.close_notices_rooms
      bench --site <site> execute erpnext_drive_integrations.chat_rooms.names.close_notices_rooms --kwargs '{"apply": 1}'

Both answer counts only, never a name or an address.
"""
import json
import os

import frappe

from erpnext_drive_integrations.chat_rooms import rules
from erpnext_drive_integrations.chat_rooms.matrix import ChatError
from erpnext_drive_integrations.chat_rooms.sync import CHAT_NAME_FIELD, bot

CLOSED_REASON = 'Notices are in the Inbox now'
# The chat server answers these when the person (or the bot) is no longer in the room.
GONE = (403, 404)


def read_names(path):
    with open(path, encoding='utf-8') as handle:
        names = json.load(handle)
    if not isinstance(names, dict):
        frappe.throw('The chat names file must map mail addresses to chat names.')
    return {str(mail).strip().lower(): str(name).strip() for mail, name in names.items()}


def plan_names(names, users, account_exists=None):
    """names: {mail: chat name}; users: [{'name', 'email', 'chat_name'}]; account_exists(chat name) -> bool, or None
    when the chat server is not asked (looking only). Returns ({user: chat name to set}, counts). Pure, so the rule
    is tested without a site."""
    by_mail = {}
    for user in users:
        for mail in {str(user.get('email') or '').lower(), str(user.get('name') or '').lower()} - {''}:
            by_mail.setdefault(mail, user)
    used = {str(u['chat_name']).lower(): u['name'] for u in users if u.get('chat_name')}
    listed = {}
    for name in names.values():
        listed[name.lower()] = listed.get(name.lower(), 0) + 1
    plan = {}
    counts = {'names': len(names), 'set': 0, 'unchanged': 0, 'conflict': 0, 'duplicate_name': 0,
              'chat_account_exists': 0, 'no_user': 0, 'invalid': 0}
    for mail, name in sorted(names.items()):
        if not rules.valid_chat_name(name):
            counts['invalid'] += 1
            continue
        user = by_mail.get(mail)
        if not user:
            counts['no_user'] += 1
            continue
        if user.get('chat_name'):
            counts['unchanged' if user['chat_name'] == name else 'conflict'] += 1
            continue
        if listed[name.lower()] > 1:
            counts['duplicate_name'] += 1
            continue
        if used.get(name.lower(), user['name']) != user['name']:
            counts['conflict'] += 1  # someone else's already
            continue
        if account_exists and account_exists(name):
            counts['chat_account_exists'] += 1
            continue
        plan[user['name']] = name
        counts['set'] += 1
    return plan, counts


def apply_chat_names(path, apply=0):
    frappe.only_for('System Manager')
    apply = bool(int(apply or 0))
    chat = bot()
    if apply and not chat:
        frappe.throw('Writing chat names needs the chat server, to check that nobody has the name already.')
    users = [{'name': u['name'], 'email': u['email'], 'chat_name': u[CHAT_NAME_FIELD]}
             for u in frappe.get_all('User', fields=['name', 'email', CHAT_NAME_FIELD], limit=0)]
    exists = (lambda name: chat.exists(rules.user_id(name, chat.server))) if chat else None
    plan, counts = plan_names(read_names(path), users, exists)
    if apply:
        for user, name in plan.items():
            frappe.db.set_value('User', user, CHAT_NAME_FIELD, name)
            # The change is kept on the record: who ran it is the comment's owner, and when.
            frappe.get_doc({'doctype': 'Comment', 'comment_type': 'Info', 'reference_doctype': 'User',
                            'reference_name': user,
                            'content': 'Chat name set to ' + name + ' from the sign-in service (P146).'}
                           ).insert(ignore_permissions=True)
        frappe.db.commit()
        if plan:
            frappe.enqueue('erpnext_drive_integrations.chat_rooms.sync.sync_all', queue='long',
                           enqueue_after_commit=True)
    counts['applied'] = apply
    return counts


def on_test_site():
    return os.environ.get('CLOUD_DEPLOYMENT_TIER') == 'test'


def close_notices_rooms(apply=0):
    frappe.only_for('System Manager')
    if not on_test_site():
        frappe.throw('The old Notices rooms are closed on the test site only.')
    chat = bot()
    if not chat:
        return {'chat': 'not set up'}
    apply = bool(int(apply or 0))
    counts = {'people': 0, 'rooms': 0, 'members': 0, 'closed': 0, 'failed': 0}
    for name in frappe.get_all('User', filters={CHAT_NAME_FIELD: ['is', 'set']}, pluck=CHAT_NAME_FIELD, limit=0):
        if not rules.valid_chat_name(name):
            continue
        counts['people'] += 1
        alias = rules.notices_alias(name)
        try:
            room = chat.room_id(alias)
            if not room:
                continue
            counts['rooms'] += 1
            try:
                members = [m for m in chat.members(room) if m != chat.user_id]
            except ChatError as error:
                if error.status not in GONE:
                    raise
                members = None  # the bot left on an earlier run: only the address is left to remove
            counts['members'] += len(members or [])
            if not apply:
                continue
            for member in members or []:
                remove_member(chat, room, member)
            if members is not None:
                leave_room(chat, room)
            chat.delete_alias(alias)
            counts['closed'] += 1
        except ChatError as error:
            counts['failed'] += 1
            frappe.log_error(title='Chat Notices room not closed', message=str(error))
    counts['applied'] = apply
    return counts


def remove_member(chat, room, member):
    """Take a person out; a refusal counts as done only when the room confirms they are no longer in it."""
    try:
        chat.remove(room, member, CLOSED_REASON)
    except ChatError as error:
        if error.status not in GONE or member in chat.states(room):
            raise


def leave_room(chat, room):
    """The bot leaves; a refusal counts as done only when the room no longer lets the bot read its members."""
    try:
        chat.leave(room)
    except ChatError as error:
        if error.status not in GONE:
            raise
        try:
            chat.members(room)
        except ChatError as check:
            if check.status in GONE:
                return
            raise
        raise error
