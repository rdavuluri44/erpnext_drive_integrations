import frappe
from frappe.model.document import Document

from erpnext_drive_integrations.custom_hr import app_settings
from erpnext_drive_integrations.custom_hr.access import ADMIN_ROLE, holds_role, is_owner


class PhoneAppSettings(Document):
    """The phone app's operational settings (P141). Ranges, the modules by role and the owner-only security settings
    are enforced here, whatever screen or route saves them; Frappe's version history records who changed what and
    when, and every change is kept as a numbered settings version (Phone App Settings Version). "Before" is what the
    database holds now, not what the form says it held."""

    def validate(self):
        stored = {key: self.get(key) for key in app_settings.BY_KEY}
        previous = {k: v for k, v in (frappe.db.get_singles_dict(self.doctype, cast=False) or {}).items()
                    if k in app_settings.BY_KEY}
        # The security settings are compared with the newest settings version, not with what the database holds: a
        # value written around the page cannot become official through someone else's save.
        version = app_settings.version_values('app')
        held = app_settings.written_around('app', previous.get)
        previous.update(version)
        # P217 (S10): the switch as it applied before this save, so on_update raises or closes its standing notice
        # at once when it changes (the hourly check keeps it standing).
        self.flags.signature_was = app_settings.effective(app_settings.BY_KEY['decision_signature'],
                                                          previous.get('decision_signature'))
        roles = set(frappe.get_all('Role', pluck='name'))
        try:
            values = app_settings.validate(stored, previous, is_owner(), roles, held)
            for key in ('hr_link_trusted_users', 'speed_record_people_off', 'support_viewers'):
                named = values[key]
                app_settings.trusted_users_problem(named, app_settings.effective(
                    app_settings.BY_KEY[key], previous.get(key)),
                    set(frappe.get_all('User', filters={'name': ['in', named or ['']], 'enabled': 1}, pluck='name')), key)
            viewers = values['support_viewers']
            app_settings.viewers_problem(viewers, app_settings.effective(
                app_settings.BY_KEY['support_viewers'], previous.get('support_viewers')),
                [user for user in viewers if holds_role(user, ADMIN_ROLE)])
            seen = set()
            for row in self.get(app_settings.MODULE_RULES) or []:
                role, modules = app_settings.module_rule(row.role, row.modules, roles)
                if role in seen:
                    raise app_settings.SettingError(f'Modules by role: {role} is listed twice.', 'role_twice')
                seen.add(role)
                row.modules = '\n'.join(modules)
        except app_settings.SettingError as error:
            frappe.throw(str(error))
        for setting in app_settings.SETTINGS:
            value = values[setting.key]
            self.set(setting.key, '\n'.join(value) if isinstance(value, list) else value)

    def on_update(self):
        app_settings.record_version(self.doctype, trust=('app',))
        was = (self.flags or {}).get('signature_was')
        if was is not None and was != self.get('decision_signature'):
            app_settings.forget_newest()
            app_settings.signature_notice()
