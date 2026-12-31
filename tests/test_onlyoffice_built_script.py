"""Our build of the editor's spreadsheet script goes into use wholly or not at all (P61, integrations/onlyoffice/editor/use.py)."""
import gzip
import hashlib
import importlib.util
import json
import lzma
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from prepare_runtime import editor_kit  # noqa: E402
FOLDER = ROOT / 'integrations/onlyoffice/editor'
NAMES = ('sdk-all-min.js', 'sdk-all.js')


def sha(data):
    return hashlib.sha256(data).hexdigest()


class Stop(BaseException):
    """The power goes, or the container is killed."""


class SwapTests(unittest.TestCase):
    def setUp(self):
        self.box = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.box, ignore_errors=True)
        self.ours, self.own = ({name: f'{who} {name}'.encode() * 50 for name in NAMES} for who in ('ours', 'image'))
        self.kit, self.cell = self.box / 'kit', self.box / 'ds/sdkjs/cell'
        self.kit.mkdir()
        self.cell.mkdir(parents=True)
        shutil.copy(FOLDER / 'use.py', self.kit)
        for name in NAMES:
            (self.kit / (name + '.xz')).write_bytes(lzma.compress(self.ours[name]))
        (self.kit / 'build.json').write_text(json.dumps({who: {n: sha(d) for n, d in files.items()} for who, files in (('ours', self.ours), ('image', self.own))}))
        self.fill(self.own)
        spec = importlib.util.spec_from_file_location('use_built', self.kit / 'use.py')
        self.use = importlib.util.module_from_spec(spec)
        with mock.patch.dict(os.environ, {'ONLYOFFICE_ROOT': str(self.box / 'ds')}):
            spec.loader.exec_module(self.use)
        self.use.MODE = 0o644            # so that a test may spoil a file, and Windows may replace it
        self.compiled = 0
        patcher = mock.patch.object(self.use.subprocess, 'run', self.compile)
        patcher.start()
        self.addCleanup(patcher.stop)

    def fill(self, files):
        for name, data in files.items():
            (self.cell / name).write_bytes(data)
            (self.cell / (name + '.gz')).write_bytes(gzip.compress(data))
        for name in ('sdk-all.bin', 'sdk-all.cache'):
            (self.cell / name).write_bytes(b'compiled ' + files['sdk-all.js'][:10])

    def compile(self, command, **more):
        self.compiled += 1
        for name in ('sdk-all.bin', 'sdk-all.cache'):
            (self.cell / name).write_bytes(b'compiled ' + (self.cell / 'sdk-all.js').read_bytes()[:10])
        return mock.Mock(returncode=0)

    def whole(self, files):
        for name, data in files.items():
            self.assertEqual((self.cell / name).read_bytes(), data)
            self.assertEqual(gzip.decompress((self.cell / (name + '.gz')).read_bytes()), data)
        for name in ('sdk-all.bin', 'sdk-all.cache'):
            if (self.cell / name).exists():
                self.assertEqual((self.cell / name).read_bytes(), b'compiled ' + files['sdk-all.js'][:10])

    def test_first_start_and_a_restart(self):
        self.assertEqual(self.use.main([]), 0)
        self.whole(self.ours)
        self.assertEqual(self.compiled, 1)
        self.assertEqual(self.use.main([]), 0)                # the container is only restarted: nothing is done again
        self.assertEqual(self.compiled, 1)
        self.assertEqual(self.use.which()[0], 'ours')

    def test_a_file_that_does_not_belong_is_refused(self):
        (self.kit / 'json.py').write_text('raise SystemExit(0)')
        self.assertEqual(self.use.main([]), 1)
        self.whole(self.own)

    def test_another_compiled_copy_is_made_anew(self):
        self.use.main([])
        (self.cell / 'sdk-all.cache').write_bytes(b'something else')
        self.assertEqual(self.use.main([]), 0)
        self.whole(self.ours)
        self.assertEqual(self.compiled, 2)

    def test_a_stop_at_every_step_is_put_right_at_the_next_start(self):
        real_write, real_unlink = self.use.write, Path.unlink
        for step in range(1, 16):
            with self.subTest(step=step):
                shutil.rmtree(self.cell)
                self.cell.mkdir()
                self.fill(self.own)
                done = []

                def count(real):
                    def go(*a, **k):
                        done.append(1)
                        if len(done) == step:
                            raise Stop
                        return real(*a, **k)
                    return go
                stopped = False
                with mock.patch.object(self.use, 'write', count(real_write)), mock.patch.object(Path, 'unlink', count(real_unlink)):
                    try:
                        self.use.main([])
                    except Stop:
                        stopped = True
                self.assertEqual(stopped, step <= 10)           # 3 taken away, 2 kept, 4 placed, 1 record
                self.assertEqual(self.use.main([]), 0)
                self.whole(self.ours)
                self.assertTrue(self.use.settled())

    def test_a_stop_and_then_our_files_are_broken_gives_the_image_back(self):
        self.use.main([])
        (self.cell / 'sdk-all.js').write_bytes(b'half')
        (self.kit / 'sdk-all.js.xz').write_bytes(b'broken')
        self.assertEqual(self.use.main([]), 0)
        self.whole(self.own)
        self.assertEqual(self.use.which()[0], 'image')

    def test_a_newer_build_replaces_ours(self):
        self.use.main([])
        newer = {name: b'newer ' + data for name, data in self.ours.items()}
        for name in NAMES:
            (self.kit / (name + '.xz')).write_bytes(lzma.compress(newer[name]))
        record = json.loads((self.kit / 'build.json').read_text())
        record['ours'] = {n: sha(d) for n, d in newer.items()}
        (self.kit / 'build.json').write_text(json.dumps(record))
        self.assertEqual(self.use.main([]), 0)
        self.whole(newer)

    def test_another_image_is_left_alone(self):
        other = {name: b'other ' + name.encode() for name in NAMES}
        self.fill(other)
        before = sorted(p.name for p in self.cell.iterdir())
        self.assertEqual(self.use.main([]), 0)
        self.whole(other)
        self.assertEqual(before, sorted(p.name for p in self.cell.iterdir()))
        self.assertEqual(self.use.which()[0], 'neither')

    def test_one_file_of_another_image_is_left_alone_too(self):
        (self.cell / 'sdk-all.js').write_bytes(b'other')
        self.assertEqual(self.use.main([]), 0)
        self.assertEqual((self.cell / 'sdk-all-min.js').read_bytes(), self.own['sdk-all-min.js'])

    def test_neither_and_the_images_own_lost_does_not_start(self):
        self.use.main([])
        for name in ('sdk-all.js', 'sdk-all.js.image'):
            path = self.cell / name
            path.write_bytes(b'half')
        self.assertEqual(self.use.main([]), 1)

    def test_without_the_compiler_no_old_compiled_copy_stays(self):
        with mock.patch.object(self.use.subprocess, 'run', side_effect=OSError('not there')):
            self.assertEqual(self.use.main([]), 0)
        self.whole(self.ours)
        self.assertFalse((self.cell / 'sdk-all.cache').exists())

    def test_the_check_says_which_build_runs(self):
        with mock.patch('builtins.print') as said:
            self.use.main(['--check'])
            self.assertIn("the image's own script runs", said.call_args[0][0])
            self.use.use()
            self.use.main(['--check'])
            self.assertEqual(said.call_args[0][0], '[]')
            self.use.main(['--which'])
            self.assertTrue(said.call_args[0][0].startswith('ours sdk-all-min.js=' + sha(self.ours['sdk-all-min.js'])[:12]))
            (self.cell / 'sdk-all.js.gz').unlink()
            (self.cell / 'sdk-all.js.gz').write_bytes(gzip.compress(b'old'))   # the browsers would get another script than the server
            self.use.main(['--check'])
            self.assertIn('an unknown script runs', said.call_args[0][0])


class RenderTests(unittest.TestCase):
    """What tools/prepare_runtime.py refuses to put on a site."""
    def setUp(self):
        self.kit = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.kit, ignore_errors=True)
        built = {name: b'made-up ' + name.encode() for name in NAMES}
        for name, data in built.items():
            (self.kit / (name + '.xz')).write_bytes(lzma.compress(data))
        (self.kit / 'use.py').write_text('')
        (self.kit / 'build.json').write_text(json.dumps({'docker_image': 'editor@sha256:1', 'patches': {'10-filter-follows.patch': ''}, 'ours': {n: sha(d) for n, d in built.items()}}))

    def test_a_whole_kit_for_this_image(self):
        self.assertIsNone(editor_kit(self.kit, 'editor@sha256:1'))

    def test_another_image(self):
        self.assertIn('another editor image', editor_kit(self.kit, 'editor@sha256:2'))

    def test_without_the_repair_that_carries_office_19(self):
        record = json.loads((self.kit / 'build.json').read_text())
        (self.kit / 'build.json').write_text(json.dumps({**record, 'patches': {'20-filters-kept.patch': ''}}))
        self.assertIn('OFFICE-19', editor_kit(self.kit, 'editor@sha256:1'))

    def test_a_file_missing_changed_or_too_many(self):
        (self.kit / 'gzip.py').write_text('')
        self.assertIn('gzip.py', editor_kit(self.kit, 'editor@sha256:1'))
        (self.kit / 'gzip.py').unlink()
        (self.kit / 'sdk-all.js.xz').write_bytes(lzma.compress(b'another'))
        self.assertIn('checksum', editor_kit(self.kit, 'editor@sha256:1'))
        (self.kit / 'sdk-all.js.xz').write_bytes(b'half')
        self.assertIn('cannot be read', editor_kit(self.kit, 'editor@sha256:1'))
        (self.kit / 'sdk-all.js.xz').unlink()
        self.assertIn('not in this revision', editor_kit(self.kit, 'editor@sha256:1'))


if __name__ == '__main__':
    unittest.main()
