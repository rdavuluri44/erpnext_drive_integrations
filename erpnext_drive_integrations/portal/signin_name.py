"""P284: the person's sign-in username, as the phone app sees it in bootstrap (`signin_user`).

The sign-in service (authentik) names a person by their username; the ERP names them by their mail address. Frappe
links the two in the User's "Social Logins" table (User Social Login, provider `authentik`), but for this provider it
stores only the sign-in subject. `portal/sso.remember_signin_username` therefore writes the username into that row at
every verified sign-in, and this module reads it back. Kept apart from `portal/sso.py` so bootstrap reads it without
loading the sign-in callback's libraries.
"""
import frappe

PROVIDER = 'authentik'


def signin_user(user):
    """The sign-in username kept for `user`, or None until their next sign-in through the sign-in service."""
    return frappe.db.get_value('User Social Login', {'parent': user, 'parenttype': 'User', 'provider': PROVIDER},
                               'username') or None
