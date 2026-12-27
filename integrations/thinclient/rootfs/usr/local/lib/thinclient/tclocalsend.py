"""LocalSend on the thin client (P308; owner, 20 December 2026: "can you build local send within ts.image and make it a
configurable item ... i think this is useful for sharing files on lan with other non-TS users / they're on vpn so remote
sharing also possible?").

Our own small implementation of LocalSend's open protocol, version 2 (https://github.com/localsend/protocol): the HTTPS
upload API on TCP 53317, so ordinary LocalSend apps on the private network find a thin client, send to it and receive
from it. No LocalSend code is copied. Since 24 December 2026 (owner, 23 December 2026: "TC sessions not showing users on
lan. i see this as a security risk anyway. lets stop this"; "yes to 13,14,16,17", 24 December 2026) only on the private
network: nothing is announced or answered on the office network (no multicast there, its interfaces closed by the
firewall rule). The same UDP port on the private network carries the server's signed nudge, LS_broadcast (P374,
nudge_parts and NudgeGate below). This module holds the protocol's messages, names and file
types, the peer list, the transfers in both directions, the two HTTP handlers (the office network's, and the Desk
page's on 127.0.0.1:8770) and the firewall rule; thinclient-localsend runs them. Received files are kept in memory only,
until the Desk has saved them in the person's Drive. Written with AI assistance (Claude).
"""
import base64
import hashlib
import hmac
import http.client
import ipaddress
import json
import os
import queue
import re
import secrets
import ssl
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import urllib.error
import urllib.request
from urllib.parse import parse_qs, quote, urlsplit

MULTICAST = '224.0.0.167'
PORT = 53317
API_PORT = 8770                 # the Desk page's calls (8765 downloads, 8766 Wi-Fi, 8767 approval, 8768 Web, 8769 enrol)
VERSION = '2.0'
BASE = '/api/localsend/v2/'
DEVICE_MODEL = 'Thin client'
DEVICE_TYPE = 'desktop'
DEVICE_TYPES = ('mobile', 'desktop', 'web', 'headless', 'server')
OFFER_SECONDS = 60              # the person's Accept or Decline (owner: 60 s)
SESSION_IDLE_SECONDS = 120      # an accepted transfer whose bytes stop coming is dropped
HELD_SECONDS = 600              # received files the Desk has not collected are dropped
PEER_SECONDS = 900              # a device not heard of for this long leaves the list
ANNOUNCE_SECONDS = 300
PROBE_SECONDS = 120             # the private network's thin clients are asked this often
RATE_PER_MINUTE = 20            # requests from one address (prepare-upload and register)
LAN_REQUESTS_MAX = 16           # office-network requests handled at once; more get 429
LAN_CONNECTIONS_MAX = 24        # office-network connections open at once; more are closed at once
API_CONNECTIONS_MAX = 16        # the Desk page's connections open at once
CONNECTION_SECONDS = 30         # a connection that sends nothing for this long is closed
DATAGRAM_WORKERS = 4            # threads that handle multicast messages; the rest wait in a queue
DATAGRAM_QUEUE = 64             # multicast messages waiting; more are dropped
MEMORY_BUDGET = 160 * 1024 * 1024   # file bytes in memory at once (incoming, held, going out); the unit has 400 MB
# Only an administrator's approval on the private network's server gives either tag. A Windows client (P198) is found and
# listed like a thin client, but never verified: on a PC any program of its user can speak for the app and claim any name.
THIN_CLIENT_TAG = 'tag:thinclient'
WINDOWS_CLIENT_TAG = 'tag:desktopclient'
SEND_ANSWER_SECONDS = 120       # how long the other device's person may take to answer
SENDS_MAX = 3                   # transfers going out at once
BODY_MAX = 256 * 1024           # a protocol JSON body
FILES_MAX = 100                 # files in one incoming transfer
CHUNK = 256 * 1024
TABLE = 'thinclient_localsend'
TAILNET_IFACE = 'tailscale0'
TAILNET_NETS = (ipaddress.ip_network('100.64.0.0/10'), ipaddress.ip_network('fd7a:115c:a1e0::/48'))
CONTROL = re.compile(r'[\x00-\x1f\x7f]')
TOKEN_HEADER = 'X-Thinclient-Web-Token'
# P311 (owner, 20 December 2026: "LS: server need to keep a track of who sent whom and what"): every send and receive
# is reported to the ERP with the Work session's ticket; the reports wait on the data partition while it cannot be
# reached.
REPORT_API = '/api/method/erpnext_drive_integrations.thinclient_sessions.localsend_api.report'
REPORTS_MAX = 2000              # reports kept while the ERP does not answer; the oldest go first
REPORT_DAYS = 30                # a report not sent within this many days is dropped
REPORT_SEND_SECONDS = (15, 30, 60, 120, 300)   # the wait before the next try while the ERP does not answer
# 403 `tc_session_ended` (the ERP closed the session after 30 minutes without hearing from it, for example during a
# network cut; its next beat with the session's own ticket reopens it, the ERP side, 27 December 2026): the report is
# kept and sent again after the next beat (a beat's interval, tcsession.BEAT_SECONDS), for at most 2 hours from its
# first such refusal: long enough for a cut and the beats that reopen the session, short enough not to carry reports of
# a session the ERP really ended. REPORTS_MAX still holds.
REPORT_ENDED_WAIT_SECONDS = 300
REPORT_ENDED_KEEP_SECONDS = 2 * 3600
REFUSED_PER_MINUTE = 20         # refused offers recorded per sender address a minute; more are only counted
# An offer refused before the person is asked, as the record's result (coordinator, 20 December 2026, on the owner's
# "who sent whom and what").
REFUSED_RESULTS = {'type-not-allowed': 'refused-type', 'too-large': 'refused-size', 'busy': 'refused-busy',
                   'signed-out': 'refused-signed-out', 'receive-off': 'refused-off', 'outside': 'refused-outside'}

# The file types (localsend.allowed_types). A file's category is decided by its name's extension; the MIME type the
# sender gives must be empty, application/octet-stream, or one of the category's (an entry ending in / or . is a
# prefix). No SVG: it can carry scripts.
TYPES = {
    'documents': (('pdf', 'txt', 'csv', 'rtf', 'md', 'doc', 'docx', 'odt', 'xls', 'xlsx', 'ods', 'ppt', 'pptx', 'odp'),
                  ('application/pdf', 'text/plain', 'text/csv', 'text/markdown', 'application/rtf', 'text/rtf',
                   'application/msword', 'application/vnd.openxmlformats-officedocument.', 'application/vnd.ms-excel',
                   'application/vnd.ms-powerpoint', 'application/vnd.oasis.opendocument.text',
                   'application/vnd.oasis.opendocument.spreadsheet',
                   'application/vnd.oasis.opendocument.presentation')),
    'images': (('jpg', 'jpeg', 'png', 'gif', 'webp', 'heic', 'heif', 'bmp', 'tif', 'tiff'),
               ('image/jpeg', 'image/png', 'image/gif', 'image/webp', 'image/heic', 'image/heif', 'image/bmp',
                'image/tiff')),
    'audio': (('mp3', 'm4a', 'aac', 'wav', 'ogg', 'opus', 'flac'), ('audio/',)),
    'video': (('mp4', 'm4v', 'mov', 'webm', 'mkv', '3gp'), ('video/',)),
    'archives': (('zip', '7z', 'tar', 'gz'),
                 ('application/zip', 'application/x-7z-compressed', 'application/x-tar', 'application/gzip')),
}
GENERIC_MIMES = ('', 'application/octet-stream')
MIME_BY_EXT = {'pdf': 'application/pdf', 'txt': 'text/plain', 'csv': 'text/csv', 'jpg': 'image/jpeg',
               'jpeg': 'image/jpeg', 'png': 'image/png', 'gif': 'image/gif', 'webp': 'image/webp'}


class Refusal(Exception):
    """A refusal: the HTTP status, a code for the Desk (or the log), and a plain message."""

    def __init__(self, status, code, message='', unread=False):
        super().__init__(message or code)
        self.status, self.code, self.message = status, code, message or code
        self.unread = unread        # the request's body was not read (the handler may drain a small one)

    def body(self):
        return {'error': self.code, 'message': self.message}


# ---------- names and types ----------

def alias_for(user):
    """LS_ and the sign-in name up to "@" (the office network never sees the whole mail address); '' for nobody."""
    if not isinstance(user, str):
        return ''
    local = re.sub(r'[^\w.-]', '', user.split('@')[0], flags=re.ASCII)[:40]
    return 'LS_' + local if local else ''


def safe_file_name(name):
    """A sender's file name, never a path: its last part after / or \\, no control characters, no leading dots or
    spaces, at most 255 bytes; 'file' when nothing is left."""
    if not isinstance(name, str):
        return 'file'
    name = CONTROL.sub('', re.split(r'[/\\]', name)[-1]).strip().lstrip('.').strip()
    raw = name.encode('utf-8')
    if len(raw) > 255:
        name = raw[:255].decode('utf-8', 'ignore').strip()
    return name if name and name not in ('.', '..') else 'file'


def extension(name):
    base = name.rsplit('/', 1)[-1]
    return base.rsplit('.', 1)[1].lower() if '.' in base.strip('.') else ''


def _mime_in(mime, mimes):
    return any(mime.startswith(m) if m.endswith(('/', '.')) else mime == m for m in mimes)


def type_allowed(name, mime, allowed):
    """True when the file's type is one localsend.allowed_types allows (the TYPES table)."""
    if 'any' in allowed:
        return True
    ext = extension(name)
    mime = (mime or '').split(';')[0].strip().lower() if isinstance(mime, str) else ''
    for category in allowed:
        exts, mimes = TYPES.get(category, ((), ()))
        if ext and ext in exts and (mime in GENERIC_MIMES or _mime_in(mime, mimes)):
            return True
    return False


def mime_for(name):
    return MIME_BY_EXT.get(extension(name), 'application/octet-stream')


# ---------- certificates and fingerprints ----------

def fingerprint(der):
    """LocalSend's fingerprint in HTTPS mode: the SHA-256 of the certificate (DER), hex."""
    return hashlib.sha256(der).hexdigest()


def fingerprint_matches(der, expected):
    """The certificate a device showed has the fingerprint it announced. Both the DER's and the PEM text's hash are
    taken (case ignored): both are of this very certificate, so either still pins it."""
    if not der or not isinstance(expected, str) or not expected:
        return False
    pem = ssl.DER_cert_to_PEM_cert(der).encode('ascii')
    want = expected.strip().lower()
    return any(hmac.compare_digest(want, h) for h in (fingerprint(der), hashlib.sha256(pem).hexdigest()))


# ---------- the protocol's messages ----------

def our_info(alias, fp, port=PORT, announce=None):
    info = {'alias': alias, 'version': VERSION, 'deviceModel': DEVICE_MODEL, 'deviceType': DEVICE_TYPE,
            'fingerprint': fp, 'port': port, 'protocol': 'https', 'download': False}
    if announce is not None:
        info['announce'] = announce
    return info


def _text(value, limit):
    return CONTROL.sub('', value).strip()[:limit] if isinstance(value, str) else ''


def clean_info(data):
    """A device's info from its message, checked and cut to size; None when it is not the protocol's."""
    if not isinstance(data, dict):
        return None
    alias, fp = _text(data.get('alias'), 64), _text(data.get('fingerprint'), 128)
    if not alias or not fp:
        return None
    port = data.get('port', PORT)
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        port = PORT
    protocol = data.get('protocol') if data.get('protocol') in ('http', 'https') else 'https'
    dtype = data.get('deviceType') if data.get('deviceType') in DEVICE_TYPES else 'desktop'
    return {'alias': alias, 'fingerprint': fp, 'port': port, 'protocol': protocol, 'device_type': dtype,
            'device_model': _text(data.get('deviceModel'), 64), 'version': _text(data.get('version'), 8),
            'full_name': clean_full_name(data.get('fullName'))}


def clean_full_name(value):
    """A person's full name (our own thin clients' extra field, fullName): never a mail address."""
    name = _text(value, 80)
    return '' if '@' in name else name


def parse_prepare(body, max_bytes, allowed):
    """prepare-upload's body: (info, files). Raises Refusal: 400 not the protocol's; 403 too large or a type not
    allowed (any one file refuses the whole transfer, before the person is asked)."""
    if not isinstance(body, dict) or not isinstance(body.get('files'), dict):
        raise Refusal(400, 'bad-request', 'not a prepare-upload body')
    info = clean_info(body.get('info'))
    files = body['files']
    if info is None or not 1 <= len(files) <= FILES_MAX:
        raise Refusal(400, 'bad-request', 'no sender or no files')
    out, total = [], 0
    for key, f in files.items():
        if not isinstance(f, dict) or not isinstance(key, str) or not 1 <= len(key) <= 128 or f.get('id', key) != key:
            raise Refusal(400, 'bad-request', 'a file entry is not the protocol\'s')
        size, sha = f.get('size'), f.get('sha256')
        if isinstance(size, bool) or not isinstance(size, int) or size < 0:
            raise Refusal(400, 'bad-request', 'a file size is not a number')
        if sha is not None and not (isinstance(sha, str) and re.fullmatch(r'[0-9a-fA-F]{64}', sha)):
            sha = None
        name = safe_file_name(f.get('fileName'))
        mime = f.get('fileType') if isinstance(f.get('fileType'), str) else ''
        if size > max_bytes:
            raise Refusal(403, 'too-large', 'a file is over the size limit')
        if not type_allowed(name, mime, allowed):
            raise Refusal(403, 'type-not-allowed', 'a file type is not allowed')
        total += size
        out.append({'id': key, 'name': name, 'size': size, 'type': _text(mime, 100) or mime_for(name),
                    'sha256': sha.lower() if sha else None})
    if total > max_bytes:
        raise Refusal(403, 'too-large', 'the files together are over the size limit')
    return info, out


def in_tailnet(address):
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    return any(ip in net for net in TAILNET_NETS)


def tailnet_peers(status):
    """From `tailscale status --json`: every peer's addresses, and the online devices to ask: thin clients and Windows
    clients (P198), by the tag only an administrator's approval gives (the private network's server sets it; a device
    cannot give itself a tag). `thin_client` says which may be verified: a thin client, never a Windows client. The name a device reports for itself proves nothing."""
    addresses, thin = set(), []
    peers = (status or {}).get('Peer') or {}
    for peer in peers.values() if isinstance(peers, dict) else ():
        if not isinstance(peer, dict):
            continue
        ips = [ip for ip in peer.get('TailscaleIPs') or [] if isinstance(ip, str)]
        addresses.update(ips)
        host = peer.get('HostName') or ''
        v4 = [ip for ip in ips if ':' not in ip]
        tags = peer.get('Tags') or []
        if peer.get('Online') and isinstance(tags, list) and v4 and (THIN_CLIENT_TAG in tags or WINDOWS_CLIENT_TAG in tags):
            thin.append({'name': host, 'address': v4[0],
                         'thin_client': THIN_CLIENT_TAG in tags and WINDOWS_CLIENT_TAG not in tags})
    return addresses, thin


# ---------- the firewall ----------

def firewall_mode(settings, signed_in, running=True):
    """closed: nothing; udp: discovery only (receive off, send on); open: both; org-*: our thin clients only (the same
    rule: the private network is the only one either way since 24 December 2026)."""
    if not running or not signed_in or not (settings.get('receive') or settings.get('send')):
        return 'closed'
    org = settings.get('peers') == 'organization'
    return ('org-' if org else '') + ('open' if settings.get('receive') else 'udp')


def firewall_rules(mode, desk_ports=()):
    """The nftables table (nft -f -): TCP 53317 accepted on the private network while the mode allows it (open,
    org-open), UDP 53317 on the private network in every mode (the server's signed nudge, LS_broadcast, P374; and the
    protocol's own messages there), both dropped everywhere else: the office network's interfaces are never opened
    (owner, 24 December 2026). On a PC that runs desks (P281): each desk's own port (desk_ports) is accepted from the PC
    itself only and dropped everywhere else (a desk is on the private network by itself)."""
    protos = {'closed': (), 'udp': (), 'open': ('tcp',), 'org-udp': (), 'org-open': ('tcp',)}[mode]
    lines = [f'    iifname "{TAILNET_IFACE}" {p} dport {PORT} accept' for p in protos + ('udp',)]
    for port in sorted(set(desk_ports)):
        lines.append(f'    iifname "lo" tcp dport {port} accept')
        lines.append(f'    tcp dport {port} drop')
    return '\n'.join([
        f'table inet {TABLE}',
        f'delete table inet {TABLE}',
        f'table inet {TABLE} {{',
        '  chain input {',
        '    type filter hook input priority -10; policy accept;',
        *lines,
        f'    tcp dport {PORT} drop',
        f'    udp dport {PORT} drop',
        '  }',
        '}',
        '',
    ])


# ---------- desks (P281): their ports on the PC ----------
#
# Until 24 December 2026 the PC announced each desk on the office network (P326, DeskRelay) and opened the desk's port
# there. That ended with LocalSend on the office network (owner, 24 December 2026): a desk is on the private network by
# itself, so it is found there as every thin client is. Its port on the PC stays closed to everything but the PC.

DESKS_MAX = 4                   # tchost.DESKS_LIMIT


def is_desk(cmdline):
    """This thin client is a desk VM (tc_desk= on its kernel line)."""
    return any(w.startswith('tc_desk=') for w in (cmdline or '').split())


def desk_ports(mode_info):
    """{desk: port} from thinclient-host's mode.json on a PC that runs desks (localsend_ports, written there from
    host.localsend_port); {} otherwise. Anything that is not a desk number and a port other than 53317 is left out."""
    if not isinstance(mode_info, dict) or mode_info.get('mode') != 'host':
        return {}
    ports = mode_info.get('localsend_ports')
    out = {}
    for key, port in (ports.items() if isinstance(ports, dict) else ()):
        if not (isinstance(key, str) and key.isdigit() and 1 <= int(key) <= DESKS_MAX):
            continue
        if isinstance(port, bool) or not isinstance(port, int) or not 1024 < port <= 65535 or port == PORT:
            continue
        out[int(key)] = port
    return out


# ---------- talking to another device ----------

class Peer:
    """Where a device is: its address, port, protocol and announced fingerprint."""

    def __init__(self, address, port=PORT, protocol='https', fp=''):
        self.address, self.port, self.protocol, self.fp = address, port, protocol, fp


def client_context(cert=None, key=None):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE      # self-signed: the fingerprint is checked instead (call)
    if cert and key:
        ctx.load_cert_chain(cert, key)   # the other side may read our fingerprint from it
    return ctx


def call(peer, method, path, body=None, ctype='application/json', ctx=None, timeout=10, check_fp=True):
    """One request to another device: (status, bytes, the fingerprint its certificate has). With check_fp and an
    announced fingerprint, a different certificate is refused before anything is sent."""
    if peer.protocol == 'https':
        conn = http.client.HTTPSConnection(peer.address, peer.port, timeout=timeout, context=ctx or client_context())
    else:
        conn = http.client.HTTPConnection(peer.address, peer.port, timeout=timeout)
    try:
        conn.connect()
        seen = ''
        if peer.protocol == 'https':
            der = conn.sock.getpeercert(binary_form=True)
            seen = fingerprint(der) if der else ''
            if check_fp and peer.fp and not fingerprint_matches(der, peer.fp):
                raise Refusal(495, 'wrong-certificate', 'the device showed a different certificate')
        data = json.dumps(body).encode('utf-8') if isinstance(body, (dict, list)) else body
        headers = {'Content-Type': ctype} if data is not None else {}
        conn.request(method, path, body=data, headers=headers)
        resp = conn.getresponse()
        return resp.status, resp.read(BODY_MAX), seen
    finally:
        conn.close()


# ---------- the service's state ----------

class Core:
    """Everything LocalSend holds, in memory: the device list, the incoming offer and transfer, the received files
    waiting for the Desk, and the transfers going out. Thread-safe. The daemon sets alias (from the signed-in person),
    settings (/etc/thinclient/localsend.json) and tailnet (the private network's addresses)."""

    def __init__(self, fp, port=PORT, ctx=None, clock=time.monotonic, wall=time.time):
        self.fp, self.port, self.ctx, self.clock, self.wall = fp, port, ctx, clock, wall
        self.lock = threading.Condition()
        self.alias = ''
        self.settings = {}
        self.tailnet = set()        # every address in the private network's peer list
        self.thin_clients = set()   # the addresses of the private network's thin clients (<prefix>-*)
        self.full_name = ''         # the signed-in person's full name, from the Desk (POST /localsend/me)
        self.peers = {}             # (fingerprint, address) -> peer dict (with 'seen' as clock time)
        self.offer = None           # the incoming transfer waiting for Accept or Decline
        self.session = None         # the accepted incoming transfer
        self.held = {}              # id -> received file waiting for the Desk
        self.sends = {}             # id -> transfer going out
        self.save_failed = {}       # id -> a received file the Desk could not save (forgotten; only its name is kept)
        self.rate = {}              # address -> request times in the last minute
        self.refresh = threading.Event()
        self.record = None          # P311: called with each finished send or receive (the daemon queues it)
        self.refused_times = {}     # P311: address -> times refused offers were recorded in the last minute
        self.refused_skipped = {}   # address -> refused offers not recorded (over REFUSED_PER_MINUTE), not yet told
        self.refused_not_recorded = 0

    # ----- settings -----

    def max_bytes(self):
        return int(self.settings.get('max_mb', 10)) * 1024 * 1024

    def allowed_types(self):
        return self.settings.get('allowed_types') or ['documents', 'images']

    def active(self):
        return bool(self.alias) and bool(self.settings.get('receive') or self.settings.get('send'))

    def allowed_address(self, address):
        """localsend.peers: 'all' takes anyone; 'organization' only a private-network address this thin client's
        private network lists (a LocalSend name proves nothing: whoever runs the app chooses it)."""
        if self.settings.get('peers') == 'organization':
            return address in self.tailnet and in_tailnet(address)
        return True

    def info(self, announce=None):
        return our_info(self.alias, self.fp, self.port, announce)

    # ----- P311: the transfer record -----

    def _peer_facts(self, address, fp, alias):
        """The other device as the record shows it: verified (one of our thin clients, over the private network) with
        its full name, or only its LocalSend name and address."""
        row = self.peers.get((fp, address)) or {}
        verified = self.verified(address)
        return {'peer_alias': _text(alias or row.get('alias'), 80), 'peer_address': address or '',
                'peer_fingerprint': fp or '', 'peer_verified': verified,
                'peer_full_name': (row.get('full_name') or '') if verified else ''}

    def _report(self, direction, result, name, size, sha, peer, detail='', drive=None):
        """One finished send or receive, handed to the daemon (never a copy of the file). Called with the lock held."""
        if self.record is None:
            return
        event = {'id': secrets.token_hex(16), 'at': int(self.wall()), 'direction': direction, 'result': result,
                 'file_name': name, 'file_size': int(size), 'sha256': sha or '', 'detail': _text(detail, 200),
                 **peer, 'drive_path': '', 'drive_link': ''}
        if drive:
            event.update(drive_path=_text(drive.get('drive_path'), 400), drive_link=_text(drive.get('drive_link'), 500))
        try:
            self.record(event)
        except Exception:   # noqa: BLE001 - the record never stops a transfer
            pass

    def _report_offer(self, offer, result, detail):
        peer = self._peer_facts(offer['address'], offer['info']['fingerprint'], offer['info']['alias'])
        for f in offer['files']:
            self._report('received', result, f['name'], f['size'], f.get('sha256'), peer, detail)

    def _held_peer(self, held):
        return held.get('peer') or self._peer_facts('', '', held.get('from_alias'))

    def _report_refusal(self, exc, body, address):
        """An offer refused before the person is asked (P311): each file of it is recorded with the sender's name and
        address and the file's name and size (no fingerprint: no file arrived), at most REFUSED_PER_MINUTE a minute
        per sender address; the rest are counted, and the count goes into that address's next record."""
        if exc.code == 'off':
            reason = 'signed-out' if not self.alias else 'receive-off' if not self.settings.get('receive') \
                else 'outside'
        elif exc.code in REFUSED_RESULTS:
            reason = exc.code
        else:
            return                  # too many requests, not the protocol's body, or declined (recorded already)
        files = body.get('files') if isinstance(body, dict) else None
        if not isinstance(files, dict) or not files:
            return
        info = clean_info(body.get('info')) or {}
        now = self.clock()
        with self.lock:
            times = [t for t in self.refused_times.get(address, []) if now - t < 60]
            if len(times) >= REFUSED_PER_MINUTE:
                self.refused_times[address] = times
                self.refused_skipped[address] = self.refused_skipped.get(address, 0) + 1
                self.refused_not_recorded += 1
                return
            times.append(now)
            self.refused_times[address] = times
            if len(self.refused_times) > 1000:
                self.refused_times = {a: t for a, t in self.refused_times.items() if t and now - t[-1] < 60}
            skipped = self.refused_skipped.pop(address, 0)
            detail = {'type-not-allowed': 'file type not allowed', 'too-large': 'over the size limit',
                      'busy': 'another transfer under way', 'signed-out': 'nobody signed in',
                      'receive-off': 'receiving is switched off',
                      'outside': 'not a device of the organization'}[reason]
            if skipped:
                detail += f'; {skipped} more refused from this address were not recorded'
            peer = self._peer_facts(address, info.get('fingerprint', ''), info.get('alias', ''))
            for f in list(files.values())[:FILES_MAX]:
                f = f if isinstance(f, dict) else {}
                size = f.get('size')
                self._report('received', REFUSED_RESULTS[reason], safe_file_name(f.get('fileName')),
                             size if isinstance(size, int) and not isinstance(size, bool) and size >= 0 else 0,
                             '', peer, detail)

    def _drop_session(self, result, detail):
        """The accepted incoming transfer ends before every file arrived: the files still missing are recorded."""
        s, self.session = self.session, None
        if s is None:
            return
        for fid, f in s['files'].items():
            if fid not in s['done']:
                self._report('received', result, f['name'], f['size'], f.get('sha256'), s['peer'], detail)

    def counted(self, address):
        """False when this address sent too many requests in the last minute."""
        now = self.clock()
        with self.lock:
            times = [t for t in self.rate.get(address, []) if now - t < 60]
            if len(times) >= RATE_PER_MINUTE:
                self.rate[address] = times
                return False
            times.append(now)
            self.rate[address] = times
            if len(self.rate) > 1000:
                self.rate = {a: t for a, t in self.rate.items() if t and now - t[-1] < 60}
            return True

    # ----- the device list -----

    def note_peer(self, info, address, source=None):
        if not info or info['fingerprint'] == self.fp or not address:
            return
        source = source or ('private-network' if in_tailnet(address) else 'lan')
        with self.lock:
            self.peers[(info['fingerprint'], address)] = dict(info, address=address, source=source,
                                                               seen=self.clock())
            if len(self.peers) > 500:
                oldest = sorted(self.peers.values(), key=lambda p: p['seen'])[:len(self.peers) - 500]
                for p in oldest:
                    self.peers.pop((p['fingerprint'], p['address']), None)

    def verified(self, address):
        """One of our thin clients, reached over the private network: its address is a thin client's in the private
        network's peer list (owner, 20 December 2026: a green tick only for a colleague on one of our thin clients).
        Never a Windows client (P198): it is listed, unverified and without the full name it claims."""
        return in_tailnet(address) and address in self.thin_clients

    def private_caller(self, address):
        return in_tailnet(address) and address in self.tailnet

    def peer_list(self):
        now = self.clock()
        with self.lock:
            out = [p for p in self.peers.values() if self.allowed_address(p['address'])]
        out.sort(key=lambda p: -p['seen'])
        listed = []
        for p in out:
            verified = p['source'] == 'private-network' and self.verified(p['address'])
            listed.append({'to': p['fingerprint'] + '@' + p['address'], 'alias': p['alias'],
                           'fingerprint': p['fingerprint'], 'address': p['address'], 'port': p['port'],
                           'protocol': p['protocol'], 'device_type': p['device_type'],
                           'device_model': p['device_model'], 'source': p['source'], 'verified': verified,
                           'full_name': p.get('full_name', '') if verified else '', 'seen': int(now - p['seen'])})
        return listed

    def info_for(self, address):
        """Our info for a caller; a private-network caller also gets the signed-in person's full name (fullName)."""
        info = {k: v for k, v in self.info().items() if k not in ('port', 'protocol')}
        if self.full_name and self.verified(address):
            info['fullName'] = self.full_name
        return info

    # ----- the office network's side (the protocol) -----

    def register(self, body, address):
        """POST /register: note the device, answer with our info (without port and protocol, as the protocol says)."""
        if not self.active() or not self.allowed_address(address):
            raise Refusal(403, 'off')
        if not self.counted(address):
            raise Refusal(429, 'too-many')
        info = clean_info(body)
        if info is None:
            raise Refusal(400, 'bad-request')
        self.note_peer(info, address)
        return self.info_for(address)

    def prepare_upload(self, body, address):
        """POST /prepare-upload: checked, then the Desk asks the person; held open until Accept, Decline or 60 s. P311:
        an offer refused before the person is asked is recorded too."""
        try:
            return self._prepare_upload(body, address)
        except Refusal as exc:
            self._report_refusal(exc, body, address)
            raise

    def _prepare_upload(self, body, address):
        if not self.alias or not self.settings.get('receive') or not self.allowed_address(address):
            raise Refusal(403, 'off', 'not taking files')
        if not self.counted(address):
            raise Refusal(429, 'too-many')
        info, files = parse_prepare(body, self.max_bytes(), self.allowed_types())
        total = sum(f['size'] for f in files)
        with self.lock:
            if self.offer is not None or self.session is not None:
                raise Refusal(409, 'busy', 'another transfer is under way')
            if sum(h['size'] for h in self.held.values()) + total > 2 * self.max_bytes() or \
                    self.in_memory() + total > MEMORY_BUDGET:
                raise Refusal(409, 'busy', 'files are still waiting to be saved')
            offer = {'id': secrets.token_hex(8), 'info': info, 'address': address, 'files': files, 'total': total,
                     'created': self.clock(), 'decision': None, 'alias': self.alias}
            self.offer = offer
            self.lock.notify_all()
            end = offer['created'] + OFFER_SECONDS
            while offer['decision'] is None and self.offer is offer:
                left = end - self.clock()
                if left <= 0:
                    break
                self.lock.wait(min(left, 1.0))
            if self.offer is offer:
                self.offer = None
            if offer['decision'] != 'accept' or self.alias != offer['alias']:
                result, detail = {'decline': ('declined', 'declined by the person'),
                                  'cancel': ('cancelled', 'the sender cancelled'),
                                  'signout': ('cancelled', 'signed out before answering'),
                                  None: ('declined', f'no answer in {OFFER_SECONDS} seconds')}.get(
                    offer['decision'], ('cancelled', 'signed out before answering'))
                self._report_offer(offer, result, detail)
                raise Refusal(403, 'declined', 'the person did not accept')
            self.note_peer(info, address)
            tokens = {f['id']: secrets.token_urlsafe(16) for f in files}
            self.session = {'id': secrets.token_urlsafe(12), 'address': address, 'from': info['alias'],
                            'files': {f['id']: f for f in files}, 'tokens': tokens, 'done': set(),
                            'last': self.clock(), 'busy': set(),
                            'peer': self._peer_facts(address, info['fingerprint'], info['alias'])}
            return {'sessionId': self.session['id'], 'files': tokens}

    def upload(self, query, address, rfile, length):
        """POST /upload: the bytes of one accepted file, into memory."""
        sid, fid, token = (query.get(k, [''])[0] for k in ('sessionId', 'fileId', 'token'))
        if not sid or not fid or not token:
            raise Refusal(400, 'bad-request', 'missing parameters', unread=True)
        with self.lock:
            s = self.session
            if s is None or not hmac.compare_digest(s['id'], sid):
                raise Refusal(409 if s is not None else 403, 'wrong-session', unread=True)
            if s['address'] != address or fid not in s['tokens'] or \
                    not hmac.compare_digest(s['tokens'][fid], token) or fid in s['done'] or fid in s['busy']:
                raise Refusal(403, 'wrong-token', unread=True)
            f = s['files'][fid]
            s['busy'].add(fid)
        try:
            if length is not None and length != f['size']:
                raise Refusal(400 if length < f['size'] else 413, 'wrong-size', unread=True)
            data, left = bytearray(), f['size']
            while left > 0:
                chunk = rfile.read(min(CHUNK, left))
                if not chunk:
                    raise Refusal(400, 'short')
                data += chunk
                left -= len(chunk)
                with self.lock:
                    if self.session is not s:
                        raise Refusal(403, 'cancelled')
                    s['last'] = self.clock()
            if f['sha256'] and hashlib.sha256(data).hexdigest() != f['sha256']:
                raise Refusal(422, 'checksum')
            with self.lock:
                if self.session is not s:
                    raise Refusal(403, 'cancelled')
                hid = secrets.token_hex(8)
                self.held[hid] = {'id': hid, 'name': f['name'], 'size': f['size'], 'type': f['type'],
                                  'from_alias': s['from'], 'time': int(self.wall()), 'data': data,
                                  'kept': self.clock(), 'sha256': hashlib.sha256(data).hexdigest(),
                                  'peer': s['peer']}
                s['done'].add(fid)
                if len(s['done']) == len(s['files']):
                    self.session = None
        finally:
            with self.lock:
                s['busy'].discard(fid)

    def cancel(self, query, address):
        sid = query.get('sessionId', [''])[0]
        with self.lock:
            if self.session is not None and self.session['address'] == address and \
                    hmac.compare_digest(self.session['id'], sid):
                self._drop_session('cancelled', 'the sender cancelled')
            if self.offer is not None and self.offer['address'] == address and self.offer['decision'] is None:
                self.offer['decision'] = 'cancel'
                self.lock.notify_all()

    # ----- the Desk's side -----

    def status(self):
        now = self.clock()
        with self.lock:
            offer = self.offer
            incoming = [] if offer is None else [{
                'id': offer['id'],
                'from': {'alias': offer['info']['alias'], 'fingerprint': offer['info']['fingerprint'],
                         'address': offer['address'], 'device_type': offer['info']['device_type']},
                'files': [{'name': f['name'], 'size': f['size'], 'type': f['type']} for f in offer['files']],
                'total': offer['total'], 'expires_in': max(0, int(offer['created'] + OFFER_SECONDS - now)),
                **self._offer_mark(offer)}]
            received = [{k: h[k] for k in ('id', 'name', 'size', 'type', 'from_alias', 'time')}
                        for h in sorted(self.held.values(), key=lambda h: h['time'])]
            sending = [self._transfer(t) for t in self.sends.values()]
            failed = [{k: f[k] for k in ('id', 'name', 'reason', 'time')}
                      for f in sorted(self.save_failed.values(), key=lambda f: f['time'])]
        s = self.settings
        return {'available': True, 'signed_in': bool(self.alias), 'alias': self.alias, 'fingerprint': self.fp,
                'receive': bool(s.get('receive')), 'send': bool(s.get('send')), 'max_mb': s.get('max_mb', 10),
                'allowed_types': list(self.allowed_types()), 'peers': s.get('peers', 'all'),
                'full_name': self.full_name,
                'incoming': incoming, 'received': received, 'sending': sending, 'save_failed': failed,
                'refused_not_recorded': self.refused_not_recorded}

    def _offer_mark(self, offer):
        """The incoming prompt's mark, as the send list's (owner, 20 December 2026): verified (one of our thin clients,
        over the private network: the same verified() check as the peer list) with the person's full name, from the
        offer or the device's row; otherwise unverified and no name. Called with the lock held."""
        address, info = offer['address'], offer['info']
        if not self.verified(address):
            return {'verified': False, 'full_name': ''}
        row = self.peers.get((info['fingerprint'], address)) or {}
        return {'verified': True, 'full_name': info.get('full_name') or row.get('full_name') or ''}

    def decide(self, offer_id, accept):
        with self.lock:
            if self.offer is None or self.offer['id'] != offer_id or self.offer['decision'] is not None:
                raise Refusal(404, 'unknown', 'this offer is no longer waiting')
            self.offer['decision'] = 'accept' if accept else 'decline'
            self.lock.notify_all()
        return {'id': offer_id, 'state': 'accepted' if accept else 'declined'}

    def held_file(self, hid):
        with self.lock:
            if hid not in self.held:
                raise Refusal(404, 'unknown', 'this file is no longer here')
            return self.held[hid]['data']

    def saved(self, hid, note=None):
        """The Desk is done with a received file: Drive stored it (P311: `note` says where, for the record:
        {"result": "accepted", "drive_path", "drive_link"}), or Drive found a virus ({"result": "virus"})."""
        note = note if isinstance(note, dict) else {}
        with self.lock:
            held = self.held.pop(hid, None)
            if held is None:
                raise Refusal(404, 'unknown', 'this file is no longer here')
            if note.get('result') == 'virus':
                self._report('received', 'virus', held['name'], held['size'], held.get('sha256'), self._held_peer(held),
                             'Drive found a virus and deleted it')
            else:
                link = note.get('drive_link') if isinstance(note.get('drive_link'), str) else ''
                self._report('received', 'accepted', held['name'], held['size'], held.get('sha256'), self._held_peer(held),
                             drive={'drive_path': note.get('drive_path') if isinstance(note.get('drive_path'), str)
                                    else '', 'drive_link': link if link.startswith('https://') else ''})
        return {'id': hid, 'saved': True}

    def failed(self, hid, reason):
        """The Desk could not save a received file in Drive: its bytes are forgotten at once (nothing stays held), and
        the status lists it under save_failed for 10 minutes, so the Desk can say nothing was saved."""
        with self.lock:
            held = self.held.pop(hid, None)
            if held is None:
                raise Refusal(404, 'unknown', 'this file is no longer here')
            self.save_failed[hid] = {'id': hid, 'name': held['name'], 'reason': _text(reason, 200),
                                     'time': int(self.wall()), 'kept': self.clock()}
            self._report('received', 'failed', held['name'], held['size'], held.get('sha256'), self._held_peer(held),
                         'not saved in Drive: ' + _text(reason, 150))
        return {'id': hid, 'failed': True}

    def set_full_name(self, value):
        """The Desk gives the signed-in person's full name, shown to our other thin clients only (never on the office
        network, never a mail address)."""
        if not self.alias:
            raise Refusal(409, 'not-signed-in', 'nobody is signed in')
        if not isinstance(value, str) or '@' in value or not clean_full_name(value):
            raise Refusal(400, 'bad-request', 'a full name, not a mail address')
        with self.lock:
            self.full_name = clean_full_name(value)
        return {'full_name': self.full_name}

    def end(self):
        """Sign-out or nobody signed in: everything held goes, what is going out stops."""
        with self.lock:
            if self.offer is not None and self.offer['decision'] is None:
                self.offer['decision'] = 'signout'
            self.offer = None
            self._drop_session('cancelled', 'signed out')
            for held in self.held.values():
                self._report('received', 'failed', held['name'], held['size'], held.get('sha256'), self._held_peer(held),
                             'signed out before it was saved in Drive')
            self.held.clear()
            self.save_failed.clear()
            self.full_name = ''
            for t in self.sends.values():
                if t['state'] in ('waiting', 'accepted'):
                    t['cancel'] = True
                    self._set(t, 'cancelled', 'signed out')
            self.sends.clear()
            self.lock.notify_all()
        return {'ended': True}

    def tick(self):
        now = self.clock()
        with self.lock:
            if self.session is not None and now - self.session['last'] > SESSION_IDLE_SECONDS:
                self._drop_session('failed', 'the sender stopped sending')
            for hid in [h for h, v in self.held.items() if now - v['kept'] > HELD_SECONDS]:
                held = self.held.pop(hid)
                self._report('received', 'failed', held['name'], held['size'], held.get('sha256'), self._held_peer(held),
                             f'not saved in Drive within {HELD_SECONDS // 60} minutes')
            for hid in [h for h, v in self.save_failed.items() if now - v['kept'] > HELD_SECONDS]:
                del self.save_failed[hid]
            for key in [k for k, p in self.peers.items() if now - p['seen'] > PEER_SECONDS]:
                del self.peers[key]
            for tid in [t for t, v in self.sends.items() if v['state'] not in ('waiting', 'accepted')
                        and now - v['changed'] > HELD_SECONDS]:
                del self.sends[tid]
            self.lock.notify_all()

    # ----- sending -----

    @staticmethod
    def _transfer(t):
        return {'id': t['id'], 'to': {'alias': t['to_alias'], 'address': t['peer'].address}, 'name': t['name'],
                'size': t['size'], 'state': t['state'], 'sent': t['sent'], 'message': t['message']}

    def transfer(self, tid):
        with self.lock:
            if tid not in self.sends:
                raise Refusal(404, 'unknown', 'no such transfer')
            return self._transfer(self.sends[tid])

    def resolve(self, to):
        """The device for `to`: a row's `to` from the list (fingerprint@address), a fingerprint (the newest row with it),
        or an IPv4 address with an optional port."""
        fp, _, address = (to or '').partition('@')
        with self.lock:
            if address:
                p = self.peers.get((fp, address))
            else:
                rows = sorted((v for (f, _a), v in self.peers.items() if f == to), key=lambda v: -v['seen'])
                p = rows[0] if rows else None
        if address and p is None:
            raise Refusal(404, 'unknown-peer', 'no such device')
        if p is not None and self.allowed_address(p['address']):
            return Peer(p['address'], p['port'], p['protocol'], p['fingerprint']), p['alias']
        host, _, port = (to or '').partition(':')
        try:
            ipaddress.IPv4Address(host)
            port = int(port) if port else PORT
            if not 1 <= port <= 65535:
                raise ValueError
        except ValueError:
            raise Refusal(404, 'unknown-peer', 'no such device') from None
        if not self.allowed_address(host):
            raise Refusal(404, 'unknown-peer', 'this device is not in the organization')
        return Peer(host, port, 'https', ''), host

    def start_send(self, to, name, data, run=True):
        if not self.alias:
            raise Refusal(409, 'not-signed-in', 'nobody is signed in')
        if not self.settings.get('send'):
            raise Refusal(409, 'off', 'sending is switched off')
        if not isinstance(name, str) or safe_file_name(name) != name.strip() or not name.strip():
            raise Refusal(400, 'bad-name', 'not a file name')
        if len(data) > self.max_bytes():
            raise Refusal(413, 'too-large', f'files over {self.settings.get("max_mb", 10)} MB cannot be sent')
        if not type_allowed(name, '', self.allowed_types()):
            raise Refusal(415, 'type-not-allowed', 'this type of file cannot be sent')
        peer, alias = self.resolve(to)
        with self.lock:
            if sum(1 for t in self.sends.values() if t['state'] in ('waiting', 'accepted')) >= SENDS_MAX or \
                    self.in_memory() + len(data) > MEMORY_BUDGET:
                raise Refusal(409, 'busy', 'wait until the files being sent are done')
            t = {'id': secrets.token_hex(8), 'peer': peer, 'to_alias': alias, 'name': name.strip(),
                 'size': len(data), 'state': 'waiting', 'sent': 0, 'message': '', 'changed': self.clock(),
                 'cancel': False, 'sha256': hashlib.sha256(data).hexdigest()}
            self.sends[t['id']] = t
        if run:
            try:
                threading.Thread(target=self.send, args=(t, data), daemon=True).start()
            except RuntimeError:        # no thread to be had: the transfer fails, nothing else does
                with self.lock:
                    self.sends.pop(t['id'], None)
                raise Refusal(409, 'busy', 'wait until the files being sent are done') from None
        return {'id': t['id'], 'state': 'waiting'}

    def in_memory(self):
        """File bytes in memory now or promised (call with the lock held): held files, the offer or transfer coming
        in, and the transfers going out."""
        total = sum(len(h['data']) for h in self.held.values())
        if self.offer is not None:
            total += self.offer['total']
        if self.session is not None:
            total += sum(f['size'] for fid, f in self.session['files'].items() if fid not in self.session['done'])
        total += sum(t['size'] for t in self.sends.values() if t['state'] in ('waiting', 'accepted'))
        return total

    def room(self, size):
        """The Desk may hand over a file of this size now (checked before its bytes are read)."""
        with self.lock:
            if self.in_memory() + size > MEMORY_BUDGET:
                raise Refusal(409, 'busy', 'wait until the files being sent are done')

    def cancel_send(self, tid):
        with self.lock:
            t = self.sends.get(tid)
            if t is None:
                raise Refusal(404, 'unknown', 'no such transfer')
            if t['state'] in ('waiting', 'accepted'):
                t['cancel'] = True
                self._set(t, 'cancelled', '')
        return {'id': tid, 'state': t['state']}

    def _set(self, t, state, message):
        t['state'], t['message'], t['changed'] = state, message, self.clock()
        if state in ('done', 'declined', 'failed', 'cancelled') and not t.get('reported'):
            t['reported'] = True      # P311: once per transfer, at its end
            peer = self._peer_facts(t['peer'].address, t['peer'].fp, t['to_alias'])
            self._report('sent', 'sent' if state == 'done' else state, t['name'], t['size'], t.get('sha256'), peer,
                         message)

    def _probe(self, peer):
        """An address typed in: ask the device itself (register over HTTPS, then HTTP) for its name and fingerprint."""
        for protocol in ('https', 'http'):
            try:
                status, raw, seen = call(Peer(peer.address, peer.port, protocol), 'POST', BASE + 'register',
                                         self.info(), ctx=self.ctx, timeout=5)
            except (OSError, Refusal, http.client.HTTPException):
                continue
            if status == 200:
                try:
                    info = clean_info(json.loads(raw.decode('utf-8')))
                except (UnicodeDecodeError, ValueError):
                    info = None
                if info:
                    info.update(port=peer.port, protocol=protocol, fingerprint=seen or info['fingerprint'])
                    self.note_peer(info, peer.address)
                    return Peer(peer.address, peer.port, protocol, seen), info['alias']
        return None, ''

    def send(self, t, data):
        """Ask the other device (prepare-upload), then send the bytes (upload)."""
        peer = t['peer']
        try:
            if not peer.fp:
                found, alias = self._probe(peer)
                if found is None:
                    raise Refusal(0, 'failed', 'the device did not answer')
                peer, t['peer'] = found, found
                with self.lock:
                    t['to_alias'] = alias or t['to_alias']
            fid = secrets.token_hex(8)
            info = self.info()
            if self.full_name and self.verified(peer.address):
                info['fullName'] = self.full_name     # our own thin clients only, as in info_for()
            body = {'info': info, 'files': {fid: {
                'id': fid, 'fileName': t['name'], 'size': len(data), 'fileType': mime_for(t['name']),
                'sha256': hashlib.sha256(data).hexdigest(), 'preview': None}}}
            status, raw, _ = call(peer, 'POST', BASE + 'prepare-upload', body, ctx=self.ctx,
                                  timeout=SEND_ANSWER_SECONDS)
            if t['cancel']:
                return
            if status == 204:
                with self.lock:
                    self._set(t, 'done', '')
                return
            if status != 200:
                state, message = {403: ('declined', 'the other person declined'),
                                  409: ('failed', 'the other device is busy'),
                                  401: ('failed', 'the other device asks for a PIN'),
                                  429: ('failed', 'the other device is busy')}.get(
                    status, ('failed', f'the other device answered {status}'))
                with self.lock:
                    self._set(t, state, message)
                return
            answer = json.loads(raw.decode('utf-8'))
            token, sid = (answer.get('files') or {}).get(fid), answer.get('sessionId')
            if not isinstance(token, str) or not isinstance(sid, str):
                with self.lock:
                    self._set(t, 'declined', 'the other person declined')
                return
            with self.lock:
                self._set(t, 'accepted', '')
            path = BASE + 'upload?sessionId=' + quote(sid, safe='') + '&fileId=' + quote(fid, safe='') + \
                '&token=' + quote(token, safe='')
            status, _, _ = call(peer, 'POST', path, data, ctype='application/octet-stream', ctx=self.ctx,
                                timeout=60)
            with self.lock:
                if t['cancel']:
                    return
                if status in (200, 204):
                    t['sent'] = len(data)
                    self._set(t, 'done', '')
                else:
                    self._set(t, 'failed', f'the other device answered {status}')
        except Refusal as exc:
            with self.lock:
                self._set(t, 'failed', exc.message)
        except (OSError, ValueError, http.client.HTTPException):
            with self.lock:
                if not t['cancel']:
                    self._set(t, 'failed', 'the connection failed' if t['state'] != 'waiting' else 'no answer')

    # ----- discovery -----

    def on_datagram(self, raw, address, register, reply):
        """A multicast message: note the device; answer an announcement with register (HTTP), else reply (UDP)."""
        if not self.active() or not self.allowed_address(address):
            return
        try:
            data = json.loads(raw.decode('utf-8'))
        except (UnicodeDecodeError, ValueError):
            return
        info = clean_info(data)
        if info is None or info['fingerprint'] == self.fp:
            return
        self.note_peer(info, address, 'lan')     # a multicast source address is never the private network's
        if data.get('announce') is True and self.counted(address):
            try:
                register(Peer(address, info['port'], info['protocol'], info['fingerprint']))
            except (OSError, Refusal, http.client.HTTPException):
                reply(json.dumps(self.info(announce=False)).encode('utf-8'))

    def register_with(self, peer, source=None):
        """POST /register to a device (an answer to its announcement, or a private-network thin client)."""
        status, raw, seen = call(peer, 'POST', BASE + 'register', self.info(), ctx=self.ctx, timeout=5,
                                 check_fp=bool(peer.fp))
        if status != 200:
            raise Refusal(status, 'register', 'register refused')
        try:
            info = clean_info(json.loads(raw.decode('utf-8')))
        except (UnicodeDecodeError, ValueError):
            info = None
        if info:
            info.update(port=peer.port, protocol=peer.protocol, fingerprint=seen or info['fingerprint'])
            self.note_peer(info, peer.address, source)


# ---------- servers with a cap on connections and threads ----------

class CappedServer(ThreadingHTTPServer):
    """A threaded HTTP server that holds at most `connections_max` connections, each with a timeout: one more is
    closed at once, and a thread that cannot be started closes its connection instead of stopping the server."""
    daemon_threads = True
    request_queue_size = 32
    connections_max = API_CONNECTIONS_MAX

    def __init__(self, *args, **kwargs):
        self.slots = threading.BoundedSemaphore(self.connections_max)
        super().__init__(*args, **kwargs)

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            threading.Thread(target=self._serve_one, args=(request, client_address), daemon=True).start()
        except RuntimeError:
            self.slots.release()
            self.shutdown_request(request)

    def _serve_one(self, request, client_address):
        try:
            request.settimeout(CONNECTION_SECONDS)
            self.process_request_thread(request, client_address)
        finally:
            self.slots.release()


class Pool:
    """A few worker threads and a bounded queue (multicast messages): a flood is dropped, never a thread each."""

    def __init__(self, workers=DATAGRAM_WORKERS, size=DATAGRAM_QUEUE):
        self.jobs = queue.Queue(size)
        self.workers, self.threads = workers, []

    def submit(self, fn, *args):
        try:
            self.jobs.put_nowait((fn, args))
            return True
        except queue.Full:
            return False

    def ensure(self):
        """Start the workers that are missing (at start, and again from the main loop if one has died)."""
        self.threads = [t for t in self.threads if t.is_alive()]
        while len(self.threads) < self.workers:
            thread = threading.Thread(target=self._work, daemon=True)
            try:
                thread.start()
            except RuntimeError:
                return
            self.threads.append(thread)

    def _work(self):
        while True:
            fn, args = self.jobs.get()
            try:
                fn(*args)
            except Exception:   # noqa: BLE001 - one bad message never stops the worker
                pass


# ---------- the office network's HTTP handler ----------

# ---------- LS_broadcast: the server's signed nudge (P374) ----------
#
# Owner, 23 December 2026: "instead of adding one more listening, can we send some sort of custom trigger using local
# send which initiates pulling latest websites list / like we create some kind of broadcast handle LS_broadcast". After
# the server has signed and published new settings or a new update, it sends every online thin client one UDP datagram
# on the private network, to this port: {"ls_broadcast": 1, "nudge": <base64 payload>, "sig": <base64 detached
# signature>}. The payload is {"type": "ls_broadcast", "what": ["settings"] and/or ["update"], "at": <unix seconds>,
# "id": <32 hex>}, signed with the key that signs the settings file. A thin client acts only on a good signature
# (gpgv, the settings keyring), a time within NUDGE_AGE_SECONDS of its own clock, an id it has not seen, and at most once
# per kind every NUDGE_GAP_SECONDS. Acting is only fetching what is published (the settings file, the update list),
# which is itself signed: a nudge can make a thin client look sooner, never take anything else.

NUDGE_KINDS = ('settings', 'update')
NUDGE_MAX_BYTES = 4096          # a datagram larger than this is not a nudge
NUDGE_AGE_SECONDS = 600         # a nudge this much older or newer than the thin client's clock is ignored
NUDGE_GAP_SECONDS = 20          # at most one fetch per kind this often, however many nudges arrive
NUDGE_SEEN = 64                 # ids remembered (a nudge sent again is ignored)
NUDGE_FILES = {'settings': 'settings-nudge', 'update': 'update-nudge'}   # in /run/thinclient: what the nudge touches
NUDGE_ID = re.compile(r'^[0-9a-f]{32}$')


def make_nudge(what, at, nudge_id):
    """The payload the server signs (canonical JSON). what: a list of NUDGE_KINDS."""
    what = [w for w in NUDGE_KINDS if w in set(what)]
    if not what or not isinstance(at, int) or not NUDGE_ID.match(nudge_id or ''):
        raise ValueError('a nudge needs what, at and an id')
    return json.dumps({'type': 'ls_broadcast', 'what': what, 'at': at, 'id': nudge_id},
                      sort_keys=True, separators=(',', ':')).encode('ascii')


def nudge_datagram(payload, signature):
    """The datagram the server sends: the payload and its detached signature, both base64."""
    return json.dumps({'ls_broadcast': 1, 'nudge': base64.b64encode(payload).decode('ascii'),
                       'sig': base64.b64encode(signature).decode('ascii')}, separators=(',', ':')).encode('ascii')


def nudge_parts(raw):
    """(payload, signature) of an LS_broadcast datagram, or None when the datagram is not one (then it is an ordinary
    LocalSend message)."""
    if not isinstance(raw, bytes) or len(raw) > NUDGE_MAX_BYTES or not raw.startswith(b'{"ls_broadcast"'):
        return None
    try:
        data = json.loads(raw.decode('ascii'))
        if not isinstance(data, dict) or data.get('ls_broadcast') != 1:
            return None
        payload = base64.b64decode(data['nudge'], validate=True)
        signature = base64.b64decode(data['sig'], validate=True)
    except (UnicodeDecodeError, ValueError, KeyError, TypeError):
        return None
    return (payload, signature) if payload and signature else None


def nudge_message(payload):
    """The checked payload {'what', 'at', 'id'}, or None."""
    try:
        data = json.loads(payload.decode('ascii'))
    except (UnicodeDecodeError, ValueError):
        return None
    if not isinstance(data, dict) or data.get('type') != 'ls_broadcast':
        return None
    what, at, nid = data.get('what'), data.get('at'), data.get('id')
    if not isinstance(what, list) or not what or any(w not in NUDGE_KINDS for w in what):
        return None
    if isinstance(at, bool) or not isinstance(at, int) or not isinstance(nid, str) or not NUDGE_ID.match(nid):
        return None
    return {'what': sorted(set(what)), 'at': at, 'id': nid}


class NudgeGate:
    """Which kinds a checked nudge (signature already good) makes this thin client fetch now."""

    def __init__(self, wall=time.time, clock=time.monotonic):
        self.wall, self.clock = wall, clock
        self.lock = threading.Lock()
        self.seen = []
        self.last = {}

    def accept(self, message):
        if message is None or abs(self.wall() - message['at']) > NUDGE_AGE_SECONDS:
            return []
        now = self.clock()
        with self.lock:
            if message['id'] in self.seen:
                return []
            self.seen = (self.seen + [message['id']])[-NUDGE_SEEN:]
            out = []
            for kind in message['what']:
                if kind in self.last and now - self.last[kind] < NUDGE_GAP_SECONDS:
                    continue
                self.last[kind] = now
                out.append(kind)
            return out


def touch_nudge(run, kind, wall=time.time):
    """Tell the fetcher of `kind`: /run/thinclient/settings-nudge (thinclient-settings run looks at it every few
    seconds) or update-nudge (thinclient-update-nudge.path starts the update's download)."""
    path = os.path.join(run, NUDGE_FILES[kind])
    with open(path + '.new', 'w', encoding='ascii') as handle:
        handle.write(f'{int(wall())}\n')
    os.chmod(path + '.new', 0o644)
    os.replace(path + '.new', path)
    return path


def lan_handler(core):
    gate = threading.BoundedSemaphore(LAN_REQUESTS_MAX)

    class Handler(BaseHTTPRequestHandler):
        server_version = 'LocalSend'
        protocol_version = 'HTTP/1.1'
        timeout = 30

        def log_message(self, *args):   # nothing in the log: names and files are the person's business
            pass

        def _send(self, status, data=None):
            body = json.dumps(data).encode('utf-8') if data is not None else b''
            self.send_response(status)
            if body:
                self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            if body:
                self.wfile.write(body)

        def _json(self):
            try:
                length = int(self.headers.get('Content-Length') or 0)
            except ValueError:
                raise Refusal(400, 'bad-request') from None
            if not 0 <= length <= BODY_MAX:
                raise Refusal(400, 'bad-request')
            try:
                return json.loads(self.rfile.read(length).decode('utf-8')) if length else {}
            except (UnicodeDecodeError, ValueError):
                raise Refusal(400, 'bad-request') from None

        def _drain(self, exc):
            """A small body not read yet is read and dropped, so the sender gets the answer, not a reset connection."""
            if not exc.unread:
                return
            try:
                length = int(self.headers.get('Content-Length') or 0)
                if 0 < length <= 1024 * 1024:
                    self.rfile.read(length)
            except (OSError, ValueError):
                pass

        def _run(self, method):
            if not gate.acquire(blocking=False):
                self.close_connection = True
                return self._send(429)
            try:
                split = urlsplit(self.path)
                address = self.client_address[0]
                if address.startswith('::ffff:'):
                    address = address[7:]
                path = split.path
                if method == 'GET' and path == BASE + 'info':
                    if not core.active() or not core.allowed_address(address):
                        raise Refusal(403, 'off')
                    return self._send(200, core.info_for(address))
                if method != 'POST':
                    raise Refusal(404, 'unknown')
                query = parse_qs(split.query)
                if path == BASE + 'register':
                    return self._send(200, core.register(self._json(), address))
                if path == BASE + 'prepare-upload':
                    if query.get('pin'):
                        pass       # no PIN is asked: the Desk's Accept stands in for it
                    return self._send(200, core.prepare_upload(self._json(), address))
                if path == BASE + 'upload':
                    try:
                        length = int(self.headers['Content-Length']) if self.headers.get('Content-Length') else None
                    except ValueError:
                        raise Refusal(400, 'bad-request') from None
                    if length is None:
                        self.close_connection = True
                    core.upload(query, address, self.rfile, length)
                    return self._send(200)
                if path == BASE + 'cancel':
                    core.cancel(query, address)
                    return self._send(200)
                raise Refusal(404, 'unknown')
            except Refusal as exc:
                self.close_connection = True
                self._drain(exc)
                return self._send(exc.status)
            except (OSError, ValueError):
                self.close_connection = True
                return None
            finally:
                gate.release()

        def do_GET(self):
            self._run('GET')

        def do_POST(self):
            self._run('POST')

    return Handler


# ---------- the Desk page's HTTP handler (127.0.0.1:8770) ----------

def api_handler(core, desk_origin, kiosk_uid, peer_uid, read_token):
    """The Desk's calls (the guide's "The local API for the Desk page"). Answered only for the Host 127.0.0.1:<port>,
    the Desk's own Origin, a socket of the kiosk user and the start's token, as the Web app's helper."""

    class Handler(BaseHTTPRequestHandler):
        server_version = 'thinclient-localsend'
        protocol_version = 'HTTP/1.1'
        timeout = 60

        def log_message(self, *args):
            pass

        def _send(self, status, body=b'', ctype='application/json'):
            self.send_response(status)
            self.send_header('Content-Type', ctype)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            origin = self.headers.get('Origin')
            if origin and origin == desk_origin():
                self.send_header('Access-Control-Allow-Origin', origin)
                self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
                self.send_header('Access-Control-Allow-Headers', TOKEN_HEADER + ', Content-Type')
                self.send_header('Access-Control-Allow-Private-Network', 'true')
                self.send_header('Access-Control-Max-Age', '600')
                self.send_header('Vary', 'Origin')
            self.end_headers()
            if body:
                self.wfile.write(body)

        def _json(self, status, data):
            self._send(status, json.dumps(data).encode('utf-8'))

        def _check(self, preflight=False):
            port = self.server.server_address[1]
            if self.headers.get('Host') != f'127.0.0.1:{port}':
                raise Refusal(403, 'not-allowed', 'wrong host')
            want = desk_origin()
            if not want or self.headers.get('Origin') != want:
                raise Refusal(403, 'not-allowed', 'only the Desk may ask')
            if kiosk_uid() is None or peer_uid(self.client_address, port) != kiosk_uid():
                raise Refusal(403, 'not-allowed', 'only the kiosk browser may ask')
            if preflight:
                return
            token, given = read_token(), self.headers.get(TOKEN_HEADER) or ''
            if not token or not hmac.compare_digest(given.encode('utf-8', 'replace'), token.encode('ascii')):
                raise Refusal(403, 'not-allowed', 'the token is missing or old; reload the Desk')

        def _length(self):
            try:
                length = int(self.headers.get('Content-Length') or 0)
            except ValueError:
                raise Refusal(400, 'bad-request', 'Content-Length is not a number') from None
            if length < 0:
                raise Refusal(400, 'bad-request', 'Content-Length is not a number')
            return length

        def _body(self):
            length = self._length()
            if length > 4096:
                raise Refusal(400, 'bad-request', 'the request is too large')
            raw = self.rfile.read(length) if length else b''
            if not raw.strip():
                return {}
            try:
                data = json.loads(raw.decode('utf-8'))
            except (UnicodeDecodeError, ValueError):
                raise Refusal(400, 'bad-request', 'the request is not JSON') from None
            if not isinstance(data, dict):
                raise Refusal(400, 'bad-request', 'the request is not an object')
            return data

        def _drop_body(self):
            length = self._length()
            if length > 4096:
                raise Refusal(400, 'bad-request', 'the request is too large')
            if length:
                self.rfile.read(length)

        def do_OPTIONS(self):
            try:
                self._check(preflight=True)
            except Refusal as exc:
                self.close_connection = True
                return self._json(exc.status, exc.body())
            return self._send(204)

        def do_GET(self):
            try:
                self._check()
                parts = urlsplit(self.path).path.split('/')
                if parts == ['', 'localsend', 'status']:
                    return self._json(200, core.status())
                if parts == ['', 'localsend', 'peers']:
                    return self._json(200, {'peers': core.peer_list()})
                if len(parts) == 4 and parts[:3] == ['', 'localsend', 'received'] and parts[3]:
                    return self._send(200, core.held_file(parts[3]), 'application/octet-stream')
                if len(parts) == 4 and parts[:3] == ['', 'localsend', 'send'] and parts[3]:
                    return self._json(200, core.transfer(parts[3]))
                raise Refusal(404, 'unknown', 'unknown request')
            except Refusal as exc:
                self.close_connection = True
                return self._json(exc.status, exc.body())

        def do_POST(self):
            try:
                self._check()
                split = urlsplit(self.path)
                parts = split.path.split('/')
                if parts == ['', 'localsend', 'send']:
                    query = parse_qs(split.query)
                    length = self._length()
                    if length > core.max_bytes():
                        raise Refusal(413, 'too-large',
                                      f'files over {core.settings.get("max_mb", 10)} MB cannot be sent')
                    to, name = query.get('to', [''])[0], query.get('name', [''])[0]
                    core.room(length)
                    data, left = bytearray(), length
                    while left > 0:
                        chunk = self.rfile.read(min(CHUNK, left))
                        if not chunk:
                            raise Refusal(400, 'bad-request', 'the file did not arrive whole')
                        data += chunk
                        left -= len(chunk)
                    return self._json(200, core.start_send(to, name, data))
                if len(parts) == 5 and parts[:3] == ['', 'localsend', 'received'] and parts[4] == 'failed':
                    return self._json(200, core.failed(parts[3], self._body().get('reason', '')))
                if parts == ['', 'localsend', 'me']:
                    return self._json(200, core.set_full_name(self._body().get('full_name')))
                if len(parts) == 5 and parts[:3] == ['', 'localsend', 'received'] and parts[4] == 'saved':
                    return self._json(200, core.saved(parts[3], self._body()))
                self._drop_body()
                if len(parts) == 5 and parts[:3] == ['', 'localsend', 'incoming'] and parts[4] in ('accept',
                                                                                                    'decline'):
                    return self._json(200, core.decide(parts[3], parts[4] == 'accept'))
                if len(parts) == 5 and parts[:3] == ['', 'localsend', 'send'] and parts[4] == 'cancel':
                    return self._json(200, core.cancel_send(parts[3]))
                if parts == ['', 'localsend', 'peers', 'refresh']:
                    core.refresh.set()
                    return self._json(200, {'started': True})
                if parts == ['', 'localsend', 'end']:
                    return self._json(200, core.end())
                raise Refusal(404, 'unknown', 'unknown request')
            except Refusal as exc:
                self.close_connection = True
                return self._json(exc.status, exc.body())

    return Handler


# ---------- P311: the reports to the ERP, kept until it has them ----------

def reports_dir(data, run):
    """Where the reports wait: the data partition (TC_DATA) when it is mounted, so a restart or a power cut loses
    nothing; else memory."""
    return os.path.join(data, 'localsend') if os.path.ismount(data) else os.path.join(run, 'localsend-reports')


class Journal:
    """The reports waiting for the ERP, in order, kept in a file (reports.json, 0600). Each carries its own id, so
    sending one twice changes nothing on the ERP. At most REPORTS_MAX (the oldest go first); a report not sent within
    REPORT_DAYS is dropped. A report made before the Desk's ticket came through waits for the same person's ticket."""

    def __init__(self, folder, wall=time.time):
        self.folder, self.wall = folder, wall
        self.path = os.path.join(folder, 'reports.json')
        self.lock = threading.Lock()
        self.dropped = 0
        self.ended = {}             # report id -> its first `tc_session_ended` (in memory: a restart starts it again)
        self.last_ended = False     # the last round met `tc_session_ended`: the next waits for the next beat
        try:
            with open(self.path, encoding='utf-8') as handle:
                items = json.load(handle)
        except (OSError, ValueError):
            items = []
        self.items = [i for i in items if isinstance(i, dict) and isinstance(i.get('id'), str)] \
            if isinstance(items, list) else []

    def _save(self):
        os.makedirs(self.folder, mode=0o700, exist_ok=True)
        tmp = self.path + '.tmp'
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            json.dump(self.items, handle)
        os.replace(tmp, self.path)

    def add(self, event, user, ticket, device):
        with self.lock:
            self.items.append(dict(event, user=user or '', ticket=ticket or '', device=device or ''))
            while len(self.items) > REPORTS_MAX:
                self.items.pop(0)
                self.dropped += 1
            self._save()

    def attach(self, user, ticket, device=''):
        """The person's Work ticket arrived: reports of theirs made before it get it."""
        if not user or not ticket:
            return 0
        with self.lock:
            n = 0
            for item in self.items:
                if not item.get('ticket') and item.get('user') == user:
                    item['ticket'], item['device'] = ticket, item.get('device') or device
                    n += 1
            if n:
                self._save()
            return n

    def waiting(self):
        with self.lock:
            return len(self.items)

    def send(self, post):
        """Send the ready reports in order until one fails. post(item) returns 'ok', 'drop' (refused for good),
        'ended' (403 `tc_session_ended`: kept for after the next beat, REPORT_ENDED_KEEP_SECONDS at most; the other
        reports of that ticket wait with it this round) or 'retry'. Returns (sent, still waiting)."""
        sent = 0
        now = self.wall()
        cutoff = now - REPORT_DAYS * 86400
        self.last_ended = False
        held = set()                # tickets refused as ended in this round
        with self.lock:
            before = len(self.items)
            self.items = [i for i in self.items if i.get('at', 0) >= cutoff]
            self.dropped += before - len(self.items)
            ready = [i for i in self.items if i.get('ticket')]
        for item in ready:
            if item['ticket'] in held:
                continue
            outcome = post(item)
            if outcome == 'retry':
                break
            if outcome == 'ended':
                first = self.ended.setdefault(item['id'], now)
                if now - first < REPORT_ENDED_KEEP_SECONDS:
                    held.add(item['ticket'])
                    self.last_ended = True
                    continue
            with self.lock:
                self.items = [i for i in self.items if i['id'] != item['id']]
                self.ended.pop(item['id'], None)
                sent += 1
        with self.lock:
            if sent or len(self.items) != before:
                self._save()
            return sent, len(self.items)


def _refusal_error(data):
    message = data.get('message') if isinstance(data, dict) else None
    error = message.get('error') if isinstance(message, dict) else None
    return error if isinstance(error, str) else ''


def post_report(origin, item, timeout=10, opener=None):
    """One report to the ERP: 'ok', 'drop' (refused for good: a bad or old ticket, another person, a bad value),
    'ended' (403 `tc_session_ended`: the session is closed there for now) or 'retry' (no answer, a server error, too
    many requests)."""
    if not origin:
        return 'retry'
    request = urllib.request.Request(origin + REPORT_API, data=json.dumps(item).encode('utf-8'), method='POST',
                                     headers={'Content-Type': 'application/json', 'Accept': 'application/json'})
    try:
        with (opener or urllib.request.urlopen)(request, timeout=timeout) as answer:
            data = json.loads(answer.read(65536).decode('utf-8') or '{}')
    except urllib.error.HTTPError as exc:
        if exc.code == 403:
            try:
                refusal = json.loads(exc.read(65536).decode('utf-8') or '{}')
            except (OSError, ValueError, AttributeError):
                refusal = {}
            if _refusal_error(refusal) == 'tc_session_ended':
                return 'ended'
        return 'drop' if exc.code in (400, 403, 404, 409, 410, 417) else 'retry'
    except (OSError, ValueError):
        return 'retry'
    message = data.get('message') if isinstance(data, dict) else None
    if isinstance(message, dict) and message.get('ok'):
        return 'ok'
    return 'ended' if _refusal_error(data) == 'tc_session_ended' else 'drop'
