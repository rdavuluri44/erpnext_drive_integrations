"""What the admin gave this person's app beyond their roles' modules (owner, 5 December 2026): one app for
everyone, and a module shows where the admin gave it and goes when it is taken away or done.

`granted(user)` is part of the app's start-up answer (`bootstrap`, key `granted`): a list, empty for most people.

* `{'module': 'number_receiver', 'state': 'testing' | 'confirmed'}`: the admin designated a SIM in this person's
  phone to receive number-check messages (P184; the record Number Check Receiver, on). Gone when the admin switches
  it off or deletes it.
* `{'module': 'site_boundary', 'site', 'site_label', 'expires_at', 'expires_in_s'}`: the admin invited this person to record one
  site's boundary once (P177; an invitation that is still open). Gone when the recording starts, the invitation is
  cancelled or its time ends.

Nothing here gives a permission: each call checks for itself. The list only tells the app what to show.
"""
import frappe
from frappe.utils import get_datetime, now_datetime

RECEIVER, INVITATION = 'Number Check Receiver', 'Field Site Boundary Token'
RECEIVER_MODULE, BOUNDARY_MODULE = 'number_receiver', 'site_boundary'
RECEIVER_STATE = {'Confirmed': 'confirmed'}


def _phone_app_on():
    return (frappe.conf.get('cloud_features') or {}).get('phone_app', True) is not False


def granted(user):
    out = []
    try:
        if _phone_app_on():
            state = frappe.db.get_value(RECEIVER, {'user': user, 'enabled': 1}, 'state')
            if state:
                out.append({'module': RECEIVER_MODULE, 'state': RECEIVER_STATE.get(state, 'testing')})
        now = now_datetime()
        rows = frappe.get_all(INVITATION, filters={'issued_to': user, 'status': 'Issued'},
                              fields=['name', 'site', 'expires_at'])
        for row in sorted(rows, key=lambda r: (str(r['expires_at']), r['name'])):
            ends = get_datetime(row['expires_at'])
            if ends > now:
                out.append({'module': BOUNDARY_MODULE, 'site': row['site'],
                            'site_label': frappe.db.get_value('Field Site', row['site'], 'site_name') or row['site'],
                            'expires_at': str(ends), 'expires_in_s': int((ends - now).total_seconds())})
    except Exception:  # noqa: BLE001 - the list is a convenience: the app still starts without it
        frappe.log_error(title='App grants not read')
    return out
