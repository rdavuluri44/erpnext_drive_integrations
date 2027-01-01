"""Nobody under 18 (P421; owner, 31 December 2026).

Who is under 18 by the date of birth on the employee record is not registered, gets no face and is not approved. The server
alone decides, by its own date; 18 is fixed here and no setting lowers it. Without a date of birth the same is refused, with
its own code. We store nothing about a refusal (Frappe's own Data Import keeps the message of a refused row in its log). People already on record: `age_list.py`; their attendance goes on, so neither
code belongs to a check-in, a check-out or a mark.
"""
import re
from datetime import date, datetime

import frappe

ADULT = 18
UNDER_18, NO_DATE = 'under_18', 'birth_date_missing'
CODES = (UNDER_18, NO_DATE)
REGISTER, FACE, APPROVE = 'register', 'face', 'approve'
TEXTS = {REGISTER: "Under 18: can't be registered.", FACE: 'Under 18: no face can be added.', APPROVE: "Under 18: can't be approved."}
NO_DATE_TEXT = 'Enter the date of birth first.'


def day(value):
    """A date from what a record, a form or a test holds; None when there is none or it cannot be read."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value or '').strip()[:10])
    except ValueError:
        return None


def adult_from(born):
    """The 18th birthday; for somebody born on 29 February, 1 March when that year has no 29 February."""
    try:
        return born.replace(year=born.year + ADULT)
    except ValueError:
        return date(born.year + ADULT, 3, 1)


def old_enough(date_of_birth, on_day):
    """True, False, or None when the date of birth is not known."""
    born = day(date_of_birth)
    return None if born is None else adult_from(born) <= day(on_day)


def today():
    """The server's day in the site's time zone, never the phone's."""
    from frappe.utils import nowdate
    return nowdate()


def problem(date_of_birth):
    """The refusal code for this date of birth today, or None."""
    fine = old_enough(date_of_birth, today())
    return None if fine else NO_DATE if fine is None else UNDER_18


def refuse(code, what, who=''):
    response = getattr(getattr(frappe, 'local', None), 'response', None)
    if isinstance(response, dict):
        response['code'] = code
    frappe.throw((f'{who}: ' if who else '') + (NO_DATE_TEXT if code == NO_DATE else TEXTS[what]))


def check(employee, what, who=''):
    """Refuses this employee, by the date of birth on the record as it is now."""
    code = problem(frappe.db.get_value('Employee', employee, 'date_of_birth'))
    if code:
        refuse(code, what, who)


def check_record(doc):
    """An employee record being saved (form, import, any call): a new one, another date of birth, or one that becomes Active.
    Anything else about a person already on record can still be saved, so they can be set to Left."""
    before = None if doc.is_new() else frappe.db.get_value('Employee', doc.name, ['date_of_birth', 'status'], as_dict=True)
    if before and day(before.date_of_birth) == day(doc.get('date_of_birth')) and (doc.status != 'Active' or before.status == 'Active'):
        return
    code = problem(doc.get('date_of_birth'))
    if code:
        refuse(code, REGISTER)


def check_selection(workers, user):
    """People chosen together for a first team. The answer of the call has one request per worker and no place for a refusal, and the
    phone app reads it as it is: so the selection is refused as a whole, naming everybody it is about whose record `user` may open and
    counting the others."""
    found = [(worker, problem(frappe.db.get_value('Employee', worker.name, 'date_of_birth'))) for worker in workers]
    for code in CODES:
        people = [worker for worker, got in found if got == code]
        if people:
            names = [w.employee_name or w.name for w in people if frappe.has_permission('Employee', 'read', doc=w.name, user=user)]
            hidden = len(people) - len(names)
            counted = [f'{hidden}{" more" if names else ""} {"person" if hidden == 1 else "people"}'] if hidden else []
            refuse(code, APPROVE, ', '.join(names + counted))


def check_members(before, after):
    """People who newly join a site by its member list. Who has no employee record here (an outside person) has no date of
    birth with us and is not covered."""
    had = {row.user for row in before if row.enabled}
    for user in sorted({row.user for row in after if row.enabled} - had):
        employee = frappe.db.get_value('Employee', {'user_id': user, 'status': 'Active'}, 'name')
        if employee:
            check(employee, APPROVE, user)


def app_knows():
    """Whether the caller understands the two codes. Every web page does. The phone app asks for a team again and again after
    a code it does not know, so its request is taken, and refused at the decision, until the site config
    `mobile_age_codes_from_version` (number.number.number) names the first app version that knows them; not set: none does."""
    from erpnext_drive_integrations.custom_hr import handshake
    version = handshake.app_version()
    if version is None:
        return True
    first, mine = (re.match(r'(\d{1,4})\.(\d{1,4})\.(\d{1,4})' + end, str(text or '').strip())
                   for end, text in (('$', frappe.conf.get('mobile_age_codes_from_version')), (r'(?!\d)', version)))
    return bool(first and mine and [int(n) for n in mine.groups()] >= [int(n) for n in first.groups()])
