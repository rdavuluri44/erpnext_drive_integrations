"""App Crash Settings (P150): how crash reports are kept and limited. The defaults and ranges are in one place,
`phone_app/crash_rules.py`; this record only refuses a value outside them on save."""
import frappe
from frappe.model.document import Document

from erpnext_drive_integrations.phone_app import crash_rules


class AppCrashSettings(Document):
    def validate(self):
        for spec in crash_rules.SETTINGS:
            try:
                self.set(spec['key'], crash_rules.checked_setting(spec['key'], self.get(spec['key'])))
            except ValueError as error:
                frappe.throw(str(error))
