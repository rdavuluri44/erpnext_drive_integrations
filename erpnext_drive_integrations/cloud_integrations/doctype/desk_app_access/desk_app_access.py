"""Which roles see which of the Desk's applications (P189). The Desk reads it in portal/app_access.py."""
import frappe
from frappe import _
from frappe.model.document import Document


class DeskAppAccess(Document):
    def validate(self):
        seen = set()
        for row in self.rules or []:
            key = (row.app, row.role)
            if key in seen:
                frappe.throw(_('{0} is listed twice for {1}').format(row.role, row.app))
            seen.add(key)
