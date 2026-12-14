"""Thin clients waiting (P234): the admin's page. The list and both actions come from `private_network.waiting`,
which checks the person again on every call."""
import frappe

from erpnext_drive_integrations.private_network import thinclient_approval as rules, waiting

no_cache = 1


def get_context(context):
    if frappe.session.user == 'Guest':
        frappe.local.flags.redirect_location = '/login?redirect-to=%2Fthinclient-approvals'
        raise frappe.Redirect
    if not waiting.is_admin():
        raise frappe.PermissionError
    from erpnext_drive_integrations.custom_hr import app_settings
    context.no_cache = 1
    context.show_sidebar = False
    context.title = 'Thin clients waiting'
    context.csrf_token = frappe.sessions.get_csrf_token()
    context.configured = bool(frappe.conf.get('cloud_thinclient_approval'))
    context.minutes = app_settings.value('thinclient_waiting_minutes')
    context.typed = rules.TYPED
    context.enrolment, context.enrolment_error, context.published = enrolment()
    return context


def enrolment():
    """P235: the company's Universal Client enrolment (server and code) for the admin, and whether the published
    enrolment has that code. (settings or None, the config's error or '', (status, sentence) or None)."""
    from erpnext_drive_integrations.private_network import thinclient_enrolment as enrol
    try:
        settings = enrol.config(frappe.conf.get('cloud_thinclient_enrolment'))
    except enrol.ConfigError as exc:
        return None, str(exc), None
    if not settings:
        return None, '', None
    status = enrol.published(settings)
    return settings, '', (status, enrol.PUBLISHED[status])
