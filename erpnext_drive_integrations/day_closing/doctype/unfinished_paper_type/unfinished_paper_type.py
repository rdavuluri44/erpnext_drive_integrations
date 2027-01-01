import frappe
from frappe.model.document import Document

from erpnext_drive_integrations.day_closing import rules


class UnfinishedPaperType(Document):
    """Who sees the unfinished papers of one type. Empty: nobody has decided it, and nobody sees them."""

    def validate(self):
        if self.paper_type not in {kind.name for kind in rules.LISTED}:
            frappe.throw('This type of paper is not in the list.')
        roles = list(dict.fromkeys(row.role for row in self.get('seen_by') or [] if row.role))
        if {'Guest', 'All'} & set(roles):
            frappe.throw('Choose a role of our own people.')
        self.set('seen_by', [{'role': role} for role in roles])
        self.seen = ', '.join(roles)[:140] or rules.NOBODY
