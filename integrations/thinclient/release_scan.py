#!/usr/bin/env python3
"""Release equals tested, and nothing of a test in it (P303, part B "build once"; owner, 19 December 2026: "go, all six
as recommended", decision 2).

One image is built with the production profile's public update keys; its six release files are tested (with the test
add-on, test_addon.py, on test sticks only) and then signed and released byte for byte. This tool holds the two checks
the release scripts run before signing:

  release_scan.py sums DIR                     the tested set: the SHA-256 of the six files, in a fixed order (the
                                               format of sha256sum). Written when the test round starts on them.
  release_scan.py compare DIR TESTED.sha256    the six files in DIR against the tested set: every name there, exactly
                                               these six names in the set, every SHA-256 the same. Any difference stops
                                               the release (exit 1).
  release_scan.py scan DIR (--profile PROFILE.json | --production-keyring FILE ...) [--allow NAME ...] [--record OUT]
                                               the cleanliness scan (exit 1 on any finding):
      - DIR holds the six files and nothing else (except names given with --allow, such as the checksum file);
      - the system image (filesystem.squashfs) has no test shell (singletest-shell), nothing the test add-on brings,
        and an empty /etc/thinclient/kiosk-test.env (the software renderer is a test setting); no ssl-cert
        placeholder key ("snakeoil", shared by every PC of a build);
      - every update keyring (/etc/thinclient/update-keyring*.gpg) in the system image and in the start-up image
        (initrd.img) holds exactly the production keys' fingerprints (printed as "production keys: same", never a key);
      - the start-up image has nothing the test add-on brings (no test keyring, no live-bottom step);
      - install.tar and boot.tar carry no add-on file.
      --profile reads the production public keys from the profile's update_keyring_b64 and update_spare_keyring_b64
      (public keys only; nothing of the profile is printed). --record writes the result with the six SHA-256, so a
      host without the scan's tools can check that the bytes it signs are the bytes that were scanned.
  release_scan.py verify-record RECORD TESTED.sha256
                                               a scan record (from --record) passed and names exactly the tested set.

Tools needed by scan: unsquashfs (squashfs-tools), gpg, and the start-up image's decompressor (zstd for our images).

Written with AI assistance (Claude Code).
"""
import argparse
import base64
import gzip
import hashlib
import json
import lzma
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import test_addon  # noqa: E402  (the add-on's own list of paths: one source)

SIX = ('vmlinuz', 'initrd.img', 'filesystem.squashfs', 'filesystem.squashfs.chunks', 'install.tar', 'boot.tar')
KIOSK_TEST_ENV = 'etc/thinclient/kiosk-test.env'
KEYRING_DIR = 'etc/thinclient'
TEST_MARKS = ('singletest',)                          # the old test shell's name, laid in by hand before P303
FORBIDDEN = tuple(test_addon.ADDON_PATHS) + tuple(test_addon.RUNNING_PATHS)
# A private key every PC of a build would share (owner, 20 December 2026: "go, all six as recommended"): Debian's
# ssl-cert placeholder ("snakeoil"), removed in the base stage (customize-base.sh). Nothing we run uses it.
SHARED_KEYS = ('etc/ssl/private/ssl-cert-snakeoil.key', 'etc/ssl/certs/ssl-cert-snakeoil.pem')


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def sums(folder):
    """The tested set's text: one 'SHA256  NAME' line per release file, in SIX's order."""
    return ''.join(f'{sha256(os.path.join(folder, n))}  {n}\n' for n in SIX)


def read_sums(text):
    """{name: sha256} from sha256sum lines; ValueError on a malformed or repeated line."""
    out = {}
    for line in text.splitlines():
        if not line.strip():
            continue
        parts = line.split()
        if len(parts) != 2 or len(parts[0]) != 64 or any(c not in '0123456789abcdef' for c in parts[0]):
            raise ValueError(f'not a sha256sum line: {line[:80]!r}')
        name = parts[1].lstrip('*')
        if name in out:
            raise ValueError(f'{name} is named twice')
        out[name] = parts[0]
    return out


def compare(folder, tested_text):
    """Findings (empty: the six files are the tested set)."""
    try:
        tested = read_sums(tested_text)
    except ValueError as e:
        return [f'the tested set is not readable: {e}']
    findings = []
    if sorted(tested) != sorted(SIX):
        findings.append(f'the tested set names {sorted(tested)}, not the six release files')
    for name in SIX:
        path = os.path.join(folder, name)
        if not os.path.isfile(path):
            findings.append(f'{name}: missing')
        elif name in tested and sha256(path) != tested[name]:
            findings.append(f'{name}: SHA-256 differs from the tested set (not the tested file)')
    return findings


# --- what is inside the image files -----------------------------------------------------------------------------------

def _norm(path):
    return path.lstrip('./').lstrip('/')


def squashfs_paths(image, run=subprocess.run):
    """Every path in the system image (no leading slash)."""
    r = run(['unsquashfs', '-l', '-no-progress', '-d', '', image], capture_output=True, text=True, check=True)
    return {_norm(p) for p in r.stdout.splitlines() if p.strip() and p.strip() not in ('', '/')}


def squashfs_files(image, wanted, run=subprocess.run):
    """{path: bytes} of the wanted paths that are regular files in the system image."""
    out = {}
    with tempfile.TemporaryDirectory() as tmp:
        dest = os.path.join(tmp, 'x')
        run(['unsquashfs', '-q', '-n', '-no-xattrs', '-d', dest, image] + ['/' + w for w in wanted],
            capture_output=True, check=False)
        for w in wanted:
            p = os.path.join(dest, w)
            if os.path.isfile(p) and not os.path.islink(p):
                with open(p, 'rb') as f:
                    out[w] = f.read()
    return out


def _decompress(blob, run=subprocess.run):
    if blob[:4] == b'\x28\xb5\x2f\xfd':
        return run(['zstd', '-dc'], input=blob, capture_output=True, check=True).stdout
    if blob[:2] == b'\x1f\x8b':
        return gzip.decompress(blob)
    if blob[:6] == b'\xfd7zXZ\x00':
        return lzma.decompress(blob)
    raise ValueError('the start-up image has a part in an unknown format')


def initrd_files(blob, run=subprocess.run):
    """{path: (mode, bytes)} of every archive in a start-up image: uncompressed cpio parts (early microcode, an
    add-on), then a compressed one (the main image)."""
    files, pos = {}, 0
    while pos < len(blob):
        if blob[pos:pos + 6] == b'070701':
            end = blob.find(b'TRAILER!!!', pos)
            if end < 0:
                raise ValueError('a cpio part without its end')
            end += len(b'TRAILER!!!') + 1
            end += -end % 4
            files.update(test_addon.read_cpio(blob[pos:end]))
            pos = end
        elif blob[pos] == 0:
            pos += 1
        else:
            rest = blob[pos:]
            try:
                files.update(test_addon.read_cpio(_decompress(rest, run)))
                break
            except (ValueError, OSError, EOFError, lzma.LZMAError, subprocess.CalledProcessError):
                pass
            # a compressed part followed by more parts (an archive appended after the main image, as a test add-on
            # would be): split at the first archive start after which both halves read
            for cut in _starts(rest):
                head = None
                for part in (rest[:cut], rest[:cut].rstrip(b'\0')):   # with or without the padding before the cut
                    try:
                        head = test_addon.read_cpio(_decompress(part, run))
                        break
                    except (ValueError, OSError, EOFError, lzma.LZMAError, subprocess.CalledProcessError):
                        continue
                if head is None:
                    continue
                try:
                    tail = initrd_files(rest[cut:], run)
                except (ValueError, OSError, EOFError, lzma.LZMAError, subprocess.CalledProcessError):
                    continue
                files.update(head)
                files.update(tail)
                return files
            raise ValueError('the start-up image could not be read to its end')
    return files


def _starts(blob):
    """Offsets (4-byte aligned, after the first byte) where a newc archive could start."""
    at = blob.find(b'070701', 1)
    while at >= 0:
        if at % 4 == 0:
            yield at
        at = blob.find(b'070701', at + 1)


def fingerprints(keyring, run=subprocess.run):
    """The primary keys' fingerprints in a binary keyring (gpg --show-keys); empty for an empty keyring."""
    if not keyring:
        return set()
    with tempfile.TemporaryDirectory() as home:
        path = os.path.join(home, 'k.gpg')
        with open(path, 'wb') as f:
            f.write(keyring)
        r = run(['gpg', '--homedir', home, '--batch', '--with-colons', '--show-keys', path],
                capture_output=True, text=True, check=False)
    fprs, after_pub = set(), False
    for line in r.stdout.splitlines():
        kind = line.split(':', 1)[0]
        if kind == 'pub':
            after_pub = True
        elif kind == 'fpr' and after_pub:
            fprs.add(line.split(':')[9])
            after_pub = False
    return fprs


def profile_keyring(profile):
    """The production update keys from a profile (public keys: the key in use and the spare)."""
    with open(profile) as f:
        p = json.load(f)
    blob = b''
    for name in ('update_keyring_b64', 'update_spare_keyring_b64'):
        if p.get(name):
            blob += base64.b64decode(p[name])
    return blob


def _forbidden(paths):
    bad = []
    for p in sorted(paths):
        if p in FORBIDDEN or any(p.startswith(f + '/') for f in FORBIDDEN) or any(m in p for m in TEST_MARKS):
            bad.append(p)
    return bad


def _keyrings(paths):
    return sorted(p for p in paths if p.startswith(KEYRING_DIR + '/update-keyring') and p.endswith('.gpg'))


def scan(folder, production, allow=(), run=subprocess.run):
    """(lines to print, findings). production: the production update keys (binary keyring bytes)."""
    lines, findings = [], []
    want = fingerprints(production, run)
    if not want:
        return lines, ['no production update key given (or it has no key): nothing to compare with']
    extra = sorted(set(os.listdir(folder)) - set(SIX) - set(allow))
    missing = [n for n in SIX if not os.path.isfile(os.path.join(folder, n))]
    findings += [f'not a release file: {n}' for n in extra] + [f'{n}: missing' for n in missing]
    lines.append(f'release folder: {"the six files only" if not extra and not missing else "NOT the six files"}')
    if missing:
        return lines, findings

    image = os.path.join(folder, 'filesystem.squashfs')
    paths = squashfs_paths(image, run)
    bad = _forbidden(paths)
    findings += [f'system image: {p} (a test part)' for p in bad]
    lines.append(f'system image: test shell and test add-on parts: {"none" if not bad else len(bad)}')
    shared = [p for p in SHARED_KEYS if p in paths]
    findings += [f'system image: {p} (a placeholder key shared by every PC)' for p in shared]
    lines.append(f'system image: shared placeholder keys: {"none" if not shared else len(shared)}')
    rings = _keyrings(paths)
    contents = squashfs_files(image, rings + [KIOSK_TEST_ENV], run)
    env = contents.get(KIOSK_TEST_ENV, b'')
    if env.strip():
        findings.append('system image: etc/thinclient/kiosk-test.env is not empty (a test setting)')
    lines.append(f'system image: kiosk-test.env {"empty" if not env.strip() else "NOT EMPTY"}')
    for ring in rings:
        got = fingerprints(contents.get(ring, b''), run)
        same = got == want
        lines.append(f'system image: {ring}: production keys: {"same" if same else "DIFFERENT"}')
        if not same:
            findings.append(f'system image: {ring} does not hold exactly the production keys')
    if not rings:
        findings.append('system image: no update keyring (an image without keys starts unverified)')

    with open(os.path.join(folder, 'initrd.img'), 'rb') as f:
        initrd = initrd_files(f.read(), run)
    ipaths = {_norm(p) for p in initrd}
    bad = _forbidden(ipaths)
    findings += [f'start-up image: {p} (a test part)' for p in bad]
    lines.append(f'start-up image: test add-on parts: {"none" if not bad else len(bad)}')
    irings = _keyrings(ipaths)
    for ring in irings:
        got = fingerprints(next(d for p, (m, d) in initrd.items() if _norm(p) == ring), run)
        same = got == want
        lines.append(f'start-up image: {ring}: production keys: {"same" if same else "DIFFERENT"}')
        if not same:
            findings.append(f'start-up image: {ring} does not hold exactly the production keys')
    if not irings:
        findings.append('start-up image: no update keyring (its image check would start the slot unverified)')

    for tar in ('install.tar', 'boot.tar'):
        with tarfile.open(os.path.join(folder, tar)) as t:
            names = [m.name for m in t.getmembers()]
        bad = [n for n in names if os.path.basename(n) == test_addon.ADDON_NAME or 'singletest' in n]
        findings += [f'{tar}: {n} (a test part)' for n in bad]
        lines.append(f'{tar}: test add-on files: {"none" if not bad else len(bad)}')
    return lines, findings


def record(folder, findings):
    return json.dumps({'result': 'clean' if not findings else 'refused', 'findings': findings,
                       'sha256': read_sums(sums(folder))}, indent=1, sort_keys=True) + '\n'


def verify_record(record_text, tested_text):
    try:
        rec = json.loads(record_text)
        tested = read_sums(tested_text)
    except (ValueError, json.JSONDecodeError) as e:
        return [f'not readable: {e}']
    findings = []
    if rec.get('result') != 'clean':
        findings.append('the scan record is not clean')
    if rec.get('sha256') != tested:
        findings.append('the scan record does not name exactly the tested set')
    return findings


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('sums')
    s.add_argument('folder')
    c = sub.add_parser('compare')
    c.add_argument('folder')
    c.add_argument('tested')
    k = sub.add_parser('scan')
    k.add_argument('folder')
    k.add_argument('--profile')
    k.add_argument('--production-keyring', action='append', default=[])
    k.add_argument('--allow', action='append', default=[])
    k.add_argument('--record')
    v = sub.add_parser('verify-record')
    v.add_argument('record')
    v.add_argument('tested')
    args = ap.parse_args(argv)
    try:
        if args.cmd == 'sums':
            sys.stdout.write(sums(args.folder))
            return 0
        if args.cmd == 'compare':
            with open(args.tested) as f:
                findings = compare(args.folder, f.read())
            for name in SIX:
                if not any(x.startswith(name + ':') for x in findings):
                    print(f'   {name}: same as the tested set')
            for x in findings:
                print(f'   REFUSED: {x}')
            print('tested set: same' if not findings else 'tested set: DIFFERENT (the release stops)')
            return 0 if not findings else 1
        if args.cmd == 'verify-record':
            with open(args.record) as f, open(args.tested) as g:
                findings = verify_record(f.read(), g.read())
            print('scan record: clean, for exactly the tested set' if not findings
                  else 'scan record: REFUSED: ' + '; '.join(findings))
            return 0 if not findings else 1
        production = profile_keyring(args.profile) if args.profile else b''
        for path in args.production_keyring:
            with open(path, 'rb') as f:
                production += f.read()
        for tool in ('unsquashfs', 'gpg'):
            if not shutil.which(tool):
                print(f'release_scan.py: {tool} is missing (the scan needs squashfs-tools, gpg and zstd)',
                      file=sys.stderr)
                return 2
        lines, findings = scan(args.folder, production, args.allow)
        for line in lines:
            print('   ' + line)
        for x in findings:
            print('   REFUSED: ' + x)
        print('cleanliness scan: clean' if not findings else 'cleanliness scan: REFUSED (the release stops)')
        if args.record:
            with open(args.record, 'w') as f:
                f.write(record(args.folder, findings))
        return 0 if not findings else 1
    except (OSError, ValueError, subprocess.CalledProcessError, tarfile.TarError) as e:
        print(f'release_scan.py: {e}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
