import frappe

from erpnext_drive_integrations.custom_hr.guards import ControlledDocument

# The lookups the app's calls make on every screen (P158, S11), each served by one composite index:
# a worker's entry for a date and shift (team, capture, my_attendance), a supervisor's own records newest first
# (my_records), and a site's entries waiting in a state (approvals, verifications).
INDEXES = {
    'employee_date_shift_index': ['employee', 'attendance_date', 'shift'],
    'captured_by_modified_index': ['captured_by', 'modified'],
    'site_state_index': ['site', 'state'],
}


class FieldAttendanceEntry(ControlledDocument):
    pass


def on_doctype_update():
    """Frappe runs this after the DocType is synced (migrate). add_index makes an index only when it is missing."""
    for name, fields in INDEXES.items():
        frappe.db.add_index('Field Attendance Entry', fields, name)
