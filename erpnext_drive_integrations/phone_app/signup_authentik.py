"""The few calls the ERP makes to the sign-in service (authentik 2026.8) for phone sign-up (P82). No Frappe here.

The same API the invitation companion uses (`integrations/authentik/invite-recovery`): `stages/invitation/
invitations/` to make and remove an invitation, `flows/instances/?slug=` to find the enrolment flow,
`core/users/?username=` to find the person, and `authenticators/admin/webauthn/` to list and remove their keys. The
companion acts with the admin's own browser session; the ERP acts with an API token of its own, which comes from the
site config (`cloud_signup_authentik.token`, filled from the private deployment profile), never from code. No token,
invitation link or key is ever put into an error or a log line.
"""
import json
import urllib.parse

API = '/api/v3/'
TIMEOUT = 15
PAGES = 20  # at most 20 pages of 100 keys are read for one person


class SigninServiceError(Exception):
    """The sign-in service refused or could not be reached. The message never holds a token or a link."""

    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


def _requests(method, url, headers, body, timeout):
    import requests
    try:
        answer = requests.request(method, url, headers=headers, data=body, timeout=timeout, allow_redirects=False)
    except requests.RequestException:
        raise SigninServiceError('The sign-in service could not be reached.')
    return answer.status_code, answer.content


class Client:
    def __init__(self, url, token, send=None, timeout=TIMEOUT):
        self.url, self._token = url.rstrip('/'), token
        self._send = send or _requests
        self.timeout = timeout

    def call(self, method, path, data=None, ok=(200,)):
        """One API call; `path` is below /api/v3/."""
        url = self.url + API + path.lstrip('/')
        headers = {'Authorization': 'Bearer ' + self._token, 'Accept': 'application/json'}
        body = None
        if data is not None:
            headers['Content-Type'] = 'application/json'
            body = json.dumps(data).encode()
        status, content = self._send(method, url, headers, body, self.timeout)
        if status not in ok:
            raise SigninServiceError(f'The sign-in service refused the request (HTTP {status}).', status)
        if status == 204 or not content:
            return None
        try:
            return json.loads(content)
        except ValueError:
            raise SigninServiceError('The sign-in service gave an answer that could not be read.', status)

    def pages(self, path):
        """Every row of a list. authentik answers `pagination.next` as the next page's number (0 when none)."""
        rows, page = [], 1
        for _ in range(PAGES):
            sep = '&' if '?' in path else '?'
            answer = self.call('GET', f'{path}{sep}page={page}') or {}
            rows.extend(answer.get('results') or [])
            following = (answer.get('pagination') or {}).get('next')
            if not isinstance(following, int) or isinstance(following, bool) or following <= page:
                return rows
            page = following
        raise SigninServiceError('The sign-in service listed more keys than expected.')

    def flow_pk(self, slug):
        rows = (self.call('GET', 'flows/instances/?' + urllib.parse.urlencode({'slug': slug})) or {}).get(
            'results') or []
        found = [row for row in rows if row.get('slug') == slug]
        if len(found) != 1:
            raise SigninServiceError('The sign-in service has no enrolment flow for the phone app.')
        return found[0]['pk']

    def create_invitation(self, name, flow_pk, expires_iso, fixed_data):
        """A single-use, expiring invitation; answers its pk (which is the link's token)."""
        answer = self.call('POST', 'stages/invitation/invitations/', {
            'name': name, 'flow': flow_pk, 'single_use': True, 'expires': expires_iso, 'fixed_data': fixed_data},
            ok=(200, 201))
        if not answer or not answer.get('pk'):
            raise SigninServiceError('The sign-in service made no invitation.')
        return str(answer['pk'])

    def delete_invitation(self, pk):
        """Removed, or already gone (used or expired): both are fine."""
        self.call('DELETE', f'stages/invitation/invitations/{urllib.parse.quote(str(pk), safe="")}/',
                  ok=(204, 404))

    def invitation_named(self, name):
        """The pk (the link's token) of the invitation of this name, or None when it is gone (used or expired). Read
        back by name as CONTRACT.md 5.4 allows (view rights only), so the ERP never keeps the token."""
        rows = (self.call('GET', 'stages/invitation/invitations/?' + urllib.parse.urlencode({'name': name})) or {}).get(
            'results') or []
        found = [row for row in rows if row.get('name') == name and row.get('pk')]
        return str(found[0]['pk']) if len(found) == 1 else None

    def delete_invitation_named(self, name):
        """Remove the invitation of this name (the ERP keeps only the name, never the link's token). None there (used
        or expired) is fine."""
        rows = (self.call('GET', 'stages/invitation/invitations/?' + urllib.parse.urlencode({'name': name})) or {}).get(
            'results') or []
        for row in rows:
            if row.get('name') == name and row.get('pk'):
                self.delete_invitation(row['pk'])

    def user(self, username):
        rows = (self.call('GET', 'core/users/?' + urllib.parse.urlencode({'username': username})) or {}).get(
            'results') or []
        found = [row for row in rows if str(row.get('username', '')).lower() == username.lower()]
        return found[0] if len(found) == 1 else None

    WEBAUTHN = 'authentik_stages_authenticator_webauthn.webauthndevice'

    def keys(self, user_pk):
        """The person's passkeys as the sign-in service's contract says to read them (CONTRACT.md, section 5.8): the
        list of all their keys (`authenticators/admin/all/?user=`), and for each WebAuthn key its own record, which
        carries the AAGUID (the list does not, for a key authentik does not know, which ours is). Each answer is
        {pk, aaguid}."""
        answer = self.call('GET', 'authenticators/admin/all/?' + urllib.parse.urlencode({'user': user_pk}))
        rows = answer if isinstance(answer, list) else (answer or {}).get('results') or []
        keys = []
        for row in rows:
            if str(row.get('type') or row.get('meta_model_name') or '').lower() != self.WEBAUTHN:
                continue
            detail = self.call('GET', f'authenticators/admin/webauthn/{urllib.parse.quote(str(row.get("pk")), safe="")}/')
            keys.append({'pk': str(row.get('pk')), 'aaguid': (detail or {}).get('aaguid'),
                         'device_type': (detail or {}).get('device_type')})
        return keys

    def app_keys(self, user_pk):
        """The keys the sign-in service's rule accepted for this person: `attributes.app_keys` of the person, one entry
        per accepted key, keyed by the key's pk."""
        person = self.call('GET', f'core/users/{urllib.parse.quote(str(user_pk), safe="")}/') or {}
        found = (person.get('attributes') or {}).get('app_keys') or {}
        return {str(k) for k in found} if isinstance(found, (dict, list)) else set()

    def app_key_record(self, user_pk, key_pk):
        """The sign-in service's record of one accepted key of the person (`attributes.app_keys[<key pk>]`: its kind
        and `public_key_spki`), or None (fifth review, 1: the new phone proves it holds that key)."""
        person = self.call('GET', f'core/users/{urllib.parse.quote(str(user_pk), safe="")}/') or {}
        found = (person.get('attributes') or {}).get('app_keys') or {}
        record = found.get(str(key_pk)) if isinstance(found, dict) else None
        return record if isinstance(record, dict) else None

    def delete_key(self, pk):
        self.call('DELETE', f'authenticators/admin/webauthn/{urllib.parse.quote(str(pk), safe="")}/',
                  ok=(204, 404))
