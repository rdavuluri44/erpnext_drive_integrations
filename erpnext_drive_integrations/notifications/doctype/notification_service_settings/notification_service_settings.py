"""Notification Service Settings (P108): the service's operational choices for this site, set by an admin."""
import frappe
from frappe.model.document import Document

from erpnext_drive_integrations.notifications import approvals, mail_rules, rules
from erpnext_drive_integrations.notifications.service import SETTING_FIELDS


class NotificationServiceSettings(Document):
    def validate(self):
        try:
            rules.timing({name: self.get(name) for name in SETTING_FIELDS})
        except rules.RuleError as error:
            frappe.throw(str(error))
        try:
            mail_rules.settings({name: self.get(name) for name in mail_rules.LIMITS})
        except mail_rules.RuleError as error:
            frappe.throw(str(error))
        approvals.check_settings(self)
