"""Outside Chat Member (P178): the admin's one list of outside room members. Project staff are refused; what the
service writes (why and when someone was taken off) cannot be changed by hand."""
from frappe.model.document import Document

from erpnext_drive_integrations.outside_chat import service


class OutsideChatMember(Document):
    def validate(self):
        service.check_member(self)

    def on_update(self):
        service._changed()

    def on_trash(self):
        service.kept(self)
