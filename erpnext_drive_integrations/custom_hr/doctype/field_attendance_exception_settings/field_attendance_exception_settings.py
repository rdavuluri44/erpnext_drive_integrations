import frappe
from frappe.model.document import Document

from erpnext_drive_integrations.custom_hr import domain, exception_rules


class FieldAttendanceExceptionSettings(Document):
    """When attendance exceptions are reminded of (P156), and how many own check-ins without a location in 7 days open a
    no-location review (owner, 2 December 2026). Who reviews them is no setting since P159: the project
    manager reviews a rejection's, the approval screen names who reviews a supervisor review. The range is enforced
    here, whatever screen or route saves the settings; Frappe's version history records who changed what and when."""

    def validate(self):
        stored = {s['key']: self.get(s['key']) for s in exception_rules.SETTINGS}
        try:
            values = exception_rules.settings(stored)
        except domain.RuleError as error:
            frappe.throw(str(error))
        for key, value in values.items():
            self.set(key, value)
