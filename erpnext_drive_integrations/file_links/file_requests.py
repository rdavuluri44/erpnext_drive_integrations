"""A sender uploads a file to us instead of behind an outside link (P397): the steps. The rules are in
`request_rules.py`, the arriving mails come from `intake.py`, the checks of a file are in `incoming.py`, the kept files
in `kept_files.py`, the mails in `request_mail.py`.

1. **A mail arrives** (`arrived`): one record for each mail with a link to a file-sharing service. A known sender is
   asked at once (`asks.automatic_problem` says who is not), everybody else when a person clicks (`ask`).
2. **The sender** opens our page: `open_link` mails a code to the sender's own address, `confirm` turns the right code
   into a ticket, `part` takes the pieces, `finish` checks the file.
3. **The file** is kept only when it is clean (`_take`), and each of our recipients of the first mail is told in a mail
   of their own. While the scanner cannot be asked, the file waits and is scanned later; nobody can open it.
4. Every step writes one row of the trail (File Request Event), which nothing changes. All is kept as long as mail.

The sender's steps answer `{ok: false, code}` instead of an error, so the row and the count of wrong codes stay.
Switch: `cloud_features.file_requests`, off unless true.
"""
import os
import secrets
import urllib.parse
from datetime import timedelta

import frappe
from frappe.utils import get_datetime, get_url, now_datetime

from erpnext_drive_integrations.file_links import (incoming, intake, kept_files, mail_rules, request_mail,
                                                   request_rules as asks, rules, service)
from erpnext_drive_integrations.phone_app import crash, signup

DOCTYPE = asks.DOCTYPE
MB = 1024 * 1024
STATE_FIELDS = ['name', 'state', 'checked', 'reason', 'noticed_at']


def feature_on():
    return (frappe.conf.get('cloud_features') or {}).get('file_requests') is True


def _digest(purpose, *values):
    return asks.digest(service.secret(), purpose, *values)


def _lock(name):
    return frappe.get_doc(DOCTYPE, name, for_update=True)


def _ends(doc):
    return get_datetime(doc.expires_at) if doc.expires_at else None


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


def arrived(mail, slips):
    """One arrived mail with the server's slips about it (several when it came in several deliveries). Answers whether
    it is dealt with; False keeps it for the next minute (the scanner could not be asked)."""
    domains = our_domains()
    people = list(dict.fromkeys(a for slip in slips for a in slip.to if asks.domain(a) in domains))
    if not people or any(slip.user for slip in slips):
        return True
    is_checked = all(asks.checked(slip, mail.sender) for slip in slips)
    answer = _answered(mail)
    if answer and is_checked and mail.attached and not _attached(answer, mail):
        return False
    if mail.links:
        _noticed(mail, people, is_checked, any(asks.spam(slip) for slip in slips), domains)
    return True


def _answered(mail):
    """The request this mail answers, when its own sender answers it."""
    for ident in mail.references:
        if ident.startswith(asks.REPLY_MARK):
            name = frappe.db.get_value(DOCTYPE, {'reply_id': ident, 'sender': mail.sender}, 'name')
            if name:
                return name
    return None


def _noticed(mail, people, is_checked, is_spam, domains):
    key = _digest('mail', mail.id, mail.sender)
    name = frappe.db.get_value(DOCTYPE, {'request_key': key}, 'name')
    if name:        # the same mail in a second delivery: its other recipients of ours
        doc = _lock(name)
        together = list(dict.fromkeys(_words(doc.recipients) + people))[:asks.RECIPIENTS_MAX]
        if together != _words(doc.recipients) and (is_checked or not int(doc.checked or 0)):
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
        'sender': mail.sender, 'recipients': '\n'.join(people),
        'named': next((a for a in mail.to + mail.cc if a in people), people[0]), 'links': '\n'.join(links),
        'checked': int(is_checked), 'known_sender': int(known), 'reason': problem or '', 'noticed_at': now,
        'automatic': 0, 'code_tries_used': 0, 'virus_told': 0}))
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
    now, days = now_datetime(), service.settings()['file_request_days']
    token = secrets.token_urlsafe(32)
    doc.state, doc.asked_at, doc.asked_by, doc.named = asks.ASKED, now, by, address
    doc.expires_at = now + timedelta(days=days)
    doc.token_digest = _digest('token', token)
    doc.reply_id = f'{asks.REPLY_MARK}{secrets.token_hex(16)}@{urllib.parse.urlsplit(get_url()).hostname}'
    kept_files.write(doc)
    request_mail.ask(doc, _name_of(address), address, asks.address_of(get_url(), token), doc.expires_at)
    kept_files.event(doc.name, 'Request sent', 'automatic' if doc.automatic else 'asked by a person', by=by)


# ---------- the person, beside the mail ----------

def _colleague():
    if not feature_on():
        crash.refuse(asks.REFUSALS['not_available'], 'not_available', frappe.PermissionError)
    user = crash.require_user()
    if not kept_files.colleague(user):
        crash.refuse(asks.REFUSALS['not_company'], 'not_company', frappe.PermissionError)
    return user


def _of_mail(message_id, link=None):
    """The noticed mail with this Message-ID. Only somebody who has the mail knows it; nothing about the sender or the
    other recipients is ever answered. Several senders with one Message-ID: a checked one first, then the oldest."""
    if link and not asks.file_host(link, asks.file_hosts()):
        return None         # another link in the same mail
    ident = asks.mail_id(message_id)
    rows = ident and frappe.get_all(DOCTYPE, filters={'mail_key': _digest('mail', ident)}, fields=STATE_FIELDS)
    rows = [row for row in rows or [] if row['reason'] not in asks.NEVER_ASKED]
    return min(rows, key=lambda r: (not int(r['checked'] or 0), get_datetime(r['noticed_at']), r['name']), default=None)


@frappe.whitelist(methods=['GET', 'POST'])
def state(message_id=None):
    """`{state}`: `not_a_file_link`, `not_asked`, `asked`, `received`, `ended` (the sender did not upload in time)."""
    _colleague()
    row = _of_mail(message_id)
    if not row:
        return {'state': 'not_a_file_link'}
    return {'state': {asks.NOTICED: 'not_asked', asks.ASKED: 'asked', asks.RECEIVED: 'received'}.get(row['state'],
                                                                                                   'ended')}


@frappe.whitelist(methods=['POST'])
def ask(message_id=None, confirmed=None, link=None):
    """After a click on a file link: `{state}`: `asked`, `asked_before`, `confirm` (an unknown sender: ask the person,
    then call again with `confirmed`), `not_a_file_link`. `link`: the clicked one, so an ordinary link in the same
    mail is told apart; only its form is looked at, it is neither opened nor kept. One request for each mail, whoever clicks."""
    user = _colleague()
    row = _of_mail(message_id, link)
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


@frappe.whitelist(methods=['GET'])
def received(id=None):
    """The file of a "ready" mail's link, always as a download, for a signed-in colleague; the opening is recorded.
    Refusals: not_available, not_signed_in, not_company, file_not_found, in_archive, file_changed."""
    if not feature_on():
        crash.refuse(asks.REFUSALS['not_available'], 'not_available', frappe.PermissionError)
    row, found = kept_files.open_file(id, crash.require_user())
    if not row:
        crash.refuse(asks.REFUSALS[found], found,
                     frappe.PermissionError if found == 'not_company' else frappe.DoesNotExistError)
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
    doc, now, values = _lock(name), now_datetime(), service.settings()
    problem = asks.refusal(doc.state, _ends(doc), now)
    kept_files.event(name, 'Link opened', problem or 'ok')
    if problem:
        return _over(doc, problem)
    good = bool(doc.code_digest) and now < get_datetime(doc.code_expires_at)
    if good and now < get_datetime(doc.code_sent_at) + timedelta(seconds=asks.RESEND_SECONDS):
        return {'ok': True}
    if not signup.count('file-request-code', name, service.HOUR, values['codes_per_link_hour']):
        return {'ok': True} if good else _no('rate_limited')
    value, minutes = rules.new_code(secrets.randbelow(1000000)), values['code_minutes']
    try:
        request_mail.code(doc, value, minutes)
    except Exception:  # noqa: BLE001 - whatever the mail server said, no code is out
        frappe.log_error(title='File requests: the one-time code could not be mailed')
        kept_files.event(name, 'Refused', 'mail_failed')
        return _no('mail_failed')
    doc.code_digest, doc.code_sent_at = _digest('code', name, value), now
    doc.code_expires_at = now + timedelta(minutes=minutes)
    kept_files.write(doc)
    kept_files.event(name, 'Code sent')
    return {'ok': True}


def confirm(token=None, code=None):
    """The typed code. Right: `{ok: true, ticket, person, max_mb, part_bytes}`, and the code is used up. Wrong ones are
    counted over all codes of the request; the last allowed one locks it."""
    name, no = _enter(token, 'download')
    if no:
        return no
    doc, now = _lock(name), now_datetime()
    problem = asks.refusal(doc.state, _ends(doc), now)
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
            'max_mb': service.settings()['file_request_max_mb'], 'part_bytes': asks.PART_BYTES}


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
    doc.state = new_state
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
    if doc.state != asks.ASKED:
        return None, _over(doc, asks.refusal(doc.state, None, None))
    if not ticket or not doc.ticket_digest or not rules.same(_digest('ticket', name, ticket), doc.ticket_digest) \
            or now_datetime() > get_datetime(doc.ticket_expires_at):
        return None, _no('ticket_ended')
    return doc, None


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
    limit = service.settings()['file_request_max_mb'] * MB
    # Enough for a few new starts of the largest file, not for filling the network for an hour.
    if not signup.count('file-request-part', doc.name, service.HOUR, 5 * (limit // asks.PART_BYTES + 1)):
        return _no('rate_limited')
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
    """Everything is sent: check the file. `{ok: true}` when it is taken (or waits for the scanner), or why not; a
    refused file is gone, and the sender may choose another while the ticket lasts. A virus is not named to the sender:
    the answer is that of a kind we do not take."""
    doc, no = _uploading(token, ticket)
    if no:
        return no
    path = kept_files.place(doc.name, '.part')
    have = os.path.getsize(path) if os.path.exists(path) else 0
    if not have or asks.number(size) != have:
        return _no('file_incomplete', have=have)
    clean = incoming.clean_name(name)
    problem = _take(doc, path, clean, 'Uploaded')
    if problem == incoming.NOT_SCANNED:
        os.replace(path, kept_files.place(doc.name, '.wait'))
        doc.waiting_name, doc.waiting_since = clean, now_datetime()
        problem = None
    if problem:
        return _no('refused_kind')
    _close(doc, asks.RECEIVED)
    return {'ok': True}


# ---------- the file is here ----------

def _take(doc, path, name, how):
    """Check one file and keep it when it is clean; tell our recipients of a kept file, and once of a virus. Answers
    the problem or None. The file at `path` is gone afterwards, unless the scanner could not be asked."""
    try:
        found = incoming.check(path, name)
    except OSError:
        frappe.log_error(title='File requests: a file could not be read')
        return incoming.NOT_SCANNED
    if found.problem == incoming.NOT_SCANNED:
        return found.problem
    kept_files.event(doc.name, how, name, sha256=found.sha256, size=found.size)
    if found.problem:
        kept_files.remove(path)
        virus = found.problem == incoming.INFECTED
        kept_files.event(doc.name, 'Virus' if virus else 'Refused', f'{found.problem}: {found.detail}',
                         sha256=found.sha256, size=found.size)
        if virus and not int(doc.virus_told or 0):
            doc.virus_told = 1
            kept_files.write(doc)
            _tell(doc, asks.virus_text(name))
        return found.problem
    file = kept_files.keep(doc.name, path, name, found, how)
    if file:
        _tell(doc, asks.ready_text(name, kept_files.address(file)))
    return None


def _tell(doc, text):
    kept_files.event(doc.name, 'Told', str(request_mail.tell(doc, text)))


def _attached(name, mail):
    """The sender answered our request with the file itself. Answers whether every attached file is dealt with."""
    doc, waits, kept = _lock(name), False, False
    if doc.state not in (asks.ASKED, asks.RECEIVED):
        return True
    limit = service.settings()['file_request_max_mb'] * MB
    for number, attached in enumerate(mail.attached):
        content = asks.content_of(attached)
        if not content or len(content) > limit:
            continue
        path = kept_files.place(doc.name, f'.mail{number}', make=True)
        _written(path, content)
        problem = _take(doc, path, incoming.clean_name(attached.name), 'Attached to an answer')
        kept_files.remove(path)
        waits = waits or problem == incoming.NOT_SCANNED
        kept = kept or not problem
    if kept and doc.state == asks.ASKED:
        _close(doc, asks.RECEIVED)
    return not waits


# ---------- the jobs ----------

def scan_waiting():
    """Every minute: files that came while the scanner could not be asked. After a day without an answer the file goes
    and the administrators' error log says so."""
    if not feature_on():
        return
    for name in frappe.get_all(DOCTYPE, filters={'waiting_name': ['is', 'set']}, pluck='name'):
        doc = _lock(name)
        if not doc.waiting_name:
            continue
        path = kept_files.place(name, '.wait')
        problem = _take(doc, path, doc.waiting_name, 'Uploaded') if os.path.exists(path) else 'gone'
        if problem == incoming.NOT_SCANNED and now_datetime() - get_datetime(doc.waiting_since) < intake.RETRY_FOR:
            continue
        if problem in (incoming.NOT_SCANNED, 'gone'):
            kept_files.remove(path)
            kept_files.event(name, 'Refused', problem)
            frappe.log_error(title='File requests: an uploaded file could not be scanned for a day; it is gone')
        doc.waiting_name = doc.waiting_since = None
        kept_files.write(doc)
        frappe.db.commit()


def every_minute():
    intake.poll()
    scan_waiting()


def sweep():
    """Hourly: requests past their time end, half uploads go, and what is as old as the mail archive keeps is removed."""
    if not feature_on():
        return
    now = now_datetime()
    for name in frappe.get_all(DOCTYPE, filters={'state': asks.ASKED, 'expires_at': ['<', now]}, pluck='name'):
        doc = _lock(name)
        uploading = doc.ticket_expires_at and get_datetime(doc.ticket_expires_at) >= now
        if doc.state == asks.ASKED and not uploading:
            _close(doc, asks.ENDED)
            kept_files.event(name, 'Ended')
    kept_files.forget_old(intake.keep_days(), now)
