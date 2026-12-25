"""A person who signs in on a computer only in our Windows client or on a thin client (P198), while the setting
`browser_signin_block` is on. The rules are in portal/browser_block.py; here only that nobody is locked out by a row, and
that a pass is short and has a reason. Written with AI assistance (Claude)."""
import frappe
from frappe.model.document import Document
from frappe.utils import add_to_date, get_datetime, now_datetime

from erpnext_drive_integrations.portal import browser_block


def refuse(code):
    frappe.local.response['code'] = code
    frappe.throw(code)


class PCBrowserBlock(Document):
    def validate(self):
        if self.is_new():
            code = browser_block.why_not(self.user)
            if code:
                refuse(code)
        if self.pass_until and self.has_value_changed('pass_until'):
            if get_datetime(self.pass_until) > add_to_date(now_datetime(), hours=browser_block.PASS_HOURS):
                refuse('pass_too_long')
            if not str(self.pass_reason or '').strip():
                refuse('pass_needs_reason')

    def on_update(self):
        browser_block.forget_list()

    def after_delete(self):
        browser_block.forget_list()
