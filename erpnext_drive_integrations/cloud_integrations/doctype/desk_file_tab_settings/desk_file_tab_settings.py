"""Operational setting of the Desk's file tabs (P277). The rule and range are in portal/file_tabs.py."""
import frappe
from frappe.model.document import Document

from erpnext_drive_integrations.portal import file_tabs


class DeskFileTabSettings(Document):
    def validate(self):
        try:
            file_tabs.check({key: self.get(key) for key in file_tabs.SETTINGS})
        except file_tabs.SettingError as e:
            frappe.throw(str(e), title=e.code)
