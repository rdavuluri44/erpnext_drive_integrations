"""The rules of attendance exceptions (P156; owner, 1 December 2026), without Frappe.

A rejected attendance is a lapse somewhere: the supervisor, the process or a technical fault. When the project
manager rejects an entry, the server opens one **Field Attendance Exception** for it, and HR and the admin find the
cause and record what was done, so it does not repeat. The project manager makes no exception themself.
Since P159 (owner, 1 December 2026) the project manager reviews a rejection's exception (attendance is theirs alone),
and whoever the approval screen names reviews a supervisor review; HR records a corrected day's attendance.

Two kinds (owner, 1 December 2026): a **Rejection** (one per rejected entry) and a **Supervisor review** (a
supervisor who marked many workers by hand in a rolling seven days; no entry, at most one per supervisor in seven
days). Both are reviewed and closed the same way. A rejection's review may link the HR Attendance that HR recorded
when it found the worker did work (`attendance_record`, with a short `correction_reason`).

A third kind (owner, 2 December 2026, the developer's 1.12 on #225): a **No-location review**, a person whose own
check-ins or check-outs without a location reached `no_location_review_count` days in a rolling seven days; no entry, at most one per
person in seven days, reviewed by whom the approval screen names (`no_location_review_approver`).

This module holds what can be decided without a site: the admin settings with their defaults and ranges (one
place; checked when **Field Attendance Exception Settings** is saved), who may review an exception, what a review
may change, when a reminder is due, and the alert texts, which carry no person's name.
"""
import math
import unicodedata
from datetime import timedelta

from erpnext_drive_integrations.custom_hr.domain import RuleError
# The worker's notice of a cancelled day, for the phone app (as HR_CLOSED_REASON).
from erpnext_drive_integrations.notifications.rules import DAY_CANCELLED as DAY_CANCELLED_REASON  # noqa: F401

DOCTYPE = 'Field Attendance Exception'
SETTINGS_DOCTYPE = 'Field Attendance Exception Settings'

CAUSES = ('Supervisor', 'Process', 'Technical', 'Other')
# P316 (owner, 20 December 2026, #225): a cause that needs no follow-up closes without an action taken; the others
# (a way of working to change, a phone or app to fix, a reason not yet known) stay open until it is written.
NO_FOLLOW_UP = ('Supervisor',)
FOLLOW_UP = tuple(c for c in CAUSES if c not in NO_FOLLOW_UP)
# P316 (owner, 20 December 2026, #225 7886191915): what was done, tapped instead of typed, by cause. The words are
# stored in `action_choice` with who tapped it and when (`action_choice_by`, `action_choice_at`), so a report tells a
# choice from a typed note; free text stays, and `Other` has none.
ACTION_CHOICES = {
    'Technical': ('Phone camera cleaned or fixed', 'GPS / location switched on', 'App updated', 'Phone replaced'),
    'Process': ('Site rule changed', 'Supervisor told'),
}
# Written only by `review` with a choice; the Desk form never changes them.
CHOICE_FIELDS = ('action_choice', 'action_choice_by', 'action_choice_at')
OPEN, UNDER_REVIEW, CLOSED = 'Open', 'Under review', 'Closed'
STATES = (OPEN, UNDER_REVIEW, CLOSED)
NOT_CLOSED = (OPEN, UNDER_REVIEW)
ACTION_LIMIT = 2000
CORRECTION_LIMIT = 500
REJECTION, SUPERVISOR_REVIEW = 'Rejection', 'Supervisor review'
# Owner, 2 December 2026 (the developer's 1.12 on #225): a person who checked in themselves without a location many
# times in a rolling seven days. Reviewed by whom the approval screen names, as a supervisor review is.
NO_LOCATION_REVIEW = 'No-location review'
# P24 (owner, 22 December 2026, #225): HR cancelled an approved day (attendance_exception.cancel_day). It opens closed,
# with HR's cause and reason: nobody reviews it, and nobody is reminded of it.
DAY_CANCELLED = 'Approved day cancelled'
KINDS = (REJECTION, SUPERVISOR_REVIEW, NO_LOCATION_REVIEW, DAY_CANCELLED)
# What HR says is right instead of the approved day.
NOT_THERE, HALF_DAY = 'not_there', 'half_day'
# The kinds the approval screen names a reviewer for (approval_rules.ITEMS), by kind.
SCREEN_ITEM = {SUPERVISOR_REVIEW: 'supervisor_review', NO_LOCATION_REVIEW: 'no_location_review'}
SUPERVISOR_WINDOW = timedelta(days=7)  # a supervisor review is opened at most once per supervisor in this time
NO_LOCATION_WINDOW = timedelta(days=7)  # rolling 7 days; a no-location review at most once per person in this time

# What opened the exception; a review never changes it (in the Desk form or through the app).
FIXED = ('kind', 'entry', 'face_capture', 'site', 'project', 'employee', 'employee_name', 'attendance_date', 'captured_by',
         'rejected_by', 'rejected_at', 'rejection_remarks', 'opened_at', 'supervisor', 'window_from', 'window_to',
         'hand_marks', 'team_marks', 'hand_mark_percent', 'no_location_check_ins')

# ---------- the admin settings: defaults and ranges, in one place ----------
# Who reviews is no setting any more (P159; owner, 1 December 2026): a rejection's exception is the project manager's
# (attendance is theirs alone), a supervisor review is whoever the approval screen names (Field Approval Settings).
# How many days an exception may stay open (Open or Under review) before HR and the admin are reminded, and again
# every so many days while it stays open. Three days: long enough to look into a lapse, short enough that it is not
# forgotten within the week.
REMINDER_DAYS_DEFAULT, REMINDER_DAYS_LOW, REMINDER_DAYS_HIGH = 3, 1, 14
# How many of a person's days (own entries) with a check-in or check-out without a location in a rolling 7 days open
# a no-location review (owner, 2 December 2026, 1.12; check-outs count too, a day once). Three: one or two days a week
# without a fix pass quietly (a phone that lost its fix, a tunnel shift); a third in the same week is a pattern. At most 7 (one a day): above that the
# review could never open for a person on one shift a day.
NO_LOCATION_DEFAULT, NO_LOCATION_LOW, NO_LOCATION_HIGH = 3, 1, 7

SETTINGS = (
    {'key': 'reminder_days', 'label': 'Days an exception may stay open before a reminder',
     'default': REMINDER_DAYS_DEFAULT, 'range': f'{REMINDER_DAYS_LOW} to {REMINDER_DAYS_HIGH}'},
    {'key': 'no_location_review_count', 'label': 'Days with an own check-in or check-out without a location in 7 days that open a review',
     'default': NO_LOCATION_DEFAULT, 'range': f'{NO_LOCATION_LOW} to {NO_LOCATION_HIGH}'},
)


def _whole(value, default, low, high, what, code):
    """A whole number from `low` to `high`; empty means `default`; anything else is refused with `code`."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return default
    if isinstance(value, bool):
        raise RuleError(f'{what} must be a whole number.', code)
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        raise RuleError(f'{what} must be a whole number.', code)
    if not math.isfinite(number) or number != int(number):
        raise RuleError(f'{what} must be a whole number.', code)
    if not low <= number <= high:
        raise RuleError(f'{what} must lie between {low} and {high}.', code)
    return int(number)


def no_location_review_count(value):
    """Whole days, from 1 to 7; empty means the default (3)."""
    return _whole(value, NO_LOCATION_DEFAULT, NO_LOCATION_LOW, NO_LOCATION_HIGH,
                  'The days without a location that open a review', 'no_location_review_count_range')


def reminder_days(value):
    """Whole days, from 1 to 14; empty means the default."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return REMINDER_DAYS_DEFAULT
    if isinstance(value, bool):
        raise RuleError('The days before a reminder must be a whole number.', 'reminder_days_range')
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        raise RuleError('The days before a reminder must be a whole number.', 'reminder_days_range')
    if not math.isfinite(number) or number != int(number):
        raise RuleError('The days before a reminder must be a whole number.', 'reminder_days_range')
    if not REMINDER_DAYS_LOW <= number <= REMINDER_DAYS_HIGH:
        raise RuleError(f'The days before a reminder must lie between {REMINDER_DAYS_LOW} and '
                        f'{REMINDER_DAYS_HIGH}.', 'reminder_days_range')
    return int(number)


def settings(stored=None, existing_roles=None):
    """The setting as it applies: the stored value checked, an empty one meaning its default. `existing_roles` is
    kept for the callers."""
    stored = stored or {}
    return {'reminder_days': reminder_days(stored.get('reminder_days')),
            'no_location_review_count': no_location_review_count(stored.get('no_location_review_count'))}


# ---------- who reviews, and what a review changes ----------

def may_review(user, kind, project_manager, named_for_review, *excluded):
    """Who reviews an exception (P159; owner, 1 December 2026): a **Rejection** is reviewed by the project manager of
    the site, the one who rejected included (in matters of attendance the project manager is the only authority); a
    **Supervisor review** and a **No-location review** (owner, 2 December 2026) by whom the approval screen names
    (`named_for_review`: the project manager, the HR Head or either). Never one of the people it is about: the person
    who marked it or checked in, the worker whose attendance it is, the supervisor under review (`excluded`)."""
    if not user or user == 'Guest':
        return False
    if user in set(excluded) - {None, ''}:
        return False
    if kind in SCREEN_ITEM:
        return bool(named_for_review)
    return bool(project_manager)


def _count(value, label):
    if isinstance(value, bool):
        raise RuleError(f'{label} must be a whole number.', 'supervisor_review_invalid')
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        raise RuleError(f'{label} must be a whole number.', 'supervisor_review_invalid')
    if not math.isfinite(number) or number != int(number) or number < 0:
        raise RuleError(f'{label} must be a whole number, not below 0.', 'supervisor_review_invalid')
    return int(number)


def supervisor_review(supervisor, site, hand_marks, team_marks, percent, window_from, window_to):
    """The checked values of a supervisor review: who and where, the counts, the percent (0 to 100) and the window
    (from before to)."""
    if not supervisor or not site:
        raise RuleError('A supervisor review names the supervisor and the site.', 'supervisor_review_invalid')
    hand, team = _count(hand_marks, 'The hand marks'), _count(team_marks, 'The team marks')
    if hand > team:
        raise RuleError('The hand marks cannot be more than the team marks.', 'supervisor_review_invalid')
    try:
        share = float(percent)
    except (TypeError, ValueError, OverflowError):
        share = float('nan')
    if isinstance(percent, bool) or not math.isfinite(share) or not 0 <= share <= 100:
        raise RuleError('The percent lies between 0 and 100.', 'supervisor_review_invalid')
    if window_from is None or window_to is None or window_from > window_to:
        raise RuleError('The window runs from a time before its end.', 'supervisor_review_invalid')
    return {'supervisor': supervisor, 'site': site, 'hand_marks': hand, 'team_marks': team,
            'hand_mark_percent': round(share, 1), 'window_from': window_from, 'window_to': window_to}


def no_location_review_due(count, limit):
    """Whether a person's days with a check-in or check-out without a location in the rolling 7 days (`count`, this
    one included) open a no-location review: from `limit` on (the setting `no_location_review_count`)."""
    return int(count or 0) >= int(limit)


def no_location_review(person, employee, site, count, window_from, window_to):
    """The checked values of a no-location review: who (their user and Employee) and where, the count and the window
    (from before to)."""
    if not person or not employee or not site:
        raise RuleError('A no-location review names the person, the employee and the site.', 'no_location_review_invalid')
    number = _count(count, 'The days without a location')
    if number < 1:
        raise RuleError('A no-location review counts at least one day.', 'no_location_review_invalid')
    if window_from is None or window_to is None or window_from > window_to:
        raise RuleError('The window runs from a time before its end.', 'no_location_review_invalid')
    return {'captured_by': person, 'employee': employee, 'site': site, 'no_location_check_ins': number,
            'window_from': window_from, 'window_to': window_to}


def correction(kind, attendance_record, reason, found, employee, attendance_date):
    """(attendance_record, correction_reason) of a review, or a refusal (owner, 1 December 2026: a rejected day is
    not counted; when HR finds the worker did work, HR records the attendance in its own Attendance screen with the
    reason, and the exception links to it; nothing is created here).

    `found` is the linked Attendance as {employee, attendance_date, docstatus}, or None when there is none. It must
    be for the rejected entry's employee and date, and submitted: a draft counts for nothing in HR, and nobody may
    submit it once the exception is closed (guards.validate_attendance). A link needs a reason (at most 500
    characters). Only a rejection has an attendance to correct. Asked at every review, so an exception that a draft
    was linked to earlier is not closed until HR submits it or the link is replaced or removed."""
    record = str(attendance_record or '').strip() or None
    reason = str(reason or '').strip()
    if len(reason) > CORRECTION_LIMIT:
        raise RuleError('Keep the correction reason under 500 characters.', 'correction_reason_too_long')
    if not record:
        return None, reason
    if kind != REJECTION:
        raise RuleError('Only a rejected attendance has an attendance record to link.', 'correction_not_for_kind')
    if not reason:
        raise RuleError('Say why the attendance was recorded after the rejection.', 'correction_reason_needed')
    if not found:
        raise RuleError('There is no such attendance record.', 'attendance_not_found')
    if int(found.get('docstatus') or 0) == 2:
        raise RuleError('This attendance record is cancelled.', 'attendance_cancelled')
    if found.get('employee') != employee or str(found.get('attendance_date')) != str(attendance_date):
        raise RuleError('The attendance record must be for the same employee and date as the rejected entry.',
                        'attendance_mismatch')
    if int(found.get('docstatus') or 0) != 1:
        raise RuleError('Only a submitted attendance record can be linked.', 'attendance_not_submitted')
    return record, reason


def visible(text):
    """Whether `text` has a character a person can see (#460 review), the same rule as the app's `Exceptions.blank`: a
    letter, number, punctuation or symbol (Unicode L, N, P, S). Spaces, zero-width and other format, control or
    private-use characters, and combining marks alone are no note."""
    return any(unicodedata.category(ch)[0] in 'LNPS' for ch in str(text or ''))


def review_change(current_state, state, cause, action_taken):
    """(state, cause, action_taken) after a review, or a refusal.

    A closed exception is final. `state` is where the reviewer moves it: `Under review` or `Closed`; none keeps it
    where it is, except that the first review of an open one puts it under review. Closing needs a cause, and the
    action taken unless the cause needs no follow-up (P316). Nobody moves an exception back to `Open`."""
    if current_state == CLOSED:
        raise RuleError('This exception is closed. A closed exception is final.', 'exception_closed')
    if state in (None, ''):
        state = UNDER_REVIEW if current_state in (OPEN, None, '') else current_state
    if state not in (UNDER_REVIEW, CLOSED):
        raise RuleError('Move the exception to Under review or Closed.', 'state_unknown')
    cause = str(cause or '').strip() or None
    if cause is not None and cause not in CAUSES:
        raise RuleError('The cause is Supervisor, Process, Technical or Other.', 'cause_unknown')
    action_taken = str(action_taken or '').strip()
    if not visible(action_taken):
        action_taken = ''
    if len(action_taken) > ACTION_LIMIT:
        raise RuleError('Keep the action taken under 2,000 characters.', 'action_too_long')
    if state == CLOSED:
        if not cause:
            raise RuleError('Say what caused the rejection before closing the exception.', 'cause_needed')
        if not action_taken and cause not in NO_FOLLOW_UP:
            raise RuleError('Say what was done before closing the exception.', 'action_needed')
    return state, cause, action_taken


def action_choice(cause, choice):
    """A tapped choice of what was done (P316): none, or one of `ACTION_CHOICES` for the cause it is sent with."""
    choice = str(choice or '').strip() or None
    if choice is not None and choice not in ACTION_CHOICES.get(cause, ()):
        raise RuleError('That choice of what was done is not one for this cause.', 'action_choice_unknown')
    return choice


def reject_cause(decision, cause):
    """The cause sent with an approver's decision (P316): none, or one of the causes, and only with Reject."""
    cause = str(cause or '').strip() or None
    if cause is None:
        return None
    if decision != 'Reject':
        raise RuleError('A reason goes only with Reject. Nothing was decided.', 'cause_not_for_approve')
    if cause not in CAUSES:
        raise RuleError('The cause is Supervisor, Process, Technical or Other.', 'cause_unknown')
    return cause


def answered_at_reject(cause):
    """The state of a rejection's exception answered with `cause` at the rejection itself (P316): closed when the
    cause needs no follow-up, else under review until someone writes what was done."""
    return CLOSED if cause in NO_FOLLOW_UP else UNDER_REVIEW


def day_cancel(what, cause, reason):
    """(what, cause, reason) of an approved day HR cancels (P24), or a refusal. The app offers only the two answers and
    the four causes, so their refusals meet a call made by hand; the reason is typed."""
    if what not in (NOT_THERE, HALF_DAY):
        raise RuleError(UNREADABLE, 'what_unknown')
    cause = str(cause or '').strip()
    if cause not in CAUSES:
        raise RuleError('The cause is Supervisor, Process, Technical or Other.', 'cause_unknown')
    reason = str(reason or '').strip()
    if not visible(reason):
        raise RuleError(CANCEL_REASON, 'reason_needed')
    if len(reason) > CORRECTION_LIMIT:
        raise RuleError('Keep the correction reason under 500 characters.', 'reason_too_long')
    return what, cause, reason


def day_recordable(state, cause, closed_at_reject=False, paid=False):
    """Whether HR may still record a rejection's worked day: never once payroll for that day is done (`paid`: a submitted
    salary slip covers it, hr_writes.payroll_done; #460 review); while it is open; and, once closed, only when it was
    closed at the rejection itself as the supervisor's mistake (`closed_at_reject`, set by the server at that close,
    never by a later review; P316; owner, 21 December 2026)."""
    return not paid and (state != CLOSED or bool(closed_at_reject and cause in NO_FOLLOW_UP))


def fixed_unchanged(before, after):
    """A review in the Desk form changes only the review: what the rejection wrote stays as it was."""
    for field in FIXED + CHOICE_FIELDS + ('closed_at_reject',):
        if (before.get(field) or None) != (after.get(field) or None):
            raise RuleError('What the rejection recorded cannot be changed; only the review.', 'fixed_field')


def reminder_due(now, opened_at, last_reminder, days):
    """An exception still open `days` after it was opened, or `days` after its last reminder, is reminded of."""
    since = last_reminder or opened_at
    return since is not None and now - since >= timedelta(days=days)


def days_open(now, opened_at):
    return max(0, (now - opened_at).days) if opened_at else 0


# ---------- texts: no worker, supervisor or project manager is named ----------
OPENED_TITLE = 'A rejected attendance opened an exception: please review'
ALERT_TITLE = 'Rejected attendance: an exception to review'


SUPERVISOR_TITLE = 'Many workers marked by hand: a supervisor review to do'
SUPERVISOR_ALERT_TITLE = 'Supervisor review: an exception to review'
NO_LOCATION_TITLE = 'Many check-ins or check-outs without a location: a review to do'
NO_LOCATION_ALERT_TITLE = 'No-location review: an exception to review'
# P325 (owner and MD, 21 December 2026): HR's notice when a rejection closes its exception at once as the supervisor's
# mistake; the sentence carries the next step and names nobody. The reason is the one word the phone app knows it by.
HR_CLOSED_TEXT = ("A rejected day was closed as the supervisor's mistake. If the worker worked that day, record it "
                  'before payroll.')
HR_CLOSED_REASON = 'supervisor_mistake'
# Owner, 22 December 2026: the HR Heads' notice of an open one when no HR Exec of the site may record the day.
HR_HEADS_TEXT = ('A day was rejected, and no HR Exec of the site may record it. If the worker worked that day, record it '
                 'before payroll.')


# P24: the texts of an approved day HR cancels, word for word as the owner agreed them (22 December 2026, #225). The
# notices name nobody and carry no reason.
CANCEL_HR_ONLY = 'Only the HR Exec of this site or the HR Head can cancel an approved day.'
CANCEL_OWN = 'This is your own day, so you cannot cancel it. Ask another HR person to cancel it.'
CANCEL_REASON = 'Write why the day is cancelled.'
CANCEL_CHANGED = 'This day changed after you opened it. Open it again.'
WORKER_TOLD = {NOT_THERE: 'HR cancelled one of your attendance days. Open it to see which. If this is wrong, tell HR.',
               HALF_DAY: 'HR changed one of your attendance days to a Half Day. Open it to see which. If this is wrong, '
                         'tell HR.'}
MARKER_TOLD = 'HR corrected an approved attendance day. You have nothing to do.'
UNREADABLE = 'The request cannot be read. Update the app.'  # as hr_writes.parsed: no screen sends such a call


def opened_title(kind):
    return {SUPERVISOR_REVIEW: SUPERVISOR_TITLE, NO_LOCATION_REVIEW: NO_LOCATION_TITLE}.get(kind, OPENED_TITLE)


def alert_title(kind):
    return {SUPERVISOR_REVIEW: SUPERVISOR_ALERT_TITLE, NO_LOCATION_REVIEW: NO_LOCATION_ALERT_TITLE}.get(kind, ALERT_TITLE)


def reminder_title(days):
    return f'An attendance exception has been open for {days} days: please review'


def supervisor_detail(values, name, days=None):
    """The admin inbox's text of a supervisor review: the counts and the window; never the supervisor's name."""
    waited = f' It has been open for {days} days.' if days else ''
    return (f'A supervisor marked {values.get("hand_marks")} of {values.get("team_marks")} team marks by hand '
            f'({values.get("hand_mark_percent")} %) between {values.get("window_from")} and '
            f'{values.get("window_to")}, and exception {name} was opened.{waited} the reviewer finds the cause '
            'and record the action taken, then close it.')


def no_location_detail(values, name, days=None):
    """The admin inbox's text of a no-location review: the count and the window; never the person's name."""
    waited = f' It has been open for {days} days.' if days else ''
    return (f'A person checked in or out without a location on {values.get("no_location_check_ins")} days between '
            f'{values.get("window_from")} and {values.get("window_to")}, and exception {name} was opened.{waited} The '
            'reviewer finds the cause and records the action taken, then closes it.')


def alert_detail(attendance_date, name, days=None):
    """The admin inbox's text: the day, the exception and what is asked; never a person."""
    waited = f' It has been open for {days} days.' if days else ''
    return (f'An attendance entry of {attendance_date} was rejected by the project manager, and exception {name} '
            f'was opened.{waited} the reviewer finds the cause (supervisor, process, technical or other) and '
            'record the action taken, then close it.')
