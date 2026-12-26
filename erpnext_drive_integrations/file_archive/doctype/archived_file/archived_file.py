"""Archived File (P397): one file of the archive for old files. Written by `file_archive/ledger.py` only."""
from frappe.model.document import Document

from erpnext_drive_integrations.file_archive import guards


class ArchivedFile(Document):
    def validate(self):
        guards.write(self)

    def on_trash(self):
        guards.keep(self)
