"""An arriving mail with a program is refused (owner, 31 December 2026: "build the refusal of programs by email into the current build").

Until then `mail_refuse_programs` was 0. Saving the File Link Settings page, or the fill after a migrate, stores every value, so the old
default sits in the database like a choice. A stored 0 becomes 1, once, with one line in the migrate output and the change in the page's
history; none stays none and reads as the new default. A 0 somebody chose looks the same and changes too; an admin can put it back. The
switch does nothing on a site without the mail server's filter (docs/guides/files-in-mail.md, section 6).
"""
from erpnext_drive_integrations.operations import settings_defaults

REASON = 'programs are not accepted by email, decided by the owner on 31 December 2026'
DECIDED = [['File Link Settings', 'mail_refuse_programs', 1, [0]]]


def execute():
    settings_defaults.set_decided(DECIDED, REASON)
