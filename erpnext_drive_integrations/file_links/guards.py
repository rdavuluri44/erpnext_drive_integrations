"""Who may write the link page's records (P182): only its own service (`service.py`), and the download record only
once. The record classes call these from `validate` and `on_trash`; a form, an import or a plain save is refused."""
import frappe


def _setup():
    flags = frappe.flags
    return bool(flags.in_install or flags.in_migrate or flags.in_patch)


def link_write(doc):
    """A link is changed only by its own steps (made, counted, locked, revoked, ended)."""
    if doc.flags.get('file_links_service') or _setup():
        return
    frappe.throw('A link is changed only by its own steps: make a new link, or revoke this one.',
                 frappe.PermissionError)


def event_write(doc):
    """A row of the download record is written once, by the service, and never changed."""
    if _setup():
        return
    if doc.flags.get('file_links_service') and doc.is_new():
        return
    frappe.throw('The download record cannot be changed.', frappe.PermissionError)


def keep(doc):
    """Links and their download record are kept as the proof of what was sent; nothing deletes them."""
    if not _setup():
        frappe.throw('Links and their download record are kept; they cannot be deleted.', frappe.PermissionError)


def pointer_write(doc):
    """An ERP record's pointer to its file in Drive (P20) is written only by its own calls
    (`file_links/erp_files.py`)."""
    if doc.flags.get('file_links_service') or _setup():
        return
    frappe.throw('This pointer is written only when a file is attached to or taken off its record.',
                 frappe.PermissionError)


def request_write(doc):
    """File requests, kept files and their trail (P397) are written only by their own steps; a row of the trail once."""
    if _setup() or (doc.flags.get('file_requests_service') and (doc.doctype != 'File Request Event' or doc.is_new())):
        return
    frappe.throw('File requests are changed only by their own steps.', frappe.PermissionError)


def request_keep(doc):
    """They go only at the end of the mail archive's keeping time (`kept_files.forget_old`)."""
    if not _setup() and not doc.flags.get('file_requests_over'):
        frappe.throw('File requests and their files are kept as long as mail; they cannot be deleted.',
                     frappe.PermissionError)
