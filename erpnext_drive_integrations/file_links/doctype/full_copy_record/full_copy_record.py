"""Full Copy Record (P17): one full copy of a file sent by mail for a legal reason. Written once by `file_links/mail_links.py`;
nothing changes or deletes it."""
from frappe.model.document import Document

from erpnext_drive_integrations.file_links import guards


class FullCopyRecord(Document):
    def validate(self):
        guards.event_write(self)

    def on_trash(self):
        guards.keep(self)
