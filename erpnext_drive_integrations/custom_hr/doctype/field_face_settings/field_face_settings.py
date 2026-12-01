import frappe
from frappe.model.document import Document

from erpnext_drive_integrations.custom_hr import face_settings
from erpnext_drive_integrations.custom_hr.access import is_owner


class FieldFaceSettings(Document):
    """The limits of face attendance (P135). Ranges and the owner-only security numbers are enforced here, whatever
    screen or route saves the settings; Frappe's version history records who changed what and when. "Before" is what
    the database holds now, not what the form says it held (P141 review: a form can send any "before")."""

    def validate(self):
        stored = {key: self.get(key) for key in face_settings.BY_KEY}
        previous = {**face_settings.DEFAULTS, **{k: v for k, v in (frappe.db.get_singles_dict(
            self.doctype, cast=False) or {}).items() if k in face_settings.BY_KEY and v not in (None, '')}}
        # The security numbers are compared with the newest settings version (P141 review), not with the database.
        from erpnext_drive_integrations.custom_hr import app_settings
        version = app_settings.version_values('face')
        held = [k for k, v in version.items() if face_settings.cast(face_settings.BY_KEY[k], previous.get(k)) != v]
        previous.update(version)
        try:
            face_settings.validate(stored, previous, is_owner(), held)
        except face_settings.SettingError as error:
            frappe.throw(str(error))

    def on_update(self):
        # P141: the face numbers reach the phone in bootstrap's settings, so a change is a new settings version.
        from erpnext_drive_integrations.custom_hr import app_settings
        app_settings.record_version(self.doctype)
