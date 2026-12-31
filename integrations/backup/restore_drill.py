#!/usr/bin/env python3
"""Restore drill: prove the latest backup can be restored (P02).

Runs as root on the TEST host with a READ-ONLY storage key and `--no-lock`; it
never contacts the backed-up host. Restores the latest snapshot into a scratch
directory, imports every database dump into a throwaway, network-less
database container, counts tables and files, then removes everything it made,
the databases' storage included, and fails when something of its own is left.

  restore_drill.py --profile P
"""
import argparse
from contextlib import contextmanager
import re
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import secrets
import shutil
import signal
import sqlite3
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from backup import DIGEST, restic, validate  # noqa: E402


def throwaway(kind, image, name, password):
    env = ['-e', 'MARIADB_ROOT_PASSWORD=' + password] if kind == 'mariadb' else ['-e', 'POSTGRES_PASSWORD=' + password]
    return ['docker', 'run', '-d', '--rm', '--network', 'none', '--name', name, *env, image]


def end_cleanly_when_stopped():
    """`systemctl stop` and a shutdown send SIGTERM, which ends Python at once, without its "finally" parts. Here it
    becomes an ordinary exit that runs them; a second one then changes nothing."""
    def stop(number, _frame):
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        raise SystemExit(128 + number)
    signal.signal(signal.SIGTERM, stop)


@contextmanager
def finish_first():
    """A SIGTERM that comes in here counts only afterwards, so clearing up is never cut off by it."""
    came = []
    before = signal.signal(signal.SIGTERM, lambda *_: came.append(True))
    try:
        yield
    finally:
        signal.signal(signal.SIGTERM, before)
        if came:
            os.kill(os.getpid(), signal.SIGTERM)


def own_volumes(name, run=subprocess.run):
    """The storage Docker made for this container, by name; None when Docker does not say."""
    done = run(['docker', 'inspect', '--type', 'container', '--format', '{{json .Mounts}}', name], capture_output=True, text=True)
    if done.returncode != 0:
        return None
    try:
        return [mount['Name'] for mount in json.loads(done.stdout) or [] if mount['Type'] == 'volume']
    except ValueError:
        return None


def still_there(name, volumes, run=subprocess.run):
    """What is left of one container and its storage. A list Docker does not give counts as "still there"."""
    left = []
    for word, wanted, argv in (('container', [name], ['docker', 'ps', '-a', '--format', '{{.Names}}']),
                               ('volume', volumes, ['docker', 'volume', 'ls', '-q'])):
        done = run(argv, capture_output=True, text=True)
        there = done.stdout.split() if done.returncode == 0 else wanted
        left += [word + ' ' + each for each in wanted if each in there]
    return left


def remove(name, volumes=None, run=subprocess.run, sleep=time.sleep):
    """Remove one container of our own with its storage, and say what is still there. Only this name and the volumes
    Docker itself listed for it are looked at. Tried a few times: `--rm` may be removing it at the same moment."""
    if volumes is None:
        volumes = own_volumes(name, run) or []
    for attempt in range(10):
        if attempt:
            sleep(1)
        run(['docker', 'rm', '-f', '-v', name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        left = still_there(name, volumes, run)
        if not left:
            break
    return left


@contextmanager
def running(argv, name, left, run=subprocess.run, sleep=time.sleep):
    """A throwaway container for the length of a "with": started here, removed with its storage at the end whatever
    happens. What could not be removed is added to [left]."""
    started, volumes = False, None
    try:
        run(argv, check=True, stdout=subprocess.DEVNULL)
        started = True
        volumes = own_volumes(name, run)
        yield
    finally:
        with finish_first():
            if not started:
                sleep(3)  # cut off while starting: Docker may still be making the container
            elif volumes is None:
                volumes = own_volumes(name, run)
                if volumes is None:
                    left.append('storage of ' + name + ' (Docker did not name it)')
            left += remove(name, volumes, run, sleep)


def wait_ready(kind, name, password, run=subprocess.run, sleep=time.sleep):
    """Ready means the real server answers over TCP on the container's loopback. While the official images set
    themselves up, a temporary server answers on the Unix socket only (PostgreSQL listen_addresses '', MariaDB
    --skip-networking) and is then stopped: an import started against it is cut off (P132, drill of 29 November
    2026: psql exit 2 three seconds after the container started)."""
    probe = (['docker', 'exec', '-e', 'MYSQL_PWD=' + password, name, 'mariadb', '-h', '127.0.0.1', '-uroot', '-e', 'select 1']
             if kind == 'mariadb' else ['docker', 'exec', name, 'pg_isready', '-h', '127.0.0.1', '-p', '5432', '-U', 'postgres'])
    for _ in range(90):
        if run(probe, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0: return
        sleep(2)
    raise RuntimeError('Throwaway database did not start')


ERROR_LINE = re.compile(r'^(psql:|ERROR|FATAL|PANIC|server closed|connection to server)', re.I)


def error_lines(stderr, limit=20):
    """The database tool's error lines for the report: values in quotes or after '=' are masked (a dump's rows may
    hold personal data), each line is cut, and at most [limit] are kept."""
    out = []
    for line in stderr.decode('utf-8', errors='replace').splitlines():
        line = line.strip()
        if not ERROR_LINE.match(line):
            continue
        line = re.sub(r"'[^']*'", "'…'", line)
        line = re.sub(r'=\([^)]*\)', '=(…)', line)
        out.append(line[:200])
        if len(out) >= limit:
            break
    return out


def import_dump(kind, image, name, dump, left, run=subprocess.run, ready=wait_ready, sleep=time.sleep):
    """Start a throwaway database, import [dump], count its tables; always remove the container and its
    storage. Returns (exit code, error lines, tables or None); what could not be removed is added to [left]."""
    password = secrets.token_urlsafe(18)
    with running(throwaway(kind, image, name, password), name, left, run, sleep):
        ready(kind, name, password)
        importer = (['docker', 'exec', '-i', '-e', 'MYSQL_PWD=' + password, name, 'mariadb', '-uroot']
                    if kind == 'mariadb' else ['docker', 'exec', '-i', name, 'psql', '-U', 'postgres', '-q', '-v', 'ON_ERROR_STOP=0'])
        with dump.open('rb') as data:
            done = run(importer, stdin=data, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        errors = error_lines(done.stderr or b'')
        if done.returncode != 0:
            return done.returncode, errors, None
        return 0, errors, count_tables(kind, name, password)


def count_tables(kind, name, password):
    if kind == 'mariadb':
        sql = ("select count(*) from information_schema.tables where table_schema not in "
               "('mysql','information_schema','performance_schema','sys')")
        out = subprocess.check_output(['docker', 'exec', '-e', 'MYSQL_PWD=' + password, name, 'mariadb', '-uroot', '-N', '-e', sql])
    else:
        sql = "select count(*) from information_schema.tables where table_schema='public'"
        out = subprocess.check_output(['docker', 'exec', name, 'sh', '-c',
            'for d in $(psql -U postgres -At -c "select datname from pg_database where not datistemplate"); do '
            'psql -U postgres -d "$d" -At -c "' + sql + '"; done'])
    return sum(int(x) for x in out.decode().split())


def check_sqlite(root, relative):
    """A database file copied while its service was stopped (stop_and_copy; the private network's control server,
    P201): present, intact (PRAGMA integrity_check) and with its tables. Opened from the drill's scratch copy only;
    an entry without 'tables' fails the drill."""
    if Path(relative).is_absolute() or '..' in Path(relative).parts:
        raise ValueError('sqlite_files paths are relative to the restored backup, without ..')
    path = Path(root) / relative
    entry = {'kind': 'sqlite'}
    if not path.is_file():
        entry['integrity'] = 'missing'
        return entry
    entry['bytes'] = path.stat().st_size
    connection = sqlite3.connect(str(path))
    try:
        entry['integrity'] = connection.execute('PRAGMA integrity_check').fetchone()[0]
        if entry['integrity'] == 'ok':
            entry['tables'] = connection.execute("select count(*) from sqlite_master where type = 'table'").fetchone()[0]
    except sqlite3.DatabaseError as error:
        entry['integrity'] = 'unreadable: ' + type(error).__name__
    finally:
        connection.close()
    return entry


def drill(profile, report=None):
    """[report] is filled as the drill goes and is complete however the drill ends: by an error, a stop or a profile
    that is not valid."""
    report = {} if report is None else report
    report.update(started_at=datetime.now(timezone.utc).isoformat(), result='failed', databases={})
    left, passed = [], False
    try:
        scratch = Path(profile['scratch'])
        validate(dict(profile, tier='test', staging=profile.get('staging', str(scratch))))
        passed = restore_and_import(profile, scratch, report, left)
    except BaseException as error:
        report['ended_early'] = type(error).__name__
        raise
    finally:
        with finish_first():
            if left: report['left_behind'] = left
            if passed and not left: report['result'] = 'passed'
            report['finished_at'] = datetime.now(timezone.utc).isoformat()
    return report


def restore_and_import(profile, scratch, report, left):
    """The drill's work. True when every database is good; what could not be removed is added to [left]."""
    if scratch.exists(): shutil.rmtree(scratch)
    fetch = 'restore-drill-restic-' + secrets.token_hex(3)
    try:
        scratch.mkdir(parents=True, mode=0o700)
        try:
            subprocess.run(_restore_argv(profile, scratch, fetch), check=True, stdout=subprocess.DEVNULL)
        finally:
            with finish_first():
                left += remove(fetch, run=subprocess.run)
        root = scratch / 'backup'
        report['files_restored'] = sum(1 for p in root.rglob('*') if p.is_file())
        for dump in sorted((root / 'staging' / 'databases').glob('*.sql')):
            kind = profile['database_kinds'].get(dump.stem)
            if kind is None:  # a database the backup added but the drill profile does not know: name it, go on
                report['databases'][dump.stem] = {'bytes': dump.stat().st_size, 'import_exit': 'no kind in the drill profile'}
                continue
            image = profile['images'][kind]
            if not DIGEST.fullmatch(image): raise ValueError('Drill database images must be pinned')
            entry = {'kind': kind, 'bytes': dump.stat().st_size, 'attempts': 0}
            for _attempt in range(2):  # an import cut off once is tried again in a fresh container (P132)
                entry['attempts'] += 1
                code, errors, tables = import_dump(kind, image, 'restore-drill-' + dump.stem + '-' + secrets.token_hex(3), dump, left)
                if errors:
                    entry['errors'] = errors
                if code == 0:
                    entry['tables'] = tables
                    break
                entry['import_exit'] = code
            report['databases'][dump.stem] = entry
        for name, relative in sorted(profile.get('sqlite_files', {}).items()):
            report['databases'][name] = check_sqlite(root, relative)
        minimum = profile.get('minimum_tables', {})
        failed = {k: v.get('import_exit', v.get('integrity', 'missing'))
                  for k, v in report['databases'].items() if 'tables' not in v}
        short = {k: v['tables'] for k, v in report['databases'].items() if 'tables' in v and v['tables'] < minimum.get(k, 1)}
        if short: report['too_few_tables'] = short
        if failed: report['import_failed'] = failed
        return bool(report['databases']) and not short and not failed
    finally:
        with finish_first():
            shutil.rmtree(scratch, ignore_errors=True)
            if scratch.exists(): left.append('folder ' + str(scratch))


def _restore_argv(profile, scratch, name):
    argv = restic(profile, ['restore', 'latest', '--no-lock', '--target', '/restore'])
    image = argv.index(profile['restic_image'])
    return argv[:2] + ['--name', name] + argv[2:image] + ['-v', str(scratch) + ':/restore'] + argv[image:]


if __name__ == '__main__':
    parser = argparse.ArgumentParser(); parser.add_argument('--profile', required=True)
    path = Path(parser.parse_args().profile); os.umask(0o077)
    if path.stat().st_uid != 0 or path.stat().st_mode & 0o077: raise SystemExit('Profile must be root-owned and private')
    end_cleanly_when_stopped()
    settings, result = json.loads(path.read_text()), {}
    try:
        drill(settings, result)
    finally:
        state = Path(settings.get('state') or '')
        if state.is_absolute():  # however the drill ended
            with finish_first():
                state.mkdir(parents=True, exist_ok=True, mode=0o700)
                (state / 'last-drill.json').write_text(json.dumps(result, indent=2) + '\n')
                print(json.dumps(result), flush=True)
    if result['result'] != 'passed': raise SystemExit(1)
