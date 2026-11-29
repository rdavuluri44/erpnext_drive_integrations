"""The Cameras entry in the Desk's application menu (P87): only on sites with camera settings, only for people
who may watch."""
import frappe

from erpnext_drive_integrations.cameras import api, rules

LOGO = '/assets/erpnext_drive_integrations/app-logos/external-cameras.svg'


def entries():
    try:
        settings = api.config()
    except rules.SettingsError:
        return []
    if not api.allowed(settings):
        return []
    return [{'id': 'cameras', 'name': 'Cameras', 'url': '/cameras', 'logo': LOGO}]
