#!/usr/bin/env python3
"""Build once, release what was tested (P306): record an ERP image's digest when it is built, refuse any other.

`record` runs right after an ERP image is built and checked (the test site's build, or the production preparation).
It writes a small JSON file: the image name, its image ID (the sha256 digest of the image's configuration, which
`docker save` / `docker load` keep unchanged), the commit, the site, the time, and the base (core) image's ID.

`verify` runs in the release step, before any role is switched to the image. It refuses (exit 1, a line starting
"REFUSED:") when the image's ID differs from the recorded one, when its revision label is not the recorded commit,
or when the record is missing or unreadable. Nothing is skipped silently: a missing image counts as a refusal.

With `--tested RECORD` it also refuses unless the tested record (site "test") names the same commit (or a commit
with the same files, when both records hold the git tree: tested on the branch, released from main) and Dockerfile.
The test-site image and the production image cannot have the same digest today: each is built from its own site's
render (host names, branding and public client identifiers are written into the image) on its own core image.
Until the image is site-neutral, the production image is built once in the preparation, recorded there, and the
window refuses any other; `--tested` ties it to the commit that was tested.

    erp_image_record.py record --image TAG --commit SHA --site test|production --output FILE [--base TAG]
                               [--dockerfile PATH] [--source CHECKOUT]
    erp_image_record.py verify --image TAG --record FILE [--tested FILE]

Prints no secret values (image names, IDs, commits and times only).
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

SITES = ('test', 'production')
LABEL = 'org.opencontainers.image.revision'


class Refused(Exception):
    pass


def docker_inspect(image):
    """The image's ID and labels, or None when it is not on this host."""
    result = subprocess.run(['docker', 'image', 'inspect', '--format', '{{json .}}', image],
                            capture_output=True, text=True)
    if result.returncode:
        return None
    data = json.loads(result.stdout)
    return {'id': data['Id'], 'labels': (data.get('Config') or {}).get('Labels') or {}}


def _commit(value):
    if not re.fullmatch(r'[0-9a-f]{40}', value or ''):
        raise Refused('the commit must be a full 40-character hash')
    return value


def _file_sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest() if path else None


def git_tree(source, commit):
    """The tree (the files) of COMMIT in the checkout SOURCE."""
    return subprocess.check_output(['git', '-C', str(source), 'rev-parse', commit + '^{tree}'], text=True).strip()


def record(image, commit, site, output, base=None, dockerfile=None, source=None, inspect=None, now=None, tree=None):
    inspect = inspect or docker_inspect
    _commit(commit)
    if site not in SITES:
        raise Refused('site must be test or production')
    found = inspect(image)
    if not found:
        raise Refused('image not on this host: ' + image)
    if found['labels'].get(LABEL) != commit:
        raise Refused(f'image revision label is {found["labels"].get(LABEL)!r}, not {commit}')
    entry = {'image': image, 'image_id': found['id'], 'commit': commit, 'site': site,
             'recorded_at': (now or datetime.now(timezone.utc)).strftime('%Y-%m-%dT%H:%M:%SZ')}
    if base:
        core = inspect(base)
        if not core:
            raise Refused('base image not on this host: ' + base)
        entry.update(base=base, base_id=core['id'])
    if dockerfile:
        entry['dockerfile_sha256'] = _file_sha256(dockerfile)
    if source:
        entry['tree'] = (tree or git_tree)(source, commit)
    output = Path(output)
    if output.exists():
        # Build once: a record is never overwritten by a different image.
        old = load(output)
        if old.get('image_id') != entry['image_id']:
            raise Refused(f'{output} already records another image ({old.get("image_id", "?")[:19]})')
        return old
    fd = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    with os.fdopen(fd, 'w') as handle:
        handle.write(json.dumps(entry, indent=2) + '\n')
    return entry


def load(path):
    try:
        entry = json.loads(Path(path).read_text())
    except (OSError, ValueError) as error:
        raise Refused(f'record {path} missing or unreadable ({type(error).__name__})')
    for key in ('image_id', 'commit', 'site'):
        if not entry.get(key):
            raise Refused(f'record {path} has no {key}')
    return entry


def verify(image, record_path, tested_path=None, inspect=None):
    inspect = inspect or docker_inspect
    entry = load(record_path)
    found = inspect(image)
    if not found:
        raise Refused('image not on this host: ' + image)
    if found['id'] != entry['image_id']:
        raise Refused(f'image {image} is {found["id"][:19]}, the recorded one is {entry["image_id"][:19]}')
    if found['labels'].get(LABEL) != entry['commit']:
        raise Refused(f'image revision label is {found["labels"].get(LABEL)!r}, recorded commit {entry["commit"]}')
    if tested_path:
        tested = load(tested_path)
        if tested['site'] != 'test':
            raise Refused('the tested record is not from the test site')
        # Tested on the branch, released from main: the same files (git tree) count as the same commit.
        same_files = tested.get('tree') and tested.get('tree') == entry.get('tree')
        if tested['commit'] != entry['commit'] and not same_files:
            raise Refused(f'tested commit {tested["commit"]} differs from the release commit {entry["commit"]}')
        if tested.get('dockerfile_sha256') != entry.get('dockerfile_sha256'):
            raise Refused('the tested image was built from another Dockerfile')
    return entry


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = p.add_subparsers(dest='command', required=True)
    r = sub.add_parser('record')
    r.add_argument('--image', required=True)
    r.add_argument('--commit', required=True)
    r.add_argument('--site', required=True, choices=SITES)
    r.add_argument('--output', required=True)
    r.add_argument('--base')
    r.add_argument('--dockerfile')
    r.add_argument('--source', help='checkout holding the commit, to record its tree')
    v = sub.add_parser('verify')
    v.add_argument('--image', required=True)
    v.add_argument('--record', required=True)
    v.add_argument('--tested')
    a = p.parse_args(argv)
    try:
        if a.command == 'record':
            entry = record(a.image, a.commit, a.site, a.output, a.base, a.dockerfile, a.source)
            print(f'recorded {entry["image"]} {entry["image_id"][:19]} commit {entry["commit"][:8]} ({entry["site"]})')
        else:
            entry = verify(a.image, a.record, a.tested)
            print(f'image is the recorded one: {entry["image_id"][:19]} commit {entry["commit"][:8]}'
                  + (' (commit and Dockerfile as tested)' if a.tested else ''))
    except Refused as error:
        print('REFUSED: ' + str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
