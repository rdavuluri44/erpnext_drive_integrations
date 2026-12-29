"""The links behind files sent to an outsider through the company's Telegram bot (P178, P182; owner, 29 December 2026).

An ordinary File Link of our one link page, with four differences:
* It belongs to one checked person (`outside_contact`), not to a mail address.
* Its address is made only when that person presses "Open the file" in Telegram. It opens for `telegram_link_minutes`; the
  first browser that downloads in that time keeps it until the link's last day. A new press makes a new address, and the
  one before opens nothing from then on. So a forwarded address is soon worth nothing.
* A sensitive file asks for a code, which the bot sends into the person's own chat.
* Its address is shown to nobody else, the person who sent the file included.

The module of the bot asks for all this and does the talking; nothing here speaks to Telegram. This module does not know it: it is
asked through the hook `file_link_outsiders` (`bot`), which is there only while the bot is switched on.
"""
import hashlib
import hmac
import re
import secrets
from datetime import timedelta

import frappe
from frappe.utils import get_datetime, get_url, now_datetime

from erpnext_drive_integrations.file_links import inside_rules, rules, service, times

CHAT_FIELDS = ['name', 'state', 'made_by', 'inside_only', 'sent_through', 'expires_at', 'ends_utc', 'days', 'chat_room', 'chat_private',
               'project', 'space_id', 'path', 'file_id', 'file_name', 'sha256', 'size', 'drive_etag', 'drive_checksum']


def ready():
    """The switch is on and the columns are there: new code may run for some minutes before `bench migrate`."""
    return service.feature_on() and bool(frappe.db.has_column(rules.DOCTYPE, 'opens_utc'))


def bot(what, *given):
    """Ask the bot's module: `known` (contact), `code` (link, contact), `withdrawn` (link, user), `downloaded` (link). None without it."""
    paths = frappe.get_hooks('file_link_outsiders') or []
    return frappe.get_attr(paths[-1])(what, *given) if paths else None


def is_one(doc):
    return bool(doc.get('outside_contact'))


# ---------- made, and taken back ----------

def chat_file(link, room, user):
    """The file this person sent into this chat room (`inside.py`), as long as it opens there; else None. The message in the room
    is written by a person's own program, so nothing of it is believed but the link's name."""
    name = inside_rules.link_name(link)
    row = name and room and frappe.db.get_value(rules.DOCTYPE, {'name': name, 'inside_only': 1, 'sent_through': 'Chat', 'made_by': user,
                                                                'chat_room': room}, times.fields(rules.DOCTYPE, CHAT_FIELDS), as_dict=True)
    if not row or row.get('chat_private'):
        return None
    state, ends = service.life(row)
    return row if state == rules.OPEN and (ends is None or times.utc_now() <= ends) else None


def whom(shown_name):
    """An outsider's own name on Telegram as a link's "for whom": whatever they call themselves, it is a plain line."""
    name = ' '.join(re.sub(r'[<>\x00-\x1f\x7f]', ' ', str(shown_name or '')).split())[:100]
    return f'{name} (Telegram)' if name else 'Telegram'


def make(row, contact, shown_name, user, sensitive=False):
    """The link of one file for one outsider. Nothing opens it yet: its first address is made at the first press."""
    from erpnext_drive_integrations.file_links import kept_files, sent_files, who_opens
    values, now, seed = service.settings(), now_datetime(), secrets.token_urlsafe(32)
    ends = now + timedelta(days=values['link_days'])
    token = rules.token(service.secret(), seed)
    code = sensitive or rules.sensitive(f"{row.get('path')}/{row.get('file_name')}", rules.lines(values['sensitive_words']))
    doc = service._insert(frappe.get_doc({
        'doctype': rules.DOCTYPE, 'state': rules.OPEN, 'made_by': user, 'made_at': now, 'for_whom': whom(shown_name),
        'outside_contact': contact, 'sent_through': 'Telegram', 'project': row.get('project'),
        **{key: row.get(key) for key in ('space_id', 'path', 'file_id', 'file_name', 'size', 'sha256', 'drive_etag', 'drive_checksum')},
        'days': values['link_days'], 'expires_at': ends, 'ends_utc': times.real(ends), 'downloads_allowed': values['downloads'],
        'downloads_used': 0, 'needs_code': 1 if code else 0, 'first_browser': 0, 'always_latest': 0, 'code_tries_used': 0, 'inside_only': 0,
        'link_digest': kept_files.digest(token), **who_opens.begin([], False),
        'token_seed': seed, 'token_digest': rules.token_digest(service.secret(), token)}))
    sent_files.went_out(doc.space_id, doc.file_id, doc.path, doc.file_name, doc.sha256, doc.size)
    return doc


def close(link, user=None):
    """Nothing is handed over from now on. The record stays."""
    doc = service._lock(link)
    if doc.state in (rules.OPEN, rules.LOCKED):
        doc.state, doc.revoked_by, doc.revoked_at = rules.REVOKED, user, now_datetime()
        doc.code_digest = doc.code_expires_at = doc.code_ends_utc = None
        service._save(doc)


# ---------- opened ----------

def press(link, contact):
    """The person pressed the button: a new address, and the one before is dead. Answers None, or why not."""
    from erpnext_drive_integrations.file_links import kept_files
    doc = service._lock(link)
    if not is_one(doc) or doc.outside_contact != contact:
        return 'link_not_found'
    problem = service._refusal(doc)
    if problem:
        return problem
    seed = secrets.token_urlsafe(32)
    token = rules.token(service.secret(), seed)
    doc.token_seed, doc.token_digest, doc.link_digest = seed, rules.token_digest(service.secret(), token), kept_files.digest(token)
    doc.opens_utc = times.utc_now() + timedelta(minutes=service.settings()['telegram_link_minutes'])
    doc.browser_digest = doc.code_digest = doc.code_expires_at = doc.code_ends_utc = None
    service._save(doc)
    return None


def address(link):
    """The address of the newest press, for the bot's message while it is being sent; it is kept nowhere."""
    seed = frappe.db.get_value(rules.DOCTYPE, link, 'token_seed')
    return rules.address_of(get_url(), rules.token(service.secret(), seed))


def problem(doc, browser):
    """`open_again` when this browser is not the one that keeps the link and the minutes after the press are over;
    `link_not_found` when the person is no longer one we know for sure."""
    if not is_one(doc):
        return None
    return _browser_problem(doc, browser) or (None if bot('known', doc.outside_contact) else 'link_not_found')


def _browser_problem(doc, browser):
    if doc.get('browser_digest'):
        given = rules.read_browser(browser)
        ours = given and rules.browser_digest(service.secret(), doc.name, given)
        return None if ours and rules.same(doc.browser_digest, ours) else 'open_again'
    return None if doc.get('opens_utc') and times.utc_now() <= get_datetime(doc.opens_utc) else 'open_again'


# ---------- the code of a sensitive file ----------

def code(link, message):
    """The code that one of the bot's messages carries: worked out from the message's id and the site's key when it is sent and
    when it is asked for, so it is kept nowhere."""
    key = hmac.new(str(service.secret()).encode(), b'file-link-telegram-code', hashlib.sha256).digest()
    return rules.new_code(int.from_bytes(hmac.new(key, f'{link}\0{message}'.encode(), hashlib.sha256).digest()[:8], 'big'))


def send_code(doc, minutes):
    """The bot sends a new code into the person's chat; an earlier one stops working. `doc` is locked. Answers as
    `service.send_code`."""
    message = bot('code', doc.name, doc.outside_contact)
    if not message:
        service._event(doc.name, rules.REFUSED, 'mail_failed')
        return service._no('mail_failed')
    ends = times.utc_now() + timedelta(minutes=minutes)
    doc.code_digest = rules.code_digest(service.secret(), doc.name, code(doc.name, message))
    doc.code_expires_at, doc.code_ends_utc, doc.code_to = times.site(ends), ends, None
    service._save(doc)
    service._event(doc.name, rules.CODE_SENT)
    return {'ok': True, 'sent_to': '', 'telegram': True, 'minutes': minutes}
