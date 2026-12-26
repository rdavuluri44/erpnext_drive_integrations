#!/usr/bin/env python3
"""Trial (P397): can the bytes of an old Drive file lie elsewhere while its entry stays in its place?

ownCloud Infinite Scale keeps a file's entry (name, size, version mark, checksums, shares, versions) apart from its bytes
(a "blob", a file of its own that is written once). This starts the release we pin, on 127.0.0.1 with generated files and
nothing of ours, takes the blobs of an "old" file away as an archive would, looks at what every way to the file answers,
puts them back, and looks again. Run by GitHub (`.github/workflows/file-archive-trial.yml`):

    drive_trial.py <the ocis program>

It fails when something the guide says about this trial (docs/guides/file-archive.md) is not so.

Written with AI assistance (Claude Code).
"""
import base64
import io
import json
import os
import pathlib
import re
import secrets
import shutil
import ssl
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

BASE = 'https://127.0.0.1:9200'
TLS = ssl._create_unverified_context()      # the throwaway server's own certificate, on 127.0.0.1
PROPS = (b'<?xml version="1.0"?><d:propfind xmlns:d="DAV:" xmlns:oc="http://owncloud.org/ns"><d:prop><d:getcontentlength/>'
         b'<d:getetag/><d:getlastmodified/><oc:fileid/><oc:checksums/><oc:size/></d:prop></d:propfind>')
WRONG = []


def call(user, method, path, body=None, headers=None):
    """(status, headers, bytes)"""
    request = urllib.request.Request(BASE + path, data=body, method=method, headers=dict(headers or {}))
    if user:
        request.add_header('Authorization', 'Basic ' + base64.b64encode(':'.join(user).encode()).decode())
    try:
        with urllib.request.urlopen(request, context=TLS, timeout=30) as answer:
            return answer.status, answer.headers, answer.read()
    except urllib.error.HTTPError as error:
        return error.code, error.headers, error.read()


def graph(user, method, path, value=None):
    status, _, body = call(user, method, '/graph/' + path, json.dumps(value).encode() if value is not None else None,
                           {'Content-Type': 'application/json'})
    assert status < 300, (method, path, status, body[:300])
    return json.loads(body) if body else {}


def props(user, path, depth='0'):
    status, _, body = call(user, 'PROPFIND', path, PROPS, {'Depth': depth, 'Content-Type': 'application/xml'})
    assert status == 207, (path, status, body[:300])
    return body.decode()


def versions(user, file_id):
    return re.findall(r'<d:href>(/remote.php/dav/meta/[^<]*/v/[^<]+)</d:href>', props(user, f'/remote.php/dav/meta/{file_id}/v', '1'))


def entries_of(answer):
    """The listing without its order: Drive reads a folder's entries side by side."""
    return sorted(re.findall(r'<d:response>.*?</d:response>', answer, re.S))


def unpacked(body):
    """The contents of a tar or zip, as far as it can be read."""
    try:
        with zipfile.ZipFile(io.BytesIO(body)) as packed:
            return [packed.read(name) for name in packed.namelist()]
    except (zipfile.BadZipFile, EOFError):
        pass
    try:
        with tarfile.open(fileobj=io.BytesIO(body)) as packed:
            return [packed.extractfile(one).read() for one in packed if one.isfile()]
    except (tarfile.TarError, EOFError):
        return []


def say(what, found, wanted):
    """`wanted`: the value, or a tuple of the accepted ones."""
    right = found in wanted if isinstance(wanted, tuple) else found == wanted
    print(f"{'  ok ' if right else 'WRONG'} {what}: {found}", flush=True)
    if not right:
        WRONG.append(what)


def main(ocis):
    work = pathlib.Path(tempfile.mkdtemp(prefix='drive-trial-'))
    data = work / 'data'
    admin = ('admin', secrets.token_urlsafe(18))
    env = {**os.environ, 'OCIS_BASE_DATA_PATH': str(data), 'OCIS_CONFIG_DIR': str(work / 'config'), 'OCIS_URL': BASE,
           'OCIS_INSECURE': 'true', 'PROXY_HTTP_ADDR': '127.0.0.1:9200', 'PROXY_ENABLE_BASIC_AUTH': 'true',
           'IDM_ADMIN_PASSWORD': admin[1], 'OCIS_LOG_LEVEL': 'error', 'OCIS_EXCLUDE_RUN_SERVICES': 'idp',
           'OCIS_SHARING_PUBLIC_SHARE_MUST_HAVE_PASSWORD': 'false', 'STORAGE_USERS_OCIS_ASYNC_UPLOADS': 'true'}
    subprocess.run([ocis, 'init', '--insecure', 'true'], env=env, check=True, stdout=subprocess.DEVNULL)
    log = open(work / 'log', 'wb')
    server = subprocess.Popen([ocis, 'server'], env=env, stdout=log, stderr=log)
    try:
        for _ in range(120):
            try:
                if call(admin, 'GET', '/graph/v1.0/me/drives')[0] == 200:
                    break
            except OSError:
                pass
            time.sleep(1)
        else:
            raise SystemExit('the server did not start:\n' + (work / 'log').read_text(errors='replace')[-3000:])
        trial(ocis, env, data, admin)
    finally:
        server.terminate()
        server.wait(30)
    errors = (work / 'log').read_text(errors='replace')
    print('panics in the log:', errors.count('panic'))
    shutil.rmtree(work, ignore_errors=True)
    if WRONG:
        raise SystemExit(f'{len(WRONG)} findings are not as the guide says: {WRONG}')


def trial(ocis, env, data, admin):
    other = ('priya', secrets.token_urlsafe(18) + 'aA1!')
    graph(admin, 'POST', 'v1.0/users', {'displayName': 'Priya', 'onPremisesSamAccountName': other[0],
                                        'mail': 'priya@example.com', 'passwordProfile': {'password': other[1]}})
    drive = graph(admin, 'GET', 'v1.0/me/drive')['id']
    dav = f'/dav/spaces/{drive}'
    texts = [f'version {n} '.encode() * 5000 for n in range(3)]
    for text in texts:
        assert call(admin, 'PUT', f'{dav}/old.txt', text)[0] in (201, 204)
        time.sleep(1.5)
    call(admin, 'PUT', f'{dav}/other.txt', b'stays here')
    call(admin, 'PUT', f'{dav}/bin.txt', b'to the bin ' * 100)
    call(admin, 'MKCOL', f'{dav}/folder')
    time.sleep(2)
    file_id = re.search(r'<oc:fileid>([^<]+)', props(admin, f'{dav}/old.txt'))[1]
    item = graph(admin, 'POST', f'v1beta1/drives/{drive}/items/{file_id}/createLink', {'type': 'view'})
    link = item['link']['webUrl'].rsplit('/', 1)[1]
    priya = graph(other, 'GET', 'v1.0/me')['id']
    viewer = 'b1e2218d-eef8-4d4c-b82d-0f1a1b48f3b5'
    graph(admin, 'POST', f'v1beta1/drives/{drive}/items/{file_id}/invite',
          {'recipients': [{'objectId': priya, '@libre.graph.recipient.type': 'user'}], 'roles': [viewer]})
    time.sleep(1)
    shared = graph(other, 'GET', 'v1beta1/me/drive/sharedWithMe')['value'][0]
    shared_path = '/dav/spaces/' + shared['remoteItem']['id']
    say('the versions before', len(versions(admin, file_id)), 2)
    say('the shared file opens for the other person', call(other, 'GET', shared_path)[2] == texts[2], True)
    before = props(admin, f'{dav}/old.txt')
    etag = re.search(r'<d:getetag>([^<]+)', before)[1].replace('&#34;', '"').replace('&quot;', '"')
    unchanged = {'If-None-Match': etag}
    print('       a client that has the file asks whether it changed, before:', call(admin, 'GET', f'{dav}/old.txt', headers=unchanged)[0])
    folder_id = file_id.split('!')[0] + '!' + file_id.split('!')[0].split('$')[1]
    zipped = f'/archiver?id={urllib.parse.quote(folder_id)}'
    status, _, body = call(admin, 'GET', zipped)
    print('       the folder as one download, before:', status, 'whole:', texts[2] in unpacked(body), flush=True)
    listing = entries_of(props(admin, dav, '1'))

    print('--- the bytes are taken away')
    blobs = [p for p in data.rglob('*') if p.is_file() and '/blobs/' in p.as_posix() and '/storage/users/' in p.as_posix()]
    kept = {}
    for blob in blobs:
        content = blob.read_bytes()
        if content in texts or content.startswith(b'to the bin'):
            kept[blob] = content
            blob.unlink()
    say('blobs taken (three versions and one more file)', len(kept), 4)
    say('the entry is the same: size, version mark, date, checksums', props(admin, f'{dav}/old.txt') == before, True)
    after = entries_of(props(admin, dav, '1'))
    say('the folder looks the same', after == listing, True)
    if after != listing:
        print('       before:', listing, '\n       after: ', after)
    status, headers, body = call(admin, 'GET', f'{dav}/old.txt')
    say('opening it', (status, len(body)), ((500, 0), (404, 0)))
    print('       a client that has the file asks whether it changed:', call(admin, 'GET', f'{dav}/old.txt', headers=unchanged)[0])
    status, _, body = call(admin, 'GET', zipped)
    inside = unpacked(body)
    print('       the folder as one download:', status, 'readable parts:', len(inside), 'the file in it:', texts[2] in inside)
    status, headers, _ = call(admin, 'HEAD', f'{dav}/old.txt')
    say('HEAD', (status, headers.get('Content-Length')), ((200, str(len(texts[2]))),))
    say('the public link', call(None, 'GET', f'/dav/public-files/{link}/old.txt')[0], (500, 404))
    say('the person it is shared with sees it', call(other, 'PROPFIND', shared_path, PROPS, {'Depth': '0'})[0], 207)
    say('and opening it answers them', call(other, 'GET', shared_path)[0], (500, 404))
    say('the versions are listed', len(versions(admin, file_id)), 2)
    say('opening an old version', call(admin, 'GET', versions(admin, file_id)[0])[0], (500, 404))
    status = call(admin, 'COPY', f'{dav}/old.txt', headers={'Destination': f'{BASE}{dav}/folder/copy.txt'})[0]
    found = call(admin, 'PROPFIND', f'{dav}/folder/copy.txt', PROPS, {'Depth': '0'})[0]
    size = re.search(r'<d:getcontentlength>(\d+)', props(admin, f'{dav}/folder/copy.txt'))[1] if found == 207 else None
    print('       copying it answers', status, '; a copy is there:', found, size, flush=True)
    COPY.update(status=status, there=found, size=size)
    say('moving and renaming it', call(admin, 'MOVE', f'{dav}/old.txt', headers={
        'Destination': f'{BASE}{dav}/folder/new name.txt'})[0], (201, 204))
    where = f'{dav}/folder/new%20name.txt'
    say('its id is the same afterwards', re.search(r'<oc:fileid>([^<]+)', props(admin, where))[1], file_id)
    say('going back to an old version', call(admin, 'COPY', versions(admin, file_id)[-1], headers={
        'Destination': f'{BASE}/remote.php/dav/spaces/{file_id}'})[0], (201, 204))
    time.sleep(1)
    now = props(admin, where)
    say('a new version over it', call(admin, 'PUT', where, b'newest words')[0], (201, 204))
    time.sleep(2)
    say('the new version opens', call(admin, 'GET', where)[2], b'newest words')
    say('and the old ones are still listed', len(versions(admin, file_id)), 3)
    print('       (size after going back:', re.search(r'<d:getcontentlength>(\d+)', now)[1] + ')')
    say('deleting a file whose bytes are away', call(admin, 'DELETE', f'{dav}/bin.txt')[0], 204)
    trash = re.findall(r'<d:href>(/remote.php/dav/spaces/trash-bin/[^<]+/[^</]+)</d:href>',
                       props(admin, f'/remote.php/dav/spaces/trash-bin/{drive}', '1'))
    say('it is in the bin', len(trash), 1)
    say('emptying the bin', call(admin, 'DELETE', trash[0])[0] if trash else None, 204)
    checked = subprocess.run([ocis, 'backup', 'consistency', '-p', str(data / 'storage' / 'users')], env=env,
                             capture_output=True, text=True)
    say("the program's own backup check calls the bytes missing", (checked.stdout + checked.stderr).count('blob missing') > 0, True)

    print('--- the bytes come back')
    for blob, content in kept.items():
        if content.startswith(b'to the bin'):
            continue
        blob.parent.mkdir(parents=True, exist_ok=True)
        blob.with_suffix('.part').write_bytes(content)
        blob.with_suffix('.part').rename(blob)
    found = sorted(call(admin, 'GET', one)[2] for one in versions(admin, file_id))
    say('every old version opens and is the same', found == sorted(texts), True)
    say('the person it is shared with opens it', call(other, 'GET', shared_path)[2], b'newest words')
    say('the newest too', call(admin, 'GET', where)[2], b'newest words')


COPY = {}

if __name__ == '__main__':
    main(os.path.abspath(sys.argv[1]))
