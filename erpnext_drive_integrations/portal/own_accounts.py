"""The names one person has in the applications of the Desk (P198, 29 December 2026).

Each application keeps a sign-in of its own, so on a shared computer one of them could still belong to somebody else. An
application tells the Desk the account it is signed in as (its message "ready"), and the Desk compares it with these names and
shows its bar when it is another person (www/place_holder.html, accountSaid). A name that is not known is left out: then nothing
is compared.
"""


def names(signin_user=None, mail_login=None, mailboxes=None, chat_name=None, address=None):
    """{application: [names]}: Drive and the DMS by the sign-in username or the person's address (the DMS makes its people with the
    address as their username, integrations/dms/bootstrap.py), Mail by the login it signs in as and the mailboxes that login reaches,
    Chat by the chat name. Without the login Mail is left out: the mailboxes alone may be a guess (custom_hr/mail_reach.py)."""
    own = [signin_user, address] if signin_user else []
    found = {'drive': own, 'dms': own, 'mail': [mail_login, *(mailboxes or [])] if mail_login else [], 'chat': [chat_name]}
    return {app: kept for app, all_ in found.items() if (kept := [n for n in all_ if isinstance(n, str) and n])}
