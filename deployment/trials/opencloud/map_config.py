#!/usr/bin/env python3
"""Map an oCIS configuration (ocis.yaml) onto OpenCloud's key names (P126 trial).

    map_config.py <ocis.yaml> <fresh opencloud.yaml> <output opencloud.yaml>

Every key that exists in both files takes our oCIS value, so ids, mount ids and secrets stay the same
and the copied data keeps its identifiers. Keys only OpenCloud has keep the fresh value; keys only oCIS
has are dropped. The report names keys only, never values (owner's rule: never print secrets).
"""
import os
import sys

import yaml


def paths(tree, prefix=()):
    if isinstance(tree, dict):
        for key, value in tree.items():
            yield from paths(value, prefix + (key,))
    else:
        yield prefix


def get(tree, path):
    for key in path:
        if not isinstance(tree, dict) or key not in tree:
            return None, False
        tree = tree[key]
    return tree, True


def put(tree, path, value):
    for key in path[:-1]:
        tree = tree.setdefault(key, {})
    tree[path[-1]] = value


def main(ocis_file, fresh_file, out_file):
    with open(ocis_file, encoding='utf-8') as f:
        ocis = yaml.safe_load(f) or {}
    with open(fresh_file, encoding='utf-8') as f:
        fresh = yaml.safe_load(f) or {}
    mapped, kept = [], []
    for path in paths(fresh):
        value, found = get(ocis, path)
        if found:
            put(fresh, path, value)
            mapped.append('.'.join(path))
        else:
            kept.append('.'.join(path))
    # Services that oCIS did not have (sharing, auth_guest) get a fresh service account, but the auth
    # service that checks it keeps ours: give them the one every other service uses.
    ours, found = get(ocis, ('auth_service', 'service_account'))
    if found:
        for key, value in fresh.items():
            if isinstance(value, dict) and 'service_account' in value and (key, 'service_account') not in {
                    p[:2] for p in paths(ocis)}:
                value['service_account'] = dict(ours)
                kept = [k for k in kept if not k.startswith(f'{key}.service_account.')]
                mapped.append(f'{key}.service_account (from auth_service)')
    fresh_paths = {'.'.join(p) for p in paths(fresh)}
    dropped = sorted('.'.join(p) for p in paths(ocis) if '.'.join(p) not in fresh_paths)
    fd = os.open(out_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        yaml.safe_dump(fresh, f, default_flow_style=False, sort_keys=False)
    print(f'keys taken from oCIS: {len(mapped)}')
    print('keys only in OpenCloud (fresh value kept): ' + (', '.join(kept) or 'none'))
    print('keys only in oCIS (dropped): ' + (', '.join(dropped) or 'none'))


if __name__ == '__main__':
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    main(*sys.argv[1:])
