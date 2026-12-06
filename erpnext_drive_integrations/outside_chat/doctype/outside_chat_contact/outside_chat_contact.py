"""Outside Chat Contact (P178): an outsider, as the bot knows them. Changed only by the service
(`outside_chat/service.py`), never by a form, an import or a direct save; never deleted."""
from frappe.model.document import Document

from erpnext_drive_integrations.outside_chat import service


class OutsideChatContact(Document):
    def validate(self):
        service.service_only(self)

    def on_trash(self):
        service.kept(self)
