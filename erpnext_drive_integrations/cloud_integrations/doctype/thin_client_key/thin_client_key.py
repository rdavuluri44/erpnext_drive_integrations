"""An approved thin client's signing key (P394), written by private_network.thinclient_keys only. An administrator may delete
a row: that thin client then proves itself anew at its next start. Written with AI assistance (Claude)."""
from frappe.model.document import Document


class ThinClientKey(Document):
    pass
