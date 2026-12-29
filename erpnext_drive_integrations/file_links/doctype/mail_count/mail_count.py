"""Mail Count (P17): numbers of mails between colleagues for each day, written only by `file_links/inside_mail.py`."""
from frappe.model.document import Document

from erpnext_drive_integrations.file_links import guards


class MailCount(Document):
    def validate(self):
        guards.request_write(self)

    def on_trash(self):
        guards.request_keep(self)
