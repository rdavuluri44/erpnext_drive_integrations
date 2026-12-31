"""The HR Head is told at noon what is still open (owner, 30 December 2026: "day need to be closed by noon of next day").

Until then `attendance_closing_head_hour` was 20. Saving the Phone App Settings page, or the fill after a migrate, stores every value, so
the old default sits in the database like a choice. A stored 20 becomes 12, with one line in the migrate output and the change in the page's
history; any other hour, or none, stays (none reads as the new default). Running again changes nothing. A 20 somebody typed on purpose
looks the same as the old default and changes too; an admin can put it back. Days already listed keep the hour they were given.
"""
from erpnext_drive_integrations.operations import settings_defaults

REASON = 'the day is closed by noon, decided by the owner on 30 December 2026'
DECIDED = [['Phone App Settings', 'attendance_closing_head_hour', 12, [20]]]


def execute():
    settings_defaults.set_decided(DECIDED, REASON)
