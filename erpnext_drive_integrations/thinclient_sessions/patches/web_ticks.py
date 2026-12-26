"""The ticks "Upload files" and "Download files" come (owner, 26 December 2026: "yes, keep them as they are"): every site
listed before keeps both. Once: `ticks` remembers it, so a second run gives no site back a tick an administrator took
away. A site with answers was added after the ticks came, so it keeps its own. A list not yet read from the settings publisher needs nothing here: one without the ticks is read as both on."""
import frappe

DOCTYPE = 'Thin Client Web Sites'
ROW = 'Thin Client Web Site'


def execute():
    if frappe.db.get_single_value(DOCTYPE, 'ticks'):
        return
    for name in frappe.get_all(ROW, filters={'parent': DOCTYPE, 'answered': 0}, pluck='name'):
        frappe.db.set_value(ROW, name, {'upload': 1, 'download': 1}, update_modified=False)
    frappe.db.set_single_value(DOCTYPE, 'ticks', 'set')
