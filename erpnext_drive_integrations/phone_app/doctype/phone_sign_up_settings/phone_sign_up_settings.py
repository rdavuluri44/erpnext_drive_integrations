"""Phone Sign-up Settings (P82): how long a sign-up request and its invitation wait, and the rate limits. The defaults
and ranges are in one place, `phone_app/signup_rules.py`; this record only refuses a value outside them on save.
The security numbers (`signup_rules.OWNER_ONLY`: how long an invitation may be used, how many check codes may be
tried, and the re-key's face line, head turn and face tries, P172) are changed only by the owner (`custom_hr.access.is_owner`), as the owner's working agreements ask; "before"
is what the database holds, not what the form says it held. Changes are kept in the document's versions
(track_changes)."""
import frappe
from frappe.model.document import Document

from erpnext_drive_integrations.phone_app import signup_rules


class PhoneSignupSettings(Document):  # Frappe's class name: the DocType name without spaces and hyphens
    def validate(self):
        stored = {spec['key']: self.get(spec['key']) for spec in signup_rules.SETTINGS}
        previous = frappe.db.get_singles_dict(signup_rules.SETTINGS_DOCTYPE, cast=False) or {}
        try:
            changed = signup_rules.owner_only_changed(stored, previous)
        except ValueError as error:  # a security number that cannot be read: the setting's own sentence
            frappe.throw(str(error))
        if changed:
            from erpnext_drive_integrations.custom_hr.access import is_owner
            if not is_owner():
                label = signup_rules.SETTING[changed[0]]['label']
                frappe.throw(f'{label} is a security number: only the owner can change it.', frappe.PermissionError)
        for spec in signup_rules.SETTINGS:
            try:
                self.set(spec['key'], signup_rules.checked_setting(spec['key'], self.get(spec['key'])))
            except ValueError as error:
                frappe.throw(str(error))
        # P217 (S10): the automatic accept's line is never below the re-key line.
        try:
            signup_rules.rekey_auto_allowed(self.get('rekey_auto_match_percent'), self.get('rekey_match_percent'))
        except ValueError as error:
            frappe.throw(str(error))
        # P172: the re-key's line stays stricter than the crowd search's (Field Face Settings) by 0.05 at least.
        try:
            from erpnext_drive_integrations.custom_hr import face_settings
            crowd = face_settings.values()['match_line']
        except Exception:  # noqa: BLE001 - without the face module there is no re-key to check
            return
        try:
            signup_rules.rekey_line_allowed(self.get('rekey_match_percent'), crowd)
        except ValueError as error:
            frappe.throw(str(error))
