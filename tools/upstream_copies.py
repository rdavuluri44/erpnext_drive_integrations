#!/usr/bin/env python3
"""Our own copies of every upstream component we pin (P124, option C).

Reads the same pinned inventory as the upstream watch (tools/upstream_watch.py) and keeps a copy of exactly what
we run, so a deleted, archived, taken-down or relicensed upstream cannot stop a rebuild:

- every container image pinned by digest: the index and the manifest for our platform, its config and layers;
- the source of every component pinned by commit (tarball of that commit) with its licence files;
- the release files the ERP build downloads (frappe-bench from PyPI, Node.js, Yarn), checked against the
  publisher's checksums;
- the face models (deployment/face-models.json), every file checked against its pinned sha256;
- the source of the office editor's spreadsheet script and the compiler it is built with (integrations/onlyoffice/source/lock.json; P61);
- the Windows client's browser engine (integrations/desktop-client/app/electron.lock.json), checked the same way (P198).

Everything lands in a content-addressed store (`blobs/sha256/<hex>`, every byte checked against its digest) with
`catalog.json` saying what each copy is, its licence at that version and when it was first copied. Copies are
never removed: an old version stays as a rollback point and as the last version under a suitable licence.

`--push ghcr.io/<owner>/<prefix>` also writes every copy to a container registry (images by manifest digest,
sources and files as OCI artifacts, the catalog as `<prefix>/catalog:latest`). It skips what the registry already
holds, so the store may be a temporary folder (the GitHub Actions run). The second place, outside GitHub, is the
store itself, synced to the RustFS bucket by the service (deployment/upstream-copies.service.example).

Network: public registries, GitHub, PyPI, nodejs.org and registry.npmjs.org only; read-only towards them. It
never changes a pin, a stack or a running service. Exit code 0 fine, 1 some copy failed (status.json lists it).
"""
import argparse
import base64
import datetime
import hashlib
import io
import json
import os
import re
import sys
import tarfile
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import upstream_watch  # noqa: E402  (the inventory is shared, so both tools see the same pins)

USER_AGENT = 'upstream-copies'
CHUNK = 1 << 20
INDEX_TYPES = ('application/vnd.oci.image.index.v1+json', 'application/vnd.docker.distribution.manifest.list.v2+json')
MANIFEST_TYPES = ('application/vnd.oci.image.manifest.v1+json', 'application/vnd.docker.distribution.manifest.v2+json')
ACCEPT = ', '.join(INDEX_TYPES + MANIFEST_TYPES)
ARTIFACT_TYPE = 'application/vnd.unformat.upstream-copy.v1'
EMPTY = b'{}'
EMPTY_DESC = {'mediaType': 'application/vnd.oci.empty.v1+json', 'size': 2,
              'digest': 'sha256:' + hashlib.sha256(EMPTY).hexdigest()}
LICENCE_FILE = re.compile(r'(?i)^(licen[cs]e|copying|notice)([.-][\w.-]*)?$')
DOCKER_HUB = 'registry-1.docker.io'


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


OPENER = urllib.request.build_opener(NoRedirect)


def transport(method, url, headers=None, data=None):
    """One HTTP request without following redirects: (status, lower-case headers, readable body).
    Tests replace this function."""
    request = urllib.request.Request(url, data=data, method=method,
                                     headers={'User-Agent': USER_AGENT, **(headers or {})})
    try:
        response = OPENER.open(request, timeout=300)
    except urllib.error.HTTPError as exc:
        response = exc
    return response.status if hasattr(response, 'status') else response.code, \
        {k.lower(): v for k, v in response.headers.items()}, response


def request(method, url, headers=None, data=None, follow=5):
    """Follow redirects ourselves: the Authorization header is dropped when the host changes (blob downloads are
    redirected to signed storage addresses that refuse a second credential)."""
    for _ in range(follow + 1):
        status, head, body = transport(method, url, headers, data)
        if status in (301, 302, 303, 307, 308) and head.get('location'):
            target = urllib.parse.urljoin(url, head['location'])
            if urllib.parse.urlsplit(target).netloc != urllib.parse.urlsplit(url).netloc:
                headers = {k: v for k, v in (headers or {}).items() if k.lower() != 'authorization'}
            body.close()
            url, method = target, ('GET' if status == 303 else method)
            continue
        return status, head, body
    raise RuntimeError('too many redirects: ' + url)


def get_json(url, headers=None):
    status, _, body = request('GET', url, {'Accept': 'application/json', **(headers or {})})
    with body:
        data = body.read()
    if status != 200:
        raise RuntimeError('HTTP %d from %s' % (status, url))
    return json.loads(data)


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(CHUNK), b''):
            digest.update(chunk)
    return 'sha256:' + digest.hexdigest()


class Store:
    """Content-addressed folder: blobs/sha256/<hex>, catalog.json, status.json."""

    def __init__(self, root):
        self.root = Path(root)
        (self.root / 'blobs' / 'sha256').mkdir(parents=True, exist_ok=True)
        (self.root / 'tmp').mkdir(exist_ok=True)
        path = self.root / 'catalog.json'
        self.catalog = json.loads(path.read_text()) if path.is_file() else {'copies': {}}

    def path(self, digest):
        algorithm, hexdigest = digest.split(':', 1)
        if algorithm != 'sha256' or not re.fullmatch(r'[0-9a-f]{64}', hexdigest):
            raise ValueError('unsupported digest ' + digest)
        return self.root / 'blobs' / 'sha256' / hexdigest

    def has(self, digest):
        return self.path(digest).is_file()

    def put_bytes(self, data, expected=None):
        digest = 'sha256:' + hashlib.sha256(data).hexdigest()
        if expected and digest != expected:
            raise RuntimeError('digest mismatch: expected %s, got %s' % (expected, digest))
        if not self.has(digest):
            tmp = self.root / 'tmp' / digest.split(':')[1]
            tmp.write_bytes(data)
            os.replace(tmp, self.path(digest))
        return digest

    def put_stream(self, body, expected=None, check=None):
        """Write a download to the store; `expected` is its sha256 digest, `check(path)` any other checksum."""
        fd, name = tempfile.mkstemp(dir=self.root / 'tmp')
        digest = hashlib.sha256()
        try:
            with os.fdopen(fd, 'wb') as f, body:
                for chunk in iter(lambda: body.read(CHUNK), b''):
                    digest.update(chunk)
                    f.write(chunk)
            result = 'sha256:' + digest.hexdigest()
            if expected and result != expected:
                raise RuntimeError('digest mismatch: expected %s, got %s' % (expected, result))
            if check:
                check(name)
            os.replace(name, self.path(result))
            return result
        finally:
            if os.path.exists(name):
                os.unlink(name)

    def read(self, digest):
        return self.path(digest).read_bytes()

    def save(self, status):
        for name, value in (('catalog.json', self.catalog), ('status.json', status)):
            tmp = self.root / 'tmp' / name
            tmp.write_text(json.dumps(value, indent=1, sort_keys=True) + '\n')
            os.replace(tmp, self.root / name)


class Registry:
    """The registry API (distribution spec), anonymous for public pulls, basic credentials for our pushes."""

    def __init__(self, host, credentials=None):
        self.host = DOCKER_HUB if host in ('docker.io', 'index.docker.io') else host
        self.credentials = credentials
        self.tokens = {}

    def call(self, method, repo, path, headers=None, data=None, scope='pull', url=None):
        url = url or 'https://%s/v2/%s/%s' % (self.host, repo, path)
        for attempt in (0, 1):
            auth = self.tokens.get((repo, scope))
            sent = {**(headers or {}), **({'Authorization': auth} if auth else {})}
            if hasattr(data, 'seek'):
                data.seek(0)
            status, head, body = request(method, url, sent, data)
            if status != 401 or attempt:
                return status, head, body
            body.close()
            self.tokens[(repo, scope)] = self.login(head.get('www-authenticate', ''), repo, scope)
        raise AssertionError('unreachable')

    def login(self, challenge, repo, scope):
        scheme, _, params = challenge.partition(' ')
        fields = dict(re.findall(r'(\w+)="([^"]*)"', params))
        basic = None
        if self.credentials:
            basic = 'Basic ' + base64.b64encode(('%s:%s' % self.credentials).encode()).decode()
        if scheme.lower() == 'basic':
            return basic
        query = {'scope': 'repository:%s:%s' % (repo, scope)}
        if fields.get('service'):
            query['service'] = fields['service']
        answer = get_json(fields['realm'] + '?' + urllib.parse.urlencode(query),
                          {'Authorization': basic} if basic else None)
        return 'Bearer ' + (answer.get('token') or answer['access_token'])

    def manifest(self, repo, reference):
        status, head, body = self.call('GET', repo, 'manifests/' + reference, {'Accept': ACCEPT})
        with body:
            data = body.read()
        if status != 200:
            raise RuntimeError('HTTP %d for manifest %s/%s@%s' % (status, self.host, repo, reference))
        return data, head.get('content-type', '').split(';')[0] or json.loads(data).get('mediaType', '')

    def blob(self, repo, digest):
        status, _, body = self.call('GET', repo, 'blobs/' + digest)
        if status != 200:
            body.close()
            raise RuntimeError('HTTP %d for blob %s/%s@%s' % (status, self.host, repo, digest[:19]))
        return body

    def exists(self, repo, kind, reference, scope='pull'):
        status, head, body = self.call('HEAD', repo, kind + '/' + reference, {'Accept': ACCEPT}, scope=scope)
        body.close()
        return status == 200, head.get('docker-content-digest')

    def push_blob(self, repo, digest, path):
        scope = 'pull,push'
        if self.exists(repo, 'blobs', digest, scope)[0]:
            return
        status, head, body = self.call('POST', repo, 'blobs/uploads/', {'Content-Length': '0'}, b'', scope=scope)
        body.close()
        if status != 202 or not head.get('location'):
            raise RuntimeError('HTTP %d starting the upload of %s to %s' % (status, digest[:19], repo))
        location = urllib.parse.urljoin('https://%s/v2/%s/blobs/uploads/' % (self.host, repo), head['location'])
        location += ('&' if '?' in location else '?') + 'digest=' + urllib.parse.quote(digest)
        size = os.path.getsize(path)
        with open(path, 'rb') as f:
            status, _, body = self.call('PUT', repo, None, {'Content-Type': 'application/octet-stream',
                                                            'Content-Length': str(size)}, f, scope, location)
        body.close()
        if status != 201:
            raise RuntimeError('HTTP %d uploading %s to %s' % (status, digest[:19], repo))

    def push_manifest(self, repo, reference, data, media_type):
        status, head, body = self.call('PUT', repo, 'manifests/' + reference,
                                       {'Content-Type': media_type, 'Content-Length': str(len(data))}, data,
                                       scope='pull,push')
        with body:
            text = body.read()[:300]
        if status != 201:
            raise RuntimeError('HTTP %d pushing manifest %s to %s: %s' % (status, reference, repo, text))
        return head.get('docker-content-digest')


def split_image(ref):
    name, digest = ref.split('@', 1)
    first = name.split('/', 1)[0]
    if '/' in name and ('.' in first or ':' in first or first == 'localhost'):
        host, repo = first, name.split('/', 1)[1]
    else:
        host, repo = DOCKER_HUB, name if '/' in name else 'library/' + name
    return host, repo.rsplit(':', 1)[0] if ':' in repo.split('/')[-1] else repo, digest


def slug(text):
    return re.sub(r'[^a-z0-9._-]+', '-', text.lower()).strip('-._') or 'item'


def tag(text):
    return (re.sub(r'[^A-Za-z0-9_.-]+', '-', str(text)).strip('-.') or 'copy')[:128]


def platform_child(index, platform):
    os_name, arch = platform.split('/', 1)
    variant = None
    if '/' in arch:
        arch, variant = arch.split('/', 1)
    for entry in index.get('manifests', []):
        p = entry.get('platform') or {}
        if p.get('os') == os_name and p.get('architecture') == arch and (variant is None or p.get('variant') == variant):
            return entry
    raise RuntimeError('no %s manifest in the index' % platform)


def face_model_sources(source):
    """The face models (P95), pinned file by file with a checksum: [(name, repository, commit, files)], where each
    file is {name, url, sha256, licence}. Reads the single-source layout and the multi-source one."""
    path = Path(source) / 'deployment/face-models.json'
    if not path.is_file():
        return []
    pins = json.loads(path.read_text())
    out = []
    # P135: the phone add-on's publishers too (`phone_sources`); the files built by us have no publisher to copy from.
    phone = [p for p in pins.get('phone_sources') or [] if p.get('repository') and p.get('commit')]
    for pin in (pins.get('sources') or [pins]) + phone:
        repository, commit = pin['repository'].rstrip('/'), pin['commit']
        files = []
        for f in pin.get('files') or []:
            url = f.get('url')
            if not url:  # files named by their path in a GitHub repository; large ones are in Git LFS
                repo = repository.removeprefix('https://github.com/')
                host = 'https://media.githubusercontent.com/media/' if f.get('lfs') else 'https://raw.githubusercontent.com/'
                url = host + repo + '/' + commit + '/' + f['path']
            files.append({'name': f.get('target') or url.rsplit('/', 1)[-1], 'url': url, 'sha256': f['sha256'],
                          'licence': f.get('licence')})
        out.append((pin.get('name') or repository, repository, commit, files))
    return out


def plan(source):
    """What to copy, from the watch's inventory plus the build lock's release files and the face models."""
    items, _ = upstream_watch.inventory(source, {})
    build = json.loads((Path(source) / 'deployment/build-lock.json').read_text())
    out = []
    for c in items:
        if c.get('image'):
            out.append({'id': 'image:' + c['image'], 'kind': 'image', 'key': c['key'], 'version': c.get('version'),
                        'ref': c['image']})
        elif c.get('github') and c.get('commit'):
            out.append({'id': 'source:%s@%s' % (c['github'], c['commit']), 'kind': 'source', 'key': c['key'],
                        'version': c.get('version') or c.get('branch') or c['commit'][:12],
                        'github': c['github'], 'commit': c['commit']})
    if build.get('bench_version'):
        out.append({'id': 'file:pypi/frappe-bench@' + build['bench_version'], 'kind': 'pypi', 'key': 'frappe-bench',
                    'version': build['bench_version'], 'package': 'frappe-bench'})
    if build.get('node_version'):
        out.append({'id': 'file:nodejs@' + build['node_version'], 'kind': 'node', 'key': 'node',
                    'version': build['node_version']})
    if build.get('yarn_version'):
        out.append({'id': 'file:npm/yarn@' + build['yarn_version'], 'kind': 'npm', 'key': 'yarn',
                    'version': build['yarn_version'], 'package': 'yarn'})
    for name, repository, commit, files in face_model_sources(source):
        if files:
            out.append({'id': 'models:%s@%s' % (repository, commit), 'kind': 'models',
                        'key': 'face-models-' + repository.rsplit('/', 1)[-1], 'version': commit[:12],
                        'origin': repository, 'files': files, 'name': name})
    out += build_file_sources(source)
    editor = Path(source) / 'integrations/onlyoffice/source/lock.json'
    if editor.is_file():  # P61: what our build of the spreadsheet script is made from
        pin = json.loads(editor.read_text(encoding='utf-8'))
        sdkjs, compiler = pin['source'], pin['compiler']
        out.append({'id': 'source:%s@%s' % (sdkjs['github'], sdkjs['commit']), 'kind': 'source', 'key': 'onlyoffice-sdkjs', 'version': sdkjs['tag'],
                    'github': sdkjs['github'], 'commit': sdkjs['commit']})
        out.append({'id': 'files:%s@%s' % (compiler['name'], compiler['sha256'][:12]), 'kind': 'models', 'key': compiler['name'], 'version': compiler['version'],
                    'origin': 'https://github.com/google/closure-compiler', 'name': 'Closure Compiler',
                    'files': [{'name': compiler['url'].rsplit('/', 1)[-1], 'url': compiler['url'], 'sha256': compiler['sha256'], 'licence': compiler['licence']}]})
    lock = Path(source) / 'integrations/desktop-client/app/electron.lock.json'
    if lock.is_file():  # P198: the Electron package the Windows client is built with
        electron = json.loads(lock.read_text(encoding='utf-8'))
        out.append({'id': 'files:electron@' + electron['sha256'][:12], 'kind': 'models', 'key': 'electron', 'version': electron['version'],
                    'origin': 'https://github.com/electron/electron', 'name': 'Electron',
                    'files': [{'name': electron['url'].rsplit('/', 1)[-1], 'url': electron['url'], 'sha256': electron['sha256'],
                               'licence': 'MIT (Electron; Chromium inside it under its own notices)'}]})
    return out


def build_file_sources(source):
    """Package files a build we run by hand installed (P135: the MiniFASNet LiteRT build), listed with their
    publisher URL and SHA-256 in a `build-files.json` under deployment/. Each list is one copy, kept with the same
    per-file checksum check as the face models; a changed list is a new copy, the old one stays."""
    out = []
    root = Path(source)
    for path in sorted((root / 'deployment').rglob('build-files.json')):
        listed = json.loads(path.read_text(encoding='utf-8'))
        files = [{'name': f['name'], 'url': f['url'], 'sha256': f['sha256'], 'licence': f.get('licence')}
                 for f in listed.get('files') or []]
        if not files:
            continue
        relative = path.relative_to(root).as_posix()
        version = hashlib.sha256(json.dumps([f['sha256'] for f in files]).encode()).hexdigest()[:12]
        out.append({'id': 'files:%s@%s' % (relative, version), 'kind': 'models',
                    'key': 'build-' + path.parent.name, 'version': version,
                    'origin': relative, 'files': files, 'name': 'build files of ' + path.parent.name})
    return out


class Copier:
    def __init__(self, store, platform='linux/amd64', github_token=None, push=None, push_credentials=None,
                 today=None):
        self.store, self.platform, self.github_token = store, platform, github_token
        self.today = str(today or datetime.date.today())
        self.registries = {}
        self.push_host = self.push_prefix = None
        if push:
            self.push_host, self.push_prefix = push.split('/', 1)
            self.target = Registry(self.push_host, push_credentials)

    def registry(self, host):
        if host not in self.registries:
            self.registries[host] = Registry(host)
        return self.registries[host]

    def github(self, path):
        headers = {'Accept': 'application/vnd.github+json'}
        if self.github_token:
            headers['Authorization'] = 'Bearer ' + self.github_token
        return get_json('https://api.github.com' + path, headers)

    def target_repo(self, item):
        return '%s/%s' % (self.push_prefix, slug(item['key']))

    def target_tag(self, item):
        if item['kind'] == 'source':
            return tag('source-' + item['version'] + '-' + item['commit'][:12])
        return tag(item['kind'] + '-' + str(item['version']))

    # --- copying into the store -------------------------------------------------------------------------------

    def copy(self, item):
        known = self.store.catalog['copies'].get(item['id'])
        if known and all(self.store.has(d) for d in known['blobs']):
            return known, False
        entry = getattr(self, 'copy_' + item['kind'])(item)
        entry.update({k: item[k] for k in ('kind', 'key', 'version') if item.get(k) is not None})
        entry['first_copied'] = (known or {}).get('first_copied', self.today)
        self.store.catalog['copies'][item['id']] = entry
        return entry, True

    def copy_image(self, item):
        host, repo, digest = split_image(item['ref'])
        registry = self.registry(host)
        data, media_type = registry.manifest(repo, digest)
        self.store.put_bytes(data, digest)
        blobs, entry = [digest], {'origin': item['ref'], 'index': None, 'platform': self.platform}
        document = json.loads(data)
        if media_type in INDEX_TYPES or 'manifests' in document:
            entry['index'] = digest
            child = platform_child(document, self.platform)
            data, media_type = registry.manifest(repo, child['digest'])
            digest = self.store.put_bytes(data, child['digest'])
            blobs.append(digest)
            document = json.loads(data)
        entry.update({'manifest': digest, 'media_type': media_type or document.get('mediaType')})
        for layer in [document['config']] + document['layers']:
            if not self.store.has(layer['digest']):
                self.store.put_stream(registry.blob(repo, layer['digest']), layer['digest'])
            blobs.append(layer['digest'])
        config = json.loads(self.store.read(document['config']['digest']))
        labels = (config.get('config') or {}).get('Labels') or {}
        entry['licence'] = {'spdx': labels.get('org.opencontainers.image.licenses') or 'not labelled',
                            'source': labels.get('org.opencontainers.image.source')}
        entry['blobs'] = blobs
        entry['size'] = sum(self.store.path(d).stat().st_size for d in set(blobs))
        return entry

    def copy_source(self, item):
        url = 'https://codeload.github.com/%s/tar.gz/%s' % (item['github'], item['commit'])
        status, _, body = request('GET', url)
        if status != 200:
            body.close()
            raise RuntimeError('HTTP %d for %s' % (status, url))
        digest = self.store.put_stream(body)
        blobs, files = [digest], []
        with tarfile.open(self.store.path(digest), 'r:gz') as archive:
            for member in archive:
                parts = member.name.split('/')
                if member.isfile() and len(parts) == 2 and LICENCE_FILE.match(parts[1]):
                    licence = self.store.put_bytes(archive.extractfile(member).read())
                    files.append({'name': parts[1], 'digest': licence})
                    blobs.append(licence)
        try:
            spdx = (self.github('/repos/%s/license?ref=%s' % (item['github'], item['commit'])).get('license') or
                    {}).get('spdx_id') or 'none'
        except Exception as exc:  # the licence files are kept either way
            spdx = 'not checked (' + upstream_watch.clean(exc, 80) + ')'
        return {'origin': 'https://github.com/%s/tree/%s' % (item['github'], item['commit']), 'archive': digest,
                'licence': {'spdx': spdx, 'files': files}, 'blobs': blobs,
                'size': self.store.path(digest).stat().st_size}

    def copy_pypi(self, item):
        meta = get_json('https://pypi.org/pypi/%s/%s/json' % (item['package'], item['version']))
        files, blobs = [], []
        for release in meta['urls']:
            status, _, body = request('GET', release['url'])
            if status != 200:
                body.close()
                raise RuntimeError('HTTP %d for %s' % (status, release['url']))
            digest = self.store.put_stream(body, 'sha256:' + release['digests']['sha256'])
            files.append({'name': release['filename'], 'digest': digest})
            blobs.append(digest)
        info = meta.get('info') or {}
        return {'origin': 'https://pypi.org/project/%s/%s/' % (item['package'], item['version']), 'files': files,
                'licence': {'spdx': info.get('license_expression') or info.get('license') or 'not stated'},
                'blobs': blobs, 'size': sum(self.store.path(d).stat().st_size for d in blobs)}

    def copy_node(self, item):
        base = 'https://nodejs.org/dist/v%s/' % item['version']
        name = 'node-v%s-%s.tar.xz' % (item['version'], self.platform.replace('linux/amd64', 'linux-x64')
                                       .replace('linux/arm64', 'linux-arm64'))
        status, _, body = request('GET', base + 'SHASUMS256.txt')
        with body:
            sums = body.read()
        if status != 200:
            raise RuntimeError('HTTP %d for %sSHASUMS256.txt' % (status, base))
        expected = next((l.split()[0] for l in sums.decode().splitlines() if l.endswith('  ' + name)), None)
        if not expected:
            raise RuntimeError(name + ' is not in SHASUMS256.txt')
        status, _, body = request('GET', base + name)
        if status != 200:
            body.close()
            raise RuntimeError('HTTP %d for %s' % (status, base + name))
        digest = self.store.put_stream(body, 'sha256:' + expected)
        sums_digest = self.store.put_bytes(sums)
        return {'origin': base + name, 'files': [{'name': name, 'digest': digest},
                                                 {'name': 'SHASUMS256.txt', 'digest': sums_digest}],
                'licence': {'spdx': 'MIT (Node.js; bundled parts under their own licences)'},
                'blobs': [digest, sums_digest], 'size': self.store.path(digest).stat().st_size}

    def copy_npm(self, item):
        meta = get_json('https://registry.npmjs.org/%s/%s' % (item['package'], item['version']))
        dist = meta['dist']
        integrity = dist.get('integrity', '')

        def check(path):
            if integrity.startswith('sha512-'):
                with open(path, 'rb') as f:
                    found = base64.b64encode(hashlib.sha512(f.read()).digest()).decode()
                if found != integrity[7:]:
                    raise RuntimeError('npm integrity mismatch for ' + item['id'])
            elif dist.get('shasum'):
                with open(path, 'rb') as f:
                    if hashlib.sha1(f.read()).hexdigest() != dist['shasum']:
                        raise RuntimeError('npm shasum mismatch for ' + item['id'])
            else:
                raise RuntimeError('npm gives no checksum for ' + item['id'])

        status, _, body = request('GET', dist['tarball'])
        if status != 200:
            body.close()
            raise RuntimeError('HTTP %d for %s' % (status, dist['tarball']))
        digest = self.store.put_stream(body, check=check)
        return {'origin': dist['tarball'], 'files': [{'name': dist['tarball'].rsplit('/', 1)[-1], 'digest': digest}],
                'licence': {'spdx': meta.get('license') or 'not stated'}, 'blobs': [digest],
                'size': self.store.path(digest).stat().st_size}

    def copy_models(self, item):
        files, blobs = [], []
        for f in item['files']:
            status, _, body = request('GET', f['url'])
            if status != 200:
                body.close()
                raise RuntimeError('HTTP %d for %s' % (status, f['url']))
            digest = self.store.put_stream(body, 'sha256:' + f['sha256'])
            files.append({'name': f['name'], 'digest': digest})
            blobs.append(digest)
        licences = sorted({str(f['licence']) for f in item['files'] if f.get('licence')})
        return {'origin': item['origin'] + ' @ ' + item['version'], 'files': files,
                'licence': {'spdx': ' / '.join(licences) or 'not stated'}, 'blobs': blobs,
                'size': sum(self.store.path(d).stat().st_size for d in blobs)}

    # --- the second copy in a registry ----------------------------------------------------------------------

    def pushed(self, item):
        repo = self.target_repo(item)
        if item['kind'] == 'image':
            host, source_repo, digest = split_image(item['ref'])
            entry = self.store.catalog['copies'].get(item['id'])
            if entry:
                manifest = entry['manifest']
            else:  # temporary store: ask the upstream which manifest is ours (small), not the layers
                data, media_type = self.registry(host).manifest(source_repo, digest)
                document = json.loads(data)
                manifest = platform_child(document, self.platform)['digest'] if (
                    media_type in INDEX_TYPES or 'manifests' in document) else digest
            return self.target.exists(repo, 'manifests', manifest, 'pull,push')[0]
        return self.target.exists(repo, 'manifests', self.target_tag(item), 'pull,push')[0]

    def push(self, item, entry):
        repo, reference = self.target_repo(item), self.target_tag(item)
        if item['kind'] == 'image':
            data = self.store.read(entry['manifest'])
            document = json.loads(data)
            for layer in [document['config']] + document['layers']:
                self.target.push_blob(repo, layer['digest'], self.store.path(layer['digest']))
            self.target.push_manifest(repo, reference, data, entry['media_type'])
            entry['copy'] = '%s/%s@%s' % (self.push_host, repo, entry['manifest'])
            return
        files = entry.get('files') or []
        if item['kind'] == 'source':
            files = [{'name': '%s-%s.tar.gz' % (slug(item['key']), item['commit'][:12]), 'digest': entry['archive']}]
            files += entry['licence']['files']
        layers = []
        for f in files:
            self.target.push_blob(repo, f['digest'], self.store.path(f['digest']))
            layers.append({'mediaType': 'application/octet-stream', 'digest': f['digest'],
                           'size': self.store.path(f['digest']).stat().st_size,
                           'annotations': {'org.opencontainers.image.title': f['name']}})
        self.target.push_blob(repo, EMPTY_DESC['digest'], self.empty_blob())
        manifest = json.dumps({'schemaVersion': 2, 'mediaType': MANIFEST_TYPES[0], 'artifactType': ARTIFACT_TYPE,
                               'config': EMPTY_DESC, 'layers': layers,
                               'annotations': {'org.opencontainers.image.source': entry['origin'],
                                               'org.opencontainers.image.version': str(item['version']),
                                               'org.opencontainers.image.licenses': str(entry['licence']['spdx'])}},
                              sort_keys=True, separators=(',', ':')).encode()
        digest = self.target.push_manifest(repo, reference, manifest, MANIFEST_TYPES[0])
        entry['copy'] = '%s/%s:%s' % (self.push_host, repo, reference) + ('@' + digest if digest else '')

    def empty_blob(self):
        self.store.put_bytes(EMPTY)
        return self.store.path(EMPTY_DESC['digest'])

    def catalog_repo(self):
        return self.push_prefix + '/catalog'

    def pull_catalog(self):
        """With a temporary store, start from the catalog already in the registry."""
        ok, _ = self.target.exists(self.catalog_repo(), 'manifests', 'latest', 'pull,push')
        if not ok:
            return
        data, _ = self.target.manifest(self.catalog_repo(), 'latest')
        layer = json.loads(data)['layers'][0]
        with self.target.blob(self.catalog_repo(), layer['digest']) as body:
            remote = json.loads(body.read())
        for key, value in remote.get('copies', {}).items():
            self.store.catalog['copies'].setdefault(key, value)

    def push_catalog(self):
        data = json.dumps(self.store.catalog, indent=1, sort_keys=True).encode()
        digest = self.store.put_bytes(data)
        repo = self.catalog_repo()
        self.target.push_blob(repo, digest, self.store.path(digest))
        self.target.push_blob(repo, EMPTY_DESC['digest'], self.empty_blob())
        manifest = json.dumps({'schemaVersion': 2, 'mediaType': MANIFEST_TYPES[0], 'artifactType': ARTIFACT_TYPE,
                               'config': EMPTY_DESC, 'layers': [{
                                   'mediaType': 'application/json', 'digest': digest, 'size': len(data),
                                   'annotations': {'org.opencontainers.image.title': 'catalog.json'}}]},
                              sort_keys=True, separators=(',', ':')).encode()
        for reference in ('latest', tag(self.today)):
            self.target.push_manifest(repo, reference, manifest, MANIFEST_TYPES[0])


def run(source, store_dir, platform='linux/amd64', github_token=None, push=None, push_credentials=None, today=None,
        only=None, log=print):
    store = Store(store_dir)
    copier = Copier(store, platform, github_token, push, push_credentials, today)
    items = [i for i in plan(source) if not only or i['key'] in only]
    copied, kept, pushed, failed = [], 0, [], []
    if push:
        copier.pull_catalog()
    for item in items:
        try:
            if push and copier.pushed(item):
                kept += 1
                continue
            entry, new = copier.copy(item)
            if new:
                copied.append(item['id'])
            else:
                kept += 0 if push else 1
            if push:
                copier.push(item, entry)
                pushed.append(item['id'])
        except Exception as exc:  # one failing copy must not stop the others
            failed.append({'id': item['id'], 'error': upstream_watch.clean(exc, 300)})
            log('FAILED ' + item['id'] + ': ' + upstream_watch.clean(exc, 300))
    if push and (copied or pushed):
        try:
            copier.push_catalog()
        except Exception as exc:
            failed.append({'id': 'catalog', 'error': upstream_watch.clean(exc, 300)})
    status = {'date': copier.today, 'components': len(items), 'copied': copied, 'already_kept': kept,
              'pushed': pushed, 'failed': failed, 'push': push or None, 'platform': platform,
              'store_bytes': sum(p.stat().st_size for p in (store.root / 'blobs' / 'sha256').iterdir())}
    store.save(status)
    log('upstream-copies %s: %d components, %d copied, %d already kept, %d pushed, %d failed' % (
        copier.today, len(items), len(copied), kept, len(pushed), len(failed)))
    return 1 if failed else 0


def read_secret(path):
    return Path(path).read_text().strip() if path and Path(path).is_file() else None


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Keep our own copies of every pinned upstream component (P124).')
    parser.add_argument('--source', default=str(Path(__file__).resolve().parents[1]), help='repository checkout')
    parser.add_argument('--store', required=True, help='copy store folder (outside the checkout)')
    parser.add_argument('--platform', default='linux/amd64', help='image platform we run (default linux/amd64)')
    parser.add_argument('--github-token-file', help='optional read-only GitHub token for licence lookups')
    parser.add_argument('--push', help='also push to this registry prefix, for example ghcr.io/<owner>/upstream-copies')
    parser.add_argument('--push-user', help='registry user for --push')
    parser.add_argument('--push-token-env', default='REGISTRY_TOKEN', help='environment variable holding the push token')
    parser.add_argument('--only', action='append', help='copy only this inventory key (repeatable)')
    args = parser.parse_args()
    store_dir, source = Path(args.store).resolve(), Path(args.source).resolve()
    if store_dir == source or source in store_dir.parents:
        sys.exit('The store must be outside the repository checkout')
    credentials = None
    if args.push:
        secret = os.environ.get(args.push_token_env)
        if not (args.push_user and secret):
            sys.exit('--push needs --push-user and the token in $' + args.push_token_env)
        credentials = (args.push_user, secret)
    sys.exit(run(source, store_dir, args.platform, read_secret(args.github_token_file), args.push, credentials,
                 only=set(args.only or [])))
