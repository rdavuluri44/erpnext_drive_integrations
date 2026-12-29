"""Outside communication through the company's Telegram bot (P178) hook fragment. Loaded only where
`cloud_features.outside_chat` is true: unlike the other features, this one is off unless switched on."""
# A link of the link page that belongs to an outsider asks here (files.py): is the person still known, send them a code, ...
file_link_outsiders = ["erpnext_drive_integrations.outside_chat.files.for_link"]
scheduler_events = {
    # The rooms follow the admin's list (also right after the list changes).
    "hourly": ["erpnext_drive_integrations.outside_chat.rooms.sync"],
    # What members wrote in the outside rooms is read and sent; what failed is tried again.
    # Every minute also: consents whose time has ended, and messages waiting at the front desk.
    "cron": {"* * * * *": ["erpnext_drive_integrations.outside_chat.rooms.pull",
                           "erpnext_drive_integrations.outside_chat.service.heal",
                           "erpnext_drive_integrations.outside_chat.service.expire_consents",
                           "erpnext_drive_integrations.outside_chat.service.check_waiting"]},
    # The admin's monthly reminder to review the member lists (on the setting's day of the month).
    "daily": ["erpnext_drive_integrations.outside_chat.service.review_reminder"],
}
