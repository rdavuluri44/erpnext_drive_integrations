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


def at_own_path(request, method):
    """The request's path is exactly the call's own `/api/method/<dotted path>`. Frappe also runs a method named in
    the query's or the form's `cmd` under any other path (`POST /api/method/frappe.ping` with `cmd=<dotted path>`), and
    the gateway decides by the path (it never sees a form), so a call that must not be reached that way asks this."""
    path = getattr(request, 'path', None)
    return isinstance(path, str) and path == f'/api/method/{method}'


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


def validate_location(latitude, longitude, accuracy, site_lat, site_lon, radius, maximum_accuracy,
                      boundary=None, margin_m=0.0, zones=None):
    """Inside the site's fence and accurate enough. P177: when the site has a walked boundary (three or more
    points), the fence is that polygon plus margin_m; otherwise the point and radius as before. Callers that pass no
    boundary keep today's rule unchanged (site_boundary_service.fence_args gives both values for a site).
    P215: with `zones` (the site's approved zones, its walked boundary among them), inside any zone is inside."""
    lat, lon, acc = coordinates(latitude, longitude, accuracy)
    if acc > maximum_accuracy:
        raise RuleError('GPS is not accurate enough. Move outdoors and fetch the location again.', 'location_inaccurate')
    if zones:
        from erpnext_drive_integrations.custom_hr.site_boundary import inside_any
        if not inside_any(zones, lat, lon, margin_m):
            raise RuleError('You are outside this site’s permitted attendance area.', 'outside_fence')
    elif boundary and len(boundary) >= 3:
        from erpnext_drive_integrations.custom_hr.site_boundary import contains
        if not contains(boundary, lat, lon, margin_m)[0]:
            raise RuleError('You are outside this site’s permitted attendance area.', 'outside_fence')
    elif radius > 0 and distance_metres(lat, lon, float(site_lat), float(site_lon)) > radius:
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
    if not approver:  # `approver`: HR or the admin (owner, 1 December 2026), whose move is reserved
        if actor != current_supervisor:
            raise RuleError('Only the responsible supervisor, HR or the admin can transfer this worker.', 'not_allowed')
        if base_locked or shift_locked:
            raise RuleError('HR or the admin reserved this assignment. Ask HR to reassign it.', 'not_allowed')


PM_ALSO_MARKS = ('A project manager approves and does not mark attendance or do HR’s work: the same person cannot be '
                 'the project manager and a supervisor, engineer or HR Exec of a site.')


def project_managers_who_mark(members):
    """The users a site lists, enabled, both as project manager (Approver) and as supervisor, engineer or HR Exec
    (Supervisor, Verifier, HR Exec; P159), sorted (owner, 1 December 2026: a project manager approves and never does
    transactional work such as marking). `members` are rows with `user`, `team_role` and `enabled`."""
    roles = {}
    for m in members:
        get = m.get if hasattr(m, 'get') else (lambda k, _m=m: getattr(_m, k, None))
        if get('enabled') and get('user'):
            roles.setdefault(get('user'), set()).add(get('team_role'))
    return sorted(u for u, r in roles.items() if 'Approver' in r and r & {'Supervisor', 'Verifier', 'HR Exec'})


def _enabled_rows(rows):
    found = set()
    for m in rows or ():
        get = m.get if hasattr(m, 'get') else (lambda k, _m=m: getattr(_m, k, None))
        if get('enabled') and get('user'):
            found.add((get('user'), get('team_role'), get('department') or None))
    return found


SELF_ADDED = 'Nobody adds themselves to a site’s member list: another admin does (owner, 1 December 2026).'


def members_added_by_self(before, after, actor):
    """The rows this person adds (or switches on) for themselves in a save of a site's members (P159, 9): refused,
    whatever their role. A row they already had may stay."""
    if not actor or actor == 'Administrator':
        return []
    return sorted(r for r in _enabled_rows(after) - _enabled_rows(before) if r[0] == actor)


def project_managers_changed(before, after):
    """(removed, added) project managers of a site in one save (P159, 9: every change alerts the HR Head)."""
    def pms(rows):
        return {r[0] for r in _enabled_rows(rows) if r[1] == 'Approver'}
    old, new = pms(before), pms(after)
    return sorted(old - new), sorted(new - old)


def departments_removed(before, after):
    """{(user, department)} that the site's supervisor and engineer rows named before a save and no longer name (an
    enabled row deleted, switched off or given another department). Rows have `user`, `team_role`, `enabled`,
    `department` (review of P159, M4)."""
    def named(rows):
        found = set()
        for m in rows or ():
            get = m.get if hasattr(m, 'get') else (lambda k, _m=m: getattr(_m, k, None))
            if get('enabled') and get('team_role') in ('Supervisor', 'Verifier') and get('department'):
                found.add((get('user'), get('department')))
        return found
    return named(before) - named(after)


OWN_RECORD = 'You cannot approve your own attendance or your own submission.'
# Owner, 22 December 2026 (#225): the words for recording a day; those above are for the entry's own review.
OWN_MARK = ('You marked or checked this worker on that day, so you cannot record the day yourself. Ask another HR person '
            'to record it.')
REJECTED_FINAL = 'Attendance for this worker and shift was rejected. A rejection is final.'


def validate_reviewer(actor, captured_by, employee_user, eligible):
    if not eligible:
        raise RuleError('You are not an approver for this site.', 'not_approver')
    if actor == captured_by or actor == employee_user:
        raise RuleError(OWN_RECORD, 'own_record')


def shift_date(now, start, end):
    """Night attendance belongs to the shift's starting date."""
    return (now - timedelta(days=1)).date() if end < start and now.time() < end else now.date()


OFFLINE_LIMIT = timedelta(days=1)
# The defaults of two admin settings (P141, app_settings: location_max_age_minutes, auto_check_out_hours); the callers
# pass the value in force at the capture or check-in.
GPS_FRESHNESS = timedelta(minutes=5)
CLOCK_TOLERANCE = timedelta(minutes=2)
AUTO_CHECKOUT = timedelta(hours=12)


def kept_online_time(now, device_time=None, clock_offset_s=0, window_s=None):
    """OUT-2 (10 December 2026): an online own check-in sent again after its first send never arrived keeps the time
    the phone took it (`device_captured_at`, signed with the check-in, plus `clock_offset_s`), but only within the
    window its server cue already proves (`window_s`: the cue was given at most that long before this arrival, and
    the photo was taken after it): never earlier than now minus the window, never later than now. Without a window or
    a time it is now, as before."""
    if not window_s or not isinstance(device_time, datetime):
        return now
    offset = clock_offset_s if isinstance(clock_offset_s, (int, float)) and not isinstance(clock_offset_s, bool) \
        and math.isfinite(clock_offset_s) else 0
    kept = device_time + timedelta(seconds=max(min(offset, OFFLINE_LIMIT.total_seconds()),
                                               -OFFLINE_LIMIT.total_seconds()))
    return min(max(kept, now - timedelta(seconds=int(window_s))), now)


def corrected_time(now, offline=False, device_time=None, clock_offset_s=0, window_s=None):
    """When a capture happened, on the server's clock.

    Online, it happened now and the phone's clock is not used (but see `kept_online_time`: with `window_s`, the time
    it was taken within the cue's window). Offline, the phone sends its own clock reading and
    the difference to the server clock it measured at its last connection (server minus phone, in seconds); the
    corrected time must lie within the last day and not in the future."""
    if not offline:
        return kept_online_time(now, device_time, clock_offset_s, window_s)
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


def capture_time(now, gps_time, offline=False, device_time=None, clock_offset_s=0, freshness=None, window_s=None):
    """(captured_at, gps_time) on the server's clock; the location must have been fetched within `freshness` (five
    minutes unless the setting in force says otherwise, P141) of the capture (the phone's GPS time gets the same clock
    correction as its capture time). `freshness` may be a callable of the capture time."""
    captured_at = corrected_time(now, offline, device_time, clock_offset_s, window_s)
    if callable(freshness):
        freshness = freshness(captured_at)
    freshness = freshness or GPS_FRESHNESS
    if not isinstance(gps_time, datetime):
        raise RuleError('Capture a fresh GPS location.', 'location_needed')
    gps_time = gps_time + (timedelta(seconds=clock_offset_s) if offline else timedelta(0))
    if abs(captured_at - gps_time) > freshness:
        minutes = int(freshness.total_seconds() // 60)
        raise RuleError(f'The location is older than {minutes} minute{"s" if minutes != 1 else ""}. Fetch it again.',
                        'location_old')
    return captured_at, gps_time


def checkout_time(check_in, checked_out, closes_at=None):
    """A check-out lies after the check-in and before the automatic check-out (`closes_at`, fixed at the check-in
    from the setting then in force; 12 hours later when none is recorded)."""
    if checked_out < check_in:
        raise RuleError('Check-out cannot be before check-in.', 'checkout_before_check_in')
    closes_at = closes_at or check_in + AUTO_CHECKOUT
    if checked_out > closes_at:
        hours = round((closes_at - check_in).total_seconds() / 3600)
        raise RuleError(f'This shift was already closed automatically after {hours} hours.', 'closed_automatically')
    return checked_out


def checkin_allowed(blocked, allowed_roles, user_roles, user=None):
    """Frappe HR's own check-in, as the administrator set it in HR Settings: open to everyone when not blocked;
    when blocked, only for the roles they listed (one per line or comma-separated). Background jobs run as
    Administrator and always pass."""
    if not blocked or user == 'Administrator':
        return True
    allowed = {r.strip() for r in str(allowed_roles or '').replace(',', '\n').splitlines() if r.strip()}
    return bool(allowed & set(user_roles or ()))


def may_hr_confirm(user, hr_or_admin, required, state, captured_by, employee_user, checkout_only=False):
    """Who confirms a project manager's own check-in that needs it (owner, 1 December 2026; P159: the approver the
    approval screen names, by default the HR Head; `hr_or_admin` is whether this person is one), never
    the person themselves, and only while it waits (Submitted), or, for a check-out away from the site on a day
    already approved (`checkout_only`, Q5), until HR has decided it."""
    if not hr_or_admin:
        raise RuleError('Only the approver the admin set (the HR Head unless changed) confirms this check-in.',
                        'not_allowed')
    if not required:
        raise RuleError('This check-in does not need HR’s confirmation.', 'not_for_hr')
    if user in (captured_by, employee_user):
        raise RuleError('You cannot confirm your own check-in.', 'not_allowed')
    if state != 'Submitted' and not (checkout_only and state == 'Approved'):
        raise RuleError('This check-in has already been decided.', 'already_decided')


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


def may_use_app(manager, team_sites, check_in_sites, employee, hr=False):
    """May this account use the phone app at all (P134)? It needs a site of its own (as supervisor, engineer or
    approver, or for its own check-in), the attendance manager's or System Manager's role, an HR role (HR Manager,
    HR User; P158: HR and the admin work in the app without an Employee record of their own), or an active employee
    record (own HR). Otherwise `bootstrap` refuses with 403, so the app can say "signed in, but this account may not
    use the app"."""
    if not (manager or hr or team_sites or check_in_sites or employee):
        raise RuleError('This account may not use the app. Ask your admin.', 'no_access')


def refuse_made_up(reported):
    """A location the phone itself marks as made up is never accepted."""
    if reported:
        raise RuleError('This phone reports a made-up location. Switch mock locations off and try again.',
                        'mock_location')


def own_location(no_location, latitude, longitude, accuracy, site_lat, site_lon, radius, maximum_accuracy,
                 boundary=None, margin_m=0.0, zones=None):
    """(latitude, longitude, accuracy, missing) for the person's own check-in or check-out. With a location: inside
    the fence and accurate enough, as always. Where the phone gets no location at all (deep in a tunnel) the app
    says so, and the entry carries no place and the mark `missing`; coordinates sent with it are not kept."""
    if no_location:
        return None, None, None, True
    return (*validate_location(latitude, longitude, accuracy, site_lat, site_lon, radius, maximum_accuracy,
                               boundary, margin_m, zones), False)


OUTSIDE_REVIEW, OUTSIDE_REFUSE = 'review', 'refuse'


ZONE_DISTANCE_KM = (30.0, 1.0, 200.0)  # a site's zone_max_distance_km: default, lowest, highest (P215)


def zone_distance_ok(value):
    """True when a site's `zone_max_distance_km` is a number from 1 to 200."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return False
    return math.isfinite(number) and ZONE_DISTANCE_KM[1] <= number <= ZONE_DISTANCE_KM[2]


def outside_setting(value):
    """A site's `outside_zones` (P215): `review` or `refuse`. Anything else, also no value (a site saved before P215),
    is `refuse`: nothing loosens on migrate; a new site starts at `review` (guards.FieldSiteBase)."""
    return value if value in (OUTSIDE_REVIEW, OUTSIDE_REFUSE) else OUTSIDE_REFUSE


def own_location_zoned(no_location, latitude, longitude, accuracy, site_lat, site_lon, radius, maximum_accuracy,
                       outside=OUTSIDE_REFUSE, **fence):
    """(latitude, longitude, accuracy, missing, outside_zones) for one's own check-in or correction (P215). Inside
    the fence as `own_location`; outside it, the site's admin setting decides: `refuse` (`outside_fence`, as before)
    or `review` (kept with the mark `outside_zones`, for the site's approver; the location must still be a real one,
    accurate enough)."""
    try:
        return (*own_location(no_location, latitude, longitude, accuracy, site_lat, site_lon, radius,
                              maximum_accuracy, **fence), False)
    except RuleError as error:
        if error.code != 'outside_fence' or outside != OUTSIDE_REVIEW:
            raise
    # No fence (radius 0, no zones): only the location's own checks.
    return (*own_location(False, latitude, longitude, accuracy, site_lat, site_lon, 0, maximum_accuracy), True)


def team_location(latitude, longitude, accuracy, site_lat, site_lon, radius, maximum_accuracy, outside=OUTSIDE_REFUSE,
                  **fence):
    """(latitude, longitude, accuracy, outside_zones) for a team mark (a supervisor's capture, the face queue, an
    offline team mark; P215): the same zones and the same per-site outside rule as one's own check-in, always with a
    location."""
    lat, lon, acc, _, away = own_location_zoned(False, latitude, longitude, accuracy, site_lat, site_lon, radius,
                                                maximum_accuracy, outside, **fence)
    return lat, lon, acc, away


def approver_own_location(no_location, latitude, longitude, accuracy, site_lat, site_lon, radius, maximum_accuracy,
                          zones=None, margin_m=0.0, boundary=None):
    """(latitude, longitude, accuracy, missing, outside) for a site approver's (project manager's) own check-in at
    their own site (owner, 1 December 2026: they go out on official work, so the fence does not stop them). Without a
    location, or outside the fence, it is accepted and marked; the location must still be a real one, accurate
    enough. Everyone else's own check-in keeps `own_location`."""
    if no_location:
        return None, None, None, True, False
    lat, lon, acc = coordinates(latitude, longitude, accuracy)
    if acc > maximum_accuracy:
        raise RuleError('GPS is not accurate enough. Move outdoors and fetch the location again.', 'location_inaccurate')
    if zones:  # P215: inside any approved zone of the site is not away from it
        from erpnext_drive_integrations.custom_hr.site_boundary import inside_any
        outside = not inside_any(zones, lat, lon, margin_m)
    else:
        outside = radius > 0 and distance_metres(lat, lon, float(site_lat), float(site_lon)) > radius
    return lat, lon, acc, False, bool(outside)


NO_LOCATION_REFUSED = ('Turn on location to check in. This site takes check-ins and check-outs only with a location.')


def no_location_rule(no_location, poor_gps_site):
    """Whether one's own check-in, check-out or correction may go without a location (owner, 2 December 2026, the
    developer's 1.10 and 1.11 on #225). Only at a site the admin marked **Poor GPS site** (`poor_gps_site`, default
    off); anywhere else it is refused with `location_needed`, for everyone, the project manager at their own site
    included. Returns True when the selfie with the face check is needed because no location is sent (1.11: at a poor
    GPS site a check-in without a location always needs the site's selfie, checked against the person's own
    registered face with the live check, whatever "Face check at own check-in" says); False when a location is sent."""
    if not no_location:
        return False
    if not poor_gps_site:
        raise RuleError(NO_LOCATION_REFUSED, 'location_needed')
    return True


def may_correct(entry_type, captured_by, user, state, reason):
    """A returned own check-in is put right by the person who made it, on the same entry, with a word on what was
    corrected. Anything else is refused. Since 1 December 2026 no approver returns an entry; one returned before
    is still corrected here, so nothing old breaks."""
    if entry_type != 'Self' or captured_by != user:
        raise RuleError('This is not your check-in.', 'not_yours')
    if state == 'Rejected':
        raise RuleError('This check-in was rejected. A rejection is final.', 'rejected_final')
    if state != 'Returned':
        raise RuleError('Only a returned check-in can be corrected.', 'not_returned')
    if not str(reason or '').strip():
        raise RuleError('Say what you corrected.', 'reason_needed')


# The project manager's decision: Approve or Reject, and a rejection is final (owner, 30 November 2026). There is
# no sending back to correct anywhere (owner, 1 December 2026: the Field Site setting `return_for_correction` is
# gone), and a rejection needs no reason; it opens an attendance exception for HR and the admin (P156).
REVIEW_DECISIONS = ('Approve', 'Reject')


def review_decision(decision):
    """The approver's decision as given, or a refusal. `Return`, which older apps may still send, is refused with
    the code it had where a site did not allow it (`return_off`), so those apps show a refusal they already know."""
    if decision == 'Return':
        raise RuleError('Attendance is no longer sent back to correct. Approve or Reject it.', 'return_off')
    if decision not in REVIEW_DECISIONS:
        raise RuleError('Choose Approve or Reject.', 'decision_unknown')
    return decision


# The engineer's check (owner, 1 December 2026): no sending back there either. The engineer confirms (`Verify`, a
# remark optional) or flags it with a remark (`Flag`); either way the entry goes on to the project manager.
VERIFY_DECISIONS = ('Verify', 'Flag')
REMARKS_LIMIT = 2000


def verify_decision(decision, remarks):
    """(decision, remarks) of the engineer's check, or a refusal. `Return`, which older apps may still send, is refused
    with the code `return_off`."""
    remarks = str(remarks or '').strip()
    if decision == 'Return':
        raise RuleError('Attendance is no longer sent back to correct. Verify it, or flag it with a remark for the '
                        'project manager.', 'return_off')
    if decision not in VERIFY_DECISIONS:
        raise RuleError('Choose Verify or Flag.', 'decision_unknown')
    if len(remarks) > REMARKS_LIMIT:
        raise RuleError('Keep remarks under 2,000 characters.', 'remarks_too_long')
    if decision == 'Flag' and not remarks:
        raise RuleError('Say what the project manager should look at.', 'reason_needed')
    return decision, remarks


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
