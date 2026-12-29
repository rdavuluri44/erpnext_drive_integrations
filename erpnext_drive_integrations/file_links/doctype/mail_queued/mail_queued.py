"""Mail Queued (P17): written only by `file_links`, removed after two days (`mail_queued.py`)."""
from frappe.model.document import Document

from erpnext_drive_integrations.file_links import guards


class MailQueued(Document):
    def validate(self):
        guards.request_write(self)

    def on_trash(self):
        guards.request_keep(self)
