"""One LocalSend send or receive on one of our thin clients (P311; owner, 20 December 2026: "LS: server need to keep a
track of who sent whom and what"): the time, from, to, the file's name, size and SHA-256 fingerprint, the result and
where the receiver's copy was saved in Drive. No copy of the file.

Nobody edits or deletes a record. The doctype is not "read only" in Frappe's sense, because Frappe then gives it no
list page (the test site, 20 December 2026: "Page localsend-transfer not found"); instead its permissions give System
Manager read, report and export only, and this guard refuses, for anyone, a record not inserted by the thin clients'
reports (thinclient_sessions.localsend_api.report), any change to a saved one, and any delete but the daily
retention job's."""
import frappe
from frappe.model.document import Document

REPORT_FLAG = 'localsend_report'     # set by localsend_api.report around its insert
PURGE_FLAG = 'localsend_purge'       # set by localsend_api.purge around its deletes


def _flag(name):
    return bool(getattr(frappe.local.flags, name, False))


class LocalSendTransfer(Document):
    def before_insert(self):
        if not _flag(REPORT_FLAG):
            frappe.throw('ls_read_only: LocalSend transfer records are written only by the thin clients\' reports.',
                         frappe.PermissionError)

    def validate(self):
        if not self.is_new():
            frappe.throw('ls_read_only: a LocalSend transfer record cannot be changed.', frappe.PermissionError)

    def on_trash(self):
        if not _flag(PURGE_FLAG):
            frappe.throw('ls_read_only: LocalSend transfer records are deleted only by the daily retention job.',
                         frappe.PermissionError)
