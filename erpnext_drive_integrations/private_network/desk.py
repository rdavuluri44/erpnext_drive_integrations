"""The Devices entry in the Desk's application menu (P196): only on sites with private-network settings, only for
administrators. P234: "Thin clients waiting", only on sites with the approval service (P235: or with the
company's enrolment, shown there), only for the admin."""
import frappe

from erpnext_drive_integrations.private_network import api, rules

LOGO = '/assets/erpnext_drive_integrations/app-logos/external-devices.svg'


def entries():
    out = []
    try:
        settings = api.config()
    except rules.SettingsError:
        settings = None
    if settings and api.allowed(settings):
        out.append({'id': 'devices', 'name': 'Devices', 'url': '/private-network', 'logo': LOGO})
    # P235: also where the admin reads the company's enrolment code (cloud_thinclient_enrolment).
    if frappe.conf.get('cloud_thinclient_approval') or frappe.conf.get('cloud_thinclient_enrolment'):
        from erpnext_drive_integrations.private_network import waiting
        if waiting.is_admin():
            out.append({'id': 'thinclients-waiting', 'name': 'Thin clients waiting', 'url': '/thinclient-approvals',
                        'logo': LOGO})
    return out
