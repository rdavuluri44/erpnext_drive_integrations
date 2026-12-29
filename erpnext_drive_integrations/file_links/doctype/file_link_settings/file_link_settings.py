"""File Link Settings (P182): the link page's settings. The defaults and limits are in one place,
`file_links/rules.py`; this record only refuses a value outside them on save. The one-time code's minutes and tries
(`rules.OWNER_ONLY`) are changed only by the owner (`custom_hr.access.is_owner`); "before" is what the database
holds. Changes are kept in the document's versions (track_changes)."""
import frappe
from frappe.model.document import Document

from erpnext_drive_integrations.file_links import rules


class FileLinkSettings(Document):
    def validate(self):
        stored = {spec['key']: self.get(spec['key']) for spec in rules.SETTINGS}
        previous = frappe.db.get_singles_dict(rules.SETTINGS_DOCTYPE, cast=False) or {}
        try:
            changed = rules.owner_only_changed(stored, previous)
        except ValueError as error:
            frappe.throw(str(error))
        if changed:
            from erpnext_drive_integrations.custom_hr.access import is_owner
            if not is_owner():
                label = rules.SETTING[changed[0]]['label']
                frappe.throw(f'{label} is a security number: only the owner can change it.', frappe.PermissionError)
        try:
            for spec in rules.SETTINGS:
                self.set(spec['key'], rules.checked_setting(spec['key'], self.get(spec['key'])))
            for spec in rules.TEXT_SETTINGS:
                self.set(spec['key'], rules.checked_text(spec['key'], self.get(spec['key'])))
        except ValueError as error:
            frappe.throw(str(error))
        problem = rules.pairs_problem({spec['key']: self.get(spec['key']) for spec in rules.SETTINGS})
        if problem:
            frappe.throw(problem)
        for role in rules.lines(self.get('maker_roles')):
            if not frappe.db.exists('Role', role):
                frappe.throw(f'There is no role "{role}".')
        # P20, P17: a listed record type exists; a mail domain is one.
        from erpnext_drive_integrations.file_links import mail_rules
        for record_type in rules.lines(self.get('erp_record_types')):
            if not frappe.db.exists('DocType', record_type):
                frappe.throw(f'There is no record type "{record_type}".')
        typed = [line.lower().lstrip('@') for line in rules.lines(self.get('company_mail_domains'))]
        if typed != mail_rules.domains(self.get('company_mail_domains')):
            frappe.throw('Our own mail domains: one domain a line, for example example.com.')
        # Mail between colleagues: the fourth choice needs its list, and a listed designation exists.
        designations = rules.lines(self.get('inside_mail_designations'))
        if self.get('inside_mail') == rules.INSIDE_SOME and not designations:
            frappe.throw('Choose at least one designation.')
        for designation in designations:
            if not frappe.db.exists('Designation', designation):
                frappe.throw(f'There is no designation "{designation}".')
