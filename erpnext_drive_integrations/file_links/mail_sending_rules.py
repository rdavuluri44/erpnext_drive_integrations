"""Files in a mail (P182; owner, 4 and 29 December 2026): the rules, without Frappe. `mail_sending.py` (for the calls of the
webmail and the phone app, `mail_files.py`) and `mail_server.py` (the mail server's question) apply them; the contract is section 7 of
docs/guides/files-and-links.md.

* One mail goes to the mail server once for each **hand-over**: one for each outside recipient, with a link of their own,
  and one for all our own people, whose link opens after sign-in.
* **The reference** of a sending is a random secret, kept as a keyed hash, for one sending address, one Message-ID and one
  list of hand-overs.
* **Did it leave?** Only the mail server's own word says so (`mail_queued.answer`); our having been asked proves nothing.
"""
import html
import re
from datetime import timedelta

from erpnext_drive_integrations.file_links import file_rule, mail_rules, rules

FILE, SENDING, HAND_OVER = 'Mail File', 'Mail Sending', 'Mail Hand Over'
COMING, READY, REMOVED, GONE = 'Coming', 'Ready', 'Removed', 'Gone'
UPLOADED, FROM_DRIVE, FROM_RECORD, RECEIVED = 'Computer', 'Drive', 'ERP record', 'Received'
OPEN, ENDED = 'Open', 'Ended'                                                       # a sending
WAITING, SENT, NOT_SENT = 'Waiting', 'Sent', 'Not sent'                             # a hand-over, besides OPEN
STATES = {OPEN: 'open', WAITING: 'waiting', SENT: 'sent', NOT_SENT: 'not_sent'}     # as an app reads them
OUTCOMES = ('sent', 'not_sent', 'partly')
HEADER = 'X-Cloud-Files'

PART_LEAST = 256 * 1024     # parts this small still fit the hourly number of calls for one file
CANCEL_SECONDS = 60         # after the hold, before a cancel is too late for certain

MESSAGE_ID = re.compile(r'[^\s<>\x00-\x1f\x7f]{1,120}@[^\s<>@\x00-\x1f\x7f]{1,120}')
INSIDE = re.compile(r'/received-file\?id=([A-Za-z0-9_-]{43})(?![A-Za-z0-9_-])')

MESSAGES = {
    'not_available': rules.MESSAGES['not_available'],
    'name_invalid': 'This file needs a name.',
    'type_refused': file_rule.PROGRAM_TEXT, 'file_locked': file_rule.LOCKED_TEXT, 'file_macros': file_rule.MACRO_TEXT,
    'file_empty': 'This file is empty.',
    'file_too_large': 'This file is too large.',
    'part_invalid': 'This part does not fit what has arrived.',
    'file_changed': 'The file did not arrive whole. Attach it again.',
    'virus': 'This file has a virus.',
    'file_uncheckable': file_rule.UNCHECKED_TEXT,
    'not_ready': 'The file cannot be checked now. Try again in a few minutes.',
    'file_not_found': 'A file is no longer there. Attach it again.',
    'no_access': rules.MESSAGES['no_access'],
    'mailbox_unknown': rules.MESSAGES['mailbox_unknown'],
    'in_archive': 'A file is in the archive.',
    'recipients_needed': mail_rules.MESSAGES['recipients_needed'],
    'too_many_recipients': mail_rules.MESSAGES['too_many_recipients'],
    'too_many_files': mail_rules.MESSAGES['too_many_files'],
    'message_id_invalid': 'The mail has no valid Message-ID.',
    'send_later_invalid': 'Choose an earlier time.',
    'not_found': 'This was not found.',
    'already_sent': 'The mail has been sent.',
    'reference_ended': 'This sending has ended.',
}


def message_id(value):
    """Without the angle brackets; refused when it is not one."""
    text = str(value or '').strip()
    text = text[1:-1] if text.startswith('<') and text.endswith('>') else text
    if not MESSAGE_ID.fullmatch(text):
        raise rules.LinkError(MESSAGES['message_id_invalid'], 'message_id_invalid')
    return text


def inside_id(address):
    """The id in an address of ours that opens for our own people only; None for anything else. The host is not looked at: the
    id decides, and it is looked up."""
    found = INSIDE.search(str(address or ''))
    return found.group(1) if found else None


def digest(secret, purpose, value):
    import hashlib
    import hmac
    return hmac.new(rules._key(secret, 'mail-sending-' + purpose), str(value).encode(), hashlib.sha256).hexdigest()


def key(recipients):
    """A hand-over's recipients as one text: lower case, sorted, one a line. The mail server's word is kept the same way."""
    return '\n'.join(sorted({str(one).strip().lower() for one in recipients}))


def plan(everyone, own_domains):
    """The hand-overs of one mail as [(recipients, inside)]: each outside address alone, then our own people together."""
    ours = [one for one in everyone if own_domains and not mail_rules.outside(one, own_domains)]
    return [([one], False) for one in everyone if one not in ours] + ([(ours, True)] if ours else [])


# ---------- can it still be taken back? ----------

def hold(asked, values):
    """How long the mail server holds this mail: the short hold, or until the time it is sent later."""
    if asked in (None, ''):
        return values['mail_hold_seconds']
    text = str(asked).strip()
    if not text.isascii() or not text.isdigit() or len(text) > 9 or int(text) > values['mail_send_later_days'] * 86400:
        raise rules.LinkError(MESSAGES['send_later_invalid'], 'send_later_invalid')
    return max(int(text), values['mail_hold_seconds'])


def left(first_asked, hold_seconds, now):
    """Seconds until the mail leaves: what is handed over after a stop waits as long as the others still do."""
    return max(0, int((first_asked + timedelta(seconds=hold_seconds) - now).total_seconds())) if first_asked else int(hold_seconds)


def held(first_asked, hold_seconds, now):
    """Whether what was handed over can still be taken back; a mail nobody was handed can."""
    return not first_asked or now < first_asked + timedelta(seconds=hold_seconds)


def too_late(first_asked, hold_seconds, now):
    return bool(first_asked) and now >= first_asked + timedelta(seconds=hold_seconds + CANCEL_SECONDS)


# ---------- the block in the mail ----------

def _shown(one):
    return f"{one['name']} ({mail_rules.size_text(one['size'])})"


def block_text(files):
    """What the stored mail shows, and the sender in Sent: names and sizes, no address."""
    return '\n'.join(_shown(one) for one in files)


def block_html(files, sending):
    """The same as HTML. The app draws its file cards from the marks; the filter finds the block by them."""
    if not files:
        return ''
    return (f'<div data-mail-files="{html.escape(sending, quote=True)}">'
            + ''.join(f'<p data-mail-file="{html.escape(one["file"], quote=True)}">{html.escape(_shown(one))}</p>' for one in files)
            + '</div>')
