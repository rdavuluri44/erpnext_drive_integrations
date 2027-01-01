"""P422: one row for each person whose code was live when a wrong one was typed. After several, the phone is asked first. Looked at and harmless: delete the rows.
Written by private_network.phone_signin only. Written with AI assistance (Claude)."""
from frappe.model.document import Document


class ComputerSigninWrongCode(Document):
    pass
