"""Mobile push without Frappe: what a message holds, and when a phone's push address is dead. Tested directly.
What is sent, and when, is the notification service's (`notifications/rules.py`)."""
import hashlib
import re

_TOKEN = re.compile(r'[A-Za-z0-9_:\-]{100,4096}')


def valid_token(token):
    """An FCM registration token: long, URL-safe text. Anything else is refused before it is stored."""
    return isinstance(token, str) and bool(_TOKEN.fullmatch(token))


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


# What never goes into a message, whoever asks: Google would see it.
NEVER = ('doctype', 'docname', 'site', 'site_label')
# The only extra fields a message may carry (the notification service's), each short (P123 review, 30 November
# 2026): a new field is added here on purpose, never passed through by accident.
# `what` (ML-A1, 10 December 2026): on a `read`, which kind of alert was read elsewhere (`mail`).
EXTRA = ('needs', 'sound', 'count', 'oldest_hours', 'what')
EXTRA_LENGTH = 32
# Kinds the phone shows nothing for (P158; owner, 1 December 2026): `remove` takes an alert away or quietly lowers its
# count. They go at normal priority. Android lets an app wake the phone with high priority only for messages that
# show something, and lowers an app that sends high priority without showing anything; a decision, work, a returned
# entry and a reminder (which rings again) stay high.
# `read` (P149) quietly refreshes the mail count.
# `test_report` (P331; owner and the MD, 21 December 2026): the agents' reader account asks a phone for one read-only
# report of its own log and screen (phone_app/test_reports.send_now). It carries nothing but its kind, shows nothing,
# and goes at normal priority (the MD: never high, so it cannot lower Google's treatment of real approval alerts). Not
# collapsed, like the other quiet kinds; the server sends at most one a minute per phone.
TEST_REPORT = 'test_report'
QUIET_KINDS = ('remove', 'read', TEST_REPORT)
# P297: `home_changed` carries nothing but its kind; the app refreshes its home in the background and shows nothing,
# so it goes at normal priority too. Unlike the quiet kinds it is collapsed: only the newest one matters.
HOME_CHANGED = 'home_changed'
# BG-S9 (10 December 2026): `send_wake` carries nothing but its kind, at high priority, so a sleeping key phone that
# holds unsent work runs its sending at once (custom_hr/send_token.wake_job). Google keeps it for a day, so a phone
# that comes back into signal within it is woken then. Every other kind is kept an hour.
SEND_WAKE = 'send_wake'
# P299 (S3 on #225, 17 December 2026): an alert that asks the person to decide something (approve, verify, approve
# on the phone) or tells them their entry was returned is kept a day too, so a phone switched off or in a tunnel for
# more than an hour still gets it (Firebase: hours to a day for an actionable alert). Every other kind keeps an hour.
# `remove` lives a day too (owner's review of #418): else a phone offline 2 to 24 hours gets the alert without its removal.
DAY = '86400s'
# P396 (the owner and the MD, 25 December 2026): `access_changed` tells a person that a role, their place in a site's team
# or their account changed. It carries nothing but its kind: no role, no site, no name. The phone writes the sentence and,
# while the app is open, asks the server again what the person may do; nothing is granted by the alert itself. It shows
# something, so it goes at high priority; collapsed, only the newest one matters, and an app that knows no such kind
# shows nothing.
ACCESS_CHANGED = 'access_changed'
TTL = {SEND_WAKE: DAY, 'approval': DAY, 'verify': DAY, 'returned': DAY, 'approve_on_phone': DAY, 'remove': DAY}


def priority(kind):
    """`NORMAL` for a message that shows nothing on the phone, `HIGH` for every other."""
    if kind == HOME_CHANGED:
        return 'NORMAL'
    return 'NORMAL' if kind in QUIET_KINDS else 'HIGH'


def message(token, kind, about=None, mark=None, extra=None, seq=None, alert=None):
    """One FCM v1 data message, high priority so a sleeping phone wakes (normal for one that shows nothing,
    `priority`). Data only: the phone writes the visible
    text from the kind and from `about` (a short code for the sort of thing: `payment`, `leave`), so no person's
    name, amount, document type, document ID or site name ever leaves the server. `mark` names the thing for this
    one phone without saying what it is: the phone asks the server what it stands for, as the signed-in person.
    A newer alert of the same kind and sort replaces an older one that is still queued (not a removal). `extra` is for the
    notification service's own short fields (what the message needs, a count); it can never replace the fields
    above or bring in a document or a site. `seq` (S5 on #225), sent only beside a mark, is the order of this
    message among the messages for that mark, as digits: the phone ignores a `remove` whose `seq` is lower than the
    alert it shows for the mark (a late removal of an earlier alert). `alert_id` (P299) names this one alert, the
    same in every retry of it, so the phone shows a repeat only once."""
    data = {'v': '2', 'kind': kind}
    if alert:
        data['alert_id'] = str(alert)[:EXTRA_LENGTH]
    for field, value in (('about', about), ('mark', mark)):
        if value:
            data[field] = str(value)
    if mark and isinstance(seq, int) and not isinstance(seq, bool) and seq >= 0:
        data['seq'] = str(seq)
    for field, value in (extra or {}).items():
        if str(field) in EXTRA and str(field) not in NEVER:
            data.setdefault(str(field), str(value)[:EXTRA_LENGTH])
    android = {'priority': priority(kind), 'ttl': TTL.get(kind, '3600s')}
    if kind not in QUIET_KINDS:
        android['collapse_key'] = f"{kind}:{about or ''}"
    # A removal is never collapsed: each one names its own alert (its mark), and at normal priority a sleeping phone
    # may hold several queued at once; collapsed, all but the last would be lost and their alerts stay (P158).
    return {'message': {'token': token, 'data': data, 'android': android}}


def dead_token(status, body):
    """FCM v1 says the app was removed from that phone or the address was replaced: stop sending to it. Only
    Google's own "UNREGISTERED" counts. A bare 404 does not (a wrong project in the key file answers 404 for every
    phone and would switch them all off, P123 review), and neither does a 400, so a mistake in the message can never
    switch off every phone."""
    error = (body or {}).get('error') or {}
    return any(d.get('errorCode') == 'UNREGISTERED' for d in error.get('details') or [] if isinstance(d, dict))


def stale(rows, now, days=90):
    """Phone records to delete for good: switched off (a dead address, a disabled person) or not seen for `days`.
    `rows`: name, enabled, last_seen (a datetime or None)."""
    import datetime
    limit = now - datetime.timedelta(days=days)
    return sorted(r['name'] for r in rows if not r.get('enabled') or (r.get('last_seen') and r['last_seen'] < limit))


def recipients(users, actor):
    """Real people only, never the person whose action caused the alert, each once. Pass no actor when the
    message is also for the person who acted (an alert to remove from their own phone)."""
    return sorted({u for u in users if u and u not in ('Guest', 'Administrator', actor)})


# P299 (S1 on #225, 17 December 2026): retrying a send the way Firebase documents it ("Best practices when sending FCM
# messages at scale", "ErrorCode"): only 429, 500, 503 and network trouble are tried again; 400, 401, 403 and 404
# never. The waits grow with some random spread, the first at least 10 s, after a 429 at least 60 s, never shorter than
# Google's Retry-After; after 60 minutes the send is given up (Google: still failing then is an outage or a wrong
# error class, for a person to look at).
SENT, RETRY, DEAD, FAILED = 'sent', 'retry', 'dead', 'failed'
RETRY_STATUSES = (429, 500, 503)
FIRST_WAIT, BUSY_WAIT, LONGEST_WAIT, GIVE_UP = 10, 60, 20 * 60, 60 * 60


def outcome(status, body=None):
    """What one answer from Google means: `sent`, `dead` (the address is gone, P158), `retry` or `failed`. `status`
    None is network trouble (no answer, a timeout): tried again."""
    if status is None:
        return RETRY
    if 200 <= status < 300:
        return SENT
    if dead_token(status, body):
        return DEAD
    return RETRY if status in RETRY_STATUSES else FAILED


def retry_after(value, utc_now):
    """Google's `Retry-After` header in seconds (a number of seconds, or an HTTP date compared with `utc_now`, a naive
    UTC time), or None."""
    if not value:
        return None
    value = str(value).strip()
    if value.isdigit():
        return int(value)
    import email.utils
    try:
        when = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    import datetime
    if when.tzinfo is not None:
        when = when.astimezone(datetime.timezone.utc).replace(tzinfo=None)
    return max(0, int((when - utc_now).total_seconds()))


def next_try(attempt, status, after, first, now, spread):
    """When to try again after `attempt` failed tries (1 after the first), or None to give up. `after`: Retry-After in
    seconds; `first`: the first try; `spread`: a random number from 0 to 1. Waits about 10 s, 30 s, 90 s, 4.5 min,
    13.5 min, then 20 min, each up to a quarter longer; a 429 waits at least 60 s. A try that would fall after the
    60 minutes is moved to the end of them when the shortest allowed wait still fits, and given up otherwise."""
    import datetime
    floor = max(BUSY_WAIT if status == 429 else FIRST_WAIT, after or 0)
    wait = max(floor, min(FIRST_WAIT * 3 ** (attempt - 1), LONGEST_WAIT) * (1 + spread / 4))
    deadline = first + datetime.timedelta(seconds=GIVE_UP)
    when = now + datetime.timedelta(seconds=wait)
    if when <= deadline:
        return when
    return deadline if now + datetime.timedelta(seconds=floor) <= deadline else None


def alert_id(*parts):
    """A fixed alert id (`alert_id`) from what names the alert (a waiting record's name), so the same alert always gets the same id;
    a hash, so nothing of the record leaves the server."""
    return hashlib.sha256('|'.join(str(p) for p in parts).encode()).hexdigest()[:24]
