#!/usr/bin/env python3
"""The browser extensions an administrator may approve (P306; owner, 20 December 2026: "Browser Extensions also added
as per approved list. Lets start with Bitwarden"). Each is our kept copy of the publisher's release, pinned in
extensions-lock.json by version, size and SHA-256 (the publisher's own published digest), and written into the image
unpacked, with its licence texts and a notice:

    extensions.py build --dest DIR                  fetch, check and unpack into DIR/<name>/ (the build)
    extensions.py build --dest DIR --from FOLDER    the same from files already downloaded (FOLDER/<file name>)
    extensions.py check                             the lock agrees with the image's list (tcsettings.EXTENSIONS)

Only the lock's extensions are shipped, and the signed settings may approve only these (tcsettings.extension_errors).
Written with AI assistance (Claude).
"""
import argparse
import hashlib
import io
import json
import os
import sys
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

HERE = Path(__file__).resolve().parent
LOCK = HERE / 'extensions-lock.json'
# The licences an extension we ship may carry: open source, commercial use and our branding allowed
# (docs/open-source.json's policy). The licence file itself is read when a pin changes (docs/decisions.md).
LICENCES = {'GPL-3.0', 'GPL-3.0-only', 'GPL-3.0-or-later', 'MIT', 'Apache-2.0', 'MPL-2.0', 'BSD-3-Clause'}
MAX_BYTES = 128 * 1024 * 1024
MAX_FILES = 5000

sys.path.insert(0, str(HERE / 'rootfs/usr/local/lib/thinclient'))


def load_lock(path=LOCK):
    lock = json.loads(Path(path).read_text(encoding='utf-8'))
    problems = []
    for name, e in (lock.get('extensions') or {}).items():
        if not isinstance(e.get('commit'), str) or len(e['commit']) != 40:
            problems.append(f'{name}: commit: the full 40-character commit')
        if e.get('licence') not in LICENCES:
            problems.append(f"{name}: licence {e.get('licence')!r} is not one we accept")
        for part in [e.get('package') or {}, e.get('source') or {}] + list(e.get('licence_files') or []):
            if not str(part.get('url', '')).startswith('https://'):
                problems.append(f'{name}: every file needs its https:// address')
            if not isinstance(part.get('sha256'), str) or len(part['sha256']) != 64:
                problems.append(f"{name}: {part.get('url')}: sha256")
        if not e.get('licence_files'):
            problems.append(f'{name}: the licence texts are missing')
    if not lock.get('extensions'):
        problems.append('extensions: none')
    if problems:
        raise SystemExit('extensions-lock.json: ' + '; '.join(problems))
    return lock


def fetch(url, source=None):
    if source:
        return (Path(source) / url.rsplit('/', 1)[-1]).read_bytes()
    with urllib.request.urlopen(url, timeout=300) as answer:
        data = answer.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise SystemExit(f'{url}: larger than {MAX_BYTES} bytes')
    return data


def checked(part, source=None):
    data = fetch(part['url'], source)
    got = hashlib.sha256(data).hexdigest()
    if got != part['sha256']:
        raise SystemExit(f"{part['url']}: SHA-256 {got} is not the pinned {part['sha256']}")
    if 'size' in part and len(data) != part['size']:
        raise SystemExit(f"{part['url']}: {len(data)} bytes, not the pinned {part['size']}")
    return data


def unpack(data, dest, version):
    """The package's files under dest, refusing any name that leaves it; its manifest must say the pinned version
    and carry no update address (an extension we ship never updates itself)."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = z.namelist()
        if len(names) > MAX_FILES:
            raise SystemExit(f'{len(names)} files in the package, more than {MAX_FILES}')
        for n in names:
            p = PurePosixPath(n)
            if p.is_absolute() or '..' in p.parts or '\\' in n:
                raise SystemExit(f'{n}: a file name that leaves the folder')
        manifest = json.loads(z.read('manifest.json'))
        if manifest.get('version') != version:
            raise SystemExit(f"manifest.json says version {manifest.get('version')}, the lock {version}")
        if manifest.get('update_url'):
            raise SystemExit('manifest.json has an update address')
        dest.mkdir(parents=True, exist_ok=True)
        for info in z.infolist():
            target = dest / info.filename
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(z.read(info))
            os.chmod(target, 0o644)
    for folder in [dest] + [p for p in dest.rglob('*') if p.is_dir()]:
        os.chmod(folder, 0o755)
    return manifest


def build(dest, lock, source=None):
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    for name, e in lock['extensions'].items():
        folder = dest / name
        unpack(checked(e['package'], source), folder, e['version'])
        notice = [f"{e['name']} {e['version']}, {e['licence']}.",
                  f"From {e['repository']} release {e['tag']} (commit {e['commit']}): {e['package']['url']}",
                  f"SHA-256 {e['package']['sha256']}, checked at the build. Unchanged.",
                  f"Its source: {e['source']['url']} (SHA-256 {e['source']['sha256']}); our kept copy of both is in "
                  'the upstream copies (tools/upstream_copies.py).', '']
        for lf in e['licence_files']:
            (folder / lf['name']).write_bytes(checked(lf, source))
            os.chmod(folder / lf['name'], 0o644)
            notice.append(f"{lf['name']}: {lf['url']}")
        (folder / 'THINCLIENT-NOTICE.txt').write_text('\n'.join(notice) + '\n', encoding='utf-8', newline='\n')
        os.chmod(folder / 'THINCLIENT-NOTICE.txt', 0o644)
        print(f"extension {name} {e['version']}: package and licence texts checked")


def check(lock):
    import tcsettings
    if set(lock['extensions']) != set(tcsettings.EXTENSIONS):
        raise SystemExit('extensions-lock.json and tcsettings.EXTENSIONS name different extensions')
    print('extensions: the lock and the image agree')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest='command', required=True)
    b = sub.add_parser('build')
    b.add_argument('--dest', required=True)
    b.add_argument('--from', dest='source')
    sub.add_parser('check')
    args = parser.parse_args(argv)
    lock = load_lock()
    if args.command == 'build':
        build(args.dest, lock, args.source)
    else:
        check(lock)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
