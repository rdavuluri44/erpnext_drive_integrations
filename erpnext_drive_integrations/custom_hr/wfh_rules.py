"""Work from home (P174, part of P172; owner, 2 December 2026): the rules, without Frappe.

Work from home is asked for **together with the leave application**, for days within the leave, and decided with it
by the person's leave approver on record, who approves both or the leave only. On an approved work-from-home day the
person's own check-in is taken away from the site: the selfie is needed and checked against their registered face,
the location is recorded but not fenced, and the entry is marked `work_from_home`. **Supervisors never have it**;
a supervisor's work on a day of approved leave (they have no work from home) is flagged and the project manager is
told. `work_from_home.py` applies these on a site.

No admin settings: the decision of 2 December 2026 names none, and every rule here is the owner's business rule
(who may have it, who decides it, what the check-in needs).
"""
import re
from datetime import date, datetime

from erpnext_drive_integrations.custom_hr.domain import RuleError

# The work-from-home state on the leave application (custom field `custom_wfh_status`), written by the server only.
REQUESTED, APPROVED, REFUSED, CANCELLED = 'Requested', 'Approved', 'Refused', 'Cancelled'
STATES = ('', REQUESTED, APPROVED, REFUSED, CANCELLED)

NOT_FOR_SUPERVISORS = ('Supervisors cannot work from home: their work needs them on the project. Apply for the '
                       'leave only.')
DATES_INVALID = 'The work-from-home days must lie within the leave, the first on or before the last.'
APPROVER_NOT_ON_RECORD = ('Work from home is decided by your leave approver on record (your employee record, or '
                          'your department\'s leave approvers). Choose that approver.')
OWN_REQUEST = 'Nobody decides their own work from home: choose another leave approver.'
APPROVER_ONLY = ('Only the person\'s leave approver on record approves work from home. Tick "Approve the leave only" '
                 'or let that approver decide.')
LOCATION_NEEDED = 'Turn on location to check in from home: the place is recorded on a work-from-home day.'
SELFIE_NEEDED = 'Take a selfie to check in from home.'


def as_date(value):
    """A date from a date, a datetime or ISO text; None when empty. Anything else is refused."""
    if value in (None, ''):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', text):
        raise RuleError(DATES_INVALID, 'wfh_dates_invalid')
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise RuleError(DATES_INVALID, 'wfh_dates_invalid')


def wfh_dates(leave_from, leave_to, wfh_from, wfh_to):
    """(first, last) work-from-home day: the whole leave when none are given, else the days given, which must lie
    within the leave."""
    start, end = as_date(leave_from), as_date(leave_to)
    if not start or not end or start > end:
        raise RuleError(DATES_INVALID, 'wfh_dates_invalid')
    first, last = as_date(wfh_from) or start, as_date(wfh_to) or end
    if not start <= first <= last <= end:
        raise RuleError(DATES_INVALID, 'wfh_dates_invalid')
    return first, last


def not_for_supervisors(is_supervisor):
    if is_supervisor:
        raise RuleError(NOT_FOR_SUPERVISORS, 'wfh_not_for_supervisors')


def approver_on_record(chosen, on_record, chosen_is_person):
    """The approver the application names must be the person's leave approver on record, and never the person
    (under any account of theirs)."""
    if chosen_is_person:
        raise RuleError(OWN_REQUEST, 'wfh_own_request')
    if not chosen or chosen not in set(on_record or ()):
        raise RuleError(APPROVER_NOT_ON_RECORD, 'wfh_approver_not_on_record')


def decide(leave_status, leave_only, actor, on_record, actor_is_person):
    """The work-from-home state when the leave application is submitted. Approved only with the leave approved, not
    "leave only", and by an approver on record who is not the person; refused otherwise. An approval of the leave by
    anyone else (HR) with work from home still asked is refused, so nobody approves work from home around the
    approver."""
    if leave_status != 'Approved' or leave_only:
        return REFUSED
    if actor_is_person:
        raise RuleError(OWN_REQUEST, 'wfh_own_request')
    if not actor or actor not in set(on_record or ()):
        raise RuleError(APPROVER_ONLY, 'wfh_approver_only')
    return APPROVED


def covers(day, first, last):
    """Whether the day lies within first..last (each may be a date or ISO text)."""
    try:
        day, first, last = as_date(day), as_date(first), as_date(last)
    except RuleError:
        return False
    return bool(day and first and last and first <= day <= last)


def check_in_location(no_location, latitude, longitude, accuracy, maximum_accuracy, site_lat, site_lon, radius):
    """(latitude, longitude, accuracy, outside) for a work-from-home check-in: a real location is needed and recorded,
    accurate enough, and never refused by the fence; `outside` says whether it was outside the site's fence."""
    from erpnext_drive_integrations.custom_hr import domain
    if no_location:
        raise RuleError(LOCATION_NEEDED, 'location_needed')
    lat, lon, acc = domain.coordinates(latitude, longitude, accuracy)
    if acc > maximum_accuracy:
        raise RuleError('GPS is not accurate enough. Move to a window or outdoors and fetch the location again.',
                        'location_inaccurate')
    outside = radius > 0 and domain.distance_metres(lat, lon, float(site_lat), float(site_lon)) > radius
    return lat, lon, acc, bool(outside)


def selfie_needed(has_photo):
    if not has_photo:
        raise RuleError(SELFIE_NEEDED, 'photo_needed')


def leave_day_flag(is_supervisor, on_leave, half_day_on_that_day, wfh_approved):
    """Whether a supervisor's work on this day is flagged: they are on approved leave that day (not only for half of
    it) and have no approved work from home (which supervisors never get)."""
    return bool(is_supervisor and on_leave and not half_day_on_that_day and not wfh_approved)
