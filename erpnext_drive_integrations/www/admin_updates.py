"""Updates of the Windows client (P198), at /admin-updates: an administrator sees what is out and asks for an approval; only a
key phone approves. The page changes nothing: `desktop_updates.service` checks the person, the sign-in and the request again
on every call. Written with AI assistance (Claude)."""
import frappe
from frappe import _

from erpnext_drive_integrations.custom_hr import admin_phone
from erpnext_drive_integrations.desktop_updates import products

no_cache = 1


def get_context(context):
    # Shown inside our own Desk, never inside another site, as /admin-computer.
    frappe.local.response_headers['Content-Security-Policy'] = "frame-ancestors 'self'"
    user = frappe.session.user
    if user == 'Guest':
        frappe.local.flags.redirect_location = '/login?redirect-to=%2Fadmin-updates'
        raise frappe.Redirect
    context.no_cache = 1
    context.show_sidebar = False
    context.title = products.WINDOWS.label
    if user in admin_phone.PROTECTED_USERS or not set(admin_phone.MAY) & set(frappe.get_roles(user)):
        context.http_status_code = 403
        context.refusal = _('Only the admin can do this.')
        return context
    context.csrf_token = frappe.sessions.get_csrf_token()
    return context
