"""The read log of reports from phones (P331), for the owner's admin: who read which report's which part, when, how
and from where. Never a report, its log or its screen (those are only the reader account's, in `test_reports.py`).
Outside `test_reports.*`, so the gateway's deny router of the reader calls leaves it to the desk."""
import frappe

from erpnext_drive_integrations.phone_app import test_reports


@frappe.whitelist(methods=['GET'])
def report_reads():
    """System Manager only: the read log, newest first, kept one year."""
    frappe.only_for('System Manager')
    return {'reads': test_reports.read_log()}
