"""Outside communication through the company's Telegram bot (P178; owner, 3 December 2026): the rules, without
Frappe and without a network. `service.py`, `rooms.py` and `telegram.py` apply them on a site.

* **Who is writing.** An outsider is unknown until they share their own phone number with the bot's button
  (Telegram's contact share). It counts only when the shared contact's user id is the sender's own id: a forwarded
  or typed contact of someone else is refused and not kept.
* **Who they are to us.** The number is compared with the numbers of suppliers and customers in the business
  system. One party is a match; no party, two parties of the same kind, or a number another Telegram account
  already verified, is a doubt.
* **Where a message lands** (`landing`): a reply to one of our messages goes to the department that sent it; a
  doubt goes to the front desk; a match goes to the one department the admin allows for that kind of contact, or
  gets a menu of only the allowed ones. Nothing is ever guessed from a name or from the text.
* **The outside rooms.** One room per department that deals with outsiders and one front desk room. The members
  are the admin's list and nobody else; project staff are never members.
* **Settings** (`SETTINGS`, `TEXT_SETTINGS`): every number has a default and a range, the working days and the
  sensitive words a default and a checked form; all checked when they are saved.

The second part (5 December 2026), also here as rules without Frappe:
* **Consent by button** (`consent_wording`, `consent_keyboard`, `consent_press`, `press_problem`): a question
  about one record with two to four fixed answers. One answer only, by the verified account it was sent to, on
  the message it was sent in, before its time ends. A record of consent, not a signature.
* **Moving a thread** (`room_command`, `find_room`, `move_problem`): a member of the room types
  `!move <department>` in the thread. Nothing that starts with `!` is ever sent to an outsider.
* **A message from the business system** (`sensitive_word`, `web_link`, `room_copy_text`): a text with a word
  of the admin's sensitive list is not sent; only a link is.
* **Waiting at the front desk** (`working_minutes`): minutes counted inside the working hours of working days.
* **A member's edit or deletion** (`change_problem`): by the writer only, inside the window.
"""
import json
import re
from urllib.parse import unquote
from datetime import timedelta

SETTINGS_DOCTYPE = 'Outside Chat Settings'
ROOM = 'Outside Chat Room'
MEMBER = 'Outside Chat Member'
ROUTE = 'Outside Chat Route'
CONTACT = 'Outside Chat Contact'
THREAD = 'Outside Chat Thread'
MESSAGE = 'Outside Chat Message'
CONSENT = 'Outside Chat Consent'

# The kinds of contact the admin routes: the business system's own party records.
SUPPLIER, CUSTOMER = 'Supplier', 'Customer'
CONTACT_TYPES = (SUPPLIER, CUSTOMER)

# An outsider's state, and what the comparison with the business system found.
UNKNOWN, VERIFIED = 'Unknown', 'Number verified'
MATCHED, NO_MATCH, DUPLICATE, OTHER_ACCOUNT = 'Matched', 'No match', 'Duplicate match', 'Number used by another account'

# A message in the log.
IN, OUT = 'In', 'Out'
KIND_MESSAGE, KIND_SHARE, KIND_CHOICE, KIND_BOT = 'Message', 'Contact share', 'Menu choice', 'Bot'
# Kept for the second part (alerts from the business system's workflows, consent by button, moving a thread).
KIND_ALERT, KIND_CONSENT_ASKED, KIND_CONSENT_ANSWER, KIND_MOVED = ('Alert', 'Consent request', 'Consent answer',
                                                                  'Thread moved')
# A member's deletion inside the window: a row of its own, so the message it removed stays in the log.
KIND_DELETED = 'Deleted for the outsider'
KIND_FILE = 'File'       # a file for the outsider: a message with a button, never the file (`files.py`)
KINDS = (KIND_MESSAGE, KIND_SHARE, KIND_CHOICE, KIND_BOT, KIND_ALERT, KIND_CONSENT_ASKED, KIND_CONSENT_ANSWER,
         KIND_MOVED, KIND_DELETED, KIND_FILE)
# What happened to it after it was saved: WAITING (to be passed on), DELIVERED, HELD (the outsider is choosing a
# department), KEPT (saved only: nothing to pass on), FAILED.
WAITING, DELIVERED, HELD, KEPT, FAILED = 'Waiting', 'Delivered', 'Waiting for a choice', 'Kept only', 'Not delivered'
DELIVERIES = (WAITING, DELIVERED, HELD, KEPT, FAILED)
# What the service may still write on a saved message; everything else is fixed for good.
MESSAGE_SERVICE_FIELDS = ('delivery', 'tries', 'failure', 'delivered_at', 'room_copy', 'fallback')
# What a saved message says: fixed from the moment it is saved, for the service too.
MESSAGE_FIXED_FIELDS = ('direction', 'kind', 'outsider', 'text', 'at', 'written_by', 'triggered_by',
                        'telegram_chat_id', 'telegram_update_id', 'telegram_date', 'reply_to', 'version', 'replaces',
                        'edited_at', 'reference_doctype', 'reference_name', 'markup', 'callback_id', 'mail_to', 'file_link')
# Written once (from empty), never changed afterwards.
MESSAGE_ONCE_FIELDS = ('room', 'thread', 'matrix_event_id', 'telegram_message_id')

# Where a message lands.
LAND_REPLY, LAND_ONE, LAND_CHOSEN, LAND_MENU, LAND_FRONT, LAND_NOWHERE = ('reply', 'one', 'chosen', 'menu',
                                                                         'front_desk', 'nowhere')
LAND_ASSIGNED = 'assigned'   # a member moved this person's thread there

# A thread, and a consent.
OPEN, MOVED = 'Open', 'Moved'
ASKED, ANSWERED, EXPIRED, UNDELIVERED = 'Asked', 'Answered', 'Expired', 'Not delivered'
CONSENT_STATES = (ASKED, ANSWERED, EXPIRED, UNDELIVERED)
# What a saved consent says is fixed; these are written once, when it is answered or ends.
CONSENT_FIXED_FIELDS = ('outsider', 'room', 'thread', 'reference_doctype', 'reference_name', 'wording', 'options',
                        'asked_at', 'asked_by', 'expires_at')
CONSENT_ONCE_FIELDS = ('request_message', 'answer', 'answered_at', 'answered_account', 'answered_number',
                       'answer_message', 'closed_at')
# Whether the department's room was told about a message the business system sent by itself.
COPY_WAITING, COPY_POSTED, COPY_GIVEN_UP = 'Waiting', 'Posted', 'Not posted'
COPY_GIVE_UP_HOURS = 24
# What happened to the mail that stands in for a message Telegram did not deliver.
MAIL_SENT, MAIL_NONE, MAIL_FAILED = 'Mail sent', 'No mail address', 'Mail failed'
# Why a message of the business system did not go by Telegram at all.
NOT_STARTED, SEVERAL_ACCOUNTS = 'not_started', 'several_accounts'

# Why a listed member is taken out of a room by the service.
LEFT, PROJECT_STAFF, DEPARTMENT_CHANGED = 'Left or disabled', 'Project staff', 'Department changed'

TEXT_MAX = 4096           # Telegram's own limit for one message
BODY_MAX = 256 * 1024     # an update larger than this is refused unread (a text update is a few KB)
LABEL_MAX = 60
CHOICE = 'room:'          # the data a menu button carries: this word and the room's record name
ALIAS = 'outside-'        # the chat address of an outside room: this word and the room's record name
ROOM_TYPES = ('m.room.message', 'm.room.redaction')   # what is read from an outside room: messages and removals


class OutsideChatError(ValueError):
    """A refusal with the code the caller can tell apart."""

    def __init__(self, message, code):
        super().__init__(message)
        self.code = code


# ---------- settings: one place for every default and range ----------

SETTINGS = (
    {'key': 'webhook_calls_per_minute', 'label': 'Calls the bot\'s address accepts in a minute',
     'default': 600, 'low': 60, 'high': 6000},
    {'key': 'inbound_per_sender_minute', 'label': 'Messages one outsider may send in a minute',
     'default': 20, 'low': 5, 'high': 120},
    {'key': 'text_max_chars', 'label': 'Longest message sent to an outsider (characters)',
     'default': 3500, 'low': 200, 'high': 4000},
    {'key': 'menu_choice_hours', 'label': 'Hours a department chosen from the menu stays chosen',
     'default': 12, 'low': 1, 'high': 168},
    {'key': 'delivery_tries', 'label': 'Tries to pass a message on before it is reported as not delivered',
     'default': 5, 'low': 1, 'high': 20},
    {'key': 'refused_calls_before_alert', 'label': 'Calls with a wrong secret in ten minutes before the admin is told',
     'default': 5, 'low': 1, 'high': 100},
    {'key': 'default_country_code', 'label': 'Country code of numbers written without one',
     'default': 91, 'low': 1, 'high': 999},
    {'key': 'pull_events_per_run', 'label': 'Room messages read in one run, per room',
     'default': 200, 'low': 50, 'high': 1000},
    # ---- the second part ----
    {'key': 'consent_expiry_hours', 'label': 'Hours a consent request can be answered',
     'default': 72, 'low': 1, 'high': 720},
    {'key': 'front_desk_wait_minutes', 'label': 'Working minutes a message may wait at the front desk',
     'default': 30, 'low': 5, 'high': 480},
    {'key': 'working_start_hour', 'label': 'Working hours start (hour of the day)',
     'default': 9, 'low': 0, 'high': 23},
    {'key': 'working_end_hour', 'label': 'Working hours end (hour of the day)',
     'default': 18, 'low': 1, 'high': 24},
    {'key': 'member_edit_minutes', 'label': 'Minutes a member may edit or delete a message sent to an outsider',
     'default': 15, 'low': 1, 'high': 120},
    {'key': 'move_messages_max', 'label': 'Most messages that may go along when a thread is moved',
     'default': 10, 'low': 0, 'high': 50},
    {'key': 'member_sends_per_hour', 'label': 'Messages one member may send from records in an hour',
     'default': 30, 'low': 1, 'high': 600},
    {'key': 'review_day_of_month', 'label': 'Day of the month the admin is reminded to review the member lists',
     'default': 1, 'low': 1, 'high': 28},
)
SETTING = {s['key']: s for s in SETTINGS}

DAYS = ('Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun')
SENSITIVE_DEFAULT = ('salary', 'payslip', 'pay slip', 'bank account', 'account number', 'ifsc', 'aadhaar',
                     'pan number', 'pan card', 'passport', 'password', 'otp')
WORD_MIN, WORD_MAX, WORDS_MAX = 2, 40, 200
# The settings that are not numbers: a default and a checked form each.
TEXT_SETTINGS = (
    {'key': 'working_days', 'label': 'Working days', 'default': 'Mon,Tue,Wed,Thu,Fri,Sat'},
    {'key': 'sensitive_words', 'label': 'Words that are never sent in a bot message (only a link is)',
     'default': ', '.join(SENSITIVE_DEFAULT)},
)
TEXT_SETTING = {s['key']: s for s in TEXT_SETTINGS}


def checked_setting(key, value):
    """A whole number within the setting's range; empty means the default. Anything else is refused."""
    spec = SETTING[key]
    if value is None or (isinstance(value, str) and not value.strip()):
        return spec['default']
    wrong = ValueError(f"{spec['label']}: a whole number from {spec['low']} to {spec['high']}.")
    if isinstance(value, bool) or (isinstance(value, float) and not value.is_integer()):
        raise wrong
    if isinstance(value, (int, float)):
        number = int(value)
    elif isinstance(value, str) and re.fullmatch(r'\d{1,6}', value.strip()):
        number = int(value.strip())
    else:
        raise wrong
    if not spec['low'] <= number <= spec['high']:
        raise wrong
    return number


def checked_days(value):
    """The working days as `Mon,Tue,...` in the week's order; empty means the default. At least one day, each
    one of Mon Tue Wed Thu Fri Sat Sun."""
    spec = TEXT_SETTING['working_days']
    if value is None or not str(value).strip():
        return spec['default']
    names = [part.strip().title()[:3] for part in re.split(r'[,;\s]+', str(value)) if part.strip()]
    if not names or any(name not in DAYS for name in names):
        raise ValueError(f"{spec['label']}: one or more of {', '.join(DAYS)}, separated by commas.")
    return ','.join(day for day in DAYS if day in names)


def checked_words(value):
    """The sensitive words as `word, word`; empty means the default list, so the list can never be emptied.
    1 to 200 words or short phrases of 2 to 40 characters, separated by commas or new lines."""
    spec = TEXT_SETTING['sensitive_words']
    if value is None or not str(value).strip():
        return spec['default']
    words = []
    for part in re.split(r'[,;\n]+', clean_text(value, 20000)):
        word = re.sub(r'\s+', ' ', part).strip().lower()
        if word and word not in words:
            words.append(word)
    if not words or len(words) > WORDS_MAX or any(not WORD_MIN <= len(word) <= WORD_MAX for word in words):
        raise ValueError(f"{spec['label']}: 1 to {WORDS_MAX} words or short phrases of {WORD_MIN} to {WORD_MAX} "
                         'characters, separated by commas.')
    return ', '.join(words)


TEXT_CHECKS = {'working_days': checked_days, 'sensitive_words': checked_words}


def settings_from(values):
    """Every setting from a stored record (a dict or None); a stored value out of range falls back to the default.
    Working hours that do not end after they start fall back to the default hours; but a start that was never stored
    gives way to a saved end, and counts from midnight."""
    out = {}
    for key, spec in SETTING.items():
        try:
            out[key] = checked_setting(key, (values or {}).get(key))
        except ValueError:
            out[key] = spec['default']
    for key, spec in TEXT_SETTING.items():
        try:
            out[key] = TEXT_CHECKS[key]((values or {}).get(key))
        except ValueError:
            out[key] = spec['default']
    if out['working_end_hour'] <= out['working_start_hour'] and (values or {}).get('working_start_hour') in (None, ''):
        out['working_start_hour'] = SETTING['working_start_hour']['low']
    if out['working_end_hour'] <= out['working_start_hour']:
        out['working_start_hour'] = SETTING['working_start_hour']['default']
        out['working_end_hour'] = SETTING['working_end_hour']['default']
    return out


def working_days(value):
    """The checked working days as the numbers Python gives the days of the week (Monday is 0)."""
    return {DAYS.index(name) for name in str(value or '').split(',') if name in DAYS}


def sensitive_words(value):
    return [word.strip() for word in str(value or '').split(',') if word.strip()]


# ---------- the bot's words (the wording is agreed in the second part; one place until then) ----------

ASK_NUMBER = ('Welcome. To write to us, first share your own phone number with the button below. '
              'Then send your message.')
SHARE_BUTTON = 'Share my phone number'
SHARE_REFUSED = 'That is not your own number. Please use the button below to share the number of this Telegram account.'
SHARE_AGAIN = 'Your number is already verified. You can write your message.'
NUMBER_ON_RECORD = ('Another number is already verified for this account. Our front desk will check with you '
                    'before it is changed.')
CONNECTED = 'You are writing to {label}. Send your message here.'
FRONT_DESK = 'Thank you. {label} will answer you here.'
MENU = 'Which department do you want to write to?'
CHOICE_REFUSED = 'That choice is not available. Please choose again.'
UNAVAILABLE = 'We cannot take messages here at the moment. Please write to us by mail.'
TEXT_ONLY = '[{what}: only text is passed on for now]'
# Said to an outsider whose file is not taken (none is, for now), so nobody believes that we have it.
FILES = ('photo', 'document', 'voice', 'video', 'audio', 'video_note', 'animation')
FILE_NOT_TAKEN = 'We could not take your file. Please write to us how we can get it.'
FILE_TOLD_SECONDS = 60    # several files sent together are told once
TOO_MANY = 'Too many messages in a short time. Please wait a minute and send again.'
SHARE_KEPT = '[own number shared: {number}]'
SHARE_NOT_KEPT = '[a contact that is not the sender\'s own: not kept]'
CHOSE = '[chose: {label}]'
EDITED = 'Edited: {text}'
# Said in the outside room by the bot, to the members.
NOT_IN_THREAD = ('Not sent to anyone: write inside an outsider\'s thread. Internal discussion belongs in the '
                 'internal room.')
# A file attached in the chat goes to Drive and its message carries our own address for it (`file_links/inside_rules.message`): a
# text to the chat server, so it is told apart here. The outsider gets neither the message nor the address, but a link of
# their own (`files.py`).
FILE_NOT_SENT = 'This file was not sent to the outsider. Files cannot be sent from here yet.'
FILE_AGAIN = 'Not sent. Attach the file again from Chat on your computer or in our app.'
FILE_REFUSED = {
    'file_not_sent': FILE_NOT_SENT,
    'file_attach_again': FILE_AGAIN,
    'file_person_unsure': ("Not sent. We don't know for sure who this person is. Ask your administrator to add the number to the "
                           'supplier or customer.'),
    'file_role': "Not sent. Your role can't send files to outsiders. Ask your administrator.",
    'file_limit': 'Not sent. You have sent too many files today.',
}
FILE_SENT = 'Sent. They can open it until {day}. To take it back, delete your message.'
FILE_DOWNLOADED = 'Downloaded.'
FILE_TAKEN_BACK = 'Taken back. Nobody can open it any more. A copy already downloaded stays with them.'
FILE_BACK_STANDS = 'Taken back. The message still stands in Telegram, but the file no longer opens.'
FILE_WITHDRAWN = 'file_withdrawn'      # why a file's message never left: the member took it back first
# The outsider's side of a file.
FILE_FOR_YOU = '{label}: {file}. You can open it until {day}.'
FILE_UNNAMED = '{label}: We have a file for you. You can open it until {day}.'
FILE_BUTTON = 'Open the file'
FILE_GONE_SHOWN = '{label}: This file is no longer available.'
# The log keeps these two as they stand here; the address and the code are put in only while the message is sent.
LINK_MARK, CODE_MARK = '[link]', '[code]'
FILE_LINK = 'Your link. It works for {minutes} minutes:\n' + LINK_MARK
FILE_CODE = 'Your code is ' + CODE_MARK + '. It works for {minutes} minutes. Give it to nobody.'
FILE_ASKED = '[asked to open the file]'
FILE_PRESS_REFUSED = {
    'file_gone': 'This file is no longer available.',
    'file_ended': 'The time for this file has ended. Write to us if you still need it.',
    'file_used_up': 'This file was downloaded as often as allowed. Write to us if you still need it.',
    'rate_limited': 'Pressed too often. Try again later.',
}
# The link service's word for why a link opens nothing, as the button's.
FILE_PRESS_CODES = {None: None, 'link_ended': 'file_ended', 'download_limit': 'file_used_up', 'link_revoked': 'file_gone',
                    'link_locked': 'file_gone', 'link_not_found': 'file_gone'}
FILE_KEY = 'com.unformat.file_link'
OUR_FILE = re.compile(r'file_links\.(?:api|public)\.|/received[-_]file\b|/file[-_]link\b', re.IGNORECASE)
ONLY_TEXT_EDIT = 'Your edit was not sent: only text can be sent to an outsider. The outsider keeps the first version.'
# A member's edit or deletion that changes nothing for the outsider, by its refusal code.
CHANGE_REFUSED = {
    'edit_nothing': 'Nothing changed for the outsider: that message was not sent to an outsider.',
    'edit_not_writer': 'Nothing changed for the outsider: only the person who wrote a message can edit or delete it.',
    'edit_already_deleted': 'Nothing changed: that message was already deleted for the outsider.',
    'edit_window_passed': ('Nothing changed for the outsider: more than {minutes} minutes have passed since the '
                           'message was sent. Send a correction instead.'),
}
DELETED_DONE = 'Deleted for the outsider. The company\'s record keeps the message and who deleted it.'
DELETE_FAILED = 'Not deleted on Telegram ({reason}). The outsider still has the message. Send a correction instead.'
EDIT_FAILED = 'The edit did not reach Telegram ({reason}). The outsider keeps the earlier version. Send a correction.'
DELETED_TEXT = '[deleted for the outsider]'
# Moving a thread (typed by a member in the thread; never sent to the outsider).
MOVE_HELP = 'To move this thread, type: !move <department>  (add +3 to take the outsider\'s last 3 messages along).'
COMMAND_UNKNOWN = 'Not sent to anyone: a line that starts with "!" is a command to the bot, and this one is not known. ' + MOVE_HELP
MOVED_TOLD = 'Your conversation with {old} has been passed on to {new}. {new} will answer you here.'
MOVED_AWAY = ('Moved to {new} by {who}. This thread is closed here: what is typed in it is no longer sent to the '
              'outsider.')
MOVED_ALONG = '[Passed on from {old}] {text}'
THREAD_CLOSED = 'Not sent: this thread was moved to another department and is closed here.'
MOVE_REFUSED = {
    'move_not_member': 'Not moved: only a member of the room where the thread is can move it.',
    'move_thread_closed': 'Not moved: this thread was already moved away and is closed here.',
    'move_unknown_room': 'Not moved: there is no outside room with that name. The rooms are: {rooms}.',
    'move_same_room': 'Not moved: the thread is already in that room.',
    'move_not_allowed': ('Not moved: this kind of contact may not reach that department (the admin\'s list, Outside '
                         'Chat Route). The rooms this contact may reach are: {rooms}.'),
    'move_count_invalid': 'Not moved: at most {limit} messages can go along.',
}
# Consent by button.
YES_NO = ('Yes', 'No')
CONSENT_NOTE = 'Your answer with the buttons below is kept as a record of your consent. It is not a signature.'
CONSENT_SHOWN = 'Your answer: {answer}. Kept as a record of your consent; it is not a signature.'
CONSENT_EXPIRED_SHOWN = 'This request was not answered in time and has ended. No answer is recorded.'
CONSENT_UNDELIVERED = 'not delivered'
CONSENT_ANSWERED = '[Consent answered with the button "{answer}"{about}. A record of consent, not a signature.]'
PRESS_REFUSED = {
    'consent_not_yours': 'That button is not available.',
    'consent_not_verified': ASK_NUMBER,
    'consent_answered': 'Your answer is already recorded. It cannot be changed here; write to us if it was a mistake.',
    'consent_expired': 'This request has ended and can no longer be answered. Write to us if you still want to answer.',
}
# A message the business system sends by itself.
LINK_ONLY = 'We have a message for you. For your safety it is not sent here. Open it on our secure page: {link}'
MAIL_SUBJECT = 'A message from {label}'
MAIL_BOT_LINK = 'To get such messages on Telegram, open our bot, press Start and share your own number: {link}'
MAIL_CONSENT = 'This question can be answered only in our Telegram bot. Tell us when you have started the bot.'
SENSITIVE_REFUSED = ('Not sent: the text holds "{word}", which is on the list of words that are never sent in a '
                     'bot message. Give the link to a secure page instead.')
COPY_ALERT = 'Sent by the bot{by}{about}: "{text}"'
COPY_CONSENT = 'Consent asked by the bot{by}{about}: "{text}"'
COPY_EXPIRED = 'The consent request{about} ended without an answer.'
COPY_MOVED = 'Moved here{by}. The outsider was told: "{text}"'
COPY_OUTCOME = {
    'delivered': 'Delivered on Telegram.',
    MAIL_SENT: 'Not delivered on Telegram ({reason}). Sent by mail instead.',
    MAIL_NONE: 'Not delivered on Telegram ({reason}), and the record has no mail address: reach the person another way.',
    MAIL_FAILED: 'Not delivered on Telegram ({reason}), and the mail could not be sent: reach the person another way.',
    None: 'Not delivered on Telegram ({reason}).',
}
ONLY_TEXT_OUT = 'Not sent: only text can be sent to an outsider for now.'
TOO_LONG = 'Not sent: the message is longer than {limit} characters. Send it in parts.'
NOT_A_MEMBER = 'Not sent: the writer is not on this room\'s member list. The admin has been told.'
NOT_DELIVERED = 'Not delivered on Telegram ({reason}). The outsider has not received this message.'
REASONS = {'telegram_blocked': 'the person has blocked or not started the bot',
           'telegram_unreachable': 'Telegram could not be reached',
           'not_test_recipient': 'this test site sends only to enrolled test recipients',
           'not_configured': 'the bot is not set up',
           NOT_STARTED: 'the person has not verified a number with the bot',
           SEVERAL_ACCOUNTS: 'several Telegram accounts are verified for this record'}
ROOM_TOPIC = ('OUTSIDE ROOM. Everything typed in a thread here is sent to the outsider, under the department\'s '
              'name. Discuss internally in the internal room. Messages are kept by the company.')
ROOM_NAME = '{label} (outside)'

_CONTROL = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]')


def clean_text(value, limit=TEXT_MAX):
    """Text as it is kept: control characters removed (new lines stay), cut at the limit."""
    return _CONTROL.sub('', str(value or '')).replace('\r\n', '\n').replace('\r', '\n')[:limit]


def label(value):
    """A department's name as the outsider sees it: one line, 1 to 60 characters."""
    text = re.sub(r'\s+', ' ', clean_text(value)).strip()
    if not text or len(text) > LABEL_MAX:
        raise OutsideChatError(f'The name the outsider sees is 1 to {LABEL_MAX} characters.', 'room_label_needed')
    return text


def names_our_file(text):
    """Whether a text holds an address of ours for a file (also written with %-signs): one that only our signed-in people open,
    or a link somebody made by hand, which would open for whoever gets it instead of for this person only."""
    text = str(text or '')
    for _ in range(3):
        if OUR_FILE.search(text):
            return True
        text = unquote(text)
    return bool(OUR_FILE.search(text))


def outgoing(room_label, text, limit):
    """A member's message as the outsider gets it: the department's name, then the text. No person's name is added."""
    body = clean_text(text).strip()
    if not body:
        raise OutsideChatError('An empty message is not sent.', 'text_empty')
    if names_our_file(body):
        raise OutsideChatError(FILE_AGAIN, 'file_attach_again')
    if len(body) > limit:
        raise OutsideChatError(TOO_LONG.format(limit=limit), 'text_too_long')
    return f'{room_label}: {body}'


# ---------- numbers ----------

def digits(value):
    return re.sub(r'\D', '', str(value or ''))


def full_number(value, country_code):
    """A phone number as its full international digits, or None when it is not one. A number written without a
    country code (ten digits or fewer, or with a leading 0) gets the site's default country code; `00` and `+` in
    front are dropped. Compared whole, never by its ending, so a number of another country does not match."""
    text = digits(value)
    code = str(country_code)
    if text.startswith('00'):
        text = text[2:]
    elif text.startswith('0'):
        text = code + text.lstrip('0')
    elif len(text) <= 10:
        text = code + text
    return text if 8 <= len(text) <= 15 else None


def shown_number(value):
    text = digits(value)
    return '+' + text if text else ''


def match_state(parties, other_account=False):
    """What the comparison found. `parties` is a list of (kind, record name) with the outsider's number.
    One party, or one supplier and one customer, is a match; two of the same kind is a duplicate; a number that
    another Telegram account verified before is a doubt whatever else was found."""
    found = sorted(set((kind, name) for kind, name in parties if kind in CONTACT_TYPES and name))
    if other_account:
        return OTHER_ACCOUNT, found
    if not found:
        return NO_MATCH, found
    kinds = [kind for kind, _ in found]
    if len(kinds) != len(set(kinds)):
        return DUPLICATE, found
    return MATCHED, found


def parties_text(parties):
    return json.dumps([list(p) for p in parties], separators=(',', ':'))


def parties_from(text):
    try:
        value = json.loads(text or '[]')
    except ValueError:
        return []
    return [(str(p[0]), str(p[1])) for p in value if isinstance(p, (list, tuple)) and len(p) == 2]


# ---------- reading what Telegram sends ----------

def _whole(value):
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def read_update(payload):
    """One update as the service uses it, or None when it is nothing for us: not a private chat, written by a
    bot, or a kind we do not take (channel posts, group messages, polls). Nothing of the payload is kept beyond
    the fields named here."""
    if not isinstance(payload, dict) or _whole(payload.get('update_id')) is None:
        return None
    kind, message, sender, data, callback_id = None, None, None, None, None
    if isinstance(payload.get('message'), dict):
        kind, message = 'message', payload['message']
    elif isinstance(payload.get('edited_message'), dict):
        kind, message = 'edit', payload['edited_message']
    elif isinstance(payload.get('callback_query'), dict):
        query = payload['callback_query']
        kind, message, sender = 'choice', query.get('message'), query.get('from')
        data, callback_id = clean_text(query.get('data'), 64), clean_text(query.get('id'), 64)
    if not kind or not isinstance(message, dict):
        return None
    chat = message.get('chat') if isinstance(message.get('chat'), dict) else {}
    if sender is None:
        sender = message.get('from')
    if not isinstance(sender, dict) or sender.get('is_bot') is True or chat.get('type') != 'private':
        return None
    user_id, chat_id, message_id = _whole(sender.get('id')), _whole(chat.get('id')), _whole(message.get('message_id'))
    if user_id is None or chat_id is None or message_id is None or user_id != chat_id:
        return None
    contact = message.get('contact') if isinstance(message.get('contact'), dict) else None
    text, content = message.get('text'), 'text'
    if kind != 'choice' and contact:
        content, text = 'contact', ''
    elif kind != 'choice' and not isinstance(text, str):
        content = next((name for name in ('photo', 'document', 'voice', 'video', 'audio', 'sticker', 'location',
                                          'video_note', 'animation') if name in message), 'other')
        caption = clean_text(message.get('caption')).strip()
        text = TEXT_ONLY.format(what=content) + (' ' + caption if caption else '')
    reply = message.get('reply_to_message') if isinstance(message.get('reply_to_message'), dict) else {}
    name = ' '.join(clean_text(sender.get(key), 64).strip() for key in ('first_name', 'last_name')
                    if sender.get(key)).strip()
    return {
        'update_id': payload['update_id'], 'kind': kind, 'user_id': user_id, 'chat_id': chat_id,
        'message_id': message_id, 'date': _whole(message.get('edit_date') if kind == 'edit' else message.get('date')),
        'text': clean_text(text) if kind != 'choice' else '', 'content': content,
        'contact': ({'number': contact.get('phone_number'), 'user_id': _whole(contact.get('user_id'))}
                    if contact and kind == 'message' else None),
        'reply_to': _whole(reply.get('message_id')), 'name': name[:120],
        'username': clean_text(sender.get('username'), 64).strip(), 'data': data, 'callback_id': callback_id,
    }


def contact_share(update):
    """None when the message shares no contact; ('own', number) when the shared contact is the sender's own
    (Telegram puts the account's user id on a contact shared with the bot's button); ('other', None) for anyone
    else's, or one without a user id or a usable number."""
    contact = update.get('contact')
    if not contact:
        return None
    # A number shared with the button is the account's full number, with its country code: nothing is added.
    number = digits(contact.get('number'))
    if number.startswith('00'):
        number = number[2:]
    if contact.get('user_id') is None or contact['user_id'] != update['user_id'] or not 8 <= len(number) <= 15:
        return 'other', None
    return 'own', number


def command(text):
    """`start` or `department` when the text is that command (with or without the bot's name), else None."""
    found = re.fullmatch(r'/(start|department)(?:@\w+)?(?:\s.*)?', str(text or '').strip(), re.S)
    return found.group(1) if found else None


def choice(data):
    """The room a menu button names, or None."""
    text = str(data or '')
    return text[len(CHOICE):] if text.startswith(CHOICE) and len(text) > len(CHOICE) else None


def share_keyboard():
    return {'keyboard': [[{'text': SHARE_BUTTON, 'request_contact': True}]], 'resize_keyboard': True,
            'one_time_keyboard': True}


def menu_keyboard(rooms):
    """One button per allowed department, by the name the outsider sees."""
    return {'inline_keyboard': [[{'text': room['label'], 'callback_data': CHOICE + room['name']}] for room in rooms]}


# ---------- where a message lands ----------

def allowed_rooms(kinds, routes, rooms):
    """The departments this contact may reach: the admin's routes for their kinds of contact, enabled rooms only,
    never the front desk. `routes`: [{'contact_type', 'room'}]; `rooms`: [{'name', 'label', 'enabled',
    'front_desk'}]. In the order of the names the outsider sees."""
    wanted = {route['room'] for route in routes if route.get('contact_type') in set(kinds)}
    return sorted((room for room in rooms if room['name'] in wanted and room.get('enabled')
                   and not room.get('front_desk')), key=lambda room: (room['label'].lower(), room['name']))


def front_desk(rooms):
    found = [room for room in rooms if room.get('front_desk') and room.get('enabled')]
    return found[0] if len(found) == 1 else None


def landing(reply_room, state, allowed, chosen, desk, assigned=None):
    """Where one message of a verified outsider goes: (how, room record name or None).

    1. A reply to one of our messages (an alert about a record, a department's answer) goes to the department
       that sent it, when that room is still on and the thread there was not moved away.
    2. A person whose thread a member moved (`assigned`) goes to the room they were moved to: always when the
       business system does not know them as one clean match or has no department for them (the front desk
       assigned one), and otherwise only while that room is one their kind of contact may reach, or the front
       desk.
    3. Anything but a clean match (no match, a duplicate, a number another account verified) goes to the front
       desk.
    4. A match with one allowed department goes there; with several, to the one chosen from the menu while that
       choice lasts, else the menu is shown; with none, to the front desk.
    5. Without a front desk room the message lands nowhere and the admin is told."""
    if reply_room:
        return LAND_REPLY, reply_room
    if assigned and (state != MATCHED or not allowed or assigned in {room['name'] for room in allowed}
                     or (desk and assigned == desk['name'])):
        return LAND_ASSIGNED, assigned
    fallback = (LAND_FRONT, desk['name']) if desk else (LAND_NOWHERE, None)
    if state != MATCHED or not allowed:
        return fallback
    if len(allowed) == 1:
        return LAND_ONE, allowed[0]['name']
    if chosen and chosen in {room['name'] for room in allowed}:
        return LAND_CHOSEN, chosen
    return LAND_MENU, None


def thread_title(name, number, state, parties, username=''):
    """The first line of an outsider's thread in the room: who Telegram says they are, the verified number, and
    what the business system knows. The members see it; the outsider never does."""
    who = name or 'No name on Telegram'
    if username:
        who += f' (@{username})'
    known = {MATCHED: ', '.join(f'{kind} {record}' for kind, record in parties),
             NO_MATCH: 'no supplier or customer has this number',
             DUPLICATE: 'several records have this number: ' + ', '.join(f'{kind} {record}' for kind, record in parties),
             OTHER_ACCOUNT: 'another Telegram account verified this number before: check who is writing'}
    return f'{who} · {shown_number(number)} · {known.get(state, state)}'


# ---------- the outside rooms ----------

def alias(room_name):
    """The room's fixed chat address, from its record name."""
    value = re.sub(r'[^a-z0-9]+', '-', str(room_name or '').lower()).strip('-')
    if not value:
        raise OutsideChatError('A room needs a record name with a letter or digit.', 'room_label_needed')
    return ALIAS + value[:40]


def member_problem(user_ok, project_staff, duplicate):
    """Why this person cannot be put on a room's list, as (sentence, code), or None."""
    if not user_ok:
        return 'Choose an enabled person with a login.', 'member_user_invalid'
    if project_staff:
        return ('Project staff do not communicate with outsiders: this person is on a project site or team.',
                'project_staff')
    if duplicate:
        return 'This person is already on this room\'s list.', 'member_duplicate'
    return None


def wanted_members(rows, people):
    """Who belongs in a room now, from the admin's list: (chat names, [(row name, reason)] to take off the list,
    users without a chat name yet). `rows`: the room's enabled list rows [{'name', 'user',
    'department_when_added'}]; `people`: {user: {'enabled', 'chat_name', 'project_staff', 'department'}}.
    A person who left, joined a project, or changed department is taken off; the admin adds them again if wanted."""
    names, dropped, waiting = set(), [], []
    for row in rows:
        person = people.get(row['user']) or {}
        if not person.get('enabled'):
            dropped.append((row['name'], LEFT))
        elif person.get('project_staff'):
            dropped.append((row['name'], PROJECT_STAFF))
        elif (person.get('department') or '') != (row.get('department_when_added') or ''):
            dropped.append((row['name'], DEPARTMENT_CHANGED))
        elif not person.get('chat_name'):
            waiting.append(row['user'])
        else:
            names.add(person['chat_name'])
    return sorted(names), dropped, sorted(waiting)


def room_event(event, bot_user):
    """One room entry as the service uses it, or None for what is not a person's doing. `how`: 'thread' (a
    message in a thread), 'edit' (`root` is the message it changes, `text` the new text), 'delete' (a removal;
    `root` is the message removed), 'loose' (outside any thread). `file`: the message stands for a file, and `file_link` is the
    name it gives of the link in Drive, if any: what a person's program wrote, to be checked."""
    if not isinstance(event, dict) or event.get('type') not in ROOM_TYPES or event.get('sender') == bot_user:
        return None
    content = event.get('content') if isinstance(event.get('content'), dict) else {}
    if not event.get('event_id') or not event.get('sender'):
        return None
    if event['type'] == 'm.room.redaction':
        # Older rooms name the removed message beside the content, newer ones inside it.
        target = event.get('redacts') or content.get('redacts')
        if not isinstance(target, str) or not target:
            return None
        return {'event_id': str(event['event_id']), 'sender': str(event['sender']), 'how': 'delete', 'root': target,
                'text_message': False, 'file': False, 'file_link': None, 'text': ''}
    if not content:
        return None   # a removed message has no content left
    relation = content.get('m.relates_to') if isinstance(content.get('m.relates_to'), dict) else {}
    how, root, said = 'loose', None, content
    if relation.get('rel_type') == 'm.replace' or 'm.new_content' in content:
        how = 'edit'
        root = relation.get('event_id')
        if isinstance(content.get('m.new_content'), dict):
            said = content['m.new_content']
    elif relation.get('rel_type') == 'm.thread' and relation.get('event_id'):
        how, root = 'thread', relation['event_id']
    mark = said.get(FILE_KEY)
    return {'event_id': str(event['event_id']), 'sender': str(event['sender']), 'how': how, 'root': root,
            'text_message': said.get('msgtype') in ('m.text', 'm.emote', 'm.notice'),
            'file': FILE_KEY in content or FILE_KEY in said or said.get('msgtype') in ('m.file', 'm.image', 'm.video', 'm.audio'),
            'file_link': mark.get('link') if isinstance(mark, dict) else None,
            'text': clean_text(said.get('body'))}


def thread_content(text, root):
    """A message inside a thread, as the chat server takes it."""
    return {'msgtype': 'm.text', 'body': text,
            'm.relates_to': {'rel_type': 'm.thread', 'event_id': root, 'is_falling_back': True,
                             'm.in_reply_to': {'event_id': root}}}


def chat_name_of(user_id, server):
    """The chat name of a person of our own chat server, from their chat address; None for anyone else."""
    found = re.fullmatch(r'@([^:]+):(.+)', str(user_id or ''))
    return found.group(1) if found and found.group(2) == server else None


# ---------- a member's edit or deletion of their own message (second part) ----------

def change_problem(found, own, deleted, minutes, window):
    """Why a member's edit or deletion changes nothing for the outsider, as a refusal code, or None.
    `found`: the message is one a member sent to an outsider; `own`: the person changing it wrote it; `deleted`:
    it was already deleted for the outsider; `minutes`: since the business system accepted the message."""
    if not found:
        return 'edit_nothing'
    if not own:
        return 'edit_not_writer'
    if deleted:
        return 'edit_already_deleted'
    if minutes > window:
        return 'edit_window_passed'
    return None


# ---------- moving a thread (second part) ----------

def room_command(text):
    """What a member's line that starts with `!` asks of the bot, or None for an ordinary message. Such a line is
    never sent to an outsider: an unknown one answers `{'command': None}`.
    `!move <department>` moves the thread; `+N` at the end takes the outsider's last N messages along."""
    line = str(text or '').strip()
    if not line.startswith('!'):
        return None
    found = re.fullmatch(r'!move\s+(.+?)(?:\s+\+\s*(\d{1,3}))?', line, re.I | re.S)
    if not found:
        return {'command': None}
    return {'command': 'move', 'target': re.sub(r'\s+', ' ', found.group(1)).strip(), 'take': int(found.group(2) or 0)}


def find_room(target, rooms):
    """The one enabled outside room a member named, by the name the outsider sees or by its record name, in any
    case; None when no room or more than one fits."""
    wanted = re.sub(r'\s+', ' ', str(target or '')).strip().lower()
    found = [room for room in rooms if room.get('enabled')
             and wanted in (str(room['label']).lower(), str(room['name']).lower())]
    return found[0] if wanted and len(found) == 1 else None


def move_problem(member, state, source, target, kinds, allowed, take, take_max):
    """Why a thread is not moved, as a refusal code, or None. `member`: the mover is on the list of the room where
    the thread is; `state`: the thread's; `target`: the room named (or None); `kinds`: the kinds of contact the
    business system knows this outsider as; `allowed`: the record names of the rooms those kinds may reach.

    A person the business system does not know has no kind: the member who moves them (the front desk assigning
    a department) decides. A known contact goes only where the admin's routes let their kind go. Anyone may be
    sent to the front desk."""
    if not member:
        return 'move_not_member'
    if state != OPEN:
        return 'move_thread_closed'
    if not target:
        return 'move_unknown_room'
    if target['name'] == source:
        return 'move_same_room'
    if kinds and not target.get('front_desk') and target['name'] not in allowed:
        return 'move_not_allowed'
    if not 0 <= take <= take_max:
        return 'move_count_invalid'
    return None


# ---------- consent by button (second part) ----------

CONSENT_DATA = 'consent:'    # the data a consent button carries: this word, the consent's record name, the answer's place
OPTIONS_MIN, OPTIONS_MAX, OPTION_MAX = 2, 4, 30
NO_BUTTONS = {'inline_keyboard': []}


def consent_options(options):
    """The fixed answers of one consent: 2 to 4 different one-line labels of 1 to 30 characters."""
    values = list(options) if isinstance(options, (list, tuple)) else []
    labels = [re.sub(r'\s+', ' ', clean_text(value)).strip() for value in values if isinstance(value, str)]
    if (len(labels) != len(values) or not OPTIONS_MIN <= len(labels) <= OPTIONS_MAX
            or any(not 1 <= len(text) <= OPTION_MAX for text in labels)
            or len({text.lower() for text in labels}) != len(labels)):
        raise OutsideChatError(f'A consent has {OPTIONS_MIN} to {OPTIONS_MAX} different answers of 1 to '
                               f'{OPTION_MAX} characters.', 'consent_options_invalid')
    return labels


def consent_wording(room_label, question, limit):
    """The exact text an outsider is asked: the department's name, the question, and that the answer is a record
    of consent and not a signature. This text is what is kept with the answer."""
    return outgoing(room_label, question, limit - len(CONSENT_NOTE) - 2) + '\n\n' + CONSENT_NOTE


def consent_keyboard(name, labels):
    """One button per answer; each carries the consent's record name and the answer's place, nothing else."""
    return {'inline_keyboard': [[{'text': text, 'callback_data': f'{CONSENT_DATA}{name}:{place}'}]
                                for place, text in enumerate(labels)]}


def consent_press(data):
    """(consent record name, the answer's place) from a button's data, or None when it is not a consent button."""
    found = re.fullmatch(r'consent:([A-Za-z0-9_-]{1,40}):(\d)', str(data or ''))
    return (found.group(1), int(found.group(2))) if found else None


def press_problem(found, own, same_message, place_ok, verified, state, late):
    """Why a press on a consent button records nothing, as a refusal code, or None.

    The press counts only when the consent exists, was sent to this very account, is pressed on the message it
    was sent in, and names one of its answers (`consent_not_yours`, the one answer for all four, so nothing is
    told about someone else's consent); when the account has verified its own number; when no answer is recorded
    yet (one answer only); and while its time lasts."""
    if not (found and own and same_message and place_ok):
        return 'consent_not_yours'
    if not verified:
        return 'consent_not_verified'
    if state == ANSWERED:
        return 'consent_answered'
    if state != ASKED or late:
        return 'consent_expired'
    return None


# ---------- a file for the outsider ----------

FILE_DATA = 'file:'      # the data the button of a file carries: this word and the link's record name


def day_text(when):
    return f'{when.day} {when:%B %Y}'


def file_text(room_label, name, size, until):
    """The bot's message about a file; without a name for a sensitive one."""
    if name is None:
        return FILE_UNNAMED.format(label=room_label, day=day_text(until))
    return FILE_FOR_YOU.format(label=room_label, file=f'{clean_text(name, 200)} ({size})', day=day_text(until))


def file_keyboard(link):
    return {'inline_keyboard': [[{'text': FILE_BUTTON, 'callback_data': FILE_DATA + link}]]}


def file_press(data):
    """The link's record name from a button's data, or None when it is not a file's button."""
    found = re.fullmatch(r'file:([A-Za-z0-9-]{6,59})', str(data or ''))
    return found.group(1) if found else None


# ---------- a message the business system sends by itself (second part) ----------

def sensitive_word(text, words):
    """The first word or phrase of the admin's list found in the text as a whole word, in any case; else None."""
    for word in words:
        parts = [re.escape(part) for part in str(word).split()]
        if parts and re.search(r'(?<!\w)' + r'\s+'.join(parts) + r'(?!\w)', str(text or ''), re.I):
            return word
    return None


def web_link(value):
    """A link as it may be sent: https, no spaces, at most 500 characters; else None."""
    text = str(value or '').strip()
    return text if re.fullmatch(r'https://[^\s<>"\']{4,492}', text) else None


def mail_address(value):
    """One mail address in a plain form, or None."""
    text = str(value or '').strip()
    return text if re.fullmatch(r'[^@\s<>,;"\']{1,64}@[A-Za-z0-9.-]{1,180}\.[A-Za-z]{2,24}', text) else None


def about(reference_doctype, reference_name):
    return f' about {reference_doctype} {reference_name}' if reference_doctype and reference_name else ''


def room_copy_text(kind, version, text, by, reference, delivered, failure, fallback):
    """What the department's room is told about a message the business system sent by itself: what was sent,
    whose action sent it, about which record, and whether it arrived. The members see it; the outsider never
    does."""
    who = f' for {by}' if by else ''
    if kind == KIND_MOVED:
        said = COPY_MOVED.format(by=f' by {by}' if by else '', text=text)
    elif kind == KIND_CONSENT_ASKED and int(version or 1) > 1:
        return COPY_EXPIRED.format(about=reference)
    elif kind == KIND_CONSENT_ASKED:
        said = COPY_CONSENT.format(by=who, about=reference, text=text)
    else:
        said = COPY_ALERT.format(by=who, about=reference, text=text)
    reason = REASONS.get(failure, 'Telegram refused it')
    outcome = COPY_OUTCOME['delivered'] if delivered else COPY_OUTCOME.get(fallback, COPY_OUTCOME[None])
    return said + '\n' + outcome.format(reason=reason)


def mail_body(text, bot_link, consent):
    """The lines of the mail that stands in for a message Telegram did not deliver."""
    lines = [text]
    if consent:
        lines.append(MAIL_CONSENT)
    if bot_link:
        lines.append(MAIL_BOT_LINK.format(link=bot_link))
    return lines


# ---------- waiting at the front desk (second part) ----------

WAIT_DAYS_MAX = 62


def working_minutes(start, end, first_hour, last_hour, days):
    """The whole minutes between two moments that fall inside working hours (`first_hour` to `last_hour` of each
    day whose weekday number, Monday 0, is in `days`). Nights, and days that are not working days, do not count."""
    if end <= start or last_hour <= first_hour or not days:
        return 0
    seconds = 0
    day = start.replace(hour=0, minute=0, second=0, microsecond=0)
    for _ in range(WAIT_DAYS_MAX):
        if day > end:
            break
        if day.weekday() in days:
            opens, closes = day + timedelta(hours=first_hour), day + timedelta(hours=last_hour)
            a, b = max(start, opens), min(end, closes)
            if b > a:
                seconds += (b - a).total_seconds()
        day += timedelta(days=1)
    return int(seconds // 60)
