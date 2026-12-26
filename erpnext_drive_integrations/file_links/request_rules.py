"""A file link in mail becomes a request to upload the file to us (P397, CONTRACT sections 16 and 19): the rules,
without Frappe. `intake.py` reads the arriving mails, `file_requests.py` applies the rules, `kept_files.py` keeps the
files, `request_mail.py` writes the mails.

* **What the mail server says** about an arriving mail comes in a *slip* of its own (`read_slip`): who was signed in,
  the envelope's sender and recipients (blind copies too), the DMARC result, the domains with a good DKIM signature,
  and whether it is spam. The slip starts with a secret only the mail server's script and the ERP know. Nothing in
  the mail itself is believed about any of this: an `Authentication-Results` line can be written by the sender.
* **Who is asked without a click** (`automatic_problem`): a sender one of our recipients has written to before, whose
  address passed the server's checks, of a mail that is neither spam nor automatic, with a file link not seen before
  from them, up to a number a day. Everybody else is asked when a person clicks.
* **Links:** hosts under `transfer` and `storage` in `thinclient_sessions/web_never.json`. A link is never opened or
  fetched by us; only a keyed hash of it is kept.
"""
import hashlib
import hmac
import html
import json
import re
from collections import namedtuple
from email import message_from_bytes
from email.header import decode_header, make_header
from email.utils import getaddresses
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

from erpnext_drive_integrations.file_links import rules

DOCTYPE, EVENT, KEPT, WRITTEN = 'File Request', 'File Request Event', 'Kept Mail File', 'Mail Written To'
PAGE_PATH = '/file-request'
NOTICED, ASKED, RECEIVED, ENDED, LOCKED = 'Noticed', 'Asked', 'Received', 'Ended', 'Locked'
STATES = (NOTICED, ASKED, RECEIVED, ENDED, LOCKED)
KINDS = ('Mail noticed', 'Not asked', 'Request sent', 'Link opened', 'Code sent', 'Code right', 'Wrong code', 'Uploaded',
         'Attached to an answer', 'Kept', 'Virus', 'Refused', 'Told', 'Opened', 'Ended')

PART_BYTES = 4 * 1024 * 1024    # an upload comes in parts: Frappe takes at most 25 MB in one request
RESEND_SECONDS = 60             # opening the page again within a minute sends no second code
ASKS_PER_PERSON_DAY = 50        # each click is a mail to somebody outside
RECIPIENTS_MAX = 200
KEEP_DAYS = 2557                # seven years, the mail archive's own keeping time (integrations/mail/retention.py)
UPLOAD_MINUTES = 120            # a right code opens the upload for so long
LINKS_MAX = 200
REPLY_MARK = 'file-request.'    # our requests' Message-ID starts with it; the mail server's script looks for it

REFUSALS = {
    'not_available': 'switched off on this site',
    'rate_limited': 'too many in this hour or day',
    'link_not_found': 'no request has this link',
    'link_ended': 'the time is over',
    'link_locked': 'too many wrong codes',
    'link_used': 'the file has arrived already',
    'mail_failed': 'the code could not be mailed',
    'code_needed': 'no code was typed, or none was sent yet',
    'code_expired': "the code's time is over",
    'wrong_code': 'the code is not right',
    'ticket_ended': 'the upload was not opened with a code, or took too long',
    'wrong_part': 'the part does not follow what has arrived',
    'file_too_large': 'above the size limit',
    'file_incomplete': 'less or more arrived than the page says it sent',
    'refused_kind': 'a program, or a file that can carry one unseen',
    'locked_archive': 'an archive that cannot be looked into',
    'infected': 'the scanner found a virus',
    'not_company': 'the account is not one of a colleague',
    'file_not_found': 'no kept file has this link',
    'in_archive': 'the file is in the archive; it can be asked for',
    'file_changed': 'the kept bytes are not the scanned ones',
}

# Why a mail got no request by itself (`Not asked`); a click may still ask, except for `NEVER_ASKED`.
REASONS = {
    'not_checked': "the sender's address did not pass the mail server's checks, or the server said nothing",
    'spam': 'marked as spam, or not checked for it',
    'unknown_sender': 'none of our recipients has written to this address',
    'day_limit': 'the sender got the most automatic requests of a day already',
    'automatic_off': 'the number of automatic requests is set to 0',
    'link_seen': 'the same link came from this sender before (a quoted mail)',
    'automatic_mail': 'a list, a machine or an automatic answer sent it',
    'own_address': 'it says it comes from one of our own addresses',
    'answer_to_us': 'it answers a request of ours (two automatic systems must not go on answering each other)',
}
NEVER_ASKED = ('automatic_mail', 'own_address')


# ---------- the link in the mail ----------

NEVER = Path(__file__).resolve().parents[1] / 'thinclient_sessions' / 'web_never.json'


def file_hosts(path=None):
    """The file-sharing hosts, from the one list both clients read (CONTRACT section 16). Without the list there are
    none, so nothing is asked."""
    try:
        groups = json.loads(Path(path or NEVER).read_text(encoding='utf-8'))['hosts']
        return frozenset(str(h).lower() for group in ('transfer', 'storage') for h in groups.get(group) or ())
    except (OSError, ValueError, KeyError, AttributeError, TypeError):
        return frozenset()


def file_host(href, hosts):
    """The host of a link to a file-sharing service (an entry covers everything below it), or None."""
    try:
        parts = urlsplit(str(href or '').strip())
        host = (parts.hostname or '').rstrip('.').lower()
    except ValueError:
        return None
    if parts.scheme.lower() not in ('http', 'https') or '\\' in str(href):
        return None
    labels = host.split('.')
    return host if any('.'.join(labels[i:]) in hosts for i in range(len(labels) - 1)) else None


class _Links(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.found, self.text = [], []

    def handle_starttag(self, tag, attrs):
        self.found += [value for name, value in attrs if name == 'href' and value]

    def handle_data(self, data):
        self.text.append(data)


_URL = re.compile(r'https?://[^\s<>"\'\u200b]{4,2000}', re.I)


def links_in(content, is_html=False):
    if is_html:
        page = _Links()
        try:
            page.feed(content)
            page.close()
        except (AssertionError, ValueError):    # a page the parser gives up on: what it found counts
            pass
        return page.found + links_in(' '.join(page.text))
    return [url.rstrip(').,;:!?]}*_') for url in _URL.findall(content)]


# ---------- the arriving mail ----------

MAIL_ID = re.compile(r'[\x21-\x3b\x3d\x3f-\x7e]{3,250}')


def mail_id(value):
    """A Message-ID without its angle brackets, or None."""
    text = str(value or '').strip()
    text = text[1:-1] if text.startswith('<') and text.endswith('>') else text
    return text if '@' in text and MAIL_ID.fullmatch(text) else None


def mail_ids(value):
    return [i for i in (mail_id(found) for found in re.findall(r'<[^<>\s]{3,250}>', str(value or ''))) if i]


def _address(value):
    try:
        return rules.email(value)
    except rules.LinkError:
        return None


def _header(message, name):
    try:
        return str(make_header(decode_header(str(message.get(name) or '')))).replace('\r', ' ').replace('\n', ' ').strip()
    except (LookupError, ValueError, UnicodeError):
        return ''


def _addresses(message, name):
    values = [str(v).replace('\r', ' ').replace('\n', ' ') for v in message.get_all(name) or ()]
    return [a for a in (_address(address) for _, address in getaddresses(values)) if a]


def _text(part):
    raw = part.get_payload(decode=True) or b''
    try:
        return raw.decode(part.get_content_charset() or 'utf-8', 'replace')
    except LookupError:
        return raw.decode('utf-8', 'replace')


Attached = namedtuple('Attached', 'name content')
Mail = namedtuple('Mail', 'id sender subject references to cc links automatic attached')
_NOT_FILES = ('application/pkcs7-signature', 'application/x-pkcs7-signature', 'application/pgp-signature',
              'application/ms-tnef', 'text/calendar')


def read_mail(raw, hosts):
    """What counts of an arrived mail. `sender` is None unless it names exactly one address; `links` are its links to
    file-sharing services; `attached` are its attached files (not pictures in the text, not signatures)."""
    message = message_from_bytes(raw)
    senders = _addresses(message, 'From')
    links, attached = [], []
    for part in message.walk():
        if part.is_multipart():
            continue
        name = part.get_filename()
        if part.get_content_disposition() == 'attachment' or (name and part.get_content_maintype() != 'text'
                                                              and part.get_content_disposition() != 'inline'):
            if part.get_content_type() not in _NOT_FILES and not part.get('Content-ID'):
                attached.append(Attached(_decoded(name) or 'file', part))
        elif part.get_content_type() in ('text/plain', 'text/html'):
            links += links_in(_text(part), part.get_content_type() == 'text/html')
    links = [link for link in dict.fromkeys(links) if file_host(link, hosts)][:LINKS_MAX]
    return Mail(mail_id(message.get('Message-ID')), senders[0] if len(message.get_all('From') or ()) == 1
                and len(senders) == 1 else None, _header(message, 'Subject')[:300],
                (mail_ids(message.get('References')) + mail_ids(message.get('In-Reply-To')))[-40:],
                _addresses(message, 'To'), _addresses(message, 'Cc'), links, is_automatic(message, senders), attached)


def _decoded(name):
    try:
        return str(make_header(decode_header(str(name or ''))))
    except (LookupError, ValueError, UnicodeError):
        return str(name or '')


def content_of(attached):
    return attached.content.get_payload(decode=True) or b''


_NOBODY = re.compile(r'noreply|donotreply|dontreply|neverreply|noresponse|unattended')
_SERVERS = re.compile(r'(mailer-?daemon|postmaster|bounces?)([^a-z]|$)')


def nobody_reads(address):
    """Whether an address is a machine's: no-reply in any spelling, a mail server's own, a bounce address."""
    name = str(address).partition('@')[0].lower()
    return bool(_NOBODY.search(re.sub(r'[^a-z]', '', name)) or _SERVERS.match(name))


def is_automatic(message, senders=()):
    """A list, a newsletter, an out-of-office answer, a report or a machine: never asked (RFC 3834, RFC 2919/2369)."""
    said = str(message.get('Auto-Submitted') or '').split(';')[0].strip().lower()
    names = {name.lower() for name in message.keys()}
    quiet = re.split(r'[,\s]+', str(message.get('X-Auto-Response-Suppress') or '').lower())
    return bool((said and said != 'no')
                or str(message.get('Precedence') or '').strip().lower() in ('bulk', 'list', 'junk', 'auto_reply')
                or any(name.startswith('list-') for name in names)
                or names & {'x-autoreply', 'x-autorespond', 'x-auto-reply'}
                or {'all', 'autoreply', 'oof'} & set(quiet)
                or message.get_content_type() == 'multipart/report'
                or any(nobody_reads(address) for address in senders))


# ---------- the mail server's slip ----------

SLIP_SUBJECT = 'file-mail slip'
Slip = namedtuple('Slip', 'user dmarc spam envelope to dkim sender id')
# Each part and its value as the mail server's script writes it (Sieve variables of Stalwart 1.3; a list is one a line).
SLIP_PARTS = (('user', '${env.authenticated_as}'), ('dmarc', '${env.dmarc.result}'), ('spam', '${env.spam.is_spam}'),
              ('envelope', '${envelope.from}'), ('to', '${envelope.to}'), ('dkim', '${env.dkim.domains}'),
              ('from', '${header.from[*].addr[*]}'), ('id', '${header.message-id}'))


def slip_text(key):
    """The slip's text for the script. Every part starts with a line that holds the secret, so nothing a sender writes
    (an address that looks like a line of the slip) can start another part."""
    return ''.join(f'{name} {key}\n{value}\n' for name, value in SLIP_PARTS) + f'end {key}'


def read_slip(raw, key):
    """The slip in an arrived mail, or None when it is none of ours: without the secret, or not exactly in its form."""
    message = message_from_bytes(raw)
    if not key or message.is_multipart() or str(message.get('Subject') or '').strip() != SLIP_SUBJECT:
        return None
    lines = _text(message).replace('\r\n', '\n').rstrip('\n').split('\n')
    marks = [f'{name} {key}' for name, _ in SLIP_PARTS] + [f'end {key}']
    at = [i for i, line in enumerate(lines) if any(hmac.compare_digest(line.encode(), m.encode()) for m in marks)]
    if [lines[i] for i in at] != marks or at[0] != 0 or at[-1] != len(lines) - 1:
        return None
    parts = {name: [v.strip() for v in lines[at[n] + 1:at[n + 1]] if v.strip()] for n, (name, _) in enumerate(SLIP_PARTS)}

    def one(name):
        return parts[name][0] if len(parts[name]) == 1 else ''
    to = list(dict.fromkeys(a for a in map(_address, parts['to']) if a))
    # An unreadable spam mark counts as spam, an unreadable sender or id as none (`spam`, `checked`).
    return Slip(' '.join(parts['user']), one('dmarc').lower(), one('spam'), one('envelope').strip('<>').lower(),
                to[:RECIPIENTS_MAX], [d.lower() for d in parts['dkim']], _address(one('from')), mail_id(one('id')))


def domain(address):
    return str(address or '').rpartition('@')[2].lower()


def checked(slip, sender):
    """Whether the sender's address passed the mail server's checks: DMARC passed, or the address's own domain signed
    the mail. The slip must speak of this very sender. SPF alone is not enough: it checks another address."""
    return bool(slip and sender and slip.sender == sender and slip.envelope and not slip.user
                and (slip.dmarc == 'pass' or domain(sender) in slip.dkim))


def spam(slip):
    """True unless the server said that it is none."""
    return not (slip and slip.spam in ('0', 'false'))


def automatic_problem(checked_sender, is_spam, automatic, ours, known, link_seen, today, per_day, answer=False):
    """Why no request goes out by itself, or None. `today`: the automatic requests this sender got today."""
    if ours:
        return 'own_address'
    if automatic:
        return 'automatic_mail'
    if answer:
        return 'answer_to_us'
    if link_seen:
        return 'link_seen'
    if not checked_sender:
        return 'not_checked'
    if is_spam:
        return 'spam'
    if not known:
        return 'unknown_sender'
    if not per_day:
        return 'automatic_off'
    return 'day_limit' if today >= per_day else None


# ---------- the secret, the ticket, the upload ----------

def digest(secret, purpose, *values):
    """A keyed hash of what is not kept in clear, bound to what it is for."""
    return hmac.new(rules._key(secret, 'file-request-' + purpose), '\0'.join(map(str, values)).encode(),
                    hashlib.sha256).hexdigest()


def refusal(state, expires_at, now):
    """Why the upload page takes nothing, or None while the request waits for its file."""
    if state == RECEIVED:
        return 'link_used'
    if state == LOCKED:
        return 'link_locked'
    if state != ASKED or expires_at is None or now > expires_at:
        return 'link_ended'
    return None


def part_problem(have, offset, length, limit):
    """Why a part cannot be added to `have` bytes, or None. An earlier offset starts again from there."""
    if isinstance(offset, bool) or not isinstance(offset, int) or not 0 <= offset <= have or not 0 < length <= PART_BYTES:
        return 'wrong_part'
    return 'file_too_large' if offset + length > limit else None


def number(value):
    """A whole number as a form sends it, or None."""
    text = str(value if value is not None else '').strip()
    return int(text) if re.fullmatch(r'\d{1,12}', text) else None


def address_of(base_url, token):
    """The upload page's address: the secret in the fragment, which is never sent in a request line."""
    return f"{str(base_url).rstrip('/')}{PAGE_PATH}#{token}"


# ---------- the texts (owner, 26 December 2026) ----------

MONTHS = ('January February March April May June July August September October November December').split()


def day(moment):
    return f'{moment.day} {MONTHS[moment.month - 1]}'


def subject(first):
    first = first or ''
    return first if re.match(r're\s*:', first, re.I) else f'Re: {first}'.strip()


def _paragraphs(*lines):
    return ''.join(f'<p>{line}</p>' for line in lines)


def _link(address):
    return f'<a href="{html.escape(address, quote=True)}">{html.escape(address)}</a>'


def request_text(name, address, ends, automatic):
    name = html.escape(name)
    first = 'This is an automated email. ' if automatic else ''
    return _paragraphs('Hello,', f'{first}{name} may not be able to download the file from the link you sent.',
                       f'Please upload the file here instead: {_link(address)}', f'The link works until {day(ends)}.')


def code_text(value, minutes):
    return _paragraphs(f'Your code is {value}. It works for {minutes} minutes. Give it to nobody.')


def ready_text(file_name, address):
    return _paragraphs(f'The file you were sent is ready: {html.escape(file_name)}', f'Download it here: {_link(address)}')


def virus_text(file_name):
    return _paragraphs(f'The sender uploaded {html.escape(file_name)}, but it had a virus. We did not keep it.')
