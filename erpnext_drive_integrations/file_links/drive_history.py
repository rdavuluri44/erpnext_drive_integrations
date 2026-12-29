"""What Drive still knows of a file after it was changed, moved or deleted (P182; owner, 4 and 29 December 2026): its older
versions, the bin of a space, and who deleted something. `sent_files.py` decides what to do with it.

Tried with the pinned oCIS (9.0.0-rc.3) in a throwaway copy, 29 December 2026:

* A file keeps its id when it is renamed, moved, deleted and put back, and its older versions with it. An editor of the
  space may read them, a viewer may not. Nobody can delete a single version over the web address.
* The bin lists, puts back and empties; it hands out no content (501) and puts nothing into another space (400). A deleted
  folder is one entry; what lies in it is listed below that entry.
* Putting back over a file that is there is refused with `Overwrite: F` (412). A file's content mark (etag) stays the same
  through deleting, putting back and renaming.
* `If-Match` on DELETE is ignored: Drive deletes all the same. The caller must look first.
* A deletion is in the activity list of the space with the person's name; putting back is not.
* The space's own `oc:permissions` say what our account may do there: `DNVCK` for an editor, nothing for a viewer.
* A file just stored answers 425 (too early) for a moment before it can be read.
* `ocis revisions purge` removes every older version. It must never be run on our Drive.

All HTTP goes through `_ask` (a test stands in for it), with the store's account, as in `drive_files.py`.
"""
import json
import urllib.parse
import xml.etree.ElementTree as ET

from erpnext_drive_integrations.drive_store import drive
from erpnext_drive_integrations.file_links import drive_files

NS = drive_files.NS
CHUNK = drive_files.CHUNK
XML = {'Content-Type': 'application/xml'}
INSIDE_MAX = 5000       # entries of one deleted folder that are looked through


def _ask(method, path, **more):
    """One call to Drive; `path` starts with / and is quoted already."""
    return drive._call(method, drive.settings()['url'].rstrip('/') + path, drive._auth(), **more)


def _is(error, status):
    return f' {status} ' in str(error)


def _quoted(value):
    return urllib.parse.quote(value, safe='')


def _file(space_id, path):
    return '/dav/spaces/' + _quoted(space_id) + '/' + '/'.join(_quoted(part) for part in path.split('/'))


def node(file_id):
    """The part of a file id that names it inside its space; also its key in the bin."""
    return str(file_id or '').rpartition('!')[2]


def _entries(body):
    try:
        return ET.fromstring(body).findall('d:response', NS)
    except ET.ParseError:
        raise drive.DriveError('Drive answered something that is not a list.') from None


def _href(response):
    return urllib.parse.unquote(response.findtext('d:href', default='', namespaces=NS)).rstrip('/')


# ---------- a file by its id ----------

def by_id(file_id):
    """The file wherever it lies in its space now (`drive_files.parse_file`), or None when it is in the bin or gone."""
    try:
        return drive_files.parse_file(_ask('PROPFIND', '/dav/spaces/' + _quoted(file_id), data=drive_files._PROPFIND,
                                           headers=dict(XML, Depth='0')).content)
    except drive_files.FileGone:
        return None         # a folder
    except drive.DriveError as error:
        if _is(error, 404):
            return None
        raise


def may(space_id):
    """Whether our account is an editor (or manager) of the space: it may delete, rename and move there. None without access."""
    ask = (b'<?xml version="1.0"?><d:propfind xmlns:d="DAV:" xmlns:oc="http://owncloud.org/ns"><d:prop><oc:permissions/>'
           b'</d:prop></d:propfind>')
    try:
        body = _ask('PROPFIND', '/dav/spaces/' + _quoted(space_id), data=ask, headers=dict(XML, Depth='0')).content
    except drive.DriveError as error:
        if _is(error, 404) or _is(error, 403):
            return None
        raise
    return {'D', 'N', 'V'} <= set(_entries(body)[0].findtext('.//oc:permissions', default='', namespaces=NS))


def mark(space_id, path):
    """(id, content mark) of a file or folder at a place, or None."""
    try:
        body = _ask('PROPFIND', _file(space_id, path), data=drive_files._PROPFIND, headers=dict(XML, Depth='0')).content
    except drive.DriveError as error:
        if _is(error, 404):
            return None
        raise
    first = _entries(body)[0]
    return (first.findtext('.//oc:fileid', default='', namespaces=NS), first.findtext('.//d:getetag', default='', namespaces=NS))


def versions(file_id):
    """The older versions of a file as [(key, size)], newest first; [] when there are none or the file is not there."""
    try:
        body = _ask('PROPFIND', f'/dav/meta/{_quoted(file_id)}/v', headers={'Depth': '1'}).content
    except drive.DriveError as error:
        if _is(error, 404):
            return []
        raise
    out = []
    for response in _entries(body):
        key = _href(response).rpartition('/v/')[2] if '/v/' in _href(response) else ''
        size = response.findtext('.//d:getcontentlength', namespaces=NS)
        if key and size is not None:
            out.append((key, int(size or 0)))
    return out


def read(file_id, key=None):
    """The file's bytes in pieces: as it is now, or an older version."""
    path = '/dav/spaces/' + _quoted(file_id) if key is None else f'/dav/meta/{_quoted(file_id)}/v/{_quoted(key)}'
    response = _ask('GET', path, stream=True)
    try:
        yield from response.iter_content(CHUNK)
    except drive.requests.RequestException as error:
        raise drive.DriveError(f'Drive stopped answering while the file was read ({type(error).__name__}).') from None
    finally:
        response.close()


# ---------- the bin ----------

def _bin(space_id, under=''):
    return '/dav/spaces/trash-bin/' + _quoted(space_id) + ''.join('/' + _quoted(part) for part in under.split('/') if part)


def bin_items(space_id, under=''):
    """What lies in a space's bin (or in a deleted folder there) as {key, home, folder, size, deleted_at}: `key` is the
    path below the bin, for a deleted item its file id's node; `home` where it lay in the space."""
    body = _ask('PROPFIND', _bin(space_id, under), headers={'Depth': '1'}).content
    out, start = [], f'/trash-bin/{space_id}/'
    for response in _entries(body):
        key = _href(response).partition(start)[2]
        if not key or key == under.strip('/'):
            continue
        out.append({'key': key, 'home': response.findtext('.//oc:trashbin-original-location', default='', namespaces=NS).strip('/'),
                    'folder': response.find('.//d:resourcetype/d:collection', NS) is not None,
                    'size': int(response.findtext('.//d:getcontentlength', default='0', namespaces=NS) or 0),
                    'deleted_at': response.findtext('.//oc:trashbin-delete-timestamp', default='', namespaces=NS)})
    return out


def inside(space_id, key):
    """Every file in a deleted folder, at any depth. Raises `drive.DriveError` past INSIDE_MAX entries."""
    out, folders, seen = [], [key], 0
    while folders:
        for item in bin_items(space_id, folders.pop()):
            seen += 1
            if seen > INSIDE_MAX:
                raise drive.DriveError('The deleted folder holds too much to look through.')
            if item['folder']:
                folders.append(item['key'])
            else:
                out.append(item)
    return out


def _to(space_id, path):
    return {'Destination': drive.settings()['url'].rstrip('/') + _file(space_id, path), 'Overwrite': 'F'}


def put_back(space_id, key, path):
    """Put an item of the bin at `path`. Answers False when the bin does not hold it (any more)."""
    try:
        _ask('MOVE', _bin(space_id, key), headers=_to(space_id, path))
        return True
    except drive.DriveError as error:
        if _is(error, 404):
            return False
        raise


def move(space_id, path, to):
    """Rename inside a space. Answers False when the new name is taken or its folder is not there."""
    try:
        _ask('MOVE', _file(space_id, path), headers=_to(space_id, to))
        return True
    except drive.DriveError as error:
        if _is(error, 412) or _is(error, 409):
            return False
        raise


def delete(space_id, path):
    """Into the bin. The caller has just looked that it is the right thing (`mark`)."""
    _ask('DELETE', _file(space_id, path))


def destroy(space_id, path):
    """Delete a file of ours for good: out of the space and out of its bin. Only for files this code stored itself."""
    there = mark(space_id, path)
    if not there:
        return
    delete(space_id, path)
    try:
        _ask('DELETE', _bin(space_id, node(there[0])))
    except drive.DriveError as error:
        if not _is(error, 404):
            raise


# ---------- what changed, and by whom ----------

def marks():
    """{space id: mark} of every space the store's account is in, in one call. Anything that changes in a space, a
    deletion too, changes its mark."""
    rows = json.loads(_ask('GET', '/graph/v1.0/me/drives').content).get('value') or []
    return {row['id']: (row.get('root') or {}).get('eTag') or '' for row in rows
            if (((row.get('root') or {}).get('deleted') or {}).get('state')) != 'trashed'}


def deletions(space_id):
    """The latest deletions in a space as [(name, person's id, person's name, time)], oldest first."""
    asked = urllib.parse.urlencode({'kql': f'itemid:{space_id} AND depth:-1'})
    rows = json.loads(_ask('GET', '/graph/v1beta1/extensions/org.libregraph/activities?' + asked).content).get('value') or []
    out = []
    for row in rows:
        said = row.get('template') or {}
        if ' deleted ' not in str(said.get('message')):
            continue
        what = said.get('variables') or {}
        user = what.get('user') or {}
        out.append(((what.get('resource') or {}).get('name') or '', user.get('id') or '', user.get('displayName') or '',
                    str((row.get('times') or {}).get('recordedTime') or '')))
    return out
