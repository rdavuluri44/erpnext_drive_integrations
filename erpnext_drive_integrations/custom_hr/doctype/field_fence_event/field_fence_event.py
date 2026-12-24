from erpnext_drive_integrations.custom_hr.guards import ControlledDocument


class FieldFenceEvent(ControlledDocument):
    """P288: written only by fence_times.record (the key phone's entry and exit times); deleted by fence_times.purge."""
