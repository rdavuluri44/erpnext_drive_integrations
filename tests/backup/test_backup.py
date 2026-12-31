"""P02 backups: secrets never on the command line, bounded stops always
restarted, consistent ordering, pinned images, restore drill restores locally."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import types
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'integrations/backup'))
import backup  # noqa: E402
import restore_drill  # noqa: E402

IMAGE = 'restic/restic@sha256:' + 'a' * 64


def profile(tmp):
    return {'tier': 'production', 'restic_image': IMAGE, 'repository': 's3:http://100.64.0.1:30292/b/production',
            'password_file': '/root/secret-password', 's3_credentials_file': '/root/s3.env',
            'staging': str(Path(tmp) / 'staging'), 'state': str(Path(tmp) / 'state'),
            'databases': [{'name': 'erp', 'kind': 'mariadb', 'container': 'db-1'},
                          {'name': 'dms', 'kind': 'postgres', 'container': 'pg-1'}],
            'stop_and_copy': [{'name': 'mail', 'containers': ['mail-1'], 'paths': [str(Path(tmp) / 'maildata')]}],
            'paths': ['/opt/company'], 'exclude': ['/opt/company/cache']}


class Recorder:
    def __init__(self, fail_on=None):
        self.calls, self.fail_on = [], fail_on

    def __call__(self, argv, **kw):
        self.calls.append(argv)
        if self.fail_on and self.fail_on in argv: raise subprocess.CalledProcessError(1, argv)
        if argv[:2] == ['cp', '-a']: Path(argv[-1]).mkdir(parents=True, exist_ok=True)
        return types.SimpleNamespace(returncode=0)


class BackupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.p = profile(self.tmp.name)
        (Path(self.tmp.name) / 'maildata').mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def test_validation(self):
        backup.validate(self.p)
        for bad in [dict(self.p, restic_image='restic/restic:latest'), dict(self.p, repository='/local'),
                    dict(self.p, paths=['relative']), dict(self.p, paths=['/']), dict(self.p, tier='dev'),
                    dict(self.p, retention={'daily': 0, 'weekly': 4, 'monthly': 6}),
                    dict(self.p, repository='/srv/restic')]:  # local only on test
            with self.assertRaises(ValueError): backup.validate(bad)

    def test_local_repository_only_on_test_hosts(self):
        p = dict(self.p, tier='test', repository='/srv/restic-test', s3_credentials_file='')
        backup.validate(p)
        argv = backup.restic(p, ['snapshots'])
        self.assertIn('/srv/restic-test:/srv/restic-test', argv)
        self.assertNotIn('--env-file', argv)
        with self.assertRaises(ValueError): backup.validate(dict(p, repository='/'))
        with self.assertRaises(ValueError): backup.validate(dict(p, repository='/srv/../etc'))

    def test_secrets_only_as_files_and_sources_read_only(self):
        argv = backup.restic(self.p, ['backup', '/backup'], backup.mounts_for(self.p))
        joined = ' '.join(argv)
        self.assertIn('RESTIC_PASSWORD_FILE=/run/secrets/restic-password', joined)
        self.assertIn('/root/secret-password:/run/secrets/restic-password:ro', joined)
        self.assertNotIn('RESTIC_PASSWORD=', joined.replace('RESTIC_PASSWORD_FILE=', ''))
        self.assertIn('/opt/company:/backup/opt/company:ro', joined)
        self.assertEqual(argv[argv.index('--env-file') + 1], '/root/s3.env')

    def test_order_dumps_then_brief_stop_then_upload_then_retention(self):
        rec = Recorder()
        report = backup.run_backup(self.p, run=rec)
        kinds = [('dump' if c[:2] == ['docker', 'exec'] else 'stop' if c[:2] == ['docker', 'stop'] else
                  'start' if c[:2] == ['docker', 'start'] else 'copy' if c[0] == 'cp' else
                  'backup' if 'backup' in c and IMAGE in c else 'forget' if 'forget' in c else '?') for c in rec.calls]
        self.assertEqual(kinds, ['dump', 'dump', 'stop', 'copy', 'start', 'backup', 'forget'])
        self.assertEqual(report['result'], 'succeeded')
        self.assertFalse(Path(self.p['staging']).exists(), 'staging removed')
        self.assertIn('--exclude', rec.calls[5]); self.assertIn('/backup/opt/company/cache', rec.calls[5])

    def test_stopped_containers_restart_even_if_copy_fails(self):
        rec = Recorder(fail_on='--reflink=auto')
        with self.assertRaises(subprocess.CalledProcessError):
            backup.run_backup(self.p, run=rec)
        self.assertEqual(rec.calls[-1][:2], ['docker', 'start'])
        state = (Path(self.p['state']) / 'last-run.json').read_text()
        self.assertIn('failed', state)

    def test_drive_starts_before_its_editor_bridge_and_waits_for_health(self):
        """P80: the bridge registers with Drive at start, so it must not race Drive's own start."""
        answers = {'ocis-1': iter(['starting', 'starting', 'healthy'])}
        calls = []

        def run(argv, **kw):
            calls.append(argv)
            if argv[:2] == ['docker', 'inspect']:
                return types.SimpleNamespace(returncode=0, stdout=next(answers[argv[-1]]) + '\n')
            return types.SimpleNamespace(returncode=0, stdout='')
        clock = iter(range(0, 1000, 2))
        backup.start_in_order(['ocis-1', 'collaboration-1'], run=run, clock=lambda: next(clock), sleep=lambda s: None)
        self.assertEqual([c[:2] + c[-1:] for c in calls],
                         [['docker', 'start', 'ocis-1'], ['docker', 'inspect', 'ocis-1'], ['docker', 'inspect', 'ocis-1'],
                          ['docker', 'inspect', 'ocis-1'], ['docker', 'start', 'collaboration-1']])

    def test_a_wait_that_times_out_or_a_failed_start_still_starts_everything(self):
        calls = []

        def run(argv, **kw):
            calls.append(argv)
            if argv[:2] == ['docker', 'start'] and argv[-1] == 'a':
                raise subprocess.CalledProcessError(1, argv)
            return types.SimpleNamespace(returncode=0, stdout='unhealthy\n')
        clock = iter(range(0, 10000, 30))
        with self.assertRaises(subprocess.CalledProcessError):
            backup.start_in_order(['a', 'b', 'c'], run=run, clock=lambda: next(clock), sleep=lambda s: None, wait=60)
        self.assertEqual([c[-1] for c in calls if c[:2] == ['docker', 'start']], ['a', 'b', 'c'])

    def test_start_wait_is_validated(self):
        group = self.p['stop_and_copy'][0]
        for bad in ['60', -1, 601, True]:
            with self.assertRaises(ValueError):
                backup.validate(dict(self.p, stop_and_copy=[dict(group, start_wait_seconds=bad)]))
        backup.validate(dict(self.p, stop_and_copy=[dict(group, start_wait_seconds=0)]))

    def test_dumps_are_consistent_online_snapshots(self):
        maria = ' '.join(backup.dump_command({'kind': 'mariadb', 'container': 'db'}))
        self.assertIn('--single-transaction', maria); self.assertIn('--all-databases', maria)
        self.assertIn('pg_dumpall', ' '.join(backup.dump_command({'kind': 'postgres', 'container': 'pg'})))

    def test_drill_restores_into_scratch_without_lock_and_network_less_db(self):
        p = dict(self.p, tier='test', scratch='/tmp/drill')
        argv = restore_drill._restore_argv(p, Path('/tmp/drill'), 'drill-restic')
        self.assertIn('/tmp/drill:/restore', argv); self.assertIn('--no-lock', argv)
        self.assertLess(argv.index('/tmp/drill:/restore'), argv.index(IMAGE))
        self.assertEqual(argv[:4], ['docker', 'run', '--name', 'drill-restic'])  # its own name, so the drill can remove it
        db = restore_drill.throwaway('mariadb', 'mariadb@sha256:' + 'b' * 64, 'x', 'pw')
        self.assertEqual(db[db.index('--network') + 1], 'none')



class DrillImportTests(unittest.TestCase):
    """P132: the drill waits for the real server, keeps the import's error lines, tries a cut-off import once more in
    a fresh container, and records a failed import in its report instead of stopping with a traceback."""

    def test_ready_means_the_real_server_answers_over_tcp(self):
        for kind, tool in (('postgres', 'pg_isready'), ('mariadb', 'mariadb')):
            calls = []

            def run(argv, **kw):
                calls.append(argv)
                return types.SimpleNamespace(returncode=0 if len(calls) == 3 else 1)
            restore_drill.wait_ready(kind, 'db', 'pw', run=run, sleep=lambda s: None)
            self.assertEqual(len(calls), 3)
            self.assertIn(tool, calls[0])
            self.assertEqual(calls[0][calls[0].index('-h') + 1], '127.0.0.1', kind)  # not the setup server's socket
        with self.assertRaises(RuntimeError):
            restore_drill.wait_ready('postgres', 'db', 'pw', run=lambda a, **k: types.SimpleNamespace(returncode=2),
                                     sleep=lambda s: None)

    def test_error_lines_are_kept_with_values_masked(self):
        stderr = ('psql:<stdin>:12: ERROR:  duplicate key value violates unique constraint "users_email_key"\n'
                  'DETAIL:  Key (email)=(someone@example.com) already exists.\n'
                  "ERROR: invalid input 'secret text' for (email)=(a@b.c)\n"
                  'server closed the connection unexpectedly\n' + 'ERROR: x\n' * 30).encode()
        lines = restore_drill.error_lines(stderr)
        self.assertEqual(len(lines), 20)
        self.assertTrue(lines[0].startswith('psql:<stdin>:12: ERROR:'))
        text = '\n'.join(lines)
        self.assertNotIn('someone@example.com', text)  # DETAIL lines with row values are not kept
        self.assertNotIn('secret text', text)
        self.assertNotIn('a@b.c', text)
        self.assertIn('server closed the connection unexpectedly', text)

    def test_the_container_is_removed_even_when_the_import_is_cut_off(self):
        docker, left = FakeDocker(import_exit=2), []
        with tempfile.TemporaryDirectory() as tmp:
            dump = Path(tmp) / 'identity.sql'
            dump.write_text('select 1;')
            code, errors, tables = restore_drill.import_dump('postgres', 'postgres@sha256:' + 'c' * 64, 'drill-x', dump, left,
                                                             run=docker, ready=lambda *a: None)
        self.assertEqual((code, tables), (2, None))
        self.assertEqual(errors, ['psql: error: server closed the connection unexpectedly'])
        self.assertEqual((left, docker.containers, docker.volumes), ([], set(), {'somebody-elses'}))

    def run_drill(self, outcomes, report=None):
        """A drill with one dump and the given import outcomes, one per attempt; a fourth value is what stayed behind."""
        tmp = Path(self.tmp.name)
        scratch = tmp / 'scratch'
        p = dict(profile(self.tmp.name), tier='test', scratch=str(scratch),
                 database_kinds={'identity': 'postgres'}, images={'postgres': 'postgres@sha256:' + 'c' * 64},
                 minimum_tables={'identity': 100})
        attempts = list(outcomes)
        real_run, real_import = restore_drill.subprocess.run, restore_drill.import_dump

        def fake_run(argv, **kw):  # the restic restore: put one dump where the drill reads it
            dumps = scratch / 'backup' / 'staging' / 'databases'
            dumps.mkdir(parents=True, exist_ok=True)
            (dumps / 'identity.sql').write_text('select 1;')
            return types.SimpleNamespace(returncode=0, stdout='')

        def fake_import(kind, image, name, dump, left):
            outcome = attempts.pop(0)
            if isinstance(outcome, BaseException):
                left.append('volume v1')
                raise outcome
            left += outcome[3:]
            return outcome[:3]
        restore_drill.subprocess.run = fake_run
        restore_drill.import_dump = fake_import
        try:
            return restore_drill.drill(p, report)
        finally:
            restore_drill.subprocess.run, restore_drill.import_dump = real_run, real_import

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def test_a_cut_off_import_is_tried_once_more(self):
        report = self.run_drill([(2, ['psql: error: server closed the connection unexpectedly'], None), (0, [], 230)])
        entry = report['databases']['identity']
        self.assertEqual((report['result'], entry['attempts'], entry['tables']), ('passed', 2, 230))
        self.assertEqual(entry['errors'], ['psql: error: server closed the connection unexpectedly'])

    def test_two_failed_imports_are_a_failed_drill_with_the_reason(self):
        report = self.run_drill([(2, ['psql: error: a'], None), (2, ['psql: error: b'], None)])
        self.assertEqual(report['result'], 'failed')
        self.assertEqual(report['import_failed'], {'identity': 2})
        self.assertEqual(report['databases']['identity']['errors'], ['psql: error: b'])
        self.assertIn('finished_at', report)

    def test_a_dump_without_a_kind_fails_by_name_and_the_others_still_run(self):
        tmp = Path(self.tmp.name)
        scratch = tmp / 'scratch'
        p = dict(profile(self.tmp.name), tier='test', scratch=str(scratch),
                 database_kinds={'identity': 'postgres'}, images={'postgres': 'postgres@sha256:' + 'c' * 64})
        real_run, real_import = restore_drill.subprocess.run, restore_drill.import_dump

        def fake_run(argv, **kw):
            dumps = scratch / 'backup' / 'staging' / 'databases'
            dumps.mkdir(parents=True, exist_ok=True)
            (dumps / 'identity.sql').write_text('select 1;')
            (dumps / 'chat-mas.sql').write_text('select 1;')
            return types.SimpleNamespace(returncode=0, stdout='')
        restore_drill.subprocess.run = fake_run
        restore_drill.import_dump = lambda kind, image, name, dump, left: (0, [], 230)
        try:
            report = restore_drill.drill(p)
        finally:
            restore_drill.subprocess.run, restore_drill.import_dump = real_run, real_import
        self.assertEqual(report['result'], 'failed')
        self.assertEqual(report['import_failed'], {'chat-mas': 'no kind in the drill profile'})
        self.assertEqual(report['databases']['identity']['tables'], 230)
        self.assertIn('finished_at', report)

    def test_too_few_tables_still_fails(self):
        report = self.run_drill([(0, [], 3)])
        self.assertEqual((report['result'], report['too_few_tables']), ('failed', {'identity': 3}))
        self.assertNotIn('left_behind', report)

    def test_something_left_fails_a_drill_whose_imports_are_good(self):
        report = self.run_drill([(0, [], 230, 'volume v1')])
        self.assertEqual((report['result'], report['left_behind']), ('failed', ['volume v1']))
        self.assertNotIn('import_failed', report)

    def test_something_left_by_the_first_of_two_imports_counts(self):
        report = self.run_drill([(2, [], None, 'volume v1'), (0, [], 230)])
        self.assertEqual((report['result'], report['left_behind']), ('failed', ['volume v1']))

    def test_a_drill_that_ends_early_still_has_its_report(self):
        for error in (RuntimeError('Throwaway database did not start'), SystemExit(143)):
            report = {}
            with self.assertRaises(type(error)):
                self.run_drill([error], report)
            self.assertEqual((report['result'], report['left_behind'], report['ended_early']),
                             ('failed', ['volume v1'], type(error).__name__))
            self.assertIn('finished_at', report)
            self.assertFalse((Path(self.tmp.name) / 'scratch').exists())

    def test_a_profile_that_is_not_valid_has_its_report_and_nothing_is_touched(self):
        keep = Path(self.tmp.name) / 'scratch'
        keep.mkdir()
        for wrong in ({'restic_image': 'restic/restic:latest'}, {'scratch': None}):
            report = {}
            with self.assertRaises((ValueError, TypeError)):
                restore_drill.drill(dict(profile(self.tmp.name), **{'scratch': str(keep), **wrong}), report)
            self.assertEqual((report['result'], report['databases']), ('failed', {}))
            self.assertIn('ended_early', report)
            self.assertIn('finished_at', report)
            self.assertTrue(keep.exists())

    @unittest.skipUnless(os.name == 'posix', 'signals to oneself')
    def test_a_stop_while_the_folder_is_removed_still_gives_a_whole_report(self):
        before, real = signal.getsignal(signal.SIGTERM), restore_drill.shutil.rmtree

        def rmtree(path, **kw):
            os.kill(os.getpid(), signal.SIGTERM)
            real(path, **kw)
        report = {}
        restore_drill.end_cleanly_when_stopped()
        restore_drill.shutil.rmtree = rmtree
        try:
            with self.assertRaises(SystemExit):
                self.run_drill([(0, [], 230, 'volume v1')], report)
        finally:
            restore_drill.shutil.rmtree = real
            signal.signal(signal.SIGTERM, before)
        self.assertEqual((report['result'], report['left_behind'], report['ended_early']), ('failed', ['volume v1'], 'SystemExit'))
        self.assertIn('finished_at', report)
        self.assertFalse((Path(self.tmp.name) / 'scratch').exists())


class FakeDocker:
    """Docker as the drill sees it: one database image that makes one volume, and a volume of somebody else.
    [stays]: how often removing does nothing; [on]: what else happens at a command, by its word."""

    def __init__(self, import_exit=0, stays=0, start=0, names=True, on=None):
        self.containers, self.volumes, self.calls = set(), {'somebody-elses'}, []
        self.import_exit, self.stays, self.start, self.names, self.on = import_exit, stays, start, names, on or {}

    def __call__(self, argv, check=False, **kw):
        self.calls.append(argv)
        code, out = 0, ''
        word = 'import' if '-i' in argv else argv[1]
        if word == 'run':
            code = self.start
            if not code:
                self.containers.add(argv[argv.index('--name') + 1]); self.volumes.add('v1')
        elif word == 'inspect':
            code = 0 if self.names and argv[-1] in self.containers else 1
            out = json.dumps([{'Type': 'volume', 'Name': 'v1'}, {'Type': 'bind', 'Source': '/x'}])
        elif word == 'ps':
            out = '\n'.join(self.containers)
        elif word == 'volume':
            out = '\n'.join(self.volumes)
        elif word == 'import':
            code = self.import_exit
        elif word == 'rm':
            if self.stays:
                self.stays -= 1
            elif argv[-1] in self.containers:
                self.containers.discard(argv[-1])
                if '-v' in argv: self.volumes.discard('v1')
        if word in self.on: self.on[word]()
        if check and code: raise subprocess.CalledProcessError(code, argv)
        return types.SimpleNamespace(returncode=code, stdout=out, stderr=b'psql: error: server closed the connection unexpectedly' if code else b'')


class DrillTidyTests(unittest.TestCase):
    """The drill removes its databases' storage and fails when something of its own is left."""

    def run_import(self, docker, ready=lambda *a: None):
        left, count = [], restore_drill.count_tables
        restore_drill.count_tables = lambda *a: 230
        try:
            with tempfile.TemporaryDirectory() as tmp:
                dump = Path(tmp) / 'identity.sql'
                dump.write_text('select 1;')
                restore_drill.import_dump('postgres', 'postgres@sha256:' + 'c' * 64, 'drill-x', dump, left, run=docker,
                                          ready=ready, sleep=lambda s: None)
        except BaseException as error:
            return left, error
        finally:
            restore_drill.count_tables = count
        return left, None

    def assertTidy(self, docker, left):
        self.assertEqual((left, docker.containers, docker.volumes), ([], set(), {'somebody-elses'}))

    def test_a_container_goes_with_its_own_storage_only(self):
        docker = FakeDocker()
        self.assertTidy(docker, self.run_import(docker)[0])
        self.assertIn(['docker', 'rm', '-f', '-v', 'drill-x'], docker.calls)
        self.assertFalse([c for c in docker.calls if 'prune' in c or c[:3] == ['docker', 'volume', 'rm']])

    def test_a_removal_that_takes_a_moment_is_waited_for(self):
        docker = FakeDocker(stays=3)
        self.assertTidy(docker, self.run_import(docker)[0])

    def test_what_stays_is_named(self):
        self.assertEqual(self.run_import(FakeDocker(stays=99))[0], ['container drill-x', 'volume v1'])

    def test_storage_somebody_holds_is_named(self):
        docker = FakeDocker()
        docker.on = {'rm': lambda: docker.volumes.add('v1')}
        self.assertEqual(self.run_import(docker)[0], ['volume v1'])

    def test_a_list_docker_does_not_give_is_no_proof(self):
        broken = lambda argv, **kw: types.SimpleNamespace(returncode=1, stdout='')
        self.assertEqual(restore_drill.still_there('x', ['v1'], run=broken), ['container x', 'volume v1'])

    def test_storage_docker_does_not_name_fails_too(self):
        self.assertEqual(self.run_import(FakeDocker(names=False))[0], ['storage of drill-x (Docker did not name it)'])

    def test_a_database_that_never_answers_is_removed(self):
        def ready(*_): raise RuntimeError('Throwaway database did not start')
        docker = FakeDocker()
        left, error = self.run_import(docker, ready)
        self.assertTidy(docker, left)
        self.assertIsInstance(error, RuntimeError)

    def test_a_container_that_did_not_start_leaves_nothing_and_keeps_its_error(self):
        docker = FakeDocker(start=125)
        left, error = self.run_import(docker)
        self.assertTidy(docker, left)
        self.assertIsInstance(error, subprocess.CalledProcessError)

    @unittest.skipUnless(os.name == 'posix', 'signals to oneself')
    def test_a_stop_at_any_moment_clears_up_first(self):
        before = signal.getsignal(signal.SIGTERM)
        try:
            for word in ('run', 'inspect', 'import', 'rm', 'ps', 'volume'):
                restore_drill.end_cleanly_when_stopped()
                docker = FakeDocker(on={word: lambda: os.kill(os.getpid(), signal.SIGTERM)})
                left, error = self.run_import(docker)
                with self.subTest(word):
                    self.assertTidy(docker, left)
                    self.assertIsInstance(error, SystemExit)
                    self.assertEqual(error.code, 128 + signal.SIGTERM)
        finally:
            signal.signal(signal.SIGTERM, before)


class SnapshotGuardTests(unittest.TestCase):
    """The guard removes only its own oldest snapshots and keeps at least 7."""
    def test_guard_prunes_only_its_own_snapshots(self):
        import os, subprocess
        script = ROOT / 'integrations/backup/zfs-snapshot-guard.sh'
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / 'log'
            snaps = ['pool/s3@other-1'] + ['pool/s3@backup-guard-2026-01-%02d_0500' % d for d in range(1, 11)]
            fake = Path(tmp) / 'zfs'
            fake.write_text('#!/bin/sh\necho "$@" >> %s\nif [ "$1" = list ] && [ "$3" = "-t" ]; then printf "%%s\\n" %s; fi\n'
                            % (log, ' '.join(snaps)))
            fake.chmod(0o755)
            env = dict(os.environ, PATH=tmp + ':' + os.environ['PATH'])
            subprocess.run(['sh', str(script), 'pool/s3', '8'], check=True, env=env)
            calls = log.read_text().splitlines()
            destroyed = [c.split()[1] for c in calls if c.startswith('destroy')]
            self.assertEqual(destroyed, ['pool/s3@backup-guard-2026-01-01_0500', 'pool/s3@backup-guard-2026-01-02_0500'])
            self.assertTrue(any(c.startswith('snapshot pool/s3@backup-guard-') for c in calls))
            self.assertNotIn('destroy pool/s3@other-1', calls)
            bad = subprocess.run(['sh', str(script), 'pool/s3', '3'], env=env, capture_output=True)
            self.assertNotEqual(bad.returncode, 0)



class DrillSqliteTests(unittest.TestCase):
    """P201: the private network's control server keeps its state in SQLite; the drill opens the restored copy."""

    def _tree(self):
        import sqlite3
        import tempfile
        root = Path(tempfile.mkdtemp())
        db = root / 'staging/stopped/headscale/data/db.sqlite'
        db.parent.mkdir(parents=True)
        connection = sqlite3.connect(str(db))
        for name in ('users', 'nodes', 'pre_auth_keys'):
            connection.execute('create table %s (id integer primary key)' % name)
        connection.commit(); connection.close()
        return root

    def test_an_intact_database_counts_its_tables(self):
        entry = restore_drill.check_sqlite(self._tree(), 'staging/stopped/headscale/data/db.sqlite')
        self.assertEqual((entry['integrity'], entry['tables']), ('ok', 3))

    def test_a_missing_or_damaged_database_fails(self):
        root = self._tree()
        self.assertNotIn('tables', restore_drill.check_sqlite(root, 'staging/stopped/headscale/data/nothing.sqlite'))
        bad = root / 'staging/stopped/headscale/data/bad.sqlite'
        bad.write_bytes(b'not a database' * 100)
        entry = restore_drill.check_sqlite(root, 'staging/stopped/headscale/data/bad.sqlite')
        self.assertNotIn('tables', entry)

    def test_paths_stay_inside_the_restored_backup(self):
        for bad in ('/etc/passwd', '../outside.sqlite'):
            with self.assertRaises(ValueError):
                restore_drill.check_sqlite(self._tree(), bad)

if __name__ == '__main__':
    unittest.main(verbosity=2)
