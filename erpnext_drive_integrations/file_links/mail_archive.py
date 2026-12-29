"""Is every mail whose files were taken out in the archive, with its files (P17; owner, 29 December 2026)?

Once a day a program on the mail server's host (`integrations/mail/archive_check.py`) asks `ask` which mails it should look
for, looks into the archive itself, and says in `tell` for each of them "there", "not there" or that it can't be read. Nothing of a mail comes here:
no login that reads mail reaches this site. Both calls are signed (`mail_calls.py`).

* A mail is asked about from an hour after it came until it was found once. The archive lets nobody delete a mail before its time.
* "There" means a mail with the same files, by size and content, not only one with the same Message-ID: the archive drops a
  second mail with the id of one it has, whatever is in it.
* **While a mail was not found, its files are not deleted here** (`kept_files.forget_old`), also after their time.
* A mail that three daily checks could not read, for example because a signed one has its Message-ID, is noted as one that can't be read,
  with the date, and is asked about once a week from then on. Its files stay. The administrators see how many there are; it is no alarm.
* A mail that will never be there, for example a second one with the same Message-ID, is closed on the server with a reason (`close`).
* The administrators get two alerts: a mail is missing, with the date and the record of each and nothing else; and the check
  itself did not run. Both go away by themselves.
Guide: docs/guides/files-in-mail.md. Written with AI assistance (Claude).
"""
from datetime import datetime, timedelta

import frappe
from frappe.utils import get_datetime, now_datetime

from erpnext_drive_integrations.file_links import intake, kept_files, mail_calls, quiet, request_rules as asks

AT_ONCE = 50
SETTLES = timedelta(hours=1)
LATE = timedelta(hours=27)      # the check runs once a day
TRIES, APART = 3, timedelta(hours=12)       # a check run again by hand on the same day is not another try
WEEKLY = timedelta(days=6, hours=12)
LISTED = 30
MISSING = 'A mail is missing in the archive.'
NOT_RUN = 'The daily check of the mail archive did not run. Look at the timer mail-archive-check on the mail server.'
UNREAD = "Some mails in the archive can't be read."
GUIDE = 'docs/guides/files-in-mail.md'


@frappe.whitelist(allow_guest=True, methods=['POST'])
@quiet.call
def ask():
    return mail_calls.answer(_ask)


@frappe.whitelist(allow_guest=True, methods=['POST'])
@quiet.call
def tell():
    return mail_calls.answer(_tell)


def _open_mails(**more):
    return dict({'state': asks.ARRIVED, 'archived': 0, 'archive_closed': 0}, **more)


def _rests(row, now):
    """A mail that can't be read, looked for less than a week ago."""
    return bool(row.get('archive_unread_at') and row.get('archive_checked_at') and now - get_datetime(row['archive_checked_at']) < WEEKLY)


def _ask(question):
    now, found, rows, after = now_datetime(), [], [], str(question.get('after') or '')
    while len(rows) < AT_ONCE:      # an empty answer ends the check, so it looks past those that rest
        page = frappe.get_all(asks.DOCTYPE, filters=_open_mails(noticed_at=['<', now - SETTLES], name=['>', after]), order_by='name asc', limit=AT_ONCE,
                              fields=['name', 'mail_id', 'sender', 'noticed_at', 'archive_unread_at', 'archive_checked_at'])
        if not page:
            break
        rows, after = rows + [row for row in page if not _rests(row, now)], page[-1]['name']
    for row in rows[:AT_ONCE]:
        files = frappe.get_all(asks.KEPT, filters={'request': row['name']}, fields=['sha256', 'size'])
        found.append({'name': row['name'], 'message_id': row.get('mail_id') or '', 'sender': row.get('sender') or '',
                      'age': int((now - get_datetime(row['noticed_at'])).total_seconds()),
                      'files': [[f['sha256'], int(f['size'])] for f in files]})
    return {'ok': True, 'mails': found}


def _tell(question):
    for said in question.get('mails') or []:
        name = str(said.get('name') or '')
        there = said.get('there', '')       # True, False, or None: it can't be read
        if (there is not None and type(there) is not bool) or not frappe.db.exists(asks.DOCTYPE, _open_mails(name=name)):
            continue
        doc, now = frappe.get_doc(asks.DOCTYPE, name, for_update=True), now_datetime()
        if there is None:
            tries = int(doc.get('archive_tries') or 0)
            if tries and now - get_datetime(doc.archive_checked_at) < APART:
                continue
            doc.archive_tries = tries + 1
            if tries + 1 >= TRIES and not int(doc.get('archive_missing') or 0):     # a missing one is looked for every day
                doc.archive_unread_at = doc.get('archive_unread_at') or now
        else:
            doc.archived, doc.archive_missing, doc.archive_tries, doc.archive_unread_at = int(there), int(not there), 0, None
        doc.archive_checked_at = now
        kept_files.write(doc)
    if question.get('done') is True:
        frappe.db.commit()
        watch()
    return {'ok': True}


def waits(request):
    """Whether files of this mail must stay because the archive is not known to have it."""
    row = frappe.db.get_value(asks.DOCTYPE, request, ['state', 'archived', 'archive_closed'], as_dict=True)
    return bool(row and row.get('state') == asks.ARRIVED and not int(row.get('archived') or 0) and not int(row.get('archive_closed') or 0))


def close(name, reason):
    """On the server only (`bench execute`): this mail will not come into the archive, and somebody has looked at why. Its alert ends,
    and its files go when their normal time is over. The reason stands in the trail."""
    reason = ' '.join(str(reason or '').split())
    if not reason:
        raise ValueError('say why')
    row = frappe.db.get_value(asks.DOCTYPE, _open_mails(name=name), ['archive_missing', 'archive_unread_at'], as_dict=True)
    if not row or not (int(row.get('archive_missing') or 0) or row.get('archive_unread_at')):
        raise ValueError("no mail that is missing or can't be read has this name")
    doc = frappe.get_doc(asks.DOCTYPE, name, for_update=True)
    doc.archive_closed = 1
    kept_files.write(doc)
    kept_files.event(name, asks.GAP_CLOSED, reason, by=frappe.session.user)
    frappe.db.commit()
    watch()


def _line(row):
    return f"{get_datetime(row['noticed_at']).strftime('%d %b %Y')}, {row['name']}"


def _lines(rows):
    lines = [_line(row) for row in rows[:LISTED]] + ([f'and {len(rows) - LISTED} more'] if len(rows) > LISTED else [])
    return '\n'.join(lines)[:1900] or GUIDE


def watch():
    """Hourly and after each check. What was not looked for in time tells that the check does not run."""
    now, noticed = now_datetime(), {'fields': ['name', 'noticed_at'], 'order_by': 'noticed_at desc', 'limit': 0}
    missing = frappe.get_all(asks.DOCTYPE, filters=_open_mails(archive_missing=1), **noticed)
    intake.tell_admins('mail-archive-missing', bool(missing), MISSING, 'critical', _lines(missing))
    unread = frappe.get_all(asks.DOCTYPE, filters=_open_mails(archive_unread_at=['>', datetime(2000, 1, 1)]), **noticed)
    intake.tell_admins('mail-archive-unread', bool(unread), UNREAD, 'info', f'Mails: {len(unread)}\n{_lines(unread)}')
    rows = frappe.get_all(asks.DOCTYPE, filters=_open_mails(noticed_at=['<', now - LATE]), fields=['archive_checked_at', 'archive_unread_at'], limit=0)
    late = any(not row.get('archive_checked_at')
               or now - get_datetime(row['archive_checked_at']) > LATE + (WEEKLY if row.get('archive_unread_at') else timedelta()) for row in rows)
    intake.tell_admins('mail-archive-check', late, NOT_RUN, 'warning', GUIDE)
