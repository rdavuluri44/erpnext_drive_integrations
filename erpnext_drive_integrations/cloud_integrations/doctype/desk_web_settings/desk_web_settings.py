"""Operational settings of the Desk's Web app on thin clients (P219). The rules and ranges are in portal/web_app.py."""
import frappe
from frappe.model.document import Document

from erpnext_drive_integrations.portal import web_app


class DeskWebSettings(Document):
    def validate(self):
        try:
            web_app.check({key: self.get(key) for key in web_app.SETTINGS})
        except web_app.SettingError as e:
            frappe.throw(str(e), title=e.code)
