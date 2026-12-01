import frappe
from frappe.model.document import Document

from erpnext_drive_integrations.custom_hr import attendance_exception, exception_rules


class FieldAttendanceException(Document):
    """Opened only by a rejection (P156, custom_hr/attendance_exception.py). In the Desk form a reviewer changes only
    the review, under the same rules as the app's call; nobody deletes one."""

    def validate(self):
        if not self.flags.field_service:
            attendance_exception.desk_review(self)

    def on_update(self):
        before = self.get_doc_before_save()
        if (not self.flags.field_service and self.state == exception_rules.CLOSED and before
                and before.state != exception_rules.CLOSED):
            attendance_exception.closed(self)

    def on_trash(self):
        if not self.flags.field_service:
            frappe.throw('An attendance exception cannot be deleted.', frappe.PermissionError)
