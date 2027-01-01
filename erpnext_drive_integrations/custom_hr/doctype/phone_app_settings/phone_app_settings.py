import frappe
from frappe.model.document import Document

from erpnext_drive_integrations.custom_hr import app_settings
from erpnext_drive_integrations.custom_hr.access import is_owner


BROWSER = ('browser_signin_block', 'browser_apple_phone', 'browser_apple_mac')      # P198: portal/browser_block.py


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
        self.flags.copies_was = app_settings.effective(app_settings.BY_KEY['screen_copies_blocked'],
                                                       previous.get('screen_copies_blocked'))
        roles = set(frappe.get_all('Role', pluck='name'))
        try:
            values = app_settings.validate(stored, previous, is_owner(), roles, held)
            from erpnext_drive_integrations.custom_hr import api_keys
            for key in ('hr_link_trusted_users', 'speed_record_people_off', api_keys.SETTING):
                named = values[key]
                app_settings.trusted_users_problem(named, app_settings.effective(
                    app_settings.BY_KEY[key], previous.get(key)),
                    set(frappe.get_all('User', filters={'name': ['in', named or ['']], 'enabled': 1}, pluck='name')), key)
            for user in values[api_keys.SETTING]:
                if api_keys.of_a_person(user):
                    raise app_settings.SettingError(f'{app_settings.BY_KEY[api_keys.SETTING].label}: {user} is the account of a person.', 'api_key_person')
            was = {key: app_settings.effective(app_settings.BY_KEY[key], previous.get(key)) for key in BROWSER}
            self.flags.browser_changed = any(values[key] != was[key] for key in BROWSER)
            self.flags.mailbox_approval = values['mailbox_approval'] != app_settings.effective(
                app_settings.BY_KEY['mailbox_approval'], previous.get('mailbox_approval'))
            top = 'areas_by_top_person'
            if values[top] != app_settings.effective(app_settings.BY_KEY[top], previous.get(top)):
                from erpnext_drive_integrations.team_tasks import areas      # nobody could be let in without the phone's screen
                if values[top] == 'yes' and areas.why_not_on(frappe.session.user):
                    raise app_settings.SettingError(areas.NO_SCREEN, 'area_no_screen')
                self.flags.areas = values[top]
            key = 'mailbox_opened_message'
            self.flags.mailbox_message = values[key] != app_settings.effective(app_settings.BY_KEY[key], previous.get(key))
            check = 'signin_person_check'
            if values[check] != app_settings.effective(app_settings.BY_KEY[check], previous.get(check)):
                self.flags.person_check = values[check]
            key = 'computer_sign_in'
            if values[key] == 'yes' and app_settings.effective(app_settings.BY_KEY[key], previous.get(key)) != 'yes':
                from erpnext_drive_integrations.private_network import phone_signin
                if phone_signin.why_not_on():       # P422: its rules at the sign-in service, those of the phones' keys among them
                    raise app_settings.SettingError('The sign-in service is not ready for it. Nothing was changed.', 'sign_in_service_not_ready')
            if values[BROWSER[0]] == 'yes' and was[BROWSER[0]] != 'yes':
                from erpnext_drive_integrations.portal import browser_block      # the owner must have a way in themself
                code = browser_block.why_not_on(frappe.session.user)
                if code:
                    browser_block.refuse_admin(code, frappe.session.user)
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
        if (self.flags or {}).get('mailbox_approval'):
            from erpnext_drive_integrations.custom_hr import content_guard
            content_guard.setting_changed()
        if (self.flags or {}).get('mailbox_message'):
            from erpnext_drive_integrations.custom_hr import mailbox_message
            mailbox_message.setting_changed(frappe.session.user)
        if (self.flags or {}).get('browser_changed'):
            from erpnext_drive_integrations.portal import browser_block
            browser_block.changed()         # the sign-in service hears it at once, and ends what is over
        if (self.flags or {}).get('person_check'):
            from erpnext_drive_integrations.portal import same_person
            same_person.lowered(self.flags.person_check)
        if (self.flags or {}).get('areas'):
            from erpnext_drive_integrations.team_tasks import areas
            areas.switched(self.flags.areas)
        was = (self.flags or {}).get('signature_was')
        if was is not None and was != self.get('decision_signature'):
            app_settings.forget_newest()
            app_settings.signature_notice()
        was, now = (self.flags or {}).get('copies_was'), self.get('screen_copies_blocked')
        if was is not None and was != now:
            # It guards the owner's data: a change made in the owner's name reaches the owner, not only the version history.
            app_settings.tell_owners(app_settings.BY_KEY['screen_copies_blocked'].label, f'{was} -> {now}')
