"""One request for an outside website (P374). Written only by thinclient_sessions/web_sites_api.py: never on a form, by an
import or through the API, so no request is decided without the questions."""
import frappe
from frappe.model.document import Document

from erpnext_drive_integrations.thinclient_sessions import web_sites


class ThinClientWebRequest(Document):
    def validate(self):
        if self.flags.get('web_checked') is not web_sites.CHECKED:
            frappe.throw('Not permitted', frappe.PermissionError)

    def on_trash(self):
        frappe.throw('Not permitted', frappe.PermissionError)
