"""Native Sign-in Settings (P134): the maximum age of a phone app sign-in, set by the owner (System Manager only); also
the app request trace's keep time (TR-1).

The default and the limits are kept in one place, `portal/mobile.py`, which enforces the age on every check; this
record only refuses a value outside them on save. Changes are kept in the document's versions (track_changes).
"""
import frappe
from frappe.model.document import Document

from erpnext_drive_integrations.portal import mobile, trace


class NativeSigninSettings(Document):  # Frappe's class name: the DocType name without spaces and hyphens
    def validate(self):
        try:
            self.max_sign_in_days = mobile.checked_days(self.max_sign_in_days)
            # A record saved before this field existed has none: the default, not a refusal.
            keep = getattr(self, 'trace_keep_days', None)
            self.trace_keep_days = trace.KEEP_DEFAULT if keep in (None, '', 0) else trace.checked_keep(keep)
        except ValueError as error:
            frappe.throw(str(error))
