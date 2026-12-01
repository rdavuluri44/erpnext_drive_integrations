"""Server-side checkout clock. Never approves attendance or changes payroll status.

The automatic check-out comes `auto_check_out_hours` after the check-in (P141: an admin setting, 12 by default, 1 to
24), fixed for each entry at its check-in from the setting then in force (`auto_checkout_at`), so a later change of
the setting never moves an open entry's check-out.
"""
from datetime import timedelta
import frappe
from frappe.utils import get_datetime, now_datetime


def due_time(check_in, hours=None):
    check_in = get_datetime(check_in)
    if hours is None:
        from erpnext_drive_integrations.custom_hr import app_settings
        hours = app_settings.auto_check_out_hours(check_in)
    return check_in + timedelta(hours=hours)


def method_text(check_in, due):
    hours = round((get_datetime(due) - get_datetime(check_in)).total_seconds() / 3600)
    return f'Automatic ({hours} hours)'


def close_due_entries():
    now = now_datetime()
    rows = frappe.get_all('Field Attendance Entry', filters={
        'state': ['in', ['Pending Verification', 'Submitted', 'Verified', 'Approved']], 'attendance_status': 'Present',
        'auto_checkout_at': ['<=', now], 'check_out_time': ['is', 'not set'],
    }, pluck='name', order_by='auto_checkout_at', limit=500)
    closed = 0
    for name in rows:
        frappe.db.sql('SELECT name FROM `tabField Attendance Entry` WHERE name=%s FOR UPDATE', name)
        doc = frappe.get_doc('Field Attendance Entry', name)
        if (doc.state not in ('Pending Verification', 'Submitted', 'Verified', 'Approved') or doc.attendance_status != 'Present'
                or not doc.check_in_time or doc.check_out_time):
            continue
        # The time fixed at the check-in (P141); an entry without one gets the setting in force at its check-in.
        due = get_datetime(doc.auto_checkout_at) if doc.auto_checkout_at else due_time(doc.check_in_time)
        if due > now:
            continue
        # Store the scheduled time, not the later scheduler execution time.
        frappe.db.set_value('Field Attendance Entry', name, {
            'auto_checkout_at': due, 'check_out_time': due, 'checkout_method': method_text(doc.check_in_time, due),
        })
        closed += 1
    return closed
