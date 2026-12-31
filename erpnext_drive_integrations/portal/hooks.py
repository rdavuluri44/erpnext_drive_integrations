app_name = "cloud_integration"
app_title = 'place-holder'
app_publisher = "Cloud"
app_description = "Approved SSO and shared-browser logout"
app_email = "postmaster@example.com"
app_license = "MIT"
before_request = ["erpnext_drive_integrations.portal.guard.refuse_rpc_cmd",
                  "erpnext_drive_integrations.portal.trace.before_request",  # P336: the start of `server_ms`
                  "erpnext_drive_integrations.portal.sso.before_request",
                  "erpnext_drive_integrations.portal.mobile.refuse_expired_refresh",  # P134: maximum sign-in age
                  "erpnext_drive_integrations.portal.mobile.guard_refresh",  # RT-1: renewal grace and reuse
                  "erpnext_drive_integrations.portal.mobile.renew_stale_browser_sign_in"]
on_login = "erpnext_drive_integrations.portal.sso.on_login"
on_session_creation = "erpnext_drive_integrations.portal.sso.on_session_creation"
on_logout = ["erpnext_drive_integrations.portal.push.on_logout", "erpnext_drive_integrations.portal.sso.on_logout"]
override_whitelisted_methods = {
    "frappe.integrations.oauth2_logins.custom": "erpnext_drive_integrations.portal.sso.callback",
    # P198: the phone app revokes its token at sign-out; the person's computers are signed out with it.
    "frappe.integrations.oauth2.revoke_token": "erpnext_drive_integrations.portal.phone_signout.revoke_token",
}
app_include_js = ['/assets/erpnext_drive_integrations/push-client.js?v=20261106-push2', '/assets/erpnext_drive_integrations/session.js?v=20261229-reload']
web_include_js = ['/assets/erpnext_drive_integrations/push-client.js?v=20261106-push2', '/assets/erpnext_drive_integrations/session.js?v=20261229-reload']

after_request = ['erpnext_drive_integrations.portal.sso.after_request',
                 'erpnext_drive_integrations.portal.trace.after_request']  # TR-1: the admin's trace

boot_session = []

doc_events = {"User": {"validate": "erpnext_drive_integrations.portal.combined.new_central_user"}}
after_migrate = ["erpnext_drive_integrations.portal.combined.configure",
                 "erpnext_drive_integrations.portal.native_app.ensure_client",  # P134: the native app's OAuth client
                 "erpnext_drive_integrations.portal.mobile.init_state"]  # P134: the registry's new columns, once

before_migrate = "erpnext_drive_integrations.portal.combined.prepare"
fixtures = [{"dt": "Role", "filters": [["name", "=", "Mailbox Administrator"]]}]

# Native phone-app OAuth session binding
auth_hooks = ["erpnext_drive_integrations.portal.mobile.validate"]
doc_events.update({"OAuth Authorization Code": {"after_insert": "erpnext_drive_integrations.portal.mobile.code_created"}, "OAuth Bearer Token": {"after_insert": "erpnext_drive_integrations.portal.mobile.token_created", "on_update": "erpnext_drive_integrations.portal.phone_signout.token_changed", "on_trash": "erpnext_drive_integrations.portal.phone_signout.token_changed"}})
scheduler_events = {"cron": {"* * * * *": ["erpnext_drive_integrations.portal.mobile.cleanup", "erpnext_drive_integrations.portal.push.cleanup",
                                           "erpnext_drive_integrations.portal.browser_block.sync",
                                           "erpnext_drive_integrations.portal.phone_signout.retry",
                                           "erpnext_drive_integrations.portal.same_person.tell"]},  # P198
                    "hourly": ["erpnext_drive_integrations.portal.browser_block.compare"],
                    "daily": ["erpnext_drive_integrations.portal.trace.sweep"]}  # TR-1: the trace's keep time

doc_events.update({"Notification Log":{"after_insert":"erpnext_drive_integrations.portal.push.notification_created"},"Workflow Action":{"after_insert":"erpnext_drive_integrations.portal.push.workflow_created"}})

# Native desktop preview for independently installed app menus.
app_include_js += []

website_route_rules = (globals().get('website_route_rules') or []) + [{'from_route':'/','to_route':'place_holder'}]

app_include_js = (globals().get('app_include_js') or []) + ['/assets/erpnext_drive_integrations/two-level-menu-20261202.js?v=1', '/assets/erpnext_drive_integrations/module-header-20261115.js?v=15', '/assets/erpnext_drive_integrations/narrow-layout-20261201.js?v=2']

# P31 (owner, 2 December 2026): the Desk keeps its own search; a small helper lets "/" focus it, as in many web apps.
app_include_js = (globals().get('app_include_js') or []) + ['/assets/erpnext_drive_integrations/slash-search-20261202.js?v=1']

website_route_rules += [{'from_route':'/signed-out','to_route':'signed_out'}]
# P134: the phone app's ERP sign-in return address, when it opens in a browser (www/signed_in); outside /app.
website_route_rules += [{'from_route':'/signed-in','to_route':'signed_in'}]

# P148: the phone app's mail sign-in return address, when it opens in a browser (www/mail_signed_in).
website_route_rules += [{'from_route':'/mail-signed-in','to_route':'mail_signed_in'}]
# P147: the phone app's chat sign-in return address, when it opens in a browser (www/chat_signed_in).
website_route_rules += [{'from_route':'/chat-signed-in','to_route':'chat_signed_in'}]

# P31 (owner, 2 December 2026): the keyword "Command" field is removed; the Desk keeps its own search.
# A small helper lets "/" focus that search, as in many web apps.
app_include_js = (globals().get('app_include_js') or []) + ['/assets/erpnext_drive_integrations/slash-search-20261202.js?v=1']
