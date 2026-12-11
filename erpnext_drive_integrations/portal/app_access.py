"""Which of the Desk's applications a person sees (P189; owner, 5 December 2026).

The admin decides in the Desk App Access screen: an application with no row is shown to everyone; one with rows is shown
only to people who hold a role named in them. System Manager and Administrator always see everything, so a wrong row can
never lock the admin out. Nothing here is a security boundary: each application still decides who may sign in.
"""
import frappe

# The ids the Desk uses for these applications, by the name in the Select of the rule table.
IDS = {'Mail': 'mail', 'Chat': 'chat', 'Drive': 'drive', 'DMS': 'dms', 'Cameras': 'cameras', 'Web': 'web'}  # Web: thin clients only (P219)
ALWAYS = {'System Manager'}


def rules():
    """{application id: set of roles}; empty when the screen has no row."""
    out = {}
    for row in frappe.get_all('Desk App Access Rule', filters={'parent': 'Desk App Access', 'parenttype': 'Desk App Access'},
                              fields=['app', 'role']):
        out.setdefault(IDS.get(row.app, str(row.app).lower()), set()).add(row.role)
    return out


def visible(apps, user=None):
    """The applications this person sees, in the order given."""
    user = user or frappe.session.user
    wanted = rules()
    if not wanted or user == 'Administrator':
        return list(apps)
    mine = set(frappe.get_roles(user))
    if mine & ALWAYS:
        return list(apps)
    return [a for a in apps if a['id'] not in wanted or wanted[a['id']] & mine]
