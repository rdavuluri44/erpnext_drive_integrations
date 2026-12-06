from frappe.model.document import Document


class PhoneAppModuleRule(Document):
    """One row of Phone App Settings: the modules a role sees (P141); checked by the parent on save."""
