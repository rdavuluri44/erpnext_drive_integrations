"""Which mailboxes a person reaches (M3 on #225; P142; P294). No Frappe in the rules.

**First source: the person's `office_mailbox` in the sign-in service** (P294; owner, 18 December 2026, option B: one
list). Who has which mailbox is kept in one place, the attribute `office_mailbox` on the person in the sign-in service
(authentik). The sign-in service's Office Mail scope mapping reads it to let a person into webmail (and refuses a
person without it), and the ERP reads the same attribute here, through the sign-in service's API with the ERP's
existing issuing account (site config `cloud_signup_authentik`, P82; it already reads people, `view_user`, and gets
no new right for this). `GET /api/v3/core/users/?username=` (the sign-in username P284 keeps, then the ERP address in
small letters), then `?email=`; `attributes.office_mailbox`:

* a person found **without** it (or with an empty value) has no mailbox: `[]`;
* a person found **with** it reaches that mailbox: the addresses its login reaches on the mail server (below) when the
  mail server's account list is known there, otherwise the value itself;
* not known (no such account on this site, the person is not found in the sign-in service, or the sign-in service did
  not answer): the older sources below decide.

The answer is kept for ATTRIBUTE_SECONDS per person (a mailbox given or taken shows within that time); a sign-in
service that did not answer is asked again after FAILED_SECONDS.

**Older sources (the fallback), from how the mail server grants access.**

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
CACHE_ATTRIBUTE = 'custom_hr:office_mailbox:'
ACCOUNTS_SECONDS = 600
ATTRIBUTE_SECONDS = 300
FAILED_SECONDS = 60
FAILED = 'failed'  # cached for FAILED_SECONDS when the mail server did not answer: "not known", not "none"
UNKNOWN = 'unknown'  # cached for ATTRIBUTE_SECONDS when the sign-in service does not know the person
ATTRIBUTE = 'office_mailbox'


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


def from_attribute(person):
    """The person's `office_mailbox` as the sign-in service's API gives the person (a dict): the login (small letters,
    trimmed), '' when they have none, or None when the person is not known or the value is not text."""
    if not isinstance(person, dict):
        return None
    value = (person.get('attributes') or {}).get(ATTRIBUTE)
    if value is None:
        return ''
    if not isinstance(value, str):
        return None
    return value.strip().lower()


def boxes_for_login(login, accounts):
    """The mailboxes a login from the sign-in service reaches: what the mail server's account list says it reaches
    when that list is known and names it, otherwise the login itself. '' -> []."""
    if not login:
        return []
    return (addresses(accounts, login) if accounts else []) or [login]


def _find_person(client, user):
    """The sign-in service's record of this ERP user: by the sign-in username P284 keeps, by the ERP address as
    username, then by the address (exactly one), or None."""
    names = []
    try:
        from erpnext_drive_integrations.portal.signin_name import signin_user
        names.append(signin_user(user))
    except Exception:  # noqa: BLE001 - no kept username (or no such table here): the address is tried next
        pass
    names.append(str(user or '').strip().lower())
    for name in dict.fromkeys(n for n in names if n):
        found = client.user(name)
        if found:
            return found
    import urllib.parse
    rows = (client.call('GET', 'core/users/?' + urllib.parse.urlencode({'email': user})) or {}).get('results') or []
    rows = [r for r in rows if str(r.get('email') or '').strip().lower() == str(user).strip().lower()]
    return rows[0] if len(rows) == 1 else None


def signin_login(user):
    """The person's `office_mailbox` login from the sign-in service: the login, '' (they have none), or None (not
    known: no sign-in service account on this site, the person is not there, or it did not answer)."""
    import frappe
    if not isinstance(frappe.conf.get('cloud_signup_authentik'), dict):
        return None
    key = CACHE_ATTRIBUTE + str(user or '').strip().lower()
    kept = frappe.cache.get_value(key)
    if kept in (FAILED, UNKNOWN):
        return None
    if isinstance(kept, str):
        return kept
    from erpnext_drive_integrations.custom_hr import signin_service
    try:
        login = from_attribute(_find_person(signin_service.client(), user))
    except signin_service.Unavailable:
        return None  # not set up here (a wrong or missing account): the older sources decide
    except Exception:  # noqa: BLE001 - the start answer and the Desk never fail because the sign-in service is away
        frappe.log_error(title='The sign-in service did not say whether this person has a mailbox')
        frappe.cache.set_value(key, FAILED, expires_in_sec=FAILED_SECONDS)
        return None
    frappe.cache.set_value(key, UNKNOWN if login is None else login, expires_in_sec=ATTRIBUTE_SECONDS)
    return login


def _mail_accounts():
    """The mail server's account list through the mail alerts' account-listing login, or None when this site has none
    or the mail server did not answer (logged, and tried again in a minute)."""
    import frappe
    try:
        from erpnext_drive_integrations.notifications import mail as mail_alerts
    except ImportError:
        return None
    config = mail_alerts._config()
    if not config.get('account_reader_file') or not config.get('jmap_url'):
        return None
    accounts = frappe.cache.get_value(CACHE_ACCOUNTS)
    if accounts == FAILED:
        return None
    if accounts is None:
        try:
            accounts = mail_alerts._accounts()
            frappe.cache.set_value(CACHE_ACCOUNTS, accounts, expires_in_sec=ACCOUNTS_SECONDS)
        except Exception:  # noqa: BLE001 - the start answer and the Desk never fail because the mail server is away
            frappe.log_error(title='The mail server did not list its accounts for the app start answer')
            frappe.cache.set_value(CACHE_ACCOUNTS, FAILED, expires_in_sec=FAILED_SECONDS)
            return None
    return accounts


def reach(user):
    """The addresses of the mailboxes this person reaches, or None when that is not known.

    First the person's `office_mailbox` in the sign-in service (P294, `signin_login`); when that is not known, the
    mail server's account list with the login table (`cloud_mail_logins`), which is None when this site has no
    account-listing login or the mail server did not answer.

    The Desk (P294) tells "no mailbox" ([]) apart from "not known" (None): only the first shows the person that they
    have no mailbox; when it is not known the Desk opens webmail as before."""
    import frappe
    login = signin_login(user)
    if login is not None:
        return boxes_for_login(login, _mail_accounts() if login else None)
    accounts = _mail_accounts()
    if accounts is None:
        return None
    login = logins_by_address([user], frappe.conf.get('cloud_mail_logins')).get(user)
    return addresses(accounts, login)


def login_of(user):
    """The login this person signs in to the mail server as, or None when that is not known. With a sign-in service its list decides
    alone: without its answer the older table could name another login."""
    import frappe
    if isinstance(frappe.conf.get('cloud_signup_authentik'), dict):
        return signin_login(user) or None
    return logins_by_address([user], frappe.conf.get('cloud_mail_logins')).get(user)


def mailboxes_for(user):
    """The addresses of the mailboxes this person reaches; [] when that is not known (see `reach`)."""
    return reach(user) or []
