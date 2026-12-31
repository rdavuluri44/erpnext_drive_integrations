import frappe
from frappe.model.document import Document


class UnsavedForm(Document):
    """Written by form_copy/service.py only, not as a document."""

    def validate(self):
        frappe.throw('Not permitted', frappe.PermissionError)
