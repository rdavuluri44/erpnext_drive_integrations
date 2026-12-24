"""The Admin tab "Thin clients" at /thin-clients (P369 step 1; owner, 22 December 2026: "all thinclients in one tab with
status marked and filterable, sortable"; "even better if we can put them in same tab under different sections like
local send, thinclients, etc"). Up to three sections, each for those the page it replaces let in:

- Thin clients: every thin client and its desks, waiting for approval, online or offline, with Approve on a waiting
  one (System Manager, as "Thin clients waiting", P234; `private_network.waiting.thin_clients`);
- Sessions: the session log (its readers, as "Thin client sessions", P236; `thinclient_sessions.api`);
- LocalSend transfers: who sent whom which file (System Manager, P311; `thinclient_sessions.localsend_api.transfers`).

Every call checks the person again."""
import frappe

no_cache = 1


def get_context(context):
    if frappe.session.user == 'Guest':
        frappe.local.flags.redirect_location = '/login?redirect-to=%2Fthin-clients'
        raise frappe.Redirect
    from erpnext_drive_integrations.admin_board import desk
    context.sections = desk.sections()
    if not context.sections:
        raise frappe.PermissionError
    context.no_cache = 1
    context.show_sidebar = False
    context.title = 'Thin clients'
    context.csrf_token = frappe.sessions.get_csrf_token()
    if 'thin-clients' in context.sections:
        from erpnext_drive_integrations.custom_hr import app_settings
        from erpnext_drive_integrations.private_network import thinclient_approval as rules
        context.minutes = app_settings.value('thinclient_waiting_minutes')
        context.typed = rules.TYPED
    return context
