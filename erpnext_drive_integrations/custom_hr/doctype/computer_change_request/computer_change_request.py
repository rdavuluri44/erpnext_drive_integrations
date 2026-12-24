from erpnext_drive_integrations.custom_hr.guards import ControlledDocument


class ComputerChangeRequest(ControlledDocument):
    """Made and closed only through custom_hr/computer_changes.py (P364), never in the form. It gives no right: only
    the signed call from the same person's key phone changes the setting."""
    pass
