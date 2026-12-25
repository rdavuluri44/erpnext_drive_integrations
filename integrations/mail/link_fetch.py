"""Fetch one file that a sender put behind a file-sharing link in a mail (P397). The core only: nothing calls it yet.

Rules, all checked here because the link comes from outside and is never trusted:
- a person hands over a link; it must belong to a service of the fixed list below that the administrator switched on.
  The address that is really asked is built here, not taken over;
- https on port 443 only; every redirect is checked again against that service's own hosts;
- a host is looked up once per request, every address must be public, and the connection goes to exactly the address
  that was checked (a DNS answer that changes in between has no effect). The certificate is still checked by name;
- no cookies, no sign-in, no proxy; a service's key goes to that service's API host only;
- a size limit (announced and counted), a time limit for the whole fetch, one fetch at a time per person;
- programs are refused by name, by their first bytes and inside zip files; names are cleaned.
The caller scans the file (integrations/dms/virus_scan.py) before a person can see it. Standard library only.
"""
import hashlib
import http.client
import ipaddress
import os
import re
import socket
import ssl
import struct
import threading
import time
import unicodedata
import zipfile
from collections import namedtuple
from email.message import Message
from urllib.parse import parse_qsl, unquote, urlencode, urljoin, urlsplit

MIB = 1 << 20
MAX_REDIRECTS = 5
MAX_ZIP_NAMES = 10000
CHUNK = 1 << 16
USER_AGENT = 'mail-link-fetch/1 (a person asked for this file)'

# name: (default, lowest, highest). The size must not be above what the virus scanner reads.
SETTINGS = {'max_mb': (100, 1, 1000), 'seconds': (300, 30, 900)}

REFUSALS = {
    'not_a_link': 'the address is not a plain https address',
    'not_on_list': 'no service on the list, or the administrator switched it off',
    'ask_sender': 'no allowed way for a server to fetch this link; ask the sender',
    'folder': 'the link is a folder, not one file',
    'online_document': 'the link is an online document, not a stored file',
    'left_service': 'the service sent us on to a host that is not its own',
    'private_address': 'the host leads to an address that is not public',
    'too_many_redirects': 'more than %d redirects' % MAX_REDIRECTS,
    'gone': 'the file is no longer there',
    'needs_sign_in': 'the service asks for a password or a sign-in',
    'no_file': 'the service answered with a web page instead of the file',
    'too_large': 'above the size limit',
    'too_slow': 'above the time limit',
    'busy': 'the service limits downloads of this file for now',
    'unreachable': 'the service could not be reached or broke off',
    'refused_kind': 'a program, or a file that can carry one unseen',
    'locked_archive': 'an archive with a password, or one that cannot be read, so it cannot be checked',
    'one_at_a_time': 'this person already has a fetch running',
}


class Refused(Exception):
    """The file is not fetched. `code` is a key of REFUSALS; `detail` is for the log, never for the person."""

    def __init__(self, code, detail=''):
        if code not in REFUSALS:
            raise ValueError(code)
        super().__init__(code)
        self.code, self.detail = code, detail


# A leading dot means "any name below it", otherwise the exact name. No file_hosts: known, but never fetched.
Service = namedtuple('Service', 'link_hosts file_hosts')
SERVICES = {
    'dropbox': Service(('dropbox.com', 'www.dropbox.com'), ('www.dropbox.com', '.dl.dropboxusercontent.com')),
    'google-drive': Service(('drive.google.com', 'docs.google.com'), ('www.googleapis.com',)),
    'onedrive': Service(('1drv.ms', 'onedrive.live.com', '.sharepoint.com'), ()),
    'wetransfer': Service(('we.tl', 'wetransfer.com', '.wetransfer.com'), ()),
}
Request = namedtuple('Request', 'service url headers')
File = namedtuple('File', 'name size sha256 hosts')


def setting(name, value=None):
    default, low, high = SETTINGS[name]
    value = default if value is None else value
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ValueError('%s must be a whole number from %d to %d' % (name, low, high))
    return value


# ---- addresses ----
def split(url):
    """The parts of a plain https address, or Refused. Anything two parsers could read differently is refused."""
    if not isinstance(url, str) or len(url) > 4096 or not url.isascii() or re.search(r'[\x00-\x20\x7f\\]', url):
        raise Refused('not_a_link')
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        raise Refused('not_a_link') from None
    host = parts.hostname or ''
    if parts.scheme != 'https' or port not in (None, 443) or '@' in parts.netloc \
            or not re.fullmatch(r'([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z][a-z0-9-]*[a-z0-9]', host):
        raise Refused('not_a_link')
    return parts


def host_in(host, allowed):
    return any(host.endswith(a) and host != a[1:] if a.startswith('.') else host == a for a in allowed)


def service_of(url):
    host = split(url).hostname
    for name, service in SERVICES.items():
        if host_in(host, service.link_hosts):
            return name
    raise Refused('not_on_list')


def plan(url, switched_on, google_key=None):
    """What to ask for a link: a Request whose address is built here. Refused when there is nothing to ask."""
    name, parts = service_of(url), split(url)
    if name not in switched_on:
        raise Refused('not_on_list')
    if not SERVICES[name].file_hosts:
        raise Refused('ask_sender')
    return _dropbox(parts) if name == 'dropbox' else _google(parts, google_key)


def _dropbox(parts):
    # help.dropbox.com/share/force-download: dl=1 on a shared link gives the file itself.
    # A folder (/sh/, /scl/fo/) comes as one zip with a name and a size (seen 25 December 2026).
    if not re.fullmatch(r"/(s|sh|scl/fi|scl/fo)/[A-Za-z0-9_-]+(/[A-Za-z0-9_.~%+@,()!'$&=;:-]*)?", parts.path):
        raise Refused('ask_sender')
    keep = [(k, v) for k, v in parse_qsl(parts.query) if k == 'rlkey']
    return Request('dropbox', 'https://www.dropbox.com%s?%s' % (parts.path, urlencode(keep + [('dl', '1')])), {})


def _google(parts, key):
    # Drive API v3 only: Google's terms rule out automated use of its web download address (robots.txt).
    if re.match(r'/drive/(u/\d+/)?folders/', parts.path):
        raise Refused('folder')
    if parts.hostname == 'docs.google.com' and parts.path not in ('/uc', '/open'):
        raise Refused('online_document')
    query = dict(parse_qsl(parts.query))
    found = re.match(r'/file/(?:u/\d+/)?d/([^/]+)', parts.path)
    file_id = found[1] if found else query.get('id', '') if parts.path in ('/open', '/uc') else ''
    if not re.fullmatch(r'[A-Za-z0-9_-]{10,100}', file_id):
        raise Refused('ask_sender')
    if not key:
        raise Refused('ask_sender', 'no API key set')
    headers = {'X-Goog-Api-Key': key}
    resource = query.get('resourcekey', '')
    if re.fullmatch(r'[A-Za-z0-9_-]{1,100}', resource):
        headers['X-Goog-Drive-Resource-Keys'] = '%s/%s' % (file_id, resource)
    return Request('google-drive', 'https://www.googleapis.com/drive/v3/files/%s?alt=media' % file_id, headers)


# Ranges that lead somewhere else than they say, whatever this Python's is_global answers.
_NOT_PUBLIC = [ipaddress.ip_network(n) for n in (
    '100.64.0.0/10', '192.88.99.0/24', '64:ff9b::/96', '64:ff9b:1::/48', '2001::/32', '2002::/16', 'fec0::/10')]


def is_public(address):
    ip = ipaddress.ip_address(address)
    if ip.version == 6 and (ip.ipv4_mapped or ip.scope_id):
        return False
    return ip.is_global and not ip.is_multicast and not any(ip in n for n in _NOT_PUBLIC if n.version == ip.version)


def public_address(host, resolve=None):
    """One checked address to connect to. One private answer among several refuses the host."""
    try:
        found = [row[4][0] for row in (resolve or socket.getaddrinfo)(host, 443, type=socket.SOCK_STREAM)]
    except OSError:
        found = []
    if not found:
        raise Refused('unreachable', 'no address for ' + host)
    if not all(is_public(a) for a in found):
        raise Refused('private_address', host)
    # The server may have no IPv6 route, so an IPv4 address goes first.
    return sorted(found, key=lambda a: ':' in a)[0]


# ---- the connection ----
class PinnedConnection(http.client.HTTPSConnection):
    """Connects to the address that was checked; the certificate and the Host header stay those of the name."""

    def __init__(self, host, address, timeout, port=443, context=None):
        self.tls = context or ssl.create_default_context()
        super().__init__(host, port, timeout=timeout, context=self.tls)
        self.address = address

    def connect(self):
        self.sock = socket.create_connection((self.address, self.port), self.timeout)
        self.sock = self.tls.wrap_socket(self.sock, server_hostname=self.host)

    def abort(self):
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except (OSError, AttributeError):
            pass


def _open(url, headers, left, connection=PinnedConnection):
    parts = split(url)
    conn = connection(parts.hostname, public_address(parts.hostname), max(1, min(20, left)))
    # Ends a server that keeps sending a few bytes: a socket timeout alone starts again at every byte.
    timer = threading.Timer(max(0.1, left), conn.abort)
    timer.daemon = True

    def close():
        timer.cancel()
        conn.close()
    timer.start()
    try:
        conn.request('GET', parts.path + ('?' + parts.query if parts.query else ''),
                     headers={'User-Agent': USER_AGENT, 'Accept': '*/*', 'Accept-Encoding': 'identity', **headers})
        return conn.getresponse(), close
    except BaseException:
        close()
        raise


_STATUS = {401: 'needs_sign_in', 403: 'needs_sign_in', 404: 'gone', 410: 'gone', 429: 'busy', 509: 'busy'}


def fetch(request, target, max_mb=None, seconds=None, open_url=_open, clock=time.monotonic):
    """Write the file to `target` (a new path only the fetcher reads) and return File. On Refused nothing is left."""
    limit = setting('max_mb', max_mb) * MIB
    ends = clock() + setting('seconds', seconds)
    allowed, url, hosts = SERVICES[request.service].file_hosts, request.url, []
    first_host = split(url).hostname
    made = []  # only a file this call made is ever removed
    try:
        for _ in range(MAX_REDIRECTS + 1):
            host = split(url).hostname
            if not host_in(host, allowed):
                raise Refused('left_service', host)
            hosts.append(host)
            if clock() >= ends:
                raise Refused('too_slow')
            answer, close = open_url(url, request.headers if host == first_host else {}, ends - clock())
            try:
                if answer.status not in (301, 302, 303, 307, 308):
                    result = _keep(answer, target, limit, ends, clock, hosts, made)
                    made.clear()
                    return result
                url = _next(url, answer.headers.get('Location'))
            finally:
                close()
        raise Refused('too_many_redirects')
    except (OSError, http.client.HTTPException) as error:
        raise Refused('too_slow' if clock() >= ends else 'unreachable', type(error).__name__) from None
    finally:
        for path in made:
            os.unlink(path)


def _next(url, location):
    try:
        url = urljoin(url, location or '')
        split(url)
        return url
    except (ValueError, Refused):
        raise Refused('left_service', 'unreadable redirect') from None


def _keep(answer, target, limit, ends, clock, hosts, made):
    if answer.status != 200:
        raise Refused(_STATUS.get(answer.status, 'unreachable'), 'HTTP %d' % answer.status)
    headers = answer.headers
    given = disposition_name(headers.get('Content-Disposition'))
    if given is None:
        # A download carries a name. Without one it is a page: a preview, a password, a sign-in.
        raise Refused('no_file', (headers.get('Content-Type') or '')[:80])
    if (headers.get('Content-Encoding') or 'identity').lower() != 'identity':
        raise Refused('unreachable', 'unexpected encoding')
    name = clean_name(given)
    refuse_name(name)
    announced = headers.get('Content-Length')
    announced = int(announced) if announced and re.fullmatch(r'[0-9]{1,18}', announced) else None
    if announced is not None and announced > limit:
        raise Refused('too_large', '%d bytes' % announced)
    size, digest = 0, hashlib.sha256()
    with open(target, 'xb') as out:
        made.append(target)
        while True:
            block = answer.read1(CHUNK)
            if clock() >= ends:
                raise Refused('too_slow')
            if not block:
                break
            size += len(block)
            if size > limit:
                raise Refused('too_large', 'more than announced')
            digest.update(block)
            out.write(block)
    if announced is not None and size != announced:
        raise Refused('unreachable', 'broke off')
    refuse_content(target)
    return File(name, size, digest.hexdigest(), tuple(hosts))


# ---- names and kinds ----
def disposition_name(header):
    """The file name in a Content-Disposition header ('' when it is an attachment without one); None: no download."""
    if not header:
        return None
    # filename* holds the full name, filename a plain copy for old browsers (RFC 6266); Python's reader takes the copy.
    full = re.search(r";\s*filename\*\s*=\s*utf-8'[^']*'([^;\s]+)", header, re.I)
    if full:
        return unquote(full[1])
    message = Message()
    message['Content-Disposition'] = header
    value = message.get_filename()
    if value is None:
        return '' if header.strip().lower().startswith('attachment') else None
    try:  # http.client reads headers as Latin-1; many servers send plain UTF-8
        value = value.encode('latin-1').decode('utf-8')
    except (UnicodeEncodeError, UnicodeDecodeError):
        pass
    return value


_WINDOWS_NAMES = re.compile(r'(con|prn|aux|nul|com[0-9]|lpt[0-9])\s*(\.|$)', re.I)


def clean_name(name):
    """One safe file name: no folders, no invisible or direction-changing characters, not reserved, at most 150."""
    name = unicodedata.normalize('NFC', unquote(str(name or '')))
    name = re.split(r'[\\/]', name)[-1]
    name = ''.join(' ' if c.isspace() else c for c in name if c.isspace() or unicodedata.category(c)[0] != 'C')
    name = re.sub(r'\s+', ' ', re.sub(r'[<>:"|?*]', '-', name)).strip(' .')
    stem, dot, end = name.rpartition('.')
    if dot and len(end) <= 20:
        name = stem[:149 - len(end)].rstrip(' .') + '.' + end
    else:
        name = name[:150].rstrip(' .')
    if _WINDOWS_NAMES.match(name):
        name = '_' + name
    return name if name.strip(' .-_') else 'file'


# Programs and scripts of Windows, macOS, Linux and Android, web pages (fake sign-ins), Office files with macros, and
# disk images and archives whose names we cannot read with the standard library. Zip stays: we look inside.
REFUSED_KINDS = frozenset('''
 exe com scr pif msi msix msixbundle appx appxbundle msp mst dll sys drv cpl ocx bat cmd ps1 psm1 psd1 ps1xml vbs vbe
 js jse mjs ws wsf wsh wsc hta jar jnlp reg inf scf lnk url website desktop chm hlp gadget application appref-ms msc
 settingcontent-ms library-ms search-ms searchconnector-ms xll wll xla xlam ppam docm dotm xlsm xltm xlsb pptm potm
 ppsm sldm app command pkg dmg workflow scpt sh bash zsh csh ksh run bin deb rpm appimage flatpak flatpakref snap elf
 so py pyw pyz pl rb php apk apks xapk aab ipa iso img vhd vhdx vmdk wim cab ace arj lzh 7z rar tar gz tgz bz2 tbz xz
 txz zst html htm xhtml shtml mht mhtml svg one onepkg'''.split())
_STARTS = (b'MZ', b'\x7fELF', b'#!', b'\xca\xfe\xba\xbe', b'\xfe\xed\xfa\xce', b'\xfe\xed\xfa\xcf',
           b'\xce\xfa\xed\xfe', b'\xcf\xfa\xed\xfe', b'L\x00\x00\x00\x01\x14\x02\x00', b'Rar!\x1a\x07',
           b"7z\xbc\xaf'\x1c", b'MSCF', b'dex\n')


def refuse_name(name):
    _, dot, end = name.rpartition('.')
    if dot and end.strip().lower() in REFUSED_KINDS:
        raise Refused('refused_kind', end[:20])


def refuse_content(path):
    """First bytes, then the names inside a zip (Office files are zips too). What cannot be read cannot be checked."""
    with open(path, 'rb') as stream:
        start = stream.read(16)
    if start.startswith(_STARTS):
        raise Refused('refused_kind', 'first bytes')
    if not zipfile.is_zipfile(path):
        if start.startswith((b'PK\x03\x04', b'PK\x05\x06')):
            raise Refused('locked_archive', 'damaged')
        return
    try:
        with zipfile.ZipFile(path) as archive:
            entries = archive.infolist()
    except (zipfile.BadZipFile, NotImplementedError, ValueError, OSError, struct.error):
        raise Refused('locked_archive', 'damaged') from None
    if len(entries) > MAX_ZIP_NAMES:
        raise Refused('locked_archive', 'too many files')
    for entry in entries:
        if entry.flag_bits & 0x1:
            raise Refused('locked_archive', 'password')
        inner = clean_name(entry.filename).lower()
        # Office keeps printer settings and embedded objects as .bin; vbaProject.bin is its macro.
        if entry.is_dir() or (inner.endswith('.bin') and not inner.startswith('vbaproject')):
            continue
        refuse_name(inner)
        if inner.endswith('.zip'):  # it would hide its names from this check
            raise Refused('locked_archive', 'zip in a zip')


# ---- one at a time ----
class OneEach:
    """`with running.person(user):` refuses a second fetch while the first one runs (one fetcher process)."""

    def __init__(self):
        self._lock, self._people = threading.Lock(), set()

    def person(self, user):
        return _Turn(self, user)


class _Turn:
    def __init__(self, each, user):
        self.each, self.user = each, user

    def __enter__(self):
        with self.each._lock:
            if self.user in self.each._people:
                raise Refused('one_at_a_time')
            self.each._people.add(self.user)

    def __exit__(self, *_):
        with self.each._lock:
            self.each._people.discard(self.user)
