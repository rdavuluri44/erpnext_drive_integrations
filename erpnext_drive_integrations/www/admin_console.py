"""The admin console at /admin-console: one place for an administrator on a computer. It reads; a change is started on
/admin-computer and confirmed on the admin's key phone. Every call of its views checks the person again on the server."""
import frappe

from erpnext_drive_integrations.admin_board import api

no_cache = 1

# The page's own files and calls and nothing else; shown inside our own Desk, never inside another site. session.js renews
# the proxy sign-in in a hidden frame, which these rules block (it leads to the sign-in service, another address): after its
# 8 hours the person reads "Your sign-in expired" with Reload, and reloading signs in again.
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; "
       "frame-ancestors 'self'; base-uri 'none'; form-action 'self'")


def get_context(context):
    frappe.local.response_headers['Content-Security-Policy'] = CSP
    if frappe.session.user == 'Guest':
        frappe.local.flags.redirect_location = '/login?redirect-to=%2Fadmin-console'
        raise frappe.Redirect
    context.no_cache = 1
    context.show_sidebar = False
    context.title = 'Admin'
    if not api.allowed():
        context.http_status_code = 403
        context.refusal = api.refusal()
        return context
    context.closed_views = '' if api.may_read_values() else 'settings people history'
    context.csrf_token = frappe.sessions.get_csrf_token()
    return context
