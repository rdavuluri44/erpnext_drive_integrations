"""Mail in the Desk for a person without a mailbox (P294; owner, 18 December 2026).

Mailboxes are shared and assigned to people one by one, so being allowed into Mail does not give a mailbox. Webmail's
sign-in for such a person ends on the sign-in service's error page ("No office mailbox assigned to this identity").
Instead, the Desk's Mail opens a page of our own with the agreed text, TEXT, and webmail is never loaded for them.

"Has a mailbox" is the ERP's own answer, the one the phone app gets as `has_mailbox` (custom_hr/mail_reach.reach): the
mailboxes the person's mail login reaches on the mail server. Only a definite "none" ([]) changes Mail; when it is not
known (no account-listing login on this site, or the mail server did not answer) Mail opens webmail as before.
No Frappe here: the Desk passes the answer in.
"""
PAGE = '/no_mailbox'
TEXT = "You don't have a mailbox yet. Ask your administrator."


def mail_entry(entry, boxes):
    """The Desk's Mail entry for a person whose mailboxes are `boxes` (a list, or None when not known): unchanged,
    unless they definitely have none; then it opens PAGE instead of webmail."""
    if boxes == [] and isinstance(entry, dict) and entry.get('id') == 'mail':
        return {**entry, 'url': PAGE, 'no_mailbox': True}
    return entry


def apply(apps, boxes):
    """`apps` with the Mail entry changed by `mail_entry`; the other applications untouched."""
    return [mail_entry(app, boxes) for app in apps]
