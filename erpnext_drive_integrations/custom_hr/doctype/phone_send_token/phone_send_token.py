from erpnext_drive_integrations.custom_hr.guards import ControlledDocument


class PhoneSendToken(ControlledDocument):
    """Written only by custom_hr.send_token (BG-1b): the digest of a send-only token, never the token."""
