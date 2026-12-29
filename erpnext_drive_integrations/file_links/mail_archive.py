"""Is every mail whose files were taken out in the archive, with its files (P17; owner, 29 December 2026)?

Once a day a program on the mail server's host (`integrations/mail/archive_check.py`) asks `ask` which mails it should look
for, looks into the archive itself, and says in `tell` for each of them "there" or "not there". Nothing of a mail comes here:
no login that reads mail reaches this site. Both calls are signed (`mail_calls.py`).

* A mail is asked about from an hour after it came until it was found once. The archive lets nobody delete a mail before its time.
* "There" means a mail with the same files, by size and content, not only one with the same Message-ID: the archive drops a
  second mail with the id of one it has, whatever is in it.
* **While a mail was not found, its files are not deleted here** (`kept_files.forget_old`), also after their time.
* A mail that will never be there, for example a second one with the same Message-ID, is closed on the server with a reason (`close`).
* The administrators get two alerts: a mail is missing, with the date and the mailbox of each and nothing else; and the check
  itself did not run. Both go away by themselves.
Guide: docs/guides/files-in-mail.md. Written with AI assistance (Claude).
"""
from datetime import timedelta

import frappe
from frappe.utils import get_datetime, now_datetime

from erpnext_drive_integrations.file_links import intake, kept_files, mail_calls, quiet, request_rules as asks

AT_ONCE = 50
SETTLES = timedelta(hours=1)
LATE = timedelta(hours=27)      # the check runs once a day
LISTED = 30
MISSING = 'A mail is missing in the archive.'
NOT_RUN = 'The daily check of the mail archive did not run. Look at the timer mail-archive-check on the mail server.'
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


def _ask(question):
    now, found = now_datetime(), []
    rows = frappe.get_all(asks.DOCTYPE, filters=_open_mails(noticed_at=['<', now - SETTLES], name=['>', str(question.get('after') or '')]),
                          fields=['name', 'mail_id', 'sender', 'noticed_at'], order_by='name asc', limit=AT_ONCE)
    for row in rows:
        files = frappe.get_all(asks.KEPT, filters={'request': row['name']}, fields=['sha256', 'size'])
        found.append({'name': row['name'], 'message_id': row.get('mail_id') or '', 'sender': row.get('sender') or '',
                      'age': int((now - get_datetime(row['noticed_at'])).total_seconds()),
                      'files': [[f['sha256'], int(f['size'])] for f in files]})
    return {'ok': True, 'mails': found}


def _tell(question):
    for said in question.get('mails') or []:
        name = str(said.get('name') or '')
        if type(said.get('there')) is not bool or not frappe.db.exists(asks.DOCTYPE, _open_mails(name=name)):
            continue
        doc = frappe.get_doc(asks.DOCTYPE, name, for_update=True)
        doc.archived, doc.archive_missing, doc.archive_checked_at = int(said['there']), int(not said['there']), now_datetime()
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
    if not frappe.db.exists(asks.DOCTYPE, _open_mails(name=name, archive_missing=1)):
        raise ValueError('no missing mail has this name')
    doc = frappe.get_doc(asks.DOCTYPE, name, for_update=True)
    doc.archive_closed = 1
    kept_files.write(doc)
    kept_files.event(name, asks.GAP_CLOSED, reason, by=frappe.session.user)
    frappe.db.commit()
    watch()


def _line(row):
    from erpnext_drive_integrations.file_links import file_requests
    ours = file_requests.our_domains()
    boxes = [a for a in str(row.get('recipients') or '').split('\n') if asks.domain(a) in ours]
    return f"{get_datetime(row['noticed_at']).strftime('%d %b %Y')}, {', '.join(boxes) or '-'}"


def watch():
    """Hourly and after each check. What was not asked about for a day tells that the check does not run, or cannot read a mail."""
    missing = frappe.get_all(asks.DOCTYPE, filters=_open_mails(archive_missing=1), fields=['noticed_at', 'recipients'],
                             order_by='noticed_at desc')
    lines = [_line(row) for row in missing[:LISTED]]
    if len(missing) > LISTED:
        lines.append(f'and {len(missing) - LISTED} more')
    intake.tell_admins('mail-archive-missing', bool(missing), MISSING, 'critical', '\n'.join(lines)[:1900] or GUIDE)
    rows = frappe.get_all(asks.DOCTYPE, filters=_open_mails(noticed_at=['<', now_datetime() - LATE]), fields=['archive_checked_at'])
    late = any(not row.get('archive_checked_at') or get_datetime(row['archive_checked_at']) < now_datetime() - LATE for row in rows)
    intake.tell_admins('mail-archive-check', late, NOT_RUN, 'warning', GUIDE)
