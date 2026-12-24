#!/usr/bin/env python3
"""Check the shared virus scanner (P273): its daemon answers, its mail filter listens, its signatures are fresh.

Runs on the host that runs the `scanner` stack, as root (it asks the scanner through `docker exec`, because the
scanner answers only on its internal network). Prints one line and exits 0 (OK) or 1 (DOWN); the alert sender
(tools/send_alert.py run) turns a DOWN into an alert in the inbox and resolves it on the next OK.

  scanner_probe.py [--container NAME] [--max-age-hours N]

N: how old the newest signatures may be before the check fails (default 48, from 6 to 240). ClamAV publishes new
signatures several times a day and the scanner looks for them 12 times a day, so 48 hours means two days of failed
updates (docs/guides/virus-scanning.md).
"""
import argparse
from datetime import datetime, timedelta, timezone
import subprocess

DEFAULT_MAX_AGE_HOURS = 48
MAX_AGE_RANGE = (6, 240)
SERVICE_LABEL = 'com.docker.compose.service=clamav'


def docker(*args, timeout=30):
    return subprocess.run(['docker', *args], capture_output=True, text=True, timeout=timeout)


def find_container(name=None):
    if name:
        return name
    found = docker('ps', '--filter', 'label=' + SERVICE_LABEL, '--format', '{{.Names}}').stdout.split()
    if len(found) != 1:
        raise LookupError('scanner container not running' if not found else 'more than one scanner container')
    return found[0]


def signature_time(version):
    """The signature date in the daemon's VERSION answer, 'ClamAV 1.5.5/27850/Tue Dec 15 08:22:00 2026' (UTC)."""
    parts = version.strip().split('/')
    if len(parts) != 3 or not parts[0].startswith('ClamAV '):
        raise ValueError('unexpected answer from the scanner')
    return datetime.strptime(' '.join(parts[2].split()), '%a %b %d %H:%M:%S %Y').replace(tzinfo=timezone.utc)


def evaluate(version, filter_ok, max_age_hours, now):
    errors = []
    try:
        age = now - signature_time(version)
        if age > timedelta(hours=max_age_hours):
            errors.append('signatures older than %d hours' % max_age_hours)
    except ValueError:
        errors.append('scanning daemon not answering')
    if not filter_ok:
        errors.append('mail filter not listening')
    return errors


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--container')
    parser.add_argument('--max-age-hours', type=int, default=DEFAULT_MAX_AGE_HOURS)
    args = parser.parse_args(argv)
    low, high = MAX_AGE_RANGE
    if not low <= args.max_age_hours <= high:
        parser.error('--max-age-hours must be from %d to %d' % (low, high))
    try:
        container = find_container(args.container)
        version = docker('exec', container, 'sh', '-c', 'echo VERSION | nc -w 10 127.0.0.1 3310').stdout
        filter_ok = docker('exec', container, 'nc', '-z', '-w', '5', '127.0.0.1', '7357').returncode == 0
        errors = evaluate(version, filter_ok, args.max_age_hours, datetime.now(timezone.utc))
    except (LookupError, OSError, subprocess.SubprocessError) as error:
        errors = [str(error) if isinstance(error, LookupError) else 'docker not answering']
    if errors:
        print('DOWN Virus scanner (%s)' % '; '.join(errors))
        return 1
    print('OK Virus scanner (%s)' % version.strip())
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
