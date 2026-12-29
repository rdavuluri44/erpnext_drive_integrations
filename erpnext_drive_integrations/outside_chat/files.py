"""Files to an outsider through the company's Telegram bot, always as a recorded link and never the file itself (P178; owner,
29 December 2026: "files through the bot as a link of ours, with a record", for a person without mail).

1. A member of the outside room attaches a file in the outsider's thread. The chat keeps it in Drive and posts a message with
   its mark. `rooms.pull` finds the message; `send` checks the file, the member and the outsider, and makes one link for
   that person (`file_links/telegram_links.py`).
2. The bot's message holds no address: the file's name (not a sensitive one), the last day and the button "Open the file".
3. A press (`press`) counts only from the person it was sent to, on that very message. The bot answers with an address that
   works for some minutes; the browser that downloads in that time keeps it. A code, for a sensitive file, comes the same way.
4. The member deletes their message in the room, at any time, and the file opens no more (`withdrawn`).

The log says that an address or a code was sent, never which: both are put into the text only while it is sent (`filled`).
"""
import frappe

from erpnext_drive_integrations.outside_chat import rules, service

HOUR, DAY = 3600, 86400
DOWNLOADED_JOB = 'erpnext_drive_integrations.outside_chat.files.tell_downloaded'


def ready():
    if not service.feature_on() or (frappe.conf.get('cloud_features') or {}).get('file_links') is not True:
        return False
    from erpnext_drive_integrations.file_links import telegram_links
    return telegram_links.ready() and bool(frappe.db.has_column(rules.MESSAGE, 'file_link'))


def still_known(contact):
    """The same at every opening of the page, only looked up: nothing is written."""
    row = ready() and frappe.db.get_value(rules.CONTACT, contact, ['name', 'state', 'number'], as_dict=True)
    return bool(row and row.get('state') == rules.VERIFIED and service.match_number(row.get('number'), row['name'])[0] == rules.MATCHED)


def for_link(what, *given):
    """What the link page asks of the bot (hook `file_link_outsiders`; `file_links/telegram_links.bot`)."""
    return {'known': still_known, 'code': code_message, 'withdrawn': withdrawn, 'downloaded': downloaded}[what](*given)


def _limits():
    from erpnext_drive_integrations.file_links import service as links
    return links.settings()


def _known(contact):
    """The person proved their number, and it is that of exactly one supplier or customer: asked anew each time."""
    if contact.state != rules.VERIFIED:
        return False
    service._rematch(contact)
    return contact.match_state == rules.MATCHED


def _sent(link, **more):
    """The bot's message that carries this file."""
    return link and frappe.db.get_value(rules.MESSAGE, dict({'file_link': link, 'kind': rules.KIND_FILE, 'version': 1}, **more),
                                        ['name', 'outsider', 'room', 'thread', 'text'], as_dict=True)


# ---------- a member sends a file ----------

def send(room, thread, found, user):
    """A file a member attached in an outsider's thread. Refused with an `OutsideChatError` whose sentence is for the room."""
    def no(code):
        raise rules.OutsideChatError(rules.FILE_REFUSED[code], code)

    if not ready():
        no('file_not_sent')
    from erpnext_drive_integrations.file_links import inside_rules, telegram_links, times
    from erpnext_drive_integrations.file_links import rules as link_rules
    from erpnext_drive_integrations.phone_app import signup
    limits = _limits()
    if not limits['telegram_files_for_everybody'] and not link_rules.may_make(frappe.get_roles(user), link_rules.lines(limits['maker_roles'])):
        no('file_role')
    contact = frappe.get_doc(rules.CONTACT, thread['outsider'], for_update=True)
    if not _known(contact):
        no('file_person_unsure')
    file = telegram_links.chat_file(found['file_link'], room['matrix_room_id'], user)
    if not file:
        no('file_attach_again')
    if not signup.count('file-link-make', user, DAY, limits['links_per_person_day']):
        no('file_limit')
    word = rules.sensitive_word(file['file_name'], rules.sensitive_words(service.settings()['sensitive_words']))
    link = telegram_links.make(file, contact.name, contact.shown_name, user, sensitive=bool(word))
    text = rules.file_text(room['label'], None if link.needs_code else link.file_name, inside_rules.size_text(link.size), times.shown(link))
    return service.send_text(contact, text, room=room['name'], thread=thread['name'], kind=rules.KIND_FILE, written_by=user,
                             markup=rules.file_keyboard(link.name), matrix_event_id=found['event_id'], room_copy=rules.COPY_WAITING,
                             file_link=link.name)


# ---------- the outsider opens it ----------

def press(contact, update, link):
    """A press on "Open the file", inside the request."""
    sent = _sent(link, outsider=contact.name, telegram_message_id=str(update['message_id'])) if ready() else None
    code = _press(link, contact) if sent and _known(contact) else 'file_gone'
    place = {'room': sent['room'], 'thread': sent['thread']} if sent else {}
    service._in(contact, update, rules.KEPT, kind=rules.KIND_CHOICE, text=f'[file button refused: {code}]' if code else rules.FILE_ASKED, **place)
    if not code:
        service.send_text(contact, rules.FILE_LINK.format(minutes=_limits()['telegram_link_minutes']), callback_id=update['callback_id'],
                          file_link=link, **place)
        return
    service.send_text(contact, rules.FILE_PRESS_REFUSED[code], callback_id=update['callback_id'], **place)
    if sent and code == 'file_ended':
        _change(sent, contact, sent['text'])


def _press(link, contact):
    from erpnext_drive_integrations.file_links import telegram_links
    from erpnext_drive_integrations.phone_app import signup
    if not signup.count('outside-file-open', link, HOUR, _limits()['telegram_opens_per_hour']):
        return 'rate_limited'
    return rules.FILE_PRESS_CODES.get(telegram_links.press(link, contact.name), 'file_gone')


def _change(sent, contact, text, user=None, event_id=None, room_copy=None):
    """The bot's message without its button."""
    last = service.last_version(sent['name'])
    return service.send_text(contact, text, room=sent['room'], thread=sent['thread'], kind=rules.KIND_FILE, written_by=user,
                             markup=rules.NO_BUTTONS, matrix_event_id=event_id, version=int(last.get('version') or 1) + 1,
                             replaces=last['name'], room_copy=room_copy)


def filled(doc):
    """What Telegram is sent for a row of the log: its text, with the address or the code where the log has a mark."""
    if not doc.get('file_link') or doc.kind != rules.KIND_BOT:
        return doc.text
    from erpnext_drive_integrations.file_links import telegram_links
    if rules.CODE_MARK in doc.text:
        return doc.text.replace(rules.CODE_MARK, telegram_links.code(doc.file_link, doc.name))
    return doc.text.replace(rules.LINK_MARK, telegram_links.address(doc.file_link))


def code_message(link, contact):
    """The bot's message with a code for a sensitive file; answers its id, or None when it cannot be sent."""
    sent = _sent(link, outsider=contact) if ready() else None
    person = sent and frappe.get_doc(rules.CONTACT, contact)
    if not person or person.state != rules.VERIFIED:
        return None
    row = service.send_text(person, rules.FILE_CODE.format(minutes=_limits()['code_minutes']), room=sent['room'], thread=sent['thread'],
                            file_link=link)
    service._queue(contact)
    return row.name


def downloaded(link):
    """The first download, inside the request of the link page: the room hears of it from a job."""
    if ready():
        frappe.enqueue(DOWNLOADED_JOB, queue='short', enqueue_after_commit=True, link=link)


def tell_downloaded(link):
    from erpnext_drive_integrations.outside_chat import rooms
    sent = _sent(link)
    if sent:
        rooms.notice(sent['room'], rules.FILE_DOWNLOADED, 'oc-fd-' + sent['name'], sent['thread'])


# ---------- taken back; what the room is told ----------

def withdrawn(link, user, event_id=None):
    """The file opens no more: the bot's message says so. One that has not left yet does not leave."""
    from erpnext_drive_integrations.file_links import telegram_links
    telegram_links.close(link, user)
    sent = _sent(link)
    doc = sent and frappe.get_doc(rules.MESSAGE, sent['name'], for_update=True)
    if not doc or doc.delivery not in (rules.WAITING, rules.DELIVERED):
        return
    if doc.delivery == rules.WAITING:
        doc.delivery, doc.failure = rules.FAILED, rules.FILE_WITHDRAWN
        service._save(doc)
    else:
        label = service._room(doc.room)['label']
        _change(sent, frappe.get_doc(rules.CONTACT, doc.outsider), rules.FILE_GONE_SHOWN.format(label=label), user, event_id, rules.COPY_WAITING)
    service._queue(doc.outsider)


def undelivered(doc):
    """The bot's message did not arrive: nobody has the file, so its link closes."""
    from erpnext_drive_integrations.file_links import telegram_links
    telegram_links.close(doc.file_link)


def told(doc):
    """What the members read in the thread about a file: sent, not sent, taken back."""
    delivered = doc.delivery == rules.DELIVERED
    if int(doc.version or 1) > 1:
        return rules.FILE_TAKEN_BACK if delivered else rules.FILE_BACK_STANDS
    if doc.failure == rules.FILE_WITHDRAWN and not delivered:
        return rules.FILE_TAKEN_BACK
    if not delivered:
        return rules.NOT_DELIVERED.format(reason=rules.REASONS.get(doc.failure, 'Telegram refused it'))
    from erpnext_drive_integrations.file_links import times
    row = frappe.db.get_value('File Link', doc.file_link, ['expires_at', 'ends_utc'], as_dict=True)
    return rules.FILE_SENT.format(day=rules.day_text(times.shown(row)))
