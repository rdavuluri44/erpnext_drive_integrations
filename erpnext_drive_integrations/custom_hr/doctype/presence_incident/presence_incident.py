from erpnext_drive_integrations.custom_hr.guards import ControlledDocument


class PresenceIncident(ControlledDocument):
    """Made and decided only through the presence rules (custom_hr/presence.py, P172), never in the form."""
    pass
