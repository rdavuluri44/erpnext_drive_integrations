"""The list of outside websites (P374, P397). The list is changed only by thinclient_sessions/web_sites_api.py, which
checks it with web_sites.py, asks the three questions and has it signed. A save from anywhere else (this form, an import,
the API) may change the settings and nothing else. Frappe's version history (track_changes) records who changed what and
when."""
import frappe
from frappe.model.document import Document

from erpnext_drive_integrations.thinclient_sessions import web_sites

TABLES = {'sites': ('site_id', 'site_name', 'url', *web_sites.TICKS, 'answered', *web_sites.ANSWERS, 'broken', 'why'),
          'addresses': ('site_id', 'host', 'state', 'times', 'last_seen')}
HIDDEN = ('seeded', 'ticks', 'published')


def _text(value):
    return '' if value in (None, '', 0, '0', False) else str(int(value) if value is True else value)[:300]


def _kept(doc):
    """Everything a save from elsewhere may not change."""
    return [_text(doc.get(f)) for f in HIDDEN] + [
        [table, *(_text(row.get(f)) for f in fields)] for table, fields in TABLES.items() for row in doc.get(table) or []]


class ThinClientWebSites(Document):
    def validate(self):
        if self.flags.get('web_checked') is web_sites.CHECKED:
            return
        before = frappe.get_single(self.doctype)      # as it is stored now
        if _kept(self) != _kept(before):
            frappe.throw('web_list_only_on_its_page', frappe.PermissionError)
        for key, (_default, low, high) in web_sites.SETTINGS.items():
            value = self.get(key)
            if value not in (None, '', 0, '0') and not (str(value).isdigit() and low <= int(value) <= high):
                frappe.throw(f'web_setting_out_of_range: {key}, {low} to {high}')
        most = web_sites.limits(self.get('all_thin_clients_new') in (1, '1', True))
        hosts = len(self.get('sites') or []) + sum(a.get('state') == 'Address' for a in self.get('addresses') or [])
        if len(self.get('sites') or []) > most[0] or hosts > most[1]:
            frappe.throw(f'web_list_too_long: {most[0]} sites, {most[1]} addresses')
