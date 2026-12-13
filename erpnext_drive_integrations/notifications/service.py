"""The notification service (P108): the one function through which the system tells a person something.

`notify` writes one record per person and thing. A decision or work goes to the phone after the save commits, or by
mail when the person has no phone; information stays on its record, which the Inbox reads (P121) until the person
has read it. `resolve` closes the
records of something that was decided and tells the phones to remove its alert. The hourly job reminds people of
what still waits (07:00 to 21:00 only, by default) and closes records the events missed; the daily job removes
closed records after 90 days (by default). The times are an admin's settings (Notification Service Settings, `timing`).
The decisions themselves are in `rules.py`, without Frappe.
"""
import datetime

import frappe
from frappe import _

from erpnext_drive_integrations.notifications import rules

RECORD = 'Notification Record'
SETTINGS = 'Notification Service Settings'
SETTING_FIELDS = ('day_start', 'day_end', 'reminder_hours', 'notice_mail', 'notice_mail_after_hours',
                  'notice_mail_within_days', 'keep_days')
JOB = 'erpnext_drive_integrations.notifications.service.'
FIELDS = ['name', 'user', 'kind', 'reason', 'reference_doctype', 'reference_name', 'state', 'site', 'waiting_since',
          'deadline', 'channel', 'last_reminder', 'reminders', 'open_key']


def _feature(name):
    return (frappe.conf.get('cloud_features') or {}).get(name, True) is not False


def timing():
    """The admin's settings, checked (rules.timing). Before the settings exist (no migrate yet), or if a stored
    value is out of its limits, the defaults apply and the problem is logged: a setting never stops the service."""
    try:
        doc = frappe.get_cached_doc(SETTINGS)
    except Exception:   # noqa: BLE001 - the record type may not exist before the migrate
        return rules.DEFAULT
    try:
        return rules.timing({name: doc.get(name) for name in SETTING_FIELDS})
    except rules.RuleError as error:
        frappe.log_error(f'Notification Service Settings ignored: {error}', 'Notification Service Settings')
        return rules.DEFAULT


def _open(**more):
    return dict({'open_key': ['is', 'set']}, **more)


def _sender():
    from erpnext_drive_integrations.mobile_push import sender
    return sender if _feature('mobile_push') and sender.configured() else None


def _mark(user, doctype, name):
    """This person's mark for this thing (rules.mark), keyed with the site's own encryption key."""
    from frappe.utils.password import get_encryption_key
    return rules.mark(get_encryption_key(), user, doctype, name)


def notify(users, kind, doctype, name, reason=None, state=None, site=None, deadline=None, text=None):
    """Tell these people about one thing, once each.

    kind: `decide` (it waits for the person's decision), `work` (work given to the person, or overdue) or `inform`
    (they only need to know). reason: why, in one word the phone app knows (`approval`, `verify`, `returned`; for
    work `given`, `overdue`). state: the state the thing is in now; a decision is closed
    when the thing leaves it, and two notices about the same thing are told apart by it. text: for `inform` only,
    the sentence the person reads in the Inbox, kept on the record as `subject`; a decision or work never carries
    a text. The person whose action caused the message gets none. Returns the names of the records made."""
    now, made, waits = frappe.utils.now_datetime(), [], rules.waits(kind)
    for user in sorted({u for u in users if u and u not in ('Guest', 'Administrator', frappe.session.user)}):
        key = rules.record_key(kind, doctype, name, user)
        again = {'open_key': key} if waits else {'record_key': key, 'state': state or ''}
        if frappe.db.exists(RECORD, again):
            continue
        # Information is not sent anywhere: its record is what the Inbox shows.
        told = {} if waits else dict(subject=(text or '').strip() or None, channel=rules.INBOX, sent_at=now)
        try:
            made.append(frappe.get_doc(dict(
                doctype=RECORD, user=user, kind=kind, reason=reason, reference_doctype=doctype, reference_name=name,
                state=state or '', site=site, waiting_since=now, deadline=deadline, record_key=key,
                open_key=key if waits else None, resolved_at=None if waits else now, **told)).insert(
                    ignore_permissions=True).name)
        except frappe.UniqueValidationError:
            continue  # the same event arrived twice at the same moment; the other one sends it
    if made and waits:
        frappe.enqueue(JOB + 'deliver', queue='short', enqueue_after_commit=True, records=made)
    return made


def deliver(records, text=None):
    """Background job: send each new decision or work by the channel the rules give, and write on the record how it
    went. `text` is no longer used; it stays so that jobs queued before information moved to the Inbox still run."""
    for name in records:
        record = frappe.db.get_value(RECORD, name, FIELDS, as_dict=True)
        if not record or record.channel or (rules.waits(record.kind) and not record.open_key):
            continue  # gone, sent already, or dealt with before it went out
        channel = _send(record)
        if channel:
            frappe.db.set_value(RECORD, name, {'channel': channel, 'sent_at': frappe.utils.now_datetime()},
                                update_modified=False)
            if channel == rules.PHONE and rules.waits(record.kind):
                _remove_if_closed_meanwhile(name, record)


def _remove_if_closed_meanwhile(name, record):
    """The thing was decided while its alert was on its way to the phone (N28 on #225, 5 December 2026): the
    closing found no channel on the record yet, so it sent no removal, and the alert would stay on the phone until
    the Inbox list is read. The record is read again as it is now (a locking read, so not this job's earlier
    picture of it), and a closed one gets its removal here, with the same mark and sequence."""
    now = frappe.db.get_value(RECORD, name, FIELDS, as_dict=True, for_update=True)
    if now and now.open_key:
        return
    sender = _sender()
    if sender:
        sender.send([record.user], rules.REMOVE,
                    marks={record.user: _mark(record.user, record.reference_doctype, record.reference_name)},
                    include_actor=True, seqs={record.user: rules.sequence(record.waiting_since)})


def _send(record):
    if record.kind == rules.DECIDE:
        sender = _sender()
        if sender and sender.deliver(
                [record.user], record.reason or 'approval', rules.about(record.reference_doctype),
                {record.user: _mark(record.user, record.reference_doctype, record.reference_name)},
                rules.phone_fields(record.kind), seqs={record.user: rules.sequence(record.waiting_since)}):
            return rules.PHONE
        if record.reason == 'approval' and _workflow(record.reference_doctype, 'send_email_alert'):
            return rules.OWN_MAIL  # the workflow mails its approvers itself; a second mail would say the same
        return _mail(record)
    if record.kind == rules.WORK:
        sender = _sender()
        if sender and sender.deliver(
                [record.user], record.reason or rules.GIVEN, rules.about(record.reference_doctype),
                {record.user: _mark(record.user, record.reference_doctype, record.reference_name)},
                rules.phone_fields(record.kind), seqs={record.user: rules.sequence(record.waiting_since)}):
            return rules.PHONE
        return _mail(record)
    return None  # information is read in the Inbox; nothing to send


def _mail(record):
    """The fallback for a decision or work when the person has no phone: it says only that something waits, with the
    link."""
    address = frappe.db.get_value('User', {'name': record.user, 'enabled': 1}, 'email')
    if not address:
        return None
    link = frappe.utils.get_url_to_form(record.reference_doctype, record.reference_name)
    if record.kind == rules.DECIDE:
        subject, body = _('Something waits for your decision'), _('Something waits for your decision.')
    else:
        subject, body = _('Work waits for you'), _('Work waits for you.')
    frappe.sendmail(recipients=[address], subject=subject,
                    message=f'<p>{body}</p><p><a href="{link}">{_("Open it")}</a></p>')
    return rules.MAIL


def _workflow(doctype, field):
    """One field of the document type's active workflow, or None when it has none."""
    return frappe.db.get_value('Workflow', {'document_type': doctype, 'is_active': 1}, field)


def resolve(doctype, name, current_state=None):
    """The thing was decided, changed state or is gone: close its waiting records and remove the alert from the
    phones. Records made for the state it is in now stay (`current_state`); with None, all are closed."""
    rows = frappe.get_all(RECORD, filters=_open(reference_doctype=doctype, reference_name=name), fields=FIELDS)
    return _close([r for r in rows if rules.moved_on(r.state, current_state)], doctype, name)


def _close(rows, doctype, name):
    now = frappe.utils.now_datetime()
    for row in rows:
        frappe.db.set_value(RECORD, row.name, {'resolved_at': now, 'open_key': None}, update_modified=False)
    phones = [row.user for row in rows if row.channel == rules.PHONE]
    sender = phones and _sender()
    if sender:
        # Content-free: each phone gets its own mark and removes that alert. Also for the person who decided it.
        # S5 (#225): with the highest sequence among the person's records it closes, so a removal that arrives
        # after the same thing waited again (a newer alert, a higher number) is ignored by the phone.
        seqs = {}
        for row in rows:
            seq = rules.sequence(row.waiting_since)
            if row.user in phones and seq is not None and seq > seqs.get(row.user, -1):
                seqs[row.user] = seq
        sender.send(phones, rules.REMOVE, marks={user: _mark(user, doctype, name) for user in phones},
                    include_actor=True, seqs=seqs)
    return len(rows)


def forget(user):
    """A disabled person waits for nothing: close their records, send nothing."""
    now = frappe.utils.now_datetime()
    for name in frappe.get_all(RECORD, filters=_open(user=user), pluck='name'):
        frappe.db.set_value(RECORD, name, {'resolved_at': now, 'open_key': None}, update_modified=False)


def state_now(doctype, name):
    """The state a waiting record is compared with: the attendance entry's state or the document's workflow state;
    None when the document or its workflow is gone."""
    if doctype == rules.ATTENDANCE:
        row = frappe.db.get_value(doctype, name, ['state', 'hr_confirmation_required', 'hr_confirmed_at'], as_dict=True)
        return rules.attendance_state(row.state or '', row.hr_confirmation_required, row.hr_confirmed_at) if row             else None
    field = _workflow(doctype, 'workflow_state_field')
    if not field or not frappe.db.exists(doctype, name):
        return None
    return frappe.db.get_value(doctype, name, field) or ''


def heal():
    """Close what the events missed (a state changed without a save event, a deleted document). Only records the
    service's own triggers made: another module that asks for a decision closes it itself with `resolve`."""
    things = {}
    for row in frappe.get_all(RECORD, filters=_open(kind=rules.DECIDE), fields=FIELDS):
        if row.reference_doctype == rules.ATTENDANCE or row.reason == 'approval':
            things.setdefault((row.reference_doctype, row.reference_name), []).append(row)
    closed = 0
    for (doctype, name), rows in things.items():
        current = state_now(doctype, name)
        closed += _close([r for r in rows if rules.moved_on(r.state, current)], doctype, name)
    return closed


def remind():
    """Hourly: one reminder per person for the decisions that still wait for them, every 4 hours and only between
    07:00 and 21:00 by default (the site's time; Notification Service Settings). The phone gets a count and the oldest wait
    in hours, nothing else."""
    heal()
    sender = _sender()
    if not sender:
        return 0
    now, reminded = frappe.utils.now_datetime(), 0
    rows = [r for r in frappe.get_all(RECORD, filters=_open(kind=rules.DECIDE, channel=rules.PHONE), fields=FIELDS)
            if not rules.told_once(r)]  # P230: a move is never reminded
    for user, summary in rules.due_reminders(now, rows, timing()).items():
        if not sender.deliver([user], rules.REMINDER, extra=summary):
            continue
        reminded += 1
        for row in rows:
            if row.user == user:
                frappe.db.set_value(RECORD, row.name, {'last_reminder': now, 'reminders': (row.reminders or 0) + 1},
                                    update_modified=False)
    return reminded


def mail_notices():
    """Hourly: the notices a person has not read in the Inbox 4 hours after they came, in one mail per person,
    once, only between 07:00 and 21:00 (owner, 29 November 2026; defaults, set in Notification Service Settings). Each
    notice keeps when it was mailed."""
    now, t = frappe.utils.now_datetime(), timing()
    if not t.notice_mail:
        return 0
    rows = frappe.get_all(RECORD, filters={'kind': rules.INFORM, 'waiting_since': ['>=', now - t.notice_mail_within]},
                          fields=['name', 'user', 'waiting_since', 'read_at', 'mailed_at', 'subject',
                                  'reference_doctype', 'reference_name'])
    mailed = 0
    for user, notices in rules.notices_to_mail(now, rows, t).items():
        address = frappe.db.get_value('User', {'name': user, 'enabled': 1}, 'email')
        if not address:
            continue
        lines = ''.join(
            f'<li>{frappe.utils.escape_html(n.subject or _("There is a notice for you."))} '
            f'<a href="{frappe.utils.get_url_to_form(n.reference_doctype, n.reference_name)}">{_("Open it")}</a></li>'
            for n in notices)
        frappe.sendmail(recipients=[address], subject=_('Notices you have not read yet'),
                        message=f'<p>{_("These notices are waiting in your Inbox:")}</p><ul>{lines}</ul>')
        for notice in notices:
            frappe.db.set_value(RECORD, notice.name, {'mailed_at': now}, update_modified=False)
        mailed += 1
    return mailed


def purge():
    """Daily: closed records older than 90 days (by default) are removed. What still waits is never removed."""
    cutoff = frappe.utils.now_datetime() - datetime.timedelta(days=timing().keep_days)
    frappe.db.delete(RECORD, {'resolved_at': ['<', cutoff]})


def waiting(user):
    rows = frappe.get_all(RECORD, filters=_open(kind=rules.DECIDE, user=user), fields=FIELDS)
    items = rules.waiting_items(rows, lambda row: _mark(user, row['reference_doctype'], row['reference_name']))
    return dict(rules.waiting_summary(frappe.utils.now_datetime(), rows), items=items)
