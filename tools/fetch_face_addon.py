#!/usr/bin/env python3
"""Fetch the phone add-on (P135: the face part and the optional voice) into the folder the server serves it from,
refusing any file whose SHA-256 differs from its pin, and write the manifest the server answers.

    python3 tools/fetch_face_addon.py --output sites/<site>/private/face-addon --local <our copy of the files built by us>

Reads `deployment/face-models.json`: every file marked `phone` in `sources` and every file in `phone_sources`, each
from its publisher at an exact revision (Hugging Face at a commit, GitHub at a commit, MediaPipe's versioned model
URL). The files built by us (`built_by_us`) have no publisher: they are copied from `--local` (our own copy, kept
privately as the "own copy of every upstream" rule asks) or, for an entry with `repository_copy` (the two MiniFASNet
LiteRT files), from that path in this repository, and checked against the same checksums. Without either they are
left out and the manifest does not list them. `manifest.json` is generated from the pins, never written by
hand; the server (custom_hr/face_phone.py) lists only files that exist and match it.
"""
import argparse
import hashlib
import json
import shutil
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PINS = ROOT / 'deployment' / 'face-models.json'


def phone_files(pins):
    """[(source, file)] of the add-on, in a fixed order: the server's sources first, then the phone's."""
    out = []
    for source in pins.get('sources') or []:
        out += [(source, f) for f in source['files'] if f.get('phone')]
    for source in pins.get('phone_sources') or []:
        out += [(source, f) for f in source['files']]
    return out


def version(source, item):
    if source.get('built_by_us'):
        return 'ours-' + item['sha256'][:12]
    return source.get('model_version') or source.get('release') or str(source['commit'])[:12]


def manifest(pins):
    return {'files': [{'name': f['target'], 'kind': f['phone']['kind'], 'version': version(s, f), 'sha256': f['sha256'],
                       'size': f.get('size'), 'required': bool(f['phone'].get('required')), 'licence': f['licence']}
                      for s, f in phone_files(pins)],
            'model_id': pins.get('model_id')}


def download(url, target):
    request = urllib.request.Request(url, headers={'User-Agent': 'fetch-face-addon'})
    digest = hashlib.sha256()
    with urllib.request.urlopen(request, timeout=600) as response, open(target, 'wb') as handle:
        for block in iter(lambda: response.read(1 << 20), b''):
            digest.update(block)
            handle.write(block)
    return digest.hexdigest()


def sha256_of(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as handle:
        for block in iter(lambda: handle.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def fetch(output, pins=None, local=None, get=download):
    pins = pins or json.loads(PINS.read_text(encoding='utf-8'))
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    listed = manifest(pins)
    present = []
    for source, item in phone_files(pins):
        target = output / item['target']
        partial = target.with_name(target.name + '.part')
        if target.is_file() and sha256_of(target) == item['sha256']:
            present.append(item['target'])
            continue
        if source.get('built_by_us'):
            # Our own copy first; else, for a file kept in this repository, that copy (P135: the MiniFASNet LiteRT
            # files, built by us on 1 December 2026). Either way the same checksum decides.
            copy = Path(local) / item['target'] if local else None
            if not (copy and copy.is_file()) and item.get('repository_copy'):
                copy = ROOT / item['repository_copy']
            if not (copy and copy.is_file()):
                print(f"left out (built by us, no --local copy): {item['target']}", file=sys.stderr)
                continue
            shutil.copyfile(copy, partial)
            digest = sha256_of(partial)
        else:
            digest = get(item['url'], partial)
        if digest != item['sha256']:
            partial.unlink(missing_ok=True)
            raise RuntimeError(f"{item['target']}: checksum {digest} differs from the pin {item['sha256']}")
        partial.replace(target)
        present.append(item['target'])
    listed['files'] = [f for f in listed['files'] if f['name'] in present]
    (output / 'manifest.json').write_text(json.dumps(listed, indent=2) + '\n', encoding='utf-8')
    return output, present


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Fetch the pinned phone add-on files (P135).')
    parser.add_argument('--output', required=True)
    parser.add_argument('--local', help='our own copy of the files built by us')
    parser.add_argument('--pins', default=str(PINS))
    args = parser.parse_args()
    try:
        folder, files = fetch(args.output, json.loads(Path(args.pins).read_text(encoding='utf-8')), args.local)
        print(f'{len(files)} add-on files in {folder}')
    except Exception as error:
        print('add-on refused: ' + str(error), file=sys.stderr)
        sys.exit(1)
