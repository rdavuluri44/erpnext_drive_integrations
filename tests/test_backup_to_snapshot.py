"""P39: a restored backup becomes the same snapshot archive the exporter writes."""
import contextlib
import io
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import types
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import backup_to_snapshot as b  # noqa: E402
import snapshot_archive  # noqa: E402

SOURCE = (ROOT / 'tools/backup_to_snapshot.py').read_text()
EXPORTER = (ROOT / 'tools/export_snapshot.py').read_text()
PINNED = {'mariadb': 'mariadb@sha256:' + 'a' * 64, 'postgres': 'postgres@sha256:' + 'b' * 64}


def config(**changes):
    value = {'restore_root': '/data/p39/restore/backup', 'images': dict(PINNED), 'erp_site': 'erp.internal',
             'source_instance': 'production', 'layout': {key: 'x/' + key for key in b.LAYOUT_KEYS}}
    value.update(changes)
    return value


class BackupToSnapshotTests(unittest.TestCase):
    def test_validation(self):
        b.validate(config())
        with self.assertRaises(ValueError):
            b.validate(config(images={'mariadb': 'mariadb:latest', 'postgres': PINNED['postgres']}))
        with self.assertRaises(ValueError):
            b.validate(config(layout={**{k: 'x' for k in b.LAYOUT_KEYS}, 'drive_data': '/etc'}))
        with self.assertRaises(ValueError):
            b.validate(config(layout={**{k: 'x' for k in b.LAYOUT_KEYS}, 'mail_data': '../x'}))
        with self.assertRaises(ValueError):
            b.validate(config(erp_site='../site'))

    def test_dumps_match_the_exporter(self):
        # Same data exclusions as the live exporter: no sessions or tokens.
        self.assertIn(b.ERP_DUMP, EXPORTER)
        self.assertIn(b.DMS_DUMP, EXPORTER)

    def test_counts_match_the_exporter(self):
        exporter = re.search(r"tables=\[([^\]]*)\]", EXPORTER).group(1)
        mine = re.search(r"tables = \[([^\]]*)\]", SOURCE).group(1)
        self.assertEqual([t.strip(" '") for t in exporter.split(',')], [t.strip(" '") for t in mine.split(',')])
        self.assertIn("'SELECT COUNT(*) FROM `tabFile` WHERE is_folder=0'", SOURCE)

    def test_archive_content_is_what_the_loader_accepts(self):
        for name in ['erp.sql.gz', 'dms.sql.gz', 'drive-runtime.private.yaml', 'document-jobs.sqlite3',
                     'document-enrollment.json']:
            self.assertIn(name, snapshot_archive.FILES)
            self.assertIn("'" + name + "'", SOURCE)
        for name in ['erp-files', 'dms-media', 'dms-data', 'dms-consume', 'drive-data', 'mail-data', 'mail-config']:
            self.assertIn(name, snapshot_archive.DIRECTORIES)
        self.assertIn("'code_included': False, 'identity_database_included': False", SOURCE)
        self.assertIn("exclude=['web/assets']", SOURCE)

    def test_throwaway_databases_have_no_network(self):
        self.assertIn("'--network', 'none'", SOURCE)

    def convert(self, starts=(0, 0), held=(), error=LookupError('the first error')):
        """convert() until its databases are gone; loading a dump gives [error] when there is one. Docker is
        played by a dictionary: container -> storage."""
        there, volumes, codes = {}, set(), list(starts)

        def run(argv, check=False, **kw):
            code, out = 0, ''
            if argv[1] == 'run':
                code, name = codes.pop(0), argv[argv.index('--name') + 1]
                if not code:
                    there[name] = 'storage-' + name.split('-')[2]; volumes.add(there[name])
            elif argv[1] == 'inspect':
                code = 0 if argv[-1] in there else 1
                out = json.dumps([{'Type': 'volume', 'Name': there.get(argv[-1])}])
            elif argv[1] == 'rm':
                self.assertEqual(argv[:4], ['docker', 'rm', '-f', '-v'])
                gone = there.pop(argv[-1], None)
                if gone not in held: volumes.discard(gone)
            elif argv[1] == 'ps':
                out = '\n'.join(there)
            elif argv[1] == 'volume':
                out = '\n'.join(volumes)
            if check and code: raise subprocess.CalledProcessError(code, argv)
            return types.SimpleNamespace(returncode=code, stdout=out)

        def load(*_):
            if error: raise error
        said = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp:
            site = Path(tmp) / 'restore/x/erp_sites/erp.internal'
            site.mkdir(parents=True)
            (site / 'site_config.json').write_text('{"db_name": "_abc"}')
            names = ('wait_ready', 'load', 'dms_database', 'dump_gz', '_counts', 'running')
            real, running = [getattr(b, name) for name in names], b.running
            b.wait_ready, b.load, b.dms_database, b.dump_gz, b._counts = lambda *a: None, load, lambda *a: 'dms', lambda *a: None, lambda *a: {}
            b.running = lambda argv, name, left: running(argv, name, left, run=run, sleep=lambda s: None)
            try:
                with contextlib.redirect_stderr(said):
                    b.convert(config(restore_root=str(Path(tmp) / 'restore'), output=tmp + '/out', work_root=tmp + '/work'))
            except Exception as ended:
                return there, volumes, ended, said.getvalue()
            finally:
                for name, value in zip(names, real): setattr(b, name, value)

    def test_both_databases_go_with_their_storage(self):
        there, volumes, error, said = self.convert()
        self.assertEqual((there, volumes, said), ({}, set(), ''))
        self.assertIsInstance(error, LookupError)

    def test_the_first_goes_when_the_second_does_not_start(self):
        there, volumes, error, _ = self.convert(starts=(0, 125))
        self.assertEqual((there, volumes), ({}, set()))
        self.assertIsInstance(error, subprocess.CalledProcessError)

    def test_what_is_left_is_said_and_does_not_hide_the_first_error(self):
        _, _, error, said = self.convert(held=('storage-dms',))
        self.assertIsInstance(error, LookupError)
        self.assertEqual(said, 'Left behind: volume storage-dms\n')

    def test_what_is_left_alone_is_an_error(self):
        _, _, error, said = self.convert(held=('storage-dms',), error=None)
        self.assertIsInstance(error, RuntimeError)
        self.assertEqual(said, 'Left behind: volume storage-dms\n')


if __name__ == '__main__':
    unittest.main()
