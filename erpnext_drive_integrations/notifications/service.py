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
FACE_ENROLMENT = 'Field Face Enrolment'  # P290: a waiting first face registration (custom_hr.face_service.alert_confirmers)
PERSONAL_CASE = 'Personal Data Case'     # P398: a question about one personal record (custom_hr.personal_window.ask)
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


def notify(users, kind, doctype, name, reason=None, state=None, site=None, deadline=None, text=None, own_too=False):
    """Tell these people about one thing, once each.

    kind: `decide` (it waits for the person's decision), `work` (work given to the person, or overdue) or `inform`
    (they only need to know). reason: why, in one word the phone app knows (`approval`, `verify`, `returned`; for
    work `given`, `overdue`). state: the state the thing is in now; a decision is closed
    when the thing leaves it, and two notices about the same thing are told apart by it. text: for `inform` only,
    the sentence the person reads in the Inbox, kept on the record as `subject`; a decision or work never carries
    a text. The person whose action caused the message gets none, unless `own_too` (an HR Manager who enters their own
    name as approver: without a record the phone would not list it). Returns the names of the records made."""
    now, made, waits, homes = frappe.utils.now_datetime(), [], rules.waits(kind), []
    for user in sorted({u for u in users if u and u not in ('Guest', 'Administrator') and (own_too or u != frappe.session.user)}):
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
            homes.append(user)
        except frappe.UniqueValidationError:
            continue  # the same event arrived twice at the same moment; the other one sends it
    if waits:
        # P299: one job per record, with the job id the minute sweep uses too, so the two never both send it
        for record in made:
            frappe.enqueue(JOB + 'deliver', queue=_queue(), enqueue_after_commit=True,
                           job_id=_job_id(record), deduplicate=True, records=[record])
        if made:
            _home_changed(homes)
    return made


def _job_id(record):
    return f'notification_deliver:{record}'


def _queue():
    """The phone channel's queue (P299, S4): `push` once the site has a worker for it, `short` until then."""
    from erpnext_drive_integrations.mobile_push import sender
    return sender.queue()


def _home_changed(users, doctype=None, name=None):
    """The phone app's home shows what waits (phone_app/home.py): these people's kept answers are dropped, and with
    a decided document (`doctype`, `name`) its requester's too. It never stops the service: a failure is logged."""
    try:
        from erpnext_drive_integrations.phone_app import home
        home.changed(list(users) + (home.requesters(doctype, name) if doctype else []))
    except Exception as error:
        frappe.log_error('App home not refreshed', f'{type(error).__name__} ({doctype or "records"})')


def deliver(records, text=None):
    """Background job: send each new decision or work by the channel the rules give, and write on the record how it
    went. `text` is no longer used; it stays so that jobs queued before information moved to the Inbox still run."""
    for name in records:
        record = _claim(name)
        if not record:
            continue  # gone, sent already, claimed by another job, or dealt with before it went out
        channel = _send(record)   # Google and mail, with no lock held: a decision never waits on them
        if not channel and rules.waits(record.kind):
            channel = rules.NO_MAIL  # P299: written down, so `sweep` does not queue it again every minute
        if channel:
            frappe.db.set_value(RECORD, name, {'channel': channel, 'sent_at': frappe.utils.now_datetime()},
                                update_modified=False)
            if channel in rules.ON_PHONE and rules.waits(record.kind):
                _remove_if_closed_meanwhile(name, record)


def _claim(name):
    """P299 review: take the record for this job under a short lock and commit, so the minute sweep's job for it
    stops here and the send itself holds no lock (`resolve` would otherwise wait for Google, and could close the
    record without seeing the alert go out). A claim older than SENDING_STALE_MINUTES is a job that died: taken
    over. Answers the record as it was, or None."""
    record = frappe.db.get_value(RECORD, name, FIELDS + ['sent_at'], as_dict=True, for_update=True)
    if not record or (rules.waits(record.kind) and not record.open_key) or not _claimable(record):
        return None
    if rules.waits(record.kind):
        frappe.db.set_value(RECORD, name, {'channel': rules.SENDING, 'sent_at': frappe.utils.now_datetime()},
                            update_modified=False)
        frappe.db.commit()   # noqa: the claim must be seen by the other job and by `resolve` before the send
    return record


def _claimable(record):
    if not record.channel:
        return True
    stale = frappe.utils.now_datetime() - datetime.timedelta(minutes=rules.SENDING_STALE_MINUTES)
    return record.channel == rules.SENDING and record.sent_at is not None and record.sent_at < stale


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
    if record.kind not in (rules.DECIDE, rules.WORK):
        return None  # information is read in the Inbox; nothing to send
    sender = _sender()
    if sender:
        reason = record.reason or ('approval' if record.kind == rules.DECIDE else rules.GIVEN)
        if sender.deliver(
                [record.user], reason, rules.about(record.reference_doctype),
                {record.user: _mark(record.user, record.reference_doctype, record.reference_name)},
                rules.phone_fields(record.kind), seqs={record.user: rules.sequence(record.waiting_since)},
                record=record.name):
            return rules.PHONE
        if sender.pending(record.name):
            # P299 (S2 on #225): Google did not take it yet (no network, busy): the phone channel keeps trying for an
            # hour, and the mail goes only if that fails (`not_reached`). Before, the first failure mailed at once
            # and the reminders skipped the record.
            return rules.NOT_REACHED
    return _fallback(record)


def _fallback(record):
    if record.kind == rules.DECIDE and record.reason == 'approval' and \
            _workflow(record.reference_doctype, 'send_email_alert'):
        return rules.OWN_MAIL  # the workflow mails its approvers itself; a second mail would say the same
    return _mail(record)


def still_waits(name):
    """Whether this record still waits for its person (P299: a retry for a closed one is dropped)."""
    return bool(frappe.db.get_value(RECORD, name, 'open_key'))


def reached(name):
    """P299: a later try took the alert to the phone. The record says so, so its removal goes when it is closed, and
    one closed meanwhile gets its removal now."""
    record = frappe.db.get_value(RECORD, name, FIELDS, as_dict=True)
    if not record or not rules.waits(record.kind):
        return
    frappe.db.set_value(RECORD, name, {'channel': rules.PHONE, 'sent_at': frappe.utils.now_datetime()},
                        update_modified=False)
    _remove_if_closed_meanwhile(name, record)


def not_reached(name, late=False):
    """P299 (S2): the tries for this record's alert ended without reaching the phone (about an hour, or an answer
    that is never tried again): the mail goes now, as it went at once before. Only once, and only while it waits;
    not while another try for it still runs (another phone of the person), unless `late`: the hourly run, past the
    60 minutes every try ends in, so a try still waiting then is stuck."""
    sender = _sender()
    if not late and sender and sender.pending(name):
        return
    record = frappe.db.get_value(RECORD, name, FIELDS, as_dict=True, for_update=True)
    if not record or record.channel != rules.NOT_REACHED or not record.open_key:
        return
    channel = _fallback(record)
    if channel:
        frappe.db.set_value(RECORD, name, {'channel': rules.MAILED_INSTEAD[channel],
                                           'sent_at': frappe.utils.now_datetime()}, update_modified=False)


def sweep():
    """Every minute (P299, S4): a decision or work made 2 to 60 minutes ago whose send job never ran (lost with a
    worker or a Redis restart) is queued again, once (the same job id as the first job, so a job still queued or
    running is not doubled; the job itself skips a record already sent). One still not sent after 60 minutes (no
    worker takes the jobs, or the job keeps failing) gets the mail now, as for a phone not reached, and is
    reminded from then on."""
    now = frappe.utils.now_datetime()
    names = _unsent(['between', [now - datetime.timedelta(minutes=60), now - datetime.timedelta(minutes=2)]])
    from erpnext_drive_integrations.mobile_push import sender
    for name in names:  # a first job stranded on a queue nobody serves is moved to the current one
        sender.enqueue_once(JOB + 'deliver', _job_id(name), records=[name])
    for name in _unsent(['<', now - datetime.timedelta(minutes=60)]):
        _mail_unsent(name)
    return len(names)


def _unsent(waited, limit=200):
    """Waiting decisions and works not sent yet, by `waiting_since`: no channel, or a send job's claim gone stale
    (the job died midway)."""
    stale = frappe.utils.now_datetime() - datetime.timedelta(minutes=rules.SENDING_STALE_MINUTES)
    return (frappe.get_all(RECORD, filters=_open(channel=['is', 'not set'], waiting_since=waited), pluck='name',
                           limit=limit) +
            frappe.get_all(RECORD, filters=_open(channel=rules.SENDING, sent_at=['<', stale], waiting_since=waited),
                           pluck='name', limit=limit))


def _mail_unsent(name):
    record = frappe.db.get_value(RECORD, name, FIELDS + ['sent_at'], as_dict=True, for_update=True)
    if not record or not _claimable(record) or not record.open_key or not rules.waits(record.kind):
        return
    channel = _fallback(record)
    if channel:
        channel = rules.MAILED_INSTEAD[channel]
    else:   # no mail address: a person with a phone is still reminded on it (NOT_REACHED is in ON_PHONE)
        phone = frappe.db.exists('Mobile Device', {'user': record.user, 'enabled': 1})
        channel = rules.NOT_REACHED if phone else rules.NO_MAIL
    frappe.db.set_value(RECORD, name, {'channel': channel, 'sent_at': frappe.utils.now_datetime()},
                        update_modified=False)


def unsent(minutes):
    """How many decisions and works still wait without having been sent, made more than `minutes` ago (the
    watchdog's count, P299)."""
    return len(_unsent(['<', frappe.utils.now_datetime() - datetime.timedelta(minutes=minutes)], limit=None))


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
        # P299 review: the channel as it is now (a locking read), not this request's earlier picture of it: a send
        # job that finished meanwhile wrote it, and one still sending finds the record closed and removes the alert
        row.channel = frappe.db.get_value(RECORD, row.name, 'channel', for_update=True)
    if rows:
        # The requester's home too: the decision moves their counts and lists.
        _home_changed([row.user for row in rows], doctype, name)
    # P299: also a record still being tried: its first try may have reached Google with the answer lost
    # and one claimed by a send job (`sending`): the job may have died after Google took the alert
    phones = [row.user for row in rows if row.channel in rules.ON_PHONE or row.channel == rules.SENDING]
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


def close_others(doctype, name, keep):
    """Close the waiting records of this thing whose person is not in `keep` any more (P290: a face's alert follows who
    may decide it), and remove their alerts from those phones."""
    rows = frappe.get_all(RECORD, filters=_open(reference_doctype=doctype, reference_name=name), fields=FIELDS)
    return _close([r for r in rows if r.user not in set(keep)], doctype, name)


def forget(user):
    """A disabled person waits for nothing: close their records, send nothing."""
    now = frappe.utils.now_datetime()
    for name in frappe.get_all(RECORD, filters=_open(user=user), pluck='name'):
        frappe.db.set_value(RECORD, name, {'resolved_at': now, 'open_key': None}, update_modified=False)
    _home_changed([user])


def state_now(doctype, name):
    """The state a waiting record is compared with: the attendance entry's state or the document's workflow state;
    None when the document or its workflow is gone."""
    if doctype == FACE_ENROLMENT:  # P290: 'first' while a first registration waits; None once decided or gone
        row = frappe.db.get_value(doctype, name, ['awaiting_confirmation', 'pending_kind'], as_dict=True)
        return 'first' if row and row.awaiting_confirmation and row.pending_kind == 'first' else None
    if doctype == PERSONAL_CASE:   # P398: 'Waiting' until somebody answers, 'Hold' while the owner is asked about the message to the person, else what became of it
        state = frappe.db.get_value(doctype, name, 'state')
        if state in ('Open', 'Ended'):   # only somebody's yes makes a message to hold back
            from erpnext_drive_integrations.custom_hr import personal_told
            return personal_told.HOLD if personal_told.asks(name) else state
        return state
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
    # P290: every waiting first face, with an open record or none yet (an alert missed, a move, a project manager or
    # the HR Head who may decide it now): its alerts follow who may decide it; `notify` makes no second record.
    waiting_faces = set()
    features = frappe.conf.get('cloud_features') or {}
    if features.get('custom_hr', features.get('field', True)) is not False:  # as hooks.py switches custom_hr
        try:
            from erpnext_drive_integrations.custom_hr import face_service
            waiting_faces = set(face_service.waiting_firsts())
            for name in sorted(waiting_faces):
                face_service.alert_confirmers(name)
        except Exception:  # noqa: BLE001 - the face part never stops the rest of the hourly check
            frappe.log_error(title='Notifications: the waiting faces were not checked')
            waiting_faces = set()
    for key in [k for k in things if k[0] == FACE_ENROLMENT and k[1] in waiting_faces]:
        things.pop(key)
    for (doctype, name), rows in things.items():
        current = state_now(doctype, name)
        closed += _close([r for r in rows if rules.moved_on(r.state, current)], doctype, name)
    return closed


def remind():
    """Hourly: one reminder per person for the decisions that still wait for them, every 4 hours and only between
    07:00 and 21:00 by default (the site's time; Notification Service Settings). The phone gets a count and the oldest wait
    in hours, nothing else."""
    heal()
    # P299 review: each step commits, so no record stays locked while Google answers the reminders below
    frappe.db.commit()   # noqa: scheduled job
    now, reminded = frappe.utils.now_datetime(), 0
    # P299: a record whose tries stopped without an answer (no worker took them) is mailed after about an hour too
    for name in frappe.get_all(RECORD, filters=_open(channel=rules.NOT_REACHED, sent_at=[
            '<', now - datetime.timedelta(minutes=rules.TRYING_MINUTES)]), pluck='name'):
        not_reached(name, late=True)
    frappe.db.commit()   # noqa: scheduled job
    sender = _sender()
    if not sender:
        return 0
    # P299 (S2): also the records not reached yet, or mailed after that (before, only those that reached the phone)
    rows = [r for r in frappe.get_all(RECORD, filters=_open(kind=rules.DECIDE, channel=['in', list(rules.ON_PHONE)]),
                                      fields=FIELDS) if not rules.told_once(r)]  # P230: a move is never reminded
    for user, summary in rules.due_reminders(now, rows, timing()).items():
        if not sender.deliver([user], rules.REMINDER, extra=summary):
            continue
        reminded += 1
        for row in rows:
            if row.user == user:
                frappe.db.set_value(RECORD, row.name, {'last_reminder': now, 'reminders': (row.reminders or 0) + 1},
                                    update_modified=False)
        frappe.db.commit()   # noqa: scheduled job; before the next person's Google call
    return reminded


def _open_link(notice):
    if notice.reason in rules.APP_ONLY:
        return ''
    return f' <a href="{frappe.utils.get_url_to_form(notice.reference_doctype, notice.reference_name)}">{_("Open it")}</a>'


def read_with_bell(user, name=None):
    """P325: this person read a notification in Frappe's own bell (`name`, or all of theirs): the same notice in
    the Inbox is read too, so no mail follows it. The same notice: about the same document, with the same sentence. A
    notice that never had a line of its own in the bell stays unread, also when the person read something else about
    that document (now or long ago): the Inbox does not show it beside that other one, so the mail may be all they get.
    Only their own notifications and records count; a decision or work still waits until it is dealt with."""
    unread = frappe.get_all(RECORD, filters={'user': user, 'kind': rules.INFORM, 'read_at': ['is', 'not set']},
                            fields=['name', 'reference_doctype', 'reference_name', 'subject'])
    if not unread:
        return
    # read: only what Frappe marked just before, so one that came in between stays unread
    asked = {'for_user': user, 'read': 1, 'document_name': ['in', [r.reference_name for r in unread]]}
    if name:
        asked['name'] = str(name)
    read = {(log.document_type, log.document_name, (log.subject or '').strip()) for log in
            frappe.get_all('Notification Log', filters=asked, fields=['document_type', 'document_name', 'subject'])}
    for row in unread:
        if row.subject and (row.reference_doctype, row.reference_name, row.subject.strip()) in read:
            frappe.db.set_value(RECORD, row.name, {'read_at': frappe.utils.now_datetime()}, update_modified=False)


def mail_notices():
    """Hourly: the notices a person has not read in the Inbox 4 hours after they came, in one mail per person,
    once, only between 07:00 and 21:00 (owner, 29 November 2026; defaults, set in Notification Service Settings). Each
    notice keeps when it was mailed."""
    now, t = frappe.utils.now_datetime(), timing()
    if not t.notice_mail:
        return 0
    rows = frappe.get_all(RECORD, filters={'kind': rules.INFORM, 'waiting_since': ['>=', now - t.notice_mail_within]},
                          fields=['name', 'user', 'waiting_since', 'read_at', 'mailed_at', 'subject', 'reason',
                                  'reference_doctype', 'reference_name'])
    mailed = 0
    for user, notices in rules.notices_to_mail(now, rows, t).items():
        address = frappe.db.get_value('User', {'name': user, 'enabled': 1}, 'email')
        if not address:
            continue
        lines = ''.join(f'<li>{frappe.utils.escape_html(n.subject or _("There is a notice for you."))}{_open_link(n)}</li>'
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
