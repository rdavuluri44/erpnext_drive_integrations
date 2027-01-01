"""Thin clients' profiles and session log (P236) hook fragment: the role "Personal profile on thin clients" for every
new user and, once, for everyone at the first migrate; the daily retention job and the hourly job that closes sessions
no longer heard from; P311: the daily retention job of the LocalSend transfer record; P366: the weekly line of the
thin clients' TPM proofs; the boxes of Guest (guest_box.py): of people who left, and unused ones. The admin page is www/thin-client-sessions.html."""
after_migrate = ["erpnext_drive_integrations.thinclient_sessions.setup.install"]
doc_events = {
    "User": {"before_insert": "erpnext_drive_integrations.thinclient_sessions.setup.give_role",
             "after_delete": "erpnext_drive_integrations.thinclient_sessions.guest_box.user_deleted",
             "before_rename": "erpnext_drive_integrations.thinclient_sessions.guest_box.user_renames",
             "after_rename": "erpnext_drive_integrations.thinclient_sessions.guest_box.user_renamed"},
    "Employee": {"on_update": "erpnext_drive_integrations.thinclient_sessions.guest_box.employee_saved"},
}
scheduler_events = {
    "daily": ["erpnext_drive_integrations.thinclient_sessions.api.purge",
              "erpnext_drive_integrations.thinclient_sessions.guest_box.purge",
              "erpnext_drive_integrations.thinclient_sessions.localsend_api.purge",
              "erpnext_drive_integrations.thinclient_sessions.web_sites_api.purge",
              "erpnext_drive_integrations.private_network.phone_signin.clean_up"],
    # P422: whether the sign-in service still stands behind the sign-in by phone code
    "cron": {"*/5 * * * *": ["erpnext_drive_integrations.private_network.phone_signin.tick"],
             "* * * * *": ["erpnext_drive_integrations.private_network.phone_signin.sweep"]},
    "hourly": ["erpnext_drive_integrations.thinclient_sessions.api.close_stale",
               # P374: the websites list again when the settings publisher does not have it yet
               "erpnext_drive_integrations.thinclient_sessions.web_sites_api.publish_if_behind"],
    # P366 step 2: the week's TPM proofs, one line to the admin's inbox
    "weekly": ["erpnext_drive_integrations.private_network.tpm.weekly_line"],
}
