"""Phone app server parts (P150 crash reports, Cockpit cards). Feature switch `phone_app` in cloud_features."""
# The daily clean-up of old crash reports is registered in the app's hooks.py, outside the feature switch, so
# reports are still deleted on time after the feature is switched off.
scheduler_events = {
    "hourly": ["erpnext_drive_integrations.phone_app.crash.check_rising"],
}
after_migrate = ["erpnext_drive_integrations.phone_app.cockpit.ensure_default_cards"]
