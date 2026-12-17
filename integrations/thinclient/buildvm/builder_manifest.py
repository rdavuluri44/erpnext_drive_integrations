#!/usr/bin/env python3
"""Write the signed list of the build VM's image files (P279), like stick_manifest.py for the thin client.

  builder_manifest.py --out DIR --version VERSION [--gpg-key KEYID]
  builder_manifest.py --out DIR --version VERSION --check LISTDIR

Reads DIR/VERSION/{vmlinuz,initrd.img,system.qcow2} (build_builder.sh's output) and writes DIR/latest.json
({"version", "files": {name: {"size", "sha256"}}}) and, with --gpg-key, its detached signature DIR/latest.json.sig.
Sign with the SAME key as the thin-client update list: a thin client checks it with its built-in update keyring.
Publish DIR/latest.json, DIR/latest.json.sig and DIR/VERSION/ at <update_url>/builder/. The private key never enters
this repository.

--check LISTDIR: compare DIR/VERSION's files with a list already made (LISTDIR/latest.json); 1 when one differs.
Written with AI assistance (Claude Code).
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from stick_manifest import described  # noqa: E402  (the same size and SHA-256 as the thin client's list)

FILES = ('vmlinuz', 'initrd.img', 'system.qcow2')
VERSION = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$')   # the thin client's own version rule


def manifest(folder, version):
    if not VERSION.match(version):
        raise ValueError(f'version {version!r}: letters, digits, dot, dash, underscore; at most 64')
    return {'version': version, 'files': {name: described(Path(folder) / version / name) for name in FILES}}


def differences(listed, folder, version):
    """What in FOLDER/VERSION differs from a list (its JSON): lines, empty when everything matches."""
    out = []
    if listed.get('version') != version:
        out.append(f"the list is for {listed.get('version')!r}, not {version!r}")
    files = listed.get('files') if isinstance(listed.get('files'), dict) else {}
    if set(files) != set(FILES):
        out.append('the list names ' + ', '.join(sorted(files)) + ', not ' + ', '.join(FILES))
    for name in FILES:
        entry = files.get(name)
        path = Path(folder) / version / name
        if not isinstance(entry, dict):
            continue
        if not path.is_file():
            out.append(f'{name} is missing')
            continue
        got = described(path)
        if (got['size'], got['sha256']) != (entry.get('size'), entry.get('sha256')):
            out.append(f'{name} is not the file the list names')
    return out


def check(folder, version, list_dir):
    try:
        listed = json.loads((Path(list_dir) / 'latest.json').read_text(encoding='utf-8'))
    except (OSError, ValueError) as error:
        print(f'list not read: {error}', file=sys.stderr)
        return 1
    problems = differences(listed if isinstance(listed, dict) else {}, folder, version)
    for line in problems:
        print(f'LIST MISMATCH: {line}', file=sys.stderr)
    if problems:
        return 1
    print('list: ' + ', '.join(FILES) + ' match')
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--out', required=True)
    ap.add_argument('--version', required=True)
    ap.add_argument('--gpg-key')
    ap.add_argument('--check', metavar='LISTDIR')
    a = ap.parse_args(argv)
    out = Path(a.out)
    if a.check:
        return check(out, a.version, a.check)
    target = out / 'latest.json'
    target.write_text(json.dumps(manifest(out, a.version), indent=2) + '\n', encoding='utf-8', newline='\n')
    if a.gpg_key:
        sig = out / 'latest.json.sig'
        sig.unlink(missing_ok=True)
        subprocess.run(['gpg', '--batch', '--yes', '--local-user', a.gpg_key, '--output', str(sig), '--detach-sign',
                        str(target)], check=True)
    print(f'wrote {target}' + (' and its signature' if a.gpg_key else ' (not signed)'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
