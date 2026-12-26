"""Archive Request (P397): one person asked for one archived file. Written by `file_archive/ledger.py` and `api.py` only."""
from frappe.model.document import Document

from erpnext_drive_integrations.file_archive import guards


class ArchiveRequest(Document):
    def validate(self):
        guards.write(self)

    def on_trash(self):
        guards.keep(self)
