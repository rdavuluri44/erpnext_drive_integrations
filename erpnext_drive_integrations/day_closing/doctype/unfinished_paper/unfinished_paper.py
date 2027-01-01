from frappe.model.document import Document


class UnfinishedPaper(Document):
    """One unfinished paper in the morning list (day_closing/service.py writes it)."""
