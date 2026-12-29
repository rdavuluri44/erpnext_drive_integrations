"""What became of a mail one of us handed to the mail server (P17): did it leave, or not.

When the connection breaks while a mail is handed over, the app cannot know. Two places tell this site:

* `queued`: the mail server reports each mail of a signed-in account the moment it is in its queue (a signed web call;
  the server repeats a report that was not taken);
* `slip`: the slip its script writes about each such mail, with the Message-ID (P397), read every minute.

`answer` says `sent` when the slip names the mail, `not_sent` only when both are silent although they had their time, and
`waiting` until then. A report names no Message-ID: of two mails to the same person it cannot say which one left. So where
slips are read, a report alone does not count before they were; only a site without slips goes by the report at once. Nothing is ever sent again on a guess. The rows (Mail Queued) hold addresses and times, no
subject and no text, and go after `KEEP_DAYS`.
"""
import time
from datetime import datetime, timedelta, timezone

import frappe
from frappe.utils import get_datetime

from erpnext_drive_integrations.file_links import quiet
from erpnext_drive_integrations.file_links import intake, kept_files, mail_calls, request_rules as asks

DOCTYPE = 'Mail Queued'
QUEUED = 'queue.authenticated-message-queued'
TROUBLE = ('milter.action-connection-failure', 'milter.io-error', 'milter.timeout')
REPORTED, SLIP = 'reported', 'slip'
KEEP_DAYS = 2
SURE_SECONDS = 150              # so long after a hand-over silence counts (the script's slip is read each minute)
SLIP_SECONDS = 60
TROUBLE_FROM, TROUBLE_LAST = 'mail-files-trouble-from', 'mail-files-trouble-last'
TROUBLE_SECONDS = 180           # so long without a filter before the administrators are told
CALM_SECONDS = 600              # so long without a new failure before it counts as over


def utc_now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def people(values):
    """Recipients in the one form that is compared: small letters, sorted, one a line."""
    return '\n'.join(sorted({str(v).strip().strip('<>').lower() for v in values if str(v).strip()}))


def _write(**values):
    kept_files.write(frappe.get_doc(dict(values, doctype=DOCTYPE)))


@frappe.whitelist(allow_guest=True, methods=['POST'])
@quiet.call
def queued():
    """The mail server's report. An error is a 500 so that the server reports it again."""
    batch = mail_calls.body()
    if batch is None:
        return mail_calls.refused()
    try:
        for event in batch.get('events') or []:
            _event(event)
        frappe.db.commit()
        return {'ok': True}
    except Exception as error:  # noqa: BLE001 - no traceback with addresses
        frappe.db.rollback()
        mail_calls.log('a report of the mail server could not be read', error)
        frappe.local.response['http_status_code'] = 500
        return dict(mail_calls.BUSY)


def _event(event):
    if not isinstance(event, dict):
        return
    if event.get('type') in TROUBLE:
        now = int(time.time())
        last = frappe.cache.get_value(TROUBLE_LAST)
        if not last or now - int(last) > CALM_SECONDS:
            frappe.cache.set_value(TROUBLE_FROM, now)
        frappe.cache.set_value(TROUBLE_LAST, now)
        return
    data = event.get('data')
    if event.get('type') != QUEUED or not isinstance(data, dict):
        return
    to = data.get('to')
    to = people(to if isinstance(to, list) else [to or ''])
    sender, ident = str(data.get('from') or '').strip('<> ').lower(), str(data.get('queueId') or '')[:140]
    if not to or not sender or (ident and frappe.db.exists(DOCTYPE, {'queue_id': ident, 'how': REPORTED})):
        return      # a repeated report
    _write(how=REPORTED, sender=sender[:140], recipients=to, queue_id=ident,
           queued_at=_moment(event.get('createdAt')) or utc_now())


def _moment(value):
    try:
        found = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except ValueError:
        return None
    return found.astimezone(timezone.utc).replace(tzinfo=None, microsecond=0) if found.tzinfo else None


def trouble(now=None):
    """Whether the mail server has failed to reach a filter for some minutes, and still does."""
    now = now or int(time.time())
    first, last = frappe.cache.get_value(TROUBLE_FROM), frappe.cache.get_value(TROUBLE_LAST)
    return bool(first and last and now - int(last) <= CALM_SECONDS and int(last) - int(first) >= TROUBLE_SECONDS)


def slip(found):
    """The script's slip about a mail one of us sent (`intake.py`)."""
    if mail_calls.config().get('signature_key_file') and found.envelope and found.to:
        _write(how=SLIP, sender=found.envelope[:140], recipients=people(found.to), message_id=(found.id or '')[:140],
               queued_at=utc_now())


def slips_read():
    """Whether this site reads slips at all: with the file requests switched off they are thrown away."""
    from erpnext_drive_integrations.file_links import file_requests
    return bool(intake.config().get('jmap_url')) and file_requests.feature_on()


def slips_read_at():
    """When the mailbox with the slips was last emptied (UTC), or None."""
    at = frappe.cache.get_value(intake.EMPTIED)
    return datetime.fromtimestamp(int(at), timezone.utc).replace(tzinfo=None) if at else None


def answer(sender, recipients, message_id, asked_at):
    """`sent`, `not_sent` or `waiting` for one hand-over: `asked_at` (UTC) is when the filter was answered for it."""
    sender, wanted = str(sender or '').strip('<> ').lower()[:140], people(recipients)
    ident, asked_at = (asks.mail_id(message_id) or '')[:140], get_datetime(asked_at)
    rows = [row for row in frappe.get_all(DOCTYPE, filters={'sender': sender, 'queued_at': ['>=', asked_at - timedelta(seconds=5)]},
                                          fields=['how', 'recipients', 'message_id', 'queued_at'])
            if row['recipients'] == wanted]
    slips = [row for row in rows if row['how'] == SLIP]
    if any(row.get('message_id') == ident for row in slips):
        return 'sent'
    # As many reports as there are slips of OTHER mails to the same person are those mails'. One more is a mail without a slip.
    reported, now = len(rows) - len(slips) > len(slips), utc_now()
    if slips_read():
        read = slips_read_at()
        if (now < asked_at + timedelta(seconds=SURE_SECONDS)
                or not read or read < asked_at + timedelta(seconds=SURE_SECONDS - SLIP_SECONDS)):
            return 'waiting'
    elif not reported and now < asked_at + timedelta(seconds=SURE_SECONDS):
        return 'waiting'
    return 'sent' if reported else 'not_sent'


def sweep():
    for name in frappe.get_all(DOCTYPE, filters={'queued_at': ['<', utc_now() - timedelta(days=KEEP_DAYS)]}, pluck='name'):
        kept_files.forget_row(DOCTYPE, name)
    frappe.db.commit()
