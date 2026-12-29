"""Who is an outside reader, and until when (P409). The one answer for the ERP and for the sign-in (portal/sso.py, portal/browser_block.py).

An account that was once made for this stays an outside reader until an administrator releases it (service.release): after the end it still answers here, with `runs` False. So an
account whose period is over never turns into an ordinary one. The end counts by the real clock at each request, whether or not a job ran.
"""
import time

import frappe

from erpnext_drive_integrations.outside_access import rules

CACHE = 'p409:outside-readers'
CACHE_SECONDS = 60


class NotKnown(Exception):
    """The record cannot be read: no exception, no sign-in and no page for an account that may be an outside reader."""


def clock():
    return int(time.time())


def forget(*_):
    """After a change, and once more when it is stored: a request in between may have kept the old list."""
    frappe.cache.delete_value(CACHE)
    frappe.db.after_commit.add(lambda: frappe.cache.delete_value(CACHE))


def everybody():
    """{account in small letters: [their accesses]}, from the cache of a minute at most."""
    found = frappe.cache.get_value(CACHE)
    if isinstance(found, dict):
        return found
    if not frappe.db.table_exists(rules.CASE):
        return {}               # before the migrate that brings the record: there is no such account
    cases = {row['name']: row for row in frappe.get_all(rules.CASE, filters={'state': ['in', [rules.APPROVED, rules.STOPPED, rules.ENDED]]},
                                                         fields=['name', 'state', 'starts', 'ends', 'reads_on'])}
    found = {}
    for row in frappe.get_all(rules.PERSON, filters={'parenttype': rules.CASE, 'released': 0}, fields=['parent', 'user']):
        case = cases.get(row['parent'])
        if case:
            found.setdefault(str(row['user']).lower(), []).append(
                {'case': case['name'], 'starts': int(case['starts'] or 0), 'ends': int(case['ends'] or 0), 'on': case['state'] == rules.APPROVED,
                 'ways': rules.READS_ON.get(case['reads_on']) or ['laptop']})
    frappe.cache.set_value(CACHE, found, expires_in_sec=CACHE_SECONDS)
    return found


def reader(user):
    """None: an ordinary account. Else {user, case, starts, ends, runs, ways, session_hours}: the access that runs now, else the next one that
    is approved, else the last. Raises NotKnown when it cannot be told."""
    if not user or user in ('Guest', 'Administrator'):
        return None
    try:
        mine = everybody().get(str(user).lower())
        if not mine:
            # The role without a record: an account that was tampered with. It opens nothing.
            if rules.ROLE in _roles(user):
                return {'user': user, 'case': None, 'starts': 0, 'ends': 0, 'runs': False, 'session_hours': 0, 'ways': []}
            return None
        now = clock()
        runs = [each for each in mine if each['on'] and each['starts'] <= now < each['ends']]
        coming = [each for each in mine if each['on'] and now < each['starts']]
        one = runs[0] if runs else min(coming, key=lambda each: each['starts']) if coming else max(mine, key=lambda each: each['ends'])
        return {'user': user, 'case': one['case'], 'starts': one['starts'], 'ends': one['ends'], 'runs': bool(runs), 'ways': one.get('ways') or [], 'session_hours': setting('outside_session_hours')}
    except Exception as error:
        raise NotKnown(str(user)) from error


def _roles(user):
    kept = getattr(frappe.local, 'outside_roles', None)
    if kept is None:
        kept = frappe.local.outside_roles = {}
    if user not in kept:
        kept[user] = set(frappe.get_roles(user))
    return kept[user]


def is_outside(user):
    """For a guard. When the record cannot be read, a fault here must not stop the whole company: an account of the company goes on, and
    whoever cannot be told apart is taken for an outside reader (door.may_be_outside)."""
    try:
        return reader(user) is not None
    except NotKnown:
        return not let_on(user)


def let_on(user):
    """The record cannot be read: an account of the company goes on, and that is written down once in a request."""
    if not of_the_company(user):
        return False
    if not getattr(frappe.local, 'outside_unread', False):
        frappe.local.outside_unread = True
        frappe.log_error(title='P409: the record of outside accesses cannot be read; the staff goes on working, outside readers are refused')
    return True


def of_the_company(user):
    """Told without this file's list: an account with a Desk, or another one (a supplier, a customer) whose address stands in no access."""
    from erpnext_drive_integrations.outside_access import door
    return not door.may_be_outside(user)


def setting(key):
    from erpnext_drive_integrations.custom_hr import app_settings
    return app_settings.value(key)


def check_signin(email, claims):
    """At the sign-in, before a session is made: the signed token and the record here must say the same. `unformat_outside` is put into
    the token only for the group of the outside readers."""
    said = (claims or {}).get('unformat_outside')
    try:
        mine = reader(email)
    except NotKnown:
        raise frappe.AuthenticationError('outside_not_known') from None
    if mine is None and not said:
        return
    if mine is None or not isinstance(said, dict) or said.get('case') != mine['case'] or not mine['runs']:
        code = 'outside_not_known' if mine is None or mine['runs'] else 'outside_not_yet' if clock() < mine['starts'] else 'outside_ended'
        raise frappe.AuthenticationError(code)
