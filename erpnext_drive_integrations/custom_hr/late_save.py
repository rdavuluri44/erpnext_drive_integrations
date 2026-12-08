"""Late saves from the phone (owner, 6 December 2026: "go with recommendation 1 to 5", item 3, on the developer's
request OUT-1 on #225).

The phone app may keep a write it could not send (no signal) and send it later. The write then carries:

* `made_at`: when the person made it, on the phone's clock (ISO 8601; with or without a zone);
* `clock_offset_s`: the difference to the server's clock the phone measured at its last connection (server minus
  phone, in seconds), as the own check-in sends it.

The server corrects the time (`made_at + clock_offset_s`) and refuses a write made longer ago than the admin setting
`late_save_max_days` (default 7, 1 to 30): `too_old_to_save`. A corrected time in the future beyond the clock
tolerance (two minutes, as the own check-in) is refused `time_future`; an unreadable time `time_invalid`; an offset
that is no number or larger than the limit itself `clock_invalid`. The corrected time is kept beside the server's own
arrival time (the request ID row's `creation`) as `made_on_phone_at` on the App Request row.

A write without `made_at` is made now, as before (older apps keep working: additive).

Decisions (approve, reject, verify, pay, review, decide; a task's confirm and reopen) are not late saves: they stay
online only, and a decision sent with `made_at` is refused by its call (`online_only`).

A resend of a late save the server already answered gets its first answer, whatever its age now (`is_repeat`): the
age is judged when the write first arrives.

The rules here need no Frappe; the functions after "on a site" read the setting and the server's clock.
"""
import math
from datetime import datetime, timedelta, tzinfo

from erpnext_drive_integrations.custom_hr.domain import CLOCK_TOLERANCE, GPS_FRESHNESS, RuleError

SETTING = 'late_save_max_days'
DEFAULT_MAX_DAYS = 7  # the default; the admin setting `late_save_max_days` (Phone App Settings, 1 to 30) decides
FIELD = 'made_on_phone_at'
TOO_OLD = 'too_old_to_save'
ONLINE_ONLY = 'online_only'
ONLINE_ONLY_MESSAGE = 'A decision is made online only. Connect and do it again.'


def sent(value):
    """True when the phone sent a time (an empty value is none)."""
    return value is not None and not (isinstance(value, str) and not value.strip())


def parse(value, zone=None):
    """The phone's `made_at` as a plain (zone-less) datetime. A time with a zone is put on `zone` (the site's own
    time zone, which the server's times are in) first; without a zone it is read as written."""
    if isinstance(value, datetime):
        moment = value
    elif isinstance(value, str) and value.strip():
        text = value.strip()
        if text[-1:] in ('Z', 'z'):
            text = text[:-1] + '+00:00'
        try:
            moment = datetime.fromisoformat(text)
        except ValueError:
            raise RuleError('The time the save was made cannot be read. Update the app.', 'time_invalid')
    else:
        raise RuleError('The time the save was made cannot be read. Update the app.', 'time_invalid')
    if moment.tzinfo is not None:
        zone = _tzinfo(zone)
        if zone is not None:
            moment = moment.astimezone(zone)
        moment = moment.replace(tzinfo=None)
    return moment


def _tzinfo(zone):
    """A zone name (the site's `time_zone`) or a tzinfo as a tzinfo; None when there is none or it is unknown."""
    if zone is None or isinstance(zone, tzinfo):
        return zone
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(str(zone))
    except Exception:  # noqa: BLE001 - an unknown zone: the time is read as written
        return None


def offset(value, max_days):
    """`clock_offset_s` as seconds: none is 0 (the phone's clock is taken as right). Not a number, or larger than the
    age limit itself: `clock_invalid`."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return 0.0
    if isinstance(value, bool):
        raise RuleError('The phone clock difference is invalid. Connect once and try again.', 'clock_invalid')
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        raise RuleError('The phone clock difference is invalid. Connect once and try again.', 'clock_invalid')
    if not math.isfinite(seconds) or abs(seconds) > timedelta(days=max_days).total_seconds():
        raise RuleError('The phone clock difference is invalid. Connect once and try again.', 'clock_invalid')
    return seconds


def made_time(now, made_at, clock_offset_s, max_days, zone=None):
    """When a late save was made, on the server's clock; None when the phone sent no `made_at` (made now).

    Accepted from `max_days` days ago (that moment included) to `CLOCK_TOLERANCE` after now."""
    if not sent(made_at):
        return None
    seconds = offset(clock_offset_s, max_days)
    made = parse(made_at, zone) + timedelta(seconds=seconds)
    if made > now + CLOCK_TOLERANCE:
        raise RuleError('The time the save was made is in the future. Check the phone clock and try again.',
                        'time_future')
    if made < now - timedelta(days=max_days):
        raise RuleError(f'Saves made on the phone more than {max_days} day{"s" if max_days != 1 else ""} ago are no '
                        'longer accepted. Do it again now.', TOO_OLD)
    return made


def capture_time(made, gps_time, clock_offset_s=None, freshness=None):
    """(made, gps_time) on the server's clock for a late save that carries a location (an own correction): the
    location must have been fetched within `freshness` (the setting in force at `made`, a callable of it) of the
    moment the save was made, not of its arrival. The GPS time gets the same clock correction."""
    if callable(freshness):
        freshness = freshness(made)
    freshness = freshness or GPS_FRESHNESS
    if not isinstance(gps_time, datetime):
        raise RuleError('Capture a fresh GPS location.', 'location_needed')
    seconds = 0.0 if clock_offset_s in (None, '') or isinstance(clock_offset_s, bool) else float(clock_offset_s)
    gps_time = gps_time + timedelta(seconds=seconds)
    if abs(made - gps_time) > freshness:
        minutes = int(freshness.total_seconds() // 60)
        raise RuleError(f'The location is older than {minutes} minute{"s" if minutes != 1 else ""}. Fetch it again.',
                        'location_old')
    return made, gps_time


# ---------- on a site ----------

def max_days():
    """The admin setting `late_save_max_days` in force (its default before the settings exist)."""
    from erpnext_drive_integrations.custom_hr import app_settings
    return int(app_settings.value(SETTING))


def _zone():
    import frappe
    read = getattr(frappe.utils, 'get_system_timezone', None)
    try:
        return read() if read else None
    except Exception:  # noqa: BLE001 - no zone: a time with a zone is read as written
        return None


def when(method, request_id, made_at=None, clock_offset_s=None):
    """The corrected time of a late save sent to `method`, or None: no `made_at` (made now), or a resend whose first
    answer is kept (it gets that answer, whatever its age now). Raises RuleError when refused."""
    if not sent(made_at):
        return None
    from erpnext_drive_integrations.custom_hr import request_log
    if request_log.is_repeat(method, request_id):
        return None
    import frappe
    return made_time(frappe.utils.now_datetime(), made_at, clock_offset_s, max_days(), _zone())


def stamp(method, request_id, made_at=None, clock_offset_s=None):
    """`when` for a call that refuses with a code beside the sentence (request_log.refuse), as the attendance calls."""
    from erpnext_drive_integrations.custom_hr import request_log
    try:
        return when(method, request_id, made_at, clock_offset_s)
    except RuleError as error:
        request_log.refuse(str(error), error.code)
