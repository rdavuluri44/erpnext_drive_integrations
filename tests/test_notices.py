"""mobile-native/tools/notices.py fails closed: a fake Gradle cache in a temporary folder, one refusal at a time."""
import hashlib
import importlib.util
import io
import json
import os
import pathlib
import re
import tempfile
import unittest
import zipfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
TOOL = ROOT / 'mobile-native' / 'tools' / 'notices.py'
spec = importlib.util.spec_from_file_location('notices', TOOL)
notices = importlib.util.module_from_spec(spec)
spec.loader.exec_module(notices)

APACHE = ('The Apache Software License, Version 2.0', 'http://www.apache.org/licenses/LICENSE-2.0.txt')
ORT = 'com.microsoft.onnxruntime:onnxruntime-android:1.32.0'


class NoticesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cache = pathlib.Path(self.tmp.name) / 'cache'
        self.ort = pathlib.Path(self.tmp.name) / 'site' / 'onnxruntime'
        self.ort.mkdir(parents=True)
        (self.ort / 'LICENSE').write_text('MIT License\n', encoding='utf-8')
        (self.ort / 'ThirdPartyNotices.txt').write_text('notices\n', encoding='utf-8')
        self.version('1.32.0')

    def tearDown(self):
        self.tmp.cleanup()

    def version(self, v):
        info = self.ort.parent / 'onnxruntime-1.32.0.dist-info'
        info.mkdir(exist_ok=True)
        (info / 'METADATA').write_text(f'Name: onnxruntime\nVersion: {v}\n', encoding='utf-8')

    def module(self, coordinates, licences=(APACHE,), pom=True, archive=True, carried=None, packaging=None, parent=None,
               variants=None, inner=None):
        """A module in the fake cache; returns its line as read_modules gives it. `inner`: JARs inside the AAR."""
        group, name, version = coordinates.split(':')
        folder = self.cache / group / name / version / 'abc'
        folder.mkdir(parents=True, exist_ok=True)
        if pom:
            body = ''.join(f'<license><name>{n}</name><url>{u}</url></license>' for n, u in licences)
            extra = f'<packaging>{packaging}</packaging>' if packaging else ''
            if parent:
                g, a, v = parent.split(':')
                extra += f'<parent><groupId>{g}</groupId><artifactId>{a}</artifactId><version>{v}</version></parent>'
            (folder / f'{name}-{version}.pom').write_text(
                f'<project><groupId>{group}</groupId>{extra}<licenses>{body}</licenses></project>', encoding='utf-8')
        if variants is not None:
            (folder / f'{name}-{version}.module').write_text(json.dumps({'variants': variants}), encoding='utf-8')
        files = []
        if archive:
            path = folder / f'{name}-{version}.aar'
            with zipfile.ZipFile(path, 'w') as z:
                for jar, entries in {'classes.jar': {}, **(inner or {})}.items():
                    buffer = io.BytesIO()
                    with zipfile.ZipFile(buffer, 'w') as j:
                        for entry, text in entries.items():
                            j.writestr(entry, text)
                    z.writestr(jar, buffer.getvalue())
                for entry, text in (carried or {}).items():
                    z.writestr(entry, text)
            files.append(path)
        return coordinates, files

    def run_with(self, *modules, ort_licences=(('MIT License', 'https://opensource.org/licenses/MIT'),), with_ort=True):
        first = [self.module(ORT, licences=ort_licences)] if with_ort else []
        return notices.generate(first + list(modules), str(self.ort), cache=self.cache)

    def refused(self, *modules, says, **options):
        with self.assertRaises(notices.Refused) as caught:
            self.run_with(*modules, **options)
        self.assertIn(says, str(caught.exception))

    def test_a_clean_set_is_written(self):
        text = self.run_with(self.module('com.example:plain:1.0'), self.module('com.example:bom:1.0', archive=False, packaging='pom'))
        self.assertTrue(text.startswith(notices.START) and text.endswith(notices.END))
        self.assertIn('| com.example:plain | 1.0 | The Apache Software License, Version 2.0 |', text)

    def test_a_module_without_a_pom_is_refused(self):
        self.refused(self.module('com.example:nopom:1.0', pom=False), says='no POM')

    def test_a_pom_without_a_licence_is_refused(self):
        self.refused(self.module('com.example:nolicence:1.0', licences=()), says='names no licence')

    def test_a_module_without_an_archive_is_refused(self):
        self.refused(self.module('com.example:noarchive:1.0', archive=False), says='resolved no archive')

    def test_only_apache_2_is_taken_as_apache(self):
        self.refused(self.module('com.example:old:1.0', licences=[('Apache License 1.1', 'https://www.apache.org/licenses/LICENSE-1.1')]),
                     says='Apache License 1.1 with no text')
        self.refused(self.module('com.example:mit:1.0', licences=[('MIT', 'https://opensource.org/licenses/MIT')]), says='MIT with no text')

    def test_a_mapped_module_with_another_licence_is_refused(self):
        self.refused(self.module('com.google.protobuf:protobuf-javalite:9.9', licences=[('MIT', '')]), says='not the')

    def test_googles_sdk_licence_needs_its_carried_notices(self):
        sdk = [(notices.SDK_LICENCE, 'https://developer.android.com/studio/terms.html')]
        self.refused(self.module('com.google.android.gms:bare:1.0', licences=sdk), says='with no text')
        text = self.run_with(self.module('com.google.android.gms:full:1.0', licences=sdk, carried={'third_party_licenses.txt': 'texts'}))
        self.assertIn('Carried by: com.google.android.gms:full:1.0 (third_party_licenses.txt)', text)

    def test_onnx_runtime_must_be_the_apps_version(self):
        self.version('1.31.0')
        self.refused(says='the ONNX Runtime package is 1.31.0')

    def test_the_markers_must_be_there(self):
        with self.assertRaises(notices.Refused):
            notices.splice('# notices without markers', 'x')
        with self.assertRaises(notices.Refused):
            notices.splice(f'{notices.END} {notices.START}', 'x')
        self.assertEqual(notices.splice(f'a {notices.START} old {notices.END} b', 'new'), 'a new b')

    def test_only_the_resolved_cache_archives_are_read(self):
        lines = f'com.example:a:1.0\t{self.cache}/x/a-1.0.aar\t{self.cache}/x/a-1.0-sources.jar\tC:/elsewhere/transformed/classes.jar\n'
        self.assertEqual(notices.read_modules(lines, self.cache), [('com.example:a:1.0', [pathlib.Path(f'{self.cache}/x/a-1.0.aar')])])

    def test_the_kept_licence_texts_are_the_recorded_ones(self):
        folder = TOOL.parent / 'licences'
        recorded = dict(re.findall(r'^\| `([^`]+)` \|.*\| ([0-9a-f]{64}) \|$', (folder / 'LICENCES.md').read_text(encoding='utf-8'), re.M))
        files = {f.name for f in folder.iterdir() if f.name != 'LICENCES.md'}
        self.assertEqual(set(recorded), files)
        for name, digest in recorded.items():
            self.assertEqual(hashlib.sha256((folder / name).read_bytes()).hexdigest(), digest, name)
        for mapped in notices.MAPPED.values():
            for file, _ in mapped[1]:
                self.assertIn(file, files)

    def test_onnx_runtime_must_name_exactly_mit(self):
        self.refused(says="not ['MIT License']", ort_licences=[('MIT', 'https://opensource.org/licenses/MIT')])

    def test_onnx_runtime_must_be_among_the_modules(self):
        self.refused(self.module('com.example:plain:1.0'), says='is not among the modules', with_ort=False)

    def test_only_one_onnx_runtime_package_may_be_beside(self):
        (self.ort.parent / 'onnxruntime-1.31.0.dist-info').mkdir()
        self.refused(says='2 onnxruntime-*.dist-info folders')

    def test_an_apache_name_with_another_address_is_not_apache(self):
        self.refused(self.module('com.example:odd:1.0', licences=[('Apache-2.0', 'https://opensource.org/licenses/MIT')]), says='with no text')

    def test_the_sdk_licence_with_another_licence_is_refused(self):
        both = [(notices.SDK_LICENCE, ''), ('MIT', '')]
        self.refused(self.module('com.google.android.gms:mixed:1.0', licences=both, carried={'third_party_licenses.txt': 't'}),
                     says='with no text')

    def test_a_licence_comes_from_the_parent_pom(self):
        self.module('com.example:parent:1.0', archive=False, packaging='pom')
        text = self.run_with(self.module('com.example:child:1.0', licences=(), parent='com.example:parent:1.0'))
        self.assertIn('| com.example:child | 1.0 | The Apache Software License, Version 2.0 |', text)

    def test_a_root_without_an_archive_passes_only_when_its_android_runtime_goes_to_a_listed_module(self):
        def redirect(platform, usage, target):
            g, m, v = target.split(':')
            return [{'name': 'x', 'attributes': {'org.jetbrains.kotlin.platform.type': platform, 'org.gradle.usage': usage},
                     'available-at': {'group': g, 'module': m, 'version': v}}]
        android = self.module('com.example:lib-android:1.0')
        self.run_with(self.module('com.example:lib:1.0', archive=False, variants=redirect('androidJvm', 'java-runtime', 'com.example:lib-android:1.0')),
                      android)
        self.refused(self.module('com.example:native:1.0', archive=False, variants=redirect('native', 'kotlin-api', 'com.example:lib-android:1.0')),
                     android, says='resolved no archive')
        self.refused(self.module('com.example:away:1.0', archive=False, variants=redirect('androidJvm', 'java-runtime', 'com.example:gone:1.0')),
                     says='resolved no archive')

    def test_a_mapped_module_that_matches_passes_with_its_kept_text(self):
        bsd = [('BSD-3-Clause', 'https://opensource.org/licenses/BSD-3-Clause')]
        text = self.run_with(self.module('com.google.protobuf:protobuf-javalite:4.28.2', licences=bsd))
        self.assertIn('Copyright 2008 Google Inc.', text)
        self.assertIn('tools/licences/protobuf-LICENSE', text)

    def test_the_jars_inside_an_aar_are_read_but_not_lint_jar(self):
        text = self.run_with(self.module('com.example:nested:1.0', inner={'libs/extra.jar': {'META-INF/LICENSE-X': 'inner text'},
                                                                          'lint.jar': {'META-INF/LICENSE-LINT': 'lint text'}}))
        self.assertIn('inner text', text)
        self.assertIn('nested:1.0 (libs/extra.jar!/META-INF/LICENSE-X)', text)
        self.assertNotIn('lint text', text)

    def test_the_cache_follows_gradle_user_home(self):
        old = os.environ.get('GRADLE_USER_HOME')
        os.environ['GRADLE_USER_HOME'] = self.tmp.name
        try:
            fresh = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(fresh)
            self.assertEqual(fresh.CACHE, pathlib.Path(self.tmp.name) / 'caches' / 'modules-2' / 'files-2.1')
        finally:
            if old is None:
                os.environ.pop('GRADLE_USER_HOME')
            else:
                os.environ['GRADLE_USER_HOME'] = old


if __name__ == '__main__':
    unittest.main()
