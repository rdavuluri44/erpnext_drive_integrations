from erpnext_drive_integrations.custom_hr.guards import ControlledDocument


class OwnerRecord(ControlledDocument):
    """Written only by custom_hr/ownership.py (P398). It is one sealed text: a form, an import or a template that gets
    past this class still cannot write a text the server accepts."""
    pass
