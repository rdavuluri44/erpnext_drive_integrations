"""Mobile push hooks (feature switch `mobile_push` in cloud_features). The triggers are the notification service's."""
doc_events = {
    "User": {"on_update": "erpnext_drive_integrations.mobile_push.events.on_user_update"},
}
_sender = "erpnext_drive_integrations.mobile_push.sender."
# P299: every minute the sends whose next try has come are queued again; every 5 minutes the watchdog looks at them.
scheduler_events = {"daily": ["erpnext_drive_integrations.mobile_push.events.clean_up"],
                    "cron": {"* * * * *": [_sender + "sweep"], "*/5 * * * *": [_sender + "watchdog"]}}
