from erpnext_drive_integrations.custom_hr.guards import ControlledDocument


class PhoneApprovalRequest(ControlledDocument):
    """Made and closed only through the phone requests (custom_hr/phone_requests.py, P183), never in the form."""
    pass
