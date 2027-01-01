"""After every install and migrate: no settings page keeps an empty box whose setting has a default.

Frappe writes a Single's defaults only when the page is first made, so a setting that comes with an update is stored
empty on a site that has the page. Our code reads empty as the default, but the Desk sends an empty number box as 0,
and a page whose range does not hold 0 then refuses every save. `fill` writes into each such box the value that applies
now, asked from the page's own reader. It is not always the default: an empty number that is read as 0 where 0 is
allowed is 0 in force (`rekey_auto`), and some values follow another box. So nothing that applies changes, but for one
rare case: a number of Notification Service Settings stored as empty text sets that whole page aside today (its defaults
apply); once it is filled, the page's saved values apply again.

Left alone: a box that holds anything, 0 and values out of range included; a setting without a default; a page that was
never made (its Desk form shows all the defaults by itself, and one written row would end that).

A page is locked only when a box of it must be filled. A save made after the page is locked waits. One made shortly
before may stop the migrate, as a deadlock does (the database refuses the lock, `custom_hr/request_log.py`); run it
again.

Every settings page (Single) of the app is in `PAGES` or named here; tests/test_settings_fill.py fails for a new one
that is neither:
* Field Face Settings and Thin Client Profile Settings have their own step (`custom_hr.face_settings.materialise`,
  `thinclient_sessions.setup.store_defaults`);
* Desk App Access, Commands and Mailbox Administration have no setting with a default;
* Cockpit Settings has one, the tick box `use_own_cards`, off by default: empty is off already, and saves.

Written with AI assistance (Claude Code).
"""
import json

import frappe


def _phone_app():
    # The defaults, not `values()`: a security box emptied around the page stays held and reported (check_settings).
    from erpnext_drive_integrations.custom_hr import app_settings
    return {setting.key: setting.fallback() for setting in app_settings.SETTINGS}


def _approvals():
    from erpnext_drive_integrations.custom_hr import approval_rules, teams
    return {approval_rules.field(key): value for key, value in teams.settings().items()}


def _exceptions():
    from erpnext_drive_integrations.custom_hr import attendance_exception
    return attendance_exception.settings()


def _sign_up():
    from erpnext_drive_integrations.phone_app import signup
    return signup.settings()


def _crash():
    from erpnext_drive_integrations.phone_app import crash
    return crash.settings()


def _file_links():
    from erpnext_drive_integrations.file_links import service
    return service.settings()


def _outside_chat():
    from erpnext_drive_integrations.outside_chat import service
    return service.settings()


def _notifications():
    from erpnext_drive_integrations.notifications import mail, service
    timing = service.timing()
    return {**{key: getattr(timing, key) for key in service.SETTING_FIELDS}, **mail.numbers(),
            **{key: mail._switch(key) for key in ('mail_alerts', 'mail_quiet_at_night')}}


def _sign_in():
    from erpnext_drive_integrations.portal import mobile, trace
    return {'max_sign_in_days': mobile.max_sign_in_days(), 'trace_keep_days': trace.keep_days()}


def _mail_check():
    from erpnext_drive_integrations.onboarding import monitor
    return monitor.settings()


def _desk_web():
    from erpnext_drive_integrations.portal import site_locale, web_app
    return {**web_app.settings(), **web_app.settings(web_app.NAME_SETTINGS), site_locale.FIELD: site_locale.settings()['name']}


def _file_tabs():
    from erpnext_drive_integrations.portal import file_tabs
    return file_tabs.settings()


def _websites():
    from erpnext_drive_integrations.thinclient_sessions import web_sites
    # 0 and out of range count as the default there; the ticks are off when empty.
    return {**web_sites.settings(frappe.db.get_singles_dict('Thin Client Web Sites') or {}), 'all_thin_clients_new': 0}


def _file_rule():
    from erpnext_drive_integrations.file_links import rule_table
    return rule_table.settings()


def _file_archive():
    from erpnext_drive_integrations.file_archive import service
    return service.settings()


def _purchase_dates():
    from erpnext_drive_integrations.purchase_dates import service
    return service.settings()


# Each settings page and what applies on it now, {field: value}.
PAGES = {
    'Phone App Settings': _phone_app,
    'Field Approval Settings': _approvals,
    'Field Attendance Exception Settings': _exceptions,
    'Phone Sign-up Settings': _sign_up,
    'App Crash Settings': _crash,
    'File Link Settings': _file_links,
    'Outside Chat Settings': _outside_chat,
    'Notification Service Settings': _notifications,
    'Native Sign-in Settings': _sign_in,
    'Mail Check Settings': _mail_check,
    'Desk Web Settings': _desk_web,
    'Desk File Tab Settings': _file_tabs,
    'Thin Client Web Sites': _websites,
    'File Archive Settings': _file_archive,
    'File Rule': _file_rule,
    'Purchase Date Settings': _purchase_dates,
}


def _text(value):
    """As a Single holds it: a yes/no 1 or 0, a list one item a line, a time of day as text."""
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (list, tuple)):
        return '\n'.join(value)
    return value if isinstance(value, int) else str(value)


def _empty(doctype, lock=False):
    """The fields with a default whose box is empty, {name: field}; none on a page that was never made."""
    stored = frappe.db.get_singles_dict(doctype, for_update=lock)
    return {field.fieldname: field for field in frappe.get_meta(doctype).fields
            if field.default not in (None, '') and stored.get(field.fieldname) in (None, '')} if stored else {}


def _fill_page(doctype, in_force):
    # Without a lock first: a lock can stop the migrate (module text), and nearly always nothing is empty.
    if not frappe.db.exists('DocType', doctype) or not _empty(doctype):
        return
    empty = _empty(doctype, lock=True)
    if not empty:
        return
    values = in_force()
    missing = {key: _text(values[key]) for key in empty if key in values}
    if not missing:
        return
    frappe.db.set_single_value(doctype, dict(missing))   # a copy: Frappe writes `modified` and `modified_by` into the one it gets
    _record(doctype, missing,
            [empty[key].label for key, value in missing.items() if str(value) != str(empty[key].default)])


def _record(doctype, missing, not_default):
    """One row in the page's own version history, in Frappe's form (its Version: get_diff), because set_single_value
    writes none. The Desk shows it as any save: who, when, each setting by its label, "by an update"."""
    source = 'by an update'
    if not_default:
        source += f" (not the default, because something else applied: {', '.join(not_default)})"
    frappe.get_doc({'doctype': 'Version', 'ref_doctype': doctype, 'docname': doctype, 'data': json.dumps({
        'changed': [[key, '', str(value)] for key, value in missing.items()],
        'updater_reference': {'label': source}})}).insert(ignore_permissions=True)


def fill():
    """after_install, after_migrate. A page that fails is undone and logged; the others are still filled and the migrate
    goes on. Not after a deadlock: the database has undone the whole transaction then, other steps' work too."""
    for doctype, in_force in PAGES.items():
        frappe.db.savepoint('settings_fill')
        try:
            _fill_page(doctype, in_force)
        except frappe.QueryDeadlockError:
            raise
        except Exception:  # noqa: BLE001 - an empty box must never stop a migrate
            frappe.db.rollback(save_point='settings_fill')
            frappe.log_error(title=f'{doctype}: empty boxes not filled')
