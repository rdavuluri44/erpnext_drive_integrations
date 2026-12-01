"""Cockpit Settings: which Number Cards each role sees on the phone app's Cockpit. The defaults are in
`phone_app/cockpit_rules.py`; this record refuses rows that name no role or card, Guest or All, or a pair twice,
and methods for Custom cards that are not whitelisted GET methods of this site (never frappe.client), at most 20."""
import frappe
from frappe.model.document import Document

from erpnext_drive_integrations.phone_app import cockpit, cockpit_rules


class CockpitSettings(Document):
    def validate(self):
        rows = [(row.role, row.number_card, row.sequence) for row in self.get('cards') or []]
        try:
            methods = cockpit_rules.parse_methods(self.allowed_custom_methods)
        except ValueError as error:
            frappe.throw(str(error))
        for method in methods:
            refusal = cockpit.method_refusal(method)
            if refusal:
                frappe.throw(refusal)
        self.allowed_custom_methods = '\n'.join(methods)
        roles = set(frappe.get_all('Role', pluck='name'))
        cards = set(frappe.get_all('Number Card', pluck='name'))
        try:
            cockpit_rules.check_rows(rows, roles, cards)
        except ValueError as error:
            frappe.throw(str(error))
