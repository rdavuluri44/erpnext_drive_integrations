"""After every install and migrate: the marks on the papers, one record for each type in the list, and what makes the list quick.
Written with AI assistance (Claude)."""
import frappe

from erpnext_drive_integrations.day_closing import rules
from erpnext_drive_integrations.migrate_steps import go_on, own_fields


def install():
    def marks(after):
        common = dict(fieldtype='Check', read_only=1, no_copy=1, in_standard_filter=1, print_hide=1)
        return [dict(common, fieldname=rules.LATE, label='Entered late', insert_after=after),
                dict(common, fieldname=rules.CHANGED, label='Changed late', insert_after=rules.LATE)]
    own_fields({kind.name: marks(kind.day) for kind in rules.LIMITED})
    for kind in rules.LISTED:
        if not frappe.db.exists(rules.TYPE, kind.name):
            frappe.get_doc(dict(doctype=rules.TYPE, paper_type=kind.name, listed=1)).insert(ignore_permissions=True)
    frappe.db.add_unique(rules.PAPER, ['kind', 'paper'])     # one row for a paper, also when two runs meet
    go_on(quick)


def quick():
    """ERPNext has an index on the day of every paper here but the payment."""
    frappe.db.add_index('Payment Entry', ['posting_date', 'docstatus'])
