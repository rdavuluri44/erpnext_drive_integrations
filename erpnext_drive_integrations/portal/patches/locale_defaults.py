"""The site's locale (owner, 22 December 2026): store the default (India) in Desk Web Settings when none is stored,
then write the locale's System Settings values that are still untouched. Runs once, at the update that brings it."""
from erpnext_drive_integrations.portal import site_locale


def execute():
    site_locale.install_defaults()
