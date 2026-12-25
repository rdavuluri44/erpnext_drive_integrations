"""P351: the phone-alert watch, run by a host timer every 5 minutes, outside the Frappe scheduler.

    bench --site <site> execute erpnext_drive_integrations.mobile_push.alert_watch.check

(`deployment/alert-watch.service.example`, through the alert sender's `run`, key `alert-watch-run`). It needs no
scheduler job and no worker: it reads the database and Redis and opens or resolves one serious (critical) alert in
the admin inbox, whose mail is sent at once, not left to the mail queue. The inbox row is the state, so one problem
is one alert and one mail across restarts; it mails again only after the problem cleared and came back. A mail that
did not go out is tried again at the next run and fails the run, so the sender's own alert reports it. Its texts
carry no names, hosts or counts (agreed on #225, 21 Dec 2026).
"""
import datetime

import frappe

from erpnext_drive_integrations.mobile_push import rules, sender

# ponytail: constants; an admin setting when an admin needs other numbers (the 5 minutes are in the host timer)
WAIT_MINUTES = 2   # a kept send or a queued push job this long overdue: nothing is sending
BEAT_MINUTES = 3   # the every-minute sweep last started longer ago: the scheduler or its worker has stopped
KEY = 'alert-watch'
ALERT_KEY = f'{sender.ALERT_SOURCE}:{KEY}'
TITLE = 'Phone alerts are stuck'
STUCK = ("Phone alerts have not gone out for more than 2 minutes. The server's background work may have stopped. "
         "Please check the server.")
CLEARED = 'Phone alerts are going out again.'
LOGGED = 'mobile_push_alert_watch_logged'
LAST_RUN = sender.WATCH_LAST_RUN     # each run's stamp (cache): the P299 watchdog says when the watch stopped
INSTALLED = sender.WATCH_INSTALLED   # written once (DB): the watch runs on this site
PAUSED_HOURS = 2   # the scheduler switched off on purpose this long: one warning (not mailed), never a critical
PAUSED_SINCE = 'mobile_push_alert_watch_paused_since'   # cache; a flush counts again from the next run
PAUSED_TITLE = "The server's background work is switched off"
PAUSED_TEXT = ("The server's background work has been switched off for more than 2 hours, so phone alerts are not "
               "going out. Please check the server.")
SENT = ('Sent', 'Partially Sent')   # one refused address among several admins is still a mail that went out


PUSH_JOBS = {sender.JOB + 'deliver', sender.JOB + 'resend'}
LOOK = 200   # the first jobs of each queue that are looked at


def _queue_late(limit):
    """Whether a push job (`sender.deliver` or `sender.resend` of this site) among the first LOOK jobs waiting on
    `push` (when it is named under `workers`, even while `short` is used: jobs queued there before its worker died) or
    `short` was queued before `limit` (UTC): the default worker runs the sweep, but no worker takes the pushes. Other
    jobs (a long face sync on `short`) are not judged. Redis that cannot be asked is logged and not counted: a real
    outage stops the sweep too, and the heartbeat catches it; a short hiccup must not mail twice."""
    try:
        from redis.exceptions import RedisError
    except ImportError:   # redis comes with Frappe; only a bare test run lacks it
        RedisError = OSError
    from frappe.utils.background_jobs import get_queue, get_queue_args
    names = ['short'] + (['push'] if sender.QUEUE in (frappe.conf.get('workers') or {}) else [])
    try:
        for name in names:
            queue = get_queue(name)
            for job_id in queue.get_job_ids(0, LOOK):
                job = queue.fetch_job(job_id)
                args = get_queue_args(job) if job else {}
                if args.get('job_name') not in PUSH_JOBS or args.get('site') != frappe.local.site:
                    continue
                when = job.enqueued_at
                if when and when.tzinfo is None:   # RQ 2.6.1 always parses UTC-aware; an older one may not
                    when = when.replace(tzinfo=datetime.timezone.utc)
                if when and when < limit:
                    return True
    except (RedisError, OSError) as error:
        frappe.logger('mobile_push').warning(f'alert watch: the job queues could not be read ({type(error).__name__})')
    return False


def stuck(now=None):
    """True while the scheduler or its worker is stopped (the push sweep, due every minute, has not started for
    BEAT_MINUTES or is switched off; Frappe sets `last_execution` when a worker starts the job), a `Mobile Push Send`
    waits more than WAIT_MINUTES past its next try, a push job has waited that long on its queue, or the sweep's job
    is gone; None when the push feature is switched off (`cloud_features.mobile_push: false`). On the test site only the push jobs run, and
    they are all this needs."""
    if (frappe.conf.get('cloud_features') or {}).get('mobile_push') is False:
        return None
    now = now or frappe.utils.now_datetime()
    beat = frappe.db.get_value('Scheduled Job Type', {'method': sender.JOB + 'sweep'},
                               ['stopped', 'last_execution', 'creation'], as_dict=True)
    if not beat:   # the sweep's job is gone while the push feature is on: nothing retries, the same failure
        return True
    last = frappe.utils.get_datetime(beat.last_execution or beat.creation)   # Frappe's own fallback before a first run
    wait = datetime.timedelta(minutes=WAIT_MINUTES)
    late = frappe.db.count(sender.SEND, {'state': rules.RETRY, 'next_try': ['<', now - wait]})
    return bool(beat.stopped or last < now - datetime.timedelta(minutes=BEAT_MINUTES) or late
                or _queue_late(datetime.datetime.now(datetime.timezone.utc) - wait))


def paused():
    """Whether the scheduler is off on purpose: maintenance mode, `pause_scheduler`, `disable_scheduler` or the System
    Settings switch, read with Frappe's own check (owner's review of #470). Nothing is judged then; an alert already
    open stays as it is."""
    from frappe.utils.scheduler import is_scheduler_inactive
    return is_scheduler_inactive(verbose=False)


def stamp():
    """The run's check-in for the P299 watchdog: in the cache, so no site cache is cleared every 5 minutes. The DB
    marker is written only when it is missing: writing a new value to a global default clears the whole site cache
    (Frappe's `set_default`), while writing the same value again returns before touching anything."""
    sender._stamp(LAST_RUN, frappe.utils.now_datetime())
    if not frappe.db.get_global(INSTALLED):
        frappe.db.set_global(INSTALLED, '1')
        frappe.db.commit()


def _paused_too_long(off):
    """A scheduler left switched off after maintenance (owner's review of #470): one warning-level alert once it has
    been off for PAUSED_HOURS, resolved when it is back on. Warnings are never mailed."""
    now = frappe.utils.now_datetime()
    since = sender._read(PAUSED_SINCE) if off else None
    if off:   # written again each run, so a long pause never expires and flips
        sender._stamp(PAUSED_SINCE, since or now)
    else:
        frappe.cache.delete_value(PAUSED_SINCE)
    # an open warning stays open while the scheduler is off, even when a cache flush lost the start time
    long = bool(since and since < now - datetime.timedelta(hours=PAUSED_HOURS)) or (off and sender._open(
        'alert-watch-paused'))
    sender._alert('alert-watch-paused', PAUSED_TITLE, PAUSED_TEXT if long else '', 'warning', 'paused' if long else '')
    if off:   # the run ends here; otherwise its own commit below carries this
        frappe.db.commit()


def retire():
    """`bench --site <site> execute erpnext_drive_integrations.mobile_push.alert_watch.retire`: the watch no longer runs
    on this site (its timer removed, or a site restored from another server): forget it, so "The phone alert check has
    stopped" is not raised, and resolve that alert if it is open."""
    frappe.db.set_global(INSTALLED, None)
    frappe.cache.delete_value(LAST_RUN)
    try:
        from erpnext_drive_integrations.admin_alerts import api as alerts
        alerts.upsert(sender.ALERT_SOURCE, alerts.validate({
            'key': 'alert-watch-stopped', 'severity': 'critical', 'title': 'The phone alert check has stopped',
            'state': 'resolved'}))
    except Exception:  # noqa: BLE001 - without the inbox there is nothing to resolve
        pass
    frappe.db.commit()
    return 'retired'


def check():
    """The host timer's entry point: 'stuck', 'ok', 'off' or 'paused'. Never a name, a host or a count. Raises when
    the alert mail did not go out (the next run tries again)."""
    stamp()
    off = paused()
    _paused_too_long(off)
    if off:
        return 'paused'
    problem = stuck()
    if problem is None:
        return 'off'
    from erpnext_drive_integrations.admin_alerts import api as alerts
    if not alerts.enabled():
        # one Error Log entry per problem, not one every 5 minutes
        if problem and not frappe.cache.get_value(LOGGED):
            frappe.log_error(TITLE, STUCK + ' (The admin alert inbox is switched off.)')
        frappe.cache.set_value(LOGGED, 1 if problem else None, expires_in_sec=7 * 86400)
        frappe.db.commit()
        return 'stuck' if problem else 'ok'
    result = alerts.upsert(sender.ALERT_SOURCE, alerts.validate({
        'key': KEY, 'severity': 'critical', 'title': TITLE, 'detail': STUCK if problem else CLEARED,
        'state': 'open' if problem else 'resolved'}), mail_now=True)
    mail = result.get('mail')
    try:
        frappe.db.commit()   # the mail goes out here (sendmail(now=True) sends after the commit)
        sent = not mail or frappe.db.get_value('Email Queue', mail, 'status') in SENT
    except Exception:  # noqa: BLE001 - a send that raises (refused, no outgoing account) is a mail not sent
        if not mail:
            raise
        # unless the mail went out anyway (another after-commit callback raised, or only saving `Sent` failed)
        sent = frappe.db.get_value('Email Queue', mail, 'status') in SENT
    if not sent:
        # muted, held or refused: put back what the admin was last told, so the next run mails again; fail this run
        frappe.db.set_value(alerts.DOCTYPE, result['name'], {'mailed_state': None if problem else 'open',
                                                             'last_mailed': None}, update_modified=False)
        # this copy is never sent later by Frappe's own queue: the next run makes the one that goes out
        frappe.db.set_value('Email Queue', mail, 'status', 'Error', update_modified=False)
        frappe.log_error(TITLE, 'The alert mail did not go out; the next run tries again.')
        frappe.db.commit()
        raise RuntimeError('the phone alert mail did not go out')
    return 'stuck' if problem else 'ok'
