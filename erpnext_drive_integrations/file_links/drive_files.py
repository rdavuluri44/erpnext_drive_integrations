"""A file in Drive, for the business system (P181; owner, 4 December 2026): what it is, and its bytes as a stream.

Drive (ownCloud Infinite Scale) is the one home of every file; chat, mail, ERP records and outside rooms keep a link.
These two functions are what a module needs to keep a link instead of a copy:

* `resolve(space_id, path)`: the file's space, path, Drive id, name, size, Drive's own checksum and version mark;
* `stream(space_id, path)`: its bytes in pieces, never the whole file in memory.
* `part(space_id, path, start, end, etag)`: one part of one version of it (a large file for the phone, #225).

`fingerprint` reads a file through once and answers its SHA-256 and size (Drive's own checksums are SHA-1, MD5 and
Adler-32, so the SHA-256 is ours). Nothing is kept on this server.

`store(space_id, path, source)` keeps a new file (a file uploaded into a chat room, P181) and never writes over one
that is there.

All HTTP goes through `_propfind`, `_open`, `_open_part`, `_put` and `_folders`, which use the photo store's Drive account and its
`_call` (`drive_store/drive.py`): the same account, token renewal and errors without a credential. A test stands in
for them. Drive's address and token never leave this file.
"""
import hashlib
import xml.etree.ElementTree as ET

from erpnext_drive_integrations.drive_store import drive

CHUNK = 256 * 1024
NS = {'d': 'DAV:', 'oc': 'http://owncloud.org/ns'}
_PROPFIND = (b'<?xml version="1.0"?><d:propfind xmlns:d="DAV:" xmlns:oc="http://owncloud.org/ns"><d:prop>'
             b'<d:resourcetype/><d:getcontentlength/><d:getlastmodified/><d:getcontenttype/><d:getetag/>'
             b'<oc:fileid/><oc:checksums/></d:prop></d:propfind>')


class FileGone(drive.DriveError):
    """Drive has no file at this place (any more), or it is a folder."""


class TooLarge(drive.DriveError):
    """The file is larger than the caller allows."""


class FileChanged(drive.DriveError):
    """Drive holds another version of the file than the one asked for."""


# ---------- the two Drive calls (a test stands in for these) ----------

def _propfind(space_id, path, seconds=None):
    """The file's properties as Drive answers them (WebDAV PROPFIND, Depth 0). `seconds`: how long to wait for its answer."""
    return drive._call('PROPFIND', drive._dav(space_id, path), drive._auth(), data=_PROPFIND,
                       headers={'Depth': '0', 'Content-Type': 'application/xml'}, timeout=seconds or drive.TIMEOUT_S).content


def _open(space_id, path):
    """The file's bytes in pieces (WebDAV GET, read as a stream)."""
    response = drive._call('GET', drive._dav(space_id, path), drive._auth(), stream=True)
    try:
        yield from response.iter_content(CHUNK)
    except drive.requests.RequestException as error:
        raise drive.DriveError(f'Drive stopped answering while the file was read ({type(error).__name__}).') from None
    finally:
        response.close()


def _open_part(space_id, path, start, end, etag):
    """Bytes `start` to `end` of the file, only while Drive holds version `etag` (WebDAV GET with `Range` and
    `If-Match`, read as a stream). Drive must answer 206 with exactly that range: a whole file is never passed on as
    a part."""
    response = drive._call('GET', drive._dav(space_id, path), drive._auth(), stream=True,
                           headers={'Range': f'bytes={start}-{end}', 'If-Match': f'"{etag}"'})
    try:
        if (response.status_code != 206
                or response.headers.get('Content-Range', '').split('/')[0] != f'bytes {start}-{end}'):
            raise drive.DriveError('Drive did not answer the part that was asked for.')
        yield from response.iter_content(CHUNK)
    except drive.requests.RequestException as error:
        raise drive.DriveError(f'Drive stopped answering while the file was read ({type(error).__name__}).') from None
    finally:
        response.close()


# ---------- what other modules call ----------

def parse_file(body):
    """One file's properties from a PROPFIND answer: `file_id`, `size`, `etag`, `checksum` (Drive's own, as it
    writes them, for example `SHA1:... MD5:... ADLER32:...`), `modified`, `type`. A folder is refused."""
    response = ET.fromstring(body).find('d:response', NS)
    prop = response.find('d:propstat/d:prop', NS) if response is not None else None
    if prop is None or prop.find('d:resourcetype/d:collection', NS) is not None:
        raise FileGone('Drive has no file at this place.')
    return {'file_id': prop.findtext('oc:fileid', default='', namespaces=NS),
            'size': int(prop.findtext('d:getcontentlength', default='0', namespaces=NS) or 0),
            'etag': prop.findtext('d:getetag', default='', namespaces=NS).strip('"'),
            'checksum': ' '.join((prop.findtext('oc:checksums/oc:checksum', default='', namespaces=NS) or '').split()),
            'modified': prop.findtext('d:getlastmodified', default='', namespaces=NS),
            'type': prop.findtext('d:getcontenttype', default='', namespaces=NS)}


def _gone(error):
    return ' 404 ' in str(error)


def resolve(space_id, path, seconds=None):
    """A file in Drive as the business system refers to it: `space_id`, `path`, `file_id`, `name`, `size`, `etag`,
    `checksum`, `modified`, `type`. `path` is inside the space, cleaned (`drive.clean_path`: no `..`). Raises
    `FileGone` when there is no file there, `drive.DriveError` when Drive cannot be asked, ValueError for a path
    that is not one."""
    path = drive.clean_path(path)
    if not space_id or not path:
        raise ValueError('path')
    try:
        found = parse_file(_propfind(space_id, path, seconds) if seconds else _propfind(space_id, path))
    except FileGone:
        raise
    except drive.DriveError as error:
        if _gone(error):
            raise FileGone('Drive has no file at this place.') from None
        raise
    except ET.ParseError:
        raise drive.DriveError('Drive answered something that is not a file\'s properties.') from None
    return dict(found, space_id=space_id, path=path, name=path.rsplit('/', 1)[-1])


def stream(space_id, path, limit_bytes=None):
    """The file's bytes in pieces. With `limit_bytes`, reading stops with `TooLarge` once the file turns out
    larger. Raises `FileGone` or `drive.DriveError` as `resolve`."""
    path = drive.clean_path(path)
    read = 0
    try:
        for piece in _open(space_id, path):
            if not piece:
                continue
            read += len(piece)
            if limit_bytes is not None and read > limit_bytes:
                raise TooLarge('The file is larger than allowed here.')
            yield piece
    except (FileGone, TooLarge):
        raise
    except drive.DriveError as error:
        if _gone(error):
            raise FileGone('Drive has no file at this place.') from None
        raise


def part(space_id, path, start, end, etag):
    """Bytes `start` to `end` (both included) of version `etag` of the file, in pieces. Raises `FileChanged` when
    Drive holds another version, `FileGone` or `drive.DriveError` as `resolve`, and `drive.DriveError` when Drive
    answers more or less than the part."""
    path = drive.clean_path(path)
    want, read = end - start + 1, 0
    try:
        for piece in _open_part(space_id, path, start, end, etag):
            read += len(piece)
            if read > want:
                raise drive.DriveError('Drive answered more than the part.')
            yield piece
    except drive.DriveError as error:
        if ' 412 ' in str(error):
            raise FileChanged('Drive holds another version of this file.') from None
        if _gone(error):
            raise FileGone('Drive has no file at this place.') from None
        raise
    if read != want:
        raise drive.DriveError('Drive answered less than the part.')


class FileThere(drive.DriveError):
    """Drive already holds a file at this place; nothing was written."""


def _put(space_id, path, source, content_type):
    """Write a new file from an open file object (WebDAV PUT, sent as a stream). `If-None-Match: *` makes Drive
    refuse (412) to write over a file that is there. Answers Drive's file id."""
    response = drive._call('PUT', drive._dav(space_id, path), drive._auth(), data=source,
                           headers={'Content-Type': content_type, 'If-None-Match': '*'})
    return response.headers.get('OC-FileId') or ''


def _folders(space_id, folder):
    """Make each level of a folder (an existing one is fine)."""
    drive.ensure_folders(space_id, folder)


def store(space_id, path, source, content_type='application/octet-stream'):
    """Keep a new file in Drive (P181: a file sent in chat is kept once, in Drive): its folders are made, then the
    file is written from `source` (an open file object at its start) with the store's account. Never writes over an
    existing file (`FileThere`). Answers Drive's file id. Raises `drive.DriveError` when Drive cannot be asked,
    ValueError for a path that is not one."""
    path = drive.clean_path(path)
    if not space_id or '/' not in path:
        raise ValueError('path')
    _folders(space_id, path.rsplit('/', 1)[0])
    try:
        return _put(space_id, path, source, content_type)
    except drive.DriveError as error:
        if ' 412 ' in str(error):
            raise FileThere('Drive already holds a file at this place.') from None
        raise


def fingerprint(space_id, path, limit_bytes=None, into=None):
    """The file's SHA-256 (hex) and size, read through once. `into` (a file object) receives the bytes as they are
    read, for a caller that hands over exactly what was fingerprinted; without it nothing is kept."""
    digest, size = hashlib.sha256(), 0
    for piece in stream(space_id, path, limit_bytes):
        digest.update(piece)
        size += len(piece)
        if into is not None:
            into.write(piece)
    return digest.hexdigest(), size
