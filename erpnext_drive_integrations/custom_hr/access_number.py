"""One number for "what this person may do in the app" (P396; the owner and the MD, 24 and 25 December 2026).

When a person's access changes, their phone gets an alert (`mobile_push/events.py`). An alert can be lost, so the app also
compares this number: the start answer (`bootstrap`) carries it as `access_number`, and any other call the app makes
anyway answers it in the header `HEADER` when the call asked for it with the same header (the app asks when it comes to
the front and every few minutes while it is in use; never with a call of its own). Another number than the one of its
start answer: the app reads the start answer again.

The number is a fingerprint of the person's own access: their roles, their places in the teams of the switched-on sites
(with the departments they mark for), where supervisors are assigned to them as engineer, the teams they lead, their
Employee record, and their chat name on a site with chat (P392: the app opens Chat only with one). It names nothing and
nobody, it is answered only to the person themselves, and it gives no permission: every call checks for itself, as
before. Not in it: what the admin gave beyond the roles (`granted`) and the settings.
"""
import hashlib
import json

import frappe

HEADER = 'X-Unformat-Access'


def number(user):
    """The person's access as one whole number (below 2^48). The same access always gives the same number."""
    from erpnext_drive_integrations.custom_hr import app_start, teams
    places = frappe.db.sql('''SELECT m.parent, m.team_role, COALESCE(m.department, '') FROM `tabField Site Member` m
        JOIN `tabField Site` s ON s.name=m.parent WHERE m.user=%s AND m.enabled=1 AND s.enabled=1''', (user,))
    engineer = frappe.db.sql('''SELECT DISTINCT m.parent FROM `tabField Site Member` m
        JOIN `tabField Site` s ON s.name=m.parent
        WHERE m.verifier=%s AND m.team_role='Supervisor' AND m.enabled=1 AND s.enabled=1''', (user,))
    employee = frappe.db.get_value('Employee', {'user_id': user, 'status': 'Active'}, 'name')
    managed = bool(employee and frappe.db.exists('Field Worker Assignment', {'employee': employee}))
    access = [sorted(set(frappe.get_roles(user))), sorted(map(list, places)), sorted(map(list, engineer)),
              sorted(teams.led_sites(user)), employee or '', managed,
              *app_start.chat_name(user).values()]  # null: has none; a site without chat adds nothing
    return int(hashlib.sha256(json.dumps(access).encode()).hexdigest()[:12], 16)


def for_start(user):
    """The number for the start answer; None when it cannot be read: the app then compares nothing and still starts."""
    try:
        return number(user)
    except Exception:  # noqa: BLE001 - a hint for the app, never a reason not to start
        frappe.log_error(title='Access number not read')
        return None


def after_request(response=None, request=None):
    """The number in the answer's header, only for a signed-in call that asked for it. Never with the send-only token
    (it may read nothing of the person's), and never a reason for the answer to fail."""
    try:
        if response is None or not frappe.get_request_header(HEADER):
            return
        from erpnext_drive_integrations.custom_hr import send_token
        user = frappe.session.user
        if not user or user == 'Guest' or send_token.in_use():
            return
        response.headers[HEADER] = str(number(user))
    except Exception:  # noqa: BLE001 - the app asks again with a later call
        frappe.logger().error('access number not sent', exc_info=True)
