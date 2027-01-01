"""The Web app's shared parts (P219): names, the firewall rule, the caller check and the control socket's framing.

Used by thinclient-web-ctl (root: the session, the files, the Web browser's unit) and thinclient-web-helper (the kiosk
user: the Desk's calls on 127.0.0.1:8768). Written with AI assistance (Claude).
"""
import ipaddress
import json
import os
import re
import socket
import struct

RUN = os.environ.get('THINCLIENT_RUN', '/run/thinclient')
SOCK = os.environ.get('THINCLIENT_WEB_SOCK', os.path.join(RUN, 'web-ctl.sock'))
TOKEN = os.environ.get('THINCLIENT_WEB_TOKEN', os.path.join(RUN, 'web-token'))
PORT = 8768
HANDOVER_MAX = 100 * 1024 * 1024    # one file from Drive into the Web browser (the contract with the Desk)
HEADER_MAX = 64 * 1024
CHUNK = 256 * 1024
PARTIAL = re.compile(r'\.(crdownload|tmp|part)$|^\.')
CONTROL = re.compile(r'[\x00-\x1f\x7f]')

# Addresses the Web browser never reaches: this machine, the office networks, the private network (100.64/10 and the
# tailnet's fd7a:115c:a1e0::/48 inside fc00::/7), link-local, multicast and reserved ranges.
NO_V4 = ['0.0.0.0/8', '10.0.0.0/8', '100.64.0.0/10', '127.0.0.0/8', '169.254.0.0/16', '172.16.0.0/12',
         '192.0.0.0/24', '192.168.0.0/16', '198.18.0.0/15', '224.0.0.0/4', '240.0.0.0/4']
NO_V6 = ['::/127', '::ffff:0:0/96', '64:ff9b::/96', 'fc00::/7', 'fe80::/10', 'ff00::/8']
RESOLVER = '127.0.0.53'             # systemd-resolved's stub: the only local address the Web browser may reach


class CtlError(Exception):
    """A refusal with a code the Desk can act on, and the HTTP status the helper answers with."""

    def __init__(self, code, message, status=400):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status

    def body(self):
        return {'error': self.code, 'message': self.message}


class Unanswered(CtlError, OSError):
    """The other side did not answer in time or broke the connection (Client.call): a CtlError ('not-running', 503)
    that is also the OSError it came from, so a caller that catches either keeps its behaviour."""


# ---------- file names ----------

def safe_name(name):
    """A file name the handover folder accepts: no folder part, no leading dot, no control characters, at most 255
    bytes. None when refused."""
    if not isinstance(name, str):
        return None
    name = name.strip()
    if not name or name in ('.', '..') or '/' in name or '\\' in name or name.startswith('.') or CONTROL.search(name) \
            or len(name.encode('utf-8')) > 255 or PARTIAL.search(name):
        return None
    return name


def unique_name(name, taken):
    """Never overwrite: "report.pdf" becomes "report (2).pdf" when the name is taken."""
    if name not in taken:
        return name
    stem, dot, ext = name.rpartition('.')
    if not dot or not stem:
        stem, ext = name, ''
    for n in range(2, 1000):
        candidate = f'{stem} ({n}).{ext}' if ext else f'{stem} ({n})'
        if candidate not in taken and len(candidate.encode('utf-8')) <= 255:
            return candidate
    raise CtlError('bad-name', 'too many files with this name', 409)


# ---------- the firewall rule ----------

def firewall_rules(uid, ports):
    """The nftables table for the Web browser's user (loaded with nft -f -): name lookups through the local resolver,
    then the outside world on the allowed ports only; never this machine, the office networks or the private network.
    Every other user is untouched."""
    ports = sorted({int(p) for p in ports})
    plist = ', '.join(str(p) for p in ports)
    return '\n'.join([
        'table inet thinclient_web',
        'delete table inet thinclient_web',
        'table inet thinclient_web {',
        '  set no_v4 { type ipv4_addr; flags interval; elements = { ' + ', '.join(NO_V4) + ' } }',
        '  set no_v6 { type ipv6_addr; flags interval; elements = { ' + ', '.join(NO_V6) + ' } }',
        '  chain out {',
        '    type filter hook output priority 0; policy accept;',
        f'    meta skuid != {int(uid)} accept',
        f'    ip daddr {RESOLVER} udp dport 53 accept',
        f'    ip daddr {RESOLVER} tcp dport 53 accept',
        '    ip daddr @no_v4 reject with icmpx admin-prohibited',
        '    ip6 daddr @no_v6 reject with icmpx admin-prohibited',
        '    oifname "tailscale0" reject with icmpx admin-prohibited',
        f'    tcp dport {{ {plist} }} accept',
        f'    udp dport {{ {plist} }} accept',
        '    reject with icmpx admin-prohibited',
        '  }',
        '}',
        '',
    ])


def blocked_address(address):
    """True when the firewall rule refuses this address for the Web browser (used by the tests and the trial)."""
    ip = ipaddress.ip_address(address)
    nets = NO_V4 if ip.version == 4 else NO_V6
    return any(ip in ipaddress.ip_network(n) for n in nets)


# ---------- who is calling (the helper on 127.0.0.1) ----------

def _addr(text):
    """'0100007F:1F48' from /proc/net/tcp: the IPv4 address (stored in the machine's byte order) and the port."""
    ip_hex, port_hex = text.split(':')
    return socket.inet_ntoa(struct.pack('<I', int(ip_hex, 16))), int(port_hex, 16)


def tcp_peer_uid(table, client, server_port):
    """The user that owns the connecting socket: the line of /proc/net/tcp whose local end is the caller's address and
    port and whose remote end is our port, in the ESTABLISHED state (01). None when it is not there."""
    for line in table.splitlines()[1:]:
        parts = line.split()
        if len(parts) < 8 or parts[3] != '01':
            continue
        try:
            local, remote, uid = _addr(parts[1]), _addr(parts[2]), int(parts[7])
        except (ValueError, struct.error, OSError):
            continue
        if local == (client[0], client[1]) and remote[1] == server_port:
            return uid
    return None


# ---------- the control socket's framing ----------

def send_header(sock, header):
    sock.sendall((json.dumps(header) + '\n').encode('utf-8'))


def read_header(stream):
    line = stream.readline(HEADER_MAX + 1)
    if not line or len(line) > HEADER_MAX or not line.endswith(b'\n'):
        raise CtlError('bad-request', 'no request', 400)
    try:
        header = json.loads(line.decode('utf-8'))
    except (UnicodeDecodeError, ValueError):
        raise CtlError('bad-request', 'the request is not JSON', 400) from None
    if not isinstance(header, dict):
        raise CtlError('bad-request', 'the request is not an object', 400)
    return header


class Client:
    """The kiosk side of the control socket: one request per connection. call() returns the answer's header and,
    for a file, a stream to read its bytes from (the caller closes it)."""

    def __init__(self, path=None, timeout=60):
        self.path = path or SOCK
        self.timeout = timeout

    def call(self, verb, args=None, body=None, size=0, timeout=None):
        """`timeout`: the seconds each step may take (connect, send, the answer), else the client's own. Not running:
        CtlError; a timeout or a broken connection once connected: Unanswered (a CtlError and an OSError)."""
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(self.timeout if timeout is None else timeout)
        try:
            sock.connect(self.path)
        except OSError:
            sock.close()
            raise CtlError('not-running', 'the Browser is not running on this thin client', 503) from None
        stream = None
        try:
            send_header(sock, {'verb': verb, 'args': args or {}, 'size': size})
            left = size
            while left > 0:
                chunk = body.read(min(CHUNK, left))
                if not chunk:
                    break
                sock.sendall(chunk)
                left -= len(chunk)
            stream = sock.makefile('rb')
            header = read_header(stream)
        except CtlError:                    # an answer that cannot be read: as before
            stream.close()
            sock.close()
            raise CtlError('not-running', 'the Browser did not answer', 503) from None
        except OSError as exc:              # no answer in time, or the connection broke
            if stream is not None:
                stream.close()
            sock.close()
            raise Unanswered('not-running', 'the Browser did not answer', 503) from exc
        if not header.get('ok'):
            stream.close()
            sock.close()
            raise CtlError(header.get('error', 'failed'), header.get('message', ''), header.get('status', 400))
        if header.get('size'):
            return header, _Closing(stream, sock)
        stream.close()
        sock.close()
        return header, None


class _Closing:
    def __init__(self, stream, sock):
        self.stream, self.sock = stream, sock

    def read(self, n=-1):
        return self.stream.read(n)

    def close(self):
        self.stream.close()
        self.sock.close()


def read_token(path=None):
    try:
        with open(path or TOKEN, encoding='ascii') as handle:
            return handle.read().strip()
    except (OSError, UnicodeDecodeError):
        return ''
