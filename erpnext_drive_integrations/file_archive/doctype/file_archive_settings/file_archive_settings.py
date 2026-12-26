"""File Archive Settings (P397): defaults and limits are in `file_archive/rules.py`; this record refuses a value outside
them, and a kind that cannot work here. The ids of the two stores are written by the set-up only."""
import frappe
from frappe.model.document import Document

from erpnext_drive_integrations.file_archive import rules, service


class FileArchiveSettings(Document):
    def validate(self):
        try:
            values = rules.checked({spec['key']: self.get(spec['key'])
                                    for spec in (*rules.SETTINGS, *rules.TIMES, *rules.SWITCHES)})
        except ValueError as error:
            frappe.throw(str(error))
        before = service.settings()
        for spec in rules.SWITCHES:
            if values[spec['key']] and not before[spec['key']]:
                why = service.why_not(spec['kind'])
                if why:
                    frappe.throw(f'This kind cannot be switched on here ({why}).')
        for key, value in values.items():
            self.set(key, value)
        for field, stored in zip(service.STORE_FIELDS, service.store_ids()):
            self.set(field, stored)
