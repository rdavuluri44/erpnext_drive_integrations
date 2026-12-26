"""The archive's records are written by the archive only (`ledger.py`); a form, an import or a plain save is refused."""
import frappe


def _setup():
    return bool(frappe.flags.in_install or frappe.flags.in_migrate or frappe.flags.in_patch)


def write(doc):
    if not ((doc.flags.get('file_archive_service') and doc.is_new()) or _setup()):
        frappe.throw('Only the archive itself changes its records.', frappe.PermissionError)


def keep(doc):
    """Without its entry nobody finds a file's copies again."""
    if not _setup():
        frappe.throw('Only the archive itself changes its records.', frappe.PermissionError)
