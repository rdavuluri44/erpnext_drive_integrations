"""File Link Event (P182): one row of a link's download record. Written once by `file_links/service.py`; nothing
changes or deletes it, so it stays the record of who opened and downloaded what, and when."""
from frappe.model.document import Document

from erpnext_drive_integrations.file_links import guards


class FileLinkEvent(Document):
    def validate(self):
        guards.event_write(self)

    def on_trash(self):
        guards.keep(self)
