"""The sign-in service's calls for device and presence security (P172), in one place.

The ERP calls the sign-in service (authentik) with the same issuing account as phone sign-up (P82): the site
config `cloud_signup_authentik` (url, token), filled from the private deployment profile, never from code. The calls
are the sign-in service's `integrations/authentik/app-keys/CONTRACT.md` section 8 (P173, the sign-in half):

* **Commands** through the access check of one application, `app-keys-commands` (its policy `app-keys-command`
  does the work and checks the caller): `GET /api/v3/core/applications/app-keys-commands/check_access/?person=<pk>&
  action=<action>&reason=<why>`. The answer is `{"passing": true|false}` and nothing more for the ERP's account; a
  suspension is confirmed on the person (`attributes.app_keys_suspension`).
  * `suspend_key(user, reason)`, `lift_suspension(user, reason)`, `end_second_device_sessions(user, reason)`,
    `end_other_sessions(user, reason)` (P183, the kill switch);
    `suspension(user)` reads the record.
* **The phone key's public key** (8.3): `GET /api/v3/core/users/<pk>/`, `attributes.app_keys[<key pk>]` with
  `kind` `phone`: `public_key_spki` (DER, standard base64), kept in the cache for `KEY_CACHE_SECONDS` and forgotten
  on a suspension or a lift.
* **Every session of the person** (P217, S10, an undone new phone): `end_all_signin_sessions(user)` lists
  `GET /api/v3/core/authenticated_sessions/?user__username=` and deletes each of the person's rows
  (`DELETE .../authenticated_sessions/<uuid>/`); authentik's own API, not yet in CONTRACT.md section 8.

The person is found by user name (`GET /api/v3/core/users/?username=`), their mail address in small letters (P82,
`signup.username`). No token, key or link is ever put into an error or a log line.
"""
import base64
import urllib.parse

import frappe

CONFIG_KEY = 'cloud_signup_authentik'
KEY_CACHE_SECONDS = 600
APPLICATION = 'app-keys-commands'
ACTIONS = ('suspend', 'lift_suspension', 'end_second_device_sessions', 'end_other_sessions', 'allow_tablet')
REASON_MAX = 280


class Unavailable(Exception):
    """The sign-in service is not set up here or could not do it. The message names no secret."""
    status = None     # the HTTP status it answered, where it answered


class KeyHeld(Unavailable):
    """The person's only phone key waits for its proof after an undone new phone (P217, S10): it signs nothing and
    counts as no enrolled key."""


def config():
    value = frappe.conf.get(CONFIG_KEY) or {}
    url = str(value.get('url') or '').rstrip('/') if isinstance(value, dict) else ''
    token = value.get('token') if isinstance(value, dict) else None
    if not url.startswith('https://') or not isinstance(token, str) or len(token) < 20:
        raise Unavailable('The sign-in service is not set up for device security on this site.')
    return url, token


def client():
    from erpnext_drive_integrations.phone_app import signup_authentik
    url, token = config()
    return signup_authentik.Client(url, token)


def username(user):
    return str(user or '').strip().lower()


class Refused(Unavailable):
    """The sign-in service refused the command (`APP_KEYS_REFUSED <code>`)."""

    def __init__(self, code):
        super().__init__(f'The sign-in service refused it ({code}).')
        self.code = code


def _client_call(method, path, data=None):
    from erpnext_drive_integrations.phone_app import signup_authentik
    try:
        return client().call(method, path, data, ok=(200, 201, 204))
    except signup_authentik.SigninServiceError as error:
        failed = Unavailable(str(error))
        failed.status = getattr(error, 'status', None)
        raise failed from None


def person_pk(user):
    from erpnext_drive_integrations.phone_app import signup_authentik
    try:
        person = client().user(username(user))
    except signup_authentik.SigninServiceError as error:
        raise Unavailable(str(error)) from None
    if not person or person.get('pk') is None:
        raise Unavailable('The sign-in service does not know this person.')
    return person['pk']


def reason_text(reason):
    """1 to 280 characters, not padded (the command refuses anything else)."""
    text = ' '.join(str(reason or '').split())[:REASON_MAX].strip()
    return text or 'ERP'


def command(user, action, reason):
    """One command: True when the sign-in service did it; Refused when it said no (it gives the ERP no code: the
    reason is in its event log, `custom_app_keys`); Unavailable when it could not be asked."""
    if action not in ACTIONS:
        raise ValueError(action)
    query = urllib.parse.urlencode({'person': person_pk(user), 'action': action, 'reason': reason_text(reason)})
    answer = _client_call('GET', f'core/applications/{APPLICATION}/check_access/?{query}') or {}
    if answer.get('passing') is True:
        return True
    raise Refused('refused')


def person(user):
    pk = person_pk(user)
    return pk, _client_call('GET', f'core/users/{urllib.parse.quote(str(pk), safe="")}/') or {}


def suspension(user):
    """The suspension the sign-in service records on the person (`attributes.app_keys_suspension`), or None."""
    _, found = person(user)
    record = (found.get('attributes') or {}).get('app_keys_suspension')
    return record or None


def _key_cache(user):
    return 'p172:phone-key:' + username(user)


def forget_key(user):
    try:
        frappe.cache.delete_value(_key_cache(user))
    except Exception:  # noqa: BLE001 - a cache that is down holds nothing to forget
        pass


def suspend_key(user, reason):
    """Suspend, then confirm it on the person: a passing answer without the record is not taken as done."""
    forget_key(user)
    command(user, 'suspend', reason)
    if not suspension(user):
        raise Unavailable('The sign-in service did not record the suspension.')
    return True


def lift_suspension(user, reason):
    forget_key(user)
    command(user, 'lift_suspension', reason)
    if suspension(user):
        raise Unavailable('The sign-in service still records the suspension.')
    return True


def end_second_device_sessions(user, reason='erp'):
    return command(user, 'end_second_device_sessions', reason)


def end_other_sessions(user, reason='kill-switch'):
    """P183, the kill switch: the sign-in service ends every session of the person that is not the key phone's, in
    every application, and blocks the tablet's key until the admin allows it again. Refused until the sign-in
    service's policy knows the action (its CONTRACT.md section 8): the caller then ends the second devices only and
    says so."""
    return command(user, 'end_other_sessions', reason)


def end_all_signin_sessions(user):
    """P217 (S10, M4): every session of the person at the sign-in service ends (an undone new phone), through the
    sign-in service's own sessions list (`core/authenticated_sessions/`, authentik's API): each listed session of this
    person is deleted, a row of anyone else is never touched. Unavailable when it cannot be read or a delete fails;
    the ERP token needs the sign-in service's permission to view and delete authenticated sessions."""
    return end_sessions(user)


def end_sessions(user, only=None, keep_systems=()):
    """P198: the person's sessions at the sign-in service end: those named in `only` (their uuid), or every one whose
    browser does not say it runs on one of `keep_systems`. A row of anyone else is never touched."""
    if only is not None and not only:
        return 0
    return len(_sessions(user, only, keep_systems, True))


def session_names(user, keep_systems=()):
    """The uuids of the sessions `end_sessions` would end."""
    return _sessions(user, None, keep_systems, False)


def _sessions(user, only, keep_systems, end):
    from erpnext_drive_integrations.phone_app import signup_authentik
    pk = person_pk(user)
    try:
        service = client()
        rows = service.pages('core/authenticated_sessions/?' + urllib.parse.urlencode({'user__username':
                                                                                        username(user)}))
        names = []
        for row in rows:
            owner = row.get('user')
            owner = owner.get('pk') if isinstance(owner, dict) else owner
            if owner != pk or not row.get('uuid') or (only is not None and row['uuid'] not in only):
                continue
            system = ((row.get('user_agent') or {}).get('os') or {}).get('family')
            if only is None and str(system or '').lower() in keep_systems:
                continue
            if end:
                service.call('DELETE', f'core/authenticated_sessions/{urllib.parse.quote(str(row["uuid"]), safe="")}/',
                             ok=(200, 204, 404))
            names.append(str(row['uuid']))
    except signup_authentik.SigninServiceError as error:
        raise Unavailable(str(error)) from None
    return names


def allow_tablet(user, reason):
    """The admin allows the person's tablet again after a kill switch (the sign-in service's `allow_tablet`)."""
    return command(user, 'allow_tablet', reason)


# The sign-in service's own name (integrations/authentik/app-keys/app_keys.py TABLET_BLOCK): on the person,
# {'since': <ISO time>, 'reason': <text>, 'by': <who>} while blocked; any value counts as blocked there.
TABLET_BLOCK_ATTRIBUTE = 'app_keys_tablet_blocked'


def blocked_tablets():
    """The people whose tablet key the sign-in service blocks (the kill switch's block, until the admin allows it
    again), read from the person's `attributes.app_keys_tablet_blocked`: a list of {user, since, reason}. Unavailable
    when the sign-in service cannot be read; never an empty list in its place."""
    from erpnext_drive_integrations.phone_app import signup_authentik
    try:
        rows = client().pages('core/users/?' + urllib.parse.urlencode({'page_size': 200}))
    except signup_authentik.SigninServiceError as error:
        raise Unavailable(str(error)) from None
    out = []
    for row in rows:
        record = (row.get('attributes') or {}).get(TABLET_BLOCK_ATTRIBUTE)
        if record:
            record = record if isinstance(record, dict) else {}
            out.append({'user': str(row.get('username') or ''), 'since': record.get('since'),
                        'reason': record.get('reason')})
    return out


def phone_public_key(user):
    """The enrolled phone key's public key, as {'spki': <DER, standard base64>}, or Unavailable."""
    key = _key_cache(user)
    try:
        found = frappe.cache.get_value(key)
    except Exception:  # noqa: BLE001
        found = None
    if isinstance(found, dict):
        return found
    _, found = person(user)
    records = ((found.get('attributes') or {}).get('app_keys') or {})
    phones = [(pk, r) for pk, r in (records.items() if isinstance(records, dict) else []) if isinstance(r, dict)
              and r.get('kind') == 'phone' and r.get('public_key_spki')]
    if len(phones) != 1:
        raise Unavailable('The sign-in service gives no single phone key for this person.')
    from erpnext_drive_integrations.phone_app import signup
    if signup.key_on_hold(user, phones[0][0]):
        # P217 (S10, sixth review): a new key nobody proved while an undone new phone is watched signs nothing.
        raise KeyHeld('This phone key is waiting for its proof after a new phone was undone.')
    phones = [record for _, record in phones]
    try:
        base64.b64decode(phones[0]['public_key_spki'], validate=True)
    except (ValueError, TypeError):
        raise Unavailable('The phone key could not be read.') from None
    value = {'spki': phones[0]['public_key_spki']}
    try:
        frappe.cache.set_value(key, value, expires_in_sec=KEY_CACHE_SECONDS)
    except Exception:  # noqa: BLE001
        pass
    return value
