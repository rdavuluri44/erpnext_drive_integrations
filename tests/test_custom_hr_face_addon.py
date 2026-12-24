"""custom-hr: the phone's alignment points, one match line for phone and server, and the add-on files pinned from
their publishers (P135, the check of the phone's model files on 1 December 2026). No face model, no live site."""
import hashlib
import json
import sys
import tempfile
import types
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tools'))
_frappe = sys.modules.setdefault('frappe', types.ModuleType('frappe'))
if not hasattr(_frappe, 'conf'):
    _frappe.conf = {}
from erpnext_drive_integrations.custom_hr import face_auraface, face_offline, face_settings  # noqa: E402
from erpnext_drive_integrations.custom_hr.domain import RuleError  # noqa: E402
import fetch_face_addon  # noqa: E402
import upstream_copies  # noqa: E402

PINS = json.loads((ROOT / 'deployment' / 'face-models.json').read_text(encoding='utf-8'))
HR = ROOT / 'erpnext_drive_integrations' / 'custom_hr'
BOX = (100, 100, 200, 240)  # x, y, width, height of the face YuNet found
GOOD = [[150, 180], [250, 180], [200, 230], [160, 290], [240, 290]]


class PhonePoints(unittest.TestCase):
    def test_usable_points_inside_the_face_box(self):
        self.assertTrue(face_auraface.phone_points_usable(GOOD, BOX, 640, 480))

    def test_refused_points_fall_back_to_the_servers_own(self):
        usable = face_auraface.phone_points_usable
        outside = [list(p) for p in GOOD]
        outside[3] = [50, 290]
        swapped = [GOOD[1], GOOD[0]] + GOOD[2:]
        upside_down = [[150, 300], [250, 300], [200, 230], [160, 150], [240, 150]]
        for points, box, why in ((outside, BOX, 'a point outside the box'), (swapped, BOX, 'the eyes swapped'),
                                 (upside_down, BOX, 'not an upright face'), (GOOD, (100, 100, 60, 60), 'box too small'),
                                 (GOOD, (100, 100, 600, 240), 'box outside the photo'), (GOOD[:4], BOX, 'four points'),
                                 ([[float('nan'), 1]] + GOOD[1:], BOX, 'not a number'), ('x', BOX, 'not points')):
            self.assertFalse(usable(points, box, 640, 480), why)

    def test_the_points_are_checked_and_moved_to_the_photo_the_server_reads(self):
        self.assertIsNone(face_offline.phone_points(None))
        self.assertEqual(face_offline.phone_points(json.dumps(GOOD)), [[float(x), float(y)] for x, y in GOOD])
        for bad in ([[1, 2]] * 4, [[1, 2, 3]] * 5, 'not json', [['a', 'b']] * 5, [[-1, 2]] * 5):
            with self.assertRaises(RuleError):
                face_offline.phone_points(bad)
        self.assertEqual(face_offline.scale_points([[100, 200]] * 5, (2560, 1920), (1280, 960)), [[50.0, 100.0]] * 5)

    def test_the_engine_lines_up_on_the_phones_points_only_when_usable_and_says_which(self):
        engine = (HR / 'face_auraface.py').read_text(encoding='utf-8')
        self.assertIn("if phone_points is not None and phone_points_usable(phone_points, face[:4], width, height):",
                      engine)
        self.assertIn("return [float(x) for x in vector], live, alignment", engine)
        self.assertIn('return self.examine_with(jpeg_bytes)[:2]', engine, 'examine itself is unchanged')

    def test_the_re_check_and_the_online_check_pass_the_points_and_record_the_alignment(self):
        sync = (HR / 'face_sync.py').read_text(encoding='utf-8')
        self.assertIn("points = face_service.points_for(item.get('photo'), photo, item.get('points'))", sync)
        self.assertIn('face_service.examine_aligned(model, photo, points)', sync)
        self.assertIn("doc.alignment = server.get('alignment')", sync)
        service = (HR / 'face_service.py').read_text(encoding='utf-8')
        self.assertIn("extra['points'] = points_for(photo, jpeg, points)", service)
        self.assertIn("for key in ('live', 'note', 'crowd', 'alignment'):", service)
        capture = json.loads((HR / 'doctype/field_face_capture/field_face_capture.json').read_text(encoding='utf-8'))
        self.assertIn('alignment', {f['fieldname'] for f in capture['fields']})

    def test_the_decision_is_the_servers_reading_never_the_phones_score(self):
        claim = {'how': 'recognised', 'employee': 'A', 'recognised': 'A', 'score': 0.99, 'picked_score': None,
                 'live': None, 'model_id': 'm'}
        rules = dict(face_settings.DEFAULTS, live_ok=0.8, live_floor=0.3)
        verdict = face_offline.recheck(claim, {'decision': 'uncertain', 'employee': None, 'score': 0.41}, rules)
        self.assertEqual((verdict['result'], verdict['record']), ('disagrees', False))


class OneMatchLine(unittest.TestCase):
    def test_every_answer_to_a_phone_carries_the_servers_line_floor_margin_and_live_ok(self):
        limits = face_offline.phone_limits(dict(face_settings.DEFAULTS, live_ok=0.8, live_floor=0.3))
        for key in ('match_line', 'match_margin', 'resembles_floor', 'live_ok', 'live_floor'):
            self.assertIn(key, limits)
        self.assertEqual(limits['match_line'], 0.45)
        phone = (HR / 'face_phone.py').read_text(encoding='utf-8')
        self.assertIn("'limits': face_offline.phone_limits(limits)", phone)
        for call in ('def status(', 'def register(', 'def download('):
            body = phone.split(call)[1].split('\ndef ')[0]
            self.assertIn('answer_state(', body, call)
        self.assertIn('**face_phone.answer_state(phone, limits)', (HR / 'face_sync.py').read_text(encoding='utf-8'))


class StrangersAndRegistration(unittest.TestCase):
    """The owner's decision of 1 December 2026 and the developer's later note on #200."""

    def test_the_margin_is_over_the_next_worker_and_over_the_strangers(self):
        from erpnext_drive_integrations.custom_hr import face
        rules = face.settings()
        roster = {'A': [[1.0, 0.0, 0.0]], 'B': [[0.0, 1.0, 0.0]]}
        probe = [0.8, 0.0, 0.6]
        self.assertEqual(face.identify(probe, roster, rules)['decision'], 'match')
        result = face.identify(probe, roster, rules, strangers=0.78)
        self.assertEqual(result['decision'], 'uncertain', 'a stranger as close as the worker: no match')
        self.assertNotIn('crowd', result, 'the strangers are never named')

    def test_the_strangers_are_measured_on_every_site(self):
        from erpnext_drive_integrations.custom_hr import face_crowd
        try:
            import numpy  # noqa: F401
        except ImportError:
            self.skipTest('needs numpy')
        templates, model_id = face_crowd.load()
        self.assertGreater(face_crowd.strangers(list(templates[7]), model_id), 0.99)
        self.assertIsNone(face_crowd.strangers(list(templates[7]), 'another-model'))
        self.assertIn('strangers=None if crowd else face_crowd.strangers(', (HR / 'face_service.py').read_text(
            encoding='utf-8'))
        self.assertIn('strangers=face_crowd.strangers(unit, model_id)', (HR / 'face_sync.py').read_text(encoding='utf-8'))

    def test_one_registration_from_straight_on_frames_is_the_unit_mean(self):
        from erpnext_drive_integrations.custom_hr import face
        mean = face.mean_template([[1.0, 0.0], [0.0, 1.0]])
        self.assertAlmostEqual(mean[0], mean[1])
        self.assertAlmostEqual(sum(x * x for x in mean), 1.0)
        service = (HR / 'face_service.py').read_text(encoding='utf-8')
        self.assertIn('templates = [face.mean_template(templates)]', service)
        self.assertIn('read_aligned(model, p, points[i])', service)
        self.assertIn('def face_enrol(employee,photos,consent,live_step=None,override_reason=None,points=None,'
                      'straight_on=None,request_id=None):', (HR / 'api.py').read_text(encoding='utf-8'))

    def test_the_phones_three_face_states(self):
        self.assertEqual(face_offline.face_state('enrolled', False), 'registered')
        self.assertEqual(face_offline.face_state('enrolled', True), 'waiting')
        self.assertEqual(face_offline.face_state('not enrolled', False), 'none')
        self.assertEqual(face_offline.face_state('enrol again', False), 'none')

    def test_the_line_up_and_the_input_are_the_developers(self):
        self.assertEqual(face_auraface.ARC, ((38.2946, 51.6963), (73.5318, 51.5014), (56.0252, 71.7366),
                                             (41.5493, 92.3655), (70.7299, 92.2041)))
        engine = (HR / 'face_auraface.py').read_text(encoding='utf-8')
        self.assertIn('blobFromImage(aligned, 1 / 127.5, (112, 112), (127.5, 127.5, 127.5), swapRB=True)', engine)
        self.assertEqual(face_auraface.LIVENESS, (('MiniFASNetV2.onnx', 2.7), ('MiniFASNetV1SE.onnx', 4.0)))


def phone_files():
    return fetch_face_addon.phone_files(PINS)


class AddOnPins(unittest.TestCase):
    NOTE = {  # the developer's note on #200 (comment 7289151663) and MediaPipe's face_landmarker.task
        'auraface_glintr100.onnx': 'a7933ea5330113b01c9b60351d8f4c33003f145d8470ac5f0e52ee2effe25c60',
        'strangers.bin': '5cab33954d3a87d39c30716c4b8bc745989fa102e9584d06d052982bca7c1f32',
        'ict468.bin': '5615de8402a2aa16ead451171c22e095ccfadcce3b6913139d359fff680f483c',
        'kokoro_q8.onnx': 'fbae9257e1e05ffc727e951ef9b9c98418e6d79f1c9b6b13bd59f5c9028a1478',
        'af_heart.bin': 'd583ccff3cdca2f7fae535cb998ac07e9fcb90f09737b9a41fa2734ec44a8f0b',
        'af_bella.bin': 'f69d836209b78eb8c66e75e3cda491e26ea838a3674257e9d4e5703cbaf55c8b',
        'kokoro_tokenizer.json': '77a02c8e164413299b4b4c403b14f8e0e1c1b727db4d46a09d6327b861060a34',
        'us_gold.json': 'dc414872a49a28ae6c141463d502fd945f3b2fde040484fdc47d00cc4612686f',
        'us_silver.json': 'de8f67be911bb6c659187b4a65fd966b6a30e56350e0f790d763210b053ac475',
        'face_landmarker.task': '64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff',
    }

    def test_the_files_the_phone_was_tested_with(self):
        sums = {f['target']: f['sha256'] for _, f in phone_files()}
        for name, digest in self.NOTE.items():
            self.assertEqual(sums.get(name), digest, name)

    def test_the_minifasnet_onnx_files_are_the_servers_only(self):
        # Owner, 2 December 2026 (decision 18, ship our own build): the phone gets only the two _float32.tflite files;
        # the server keeps the ONNX files its own live check runs (face_auraface.LIVENESS).
        import fetch_face_models
        phone = {f['target'] for _, f in phone_files()}
        server = {f['target']: f['sha256'] for f in fetch_face_models.files(PINS)}
        for name, digest in (('MiniFASNetV2.onnx', 'b32929adc2d9c34b9486f8c4c7bc97c1b69bc0ea9befefc380e4faae4e463907'),
                             ('MiniFASNetV1SE.onnx', 'ebab7f90c7833fbccd46d3a555410e78d969db5438e169b6524be444862b3676')):
            self.assertNotIn(name, phone)
            self.assertEqual(server.get(name), digest, name)
        self.assertTrue({'MiniFASNetV2_float32.tflite', 'MiniFASNetV1SE_float32.tflite', 'LICENSE.minifasnet'} <= phone)
        self.assertFalse({n for n in phone if n.startswith('MiniFASNet') and n.endswith('.onnx')})

    # Owner, 1 December 2026 (decision 14): the live-check LiteRT files are built by us and shipped with our checksums.
    OURS = {
        'MiniFASNetV2_float32.tflite': ('a249a01fb3897efa914ebfe2ddd092f8a72d84bf330d5e64d881c171758c7952', 1751068),
        'MiniFASNetV1SE_float32.tflite': ('b0ddde56117bf7aa4514cd601642122b31d2f1f99630ad0536d0e5ceb36e2ef3', 1749752),
    }

    def test_the_live_check_files_built_by_us_are_required_face_files_with_our_checksums(self):
        ours = {f['target']: (s, f) for s, f in phone_files() if f['target'] in self.OURS}
        self.assertEqual(set(ours), set(self.OURS))
        for name, (digest, size) in self.OURS.items():
            source, f = ours[name]
            self.assertTrue(source.get('built_by_us'), name)
            self.assertEqual((f['sha256'], f['size'], f['licence']), (digest, size, 'Apache-2.0'), name)
            self.assertEqual(f['phone'], {'kind': 'face', 'required': True}, name)
            self.assertEqual(f['repository_copy'], 'deployment/face-models/minifasnet-litert/' + name)
            copy = ROOT / f['repository_copy']
            if copy.is_file():  # the files arrive with p135/minifasnet-ours; until then only the pin is checked
                self.assertEqual(hashlib.sha256(copy.read_bytes()).hexdigest(), digest, name)

    def test_every_file_from_its_publisher_at_an_exact_revision_with_size_and_an_accepted_licence(self):
        for source, f in phone_files():
            self.assertRegex(f['sha256'], r'^[0-9a-f]{64}$', f['target'])
            self.assertIn(f['licence'], ('MIT', 'Apache-2.0', 'CC BY 4.0'), f['target'])
            self.assertIn(f['phone']['kind'], ('face', 'voice', 'notice'), f['target'])
            if source.get('built_by_us'):
                self.assertNotIn('url', f, 'built by us: no publisher')
                self.assertTrue(f['source'].startswith('https://') and f['made'], f['target'])
                continue
            self.assertTrue(f['url'].startswith('https://'), f['target'])
            import re
            pinned = (re.search(r'/[0-9a-f]{40}/', f['url']) or (source.get('release') and
                      f'/releases/download/{source["release"]}/' in f['url'])
                      or (source.get('model_version') and f"/{source['model_version']}/" in f['url']))
            self.assertTrue(pinned, f['url'])
        for source in PINS['phone_sources']:
            if not source.get('built_by_us'):
                self.assertRegex(source['commit'], r'^[0-9a-f]{40}$', source['name'])
                self.assertTrue(any(f['phone']['kind'] == 'notice' for f in source['files']), source['name'])

    def test_the_server_image_does_not_take_the_phone_files(self):
        import fetch_face_models
        targets = {f['target'] for f in fetch_face_models.files(PINS)}
        self.assertNotIn('kokoro_q8.onnx', targets)
        self.assertNotIn('face_landmarker.task', targets)

    def test_our_own_copy_reads_every_publisher(self):
        repositories = {r for _, r, _, _ in upstream_copies.face_model_sources(ROOT)}
        for repository in ('https://github.com/google-ai-edge/mediapipe', 'https://github.com/hexgrad/misaki',
                           'https://huggingface.co/onnx-community/Kokoro-82M-v1.0-ONNX'):
            self.assertIn(repository, repositories)


class Fetch(unittest.TestCase):
    def pins(self, content):
        digest = hashlib.sha256(content).hexdigest()
        return {'model_id': 'm', 'sources': [{'name': 's', 'repository': 'r', 'commit': 'c' * 40, 'files': [
                    {'url': 'https://x/a', 'target': 'a.bin', 'sha256': digest, 'licence': 'MIT',
                     'phone': {'kind': 'face', 'required': True}},
                    {'url': 'https://x/server-only', 'target': 'b.bin', 'sha256': digest, 'licence': 'MIT'}]}],
                'phone_sources': [{'name': 'ours', 'repository': None, 'commit': None, 'built_by_us': True, 'files': [
                    {'target': 'ours.bin', 'sha256': digest, 'licence': 'CC BY 4.0', 'source': 'https://x',
                     'made': 'x', 'phone': {'kind': 'face', 'required': False}}]}]}

    def test_files_are_checked_and_the_manifest_is_written_from_the_pins(self):
        content = b'model bytes'

        def get(url, target):
            Path(target).write_bytes(content)
            return hashlib.sha256(content).hexdigest()
        with tempfile.TemporaryDirectory() as tmp:
            local = Path(tmp) / 'ours'
            local.mkdir()
            (local / 'ours.bin').write_bytes(content)
            out, present = fetch_face_addon.fetch(Path(tmp) / 'addon', self.pins(content), local, get)
            manifest = json.loads((out / 'manifest.json').read_text(encoding='utf-8'))
            self.assertEqual(present, ['a.bin', 'ours.bin'], 'server-only files are not in the add-on')
            self.assertEqual([(f['name'], f['kind'], f['required']) for f in manifest['files']],
                             [('a.bin', 'face', True), ('ours.bin', 'face', False)])
            self.assertEqual(manifest['files'][1]['version'], 'ours-' + hashlib.sha256(content).hexdigest()[:12])

    def test_a_file_built_by_us_comes_from_the_repository_copy_when_there_is_no_local_copy(self):
        content = b'our model'
        digest = hashlib.sha256(content).hexdigest()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'checkout'
            (root / 'models').mkdir(parents=True)
            (root / 'models' / 'ours.tflite').write_bytes(content)
            pins = {'model_id': 'm', 'sources': [], 'phone_sources': [{
                'name': 'ours', 'repository': None, 'commit': None, 'built_by_us': True, 'files': [
                    {'target': 'ours.tflite', 'sha256': digest, 'licence': 'Apache-2.0', 'source': 'https://x',
                     'made': 'x', 'repository_copy': 'models/ours.tflite',
                     'phone': {'kind': 'face', 'required': True}},
                    {'target': 'missing.tflite', 'sha256': digest, 'licence': 'Apache-2.0', 'source': 'https://x',
                     'made': 'x', 'repository_copy': 'models/missing.tflite',
                     'phone': {'kind': 'face', 'required': True}}]}]}
            with mock.patch.object(fetch_face_addon, 'ROOT', root):
                out, present = fetch_face_addon.fetch(Path(tmp) / 'addon', pins, None, None)
            self.assertEqual(present, ['ours.tflite'], 'a missing repository copy is left out, not invented')
            manifest = json.loads((out / 'manifest.json').read_text(encoding='utf-8'))
            self.assertEqual([f['name'] for f in manifest['files']], ['ours.tflite'])
            (root / 'models' / 'ours.tflite').write_bytes(b'changed')
            with mock.patch.object(fetch_face_addon, 'ROOT', root), \
                    self.assertRaisesRegex(RuntimeError, 'differs from the pin'):
                fetch_face_addon.fetch(Path(tmp) / 'addon2', pins, None, None)

    def test_a_changed_publisher_file_is_refused_and_not_kept(self):
        def get(url, target):
            Path(target).write_bytes(b'something else')
            return hashlib.sha256(b'something else').hexdigest()
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(RuntimeError, 'differs from the pin'):
                fetch_face_addon.fetch(Path(tmp) / 'addon', self.pins(b'model bytes'), None, get)
            self.assertFalse((Path(tmp) / 'addon' / 'a.bin').exists())

    def test_the_server_lists_only_files_that_match_their_listed_checksum(self):
        phone = (HR / 'face_phone.py').read_text(encoding='utf-8')
        self.assertIn('if expected != digest:', phone)
        self.assertIn("return kind in ('voice', 'notice') or face_files_for(user)", phone)
        # P349: the face files also for a person offered the own-face hint (the public model files only).
        self.assertIn("return needs_face_part(user) or own_face.wants_files(user)", phone)


if __name__ == '__main__':
    unittest.main()
