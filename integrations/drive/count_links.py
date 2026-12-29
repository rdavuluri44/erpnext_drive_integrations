#!/usr/bin/env python3
"""How many of Drive's own links exist: numbers only, no names, no addresses. Reads, changes nothing.

    count_links.py <Drive's data folder>      (the folder mounted at /var/lib/ocis)

ownCloud Infinite Scale keeps all links in one record, publicshares.json, whose newest copy lies among the blobs of its metadata
store. A link without any permission works for signed-in colleagues only ("internal"); every other opens for whoever has it.

Written with AI assistance (Claude Code).
"""
import json
import pathlib
import sys
import time


def links(data):
    """The newest record of links, or None when there is none."""
    found = []
    for path in (pathlib.Path(data) / 'storage' / 'metadata').rglob('*'):
        if '/blobs/' not in path.as_posix() or not path.is_file():
            continue
        try:
            rows = json.loads(path.read_bytes())
        except ValueError:
            continue
        if isinstance(rows, dict) and rows and all(isinstance(r, dict) and {'share', 'password'} <= set(r) for r in rows.values()):
            found.append((path.stat().st_mtime_ns, [json.loads(r['share']) for r in rows.values()]))
    return max(found, key=lambda one: one[0])[1] if found else None


def count(rows, now):
    def field(row, name):
        """The record's names come as password_protected or passwordProtected."""
        first, *rest = name.split('_')
        return row.get(name, row.get(first + ''.join(w.title() for w in rest)))

    out = dict.fromkeys(('internal', 'public', 'public_can_write', 'public_without_password', 'public_without_end', 'public_ended'), 0)
    for row in rows:
        may = {k for k, v in ((row.get('permissions') or {}).get('permissions') or {}).items() if v}
        if not may:
            out['internal'] += 1
            continue
        ends = int((row.get('expiration') or {}).get('seconds') or 0)
        out['public'] += 1
        out['public_can_write'] += bool(may & {'initiate_file_upload', 'initiateFileUpload'})
        out['public_without_password'] += not field(row, 'password_protected')
        out['public_without_end'] += not ends
        out['public_ended'] += bool(ends and ends < now)
    return out


if __name__ == '__main__':
    record = links(sys.argv[1])
    print('no record of links found' if record is None else json.dumps(count(record, time.time())))
