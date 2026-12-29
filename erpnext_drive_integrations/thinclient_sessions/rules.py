"""Who may open the Personal profile on a thin client, when, and the session log's plain rules (P236; owner,
13 December 2026, final design "ya go"). No Frappe here: the settings arrive as plain values and every answer is
computed from them, so the rules are unit-tested as they run.

The thin client offers two profiles at its start screen: **Work** (the Desk, as always) and **Personal** (a sealed,
wiped-after-use browser), opened only after a company sign-in, which records who used the company's connection and
when. The admin decides, in one settings screen (Thin Client Profile Settings):

- **who:** the people with the role "Personal profile on thin clients". Everyone has it by default (new people when
  they are created, everyone else once, at the first migrate); the admin removes it from anyone.
- **where:** a switch per site, on by default (a site not listed is on), to turn Personal off at a site with a weak
  connection.
- **when:** restricted hours per company or site, several windows with days of the week, overnight allowed, none by
  default. A thin client follows its site's windows when its site has any, else its company's. During them Personal is
  not offered, except **short sessions** (on by default): 5 minutes (1 to 30), at most 3 a day (1 to 20), at least
  30 minutes apart (0 to 240). A short session is warned one minute before its end and then wiped ("short-session");
  a normal session still running when restricted hours start is warned five minutes before and wiped at their start
  ("restricted-hours"). Times are the thin client's own local time.

The session log keeps one row per session of either profile: who, which thin client, which site, which profile, the
start, the end, the duration and how it ended. Never the sites visited, page titles or anything typed.

Written with AI assistance (Claude).
"""
import base64
import datetime
import hashlib
import hmac
import json
import re

# key: (default, lowest, highest, what it is). The defaults live here and nowhere else.
SETTINGS = {
    'idle_minutes': (10, 2, 60, 'No key or mouse input in Guest for this long ends it.'),
    'retention_days': (90, 30, 365, 'Session log rows older than this are deleted by a daily job.'),
    'short_minutes': (5, 1, 30, 'How long a short Guest session during restricted hours lasts.'),
    'short_per_day': (3, 1, 20, 'How many short Guest sessions a person may open a day.'),
    'short_gap_minutes': (30, 0, 240, 'The least time between the end of a short session and the next.'),
    # P311 (owner, 20 December 2026): the LocalSend transfer record, kept 1 year by default.
    'localsend_retention_days': (365, 30, 3650, 'LocalSend transfer records older than this are deleted by a daily '
                                 'job.'),
    # Ticket age (MD, 21 December 2026: "24 hours"): a ticket older than this, counted from the time signed inside it
    # (the session's start), is refused, so an old ticket can no longer add records for its person. At most 24: an
    # admin may shorten it, never weaken it below the MD's rule (owner's review on #467, 21 December 2026).
    'ticket_max_hours': (24, 1, 24, 'A thin-client session ticket older than this is refused; the person gets a new '
                         'one at the next sign-in.'),
    # What Guest keeps (owner, 28 December 2026; guest_box.py): in the person's own box on the thin client.
    'guest_stick_mb': (500, 100, 5000, 'The most a person can keep on a thin client that starts from a stick, in MB.'),
    'guest_disk_mb': (5000, 500, 50000, 'The most a person can keep on a thin client on a hard disk, in MB.'),
    'guest_keep_days': (90, 7, 365, 'What nobody opened for this long is deleted.'),
}
# key: (default, what it is): the on/off settings.
SWITCHES = {
    # Guest keeps things only on a PC that proved its TPM (owner's choice still open; guest_box.py).
    'guest_only_tpm': (False, 'Guest keeps things only on a thin client with a TPM.'),
    'short_sessions': (True, 'Short sessions during office hours, and during the older restricted hours.'),
}
# The ticks of a row of office hours (owner, 28 December 2026), with what an empty one means. Off: open all day.
OFFICE_TICKS = {'free_time_only': False, 'mon': False, 'tue': False, 'wed': False, 'thu': False, 'fri': False,
                'sat': False, 'sun': True, 'holidays': True}
# What the settings page says about these rows; the labels are in the doctype Thin Client Office Hours.
TEXTS = {
    'time_missing': 'Office hours need both From and To.',
    'name_missing': 'Each row needs a company or site.',
    'listed_twice': '{name} is listed twice.',
    'no_list': '{name} has no holiday list. Holidays count as ordinary days.',
    'list_ended': 'The holiday list of {name} ended on {day}. Holidays count as ordinary days.',
    'no_company': '{name} has no company. Holidays count as ordinary days.',
}
DAY_MINUTES = 1440
SITE_KEEP_DEFAULT = True           # a site not listed keeps what people do in Guest
SITE_PERSONAL_DEFAULT = True       # a site not listed in the sites table offers Personal
ROLE = 'Personal profile on thin clients'
SHORT_WARN_SECONDS = 60            # a short session is warned this long before its end
RESTRICTED_WARN_SECONDS = 300      # a normal session is warned this long before restricted hours start
LOOK_AHEAD_DAYS = 8                # the next restricted period is searched this far ahead
EXTENSIONS_MAX = 200
SITE_MAX = 80
VALUE_MAX = 140
STALE_MINUTES = 30        # an open session not heard from for this long is closed as "unknown" (hourly job)
LIVE_MINUTES = 15         # "On Personal now" lists open Personal sessions heard from within this time
CLOCK_AHEAD_SECONDS = 120
CLOCK_BEHIND_SECONDS = 86400
TICKET_FUTURE_SECONDS = 300   # a ticket's signed time may be at most this far ahead of the server's clock

PROFILES = ('work', 'personal')
PROFILE_NAMES = {'work': 'Work', 'personal': 'Personal'}
END_REASONS = ('sign-out', 'idle', 'restart', 'short-session', 'restricted-hours', 'unknown')
END_REASON_NAMES = {'sign-out': 'sign-out', 'idle': 'idle', 'restart': 'restart',
                    'short-session': 'short session ended', 'restricted-hours': 'restricted hours',
                    'unknown': 'unknown'}
KINDS = ('start', 'beat', 'end')
LEVELS = ('Company', 'Site')
DAYS = ('Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun')
SESSION_ID = re.compile(r'^[0-9a-f]{32}$')
DEVICE = re.compile(r'^[a-z][a-z0-9-]{0,62}$')
DESK = re.compile(r'^(.+)-d[1-9]$')       # desk N of a PC with several (thinclient_approval.DESK_NAME)
EXTENSION_ID = re.compile(r'^[a-p]{32}$')
TZ_NAME = re.compile(r'^[A-Za-z][A-Za-z0-9_+\-]{0,30}(/[A-Za-z0-9_+\-]{1,30}){0,2}$')
TICKET_DOMAIN = b'thinclient-session-ticket-v1'


class SettingError(ValueError):
    """A value the settings screen refuses; `code` is the refusal code listed in the guide and the README."""

    def __init__(self, message, code='tc_setting_out_of_range'):
        super().__init__(message)
        self.code = code


class Refused(Exception):
    """A call refused for a reason the Desk shows the person (`code`, `message`)."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code, self.message = code, message


# ---------- values ----------

def _number(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str) and value.strip().lstrip('-').isdigit():
        return int(value.strip())
    return None


def _switch_value(value, default):
    """A Check field: 1/0, True/False, '1'/'0'; empty: the default. None when it is something else."""
    if value in (None, ''):
        return default
    if isinstance(value, bool):
        return value
    number = _number(value)
    return bool(number) if number in (0, 1) else None


def _lines(text):
    if isinstance(text, (list, tuple)):
        items = text
    else:
        items = re.split(r'[\n,]', str(text or ''))
    return [str(i).strip() for i in items if str(i).strip()]


def minutes(value):
    """A time of day as minutes after midnight: "HH:MM", "HH:MM:SS", a timedelta or a time. None when empty;
    ValueError when it is not a time."""
    if value in (None, ''):
        return None
    if isinstance(value, datetime.timedelta):
        total = int(value.total_seconds())
        if not 0 <= total < 86400:
            raise ValueError('not a time of day')
        return total // 60
    if isinstance(value, datetime.time):
        return value.hour * 60 + value.minute
    match = re.fullmatch(r'(\d{1,2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?', str(value).strip())
    if not match or int(match.group(1)) > 23 or int(match.group(2)) > 59 or int(match.group(3) or 0) > 59:
        raise ValueError('not a time of day')
    return int(match.group(1)) * 60 + int(match.group(2))


def days(text):
    """The days a window starts on: a comma list of Mon..Sun (any case). Empty: every day (None). ValueError for
    anything else."""
    items = _lines(text)
    if not items:
        return None
    out = set()
    for item in items:
        name = item[:1].upper() + item[1:].lower()
        if name not in DAYS:
            raise ValueError(item)
        out.add(DAYS.index(name))
    return frozenset(out)


def ticked(row, key):
    """One tick of an office-hours row; an empty one has its default."""
    value = _switch_value(row.get(key), OFFICE_TICKS[key])
    return OFFICE_TICKS[key] if value is None else value


def office_name(row):
    """(level, name) of an office-hours row: its company or its site, each chosen from what there is."""
    level = str(row.get('applies_to') or '').strip()
    return level, str(row.get(level.lower()) or '').strip() if level in LEVELS else ''


def office_row(row):
    """An office-hours row as {'on', 'start', 'end', 'open', 'holidays'}. Raises SettingError (tc_bad_time)."""
    if any(row.get(key) in (None, '') for key in ('from_time', 'to_time')):
        raise SettingError(TEXTS['time_missing'], 'tc_bad_time')
    win = window('', row.get('from_time'), row.get('to_time'))
    return {'on': ticked(row, 'free_time_only'), 'start': win['start'], 'end': win['end'],
            'holidays': ticked(row, 'holidays'),
            'open': frozenset(n for n, day in enumerate(DAYS) if ticked(row, day.lower()))}


def office_windows(office, holidays=()):
    """The restricted windows an office-hours row makes: none when it is off. A day open all day, or a holiday, is
    open from midnight to midnight, so overnight hours are two windows, each on its own day."""
    if not office['on']:
        return []
    start, end = office['start'], office['end']
    parts = [(start, end)] if start < end else [(start, DAY_MINUTES)] + ([(0, end)] if end else [])
    return [{'days': frozenset(range(7)) - office['open'], 'start': a, 'end': b,
             'not_on': frozenset(holidays) if office['holidays'] else frozenset()} for a, b in parts]


def window(day_text, start, end):
    """A restricted window {'days', 'start', 'end'} from a row's three fields. From and To are both needed and must
    differ; To before From runs overnight. Raises SettingError (tc_bad_time, tc_bad_days)."""
    try:
        a, b = minutes(start), minutes(end)
    except ValueError:
        raise SettingError('From and To must be times of day, such as 09:00.', 'tc_bad_time') from None
    if a is None or b is None:
        raise SettingError('Restricted hours need both From and To.', 'tc_bad_time')
    if a == b:
        raise SettingError('From and To must differ (22:00 to 06:00 runs overnight).', 'tc_bad_time')
    try:
        d = days(day_text)
    except ValueError as exc:
        raise SettingError(f'Days must be a comma list of Mon, Tue, Wed, Thu, Fri, Sat, Sun ("{exc}" is not).',
                           'tc_bad_days') from None
    return {'days': d, 'start': a, 'end': b}


def _key(level, value):
    value = str(value or '').strip()
    return value.lower() if level == 'Site' else value


# ---------- the settings screen ----------

def check(values, devices=(), sites=(), restricted=(), role_exists=None, office=()):
    """Refuse what the settings screen must not save. values: the single's fields; devices, sites, restricted and
    office: the tables' rows (dicts). role_exists: a callable, when the site can say (None: not checked)."""
    for key, (_default, low, high, _what) in SETTINGS.items():
        raw = values.get(key)
        if raw in (None, ''):
            continue
        number = _number(raw)
        if number is None:
            raise SettingError(f'{key} must be a whole number from {low} to {high}.', 'tc_setting_not_a_number')
        if not low <= number <= high:
            raise SettingError(f'{key} must be from {low} to {high}; {number} is outside.')
    for key, (default, _what) in SWITCHES.items():
        if _switch_value(values.get(key), default) is None:
            raise SettingError(f'{key} must be on or off.')
    for role in _lines(values.get('log_reader_roles')):
        if role_exists is not None and not role_exists(role):
            raise SettingError(f'Log readers: there is no role "{role}".', 'tc_bad_role')
    lists = {}
    for field in ('extensions_allowed', 'extensions_blocked'):
        ids = _lines(values.get(field))
        if len(ids) > EXTENSIONS_MAX:
            raise SettingError(f'{field}: at most {EXTENSIONS_MAX} extension IDs.', 'tc_bad_extension_id')
        for ext in ids:
            if not EXTENSION_ID.match(ext):
                raise SettingError(f'{field}: "{ext[:40]}" is not an extension ID (32 letters a to p).',
                                   'tc_bad_extension_id')
        lists[field] = set(ids)
    both = lists['extensions_allowed'] & lists['extensions_blocked']
    if both:
        raise SettingError(f'An extension cannot be both allowed and blocked: {sorted(both)[0]}.',
                           'tc_bad_extension_id')
    seen = set()
    for row in devices or ():
        device = str(row.get('device') or '').strip()
        site = str(row.get('site') or '').strip()
        if not DEVICE.match(device):
            raise SettingError(f'"{device[:40]}" is not a thin client name (as the Devices page shows it).',
                               'tc_bad_device')
        if device in seen:
            raise SettingError(f'The thin client {device} is listed twice.', 'tc_bad_device')
        seen.add(device)
        if not 1 <= len(site) <= SITE_MAX:
            raise SettingError(f'The thin client {device} needs a site name of 1 to {SITE_MAX} characters.',
                               'tc_bad_device')
    seen = set()
    for row in sites or ():
        site = str(row.get('site') or '').strip()
        if not 1 <= len(site) <= SITE_MAX:
            raise SettingError(f'A site needs a name of 1 to {SITE_MAX} characters.', 'tc_bad_site')
        if site.lower() in seen:
            raise SettingError(f'The site "{site}" is listed twice.', 'tc_duplicate_site')
        seen.add(site.lower())
        if _switch_value(row.get('personal'), SITE_PERSONAL_DEFAULT) is None:
            raise SettingError(f'The site "{site}": Guest must be on or off.', 'tc_bad_site')
        if _switch_value(row.get('keep'), SITE_KEEP_DEFAULT) is None:
            raise SettingError(f'The site "{site}": Guest must be on or off.', 'tc_bad_site')
    for row in restricted or ():
        level = str(row.get('applies_to') or '').strip()
        value = str(row.get('value') or '').strip()
        if level not in LEVELS or not 1 <= len(value) <= VALUE_MAX:
            raise SettingError('Each restricted-hours row needs "Applies to" (Company or Site) and a company or '
                               'site name.', 'tc_bad_level')
        window(row.get('days'), row.get('from_time'), row.get('to_time'))
    seen = set()
    for row in office or ():
        level, value = office_name(row)
        if level not in LEVELS or not 1 <= len(value) <= VALUE_MAX:
            raise SettingError(TEXTS['name_missing'], 'tc_bad_level')
        if (level, _key(level, value)) in seen:
            raise SettingError(TEXTS['listed_twice'].format(name=value), 'tc_duplicate_site')
        seen.add((level, _key(level, value)))
        office_row(row)


def clean(values, devices=(), sites=(), restricted=(), office=(), holidays=None):
    """The settings in force. A stored value out of range falls back to its default; a row that does not pass the
    checks is left out (it cannot be saved that way; this guards rows written some other way). holidays:
    {company: dates}, under '' those for a thin client without a company."""
    values = values or {}
    out = {}
    for key, (default, low, high, _what) in SETTINGS.items():
        number = _number(values.get(key))
        out[key] = number if number is not None and low <= number <= high else default
    for key, (default, _what) in SWITCHES.items():
        value = _switch_value(values.get(key), default)
        out[key] = default if value is None else value
    out['log_reader_roles'] = _lines(values.get('log_reader_roles'))
    allowed = [e for e in _lines(values.get('extensions_allowed')) if EXTENSION_ID.match(e)][:EXTENSIONS_MAX]
    blocked = [e for e in _lines(values.get('extensions_blocked')) if EXTENSION_ID.match(e)][:EXTENSIONS_MAX]
    out['extensions_allowed'] = [e for e in allowed if e not in blocked]
    out['extensions_blocked'] = blocked
    out['devices'] = {}
    for row in devices or ():
        device, site = str(row.get('device') or '').strip(), str(row.get('site') or '').strip()
        if DEVICE.match(device) and 1 <= len(site) <= SITE_MAX and device not in out['devices']:
            out['devices'][device] = {'site': site, 'company': str(row.get('company') or '').strip()}
    out['sites'], out['sites_keep'] = {}, {}
    for row in sites or ():
        site = str(row.get('site') or '').strip()
        on = _switch_value(row.get('personal'), SITE_PERSONAL_DEFAULT)
        if 1 <= len(site) <= SITE_MAX and on is not None:
            out['sites'].setdefault(site.lower(), on)
            # a value nobody can read keeps nothing: the safer side here
            out['sites_keep'].setdefault(site.lower(), _switch_value(row.get('keep'), SITE_KEEP_DEFAULT) is True)
    out['restricted'] = {}
    for row in restricted or ():
        level, value = str(row.get('applies_to') or '').strip(), str(row.get('value') or '').strip()
        if level not in LEVELS or not value:
            continue
        try:
            win = window(row.get('days'), row.get('from_time'), row.get('to_time'))
        except SettingError:
            continue
        out['restricted'].setdefault((level, _key(level, value)), []).append(win)
    out['office'], out['holidays'] = {}, dict(holidays or {})
    for row in office or ():
        level, value = office_name(row)
        if level not in LEVELS or not value:
            continue
        try:
            out['office'].setdefault((level, _key(level, value)), office_row(row))
        except SettingError:
            continue
    return out


# ---------- time windows ----------

def _on_day(win, day):
    """Whether a window opens on this day."""
    return (win['days'] is None or day.weekday() in win['days']) and day not in win.get('not_on', ())


def is_open(win, now):
    """(open, ends) for one window at `now`, an aware datetime in the thin client's own time zone. ends: the aware
    datetime when this window closes."""
    tz = now.tzinfo
    today = now.date()
    at = now.hour * 60 + now.minute
    start, end = win['start'], win['end']

    def starts(day):
        return _on_day(win, day)

    def moment(day, mins):
        if mins == DAY_MINUTES:
            day, mins = day + datetime.timedelta(days=1), 0
        return datetime.datetime.combine(day, datetime.time(mins // 60, mins % 60), tzinfo=tz)

    if start < end:
        if starts(today) and start <= at < end:
            return True, moment(today, end)
        return False, None
    # overnight: from start on the day it starts until end the next morning
    if starts(today) and at >= start:
        return True, moment(today + datetime.timedelta(days=1), end)
    yesterday = today - datetime.timedelta(days=1)
    if starts(yesterday) and at < end:
        return True, moment(today, end)
    return False, None


def _starts(win, now):
    """The moments within LOOK_AHEAD_DAYS (from yesterday) at which this window opens."""
    tz = now.tzinfo
    for offset in range(-1, LOOK_AHEAD_DAYS + 1):
        day = now.date() + datetime.timedelta(days=offset)
        if _on_day(win, day):
            yield datetime.datetime.combine(day, datetime.time(win['start'] // 60, win['start'] % 60), tzinfo=tz)


def restricted_now(windows, now):
    """Whether any of `windows` is open at `now`."""
    return any(is_open(w, now)[0] for w in windows or ())


def next_restricted(windows, now):
    """The next moment after `now` at which restricted hours begin (a window opens while none is open), within
    LOOK_AHEAD_DAYS; None when there is none."""
    later = sorted(m for w in windows or () for m in _starts(w, now) if m > now)
    for moment in later:
        before = moment - datetime.timedelta(minutes=1)
        if not restricted_now(windows, before):
            return moment
    return None


def _unix(moment):
    return int(moment.timestamp()) if moment is not None else None


def known_as(s, device, was=None):
    """The name under which the settings know this thin client (its site, company and hours): its own; else the one an
    older image gave itself (`was`: from its first network card), so what was set for it stays; else, for a desk, its PC's."""
    pc = DESK.match(device)
    for name in (device, was, pc and pc.group(1)):
        if isinstance(name, str) and name in s['devices']:
            return name
    return device


def _place(s, device):
    return s['devices'].get(device) or {'site': '', 'company': ''}


def _site_on(s, place):
    if not place['site']:
        return SITE_PERSONAL_DEFAULT
    return s['sites'].get(place['site'].lower(), SITE_PERSONAL_DEFAULT)


def keeps(s, device):
    """Whether what people do in Guest is kept at this thin client's site (guest_box.py)."""
    return s['sites_keep'].get(_place(s, device)['site'].lower(), SITE_KEEP_DEFAULT)


def windows_for(s, device):
    """The restricted hours a thin client follows: its site's when its site has any row, else its company's (the
    most specific wins). Restricted hours and office hours of the same name add up. A site's office-hours row that is
    off leaves the site open all day, whatever its company says."""
    place = _place(s, device)
    for level, value in (('Site', place['site']), ('Company', place['company'])):
        key = (level, _key(level, value))
        if value and (key in s['restricted'] or key in s['office']):
            office = s['office'].get(key)
            days_off = s['holidays'].get(place['company'], ())
            return s['restricted'].get(key, []) + (office_windows(office, days_off) if office else [])
    return []


def offer(s, device, now):
    """Before anyone signs in: whether the thin client shows Personal at its start screen (the person is not known
    yet). Shown when the site is on and either no restricted hours are on now or short sessions are allowed. until:
    when the offer next goes away (unix seconds), when that is known."""
    if not _site_on(s, _place(s, device)):
        return {'personal': False, 'until': None}
    wins = windows_for(s, device)
    if restricted_now(wins, now):
        return {'personal': bool(s['short_sessions']), 'until': None}
    until = None if s['short_sessions'] else _unix(next_restricted(wins, now))
    return {'personal': True, 'until': until}


def _day_bounds(now):
    start = datetime.datetime.combine(now.date(), datetime.time(0, 0), tzinfo=now.tzinfo)
    return int(start.timestamp()), int((start + datetime.timedelta(days=1)).timestamp())


def _clock(unix, tz):
    return datetime.datetime.fromtimestamp(unix, tz).strftime('%H:%M')


def decide(s, device, user, roles, now, shorts=()):
    """After the company sign-in: may this person open Personal on this thin client now? Returns {'short': bool}: a
    short session during restricted hours, or a normal one. shorts: the person's recent short sessions (rows with
    started, ended, status), on any thin client. Raises Refused with tc_personal_off, tc_personal_not_for_you,
    tc_personal_outside_hours, tc_short_limit or tc_short_gap."""
    if not _site_on(s, _place(s, device)):
        raise Refused('tc_personal_off', 'Guest is off on this computer.')
    if ROLE not in set(roles or ()):
        raise Refused('tc_personal_not_for_you', 'Guest is not open to you. Ask your administrator.')
    if not restricted_now(windows_for(s, device), now):
        return {'short': False}
    if not s['short_sessions']:
        raise Refused('tc_personal_outside_hours', 'Guest is closed at this hour.')
    unix = _unix(now)
    day_start, day_end = _day_bounds(now)
    today = [r for r in shorts or () if r.get('started') is not None and day_start <= r['started'] < day_end]
    if len(today) >= s['short_per_day']:
        raise Refused('tc_short_limit', f'You have had your {s["short_per_day"]} short Guest sessions today.')
    gap = s['short_gap_minutes'] * 60
    last = None
    for r in shorts or ():
        end = r.get('ended') if r.get('status') == 'ended' else unix       # an open one counts as going on now
        if end is not None:
            last = end if last is None else max(last, end)
    if last is not None and gap and unix < last + gap:
        raise Refused('tc_short_gap', f'The next short Guest session can start at {_clock(last + gap, now.tzinfo)}.')
    return {'short': True}


def policy(s, device, user, roles, now, row=None):
    """What the thin client applies to a running Personal session (the answer to its ticket, its start and every
    beat): {allowed, idle_minutes, now, ends_at, end_reason, warn_seconds, extensions_allowed, extensions_blocked}.
    now: this server's clock, the one ends_at was worked out with; the thin client counts ends_at - now on its steady clock.

    - The role removed or the site switched off: allowed False, ends_at None (the thin client ends it now).
    - A short session: ends_at its start plus short_minutes, end_reason short-session, a warning 60 seconds before.
    - A normal session: ends_at when restricted hours next begin (None when there are none within 8 days),
      end_reason restricted-hours, a warning 300 seconds before. If restricted hours are already on (the admin
      changed them while it ran), the session ends at row['planned_end'], which the server sets once to five minutes
      after it first saw this, so the warning still comes and later beats do not move the end."""
    row = row or {}
    out = {'allowed': True, 'idle_minutes': s['idle_minutes'], 'now': _unix(now), 'ends_at': None, 'end_reason': None,
           'warn_seconds': 0, 'extensions_allowed': list(s['extensions_allowed']),
           'extensions_blocked': list(s['extensions_blocked'])}
    if not _site_on(s, _place(s, device)) or ROLE not in set(roles or ()):
        out['allowed'] = False
        return out
    if row.get('short'):
        start = row.get('started') if row.get('started') is not None else _unix(now)
        out.update(ends_at=start + s['short_minutes'] * 60, end_reason='short-session',
                   warn_seconds=SHORT_WARN_SECONDS)
        return out
    wins = windows_for(s, device)
    if restricted_now(wins, now):
        ends = row.get('planned_end') or _unix(now) + RESTRICTED_WARN_SECONDS
    else:
        ends = _unix(next_restricted(wins, now))
    out.update(ends_at=ends, end_reason='restricted-hours' if ends is not None else None,
               warn_seconds=RESTRICTED_WARN_SECONDS if ends is not None else 0)
    return out


def planned_end(s, device, now, row):
    """For a normal Personal session found inside restricted hours: the end to keep on its row (now plus the
    five-minute warning), once; None when nothing is to be stored."""
    if row.get('short') or row.get('planned_end') or row.get('profile') != 'Personal':
        return None
    if restricted_now(windows_for(s, device), now):
        return _unix(now) + RESTRICTED_WARN_SECONDS
    return None


def may_read(roles, s):
    """Who may read the session log: System Manager, and the roles the admin named."""
    roles = set(roles or ())
    return 'System Manager' in roles or bool(roles & set(s['log_reader_roles']))


# ---------- requests ----------

def check_request(profile, session_id, device):
    if profile not in PROFILES:
        raise Refused('tc_bad_request', 'profile must be work or personal')
    if not isinstance(session_id, str) or not SESSION_ID.match(session_id):
        raise Refused('tc_bad_request', 'session_id must be 32 lower-case hex digits')
    if not isinstance(device, str) or not DEVICE.match(device):
        raise Refused('tc_bad_request', 'device is not a thin client name')


def tz_name(text):
    """A time zone name as the thin client sends it (Area/City), or '' when it does not look like one."""
    return text if isinstance(text, str) and TZ_NAME.match(text) and '..' not in text else ''


def zone(name):
    """The time zone for a name, or None when it is not one this server knows. UTC needs no time zone database."""
    name = tz_name(name)
    if not name:
        return None
    if name in ('UTC', 'Etc/UTC', 'Etc/GMT', 'GMT'):
        return datetime.timezone.utc
    try:
        import zoneinfo
        return zoneinfo.ZoneInfo(name)
    except Exception:  # noqa: BLE001 - an unknown name, or no time zone database: the caller falls back
        return None


# ---------- the ticket ----------

def _b64(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b'=').decode('ascii')


def _unb64(text):
    return base64.urlsafe_b64decode(text + '=' * (-len(text) % 4))


def ticket_key(secret):
    """The ticket key: the site's own secret, domain-separated so it is used for nothing else."""
    raw = secret.encode('utf-8') if isinstance(secret, str) else bytes(secret)
    return hmac.new(raw, TICKET_DOMAIN, hashlib.sha256).digest()


def make_ticket(key, session_id, user, profile, device, tz, issued, short=False, was=None, guest=None):
    """The signed ticket; 'h': 1 marks a short session (so a row lost on the server is written again as one);
    'w': the name an older image gave this thin client (`known_as`); 'g': what `guest_box.note` says of the sign-in
    a Guest session began with."""
    claim = {'s': session_id, 'u': user, 'p': profile, 'd': device, 'z': tz, 't': int(issued)}
    if short:
        claim['h'] = 1
    if was:
        claim['w'] = was
    if guest:
        claim['g'] = guest
    body = json.dumps(claim, separators=(',', ':'), sort_keys=True).encode('utf-8')
    mac = hmac.new(key, b'v1.' + body, hashlib.sha256).digest()
    return 'v1.' + _b64(body) + '.' + _b64(mac)


def read_ticket(key, ticket, now, max_hours):
    """The ticket's contents when its signature is ours and its signed time 't' is within max_hours before now and at
    most TICKET_FUTURE_SECONDS after it. Refused tc_bad_ticket when it is not ours or has no signed time (no grace for
    an older format); tc_old_ticket when its time is outside those limits. Only the signed time counts; the caller
    never supplies it."""
    try:
        if not isinstance(ticket, str) or len(ticket) > 2048:
            raise ValueError
        version, body64, mac64 = ticket.split('.')
        if version != 'v1':
            raise ValueError
        body = _unb64(body64)
        if not hmac.compare_digest(_unb64(mac64), hmac.new(key, b'v1.' + body, hashlib.sha256).digest()):
            raise ValueError
        data = json.loads(body.decode('utf-8'))
        check_request(data['p'], data['s'], data['d'])
        if not isinstance(data['u'], str) or not data['u']:
            raise ValueError
        issued = data['t']
        if type(issued) is not int:
            raise ValueError
    except (ValueError, KeyError, TypeError, Refused, UnicodeDecodeError):
        raise Refused('tc_bad_ticket', 'not a ticket from this server') from None
    if issued < now - max_hours * 3600 or issued > now + TICKET_FUTURE_SECONDS:
        raise Refused('tc_old_ticket', 'the ticket is too old or not valid yet; sign in again')
    return data


# ---------- the session log ----------

def clamp_at(at, start, now):
    """The thin client's time for an event, kept within a day before the session's start and two minutes ahead of the
    server's clock."""
    at = _number(at)
    if at is None:
        raise Refused('tc_bad_request', 'at must be a whole number of seconds')
    low = (start if start is not None else now) - CLOCK_BEHIND_SECONDS
    return max(low, min(at, now + CLOCK_AHEAD_SECONDS))


def apply_event(row, kind, at, reason, now):
    """The session row after one event from the thin client (row: a dict with started, last_seen, ended, reason,
    status; unix seconds). Every event may come more than once (the thin client sends again until it gets an answer):
    the result is the same. Returns the changed row (a new dict)."""
    if kind not in KINDS:
        raise Refused('tc_bad_request', 'kind must be start, beat or end')
    row = dict(row)
    at = clamp_at(at, row.get('started'), now)
    if kind == 'end':
        if reason not in END_REASONS:
            raise Refused('tc_bad_request', 'reason must be one of ' + ', '.join(END_REASONS))
    if row.get('status') == 'ended':
        # once ended it stays as it was, except a session the server closed as "unknown" (not heard from, or a new
        # session on the same thin client): the thin client's own end, when it arrives, replaces it
        if kind == 'end' and reason != 'unknown' and row.get('reason') == 'unknown' and row.get('closed_by_server'):
            row.update(ended=max(at, row.get('started') or at), reason=reason, closed_by_server=False)
            row['last_seen'] = max(row.get('last_seen') or at, at)
            row['duration'] = max(0, row['ended'] - (row.get('started') or row['ended']))
        return row
    if kind == 'start':
        row['started'] = min(row['started'], at) if row.get('started') is not None else at
    row['last_seen'] = max(row.get('last_seen') or at, at)
    if kind == 'end':
        row.update(status='ended', ended=max(at, row.get('started') or at), reason=reason, closed_by_server=False)
    if row.get('status') == 'ended' and row.get('ended') is not None and row.get('started') is not None:
        row['duration'] = max(0, row['ended'] - row['started'])
    return row


def stale(rows, now, minutes_=STALE_MINUTES):
    """The open rows not heard from for `minutes_`: each closed as unknown at its last word. 0: every open one, without looking at the
    time, for a PC whose clock is fast (`clamp_at` lets its last word lie `CLOCK_AHEAD_SECONDS` ahead)."""
    out = []
    for row in rows:
        last = row.get('last_seen')
        if row.get('status') == 'open' and (not minutes_ or last is not None and now - last >= minutes_ * 60):
            last = last if last is not None else row.get('started') if row.get('started') is not None else now
            out.append(dict(row, status='ended', ended=last, reason='unknown', closed_by_server=True,
                            duration=max(0, last - (row['started'] if row.get('started') is not None else last))))
    return out


def silent(row):
    """Whether the server itself closed this session; `_close_others` writes the same marks, so the caller also looks for a
    newer session."""
    return row.get('status') == 'ended' and row.get('reason') == 'unknown' and bool(row.get('closed_by_server'))


def heard_now(at, row, now):
    """Whether a beat's time is of now: one kept from before the break would only be closed again."""
    return now - clamp_at(at, row.get('started'), now) < STALE_MINUTES * 60


def opened(row):
    """The session goes on (P198). Its time still counts from its start to its last word, the silence with it, as when the
    hourly job had not run in between."""
    return dict(row, status='open', ended=None, reason='', closed_by_server=False, duration=0)


def live(rows, now, minutes_=LIVE_MINUTES):
    """"On Personal now": open Personal sessions heard from within `minutes_`, oldest first."""
    out = [r for r in rows if r.get('status') == 'open' and r.get('profile') == 'Personal'
           and r.get('last_seen') is not None and now - r['last_seen'] < minutes_ * 60]
    return sorted(out, key=lambda r: r.get('started') or 0)


def period_bounds(period, now):
    """[start, end) of today or this week (Monday first) at `now`, an aware datetime; unix seconds."""
    day = now.date()
    if period == 'week':
        day -= datetime.timedelta(days=day.weekday())
        length = 7
    elif period == 'day':
        length = 1
    else:
        raise Refused('tc_bad_request', 'period must be day or week')
    start = datetime.datetime.combine(day, datetime.time(0, 0), tzinfo=now.tzinfo)
    end = datetime.datetime.combine(day + datetime.timedelta(days=length), datetime.time(0, 0), tzinfo=now.tzinfo)
    return int(start.timestamp()), int(end.timestamp())


def totals(rows, start, end, now):
    """Seconds per person and profile within [start, end): each session clipped to the period; an open one counts to
    its last word (or now, if that is sooner)."""
    out = {}
    for r in rows:
        begin = r.get('started')
        if begin is None:
            continue
        finish = r.get('ended') if r.get('status') == 'ended' else min(now, max(r.get('last_seen') or begin, begin))
        if finish is None:
            continue
        seconds = max(0, min(finish, end) - max(begin, start))
        if not seconds:
            continue
        person = out.setdefault(r['user'], {'user': r['user'], 'full_name': r.get('full_name') or r['user'],
                                            'Work': 0, 'Personal': 0})
        person[r.get('profile') if r.get('profile') in ('Work', 'Personal') else 'Work'] += seconds
    return sorted(out.values(), key=lambda p: (-(p['Work'] + p['Personal']), p['user']))


def purge_before(now, retention_days):
    """Rows that started before this (unix seconds) are deleted; the retention is kept within 30 to 365 days."""
    _default, low, high, _what = SETTINGS['retention_days']
    days_ = _number(retention_days)
    days_ = days_ if days_ is not None and low <= days_ <= high else SETTINGS['retention_days'][0]
    return now - days_ * 86400
