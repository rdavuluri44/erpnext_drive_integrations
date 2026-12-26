"""The owner and the administrators (P398): the guards' registrations (administrators.py, owner_recovery.py).

The app's root hooks.py loads this fragment always, whatever features a site switches off. It imports nothing.
"""
A = "erpnext_drive_integrations.custom_hr.administrators."
R = "erpnext_drive_integrations.custom_hr.owner_recovery."
O = "erpnext_drive_integrations.custom_hr.ownership."


def _all(handler, *events):
    return {event: handler for event in events}


doc_events = {
    "User": {**_all(A + "guard_user", "validate", "before_rename", "on_trash"),
             **_all(A + "after_user", "on_update"), "after_rename": A + "after_rename",
             "after_delete": A + "after_user_deleted"},
    "Has Role": _all(A + "guard_role_row", "before_insert", "validate", "on_trash"),
    "User Role Profile": _all(A + "guard_profile_row", "before_insert", "validate", "on_trash"),
    **{row: _all(A + "guard_account_row", "before_insert", "validate", "on_trash")
       for row in ("User Social Login", "Block Module", "User Email")},
    "Role Profile": _all(A + "guard_profile", "validate", "before_rename", "on_trash"),
    "Role": _all(A + "guard_role", "validate", "before_rename", "on_trash"),
    "Custom DocPerm": _all(A + "guard_permission", "validate", "on_trash"),
    "DocShare": _all(A + "guard_share", "validate"),
    "DocType": _all(A + "guard_doctype", "validate", "before_rename", "on_trash"),
    "OAuth Client": _all(A + "guard_oauth_client", "validate", "before_rename", "on_trash"),
    "Report": _all(A + "guard_report", "validate"),
    "User Permission": _all(A + "guard_user_permission", "validate", "on_trash"),
    **{each: _all(A + "guard_server_only", "validate", "before_rename", "on_trash")
       for each in ("Server Script", "Package Import", "Social Login Key", "LDAP Settings", "Installed Applications",
                    "Installed Application")},
    "Field Face Enrolment": {**_all(R + "guard_face", "validate", "on_trash"), "before_rename": R + "guard_rename"},
    "System Settings": {"on_update": O + "zone_changed"},
    "Employee": {**_all(R + "guard_employee", "validate", "on_trash"), "before_rename": R + "guard_rename"},
}
# After Frappe signed the caller in, whatever they came with (a cookie, a token, an API key).
auth_hooks = [A + "check_request"]
before_request = [A + "refuse_backup_download"]
on_login = [A + "refuse_login"]
scheduler_events = {"hourly": [A + "check"]}
after_install = [O + "setup"]
after_migrate = [O + "setup"]
W = "frappe.desk.page.setup_wizard.setup_wizard."
override_whitelisted_methods = {"frappe.desk.doctype.system_console.system_console.execute_code": A + "console_execute",
                                **{W + call: A + call for call in ("setup_complete", "complete_app_setup",
                                                                   "initialize_system_settings_and_user")},
                                "frappe.integrations.frappe_providers.cloud_settings.pilot_request": A + "pilot_request"}
extend_doctype_class = {"Insights Data Source v3": A + "InsightsSource"}
has_permission = {each: A + "may_see_token" for each in ("OAuth Bearer Token", "OAuth Authorization Code")}
permission_query_conditions = {each: A + "tokens_shown" for each in has_permission}
