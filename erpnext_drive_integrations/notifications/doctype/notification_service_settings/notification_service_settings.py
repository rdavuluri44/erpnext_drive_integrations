"""Notification Service Settings (P108): the service's operational choices for this site, set by an admin."""
import frappe
from frappe.model.document import Document

from erpnext_drive_integrations.notifications import approvals, mail_rules, rules
from erpnext_drive_integrations.notifications.service import SETTING_FIELDS


class NotificationServiceSettings(Document):
    def validate(self):
        try:
            timing = rules.timing({name: self.get(name) for name in SETTING_FIELDS})
        except rules.RuleError as error:
            frappe.throw(str(error))
        try:
            mail = mail_rules.settings({name: self.get(name) for name in mail_rules.LIMITS})
        except mail_rules.RuleError as error:
            frappe.throw(str(error))
        # P364's security review: what was checked is what is stored; an empty value is its default, never 0.
        for name in SETTING_FIELDS:
            value = getattr(timing, name)
            self.set(name, value.strftime('%H:%M:%S') if name in ('day_start', 'day_end') else int(value))
        for name, value in mail.items():
            self.set(name, value)
        approvals.check_settings(self)
