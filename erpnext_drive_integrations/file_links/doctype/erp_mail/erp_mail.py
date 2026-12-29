"""ERP Mail (P182): written only by `file_links/erp_queue.py`."""
from frappe.model.document import Document

from erpnext_drive_integrations.file_links import guards


class ERPMail(Document):
    def validate(self):
        guards.link_write(self)

    def on_trash(self):
        guards.keep(self)
