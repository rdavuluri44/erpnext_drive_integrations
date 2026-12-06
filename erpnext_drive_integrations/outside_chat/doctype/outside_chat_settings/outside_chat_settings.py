"""Outside Chat Settings (P178): the defaults and ranges are in one place, `outside_chat/rules.py`; this record only
refuses a value outside them on save."""
from frappe.model.document import Document

from erpnext_drive_integrations.outside_chat import service


class OutsideChatSettings(Document):
    def validate(self):
        service.check_settings(self)
