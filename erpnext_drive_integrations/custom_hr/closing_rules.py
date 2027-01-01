"""The rules of the daily attendance closing (P416; owner, 29 December 2026), without Frappe: when a site's day is
closed, which site a person counts for, what a person's day is now, who may enter it and when the HR Head is told.
The reads and writes are in `attendance_closing.py`; the guide is `docs/guides/field-attendance.md`."""
from datetime import datetime, time, timedelta

DOCTYPE = 'Field Missing Attendance'
CLOSING = 'Field Day Closing'
SWITCH, HOURS, FROM_HOUR, HEAD_HOUR, ON_PHONE = ('attendance_closing', 'attendance_closing_hours', 'attendance_closing_from_hour',
                                                 'attendance_closing_head_hour', 'attendance_closing_on_phone')
HR_UNTIL, UNTIL_PAYROLL, UNTIL_LIMIT = 'attendance_closing_hr_until', 'payroll', 'limit'
NEXT_WORKING_DAY = 'closing_next_working_day'

MISSING, WAITING, SETTLED, LATE = 'missing', 'waiting', 'settled', 'late'
STATES = (MISSING, WAITING, SETTLED, LATE)
PRESENT, HALF_DAY, ABSENT, ON_LEAVE = 'Present', 'Half Day', 'Absent', 'On Leave'
STATUSES = (PRESENT, HALF_DAY, ABSENT, ON_LEAVE)
BY_HR, BY_MARK, BY_LEAVE, BY_OTHER = 'hr', 'mark', 'leave', 'other'
VERIFICATION, APPROVAL, HR_CONFIRMATION, FACE_CHECK, LEAVE = ('verification', 'approval', 'hr_confirmation', 'face_check',
                                                              'leave')
LOOK_ONLY, OWN, NOBODY_ELSE, PAID, NOT_ACTIVE, COMPUTER_ONLY, TOO_OLD = ('look_only', 'own_record', 'nobody_else', 'payroll_done',
                                                                         'not_active', 'computer_only', 'too_old_to_enter')
REASON_MIN, REASON_MAX = 5, 500
LIMIT, LIMIT_MOST = 50, 100
SETTLED_DAYS = 31    # `settled` without a day: this many days back; closed days are looked at again as long
LATE_HOURS = 3       # a list still not made this long after its hour: the administrators are told

LIST, OPEN, LATE_MARK = 'closing_list', 'closing_open', 'closing_late'   # why a notice came, in words the app knows
LATE_REMARK = 'HR has already entered this day.'


def list_text(site, day, missing, waiting):
    return f'{site}, {day}: {missing} without attendance, {waiting} waiting for approval.'


def open_text(site, day, still):
    return f'{site}, {day}: {still} still without attendance.'


def late_text(site, day):
    return f'{site}, {day}: a mark arrived after HR entered the day.'


# ---------- when ----------

def _midnight(day):
    return datetime.combine(day, time())


def day_ends(day, shifts):
    """The end of the site's last shift that began on `day`; a shift that ends at or before its start ends the next
    day. A site without a shift: midnight. `shifts`: (name, start, end)."""
    ends = [datetime.combine(day + timedelta(days=1 if end <= start else 0), end) for _name, start, end in shifts]
    return max(ends) if ends else _midnight(day + timedelta(days=1))


def closes_at(day, shifts, hours, from_hour):
    """When a site's day is closed: in the morning after it (`from_hour`), and never before the last shift is over for
    `hours`, so the phones had time to send."""
    return max(day_ends(day, shifts) + timedelta(hours=hours), datetime.combine(day + timedelta(days=1), time(from_hour)))


def day_starts(day, shifts):
    return min((datetime.combine(day, start) for _name, start, _end in shifts), default=None)


def days_to_close(now, first, closed, shifts, hours, from_hour):
    """Every day from `first` (the day the closing was switched on, or the site was made) that is due and not closed
    yet, oldest first: a run missed while the server was down is made up, once."""
    day, out = first, []
    while closes_at(day, shifts, hours, from_hour) <= now:
        if day not in closed:
            out.append(day)
        day += timedelta(days=1)
    return out


def next_working(day, off=()):
    """The next day that is no day off (`off`: the company's days off around then). Nothing but days off: the day after."""
    first = day + timedelta(days=1)
    return next((each for each in (first + timedelta(days=n) for n in range(8)) if each not in off), first)


def head_told_from(day, made_at, hour, off=()):
    """When the HR Heads are told of what is still open: that hour of the next day after `day` that is no day off (P417). A list made only then or
    later (a night shift that ends late, a server that was down) waits for the same hour of the day after it was made.
    One made shortly before that hour does not wait: the time HR has then is short (the owner's rule: closed by noon)."""
    at = datetime.combine(next_working(day, off), time(hour))
    return at if made_at < at else datetime.combine(next_working(made_at.date(), off), time(hour))


# ---------- whose site ----------

def members_then(rows, changes, is_user=lambda user: True):
    """Who stood on a site's member list at an earlier moment: `rows` (row's name -> user, enabled) as they are now, taken
    back through the site's change history since then (`changes`: Frappe's saved versions, the newest first). An old name that is no user
    (`is_user`) leaves the row its present one."""
    rows = dict(rows)
    for data in changes:
        pairs = lambda key: [each for each in data.get(key) or () if each and each[0] == 'members']  # noqa: B023
        for _table, row in pairs('added'):
            rows.pop(row.get('name'), None)
        for _table, row in pairs('removed'):
            rows[row.get('name')] = (row.get('user'), row.get('enabled'))
        for _table, _place, name, parts in pairs('row_changed'):
            before = {field: old for field, old, _new in parts}
            if name in rows:
                user, enabled = rows[name]
                old = before.get('user', user)
                rows[name] = (old if is_user(old) else user, before.get('enabled', enabled))
    return {user for user, enabled in rows.values() if user and int(enabled or 0)}


def members_any(rows, changes):
    """For a history that cannot be read back: who is on the list now, and everybody its readable part puts on or takes
    off. Rather one name too many than somebody lost."""
    out = {user for user, enabled in rows.values() if user and enabled}
    for data in changes:
        for key in ('added', 'removed'):
            for each in (data.get(key) if isinstance(data, dict) else None) or ():
                row = each[1] if isinstance(each, (list, tuple)) and len(each) == 2 and each[0] == 'members' else None
                if isinstance(row, dict) and isinstance(row.get('user'), str) and row['user']:
                    out.add(row['user'])
    return out


def new_then(day, made, joined):
    """Whether somebody was new at that day: the employee record was made on it or later, or they joined in the month
    before it. Their team or their place on the member list may then have been entered late."""
    return made.date() >= day or bool(joined and joined >= day - timedelta(days=SETTLED_DAYS))


def site_on(day, history, starts, named=None):
    """The one site a person's day counts for: the one they were assigned to when that site's first shift of the day
    began; at a site without a shift, the last one of the day. Without a team that day: `named`, the first site on
    their record. `history`: (from when, site); `starts`: site -> when its first shift of that day begins, or None."""
    history = sorted((at, site) for at, site in history if at is not None)
    midnight, end = _midnight(day), _midnight(day + timedelta(days=1))

    def at(moment):
        return next((site for since, site in reversed(history) if since <= moment), None)

    first = at(midnight) or next((site for since, site in history if since < end), None)
    if first is None:
        return named or None
    start = starts.get(first)
    return (at(start) or first) if start else at(end - timedelta(microseconds=1))


def employed_on(day, status, joined, left):
    """Whether somebody was to work that day at all; who left since is still paid for their last days."""
    if status not in ('Active', 'Left') or (joined and joined > day):
        return False
    return left >= day if left else status == 'Active'


# ---------- what the day is now ----------

def entry_waits(state, hr_confirmation):
    """What an attendance entry waits for, or None. A draft or a returned one was never sent for approval: the day is
    missing, so it never keeps HR from entering it."""
    if state == 'Pending Verification':
        return VERIFICATION
    if state in ('Submitted', 'Verified'):
        return HR_CONFIRMATION if hr_confirmation else APPROVAL
    return None


def judge(attendance=None, by_hr=None, leave=None, waits=None, day_off=False, entered=None):
    """The person's day now. `attendance`: its submitted Attendance; `by_hr`: the name of the one HR entered here, with
    the status `entered` (a request or leave approved later writes over the same record: then it is no longer HR's);
    `leave`: an approved leave of the whole day; `waits`: what a mark or a leave waits for; `day_off`: a holiday, or
    the person was not to work. Nothing here ever makes somebody absent."""
    def day(state, waits_for=None, status=None, settled_by=None):
        return dict(state=state, waits_for=waits_for, status=status, settled_by=settled_by)
    if attendance:
        status = attendance.get('status')
        status = PRESENT if status == 'Work From Home' else status
        if by_hr and attendance.get('name') == by_hr and status == (entered or status):
            how = BY_HR
        elif attendance.get('custom_field_entry'):
            how = BY_MARK
        else:
            how = BY_LEAVE if attendance.get('leave_application') else BY_OTHER
        return day(SETTLED, status=status, settled_by=how)
    if leave:
        return day(SETTLED, status=ON_LEAVE, settled_by=BY_LEAVE)
    if waits:
        return day(WAITING, waits_for=waits)
    if day_off:
        return day(SETTLED, settled_by=BY_OTHER)
    return day(MISSING)


def why_not(now, hr, allowed_here, employed, own, paid, too_old=False):
    """Why this person may not enter the day here, or None. `hr`: HR of this site and nobody who approves;
    `allowed_here`: on the computer, or the phone while the owner's setting allows it; `own`: OWN or NOBODY_ELSE
    when another HR person enters it (`another_hr`), else None. HR's own entry may be put right until payroll; `too_old`: the setting ends it
    earlier, at the limit for late papers."""
    if not hr:
        return LOOK_ONLY
    if now['state'] == WAITING:
        return WAITING
    if now['state'] == SETTLED and now['settled_by'] != BY_HR:
        return SETTLED
    if own:
        return own
    if not employed:
        return NOT_ACTIVE
    if paid:
        return PAID
    if too_old:
        return TOO_OLD
    return None if allowed_here else COMPUTER_ONLY


def another_hr(user, mine, hr_person, heads, hr):
    """Whether somebody else in HR enters this day: OWN, NOBODY_ELSE when there is nobody, or None. `mine`: it is
    their own day, or a worker of theirs (marked, checked, captured, or in their own team). `hr_person`: the user the day
    belongs to, when that is HR: an HR Head enters it, and any other HR person the day of an HR Head. `heads`, `hr`:
    who enters at this site."""
    may = set(hr)
    if hr_person and hr_person not in heads:
        may &= set(heads)
    if not mine and (not hr_person or user in may):
        return None
    return OWN if may - {user, hr_person} else NOBODY_ELSE


ORDER = {MISSING: 0, WAITING: 1, SETTLED: 2}


def sort_key(row):
    return (row['day'], row['site_label'] or '', row['site'] or '', ORDER[row['state']], row['employee_name'] or '',
            row['name'])


def late_open(row):
    return bool(row.get('late_entry')) and not row.get('late_seen_at')


def shown(state, wanted, late):
    """Whether a row belongs in the list: everything open without a choice, else what was chosen."""
    if wanted == LATE:
        return late
    return state == wanted if wanted else (state != SETTLED or late)


def summaries(rows):
    """One line per day and site: how many are missing, wait, and have a late mark nobody has seen."""
    out = {}
    for row in rows:
        line = out.setdefault((row['day'], row['site_label'] or '', row['site'] or ''),
                              dict(day=row['day'], site=row['site'], site_label=row['site_label'],
                                   closed_at=row['closed_at'], missing=0, waiting=0, late=0))
        if row['state'] in (MISSING, WAITING):
            line[row['state']] += 1
        line['late'] += bool(row['late_mark'] and not row['late_mark']['seen'])
    return [out[key] for key in sorted(out)]
