"""Operational settings of the Desk's Web app on thin clients (P219), and the site's locale (owner, 22 December 2026).
The rules and ranges are in portal/web_app.py and portal/site_locale.py."""
import frappe
from frappe.model.document import Document

from erpnext_drive_integrations.portal import site_locale, web_app


class DeskWebSettings(Document):
    def validate(self):
        try:
            web_app.check({key: self.get(key) for key in web_app.SETTINGS})
            site_locale.check(self.get(site_locale.FIELD))
        except (web_app.SettingError, site_locale.SettingError) as e:
            frappe.throw(str(e), title=e.code)

    def on_update(self):
        # A new locale rewrites the System Settings formats still untouched (empty, Frappe's own or the old locale's).
        before = self.get_doc_before_save()
        previous = before.get(site_locale.FIELD) if before else None
        if previous != self.get(site_locale.FIELD):
            site_locale.apply(previous=previous, name=self.get(site_locale.FIELD))
