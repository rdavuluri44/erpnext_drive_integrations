"""The files of a mail that arrives are kept here, and the mail has a link for each (P17): the calls of the mail server's
filter (`integrations/mail/filter/`), signed (`mail_calls.py`).

* `part` and `finish`: the filter hands over a mail's files before the mail is delivered. Each is looked at like a file
  a sender uploads (`incoming.check`): a clean one is kept (`kept_files.keep`) and answered with its address; what that check does
  not take stays in the mail, as before. A virus refuses the mail. While the scanner does not answer the sender's server tries again.
  A file that the table refuses for mail (`rule_table.py`) refuses the mail too. The filter finds it by itself with the same rules
  (`file_rule.py`); it comes with `refused` (the kind) and `program` (what it is), only so that a virus gets its own answer, and is not kept.
* The mail's record is a File Request in the state `Arrived`: sender, Message-ID and all recipients, no subject and no
  text. Nobody was asked for anything, and none of the steps of a request finds it.
* `beat`: every half minute the filter says that it is there and gets the switches (File Link Settings). It also tells
  which links went on in passing mails: such a file is kept until the end of the last mail that has its link.
* **Who opens a file** is asked at every opening, for every file that travels by mail: `who_opens.py`.
"""
import base64
import binascii
import json
import os
import random
import re
import time

import frappe
from frappe.utils import now_datetime

from erpnext_drive_integrations.file_links import (file_rule, incoming, inside_mail, intake, kept_files, mail_boxes, mail_calls, quiet, request_rules as asks,
                                                   rule_table, rules, service, who_opens)

SWITCHES = {'take_files': 'mail_take_files', 'put_links': 'mail_put_links', 'refuse_files': 'mail_refuse_files',
            'check_inside_links': 'mail_check_inside_links',
            'refuse_files_inside': 'mail_refuse_files_inside', 'inside_mail': 'inside_mail_on'}
FILE_MAX = 110 * 1024 * 1024
FILES_MAX = 60
SETTLED_AT_ONCE = 200
UNKNOWN_FROM, UNKNOWN_SECONDS = 'mail-files-boxes-unknown-from', 300
SILENT_SECONDS = 180            # the filter speaks every 30 seconds
HALF_HOURS = 24                 # a handed-over file whose mail never came is removed after so long
SEEN = 'mail-files-filter-seen'
UNREAD, UNREAD_KINDS, UNREAD_SECONDS = 'mail-files-unread', ('left_unread', 'left_slow', 'left_busy', 'left_error', 'left_large', 'left_partly'), 24 * 3600      # told until a day has passed without one
CALL_LEAST = 64 * 1024          # what the smallest call counts for in the hour's limit
GUIDE = 'docs/guides/files-in-mail.md'
SILENT = 'Mails with files are waiting. The mail filter for files does not answer.'
SILENT_OFF = 'The mail filter for files does not answer.'       # every switch is off: no mail waits
NO_MAILBOXES = 'Received files do not open for everyone. The mail server does not say who has which mailbox.'
NO_BIRTH = 'Received files do not open for some people. Their mail accounts have no creation date.'
WHICH = 'bench --site <site> execute erpnext_drive_integrations.file_links.mail_boxes.without_a_birth'
UNSEEN = 'Some mails were not checked.'
UNREACHABLE = 'New mails are waiting. The mail server cannot reach one of its filters.'


def on():
    """Whether this site has the mail server's filter at all. Then its files open, whatever other switches say."""
    return bool(mail_calls.config().get('signature_key_file'))


def switches():
    values = service.settings()
    found = {name: bool(values[key]) for name, key in SWITCHES.items()}
    if not _domains():      # without our own domains nobody can tell who is outside
        found.update(refuse_files=False, check_inside_links=False, refuse_files_inside=False)
    found['inside_mail'] = inside_mail.on(values)
    return found


def _domains():
    from erpnext_drive_integrations.file_links import file_requests
    return sorted(file_requests.our_domains())


# ---------- the filter's calls ----------

@frappe.whitelist(allow_guest=True, methods=['POST'])
@quiet.call
def beat():
    return mail_calls.answer(_beat)


@frappe.whitelist(allow_guest=True, methods=['POST'])
@quiet.call
def part():
    return mail_calls.answer(_part)


@frappe.whitelist(allow_guest=True, methods=['POST'])
@quiet.call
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
    try:
        inside_mail.note(question.get('counts'))
        frappe.db.commit()
    except Exception as error:  # noqa: BLE001 - a number lost stops no switch
        frappe.db.rollback()
        mail_calls.log('the numbers of a day could not be kept', error)
    frappe.cache.set_value(SEEN, int(time.time()))
    counts = question.get('counts')
    if isinstance(counts, dict) and any(type(counts.get(kind)) is int and counts[kind] > 0 for kind in UNREAD_KINDS):
        frappe.cache.set_value(UNREAD, int(time.time()))
    values, table = service.settings(), rule_table.settings()
    no = rule_table.refused('mail', table)
    # `refuse_programs` is for a filter from before the table.
    return {'ok': True, 'switches': {**switches(), 'refuse_programs': file_rule.PROGRAM in no}, 'refused': sorted(no), 'more': rule_table.more(table), 'domains': _domains(), 'picture_kb': values['mail_picture_max_kb'],
            'may_attach': rules.lines(values['mail_may_attach']), 'again': sorted(again)}


def _addresses(values):
    found = [str(v).strip().lower() for v in values]
    return list(dict.fromkeys(v for v in found if rules.EMAIL.fullmatch(v)))


def _carried(digest, row):
    """A link went on in another mail: who sends a file on shares it (`who_opens.sent_on`). A mail from outside shares nothing."""
    who_opens.sent_on(digest, _addresses(row.get('recipients') or []), str(row.get('by') or '').strip().lower(),
                      digest in (row.get('quoted') or []))


def settle():
    """Every minute: addresses that got a file become mailboxes, while the address still means the same one. For every file that
    travels by mail, also on a site without the mail server's filter."""
    rows = []
    for kind in (asks.DOCTYPE, asks.KEPT, rules.DOCTYPE):
        names = frappe.get_all(kind, filters={'boxes_wait': 1}, pluck='name')
        # Any of them: some wait for an account that is not known well enough, and must not hold up the others.
        rows += [(kind, name) for name in random.sample(names, min(len(names), SETTLED_AT_ONCE))]
    known = True
    # Asked for also when nothing waits: with this login gone, no file opens for anybody, and somebody must hear of it.
    if rows or kept_files.openable() or service.settings()['mail_put_links']:
        try:
            found = mail_boxes.directory()
            known, unborn = found.complete, len(found.unborn_ids)
            intake.tell_admins('mail-files-no-birth', bool(unborn), NO_BIRTH, 'warning', f'Mail accounts: {unborn}\nTheir names, on the server: {WHICH}\n{GUIDE}')
            for kind, name in rows:
                _settle(kind, name, found)
        except mail_boxes.Unknown:
            known = False
    _tell_unknown(known)


def _settle(kind, name, found):
    try:
        doc = frappe.get_doc(kind, name, for_update=True)
        was = mail_boxes.read(doc.get('boxes'))
        kept = who_opens.settled(doc, was, found)
        if kept != was or not kept['wait']:
            who_opens.keep(doc, kept)
        frappe.db.commit()
    except Exception as error:  # noqa: BLE001 - one that fails does not stop the others
        frappe.db.rollback()
        mail_calls.log('the mailboxes of a file could not be noted', error)


def _tell_unknown(known):
    now, since = int(time.time()), frappe.cache.get_value(UNKNOWN_FROM)
    if known:
        frappe.cache.delete_value(UNKNOWN_FROM)
    elif not since:
        frappe.cache.set_value(UNKNOWN_FROM, now)
    intake.tell_admins('mail-files-boxes', bool(not known and since and now - int(since) > UNKNOWN_SECONDS), NO_MAILBOXES,
                       'critical', GUIDE)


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


def _virus(path, size):
    """The answer when this file has a virus or the scanner does not say; None when the mail goes on."""
    said = incoming.scan(path)[0] if size <= incoming.ENTRY_MAX else incoming.CLEAN
    if said == incoming.INFECTED:
        return {'ok': False, 'code': 'infected', 'retry': False}
    return dict(mail_calls.BUSY) if said == incoming.NOT_SCANNED else None


def _keep(question, files, paths):
    clean, left, refused = [], [], []
    for row in files:
        path, name = paths[row['number']], incoming.clean_name(row.get('name'))
        if incoming.fingerprint(path) != (row.get('sha256'), row.get('size')):
            raise ValueError('file')
        if row.get('program'):      # a filter from before the table knows programs only and says no kind
            no = file_rule.Found(row.get('refused') if row.get('refused') in file_rule.KINDS else file_rule.PROGRAM, row['program'])
        else:
            try:
                with open(path, 'rb') as stream:
                    no = rule_table.look('mail', stream, name)
            except file_rule.Unchecked:         # not kept: it stays in its mail, when it has no virus
                if said := _virus(path, row['size']):
                    return said
                left.append(row['number'])
                continue
        if no:
            refused.append((no, path, row['size']))
            continue
        if row['size'] > incoming.ENTRY_MAX:
            left.append(row['number'])
            continue
        found = incoming.check(path, name)
        if found.problem == 'infected':
            return {'ok': False, 'code': 'infected', 'retry': False}
        if found.problem == incoming.NOT_SCANNED:
            return dict(mail_calls.BUSY)
        if found.problem:
            left.append(row['number'])
        else:
            clean.append((row['number'], path, name, found))
    for _, path, size in refused:          # a virus has its own answer, and it comes first
        if said := _virus(path, size):
            return said
    if refused:
        return {'ok': False, 'code': refused[0][0].kind, 'kind': str(refused[0][0].detail), 'retry': False}
    answers = [{'number': number, 'address': None} for number in left]
    if clean:
        sender = str(question.get('from') or '').strip().lower()
        mail = kept_files.write(frappe.get_doc({
            'doctype': asks.DOCTYPE, 'state': asks.ARRIVED, 'noticed_at': now_datetime(),
            'sender': sender[:140] if rules.EMAIL.fullmatch(sender) else '',
            'mail_id': str(question.get('message_id') or '')[:140],
            'recipients': '\n'.join(people := _addresses(question.get('recipients') or [])[:asks.RECIPIENTS_MAX]),
            'boxes': mail_boxes.fresh(people, time.time()), 'boxes_wait': 1, 'archived': 0, 'archive_missing': 0, 'archive_closed': 0}))
        links = {}
        for number, path, name, found in clean:
            # The same file twice in one mail is kept once, and both places have its link.
            link = kept_files.keep(mail.name, path, name, found, 'A mail') or links[found.sha256]
            links[found.sha256] = link
            answers.append({'number': number, 'address': kept_files.address(link), 'name': name})
    return {'ok': True, 'files': answers}


# ---------- the jobs ----------

def watch():
    """Every minute: the administrators hear within minutes that mails are waiting, and that they go again."""
    from erpnext_drive_integrations.file_links import mail_queued
    if kept_files.openable() or service.feature_on():
        settle()
    if not on():
        return
    now, seen = int(time.time()), frappe.cache.get_value(SEEN)
    if not seen:        # a cache that was emptied, or the first minute
        frappe.cache.set_value(SEEN, now)
        seen = now
    waiting = any(switches().values())
    intake.tell_admins('mail-files-filter', now - int(seen) > SILENT_SECONDS, SILENT if waiting else SILENT_OFF,
                       'critical' if waiting else 'warning', GUIDE)
    intake.tell_admins('mail-files-unread', now - int(frappe.cache.get_value(UNREAD) or 0) < UNREAD_SECONDS, UNSEEN, 'warning', GUIDE)
    intake.tell_admins('mail-files-server', mail_queued.trouble(now), UNREACHABLE, 'critical', GUIDE)


def sweep():
    """Hourly: what was handed over for a mail that never came goes, and whether the archive has the mails is told."""
    from erpnext_drive_integrations.file_links import mail_archive
    if on():
        mail_archive.watch()
    folder = os.path.dirname(kept_files.place('none', '.mail'))
    if not on() or not os.path.isdir(folder):
        return
    for name in os.listdir(folder):
        path = os.path.join(folder, name)
        if name.endswith('.mail') and time.time() - os.path.getmtime(path) > HALF_HOURS * 3600:
            kept_files.remove(path)
