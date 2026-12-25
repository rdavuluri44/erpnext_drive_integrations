"""Admin work on a computer (P364), at /admin-computer: the admin reads the settings and the people and starts a change
that only their key phone can confirm. The page saves nothing; `custom_hr.computer_changes` checks the person, the
sign-in and the change again on every call."""
import frappe
from frappe import _

from erpnext_drive_integrations.custom_hr import admin_phone

no_cache = 1


def get_context(context):
    # Shown inside our own Desk, never inside another site (design, T12).
    frappe.local.response_headers['Content-Security-Policy'] = "frame-ancestors 'self'"
    user = frappe.session.user
    if user == 'Guest':
        frappe.local.flags.redirect_location = '/login?redirect-to=%2Fadmin-computer'
        raise frappe.Redirect
    context.no_cache = 1
    context.show_sidebar = False
    context.title = 'Admin work on a computer'
    if user in admin_phone.PROTECTED_USERS or not set(admin_phone.MAY) & set(frappe.get_roles(user)):
        context.http_status_code = 403
        context.refusal = _('Only the admin can do this.')
        return context
    context.csrf_token = frappe.sessions.get_csrf_token()
    return context
