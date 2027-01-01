"""A scheduled report's mail holds only the link (owner, 31 December 2026: "build scheduled reports with only the link, table off by
default").

Until then `erp_report_in_text` was 1. The fill after a migrate stores every value, so the old default sits in the database like a
choice. A stored 1 becomes 0, with one line in the migrate output and the change in the page's history. Running again finds no 1. A 1
somebody chose on purpose before this looks the same and changes too: an admin can put it back.
"""
from erpnext_drive_integrations.operations import settings_defaults

REASON = 'scheduled reports go out as a link only, decided by the owner on 31 December 2026'
DECIDED = [['File Link Settings', 'erp_report_in_text', 0, [1]]]


def execute():
    settings_defaults.set_decided(DECIDED, REASON)
