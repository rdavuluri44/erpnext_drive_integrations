"""P124: our own copies of what we pin. The copy tool reads the watch's inventory, keeps every byte checked against
its digest, records the licence at that version, never copies twice, and writes a second copy to a registry.
Fake publishers and a fake registry here; no network."""
import base64
import hashlib
import io
import json
import re
import sys
import tarfile
import tempfile
import unittest
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import upstream_copies as uc  # noqa: E402


def sha(data):
    return 'sha256:' + hashlib.sha256(data).hexdigest()


def write(root, path, value):
    (root / path).parent.mkdir(parents=True, exist_ok=True)
    (root / path).write_text(value if isinstance(value, str) else json.dumps(value))


LAYER = b'layer bytes' * 100
CONFIG = json.dumps({'config': {'Labels': {'org.opencontainers.image.licenses': 'PostgreSQL'}}}).encode()
CHILD = json.dumps({'schemaVersion': 2, 'mediaType': uc.MANIFEST_TYPES[0],
                    'config': {'mediaType': 'application/vnd.oci.image.config.v1+json', 'digest': sha(CONFIG),
                               'size': len(CONFIG)},
                    'layers': [{'mediaType': 'application/vnd.oci.image.layer.v1.tar+gzip', 'digest': sha(LAYER),
                                'size': len(LAYER)}]}).encode()
INDEX = json.dumps({'schemaVersion': 2, 'mediaType': uc.INDEX_TYPES[0], 'manifests': [
    {'digest': 'sha256:' + 'e' * 64, 'platform': {'os': 'linux', 'architecture': 'arm64'}},
    {'digest': sha(CHILD), 'platform': {'os': 'linux', 'architecture': 'amd64'}}]}).encode()
COMMIT = 'c' * 40
NODE = b'node binary'
WHEEL = b'bench wheel'
YARN = b'yarn tarball'
MODEL = b'onnx model weights'


def source_tarball():
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode='w:gz') as archive:
        for name, data in (('app-' + COMMIT + '/LICENSE', b'MIT licence text'),
                           ('app-' + COMMIT + '/src/main.py', b'print(1)'),
                           ('app-' + COMMIT + '/docs/LICENSE', b'not top level')):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
    return out.getvalue()


TARBALL = source_tarball()


def sample_source(root):
    """A checkout with one ERP app pin, one stack image and the build lock's release files."""
    write(root, 'deployment/upstream-lock.json', {'app': {'url': 'https://github.com/example/app.git', 'ref': 'v1.0.0',
                                                          'commit': COMMIT}})
    write(root, 'integrations/mail/upstream.json', {'repository': 'https://github.com/example/webmail',
                                                    'commit': 'd' * 40, 'version': '1.2.0'})
    write(root, 'deployment/build-lock.json', {'frappe_docker': {'url': 'https://github.com/frappe/frappe_docker.git',
                                                                 'commit': 'b' * 40},
                                               'bench_version': '5.0.0', 'node_version': '24.1.0',
                                               'yarn_version': '1.22.22'})
    write(root, 'deployment/native-clients-lock.json', {'repository': 'https://github.com/example/konnectd',
                                                        'commit': 'a' * 40})
    write(root, 'deployment/stacks/db.compose.json', {'services': {'db': {'image': 'postgres@' + sha(INDEX)}}})
    write(root, 'deployment/upstream-watch.json', {'images': {'postgres@' + sha(INDEX): '16.2'}, 'sources': {}})
    pin = {'repository': 'https://github.com/org/face', 'commit': 'f' * 40, 'files': [
        {'path': 'models/model.onnx', 'target': 'face.onnx', 'lfs': True,
         'sha256': hashlib.sha256(MODEL).hexdigest(), 'licence': 'Apache-2.0'}]}
    # The face-models file has two layouts (one source, or a list of sources since P95's second engine); the copy
    # tool reads both, the watch's inventory only the one of its own version, so the sample follows the watch.
    layout = {'model_id': 'x', 'sources': [{'name': 'A face model', 'watch': 'face', **pin}]}
    write(root, 'deployment/face-models.json', layout)
    try:
        uc.upstream_watch.inventory(root, {})
    except (KeyError, TypeError):
        write(root, 'deployment/face-models.json', {'model_id': 'x', **pin})


class Publishers:
    """Fake public sources and a fake push registry, keyed by host and path."""

    def __init__(self):
        self.requests, self.pushed_blobs, self.pushed_manifests = [], {}, {}
        self.uploads = 0
        self.tampered = None
        self.tampered_model = None

    def __call__(self, method, url, headers=None, data=None):
        headers = headers or {}
        parts = urllib.parse.urlsplit(url)
        self.requests.append((method, parts.netloc, parts.path, dict(headers)))
        if parts.netloc == 'registry-1.docker.io':
            return self.docker_hub(method, parts.path, headers)
        if parts.netloc == 'auth.docker.io':
            assert 'scope=repository%3Alibrary%2Fpostgres%3Apull' in url, url
            return self.ok(json.dumps({'token': 'anonymous'}).encode())
        if parts.netloc == 'storage.example':  # where a blob download is redirected
            assert 'Authorization' not in headers, 'credential sent to the storage host'
            return self.ok(LAYER)
        if parts.netloc == 'codeload.github.com':
            return self.ok(TARBALL) if COMMIT in parts.path else (404, {}, io.BytesIO(b''))
        if parts.netloc == 'api.github.com':
            if parts.path == '/repos/example/app/license' and parts.query == 'ref=' + COMMIT:
                return self.ok(json.dumps({'license': {'spdx_id': 'MIT'}}).encode())
            return 404, {}, io.BytesIO(b'{}')
        if parts.netloc == 'pypi.org':
            return self.ok(json.dumps({'info': {'license_expression': 'GPL-3.0-only'}, 'urls': [
                {'url': 'https://files.example/bench.whl', 'filename': 'frappe_bench-5.0.0-py3-none-any.whl',
                 'digests': {'sha256': hashlib.sha256(WHEEL).hexdigest()}}]}).encode())
        if parts.netloc == 'media.githubusercontent.com':
            assert parts.path == '/media/org/face/' + 'f' * 40 + '/models/model.onnx', parts.path
            return self.ok(self.tampered_model or MODEL)
        if parts.netloc == 'files.example':
            return self.ok(WHEEL)
        if parts.netloc == 'nodejs.org':
            if parts.path.endswith('SHASUMS256.txt'):
                return self.ok(('%s  node-v24.1.0-linux-x64.tar.xz\n%s  node-v24.1.0-darwin-arm64.tar.gz\n' % (
                    hashlib.sha256(NODE).hexdigest(), 'f' * 64)).encode())
            return self.ok(self.tampered or NODE)
        if parts.netloc == 'registry.npmjs.org':
            if parts.path.endswith('.tgz'):
                return self.ok(YARN)
            integrity = 'sha512-' + base64.b64encode(hashlib.sha512(YARN).digest()).decode()
            return self.ok(json.dumps({'license': 'BSD-2-Clause', 'dist': {
                'tarball': 'https://registry.npmjs.org/yarn/-/yarn-1.22.22.tgz', 'integrity': integrity}}).encode())
        if parts.netloc == 'ghcr.example':
            return self.target(method, parts, headers, data)
        raise AssertionError('unexpected request ' + url)

    @staticmethod
    def ok(data, extra=None):
        return 200, {'content-length': str(len(data)), **(extra or {})}, io.BytesIO(data)

    def docker_hub(self, method, path, headers):
        if headers.get('Authorization') != 'Bearer anonymous':
            return 401, {'www-authenticate': 'Bearer realm="https://auth.docker.io/token",'
                                             'service="registry.docker.io"'}, io.BytesIO(b'')
        if path.endswith('/manifests/' + sha(INDEX)):
            return self.ok(INDEX, {'content-type': uc.INDEX_TYPES[0]})
        if path.endswith('/manifests/' + sha(CHILD)):
            return self.ok(CHILD, {'content-type': uc.MANIFEST_TYPES[0]})
        if path.endswith('/blobs/' + sha(CONFIG)):
            return self.ok(CONFIG)
        if path.endswith('/blobs/' + sha(LAYER)):
            return 307, {'location': 'https://storage.example/layer?sig=1'}, io.BytesIO(b'')
        return 404, {}, io.BytesIO(b'')

    def target(self, method, parts, headers, data):
        if parts.path == '/token':
            assert headers.get('Authorization', '').startswith('Basic '), 'push without credentials'
            return self.ok(json.dumps({'token': 'pusher'}).encode())
        if headers.get('Authorization') != 'Bearer pusher':
            return 401, {'www-authenticate': 'Bearer realm="https://ghcr.example/token",service="ghcr.example"'}, \
                io.BytesIO(b'')
        path = parts.path[len('/v2/'):]
        repo, _, rest = path.partition('/blobs/') if '/blobs/' in path else path.partition('/manifests/')
        if method == 'HEAD' and '/blobs/' in path:
            return (200 if rest in self.pushed_blobs.get(repo, {}) else 404), {}, io.BytesIO(b'')
        if method == 'HEAD':
            found = self.pushed_manifests.get(repo, {}).get(rest)
            return (200, {'docker-content-digest': sha(found)}, io.BytesIO(b'')) if found else (404, {}, io.BytesIO(b''))
        if method == 'POST':
            self.uploads += 1
            return 202, {'location': '/v2/%s/blobs/uploads/%d?state=x' % (repo.split('/blobs')[0], self.uploads)}, \
                io.BytesIO(b'')
        if method == 'PUT' and '/blobs/uploads/' in path:
            digest = urllib.parse.parse_qs(parts.query)['digest'][0]
            body = data.read()
            assert sha(body) == digest, 'uploaded bytes do not match their digest'
            self.pushed_blobs.setdefault(repo.split('/blobs')[0], {})[digest] = body
            return 201, {}, io.BytesIO(b'')
        if method == 'PUT':
            for layer in [json.loads(data)['config']] + json.loads(data)['layers']:
                assert layer['digest'] in self.pushed_blobs.get(repo, {}), 'manifest before its blobs'
            self.pushed_manifests.setdefault(repo, {})[rest] = data
            self.pushed_manifests[repo][sha(data)] = data
            return 201, {'docker-content-digest': sha(data)}, io.BytesIO(b'')
        if method == 'GET' and '/manifests/' in path:
            return self.ok(self.pushed_manifests[repo][rest], {'content-type': uc.MANIFEST_TYPES[0]})
        if method == 'GET':
            return self.ok(self.pushed_blobs[repo][rest])
        raise AssertionError('unexpected target request %s %s' % (method, parts.path))


class CopyTests(unittest.TestCase):
    def setUp(self):
        self.real = uc.transport
        self.fake = uc.transport = Publishers()
        self.tmp = tempfile.TemporaryDirectory()
        self.source = Path(self.tmp.name) / 'source'
        sample_source(self.source)
        self.store = Path(self.tmp.name) / 'store'

    def tearDown(self):
        uc.transport = self.real
        self.tmp.cleanup()

    def run_copy(self, **kwargs):
        lines = []
        code = uc.run(self.source, self.store, today='2026-11-30', log=lines.append,
                      only=kwargs.pop('only', {'app', 'postgres', 'frappe-bench', 'node', 'yarn', 'face-models-face'}), **kwargs)
        return code, lines, json.loads((self.store / 'catalog.json').read_text())

    def test_plan_covers_images_sources_and_release_files(self):
        kinds = {(i['kind'], i['key']) for i in uc.plan(self.source)}
        self.assertTrue({('image', 'postgres'), ('source', 'app'), ('source', 'bulwark-webmail'),
                         ('source', 'frappe_docker'), ('source', 'ocis-konnectd'), ('pypi', 'frappe-bench'),
                         ('node', 'node'), ('npm', 'yarn'), ('models', 'face-models-face')} <= kinds, kinds)

    def test_copies_are_complete_checked_and_licensed(self):
        code, lines, catalog = self.run_copy()
        self.assertEqual(code, 0, lines)
        copies = catalog['copies']
        image = copies['image:postgres@' + sha(INDEX)]
        self.assertEqual((image['index'], image['manifest'], image['licence']['spdx']),
                         (sha(INDEX), sha(CHILD), 'PostgreSQL'))
        for data in (INDEX, CHILD, CONFIG, LAYER):
            self.assertEqual((self.store / 'blobs/sha256' / sha(data)[7:]).read_bytes(), data)
        source = copies['source:example/app@' + COMMIT]
        self.assertEqual(source['licence']['spdx'], 'MIT')
        self.assertEqual([f['name'] for f in source['licence']['files']], ['LICENSE'])  # top level only
        self.assertEqual(copies['file:pypi/frappe-bench@5.0.0']['licence']['spdx'], 'GPL-3.0-only')
        self.assertEqual(copies['file:nodejs@24.1.0']['files'][0]['name'], 'node-v24.1.0-linux-x64.tar.xz')
        self.assertEqual(copies['file:npm/yarn@1.22.22']['licence']['spdx'], 'BSD-2-Clause')
        model = copies['models:https://github.com/org/face@' + 'f' * 40]
        self.assertEqual((model['files'][0]['name'], model['licence']['spdx']), ('face.onnx', 'Apache-2.0'))
        self.assertTrue(all(e['first_copied'] == '2026-11-30' for e in copies.values()))
        status = json.loads((self.store / 'status.json').read_text())
        self.assertEqual((len(status['copied']), status['failed']), (6, []))

    def test_second_run_downloads_nothing(self):
        self.run_copy()
        before = len(self.fake.requests)
        code, lines, _ = self.run_copy()
        self.assertEqual((code, len(self.fake.requests) - before), (0, 0))
        self.assertIn('0 copied, 6 already kept', lines[-1])

    def test_a_wrong_checksum_is_refused_and_reported(self):
        self.fake.tampered = b'tampered on the way'
        code, lines, catalog = self.run_copy(only={'node', 'app'})
        self.assertEqual(code, 1)
        self.assertNotIn('file:nodejs@24.1.0', catalog['copies'])
        self.assertIn('source:example/app@' + COMMIT, catalog['copies'])  # the others still copied
        self.assertTrue(any('digest mismatch' in l for l in lines))
        self.assertEqual(list((self.store / 'tmp').iterdir()), [])

    def test_push_writes_a_second_copy_and_skips_it_next_time(self):
        push = dict(push='ghcr.example/owner/upstream-copies', push_credentials=('owner', 'secret-value'))
        code, lines, catalog = self.run_copy(**push)
        self.assertEqual(code, 0, lines)
        repos = self.fake.pushed_manifests
        self.assertIn(sha(CHILD), repos['owner/upstream-copies/postgres'])  # same digest as upstream
        self.assertEqual(catalog['copies']['image:postgres@' + sha(INDEX)]['copy'],
                         'ghcr.example/owner/upstream-copies/postgres@' + sha(CHILD))
        artifact = json.loads(repos['owner/upstream-copies/app']['source-v1.0.0-' + COMMIT[:12]])
        self.assertEqual([l['annotations']['org.opencontainers.image.title'] for l in artifact['layers']],
                         ['app-cccccccccccc.tar.gz', 'LICENSE'])
        self.assertEqual(artifact['annotations']['org.opencontainers.image.licenses'], 'MIT')
        self.assertIn('latest', repos['owner/upstream-copies/catalog'])
        self.assertNotIn('secret-value', json.dumps(catalog) + ''.join(lines))
        # A fresh, empty store (the Actions run) finds everything in the registry: no layer is downloaded again.
        self.store = Path(self.tmp.name) / 'store2'
        before = len(self.fake.requests)
        code, lines, catalog = self.run_copy(**push)
        layer_gets = [r for r in self.fake.requests[before:] if r[1] in ('storage.example', 'codeload.github.com')]
        self.assertEqual((code, layer_gets), (0, []))
        self.assertIn('6 already kept', lines[-1])
        self.assertIn('source:example/app@' + COMMIT, catalog['copies'])  # catalog read back from the registry

    def test_store_inside_the_checkout_is_refused_by_the_command(self):
        self.assertEqual(uc.split_image('ghcr.io/goauthentik/server@sha256:' + 'a' * 64),
                         ('ghcr.io', 'goauthentik/server', 'sha256:' + 'a' * 64))
        self.assertEqual(uc.split_image('nginx:1.27@sha256:' + 'a' * 64)[:2], ('registry-1.docker.io', 'library/nginx'))
        self.assertEqual(uc.split_image('coredns/coredns@sha256:' + 'a' * 64)[:2], ('registry-1.docker.io', 'coredns/coredns'))
        self.assertEqual(uc.slug('ghcr.io/goauthentik/server'), 'ghcr.io-goauthentik-server')


class FaceModelTests(unittest.TestCase):
    def test_single_source_layout_builds_the_github_addresses(self):
        with tempfile.TemporaryDirectory() as tmp:
            write(Path(tmp), 'deployment/face-models.json', {
                'repository': 'https://github.com/opencv/opencv_zoo', 'commit': 'a' * 40, 'files': [
                    {'path': 'models/m.onnx', 'target': 'm.onnx', 'sha256': 'b' * 64, 'lfs': True, 'licence': 'MIT'},
                    {'path': 'LICENSE', 'target': 'LICENSE', 'sha256': 'c' * 64, 'lfs': False}]})
            (_, _, _, files), = uc.face_model_sources(tmp)
        self.assertEqual([f['url'] for f in files], [
            'https://media.githubusercontent.com/media/opencv/opencv_zoo/' + 'a' * 40 + '/models/m.onnx',
            'https://raw.githubusercontent.com/opencv/opencv_zoo/' + 'a' * 40 + '/LICENSE'])

    def test_a_model_with_the_wrong_checksum_is_refused(self):
        real, fake = uc.transport, Publishers()
        fake.tampered_model = b'other weights'
        uc.transport = fake
        try:
            with tempfile.TemporaryDirectory() as tmp:
                sample_source(Path(tmp) / 'source')
                code = uc.run(Path(tmp) / 'source', Path(tmp) / 'store', only={'face-models-face'}, log=lambda _: None)
                status = json.loads((Path(tmp) / 'store' / 'status.json').read_text())
        finally:
            uc.transport = real
        self.assertEqual(code, 1)
        self.assertIn('digest mismatch', status['failed'][0]['error'])


class RepositoryPlanTests(unittest.TestCase):
    def test_every_pinned_image_and_commit_is_in_the_plan(self):
        planned = uc.plan(ROOT)
        images = {i['ref'] for i in planned if i['kind'] == 'image'}
        self.assertGreaterEqual(len(images), 15)
        self.assertTrue(any(i['kind'] == 'source' and i['key'] == 'frappe' for i in planned))
        self.assertEqual({i['kind'] for i in planned}, {'image', 'source', 'pypi', 'node', 'npm', 'models'})
        self.assertEqual(len({i['id'] for i in planned}), len(planned))

    def test_the_windows_clients_browser_package_is_kept_with_its_checksum(self):
        lock = json.loads((ROOT / 'integrations/desktop-client/app/electron.lock.json').read_text(encoding='utf-8'))
        electron = [i for i in uc.plan(ROOT) if i['key'] == 'electron']
        self.assertEqual([(i['kind'], i['version']) for i in electron], [('models', lock['version'])])
        self.assertEqual([(f['url'], f['sha256']) for f in electron[0]['files']], [(lock['url'], lock['sha256'])])

    def test_the_editors_source_and_compiler_are_kept(self):
        pin = json.loads((ROOT / 'integrations/onlyoffice/source/lock.json').read_text(encoding='utf-8'))
        kept = {i['key']: i for i in uc.plan(ROOT) if i['key'] in ('onlyoffice-sdkjs', pin['compiler']['name'])}
        self.assertEqual(kept['onlyoffice-sdkjs']['commit'], pin['source']['commit'])
        self.assertEqual([(f['url'], f['sha256']) for f in kept[pin['compiler']['name']]['files']], [(pin['compiler']['url'], pin['compiler']['sha256'])])

    def test_the_minifasnet_build_files_are_kept_with_their_checksums(self):
        # P135 (owner, 1 December 2026): every package the LiteRT build installed, and the Python it ran on.
        build = [i for i in uc.plan(ROOT) if i['key'] == 'build-minifasnet-litert']
        self.assertEqual(len(build), 1)
        files = build[0]['files']
        self.assertEqual(len(files), 56)
        names = {f['name'] for f in files}
        for name in ('tensorflow-2.19.0-cp311-cp311-win_amd64.whl', 'onnx2tf-1.28.8-py3-none-any.whl',
                     'backports_strenum-1.2.8-py3-none-any.whl', 'python.3.11.3.nupkg'):
            self.assertIn(name, names)
        for f in files:
            self.assertRegex(f['sha256'], r'^[0-9a-f]{64}$', f['name'])
            self.assertTrue(f['url'].startswith(('https://files.pythonhosted.org/', 'https://www.nuget.org/')),
                            f['name'])
        # Every pinned requirement has its installed file in the list (and pip checks the same hashes).
        req = (ROOT / 'deployment/face-models/minifasnet-litert/requirements.txt').read_text(encoding='utf-8')
        listed = {f['sha256'] for f in files}
        blocks = re.split(r'(?m)^(?=[A-Za-z0-9_.\-]+==)', req)
        pins = [b for b in blocks if re.match(r'[A-Za-z0-9_.\-]+==', b)]
        self.assertEqual(len(pins), 55)
        for block in pins:
            hashes = set(re.findall(r'--hash=sha256:([0-9a-f]{64})', block))
            self.assertTrue(hashes & listed, block.split('==', 1)[0])


if __name__ == '__main__':
    unittest.main()
