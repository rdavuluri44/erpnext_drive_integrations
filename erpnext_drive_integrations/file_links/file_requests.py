"""A sender uploads a file to us instead of behind an outside link (P397): the steps. The rules are in
`request_rules.py`, the arriving mails come from `intake.py`, the checks of a file are in `incoming.py`, the kept files
in `kept_files.py`, the mails in `request_mail.py`.

1. **A mail arrives** (`arrived`): one record for each mail with a link to a file-sharing service. A known sender is
   asked at once (`asks.automatic_problem` says who is not), everybody else when a person clicks (`ask`).
2. **The sender** opens our page: `open_link` mails a code to the sender's own address, `confirm` turns the right code
   into a ticket, `part` takes the pieces, `finish` checks the file.
   Or `decline`: the file will not come, and the request ends. Up to two reminders go out before that (`remind`).
3. **The file** is kept only when it is clean (`_take`), and each of our recipients of the first mail is told in a mail
   of their own. While the scanner cannot be asked, the file waits, for as long as it takes; nobody can open it.
   A mail that answers our request with the file does the same; no other mail of the thread is looked into for files.
4. Every step writes one row of the trail (File Request Event), which nothing changes. All is kept as long as mail, but
   a mail nobody was asked for only for `asks.NOTICED_DAYS`.

The sender's steps answer `{ok: false, code}` instead of an error, so the row and the count of wrong codes stay.
Switch: `cloud_features.file_requests`, off unless true.
"""
import os
import random
import secrets
import time
import urllib.parse
from datetime import datetime, timedelta, timezone

import frappe
from frappe.utils import get_datetime, get_url, now_datetime

from erpnext_drive_integrations.file_links import quiet
from erpnext_drive_integrations.file_links import (incoming, intake, kept_files, mail_arrivals, mail_boxes, mail_queued, mail_rules,
                                                   request_mail, request_rules as asks, rules, service, who_opens)
from erpnext_drive_integrations.phone_app import crash, signup

DOCTYPE = asks.DOCTYPE
MB = 1024 * 1024
STATE_FIELDS = ['name', 'state', 'checked', 'reason', 'noticed_at', 'recipients', 'virus_told', 'waiting_name']


def feature_on():
    return (frappe.conf.get('cloud_features') or {}).get('file_requests') is True


def _digest(purpose, *values):
    return asks.digest(service.secret(), purpose, *values)


def _lock(name):
    return frappe.get_doc(DOCTYPE, name, for_update=True)


def utc_now():
    """What ends (a link, a code, an upload) is kept and compared in UTC: `now_datetime` follows the site's time zone, which an
    administrator can change. `expires_at` is the link's end as people read it."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _ends(row):
    return get_datetime(row.get('ends_utc')) if row.get('ends_utc') else None


def _problem(doc, now):
    """Why this request takes nothing now. A file that is here and not looked at yet counts as its file."""
    return 'link_used' if doc.waiting_name else asks.refusal(doc.state, _ends(doc), now)


def _max_mb():
    """The largest file: the setting, and never more than the scanner reads."""
    return min(service.settings()['file_request_max_mb'], incoming.SCANNER_MAX_MB)


def _words(value):
    return (value or '').split()


# ---------- a mail arrives ----------

def our_domains():
    return mail_rules.domains(service.settings()['company_mail_domains'])


def _pair(ours, outside):
    return _digest('written', ours, outside)


def remember_written(ours, outside):
    """One of us has written to this address. Kept as a keyed hash of the pair: no list of who writes to whom."""
    pair, now = _pair(ours, outside), now_datetime()
    name = frappe.db.get_value(asks.WRITTEN, {'pair': pair}, 'name')
    if not name:
        kept_files.write(frappe.get_doc({'doctype': asks.WRITTEN, 'pair': pair, 'last_at': now}))
        return
    doc = frappe.get_doc(asks.WRITTEN, name)
    if now - get_datetime(doc.last_at) > timedelta(days=1):
        doc.last_at = now
        kept_files.write(doc)


def written(slip):
    """The slip of a mail one of us sent (the server names the signed-in account)."""
    domains = our_domains()
    if slip.user and asks.domain(slip.envelope) in domains:
        for address in slip.to:
            if asks.domain(address) not in domains:
                remember_written(slip.envelope, address)


def import_written(path):
    """Once at the set-up: the pairs of the mails sent before (`file_mail.py history` writes them, one
    `ours<TAB>outside` a line). Run on the server with bench; answers how many lines counted."""
    domains, done = our_domains(), 0
    with open(path, encoding='utf-8') as lines:
        for line in lines:
            ours, _, outside = line.strip().lower().partition('\t')
            if asks.domain(ours) in domains and rules.EMAIL.fullmatch(outside) and asks.domain(outside) not in domains:
                remember_written(ours, outside)
                done += 1
    frappe.db.commit()
    return done


def arrived(mail, slips, age=timedelta(0), run=None):
    """One mail that arrived `age` ago, with the server's slips about it (several when it came in several deliveries).
    Answers whether it is dealt with; False keeps it for the next minute (its file finds no room to wait in)."""
    domains = our_domains()
    people = list(dict.fromkeys(a for slip in slips for a in slip.to if asks.domain(a) in domains))
    if not people or any(slip.user for slip in slips):
        return True
    is_checked = all(asks.checked(slip, mail.sender) for slip in slips)
    if is_checked and mail.attached and not mail.automatic:
        answer = _answered(mail, utc_now() - age)
        if answer and not _attached(answer, mail, run or incoming.Run()):
            return False
    if mail.links:
        _noticed(mail, people, is_checked, any(asks.spam(slip) for slip in slips), domains, time.time() - age.total_seconds())
    return True


def _answered(mail, at):
    """The waiting request this very mail answers, when its own sender answers it in time. `In-Reply-To` only: every
    later mail of the thread names our request too, and may be for one person alone."""
    for ident in mail.answers:
        if ident.startswith(asks.REPLY_MARK):
            row = frappe.db.get_value(DOCTYPE, {'reply_id': asks.request_id(ident), 'sender': mail.sender},
                                      ['name', 'state', 'ends_utc'], as_dict=True)
            if row and not asks.refusal(row.get('state'), _ends(row), at):
                return row.get('name')
    return None


def _noticed(mail, people, is_checked, is_spam, domains, at):
    key = _digest('mail', mail.id, mail.sender)
    name = frappe.db.get_value(DOCTYPE, {'request_key': key}, 'name')
    if name:        # the same mail in a second delivery: its other recipients of ours
        doc = _lock(name)
        together = list(dict.fromkeys(_words(doc.recipients) + people))[:asks.RECIPIENTS_MAX]
        if together != _words(doc.recipients) and (is_checked or not int(doc.checked or 0)):
            who_opens.reached(doc, [a for a in together if a not in _words(doc.recipients)], at)
            doc.recipients = '\n'.join(together)
            kept_files.write(doc)
        return
    now, values = now_datetime(), service.settings()
    links = [_digest('link', link) for link in mail.links]
    earlier = frappe.get_all(DOCTYPE, filters={'sender': mail.sender}, fields=['links', 'automatic', 'asked_at'])
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    today = sum(1 for row in earlier if int(row.get('automatic') or 0) and row.get('asked_at')
                and get_datetime(row['asked_at']) >= midnight)
    seen = {d for row in earlier for d in _words(row.get('links'))}
    known = any(frappe.db.exists(asks.WRITTEN, {'pair': _pair(person, mail.sender)}) for person in people)
    problem = asks.automatic_problem(
        is_checked, is_spam, mail.automatic, asks.domain(mail.sender) in domains, known,
        all(_digest('link', link) in seen for link in mail.new_links), today, values['file_request_auto_per_day'],
        answer=any(i.startswith(asks.REPLY_MARK) for i in mail.references), in_new_text=bool(mail.new_links))
    doc = kept_files.write(frappe.get_doc({
        'doctype': DOCTYPE, 'state': asks.NOTICED, 'request_key': key, 'mail_key': _digest('mail', mail.id),
        'mail_id': mail.id, 'mail_references': '\n'.join(mail.references), 'subject': mail.subject,
        'sender': mail.sender, 'sender_name': mail.sender_name, 'recipients': '\n'.join(people),
        'named': next((a for a in mail.to + mail.cc if a in people), people[0]), 'links': '\n'.join(links),
        'checked': int(is_checked), 'known_sender': int(known), 'reason': problem or '', 'noticed_at': now,
        'automatic': 0, 'code_tries_used': 0, 'virus_told': 0,
        'boxes': mail_boxes.fresh(people, at), 'boxes_wait': 1}))
    kept_files.event(doc.name, 'Mail noticed')
    if problem:
        kept_files.event(doc.name, 'Not asked', problem)
    else:
        doc.automatic = 1
        _send_request(doc, doc.named)


def _name_of(address):
    """A recipient of ours as our texts name them: a person's full name, else the address itself."""
    return frappe.db.get_value('User', {'email': address, 'enabled': 1}, 'full_name') or address


def _send_request(doc, address, by=None):
    now, values = now_datetime(), service.settings()
    days = values['file_request_days']
    doc.state, doc.asked_at, doc.asked_by, doc.named = asks.ASKED, now, by, address
    doc.expires_at, doc.ends_utc = now + timedelta(days=days), utc_now() + timedelta(days=days)
    doc.reminders_sent, doc.remind_utc = 0, _next_reminder(0, values)
    doc.reply_id = f'{asks.REPLY_MARK}{secrets.token_hex(16)}@{urllib.parse.urlsplit(get_url()).hostname}'
    token = asks.upload_token(service.secret(), doc.reply_id)
    doc.token_digest = _digest('token', token)
    kept_files.write(doc)
    request_mail.ask(doc, _name_of(address), address, asks.address_of(get_url(), token), doc.expires_at)
    kept_files.event(doc.name, 'Request sent', 'automatic' if doc.automatic else 'asked by a person', by=by)


def _next_reminder(sent, values):
    if sent >= values['file_request_reminders']:
        return None
    return utc_now() + timedelta(hours=values['file_request_reminder_hours'])


def _remind(name):
    """One reminder that is due. Under the request's lock, and counted in the same transaction as its mail is queued, so it
    goes out once, whatever a second worker or a restart does."""
    doc, now, values = _lock(name), utc_now(), service.settings()
    if not doc.remind_utc or get_datetime(doc.remind_utc) >= now or _problem(doc, now):
        return
    if doc.ticket_expires_at and get_datetime(doc.ticket_expires_at) >= now:
        return          # the sender is at it now; the reminder stays due
    sent, token = int(doc.reminders_sent or 0), asks.upload_token(service.secret(), doc.reply_id)
    if sent >= values['file_request_reminders'] or not rules.same(_digest('token', token), doc.token_digest):
        doc.remind_utc = None       # switched off since, or the site's key was changed and the link is dead
        kept_files.write(doc)
        return
    doc.reminders_sent, doc.remind_utc = sent + 1, _next_reminder(sent + 1, values)
    kept_files.write(doc)
    request_mail.remind(doc, _name_of(doc.named), asks.address_of(get_url(), token), sent + 1)
    kept_files.event(name, 'Reminder sent', str(sent + 1))


def remind():
    """Every minute: the reminders that are due. They are no automatic requests and do not count as such."""
    if not feature_on():
        return
    for name in frappe.get_all(DOCTYPE, filters={'state': asks.ASKED, 'remind_utc': ['<', utc_now()]}, pluck='name'):
        try:
            _remind(name)
            frappe.db.commit()
        except Exception as error:  # noqa: BLE001 - the next minute tries again, and the others go out
            frappe.db.rollback()
            intake.log('File requests: a reminder could not be sent yet', error)


# ---------- the person, beside the mail ----------

def _colleague():
    if not feature_on():
        crash.refuse(asks.REFUSALS['not_available'], 'not_available', frappe.PermissionError)
    user = crash.require_user()
    if not kept_files.colleague(user):
        crash.refuse(asks.REFUSALS['not_company'], 'not_company', frappe.PermissionError)
    return user


def _own(user):
    return {str(user).lower(), str(frappe.db.get_value('User', user, 'email') or user).lower()}


def _received_it(user, recipients):
    """Whether this person got the mail. Who reads a shared address or a group only the mail server knows; there the
    Message-ID, which only the mail itself shows, is the proof."""
    own = _own(user)
    people = _words(recipients)
    return bool(own & set(people)) or any(not frappe.db.exists('User', {'email': person}) for person in people)


def _of_mail(user, message_id, link=None):
    """The noticed mail with this Message-ID, for somebody who got it; nothing about the sender or the other recipients
    is ever answered. Several senders with one Message-ID: a checked one first, then the oldest."""
    if link and not asks.file_host(link, asks.file_hosts()):
        return None         # another link in the same mail
    ident = asks.mail_id(message_id)
    rows = ident and frappe.get_all(DOCTYPE, filters={'mail_key': _digest('mail', ident)}, fields=STATE_FIELDS)
    rows = [row for row in rows or [] if row['reason'] not in asks.NEVER_ASKED and _received_it(user, row['recipients'])]
    return min(rows, key=lambda r: (not int(r['checked'] or 0), get_datetime(r['noticed_at']), r['name']), default=None)


@frappe.whitelist(methods=['GET', 'POST'])
@quiet.call
def state(message_id=None):
    """`{state}`: `not_a_file_link`, `not_asked`, `asked`, `received`, `declined` (the sender will not send it), `virus` (what
    came was not kept, and nothing else came), `refused` (the same without a virus, after it had to wait), `locked` (too many wrong codes), `ended` (nothing came in time)."""
    row = _of_mail(_colleague(), message_id)
    if not row:
        return {'state': 'not_a_file_link'}
    found = row['state']
    if int(row['virus_told'] or 0) and found in (asks.ASKED, asks.RECEIVED, asks.ENDED, asks.REFUSED) and not row['waiting_name'] \
            and not frappe.db.exists(asks.KEPT, {'request': row['name']}):
        return {'state': 'virus'}
    return {'state': {asks.NOTICED: 'not_asked', asks.ASKED: 'asked', asks.RECEIVED: 'received',
                      asks.DECLINED: 'declined', asks.LOCKED: 'locked',
                      asks.REFUSED: 'refused'}.get(found, 'ended')}


@frappe.whitelist(methods=['GET'])
@quiet.call
def news():
    """What the Desk's fixed place tells this person, until `seen`: `{ok, news: [{id, event, sender, subject}]}`,
    `event`: `declined` (the sender of a mail to this person will not send the file). Name and subject are words from outside,
    made plain and short. A shared address has no person: there only the mail shows it."""
    if not feature_on():
        return _no('not_available')
    own, rows = _own(_colleague()), {}
    for address in own:
        for row in frappe.get_all(DOCTYPE, filters={'state': asks.DECLINED, 'unseen': ['like', f'%{address}%']},
                                  fields=['name', 'unseen', 'sender', 'sender_name', 'subject'], order_by='asked_at desc', limit_page_length=20):
            if own & set(_words(row['unseen'])):
                rows[row['name']] = {'id': row['name'], 'event': 'declined',
                                     'sender': asks.plain(row['sender_name'] or row['sender'], 80),
                                     'subject': asks.plain(row['subject'], 100)}
    return {'ok': True, 'news': list(rows.values())}


@frappe.whitelist(methods=['POST'])
@quiet.call
def seen(id=None):
    """This person has read that message."""
    own = _own(_colleague())
    if not isinstance(id, str) or not frappe.db.exists(DOCTYPE, id):
        return _no('not_found')
    doc = _lock(id)
    people = _words(doc.unseen)
    if doc.state != asks.DECLINED or not own & set(people):
        return _no('not_found')
    doc.unseen = '\n'.join(person for person in people if person not in own)
    kept_files.write(doc)
    return {'ok': True}


@frappe.whitelist(methods=['POST'])
@quiet.call
def ask(message_id=None, confirmed=None, link=None):
    """After a click on a file link: `{state}`: `asked`, `asked_before`, `confirm` (an unknown sender: ask the person,
    then call again with `confirmed`), `not_a_file_link`. `link`: the clicked one, so an ordinary link in the same
    mail is told apart; only its form is looked at, it is neither opened nor kept. One request for each mail, whoever clicks."""
    user = _colleague()
    row = _of_mail(user, message_id, link)
    if not row:
        return {'state': 'not_a_file_link'}
    doc = _lock(row['name'])
    if doc.state != asks.NOTICED:
        return {'state': 'asked_before'}
    unknown = not (int(doc.checked or 0) and int(doc.known_sender or 0)) or doc.reason == 'spam'
    if unknown and rules.flag(confirmed) is not True:
        return {'state': 'confirm'}
    signup.limited('file-request', user, service.DAY, asks.ASKS_PER_PERSON_DAY)
    doc.automatic = 0
    _send_request(doc, str(frappe.db.get_value('User', user, 'email') or user).lower(), by=user)
    return {'state': 'asked'}


@frappe.whitelist(methods=['GET', 'POST'])
@quiet.call
def received(id=None):
    """The file of a "ready" mail's link, always as a download, for a signed-in colleague; the opening is recorded.
    By POST the id stands in no address. The page `/received-file` hands the file over itself.
    Refusals: not_available, not_signed_in, not_company, file_not_found, not_recipient, mailbox_unknown,
    in_archive, file_changed."""
    if not kept_files.openable():
        crash.refuse(asks.REFUSALS['not_available'], 'not_available', frappe.PermissionError)
    row, found = kept_files.open_file(id, crash.require_user())
    if not row:
        crash.refuse(asks.REFUSALS[found], found,
                     frappe.PermissionError if found in ('not_company', 'not_recipient')
                     else frappe.ValidationError if found == 'mailbox_unknown' else frappe.DoesNotExistError)
    from erpnext_drive_integrations.file_links import public
    # A download is a GET, and Frappe keeps what a GET wrote only when it is told to: the row of the trail must stay.
    frappe.db.commit()
    return public._file_response(found, row.get('file_name'), row.get('size'))


# ---------- the sender ----------

def _no(code, **more):
    return dict({'ok': False, 'code': code}, **more)


def _enter(token, what='look'):
    """The start of every step of a sender: the switch, the limit by address, the request, the limit by request (the
    link page's own numbers). Answers (request, None) or (None, refusal). A wrong link says nothing more."""
    if not feature_on():
        return None, _no('not_available')
    values = service.settings()
    address, _ = service._visitor()
    if not signup.count(f'file-request-{what}-address', address, service.HOUR, values[f'{what}s_per_address_hour']):
        return None, _no('rate_limited')
    token = rules.read_token(token)
    name = token and frappe.db.get_value(DOCTYPE, {'token_digest': _digest('token', token)}, 'name')
    if not name:
        return None, _no('link_not_found')
    if not signup.count(f'file-request-{what}-link', name, service.HOUR, values[f'{what}s_per_link_hour']):
        return None, _no('rate_limited')
    return name, None


def _over(doc, code):
    """A request that takes nothing any more. Whoever holds the link has our mail, which names the same person."""
    return _no(code, person=_name_of(doc.named))


def open_link(token=None):
    """The sender opened the address: a code goes to the address the request was made for, and to no other. Within a
    minute of the last one, or when an hour's codes are used up while one still counts, none is sent."""
    name, no = _enter(token)
    if no:
        return no
    doc, now, values = _lock(name), utc_now(), service.settings()
    problem = _problem(doc, now)
    kept_files.event(name, 'Link opened', problem or 'ok')
    if problem:
        return _over(doc, problem)
    good = bool(doc.code_digest) and now < get_datetime(doc.code_expires_at)
    if good and now < get_datetime(doc.code_sent_at) + timedelta(seconds=asks.RESEND_SECONDS):
        return {'ok': True}
    if not signup.count('file-request-code', name, service.HOUR, values['codes_per_link_hour']):
        return {'ok': True} if good else _no('rate_limited')
    # The code is written before it is mailed: sending commits, which frees the lock, and from then on a second call, a
    # locked or an ended request must find the truth. After it nothing is written over what others did meanwhile.
    value, minutes = rules.new_code(secrets.randbelow(1000000)), values['code_minutes']
    ours = _digest('code', name, value)
    doc.code_digest, doc.code_sent_at, doc.code_expires_at = ours, now, now + timedelta(minutes=minutes)
    kept_files.write(doc)
    try:
        request_mail.code(doc, value, minutes)
    except Exception as error:  # noqa: BLE001 - whatever the mail server said, no code is out
        quiet.log('File requests: the one-time code could not be mailed', error)
        doc = _lock(name)
        if doc.code_digest == ours:
            doc.code_digest = doc.code_sent_at = doc.code_expires_at = None
            kept_files.write(doc)
        kept_files.event(name, 'Refused', 'mail_failed')
        return _no('mail_failed')
    kept_files.event(name, 'Code sent')
    return {'ok': True}


def confirm(token=None, code=None):
    """The typed code. Right: `{ok: true, ticket, person, max_mb, part_bytes}`, and the code is used up. Wrong ones are
    counted over all codes of the request; the last allowed one locks it."""
    name, no = _enter(token, 'download')
    if no:
        return no
    doc, now = _lock(name), utc_now()
    problem = _problem(doc, now)
    if problem:
        return _over(doc, problem)
    typed = rules.read_code(code)
    if not doc.code_digest or not str(code or '').strip():
        problem = 'code_needed'
    elif now > get_datetime(doc.code_expires_at):
        problem = 'code_expired'
    elif not typed or not rules.same(_digest('code', name, typed), doc.code_digest):
        return _wrong_code(doc)
    if problem:
        kept_files.event(name, 'Refused', problem)
        return _no(problem)
    ticket = secrets.token_urlsafe(32)
    doc.code_digest = doc.code_expires_at = None
    doc.ticket_digest = _digest('ticket', name, ticket)
    doc.ticket_expires_at = now + timedelta(minutes=asks.UPLOAD_MINUTES)
    kept_files.write(doc)
    kept_files.remove(kept_files.place(name, '.part'))
    kept_files.event(name, 'Code right')
    return {'ok': True, 'ticket': ticket, 'person': _name_of(doc.named),
            'max_mb': _max_mb(), 'part_bytes': asks.PART_BYTES}


def _wrong_code(doc):
    doc.code_tries_used = int(doc.code_tries_used or 0) + 1
    if rules.tries_left(doc.code_tries_used, service.settings()['code_tries']):
        kept_files.write(doc)
        kept_files.event(doc.name, 'Wrong code', 'wrong_code')
        return _no('wrong_code')
    _close(doc, asks.LOCKED)
    kept_files.event(doc.name, 'Wrong code', 'link_locked')
    return _over(doc, 'link_locked')


def _close(doc, new_state):
    """A request that takes nothing any more keeps no code, no ticket and no half upload."""
    doc.state, doc.remind_utc = new_state, None
    doc.code_digest = doc.code_expires_at = doc.ticket_digest = doc.ticket_expires_at = None
    kept_files.write(doc)
    kept_files.remove(kept_files.place(doc.name, '.part'))


def _uploading(token, ticket):
    """The locked request of an upload that a right code opened. A ticket taken before the link's last minute may
    still finish. Answers (request, None) or (None, refusal)."""
    if not feature_on():
        return None, _no('not_available')
    token, ticket = rules.read_token(token), rules.read_token(ticket)
    name = token and frappe.db.get_value(DOCTYPE, {'token_digest': _digest('token', token)}, 'name')
    if not name:
        return None, _no('link_not_found')
    doc = _lock(name)
    if doc.waiting_name or doc.state != asks.ASKED:
        return None, _over(doc, 'link_used' if doc.waiting_name else asks.refusal(doc.state, None, None))
    if not ticket or not doc.ticket_digest or not rules.same(_digest('ticket', name, ticket), doc.ticket_digest) \
            or utc_now() > get_datetime(doc.ticket_expires_at):
        return None, _no('ticket_ended')
    return doc, None


def decline(token=None, ticket=None):
    """The sender will not send the file: the request ends, and each of ours reads it beside the mail and in the Desk's
    fixed place (`news`). Only with the ticket of a right code: our mail may have been forwarded, and whoever has only the
    link must not say no for the sender. Never by opening an address, which mail filters do by themselves."""
    doc, no = _uploading(token, ticket)
    if no:
        return no
    doc.unseen = doc.recipients
    _close(doc, asks.DECLINED)
    kept_files.event(doc.name, 'Declined')
    return {'ok': True, 'person': _name_of(doc.named)}


def _written(path, content, offset=0):
    """Our own private file, readable by this program only."""
    with open(os.open(path, os.O_RDWR | os.O_CREAT | getattr(os, 'O_BINARY', 0), 0o600), 'r+b') as out:
        out.truncate(offset)
        out.seek(offset)
        out.write(content)


def part(token=None, ticket=None, offset=None, content=b''):
    """One piece of the file, at `offset`. Answers `{ok: true, have}`, the bytes that have arrived."""
    doc, no = _uploading(token, ticket)
    if no:
        return no
    limit = _max_mb() * MB
    # Enough for a few new starts of the largest file, not for filling the network for an hour.
    if not signup.count('file-request-part', doc.name, service.HOUR, 5 * (limit // asks.PART_BYTES + 1)):
        return _no('rate_limited')
    if asks.number(offset) == 0 and _no_room():
        return _no('waiting_full')
    path = kept_files.place(doc.name, '.part', make=True)
    have = os.path.getsize(path) if os.path.exists(path) else 0
    offset = asks.number(offset)
    problem = asks.part_problem(have, offset, len(content), limit)
    if problem == 'file_too_large':
        kept_files.remove(path)
        kept_files.event(doc.name, 'Refused', problem)
        return _no(problem)
    if problem:
        return _no(problem, have=have)
    _written(path, content, offset)
    return {'ok': True, 'have': offset + len(content)}


def finish(token=None, ticket=None, name=None, size=None):
    """Everything is sent: first the trail says so, with the file's name and SHA-256, whatever becomes of it; then the
    file is checked. `{ok: true}` when it is taken (or waits for the scanner), or why not; a
    refused file is gone, and the sender may choose another while the ticket lasts. A virus is not named to the sender:
    the answer is that of a kind we do not take."""
    doc, no = _uploading(token, ticket)
    if no:
        return no
    path = kept_files.place(doc.name, '.part')
    have = os.path.getsize(path) if os.path.exists(path) else 0
    if not have or asks.number(size) != have:
        return _no('file_incomplete', have=have)
    clean, (sha256, size) = incoming.clean_name(name), incoming.fingerprint(path)
    kept_files.sync_file(path)
    _wait(doc, [(path, clean)], 'Uploaded')
    kept_files.event(doc.name, 'Uploaded', clean, sha256=sha256, size=size)
    frappe.db.commit()
    problem = _look_at_waiting(doc.name)
    if not problem or problem == incoming.NOT_SCANNED:
        return {'ok': True}
    return _no(problem if problem == 'waiting_full' else 'refused_kind')


# ---------- the file is here ----------

def _checked(path, name, run=None):
    try:
        return incoming.check(path, name, run)
    except OSError as error:
        quiet.log('File requests: a file could not be read', error)
        return incoming.Checked(incoming.NOT_SCANNED, '', None, 0)


def _take(doc, path, name, found, how, promised=False):
    """Keep a file that was checked (`found`) and is clean; tell our recipients of a kept file, and once of a virus.
    `promised`: it had to wait and the sender thinks it is here, so our recipients hear of any end. The file at `path` stays; the caller removes it."""
    if found.problem:
        virus = found.problem == incoming.INFECTED
        kept_files.event(doc.name, 'Virus' if virus else 'Refused', f'{found.problem}: {found.detail}',
                         sha256=found.sha256, size=found.size)
        if virus and (promised or not int(doc.virus_told or 0)):
            doc.virus_told = 1
            kept_files.write(doc)
            _tell(doc, asks.virus_text(name))
        elif promised and not virus:
            _tell(doc, asks.refused_text(name))
        return
    link = kept_files.keep(doc.name, path, name, found, how)
    if link:
        _tell(doc, asks.ready_text(name, kept_files.address(link)))


def _tell(doc, text):
    kept_files.event(doc.name, 'Told', str(request_mail.tell(doc, text)))


def _attached(name, mail, run):
    """The sender answered our request with the file itself. When the scanner could not be asked about one of the files, all
    of them wait like an upload. Answers whether that is dealt with: without room for them the mail waits where it is."""
    doc, limit, files = _lock(name), _max_mb() * MB, []
    if doc.waiting_name or doc.state != asks.ASKED:
        return True
    if _no_room() and not run.may_scan():
        return _held(doc)       # nothing is written or scanned only to be thrown away
    try:
        for number, attached in enumerate(mail.attached[:asks.ANSWER_FILES_MAX]):
            content = asks.content_of(attached)
            if not content:
                continue
            clean = incoming.clean_name(attached.name)
            if len(content) > limit:
                files.append((None, clean, incoming.Checked('file_too_large', '', None, len(content))))
                continue
            path = kept_files.place(doc.name, f'.mail{number}', make=True)
            files.append((path, clean, None))
            _written(path, content)
            files[-1] = (path, clean, _checked(path, clean, run))
        # With one unanswered the clean ones wait too: our people get one set of mails. A refused one is refused now.
        away = any(found.problem == incoming.NOT_SCANNED for _, _, found in files)
        waiting = [row for row in files if away and row[2].problem in (None, incoming.NOT_SCANNED)]
        size = sum(found.size for _, _, found in waiting)
        if waiting and (_no_room() or _waiting_bytes() + size > _waiting_max()):
            return _held(doc)
        for path, clean, found in files:
            kept_files.event(doc.name, 'Attached to an answer', clean, sha256=found.sha256, size=found.size)
            if not away or found.problem not in (None, incoming.NOT_SCANNED):
                _take(doc, path, clean, found, 'Attached to an answer')
        if waiting:
            _wait(doc, [row[:2] for row in waiting], 'Attached to an answer')
        if len(mail.attached) > asks.ANSWER_FILES_MAX:
            kept_files.event(doc.name, 'Refused', 'too_many_files')
        if waiting or any(not found.problem for _, _, found in files):
            _close(doc, asks.RECEIVED)
        return True
    finally:
        for path, _, _ in files:
            if path:
                kept_files.remove(path)


def _held(doc):
    """The mail stays in the mailbox with its file: no reminder, and the request must not end before the file is taken."""
    doc.remind_utc, doc.ends_utc = None, max(_ends(doc), utc_now() + timedelta(days=1))
    kept_files.write(doc)
    return False


# ---------- the jobs ----------

def _wait(doc, files, source):
    """Files ([(path, clean name)]) that wait for the scanner under the request's own name: locked, nobody can open them."""
    for (path, _), ending in zip(files, kept_files.WAITING):
        os.replace(path, kept_files.place(doc.name, ending))
    doc.waiting_name, doc.waiting_source = '\n'.join(name for _, name in files), source
    doc.waiting_since, doc.waiting_utc, doc.waiting_told = now_datetime(), utc_now(), 0
    kept_files.write(doc)


def _waiting(name, names):
    return [(kept_files.place(name, ending), one) for one, ending in zip((names or '').split('\n'), kept_files.WAITING)]


def _waiting_max():
    """How many bytes may wait for the scanner together: it can be away for days, and the disk must not fill."""
    return service.settings()['file_request_waiting_max_mb'] * MB


def _waiting_bytes():
    total = 0
    for row in frappe.get_all(DOCTYPE, filters={'waiting_name': ['is', 'set']}, fields=['name', 'waiting_name']):
        for path, _ in _waiting(row['name'], row['waiting_name']):
            try:
                total += os.path.getsize(path)
            except OSError:
                pass
    return total


def _no_room(own=0):
    """Whether nothing more may wait: there is no room for one more of the largest size. `own` bytes are not counted."""
    return _waiting_bytes() - own + _max_mb() * MB > _waiting_max()


def _look_at_waiting(name, run=None):
    """Check the waiting files of a request, by the upload itself or by the job. Answers why none was taken (`not_scanned`:
    they wait on, all of them, for as long as the scanner does not answer; `waiting_full`: no room to wait), or None. A
    file goes only when what became of it is saved."""
    doc = _lock(name)
    if not doc.waiting_name:        # the job was faster than the upload
        return None if doc.state == asks.RECEIVED else 'refused_kind'
    files, looked, full = _waiting(name, doc.waiting_name), [], False
    for path, file_name in files:
        found = _checked(path, file_name, run) if os.path.exists(path) else incoming.Checked('gone', '', None, 0)
        if found.problem == incoming.NOT_SCANNED:
            full = doc.state == asks.ASKED and _no_room(sum(os.path.getsize(p) for p, _ in files if os.path.exists(p)))
            if not full:
                if doc.state == asks.ASKED:
                    _close(doc, asks.RECEIVED)
                frappe.db.commit()
                return incoming.NOT_SCANNED
            break
        looked.append((path, file_name, found))
    promised = doc.state == asks.RECEIVED      # the sender was told that it was sent, so our people hear of any end
    if full:
        kept_files.event(name, 'Refused', 'waiting_full')
    else:
        for path, file_name, found in looked:
            if found.problem == 'gone':
                kept_files.event(name, 'Refused', 'gone')
                quiet.log('File requests: an uploaded file is missing')
                if promised:
                    _tell(doc, asks.refused_text(file_name))
            else:
                _take(doc, path, file_name, found, doc.waiting_source or 'Uploaded', promised)
    doc.waiting_name = doc.waiting_since = doc.waiting_utc = doc.waiting_source = None
    doc.waiting_told = 0
    clean = not full and any(not found.problem for _, _, found in looked)
    if clean and doc.state == asks.ASKED:
        _close(doc, asks.RECEIVED)
    elif not clean and doc.state == asks.RECEIVED:
        _close(doc, asks.REFUSED)       # the sender heard that it was sent; it is not here
    else:
        kept_files.write(doc)
    for path, _ in files:
        kept_files.remove_later(path)
    frappe.db.commit()
    return 'waiting_full' if full else None if clean else looked[0][2].problem


def scan_waiting(run=None):
    """Every minute: files that came while the scanner could not be asked, or whose check was cut off. One that fails
    stays for the next minute and stops no other; a scanner that is not there is asked once, not once for each file.
    After an hour our recipients and the administrators are told; no file goes because of the time."""
    if not feature_on():
        return
    run, names = run or incoming.Run(), frappe.get_all(DOCTYPE, filters={'waiting_name': ['is', 'set']}, pluck='name')
    random.shuffle(names)       # so that a file the scanner never answers about does not keep the others back
    alive = bool(names) and run.there
    if alive:
        for name in names:
            if not run.may_scan():
                break
            try:
                _look_at_waiting(name, run)
            except Exception as error:  # noqa: BLE001
                frappe.db.rollback()
                intake.log('File requests: an uploaded file could not be kept yet', error)
    late = frappe.get_all(DOCTYPE, filters={
        'waiting_name': ['is', 'set'], 'waiting_utc': ['<', utc_now() - timedelta(minutes=asks.WAITING_MINUTES)]},
        pluck='name')
    for name in late:
        try:
            _still_checking(name)
            frappe.db.commit()
        except Exception as error:  # noqa: BLE001
            frappe.db.rollback()
            intake.log('File requests: a notice could not be sent yet', error)
    # The scanner's own monitor (alert key `virus-scanner`) sees a scanner that is down, not an ERP that cannot reach it:
    # ours speaks only when that one does not, and only while the scanner really cannot be reached.
    unreachable = bool(late) and not alive
    if not unreachable or not intake.admins_know('virus-scanner'):
        intake.tell_admins('file-requests-scanner', unreachable, asks.UNREACHABLE, 'critical')
    if alive and late and run.failed:       # no alert has words for this
        intake.log('File requests: the virus scanner answers but did not check a waiting file', None)
    intake.tell_admins('file-requests-waiting-full', _no_room(), asks.NO_ROOM)


def _still_checking(name):
    """Our recipients hear once that the file came and is not checked yet."""
    doc = _lock(name)
    if doc.waiting_name and not int(doc.waiting_told or 0):
        doc.waiting_told = 1
        kept_files.write(doc)
        _tell(doc, asks.checking_text(doc.waiting_name.split('\n')))


def every_minute():
    run = incoming.Run()
    intake.poll(run)
    scan_waiting(run)
    remind()
    mail_arrivals.watch()


def sweep():
    """Hourly: requests past their time end, half uploads go, and what is as old as the mail archive keeps is removed."""
    if mail_arrivals.on():
        mail_arrivals.sweep()
        mail_queued.sweep()
    if not feature_on():
        if mail_arrivals.on():
            kept_files.forget_old(intake.keep_days(), now_datetime())
        return
    now = utc_now()
    for name in frappe.get_all(DOCTYPE, filters={'state': asks.ASKED, 'ends_utc': ['<', now]}, pluck='name'):
        doc = _lock(name)
        uploading = doc.ticket_expires_at and get_datetime(doc.ticket_expires_at) >= now
        if doc.state == asks.ASKED and not uploading and not doc.waiting_name:
            _close(doc, asks.ENDED)
            kept_files.event(name, 'Ended')
    kept_files.forget_old(intake.keep_days(), now_datetime())
