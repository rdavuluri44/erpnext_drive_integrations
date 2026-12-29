"""The daily attendance closing (P416; owner, 29 December 2026). The rules are in `closing_rules.py`; the guide is
`docs/guides/field-attendance.md`, the SOP `docs/sop/daily-attendance-closing.md`.

`attendance_closing_hours` after a site's last shift ends, `run` (every 15 minutes) lists everybody who should have
worked that day and has no attendance, one **Field Missing Attendance** per person and day; approved leave, holidays and
days off are left out. HR settles each one the next day (`enter`), with a reason, until payroll; a project manager only
looks. The machine marks nobody absent. What a person's day is now is read again at every look, so a row follows a mark
that is approved, a leave that is decided and a day HR cancels. A mark that arrives after HR entered the day (`late`) is
kept as evidence and changes nothing by itself.

The day HR enters is Frappe HR's own Attendance, made as the signed-in person; On Leave asks for a leave, because only an
approved leave makes that day (owner, 22 December 2026). Each says by whom, why and from which row.

Refusal codes: `not_allowed`, `day_invalid`, `state_unknown`, `paging_invalid`, `version_needed`, `changed`,
`computer_only`, `waits_for_decision`, `already_settled`, `own_record`, `not_active`, `payroll_done`, `status_unknown`,
`leave_type_needed`, `leave_type_not_used`, `reason_needed`, `reason_too_long`, `attendance_exists`, `nothing_to_do`,
`you_are_their_approver`, `refused`."""
import datetime

import frappe
from frappe.utils import cint, get_datetime, getdate, now_datetime

from erpnext_drive_integrations.custom_hr import attendance_exception, closing_rules as rules, service
from erpnext_drive_integrations.custom_hr.access import require_user

DOCTYPE, CLOSING = rules.DOCTYPE, rules.CLOSING
ENTRY, CAPTURE, ATTENDANCE, LEAVE, SITE = ('Field Attendance Entry', 'Field Face Capture', 'Attendance',
                                           'Leave Application', 'Field Site')
SINCE = 'attendance_closing_since'   # the moment the closing was last switched on (Frappe's default values)
FAILED = 'Attendance closing: a step was left out'
FIELDS = ['name', 'employee', 'employee_name', 'site', 'supervisor', 'attendance_date', 'revision', 'attendance',
          'reason', 'entered_by', 'entered_at', 'head_told_at', 'late_entry', 'late_at', 'late_seen_by', 'late_seen_at',
          'closed_at', 'state']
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
    entered = {(row['employee'], getdate(row['attendance_date'])): row.get('attendance') for row in rows}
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
    out, offs = {}, {}
    for key, by_hr in entered.items():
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
        if key in captured:
            waits = rules.FACE_CHECK
        for entry in entries.get(key, ()):
            waits = rules.entry_waits(entry['state'], cint(entry.get('hr_confirmation_required'))) or waits
        off = not attendance and not leave and not waits and _day_off(employee, day, offs)
        out[key] = rules.judge(attendance, by_hr, leave, waits, off)
    return out


def _holiday_list(employee, day):
    from erpnext.setup.doctype.employee.employee import get_holiday_list_for_employee
    return get_holiday_list_for_employee(employee, raise_exception=False, as_on=day)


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
    now, labels = _days_now(found), _labels(row['site'] for row in found)
    rows = [_basic(row, now[(row['employee'], getdate(row['attendance_date']))], labels) for row in found]
    rows = sorted((row for row in rows if rules.shown(row['state'], state, rules.late_open(row['_row']))),
                  key=rules.sort_key)
    days = rules.summaries(rows)
    is_hr = hr_at is None or bool(hr_at)
    return {'days': days, 'rows': _finish(rows[start:start + limit], user, hr_at), 'more': len(rows) > start + limit,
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
        'name', 'status', 'date_of_joining', 'relieving_date'], limit=0)}
    marked, allowed = _marks_somebody(user, [row['day'] for row in rows]), _allowed_here()
    late = [row['_row']['late_entry'] for row in rows if row['late_mark']]
    entries = {row['name']: row for row in frappe.get_all(ENTRY, filters={'name': ['in', late]}, fields=[
        'name', 'attendance_status', 'captured_at', 'captured_by'], limit=0)} if late else {}
    for row in rows:
        kept, now, day = row.pop('_row'), row.pop('_now'), getdate(row['day'])
        row.pop('closed_at')
        hr, by_hr = _in(hr_at, row['site']), now['settled_by'] == rules.BY_HR
        ask = hr and (now['state'] == rules.MISSING or by_hr)
        own = ask and (row['employee'] in mine or (marked and attendance_exception._own_mark(row['employee'], day, user)))
        why = rules.why_not(now, hr, allowed, _employed(records.get(row['employee']), day), own,
                            ask and hr_writes.payroll_done(row['employee'], day))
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
    """The row under its lock, for HR of its site only; one refusal for a missing row and one of another site."""
    row = service.lock_doc(DOCTYPE, name) if isinstance(name, str) and name and frappe.db.exists(DOCTYPE, name) else None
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
    frappe.db.sql('SELECT name FROM `tabEmployee` WHERE name=%s FOR UPDATE', (employee,))
    now = _days_now([row], locked=True)[(employee, day)]
    record = frappe.db.get_value('Employee', employee, ['status', 'company', 'date_of_joining', 'relieving_date'],
                                 as_dict=True)
    own = hr_writes.own(employee, user) or attendance_exception._own_mark(employee, day, user)
    _refuse(rules.why_not(now, True, True, _employed(record, day), own,
                          hr_writes.payroll_done(employee, day, locked=True)))
    if now['settled_by'] == rules.BY_HR and now['status'] == status:
        service.stop('This day already has this status.', 'already_settled')
    if rules.late_open(row):
        row.late_seen_by, row.late_seen_at = user, now_datetime()  # put right with the late mark in view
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
        attendance_exception.refuse_own_mark()
    if why == rules.NOT_ACTIVE:
        service.stop('This person did not work here that day.', 'not_active')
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
                          'status': status, 'company': company, 'amended_from': before, 'custom_closing_row': row.name,
                          'custom_entered_by_hr': user, 'custom_entry_reason': reason})
    # Past the field-evidence guard on purpose: this row, its list and HR's reason stand in for the mark. Frappe HR's own
    # permissions and rules still decide, and `before_submit_attendance` asks for payroll again.
    day.flags.field_service = day.flags.attendance_closing = True
    hr_writes.saved(day.insert)
    hr_writes.saved(day.submit)
    day.reload()
    if day.get('status') != status:
        service.stop(f'The company system saved this day as {day.get("status")}, not {status}, so nothing was changed.',
                     'refused')
    row.attendance, row.leave_application, row.reason = day.name, None, reason
    row.entered_by, row.entered_at, row.state = user, now_datetime(), SETTLED
    _save(row)


def _ask_leave(row, leave_type, reason, user):
    from erpnext_drive_integrations.custom_hr import hr_writes
    asked = hr_writes.ask_leave(user, row.employee, dict(leave_type=leave_type, from_date=str(row.attendance_date),
                                                         to_date=str(row.attendance_date), description=reason), reason)
    row.leave_application, row.attendance, row.reason = asked['name'], None, reason
    row.entered_by, row.entered_at, row.state = user, now_datetime(), OPEN
    _save(row)


# ---------- a mark that arrives after HR entered the day ----------

def late(doc):
    """An attendance entry that is sent for a day HR has already entered: kept with its photo, place and time, but it
    waits for nobody and makes no second day. HR is told and sees it in the list. True when it was one. Called by every
    path that sends an entry, before it goes to an approver."""
    name = frappe.db.get_value(DOCTYPE, {'day_key': _key(doc.employee, doc.attendance_date)}, 'name', for_update=True)
    if not name:
        return False
    from erpnext_drive_integrations.custom_hr import hr_writes
    days = hr_writes._locked(ATTENDANCE, {'employee': doc.employee, 'attendance_date': doc.attendance_date,
                                          'docstatus': 1}, ['name', 'custom_closing_row'])
    if not any(day.get('custom_closing_row') == name for day in days):
        return False
    doc.state, doc.review_remarks = 'Cancelled', rules.LATE_REMARK
    service.save(doc)
    row = service.lock_doc(DOCTYPE, name)
    row.late_entry, row.late_at = doc.name, now_datetime()
    row.late_seen_by = row.late_seen_at = row.late_head_told_at = None
    _save(row)
    _tell(set(_hr_of(row.site)) | {row.entered_by}, rules.LATE_MARK, row.name, row.site,
          rules.late_text(_labels([row.site]).get(row.site) or 'No site', _day_text(row.attendance_date)))
    return True


def late_seen(name, revision=None):
    """HR has seen the late mark; the day stays as it is. Who and when are kept."""
    user = require_user()
    row = _locked_row(name, revision, user)
    if not rules.late_open(row):
        service.stop('There is no late mark to see.', 'nothing_to_do')
    row.late_seen_by, row.late_seen_at = user, now_datetime()
    _save(row)
    from erpnext_drive_integrations.custom_hr import hr_writes
    hr_writes.log(user, DOCTYPE, row.name, 'late mark seen', 'the day stays as entered')
    return answer(row.name, user)


# ---------- a row follows its day ----------

def day_changed(doc, method=None):
    """Attendance, after its submit or cancel, and a leave, after its cancel: the rows of those days look again. Never
    fails the act it follows; `run` looks at the open rows again anyway."""
    if doc.flags.get('attendance_closing'):
        return
    where = {'employee': doc.get('employee')}
    if doc.doctype == LEAVE:
        where['attendance_date'] = ['between', [doc.get('from_date'), doc.get('to_date')]]
    else:
        where['attendance_date'] = doc.get('attendance_date')
    _quietly(lambda: _look_again(frappe.get_all(DOCTYPE, filters=where, fields=FIELDS, limit=0)))


def _look_again(rows):
    now = _days_now(rows)
    for row in rows:
        state = SETTLED if now[(row['employee'], getdate(row['attendance_date']))]['state'] == rules.SETTLED else OPEN
        if state != row['state']:
            frappe.db.set_value(DOCTYPE, row['name'], 'state', state)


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
    """Whom a site's list goes to: its HR Execs; without one who works here, the HR Heads."""
    from erpnext_drive_integrations.custom_hr import teams
    from erpnext_drive_integrations.custom_hr.access import works_here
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
    nothing is listed and nobody is told; the rows stay. The days while it was off are never made up."""
    since = frappe.db.get_default(SINCE)
    if setting(rules.SWITCH) != 'yes':
        if since:
            frappe.db.set_default(SINCE, '')
        return
    now = now_datetime()
    if not since:
        since = str(now)
        frappe.db.set_default(SINCE, since)
    _close_all(now, get_datetime(since))
    _quietly(lambda: _look_again(frappe.get_all(DOCTYPE, filters={'state': OPEN}, fields=FIELDS, limit=0)))
    _tell_heads(now)


def _close_all(now, since):
    hours = int(setting(rules.HOURS))
    sites = {row['name']: row for row in frappe.get_all(SITE, filters={'enabled': 1}, fields=[
        'name', 'site_name', 'day_shift', 'night_shift', 'creation'], limit=0)}
    shifts = {name: service._site_shift_times(row) for name, row in sites.items()}
    due = {}
    for name in [*sites, None]:   # None: people without a site
        first = max(getdate(since), getdate(sites[name]['creation'])) if name else getdate(since)
        closed = {getdate(d) for d in frappe.get_all(CLOSING, filters={
            'site': name if name else ['is', 'not set'], 'attendance_date': ['>=', first]}, pluck='attendance_date', limit=0)}
        for day in rules.days_to_close(now, first, closed, shifts.get(name, []), hours):
            due.setdefault(day, []).append(name)
    for day in sorted(due):
        people = {}
        if not _quietly(lambda: people.update(_people(day, sites, shifts))):  # noqa: B023
            continue
        for name in due[day]:
            there = [person for person in people.values() if person['site'] == name]
            _quietly(lambda: _close(name, day, now, there, sites.get(name)))  # noqa: B023


def _people(day, sites, shifts):
    """Everybody who should have worked that day, with the one site it counts for: field workers by their team (or the
    first site on their record until it is approved), and those who check themselves in by their site's member list.
    Not the owner, nor a promoter who needs no check-in."""
    from erpnext_drive_integrations.custom_hr import hr_writes, ownership, presence
    history, supervisors, members = {}, {}, {}
    for row in frappe.get_all('Field Assignment Event', filters={'scope': 'Ongoing'}, fields=[
            'employee', 'site', 'effective_at'], limit=0):
        history.setdefault(row['employee'], []).append((get_datetime(row['effective_at']), row['site']))
    for row in frappe.get_all('Field Worker Assignment', fields=['employee', 'site', 'supervisor', 'effective_at'], limit=0):
        supervisors[row['employee']] = row['supervisor']
        history.setdefault(row['employee'], []).append((get_datetime(row['effective_at']), row['site']))
    for row in frappe.get_all('Field Site Member', filters={'parenttype': SITE, 'enabled': 1}, fields=['parent', 'user'],
                              limit=0):
        if row['parent'] in sites:
            members.setdefault(row['user'], set()).add(row['parent'])
    starts, owners, out = {n: rules.day_starts(day, times) for n, times in shifts.items()}, ownership.users(), {}
    for row in frappe.get_all('Employee', filters={'status': ['in', ['Active', 'Left']]}, fields=[
            'name', 'employee_name', 'status', 'date_of_joining', 'relieving_date', 'user_id',
            'custom_field_attendance_required', 'custom_field_initial_site'], limit=0):
        name, user = row['name'], row.get('user_id')
        if not _employed(row, day):
            continue
        if name in history or cint(row.get('custom_field_attendance_required')):
            site = rules.site_on(day, history.get(name, ()), starts, row.get('custom_field_initial_site'))
        elif user in members and not presence.exempt(user):
            site = _member_site(name, members[user], day)
        else:
            continue
        if owners and hr_writes.owners_record(name):
            continue
        out[name] = dict(employee=name, employee_name=row['employee_name'], site=site, supervisor=supervisors.get(name))
    return out


def _member_site(employee, sites, day):
    """Somebody who checks in at several sites counts for the one of their last check-in, else the first by name."""
    if len(sites) == 1:
        return next(iter(sites))
    last = frappe.get_all(ENTRY, filters={'employee': employee, 'site': ['in', sorted(sites)],
                                          'attendance_date': ['<=', day]}, pluck='site',
                          order_by='attendance_date desc, creation desc', limit=1)
    return last[0] if last else sorted(sites)[0]


def _close(site, day, now, people, record):
    """One site's day: the closing itself, once (`closing_key`), a row for each person who is missing or waits, and
    one notice to HR and the project managers."""
    people = [dict(person, attendance_date=day) for person in people]
    found = _days_now(people)
    listed = [(person, found[(person['employee'], day)]['state']) for person in people]
    listed = sorted(((p, s) for p, s in listed if s != rules.SETTLED), key=lambda item: item[0]['employee_name'] or '')
    missing = [person for person, state in listed if state == rules.MISSING]
    closing = frappe.get_doc(dict(doctype=CLOSING, closing_key=f'{site or "-"}|{day}', site=site, attendance_date=day,
                                  closed_at=now, missing=len(missing), waiting=len(listed) - len(missing),
                                  head_due_at=rules.head_told_from(day, now, int(setting(rules.HEAD_HOUR)))))
    closing.flags.field_service = True
    closing.insert(ignore_permissions=True)
    names = []
    for person, _state in listed:
        key = _key(person['employee'], day)
        if frappe.db.exists(DOCTYPE, {'day_key': key}):
            continue
        row = frappe.get_doc(dict(doctype=DOCTYPE, day_key=key, state=OPEN, closed_at=now, revision=1, **person))
        row.flags.field_service = True
        names.append(row.insert(ignore_permissions=True).name)
    without = sum(not _holiday_list(person['employee'], day) for person in missing)
    if without:
        from erpnext_drive_integrations.custom_hr import app_settings
        app_settings.alert('attendance-closing-holiday-list', 'People without a holiday list',
                           f'{without} people on an attendance list have no holiday list, so every day counts as a '
                           'working day for them. Set one on the company or the employee.')
    if not names:
        return
    from erpnext_drive_integrations.custom_hr import teams
    _tell(set(_hr_of(site)) | set(teams.site_project_managers(site)), rules.LIST, names[0], site,
          rules.list_text((record or {}).get('site_name') or site or 'No site', _day_text(day), closing.missing,
                          closing.waiting))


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
        if rules.head_told_from(at.date(), at, hour) <= now:
            _quietly(lambda: unseen(row))  # noqa: B023
