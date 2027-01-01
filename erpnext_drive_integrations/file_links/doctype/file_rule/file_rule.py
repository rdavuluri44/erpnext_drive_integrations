"""File Rule (P17): the page of the table in `file_links/rule_table.py`. Changes are kept in the document's versions."""
import frappe
from frappe.model.document import Document

from erpnext_drive_integrations.file_links import rule_table


class FileRule(Document):
    def validate(self):
        try:
            values = rule_table.checked({name: self.get(name) for name in (*rule_table.FIELDS, rule_table.MORE)})
        except ValueError as error:
            frappe.throw(str(error))
        for name, value in values.items():
            self.set(name, value)
