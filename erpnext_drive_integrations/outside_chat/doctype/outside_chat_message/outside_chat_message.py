"""Outside Chat Message (P178): the log nobody can edit or delete. Written only by the service
(`outside_chat/service.py`); what a saved row says is fixed for the service too (`service.check_message`)."""
from frappe.model.document import Document

from erpnext_drive_integrations.outside_chat import service


class OutsideChatMessage(Document):
    def validate(self):
        service.check_message(self)

    def on_trash(self):
        service.kept(self)
