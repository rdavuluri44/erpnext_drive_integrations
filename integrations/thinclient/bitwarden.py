#!/usr/bin/env python3
"""Bitwarden in Personal (owner, 28 December 2026): the Bitwarden browser extension is ready in the personal browser by
default. The build fetches its open-source build (GPL-3.0-only) from one pinned release of bitwarden/clients, checks
each file against its SHA-256 in bitwarden-lock.json, and writes into the image (DIR, the personal pages'
bitwarden folder):

    bitwarden.crx   the release's own zip, unchanged, inside a CRX3 package
    updates.xml     the update manifest Chromium's policy points at (file://, nothing fetched from the Web Store)
    id              the extension's ID
    NOTICE, LICENSE_GPL.txt, LICENSE.txt   what it is, its licence, where its source is

    bitwarden.py build --dest DIR                 fetch, check, pack (the build)
    bitwarden.py build --dest DIR --from FOLDER   the same from files already downloaded (FOLDER/<file name>)
    bitwarden.py pin --tag browser-vX.Y.Z         point the lock at another release (an operator's refresh, in a pull
                                                  request): the two files' URLs and SHA-256, the version; and the
                                                  repository's list of the same files (COPIES)
    bitwarden.py id                               print our copy's extension ID

Why a CRX and not an unpacked folder: Chromium marks an extension it loads from a folder (--load-extension) as a
developer's, and Bitwarden then opens its welcome page on bitwarden.com at every start of Personal; one installed by
policy is the administrator's, which it does not (tried with Chromium 156, 28 December 2026).

The key. A CRX is signed, and its signer's key fixes the extension's ID. Ours is made from a fixed seed (KEY_SEED), so
every build gives the same key, the same ID and the same file, with no private key to keep. The key proves nothing
and needs no secrecy: Chromium installs this extension only from the image's own read-only folder, and the image is
what is signed and checked at the update. Written with AI assistance (Claude Code).
"""
import argparse
import hashlib
import io
import json
import os
import re
import struct
import sys
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOCK = HERE / 'bitwarden-lock.json'
# The repository's list of the same files (our own copy of every upstream, the upstream watch); the module's build
# reads only LOCK, since the build sees this module alone.
COPIES = HERE.parents[1] / 'deployment' / 'thinclient-bitwarden' / 'build-files.json'
FOLDER = '/usr/share/thinclient/personal/bitwarden'
KEY_SEED = b'Unformat thin client: the Bitwarden extension in Personal, key 1'
LICENCE = 'GPL-3.0-only'
TAG = re.compile(r'^browser-v(\d+\.\d+\.\d+)$')
MAX_BYTES = 128 * 1024 * 1024
RELEASES = 'https://github.com/bitwarden/clients/releases/download/'
API = 'https://api.github.com/repos/bitwarden/clients/releases/tags/'


# ---------- the lock ----------

def load_lock(path=LOCK):
    lock = json.loads(Path(path).read_text(encoding='utf-8'))
    problems = []
    m = TAG.match(lock.get('tag') or '')
    if not m or lock.get('version') != m.group(1):
        problems.append('tag and version: browser-vX.Y.Z and X.Y.Z')
    if lock.get('licence') != LICENCE:
        problems.append(f'licence: only {LICENCE} (the open-source build)')
    roles = {}
    for f in lock.get('files') or []:
        roles[f.get('role')] = f
        url = f.get('url') or ''
        if not url.startswith(RELEASES + (lock.get('tag') or '') + '/'):
            problems.append(f'{url}: not a file of the pinned release')
        if not re.fullmatch(r'[0-9a-f]{64}', f.get('sha256') or ''):
            problems.append(f'{url}: sha256')
        if '/bit-' in url:
            problems.append(f'{url}: the Bitwarden-licensed build; only the oss- files')
    if set(roles) != {'extension', 'source'}:
        problems.append('files: one extension and one source file')
    if lock.get('crx_id') and lock['crx_id'] != crx_id():
        problems.append('crx_id: not our key\'s ID (KEY_SEED changed?)')
    if problems:
        raise SystemExit('bitwarden-lock.json: ' + '; '.join(problems))
    return lock


def file_of(lock, role):
    return next(f for f in lock['files'] if f['role'] == role)


# ---------- the fixed key (RSA 2048, from KEY_SEED) ----------

def _stream(seed):
    counter = 0
    while True:
        yield hashlib.sha256(seed + struct.pack('>Q', counter)).digest()
        counter += 1


class _Bytes:
    def __init__(self, seed):
        self.blocks, self.buf = _stream(seed), b''

    def take(self, n):
        while len(self.buf) < n:
            self.buf += next(self.blocks)
        out, self.buf = self.buf[:n], self.buf[n:]
        return out


SMALL_PRIMES = [p for p in range(3, 2000) if all(p % d for d in range(2, int(p ** 0.5) + 1))]


def _probably_prime(n, rnd, rounds=40):
    if any(n % p == 0 for p in SMALL_PRIMES):
        return n in SMALL_PRIMES
    d, s = n - 1, 0
    while d % 2 == 0:
        d, s = d // 2, s + 1
    for _ in range(rounds):
        a = 2 + int.from_bytes(rnd.take(len(format(n, 'x')) // 2 + 1), 'big') % (n - 3)
        x = pow(a, d, n)
        if x in (1, n - 1):
            continue
        for _ in range(s - 1):
            x = pow(x, 2, n)
            if x == n - 1:
                break
        else:
            return False
    return True


def _prime(rnd, bits=1024, e=65537):
    while True:
        n = int.from_bytes(rnd.take(bits // 8), 'big') | (3 << (bits - 2)) | 1
        if (n - 1) % e and _probably_prime(n, rnd):
            return n


_KEY = None


def key():
    """(n, e, d) of our fixed key."""
    global _KEY
    if _KEY is None:
        rnd = _Bytes(KEY_SEED)
        e = 65537
        p = _prime(rnd)
        q = _prime(rnd)
        while q == p:
            q = _prime(rnd)
        phi = (p - 1) * (q - 1)
        _KEY = (p * q, e, pow(e, -1, phi))
    return _KEY


def _der(tag, body):
    n = len(body)
    if n < 0x80:
        size = bytes([n])
    else:
        raw = n.to_bytes((n.bit_length() + 7) // 8, 'big')
        size = bytes([0x80 | len(raw)]) + raw
    return bytes([tag]) + size + body


def _der_int(v):
    raw = v.to_bytes((v.bit_length() + 8) // 8, 'big')     # a leading zero byte keeps it positive
    return _der(0x02, raw)


def public_key_der(k=None):
    """SubjectPublicKeyInfo (DER) of the key: what a CRX carries and what the ID is made from."""
    n, e, _d = k or key()
    rsa = _der(0x30, _der_int(n) + _der_int(e))
    algorithm = _der(0x30, _der(0x06, bytes.fromhex('2a864886f70d010101')) + b'\x05\x00')
    return _der(0x30, algorithm + _der(0x03, b'\x00' + rsa))


def id_of(public_der):
    return ''.join(chr(ord('a') + int(c, 16)) for c in hashlib.sha256(public_der).hexdigest()[:32])


def crx_id():
    return id_of(public_key_der())


def sign(message, k=None):
    """RSASSA-PKCS1-v1_5 with SHA-256."""
    n, _e, d = k or key()
    size = (n.bit_length() + 7) // 8
    digest_info = bytes.fromhex('3031300d060960864801650304020105000420') + hashlib.sha256(message).digest()
    em = b'\x00\x01' + b'\xff' * (size - len(digest_info) - 3) + b'\x00' + digest_info
    return pow(int.from_bytes(em, 'big'), d, n).to_bytes(size, 'big')


def verify(message, signature, k=None):
    n, e, _d = k or key()
    size = (n.bit_length() + 7) // 8
    em = pow(int.from_bytes(signature, 'big'), e, n).to_bytes(size, 'big')
    return em.endswith(hashlib.sha256(message).digest()) and em.startswith(b'\x00\x01\xff')


# ---------- CRX3 ----------

def _varint(v):
    out = b''
    while True:
        b, v = v & 0x7f, v >> 7
        out += bytes([b | (0x80 if v else 0)])
        if not v:
            return out


def _field(number, data):
    return _varint(number << 3 | 2) + _varint(len(data)) + data


def pack_crx(zip_bytes):
    """A CRX3 file: the zip unchanged, signed with our key (CrxFileHeader: sha256_with_rsa = 2, signed_header_data
    = 10000 with SignedData.crx_id = 1)."""
    public = public_key_der()
    signed_data = _field(1, hashlib.sha256(public).digest()[:16])
    message = b'CRX3 SignedData\x00' + struct.pack('<I', len(signed_data)) + signed_data + zip_bytes
    proof = _field(1, public) + _field(2, sign(message))
    header = _field(2, proof) + _field(10000, signed_data)
    return b'Cr24' + struct.pack('<II', 3, len(header)) + header + zip_bytes


def read_crx(data):
    """(extension ID, zip bytes) of a CRX3 file whose signature is ours; SystemExit otherwise."""
    if data[:4] != b'Cr24' or struct.unpack('<I', data[4:8])[0] != 3:
        raise SystemExit('not a CRX3 file')
    size = struct.unpack('<I', data[8:12])[0]
    header, body = data[12:12 + size], data[12 + size:]
    if header != pack_crx(body)[12:12 + size]:
        raise SystemExit('the CRX is not signed with our key')
    return crx_id(), body


def update_manifest(ext_id, version, folder=FOLDER):
    return ("<?xml version='1.0' encoding='UTF-8'?>\n"
            "<gupdate xmlns='http://www.google.com/update2/response' protocol='2.0'>\n"
            f"  <app appid='{ext_id}'>\n"
            f"    <updatecheck codebase='file://{folder}/bitwarden.crx' version='{version}' />\n"
            "  </app>\n</gupdate>\n")


# ---------- the build ----------

def fetch(url):
    with urllib.request.urlopen(url, timeout=300) as answer:
        data = answer.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise SystemExit(f'{url}: larger than {MAX_BYTES} bytes')
    return data


def get(entry, source=None):
    name = entry['url'].rsplit('/', 1)[1]
    data = Path(source, name).read_bytes() if source else fetch(entry['url'])
    if hashlib.sha256(data).hexdigest() != entry['sha256']:
        raise SystemExit(f'{name}: SHA-256 differs from bitwarden-lock.json')
    return data


def check_extension(zip_bytes, version):
    """The release's manifest: the version we pinned, Manifest V3, and the managed storage the server setting needs."""
    manifest = json.loads(zipfile.ZipFile(io.BytesIO(zip_bytes)).read('manifest.json'))
    problems = []
    if manifest.get('version') != version:
        problems.append(f"version {manifest.get('version')} (the lock says {version})")
    if manifest.get('manifest_version') != 3:
        problems.append('not Manifest V3')
    if not (manifest.get('storage') or {}).get('managed_schema'):
        problems.append('no managed storage schema: the default server could not be set')
    if problems:
        raise SystemExit('the extension: ' + '; '.join(problems))
    return manifest


def build(dest, lock, source=None, folder=FOLDER):
    ext = get(file_of(lock, 'extension'), source)
    src_entry = file_of(lock, 'source')
    src = get(src_entry, source)
    check_extension(ext, lock['version'])
    ext_id = crx_id()
    if lock.get('crx_id') and lock['crx_id'] != ext_id:
        raise SystemExit('bitwarden-lock.json: crx_id is not our key\'s ID')
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    (dest / 'bitwarden.crx').write_bytes(pack_crx(ext))
    (dest / 'updates.xml').write_text(update_manifest(ext_id, lock['version'], folder), encoding='utf-8')
    (dest / 'id').write_text(ext_id + '\n', encoding='utf-8')
    names = zipfile.ZipFile(io.BytesIO(src)).namelist()
    for wanted in ('LICENSE_GPL.txt', 'LICENSE.txt'):
        found = [n for n in names if n.rsplit('/', 1)[-1] == wanted and n.count('/') <= 1]
        if found:
            (dest / wanted).write_bytes(zipfile.ZipFile(io.BytesIO(src)).read(found[0]))
    if not (dest / 'LICENSE_GPL.txt').exists():
        raise SystemExit('the source archive has no LICENSE_GPL.txt')
    (dest / 'NOTICE').write_text(
        f"Bitwarden browser extension {lock['version']} (the open-source build), unchanged.\n"
        f"Copyright Bitwarden Inc. Licence: GNU General Public License version 3 only (LICENSE_GPL.txt).\n"
        f"From: {file_of(lock, 'extension')['url']}\n"
        f"Its source (Corresponding Source): {src_entry['url']}\n"
        f"  SHA-256 {src_entry['sha256']}; also kept in our own copy of every upstream we ship.\n"
        f"Packed as a CRX for the thin client's personal browser, ID {ext_id}; the extension's files are not "
        f"changed.\n", encoding='utf-8')
    print(f'bitwarden: {lock["version"]}, ID {ext_id}, {len(ext)} bytes')
    return ext_id


def pin(tag, path=LOCK):
    m = TAG.match(tag)
    if not m:
        raise SystemExit('tag: browser-vX.Y.Z')
    version = m.group(1)
    release = json.loads(fetch(API + tag))
    wanted = {'extension': f'oss-dist-chrome-{version}.zip', 'source': f'oss-browser-source-{version}.zip'}
    files = []
    for role, name in wanted.items():
        asset = next((a for a in release.get('assets') or [] if a.get('name') == name), None)
        digest = (asset or {}).get('digest') or ''
        if not digest.startswith('sha256:'):
            raise SystemExit(f'{name}: not in the release, or no SHA-256 published')
        files.append({'role': role, 'url': RELEASES + tag + '/' + name, 'sha256': digest[7:]})
    lock = json.loads(Path(path).read_text(encoding='utf-8'))
    lock.update(tag=tag, version=version, files=files, crx_id=crx_id())
    Path(path).write_text(json.dumps(lock, indent=2) + '\n', encoding='utf-8', newline='\n')
    load_lock(path)
    print(f'bitwarden-lock.json: {tag}')
    if COPIES.parent.is_dir():
        sizes = {a['name']: a.get('size') for a in release.get('assets') or []}
        write_copies_list(lock, sizes)
        print(f'{COPIES.relative_to(HERE.parents[1])}: {tag}')


def copies_list(lock, sizes=None):
    """The same two files for the repository's own copy of every upstream (tools/upstream_copies.py reads
    deployment/*/build-files.json) and for the upstream watch (its "pins")."""
    files = []
    for f in lock['files']:
        name = f['url'].rsplit('/', 1)[1]
        entry = {'name': name, 'url': f['url'], 'sha256': f['sha256']}
        if (sizes or {}).get(name):
            entry['size'] = sizes[name]
        entry['licence'] = lock['licence']
        files.append(entry)
    return files


def write_copies_list(lock, sizes=None, path=None):
    path = Path(path or COPIES)
    listed = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    listed['files'] = copies_list(lock, sizes)
    path.write_text(json.dumps(listed, indent=2) + '\n', encoding='utf-8', newline='\n')


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    b = sub.add_parser('build')
    b.add_argument('--dest', required=True)
    b.add_argument('--from', dest='source')
    p = sub.add_parser('pin')
    p.add_argument('--tag', required=True)
    sub.add_parser('id')
    args = ap.parse_args(argv)
    if args.cmd == 'build':
        build(args.dest, load_lock(), args.source)
    elif args.cmd == 'pin':
        pin(args.tag)
    else:
        print(crx_id())


if __name__ == '__main__':
    sys.exit(main())
