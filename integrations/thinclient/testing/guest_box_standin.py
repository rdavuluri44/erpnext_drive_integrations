"""TEST STAND-IN, NOT A SERVER FOR USE: the ERP's side of the box-key contract (item 203, version 4), as small as the
thin client's tests and the virtual PC need it, until the ERP's own code and its test values
(tests/guest_box_example.json) come. It keeps keys in memory, checks the request's form and its signed text's shape,
but NOT the Ed25519 signature, the ticket's own signature, the passkey or the 120 seconds: those are the ERP's.

  StandIn().send(origin, name, body)   the same shape as tcguest.post: the answer (a dict) or None

X25519 here is plain Python (RFC 7748), so the stand-in runs where openssl cannot take keys through pipes (Windows); the
thin client itself uses openssl. Written with AI assistance (Claude Code).
"""
import hashlib
import hmac
import json
import os
import re

P = 2 ** 255 - 19
A24 = 121665
HEX32 = re.compile(r'^[0-9a-f]{32}$')
HEX64 = re.compile(r'^[0-9a-f]{64}$')


def x25519(scalar, u):
    """RFC 7748 X25519 (plain Python; tests only)."""
    k = bytearray(scalar)
    k[0] &= 248
    k[31] &= 127
    k[31] |= 64
    k = int.from_bytes(bytes(k), 'little')
    x1 = int.from_bytes(u, 'little') & ((1 << 255) - 1)
    x2, z2, x3, z3, swap = 1, 0, x1, 1, 0
    for t in reversed(range(255)):
        bit = (k >> t) & 1
        swap ^= bit
        if swap:
            x2, x3, z2, z3 = x3, x2, z3, z2
        swap = bit
        a, b = x2 + z2, x2 - z2
        aa, bb = a * a % P, b * b % P
        e = (aa - bb) % P
        c, d = x3 + z3, x3 - z3
        da, cb = d * a % P, c * b % P
        x3, z3 = (da + cb) ** 2 % P, x1 * (da - cb) ** 2 % P
        x2, z2 = aa * bb % P, e * (aa + A24 * e) % P
    if swap:
        x2, x3, z2, z3 = x3, x2, z3, z2
    return (x2 * pow(z2, P - 2, P) % P).to_bytes(32, 'little')


BASE = (9).to_bytes(32, 'little')


def public(scalar):
    return x25519(scalar, BASE)


def hkdf(ikm, salt, info, length):
    prk = hmac.new(salt, ikm, hashlib.sha256).digest()
    out, block, n = b'', b'', 1
    while len(out) < length:
        block = hmac.new(prk, block + info + bytes([n]), hashlib.sha256).digest()
        out += block
        n += 1
    return out[:length]


def seal(seal_hex, session_id, device, room, box, new, space_mb, key, ephemeral=None):
    """The `sealed` part of an answer (section 3, "Opening sealed"), as the server makes it."""
    ephemeral = ephemeral or os.urandom(32)
    server_public = public(ephemeral)
    shared = x25519(ephemeral, bytes.fromhex(seal_hex))
    okm = hkdf(shared, bytes.fromhex(seal_hex) + server_public,
               ('tc-guest-box-v2\n%s\n%s' % (session_id, box)).encode('utf-8'), 64)
    pad, tag_key = okm[:32], okm[32:]
    data = bytes(a ^ b for a, b in zip(key, pad))
    text = '\n'.join(('tc-guest-answer-v2', session_id, device, room, box, '1' if new else '0',
                      str(int(space_mb)))).encode('utf-8')
    tag = hmac.new(tag_key, data + text, hashlib.sha256).digest()
    return {'key': server_public.hex(), 'data': data.hex(), 'tag': tag.hex()}


def session_of(ticket):
    """A test ticket names its session: v1.<session id>.<anything 20+> (the real ticket is the ERP's)."""
    parts = (ticket or '').split('.')
    return parts[1] if len(parts) == 3 and HEX32.match(parts[1]) else ''


class StandIn:
    def __init__(self, keep=True, space_mb=500, reason='off', person='person-1'):
        self.keep, self.space_mb, self.reason, self.person = keep, space_mb, reason, person
        self.keys = {}          # (person, device, room) -> (box, key)
        self.given = {}         # session id -> box
        self.deleted = {}       # box -> day
        self.calls = []
        self.now = 1767225600

    def send(self, origin, name, body):
        self.calls.append((name, json.loads(json.dumps(body))))
        if name == 'open_box':
            return self.open_box(body)
        if name == 'start_fresh':
            return self.start_fresh(body)
        if name == 'boxes':
            return self.boxes(body)
        return None

    def open_box(self, body):
        need = ('ticket', 'device', 'room', 'medium', 'free', 'kept', 'seal', 'key', 'signature')
        if any(k not in body for k in need) or not HEX64.match(body['seal']) or not HEX32.match(body['room']):
            return {'ok': False, 'code': 'bad_request'}
        sid = session_of(body['ticket'])
        if not sid:
            return {'ok': False, 'code': 'bad_ticket'}
        if not self.keep:
            return {'ok': True, 'keep': False, 'reason': self.reason}
        if body['kept'] == 'clear':
            return {'ok': True, 'keep': False, 'reason': 'key_in_clear'}
        where = (self.person, body['device'], body['room'])
        new = where not in self.keys
        if new and not body['free']:
            return {'ok': True, 'keep': False, 'reason': 'no_room'}
        if new:
            self.keys[where] = (os.urandom(16).hex(), os.urandom(32))
        box, key = self.keys[where]
        self.given[sid] = box
        return {'ok': True, 'keep': True, 'box': box, 'new': new, 'space_mb': self.space_mb,
                'sealed': seal(body['seal'], sid, body['device'], body['room'], box, new, self.space_mb, key)}

    def start_fresh(self, body):
        sid = session_of(body.get('ticket'))
        box = self.given.get(sid)
        if not box:
            return {'ok': False, 'code': 'not_open'}
        for where, (b, _key) in list(self.keys.items()):
            if b == box:
                del self.keys[where]
        self.deleted[box] = self.now
        return {'ok': True}

    def boxes(self, body):
        rows = json.loads(body['boxes'])
        alive = {b for b, _k in self.keys.values()}
        return {'ok': True, 'now': self.now, 'days': 90,
                'delete': [r['box'] for r in rows if r['box'] in self.deleted],
                'unknown': [r['box'] for r in rows if r['box'] not in alive and r['box'] not in self.deleted]}
