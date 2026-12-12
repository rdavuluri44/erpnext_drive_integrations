#!/usr/bin/env python3
"""One node connected from two machines at once: an alert for the administrator (P227; owner, 12 December 2026:
"go, narrow P227 to a and b").

A thin client's identity is its node's keys, kept in its vault. A copy of a stick whose vault the copier could open
(a PC without TPM 2.0 whose IDs were read and faked) joins as the same node. While the original is on too, Headscale
holds two connections for that one node; one PC holds one. Headscale's own debug page (`/debug/batcher`, on the
metrics address inside its container, never published) lists each connected node with its number of connections.

This job reads that page once a minute (from a timer, through the alert sender) and keeps, per node, since when it
has had two or more connections in every reading. When that has lasted HEADSCALE_DUPLICATE_MINUTES (default 5, 2 to
60), it exits 2 and prints one line per node: its id, its name and how long. The sender then opens or updates one
critical alert in the admin's inbox (key `headscale-duplicate-node`); a reading with no such node resolves it. A PC
whose connection broke and came back can hold two for a minute or two until the old one times out, so a short
overlap does not alert. The job changes nothing in Headscale: removing the node is the administrator's step (SOP
"Thin client images and sticks", "A node connected from two machines").

  duplicate_nodes.py [--container NAME] [--minutes N] [--state FILE] [--dry-run]

Exit: 0 no duplicate, 2 a duplicate lasting the set minutes, 1 the page or the node list could not be read. Prints
node ids and names only, never keys.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time

DEFAULT_MINUTES = 5
MINUTES_RANGE = (2, 60)
DEFAULT_CONTAINER = 'headscale-trial-headscale-1'
DEFAULT_STATE = '/var/lib/headscale-duplicate-nodes/state.json'
BATCHER_URL = 'http://127.0.0.1:9090/debug/batcher'   # metrics_listen_addr in config.yaml.template
FETCH = ('import sys, urllib.request; '
         f'sys.stdout.write(urllib.request.urlopen("{BATCHER_URL}", timeout=10).read().decode("utf-8", "replace"))')
LINE = re.compile(r'^Node (\d+):\s+connected \((\d+) connections?\)', re.M)


def minutes_setting(value):
    try:
        minutes = int(value)
    except (TypeError, ValueError):
        raise ValueError(f'HEADSCALE_DUPLICATE_MINUTES: a whole number of minutes from {MINUTES_RANGE[0]} to '
                         f'{MINUTES_RANGE[1]}')
    if not MINUTES_RANGE[0] <= minutes <= MINUTES_RANGE[1]:
        raise ValueError(f'HEADSCALE_DUPLICATE_MINUTES: {minutes} is outside {MINUTES_RANGE[0]} to {MINUTES_RANGE[1]}')
    return minutes


def connections(text):
    """{node id: connections} for every connected node on the batcher page."""
    return {int(node): int(count) for node, count in LINE.findall(text or '')}


def read_batcher(container):
    """The page, read inside the container's own network namespace (the address is not published)."""
    pid = subprocess.run(['docker', 'inspect', '--format', '{{.State.Pid}}', container], capture_output=True,
                         text=True, timeout=30)
    if pid.returncode or not pid.stdout.strip().isdigit() or pid.stdout.strip() == '0':
        return None
    done = subprocess.run(['nsenter', '--target', pid.stdout.strip(), '--net', '--', sys.executable, '-c', FETCH],
                          capture_output=True, text=True, timeout=30)
    return done.stdout if done.returncode == 0 else None


def node_names(container):
    done = subprocess.run(['docker', 'exec', container, 'headscale', 'nodes', 'list', '-o', 'json'],
                          capture_output=True, text=True, timeout=60)
    if done.returncode:
        return None
    return {int(n['id']): n.get('given_name') or n.get('name') or '' for n in json.loads(done.stdout or 'null') or []}


def load_state(path):
    try:
        with open(path, encoding='utf-8') as handle:
            data = json.load(handle)
        return {int(k): float(v) for k, v in data.items()}
    except (OSError, ValueError, AttributeError):
        return {}


def save_state(path, state):
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    tmp = path + '.new'
    with open(tmp, 'w', encoding='utf-8') as handle:
        json.dump({str(k): v for k, v in sorted(state.items())}, handle)
    os.replace(tmp, path)


def step(counts, state, now, minutes):
    """The new state (a node's first reading with two or more, kept while every reading has two or more) and the
    nodes whose duplicate has lasted the set minutes, as [(id, connections, seconds)]."""
    new = {node: state.get(node, now) for node, count in counts.items() if count >= 2}
    lasting = [(node, counts[node], now - since) for node, since in sorted(new.items()) if now - since >= minutes * 60]
    return new, lasting


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--container', default=os.environ.get('HEADSCALE_CONTAINER', DEFAULT_CONTAINER))
    parser.add_argument('--minutes', default=os.environ.get('HEADSCALE_DUPLICATE_MINUTES', DEFAULT_MINUTES))
    parser.add_argument('--state', default=os.environ.get('HEADSCALE_DUPLICATE_STATE', DEFAULT_STATE))
    parser.add_argument('--dry-run', action='store_true', help='read and report, keep no state')
    args = parser.parse_args(argv)
    minutes = minutes_setting(args.minutes)
    page = read_batcher(args.container)
    if page is None or 'Batcher' not in page:
        print("Headscale's connection page could not be read", file=sys.stderr)
        return 1
    counts = connections(page)
    state, lasting = step(counts, load_state(args.state), time.time(), minutes)
    if not args.dry_run:
        save_state(args.state, state)
    if not lasting:
        print(f'{len(counts)} node(s) connected; none from two machines for {minutes} minutes')
        return 0
    names = node_names(args.container) or {}
    for node, count, seconds in lasting:
        print(f'DUPLICATE node {node} ({names.get(node) or "unknown name"}): {count} connections at once for '
              f'{int(seconds // 60)} minutes; one identity is in use on two machines (a copied stick?). '
              'Check, then remove the node (SOP).')
    return 2


if __name__ == '__main__':
    sys.exit(main())
