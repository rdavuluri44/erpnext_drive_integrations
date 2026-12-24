"""The Universal Client's enrolment (P235; owner, 13 December 2026: one thin-client image for every company).

The image carries no company: no settings address, no settings key, no logo, no name. At its first start a device
asks for its company's server address and enrolment code (typed, or read from a QR code by a USB camera), fetches the
company's enrolment bundle from https://<server>/thinclient/settings/enrol.json, and keeps it with the rest of its
saved state (in the vault, sealed to the PC). From then on its settings are checked against the company's key from
the bundle; the system and its updates stay checked against our own keys, built into the image, the same for every
company.

The trust design (decision log, "Universal Client"):
  - The enrolment code is the fingerprint of the company's settings keyring (the key in use and its spare, P222):
    23 characters of Crockford base32 (115 bits of a SHA-256 over the keyring) and one check character, shown as six
    groups of four. It is not a secret: it proves which key the device is to trust, nothing more. Joining the
    company's private network still needs an administrator's approval (thinclient-tailnet).
  - The bundle is signed with that same key (a detached gpg signature, enrol.json.sig). The device accepts it only
    when the keyring in it has the code's fingerprint and gpgv accepts the signature with that keyring. So the code
    proves the key, and the key proves everything else in the bundle (settings address, private-network server,
    update address, name, logo). A wrong server, a tampered bundle or another company's bundle is refused.
  - A typing mistake is caught by the check character before anything is fetched.
  - The bundle, its signature and the code are kept together and checked again at every start.

One code (P235 follow-up; owner, 15 December 2026: "ONE code"): the first-start page asks for the company's server
address only; the enrolment code and its QR code are no longer typed. Trust comes from the administrator's approval:
  - The PC fetches the bundle from the address typed (https, the system's certificate check) and reads only where to
    ask for its approval: the private-network server, which must be the address typed itself (same host and port;
    'other-login-server' otherwise), so the server that approves the PC and the server that gives it the key are one.
    Nothing is kept and no settings are used before the approval (the bundle waits in memory, 'pending').
  - The PC asks that server to join and shows its one approval code; the company's administrator approves it.
  - Only once the PC has joined that server's private network (an administrator approved it) does it fetch the bundle
    again, check that its key is the one it saw before the approval ('key-changed' otherwise) and that it is signed by
    that key, and keep it: the company's settings key is pinned from then on, as an enrolled PC's always was.
  - A wrong address that is not a company's server is refused (no bundle, not https, another private-network server);
    another real company's address waits for an approval that company's administrator does not give; a server whose
    certificate is not valid for the address typed is never asked. A device enrolled before (with a code, or migrated)
    keeps its company and its pinned key unchanged: its kept enrolment is read exactly as before.
  The code functions stay: kept enrolments carry the keyring's fingerprint as their code, sign_settings.py still prints
  the code for sticks written from images that ask for it (20261214 and earlier, until they update), and migration
  writes it.

Every limit is in this module (the owner's rule: defaults and ranges in one place). Written with AI assistance
(Claude).
"""
import base64
import binascii
import hashlib
import json
import os
import re
import subprocess
import tempfile
from urllib.parse import parse_qs, urlsplit

ALPHABET = '0123456789ABCDEFGHJKMNPQRSTVWXYZ'   # Crockford base32: no I, L, O or U
CODE_DATA = 23                                  # characters from the fingerprint (115 bits)
CODE_LENGTH = CODE_DATA + 1                     # and one check character
DOMAIN = b'universal-client enrolment v1\n'     # what the fingerprint is of, so it is never another hash's prefix
BUNDLE_PATH = '/thinclient/settings/enrol.json'  # next to settings.json, on the route the settings already have
BUNDLE_NAME = 'enrol.json'
SIGNATURE_NAME = 'enrol.json.sig'
INFO_NAME = 'enrolment.json'                    # the code, the server and where the bundle came from
FOLDER = 'enrolment'                            # in the vault (or wherever the device keeps its saved state)
BUNDLE_MAX = 96 * 1024                          # a keyring with a spare is a few KB
LOGO_MAX = 2 * 1024 * 1024                      # as the settings' start-screen logo (tcsettings.LOGO_MAX_BYTES)
LOGO_NAMES = ('logo.svg', 'logo.png')
QR_SCHEME = 'universal-client'                  # universal-client:enrol?server=<host>&code=<code>
NAME = re.compile(r'^[\w][\w .,()&/+-]{0,39}$')
SHA256 = re.compile(r'^[0-9a-f]{64}$')
HOST = re.compile(r'^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)*$')
UNSAFE = set(' "\'\\<>`$')
FIELDS = {'format', 'name', 'settings_url', 'settings_keyring_b64', 'login_server', 'update_url', 'logo',
          'logo_sha256'}
FORMAT = 1
# The refusal codes (the guide lists each, with what the person sees). No sample address in them (20 December 2026).
REFUSALS = {
    'code-format': 'The enrolment code has 24 letters and digits.',
    'code-typo': 'The enrolment code has a typing mistake. Check it and type it again.',
    'server': 'The server address is not a plain address.',
    'unreachable': 'The server could not be reached. Check the network and the address.',
    'not-found': 'This server has no enrolment for thin clients.',
    'not-settings-server': 'This address is not the company\'s settings server. Type the settings server\'s address '
                           'from your administrator\'s sheet (often the private-network server), or hold the sheet\'s QR code in '
                           'front of the camera.',
    'too-large': 'The server sent more than an enrolment holds.',
    'bad-bundle': 'The server sent an enrolment this device cannot read.',
    'code-mismatch': 'The code does not belong to this server\'s company. Check the code and the address.',
    'bad-signature': 'The server\'s enrolment is not signed by the company\'s key. It was not used.',
    'bad-logo': 'The company\'s logo does not match its enrolment. It was not used.',
    'enrolled': 'This device already belongs to a company. To move it, erase it first.',
    'no-place': 'This device has nowhere to keep its enrolment.',
    # P248: checked before the server is asked; the page names the cable, the Wi-Fi page or the adapter without a driver
    'no-network': 'No network. Connect a network cable, or choose a Wi-Fi network.',
    # One code (P235 follow-up, 15 December 2026)
    'other-login-server': 'This server sends its PCs to another private-network server, so it is not the company\'s '
                          'server. Type the address of your organization\'s private-network server.',
    'key-changed': 'The company\'s settings key changed while this PC waited for its approval. Nothing was kept. '
                   'Type the address again.',
}


class EnrolError(ValueError):
    """A refusal: .code is one of REFUSALS, str() the text the person sees."""

    def __init__(self, code, detail=''):
        self.code = code
        super().__init__(REFUSALS[code] + (f' ({detail})' if detail else ''))


# ---------- the code ----------

def _value(char):
    return ALPHABET.index(char)


def check_char(data):
    """The check character of the 23 data characters: odd weights, so any one wrong character is caught."""
    return ALPHABET[sum((2 * i + 1) * _value(c) for i, c in enumerate(data)) % 32]


def fingerprint(keyring):
    """The 23 data characters for a keyring (bytes): its SHA-256 with our domain, in Crockford base32."""
    digest = int.from_bytes(hashlib.sha256(DOMAIN + keyring).digest(), 'big')
    bits = digest >> (256 - 5 * CODE_DATA)
    return ''.join(ALPHABET[(bits >> (5 * (CODE_DATA - 1 - i))) & 31] for i in range(CODE_DATA))


def code_for(keyring):
    """The enrolment code of a keyring, as people see it: six groups of four."""
    data = fingerprint(keyring)
    return group(data + check_char(data))


def group(code):
    return '-'.join(code[i:i + 4] for i in range(0, len(code), 4))


def normalise_code(text):
    """The 24 characters of a typed or scanned code, or EnrolError. Spaces and dashes are left out; O reads as 0,
    I and L as 1 (Crockford); small letters are made capitals."""
    if not isinstance(text, str):
        raise EnrolError('code-format')
    raw = re.sub(r'[\s-]', '', text).upper().translate(str.maketrans('OIL', '011'))
    if len(raw) != CODE_LENGTH or any(c not in ALPHABET for c in raw):
        raise EnrolError('code-format')
    if check_char(raw[:CODE_DATA]) != raw[CODE_DATA]:
        raise EnrolError('code-typo')
    return raw


def code_matches(keyring, code):
    return fingerprint(keyring) == normalise_code(code)[:CODE_DATA]


# ---------- the server and the QR code ----------

def normalise_server(text):
    """host or host:port of the company's server (what a person types: an address, with or without https://)."""
    if not isinstance(text, str) or not text.strip() or len(text) > 300:
        raise EnrolError('server')
    text = text.strip()
    if any(c in UNSAFE for c in text):
        raise EnrolError('server')
    if '://' not in text:
        text = 'https://' + text
    u = urlsplit(text)
    try:
        port = u.port
    except ValueError:
        raise EnrolError('server') from None
    host = (u.hostname or '').lower()
    if u.scheme != 'https' or u.username or u.password or u.query or u.fragment or u.path not in ('', '/') \
            or not HOST.match(host) or host.replace('.', '').isdigit() and host.count('.') != 3:
        raise EnrolError('server')
    return host + (f':{port}' if port and port != 443 else '')


def bundle_url(server):
    return 'https://' + normalise_server(server) + BUNDLE_PATH


def qr_text(server, code):
    """What the QR code on the company's admin sheet holds."""
    return f'{QR_SCHEME}:enrol?server={normalise_server(server)}&code={group(normalise_code(code))}'


def parse_qr(text):
    """(server, code) from a scanned QR code, or EnrolError (a QR code of something else reads as 'code-format')."""
    if not isinstance(text, str) or not text.startswith(QR_SCHEME + ':enrol?'):
        raise EnrolError('code-format', 'not an enrolment QR code')
    query = parse_qs(text.split('?', 1)[1])
    server = (query.get('server') or [''])[0]
    code = (query.get('code') or [''])[0]
    return normalise_server(server), group(normalise_code(code))


# ---------- the bundle ----------

def _plain_https(text, path_ok=True):
    if not isinstance(text, str) or any(c in UNSAFE for c in text):
        return False
    u = urlsplit(text)
    return (u.scheme == 'https' and bool(u.hostname) and not u.username and not u.password and not u.query
            and not u.fragment and (path_ok or u.path in ('', '/')))


def make_bundle(settings_url, keyring, login_server='', update_url='', name='', logo='', logo_sha256=''):
    """The bundle a company publishes (sign_settings.py): checked here exactly as the device checks it."""
    bundle = {'format': FORMAT, 'name': name, 'settings_url': settings_url,
              'settings_keyring_b64': base64.b64encode(keyring).decode('ascii'), 'login_server': login_server,
              'update_url': update_url, 'logo': logo, 'logo_sha256': logo_sha256}
    return check_bundle(bundle)


def check_bundle(raw):
    """The bundle's fields, checked (EnrolError 'bad-bundle' naming the first problem). Unknown fields are refused:
    the bundle is the device's root of trust, so nothing in it goes unread."""
    if not isinstance(raw, dict):
        raise EnrolError('bad-bundle', 'not an object')
    extra = set(raw) - FIELDS
    if extra:
        raise EnrolError('bad-bundle', 'unknown fields ' + ', '.join(sorted(extra)))
    b = {'name': '', 'login_server': '', 'update_url': '', 'logo': '', 'logo_sha256': ''}
    b.update(raw)
    if b.get('format') != FORMAT:
        raise EnrolError('bad-bundle', 'format')
    settings_url = b.get('settings_url')
    # The settings address may be http: the settings file is signed, as it was when the address was in the image.
    if not isinstance(settings_url, str) or any(c in UNSAFE for c in settings_url) or \
            urlsplit(settings_url).scheme not in ('https', 'http') or not urlsplit(settings_url).hostname or \
            urlsplit(settings_url).query or urlsplit(settings_url).fragment:
        raise EnrolError('bad-bundle', 'settings_url')
    try:
        keyring = base64.b64decode(b.get('settings_keyring_b64') or '', validate=True)
    except (binascii.Error, ValueError, TypeError):
        raise EnrolError('bad-bundle', 'settings_keyring_b64') from None
    if not 32 <= len(keyring) <= 64 * 1024:
        raise EnrolError('bad-bundle', 'settings_keyring_b64')
    if b['login_server'] and not _plain_https(b['login_server'], path_ok=False):
        raise EnrolError('bad-bundle', 'login_server')
    if b['update_url'] and not _plain_https(b['update_url']):
        raise EnrolError('bad-bundle', 'update_url')
    if b['name'] and not (isinstance(b['name'], str) and NAME.match(b['name'])):
        raise EnrolError('bad-bundle', 'name')
    if b['logo'] not in ('',) + LOGO_NAMES:
        raise EnrolError('bad-bundle', 'logo')
    if bool(b['logo']) != bool(b['logo_sha256']) or (b['logo'] and not SHA256.match(str(b['logo_sha256']))):
        raise EnrolError('bad-bundle', 'logo_sha256')
    return b


def keyring_of(bundle):
    return base64.b64decode(bundle['settings_keyring_b64'])


def gpgv_ok(data, signature, keyring, workdir):
    """True when gpgv accepts the detached signature over data with this keyring (all bytes)."""
    os.makedirs(workdir, exist_ok=True)
    paths = []
    try:
        for blob in (data, signature, keyring):
            fd, path = tempfile.mkstemp(dir=workdir, prefix='enrol-')
            with os.fdopen(fd, 'wb') as handle:
                handle.write(blob)
            paths.append(path)
        done = subprocess.run(['gpgv', '--keyring', paths[2], paths[1], paths[0]], capture_output=True,
                              env=dict(os.environ, GNUPGHOME=workdir))
        return done.returncode == 0
    finally:
        for path in paths:
            try:
                os.unlink(path)
            except OSError:
                pass


def verify(data, signature, code, workdir, signed=True):
    """The bundle from its bytes, or EnrolError: it must read, its keyring must have the code's fingerprint, and (when
    signed) gpgv must accept its signature with that keyring. signed=False only for a bundle this device wrote itself
    from an image it already trusted (migration), which never came over the network."""
    code = normalise_code(code)
    if len(data) > BUNDLE_MAX:
        raise EnrolError('too-large')
    try:
        bundle = check_bundle(json.loads(data.decode('utf-8')))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise EnrolError('bad-bundle', 'not JSON') from None
    keyring = keyring_of(bundle)
    if not code_matches(keyring, code):
        raise EnrolError('code-mismatch')
    if signed and not (signature and gpgv_ok(data, signature, keyring, workdir)):
        raise EnrolError('bad-signature')
    return bundle


def logo_ok(blob, bundle):
    return bool(bundle['logo']) and blob is not None and len(blob) <= LOGO_MAX and \
        hashlib.sha256(blob).hexdigest() == bundle['logo_sha256']


# ---------- one code: trust from the approval (P235 follow-up, owner, 15 December 2026) ----------

PENDING_NAME = 'enrol-pending.json'   # in memory (/run/thinclient): the address typed, until the approval
REFUSED_NAME = 'enrol-refused.json'   # in memory: why the last approved join was not kept, for the page
NODE_NAME = 'enrolment-node.json'     # with the saved state: which private-network server the node state belongs to
APPROVED = 'approved'                 # the source of an enrolment kept after an administrator's approval


def verify_signed(data, signature, workdir):
    """The bundle from its bytes, or EnrolError: it must read, and gpgv must accept its signature with the keyring in
    it. This proves only that whoever published it holds that key; what makes the key trusted is the approval."""
    if len(data) > BUNDLE_MAX:
        raise EnrolError('too-large')
    try:
        bundle = check_bundle(json.loads(data.decode('utf-8')))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise EnrolError('bad-bundle', 'not JSON') from None
    if not (signature and gpgv_ok(data, signature, keyring_of(bundle), workdir)):
        raise EnrolError('bad-signature')
    return bundle


def keyring_sha256(bundle):
    return hashlib.sha256(keyring_of(bundle)).hexdigest()


def login_server_for(server, bundle):
    """The private-network server this PC asks to join: the address typed itself. A bundle that names another one
    is refused, so the server that approves the PC is the server that gives it the company's key."""
    server = normalise_server(server)
    named = bundle.get('login_server') or ''
    if named:
        try:
            same = normalise_server(named) == server
        except EnrolError:
            same = False
        if not same:
            raise EnrolError('other-login-server')
    return 'https://' + server


def pending_record(server, bundle, login_server, desk='', when=''):
    """What the PC keeps in memory while it waits for the approval: never trusted for the settings."""
    return {'server': normalise_server(server), 'login_server': login_server, 'keyring_sha256': keyring_sha256(bundle),
            'name': bundle['name'], 'desk': desk, 'at': when}


def check_after_approval(server, data, signature, pending, workdir):
    """The bundle fetched again once the PC has joined: signed by its own key, the same key the PC saw before the
    approval, and the same private-network server. Returns (bundle, code) or raises EnrolError."""
    bundle = verify_signed(data, signature, workdir)
    if keyring_sha256(bundle) != pending.get('keyring_sha256'):
        raise EnrolError('key-changed')
    if login_server_for(server, bundle) != pending.get('login_server'):
        raise EnrolError('other-login-server')
    return bundle, code_for(keyring_of(bundle))


# ---------- kept with the saved state ----------

def _write(path, blob, mode=0o600):
    tmp = path + '.new'
    with open(tmp, 'wb') as handle:
        handle.write(blob)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def store(base, data, signature, code, server, source, logo=None, when='', checked=''):
    """Keep the bundle in base/enrolment (the vault): the bundle's own bytes, its signature, the logo and the code.
    Anything kept there before is replaced (a device holds one company). checked: for a migration, what the slot check
    said of the earlier system ("verified VERSION" or "unverified REASON"), kept for the support report."""
    folder = os.path.join(base, FOLDER)
    os.makedirs(folder, mode=0o700, exist_ok=True)
    for name in os.listdir(folder):
        os.unlink(os.path.join(folder, name))
    _write(os.path.join(folder, BUNDLE_NAME), data)
    if signature:
        _write(os.path.join(folder, SIGNATURE_NAME), signature)
    bundle = check_bundle(json.loads(data.decode('utf-8')))
    if logo is not None and bundle['logo']:
        _write(os.path.join(folder, bundle['logo']), logo)
    info = {'code': group(normalise_code(code)), 'server': server, 'source': source, 'at': when}
    if checked:
        info['checked'] = checked
    _write(os.path.join(folder, INFO_NAME), (json.dumps(info, indent=1) + '\n').encode('utf-8'))
    return folder


def _read(path, limit):
    try:
        with open(path, 'rb') as handle:
            return handle.read(limit + 1)
    except OSError:
        return None


def load(base, workdir):
    """(bundle, info, logo bytes or None) kept in base/enrolment, checked again as when it was fetched; None when
    there is none or it does not check out (the device then enrols again)."""
    folder = os.path.join(base, FOLDER)
    data = _read(os.path.join(folder, BUNDLE_NAME), BUNDLE_MAX)
    raw_info = _read(os.path.join(folder, INFO_NAME), 4096)
    if data is None or raw_info is None:
        return None
    try:
        info = json.loads(raw_info.decode('utf-8'))
        signature = _read(os.path.join(folder, SIGNATURE_NAME), 64 * 1024)
        bundle = verify(data, signature, info.get('code', ''), workdir, signed=info.get('source') != 'migrated')
    except (EnrolError, UnicodeDecodeError, json.JSONDecodeError, AttributeError):
        return None
    logo = _read(os.path.join(folder, bundle['logo']), LOGO_MAX) if bundle['logo'] else None
    return bundle, info, (logo if logo is not None and logo_ok(logo, bundle) else None)


# ---------- what the bundle becomes on the device ----------

SOURCE_FILE = 'etc/thinclient/settings-source.json'
KEYRING_FILE = 'etc/thinclient/settings-keyring.gpg'
RUNTIME_INFO = 'etc/thinclient/enrolment.json'
PAGES = 'usr/share/thinclient/pages'
BUILTIN_LOGOS = ('builtin-logo.svg', 'builtin-logo.png')   # as tcsettings.BUILTIN_LOGOS


def install(bundle, info, root='/', logo=None):
    """Write what the settings service reads (the settings address and the company's key) and the company's logo as
    the start screen's built-in one, in the running system (in memory: a live system's /etc is new at every start)."""
    def put(rel, blob, mode=0o644):
        path = os.path.join(root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        _write(path, blob, mode)
    put(SOURCE_FILE, (json.dumps({'url': bundle['settings_url']}, indent=2) + '\n').encode('utf-8'))
    put(KEYRING_FILE, keyring_of(bundle))
    public = {'name': bundle['name'], 'server': info.get('server', ''), 'code': info.get('code', ''),
              'source': info.get('source', ''), 'checked': info.get('checked', ''),
              'login_server': bundle['login_server'],
              'update_url': bundle['update_url']}
    put(RUNTIME_INFO, (json.dumps(public, indent=2) + '\n').encode('utf-8'))
    if logo is not None and logo_ok(logo, bundle):
        name = 'builtin-logo.' + bundle['logo'].rsplit('.', 1)[1]
        for other in BUILTIN_LOGOS:
            if other != name:
                try:
                    os.unlink(os.path.join(root, PAGES, other))
                except OSError:
                    pass
        put(os.path.join(PAGES, name), logo)
        put(os.path.join(PAGES, 'logo.js'), ('window.TC_LOGO = ' + json.dumps(name) + ';\n').encode('utf-8'))


def runtime_info(root='/'):
    try:
        with open(os.path.join(root, RUNTIME_INFO), encoding='utf-8') as handle:
            got = json.load(handle)
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


def fill_settings(s, info):
    """The bundle's private-network server and update address stand in while the signed settings leave them empty;
    a value in the signed settings (signed by the same key) always wins."""
    if info.get('login_server') and not s['tailnet']['login_server']:
        s['tailnet']['login_server'] = info['login_server']
    if info.get('update_url') and not s['update_url']:
        s['update_url'] = info['update_url']
    return s


# ---------- migration: a device that had its company built in (P235, 13 December 2026) ----------

def from_old_system(sysroot, source_rel=SOURCE_FILE, keyring_rel=KEYRING_FILE):
    """A bundle (bytes), its code and its logo from a company-built system (mounted at sysroot), or None when that
    system carries no company. The caller has checked the system against our signed list first."""
    try:
        with open(os.path.join(sysroot, source_rel), encoding='utf-8') as handle:
            source = json.load(handle)
        with open(os.path.join(sysroot, keyring_rel), 'rb') as handle:
            keyring = handle.read(64 * 1024 + 1)
    except (OSError, ValueError):
        return None
    if not isinstance(source, dict) or not source.get('url') or not keyring:
        return None
    logo, logo_name = None, ''
    for name in BUILTIN_LOGOS:
        blob = _read(os.path.join(sysroot, PAGES, name), LOGO_MAX)
        if blob is not None and len(blob) <= LOGO_MAX:
            logo, logo_name = blob, 'logo.' + name.rsplit('.', 1)[1]
            break
    try:
        bundle = make_bundle(source['url'], keyring, logo=logo_name,
                             logo_sha256=hashlib.sha256(logo).hexdigest() if logo else '')
    except EnrolError:
        return None
    data = (json.dumps(bundle, indent=2) + '\n').encode('utf-8')
    return data, code_for(keyring), logo
