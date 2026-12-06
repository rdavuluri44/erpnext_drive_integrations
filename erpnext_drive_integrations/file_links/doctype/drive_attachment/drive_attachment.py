"""Drive Attachment (P20): the pointer an ERP record keeps to its file in Drive. Changed only by its own calls
(`file_links/erp_files.py`), never by a form, an import or a direct save, and never deleted: a file taken off its
record is marked removed."""
from frappe.model.document import Document

from erpnext_drive_integrations.file_links import guards


class DriveAttachment(Document):
    def validate(self):
        guards.pointer_write(self)

    def on_trash(self):
        guards.keep(self)
