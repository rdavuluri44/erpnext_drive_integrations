"""What a report of "Report error" may hold (docs/guides/report-error.md, sections 1 and 3). No Frappe. Written with AI assistance (Claude)."""
import base64
import binascii
import hashlib
import json
import re
import struct

REPORT_MOST, MESSAGE_MOST, AGO_MOST = 8 * 1024, 300, 604800
PARTS = {'picture': 2 * 1024 * 1024, 'log': 256 * 1024}         # bytes before base64
BODY_MOST = 3 * 1024 * 1024
SIDE_MOST = 8192
CLIENTS = {'thin': 'T', 'windows': 'W', 'desk': 'D'}            # the first letter of the case's number
KINDS = ('page_not_open', 'sign_in_failed', 'start_failed', 'other')
ID, FAULT = re.compile(r'[0-9a-f]{32}'), re.compile(r'[0-9a-f]{32}')
NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9-]{0,62}')
VERSION = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,39}')
PAGE, CODE, SHA = re.compile(r'[a-z0-9_.-]{2,60}'), re.compile(r'[A-Z][A-Z0-9_]{2,39}'), re.compile(r'[0-9a-f]{64}')
MUST, MAY = {'v', 'id', 'client', 'version', 'kind', 'page', 'ago_s'}, {'name', 'code', 'message', 'fault'}


class Refused(Exception):
    def __init__(self, code, wait_s=None):
        super().__init__(code)
        self.code, self.wait_s = code, wait_s


def _form(pattern, value):
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise Refused('bad_request')
    return value


def read(text):
    """The report as an object, or a refusal. Nothing of it is believed yet."""
    if not isinstance(text, str):
        raise Refused('bad_request')
    if len(text.encode('utf-8', 'surrogatepass')) > REPORT_MOST:
        raise Refused('too_big')
    try:
        found = json.loads(text)
    except (ValueError, RecursionError):
        raise Refused('bad_request') from None
    if not isinstance(found, dict):
        raise Refused('bad_request')
    return found


def check(found):
    """The report as it is kept: every field of its exact form and no other field."""
    if not MUST <= set(found) <= MUST | MAY or type(found['v']) is not int or found['v'] != 1:
        raise Refused('bad_request')
    client, name, ago, message = found['client'], found.get('name'), found['ago_s'], found.get('message')
    if not isinstance(client, str) or client not in CLIENTS or (client == 'desk') != (name is None):
        raise Refused('bad_request')
    if found['kind'] not in KINDS or type(ago) is not int or not 0 <= ago <= AGO_MOST:
        raise Refused('bad_request')
    if message is not None and (not isinstance(message, str) or not 0 < len(message) <= MESSAGE_MOST or not message.isprintable()):
        raise Refused('bad_request')
    return {'id': _form(ID, found['id']), 'client': client, 'letter': CLIENTS[client], 'pc': _form(NAME, name) if name is not None else None,
            'version': _form(VERSION, found['version']), 'kind': found['kind'], 'page': _form(PAGE, found['page']),
            'code': _form(CODE, found['code']) if found.get('code') is not None else None, 'message': message, 'ago_s': ago,
            'fault': _form(FAULT, found['fault']) if found.get('fault') is not None else None}


def part(kind, digest, data):
    """The bytes of a picture or a log, or a refusal."""
    if not isinstance(kind, str) or kind not in PARTS or not isinstance(data, str):
        raise Refused('bad_request')
    _form(SHA, digest)
    if len(data) > (PARTS[kind] + 2) // 3 * 4:
        raise Refused('too_big')
    try:
        raw = base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError):
        raise Refused('bad_request') from None
    if len(raw) > PARTS[kind]:
        raise Refused('too_big')
    if not raw or hashlib.sha256(raw).hexdigest() != digest:
        raise Refused('bad_request')
    if kind == 'picture':
        width, height = size(raw)
        if not (0 < width <= SIDE_MOST and 0 < height <= SIDE_MOST):
            raise Refused('bad_request')
    return raw


def text_of(raw):
    """A log's bytes as text; `bad_request` when it is none."""
    try:
        text = raw.decode('utf-8')
    except UnicodeDecodeError:
        raise Refused('bad_request') from None
    if '\x00' in text:
        raise Refused('bad_request')
    return text


def picture_type(raw):
    """Its type by its first bytes, never by what a client says; None for anything but the three."""
    if raw.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'image/png'
    if raw.startswith(b'\xff\xd8\xff'):
        return 'image/jpeg'
    return 'image/webp' if raw[:4] == b'RIFF' and raw[8:12] == b'WEBP' else None


def size(raw):
    """(width, height) from the picture's head; nothing is unpacked here. (0, 0) for what cannot be read."""
    kind = picture_type(raw)
    try:
        if kind == 'image/png':
            return struct.unpack('>II', raw[16:24]) if raw[12:16] == b'IHDR' else (0, 0)
        if kind == 'image/webp':
            head = raw[12:16]
            if head == b'VP8X':
                return int.from_bytes(raw[24:27], 'little') + 1, int.from_bytes(raw[27:30], 'little') + 1
            if head == b'VP8L':
                bits = struct.unpack('<I', raw[21:25])[0]
                return (bits & 0x3fff) + 1, (bits >> 14 & 0x3fff) + 1
            if head == b'VP8 ' and raw[23:26] == b'\x9d\x01\x2a':
                width, height = struct.unpack('<HH', raw[26:30])
                return width & 0x3fff, height & 0x3fff
            return 0, 0
        at = 2
        while kind == 'image/jpeg' and raw[at] == 0xff:
            mark = raw[at + 1]
            if 0xc0 <= mark <= 0xcf and mark not in (0xc4, 0xc8, 0xcc):
                height, width = struct.unpack('>HH', raw[at + 5:at + 9])
                return width, height
            length = struct.unpack('>H', raw[at + 2:at + 4])[0]
            if length < 2:
                return 0, 0
            at += 2 + length
    except (IndexError, struct.error):
        pass
    return 0, 0
