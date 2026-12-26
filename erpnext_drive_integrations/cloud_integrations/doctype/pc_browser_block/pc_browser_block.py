"""A person who signs in only in our Windows client, on a thin client or with our phone app (P198), while the setting
`browser_signin_block` is on. The rules are in portal/browser_block.py; here only that nobody is locked out by a row, that a
pass is short, and that a pass and a way off the list have a reason and are told to the owner. Written with AI assistance
(Claude)."""
from frappe.model.document import Document

from erpnext_drive_integrations.portal import browser_block


OFF_REASON_SECONDS = 3600      # an off_reason older than this is not this removal's


def reason_of(text):
    """One line, without its last full stop: the notice brings one."""
    return ' '.join(str(text or '').split()).rstrip('. ')


class PCBrowserBlock(Document):
    def validate(self):
        if self.is_new():
            code = browser_block.why_not(self.user)
            if code:
                browser_block.refuse_admin(code, self.user)
        if not self.has_value_changed('off_reason'):
            self.off_reason = None       # a reason serves the removal it was written for, not a later one
        # The two hidden times are the real time, whatever zone the site is set to, and never what the caller sent for them.
        self.off_reason_at = str(browser_block.clock()) if reason_of(self.off_reason) else None
        before = self.get_doc_before_save()
        self.pass_ends = before.pass_ends if before and self.pass_until else None
        self.flags.pass_given = False
        if not self.pass_until:
            self.pass_reason = None
        if self.pass_until and self.has_value_changed('pass_until'):
            from frappe.utils import get_datetime, now_datetime
            left = int((get_datetime(self.pass_until) - now_datetime()).total_seconds())
            if left > browser_block.PASS_HOURS * 3600:
                browser_block.refuse_admin('pass_too_long', self.user)
            if not reason_of(self.pass_reason) or not self.has_value_changed('pass_reason'):   # each pass its own
                browser_block.refuse_admin('pass_needs_reason', self.user)
            self.pass_ends = str(browser_block.clock() + left)
            self.flags.pass_given = left > 0

    def on_update(self):
        if self.flags.pass_given:
            from frappe.utils import get_datetime
            browser_block.tell_owner('notice_browser_pass', self.user, until=get_datetime(self.pass_until).strftime('%H:%M'),
                                     reason=reason_of(self.pass_reason))
        browser_block.changed()

    def on_trash(self):
        if not reason_of(self.off_reason) or browser_block.clock() - int(self.off_reason_at or 0) > OFF_REASON_SECONDS:
            browser_block.refuse_admin('off_needs_reason', self.user)

    def after_delete(self):
        browser_block.tell_owner('notice_browser_off_list', self.user, reason=reason_of(self.off_reason))
        browser_block.changed()
