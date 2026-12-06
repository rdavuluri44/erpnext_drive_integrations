"""Our native phone app's sign-in on this site (P134): its OAuth client and its Android App Link file.

The app signs in in the phone's browser with Frappe's own OAuth (`frappe.integrations.oauth2.authorize`,
`get_token`, `revoke_token`; PKCE S256, a public client without a secret) and comes back through an https App Link,
`https://<this site's host><link_path>`. Android opens that link in the app only when this host serves
`/.well-known/assetlinks.json` naming the app and its signing certificate, without a sign-in.

Everything comes from the private deployment profile, as the site config key `cloud_native_app`:

    client_id     the OAuth client's ID: 8 to 40 small letters or digits. Not a secret; the app build has the same
                  (`erpClientId`).
    package       the Android app ID, for example `com.example.app` (`erpAppId`).
    fingerprints  the SHA-256 fingerprint(s) of the app's signing certificate(s), 32 pairs of hex digits joined
                  by colons. Without one, `/.well-known/assetlinks.json` answers 404.
    link_path     the return link's path (`erpAppLinkPath`): `/signed-in`, the only one accepted. Never under `/app`:
                  Frappe 16 redirects /app/* to /desk/* with the query, so a return link opened in a browser (the
                  app not installed, or the link not verified) would carry the sign-in code into the Desk and through
                  the sign-in gate. `/signed-in` is a static page (www/signed_in) that drops the code from the
                  address bar and says "Open the app"; the gate lets exactly that path through.
    app_name      the client's name in the Desk, default `Unformat app`.
    under_test    true on production while the app is under test (P38): the client stays blocked there; a marked
                  test copy opens it.

Nothing here is a setting for the admin panel: these are details of one deployment and its app build.
`ensure_client` (after every migrate and every test-copy bootstrap) makes the client exactly as described; a client
changed by hand is put back. It is usable (the working return link, no consent page) only while native sign-in is on
(`cloud_native_mobile_enabled`, so portal/mobile.py accepts its tokens) and P38 does not block the app; otherwise it
is put into P38's blocked state (an unusable `urn:blocked:` return link, consent page on). A client this module made
is blocked the same way when `cloud_native_app` is removed or names another client: no usable client is ever left
outside `mobile.clients()`.
"""
import json
import os
import re
from urllib.parse import urlsplit

import frappe

CONFIG_KEY = 'cloud_native_app'
DEFAULT_LINK_PATH = '/signed-in'
DEFAULT_APP_NAME = 'Unformat app'
SCOPES = 'all openid'
ASSETLINKS_PATH = '/.well-known/assetlinks.json'
ASSETLINKS_METHOD = 'erpnext_drive_integrations.portal.native_app.assetlinks'
SOFTWARE_ID = 'erpnext_drive_integrations.native_app'  # marks the OAuth clients this module makes
BLOCKED_PREFIX = 'urn:blocked:'
BLOCKED_OFF = 'urn:blocked:native-sign-in-off'  # ours: native sign-in off, or the client no longer configured
BLOCKED_P38 = 'urn:blocked:production-test-only-app'  # P38: the app is under test, blocked on production

CLIENT_ID = re.compile(r'[a-z0-9]{8,40}')
PACKAGE = re.compile(r'[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+')
FINGERPRINT = re.compile(r'[0-9A-F]{2}(:[0-9A-F]{2}){31}')
# The only return path: the one the sign-in gate lets through (identity-apps.yaml) and the page www/signed_in serves.
# Any other path would either land under Frappe's own routes or be behind the gate (P141 review: allow, not block).
LINK_PATHS = ('/signed-in',)
APP_NAME = re.compile(r'[A-Za-z0-9 ._-]{1,60}')


class ConfigError(ValueError):
    """The deployment profile's `cloud_native_app` cannot be used as it is."""


def read(value):
    """The checked description of the app, or None when the site has none. Raises ConfigError on a wrong value, so a
    typo in the profile is found at the migrate instead of a sign-in that fails on a phone."""
    if value in (None, '', {}):
        return None
    if not isinstance(value, dict):
        raise ConfigError(CONFIG_KEY + ' must be an object')
    unknown = set(value) - {'client_id', 'package', 'fingerprints', 'link_path', 'app_name', 'under_test'}
    if unknown:
        raise ConfigError(CONFIG_KEY + ' has unknown keys: ' + ', '.join(sorted(unknown)))
    client_id = str(value.get('client_id') or '')
    if not CLIENT_ID.fullmatch(client_id):
        raise ConfigError('client_id must be 8 to 40 small letters or digits')
    package = str(value.get('package') or '')
    if package and not PACKAGE.fullmatch(package):
        raise ConfigError('package must be an Android app ID such as com.example.app')
    prints = value.get('fingerprints') or []
    if isinstance(prints, str):
        prints = [prints]
    prints = [str(p).strip().upper() for p in prints]
    if any(not FINGERPRINT.fullmatch(p) for p in prints):
        raise ConfigError('each fingerprint must be a SHA-256: 32 pairs of hex digits joined by colons')
    if prints and not package:
        raise ConfigError('fingerprints need the package they belong to')
    link_path = str(value.get('link_path') or DEFAULT_LINK_PATH)
    if link_path not in LINK_PATHS:
        raise ConfigError('link_path must be /signed-in: the only return path the sign-in gate lets through and the '
                          'site serves as a page (Frappe redirects /app to /desk with the sign-in code)')
    app_name = str(value.get('app_name') or DEFAULT_APP_NAME)
    if not APP_NAME.fullmatch(app_name):
        raise ConfigError('app_name: 1 to 60 letters, digits, spaces, dots, dashes or underscores')
    under_test = value.get('under_test', False)
    if not isinstance(under_test, bool):
        raise ConfigError('under_test must be true or false')
    return {'client_id': client_id, 'package': package, 'fingerprints': list(dict.fromkeys(prints)),
            'link_path': link_path, 'app_name': app_name, 'under_test': under_test}


def redirect_uri(app, host_name):
    """`https://<this site's host><link_path>`: the return link is always on the site's own host, where the proxy
    serves the App Link file."""
    parts = urlsplit(str(host_name or ''))
    if parts.scheme != 'https' or not parts.hostname:
        raise ConfigError('the site needs host_name as https://<host> for the app\'s return link')
    host = parts.hostname + (f':{parts.port}' if parts.port else '')
    return 'https://' + host + app['link_path']


def fixed_values(app_name):
    """What the client always is: public (no secret at the token endpoint; PKCE S256 is enforced by
    portal/mobile.py), Authorization Code, scopes `all openid`, marked as made here."""
    return {'app_name': app_name, 'scopes': SCOPES, 'grant_type': 'Authorization Code', 'response_type': 'Code',
            'token_endpoint_auth_method': 'None', 'software_id': SOFTWARE_ID}


def client_values(app, host_name):
    """The usable client: no consent page, one redirect URI, the app's return link."""
    uri = redirect_uri(app, host_name)
    return {**fixed_values(app['app_name']), 'skip_authorization': 1, 'redirect_uris': uri, 'default_redirect_uri': uri}


def blocked_values(app_name, uris):
    """P38's blocked state: only `urn:blocked:` return links (no browser can be sent there) and the consent page."""
    uris = [u for u in uris if u.startswith(BLOCKED_PREFIX)] or [BLOCKED_OFF]
    return {**fixed_values(app_name), 'skip_authorization': 0, 'redirect_uris': ' '.join(uris),
            'default_redirect_uri': uris[0]}


def test_copy():
    """A marked test copy, as P38's restore checks it (operations/bootstrap.restore_test_oauth_clients)."""
    return os.environ.get('CLOUD_DEPLOYMENT_TIER') == 'test' and frappe.conf.get('cloud_test_copy') is True


def hand_blocked(doc):
    """The client's return links are all `urn:blocked:` and not only the two this module writes: someone blocked it
    by hand (P38). Our own blocks follow the profile, so removing `under_test` opens the client again."""
    uris = str(doc.get('redirect_uris') or '').split() if doc else []
    return (bool(uris) and all(u.startswith(BLOCKED_PREFIX) for u in uris)
            and any(u not in (BLOCKED_OFF, BLOCKED_P38) for u in uris))


def blocked_by_p38(app, doc):
    """Does P38 block the app here? Never on a marked test copy (P38 opens an app under test there). Elsewhere:
    when the profile says `under_test`, or when the client was blocked by hand (the block is kept, not undone)."""
    if test_copy():
        return False
    return app['under_test'] or hand_blocked(doc)


def statements(app):
    """The Digital Asset Links statement list, or None when the site names no app or no fingerprint."""
    if not app or not app['package'] or not app['fingerprints']:
        return None
    return [{'relation': ['delegate_permission/common.handle_all_urls'],
             'target': {'namespace': 'android_app', 'package_name': app['package'],
                        'sha256_cert_fingerprints': app['fingerprints']}}]


def current():
    """This site's app, or None. A wrong value counts as none here (it is reported at the migrate)."""
    try:
        return read(frappe.conf.get(CONFIG_KEY))
    except ConfigError:
        return None


def client_id():
    app = current()
    return app['client_id'] if app else None


def _write(name, values):
    """Make or put back one OAuth client: `created`, `updated` or `unchanged`."""
    if not frappe.db.exists('OAuth Client', name):
        frappe.get_doc({'doctype': 'OAuth Client', **values}).insert(ignore_permissions=True, set_name=name)
        return 'created'
    doc = frappe.get_doc('OAuth Client', name)
    changed = {k: v for k, v in values.items() if str(doc.get(k) or '') != str(v)}
    if not changed:
        return 'unchanged'
    doc.update(changed)
    doc.save(ignore_permissions=True)
    return 'updated'


def ensure_client():
    """Make or put back the app's OAuth client (after_migrate and the test-copy bootstrap), usable or blocked as the
    module docstring says, and block every other client this module made. Idempotent. Returns the configured
    client's `(created|updated|unchanged, usable|blocked)`, or None when the site names no app."""
    from . import mobile
    app = read(frappe.conf.get(CONFIG_KEY))
    made = set(frappe.get_all('OAuth Client', filters={'software_id': SOFTWARE_ID}, pluck='name'))
    result = None
    if app:
        name = app['client_id']
        doc = frappe.get_doc('OAuth Client', name) if frappe.db.exists('OAuth Client', name) else None
        if not mobile.enabled():
            values = blocked_values(app['app_name'], [BLOCKED_OFF])
        elif blocked_by_p38(app, doc):
            kept = str(doc.get('redirect_uris') or '').split() if hand_blocked(doc) else []
            values = blocked_values(app['app_name'], kept or [BLOCKED_P38])
        else:
            values = client_values(app, frappe.conf.get('host_name'))
        result = (_write(name, values), 'usable' if values['skip_authorization'] else 'blocked')
        made.discard(name)
    for name in sorted(made):  # the profile no longer names it: blocked, never left usable
        old = frappe.get_doc('OAuth Client', name)
        _write(name, blocked_values(old.get('app_name') or DEFAULT_APP_NAME, [BLOCKED_OFF]))
    frappe.db.commit()
    return result


@frappe.whitelist(allow_guest=True, methods=['GET'])
def assetlinks():
    """`/.well-known/assetlinks.json`, public. The proxy sends exactly that path (GET only) here (register FRAPPE-14):
    Frappe answers every other `/.well-known/` path itself and has no hook for this one. 404 without an app."""
    from werkzeug.wrappers import Response
    found = statements(current())
    if not found:
        return Response('Not found\n', status=404, mimetype='text/plain')
    return Response(json.dumps(found, indent=2) + '\n', status=200, mimetype='application/json')

