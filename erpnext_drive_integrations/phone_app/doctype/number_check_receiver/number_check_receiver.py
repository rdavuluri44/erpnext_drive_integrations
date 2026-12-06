"""Number Check Receiver (P184; owner, 5 December 2026): a receiving number the admin designates. The admin sets the
person, the number and the switch; everything else is written by the service (`phone_app/number_check.py`)."""
import frappe
from frappe.model.document import Document

from erpnext_drive_integrations.phone_app import number_check


class NumberCheckReceiver(Document):
    def validate(self):
        number_check.check_receiver(self)

    def on_update(self):
        number_check.sync_role(self.user)
        before = self.get_doc_before_save()
        if before and before.user != self.user:
            number_check.sync_role(before.user)

    def after_delete(self):
        number_check.sync_role(self.user)
