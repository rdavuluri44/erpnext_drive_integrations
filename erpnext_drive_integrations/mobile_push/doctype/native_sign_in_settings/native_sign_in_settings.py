"""Native Sign-in Settings (P134): the maximum age of a phone app sign-in, set by the owner (System Manager only).

The default and the limits are kept in one place, `portal/mobile.py`, which enforces the age on every check; this
record only refuses a value outside them on save. Changes are kept in the document's versions (track_changes).
"""
import frappe
from frappe.model.document import Document

from erpnext_drive_integrations.portal import mobile


class NativeSigninSettings(Document):  # Frappe's class name: the DocType name without spaces and hyphens
    def validate(self):
        try:
            self.max_sign_in_days = mobile.checked_days(self.max_sign_in_days)
        except ValueError as error:
            frappe.throw(str(error))
