"""File Link (P182): changed only by its own calls (`file_links/service.py`), never by a form, an import or a direct
save, and never deleted. The admin may read it in the Desk. It never holds the link's secret or a one-time code:
only keyed hashes, and a seed that is useless without the site's key."""
from frappe.model.document import Document

from erpnext_drive_integrations.file_links import guards


class FileLink(Document):
    def validate(self):
        guards.link_write(self)

    def on_trash(self):
        guards.keep(self)
