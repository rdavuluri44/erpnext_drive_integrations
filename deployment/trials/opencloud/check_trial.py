#!/usr/bin/env python3
"""Checks for the OpenCloud trial (P126): does our oCIS data read the same under OpenCloud?

Run as root on the test VM, from a checkout of the deployed commit:

    check_trial.py --root <trial-root> --base http://<bind-address>:19200 [--restart-check]

It compares, space by space, what is on disk in the copied oCIS data (spaces, files, folders,
versions, deleted items, members) with what OpenCloud answers over Graph and WebDAV, reads a sample of
files back and compares their checksum, and checks the editor registration (with --restart-check also
after a restart of the main container alone). App tokens are made with `opencloud auth-app create`
inside the trial container, for one hour, and are never printed. Spaces and people are named by a short
hash only, so the report carries no names.
"""
import argparse
import base64
import hashlib
import json
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'tools'))
from cripple_snapshot import split_id, unpack  # noqa: E402  (our oCIS metadata reader)

PREFIX = 'user.ocis.'
CONTAINER = 'opencloud-trial'
PROPFIND = (b'<?xml version="1.0"?><d:propfind xmlns:d="DAV:" xmlns:oc="http://owncloud.org/ns">'
            b'<d:prop><oc:fileid/><d:resourcetype/><oc:checksums/><oc:tags/></d:prop></d:propfind>')


def label(text):
    return hashlib.sha256(text.encode()).hexdigest()[:8]


def text(value):
    return value.decode() if isinstance(value, bytes) else ('' if value is None else str(value))


# ------------------------------------------------------------------ what is on disk
def disk_inventory(data_root):
    spaces = {}
    for space_dir in sorted((data_root / 'storage/users/spaces').glob('*/*')):
        space_id = space_dir.parent.name + space_dir.name
        nodes = space_dir / 'nodes'
        files, folders, orphans, tagged, revisions, sha1 = 0, 0, 0, 0, {}, {}
        metas = {}
        for mpk in [p for p in nodes.rglob('*.mpk') if not p.is_symlink()]:
            base = mpk.name[:-4]
            if '.T.' in base or '.REV.' in base:
                continue
            metas[''.join(mpk.relative_to(nodes).parts)[:-4]] = unpack(mpk.read_bytes())
        root_meta = metas.pop(space_id, {})

        def reachable(node_id, seen=()):
            # A node counts only if its parents lead to the space root (oCIS does not show orphans either).
            parent = text(metas.get(node_id, {}).get(PREFIX + 'parentid'))
            if parent == space_id:
                return True
            return parent in metas and parent not in seen and reachable(parent, seen + (node_id,))

        for node_id, meta in metas.items():
            if not reachable(node_id):
                orphans += 1
                continue
            kind = text(meta.get(PREFIX + 'type'))
            if kind == '1':
                files += 1
                tagged += bool(text(meta.get(PREFIX + 'md.tags')))
                if PREFIX + 'cs.sha1' in meta:
                    sha1[node_id] = meta[PREFIX + 'cs.sha1'].hex() if isinstance(meta[PREFIX + 'cs.sha1'], bytes) else ''
            elif kind == '2':
                folders += 1
        # A version is its blob file; its .mpk metadata and .mlock lock file lie beside it.
        for rev in [p for p in nodes.rglob('*.REV.*') if not p.is_symlink() and not p.name.endswith(('.mpk', '.mlock'))]:
            node_id = ''.join(rev.relative_to(nodes).parts).split('.REV.')[0]
            revisions[node_id] = revisions.get(node_id, 0) + 1
        trash_dir = space_dir / 'trash'
        trashed = len([p for p in trash_dir.rglob('*') if p.is_symlink()]) if trash_dir.is_dir() else 0
        grants = len([k for k in root_meta if k.startswith(PREFIX + 'grant.')])
        spaces[space_id] = {
            'type': text(root_meta.get(PREFIX + 'space.type')) or ('personal' if text(root_meta.get(PREFIX + 'space.alias')).startswith('personal/') else 'project'),
            'files': files, 'folders': folders, 'revisions': revisions, 'sha1': sha1,
            'trashed': trashed, 'grants': grants, 'orphans': orphans, 'tagged': tagged,
        }
    return spaces


# ------------------------------------------------------------------ what OpenCloud says
class Client:
    def __init__(self, base, user, token):
        self.base = base.rstrip('/')
        self.auth = 'Basic ' + base64.b64encode(f'{user}:{token}'.encode()).decode()

    def call(self, method, path, body=None, headers=None):
        req = urllib.request.Request(self.base + path, data=body, method=method)
        req.add_header('Authorization', self.auth)
        for key, value in (headers or {}).items():
            req.add_header(key, value)
        try:
            with urllib.request.urlopen(req, timeout=60) as res:
                return res.status, res.read()
        except urllib.error.HTTPError as err:
            return err.code, err.read()

    def json(self, path):
        status, body = self.call('GET', path)
        return status, (json.loads(body) if status == 200 and body else {})

    def propfind(self, path, depth='1'):
        status, body = self.call('PROPFIND', path, PROPFIND, {'Depth': depth, 'Content-Type': 'application/xml'})
        if status != 207:
            return status, []
        entries = []
        for response in ET.fromstring(body).iter('{DAV:}response'):
            href = response.findtext('{DAV:}href') or ''
            fileid = next((e.text for e in response.iter() if e.tag.endswith('}fileid')), '') or ''
            is_dir = any(e.tag == '{DAV:}collection' for e in response.iter())
            sums = ' '.join(e.text or '' for e in response.iter() if e.tag.endswith('}checksum'))
            tags = next((e.text for e in response.iter() if e.tag.endswith('}tags')), '') or ''
            entries.append({'href': href, 'fileid': fileid, 'dir': is_dir, 'sums': sums, 'tags': tags})
        return status, entries


def token_for(user):
    out = subprocess.run(['docker', 'exec', CONTAINER, 'opencloud', 'auth-app', 'create',
                          f'--user-name={user}', '--expiration=1h'], capture_output=True, text=True)
    # The token is the rest of its own line (" token: ..."); it may contain spaces.
    found = re.findall(r'^ token: (.+?)\s*$', out.stdout, re.MULTILINE)
    if not found:
        raise RuntimeError(f'no app token for user {label(user)}: {out.stderr.strip()[:200]}')
    return found[-1]


def walk(client, drive_id):
    files, folders, ids = 0, 0, {}
    pending = [f'/dav/spaces/{drive_id}/']
    while pending:
        path = pending.pop()
        status, entries = client.propfind(path)
        if status != 207:
            raise RuntimeError(f'PROPFIND {status}')
        for entry in entries[1:]:
            node = entry['fileid'].split('!')[-1]
            if entry['dir']:
                folders += 1
                pending.append(urllib.parse.urlparse(entry['href']).path)
            else:
                files += 1
                ids[node] = entry
    return files, folders, ids


def check_space(client, drive, disk, report):
    space_id = drive['id'].split('$')[-1]
    row = {'space': label(space_id), 'type': drive.get('driveType')}
    files, folders, ids = walk(client, drive['id'])
    row['files'] = f'{files} (disk {disk["files"]}; orphans on disk, not shown by oCIS either: {disk["orphans"]})'
    row['tagged_files'] = f'{len([e for e in ids.values() if e["tags"]])} (disk {disk["tagged"]})'
    row['folders'] = f'{folders} (disk {disk["folders"]})'
    # The same node ids: a file's id on disk is the id OpenCloud gives it (links and records keep working).
    row['disk_files_not_found_by_id'] = len([n for n in disk['sha1'] if n not in ids])
    versions_ok, versions_checked = 0, 0
    for node, count in sorted(disk['revisions'].items(), key=lambda x: -x[1])[:5]:
        if node not in ids:
            continue
        versions_checked += 1
        status, entries = client.propfind(f'/dav/meta/{ids[node]["fileid"]}/v')
        seen = max(len(entries) - 1, 0)
        versions_ok += status == 207 and seen == count
        row.setdefault('versions', []).append(f'{seen} of {count}')
    row['versions_match'] = f'{versions_ok} of {versions_checked} files'
    status, entries = client.propfind(f'/dav/spaces/trash-bin/{drive["id"]}')
    row['trash'] = f'{max(len(entries) - 1, 0)} (disk {disk["trashed"]}, HTTP {status})'
    sample = [n for n in list(ids)[:3] if disk['sha1'].get(n)]
    same = 0
    for node in sample:
        status, body = client.call('GET', urllib.parse.urlparse(ids[node]['href']).path)
        same += status == 200 and hashlib.sha1(body).hexdigest() == disk['sha1'][node]
    row['content_same'] = f'{same} of {len(sample)}'
    status, perms = client.json(f'/graph/v1beta1/drives/{drive["id"]}/root/permissions')
    row['members'] = f'{len(perms.get("value", []))} (disk grants {disk["grants"]}, HTTP {status})'
    report['spaces'].append(row)


def app_list(client):
    status, body = client.json('/app/list')
    names = {p.get('name') for m in body.get('mime-types', []) for p in m.get('app_providers', [])}
    return status, 'OnlyOffice' in names


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--root', required=True, type=Path)
    ap.add_argument('--base', required=True)
    ap.add_argument('--restart-check', action='store_true')
    args = ap.parse_args()
    disk = disk_inventory(args.root / 'data')
    report = {'disk_spaces': len(disk), 'disk_revisions': sum(sum(s['revisions'].values()) for s in disk.values()),
              'spaces': []}
    admin = Client(args.base, 'admin', token_for('admin'))
    status, drives = admin.json('/graph/v1.0/drives?$filter=driveType%20eq%20%27project%27')
    report['project_spaces_listed'] = f'{len(drives.get("value", []))} (HTTP {status})'
    status, users = admin.json('/graph/v1.0/users')
    report['users_listed'] = f'{len(users.get("value", []))} (HTTP {status})'
    clients = {}
    for user in users.get('value', []):
        name = user.get('onPremisesSamAccountName')
        try:
            clients[name] = Client(args.base, name, token_for(name))
        except RuntimeError as err:
            report.setdefault('token_errors', []).append(str(err))
            continue
        status, mine = clients[name].json('/graph/v1.0/me/drives')
        for drive in mine.get('value', []):
            space_id = drive['id'].split('$')[-1]
            if space_id in disk and not any(r['space'] == label(space_id) for r in report['spaces']):
                try:
                    check_space(clients[name], drive, disk[space_id], report)
                except Exception as err:  # keep going, record the failure
                    report['spaces'].append({'space': label(space_id), 'error': str(err)[:200]})
    report['spaces_not_reached'] = len(disk) - len(report['spaces'])
    any_client = next(iter(clients.values()), admin)
    report['editor_registered'] = app_list(any_client)
    if args.restart_check:
        subprocess.run(['docker', 'restart', CONTAINER], check=True, capture_output=True)
        for waited in range(0, 181, 10):
            time.sleep(10)
            try:
                status, ok = app_list(Client(args.base, 'admin', token_for('admin')))
            except Exception:
                continue
            if ok:
                report['editor_registered_after_restart'] = f'yes, within {waited + 10} s'
                break
        else:
            report['editor_registered_after_restart'] = 'no, not within 190 s'
    print(json.dumps(report, indent=1))


if __name__ == '__main__':
    main()
