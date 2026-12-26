"""Who may help a person (P198, P347; owner, 26 December 2026; integrations/desktop-client/CONTRACT.md, section 17).

* "Help with my work": everyone above the person by `Employee.reports_to`, up the line. The walk ends at a loop, at a person
  who left or at a switched-off account; someone without an account is passed over. Nobody above: the administrators.
* "Problem with the computer": the administrators.

Nobody is kept on a list: every question reads the records anew, so who left, was switched off or paused is out at once. Never
the person themselves, never the built-in accounts. Written with AI assistance (Claude).
"""
import importlib
import importlib.util

import frappe

ADMINISTRATORS = 'erpnext_drive_integrations.custom_hr.administrators'
WORK, COMPUTER = 'work', 'computer'
LEVELS = 50      # more steps up than any company has


def _administrators():
    """The rules on administrators (P398: the sealed record and the emergency pause), or None on a build without them.
    Rules that are there and do not load raise: no answer, never a yes."""
    if importlib.util.find_spec(ADMINISTRATORS) is None:
        return None
    return importlib.import_module(ADMINISTRATORS)


def same(a, b):
    return bool(a) and bool(b) and a.lower() == b.lower()


def paused(user):
    """Whether this person's rights rest for now: another administrator paused them (P398), or their sign-in key is
    suspended. Read from the record itself, because `presence.suspended` remembers its answer for minutes."""
    from erpnext_drive_integrations.custom_hr import presence
    administrators = _administrators()
    return bool(administrators and administrators.paused(user)) or bool(
        frappe.db.exists(presence.INCIDENT, {'state': 'Suspended', 'user': user}))


def left(user):
    """Whether the person's staff record says they do not work here now. Someone without a staff record has not left."""
    states = frappe.get_all('Employee', filters={'user_id': user}, pluck='status')
    return bool(states) and 'Active' not in states


def account(user):
    """The exact name of a person's account that is on, or None. The database finds names in any case and without accents: only
    the very account counts."""
    found = frappe.db.get_value('User', user, ['name', 'enabled'], as_dict=True) if user else None
    if not found or not found['enabled'] or not same(found['name'], user) or found['name'] in ('Administrator', 'Guest'):
        return None
    return found['name']


def counts(user):
    """Whether this person can help anybody at this moment."""
    return bool(account(user)) and not left(user) and not paused(user)


def administrator_now(user):
    """An administrator by role and by the sealed record, whose account is on. Never the built-in Administrator."""
    from erpnext_drive_integrations.custom_hr import access
    name = account(user)
    if not name or not access.holds_role(name, access.ADMIN_ROLE):
        return False
    administrators = _administrators()
    return administrators is None or bool(administrators.is_admin(name))


def administrators():
    from erpnext_drive_integrations.custom_hr import access
    people = frappe.get_all('Has Role', filters={'role': access.ADMIN_ROLE, 'parenttype': 'User'}, pluck='parent')
    return [user for user in sorted(set(people)) if administrator_now(user) and counts(user)]


def above(person):
    """The accounts of everyone above this person, the nearest first."""
    out, seen = [], set()
    for row in frappe.get_all('Employee', filters={'user_id': person, 'status': 'Active'}, fields=['name', 'reports_to']):
        seen.add(row['name'])
        at = row['reports_to']
        while at and at not in seen and len(seen) <= LEVELS:
            seen.add(at)
            boss = frappe.db.get_value('Employee', at, ['user_id', 'status', 'reports_to'], as_dict=True)
            if not boss or boss['status'] != 'Active' or same(boss['user_id'], person):
                break
            if boss['user_id']:
                name = account(boss['user_id'])
                if not name:
                    break
                if name not in out:
                    out.append(name)
            at = boss['reports_to']
    return out


def helpers(person, kind):
    """Everyone who may help this person now."""
    if kind == WORK:
        up = [user for user in above(person) if counts(user)]
        if up:
            return up
    elif kind != COMPUTER:
        return []
    return [user for user in administrators() if not same(user, person)]


def may_help(user, person, kind):
    return any(same(user, each) for each in helpers(person, kind))


def full_name(user):
    return (frappe.db.get_value('User', user, 'full_name') if user else None) or user or ''
