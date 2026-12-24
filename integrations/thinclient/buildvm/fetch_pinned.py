#!/usr/bin/env python3
"""Fetch one pinned download of the build VM's image (P279) and check it against builder-lock.json.

    fetch_pinned.py LOCK KEY DEST          KEY: a name under "downloads" (jdk17, jdk21, gradle, tailscale)

The file is written to DEST only when its size and SHA-256 are the lock's; otherwise nothing is left and the exit
code is 1. Used by customize_builder.sh while the image is built. Written with AI assistance (Claude Code).
"""
import hashlib
import json
import os
import re
import sys
import urllib.request

SHA256 = re.compile(r'^[0-9a-f]{64}$')


def entry(lock, key):
    """The lock's entry for KEY, checked: an https address, a size and a SHA-256. ValueError otherwise."""
    item = (lock.get('downloads') or {}).get(key)
    if not isinstance(item, dict):
        raise ValueError(f'{key}: not in the lock')
    if not str(item.get('url', '')).startswith('https://'):
        raise ValueError(f'{key}: the address is not https')
    if not isinstance(item.get('size'), int) or item['size'] <= 0:
        raise ValueError(f'{key}: no size')
    if not SHA256.match(str(item.get('sha256', ''))):
        raise ValueError(f'{key}: no SHA-256')
    return item


def matches(path, size, sha256):
    """True when the file at PATH has this size and SHA-256."""
    if os.path.getsize(path) != size:
        return False
    digest = hashlib.sha256()
    with open(path, 'rb') as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b''):
            digest.update(chunk)
    return digest.hexdigest() == sha256


def fetch(item, dest):
    temporary = dest + '.part'
    with urllib.request.urlopen(item['url'], timeout=120) as response, open(temporary, 'wb') as out:  # noqa: S310
        while True:
            chunk = response.read(1 << 20)
            if not chunk:
                break
            out.write(chunk)
    if not matches(temporary, item['size'], item['sha256']):
        os.unlink(temporary)
        return False
    os.replace(temporary, dest)
    return True


def main(argv):
    if len(argv) != 4:
        print(__doc__.strip().splitlines()[2].strip(), file=sys.stderr)
        return 2
    with open(argv[1], encoding='utf-8') as handle:
        lock = json.load(handle)
    try:
        item = entry(lock, argv[2])
    except ValueError as error:
        print(f'fetch_pinned: {error}', file=sys.stderr)
        return 2
    if not fetch(item, argv[3]):
        print(f"fetch_pinned: {argv[2]}: not the pinned file (size or SHA-256 differs); nothing kept", file=sys.stderr)
        return 1
    print(f"{item.get('name', argv[2])}: checked against the pinned size and SHA-256")
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
