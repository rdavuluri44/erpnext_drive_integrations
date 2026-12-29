"""File Kind (P182): written only by `file_links/kinds.py`."""
from frappe.model.document import Document

from erpnext_drive_integrations.file_links import guards


class FileKind(Document):
    def validate(self):
        guards.link_write(self)

    def on_trash(self):
        guards.keep(self)
