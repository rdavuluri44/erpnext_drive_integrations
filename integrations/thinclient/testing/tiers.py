#!/usr/bin/env python3
"""Which tests a thin-client change needs (P303, design 4.2), from the files it touches and tiers.json.

  tiers.py --base REF [--head REF]     git diff --name-only BASE...HEAD; prints JSON:
                                       {"tier": ..., "cases": [...], "rows": [...], "files": N}
  tiers.py --files a b c               the same for a list of paths (from the repository root)
  tiers.py --unmatched                 files under integrations/thinclient/ that only the catch-all row matches

tier is one of: none (no thin-client file), unit, quick, full, full+release, base+full. cases: for quick, the quick
check's cases and the cases the rows add; for the full tiers, ["full"] (every case of the full round).
Written with AI assistance (Claude Code).
"""
import argparse
import functools
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TABLE = os.path.join(HERE, 'tiers.json')
PREFIX = 'integrations/thinclient/'


@functools.lru_cache(maxsize=None)
def pattern_rx(pattern):
    """A path pattern: ** any number of folders (also none), * any characters but /, ? one character but /."""
    out, i = '', 0
    while i < len(pattern):
        if pattern.startswith('**/', i):
            out += '(?:.*/)?'
            i += 3
        elif pattern.startswith('**', i):
            out += '.*'
            i += 2
        elif pattern[i] == '*':
            out += '[^/]*'
            i += 1
        elif pattern[i] == '?':
            out += '[^/]'
            i += 1
        else:
            out += re.escape(pattern[i])
            i += 1
    return re.compile(out + r'\Z')


def load(path=TABLE):
    with open(path, encoding='utf-8') as f:
        table = json.load(f)
    order = table['needs_order']
    for row in table['rows']:
        if row['needs'] not in order:
            raise ValueError(f"row {row['name']!r}: unknown needs {row['needs']!r}")
    return table


def row_for(path, table):
    """The first row whose pattern matches path, or None."""
    for row in table['rows']:
        if any(pattern_rx(p).match(path) for p in row['files']):
            return row
    return None


def decide(files, table):
    order = table['needs_order']
    matched = {}
    for f in files:
        row = row_for(f, table)
        if row is not None:
            matched.setdefault(row['name'], row)
    relevant = [f for f in files if row_for(f, table) is not None]
    if not matched:
        return {'tier': 'none', 'cases': [], 'rows': [], 'files': 0}
    tier = max((r['needs'] for r in matched.values()), key=order.index)
    rows = sorted(matched)
    heavy = [r for r in matched.values() if r['needs'] != 'unit']
    limits = table.get('full_when', {})
    if order.index(tier) < order.index('full') and (
            len(relevant) > limits.get('files_over', 10) or len(heavy) > limits.get('rows_over', 3)):
        tier = 'full'
    if tier == 'unit':
        cases = []
    elif tier == 'quick':
        cases = list(table['quick_cases'])
        for r in sorted(matched.values(), key=lambda r: r['name']):
            for c in r.get('cases', []):
                if c not in cases:
                    cases.append(c)
    else:
        cases = ['full']
    return {'tier': tier, 'cases': cases, 'rows': rows, 'files': len(relevant)}


def changed_files(base, head='HEAD', cwd=None):
    out = subprocess.run(['git', 'diff', '--name-only', f'{base}...{head}'], cwd=cwd, check=True,
                         capture_output=True, text=True).stdout
    return [l for l in out.splitlines() if l.strip()]


def unmatched(files, table):
    """Files under the module that only the catch-all row matches (a new file needs its row)."""
    out = []
    for f in files:
        if f.startswith(PREFIX):
            row = row_for(f, table)
            if row is None or row.get('catch_all'):
                out.append(f)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--base')
    ap.add_argument('--head', default='HEAD')
    ap.add_argument('--files', nargs='*')
    ap.add_argument('--unmatched', action='store_true')
    ap.add_argument('--table', default=TABLE)
    a = ap.parse_args(argv)
    table = load(a.table)
    if a.unmatched:
        files = subprocess.run(['git', 'ls-files', PREFIX], check=True, capture_output=True, text=True,
                               cwd=os.path.join(HERE, '..', '..', '..')).stdout.split()
        left = unmatched(files, table)
        print('\n'.join(left) or 'every file has a row')
        return 1 if left else 0
    if a.files is not None:
        files = a.files
    elif a.base:
        files = changed_files(a.base, a.head)
    else:
        ap.error('give --base REF or --files')
    print(json.dumps(decide(files, table)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
