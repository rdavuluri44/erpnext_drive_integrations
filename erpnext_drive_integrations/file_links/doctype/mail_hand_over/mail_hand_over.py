"""Mail Hand Over (P182): written only by `file_links/mail_files.py` and `mail_server.py`."""
from frappe.model.document import Document

from erpnext_drive_integrations.file_links import guards


class MailHandOver(Document):
    def validate(self):
        guards.link_write(self)

    def on_trash(self):
        guards.keep(self)
