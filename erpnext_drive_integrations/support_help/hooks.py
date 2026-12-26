"""Help inside the Desk (P198, P347): hook fragment."""
# What the time decided is written down at the latest five minutes later; the calls themselves always look first.
scheduler_events = {"cron": {"*/5 * * * *": ["erpnext_drive_integrations.support_help.requests.sweep"]},
                    "daily": ["erpnext_drive_integrations.support_help.requests.purge"]}
