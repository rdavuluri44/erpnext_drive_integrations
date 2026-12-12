"""TR-1: write the trace keep time's default into Native Sign-in Settings, so the owner sees it on the page. A Single
record gets no values for new fields from the migrate; a value the owner already set is kept."""
import frappe

from erpnext_drive_integrations.portal import trace

SETTINGS = 'Native Sign-in Settings'


def execute():
    # Read the stored row itself: get_single_value turns a missing number into 0.
    stored = frappe.db.sql('SELECT value FROM `tabSingles` WHERE doctype=%s AND field=%s', (SETTINGS, 'trace_keep_days'))
    if not stored or stored[0][0] in (None, ''):
        frappe.db.set_single_value(SETTINGS, 'trace_keep_days', trace.KEEP_DEFAULT)
