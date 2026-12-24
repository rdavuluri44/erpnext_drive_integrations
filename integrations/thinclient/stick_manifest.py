#!/usr/bin/env python3
"""Write the signed list of files a stick fetches for an update (P166).

  stick_manifest.py --out DIR --version VERSION [--gpg-key KEYID]
  stick_manifest.py --out DIR --version VERSION --check LISTDIR
  stick_manifest.py --out DIR --version VERSION --gpg-key KEYID --release --versions FILE
  stick_manifest.py --out DIR --version VERSION --check-short LISTDIR


Reads DIR/VERSION/{vmlinuz,initrd.img,filesystem.squashfs} (build.sh's output) and writes DIR/latest.json (version,
size and SHA-256 of each file) and, with --gpg-key, the detached signature DIR/latest.json.sig made by that key.
When DIR/VERSION/install.tar is there (build_stick.sh writes it; P218), the list also names it under "install", apart
from "files": a stick then refreshes its TC_INSTALL drive with the new version's install bundle once that version has
started well. Images before P218 check "files" only and ignore "install".
When DIR/VERSION/boot.tar is there (P222), the list names it under "boot": the stick's boot files as a set (shim, grub,
the menus); a stick or a desktop takes them once that version has started well. Images before P222 ignore it.
Delta updates (P240): the list also names the system image's piece index, DIR/VERSION/filesystem.squashfs.chunks,
under "chunks", when the index is there and is for this very image. main() writes the index first (tcchunks.py; skip
it with --no-chunks); a stick or desktop from P240 on then fetches only the pieces of the new image its running image
lacks, as byte ranges of the full image. Images before P240 ignore "chunks" and fetch the full files, as before.
Publish DIR/latest.json, DIR/latest.json.sig and DIR/VERSION/ at the stick's update address (update_url). The
private key never enters this repository; the matching public keyring is the profile's update_keyring_b64.

The list also carries the version's short number under "short" (P296 follow-up, owner 20 December 2026: the start
menu shows v1.N): v1.N when VERSION is in versions.txt (the release step adds it first: tcshort.py add), else
"v1.N test". Covered by the signature; images from before ignore it.

--release and --check-short (owner, 21 December 2026: "the version-name fix: in next build"; the list of
20261220-02b4f65 was signed before its line was in versions.txt, so every PC showed "v1.13 test"):
  --release        a production list: refused, nothing written, unless VERSION has its published number in the list of
                   published updates (--versions; the release step adds it first with tcshort.py add);
  --check-short    a signed list already made (LISTDIR/latest.json): refused unless it is for VERSION and carries a
                   published short number ("v1.N", never "v1.N test"); with --versions, the number that list gives.
                   The release script runs it after signing, on the release stick's list and before publishing.

--check LISTDIR (P250, owner 14 December 2026): compare DIR/VERSION's files with a signed list already made
(LISTDIR/latest.json) and fail when one differs: the version, each of the three system files, install.tar and boot.tar
(each must be named by the list), and the piece index when the list names it. build_stick.sh --signed-list runs it
after it has written install.tar and boot.tar again, so a release stick never carries an install bundle or boot set
the update's list does not name (the release of 14 December 2026 checked this with a separate script).
"""
import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / 'rootfs/usr/local/lib/thinclient'))
import tcchunks  # noqa: E402  (P240: the same cut the thin client makes)
import tcshort  # noqa: E402  (P296 follow-up: the short number, v1.N)

FILES = ('vmlinuz', 'initrd.img', 'filesystem.squashfs')
INSTALL = 'install.tar'
BOOT = 'boot.tar'


def described(path):
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b''):
            digest.update(chunk)
    return {'size': path.stat().st_size, 'sha256': digest.hexdigest()}


def manifest(folder, version, versions=None):
    files = {name: described(Path(folder) / version / name) for name in FILES}
    out = {'version': version, 'files': files}
    bundle = Path(folder) / version / INSTALL
    if bundle.is_file():
        out['install'] = {'name': INSTALL} | described(bundle)
    boot = Path(folder) / version / BOOT
    if boot.is_file():
        out['boot'] = {'name': BOOT} | described(boot)
    index = Path(folder) / version / tcchunks.INDEX_NAME
    if index.is_file() and index_matches(index, files['filesystem.squashfs']):
        out['chunks'] = {'name': tcchunks.INDEX_NAME} | described(index)   # no "version" key here: tc-verify-slot
    out[tcshort.KEY] = tcshort.for_build(version, tcshort.load(versions or tcshort.REPOSITORY))
    return out


def release_short(version, versions=None):
    """--release: VERSION's published number from the list, or '' when it has none (the list would say "v1.N test")."""
    return tcshort.listed(version, tcshort.load(versions or tcshort.REPOSITORY))


def short_problems(listed, version, versions=None):
    """--check-short: what is wrong with a signed list's short number ([] when nothing)."""
    if not isinstance(listed, dict):
        return ['the list is not a JSON object']
    if listed.get('version') != version:
        return [f'the list is for {listed.get("version")!r}, not {version}']
    short = listed.get(tcshort.KEY)
    if not isinstance(short, str) or not short:
        return ['the list carries no "short"']
    if not tcshort.valid(short) or short.endswith(tcshort.TEST):
        return [f'"short" is {short!r}, not a published number v1.N']
    if versions is not None:
        want = release_short(version, versions)
        if short != want:
            return [f'"short" is {short}, the list of published updates says {want or "nothing"}']
    return []


def check_short(list_dir, version, versions=None):
    """0 when LIST_DIR/latest.json carries VERSION's published short number, else 1 (the reason printed)."""
    try:
        listed = json.loads((Path(list_dir) / 'latest.json').read_text(encoding='utf-8'))
    except (OSError, ValueError) as error:
        print(f'signed list not read: {error}', file=sys.stderr)
        return 1
    problems = short_problems(listed, version, versions)
    for line in problems:
        print(f'SHORT NUMBER REFUSED: {line}', file=sys.stderr)
    if problems:
        return 1
    print(f'signed list: {version} is {listed[tcshort.KEY]}')
    return 0


def differences(listed, folder, version):
    """What in FOLDER/VERSION differs from a signed list (its JSON): a list of lines, empty when everything matches."""
    out = []
    if listed.get('version') != version:
        out.append(f"the list is for {listed.get('version')!r}, not {version!r}")
    base = Path(folder) / version
    wanted = [(name, (listed.get('files') or {}).get(name)) for name in FILES]
    for key, name in (('install', INSTALL), ('boot', BOOT), ('chunks', tcchunks.INDEX_NAME)):
        entry = listed.get(key)
        if entry is None and key == 'chunks':
            continue   # a list without the piece index: updates fetch the full image (P240)
        if not isinstance(entry, dict) or entry.get('name') != name:
            out.append(f'the list does not name {name} (under "{key}")')
            continue
        wanted.append((name, entry))
    for name, entry in wanted:
        if not isinstance(entry, dict):
            out.append(f'the list does not name {name}')
            continue
        path = base / name
        if not path.is_file():
            out.append(f'{name} is missing from {base}')
            continue
        got = described(path)
        if (got['size'], got['sha256']) != (entry.get('size'), entry.get('sha256')):
            out.append(f'{name} is not the file the list names (sha256 {got["sha256"][:16]}..., the list '
                       f'{str(entry.get("sha256"))[:16]}...)')
    return out


def check(folder, version, list_dir):
    """P250: 0 when FOLDER/VERSION matches LIST_DIR/latest.json, else 1 (each difference printed)."""
    try:
        listed = json.loads((Path(list_dir) / 'latest.json').read_text(encoding='utf-8'))
    except (OSError, ValueError) as error:
        print(f'signed list not read: {error}', file=sys.stderr)
        return 1
    problems = differences(listed if isinstance(listed, dict) else {}, folder, version)
    for line in problems:
        print(f'SIGNED LIST MISMATCH: {line}', file=sys.stderr)
    if problems:
        return 1
    names = list(FILES) + [INSTALL, BOOT] + ([tcchunks.INDEX_NAME] if listed.get('chunks') else [])
    print('signed list: ' + ', '.join(names) + ' match')
    return 0


def index_matches(index, image):
    """True when the piece index is readable and is for the image described (size and SHA-256): an index left from
    another build of the same version is never signed."""
    try:
        got = tcchunks.read_index(index.read_text(encoding='ascii'))
    except (OSError, UnicodeDecodeError, ValueError):
        return False
    return got['size'] == image['size'] and got['sha256'] == image['sha256']


def write_index(folder, version):
    """Write VERSION/filesystem.squashfs.chunks for the version's image (P240); False when its compressor carries no
    marker (the update stays a full download). An earlier index is replaced."""
    image = Path(folder) / version / 'filesystem.squashfs'
    target = image.parent / tcchunks.INDEX_NAME
    text = tcchunks.make_index(str(image))
    target.unlink(missing_ok=True)
    if text is None:
        return False
    temporary = target.with_name(target.name + '.new')
    temporary.write_text(text, encoding='ascii', newline='\n')
    temporary.replace(target)
    return True


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--out', required=True)
    ap.add_argument('--version', required=True)
    ap.add_argument('--gpg-key')
    ap.add_argument('--no-chunks', action='store_true', help='do not write the piece index (P240): full updates only')
    ap.add_argument('--versions', help='the list of published updates (default: versions.txt beside this script)')
    ap.add_argument('--check', metavar='LISTDIR', help='compare the build with this signed list; write nothing (P250)')
    ap.add_argument('--release', action='store_true',
                    help='a production list: refused unless VERSION is in the list of published updates')
    ap.add_argument('--check-short', metavar='LISTDIR',
                    help='refuse a signed list without a published short number for VERSION; write nothing')
    a = ap.parse_args(argv)
    out = Path(a.out)
    if a.check_short:
        return check_short(a.check_short, a.version, a.versions)
    if a.check:
        return check(out, a.version, a.check)
    if a.release and not release_short(a.version, a.versions):
        print(f'REFUSED: {a.version} is not in the list of published updates '
              f'({a.versions or tcshort.REPOSITORY}); add it first: tcshort.py add {a.version} --list FILE',
              file=sys.stderr)
        return 1
    if not a.no_chunks and not write_index(out, a.version):
        print('no piece index: the system image is not compressed with zstd or xz; updates fetch the full image')
    target = out / 'latest.json'
    target.write_text(json.dumps(manifest(out, a.version, a.versions), indent=2) + '\n', encoding='utf-8', newline='\n')
    if a.gpg_key:
        sig = out / 'latest.json.sig'
        sig.unlink(missing_ok=True)
        subprocess.run(['gpg', '--batch', '--yes', '--local-user', a.gpg_key, '--output', str(sig), '--detach-sign',
                        str(target)], check=True)
    print(f'wrote {target}' + (' and its signature' if a.gpg_key else ' (not signed)'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
