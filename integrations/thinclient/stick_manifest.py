#!/usr/bin/env python3
"""Write the signed list of files a stick fetches for an update (P166).

  stick_manifest.py --out DIR --version VERSION [--gpg-key KEYID]

Reads DIR/VERSION/{vmlinuz,initrd.img,filesystem.squashfs} (build.sh's output) and writes DIR/latest.json (version,
size and SHA-256 of each file) and, with --gpg-key, the detached signature DIR/latest.json.sig made by that key.
When DIR/VERSION/install.tar is there (build_stick.sh writes it; P218), the list also names it under "install", apart
from "files": a stick then refreshes its TC_INSTALL drive with the new version's install bundle once that version has
started well. Images before P218 check "files" only and ignore "install".
Publish DIR/latest.json, DIR/latest.json.sig and DIR/VERSION/ at the stick's update address (update_url). The
private key never enters this repository; the matching public keyring is the profile's update_keyring_b64.
"""
import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

FILES = ('vmlinuz', 'initrd.img', 'filesystem.squashfs')
INSTALL = 'install.tar'


def described(path):
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b''):
            digest.update(chunk)
    return {'size': path.stat().st_size, 'sha256': digest.hexdigest()}


def manifest(folder, version):
    files = {name: described(Path(folder) / version / name) for name in FILES}
    out = {'version': version, 'files': files}
    bundle = Path(folder) / version / INSTALL
    if bundle.is_file():
        out['install'] = {'name': INSTALL} | described(bundle)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--out', required=True)
    ap.add_argument('--version', required=True)
    ap.add_argument('--gpg-key')
    a = ap.parse_args(argv)
    out = Path(a.out)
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
