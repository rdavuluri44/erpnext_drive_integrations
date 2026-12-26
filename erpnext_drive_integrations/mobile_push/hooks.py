"""Mobile push hooks (feature switch `mobile_push` in cloud_features). The triggers are the notification service's,
except the one alert that a person's own access changed (P396, events.py)."""
doc_events = {
    "User": {"on_update": "erpnext_drive_integrations.mobile_push.events.on_user_update"},
    # P396: who joined, left or changed their place in the site's team is told that their access changed.
    "Field Site": {"on_update": "erpnext_drive_integrations.mobile_push.events.on_site_update"},
}
_sender = "erpnext_drive_integrations.mobile_push.sender."
# P299: every minute the sends whose next try has come are queued again; every 5 minutes the watchdog looks at them.
scheduler_events = {"daily": ["erpnext_drive_integrations.mobile_push.events.clean_up"],
                    "cron": {"* * * * *": [_sender + "sweep"], "*/5 * * * *": [_sender + "watchdog"]}}
