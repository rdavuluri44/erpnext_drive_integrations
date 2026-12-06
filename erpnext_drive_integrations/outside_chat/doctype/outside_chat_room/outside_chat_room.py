"""Outside Chat Room (P178): the admin sets the name, the department, the front desk mark and the switch; the chat
room and the reading position are written by the service. Never deleted (its threads and log rows name it)."""
from frappe.model.document import Document

from erpnext_drive_integrations.outside_chat import service


class OutsideChatRoom(Document):
    def validate(self):
        service.check_room(self)

    def on_update(self):
        service._changed()

    def on_trash(self):
        service.kept(self)
