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


class StartTests(SwapTests):
    """The files of the editors' start (OFFICE-37), beside the script; every test of the script holds with them there too."""
    PARTS = {'common/lib/One.js': b'one', 'pdfeditor/Two.js': b'two'}

    def setUp(self):
        super().setUp()
        self.apps = self.box / 'ds/web-apps/apps'
        for name, data in self.PARTS.items():
            for folder, text in ((self.kit / 'start', b'ours ' + data), (self.apps, data)):
                (folder / name).parent.mkdir(parents=True, exist_ok=True)
                (folder / name).write_bytes(text)
        (self.kit / 'start/files.json').write_text(json.dumps({'files': {n: {'image': sha(d), 'ours': sha(b'ours ' + d)} for n, d in self.PARTS.items()}}))

    def packed(self):
        for name in self.PARTS:
            (self.apps / (name + '.gz')).write_bytes(gzip.compress((self.apps / name).read_bytes()))

    def runs(self, ours, packed=False):
        for name, data in self.PARTS.items():
            wanted = (b'ours ' if ours else b'') + data
            self.assertEqual((self.apps / name).read_bytes(), wanted)
            self.assertEqual((self.apps / (name + '.gz')).exists(), packed)
            if packed:
                self.assertEqual(gzip.decompress((self.apps / (name + '.gz')).read_bytes()), wanted)

    def test_first_start_the_image_packs_later_and_a_restart(self):
        self.assertEqual(self.use.main([]), 0)
        self.runs(True)
        self.packed()                                     # what the image does after our step
        self.assertEqual(self.use.main([]), 0)
        self.runs(True, packed=True)

    def test_packed_copies_that_are_there_change_too(self):
        self.packed()
        self.assertEqual(self.use.main([]), 0)
        self.runs(True, packed=True)

    def test_a_stop_at_every_step_of_the_start(self):
        real, steps = self.use.write, 0
        for step in range(1, 9):
            with self.subTest(step=step):
                shutil.rmtree(self.apps)
                for name, data in self.PARTS.items():
                    (self.apps / name).parent.mkdir(parents=True, exist_ok=True)
                    (self.apps / name).write_bytes(data)
                self.packed()
                done = []

                def write(*a):
                    done.append(1)
                    if len(done) == step:
                        raise Stop
                    return real(*a)
                with mock.patch.object(self.use, 'write', write):
                    try:
                        self.use.use_start()
                    except Stop:
                        steps += 1
                self.assertEqual(self.use.main([]), 0)
                self.runs(True, packed=True)
        self.assertEqual(steps, 6)                        # 2 kept, 2 placed, 2 packed

    def test_one_of_our_files_broken_gives_all_of_the_images_own(self):
        self.packed()
        self.use.main([])
        (self.kit / 'start/pdfeditor/Two.js').write_bytes(b'broken')
        self.assertEqual(self.use.main([]), 0)            # ours are still in use, whole
        (self.apps / 'common/lib/One.js').write_bytes(b'half')
        self.assertEqual(self.use.main([]), 0)
        self.runs(False, packed=True)

    def test_one_file_of_another_image_changes_none(self):
        (self.apps / 'pdfeditor/Two.js').write_bytes(b'newer')
        self.assertEqual(self.use.main([]), 0)
        self.assertEqual((self.apps / 'common/lib/One.js').read_bytes(), b'one')
        self.assertFalse(list(self.apps.rglob('*.image')))
        self.whole(self.ours)                             # the script does not need them

    def test_neither_and_the_images_own_file_lost_does_not_start(self):
        self.use.main([])
        for name in ('One.js', 'One.js.image'):
            (self.apps / 'common/lib' / name).write_bytes(b'half')
        self.assertEqual(self.use.main([]), 1)

    def test_a_newer_copy_of_ours_replaces_the_older(self):
        self.use.main([])
        self.packed()
        record = json.loads((self.kit / 'start/files.json').read_text())
        for name, data in self.PARTS.items():
            (self.kit / 'start' / name).write_bytes(b'newer ' + data)
            record['files'][name]['ours'] = sha(b'newer ' + data)
        (self.kit / 'start/files.json').write_text(json.dumps(record))
        self.assertEqual(self.use.main([]), 0)
        self.assertEqual(gzip.decompress((self.apps / 'pdfeditor/Two.js.gz').read_bytes()), b'newer two')

    test_the_check_says_which_build_runs = None           # here the check has more to say: the next one

    def test_the_check_names_the_start(self):
        self.use.use()
        with mock.patch('builtins.print') as said:
            self.use.main(['--check'])
            self.assertIn("the start: the image's own files run", said.call_args[0][0])
            self.use.main([])
            self.use.main(['--check'])
            self.assertEqual(said.call_args[0][0], '[]')
            (self.apps / 'pdfeditor/Two.js.gz').write_bytes(gzip.compress(b'old'))
            self.use.main(['--check'])
            self.assertIn('the start: unknown files run', said.call_args[0][0])


class KeptStartTests(unittest.TestCase):
    """The files kept for the sites, and the list they are made from (integrations/onlyoffice/source/start_files.py)."""
    def setUp(self):
        spec = importlib.util.spec_from_file_location('start_files', ROOT / 'integrations/onlyoffice/source/start_files.py')
        self.made = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.made)

    def test_they_are_the_images_own_with_our_additions_and_nothing_else(self):
        self.assertEqual(self.made.proves(), [])

    def test_ours_come_last_so_what_the_function_is_given_stays(self):
        for name, (theirs, more) in self.made.FILES.items():
            now = self.made.longer(theirs, more)
            parts = lambda text: [line.strip(" ',") for line in text.replace('define([', '').replace('], function', '').splitlines() if line.strip()]
            self.assertEqual(parts(now), parts(theirs) + more, name)

    def test_make_says_every_file_of_another_list_and_writes_none(self):
        box = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, box)
        names = list(self.made.FILES)
        for name in names[:-1]:                           # the last one is missing
            (box / 'apps' / name).parent.mkdir(parents=True, exist_ok=True)
            (box / 'apps' / name).write_bytes(b'another' if name == names[0] else self.made.FILES[name][0].encode())
        with mock.patch.object(self.made, 'KIT', box / 'kit'), self.assertRaises(SystemExit) as said:
            self.made.make(box / 'apps')
        self.assertEqual(str(said.exception).splitlines()[1:], [names[0], names[-1]])
        self.assertFalse((box / 'kit').exists())


class StartCountTests(unittest.TestCase):
    """The count of start_trial.py: what an opening is counted as, and the rule that was set down before the count."""
    def setUp(self):
        spec = importlib.util.spec_from_file_location('start_trial', ROOT / 'integrations/onlyoffice/start_trial.py')
        self.trial = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.trial)

    def test_what_came_of_an_opening(self):
        gone = {'did not load': ['a.js: net::ERR_ABORTED, the page, after 0.1 s']}
        for opened, errors, more, what in ((True, [], gone, 'opened'), (False, ['Script error for "a"'], gone, self.trial.MISSING), (False, ['Load timeout for modules: a'], {}, self.trial.MISSING),
                                           (False, [], gone, self.trial.MISSING), (False, ['x.extend is not a function'], gone, 'a script came too early'), (False, [], {}, 'no error told')):
            self.assertEqual(self.trial.went({'opened': opened, 'errors': errors, **more}), what, (errors, more))

    def kinds(self, tries=100, more=()):
        t = self.trial
        return {**{(t.CHOSEN, way, 'opened'): tries for way in t.WAYS}, **{(t.CHOSEN, way, 'a script came too early'): 5 for way in t.WAYS}, **{key: 1 for key in more}}

    def test_what_decides(self):
        t = self.trial
        kept, waited, just = [(t.CHOSEN, way, t.MISSING) for way in t.WAYS]
        for more, good, starts in (((kept, just), False, 'a repair is due'), (((t.FILLING, t.KEPT, t.MISSING),), False, 'a repair is due'), ((waited, just), False, 'not decided: it happens after'),
                                   ((just,), True, "the trial's own doing"), ((), True, 'it did not come again'), ((just, (t.FILLING, t.KEPT, t.SILENT)), False, 'not decided: files did not open')):
            said = t.decided(self.kinds(more=more))
            self.assertEqual((said[0], said[1].startswith(starts)), (good, True), (more, said))

    def test_too_few_tries_decide_nothing(self):
        t = self.trial
        self.assertFalse(t.decided({})[0])
        for way in t.WAYS:
            for more in ((), ((t.CHOSEN, t.JUST, t.MISSING),)):
                kinds = {**self.kinds(more=more), (t.CHOSEN, way, 'opened'): 98, (t.FILLING, way, 'opened'): 900}
                self.assertEqual(t.decided(kinds)[0], False, (way, more))
                self.assertIn('not decided: fewer than 100', t.decided(kinds)[1])
        self.assertIn('a repair is due', t.decided({(t.CHOSEN, t.KEPT, t.MISSING): 1})[1], 'a failure without clearing needs no number')

    def test_all_jobs_are_read_together(self):
        t, folder = self.trial, Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        for side in ('ours', 'image'):
            for job in (1, 2, 3):
                (folder / f'source-{side}-loads{job}').mkdir()
                (folder / f'source-{side}-loads{job}/loads.txt').write_text('Chrome 1\n' + ''.join(f'COUNT {t.CHOSEN}; {way}; opened: 40\n' for way in t.WAYS), encoding='utf-8')
        with mock.patch('builtins.print') as told:
            self.assertEqual(t.decide(folder), 0)
            self.assertIn('0 of 120', told.call_args[0][0])
            (folder / 'source-ours-loads2/loads.txt').unlink()
            self.assertEqual(t.decide(folder), 1, 'one job is gone: 80 tries')
            shutil.rmtree(folder / 'source-image-loads1'), shutil.rmtree(folder / 'source-image-loads2'), shutil.rmtree(folder / 'source-image-loads3')
            self.assertEqual(t.decide(folder), 1)
            self.assertIn('not counted', told.call_args[0][0])

    def test_a_script_is_named_whatever_stopped_the_opening(self):
        said = {'opened': False, 'errors': ['x.extend is not a function', 'y is not a function', 'Script error for "common/a", needed by: b'], 'did not load': ['common/a.js: net::ERR_ABORTED']}
        self.assertEqual(self.trial.went(said), self.trial.MISSING, 'the third error counts too')
        self.assertEqual(self.trial.scripts_missed(said), ['common/a', 'common/a.js: net::ERR_ABORTED'])

    def test_what_counts_as_broken_off_by_the_browser(self):
        gone, missed = ['a.js: net::ERR_ABORTED, the page, after 0.8 s'], 'Script error for "a"'
        for opened, errors, more, right in ((False, [missed], {'did not load': gone}, True), (True, [missed], {'did not load': gone}, False), (False, [missed], {}, False), (False, [], {'did not load': gone}, False),
                                            (False, [missed, 'x.extend is not a function'], {'did not load': gone}, False), (False, ['Load timeout for modules: a'], {'did not load': gone}, False),
                                            (False, [missed], {'did not load': gone + ['b.js: net::ERR_FAILED, the page, after 0.8 s']}, False)):
            self.assertEqual(self.trial.broken_off({'opened': opened, 'errors': errors, **more}), right, (opened, errors, more))

    def test_both_faults_in_one_opening_are_told(self):
        t, gone, early, missed = self.trial, ['a.js: net::ERR_ABORTED'], 'x.extend is not a function', 'Script error for "a"'
        for opened, errors, more, both in ((False, [early, missed], {}, True), (False, [early], {'did not load': gone}, True), (False, [missed], {'did not load': gone}, False),
                                           (False, [early], {}, False), (True, [early], {'did not load': gone}, False)):
            self.assertEqual(t.two_faults({'opened': opened, 'errors': errors, **more}), both, (opened, errors, more))
        good, says = t.decided({**self.kinds(), (t.BOTH, t.KEPT, t.MISSING): 2})
        self.assertEqual((good, says.endswith('in the same opening: 2')), (True, True), 'it is told, and counted nowhere else')

    def test_each_part_is_left_out_in_all_three_ways(self):
        self.assertEqual([{(part * 3 + n) % 3 for n in range(3)} for part in range(len(self.trial.LATE))], [{0, 1, 2}] * len(self.trial.LATE))
        self.assertEqual(len(self.trial.WAYS), 3)


class RenderTests(unittest.TestCase):
    """What tools/prepare_runtime.py refuses to put on a site."""
    def setUp(self):
        self.kit = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.kit, ignore_errors=True)
        built = {name: b'made-up ' + name.encode() for name in NAMES}
        for name, data in built.items():
            (self.kit / (name + '.xz')).write_bytes(lzma.compress(data))
        (self.kit / 'use.py').write_text('')
        (self.kit / 'start/lib').mkdir(parents=True)
        (self.kit / 'start/lib/One.js').write_bytes(b'one')
        (self.kit / 'start/files.json').write_text(json.dumps({'docker_image': 'editor@sha256:1', 'files': {'lib/One.js': {'ours': sha(b'one')}}}))
        (self.kit / 'build.json').write_text(json.dumps({'docker_image': 'editor@sha256:1', 'patches': {'10-filter-follows.patch': ''}, 'ours': {n: sha(d) for n, d in built.items()}}))

    def test_a_whole_kit_for_this_image(self):
        self.assertIsNone(editor_kit(self.kit, 'editor@sha256:1'))

    def test_the_files_of_the_start(self):
        (self.kit / 'start/lib/Two.js').write_bytes(b'two')
        self.assertIn('more or less', editor_kit(self.kit, 'editor@sha256:1'))
        (self.kit / 'start/lib/Two.js').unlink()
        (self.kit / 'start/lib/One.js').write_bytes(b'another')
        self.assertIn('One.js does not have its checksum', editor_kit(self.kit, 'editor@sha256:1'))
        record = json.loads((self.kit / 'start/files.json').read_text())
        (self.kit / 'start/files.json').write_text(json.dumps({**record, 'docker_image': 'editor@sha256:2'}))
        self.assertIn('another editor image', editor_kit(self.kit, 'editor@sha256:1'))
        shutil.rmtree(self.kit / 'start')
        self.assertIn('not in this revision: start', editor_kit(self.kit, 'editor@sha256:1'))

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


class TheKeptPair(unittest.TestCase):
    def test_the_deployment_takes_this_revisions_files_or_says_that_there_are_none(self):
        folder = ROOT / 'integrations/onlyoffice/editor'
        image = json.loads((ROOT / 'integrations/onlyoffice/filter-view-check.json').read_text(encoding='utf-8'))['image']
        said = editor_kit(folder, image)
        if (folder / 'build.json').is_file():
            self.assertIsNone(said)
        else:
            self.assertIn('not in this revision', said)          # a site can't get a revision without the built pair


if __name__ == '__main__':
    unittest.main()
