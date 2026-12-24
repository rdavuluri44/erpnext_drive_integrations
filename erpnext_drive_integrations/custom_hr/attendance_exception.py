"""Attendance exceptions on a site (P156; owner, 1 December 2026). The rules are in exception_rules.py.

Two kinds open an exception:

- **Rejection:** `open_for` is called by `service.review_entry` when the project manager rejects an entry, in the
  same transaction; one exception per entry (a repeated Reject answers the one already there). A rejected face
  capture (`face_queue.reject`; owner, 1 December 2026) opens one the same way (`open_for_capture`): a capture is no
  entry, so the exception names the capture (`face_capture`) and the worker the server suggested, if any.
- **Supervisor review:** `open_supervisor_review` is called when a supervisor marked many workers by hand in a
  rolling seven days; at most one per supervisor in seven days. It has no entry.
- **No-location review** (owner, 2 December 2026, the developer's 1.12 on #225): `no_location_check` is called after
  a person's own check-in, correction or check-out without a location; when the days (own entries) with a check-in or
  a check-out without a location in a rolling seven days reach `no_location_review_count`, one opens for whom the
  approval screen names, the same way as a supervisor review; at most one per person in seven days. It has no
  entry.

P325: an exception closed at the rejection as the supervisor's mistake tells HR (`tell_hr_closed`): HR may still
record that worked day until payroll.

HR and the admin are told in their bell (Notification Log), the exception waits in their Inbox (the notification
service, P108, when it is on) and the admin's alert inbox carries it (P72). The texts name no person. `remind`
(daily) reminds them of an exception still open after the days the admin set. `listing`, `read` and `review` are
the phone app's calls (custom_hr/api.py); the Desk form keeps the same rules through the doctype's controller
(`desk_review`). A rejection's review may link the HR Attendance that HR recorded itself (`attendance_record`, with
a `correction_reason`). P243 (R17, R18): `capture_photo` streams a rejected face capture's photo to whoever may
review its open exception; `record_day` lets HR record (or link) that day's Attendance from the key phone, as the
signed-in person under Frappe HR's own rules, only while the owner-only setting `exception_record_day_on_phone` is
yes (no by default). Nothing else here creates attendance.
"""
import re

import frappe
from frappe.utils import get_datetime, now_datetime

from erpnext_drive_integrations.custom_hr import domain, exception_rules as rules, service
from erpnext_drive_integrations.custom_hr.access import require_user

DOCTYPE = rules.DOCTYPE
LINK = '/app/field-attendance-exception/'
# How the exception waits in the Inbox: a decision of the kind "something to check" (`verify`), about attendance.
INBOX_REASON = 'verify'
FIELDS = ['name', 'kind', 'entry', 'face_capture', 'site', 'project', 'employee', 'employee_name', 'attendance_date', 'captured_by',
          'rejected_by', 'rejected_at', 'rejection_remarks', 'supervisor', 'window_from', 'window_to', 'hand_marks',
          'team_marks', 'hand_mark_percent', 'no_location_check_ins', 'opened_at', 'state', 'cause', 'action_taken', 'attendance_record',
          'correction_reason', 'reviewed_by', 'reviewed_at', 'revision', 'action_choice', 'action_choice_by', 'action_choice_at']
# What HR sees of the rejected entry itself, to find the cause (`read`).
ENTRY_FIELDS = ['state', 'attendance_status', 'shift', 'entry_type', 'work_mode', 'asset', 'captured_at',
                'check_in_time', 'remarks', 'review_remarks', 'latitude', 'longitude', 'accuracy_m',
                'location_missing', 'captured_offline', 'face_chosen_by', 'face_score',
                'face_registration_unconfirmed', 'verified_by', 'verification_method', 'verification_flagged',
                'verification_remarks', 'photo']
# What HR sees of a rejected face capture (`read`).
CAPTURE_FIELDS = ['state', 'shift', 'captured_at', 'captured_offline', 'decision', 'note', 'suggested_employee',
                  'remarks', 'source', 'phone_how', 'server_score', 'reason', 'photo']


# ---------- settings and people ----------

def _stored():
    try:
        return frappe.db.get_singles_dict(rules.SETTINGS_DOCTYPE, cast=False) or {}
    except Exception:  # before the migrate that creates the settings: the defaults
        return {}


def settings():
    """The two settings in force. A stored value that is somehow out of range (written around the form) gives way
    to the default rather than leaving exceptions without reviewers."""
    try:
        return rules.settings(_stored())
    except domain.RuleError:
        return rules.settings({})


def _sites_of(user):
    """The sites whose exceptions this person sees: the admin and the HR Head every one (None), otherwise where they
    are the project manager or the HR Exec (P159)."""
    from erpnext_drive_integrations.custom_hr import teams
    from erpnext_drive_integrations.custom_hr.access import is_hr_head, is_manager, member_site_ids
    if is_manager(user) or is_hr_head(user):
        return None
    return set(member_site_ids(user, 'Approver')) | set(teams.hr_exec_sites(user))


def is_reviewer(user):
    """Who sees attendance exceptions at all (P159): the admin, the HR Head, a project manager or an HR Exec."""
    if not user or user == 'Guest':
        return False
    sites = _sites_of(user)
    return sites is None or bool(sites)


def may_see(doc, user):
    sites = _sites_of(user) if user and user != 'Guest' else set()
    return sites is None or doc.get('site') in sites


def reviewers():
    """Kept for the callers: the HR Heads (whom a supervisor review may name)."""
    from erpnext_drive_integrations.custom_hr import teams
    return teams.hr_heads()


def concerned(doc):
    """The people an exception is about, who never review it: the person who marked it, the worker (their user) and
    the supervisor under review. Since P159 the project manager who rejected reviews their rejection's exception."""
    employee_user = frappe.db.get_value('Employee', doc.get('employee'), 'user_id') if doc.get('employee') else None
    return (doc.get('captured_by'), employee_user, doc.get('supervisor'))


def may_review(doc, user):
    from erpnext_drive_integrations.custom_hr import teams
    kind = doc.get('kind') or rules.REJECTION
    site = doc.get('site')
    item = rules.SCREEN_ITEM.get(kind)
    named = bool(item) and (teams.may_approve(item, site, user)
                            or (user in screen_fallback(doc) and user in screen_reviewers(doc)))
    return rules.may_review(user, kind, teams.is_project_manager(site, user), named, *concerned(doc))


def screen_fallback(doc):
    """The HR Heads, when the approval screen's choice for this kind leaves nobody but the people it is about (for
    example a no-location review of the site's only project manager with the item set to "Project manager"): the
    review then goes to the HR Head rather than to nobody (review of 2 December 2026)."""
    from erpnext_drive_integrations.custom_hr import teams
    return set(teams.hr_heads())


def screen_reviewers(doc):
    """Who reviews a kind the approval screen names (supervisor review, no-location review): whom it names, never
    the people it is about; when that leaves nobody, the HR Heads (screen_fallback), never the people it is about."""
    from erpnext_drive_integrations.custom_hr import teams
    about = set(concerned(doc)) | {'Administrator', 'Guest', None, ''}
    item = rules.SCREEN_ITEM.get(doc.get('kind') or rules.REJECTION)
    people = set(teams.approvers_for(item, doc.get('site'))) - about if item else set()
    return sorted(people or (screen_fallback(doc) - about))


def may_see_entry(entry, user):
    """Someone who sees an exception may open its rejected entry (`entry`, `entry_photo`) to find the cause."""
    if not is_reviewer(user):
        return False
    row = frappe.db.get_value(DOCTYPE, {'entry': entry}, ['name', 'site'], as_dict=True)
    return bool(row) and may_see(row, user)


def allows_hr_attendance(employee, attendance_date, user, paid=None, exception=None):
    """Whether this person may record HR attendance by hand for a field worker on this day (guards.validate_attendance;
    P159): HR, that is the HR Exec of the exception's site or the HR Head, while a rejection exception for that
    employee and date is open (Open or Under review) or closed at the rejection as the supervisor's mistake (P316),
    and only while payroll for that day is not done; never a project manager (they approve, they do not record), the person
    who marked it or the worker. The project manager's review then links it.

    P325 (owner, 22 December 2026, #225): any matching exception of that worker and day counts (the Desk guard), so
    one site's open problem never keeps another site's HR Exec from recording a day closed at their own site;
    `exception` (record_day, the notice) asks about that one exception only. Never a person who captured or verified
    any of that worker's entries of that day, at any site, whichever exception they use (`own_record`)."""
    return hr_attendance_refusal(employee, attendance_date, user, paid, exception) is None


def hr_attendance_refusal(employee, attendance_date, user, paid=None, exception=None):
    """Why this person may not record that day (`allows_hr_attendance`): None when they may; `own_record` when only
    their own capture or check of the worker that day stands against it; else `not_allowed`. The one place the app's
    record_day, the Desk guard and the notice to HR all ask."""
    from erpnext_drive_integrations.custom_hr import teams
    from erpnext_drive_integrations.custom_hr.access import is_hr_head, project_manager_anywhere
    if not user or user == 'Guest' or project_manager_anywhere(user):
        return 'not_allowed'
    where = {'kind': rules.REJECTION, 'employee': employee, 'attendance_date': attendance_date}
    # P316: or one closed at the rejection as the supervisor's mistake, before payroll (`_day_recordable`).
    rows = (frappe.get_all(DOCTYPE, filters={**where, 'state': ['in', list(rules.NOT_CLOSED)]}, fields=['name'])
            + frappe.get_all(DOCTYPE, filters={**where, 'state': rules.CLOSED, 'closed_at_reject': 1,
                                               'cause': ['in', list(rules.NO_FOLLOW_UP)]}, fields=['name']))
    names = [row['name'] for row in rows if exception in (None, row['name'])]
    if not names:
        return 'not_allowed'
    if paid is None:
        paid = _paid(employee, attendance_date)
    for name in names:
        doc = frappe.get_doc(DOCTYPE, name)
        if (_day_recordable(doc, paid) and user not in set(concerned(doc)) - {None, ''}
                and (is_hr_head(user) or teams.is_hr_exec(doc.get('site'), user))):
            return 'own_record' if _own_mark(employee, attendance_date, user) else None
    return 'not_allowed'


def _own_mark(employee, attendance_date, user):
    """Whether this person captured or verified any of the worker's entries of that day, at any site, in any state."""
    return any(user in (row.get('captured_by'), row.get('verified_by')) for row in frappe.get_all(
        'Field Attendance Entry', filters={'employee': employee, 'attendance_date': attendance_date},
        fields=['captured_by', 'verified_by']))


def refuse_own_mark():
    """The refusal of `own_record`, in the words and with the code of the entry's own review."""
    service.stop(domain.OWN_RECORD, 'own_record', frappe.PermissionError)


def _paid(employee, day):
    from erpnext_drive_integrations.custom_hr import hr_writes
    return hr_writes.payroll_done(employee, day)


def _day_recordable(doc, paid=None):
    """P316: `exception_rules.day_recordable` for this exception, payroll looked up in every state (#460 review);
    `paid=False` leaves payroll out (record_day asks it after the permission)."""
    if paid is None:
        paid = _paid(doc.get('employee'), doc.get('attendance_date'))
    return rules.day_recordable(doc.get('state'), doc.get('cause'), doc.get('closed_at_reject'), paid)


def people_to_tell(doc):
    """Who reviews it (P159): for a rejection the site's project managers, and its HR Execs, who record a corrected
    day; for a supervisor review and a no-location review whom the approval screen names. Never the people it is
    about."""
    from erpnext_drive_integrations.custom_hr import teams
    site = doc.get('site')
    if rules.SCREEN_ITEM.get(doc.get('kind') or rules.REJECTION):
        people = set(screen_reviewers(doc))
    else:
        people = set(teams.site_project_managers(site))
        people |= set(frappe.get_all('Field Site Member', filters={'parent': site, 'parenttype': 'Field Site',
                                                                   'team_role': 'HR Exec', 'enabled': 1},
                                     pluck='user')) if site else set()
    about = set(concerned(doc))
    return sorted(p for p in people if p not in about and p not in ('Administrator', 'Guest'))


def _feature(name):
    return (frappe.conf.get('cloud_features') or {}).get(name, True) is not False


# ---------- opening one, telling, closing ----------

def exception_of(entry):
    return frappe.db.get_value(DOCTYPE, {'entry': entry}, 'name')


def state_of(name):
    """The exception's state, for the rejection's answer (`exception_state`); None without one."""
    return frappe.db.get_value(DOCTYPE, name, 'state') if name else None


def _insert(values):
    doc = frappe.get_doc({'doctype': DOCTYPE, 'state': rules.OPEN, 'revision': 1, **values})
    doc.flags.field_service = True
    doc.insert(ignore_permissions=True)
    if doc.state != rules.CLOSED:  # P316: one closed at once waits for nobody
        tell_opened(doc)
    elif doc.get('closed_at_reject'):  # P325: but HR may still record the worked day
        tell_hr_closed(doc)
    return doc.name


def open_for(entry, user, cause=None):
    """The rejected entry's exception, opened now in the rejection's transaction, or the one it already has (left
    as it is). P316: a `cause` given with the rejection is its answer by the one who rejected: closed at once when it
    needs no follow-up, else under review until someone writes what was done."""
    existing = exception_of(entry.name)
    if existing:
        return existing
    at = entry.get('reviewed_at') or now_datetime()
    state = rules.answered_at_reject(cause)
    answer = dict(cause=cause, state=state, reviewed_by=user, reviewed_at=at,
                  closed_at_reject=int(state == rules.CLOSED)) if cause else {}
    return _insert(dict(
        kind=rules.REJECTION, entry=entry.name, site=entry.site, project=entry.get('project'),
        employee=entry.employee, employee_name=entry.get('employee_name'), attendance_date=entry.attendance_date,
        captured_by=entry.captured_by, rejected_by=user, rejected_at=at, opened_at=at,
        rejection_remarks=entry.get('review_remarks') or '', **answer))


def open_for_capture(capture, user):
    """The rejected face capture's exception (owner, 1 December 2026), opened in the rejection's transaction, or the
    one it already has. `employee` is the worker the server suggested (none when it suggested nobody)."""
    existing = frappe.db.get_value(DOCTYPE, {'face_capture': capture.name}, 'name')
    if existing:
        return existing
    at = capture.get('resolved_at') or now_datetime()
    employee = capture.get('suggested_employee')
    return _insert(dict(
        kind=rules.REJECTION, face_capture=capture.name, site=capture.site,
        project=frappe.db.get_value('Field Site', capture.site, 'project'), employee=employee,
        employee_name=frappe.db.get_value('Employee', employee, 'employee_name') if employee else None,
        attendance_date=capture.attendance_date, captured_by=capture.captured_by, rejected_by=user, rejected_at=at,
        opened_at=at, rejection_remarks=capture.get('remarks') or ''))


def open_supervisor_review(supervisor, site, hand_marks, team_marks, percent, window_from, window_to):
    """A supervisor who marked many workers by hand in a rolling seven days (P155's review calls this): one
    exception for HR and the admin, at most one per supervisor in seven days. Returns its name (the one already
    opened in the last seven days, if any). Refuses values that cannot be right (RuleError,
    `supervisor_review_invalid`)."""
    values = rules.supervisor_review(supervisor, site, hand_marks, team_marks, percent,
                                     get_datetime(window_from) if window_from else None,
                                     get_datetime(window_to) if window_to else None)
    # Two reviews of the same supervisor at the same moment wait for each other here.
    frappe.db.sql('SELECT name FROM `tabUser` WHERE name=%s FOR UPDATE', (supervisor,))
    now = now_datetime()
    existing = frappe.db.get_value(DOCTYPE, {'kind': rules.SUPERVISOR_REVIEW, 'supervisor': supervisor,
                                             'opened_at': ['>=', now - rules.SUPERVISOR_WINDOW]}, 'name')
    if existing:
        return existing
    project = frappe.db.get_value('Field Site', site, 'project')
    return _insert(dict(values, kind=rules.SUPERVISOR_REVIEW, project=project, opened_at=now))


NO_LOCATION_CHECKOUT = '%, no location%'  # how service.self_checkout writes a check-out without a location


def no_location_check(entry, user, checkout=False):
    """After one's own check-in (or, `checkout`, check-out) without a location (owner, 2 December 2026, 1.12; the
    check-out counts too, owner's answer of the same day): count this person's own entries (days) in a rolling seven
    days whose check-in or check-out was without a location, this one included, each day once (a day without a
    location at both ends is one day, so the setting keeps its meaning: days a week); at `no_location_review_count` a
    no-location review opens for whom the approval screen names (`no_location_review_approver`), at most one per
    person in seven days. Returns the exception's name, or None while under the setting. Locking reads under the
    employee's lock, so two at the same moment see each other."""
    counted = (NO_LOCATION_CHECKOUT.strip('%') in str(entry.get('checkout_method') or '') if checkout
               else bool(entry.get('location_missing')))
    if entry.get('entry_type') != 'Self' or not counted:
        return None
    # Two check-ins or check-outs of one person at the same moment count each other here.
    frappe.db.sql('SELECT name FROM `tabEmployee` WHERE name=%s FOR UPDATE', (entry.employee,))
    now = now_datetime()
    window_from = now - rules.NO_LOCATION_WINDOW
    days = frappe.db.sql(
        """SELECT name FROM `tabField Attendance Entry` WHERE employee=%(employee)s AND entry_type='Self'
        AND ((location_missing=1 AND check_in_time>=%(since)s) OR (checkout_method LIKE %(out)s AND check_out_time>=%(since)s))
        FOR UPDATE""", {'employee': entry.employee, 'since': window_from, 'out': NO_LOCATION_CHECKOUT})
    count = len({row[0] for row in days} | {entry.name})
    if not rules.no_location_review_due(count, settings()['no_location_review_count']):
        return None
    existing = frappe.db.sql(f"""SELECT name FROM `tab{DOCTYPE}` WHERE kind=%s AND employee=%s AND opened_at>=%s
        ORDER BY opened_at DESC LIMIT 1 FOR UPDATE""", (rules.NO_LOCATION_REVIEW, entry.employee,
                                                     now - rules.NO_LOCATION_WINDOW))
    if existing:
        return existing[0][0]
    values = rules.no_location_review(user, entry.employee, entry.site, count, window_from, now)
    return _insert(dict(values, kind=rules.NO_LOCATION_REVIEW, employee_name=entry.get('employee_name'),
                        project=entry.get('project') or frappe.db.get_value('Field Site', entry.site, 'project'),
                        opened_at=now))


def _link(doc):
    return frappe._dict(doctype=DOCTYPE, name=doc.name)


def tell_opened(doc):
    people = people_to_tell(doc)
    for person in people:
        service.notify(person, rules.opened_title(doc.get('kind')), _link(doc))
    if _feature('notifications'):
        from erpnext_drive_integrations.notifications import rules as notice_rules
        from erpnext_drive_integrations.notifications import service as notices
        notices.notify(people, notice_rules.DECIDE, DOCTYPE, doc.name, reason=INBOX_REASON, site=doc.get('site'))
    alert(doc)


def hr_to_tell(doc):
    """P325: whom a day closed at the rejection as the supervisor's mistake is told: the HR Heads and this site's HR
    Execs who may record that worked day, checked against this exception itself and through `allows_hr_attendance`
    for this exception (as `record_day` checks it), so only people who can record it are told; payroll is asked once
    in `tell_hr_closed`. Never a project manager, the person who rejected it, the person who marked it or the
    worker."""
    from erpnext_drive_integrations.custom_hr import teams
    from erpnext_drive_integrations.custom_hr.access import HR_EXEC, is_hr_head, project_manager_anywhere
    site = doc.get('site')
    if not _day_recordable(doc, paid=False):
        return []
    execs = frappe.get_all('Field Site Member', filters={'parent': site, 'parenttype': 'Field Site',
                                                         'team_role': HR_EXEC, 'enabled': 1},
                           pluck='user') if site else []
    about = set(concerned(doc)) | {doc.get('rejected_by'), None, '', 'Administrator', 'Guest'}
    return sorted(p for p in (set(teams.hr_heads()) | set(execs)) - about
                  if not project_manager_anywhere(p) and (is_hr_head(p) or teams.is_hr_exec(site, p))
                  # P325: this exception only, so another site's open one that day never hides it (owner, 22 Dec).
                  and allows_hr_attendance(doc.get('employee'), doc.get('attendance_date'), p, paid=False,
                                           exception=doc.name))


def tell_hr_closed(doc):
    """P325 (owner and MD, 21 December 2026): an exception closed at the rejection as the supervisor's mistake tells
    HR, who may still record the worked day: their bell and Inbox ("For my information", silent, in the 4-hour mail
    when unread), once. Nothing when payroll for that day is done. A failure here never fails the rejection: what it
    wrote is rolled back and logged."""
    frappe.db.savepoint('hr_closed_notice')
    try:
        if _paid(doc.get('employee'), doc.get('attendance_date')):
            return
        people = hr_to_tell(doc)
        for person in people:
            service.notify(person, rules.HR_CLOSED_TEXT, _link(doc))
        if _feature('notifications'):
            from erpnext_drive_integrations.notifications import rules as notice_rules
            from erpnext_drive_integrations.notifications import service as notices
            notices.notify(people, notice_rules.INFORM, DOCTYPE, doc.name, reason=rules.HR_CLOSED_REASON,
                           state=rules.CLOSED, site=doc.get('site'), text=rules.HR_CLOSED_TEXT)
    except Exception:
        frappe.db.rollback(save_point='hr_closed_notice')
        frappe.log_error(title="HR not told of a day closed as the supervisor's mistake")


def _alert_key(name):
    return 'attendance-exception:' + re.sub(r'[^a-z0-9]', '', str(name).lower())[:50]


def _detail(doc, days=None):
    if doc.get('kind') == rules.SUPERVISOR_REVIEW:
        return rules.supervisor_detail(doc, doc.name, days)
    if doc.get('kind') == rules.NO_LOCATION_REVIEW:
        return rules.no_location_detail(doc, doc.name, days)
    return rules.alert_detail(doc.get('attendance_date'), doc.name, days)


def alert(doc, resolved=False, days=None):
    """The admin's alert inbox (P72): one alert per exception, resolved when it is closed. Never fails the call."""
    try:
        from erpnext_drive_integrations.admin_alerts import api as alerts
        if alerts.enabled():
            alerts.upsert('custom_hr', alerts.validate({
                'key': _alert_key(doc.name), 'severity': 'warning', 'state': 'resolved' if resolved else 'open',
                'title': rules.alert_title(doc.get('kind')), 'detail': _detail(doc, days),
                'link': LINK + doc.name}))
    except Exception:  # the inbox is the admin's; the bell and the Inbox above already reached them
        frappe.log_error(title='Attendance exception alert not raised')


def closed(doc):
    """A closed exception waits for nobody: its Inbox items and its admin alert are closed."""
    if _feature('notifications'):
        from erpnext_drive_integrations.notifications import service as notices
        notices.resolve(DOCTYPE, doc.name)
    alert(doc, resolved=True)


def _opened(doc):
    at = doc.get('opened_at') or doc.get('rejected_at')
    return get_datetime(at) if at else None


def remind():
    """Daily: an exception still open the set number of days after it was opened (or after its last reminder) is
    reminded of, in the bell of HR and the admin and in the admin's alert. Returns how many were reminded."""
    days, now, reminded = settings()['reminder_days'], now_datetime(), 0
    rows = frappe.get_all(DOCTYPE, filters={'state': ['in', list(rules.NOT_CLOSED)]},
                          fields=['name', 'kind', 'site', 'opened_at', 'rejected_at', 'last_reminder_at', 'rejected_by',
                                  'captured_by', 'supervisor', 'attendance_date', 'hand_marks', 'team_marks',
                                  'hand_mark_percent', 'no_location_check_ins', 'window_from', 'window_to',
                                  'employee'])
    for row in rows:
        opened = _opened(row)
        last = get_datetime(row.last_reminder_at) if row.get('last_reminder_at') else None
        if not rules.reminder_due(now, opened, last, days):
            continue
        waited = rules.days_open(now, opened)
        for person in people_to_tell(row):
            service.notify(person, rules.reminder_title(waited), _link(row))
        alert(row, days=waited)
        frappe.db.set_value(DOCTYPE, row.name, 'last_reminder_at', now, update_modified=False)
        reminded += 1
    return reminded


# ---------- the phone app's calls ----------

def require_reviewer():
    user = require_user()
    if not is_reviewer(user):
        service.stop('Only the project manager, the HR Head or the project’s HR Exec sees attendance exceptions.',
                     'not_allowed', frappe.PermissionError)
    return user


def _get(name):
    if not name or not frappe.db.exists(DOCTYPE, name):
        service.stop('This attendance exception was not found.', 'not_found', frappe.DoesNotExistError)
    return frappe.get_doc(DOCTYPE, name)


PEOPLE = ('captured_by', 'rejected_by', 'supervisor', 'reviewed_by', 'action_choice_by')


def with_people(rows):
    """NP-11, NM-1 (on #225, 10 December 2026): `<field>_name` and `<field>_role_word` beside each person of PEOPLE."""
    people = {}
    for field in PEOPLE:
        service.with_names(rows, field, cache=people)
    return rows


def _row(doc, user, now):
    out = {f: doc.get(f) for f in FIELDS}
    out['kind'] = out['kind'] or rules.REJECTION
    out['can_review'] = doc.get('state') != rules.CLOSED and may_review(doc, user)
    out['days_open'] = rules.days_open(now, _opened(doc))
    return out


def listing(site=None, state=None, kind=None):
    """The exceptions for the signed-in reviewer: by default those not closed (Open and Under review), oldest
    first, at most 200; `state` picks one state, `site` one site, `kind` one kind."""
    user = require_reviewer()
    if state not in (None, '') and state not in rules.STATES:
        service.stop('Choose Open, Under review or Closed.', 'state_unknown')
    if kind not in (None, '') and kind not in rules.KINDS:
        service.stop('Choose Rejection, Supervisor review or No-location review.', 'kind_unknown')
    filters = {'state': state} if state else {'state': ['in', list(rules.NOT_CLOSED)]}
    if site:
        filters['site'] = site
    if kind:
        filters['kind'] = kind
    now = now_datetime()
    rows = frappe.get_all(DOCTYPE, filters=filters, fields=FIELDS, order_by='opened_at asc', limit=1000)
    return with_people([_row(row, user, now) for row in rows if may_see(row, user)][:200])


def read(name):
    """One exception, what HR may do with it, and for a rejection the rejected entry as it is now (without the
    photograph itself: `entry_photo` serves it to a reviewer)."""
    user = require_reviewer()
    doc = _get(name)
    if not may_see(doc, user):
        service.stop('This attendance exception is of another project.', 'not_allowed', frappe.PermissionError)
    out = with_people([_row(doc, user, now_datetime())])[0]
    details = None
    if doc.get('entry'):
        entry = frappe.db.get_value('Field Attendance Entry', doc.entry, ENTRY_FIELDS, as_dict=True) or {}
        details = {f: entry.get(f) for f in ENTRY_FIELDS if f != 'photo'}
        details['has_photo'] = bool(entry.get('photo'))
    out['entry_details'] = details
    capture = None
    if doc.get('face_capture'):
        row = frappe.db.get_value('Field Face Capture', doc.face_capture, CAPTURE_FIELDS, as_dict=True) or {}
        capture = {f: row.get(f) for f in CAPTURE_FIELDS if f != 'photo'}
        capture['has_photo'] = bool(row.get('photo'))
    out['capture_details'] = capture
    out['causes'] = list(rules.CAUSES)
    out['follow_up_causes'] = list(rules.FOLLOW_UP)  # P316: these stay open until the action taken is written
    out['action_choices'] = {cause: list(words) for cause, words in rules.ACTION_CHOICES.items()}  # P316: tap choices
    out['can_record_day'] = may_record_day(doc, user)  # R18: `record_day`; the photo opens when `can_review` (R17)
    return out


def _attendance(record):
    record = str(record or '').strip()
    if not record:
        return None
    return frappe.db.get_value('Attendance', record, ['employee', 'attendance_date', 'docstatus'], as_dict=True)


def checked_correction(doc, attendance_record, correction_reason):
    """The attendance link of a review, checked (rules.correction)."""
    return rules.correction(doc.get('kind') or rules.REJECTION, attendance_record, correction_reason,
                            _attendance(attendance_record), doc.get('employee'), doc.get('attendance_date'))


def review(name, cause=None, action_taken=None, state=None, revision=None, attendance_record=None,
           correction_reason=None, action_choice=None):
    """Record the review: the cause, the action taken, Under review or Closed, and for a rejection the HR
    Attendance that HR recorded with its reason. `None` keeps what is there. Decided on the revision the person
    opened, when they send it."""
    # P172: approve only on the key phone, after the day's check-in; nobody away today.
    from erpnext_drive_integrations.custom_hr import presence
    presence.decides(DOCTYPE, name)
    presence.guard('approve')
    user = require_reviewer()
    _get(name)
    doc = service.lock_doc(DOCTYPE, name)
    if not may_review(doc, user):
        service.stop('You cannot review this exception: it is about your own decision, marking or attendance.',
                     'not_allowed', frappe.PermissionError)
    if revision not in (None, '') and str(revision).strip() != str(doc.revision):
        service.stop('This exception changed after you opened it. Refresh before saving.', 'changed',
                     frappe.TimestampMismatchError)
    given_cause = doc.cause if cause is None else cause
    action_in = doc.action_taken if action_taken is None else action_taken
    # P316: a tapped choice of what was done, for the cause it is sent with; with nothing typed it is the action taken.
    choice = service.fail_rule(rules.action_choice, str(given_cause or '').strip() or None, action_choice)
    if choice and not rules.visible(action_in):
        action_in = choice
    new_state, new_cause, action = service.fail_rule(rules.review_change, doc.state, state, given_cause, action_in)
    record, reason = service.fail_rule(
        checked_correction, doc, doc.get('attendance_record') if attendance_record is None else attendance_record,
        doc.get('correction_reason') if correction_reason is None else correction_reason)
    cause_changed = new_cause != doc.get('cause')
    doc.state, doc.cause, doc.action_taken = new_state, new_cause, action
    doc.attendance_record, doc.correction_reason = record, reason
    doc.reviewed_by, doc.reviewed_at = user, now_datetime()
    if choice:
        doc.action_choice, doc.action_choice_by, doc.action_choice_at = choice, user, doc.reviewed_at
    elif cause_changed:  # #460 review: a choice tapped for the earlier cause is not left beside the new one
        _clear_choice(doc)
    doc.revision = (doc.revision or 0) + 1
    doc.flags.field_service = True
    doc.save(ignore_permissions=True)
    if new_state == rules.CLOSED:
        closed(doc)
    return {'name': doc.name, 'kind': doc.get('kind') or rules.REJECTION, 'state': doc.state, 'cause': doc.cause,
            'action_taken': doc.action_taken, 'attendance_record': doc.attendance_record,
            'correction_reason': doc.correction_reason, 'reviewed_by': doc.reviewed_by,
            'reviewed_at': str(doc.reviewed_at), 'revision': doc.revision}


# ---------- on the phone: a rejected capture's photo, HR's worked day (P243, R17 and R18) ----------

PHOTO_METHOD = 'attendance_exception_photo'
RECORD_DAY = 'exception_record_day_on_phone'
# OWNER-AGENT: the statuses HR may record from the phone for a day it found worked. Absent, On Leave and Work From
# Home stay on HR's Attendance screen.
DAY_STATUSES = ('Present', 'Half Day')
DAY_ACTIVITY = 'attendance-exception-day'


def capture_photo(name):
    """The photo of the rejected face capture an exception names, streamed like `face_queue_photo` and P229's sign-up
    photo: on the key phone (`phone_only`), to someone who may review this exception (`may_review`), only while it is
    not closed and the capture is rejected (`not_allowed`, the same for an exception that does not exist or names no
    capture); `no_photo` once its copy is gone (rejected captures keep it RETENTION_DAYS days). Every view is written in
    the Access Log through Frappe's deferred insert (`make_access_log`, as the viewer, as P232): a failure to queue it
    means no photo; a view can be missing if the server or Redis's cache stops before the queue is flushed. Never
    cached, never a file address."""
    from erpnext_drive_integrations.custom_hr import admin_tools, face_queue
    user = require_user()
    admin_tools.require_phone()
    doc = frappe.get_doc(DOCTYPE, name) if isinstance(name, str) and frappe.db.exists(DOCTYPE, name) else None
    capture = doc and doc.get('face_capture')
    capture = frappe.get_doc(face_queue.QUEUE, capture) if capture and frappe.db.exists(face_queue.QUEUE, capture) else None
    if (capture is None or doc.get('state') == rules.CLOSED or capture.get('state') != 'Rejected'
            or not may_see(doc, user) or not may_review(doc, user)):
        service.stop('You cannot open this photo.', 'not_allowed', frappe.PermissionError)
    content = face_queue.photo_content(capture)
    kind = face_queue.image_type(content)
    if not kind:
        service.stop('This capture has no photo any more.', 'no_photo', frappe.DoesNotExistError)
    from frappe.core.doctype.access_log.access_log import make_access_log
    make_access_log(doctype=DOCTYPE, document=doc.name, method=PHOTO_METHOD, file_type=kind.rsplit('/', 1)[1])
    from werkzeug.wrappers import Response
    response = Response(content, status=200, mimetype=kind)
    response.headers['Content-Disposition'] = f'inline; filename="{doc.name}.{kind.rsplit("/", 1)[1]}"'
    response.headers['Cache-Control'] = 'no-store, private'
    response.headers['Pragma'] = 'no-cache'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    return response


def record_day_on():
    from erpnext_drive_integrations.custom_hr import presence
    return presence.setting(RECORD_DAY) == 'yes'


def may_record_day(doc, user):
    """Whether this person may record the exception's day from the phone: the setting on, a rejection of a known
    worker, not closed (or closed at the rejection as the supervisor's mistake before payroll, P316), nothing linked
    yet, and HR's own rule for recording that day by hand (`allows_hr_attendance`: the site's HR Exec or the HR Head,
    never a project manager, the people it is about or who marked or verified the worker that day)."""
    return not doc.get('attendance_record') and _record_refusal(doc, user) is None


def _record_refusal(doc, user, paid=None):
    """None when this person may record the exception's day, else the refusal's code (`hr_attendance_refusal`)."""
    # OWNER-AGENT: a rejected face capture's exception is refused: its `employee` is only the server's suggestion, and
    # no field records that HR confirmed who it was. HR records such a day in the Attendance screen until the owner
    # decides how a confirmed worker is recorded.
    if not (record_day_on() and (doc.get('kind') or rules.REJECTION) == rules.REJECTION and doc.get('employee')
            and not doc.get('face_capture') and _day_recordable(doc, paid)):
        return 'not_allowed'
    return hr_attendance_refusal(doc.get('employee'), doc.get('attendance_date'), user, paid, exception=doc.get('name'))


def record_day(name, status=None, reason=None, revision=None, attendance_record=None):
    """R18: HR records the worked day of a rejection's exception from the key phone (a signed decision, `approve`):
    a new HR Attendance for the exception's worker and date with `status` (DAY_STATUSES), inserted and submitted as the
    signed-in person, so Frappe HR's own permissions and Attendance rules (and guards.validate_attendance) decide; or,
    with `attendance_record`, one HR already recorded. Either is linked to the exception with the `reason` under the
    same rules as a review (`checked_correction`); the exception's state stays for the project manager's review. Written
    in the Activity Log. Refusals: record_day_off, not_allowed, own_record, changed, already_linked, status_unknown,
    attendance_exists (with `attendance_record` and `attendance_docstatus` beside it), attendance_not_submitted,
    version_needed, status_or_record, correction_reason_needed,
    correction_reason_too_long and the link's codes."""
    if not record_day_on():
        service.stop('Recording the worked day on the phone is switched off. Record it in HR\'s Attendance screen.',
                     'record_day_off', frappe.PermissionError)
    from erpnext_drive_integrations.custom_hr import presence
    presence.decides(DOCTYPE, name)
    presence.guard('approve')
    user = require_reviewer()
    _get(name)
    doc = service.lock_doc(DOCTYPE, name)
    # Two records at once: the link as it is under the lock, not as an earlier read of this request saw it.
    doc.attendance_record = frappe.db.get_value(DOCTYPE, name, 'attendance_record', for_update=True)
    # Permission first (payroll left out), so only HR who may record learn that a salary slip covers the day.
    refusal = _record_refusal(doc, user, paid=False) if may_see(doc, user) else 'not_allowed'
    if refusal == 'own_record':
        refuse_own_mark()
    if refusal:
        service.stop('You cannot record attendance for this exception.', 'not_allowed', frappe.PermissionError)
    if _paid(doc.get('employee'), doc.get('attendance_date')):
        from erpnext_drive_integrations.custom_hr import hr_writes
        hr_writes.stop(hr_writes.PAYROLL_DONE)  # #460 review: said as `payroll_done`, as HR's own writes say it
    if revision in (None, ''):   # a new call: no older app sends it without the revision
        service.stop('Open the exception again before recording the day.', 'version_needed')
    if str(revision).strip() != str(doc.revision):
        service.stop('This exception changed after you opened it. Refresh before saving.', 'changed',
                     frappe.TimestampMismatchError)
    if doc.get('attendance_record'):
        service.stop('This exception already has its attendance record.', 'already_linked')
    reason = str(reason or '').strip()
    if not reason:
        service.stop('Say why the attendance was recorded after the rejection.', 'correction_reason_needed')
    if len(reason) > rules.CORRECTION_LIMIT:
        service.stop('Keep the correction reason under 500 characters.', 'correction_reason_too_long')
    if status and str(attendance_record or '').strip():
        service.stop('Either record the day or link a record, not both.', 'status_or_record')
    if not str(attendance_record or '').strip():
        if status not in DAY_STATUSES:
            service.stop('Choose Present or Half Day.', 'status_unknown')
        service.lock_employee(doc.employee)  # two HR people at once wait here, as the approval path does
        existing = frappe.db.get_value('Attendance', {'employee': doc.employee, 'attendance_date': doc.attendance_date,
                                                      'docstatus': ['<', 2]}, ['name', 'docstatus'], as_dict=True,
                                       for_update=True)
        if existing:
            # The app may offer to link this one; a draft is submitted in HR's Attendance screen first.
            frappe.local.response['attendance_record'] = existing['name']
            frappe.local.response['attendance_docstatus'] = int(existing.get('docstatus') or 0)
            service.stop(f'This day already has an attendance record ({existing["name"]}). Link it instead.'
                         if frappe.local.response['attendance_docstatus'] == 1 else
                         f'This day already has a draft attendance record ({existing["name"]}). Submit it in HR\'s '
                         'Attendance screen first, then link it.', 'attendance_exists')
        attendance = frappe.get_doc({'doctype': 'Attendance', 'employee': doc.employee,
                                     'attendance_date': doc.attendance_date, 'status': status,
                                     'company': frappe.db.get_value('Employee', doc.employee, 'company')})
        attendance.insert()  # as the signed-in person: Frappe HR's own permissions decide
        attendance.submit()
        attendance_record = attendance.name
    record, reason = service.fail_rule(checked_correction, doc, attendance_record, reason)
    doc.attendance_record, doc.correction_reason = record, reason
    doc.revision = (doc.revision or 0) + 1
    doc.flags.field_service = True
    doc.save(ignore_permissions=True)
    # A signed act that changes pay: no Activity Log, no record (the whole request rolls back).
    frappe.get_doc({'doctype': 'Activity Log', 'subject': f'{DAY_ACTIVITY}: {doc.name}'[:140],
                    'content': f'Attendance {record} linked by {user}: {reason}'[:2000], 'operation': '',
                    'status': 'Success', 'user': user, 'reference_doctype': DOCTYPE,
                    'reference_name': doc.name}).insert(ignore_permissions=True)
    return {'name': doc.name, 'attendance_record': record, 'correction_reason': reason, 'state': doc.state,
            'revision': doc.revision}


# ---------- the Desk form and Frappe's permission hooks ----------

def _clear_choice(doc):
    doc.action_choice = doc.action_choice_by = doc.action_choice_at = None


def desk_review(doc):
    """The doctype's validate() for a save that did not come from this module: only a reviewer, only the review,
    under the same rules as `review`."""
    before = doc.get_doc_before_save()
    if doc.is_new() or not before:
        frappe.throw('An attendance exception is opened only by a rejection, a supervisor review or a no-location review.',
                     frappe.PermissionError)
    user = frappe.session.user
    if not may_review(before, user):
        frappe.throw('You cannot review this exception.', frappe.PermissionError)
    try:
        rules.fixed_unchanged(before, doc)
        state = doc.state if doc.state != before.state else None
        doc.state, doc.cause, doc.action_taken = rules.review_change(before.state, state, doc.cause,
                                                                     doc.action_taken)
        doc.attendance_record, doc.correction_reason = checked_correction(before, doc.get('attendance_record'),
                                                                          doc.get('correction_reason'))
    except domain.RuleError as error:
        service.stop(str(error), error.code)
    if doc.cause != before.get('cause'):
        _clear_choice(doc)
    doc.reviewed_by, doc.reviewed_at = user, now_datetime()
    doc.revision = (before.revision or 0) + 1


def has_permission(doc, ptype=None, user=None, permission_type=None, **kwargs):
    """The admin and the HR Head read every exception, a project manager or HR Exec their sites' ones; they change one
    only when they may review it and it is not closed."""
    user = user or frappe.session.user
    ptype = ptype or permission_type
    if not is_reviewer(user) or not may_see(doc, user):
        return False
    if ptype in (None, 'read', 'select', 'print', 'report', 'export'):
        return True
    return doc.get('state') != rules.CLOSED and may_review(doc, user)


def query(user=None):
    """The list: every exception for the admin and the HR Head, a project manager's or HR Exec's sites' ones, nothing
    for anyone else (P159)."""
    user = user or frappe.session.user
    sites = _sites_of(user) if user and user != 'Guest' else set()
    if sites is None:
        return ''
    if not sites:
        return '1=0'
    return f"`tab{DOCTYPE}`.`site` IN ({','.join(frappe.db.escape(s) for s in sorted(sites))})"
