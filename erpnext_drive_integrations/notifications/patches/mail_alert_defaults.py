"""P149: write the mail alerts' defaults into Notification Service Settings, so the admin sees them on the page. A Single
record gets no values for new fields from the migrate; a value an admin already set is kept."""
import frappe

from erpnext_drive_integrations.notifications import mail_rules

SETTINGS = 'Notification Service Settings'
SWITCHES = {'mail_alerts': 1, 'mail_quiet_at_night': 1}


def execute():
    for name, value in {**SWITCHES, **{n: d for n, (d, _, _) in mail_rules.LIMITS.items()}}.items():
        # Read the stored row itself: get_single_value turns a missing number into 0.
        stored = frappe.db.sql('SELECT value FROM `tabSingles` WHERE doctype=%s AND field=%s', (SETTINGS, name))
        if not stored or stored[0][0] in (None, ''):
            frappe.db.set_single_value(SETTINGS, name, value)
