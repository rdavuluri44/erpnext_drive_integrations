"""Which mailboxes a person reaches (M3 on #225; P142), from how the mail server grants access. No Frappe in the rules.

Mailboxes are shared in the present setup (owner, 26 November 2026): there is no personal mailbox. A person signs in
to the mail server as a login (the private site config `cloud_mail_logins`, {ERP user: mail login}, the same table
as the sign-in service's mail scope; without an entry, their own address), and that login may itself be a shared
account. They reach the account they sign in as and every group account it is a member of. `bootstrap` lists those
mailboxes' addresses; the app itself lists every mailbox its JMAP session gives.

The account list comes from the mail server through the mail alerts' account-listing login (P149,
`notifications/mail.py`: `cloud_mail_alerts` -> `jmap_url`, `account_reader_file`), kept for ten minutes. Without that
module or its config, nobody is shown a mailbox.

JOIN NOTE: `logins_by_address` is a copy of `notifications/mail_rules.logins_by_address` from p148/office-mail-cleanup
(7700493), made because that module is not on this branch's base. When both branches are joined, keep one copy (the
one in mail_rules) and import it here.
"""
CACHE_ACCOUNTS = 'custom_hr:mail_accounts'
ACCOUNTS_SECONDS = 600
FAILED_SECONDS = 60


def logins_by_address(users, mapped=None):
    """The login table: the private `cloud_mail_logins` ({ERP user: login}) where given; otherwise a person's login
    is their own address. `users`: ERP users (their names are their addresses). (Copy; see the join note.)"""
    table = {u: u for u in users or [] if u and '@' in u}
    table.update({u: login for u, login in (mapped or {}).items() if u and login})
    return table


def _address(row):
    for key in ('emailAddress', 'name'):
        value = str(row.get(key) or '').strip().lower()
        if value.count('@') == 1 and '.' in value.split('@')[1]:
            return value
    return None


def addresses(accounts, login):
    """The addresses of the mailboxes a login reaches: the accounts it signs in as (by name or address), then every
    group account they are members of; each once, in that order."""
    login = str(login or '').strip().lower()
    if not login:
        return []
    rows = [r for r in accounts or [] if isinstance(r, dict) and r.get('id')]
    by_id = {r['id']: r for r in rows}
    own = [r for r in rows if login in {str(r.get(k) or '').strip().lower() for k in ('name', 'emailAddress')}]
    found = []
    for row in own:
        found.append(_address(row))
    for row in own:
        for group, member in sorted((row.get('memberGroupIds') or {}).items()):
            if member and group in by_id:
                found.append(_address(by_id[group]))
    return list(dict.fromkeys(a for a in found if a))


def mailboxes_for(user):
    """The addresses of the mailboxes this person reaches on the mail server; [] when the mail server cannot be read
    (no account-listing login configured, or the mail server did not answer: logged, and tried again in a minute)."""
    import frappe
    try:
        from erpnext_drive_integrations.notifications import mail as mail_alerts
    except ImportError:
        return []
    config = mail_alerts._config()
    if not config.get('account_reader_file') or not config.get('jmap_url'):
        return []
    accounts = frappe.cache.get_value(CACHE_ACCOUNTS)
    if accounts is None:
        try:
            accounts = mail_alerts._accounts()
            frappe.cache.set_value(CACHE_ACCOUNTS, accounts, expires_in_sec=ACCOUNTS_SECONDS)
        except Exception:  # noqa: BLE001 - the start answer never fails because the mail server is away
            frappe.log_error(title='The mail server did not list its accounts for the app start answer')
            frappe.cache.set_value(CACHE_ACCOUNTS, [], expires_in_sec=FAILED_SECONDS)
            accounts = []
    login = logins_by_address([user], frappe.conf.get('cloud_mail_logins')).get(user)
    return addresses(accounts, login)
