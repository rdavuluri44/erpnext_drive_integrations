"""Approve on the phone, started on a computer (P183; owner, 4 December 2026).

Verify, approve and pay happen only on the key phone (P172). When a person presses such a button on a laptop,
desktop, thin client or tablet, the action is still refused there, but the item is sent to their phone: an alert
that opens exactly that item, where they confirm with the fingerprint. The computer shows "Sent to your phone" and
can send it again, cancel it, and see when it is done.

* `offer` is asked by the fixed rule (`presence.require_phone`) just before it refuses. It queues `open_job` (queued
  whatever the request does, because the refusal rolls the request back) when the request comes from a second device
  (`qr`, `tablet`), names one saved document, and the person has a phone registered for alerts. The refusal then
  carries the code `sent_to_phone` instead of `phone_only`. Every other route (an API key, a session without a
  device, an import, a link) is refused `phone_only` as before and sends nothing.
* `open_job` keeps one waiting Phone Approval Request per person and document and sends the alert: kind
  `approve_on_phone`, with the same mark as the item's waiting alert, never a document type, a name or an amount
  (`mobile_push.rules.message`). A repeat within `RESEND_SECONDS` sends nothing.
* Several documents approved together (P183; owner's go of 5 December 2026) do not send one alert each. The
  person's requests are counted in a window of `BUNDLE_SECONDS` from the first (a counter in the cache). The first
  is sent as before, at once, with its own mark. The second sends one more alert that names no document: `about` =
  `approvals`, `mark` = the person's mark for the word "several" (no document). The third and later send
  nothing. So a phone gets at most two alerts for a window, however many documents; the app opens its pending
  list for the `approvals` alert. Each document keeps its own request and its own item in `pending`. Nothing
  waits or sleeps, and no job reads another job's rows.
* `pending` (the app's `phone_pending`, key phone only): the waiting requests with what the app needs to open each
  (`mark`, `doctype`, `name`), the version now, and when it was sent.
* `done` closes the person's request when the decision passes the fixed rule on the phone; `closed` every request for a
  document that was decided or left its state, whoever decided it (P118: the app's `approval_decide`); `cancel` (the computer),
  `cancel_all` (the kill switch) and `expire` (hourly, after `phone_request_keep_hours`) close it otherwise.

**Refusal codes:** `sent_to_phone` (the action was not done here; it waits on the phone), `phone_only`,
`no_request` (nothing waits for this document), `too_soon` (sent again within `RESEND_SECONDS`).
"""
import datetime

import frappe
from frappe import _

from erpnext_drive_integrations.custom_hr import presence_rules as rules

REQUEST = 'Phone Approval Request'
WAITING, DONE, CANCELLED, EXPIRED = 'Waiting', 'Done', 'Cancelled', 'Expired'
KIND = 'approve_on_phone'
SENT = 'sent_to_phone'
# A floor against flooding a phone with alerts, fixed in code: the same item is sent again at most this often.
RESEND_SECONDS = 30
# Several documents approved together (P183): the person's requests are counted in a window of this many seconds
# from the first; the first and the second are alerted, the rest are not. A mechanism fixed in code, not a setting.
BUNDLE_SECONDS = 10
BUNDLE_ABOUT = 'approvals'   # the alert that says "several wait": it names no sort of document
BUNDLE_MARK = 'several'      # what the bundle alert's mark is made from: no document
JOB = 'erpnext_drive_integrations.custom_hr.phone_requests.'
# Never sent to the phone: this record itself, and the records of the rules that guard it.
NOT_OFFERED = (REQUEST, 'Presence Incident', 'Data Import', 'Auto Repeat', 'Submission Queue')


def open_key(user, doctype, name):
    return f'{user}\n{doctype}\n{name}'[:140]


def _has_phone(user):
    return bool(frappe.db.exists('Mobile Device', {'user': user, 'enabled': 1}))


def offer(action, doctype, name, device, session=None):
    """Whether this refused action is sent to the person's phone instead (see the module text). Queues the job and
    answers True; False when it is not a case for the phone."""
    if action not in rules.PHONE_ONLY_ACTIONS or device not in rules.SECOND_DEVICES:
        return False
    if not doctype or not name or doctype in NOT_OFFERED or str(name).startswith('new-'):
        return False
    user = frappe.session.user
    try:
        if not frappe.db.exists(doctype, name) or not _has_phone(user) or not _opens_there(doctype, name, user):
            return False
        frappe.enqueue(JOB + 'open_job', queue='short', enqueue_after_commit=False, user=user, action=action,
                       doctype=doctype, name=name, device=device, session=session)
    except Exception:  # noqa: BLE001 - the offer never changes the refusal into an error
        frappe.log_error(title='Phone request not queued')
        return False
    return True


# Business documents the app decides on pages of its own, without a workflow (P283).
OWN_PAGES = ('Compensatory Leave Request', 'Attendance Request')


def without_route(doctype):
    """A business document the app cannot decide because its type has no approval route."""
    from erpnext_drive_integrations.notifications import approvals
    try:
        return doctype not in OWN_PAGES and approvals._decided_here(doctype) and not approvals.workflow_of(doctype)
    except Exception:  # noqa: BLE001 - it only chooses the sentence of a refusal
        return False


def _opens_there(doctype, name, user):
    """Whether the app can open this document for the person to decide it: "Sent to your phone" is said only then. A
    business document needs an approval route and a step this person may take now; our own records have their pages."""
    from erpnext_drive_integrations.notifications import approvals
    if doctype in OWN_PAGES or not approvals._decided_here(doctype):
        return True
    if approvals._why_not(doctype, name, user):
        return False
    return bool(approvals._actions(frappe.get_doc(doctype, name), user))


def name_document(doctype, name):
    """Beside the refusal's `code`, the answer carries `phone_request` (`doctype`, `name`), so the Desk's panel
    "Sent to your phone" knows which document to ask about. The same two words the person already sees on the page."""
    response = getattr(getattr(frappe, 'local', None), 'response', None)
    if isinstance(response, dict):
        response['phone_request'] = {'doctype': doctype, 'name': name}


def _row(user, doctype, name):
    return frappe.db.get_value(REQUEST, {'open_key': open_key(user, doctype, name)},
                               ['name', 'pushed_at', 'pushes', 'state'], as_dict=True)


def _too_soon(pushed_at, now):
    return bool(pushed_at) and (now - frappe.utils.get_datetime(pushed_at)).total_seconds() < RESEND_SECONDS


def open_job(user, action, doctype, name, device=None, session=None):
    """Background job: one waiting request for this person and document, and its alert. Answers the request's name,
    or None when nothing was sent (sent moments ago)."""
    now = frappe.utils.now_datetime()
    found = _row(user, doctype, name)
    # The document's version at this press (U1-a on #225, 5 December 2026): the phone warns when the document was
    # changed between the press on the computer and the look on the phone.
    pressed = _stamp(frappe.db.get_value(doctype, name, 'modified'))
    if found:
        if _too_soon(found.pushed_at, now):
            return None
        frappe.db.set_value(REQUEST, found.name, {'pushed_at': now, 'pushes': (found.pushes or 0) + 1,
                                                  'pressed_version': pressed,
                                                  'action': action, 'source_device': device,
                                                  'source_session': session}, update_modified=True)
        made = found.name
    else:
        doc = frappe.get_doc(dict(doctype=REQUEST, user=user, action=action, reference_doctype=doctype,
                                  reference_name=name, state=WAITING, source_device=device, source_session=session,
                                  pushed_at=now, pushes=1, pressed_version=pressed,
                                  open_key=open_key(user, doctype, name)))
        doc.flags.field_service = True
        try:
            made = doc.insert(ignore_permissions=True).name
        except frappe.UniqueValidationError:
            return None  # the same press arrived twice at the same moment; the other one sends it
    _after_commit(lambda: _alert(user, doctype, name, now, made))
    return made


def _after_commit(send):
    """The alert leaves only once the request is saved for good (the developer's question on #225, 6 December
    2026): otherwise a phone that reads its pending list the moment the alert arrives would find nothing and clear
    the alert. A rolled-back job sends nothing. Where the database offers no such hook, it is sent at once."""
    after = getattr(frappe.db, 'after_commit', None)
    if after is not None and hasattr(after, 'add'):
        after.add(send)
    else:
        send()


def _count(user):
    """How many requests of this person were sent in the window that is open now, this one included. The window
    starts with the first and is not made longer by the later ones. A counter that lost its end time (the cache
    was restarted between the two steps) gets one again, so it can never silence a person for good."""
    key = frappe.cache.make_key(f'p183:bundle:{user}')
    count = int(frappe.cache.incr(key))
    if count == 1 or frappe.cache.ttl(key) < 0:
        frappe.cache.expire(key, BUNDLE_SECONDS)
    return count


def _alert(user, doctype, name, now, made):
    """The first request of a window is alerted as always; the second sends the one alert for "several"; later
    ones send nothing. Without the cache each is alerted (as before this rule), never none."""
    try:
        count = _count(user)
    except Exception:  # noqa: BLE001 - the cache is away: one alert each
        count = 1
    if count == 1:
        push(user, doctype, name, now)
    elif count == 2:
        push_bundle(user, now)


def push(user, doctype, name, moment):
    """The alert to the person's phone: the kind, the sort of thing and the person's own mark for it. Nothing that
    says what it is. Answers how many phones took it (0 without alerts set up; the item still waits in the Inbox)."""
    from erpnext_drive_integrations.notifications import rules as notice_rules
    from erpnext_drive_integrations.notifications import service as notices
    sender = notices._sender()
    if not sender:
        return 0
    return sender.deliver([user], KIND, notice_rules.about(doctype), {user: notices._mark(user, doctype, name)},
                          notice_rules.phone_fields(notice_rules.DECIDE),
                          seqs={user: notice_rules.sequence(moment)})


def push_bundle(user, moment):
    """The one alert for several requests: it says only that several wait (`about` = `approvals`), with a mark
    that stands for no document, so the phone opens its pending list."""
    from erpnext_drive_integrations.notifications import rules as notice_rules
    from erpnext_drive_integrations.notifications import service as notices
    sender = notices._sender()
    if not sender:
        return 0
    return sender.deliver([user], KIND, BUNDLE_ABOUT, {user: notices._mark(user, REQUEST, BUNDLE_MARK)},
                          notice_rules.phone_fields(notice_rules.DECIDE),
                          seqs={user: notice_rules.sequence(moment)})


def _close(names, state, why=None):
    now = frappe.utils.now_datetime()
    for name in names:
        frappe.db.set_value(REQUEST, name, {'state': state, 'open_key': None, 'closed_at': now,
                                            'closed_because': why}, update_modified=True)
    return len(names)


def _waiting(user, **more):
    return frappe.get_all(REQUEST, filters=dict({'user': user, 'state': WAITING}, **more), pluck='name')


def done(user, doctype, name):
    """The decision passed the fixed rule on the phone: the person's waiting request for it is done. In the
    decision's own transaction, so a decision that fails afterwards leaves the request waiting."""
    if not doctype or not name:
        return 0
    return _close(_waiting(user, reference_doctype=doctype, reference_name=name), DONE)


def closed(doctype, name, state=DONE, why=None):
    """The document was decided, or is no longer in the state it was pressed in: nobody's computer waits for it. In the
    deciding save's own transaction."""
    return _close(frappe.get_all(REQUEST, filters={'reference_doctype': doctype, 'reference_name': name, 'state': WAITING},
                                 pluck='name'), state, why)


def cancel_all(user, why):
    """The kill switch: every waiting request of the person is cancelled (each was started on a device it ends)."""
    return _close(_waiting(user), CANCELLED, why)


def expire(now=None):
    """Hourly: a request that waited longer than `phone_request_keep_hours` is closed as Expired. The item itself
    still waits in the person's Inbox."""
    from erpnext_drive_integrations.custom_hr import presence
    now = now or frappe.utils.now_datetime()
    limit = now - datetime.timedelta(hours=presence.setting('phone_request_keep_hours'))
    return _close(frappe.get_all(REQUEST, filters={'state': WAITING, 'creation': ['<', limit]}, pluck='name',
                                 limit=1000), EXPIRED, 'not decided in time')


def _stamp(moment):
    from erpnext_drive_integrations.notifications import rules as notice_rules
    return notice_rules.stamp(moment)


def pending():
    """The app's `phone_pending`: what was sent to this phone and is not decided yet, oldest first."""
    from erpnext_drive_integrations.custom_hr import presence
    from erpnext_drive_integrations.notifications import rules as notice_rules
    from erpnext_drive_integrations.notifications import service as notices
    if presence.request_device() != rules.PHONE:
        presence.refuse(_('Only your phone can do this.'), rules.PHONE_ONLY)
    user = frappe.session.user
    rows = frappe.get_all(REQUEST, filters={'user': user, 'state': WAITING}, fields=[
        'name', 'action', 'reference_doctype', 'reference_name', 'pushed_at', 'source_device',
        'pressed_version'],
        order_by='pushed_at asc', limit=200)
    items, gone = [], []
    for row in rows:
        modified = frappe.db.get_value(row['reference_doctype'], row['reference_name'], 'modified')
        if modified is None:
            gone.append(row['name'])  # the document was deleted: nothing to decide
            continue
        items.append({'mark': notices._mark(user, row['reference_doctype'], row['reference_name']),
                      'doctype': row['reference_doctype'], 'name': row['reference_name'], 'action': row['action'],
                      'about': notice_rules.about(row['reference_doctype']), 'version': _stamp(modified),
                      'pressed_version': row.get('pressed_version') or None,
                      'pushed_at': _stamp(row['pushed_at']), 'from': row.get('source_device') or None})
    if gone:
        _close(gone, CANCELLED, 'the document is gone')
    return {'items': items, 'count': len(items)}


# ---------- the computer's side ----------

def status(doctype, name):
    """For the computer that started it: `state` (`waiting`, `done`, `cancelled`, `expired`, or `none` when nothing
    was sent for this document), `pushed_at`, `pushes` and `resend_after_s`."""
    user = frappe.session.user
    rows = frappe.get_all(REQUEST, filters={'user': user, 'reference_doctype': doctype, 'reference_name': name},
                          fields=['state', 'pushed_at', 'pushes', 'closed_at'], order_by='creation desc', limit=1)
    if not rows:
        return {'state': 'none'}
    row, now = rows[0], frappe.utils.now_datetime()
    wait = 0
    if row['state'] == WAITING and row.get('pushed_at'):
        wait = max(0, RESEND_SECONDS - int((now - frappe.utils.get_datetime(row['pushed_at'])).total_seconds()))
    return {'state': row['state'].lower(), 'pushed_at': _stamp(row.get('pushed_at')), 'pushes': row.get('pushes') or 0,
            'closed_at': _stamp(row.get('closed_at')), 'resend_after_s': wait}


def _mine(doctype, name):
    from erpnext_drive_integrations.custom_hr import presence
    found = _row(frappe.session.user, doctype, name)
    if not found:
        presence.refuse(_('Nothing is waiting on your phone for this.'), 'no_request', frappe.ValidationError)
    return found


def resend(doctype, name):
    """ "Send again": the same request, its alert once more."""
    from erpnext_drive_integrations.custom_hr import presence
    found, now, user = _mine(doctype, name), frappe.utils.now_datetime(), frappe.session.user
    if _too_soon(found.pushed_at, now):
        presence.refuse(_('It was sent a moment ago. Look at your phone, or try again shortly.'), 'too_soon',
                        frappe.ValidationError)
    frappe.db.set_value(REQUEST, found.name, {'pushed_at': now, 'pushes': (found.pushes or 0) + 1},
                        update_modified=True)
    frappe.enqueue(JOB + 'push', queue='short', enqueue_after_commit=True, user=user, doctype=doctype, name=name,
                   moment=now)
    return status(doctype, name)


def cancel(doctype, name):
    """Cancel on the computer: the request is closed; the item stays where it was."""
    found = _mine(doctype, name)
    _close([found.name], CANCELLED, 'cancelled on the computer')
    return status(doctype, name)
