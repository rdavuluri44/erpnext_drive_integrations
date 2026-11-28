import frappe
from frappe.model.document import Document


class TeamTask(Document):
    """A task changes only through its actions (service.add and service.act), so every change is checked against
    the rules and written on the trail. A save from anywhere else is refused."""

    def validate(self):
        if self.flags.from_service or frappe.flags.in_install or frappe.flags.in_migrate or frappe.flags.in_patch:
            return
        frappe.throw('A task is changed through its actions (start, wait, done, assign, move the date), '
                     'so that the trail stays complete.', frappe.PermissionError)

    def on_trash(self):
        if frappe.session.user != 'Administrator':
            frappe.throw('A task is cancelled with a reason, not deleted.', frappe.PermissionError)
