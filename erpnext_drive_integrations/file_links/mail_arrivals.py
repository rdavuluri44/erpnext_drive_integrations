"""The files of a mail that arrives are kept here, and the mail has a link for each (P17): the calls of the mail server's
filter (`integrations/mail/filter/`), signed (`mail_calls.py`).

* `part` and `finish`: the filter hands over a mail's files before the mail is delivered. Each is looked at like a file
  a sender uploads (`incoming.check`): a clean one is kept (`kept_files.keep`) and answered with its address; a program,
  a file with macros or a locked archive is not taken and stays in the mail, as before. A virus refuses the mail. While
  the scanner does not answer the sender's server tries again.
* The mail's record is a File Request in the state `Arrived`: sender, Message-ID and all recipients, no subject and no
  text. Nobody was asked for anything, and none of the steps of a request finds it.
* `beat`: every half minute the filter says that it is there and gets the switches (File Link Settings). It also tells
  which links went on in passing mails: such a file is kept until the end of the last mail that has its link.
* **Who opens a file** is asked at every opening (`may_open`): any signed-in colleague with the link (owner, 26 December
  2026). Two settings make it stricter: for every mail, or for the mails that came to a list of mailboxes (empty at first).
"""
import base64
import binascii
import os
import re
import time

import frappe
from frappe.utils import now_datetime

from erpnext_drive_integrations.file_links import (incoming, intake, kept_files, mail_calls, request_rules as asks, rules,
                                                   service)

SWITCHES = {'take_files': 'mail_take_files', 'put_links': 'mail_put_links', 'refuse_files': 'mail_refuse_files',
            'check_inside_links': 'mail_check_inside_links', 'refuse_programs': 'mail_refuse_programs'}
FILE_MAX = 110 * 1024 * 1024
FILES_MAX = 60
FORWARDED_MAX = 1000
SILENT_SECONDS = 180            # the filter speaks every 30 seconds
HALF_HOURS = 24                 # a handed-over file whose mail never came is removed after so long
SEEN = 'mail-files-filter-seen'
CALL_LEAST = 64 * 1024          # what the smallest call counts for in the hour's limit
GUIDE = 'docs/guides/files-in-mail.md'
SILENT = 'Mails with files are waiting. The mail filter for files does not answer.'
SILENT_OFF = 'The mail filter for files does not answer.'       # every switch is off: no mail waits
UNREACHABLE = 'New mails are waiting. The mail server cannot reach one of its filters.'


def on():
    """Whether this site has the mail server's filter at all. Then its files open, whatever other switches say."""
    return bool(mail_calls.config().get('signature_key_file'))


def switches():
    values = service.settings()
    found = {name: bool(values[key]) for name, key in SWITCHES.items()}
    if not _domains():      # without our own domains nobody can tell who is outside
        found.update(refuse_files=False, check_inside_links=False)
    return found


def _domains():
    from erpnext_drive_integrations.file_links import file_requests
    return sorted(file_requests.our_domains())


# ---------- the filter's calls ----------

@frappe.whitelist(allow_guest=True, methods=['POST'])
def beat():
    return mail_calls.answer(_beat)


@frappe.whitelist(allow_guest=True, methods=['POST'])
def part():
    return mail_calls.answer(_part)


@frappe.whitelist(allow_guest=True, methods=['POST'])
def finish():
    return mail_calls.answer(_finish)


def _beat(question):
    again = set()
    for number, row in enumerate(question.get('carried') or []):
        for digest in row.get('links') or []:
            try:        # each by itself: one that fails stops neither the others nor the switches
                _carried(str(digest), row)
                frappe.db.commit()
            except Exception as error:  # noqa: BLE001
                frappe.db.rollback()
                again.add(number)
                mail_calls.log('a link that went on could not be noted', error)
    frappe.cache.set_value(SEEN, int(time.time()))
    return {'ok': True, 'switches': switches(), 'domains': _domains(),
            'picture_kb': service.settings()['mail_picture_max_kb'], 'again': sorted(again)}


def _addresses(values):
    found = [str(v).strip().lower() for v in values]
    return list(dict.fromkeys(v for v in found if rules.EMAIL.fullmatch(v)))


def _carried(digest, row):
    """A kept file's link went on in another mail: the file is kept as long as that mail. Whoever forwards a file decides
    to share it, so the new recipients may open it too; but only if the sender may open it now. Else somebody who has left a
    strict mailbox could mail an old link to themselves and be let in again. A mail from outside shares nothing."""
    found = frappe.db.get_value(asks.KEPT, {'link_digest': digest}, 'name')
    if not found:
        return
    doc = frappe.get_doc(asks.KEPT, found, for_update=True)
    doc.last_mailed_at = now_datetime()
    have = (doc.get('forwarded_to') or '').split()
    ours = set(_domains())
    more = [a for a in _addresses(row.get('recipients') or []) if a not in have and asks.domain(a) in ours]
    if more and _account_may(doc, str(row.get('by') or '').strip().lower()):
        doc.forwarded_to = '\n'.join((have + more)[:FORWARDED_MAX])
    kept_files.write(doc)


def _account_may(row, account):
    """Whether the mail account that sent the mail may open the file: as one of its mailboxes, or as its person."""
    if not account:
        return False
    if account in _got(row):
        return True
    logins = frappe.conf.get('cloud_mail_logins') or {}
    people = [user for user, login in logins.items() if str(login).lower() == account]
    own = frappe.db.get_value('User', {'email': account}, 'name')
    if own and not logins.get(own):
        people.append(own)
    return any(kept_files.colleague(user) and may_open(row, user) for user in people)


def _half(question, number, make=False):
    upload = str(question.get('upload') or '')
    if not re.fullmatch(r'[0-9a-f]{32}', upload) or type(number) is not int or not 0 <= number < FILES_MAX:
        raise ValueError('upload')
    return kept_files.place(f'{upload}-{number}', '.mail', make=make)


def _within_the_hour(size):
    """Whether so much more may be handed over in this hour. A stolen key cannot fill the disk."""
    key = frappe.cache.make_key(f'mail-files-hour:{int(time.time()) // 3600}')
    pipe = frappe.cache.pipeline()
    pipe.incrby(key, max(size, CALL_LEAST))
    pipe.expire(key, 7200)
    return int(pipe.execute()[0]) <= service.settings()['mail_files_gb_hour'] << 30


def _part(question):
    if not _within_the_hour(len(str(question.get('data') or '')) * 3 // 4):
        mail_calls.log('more files than one hour may have; mails keep theirs until the next hour')
        return {'ok': False, 'code': 'limit', 'retry': True}
    path, start = _half(question, question.get('number'), make=True), question.get('start')
    try:
        data = base64.b64decode(str(question.get('data') or ''), validate=True)
    except (binascii.Error, ValueError):
        raise ValueError('data') from None
    if type(start) is not int or not data or start + len(data) > FILE_MAX:
        raise ValueError('start')
    how = os.O_WRONLY | getattr(os, 'O_BINARY', 0) | (os.O_CREAT | os.O_EXCL if start == 0 else os.O_APPEND)
    with open(os.open(path, how, 0o600), 'wb' if start == 0 else 'ab') as out:
        if start and os.fstat(out.fileno()).st_size != start:
            raise ValueError('start')
        out.write(data)
    return {'ok': True}


def _finish(question):
    files = question.get('files')
    if not isinstance(files, list) or not 0 < len(files) <= FILES_MAX:
        raise ValueError('files')
    paths = {row['number']: _half(question, row['number']) for row in files}
    try:
        return _keep(question, files, paths)
    finally:
        for path in paths.values():
            kept_files.remove(path)


def _keep(question, files, paths):
    clean, left = [], []
    for row in files:
        path, name = paths[row['number']], incoming.clean_name(row.get('name'))
        if incoming.fingerprint(path) != (row.get('sha256'), row.get('size')):
            raise ValueError('file')
        if row['size'] > incoming.ENTRY_MAX:
            left.append(row['number'])
            continue
        found = incoming.check(path, name)
        if found.problem == 'infected':
            return {'ok': False, 'code': 'infected', 'retry': False}
        if found.problem == incoming.NOT_SCANNED:
            return dict(mail_calls.BUSY)
        if found.problem == 'refused_kind' and service.settings()['mail_refuse_programs']:
            return {'ok': False, 'code': 'program', 'retry': False}
        if found.problem:
            left.append(row['number'])
        else:
            clean.append((row['number'], path, name, found))
    answers = [{'number': number, 'address': None} for number in left]
    if clean:
        sender = str(question.get('from') or '').strip().lower()
        mail = kept_files.write(frappe.get_doc({
            'doctype': asks.DOCTYPE, 'state': asks.ARRIVED, 'noticed_at': now_datetime(),
            'sender': sender[:140] if rules.EMAIL.fullmatch(sender) else '',
            'mail_id': str(question.get('message_id') or '')[:140],
            'recipients': '\n'.join(_addresses(question.get('recipients') or [])[:asks.RECIPIENTS_MAX])}))
        links = {}
        for number, path, name, found in clean:
            # The same file twice in one mail is kept once, and both places have its link.
            link = kept_files.keep(mail.name, path, name, found, 'A mail') or links[found.sha256]
            links[found.sha256] = link
            answers.append({'number': number, 'address': kept_files.address(link), 'name': name})
    return {'ok': True, 'files': answers}


# ---------- opening ----------

def _got(row):
    """The addresses that got this file: the mail's own recipients, and those it was sent on to."""
    first = frappe.db.get_value(asks.DOCTYPE, row.get('request'), 'recipients')
    return {*(first or '').split(), *(row.get('forwarded_to') or '').split()}


def may_open(row, user):
    """Whether this colleague may open this kept file now. The rule in force: anyone signed in who has the link. Stricter
    by two settings: `mail_files_open_for` (1: every mail) and `mail_strict_mailboxes` (mails that came to one of these).
    Then only who got it: at their own address, through a mailbox they have now, or because somebody who could open it sent
    it on. When nobody can say which mailboxes a person has, only their own address counts."""
    values = service.settings()
    strict = set(rules.lines(values['mail_strict_mailboxes'].lower()))
    if not values['mail_files_open_for'] and not strict:
        return True
    mail = frappe.db.get_value(asks.DOCTYPE, row.get('request'), ['state', 'recipients'], as_dict=True)
    if not mail or mail.get('state') != asks.ARRIVED:
        return True
    if not values['mail_files_open_for'] and not strict & set((mail.get('recipients') or '').split()):
        return True
    got = _got(row)
    if {str(user).lower(), str(frappe.db.get_value('User', user, 'email') or user).lower()} & got:
        return True
    from erpnext_drive_integrations.custom_hr import mail_reach
    return bool({str(a).lower() for a in mail_reach.reach(user) or ()} & got)


# ---------- the jobs ----------

def watch():
    """Every minute: the administrators hear within minutes that mails are waiting, and that they go again."""
    from erpnext_drive_integrations.file_links import mail_queued
    if not on():
        return
    now, seen = int(time.time()), frappe.cache.get_value(SEEN)
    if not seen:        # a cache that was emptied, or the first minute
        frappe.cache.set_value(SEEN, now)
        seen = now
    waiting = any(switches().values())
    intake.tell_admins('mail-files-filter', now - int(seen) > SILENT_SECONDS, SILENT if waiting else SILENT_OFF,
                       'critical' if waiting else 'warning', GUIDE)
    intake.tell_admins('mail-files-server', mail_queued.trouble(now), UNREACHABLE, 'critical', GUIDE)


def sweep():
    """Hourly: what was handed over for a mail that never came goes."""
    folder = os.path.dirname(kept_files.place('none', '.mail'))
    if not on() or not os.path.isdir(folder):
        return
    for name in os.listdir(folder):
        path = os.path.join(folder, name)
        if name.endswith('.mail') and time.time() - os.path.getmtime(path) > HALF_HOURS * 3600:
            kept_files.remove(path)
