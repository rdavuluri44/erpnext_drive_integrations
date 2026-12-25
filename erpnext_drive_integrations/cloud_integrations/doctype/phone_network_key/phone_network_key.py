"""Phone Network Key (P241, B3; owner, 21 December 2026): which person each phone join key was made for. Written by
`private_network/phone.py` only, as the system; read-only for System Manager. See that module."""
from frappe.model.document import Document


class PhoneNetworkKey(Document):
    pass
