import frappe
from frappe.model.document import Document

from erpnext_drive_integrations.custom_hr import domain, exception_rules


class FieldAttendanceExceptionSettings(Document):
    """When attendance exceptions are reminded of (P156). Who reviews them is no setting since P159: the project
    manager reviews a rejection's, the approval screen names who reviews a supervisor review. The range is enforced
    here, whatever screen or route saves the settings; Frappe's version history records who changed what and when."""

    def validate(self):
        try:
            values = exception_rules.settings({'reminder_days': self.reminder_days})
        except domain.RuleError as error:
            frappe.throw(str(error))
        self.reminder_days = values['reminder_days']
