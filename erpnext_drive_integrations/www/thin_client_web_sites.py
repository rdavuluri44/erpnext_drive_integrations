"""The thin clients' web sites list for administrators (P374): the sites the Web window may open, the addresses each
needs, the camera and microphone tick, and the blocked addresses a site's page asked for. Every call is checked again
in `thinclient_sessions.web_sites_api`."""
import frappe

from erpnext_drive_integrations.thinclient_sessions import web_sites_api

no_cache = 1


def get_context(context):
    if frappe.session.user == 'Guest':
        frappe.local.flags.redirect_location = '/login?redirect-to=%2Fthin-client-web-sites'
        raise frappe.Redirect
    if not web_sites_api.may_manage():
        raise frappe.PermissionError
    context.no_cache = 1
    context.show_sidebar = False
    context.title = 'Web sites on thin clients'
    context.csrf_token = frappe.sessions.get_csrf_token()
    return context
