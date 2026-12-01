"""Two one-off steps for chat before a release (P146; owner, 1 December 2026). Both look only, unless `apply=1`.

* `apply_chat_names(path)`: the chat names the sign-in service holds (written by `integrations/chat/chat_names.py`
  as {mail address: chat name}) go onto the matching User records, where the chat rooms read them. A User that
  already has a chat name keeps it; a different one is counted as a conflict, never changed, because a chat
  address cannot be renamed.

      bench --site <site> execute erpnext_drive_integrations.chat_rooms.names.apply_chat_names \\
          --kwargs '{"path": "/tmp/chat-names.json"}'                       # look only
      ... --kwargs '{"path": "/tmp/chat-names.json", "apply": 1}'           # write

* `close_notices_rooms()`: the per-person Notices rooms made before 29 November 2026, when notices moved to the
  Inbox (C8: removed on the test site in the launch round, P144). Everyone is taken out, the room's address is
  removed and the bot leaves, so the room is gone from every room list. Its messages stay on the chat server.

      bench --site <site> execute erpnext_drive_integrations.chat_rooms.names.close_notices_rooms
      bench --site <site> execute erpnext_drive_integrations.chat_rooms.names.close_notices_rooms --kwargs '{"apply": 1}'

Both answer counts only, never a name or an address.
"""
import json

import frappe

from erpnext_drive_integrations.chat_rooms import rules
from erpnext_drive_integrations.chat_rooms.matrix import ChatError
from erpnext_drive_integrations.chat_rooms.sync import CHAT_NAME_FIELD, bot

CLOSED_REASON = 'Notices are in the Inbox now'


def read_names(path):
    with open(path, encoding='utf-8') as handle:
        names = json.load(handle)
    if not isinstance(names, dict):
        frappe.throw('The chat names file must map mail addresses to chat names.')
    return {str(mail).strip().lower(): str(name).strip() for mail, name in names.items()}


def plan_names(names, users):
    """names: {mail: chat name}; users: [{'name', 'email', 'chat_name'}]. Returns ({user: chat name to set}, counts).
    Pure, so the rule is tested without a site."""
    by_mail = {}
    for user in users:
        for mail in {str(user.get('email') or '').lower(), str(user.get('name') or '').lower()} - {''}:
            by_mail.setdefault(mail, user)
    used = {str(u['chat_name']).lower(): u['name'] for u in users if u.get('chat_name')}
    plan, counts = {}, {'names': len(names), 'set': 0, 'unchanged': 0, 'conflict': 0, 'no_user': 0, 'invalid': 0}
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
        if used.get(name.lower(), user['name']) != user['name'] or name.lower() in {n.lower() for n in plan.values()}:
            counts['conflict'] += 1  # someone else's already
            continue
        plan[user['name']] = name
        counts['set'] += 1
    return plan, counts


def apply_chat_names(path, apply=0):
    frappe.only_for('System Manager')
    users = [{'name': u['name'], 'email': u['email'], 'chat_name': u[CHAT_NAME_FIELD]}
             for u in frappe.get_all('User', fields=['name', 'email', CHAT_NAME_FIELD], limit=0)]
    plan, counts = plan_names(read_names(path), users)
    if int(apply or 0):
        for user, name in plan.items():
            frappe.db.set_value('User', user, CHAT_NAME_FIELD, name)
        frappe.db.commit()
        if plan and bot():
            frappe.enqueue('erpnext_drive_integrations.chat_rooms.sync.sync_all', queue='long',
                           enqueue_after_commit=True)
    counts['applied'] = bool(int(apply or 0))
    return counts


def close_notices_rooms(apply=0):
    frappe.only_for('System Manager')
    chat = bot()
    if not chat:
        return {'chat': 'not set up'}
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
            members = [m for m in chat.members(room) if m != chat.user_id]
            counts['members'] += len(members)
            if not int(apply or 0):
                continue
            for member in members:
                chat.remove(room, member, CLOSED_REASON)
            chat.delete_alias(alias)
            chat.leave(room)
            counts['closed'] += 1
        except ChatError as error:
            counts['failed'] += 1
            frappe.log_error(title='Chat Notices room not closed', message=str(error))
    counts['applied'] = bool(int(apply or 0))
    return counts
