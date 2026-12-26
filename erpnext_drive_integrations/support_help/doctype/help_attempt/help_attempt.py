"""P198, P347: one time somebody took a request for help. Only `support_help.requests` writes it; nobody deletes one but the daily clean-up."""
import frappe
from frappe.model.document import Document


class HelpAttempt(Document):
    def on_trash(self):
        if not frappe.local.flags.get('support_help_purge'):
            frappe.throw(frappe._('The record of a request for help is kept.'), frappe.PermissionError)
