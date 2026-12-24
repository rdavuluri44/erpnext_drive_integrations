"""P95 face engine: the pinned model files are fetched only with matching checksums, the ERP add-on image fetches
them, the line-up is the ArcFace layout, and the engine (YuNet + AuraFace + MiniFASNet through OpenCV) runs when
OpenCV and the models are present.

The live part runs where opencv-python-headless and the models are installed (the ERP image, or a developer
machine with CUSTOM_HR_FACE_MODELS set); elsewhere it is skipped. No network: downloads are replaced. No photograph
of a real person is used anywhere (P95 trial rule: synthetic faces or staff who signed consent only).
"""
import hashlib
import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
_frappe = sys.modules.setdefault('frappe', types.ModuleType('frappe'))
if not hasattr(_frappe, 'conf'):
    _frappe.conf = {}
import fetch_face_models as ffm  # noqa: E402
from erpnext_drive_integrations.custom_hr import face_auraface  # noqa: E402

PINS = json.loads((ROOT / 'deployment' / 'face-models.json').read_text(encoding='utf-8'))
FILES = ffm.files(PINS)
ENGINE = (ROOT / 'erpnext_drive_integrations' / 'custom_hr' / 'face_auraface.py').read_text(encoding='utf-8')


class Pins(unittest.TestCase):
    def test_every_file_has_an_exact_source_a_checksum_and_a_licence(self):
        targets = {f['target'] for f in FILES}
        self.assertEqual(targets, {'face_detection_yunet_2023mar.onnx', 'LICENSE.yunet', 'auraface_glintr100.onnx',
                                   'LICENSE.auraface', 'MiniFASNetV2.onnx', 'MiniFASNetV1SE.onnx',
                                   'LICENSE.minifasnet'}, 'models and their licences; SFace is gone')
        for source in PINS['sources']:
            self.assertRegex(source['commit'], r'^[0-9a-f]{40}$', source['name'])
        for f in FILES:
            self.assertRegex(f['sha256'], r'^[0-9a-f]{64}$', f['target'])
            self.assertTrue(f['url'].startswith('https://'), f['target'])
            self.assertIn(f['licence'], ('MIT', 'Apache-2.0'), f['target'])

    def test_urls_name_an_exact_commit_or_a_release(self):
        for source in PINS['sources']:
            for f in source['files']:
                pinned = source['commit'] in f['url'] or (
                    source.get('release') and f'/releases/download/{source["release"]}/' in f['url'])
                self.assertTrue(pinned, f['url'])

    def test_the_known_files(self):
        sums = {f['target']: f['sha256'] for f in FILES}
        self.assertEqual(sums['auraface_glintr100.onnx'],
                         'a7933ea5330113b01c9b60351d8f4c33003f145d8470ac5f0e52ee2effe25c60', 'AuraFace-v1 glintr100')
        self.assertEqual(sums['face_detection_yunet_2023mar.onnx'],
                         '8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4', 'YuNet as before')

    def test_model_id_names_the_recogniser_detector_and_line_up(self):
        self.assertTrue(PINS['model_id'].startswith('auraface-v1-af6d057'))
        self.assertIn('yunet-2023mar', PINS['model_id'])
        self.assertIn('arcface-5pt', PINS['model_id'])

    def test_the_app_names_the_same_model_and_recogniser(self):
        # P349: the phone never compares faces of another model; a new model changes both, together with the app's files.
        app = ROOT / 'mobile-native'
        own = (app / 'core/src/main/kotlin/com/example/erp/core/OwnFace.kt').read_text(encoding='utf-8')
        self.assertIn(f'const val MODEL_ID = "{PINS["model_id"]}"', own)
        trial = (app / 'app/src/main/kotlin/com/example/erp/face/Trial.kt').read_text(encoding='utf-8')
        recogniser = next(f for s in PINS['sources'] for f in s['files'] if f['target'] == 'auraface_glintr100.onnx')
        self.assertIn(f'const val AURA_SHA256 = "{recogniser["sha256"]}"', trial)


class Fetch(unittest.TestCase):
    def pins(self, data):
        return {**PINS, 'sources': [dict(s, files=[dict(f, sha256=hashlib.sha256(data[f['target']]).hexdigest())
                                                    for f in s['files']]) for s in PINS['sources']]}

    def test_writes_files_model_id_and_source_note(self):
        data = {f['target']: f['target'].encode() for f in FILES}
        pins = self.pins(data)
        by_url = {f['url']: data[f['target']] for f in ffm.files(pins)}
        with tempfile.TemporaryDirectory() as tmp:
            out = ffm.fetch(tmp, pins, get=by_url.__getitem__)
            self.assertEqual((out / 'model-id').read_text().strip(), PINS['model_id'])
            for source in PINS['sources']:
                self.assertIn(source['commit'], (out / 'SOURCE').read_text())
            for target, content in data.items():
                self.assertEqual((out / target).read_bytes(), content)

    def test_a_changed_file_stops_the_fetch(self):
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(RuntimeError) as raised:
            ffm.fetch(tmp, PINS, get=lambda url: b'not the pinned file')
        self.assertIn('differs from the pin', str(raised.exception))


class LineUp(unittest.TestCase):
    def test_the_arcface_points_map_onto_themselves(self):
        m = face_auraface.line_up_matrix(face_auraface.ARC)
        self.assertAlmostEqual(m[0][0], 1.0)
        self.assertAlmostEqual(m[1][0], 0.0)
        self.assertAlmostEqual(m[0][2], 0.0)
        self.assertAlmostEqual(m[1][2], 0.0)

    def test_a_face_twice_as_large_and_shifted_is_scaled_back(self):
        points = [(2 * x + 100, 2 * y + 50) for x, y in face_auraface.ARC]
        m = face_auraface.line_up_matrix(points)
        for (x, y), (ax, ay) in zip(points, face_auraface.ARC):
            self.assertAlmostEqual(m[0][0] * x + m[0][1] * y + m[0][2], ax)
            self.assertAlmostEqual(m[1][0] * x + m[1][1] * y + m[1][2], ay)

    def test_points_in_one_place_are_refused(self):
        with self.assertRaises(ValueError):
            face_auraface.line_up_matrix([(5, 5)] * 5)


class Image(unittest.TestCase):
    def test_the_addon_image_fetches_the_pinned_models_where_the_engine_looks(self):
        dockerfile = (ROOT / 'deployment' / 'erp' / 'Dockerfile.addon').read_text(encoding='utf-8')
        self.assertIn('fetch_face_models.py', dockerfile)
        self.assertIn('--pins /opt/cloud-build/face/face-models.json --output /opt/face-models', dockerfile)
        self.assertIn("'/opt/face-models'", ENGINE)
        for f in FILES:
            if f['target'].endswith('.onnx'):
                self.assertIn(f['target'], ENGINE)

    def test_the_build_context_holds_everything_the_addon_image_copies(self):
        # The add-on image is built from the rendered folder, not from the checkout (found by the first test build).
        import render_runtime
        dockerfile = (ROOT / 'deployment' / 'erp' / 'Dockerfile.addon').read_text(encoding='utf-8')
        sources = []
        for line in dockerfile.splitlines():
            parts = line.split()
            if parts[:1] == ['COPY']:
                sources += [p for p in parts[1:-1] if not p.startswith('--')]
        self.assertIn('deployment/face-models.json', sources)
        with tempfile.TemporaryDirectory() as tmp:
            logo = Path(tmp) / 'logo.svg'
            logo.write_text('<svg/>')
            build = Path(tmp) / 'build'
            render_runtime.render(ROOT, build, {'domain': 'example.net', 'asset_version': 'abcdef1',
                                                'company_logo': str(logo)})
            pins = json.loads((build / 'deployment' / 'face-models.json').read_text(encoding='utf-8'))
            self.assertEqual(pins, PINS, 'rendering must not alter the model list')
            for source in sources:
                self.assertTrue((build / source).exists(), source + ' is missing from the build context')

    def test_opencv_is_pinned_in_the_image(self):
        constraints = (ROOT / 'deployment' / 'python-constraints.txt').read_text(encoding='utf-8')
        self.assertRegex(constraints, r'(?m)^opencv-python-headless==5\.')

    def test_the_watch_follows_the_watched_sources(self):
        watch = json.loads((ROOT / 'deployment' / 'upstream-watch.json').read_text(encoding='utf-8'))
        for source in PINS['sources']:
            if source['watch']:
                self.assertIn(source['watch'], watch['sources'], source['name'])
        self.assertEqual(watch['sources']['opencv_zoo']['github'], 'opencv/opencv_zoo')
        self.assertEqual(watch['sources']['face_anti_spoofing']['github'], 'yakhyo/face-anti-spoofing')


def _live():
    folder = Path(os.environ.get('CUSTOM_HR_FACE_MODELS', '/opt/face-models'))
    try:
        import cv2  # noqa: F401
        import numpy  # noqa: F401
    except ImportError:
        return None
    return folder if (folder / 'model-id').is_file() and (folder / face_auraface.RECOGNISER).is_file() else None


@unittest.skipUnless(_live(), 'needs opencv-python-headless and the face models (ERP image or CUSTOM_HR_FACE_MODELS)')
class LiveEngine(unittest.TestCase):
    def test_a_blank_photo_is_refused_and_the_model_id_is_auraface(self):
        import cv2
        import numpy
        engine = face_auraface.AuraFaceEngine(_live())
        self.assertTrue(engine.model_id.startswith('auraface-v1-'))
        blank = cv2.imencode('.jpg', numpy.full((400, 400, 3), 128, numpy.uint8))[1].tobytes()
        with self.assertRaises(ValueError):
            engine.examine(blank)


if __name__ == '__main__':
    unittest.main()
