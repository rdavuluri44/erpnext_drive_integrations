"""The archived copies are sealed before they leave the server (P397). Without Frappe.

Why: the copies lie for years on other machines (a NAS, a bucket). Whoever gets a disk or a bucket's key there must not
read our files, and nobody there may change one unseen. The key stays in the deployment profile, never beside a copy.

A sealed copy: `FAR1`, the key's id (8 bytes), a salt (32 bytes), then the file in pieces of 1 MiB, each AES-256-GCM.
Each copy has a key of its own (HKDF-SHA256 of the main key, the salt and the copy's name), so the piece's number can be
its nonce. Each piece is bound to the header, its number and whether it is the last one: a copy that was cut, reordered,
swapped with another or changed in one bit does not open.

Written with AI assistance (Claude Code).
"""
import base64
import hashlib
import os
import struct

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

MAGIC = b'FAR1'
PIECE = 1024 * 1024
TAG = 16
HEADER = len(MAGIC) + 8 + 32


class Damaged(Exception):
    """The copy does not open: changed, cut, another file's, or not one of ours."""


class NoKey(Exception):
    """The profile does not hold the key this copy was sealed with."""


def key_id(key):
    return hashlib.sha256(b'file-archive key id' + key).digest()[:8]


def sealed_size(size):
    """The size of the sealed copy of a file of `size` bytes."""
    return HEADER + size + TAG * max(1, -(-size // PIECE))


def pieces(source, size):
    """The bytes of an iterator in pieces of exactly `size`; the last one may be shorter."""
    held = bytearray()
    for block in source:
        held += block
        while len(held) >= size:
            yield bytes(held[:size])
            del held[:size]
    if held:
        yield bytes(held)


class Sealer:
    """`keys`: base64 texts of 32 bytes, the first one seals, all of them open."""

    def __init__(self, keys):
        plain = [base64.b64decode(str(key), validate=True) for key in keys]
        if not plain or any(len(key) != 32 for key in plain):
            raise ValueError('keys')
        self._keys = {key_id(key): key for key in plain}
        self._first = key_id(plain[0])

    def _cipher(self, key, salt, name):
        return AESGCM(HKDF(SHA256(), 32, salt, b'file-archive v1 ' + name.encode()).derive(self._keys[key]))

    def seal(self, name, source):
        """The sealed copy called `name` of the bytes in `source`, in pieces."""
        salt = os.urandom(32)
        header = MAGIC + self._first + salt
        cipher = self._cipher(self._first, salt, name)
        yield header
        number, held = 0, b''
        for piece in pieces(source, PIECE):       # one piece is held back: only the last one is marked as the last
            if held:
                yield self._piece(cipher, header, number, False, held)
                number += 1
            held = piece
        yield self._piece(cipher, header, number, True, held)

    def _piece(self, cipher, header, number, last, plain):
        return cipher.encrypt(struct.pack('>4xQ', number), plain, header + struct.pack('>Q?', number, last))

    def open(self, name, source):
        """The file's bytes. Raises `Damaged` as soon as a piece is not right; what came before it was right, but the
        file is only whole when this ends without an error."""
        blocks = iter(source)
        held = bytearray()
        for block in blocks:
            held += block
            if len(held) >= HEADER:
                break
        header, rest = bytes(held[:HEADER]), bytes(held[HEADER:])
        if len(header) < HEADER or not header.startswith(MAGIC):
            raise Damaged('header')
        key, salt = header[4:12], header[12:]
        if key not in self._keys:
            raise NoKey(key.hex())
        cipher = self._cipher(key, salt, name)

        def remaining():
            yield rest
            yield from blocks
        number, held = 0, None
        for piece in pieces(remaining(), PIECE + TAG):
            if held is not None:
                yield self._unpiece(cipher, header, number, False, held)
                number += 1
            held = piece
        if held is None:
            raise Damaged('cut')
        yield self._unpiece(cipher, header, number, True, held)

    def _unpiece(self, cipher, header, number, last, sealed):
        try:
            return cipher.decrypt(struct.pack('>4xQ', number), sealed, header + struct.pack('>Q?', number, last))
        except (InvalidTag, ValueError):
            raise Damaged(f'piece {number}') from None
