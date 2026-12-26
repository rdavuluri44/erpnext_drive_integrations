"""P397: a kept file's record had the id of its link in a hidden field, which a System Manager can read. Rows from then get
the id's SHA-256 and lose the id; the links in mails already sent go on working. The mails of file requests that were
sent lose their text in Frappe's Email Queue, as every new one does; one that still waits keeps it. `modified` is not
touched, and a second run changes nothing."""
import frappe

from erpnext_drive_integrations.file_links import kept_files, request_rules as asks


def execute():
    if 'link_id' in set(frappe.db.get_table_columns(asks.KEPT) or []):
        for name, link in frappe.db.sql(f"SELECT name, link_id FROM `tab{asks.KEPT}` WHERE link_id IS NOT NULL"):
            frappe.db.sql(f"UPDATE `tab{asks.KEPT}` SET link_digest=%s, link_id=NULL WHERE name=%s",
                          (kept_files.digest(link), name))
    frappe.db.sql("UPDATE `tabEmail Queue` SET message='' WHERE reference_doctype=%s AND status='Sent'", (asks.DOCTYPE,))
