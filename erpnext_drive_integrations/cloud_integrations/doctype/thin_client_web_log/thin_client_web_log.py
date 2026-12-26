"""One line of the log of outside websites (P374, P397). Only added, by thinclient_sessions/web_sites_api.py; nobody changes
or deletes one. The daily job removes lines older than `log_days`."""
import frappe
from frappe.model.document import Document

from erpnext_drive_integrations.thinclient_sessions import web_sites


class ThinClientWebLog(Document):
    def validate(self):
        if self.flags.get('web_checked') is not web_sites.CHECKED or not self.is_new():
            frappe.throw('Not permitted', frappe.PermissionError)

    def on_trash(self):
        frappe.throw('Not permitted', frappe.PermissionError)
