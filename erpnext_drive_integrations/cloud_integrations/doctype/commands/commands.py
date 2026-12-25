"""The administrators' page "Commands" (P198, third build; owner, 25 December 2026): commands of their own in the Desk's
command box. No scripts: a name, a page of one of our own applications, and the role that sees it. The rule for the
page is in portal/commands.py; the Desk checks it again."""
import frappe
from frappe import _
from frappe.model.document import Document

from erpnext_drive_integrations.portal import commands as rule


class Commands(Document):
    def validate(self):
        seen = set()
        for row in self.commands or []:
            row.command_name = ' '.join(str(row.command_name or '').split())
            if not rule.target(row.page):
                frappe.throw(_(rule.NOT_OURS), rule.NotOurPage)
            row.page = str(row.page).strip()
            key = (row.command_name, row.page, row.role)
            if key in seen:
                frappe.throw(_('{0} is listed twice for {1}').format(row.command_name, row.role))
            seen.add(key)
