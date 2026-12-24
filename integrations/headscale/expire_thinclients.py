#!/usr/bin/env python3
"""Thin-client nodes expire after a set number of days (owner, 7 December 2026; P194).

A thin client that joined with its single-use key keeps its node state (in the stick's TPM-sealed vault), so it would
rejoin forever. Headscale gives a node joined with a key no expiry. This job gives every node with the thin-client tag
that has none an expiry of now + DAYS. When it comes, the node must join again with a fresh single-use key: a lost
stick that nobody reported stops working by itself. Rejoining with a fresh key clears the expiry, and the next run sets
a new one.

  expire_thinclients.py [--days N] [--tag tag:thinclient] [--container NAME] [--dry-run]

DAYS: the setting `HEADSCALE_THINCLIENT_EXPIRY_DAYS` (environment), default 30, allowed 1 to 365; for `--tag
tag:desktopclient` (the Windows clients, P198) `HEADSCALE_DESKTOPCLIENT_EXPIRY_DAYS`, the same default and range. Run it from a timer
on the Headscale host (hourly is enough). Prints counts and node ids only, never keys.
"""
import argparse
import datetime
import json
import os
import subprocess
import sys

DEFAULT_DAYS = 30
DAYS_RANGE = (1, 365)
DEFAULT_TAG = 'tag:thinclient'
DESKTOP_TAG = 'tag:desktopclient'
DEFAULT_CONTAINER = 'headscale-trial-headscale-1'


def days_setting(value):
    try:
        days = int(value)
    except (TypeError, ValueError):
        raise ValueError(f'HEADSCALE_THINCLIENT_EXPIRY_DAYS: a whole number of days from {DAYS_RANGE[0]} to {DAYS_RANGE[1]}')
    if not DAYS_RANGE[0] <= days <= DAYS_RANGE[1]:
        raise ValueError(f'HEADSCALE_THINCLIENT_EXPIRY_DAYS: {days} is outside {DAYS_RANGE[0]} to {DAYS_RANGE[1]}')
    return days


def tags_of(node):
    tags = set()
    for key in ('tags', 'valid_tags', 'forced_tags'):
        value = node.get(key) or []
        tags.update(value if isinstance(value, list) else [value])
    return tags


def has_expiry(node):
    """Headscale's JSON gives the expiry as an RFC 3339 text or a {seconds} object; none or year 1 means none."""
    value = node.get('expiry')
    if not value:
        return False
    if isinstance(value, dict):
        return int(value.get('seconds') or 0) > 0
    return not str(value).startswith(('0001-', '1970-01-01T00:00:00'))


def pending(nodes, tag):
    return [n for n in nodes if tag in tags_of(n) and not has_expiry(n)]


def headscale(container, *args):
    return subprocess.run(['docker', 'exec', container, 'headscale', *args], capture_output=True, text=True,
                          timeout=60)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--days')
    parser.add_argument('--tag', default=DEFAULT_TAG)
    parser.add_argument('--container', default=os.environ.get('HEADSCALE_CONTAINER', DEFAULT_CONTAINER))
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args(argv)
    setting = 'HEADSCALE_DESKTOPCLIENT_EXPIRY_DAYS' if args.tag == DESKTOP_TAG else 'HEADSCALE_THINCLIENT_EXPIRY_DAYS'
    days = days_setting(args.days if args.days is not None else os.environ.get(setting, DEFAULT_DAYS))
    listed = headscale(args.container, 'nodes', 'list', '-o', 'json')
    if listed.returncode:
        print('listing the nodes failed', file=sys.stderr)
        return 1
    nodes = json.loads(listed.stdout or 'null') or []
    when = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=days)).replace(microsecond=0)
    stamp = when.strftime('%Y-%m-%dT%H:%M:%SZ')
    todo = pending(nodes, args.tag)
    failed = 0
    for node in todo:
        if args.dry_run:
            continue
        done = headscale(args.container, 'nodes', 'expire', '-i', str(node['id']), '--expiry', stamp, '--force')
        if done.returncode:
            failed += 1
            print(f"node {node['id']}: setting the expiry failed", file=sys.stderr)
    print(f'{len(todo)} {args.tag} node(s) without an expiry; set to {stamp} ({days} days)'
          + (' [dry run]' if args.dry_run else '') + (f'; {failed} failed' if failed else ''))
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
