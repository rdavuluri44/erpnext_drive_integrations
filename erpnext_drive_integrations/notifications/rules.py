"""What the notification service decides (P108): pure rules, no Frappe, no network.

Every message the system sends to a person has a **kind** (owner, 27 November 2026):

* ``decide``: something waits for this person's decision. It appears in the app's Inbox and alerts the phone,
  round the clock. While it still waits, the person is reminded every 4 hours, but only between 07:00 and 21:00.
* ``work``: work was given to this person, or their work is overdue (owner, 29 November 2026). It appears under
  Tasks and reaches the phone with the normal sound: it does not ring. It stays open until the module that asked
  closes it; the 4-hour reminders are for decisions only.
* ``inform``: the person only needs to know. It is read in the Inbox and nowhere else (owner, 29 November 2026:
  each person's Notices room in chat is dropped), and leaves the Inbox once read. It makes no sound. A notice still
  unread after 4 hours is mailed once (owner, 29 November 2026), in one mail per person, between 07:00 and 21:00.

Only a decision rings (owner, 29 November 2026): every phone message says which of the three it is (``needs``) and
how loud (``sound``), so the phone need not guess. Alerts carry no content: a kind and a reference, never a name, an amount or a text.
"""
import datetime
import hashlib
import hmac

DECIDE, WORK, INFORM = 'decide', 'work', 'inform'
KINDS = (DECIDE, WORK, INFORM)
# How a phone announces each kind. Only a decision rings.
RING, NORMAL, SILENT = 'ring', 'normal', 'silent'
SOUND = {DECIDE: RING, WORK: NORMAL, INFORM: SILENT}
# Why work reaches a person: it was given to them, or it is overdue.
GIVEN, OVERDUE = 'given', 'overdue'
REMINDER_EVERY = datetime.timedelta(hours=4)
DAY_START, DAY_END = datetime.time(7, 0), datetime.time(21, 0)
KEEP_DAYS = 90


class RuleError(ValueError):
    pass


def channels(kind, has_phone):
    """Where one message goes first. Mail is the fallback for a decision or work when the person has no phone;
    information goes to the Inbox, and by mail later only while it is still unread (`notice_mail_due`)."""
    if kind in (DECIDE, WORK):
        return ['phone'] if has_phone else ['mail']
    if kind == INFORM:
        return ['inbox']
    raise RuleError('A message is "decide", "work" or "inform".')


def waits(kind):
    """Whether a record of this kind stays open until the thing is dealt with. Information waits for nobody."""
    if kind not in KINDS:
        raise RuleError('A message is "decide", "work" or "inform".')
    return kind != INFORM


def record_key(kind, doctype, name, user):
    """One record per person and thing, so a repeated event is sent once."""
    if kind not in KINDS or not (doctype and name and user):
        raise RuleError('A message needs a kind, what it is about and who it is for.')
    return '%s|%s|%s|%s' % (kind, doctype, name, user)


def _in_day(moment):
    return DAY_START <= moment.time() < DAY_END


def _next_day_start(moment):
    start = datetime.datetime.combine(moment.date(), DAY_START)
    return start if moment <= start else start + datetime.timedelta(days=1)


def next_reminder(waiting_since, last_reminder=None):
    """When the next reminder for a waiting decision is due (local time of the site).

    Four hours after it started waiting or after the last reminder; if that falls outside 07:00 to 21:00, at the
    next 07:00. So something that starts waiting at 22:00 is first reminded at 07:00, and something that starts at
    05:00 at 09:00 (four hours later, which is later than 07:00)."""
    due = (last_reminder or waiting_since) + REMINDER_EVERY
    return due if _in_day(due) else _next_day_start(due)


def reminder_due(now, waiting_since, last_reminder=None):
    """Whether to remind now. Never outside 07:00 to 21:00, whatever the clock of the job does."""
    return _in_day(now) and now >= next_reminder(waiting_since, last_reminder)


def reminder_summary(now, waiting_sinces):
    """What a reminder says for one person: how many decisions still wait and the oldest one's whole hours.
    The phone writes the sentence; no reference to any single thing is sent."""
    if not waiting_sinces:
        return None
    oldest = min(waiting_sinces)
    return {'count': len(waiting_sinces), 'oldest_hours': max(0, int((now - oldest).total_seconds() // 3600))}


def expired(now, resolved_at):
    """A record of something already decided is kept 90 days, then removed. What still waits is never removed."""
    return resolved_at is not None and now - resolved_at > datetime.timedelta(days=KEEP_DAYS)


# What follows is used by the service (service.py), still without Frappe.
PHONE, INBOX, MAIL, OWN_MAIL = 'phone', 'inbox', 'mail', 'workflow mail'
REMOVE, REMINDER = 'remove', 'reminder'
ATTENDANCE = 'Field Attendance Entry'
# Why an attendance entry waits for someone, by its state (owner, 26 November 2026): to approve, to verify, or it
# was returned to the person who made it. Approved and draft entries wait for nobody.
ATTENDANCE_REASONS = {'Submitted': 'approval', 'Verified': 'approval', 'Pending Verification': 'verify',
                      'Returned': 'returned'}


def attendance_reason(state):
    return ATTENDANCE_REASONS.get(state)


# The sort of thing a decision is about, as a short code the phone turns into its own words on a locked screen
# ("Payment waiting"; owner, 28 November 2026). The sort only: never the document type, its ID, a name or an amount.
# A document type that is not listed gets no code, and the phone says only that an approval waits.
ABOUT = {ATTENDANCE: 'attendance', 'Payment Entry': 'payment', 'Purchase Order': 'purchase',
         'Purchase Invoice': 'purchase', 'Material Request': 'purchase', 'Leave Application': 'leave',
         'Expense Claim': 'petty_cash', 'Stock Entry': 'store', 'Team Task': 'task'}


def about(doctype):
    return ABOUT.get(doctype)


def mark(secret, user, doctype, name):
    """What a phone alert carries in place of the document type and ID (owner, 28 November 2026): a keyed mark
    only this server can compute. It is the same in the alert and in its removal, and different for every person,
    so whoever carries the messages cannot tell what waits, nor that two people wait for the same thing."""
    if not secret:
        raise RuleError("A mark needs the site's secret.")
    key = secret.encode() if isinstance(secret, str) else secret
    text = '\n'.join(('notification-mark-v1', str(user), str(doctype), str(name)))
    return hmac.new(key, text.encode(), hashlib.sha256).hexdigest()[:32]


def waiting_items(rows, mark_of):
    """The things themselves behind "what waits for me", oldest first, each with the mark its alert carried, so the
    phone can open the right one and set its own list right when a removal was lost."""
    return [{'mark': mark_of(row), 'reason': row.get('reason') or '', 'about': about(row['reference_doctype']),
             'doctype': row['reference_doctype'], 'docname': row['reference_name'], 'site': row.get('site') or None,
             'waiting_since': _stamp(row['waiting_since']),
             'deadline': _stamp(row['deadline']) if row.get('deadline') else None}
            for row in sorted(rows, key=lambda r: (r['waiting_since'], r['reference_doctype'], r['reference_name']))]


def moved_on(record_state, current_state):
    """Whether the thing a record waits on has been decided: it is gone (no current state), or it is no longer in
    the state it was in when the record was made."""
    return current_state is None or (record_state or '') != (current_state or '')


# A notice not read in the Inbox is mailed once (owner, 29 November 2026): after 4 hours, between 07:00 and 21:00,
# one mail per person for all of theirs. Notices older than 2 days are not mailed, so nobody gets a pile at once.
NOTICE_MAIL_AFTER = datetime.timedelta(hours=4)
NOTICE_MAIL_WITHIN = datetime.timedelta(days=2)


def notice_mail_due(now, made_at, read_at=None, mailed_at=None):
    """Whether a notice is mailed now: unread, never mailed, at least 4 hours and at most 2 days old, in day hours."""
    return (_in_day(now) and read_at is None and mailed_at is None
            and NOTICE_MAIL_AFTER <= now - made_at <= NOTICE_MAIL_WITHIN)


def notices_to_mail(now, rows):
    """The unread notices to mail now, per person, oldest first. `rows`: notice records (user, waiting_since,
    read_at, mailed_at)."""
    people = {}
    for row in sorted(rows, key=lambda r: (r['waiting_since'], r.get('name') or '')):
        if notice_mail_due(now, row['waiting_since'], row.get('read_at'), row.get('mailed_at')):
            people.setdefault(row['user'], []).append(row)
    return people


def phone_fields(kind):
    """What a phone alert says beyond its reason: which kind it is (a decision, work, or information) and how the
    phone announces it. Only a decision rings; work has the normal sound; information is silent."""
    if kind not in KINDS:
        raise RuleError('A message is "decide", "work" or "inform".')
    return {'needs': kind, 'sound': SOUND[kind]}


def due_reminders(now, rows):
    """Who is reminded now, and with what. `rows` are the waiting decisions (user, waiting_since, last_reminder).
    One reminder per person for everything that waits for them, never more often than every 4 hours: counted from
    the person's last reminder, or from their oldest waiting decision when they were never reminded."""
    people = {}
    for row in rows:
        people.setdefault(row['user'], []).append(row)
    due = {}
    for user, own in people.items():
        last = max((r['last_reminder'] for r in own if r.get('last_reminder')), default=None)
        if reminder_due(now, min(r['waiting_since'] for r in own), last):
            due[user] = reminder_summary(now, [r['waiting_since'] for r in own])
    return due


def _stamp(moment):
    return moment.isoformat(sep=' ', timespec='seconds')


def _block(now, items):
    oldest = min(r['waiting_since'] for r in items)
    deadlines = [r['deadline'] for r in items if r.get('deadline')]
    return {'count': len(items), 'waiting_since': _stamp(oldest),
            'longest_wait_hours': max(0, int((now - oldest).total_seconds() // 3600)),
            'nearest_deadline': _stamp(min(deadlines)) if deadlines else None}


def waiting_summary(now, rows):
    """The numbers behind "what waits for me", for one person's waiting decisions. In total, per kind of thing
    (why it waits and what it is) and per site: how many, since when the oldest waits, and the nearest deadline
    when one is known. No names of people."""
    empty = {'count': 0, 'waiting_since': None, 'longest_wait_hours': 0, 'nearest_deadline': None}
    if not rows:
        return dict(empty, kinds=[], sites=[])
    kinds, sites = {}, {}
    for row in rows:
        kinds.setdefault((row.get('reason') or '', row['reference_doctype']), []).append(row)
        if row.get('site'):
            sites.setdefault(row['site'], []).append(row)
    return dict(_block(now, rows),
                kinds=[dict(_block(now, items), reason=reason, doctype=doctype)
                       for (reason, doctype), items in sorted(kinds.items())],
                sites=[dict(_block(now, items), site=site) for site, items in sorted(sites.items())])
