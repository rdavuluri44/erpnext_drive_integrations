"""The class of the records of an outside access (P409)."""
from frappe.model.document import Document

from erpnext_drive_integrations.outside_access import readers, rules
from erpnext_drive_integrations.outside_access.guards import refuse


class Kept(Document):
    """Records that only this module writes. A form, an import or a call that saves one is refused, for an administrator too."""

    def validate(self):
        if not self.flags.outside_access or self.doctype == rules.EVENT and not self.is_new():
            refuse('server_only')

    def on_trash(self):
        refuse('server_only')

    def before_rename(self, *_args, **_kwargs):
        refuse('server_only')

    def on_update(self):
        if self.doctype == rules.CASE:
            readers.forget()
