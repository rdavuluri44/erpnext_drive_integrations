"""Send alerts to phones through Google's Firebase Cloud Messaging (FCM HTTP v1), as a background job.

The service-account key is a file on the server, named in site_config as `mobile_push_fcm_key_file`; it is never
in the repository. Without it nothing is sent and nothing fails.
"""
import datetime
import json
import random
import time
import uuid

import frappe
import jwt
import requests

from erpnext_drive_integrations.mobile_push import rules

SCOPE = 'https://www.googleapis.com/auth/firebase.messaging'
TOKEN_URL = 'https://oauth2.googleapis.com/token'
CACHE_KEY = 'mobile_push_fcm_access'
SEND = 'Mobile Push Send'
SEND_FIELDS = ['name', 'state', 'user', 'kind', 'attempts', 'first_try', 'next_try', 'device', 'token_hash', 'record',
               'alert_id', 'message']
QUEUE = 'push'
JOB = 'erpnext_drive_integrations.mobile_push.sender.'


def configured():
    return bool(frappe.conf.get('mobile_push_fcm_key_file'))


def _key():
    with open(frappe.conf.get('mobile_push_fcm_key_file'), encoding='utf-8') as f:
        return json.load(f)


def _access_token(key):
    """A short-lived Google token signed with the key (RS256), kept until a minute before it expires."""
    cached = frappe.cache.get_value(CACHE_KEY)
    if cached and cached[1] > time.time() + 60:
        return cached[0]
    now = int(time.time())
    assertion = jwt.encode({'iss': key['client_email'], 'scope': SCOPE, 'aud': TOKEN_URL, 'iat': now, 'exp': now + 3600},
                           key['private_key'], algorithm='RS256')
    response = requests.post(TOKEN_URL, data={'grant_type': 'urn:ietf:params:oauth:grant-type:jwt-bearer',
                                              'assertion': assertion}, timeout=10)
    response.raise_for_status()
    body = response.json()
    life = int(body.get('expires_in', 3600))
    frappe.cache.set_value(CACHE_KEY, [body['access_token'], now + life], expires_in_sec=life)
    return body['access_token']


def queue():
    """P299 (S4 on #225): pushes go to their own queue `push` once the site lists it under `workers` in
    common_site_config.json (with a worker started for it), so a long face sync or send drain on `short` never holds up
    an approval alert. Until then `short`, as before: Frappe refuses a queue it does not know, and that would stop every
    save that alerts. The watchdog keeps an alert open in the admin inbox while the push queue is not set up."""
    return QUEUE if QUEUE in (frappe.conf.get('workers') or {}) and _push_worker() else 'short'


WORKER_KEY = 'mobile_push_queue_worker'


def _qname(queue_type):
    """RQ's full name of one of this bench's queues, as Frappe makes it (`generate_qname`; the bench id and the type
    before that function existed)."""
    from frappe.utils import background_jobs
    make = getattr(background_jobs, 'generate_qname', None)
    return make(queue_type) if make else f'{background_jobs.get_bench_id()}:{queue_type}'


def _push_worker():
    """Whether a live worker listens on this bench's push queue: a queue named in the configuration but without a
    worker would hold every alert, so `short` is used then (P299 review). RQ is asked at most once a minute, and the
    choice changes only after two readings in a row disagree with it, so a worker list that flickers does not move
    jobs back and forth."""
    state = frappe.cache.get_value(WORKER_KEY)   # [choice, readings against it, when RQ was last asked]
    now = time.time()
    if state and now - state[2] < 60:
        return bool(state[0])
    try:
        from frappe.utils.background_jobs import get_workers
        mine = _qname(QUEUE)   # this bench's push queue, never another bench's on the same Redis
        reading = int(any(name == mine for worker in get_workers() for name in worker.queue_names()))
    except Exception:  # noqa: BLE001 - RQ cannot be asked: `short`, which every site has a worker for
        reading = 0
    if not state or reading == state[0]:
        choice, against = reading, 0
    elif state[1] + 1 >= 2:
        choice, against = reading, 0
    else:
        choice, against = state[0], state[1] + 1
    frappe.cache.set_value(WORKER_KEY, [choice, against, now], expires_in_sec=24 * 3600)
    return bool(choice)


def enqueue_once(method, job_id, **kwargs):
    """Queue a job once by its id on the current `queue()` (P299). A job with that id still waiting on another queue
    (the push worker died, or the queue changed) is deleted first and queued again here, so it waits a minute or two,
    not until a worker for the old queue comes back. One queued or running on the current queue is left alone."""
    target = queue()
    try:
        from frappe.utils.background_jobs import get_job
        job = get_job(job_id)
        if job and job.get_status() == 'queued' and job.origin != _qname(target):
            job.delete()
    except Exception:  # noqa: BLE001 - RQ cannot be asked: `deduplicate` below still keeps it to one job
        pass
    frappe.enqueue(method, queue=target, job_id=job_id, deduplicate=True, **kwargs)


def send(users, kind, about=None, marks=None, extra=None, include_actor=False, seqs=None):
    """Queue one alert for these people; it goes out after the current transaction commits, so a save is never
    slowed down or undone by Google. The person whose action caused it is left out, unless the message is for
    their phone too (`include_actor`: an alert to remove). `marks` gives each person's own mark for the thing, and
    `seqs` (S5) each person's sequence for it (`rules.message`)."""
    users = rules.recipients(users, None if include_actor else frappe.session.user)
    if users and configured():
        frappe.enqueue(JOB + 'deliver', queue=queue(), enqueue_after_commit=True,
                       users=users, kind=kind, about=about, marks=marks, extra=extra, seqs=seqs)


# What can go wrong on the way to Google without being our mistake: the key file missing or unreadable, a key
# without its fields, Google's sign-in or sending refused, no network. None of it may stop the caller (P123 review:
# the notification service sends inline and falls back to mail when no phone took the message).
TROUBLE = (OSError, ValueError, KeyError, TypeError, requests.RequestException, jwt.PyJWTError)


def _transient(error):
    """Network trouble, or Google busy while signing in (429, 500, 503): tried again later (P299)."""
    if isinstance(error, (requests.ConnectionError, requests.Timeout)):
        return True
    return isinstance(error, requests.HTTPError) and \
        getattr(error.response, 'status_code', None) in rules.RETRY_STATUSES


def _google():
    """The address to send to and the signed-in header; raises one of TROUBLE."""
    key = _key()
    return (f"https://fcm.googleapis.com/v1/projects/{key['project_id']}/messages:send",
            {'Authorization': f'Bearer {_access_token(key)}'})


def _try(google, token, message):
    """One try of one message: (outcome, Google's answer as a short text, Retry-After in seconds or None)."""
    try:
        response = requests.post(google[0], json={'message': dict(message, token=token)}, headers=google[1],
                                 timeout=10)
    except requests.RequestException as error:
        return (rules.RETRY if _transient(error) else rules.FAILED), type(error).__name__, None
    try:
        body = response.json()
    except ValueError:
        body = None
    after = (getattr(response, 'headers', None) or {}).get('Retry-After')
    utc = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    return rules.outcome(response.status_code, body), str(response.status_code), rules.retry_after(after, utc)


def _log(kind, result, attempt):
    """P299: one line per try, for following a send in the worker log: the kind, sent / retry / failed, the try.
    Never the address, the person or the message."""
    frappe.logger('mobile_push').info(f'push {kind} {result} attempt {attempt}')


def deliver(users, kind, about=None, marks=None, extra=None, seqs=None, record=None):
    """Background job: one data message per phone of these people. A dead address is deleted (P158). Returns how
    many phones Google took the message for, and never raises for Google's or the key's trouble.

    P299 (S1 on #225): a phone Google did not take the message for because of network trouble or a busy answer (429,
    500, 503) gets a `Mobile Push Send` row and is tried again by `sweep` with growing waits for up to 60 minutes
    (`rules.next_try`); `pending(record)` then says so, and the caller can wait before mailing. `record` (a
    Notification Record's name) ties the tries to it: the record is marked reached when a later try is taken, and
    the service is told when the tries end without it. Every message carries an `alert_id`, the same in every try."""
    devices = frappe.get_all('Mobile Device', filters={'user': ['in', users], 'enabled': 1}, fields=['name', 'user', 'token'])
    if not devices or not configured():
        return 0
    google, trouble = None, None
    try:
        google = _google()
    except TROUBLE as error:
        if not _transient(error):
            frappe.log_error('Mobile push not sent', f'No Google access ({type(error).__name__}, {kind}).')
            return 0
        trouble = type(error).__name__
    alert, now, accepted = rules.alert_id(record) if record else uuid.uuid4().hex[:24], frappe.utils.now_datetime(), 0
    for device in devices:
        mark, seq = (marks or {}).get(device.user), (seqs or {}).get(device.user)
        message = rules.message(device.token, kind, about, mark, extra, seq, alert)['message']
        del message['token']  # the address is read from the phone's record at each try, never kept with the send
        answer = _try(google, device.token, message) if google else (rules.RETRY, trouble, None)
        row = dict(user=device.user, kind=kind, attempts=0, first_try=now, device=device.name,
                   token_hash=rules.token_hash(device.token), record=record, alert_id=alert, message=message)
        accepted += _settle(row, *answer, now=now) == rules.SENT
    return accepted


def last_alert(user, kind):
    """Background job (P396): one content-free message to the phones of an account that was just switched off, tried once,
    then those phones' records are deleted for good. Until then they are switched off (`events.on_user_update`), so
    nothing else reaches them; should this job be lost, the daily clean-up deletes them."""
    devices = frappe.get_all('Mobile Device', filters={'user': user, 'enabled': 0}, fields=['name', 'token'])
    try:
        google = _google() if devices and configured() else None
    except TROUBLE:
        google = None
    for device in devices:
        if google:
            message = rules.message(device.token, kind, alert=uuid.uuid4().hex[:24])['message']
            _log(kind, _try(google, device.token, message)[0], 1)
        frappe.delete_doc('Mobile Device', device.name, ignore_permissions=True, force=True, delete_permanently=True)


def _settle(row, outcome, answer, after, now):
    """Write down one try of a send (`row`: its stored fields; `name` once it is kept) and answer `sent`, `retry` or
    `failed`."""
    attempt = (row.get('attempts') or 0) + 1
    if outcome == rules.RETRY:
        when = rules.next_try(attempt, 429 if answer == '429' else None, after, row['first_try'], now, random.random())
        if when:
            # P352: the phone and the fingerprint of the address of this try, so a later answer is matched to it
            values = dict(state=rules.RETRY, attempts=attempt, next_try=when, last_answer=answer, device=row['device'],
                          token_hash=row.get('token_hash'))
            if row.get('name'):
                frappe.db.set_value(SEND, row['name'], values, update_modified=False)
            else:
                kept = frappe.new_doc(SEND)
                kept.update(dict(row, message=json.dumps(row['message']), **values))
                kept.insert(ignore_permissions=True)
            _log(row['kind'], rules.RETRY, attempt)
            return rules.RETRY
        frappe.log_error('Mobile push given up',
                         f'Google did not take a {row["kind"]} alert in 60 minutes ({attempt} tries, last {answer}).')
        outcome = rules.FAILED
    elif outcome == rules.DEAD:
        # P158: Google says the address is gone (the app was removed, or the address replaced): the row is deleted
        # for good, as at sign-out, so no dead push address is kept. The phone registers again at its next
        # sign-in if it is still in use. P352: only the phone whose address was tried (by its fingerprint), never a
        # newer phone the person registered meanwhile.
        if row.get('token_hash'):
            for name in frappe.get_all('Mobile Device', filters={'token_hash': row['token_hash']}, pluck='name'):
                frappe.delete_doc('Mobile Device', name, ignore_permissions=True, force=True, delete_permanently=True)
        outcome = rules.FAILED
    elif outcome == rules.FAILED:
        frappe.log_error('Mobile push not delivered', f'FCM answered {answer} ({row["kind"]}, try {attempt}).')
    _log(row['kind'], outcome, attempt)
    if row.get('name'):
        if outcome == rules.SENT:
            frappe.db.delete(SEND, {'name': row['name']})
        else:
            # `modified` is the moment it was given up: the watchdog counts those of the last hour
            frappe.db.set_value(SEND, row['name'], dict(state=rules.FAILED, attempts=attempt, last_answer=answer))
        if row.get('record') and outcome == rules.SENT:
            _service().reached(row['record'])
        elif row.get('record'):
            _service().not_reached(row['record'])
    return outcome


def _service():
    from erpnext_drive_integrations.notifications import service
    return service


def pending(record):
    """Whether a send for this Notification Record still waits for a retry (P299)."""
    return bool(frappe.db.exists(SEND, {'record': record, 'state': rules.RETRY}))


def resend(name):
    """Background job (P299): one more try of a kept send whose time has come. A send for a decision that was made
    meanwhile, or for a person with no phone left, is dropped without sending. P352: the try goes to the person's
    current phone, so a reinstall or a new phone between two tries still gets the alert."""
    row = frappe.db.get_value(SEND, name, SEND_FIELDS, as_dict=True, for_update=True)
    now = frappe.utils.now_datetime()
    if not row or row.state != rules.RETRY or row.next_try > now:
        return None
    if (frappe.conf.get('cloud_features') or {}).get('mobile_push') is False or not configured():
        # the phone channel was switched off (or its key removed) meanwhile: dropped quietly; a decision is mailed
        frappe.db.delete(SEND, {'name': name})
        if row.record:
            _service().not_reached(row.record)
        return None
    phone = frappe.db.get_value('Mobile Device', {'user': row.user, 'enabled': 1}, ['name', 'token'], as_dict=True)
    token = phone and phone.token
    if not token or (row.record and not _service().still_waits(row.record)):
        frappe.db.delete(SEND, {'name': name})
        if row.record and not token:
            _service().not_reached(row.record)
        return None
    row['device'], row['token_hash'] = phone.name, rules.token_hash(token)
    try:
        answer = _try(_google(), token, json.loads(row.message))
    except TROUBLE as error:
        answer = (rules.RETRY if _transient(error) else rules.FAILED), type(error).__name__, None
    return _settle(dict(row), *answer, now=now)


def sweep():
    """Every minute (P299, S4): each kept send whose time has come is queued once. Its job id stays the same, so a
    job that is still queued or running is not queued again; a job lost with a worker or a Redis restart is queued
    again at the next run, because the send's state and time are in the database."""
    names = frappe.get_all(SEND, filters={'state': rules.RETRY, 'next_try': ['<=', frappe.utils.now_datetime()]},
                           pluck='name', limit=500)
    for name in names:
        enqueue_once(JOB + 'resend', f'mobile_push_send:{name}', name=name)
    return len(names)


# P299 (S6 on #225): the watchdog. A send this many minutes past its next try means no worker takes the push queue.
STUCK_MINUTES = 10
WATCH_KEY = 'mobile_push_watch'
ALERT_SOURCE = 'mobile_push'


def watchdog():
    """Every 5 minutes (P299, S6): one admin alert (or one Error Log entry without the admin inbox) while sends are
    stuck past their next try by more than STUCK_MINUTES (critical), while decisions or works wait unsent for more than
    STUCK_MINUTES (critical: no worker takes their jobs), while the number waiting for Google grew over the last three
    runs, or when an alert for a decision or work was given up in the last hour; resolved when none of it holds. A
    second alert stays open while the push queue is not set up or has no worker. Counts only: never a person, an
    address or a message. Only the kinds of problem are compared, never the counts, so a changing count neither logs
    again nor mails again."""
    now = frappe.utils.now_datetime()
    stuck = frappe.db.count(SEND, {'state': rules.RETRY,
                                   'next_try': ['<', now - datetime.timedelta(minutes=STUCK_MINUTES)]})
    unsent = _service().unsent(STUCK_MINUTES)
    waiting = frappe.db.count(SEND, {'state': rules.RETRY})
    given_up = frappe.db.count(SEND, {'state': rules.FAILED, 'record': ['is', 'set'],
                                      'modified': ['>=', now - datetime.timedelta(hours=1)]})
    runs = ((frappe.cache.get_value(WATCH_KEY) or [])[-2:]) + [waiting]
    frappe.cache.set_value(WATCH_KEY, runs, expires_in_sec=30 * 60)
    problems = {}
    if stuck:
        problems['stuck'] = (f'{stuck} phone alert(s) are more than {STUCK_MINUTES} minutes past their next try: '
                             f'check that a worker runs for the "{_named()}" queue and that the scheduler is on.')
    if unsent:
        problems['unsent'] = (f'{unsent} decision(s) or work waited more than {STUCK_MINUTES} minutes without being '
                              f'sent: check that a worker runs for the "{_named()}" queue. After 60 minutes they are '
                              'mailed.')
    if len(runs) == 3 and runs[0] < runs[1] < runs[2]:
        problems['growing'] = (f'Phone alerts waiting for Google grew over the last three checks ({runs[0]}, '
                               f'{runs[1]}, {runs[2]}): Google or the network may be down.')
    if given_up:
        problems['given_up'] = (f'{given_up} alert(s) for a decision or work (an approval, a check, a returned entry '
                                'or work given) did not reach the phone in 60 minutes and were given up in the last '
                                'hour (Error Log "Mobile push given up"); those people were mailed instead.')
    # P351: while the host watch's "Phone alerts are stuck" is open, or for WATCH_QUIET_MINUTES after it resolved
    # (this one still sees the tail), the watch owns the critical mail, so this one stays a warning: one problem never
    # mails twice. Otherwise this stays critical: the watch does not look at everything this does (decisions and works
    # unsent). A watch that ran on this site and then missed its check-in gets its own critical alert.
    watch = _watch_state(now)
    serious = {'stuck', 'unsent'} & set(problems) and not _watch_quiet(now)
    _alert('push-backlog', 'Phone alerts are not going out', '\n'.join(problems.values()),
           'critical' if serious else 'warning', ','.join(problems))
    _alert('alert-watch-stopped', 'The phone alert check has stopped',
           f'The phone alert check on the server has not run for more than {WATCH_STALE_MINUTES} minutes. Please '
           'check the server.' if watch == 'stopped' else '', 'critical', watch)
    named = QUEUE in (frappe.conf.get('workers') or {})
    _alert('push-queue', 'Phone alerts use the short queue', '' if queue() == QUEUE else (
        'The push queue is named under "workers" but no worker listens on it: start `bench worker --queue push`.'
        if named else 'The push queue is not set up: add "push" under "workers" in common_site_config.json and start '
        'a worker for it (guide: notifications and phone alerts).'), 'info', 'named' if named else 'not named')
    return list(problems.values())


# P351, the host watch's check-in. Its stamp is in the cache (Redis), not in the site's defaults: writing a global
# default clears the whole site cache, every 5 minutes (owner's review of #470). The DB holds only a one-time marker
# that the watch is installed here, so a cache flush cannot hide a stopped watch: a missing stamp counts from when
# this watchdog saw it missing.
WATCH_STALE_MINUTES = 30   # above the boot delay (10) + the backend's settle time (10) + two runs (5 each)
WATCH_QUIET_MINUTES = 15   # this alert stays a warning this long after the watch's own alert resolved
WATCH_INSTALLED = 'mobile_push_alert_watch_installed'   # alert_watch.INSTALLED (DB, written once)
WATCH_LAST_RUN = 'mobile_push_alert_watch_last_run'     # alert_watch.LAST_RUN (cache)
DOG_LAST = 'mobile_push_watchdog_last_run'              # this watchdog's own last run (cache)
DOG_RESUMED = 'mobile_push_watchdog_resumed'            # when this watchdog last came back after a gap (cache)
STAMP_LIFE = 7 * 86400


def _stamp(key, when):
    frappe.cache.set_value(key, str(when), expires_in_sec=STAMP_LIFE)


def _read(key):
    value = frappe.cache.get_value(key)
    return frappe.utils.get_datetime(value) if value else None


def _watch_state(now):
    """'running' while the host watch (P351) checks in, 'stopped' when it is installed here and has not checked in for
    WATCH_STALE_MINUTES, '' when it was never installed. Time is counted from the newer of its last stamp and the
    moment this watchdog came back after a gap of its own (a reboot, a deploy, a stopped scheduler, a cache flush), so
    a server that was off for an hour does not report a stopped watch the minute it is back. That grace only delays
    opening the alert: once "The phone alert check has stopped" is open it stays open until a real check-in (owner's
    review of #470), never closed by a reboot, a deploy or a flush of this watchdog's own marks."""
    last_dog = _read(DOG_LAST)
    if not last_dog or now - last_dog > datetime.timedelta(minutes=10) or not _read(DOG_RESUMED):
        # back after a gap, or the mark expired (a week without a gap) or was flushed: count from now
        _stamp(DOG_RESUMED, now)
    _stamp(DOG_LAST, now)
    if not frappe.db.get_global(WATCH_INSTALLED):
        return ''
    limit = now - datetime.timedelta(minutes=WATCH_STALE_MINUTES)
    last_run = _read(WATCH_LAST_RUN)
    if _open('alert-watch-stopped'):
        return 'running' if last_run and last_run >= limit else 'stopped'
    since = max((t for t in (last_run, _read(DOG_RESUMED)) if t is not None), default=now)
    return 'running' if since >= limit else 'stopped'


def _row(key):
    """This source's admin alert `key` (status, resolved_at); None when there is none or no inbox."""
    try:
        return frappe.db.get_value('System Alert', {'alert_key': f'{ALERT_SOURCE}:{key}'},
                                   ['status', 'resolved_at'], as_dict=True)
    except Exception:  # noqa: BLE001 - without the inbox there is no alert row
        return None


def _open(key):
    """Whether this source's alert `key` is open: its inbox row, or without the inbox the once-logged mark of _alert."""
    row = _row(key)
    return row.status == 'Open' if row else bool(frappe.cache.get_value(f'{WATCH_KEY}:{key}'))


def _watch_quiet(now):
    """Whether the host watch's own alert is open, or resolved less than WATCH_QUIET_MINUTES ago."""
    row = _row('alert-watch')
    if not row:
        return False
    if row.status == 'Open':
        return True
    resolved = frappe.utils.get_datetime(row.resolved_at) if row.resolved_at else None
    return bool(resolved and resolved >= now - datetime.timedelta(minutes=WATCH_QUIET_MINUTES))


def _named():
    """The queue an admin should look at: `push` whenever it is named under `workers`, even while unused."""
    return QUEUE if QUEUE in (frappe.conf.get('workers') or {}) else 'short'


def _alert(key, title, detail, severity, kinds=''):
    """Open (with a detail) or resolve (without) one admin alert; without the admin inbox an open one is logged once
    per set of problem `kinds` (not per text, whose counts change)."""
    try:
        from erpnext_drive_integrations.admin_alerts import api as alerts
        if alerts.enabled():
            alerts.upsert(ALERT_SOURCE, alerts.validate({'key': key, 'severity': severity, 'title': title,
                                                         'detail': detail, 'state': 'open' if detail else 'resolved'}))
            return
    except Exception:  # noqa: BLE001 - the inbox's trouble never stops the watchdog; logged below
        pass
    # one Error Log entry per problem, not one every 5 minutes
    seen = kinds if detail else None
    if detail and frappe.cache.get_value(f'{WATCH_KEY}:{key}') != seen:
        frappe.log_error(title, detail)
    frappe.cache.set_value(f'{WATCH_KEY}:{key}', seen, expires_in_sec=86400)
