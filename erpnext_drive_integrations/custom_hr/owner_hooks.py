"""The owner and the administrators (P398): the guards' registrations (administrators.py, owner_recovery.py).

The app's root hooks.py loads this fragment always, whatever features a site switches off. It imports nothing.
"""
A = "erpnext_drive_integrations.custom_hr.administrators."
R = "erpnext_drive_integrations.custom_hr.owner_recovery."
O = "erpnext_drive_integrations.custom_hr.ownership."


def _all(handler, *events):
    return {event: handler for event in events}


doc_events = {
    "*": {"before_rename": A + "guard_merge"},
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
    "Custom Role": _all(A + "guard_custom_role", "validate", "on_trash"),
    "Property Setter": _all(A + "guard_property", "validate", "on_trash"),
    "Custom Field": {**_all(A + "guard_custom_field", "validate", "on_trash"), "before_validate": A + "keep_level"},
    "DocShare": _all(A + "guard_share", "validate"),
    "DocType": _all(A + "guard_doctype", "validate", "before_rename", "on_trash"),
    "OAuth Client": _all(A + "guard_oauth_client", "validate", "before_rename", "on_trash"),
    "Report": _all(A + "guard_report", "validate"),
    "User Permission": _all(A + "guard_user_permission", "validate", "on_trash"),
    **{each: _all(A + "guard_server_only", "validate", "before_rename", "on_trash")
       for each in ("Server Script", "Package Import", "Social Login Key", "LDAP Settings", "Installed Applications",
                    "Installed Application",
                    # Frappe's automations and its assistant run as the built-in account and send records out. We use neither.
                    "Automation Flow", "Automation Settings", "Automation Trigger Queue", "Flow Agent", "Flow Provider", "Flow Model",
                    "Flow Tool", "Flow Trigger", "Flow Skill", "Flow Settings", "Flow Knowledge Base", "Flow Knowledge Source",
                    "Flow Knowledge Settings")},
    "Field Face Enrolment": {**_all(R + "guard_face", "validate", "on_trash"), "before_rename": R + "guard_rename"},
    "System Settings": {"on_update": O + "zone_changed"},
    "Employee": {"validate": [R + "guard_employee", A + "guard_employee"],
                 "on_update": "erpnext_drive_integrations.custom_hr.installed.after_employee", "on_trash": R + "guard_employee", "before_rename": R + "guard_rename"},
    "Department": {"validate": A + "guard_department"},
}
# After Frappe signed the caller in, whatever they came with (a cookie, a token, an API key).
auth_hooks = ["erpnext_drive_integrations.custom_hr.personal_insights.remember_caller", A + "check_request"]
before_request = [A + "refuse_backup_download"]
after_request = [O + "hide_secrets"]
on_login = [A + "refuse_login"]
on_logout = ["erpnext_drive_integrations.custom_hr.full_rights.signed_out"]
scheduler_events = {"hourly": [A + "check", "erpnext_drive_integrations.custom_hr.installed.look_for_leavers"],
                    "cron": {"* * * * *": ["erpnext_drive_integrations.custom_hr.app_passwords.tick"],
                             "*/5 * * * *": ["erpnext_drive_integrations.custom_hr.content_guard.compare",
                                             "erpnext_drive_integrations.custom_hr.mailbox_access.tidy",
                                             "erpnext_drive_integrations.custom_hr.full_rights.tick",
                                             R + "send_mails", A + "finish_lifts"]}}
# What the owner reads on Monday beside the administrators' own pages (admin_record).
admin_record_told = ["erpnext_drive_integrations.custom_hr.mailbox_access.report_lines",
                     "erpnext_drive_integrations.custom_hr.content_guard.report_lines",
                     "erpnext_drive_integrations.custom_hr.personal_told.report_lines",
                     "erpnext_drive_integrations.custom_hr.full_rights.report_lines"]
after_install = [O + "setup"]
after_migrate = [O + "setup", "erpnext_drive_integrations.custom_hr.personal_roles.settle",
                 A + "check",   # after settle: what a migrate takes is nobody's attack
                 "erpnext_drive_integrations.custom_hr.personal_insights.clear_copies"]
U = "frappe.core.doctype.user_permission.user_permission."
W = "frappe.desk.page.setup_wizard.setup_wizard."
override_whitelisted_methods = {"frappe.desk.doctype.system_console.system_console.execute_code": A + "console_execute",
                                **{W + call: A + call for call in ("setup_complete", "complete_app_setup",
                                                                   "initialize_system_settings_and_user")},
                                **{U + call: A + call for call in ("clear_user_permissions", "add_user_permissions")},
                                "frappe.integrations.frappe_providers.cloud_settings.pilot_request": A + "pilot_request",
                                "erpnext.setup.doctype.employee.employee.create_user": A + "create_user"}
extend_doctype_class = {"Insights Data Source v3": A + "InsightsSource", "Employee Transfer": A + "TransferKeepsAccount",
                        "Customize Form": A + "CustomizeGuard"}
has_permission = {each: A + "may_see_token" for each in ("OAuth Bearer Token", "OAuth Authorization Code")}
permission_query_conditions = {each: A + "tokens_shown" for each in has_permission}
# Who installs the heads, the HR Head and the administrators (installed.py). Beside the rules above, never in their place.
I = "erpnext_drive_integrations.custom_hr.installed."
doc_events["User"]["before_save"] = I + "guard_two_roles"
doc_events["User"]["on_update"] = [A + "after_user", I + "after_account"]
doc_events["Role Profile"]["before_save"] = I + "guard_profile"
doc_events["Has Role"].update(on_update=I + "guard_role_row", after_delete=I + "guard_role_row")
doc_events.setdefault("Department", {})["after_rename"] = I + "department_renamed"
