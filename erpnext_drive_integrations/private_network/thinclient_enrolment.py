"""The company's Universal Client enrolment, shown to the admin on "Thin clients waiting" (P235 with P234; owner,
14 December 2026: the enrolment code should be visible to admins, not only in a root-only file on the server). The
rules, with no Frappe.

The enrolment code is the fingerprint of the company's settings keyring (`integrations/thinclient/.../tcenrol.py`):
not a secret, it only tells a thin client which key to trust; an administrator still approves every thin client. The
person setting up a PC types the settings server's address and this code on "Set up this Universal Client".

Site config `cloud_thinclient_enrolment` (written by the deployment profile, never in Git), from the company's signing
tool (`sign_settings.py --show-enrolment` prints both):
  {"server": "vpn.example.com", "code": "XXXX-XXXX-XXXX-XXXX-XXXX-XXXX"}
The code is taken from the config, not from the server, so the page cannot be made to show another company's code by
whoever answers at that address. The page also reads the published enrolment (`enrol.json`, a public file) and says
whether its key has this code, so a stale config or a changed bundle shows up here before a PC is set up with it.
"""
import base64
import binascii
import hashlib
import json
import re
import urllib.error
import urllib.parse
import urllib.request

# As tcenrol (the tests check that both give the same code for the same keyring).
ALPHABET = '0123456789ABCDEFGHJKMNPQRSTVWXYZ'
CODE_DATA = 23
CODE_LENGTH = CODE_DATA + 1
DOMAIN = b'universal-client enrolment v1\n'
BUNDLE_PATH = '/thinclient/settings/enrol.json'
BUNDLE_MAX = 96 * 1024
QR_SCHEME = 'universal-client'
HOST = re.compile(r'^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)*$')
TIMEOUT = 5               # fixed: the admin's page waits at most this long for the published enrolment

# What the page says of the published enrolment (status, sentence).
PUBLISHED = {
    'matches': 'The company\'s published enrolment has this code: a PC set up with it trusts the company\'s key.',
    'differs': 'The company\'s published enrolment has another code. Do not set up PCs until the operator checks '
               'the signing tool\'s code and the published enrolment (SOP "Enrolling a company\'s thin clients").',
    'unreadable': 'The published enrolment could not be read from the server. PCs set up now would get the same '
                  'answer: check that the settings server publishes enrol.json.',
}


class ConfigError(ValueError):
    pass


def _check_char(data):
    return ALPHABET[sum((2 * i + 1) * ALPHABET.index(c) for i, c in enumerate(data)) % 32]


def fingerprint(keyring):
    digest = int.from_bytes(hashlib.sha256(DOMAIN + keyring).digest(), 'big')
    bits = digest >> (256 - 5 * CODE_DATA)
    return ''.join(ALPHABET[(bits >> (5 * (CODE_DATA - 1 - i))) & 31] for i in range(CODE_DATA))


def group(code):
    return '-'.join(code[i:i + 4] for i in range(0, len(code), 4))


def normalise_code(text):
    raw = re.sub(r'[\s-]', '', text if isinstance(text, str) else '').upper().translate(str.maketrans('OIL', '011'))
    if len(raw) != CODE_LENGTH or any(c not in ALPHABET for c in raw) or _check_char(raw[:CODE_DATA]) != raw[-1]:
        raise ConfigError('cloud_thinclient_enrolment.code is not an enrolment code (24 characters, as the signing '
                          'tool prints it).')
    return raw


def normalise_server(text):
    if not isinstance(text, str) or not text.strip() or len(text) > 300:
        raise ConfigError('cloud_thinclient_enrolment.server is missing.')
    text = text.strip()
    parts = urllib.parse.urlsplit(text if '://' in text else 'https://' + text)
    try:
        port = parts.port
    except ValueError:
        port = -1
    host = (parts.hostname or '').lower()
    if parts.scheme != 'https' or parts.username or parts.password or parts.query or parts.fragment or \
            parts.path not in ('', '/') or port == -1 or not HOST.match(host):
        raise ConfigError('cloud_thinclient_enrolment.server must be the settings server\'s address, such as '
                          'vpn.example.com.')
    return host + (f':{port}' if port and port != 443 else '')


def config(raw):
    """{server, code (grouped), qr} from the site config, or None when the block is absent or `enabled: false`."""
    if not raw:
        return None
    if not isinstance(raw, dict):
        raise ConfigError('cloud_thinclient_enrolment must be an object.')
    if raw.get('enabled') is False:
        return None
    server = normalise_server(raw.get('server'))
    code = group(normalise_code(raw.get('code')))
    return {'server': server, 'code': code, 'qr': f'{QR_SCHEME}:enrol?server={server}&code={code}'}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def published(settings, opener=None):
    """'matches', 'differs' or 'unreadable': does the bundle at the settings server carry a keyring with this code?
    Only the fingerprint is compared; the thin client checks the bundle's signature itself when it enrols."""
    opener = opener or urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open('https://' + settings['server'] + BUNDLE_PATH, timeout=TIMEOUT) as answer:
            blob = answer.read(BUNDLE_MAX + 1)
        if len(blob) > BUNDLE_MAX:
            return 'unreadable'
        keyring = base64.b64decode(json.loads(blob.decode('utf-8'))['settings_keyring_b64'], validate=True)
    except (OSError, ValueError, KeyError, TypeError, binascii.Error, urllib.error.URLError):
        return 'unreadable'
    return 'matches' if fingerprint(keyring) == normalise_code(settings['code'])[:CODE_DATA] else 'differs'
