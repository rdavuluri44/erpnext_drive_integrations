"""Outside Chat Thread (P178): one per outsider and outside room. Changed only by the service; never deleted."""
from frappe.model.document import Document

from erpnext_drive_integrations.outside_chat import service


class OutsideChatThread(Document):
    def validate(self):
        service.service_only(self)

    def on_trash(self):
        service.kept(self)
