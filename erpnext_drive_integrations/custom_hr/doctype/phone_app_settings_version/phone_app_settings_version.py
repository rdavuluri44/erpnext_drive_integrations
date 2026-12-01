import frappe
from frappe.model.document import Document


class PhoneAppSettingsVersion(Document):
    """One numbered version of the phone app's settings (P141, G7), written by the server after a settings page is
    saved (app_settings.record_version, which alone sets `flags.server_record`). It is a record of what applied when,
    so nobody else can make one, and none is changed or deleted."""

    def before_insert(self):
        if not self.flags.get('server_record'):
            frappe.throw('Settings versions are written by the server when a settings page is saved.',
                         frappe.PermissionError)

    def validate(self):
        if not self.is_new():
            frappe.throw('A settings version is a record of what applied; it cannot be changed.')

    def on_trash(self):
        frappe.throw('A settings version is a record of what applied; it cannot be deleted.')
