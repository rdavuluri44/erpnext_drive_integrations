#!/usr/bin/env python3
"""How full each TrueNAS pool is (P255), for the admin's alert inbox.

On 15 December 2026 the NAS pool that holds the test VM and the other VMs filled up (0 B free) and TrueNAS paused
the VMs. TrueNAS's own capacity alert mailed only the NAS's own admin user; nothing reached the alert inbox. This
probe reads every pool's size and allocation from the NAS's API with the read-only key the upstream watch uses
(`pool.query`, allowed to the Read-Only Administrator role) and prints one line per pool:

  OK vmpool 66.2% used (155.4 GiB free)
  DOWN vmpool 91.0% used (41.2 GiB free)

Exit 0 all pools below the warning line; 1 a pool at or above the warning line; 3 a pool at or above the critical
line; 2 the check could not run (no key, no NAS address, a bad config, the NAS unreachable). The unit maps 3 to a
critical alert (`send_alert.py run --critical-exit 3`) and 1 and 2 to a warning.

Thresholds (per cent of the pool used): defaults in `DEFAULTS` below, changed in the probe's config file
(`warning_percent`, `critical_percent`), checked against `LIMITS` when read. The NAS address and certificate pin
come from the upstream watch's profile (`truenas.url`, `truenas.cert_sha256`); the config may give its own `truenas`
block instead. The key is read from a file and never printed. Nothing is written to the NAS.

Standard library only; uses tools/truenas_versions.py's websocket client (installed beside this file).
"""
import argparse
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
for folder in (HERE, HERE.parents[1] / 'tools'):
    if (folder / 'truenas_versions.py').exists():
        sys.path.insert(0, str(folder))
        break
import truenas_versions as tv  # noqa: E402

# One place for the thresholds and their allowed ranges (owner's go for P255, 15 December 2026: warning 80, critical 90).
DEFAULTS = {'warning_percent': 80, 'critical_percent': 90}
LIMITS = {'warning_percent': (50, 95), 'critical_max': 98}
OK, WARNING, CANNOT_CHECK, CRITICAL = 0, 1, 2, 3


class ConfigError(ValueError):
    """A config the probe refuses; the message names the setting, never a secret."""


def thresholds(config):
    """(warning, critical) from [config], defaults filled in, limits checked."""
    warning = config.get('warning_percent', DEFAULTS['warning_percent'])
    critical = config.get('critical_percent', DEFAULTS['critical_percent'])
    for name, value in (('warning_percent', warning), ('critical_percent', critical)):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ConfigError('%s must be a number' % name)
    low, high = LIMITS['warning_percent']
    if not low <= warning <= high:
        raise ConfigError('warning_percent must be between %d and %d' % (low, high))
    if not warning < critical <= LIMITS['critical_max']:
        raise ConfigError('critical_percent must be above warning_percent and at most %d' % LIMITS['critical_max'])
    return warning, critical


def size_text(count):
    value = float(count)
    for unit in ('B', 'KiB', 'MiB', 'GiB', 'TiB'):
        if value < 1024 or unit == 'TiB':
            return ('%d %s' % (value, unit)) if unit == 'B' else ('%.1f %s' % (value, unit))
        value /= 1024


def evaluate(pools, warning, critical):
    """(exit code, lines) for the pools' answers from pool.query."""
    if not pools:
        return CANNOT_CHECK, ['DOWN TrueNAS pools (the NAS reported no pool)']
    found, lines = set(), []
    for pool in sorted(pools, key=lambda p: str(p.get('name'))):
        name, size, used, free = pool.get('name'), pool.get('size'), pool.get('allocated'), pool.get('free')
        if not name or not isinstance(size, int) or not isinstance(used, int) or size <= 0:
            lines.append('DOWN %s (no size reported; pool status %s)' % (name or 'a pool', pool.get('status')))
            found.add(CANNOT_CHECK)
            continue
        free = free if isinstance(free, int) else size - used
        percent = used * 100.0 / size
        text = '%s %.1f%% used (%s free)' % (name, percent, size_text(free))
        level = CRITICAL if percent >= critical else WARNING if percent >= warning else OK
        found.add(level)
        lines.append(('OK ' if level == OK else 'DOWN ') + text)
    # The most serious wins: critical, then a pool that could not be read, then a warning.
    for code in (CRITICAL, CANNOT_CHECK, WARNING):
        if code in found:
            return code, lines
    return OK, lines


def read_pools(url, api_key, cert_sha256=None, connector=tv.connect, client=tv.Client):
    """Every pool's name, status, size, allocated and free bytes, read with a read-only key."""
    sock, host, path = connector(url, cert_sha256)
    try:
        nas = client(sock, host, path)
        if nas.call('auth.login_with_api_key', api_key) is not True:
            raise tv.TrueNASError('the API key was not accepted')
        return nas.call('pool.query', [], {'select': ['name', 'status', 'healthy', 'size', 'allocated', 'free']})
    finally:
        try:
            sock.close()
        except OSError:
            pass


def load_json(path, required):
    if path is None or (not required and not Path(path).exists()):
        return {}
    with open(path, encoding='utf-8') as stream:
        data = json.load(stream)
    if not isinstance(data, dict):
        raise ConfigError('%s is not a JSON object' % Path(path).name)
    return data


def main(argv=None, reader=read_pools):
    parser = argparse.ArgumentParser(description='Report how full each TrueNAS pool is (P255).')
    parser.add_argument('--config', help='thresholds and, optionally, a truenas block (missing file: defaults)')
    parser.add_argument('--profile', help="the upstream watch's profile, for truenas.url and truenas.cert_sha256")
    parser.add_argument('--key-file', help='the read-only TrueNAS API key')
    parser.add_argument('--pools-json', help='read pool.query output from this file instead of the NAS (tests, drills)')
    args = parser.parse_args(argv)
    try:
        config = load_json(args.config, required=False)
        warning, critical = thresholds(config)
        if args.pools_json:
            pools = load_json_list(args.pools_json)
        else:
            nas = config.get('truenas') or load_json(args.profile, required=False).get('truenas') or {}
            if not nas.get('url'):
                raise ConfigError('no TrueNAS address (truenas.url in the profile or the config)')
            if not args.key_file or not os.path.exists(args.key_file):
                raise ConfigError('no TrueNAS API key file')
            key = Path(args.key_file).read_text(encoding='utf-8').strip()
            if not key:
                raise ConfigError('the TrueNAS API key file is empty')
            pools = reader(nas['url'], key, nas.get('cert_sha256'))
    except (ConfigError, OSError, ValueError, tv.TrueNASError) as error:
        print('DOWN TrueNAS pool check could not run (%s: %s)' % (type(error).__name__, str(error)[:200]))
        return CANNOT_CHECK
    code, lines = evaluate(pools, warning, critical)
    for line in lines:
        print(line)
    print('thresholds: warning %g%%, critical %g%%' % (warning, critical))
    return code


def load_json_list(path):
    with open(path, encoding='utf-8') as stream:
        data = json.load(stream)
    if not isinstance(data, list):
        raise ConfigError('%s is not a list of pools' % Path(path).name)
    return data


if __name__ == '__main__':
    sys.exit(main())
