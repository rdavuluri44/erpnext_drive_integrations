"""One limit of 5 days for what is typed in or sent later (owner, 30 December 2026: "go, one limit of 5 days for everything").

Until then `late_save_max_days` was 7. Saving the Phone App Settings page, or the fill after a migrate, stores every value, so the old
default sits in the database like a choice. A stored 7 becomes 5, with one line in the migrate output and the change in the page's
history; any other number, or none, stays (none reads as the new default). Running again changes nothing. A 7 somebody typed on
purpose looks the same as the old default and changes too: the page's history says so, and an admin can put it back.
"""
from erpnext_drive_integrations.custom_hr import app_settings
from erpnext_drive_integrations.operations import settings_defaults

REASON = 'one limit of 5 days, decided by the owner on 30 December 2026'
DECIDED = [[app_settings.DOCTYPE, 'late_save_max_days', 5, [7]]]


def execute():
    settings_defaults.set_decided(DECIDED, REASON)
