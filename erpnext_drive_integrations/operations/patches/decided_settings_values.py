"""P371: the five settings values the owner decided on 23 December 2026, set once at the update that brings P371.

Before P371 these boxes could be stored empty, and their readers turned empty into 0, so what ran differed from the
page default. Once the after-migrate fill gives every empty box its default, the owner decided what each one is:
- Notification Service Settings `notice_mail` (the unread-notice reminder mail): on, 1 (the default; off before);
- Outside Chat Settings `working_start_hour`: 9 (the default; 0 before);
- Outside Chat Settings `move_messages_max` (earlier messages moved with a thread): 10 (the default; 0 before);
- Phone Sign-up Settings `rekey_auto` (automatic re-key): off, 0, as it ran (the default is on);
- File Link Settings `erp_mail_print_as_link` (a mailed ERP document's PDF goes as a link): off, 0, as it ran (the
  default is on).

Each is set only while the page still holds what it held before the decision: empty, or 0 for the three that change
(0 is what ran, and what a data fix may have stored). A value an admin set since is kept and reported. A patch runs
in the migrate before the after-migrate fill, so the two kept at 0 are stored before the fill could give them their
default 1. A fresh site never runs it (its pages start with their defaults). What is set is logged on each page
(history and timeline) and printed in the migrate output.
"""
from erpnext_drive_integrations.file_links.rules import SETTINGS_DOCTYPE as FILE_LINKS
from erpnext_drive_integrations.notifications.service import SETTINGS as NOTIFICATIONS
from erpnext_drive_integrations.operations import settings_defaults
from erpnext_drive_integrations.outside_chat.rules import SETTINGS_DOCTYPE as OUTSIDE_CHAT
from erpnext_drive_integrations.phone_app.signup_rules import SETTINGS_DOCTYPE as SIGN_UP

REASON = 'P371, decided by the owner on 23 December 2026'
DECIDED = [
    [NOTIFICATIONS, 'notice_mail', 1, ['', 0]],
    [OUTSIDE_CHAT, 'working_start_hour', 9, ['', 0]],
    [OUTSIDE_CHAT, 'move_messages_max', 10, ['', 0]],
    [SIGN_UP, 'rekey_auto', 0, ['']],
    [FILE_LINKS, 'erp_mail_print_as_link', 0, ['']],
]


def execute():
    settings_defaults.set_decided(DECIDED, REASON)
