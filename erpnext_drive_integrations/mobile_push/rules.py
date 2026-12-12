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
QUIET_KINDS = ('remove', 'read')
# BG-S9 (10 December 2026): `send_wake` carries nothing but its kind, at high priority, so a sleeping key phone that
# holds unsent work runs its sending at once (custom_hr/send_token.wake_job). Google keeps it for a day, so a phone
# that comes back into signal within it is woken then. Every other kind is kept an hour.
SEND_WAKE = 'send_wake'
TTL = {SEND_WAKE: '86400s'}


def priority(kind):
    """`NORMAL` for a message that shows nothing on the phone, `HIGH` for every other."""
    return 'NORMAL' if kind in QUIET_KINDS else 'HIGH'


def message(token, kind, about=None, mark=None, extra=None, seq=None):
    """One FCM v1 data message, high priority so a sleeping phone wakes (normal for one that shows nothing,
    `priority`). Data only: the phone writes the visible
    text from the kind and from `about` (a short code for the sort of thing: `payment`, `leave`), so no person's
    name, amount, document type, document ID or site name ever leaves the server. `mark` names the thing for this
    one phone without saying what it is: the phone asks the server what it stands for, as the signed-in person.
    A newer alert of the same kind and sort replaces an older one that is still queued (not a removal). `extra` is for the
    notification service's own short fields (what the message needs, a count); it can never replace the fields
    above or bring in a document or a site. `seq` (S5 on #225), sent only beside a mark, is the order of this
    message among the messages for that mark, as digits: the phone ignores a `remove` whose `seq` is lower than the
    alert it shows for the mark (a late removal of an earlier alert)."""
    data = {'v': '2', 'kind': kind}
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
