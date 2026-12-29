#!/usr/bin/env python3
"""Every shared mailbox has a Drafts and a Sent folder, known by their role and not by their name (P17).

The mail server makes both itself, the first time a mailbox without any folder is opened or gets a mail. It does not
make one again that is missing later, or that its settings leave out. An app that looks for the role then finds nothing.

    python3 shared_folders.py check --profile <private profile, JSON>   # lists the mailboxes without; writes nothing
    python3 shared_folders.py make  --profile ...                       # makes what is missing

`check` ends with 1 when something is missing. `make` gives the role to a folder at the top that already has the usual
name, so nobody gets two; else it makes the folder. It never deletes, renames or moves anything. The set-up tool
(`stalwart_bootstrap.py`) does the same for each shared mailbox it makes. Profile: admin_url, recovery_credential.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

ROLES = {'drafts': ('Drafts',), 'sent': ('Sent Items', 'Sent', 'Sent Mail')}      # the first name is the mail server's own
USING = ['urn:ietf:params:jmap:core', 'urn:ietf:params:jmap:mail']


def folders(client, box):
    return client.call('Mailbox/get', {'accountId': box, 'properties': ['id', 'name', 'role', 'parentId']}, USING)['list']


def missing(rows):
    have = {row.get('role') for row in rows}
    return [role for role in ROLES if role not in have]


def make(client, box):
    """The roles that were missing. Asking for the folders lets the mail server make its own first."""
    rows = folders(client, box)
    lacking = missing(rows)
    for role in lacking:
        names = [name.lower() for name in ROLES[role]]
        there = [row for row in rows if not row.get('role') and not row.get('parentId') and str(row.get('name')).lower() in names]
        there.sort(key=lambda row: names.index(row['name'].lower()))
        change = {'update': {there[0]['id']: {'role': role}}} if there else {'create': {role: {'name': ROLES[role][0], 'role': role}}}
        client.call('Mailbox/set', dict(change, accountId=box), USING)
    if missing(folders(client, box)):
        raise RuntimeError('A shared mailbox still lacks a folder')
    return lacking


def shared(client):
    """The plain groups, as `mailbox_access.py` knows them."""
    from mailbox_access import address, ordinary
    return sorted((address(row), row['id']) for row in client.call('x:Account/get', {})['list'] if ordinary(row) == 'shared')


def main(argv=None):
    from stalwart_bootstrap import Client
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('command', choices=['check', 'make'])
    parser.add_argument('--profile', type=Path, required=True)
    args = parser.parse_args(argv)
    profile = json.loads(args.profile.read_text(encoding='utf-8'))
    client = Client(profile['admin_url'], profile['recovery_credential'])
    boxes = shared(client)
    if args.command == 'make':
        print(json.dumps({'made': {name: lacking for name, box in boxes if (lacking := make(client, box))}}))
        return 0
    without = {name: lacking for name, box in boxes if (lacking := missing(folders(client, box)))}
    print(json.dumps({'shared_mailboxes': len(boxes), 'without': without}))
    return 1 if without else 0


if __name__ == '__main__':
    sys.exit(main())
