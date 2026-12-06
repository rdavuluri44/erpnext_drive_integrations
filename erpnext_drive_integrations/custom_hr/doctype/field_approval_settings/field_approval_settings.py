import frappe
from frappe.model.document import Document

from erpnext_drive_integrations.custom_hr import approval_rules, domain


class FieldApprovalSettings(Document):
    """Who approves what (P159). Each item is checked here, whatever screen or route saves it: one of the project
    manager, the HR Head or either, an empty one meaning its default, so an item never has no approver. Frappe's
    version history records who changed what and when."""

    def validate(self):
        stored = {approval_rules.field(key): self.get(approval_rules.field(key)) for key in approval_rules.DEFAULTS}
        try:
            values = approval_rules.settings(stored)
        except domain.RuleError as error:
            frappe.throw(str(error))
        for key, value in values.items():
            self.set(approval_rules.field(key), value)
