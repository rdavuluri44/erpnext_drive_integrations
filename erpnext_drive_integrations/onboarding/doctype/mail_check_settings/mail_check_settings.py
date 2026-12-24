"""Operational settings of the hourly email check (P261). The rules and ranges are in onboarding/monitor.py."""
import frappe
from frappe.model.document import Document

from erpnext_drive_integrations.onboarding import monitor


class MailCheckSettings(Document):
    def validate(self):
        try:
            monitor.check({key: self.get(key) for key in monitor.SETTINGS})
        except monitor.SettingError as e:
            frappe.throw(str(e), title=e.code)
