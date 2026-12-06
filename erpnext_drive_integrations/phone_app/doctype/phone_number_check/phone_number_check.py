"""Phone Number Check (P184): changed only by its own calls (`phone_app/number_check.py`), never by a form, an
import or a direct save. The admin may read it in the Desk. It never holds the code: only a keyed hash and a seed
that is useless without the site's key."""
import frappe
from frappe.model.document import Document


class PhoneNumberCheck(Document):
    def validate(self):
        flags = frappe.flags
        if self.flags.get('number_check_service') or flags.in_install or flags.in_migrate or flags.in_patch:
            return
        frappe.throw('A number check is changed only by its own steps (the SMS, or the in-person check).',
                     frappe.PermissionError)

    def on_trash(self):
        if not (frappe.flags.in_install or frappe.flags.in_migrate or frappe.flags.in_patch):
            frappe.throw('A number check is kept as the record of how the number was verified.',
                         frappe.PermissionError)
