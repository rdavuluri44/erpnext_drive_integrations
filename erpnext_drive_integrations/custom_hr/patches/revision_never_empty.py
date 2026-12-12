"""P217 (S10, b95): every record the app decides carries a revision. A row made before its doctype had the field (or
by a path that left it empty) has none, so the app had nothing to send and its late resend of a decision was refused.
Such rows get revision 1, the value every new record starts with; `modified` is not touched."""
import frappe

DOCTYPES = ('Field Attendance Entry', 'Field Team Request', 'Field Attendance Exception')


def execute():
    for doctype in DOCTYPES:
        if 'revision' in set(frappe.db.get_table_columns(doctype) or []):
            frappe.db.sql(f"UPDATE `tab{doctype}` SET revision=1 WHERE revision IS NULL OR revision=0")
