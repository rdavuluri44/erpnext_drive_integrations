"""The thin clients' web sites list (P374). Changed only through the page "Web sites on thin clients"
(thinclient_sessions/web_sites_api.py), which checks it with web_sites.py and has it signed; Frappe's version history
(track_changes) records who changed what and when."""
from frappe.model.document import Document


class ThinClientWebSites(Document):
    pass
