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
    """Closes each due entry in its own transaction: the Employee row first, then the entry, as every batch review
    locks them (P332), so the job never holds more than one employee's locks and cannot deadlock with a batch. A row
    that fails is rolled back alone; the rest go on. A job that ran too long stops: its timeout is not a row's error."""
    from rq.timeouts import JobTimeoutException  # here, not at the top: only the worker needs rq
    now = now_datetime()
    rows = frappe.get_all('Field Attendance Entry', filters={
        'state': ['in', ['Pending Verification', 'Submitted', 'Verified', 'Approved']], 'attendance_status': 'Present',
        'auto_checkout_at': ['<=', now], 'check_out_time': ['is', 'not set'],
    }, fields=['name', 'employee'], order_by='auto_checkout_at', limit=500)
    frappe.db.commit()  # each row's re-check then reads after its own locks, not from this list's snapshot
    closed = 0
    for row in rows:
        try:
            closed += _close(row.name, row.employee, now)
            frappe.db.commit()
        except JobTimeoutException:
            frappe.db.rollback()
            raise
        except Exception:
            frappe.db.rollback()
            frappe.log_error(title='Automatic check-out: one entry was not closed',
                             reference_doctype='Field Attendance Entry', reference_name=row.name)
            frappe.db.commit()  # the log entry survives the next row's rollback, and the next row starts with its locks
    return closed


def _close(name, employee, now):
    # The Employee row only, never refusing a former employee (as `hr_writes._lock`; `service.lock_employee` refuses).
    frappe.db.sql('SELECT name FROM `tabEmployee` WHERE name=%s FOR UPDATE', (employee,))
    frappe.db.sql('SELECT name FROM `tabField Attendance Entry` WHERE name=%s FOR UPDATE', name)
    doc = frappe.get_doc('Field Attendance Entry', name)
    if doc.employee != employee:  # changed since the list: the row locked above is another employee's (as `review_many`)
        return 0
    if (doc.state not in ('Pending Verification', 'Submitted', 'Verified', 'Approved') or doc.attendance_status != 'Present'
            or not doc.check_in_time or doc.check_out_time):
        return 0
    # The time fixed at the check-in (P141); an entry without one gets the setting in force at its check-in.
    due = get_datetime(doc.auto_checkout_at) if doc.auto_checkout_at else due_time(doc.check_in_time)
    if due > now:
        return 0
    # Store the scheduled time, not the later scheduler execution time.
    frappe.db.set_value('Field Attendance Entry', name, {
        'auto_checkout_at': due, 'check_out_time': due, 'checkout_method': method_text(doc.check_in_time, due),
    })
    return 1
