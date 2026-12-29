"""The names one person has in the applications of the Desk (P198, 29 December 2026).

Each application keeps a sign-in of its own, so on a shared computer one of them could still belong to somebody else. An
application tells the Desk the account it is signed in as (its message "ready"), and the Desk compares it with these names and
shows its bar when it is another person (www/place_holder.html, accountSaid). A name that is not known is left out: then nothing
is compared.
"""


def names(signin_user=None, mailboxes=None, chat_name=None):
    """{application: [names]}: Drive and the DMS by the sign-in username, Mail by the person's mailboxes, Chat by the chat name."""
    found = {'drive': [signin_user], 'dms': [signin_user], 'mail': list(mailboxes or []), 'chat': [chat_name]}
    return {app: kept for app, all_ in found.items() if (kept := [n for n in all_ if isinstance(n, str) and n])}


def of(user, mailboxes=None):
    """For this ERP user; {} when it cannot be read, so the Desk always opens."""
    import frappe
    from erpnext_drive_integrations.custom_hr import app_start
    from erpnext_drive_integrations.portal.signin_name import signin_user
    try:
        return names(signin_user(user), mailboxes, app_start.chat_name(user).get('chat_name'))
    except Exception:  # noqa: BLE001
        frappe.log_error(title="The Desk could not read the person's names in the applications")
        return {}
