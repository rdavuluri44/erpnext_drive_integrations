import frappe

from erpnext_drive_integrations.custom_hr.guards import ControlledDocument

# The background re-check's question, asked in a loop by every drain job (P158 6(b)): a site's captures in a state,
# due by a time.
INDEXES = {'site_state_next_check_index': ['site', 'state', 'next_check_at']}


class FieldFaceCapture(ControlledDocument):
    """Written only by custom_hr.face_queue (P95)."""


def on_doctype_update():
    """Frappe runs this after the DocType is synced (migrate). add_index makes an index only when it is missing."""
    for name, fields in INDEXES.items():
        frappe.db.add_index('Field Face Capture', fields, name)
