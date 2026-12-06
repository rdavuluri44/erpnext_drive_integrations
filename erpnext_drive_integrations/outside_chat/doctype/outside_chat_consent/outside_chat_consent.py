"""Outside Chat Consent (P178): one question put to an outsider with buttons, and the answer. A record of consent,
not a signature. Changed only by the service (`outside_chat/service.py`); what was asked is fixed, the answer is
written once; never deleted."""
from frappe.model.document import Document

from erpnext_drive_integrations.outside_chat import service


class OutsideChatConsent(Document):
    def validate(self):
        service.check_consent(self)

    def on_trash(self):
        service.kept(self)
