from frappe.model.document import Document


class PromoterExemption(Document):
    """The admin's list of promoters exempt from check-in (P172; docs/sop/promoters-check-in-exemption.md). Checked
    and logged by custom_hr/presence.py (check_exemption, exemption_changed)."""
    pass
