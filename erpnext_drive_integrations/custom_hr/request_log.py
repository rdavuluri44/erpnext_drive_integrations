"""Request IDs on the app's saves (P103; owner, 27 November 2026).

The app gives every save one request ID, which is also its tracking number. The calls that make a record already
keep it on the record (`request_id` and `capture_id` on Field Attendance Entry). The calls that only change one
(`submit`, `self_check_out`, `verify`, `review`, `review_many`) had none and were repeat-safe only through the
record's state. `once` gives them the same promise: a call sent twice with the same ID is carried out once, and
the second answer is the first one.

`status` is "what happened to my request ID": for the signed-in person's own IDs only.

A call without an ID works as before, so an older app is not turned away.

P157 (owner, 1 December 2026, "all as recommended"; the developer's S-I1 to S-I9): every write the phone app makes
takes the ID, as the argument `request_id` or, when that is not sent, the `X-Request-ID` header; a fingerprint of
what was sent is kept beside the first answer, and the same ID with other content is refused
(`request_id_mismatch`); `status` answers for every write, and says plainly when an ID never arrived.

Late saves (owner, 6 December 2026, OUT-1 item 3): a write the phone kept without signal and sent later carries its own
time; `late_save` checks it and `once` keeps it on the row (`made_on_phone_at`).
"""
import contextlib
import functools
import hashlib
import json
import re
from datetime import timedelta

import frappe

LOG = 'App Request'
ENTRY = 'Field Attendance Entry'
ID = re.compile(r'[A-Za-z0-9_-]{16,80}')
# The key a call is kept under: the app's ID, or the app's ID with the call's own part (`<attempt_id>:pick`, P157
# re-review), so one attempt ID can name a face check and the pick that follows it.
KEY = re.compile(r'[A-Za-z0-9_-]{16,80}(:[a-z]{1,10})?')
KEEP_DAYS = 90  # the default; the admin setting `request_keep_days` (Field Face Settings, 90 to 365) decides
USED = 'This request identifier is already used.'
MISMATCH = 'This request identifier was already used for a different request. Make a new one for this request.'
HEADER = 'X-Request-ID'
IN_PROGRESS = 'This request is still being carried out. Wait a moment and send it again.'
NEEDED = 'This request has no request identifier. Update the app.'
PAYLOAD = 'The request could not be read. Update the app.'
# A row written down whose answer never came: its call ended without committing an answer (the review of P157 found
# one path that committed early). No request runs this long (the web server stops a request after a few minutes), so
# such a row is abandoned: it is removed and the call is carried out, instead of answering `in_progress` for the whole
# keep time.
ABANDONED_AFTER = timedelta(minutes=10)


def clean(request_id):
    """The ID as text; None when the caller sent none; refused when it is not an ID."""
    if request_id is None or request_id == '':
        return None
    if not isinstance(request_id, str) or not ID.fullmatch(request_id):
        refuse('The request identifier is not valid.', 'request_id_invalid')
    return request_id


def _header():
    """The `X-Request-ID` header when it is an ID; None otherwise. Looked up when needed, so a job or a test's small
    fake Frappe without it still works (as handshake.app_version)."""
    read = getattr(frappe, 'get_request_header', None)
    try:
        header = read(HEADER) if read else None
    except RuntimeError:  # no request at all (a background job, `bench execute`): Frappe's request is not bound
        header = None
    return header if isinstance(header, str) and ID.fullmatch(header) else None


def given(request_id=None, header=True):
    """The ID of this call: the argument when sent, else the `X-Request-ID` header (P157, S-I1). A header that is not
    an ID (some other tool's tracing value) is ignored rather than refused, so it never turns a call away. When both
    are sent and differ, the call is refused (`request_id_mismatch`): one of them would be a different request.
    `header=False` for a call kept under another ID (`capture_id`, `client_id`, `attempt_id`)."""
    sent = _header() if header else None
    if request_id not in (None, ''):
        if sent and isinstance(request_id, str) and sent != request_id:
            refuse(MISMATCH, 'request_id_mismatch')
        return request_id
    return sent


def native():
    """True for a call from the phone app, which always sends `X-App-Version` (P158). The web pages send none."""
    from erpnext_drive_integrations.custom_hr import handshake
    return handshake.app_version() is not None


def payload(value):
    """A call's `payload` as an object (a JSON text is read); anything else is refused plainly (`payload_invalid`)
    rather than failing as a server error."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            value = None
    if not isinstance(value, dict):
        refuse(PAYLOAD, 'payload_invalid')
    return value


def fingerprint(content):
    """A fingerprint of what the call was sent (P157, S-I2): only the hash is kept, never the content itself."""
    if content is None:
        return None
    return hashlib.sha256(json.dumps(content, sort_keys=True, default=str).encode()).hexdigest()


def keep_days():
    """How long an ID is kept: the admin setting, never below 90 days (a phone may stay offline that long). Before the
    settings exist (a site not yet migrated) the settings module answers the default itself."""
    from erpnext_drive_integrations.custom_hr import face_settings
    return max(KEEP_DAYS, int(face_settings.value('request_keep_days')))


def answer(result, request_id, repeated=False):
    """The call's own answer with the ID in it. A list (`review_many`) is wrapped, since a list has no place for it."""
    out = dict(result) if isinstance(result, dict) else {'results': result}
    out['request_id'] = request_id
    if repeated:
        out['repeated'] = True
    return out


def refuse(message, code, exc=None):
    """Refuse with the sentence and, beside it in the answer, a `code` the app can tell apart without reading the
    sentence (P157; the same as attendance's `service.stop` and the face calls' `face_service.refuse`)."""
    response = getattr(getattr(frappe, 'local', None), 'response', None)
    if isinstance(response, dict):
        response['code'] = code
    if exc:
        frappe.throw(message, exc)
    frappe.throw(message)


def give_back(restore):
    """A one-use value of the cache was used up inside this call: `restore` puts it back when the call is rolled back
    after any failure without a `code` (the database undid it, or it broke), so the app's own resend finds it. A refusal
    (its `code` is in the answer by then) keeps it used up, and a commit empties `after_rollback`."""
    after_rollback = getattr(getattr(frappe, 'db', None), 'after_rollback', None)
    if after_rollback is not None and hasattr(after_rollback, 'add'):
        after_rollback.add(lambda: None if (frappe.local.response or {}).get('code') else restore())


def in_progress():
    """The first call with this ID has not finished, or the database undid this one (`once`): the app waits a moment and
    sends the same call again (409, like a conflict; this call changed nothing in the database)."""
    refuse(IN_PROGRESS, 'in_progress', frappe.DuplicateEntryError)


def _busy():
    """The database's "another call holds this row" errors: the wait for the first call's lock ran out
    (`innodb_lock_wait_timeout`), or the database broke a lock cycle among several repeats. Looked up when needed, so
    a test's small fake Frappe without them still works."""
    return tuple(error for error in (getattr(frappe, 'QueryTimeoutError', None),
                                     getattr(frappe, 'QueryDeadlockError', None)) if error)


def _same_content(row, method, digest):
    """False when the row was made by this call with other content. Rows kept before P157 have no fingerprint and
    are not compared; Tasks kept theirs, shortened, in the call's name (`team_tasks.add:<20 characters>`)."""
    if not digest:
        return True
    if row.get('content_digest'):
        return row.content_digest == digest
    if row.method != method and ':' in row.method:
        return row.method.split(':', 1)[1] == digest[:20]
    return True


def _abandoned(row):
    """A row written down long ago whose answer never came (see ABANDONED_AFTER)."""
    created = row.get('creation')
    if not created:
        return False
    try:
        created = frappe.utils.get_datetime(created)
        return frappe.utils.now_datetime() - created > ABANDONED_AFTER
    except (AttributeError, TypeError, ValueError):  # a creation time that cannot be read: not abandoned
        return False


def _earlier(method, request_id, user, current=False, digest=None):
    """The answer the first call with this ID got, or None when there was none. An ID belongs to the person and
    the call that used it first: nobody learns from an ID what someone else did.

    `current` (P157) is a locking read. Under MariaDB's InnoDB, at REPEATABLE READ, a plain read answers from the
    snapshot the transaction took at its first read, early in the request: a row another call committed after that
    is not seen by it, however often it is read again. A locking read is the exception InnoDB makes: it reads the
    newest committed row, and waits while another transaction still holds that row. It is a shared lock
    (`LOCK IN SHARE MODE`), not `FOR UPDATE`: InnoDB's duplicate-key error has already left this call holding a
    shared lock on the row, and several repeats each upgrading theirs to an exclusive lock would deadlock one another;
    shared locks do not conflict among themselves. (READ COMMITTED would see the row too, but a running transaction
    cannot change its isolation, and a second connection would not wait for the first call's lock.) The plain read
    stays first, because a locking read of an ID nobody used yet locks the gap in the index, and two first calls
    holding the same gap deadlock on their inserts.

    MariaDB 11.6 and later (we run 11.8) switch `innodb_snapshot_isolation` on by default: a locking read (and a
    write) that meets a row changed after the snapshot is then refused ("Record has changed since last read", which
    Frappe raises as QueryDeadlockError) instead of reading the newest row. The resend is
    then answered `in_progress`, having done nothing, and the request is rolled back; the app's next resend
    is a new transaction whose snapshot already holds the first call's row, and its plain read gives the first
    answer. Either way a resend is never carried out twice and never refused as "already used"."""
    try:
        if current:
            rows = frappe.db.sql(f'SELECT `name`, `creation`, `user`, `method`, `outcome`, `content_digest` FROM '
                                 f'`tab{LOG}` WHERE `request_id` = %s LOCK IN SHARE MODE', (request_id,), as_dict=True)
            row = rows[0] if rows else None
        else:
            row = frappe.db.get_value(LOG, {'request_id': request_id},
                                      ['name', 'creation', 'user', 'method', 'outcome', 'content_digest'], as_dict=True)
    except _busy():
        in_progress()
    if not row:
        return None
    if row.user != user or row.method.split(':', 1)[0] != method:
        refuse(USED, 'request_id_used')
    if not _same_content(row, method, digest):
        refuse(MISMATCH, 'request_id_mismatch')
    if not row.outcome:
        if _abandoned(row):
            # Its call ended without its answer long ago: nothing will finish it. Removed, and this call carries the
            # request out (the review of P157).
            frappe.db.delete(LOG, {'name': row.name})
            return None
        # Written down, but its answer is not (yet) there: the first call is still running. A locking read waits for
        # it; when even that finds no answer, the app is told to wait.
        return in_progress() if current else _earlier(method, request_id, user, current=True, digest=digest)
    return answer(json.loads(row.outcome), request_id, repeated=True)


def once(method, request_id, action, reference=None, reference_doctype=None, content=None, required=True, header=True,
         refresh=None, part=None, made_on_phone_at=None):
    """Carry `action` out once for this request ID and answer the same on every repeat.

    The ID is written down first, inside the same transaction as the action: a second call that arrives while the
    first still runs waits for it at the unique index (InnoDB holds the insert until the first call's transaction
    ends) and then gets the first answer, read with a lock, since its own snapshot is older than the first call's
    row (P157). When the wait runs out it is answered `in_progress`. If the action is refused, nothing is kept,
    so the same ID can be sent again after the person corrected what was wrong.

    `content` is what the call was sent (P157): its fingerprint is kept, and a repeat with other content is refused
    (`request_id_mismatch`) instead of answering the first answer for something else. Without an argument the ID
    comes from the `X-Request-ID` header (`given`; `header=False` for a call kept under another ID).

    `required` (owner, 1 December 2026: there is no older phone app; the first release is the first): a write from
    the phone app (`X-App-Version` sent) without an ID is refused (`request_id_needed`); the web pages, which send no
    app version, work as before.

    `refresh` gives the fields of an answer that describe now, not then (the clock, the phone's state, the limits,
    the restore marker): a repeat gets the first answer with them read again (the review of P157).

    `part` keeps the call under `<request_id>:<part>` (a pick under its attempt's ID, `face_identify`).

    `reference` may be a function of the answer, for a call whose record is named only once it is made.

    `made_on_phone_at` (owner, 6 December 2026, OUT-1 item 3): a late save's own time, on the server's clock
    (`late_save.when`), kept beside the row's `creation` (when it arrived).

    A database deadlock, or "Record has changed since last read", inside `action` undoes the whole transaction, this
    row with it. Many steps log their own error and go on (a log row, a notice, one step of a block), so `action` can
    still end with "done" for work that is no longer there. The row is therefore looked for before the answer goes out:
    gone, the call is answered `in_progress` and the app sends it again. Checked here, after the action, and not at each
    of those steps: what a call does outside the database (suspending a key, ending sessions) is then still done. A lock
    wait that ran out undoes its own statement only: the row is there, and that step's own error stands.
    What must stay of an undone call, in case nobody sends it again, is written then (`_tell_undone`)."""
    request_id = clean(given(request_id, header))
    if request_id and part:
        request_id = f'{request_id}:{part}'
    if not request_id:
        if required and native():
            refuse(NEEDED, 'request_id_needed')
        return action()
    user = frappe.session.user
    digest = fingerprint(content)
    earlier = _earlier(method, request_id, user, digest=digest)
    if earlier:
        return fresh(earlier, refresh)
    from erpnext_drive_integrations.custom_hr import handshake
    # P158: the app version that sent it (X-App-Version), so a fault can be traced to the app that made it.
    kept = dict(doctype=LOG, request_id=request_id, user=user, method=method,
                app_version=handshake.app_version(), content_digest=digest)
    if made_on_phone_at is not None:
        kept['made_on_phone_at'] = made_on_phone_at
    row = frappe.get_doc(kept)
    row.flags.field_service = True
    try:
        row.insert(ignore_permissions=True)
    except frappe.UniqueValidationError:
        # The first call's transaction has ended (InnoDB waited for it): its row is there, but only a locking read
        # sees it.
        frappe.clear_messages()
        earlier = _earlier(method, request_id, user, current=True, digest=digest)
        return fresh(earlier, refresh) if earlier else in_progress()
    except _busy():
        in_progress()
    result = action()
    values = {'outcome': json.dumps(result, default=str)}
    if callable(reference):  # the record the call made, named only by its answer (leave_apply)
        reference = reference(result)
    if reference:
        # The record the call was about: an attendance entry, or what the caller names (P159: a team request).
        values.update(reference_doctype=reference_doctype or ENTRY, reference_name=reference)
    frappe.db.set_value(LOG, row.name, values, update_modified=False)
    if not frappe.db.get_value(LOG, {'name': row.name}, 'name'):
        # The database undid everything since the row was written (see above). What the action wrote after that (its log
        # row, an alert) belongs to nothing any more: rolled back here, whatever becomes of the refusal.
        # Before `in_progress` sets its code: `give_back` must not take this for a refusal.
        frappe.db.rollback()
        # The rollback removes the steps' own Error Log rows too. In the log file, at `error`: a live site keeps no less.
        frappe.logger().error(f'{method}: the database undid request {request_id}; answered in_progress')
        if method == 'person_block':
            _tell_undone(reference)
        in_progress()
    return answer(result, request_id)


def _tell_undone(person):
    """The admin alert of a block the database undid. The one commit of a call that keeps its ID, only right after the
    rollback of all it did: nothing else is kept with it, and the refusal that follows rolls nothing of it back. It
    never stops that refusal. Named here and not by `api.person_block`: that function is part of the apps' contract."""
    try:
        from erpnext_drive_integrations.custom_hr import admin_tools
        admin_tools.tell_unfinished(person)
        frappe.db.commit()
    except Exception as error:  # noqa: BLE001
        frappe.logger().error(f'person_block: the alert of an undone block was not written ({type(error).__name__})')
        with contextlib.suppress(Exception):  # the connection itself may be gone
            frappe.db.rollback()


def fresh(earlier, refresh):
    """A repeat's first answer with the fields that describe now read again (see `once`)."""
    if refresh:
        earlier.update(refresh() or {})
    return earlier


def is_repeat(method, request_id, header=True):
    """True when this person's call already has a kept answer under this ID: a resend that will only get the first
    answer. Rate limits do not count it (the review of P157). Never refuses: a bad ID is left for the call itself."""
    sent = _header() if header else None
    if request_id not in (None, '') and sent and sent != request_id:
        return False  # refused by the call itself (request_id_mismatch)
    request_id = request_id if request_id not in (None, '') else sent
    if not (isinstance(request_id, str) and KEY.fullmatch(request_id)):
        return False
    row = frappe.db.get_value(LOG, {'request_id': request_id, 'user': frappe.session.user}, ['method', 'outcome'],
                              as_dict=True)
    return bool(row and row.outcome and row.method.split(':', 1)[0] == method)


def repeats_unlimited(method, id_of, limited, header=True):
    """Decorate a call so that `limited` (a rate limit) counts new calls only: a resend with a kept answer goes
    straight to the call, which answers the first answer. `id_of(kwargs)` finds the call's ID in what it was sent."""
    def decorate(fn):
        inner = limited(fn)

        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            if is_repeat(method, id_of(kwargs), header):
                return fn(*args, **kwargs)
            return inner(*args, **kwargs)
        return wrapper
    return decorate


def status(request_id):
    """What happened to one of the signed-in person's own request IDs (P103, P157): the call made with it and its
    answer, and the attendance entry it made, with its state now and how many notices were written about it.

    Every write the app makes is covered: each keeps its ID here. `save_capture`, `face_capture` and `upload_photo`
    keep theirs under the attempt's own ID (`capture_id`, `client_id`), which is what a resend sends again.

    `received` says whether the server has the ID. An ID never received, one refused (a refusal keeps nothing, so the
    same ID can be sent again) and one of someone else all answer `received: false` with `state: "not_received"`:
    the app sends the call again with the same ID, and gets the first answer, the refusal, or the work done once.
    A call still running answers the same, since its row is not yet visible to another request; a resend then waits
    for it (`in_progress` at worst).

    RS-1 (10 December 2026): a row written down without its answer is `in_progress` only while it is young. One older
    than ABANDONED_AFTER was abandoned (its call ended without its answer): the ID answers `not_received`, so the app
    sends the call again instead of waiting for ever. The row is left for that resend: `once` removes it and carries
    the call out. (`request_status` is a GET, which writes nothing.) ABANDONED_AFTER stays above the longest a request
    or a job may run on the server (the web server's and the workers' timeouts)."""
    user = frappe.session.user
    if isinstance(request_id, str) and KEY.fullmatch(request_id) and ':' in request_id:
        pass  # a call kept with its own part (`<attempt_id>:pick`)
    else:
        request_id = clean(request_id)
    if not request_id:
        refuse('Give the request identifier.', 'request_id_needed')
    found = []
    row = frappe.db.get_value(LOG, {'request_id': request_id, 'user': user},
                              ['name', 'method', 'creation', 'reference_name', 'outcome'], as_dict=True)
    if row and not row.outcome and _abandoned(row):
        row = None  # abandoned: answered as never received; the resend's `once` removes it
    if row:
        from erpnext_drive_integrations.custom_hr import send_token
        send_token.check_logged_call(row.method)  # BG-1b: a send-only token reads only what it may send
        found.append({'what': 'call', 'method': row.method.split(':', 1)[0], 'at': str(row.creation),
                      'entry': row.reference_name,
                      'answer': json.loads(row.outcome) if row.outcome else None,
                      'state_now': row.reference_name and frappe.db.get_value(ENTRY, row.reference_name, 'state')})
    entry = None
    for field in ('request_id', 'last_capture_id'):
        entry = frappe.db.get_value(ENTRY, {field: request_id, 'captured_by': user},
                                    ['name', 'state', 'revision', 'creation'], as_dict=True)
        if entry:
            break
    if entry:
        found.append({'what': 'record', 'entry': entry.name, 'at': str(entry.creation), 'state_now': entry.state,
                      'revision': entry.revision,
                      'notices': frappe.db.count('Notification Log', {'document_type': ENTRY,
                                                                      'document_name': entry.name})})
    received = bool(found)
    # A call written down without its answer yet is still running (or was abandoned; its resend carries it out).
    running = bool(row) and not row.outcome
    return {'request_id': request_id, 'received': received,
            'state': 'in_progress' if running else 'done' if received else 'not_received',
            'keep_days': keep_days(), 'found': found}


def purge():
    """Daily: an ID is kept `request_keep_days` (default 90, never less). After that a repeat would be carried out
    again, and its record's state decides."""
    frappe.db.delete(LOG, {'creation': ['<', frappe.utils.add_days(frappe.utils.now_datetime(), -keep_days())]})
