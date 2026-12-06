"""Phone Sign-up Request (P82): changed only by its own calls (`phone_app/signup.py`), never by a form, an import or
a direct save. The admin may read it in the Desk; deciding goes through the calls, which hold the rules (nobody
decides their own request, the project manager confirms the identity, a second person approves)."""
import frappe
from frappe.model.document import Document


class PhoneSignupRequest(Document):  # Frappe's class name: the DocType name without spaces and hyphens
    def validate(self):
        flags = frappe.flags
        if self.flags.get('signup_service') or flags.in_install or flags.in_migrate or flags.in_patch:
            return
        frappe.throw('A phone sign-up request is changed only by its own steps (confirm, approve, refuse).',
                     frappe.PermissionError)

    def on_trash(self):
        if not (frappe.flags.in_install or frappe.flags.in_migrate or frappe.flags.in_patch):
            frappe.throw('A phone sign-up request is kept as the record of who approved it.', frappe.PermissionError)
