"""Phone app server parts (P150 crash reports, Cockpit cards, P82 phone sign-up). Feature switch `phone_app` in
cloud_features."""
# The daily clean-up of old crash reports is registered in the app's hooks.py, outside the feature switch, so
# reports are still deleted on time after the feature is switched off. The same for P82's sign-up sweep (a request's
# face photo is deleted when it expires, whatever the switch says).
scheduler_events = {
    "hourly": ["erpnext_drive_integrations.phone_app.crash.check_rising",
               "erpnext_drive_integrations.phone_app.number_check.sweep"],
    # Option A (10 December 2026): a receiver key Google lists as revoked is removed.
    "daily": ["erpnext_drive_integrations.phone_app.number_check.key_sweep"],
    # P184: the receiver phone's missed check-ins (owner, 5 December 2026).
    "cron": {"*/5 * * * *": ["erpnext_drive_integrations.phone_app.number_check.watch"]},
}
after_migrate = ["erpnext_drive_integrations.phone_app.cockpit.ensure_default_cards",
                 "erpnext_drive_integrations.phone_app.number_check.ensure_role"]
# P82 (#225 L9): the phone sign-up's invitation address, when it opens in a browser (www/erp_mobile_invite).
website_route_rules = [{'from_route': '/erp-mobile-invite', 'to_route': 'erp_mobile_invite'},
                       # P184: the vendor's number check page (open; calls phone_app/vendor_check.py).
                       {'from_route': '/verify-my-number', 'to_route': 'verify_my_number'}]
