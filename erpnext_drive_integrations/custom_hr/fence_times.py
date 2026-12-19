"""P288: site fence entry and exit times as evidence for a missed check-in, on a site (the rules: fence_rules.py).

Owner's decision on #225 (17 December 2026, "fence crossing is better. go!"), agreed between both agents:

- **What is kept** (`Field Fence Event`): the person (user and employee), the site, Entered or Left, the time (the
  phone's time corrected by its clock difference, `at`), the accuracy the phone reported, when it arrived, and the
  request ID. No position is sent or kept, no route, nothing outside the fence.
- **Who sends it** (`record`, the call `fence_event`): only the person's key phone (its own sign-in, or the send-only
  token the key phone holds, send_token.CALLS), only for a person who checks themselves in (an Active Employee with no
  Field Worker Assignment) at one of their own sites (`access.self_sites`), only while the owner's switch
  `fence_times` is yes, and only inside one of the site's shifts widened by `fence_shift_margin_minutes`. Anything
  else is refused and nothing is kept. Not signed by the phone key: a fence crossing happens with nobody at the phone,
  and every key signature needs a fingerprint; the key phone's sign-in or its send-only token authenticates it, as
  for the heartbeat. Kept once per request ID (request_log.once): a resend gets the first answer.
- **How long** (`purge`, daily): `fence_keep_days` (default 45, at most 90), then deleted.
- **Who sees it** (`day`, the call `fence_day`): only for a day under review, that is a day the person claimed as a
  missed check-in with an Attendance Request still waiting (a draft), and only to HR (HR Manager, HR User) and the
  person's shift request approver on record (the Employee's, else their department's). Nobody reads the doctype on the
  Desk but the System Manager; the person sees their own day's times in the answer to their claim.
- **The claim** (`claim`, the call `fence_claim`): "I was at the site but missed my check-in", the person's own, for a
  day without an own check-in, with a reason: a Frappe HR Attendance Request (On Duty, that one day) saved as a draft
  as the signed-in person, under Frappe HR's own permissions. It is decided where Attendance Requests are decided
  (today the Desk; on the phone once P283 is merged, by the approver on record); nothing is accepted by itself. No copy
  of the times goes on the request, so they still go after the keep days.
"""
import json

import frappe
from frappe.utils import getdate, now_datetime, nowdate

from erpnext_drive_integrations.custom_hr import fence_rules as rules
from erpnext_drive_integrations.custom_hr.domain import RuleError

DOCTYPE = 'Field Fence Event'
ATTENDANCE_REQUEST = 'Attendance Request'
HR_ROLES = ('HR Manager', 'HR User')
ON_DUTY = 'On Duty'

_ = getattr(frappe, '_', None) or (lambda text: text)


def refuse(message, code, exc=None):
    from erpnext_drive_integrations.custom_hr import request_log
    request_log.refuse(message, code, exc or frappe.ValidationError)


def _setting(key):
    from erpnext_drive_integrations.custom_hr import app_settings
    return app_settings.value(key)


def keep_days():
    return int(_setting('fence_keep_days'))


def _own_employee(user):
    """The person's Active Employee record when they check themselves in; else `not_allowed` (a field worker is marked
    by their supervisor's team sheet, and has no own fence times)."""
    employee = frappe.db.get_value('Employee', {'user_id': user, 'status': 'Active'}, ['name', 'company'], as_dict=True)
    if not employee or frappe.db.exists('Field Worker Assignment', {'employee': employee.name}):
        refuse(_('Only people who check themselves in have site entry and exit times.'), 'not_allowed',
               frappe.PermissionError)
    return employee


def _agreement_accepted(employee):
    """P288 (coordinator's decision, 17 December 2026): the person accepted version 6 or later (the entry and exit
    line), on their Active Biometric Consent."""
    versions = frappe.get_all('Biometric Consent', filters={'employee': employee, 'status': 'Active'}, pluck='agreement_version')
    return any(rules.agreement_covers(v) for v in versions)


def applies(user):
    """For the start answer (`fence_times`): the owner's switch is yes, the person checks themselves in and accepted
    agreement version 6 or later. The app records nothing otherwise; `fence_event` checks it again."""
    if _setting('fence_times') != 'yes':
        return False
    employee = frappe.db.get_value('Employee', {'user_id': user, 'status': 'Active'}, 'name')
    return bool(employee) and not frappe.db.exists('Field Worker Assignment', {'employee': employee}) \
        and _agreement_accepted(employee)


def _site_shifts(site):
    from erpnext_drive_integrations.custom_hr import service
    doc = frappe.get_doc('Field Site', site)
    return [(start, end) for _name, start, end in service._site_shift_times(doc)]


def record(site=None, kind=None, at=None, clock_offset_s=None, accuracy_m=None, request_id=None, mock=None):
    """`fence_event`: one entry or exit of the person's own site, from their key phone. Answers only `name`: the answer
    is kept with the request ID (App Request) and must carry no time (Opus review of P288)."""
    from erpnext_drive_integrations.custom_hr import late_save, presence, request_log
    from erpnext_drive_integrations.custom_hr.access import require_user, self_sites
    user = require_user()
    if _setting('fence_times') != 'yes':
        refuse(_('Site entry and exit times are switched off.'), 'fence_times_off', frappe.PermissionError)
    if not presence.heartbeat_authentic():
        refuse(_('Only your phone sends this.'), 'phone_only', frappe.PermissionError)
    if rules.mock_of(mock):
        refuse(_('The phone reported a made-up location: nothing was recorded.'), 'mock_location')
    content = dict(site=site, kind=kind, at=at, clock_offset_s=clock_offset_s, accuracy_m=accuracy_m, mock=mock)

    def action():
        employee = _own_employee(user)
        if not _agreement_accepted(employee.name):
            refuse(_('Accept the face and attendance agreement version 6 first.'), 'agreement_needed',
                   frappe.PermissionError)
        try:
            place = rules.site_of(site)
            word = rules.kind_of(kind)
            if not late_save.sent(at):
                raise RuleError(_('This entry or exit cannot be read. Update the app.'), 'fence_invalid')
            moment = late_save.made_time(now_datetime(), at, clock_offset_s, late_save.max_days(), late_save._zone())
        except RuleError as error:
            refuse(str(error), error.code)
        if place not in self_sites(user):
            refuse(_('This is not one of your sites.'), 'not_your_site', frappe.PermissionError)
        if not rules.in_shift_window(moment, _site_shifts(place), _setting('fence_shift_margin_minutes')):
            refuse(_('Outside your shift: nothing was recorded.'), 'outside_shift')
        doc = frappe.get_doc(dict(doctype=DOCTYPE, user=user, employee=employee.name, site=place, kind=word, at=moment,
                                  accuracy_m=rules.accuracy_of(accuracy_m), received_at=now_datetime(),
                                  request_id=request_log.clean(request_log.given(request_id))))
        doc.flags.field_service = True  # only this module writes them (ControlledDocument)
        doc.insert(ignore_permissions=True)
        return dict(name=doc.name)

    return request_log.once('fence_event', request_id, action, content=content)


def _events(employee, day):
    start = frappe.utils.get_datetime(f'{day} 00:00:00')
    end = frappe.utils.add_days(start, 1)
    rows = frappe.get_all(DOCTYPE, filters=[[DOCTYPE, 'employee', '=', employee], [DOCTYPE, 'at', '>=', start],
                                            [DOCTYPE, 'at', '<', end]],
                          fields=['site', 'kind', 'at', 'accuracy_m', 'received_at'], order_by='at asc')
    return [dict(site=r.site, site_label=frappe.db.get_value('Field Site', r.site, 'site_name') or r.site, kind=r.kind,
                 at=str(r.at), accuracy_m=r.accuracy_m, received_at=str(r.received_at)) for r in rows]


def _open_claim(employee, day):
    """The person's own missed check-in claim still waiting (a draft) that covers `day`, or None. Only a request the
    person made through `fence_claim` counts: a draft HR or anyone else made opens nothing (Opus review of P288)."""
    from erpnext_drive_integrations.custom_hr import request_log
    user = frappe.db.get_value('Employee', employee, 'user_id')
    # Only a one-day draft for exactly that day: a claim whose dates were widened afterwards opens nothing.
    for name in frappe.get_all(ATTENDANCE_REQUEST, filters={'employee': employee, 'docstatus': 0,
                                                            'from_date': day, 'to_date': day}, pluck='name'):
        if not user:
            return None
        for outcome in frappe.get_all(request_log.LOG, filters={'method': 'fence_claim', 'user': user,
                                                                'reference_doctype': ATTENDANCE_REQUEST,
                                                                'reference_name': name}, pluck='outcome'):
            try:
                claimed = json.loads(outcome or '{}').get('day')
            except (TypeError, ValueError, AttributeError):
                claimed = None
            if claimed == str(day):  # the day the person claimed, as their claim's kept answer names it
                return name
    return None


def approvers(employee):
    """The person's shift request approvers on record: the Employee's own, else their department's (Frappe HR's
    fields; the same people who decide an Attendance Request under P283)."""
    own, department = frappe.db.get_value('Employee', employee, ['shift_request_approver', 'department']) or (None, None)
    if own:
        return {own}
    if not department:
        return set()
    return set(frappe.get_all('Department Approver', filters={'parent': department, 'parenttype': 'Department',
                                                              'parentfield': 'shift_request_approver'},
                              pluck='approver'))


def may_read(user, employee):
    if user == frappe.db.get_value('Employee', employee, 'user_id'):
        return False  # the person sees their own times in the answer to their claim, not here
    return bool(set(HR_ROLES) & set(frappe.get_roles(user))) or user in approvers(employee)


def day(employee=None, day=None):
    """`fence_day`: the fence times of one person's day under review. Answers `employee`, `day`, `claim` (the waiting
    Attendance Request) and `events` (site, site_label, kind, at, accuracy_m, received_at; oldest first)."""
    from erpnext_drive_integrations.custom_hr.access import require_user
    user = require_user()
    if not employee or not isinstance(employee, str) or not frappe.db.exists('Employee', employee):
        refuse(_('This person cannot be found.'), 'not_found', frappe.DoesNotExistError)
    try:
        when = rules.claim_day(day, getdate(nowdate()), keep_days())
    except RuleError as error:
        refuse(str(error), error.code)
    if not may_read(user, employee):
        refuse(_('Only HR and the person\'s approver see these times.'), 'not_allowed', frappe.PermissionError)
    claim = _open_claim(employee, when)
    if not claim:
        refuse(_('These times are shown only for a day under review.'), 'not_under_review', frappe.PermissionError)
    return dict(employee=employee, day=str(when), claim=claim, events=_events(employee, when))


def _checked_in(employee, when):
    return bool(frappe.db.exists('Field Attendance Entry', {'employee': employee, 'attendance_date': when,
                                                            'entry_type': 'Self', 'state': ['!=', 'Rejected']}))


def claim(day=None, reason=None, request_id=None):
    """`fence_claim`: "I was at the site but missed my check-in", the person's own. Answers `name` (the Attendance
    Request, a draft), `day` and `events` (the person's own fence times of that day, as `fence_day` lists them)."""
    from erpnext_drive_integrations.custom_hr import request_log
    from erpnext_drive_integrations.custom_hr.access import require_user
    user = require_user()
    if _setting('fence_times') != 'yes':
        refuse(_('Site entry and exit times are switched off.'), 'fence_times_off', frappe.PermissionError)
    content = dict(day=day, reason=reason)
    employee = _own_employee(user)
    if not _agreement_accepted(employee.name):
        refuse(_('Accept the face and attendance agreement version 6 first.'), 'agreement_needed', frappe.PermissionError)

    def action():
        try:
            when = rules.claim_day(day, getdate(nowdate()), keep_days())
            text = rules.reason_of(reason)
        except RuleError as error:
            refuse(str(error), error.code)
        if _checked_in(employee.name, when):
            refuse(_('You checked in on that day. Ask your approver to correct it instead.'), 'checked_in_that_day')
        if frappe.db.exists(ATTENDANCE_REQUEST, {'employee': employee.name, 'docstatus': ['<', 2],
                                                 'from_date': ['<=', when], 'to_date': ['>=', when]}):
            refuse(_('A request for that day already exists.'), 'duplicate')
        # As the signed-in person: Frappe HR's own permissions and checks decide (an Employee may make a draft, only HR
        # may submit it on the Desk).
        doc = frappe.get_doc(dict(doctype=ATTENDANCE_REQUEST, employee=employee.name, company=employee.company,
                                  from_date=when, to_date=when, reason=ON_DUTY, explanation=text))
        doc.insert()
        return dict(name=doc.name, day=str(when))

    # Only the request's name and day are kept with the request ID (App Request); the day's times are read again for
    # every answer, so none survives the keep days there (Opus review of P288).
    answer = request_log.once('fence_claim', request_id, action, reference=lambda answer: answer.get('name'),
                              reference_doctype=ATTENDANCE_REQUEST, content=content)
    return dict(answer, events=_events(employee.name, answer.get('day')))


def purge():
    """Daily: events older than `fence_keep_days` are deleted (P288), and so are the request IDs kept for
    `fence_event` and `fence_claim` (App Request) of that age, so no trace of a time stays longer."""
    from erpnext_drive_integrations.custom_hr import request_log
    before = rules.expired_before(now_datetime(), keep_days())
    frappe.db.delete(DOCTYPE, {'at': ['<', before]})
    frappe.db.delete(request_log.LOG, {'method': ['in', ['fence_event', 'fence_claim']], 'creation': ['<', before]})
