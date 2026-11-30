"""Framework-independent rules shared by the service and its regression tests."""
import math
from datetime import datetime, timedelta


class RuleError(ValueError):
    """A rule refused something. `code` is a short name an app can tell apart without reading the sentence (P122)."""

    def __init__(self, message, code='refused'):
        super().__init__(message)
        self.code = code


def flag(value):
    """A yes sent by an app: true, 1 or their text forms. Anything else, also a missing value, is a no."""
    return value is True or value == 1 or str(value).strip().lower() in ('1', 'true', 'yes')


def coordinates(latitude, longitude, accuracy):
    try:
        lat, lon, acc = float(latitude), float(longitude), float(accuracy)
    except (TypeError, ValueError):
        raise RuleError('Capture a fresh device location before continuing.', 'location_needed')
    if not all(math.isfinite(x) for x in (lat, lon, acc)) or not -90 <= lat <= 90 or not -180 <= lon <= 180 or acc <= 0:
        raise RuleError('The device location is invalid.', 'location_invalid')
    return lat, lon, acc


def distance_metres(lat1, lon1, lat2, lon2):
    a, b = math.radians(lat1), math.radians(lat2)
    da, db = b - a, math.radians(lon2 - lon1)
    h = math.sin(da / 2) ** 2 + math.cos(a) * math.cos(b) * math.sin(db / 2) ** 2
    return 6371000 * 2 * math.asin(min(1, math.sqrt(h)))


def validate_location(latitude, longitude, accuracy, site_lat, site_lon, radius, maximum_accuracy):
    lat, lon, acc = coordinates(latitude, longitude, accuracy)
    if acc > maximum_accuracy:
        raise RuleError('GPS is not accurate enough. Move outdoors and fetch the location again.', 'location_inaccurate')
    if radius > 0 and distance_metres(lat, lon, float(site_lat), float(site_lon)) > radius:
        raise RuleError('You are outside this site’s permitted attendance area.', 'outside_fence')
    return lat, lon, acc


def validate_work_mode(required, status, mode, asset, allowed_assets):
    if status not in ('Present', 'Absent'):
        raise RuleError('Choose Present or Absent.')
    if status == 'Absent' or not required:
        if mode != 'Not applicable' or asset:
            raise RuleError('Machine allocation is not applicable to this record.')
    elif mode == 'Operating':
        if not asset or asset not in allowed_assets:
            raise RuleError('Select a machine permitted at this site.')
    elif mode == 'Standby':
        if asset:
            raise RuleError('A standby worker cannot have an operating machine.')
    else:
        raise RuleError('Choose Operating with a machine, or Standby.')


def validate_transfer(actor, current_supervisor, destination, approver, base_locked=False, shift_locked=False):
    if not destination or destination == current_supervisor:
        raise RuleError('Choose a different responsible supervisor.')
    if not approver:
        if actor != current_supervisor:
            raise RuleError('Only the responsible supervisor or site approver can transfer this worker.')
        if base_locked or shift_locked:
            raise RuleError('This assignment was made by an approver. Ask the approver to reassign it.')


def validate_reviewer(actor, captured_by, employee_user, eligible):
    if not eligible:
        raise RuleError('You are not an approver for this site.')
    if actor == captured_by or actor == employee_user:
        raise RuleError('You cannot approve your own attendance or your own submission.')


def shift_date(now, start, end):
    """Night attendance belongs to the shift's starting date."""
    return (now - timedelta(days=1)).date() if end < start and now.time() < end else now.date()


OFFLINE_LIMIT = timedelta(days=1)
GPS_FRESHNESS = timedelta(minutes=5)
CLOCK_TOLERANCE = timedelta(minutes=2)
AUTO_CHECKOUT = timedelta(hours=12)


def corrected_time(now, offline=False, device_time=None, clock_offset_s=0):
    """When a capture happened, on the server's clock.

    Online, it happened now and the phone's clock is not used. Offline, the phone sends its own clock reading and
    the difference to the server clock it measured at its last connection (server minus phone, in seconds); the
    corrected time must lie within the last day and not in the future."""
    if not offline:
        return now
    if isinstance(clock_offset_s, bool) or not isinstance(clock_offset_s, (int, float)) or \
            not math.isfinite(clock_offset_s) or abs(clock_offset_s) > OFFLINE_LIMIT.total_seconds():
        raise RuleError('The phone clock difference is invalid. Connect once and try again.', 'clock_invalid')
    if not isinstance(device_time, datetime):
        raise RuleError('An offline capture needs the time it was taken.', 'time_needed')
    captured_at = device_time + timedelta(seconds=clock_offset_s)
    if captured_at > now + CLOCK_TOLERANCE:
        raise RuleError('The capture time is in the future. Check the phone clock and try again.', 'time_future')
    if captured_at < now - OFFLINE_LIMIT:
        raise RuleError('Offline captures older than one day are no longer accepted.', 'offline_too_old')
    return captured_at


def capture_time(now, gps_time, offline=False, device_time=None, clock_offset_s=0):
    """(captured_at, gps_time) on the server's clock; the location must have been fetched within five minutes of
    the capture (the phone's GPS time gets the same clock correction as its capture time)."""
    captured_at = corrected_time(now, offline, device_time, clock_offset_s)
    if not isinstance(gps_time, datetime):
        raise RuleError('Capture a fresh GPS location.', 'location_needed')
    gps_time = gps_time + (timedelta(seconds=clock_offset_s) if offline else timedelta(0))
    if abs(captured_at - gps_time) > GPS_FRESHNESS:
        raise RuleError('The location is older than five minutes. Fetch it again.', 'location_old')
    return captured_at, gps_time


def checkout_time(check_in, checked_out):
    """A check-out lies after the check-in and before the automatic check-out 12 hours later."""
    if checked_out < check_in:
        raise RuleError('Check-out cannot be before check-in.', 'checkout_before_check_in')
    if checked_out > check_in + AUTO_CHECKOUT:
        raise RuleError('This shift was already closed automatically after 12 hours.', 'closed_automatically')
    return checked_out


def checkin_allowed(blocked, allowed_roles, user_roles, user=None):
    """Frappe HR's own check-in, as the administrator set it in HR Settings: open to everyone when not blocked;
    when blocked, only for the roles they listed (one per line or comma-separated). Background jobs run as
    Administrator and always pass."""
    if not blocked or user == 'Administrator':
        return True
    allowed = {r.strip() for r in str(allowed_roles or '').replace(',', '\n').splitlines() if r.strip()}
    return bool(allowed & set(user_roles or ()))


def skips_approval(offline, site_needs_approval, clash, own_site_approver=False, location_missing=False):
    """HR attendance at once, without a second person: online only, never over HR attendance made elsewhere, and only
    at a site that needs no approval or for the site's own approver (project manager) checking in themselves
    (owner, 25 November 2026). Offline entries and clashes always go to another approver or HR, and so does a
    check-in without a location (owner, 29 November 2026): nobody approves that one for themselves."""
    return not offline and not clash and not location_missing and (not site_needs_approval or own_site_approver)


# The person's own check-in (P122; owner, 29 November 2026).
SHIFT_LEAD = timedelta(hours=2)


def _runs(at, start, end):
    return start <= at < end if start < end else (at >= start or at < end)


def choose_shift(now, shifts, lead=SHIFT_LEAD):
    """The shift a check-in at `now` belongs to; the server chooses, the person does not. `shifts` are the site's
    shifts as (name, start, end).

    The shift that is running; but from two hours before another shift starts, that one: a person who arrives
    early checks in for the shift they came for. Between two shifts, the one that starts next."""
    shifts = list(shifts)
    if not shifts:
        raise RuleError('This site has no shifts. Ask the attendance manager.', 'no_shift')
    coming = []
    for name, start, end in shifts:
        begins = datetime.combine(now.date(), start)
        if begins <= now:
            begins += timedelta(days=1)
        coming.append((begins, name))
    soonest, next_name = min(coming)
    if soonest - now <= lead:
        return next_name
    for name, start, end in shifts:
        if _runs(now.time(), start, end):
            return name
    return next_name


def own_photo_needed(photo_optional, has_photo):
    """A selfie is part of the person's own check-in unless the site's settings say otherwise."""
    if not photo_optional and not has_photo:
        raise RuleError('Take a selfie to check in.', 'photo_needed')


def team_photo_needed(photo_required, status, has_photo):
    """A worker marked present by a supervisor or engineer is photographed unless the site's setting
    `team_photo_required` is off (P134; on by default). An absent worker is never photographed."""
    if photo_required and status == 'Present' and not has_photo:
        raise RuleError('Capture the worker’s photograph.', 'photo_needed')


def may_use_app(manager, team_sites, check_in_sites, employee):
    """May this account use the phone app at all (P134)? It needs a site of its own (as supervisor, engineer or
    approver, or for its own check-in), the attendance manager's role, or an active employee record (own HR).
    Otherwise `bootstrap` refuses with 403, so the app can say "signed in, but this account may not use the app"."""
    if not (manager or team_sites or check_in_sites or employee):
        raise RuleError('This account may not use the app. Ask your admin.', 'no_access')


def refuse_made_up(reported):
    """A location the phone itself marks as made up is never accepted."""
    if reported:
        raise RuleError('This phone reports a made-up location. Switch mock locations off and try again.',
                        'mock_location')


def own_location(no_location, latitude, longitude, accuracy, site_lat, site_lon, radius, maximum_accuracy):
    """(latitude, longitude, accuracy, missing) for the person's own check-in or check-out. With a location: inside
    the fence and accurate enough, as always. Where the phone gets no location at all (deep in a tunnel) the app
    says so, and the entry carries no place and the mark `missing`; coordinates sent with it are not kept."""
    if no_location:
        return None, None, None, True
    return (*validate_location(latitude, longitude, accuracy, site_lat, site_lon, radius, maximum_accuracy), False)


def may_correct(entry_type, captured_by, user, state, reason):
    """A returned own check-in is put right by the person who made it, on the same entry, with a word on what was
    corrected. Anything else is refused."""
    if entry_type != 'Self' or captured_by != user:
        raise RuleError('This is not your check-in.', 'not_yours')
    if state == 'Rejected':
        raise RuleError('This check-in was rejected. A rejection is final.', 'rejected_final')
    if state != 'Returned':
        raise RuleError('Only a returned check-in can be corrected.', 'not_returned')
    if not str(reason or '').strip():
        raise RuleError('Say what you corrected.', 'reason_needed')


# The project manager's decision (owner, 30 November 2026, on the developer's request): a rejection is final and
# carries a reason; sending back to correct (Return) is a site setting, off by default.
REVIEW_DECISIONS = ('Approve', 'Reject', 'Return')


def review_decision(decision, return_allowed):
    """The approver's decision as given, or a refusal: Approve or Reject always; Return only where the site allows it."""
    if decision not in REVIEW_DECISIONS:
        raise RuleError('Choose Approve or Reject.', 'decision_unknown')
    if decision == 'Return' and not return_allowed:
        raise RuleError('This site does not send attendance back to correct. Approve or Reject it.', 'return_off')
    return decision


def verification_needed(site_setting, engineer_capture, assigned_engineer):
    """Whether a sent entry stops for the engineer's check (Pending Verification) first. Only where the site switches
    the check on (owner, 30 November 2026: off by default) and an engineer is assigned. An engineer's own capture is
    marked verified by that capture, as before, at every site."""
    if engineer_capture:
        return True
    return bool(site_setting and assigned_engineer)


FACE_CHOICES = ('matched', 'picked', 'by_hand')


def face_choice(chosen_by, score):
    """How the worker of a team capture was chosen (`matched` by the server, `picked` from the workers face_identify
    offered, or `by_hand`) and the face score, as (chosen_by, score); (None, None) from an app that sends neither."""
    if chosen_by in (None, ''):
        if score not in (None, ''):
            raise RuleError('Say how the worker was chosen when sending a face score.', 'face_choice_invalid')
        return None, None
    if chosen_by not in FACE_CHOICES:
        raise RuleError('How the worker was chosen must be matched, picked or by_hand.', 'face_choice_invalid')
    if score in (None, ''):
        return chosen_by, None
    if isinstance(score, bool):
        raise RuleError('The face score is invalid.', 'face_score_invalid')
    try:
        value = float(score)
    except (TypeError, ValueError):
        raise RuleError('The face score is invalid.', 'face_score_invalid')
    if not math.isfinite(value) or not -1.0 <= value <= 1.0:
        raise RuleError('The face score is invalid.', 'face_score_invalid')
    return chosen_by, round(value, 4)
