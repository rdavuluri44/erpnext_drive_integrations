"""The daily attendance closing (P416; owner, 29 December 2026). The rules are in `closing_rules.py`; the guide is
`docs/guides/field-attendance.md`, the SOP `docs/sop/daily-attendance-closing.md`.

The next morning (`attendance_closing_from_hour`), and not before a site's last shift is over for
`attendance_closing_hours`, `run` (every 15 minutes) lists everybody who should have worked that day and has no
attendance, one **Field Missing Attendance** per person and day; approved leave, holidays and
days off are left out. HR settles each one the next day (`enter`), with a reason, until payroll; a project manager only
looks. The machine marks nobody absent. What a person's day is now is read again at every look, so a row follows a mark
that is approved, a leave that is decided and a day HR cancels. A mark that arrives after HR entered the day (`late`) is
kept as evidence and changes nothing by itself.

The day HR enters is Frappe HR's own Attendance, made as the signed-in person; On Leave asks for a leave, because only an
approved leave makes that day (owner, 22 December 2026). Each says by whom, why and from which row.

Refusal codes: `not_allowed`, `day_invalid`, `state_unknown`, `paging_invalid`, `version_needed`, `changed`,
`computer_only`, `waits_for_decision`, `already_settled`, `own_record`, `not_active`, `payroll_done`, `status_unknown`,
`leave_type_needed`, `leave_type_not_used`, `reason_needed`, `reason_too_long`, `attendance_exists`, `nothing_to_do`,
`you_are_their_approver`, `too_old_to_enter`, `refused`."""
import datetime
import json

import frappe
from frappe.utils import cint, get_datetime, getdate, now_datetime

from erpnext_drive_integrations.custom_hr import attendance_exception, closing_rules as rules, service
from erpnext_drive_integrations.custom_hr.access import require_user

DOCTYPE, CLOSING = rules.DOCTYPE, rules.CLOSING
ENTRY, CAPTURE, ATTENDANCE, LEAVE, SITE = ('Field Attendance Entry', 'Field Face Capture', 'Attendance',
                                           'Leave Application', 'Field Site')
REQUEST = 'Attendance Request'
UNREADABLE = (TypeError, ValueError, KeyError, AttributeError)   # one bad record: never the whole list
LOOKED = 'attendance_closing_looked'   # the day the closed days were last looked at again; `day|how far` while under way
TOLD = 'attendance_closing_late_told'  # the administrators were told that lists are not made
SINCE = 'attendance_closing_since'   # the moment the closing was last switched on (Frappe's default values)
FAILED = 'Attendance closing: a step was left out'
FIELDS = ['name', 'employee', 'employee_name', 'site', 'supervisor', 'attendance_date', 'revision', 'attendance',
          'reason', 'entered_by', 'entered_at', 'head_told_at', 'late_entry', 'late_at', 'late_seen_by', 'late_seen_at',
          'closed_at', 'state', 'entered_status', 'paid']
OPEN, SETTLED = 'Open', 'Settled'    # what the row itself keeps: the list looks again at every open one


def setting(key):
    from erpnext_drive_integrations.custom_hr import app_settings
    return app_settings.value(key)


def _key(employee, day):
    return f'{employee}|{getdate(day)}'


def _labels(sites):
    sites = sorted({s for s in sites if s})
    return {row['name']: row.get('site_name') or row['name'] for row in frappe.get_all(
        SITE, filters={'name': ['in', sites]}, fields=['name', 'site_name'])} if sites else {}


def _day_text(day):
    from frappe.utils import formatdate
    return formatdate(day, 'dd-MMM-yy')


def days_off(company, *days):
    """The company's days off around these days, by its holiday list, for a noon that waits for a working day (P417). None while that setting is off
    (noon of the next day: owner, 30 December 2026) or without a company; a list that cannot be read counts as ordinary days and stops nothing."""
    if not company or setting(rules.NEXT_WORKING_DAY) != 'yes':
        return frozenset()
    from erpnext_drive_integrations.thinclient_sessions import free_time
    try:
        return frozenset().union(*(free_time.dates(company, getdate(day)) for day in days))
    except Exception:  # noqa: BLE001
        frappe.log_error(title='Day closing: the holiday list could not be read')
        return frozenset()


def _too_old(day):
    """Whether HR enters this day no more, where the setting ends it at the limit for late papers. Payroll ends it by itself."""
    from erpnext_drive_integrations.custom_hr import late_save
    return setting(rules.HR_UNTIL) == rules.UNTIL_LIMIT and (getdate() - getdate(day)).days > int(setting(late_save.SETTING))


# ---------- who may do what ----------

def _place(user):
    """(the sites this person sees, None for every one; the sites where they are HR, None for every one). A project
    manager anywhere approves and never records (owner, 1 December 2026), whatever other role they hold."""
    from erpnext_drive_integrations.custom_hr import teams
    from erpnext_drive_integrations.custom_hr.access import is_hr_head, member_site_ids
    managed = set(member_site_ids(user, 'Approver'))
    if is_hr_head(user):
        return None, set() if managed else None
    mine = set(teams.hr_exec_sites(user))
    return mine | managed, set() if managed else mine


def _in(sites, site):
    return sites is None or (bool(site) and site in sites)


def may_see(row, user):
    return bool(user) and user != 'Guest' and _in(_place(user)[0], row.get('site'))


def query(user=None):
    """The Desk list: HR and the project managers, their own sites; the HR Head all; nobody else, administrators
    included."""
    user = user or frappe.session.user
    if not user or user == 'Guest':
        return '1=0'
    sites = _place(user)[0]
    if sites is None:
        return ''
    if not sites:
        return '1=0'
    return f"`tab{DOCTYPE}`.`site` IN ({','.join(frappe.db.escape(s) for s in sorted(sites))})"


def closing_query(user=None):
    return query(user).replace(f'`tab{DOCTYPE}`', f'`tab{CLOSING}`')


def has_permission(doc, ptype=None, user=None, permission_type=None, **kwargs):
    """Read only: every change goes through this module."""
    return ((ptype or permission_type) in (None, 'read', 'select', 'print', 'report', 'export')
            and may_see(doc, user or frappe.session.user))


def _on_phone():
    from erpnext_drive_integrations.custom_hr import presence, presence_rules
    return presence._app_token() or presence.request_device() == presence_rules.PHONE


def _allowed_here():
    """HR enters a day on the computer (owner, 1 December 2026), and on the key phone while the owner's setting says so."""
    return not _on_phone() or setting(rules.ON_PHONE) == 'yes'


# ---------- what each day is now ----------

def _read(doctype, filters, fields, locked):
    """`locked`: the newest committed rows of one person (`hr_writes._locked`), for a write that waited for a lock."""
    if not locked:
        return frappe.get_all(doctype, filters=filters, fields=fields, limit=0)
    from erpnext_drive_integrations.custom_hr import hr_writes
    return hr_writes._locked(doctype, filters, fields)


def _by_day(found, field='employee'):
    out = {}
    for item in found:
        out.setdefault((item[field], getdate(item['attendance_date'])), []).append(item)
    return out


def _days_now(rows, locked=False):
    """`closing_rules.judge` for each row, by its (employee, day): the day's Attendance, leave, waiting marks and
    holiday, read in a few queries for the whole list. `locked` takes one row only."""
    entered = {(row['employee'], getdate(row['attendance_date'])): (row.get('attendance'), row.get('entered_status'))
               for row in rows}
    if not entered:
        return {}
    people, days = sorted({e for e, _ in entered}), [d for _, d in entered]
    first, last = min(days), max(days)
    who = {'employee': people[0]} if locked else {'employee': ['in', people]}
    when = {'attendance_date': first} if locked else {'attendance_date': ['between', [first, last]]}
    recorded = _by_day(row for row in _read(ATTENDANCE, {**who, **when}, [
        'name', 'employee', 'attendance_date', 'status', 'docstatus', 'custom_field_entry', 'leave_application'], locked)
        if cint(row['docstatus']) == 1)
    entries = _by_day(_read(ENTRY, {**who, **when}, ['name', 'employee', 'attendance_date', 'state',
                                                     'hr_confirmation_required'], locked))
    captured = set()
    for field in ('employee', 'claimed_employee', 'suggested_employee'):
        captured |= set(_by_day(frappe.get_all(CAPTURE, filters={
            field: ['in', people], 'state': ['in', ['Checking', 'Needs review']],
            'attendance_date': ['between', [first, last]]}, fields=[field, 'attendance_date'], limit=0), field))
    leaves = {}
    for row in _read(LEAVE, {**who, 'from_date': ['<=', last], 'to_date': ['>=', first]}, [
            'name', 'employee', 'from_date', 'to_date', 'status', 'docstatus', 'half_day', 'half_day_date'], locked):
        leaves.setdefault(row['employee'], []).append(row)
    requests = {}
    for row in _read(REQUEST, {**who, 'docstatus': 0, 'from_date': ['<=', last], 'to_date': ['>=', first]}, [
            'employee', 'from_date', 'to_date'], locked):
        requests.setdefault(row['employee'], []).append(row)
    out, offs = {}, {}
    for key, (by_hr, status) in entered.items():
        employee, day = key
        attendance, leave, waits = next(iter(recorded.get(key, ())), None), None, None
        for row in leaves.get(employee, ()):
            if not getdate(row['from_date']) <= day <= getdate(row['to_date']):
                continue
            half = cint(row.get('half_day')) and row.get('half_day_date') and getdate(row['half_day_date']) == day
            if cint(row['docstatus']) == 1 and row['status'] == 'Approved' and not half:
                leave = row['name']
            elif cint(row['docstatus']) == 0 and row['status'] not in ('Rejected', 'Cancelled'):
                waits = rules.LEAVE
        if any(getdate(row['from_date']) <= day <= getdate(row['to_date']) for row in requests.get(employee, ())):
            waits = rules.APPROVAL
        if key in captured:
            waits = rules.FACE_CHECK
        for entry in entries.get(key, ()):
            waits = rules.entry_waits(entry['state'], cint(entry.get('hr_confirmation_required'))) or waits
        off = not attendance and not leave and not waits and _day_off(employee, day, offs)
        out[key] = rules.judge(attendance, by_hr, leave, waits, off, status)
    return out


def _holiday_list(employee, day):
    from erpnext.setup.doctype.employee.employee import get_holiday_list_for_employee
    try:
        return get_holiday_list_for_employee(employee, raise_exception=False, as_on=day)
    except (*UNREADABLE, frappe.ValidationError):
        return None   # a record that cannot be read: a working day, counted as without a list (`_add_rows`)


def _day_off(employee, day, seen=None):
    """A holiday or weekly day off in the list that holds for the person that day. Without any list: no day off."""
    seen = {} if seen is None else seen
    found = _holiday_list(employee, day)
    if not found:
        return False
    if (found, day) not in seen:
        seen[(found, day)] = bool(frappe.db.exists('Holiday', {'parent': found, 'parenttype': 'Holiday List',
                                                               'holiday_date': day}))
    return seen[(found, day)]


# ---------- the list ----------

def _whole(value, default, low, high):
    if value in (None, ''):
        return default
    try:
        number = int(str(value))
    except ValueError:
        number = None
    if number is None or not low <= number <= high:
        service.stop('This part of the list does not exist.', 'paging_invalid')
    return number


def _day(value):
    if value in (None, ''):
        return None
    try:
        return datetime.date.fromisoformat(str(value))
    except ValueError:
        service.stop('Choose a day.', 'day_invalid')


def listing(day=None, site=None, state=None, start=0, limit=None):
    """The people whose attendance is missing or waits, the oldest day first: HR's sites, or a project manager's to
    look at (without HR's reasons)."""
    user = require_user()
    sees, hr_at = _place(user)
    if (sees is not None and not sees) or (site and not _in(sees, site)):
        service.stop('Only HR and the project manager of the site see this list.', 'not_allowed', frappe.PermissionError)
    day = _day(day)
    if state not in (None, '') and state not in rules.STATES:
        service.stop('Choose missing, waiting, settled or late.', 'state_unknown')
    start, limit = _whole(start, 0, 0, 1000000), _whole(limit, rules.LIMIT, 1, rules.LIMIT_MOST)
    where = {}
    if site:
        where['site'] = site
    elif sees is not None:
        where['site'] = ['in', sorted(sees)]
    if day:
        where['attendance_date'] = day
    elif state == rules.SETTLED:
        where['attendance_date'] = ['>=', getdate() - datetime.timedelta(days=rules.SETTLED_DAYS)]
    if state == rules.SETTLED or day:
        found = frappe.get_all(DOCTYPE, filters=where, fields=FIELDS, limit=0)
    else:
        unseen = {**where, 'state': SETTLED, 'late_entry': ['is', 'set'], 'late_seen_at': ['is', 'not set']}
        found = (frappe.get_all(DOCTYPE, filters={**where, 'state': OPEN}, fields=FIELDS, limit=0)
                 + frappe.get_all(DOCTYPE, filters=unseen, fields=FIELDS, limit=0))
    kept = found
    if not state and not day:   # older than a month and paid: only with its state or day, or the list only grows
        month = getdate() - datetime.timedelta(days=rules.SETTLED_DAYS)
        kept = [row for row in found if not cint(row.get('paid')) or rules.late_open(row)
                or getdate(row['attendance_date']) >= month]
    left_out, found = len(found) - len(kept), kept
    now, labels = _days_now(found), _labels(row['site'] for row in found)
    rows = [_basic(row, now[(row['employee'], getdate(row['attendance_date']))], labels) for row in found]
    rows = sorted((row for row in rows if rules.shown(row['state'], state, rules.late_open(row['_row']))),
                  key=rules.sort_key)
    days = rules.summaries(rows)
    is_hr = hr_at is None or bool(hr_at)
    return {'days': days, 'rows': _finish(rows[start:start + limit], user, hr_at), 'more': len(rows) > start + limit,
            'left_out': left_out,
            'hr': is_hr, 'statuses': list(rules.STATUSES) if is_hr else [],
            'leave_types': frappe.get_all('Leave Type', pluck='name', order_by='name asc', limit=0) if is_hr else []}


def _text(value):
    return str(value) if value else None


def _basic(row, now, labels):
    late = None
    if row.get('late_entry'):
        late = dict(status=None, captured_at=None, arrived_at=_text(row.get('late_at')), captured_by_name=None,
                    seen=bool(row.get('late_seen_at')))
    return dict(name=row['name'], revision=cint(row['revision']), day=str(getdate(row['attendance_date'])),
                employee=row['employee'], employee_name=row['employee_name'], site=row['site'] or None,
                site_label=labels.get(row['site']), closed_at=_text(row.get('closed_at')), late_mark=late,
                state=now['state'], waits_for=now['waits_for'], status=now['status'], settled_by=now['settled_by'],
                _now=now, _row=row)


def _finish(rows, user, hr_at):
    """The rows as the app and the computer page read them (custom_hr/API.md): names, never a user ID, a mail address,
    a photo or a place."""
    if not rows:
        return []
    from erpnext_drive_integrations.custom_hr import hr_writes, work_from_home
    names, people = {}, sorted({row['employee'] for row in rows})

    def name_of(person):
        if person not in names:
            names[person] = service.person_name(person)
        return names[person]
    mine = work_from_home.own_among(user, people)
    records = {row['name']: row for row in frappe.get_all('Employee', filters={'name': ['in', people]}, fields=[
        'name', 'status', 'date_of_joining', 'relieving_date', 'user_id'], limit=0)}
    marked, allowed = _marks_somebody(user, [row['day'] for row in rows]), _allowed_here()
    of_hr, places = _hr_people(people) if hr_at is None or hr_at else {}, {}
    late = [row['_row']['late_entry'] for row in rows if row['late_mark']]
    entries = {row['name']: row for row in frappe.get_all(ENTRY, filters={'name': ['in', late]}, fields=[
        'name', 'attendance_status', 'captured_at', 'captured_by'], limit=0)} if late else {}
    for row in rows:
        kept, now, day = row.pop('_row'), row.pop('_now'), getdate(row['day'])
        row.pop('closed_at')
        hr, by_hr = _in(hr_at, row['site']), now['settled_by'] == rules.BY_HR
        ask = hr and (now['state'] == rules.MISSING or by_hr)
        own = _another_hr(user, row['site'], of_hr.get(row['employee']), bool(
            row['employee'] in mine or kept.get('supervisor') == user
            or (marked and attendance_exception._own_mark(row['employee'], day, user))), places) if ask else None
        why = rules.why_not(now, hr, allowed, _employed(records.get(row['employee']), day), own,
                            ask and hr_writes.payroll_done(row['employee'], day), ask and _too_old(day))
        entry = entries.get(kept.get('late_entry')) or {}
        if row['late_mark']:
            row['late_mark'].update(status=entry.get('attendance_status'), captured_at=_text(entry.get('captured_at')),
                                    captured_by_name=name_of(entry.get('captured_by')))
        row.update(supervisor_name=name_of(kept.get('supervisor')),
                   settled_by_name=name_of(kept.get('entered_by')) if by_hr else None,
                   settled_at=_text(kept.get('entered_at')) if by_hr else None,
                   reason=(kept.get('reason') or None) if hr and (by_hr or now['waits_for'] == rules.LEAVE) else None,
                   head_told_at=_text(kept.get('head_told_at')), may_enter=why is None, why_not=why)
    return rows


def _hr_people(employees):
    """employee -> their user, for the records of HR people under any account of theirs (`same_human`); an HR Head's
    account counts first."""
    from erpnext_drive_integrations.custom_hr import teams, work_from_home
    from erpnext_drive_integrations.custom_hr.access import HR_ROLES
    users = set(frappe.get_all('Has Role', filters={'parenttype': 'User', 'role': ['in', sorted(HR_ROLES)]}, pluck='parent',
                               limit=0)) - {'Administrator', 'Guest'}
    users = frappe.get_all('User', filters={'name': ['in', sorted(users)], 'enabled': 1}, pluck='name', limit=0) if users else []
    heads, out = set(teams.hr_heads()), {}
    for person in sorted(users, key=lambda each: (each in heads, each)):
        out.update(dict.fromkeys(work_from_home.own_among(person, employees), person))
    return out


def _another_hr(user, site, hr_person, mine, places):
    """`closing_rules.another_hr` for this site: the HR Heads and its HR Execs, without the project managers. `places`
    keeps them for the next row of the same site."""
    from erpnext_drive_integrations.custom_hr import teams
    if not mine and not hr_person:
        return None
    if site not in places:
        heads = {head for head in teams.hr_heads() if _in(_place(head)[1], site)}
        places[site] = heads, heads | {each for each in attendance_exception._hr_execs(site) if _in(_place(each)[1], site)}
    return rules.another_hr(user, mine, hr_person, *places[site])


def _employed(record, day):
    if not record:
        return False
    joined, left = record.get('date_of_joining'), record.get('relieving_date')
    return rules.employed_on(day, record.get('status'), getdate(joined) if joined else None, getdate(left) if left else None)


def _marks_somebody(user, days):
    """Whether this person marked, checked or had a capture rejected at all on these days: without it nobody's own-mark
    question is asked one by one."""
    when = {'attendance_date': ['between', [min(days), max(days)]]}
    return bool(frappe.db.exists(ENTRY, {**when, 'captured_by': user}) or frappe.db.exists(ENTRY, {**when, 'verified_by': user})
                or frappe.db.exists(CAPTURE, {**when, 'captured_by': user, 'state': 'Rejected'})
                or frappe.db.exists(service.EARLIER_VERIFIER, {'user': user}))


def answer(name, user):
    """One row as in the list, as it is now."""
    row = frappe.db.get_value(DOCTYPE, name, FIELDS, as_dict=True)
    now = _days_now([row], locked=True)[(row['employee'], getdate(row['attendance_date']))]
    return _finish([_basic(row, now, _labels([row['site']]))], user, _place(user)[1])[0]


# ---------- HR enters the day ----------

NOT_HR = 'Only HR of the site enters attendance here.'


def _locked_row(name, revision, user):
    """The row under its lock, for HR of its site only; one refusal for a missing row and one of another site. The
    person first, then the row, as every path that sends a mark takes them (`late`)."""
    employee = frappe.db.get_value(DOCTYPE, name, 'employee') if isinstance(name, str) and name else None
    if employee:
        frappe.db.sql('SELECT name FROM `tabEmployee` WHERE name=%s FOR UPDATE', (employee,))
    row = service.lock_doc(DOCTYPE, name) if employee else None
    if not row or not _in(_place(user)[1], row.get('site')):
        service.stop(NOT_HR, 'not_allowed', frappe.PermissionError)
    if revision in (None, ''):
        service.stop('Open the list again first.', 'version_needed')
    if str(revision).strip() != str(cint(row.revision)):
        service.stop('This changed meanwhile. Read it again.', 'changed', frappe.TimestampMismatchError)
    return row


def _save(row):
    row.revision = cint(row.revision) + 1
    row.flags.field_service = True
    row.save(ignore_permissions=True)


def enter(name, status=None, reason=None, revision=None, leave_type=None):
    """HR settles one person's day. Present, Half Day and Absent make the day's Attendance as the signed-in person; On
    Leave asks for a leave of that one day, which its approver decides. HR's own entry can be put right the same way until
    payroll. On the phone it is signed over the whole request (`presence.require_signed_decision`)."""
    from erpnext_drive_integrations.custom_hr import hr_writes, presence
    presence.decides(DOCTYPE, name)
    if not _allowed_here():
        service.stop('HR enters this on a computer.', 'computer_only', frappe.PermissionError)
    presence.guard('approve' if _on_phone() else 'submit')
    user = require_user()
    row = _locked_row(name, revision, user)
    if status not in rules.STATUSES:
        service.stop('Choose Present, Half Day, Absent or On Leave.', 'status_unknown')
    if status == rules.ON_LEAVE and not (isinstance(leave_type, str) and leave_type.strip()):
        service.stop('Choose the kind of leave.', 'leave_type_needed')
    if status != rules.ON_LEAVE and leave_type not in (None, ''):
        service.stop('A kind of leave goes only with On Leave.', 'leave_type_not_used')
    reason = reason.strip() if isinstance(reason, str) else ''
    if len(reason) < rules.REASON_MIN:
        service.stop('Say why, in at least 5 characters.', 'reason_needed')
    if len(reason) > rules.REASON_MAX:
        service.stop('Keep the reason under 500 characters.', 'reason_too_long')
    employee, day = row.employee, getdate(row.attendance_date)
    now = _days_now([row.as_dict()], locked=True)[(employee, day)]
    record = frappe.db.get_value('Employee', employee, ['status', 'company', 'date_of_joining', 'relieving_date', 'user_id'],
                                 as_dict=True)
    own = _another_hr(user, row.site, _hr_people([employee]).get(employee), bool(
        hr_writes.own(employee, user) or row.supervisor == user or attendance_exception._own_mark(employee, day, user)), {})
    _refuse(rules.why_not(now, True, True, _employed(record, day), own,
                          hr_writes.payroll_done(employee, day, locked=True)))
    if now['settled_by'] == rules.BY_HR and now['status'] == status:
        service.stop('This day already has this status.', 'already_settled')
    if rules.late_open(row):
        _late_done(row, user)  # put right with the late mark in view
    if status == rules.ON_LEAVE:
        _take_back(row, now)
        _ask_leave(row, leave_type.strip(), reason, user)
    else:
        _record(row, now, status, reason, user, record.get('company'))
    hr_writes.log(user, DOCTYPE, row.name, f'day entered {status}', reason)
    frappe.clear_messages()  # Frappe HR's own hints, for example "No leave record found" at a Half Day
    return hr_writes.answered(answer(row.name, user))


def _refuse(why):
    if why == rules.WAITING:
        service.stop('This day waits for a decision first.', 'waits_for_decision')
    if why == rules.SETTLED:
        service.stop('This day is settled already.', 'already_settled')
    if why == rules.OWN:
        service.stop('Another HR person enters this day.', 'own_record', frappe.PermissionError)
    if why == rules.NOBODY_ELSE:
        service.stop('Nobody else in HR can enter this. Name another HR person.', 'nobody_else', frappe.PermissionError)
    if why == rules.NOT_ACTIVE:
        service.stop('This person did not work here that day.', 'not_active')
    if why == rules.TOO_OLD:
        service.stop('This day is too long ago to be entered here.', 'too_old_to_enter')
    if why == rules.PAID:
        from erpnext_drive_integrations.custom_hr import hr_writes
        hr_writes.stop(hr_writes.PAYROLL_DONE)


def _take_back(row, now):
    """HR's own earlier entry of this day, cancelled so another can take its place."""
    if now['settled_by'] != rules.BY_HR:
        return None
    from erpnext_drive_integrations.custom_hr import hr_writes
    old = frappe.get_doc(ATTENDANCE, row.attendance, for_update=True)
    old.flags.attendance_closing = True
    hr_writes.saved(old.cancel)
    return old.name


def _record(row, now, status, reason, user, company):
    from erpnext_drive_integrations.custom_hr import hr_writes
    draft = frappe.db.get_value(ATTENDANCE, {'employee': row.employee, 'attendance_date': row.attendance_date,
                                             'docstatus': 0}, 'name', for_update=True)
    if draft:
        service.stop('A draft for this day lies in the Attendance list. Submit or delete it first.', 'attendance_exists')
    before = _take_back(row, now)
    day = frappe.get_doc({'doctype': ATTENDANCE, 'employee': row.employee, 'attendance_date': row.attendance_date,
                          'status': status, 'company': company, 'amended_from': before})
    # Past the field-evidence guard on purpose: this row, its list and HR's reason stand in for the mark. Frappe HR's own
    # permissions and rules still decide, and `before_submit_attendance` asks for payroll again.
    day.flags.field_service = day.flags.attendance_closing = True
    hr_writes.saved(day.insert)
    # HR may read these three and nobody may write them by hand (permission level 1), so they go past the form.
    frappe.db.set_value(ATTENDANCE, day.name, {'custom_closing_row': row.name, 'custom_entered_by_hr': user,
                                               'custom_entry_reason': reason}, update_modified=False)
    day.reload()
    day.flags.field_service = day.flags.attendance_closing = True
    hr_writes.saved(day.submit)
    day.reload()
    if day.get('status') != status:
        service.stop(f'The company system saved this day as {day.get("status")}, not {status}, so nothing was changed.',
                     'refused')
    row.attendance, row.leave_application, row.reason, row.entered_status = day.name, None, reason, status
    row.entered_by, row.entered_at, row.state = user, now_datetime(), SETTLED
    _save(row)


def _ask_leave(row, leave_type, reason, user):
    from erpnext_drive_integrations.custom_hr import hr_writes
    asked = hr_writes.ask_leave(user, row.employee, dict(leave_type=leave_type, from_date=str(row.attendance_date),
                                                         to_date=str(row.attendance_date), description=reason), reason)
    row.leave_application, row.attendance, row.reason, row.entered_status = asked['name'], None, reason, rules.ON_LEAVE
    row.entered_by, row.entered_at, row.state = user, now_datetime(), OPEN
    _save(row)


# ---------- a mark that arrives after HR entered the day ----------

def late(doc):
    """An attendance entry that is sent for a day HR has already entered: kept with its photo, place and time, but it
    waits for nobody and makes no second day. HR is told and sees it in the list. True when it was one. Called by every
    path that sends an entry, before it goes to an approver."""
    row = frappe.db.get_value(DOCTYPE, {'day_key': _key(doc.employee, doc.attendance_date)}, ['name', 'leave_application'],
                              as_dict=True)
    if not row:
        return False
    name, asked = row['name'], row.get('leave_application')
    from erpnext_drive_integrations.custom_hr import hr_writes
    days = hr_writes._locked(ATTENDANCE, {'employee': doc.employee, 'attendance_date': doc.attendance_date,
                                          'docstatus': 1}, ['name', 'custom_closing_row', 'leave_application'])
    if not any(day.get('custom_closing_row') == name or (asked and day.get('leave_application') == asked) for day in days):
        return False
    doc.state, doc.review_remarks = 'Cancelled', rules.LATE_REMARK
    service.save(doc)
    row = service.lock_doc(DOCTYPE, name)
    if rules.late_open(row):   # HR sees each one, the first first
        row.late_waiting = '\n'.join([*(row.late_waiting or '').split(), doc.name])
    else:
        _show_late(row, doc.name)
    _save(row)
    _tell(set(_hr_of(row.site)) | {row.entered_by}, rules.LATE_MARK, row.name, row.site,
          rules.late_text(_labels([row.site]).get(row.site) or 'No site', _day_text(row.attendance_date)))
    return True


def _show_late(row, entry):
    row.late_entry, row.late_at = entry, now_datetime()
    row.late_seen_by = row.late_seen_at = row.late_head_told_at = None


def _late_done(row, user):
    """This late mark is seen; the next one of the same day comes in its place."""
    row.late_seen_by, row.late_seen_at = user, now_datetime()
    waiting = (row.late_waiting or '').split()
    if waiting:
        row.late_waiting = '\n'.join(waiting[1:])
        _show_late(row, waiting[0])


def late_seen(name, revision=None):
    """HR has seen the late mark; the day stays as it is. Who and when are kept."""
    user = require_user()
    row = _locked_row(name, revision, user)
    if not rules.late_open(row):
        service.stop('There is no late mark to see.', 'nothing_to_do')
    seen = row.late_entry
    _late_done(row, user)
    _save(row)
    from erpnext_drive_integrations.custom_hr import hr_writes
    hr_writes.log(user, DOCTYPE, row.name, 'late mark seen', f'{seen}: the day stays as entered')
    return answer(row.name, user)


# ---------- a row follows its day ----------

def day_changed(doc, method=None):
    """Attendance, after its submit or cancel, and a leave, after its cancel: the rows of those days look again, and
    after a cancel somebody without a row gets one (`look_at`). Never fails the act it follows; `run` looks again anyway."""
    if doc.flags.get('attendance_closing'):
        return
    where = {'employee': doc.get('employee')}
    first, last = ((doc.get('from_date'), doc.get('to_date')) if doc.doctype == LEAVE
                   else (doc.get('attendance_date'),) * 2)
    where['attendance_date'] = ['between', [first, last]]
    _quietly(lambda: _look_again(frappe.get_all(DOCTYPE, filters=where, fields=FIELDS, limit=0)))
    if cint(doc.docstatus) == 2:
        _quietly(lambda: frappe.enqueue(__name__ + '.look_at', queue='short', enqueue_after_commit=True,
                                        employee=doc.get('employee'), first=str(first), last=str(last)))


def _look_again(rows, paid=False):
    """`paid`: also keeps whether payroll is done for a day that is still missing."""
    from erpnext_drive_integrations.custom_hr import hr_writes
    now = _days_now(rows)
    for row in rows:
        state = SETTLED if now[(row['employee'], getdate(row['attendance_date']))]['state'] == rules.SETTLED else OPEN
        if state != row['state']:
            frappe.db.set_value(DOCTYPE, row['name'], 'state', state)
        if paid and state == OPEN:
            done = cint(hr_writes.payroll_done(row['employee'], row['attendance_date']))
            if done != cint(row.get('paid')):
                frappe.db.set_value(DOCTYPE, row['name'], 'paid', done, update_modified=False)


def _quietly(step):
    """One step under a savepoint: a failure undoes only that step and is written in the Error Log. A database deadlock
    undoes everything, the savepoint too, so going back to it fails and that error goes on up."""
    frappe.db.savepoint('attendance_closing')
    try:
        step()
        return True
    except Exception:  # noqa: BLE001
        frappe.db.rollback(save_point='attendance_closing')
        frappe.log_error(title=FAILED)
        return False


# ---------- telling ----------

def _hr_of(site):
    """Whom a site's list goes to: its HR Execs; without one who works here, or once the site is off, the HR Heads."""
    from erpnext_drive_integrations.custom_hr import teams
    from erpnext_drive_integrations.custom_hr.access import works_here
    if not site or not frappe.db.get_value(SITE, site, 'enabled'):
        return teams.hr_heads()
    return [u for u in attendance_exception._hr_execs(site) if works_here(u)] or teams.hr_heads()


def _tell(people, reason, name, site, text, mark=None):
    people = sorted({p for p in people if p and p not in ('Guest', 'Administrator')})
    for person in people:
        service.notify(person, text, frappe._dict(doctype=DOCTYPE, name=name))
    if attendance_exception._feature('notifications'):
        from erpnext_drive_integrations.notifications import rules as notice_rules
        from erpnext_drive_integrations.notifications import service as notices
        notices.notify(people, notice_rules.INFORM, DOCTYPE, name, reason=reason, state=mark or reason, site=site,
                       text=text)


# ---------- the job ----------

def run():
    """Every 15 minutes: close the days that are due, let the open rows look again, tell the HR Heads. Switched off,
    nothing is listed and nobody is told; the rows stay. The days while it was off are never made up. Each site is
    saved for itself, so one that fails keeps none of the others back."""
    since = frappe.db.get_default(SINCE)
    if setting(rules.SWITCH) != 'yes':
        if since:
            frappe.db.set_default(SINCE, '')
        return
    now = now_datetime()
    if not since:
        since = str(now)
        frappe.db.set_default(SINCE, since)
    since, late, known, from_hour = get_datetime(since), [], {}, int(setting(rules.FROM_HOUR))
    fine = _saved(lambda: known.update(_known())) and _saved(lambda: late.extend(_close_all(now, since, known)))
    _saved(lambda: _not_made(late if fine else None))
    recent = getdate(now) - datetime.timedelta(days=rules.SETTLED_DAYS)
    today, (looked, _bar, reached) = str(getdate(now)), (frappe.db.get_default(LOOKED) or '').partition('|')
    # The daily look runs in the morning too, so whoever it adds to an earlier day is not told of at night. (A leave or
    # an attendance that is cancelled is looked at at once, at any hour: `look_at`.)
    daily = now.hour >= from_hour and (looked != today or bool(reached))
    # The open rows of the last month; once a day all of them.
    rows, where = {}, {'state': OPEN} if daily else {'state': OPEN, 'attendance_date': ['>=', recent]}
    for row in frappe.get_all(DOCTYPE, filters=where, fields=FIELDS, limit=0):
        rows.setdefault(row['site'], []).append(row)
    for there in rows.values():
        _saved(lambda: _look_again(there, paid=daily))  # noqa: B023
    _saved(lambda: _tell_heads(now))   # before the long look, so nothing in it keeps the HR Heads waiting
    if not daily or not known:
        return
    for day in sorted({getdate(row['attendance_date']) for row in frappe.get_all(CLOSING, filters={
            'attendance_date': ['>=', max(recent, getdate(since))]}, fields=['attendance_date'], limit=0)}):
        if looked == today and str(day) <= reached:
            continue   # a run that was stopped goes on where it was
        _saved(lambda: _add_later(day, now, known))  # noqa: B023
        _saved(lambda: frappe.db.set_default(LOOKED, f'{today}|{day}'))  # noqa: B023
    _saved(lambda: frappe.db.set_default(LOOKED, today))


def _saved(step):
    """One step of the job, and its commit: what is done stays, whatever fails after it."""
    done = _quietly(step)
    frappe.db.commit()
    return done


def _not_made(late):
    """The administrators hear of lists that are not made hours after their time (`late`; None: none could be made
    at all), and that it is over."""
    from erpnext_drive_integrations.custom_hr import app_settings
    key, title = 'attendance-closing-late', 'The list of people without attendance was not made'
    if late is None or late:
        frappe.db.set_default(TOLD, '1')
        app_settings.alert(key, title, 'No list could be made. The Error Log says why.' if late is None else
                           f'{len(late)} lists are more than {rules.LATE_HOURS} hours late. The Error Log says why. They are '
                           'made by themselves once the cause is gone.')
    elif frappe.db.get_default(TOLD):
        frappe.db.set_default(TOLD, '')
        app_settings.alert(key, title, 'All lists are made.', state='resolved')


def _known(employee=None):
    """Everything a day's list is made from, read once: the sites with their shifts, the teams with their history, the
    members of each site and the staff records (`employee`: one person's)."""
    from erpnext_drive_integrations.custom_hr import ownership, presence, teams, work_from_home
    out = dict(sites={}, shifts={}, broken=set(), history={}, supervisors={}, members={}, asked={}, exempt={}, owners=set())
    for row in frappe.get_all(SITE, fields=['name', 'site_name', 'day_shift', 'night_shift', 'creation', 'enabled',
                                            'modified'], limit=0):
        out['sites'][row['name']] = row
        row['off'] = None if cint(row['enabled']) else _off_day(row['name'], row['modified'])
        try:
            out['shifts'][row['name']] = service._site_shift_times(row)
        except (*UNREADABLE, frappe.ValidationError):
            out['broken'].add(row['name'])
    who = {'employee': employee} if employee else {}
    for row in frappe.get_all('Field Assignment Event', filters={'scope': 'Ongoing', **who}, fields=[
            'employee', 'site', 'effective_at'], limit=0):
        out['history'].setdefault(row['employee'], []).append((row['effective_at'], row['site']))
    for row in frappe.get_all('Field Worker Assignment', filters=who, fields=['employee', 'site', 'supervisor',
                                                                              'effective_at'], limit=0):
        out['supervisors'][row['employee']] = row['supervisor']
        out['history'].setdefault(row['employee'], []).append((row['effective_at'], row['site']))
    for row in frappe.get_all('Field Site Member', filters={'parenttype': SITE}, fields=['name', 'parent', 'user', 'enabled'],
                              limit=0):
        out['members'].setdefault(row['parent'], {})[row['name']] = (row['user'], row['enabled'])
    for row in frappe.get_all(teams.REQUEST, filters=who, fields=['employee', 'creation'], order_by='creation desc', limit=0):
        out['asked'][row['employee']] = get_datetime(row['creation'])   # the first one stays
    for row in frappe.get_all(presence.EXEMPTION, fields=['user', 'exempt', 'modified'], order_by='exempt asc', limit=0):
        out['exempt'][row['user']] = None if cint(row['exempt']) else getdate(row['modified'])   # None: still exempt
    out['staff'] = frappe.get_all('Employee', filters={'status': ['in', ['Active', 'Left']],
                                                       **({'name': employee} if employee else {})}, fields=[
        'name', 'employee_name', 'status', 'date_of_joining', 'relieving_date', 'user_id', 'creation',
        'custom_field_attendance_required', 'custom_field_initial_site'], limit=0)
    for user in ownership.users():
        out['owners'] |= set(work_from_home.own_among(user, [row['name'] for row in out['staff']]))
    return out


def _open_that_day(site, day):
    """A site switched off since still closes its days until then: people worked there."""
    return bool(site) and bool(cint(site['enabled']) or day <= site['off'])


def _close_all(now, since, known):
    """Closes every site's day that is due; answers the ones that failed and are hours late."""
    hours, from_hour, sites, due, late = int(setting(rules.HOURS)), int(setting(rules.FROM_HOUR)), known['sites'], {}, []
    for name in [*sites, None]:   # None: people without a site
        if name in known['broken']:
            if cint(sites[name]['enabled']):
                late.append(name)
            continue
        first = max(getdate(since), getdate(sites[name]['creation'])) if name else getdate(since)
        closed = {getdate(d) for d in frappe.get_all(CLOSING, filters={
            'site': name if name else ['is', 'not set'], 'attendance_date': ['>=', first]}, pluck='attendance_date', limit=0)}
        for day in rules.days_to_close(now, first, closed, known['shifts'].get(name, []), hours, from_hour):
            if not name or _open_that_day(sites[name], day):
                due.setdefault(day, []).append(name)
    for day in sorted(due):
        people = {}
        _saved(lambda: people.update({'there': _people(day, known)}))  # noqa: B023
        for name in due[day]:
            told = []
            made = 'there' in people and _saved(lambda: told.extend(_close(  # noqa: B023
                name, day, now, [p for p in people['there'].values() if p['site'] == name])))  # noqa: B023
            if not made and now >= rules.closes_at(day, known['shifts'].get(name, []), hours, from_hour) + datetime.timedelta(hours=rules.LATE_HOURS):
                late.append(name)
            if made and told:
                _saved(lambda: _tell_list(name, day, told, sites.get(name)))  # noqa: B023
    return late


def _changes(known, oldest):
    """The saved versions that touch a member list since `oldest`, the newest first: read once for all days of a run."""
    if not known.get('changes') or known['changes'][0] > oldest:
        found = []
        for row in frappe.get_all('Version', filters={'ref_doctype': SITE, 'creation': ['>', oldest],
                                                      'data': ['like', '%"members"%']},
                                  fields=['docname', 'creation', 'data'], order_by='creation desc', limit=0):
            try:
                data = json.loads(row['data'])
            except (TypeError, ValueError):
                data = None
            found.append((row['docname'], get_datetime(row['creation']), data))
        known['changes'] = (oldest, found)
    return known['changes'][1]


def _members(day, known, starts):
    """(who was on each site's member list when its first shift of that day began, by user; who is on it now). From the
    site's own change history, so taking somebody off the list later takes no day away unseen."""
    midnight, then, today = get_datetime(day), {}, {}
    began = {site: starts.get(site) or midnight for site in known['sites']}
    changes = _changes(known, min(began.values())) if began else []
    for site in began:
        rows = known['members'].get(site, {})
        since = [data for name, at, data in changes if name == site and at > began[site]]
        try:
            before = rules.members_then(rows, since, lambda user: bool(frappe.db.exists('User', user)))
        except UNREADABLE:   # one history that cannot be read: never the other sites' lists
            frappe.log_error(title=FAILED)
            before = rules.members_any(rows, since)
        for out, users in ((then, before), (today, rules.members_then(rows, ()))):
            for user in users:
                out.setdefault(user, set()).add(site)
    return then, today


def _off_day(name, modified):
    """The day a site was switched off, from its change history; without one, its last change."""
    for row in frappe.get_all('Version', filters={'ref_doctype': SITE, 'docname': name, 'data': ['like', '%"enabled"%']},
                              fields=['creation', 'data'], order_by='creation desc', limit=0):
        try:
            if any(each[0] == 'enabled' and not int(each[2] or 0) for each in json.loads(row['data']).get('changed') or ()):
                return getdate(row['creation'])
        except (*UNREADABLE, IndexError):
            continue
    return getdate(modified)


def _people(day, known, later=False):
    """Everybody who should have worked that day, with the one site it counts for: field workers by their team (or the
    first site on their record until it is approved), and those who check themselves in by their site's member list as
    it stood when the first shift began (as it is now for a person entered since). Not the owner, nor a promoter who
    needs no check-in. A record that cannot be read puts its person on the list: nobody is left out unseen. `later`: a
    day that is closed already, where nobody is listed for the time before they came under the closing."""
    history, out = known['history'], {}
    starts = {name: rules.day_starts(day, times) for name, times in known['shifts'].items()}
    then, today = _members(day, known, starts)
    for row in known['staff']:
        name, user, site = row['name'], row.get('user_id'), row.get('custom_field_initial_site')
        try:
            if not _employed(row, day):
                continue
            new = rules.new_then(day, get_datetime(row['creation']),
                                 getdate(row['date_of_joining']) if row.get('date_of_joining') else None)
            if name in history or cint(row.get('custom_field_attendance_required')):
                came = [get_datetime(at) for at, _site in history.get(name, ()) if at]
                came += [known['asked'][name]] if name in known['asked'] else []
                if later and not new and not (came and min(came).date() <= day):
                    continue
                site = rules.site_on(day, [(get_datetime(at), where) for at, where in history.get(name, ())], starts, site)
            elif user in then or user in today:
                ended = known['exempt'].get(user, day)
                if ended is None or (later and ended > day):
                    continue
                there = then.get(user, set()) | (today.get(user, set()) if new else set())
                there = {each for each in there if _open_that_day(known['sites'].get(each), day)}
                if not there:
                    continue
                site = _member_site(name, there, day)
            else:
                continue
            if name in known['owners']:
                continue
        except UNREADABLE:
            frappe.log_error(title=FAILED)
        out[name] = dict(employee=name, employee_name=row['employee_name'], supervisor=known['supervisors'].get(name),
                         site=site if _open_that_day(known['sites'].get(site), day) else None)
    return out


def _member_site(employee, sites, day):
    """Somebody who checks in at several sites counts for the one of their last check-in, else the first by name."""
    if len(sites) == 1:
        return next(iter(sites))
    last = frappe.get_all(ENTRY, filters={'employee': employee, 'site': ['in', sorted(sites)],
                                          'attendance_date': ['<=', day]}, pluck='site',
                          order_by='attendance_date desc, creation desc', limit=1)
    return last[0] if last else sorted(sites)[0]


def _close(site, day, now, people):
    """One site's day: the closing itself, once (`closing_key`), and a row for each person who is missing or waits;
    answers the new rows."""
    names, missing, waiting = _add_rows(people, day, now)
    off = days_off(frappe.db.get_value(SITE, site, 'company') if site else None, day, now)
    closing = frappe.get_doc(dict(doctype=CLOSING, closing_key=f'{site or "-"}|{day}', site=site, attendance_date=day,
                                  closed_at=now, missing=missing, waiting=waiting,
                                  head_due_at=rules.head_told_from(day, now, int(setting(rules.HEAD_HOUR)), off)))
    closing.flags.field_service = True
    closing.insert(ignore_permissions=True)
    return names


def _add_rows(people, day, now, unpaid=False):
    """(the new rows, how many are missing, how many wait). `unpaid`: leaves out who is paid for that day already."""
    from erpnext_drive_integrations.custom_hr import app_settings, hr_writes
    people = [dict(person, attendance_date=day) for person in people]
    found, names, counts, without = _days_now(people), [], {rules.MISSING: 0, rules.WAITING: 0}, 0
    for person in sorted(people, key=lambda each: each['employee_name'] or ''):
        state, key = found[(person['employee'], day)]['state'], _key(person['employee'], day)
        if state == rules.SETTLED or (unpaid and hr_writes.payroll_done(person['employee'], day)):
            continue
        counts[state] += 1
        without += state == rules.MISSING and not _holiday_list(person['employee'], day)
        if frappe.db.exists(DOCTYPE, {'day_key': key}):
            continue
        row = frappe.get_doc(dict(doctype=DOCTYPE, day_key=key, state=OPEN, closed_at=now, revision=1, **person))
        row.flags.field_service = True
        names.append(row.insert(ignore_permissions=True).name)
    if without:
        app_settings.alert('attendance-closing-holiday-list', 'People without a holiday list',
                           f'{without} people on an attendance list have no holiday list, so every day counts as a '
                           'working day for them. Set one on the company or the employee.')
    return names, counts[rules.MISSING], counts[rules.WAITING]


def _add_later(day, now, known):
    """A day that is closed already, looked at again: a leave or an attendance cancelled since, a person or a team
    entered late. Who has nothing now gets a row, HR is told, and the HR Heads' hour comes again."""
    closed = {row['site'] or None: row['name'] for row in frappe.get_all(CLOSING, filters={'attendance_date': day}, fields=[
        'name', 'site'], limit=0)}
    there = set(frappe.get_all(DOCTYPE, filters={'attendance_date': day}, pluck='employee', limit=0))
    people = {}
    for person in _people(day, known, later=True).values():
        if person['site'] and getdate(known['sites'][person['site']]['creation']) > day:
            person['site'] = None   # made since: it never closes that day itself
        if person['employee'] not in there and person['site'] in closed:
            people.setdefault(person['site'], []).append(person)
    for site, missing in people.items():
        names = _add_rows(missing, day, now, unpaid=True)[0]
        if names:
            off = days_off(frappe.db.get_value(SITE, site, 'company') if site else None, day, now)
            frappe.db.set_value(CLOSING, closed[site], {
                'head_told_at': None, 'head_due_at': rules.head_told_from(day, now, int(setting(rules.HEAD_HOUR)), off)},
                update_modified=False)
            _tell_list(site, day, names, known['sites'].get(site))


def look_at(employee, first, last):
    """One person's days after a cancel (`day_changed`), once everything of that request is saved."""
    since = frappe.db.get_default(SINCE)
    if setting(rules.SWITCH) != 'yes' or not since:
        return
    now = now_datetime()
    day = max(getdate(first), getdate(since), getdate(now) - datetime.timedelta(days=rules.SETTLED_DAYS))
    known = _known(employee)
    while day <= min(getdate(last), getdate(now)):
        _saved(lambda: _add_later(day, now, known))  # noqa: B023
        day += datetime.timedelta(days=1)


def _tell_list(site, day, names, record):
    """HR and the project managers of the site: how many are missing and how many wait now."""
    from erpnext_drive_integrations.custom_hr import teams
    rows = frappe.get_all(DOCTYPE, filters={'attendance_date': day, 'state': OPEN,
                                            'site': site if site else ['is', 'not set']}, fields=FIELDS, limit=0)
    states = [now['state'] for now in _days_now(rows).values()]
    _tell(set(_hr_of(site)) | set(teams.site_project_managers(site)), rules.LIST, names[0], site,
          rules.list_text((record or {}).get('site_name') or site or 'No site', _day_text(day),
                          states.count(rules.MISSING), states.count(rules.WAITING)))


def _tell_heads(now):
    """The HR Heads, once: what is still open at their hour of the next day, one notice a site and day; and a late mark
    nobody has seen by their hour of the day after it came."""
    from erpnext_drive_integrations.custom_hr import teams
    heads = teams.hr_heads()
    if not heads:
        return
    hour = int(setting(rules.HEAD_HOUR))

    def still_open(closing):
        rows = frappe.get_all(DOCTYPE, filters={
            'attendance_date': closing['attendance_date'], 'state': OPEN,
            'site': closing['site'] if closing['site'] else ['is', 'not set']}, pluck='name', order_by='employee_name asc',
            limit=0)
        if rows:
            label = _labels([closing['site']]).get(closing['site']) or 'No site'
            _tell(heads, rules.OPEN, rows[0], closing['site'],
                  rules.open_text(label, _day_text(closing['attendance_date']), len(rows)))
            for name in rows:
                frappe.db.set_value(DOCTYPE, name, 'head_told_at', now, update_modified=False)
        frappe.db.set_value(CLOSING, closing['name'], 'head_told_at', now, update_modified=False)

    def unseen(row):
        label = _labels([row['site']]).get(row['site']) or 'No site'
        _tell(heads, rules.LATE_MARK, row['name'], row['site'],
              rules.late_text(label, _day_text(row['attendance_date'])), mark='closing_late_unseen')
        frappe.db.set_value(DOCTYPE, row['name'], 'late_head_told_at', now, update_modified=False)

    for closing in frappe.get_all(CLOSING, filters={'head_told_at': ['is', 'not set'], 'head_due_at': ['<=', now]},
                                  fields=['name', 'site', 'attendance_date'], limit=0):
        _quietly(lambda: still_open(closing))  # noqa: B023
    for row in frappe.get_all(DOCTYPE, filters={'late_entry': ['is', 'set'], 'late_seen_at': ['is', 'not set'],
                                                'late_head_told_at': ['is', 'not set']},
                              fields=['name', 'site', 'attendance_date', 'late_at'], limit=0):
        at = get_datetime(row['late_at'])
        off = days_off(frappe.db.get_value(SITE, row['site'], 'company') if row['site'] else None, at)
        if rules.head_told_from(at.date(), at, hour, off) <= now:
            _quietly(lambda: unseen(row))  # noqa: B023
