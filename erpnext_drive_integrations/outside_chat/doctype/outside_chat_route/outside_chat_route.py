"""Outside Chat Route (P178): which kind of contact may reach which department. The front desk needs no route."""
from frappe.model.document import Document

from erpnext_drive_integrations.outside_chat import service


class OutsideChatRoute(Document):
    def validate(self):
        service.check_route(self)
