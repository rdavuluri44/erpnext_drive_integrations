"""Mail Written To (P397): written only by `file_links`, kept as long as mail (`guards.py`)."""
from frappe.model.document import Document

from erpnext_drive_integrations.file_links import guards


class MailWrittenTo(Document):
    def validate(self):
        guards.request_write(self)

    def on_trash(self):
        guards.request_keep(self)
