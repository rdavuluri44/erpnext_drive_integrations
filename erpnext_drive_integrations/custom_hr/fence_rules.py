"""P288: site fence entry and exit times as evidence for a missed check-in (owner, 17 December 2026, "fence crossing
is better. go!"; agreed on #225). The rules here need no Frappe; fence_times.py applies them on a site.

The owner's words: "this is not tracking. ignore where he goes and what he does. only record in and out of the fence..
only to support his missed attendance claims". So the server keeps, per event, only: the person, the site, entered or
left, the time and the accuracy the phone reported. Never a position, a route or anything outside the fence; the
phone sends no position at all.
"""
import math
import re
from datetime import date, datetime, timedelta

from erpnext_drive_integrations.custom_hr.domain import RuleError

KINDS = {'entered': 'Entered', 'left': 'Left'}
ACCURACY_MAX = 10000.0  # metres: a reported accuracy above it is no accuracy (kept empty, the event still counts)
REASON_MIN, REASON_MAX = 5, 1000
SITE_MAX = 140


def kind_of(value):
    """`entered` or `left` as the record's word; anything else `fence_invalid`."""
    if not isinstance(value, str) or value.strip() not in KINDS:
        raise RuleError('This entry or exit cannot be read. Update the app.', 'fence_invalid')
    return KINDS[value.strip()]


def site_of(value):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > SITE_MAX:
        raise RuleError('This entry or exit cannot be read. Update the app.', 'fence_invalid')
    return value.strip()


def accuracy_of(value):
    """The accuracy in metres the phone reported, or None (none sent, or not a usable number). Never refused: the
    approver sees "accuracy not known" instead."""
    if value is None or isinstance(value, bool) or (isinstance(value, str) and not value.strip()):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number) or number < 0 or number > ACCURACY_MAX:
        return None
    return round(number, 1)


AGREEMENT_FROM = 6  # the face and attendance agreement's first version with the entry and exit line (P288)


VERSION_FORMAT = re.compile(r'^\d{4}-\d{2}-(\d{1,3})$')  # YYYY-MM-N, N = the version number


def agreement_number(version):
    """The number of an agreement version ('2026-12-6' is 6), or None when it is not YYYY-MM-N."""
    found = VERSION_FORMAT.match(str(version or '').strip())
    return int(found.group(1)) if found else None


def agreement_covers(version):
    """Whether the person accepted an agreement with the entry and exit line (version 6 or later)."""
    number = agreement_number(version)
    return number is not None and number >= AGREEMENT_FROM


def mock_of(value):
    """Whether the phone said the crossing came from a made-up location (`mock`); anything unreadable counts as made up."""
    if value is None or value in (0, '0', 'false', False, ''):
        return False
    return True


def in_shift_window(at, shifts, margin_minutes):
    """Whether `at` (the server's clock) lies within one of the site's shifts, widened by `margin_minutes` before its
    start and after its end. `shifts` are (start, end) times; a night shift ends after midnight. The shift may have
    started the day before (a night shift) or start the next day (an early arrival before midnight)."""
    margin = timedelta(minutes=max(0, int(margin_minutes)))
    for start, end in shifts:
        for day in (at.date() - timedelta(days=1), at.date(), at.date() + timedelta(days=1)):
            begins = datetime.combine(day, start)
            ends = datetime.combine(day if end > start else day + timedelta(days=1), end)
            if begins - margin <= at <= ends + margin:
                return True
    return False


def reason_of(value):
    if value is None:
        raise RuleError('Write why you missed the check-in (at least 5 letters).', 'reason_needed')
    if not isinstance(value, str):
        raise RuleError('The reason cannot be read. Update the app.', 'fence_invalid')
    text = ' '.join(value.split())
    if len(text) < REASON_MIN:
        raise RuleError('Write why you missed the check-in (at least 5 letters).', 'reason_needed')
    if len(text) > REASON_MAX:
        raise RuleError('The reason is too long (at most 1,000 letters).', 'reason_too_long')
    return text


def claim_day(value, today, keep_days):
    """The day of a missed check-in: written YYYY-MM-DD, not after `today`, and not older than the days fence times
    are kept (`keep_days`): an older day has no evidence left to attach."""
    try:
        day = date.fromisoformat(value.strip()) if isinstance(value, str) else None
    except ValueError:
        day = None
    if day is None:
        raise RuleError('Choose the day you missed the check-in.', 'day_invalid')
    if day > today:
        raise RuleError('A day in the future cannot be claimed.', 'day_invalid')
    if day < today - timedelta(days=keep_days):
        raise RuleError(f'Only the last {keep_days} days can be claimed here. Ask HR for an older day.', 'day_too_old')
    return day


def expired_before(now, keep_days):
    """Events at or before this moment are deleted by the daily job."""
    return now - timedelta(days=keep_days)
