"""Each site's map file for drawing a zone on the map (P298, 19 December 2026).

`tools/site_map/make_site_map.py` makes one PMTiles file per site (a Sentinel-2 picture, building outlines and shaded
ground) on any Linux machine and sends it here with `upload`. The file is kept as a private File attached to nothing,
owned by Administrator; the site keeps its version, when it was made and its details (bounds, zooms, scene, credit, size, SHA-256). The
previous file is removed: a map is no business record and the next one replaces it.

Calls (API.md "Site map"):
- `upload` (POST): only with the upload token (header `X-Site-Map-Token`); nothing else takes that token, and the token
  opens nothing else. The server keeps only its SHA-256 (site config `custom_hr_site_map`, key `upload_token_sha256`).
- `site_map` (GET): the site's current map (version, download address, bounds, credit), for the admin and the site's
  people, as the zone list.
- `site_map_file` (GET): the file itself, for the same people. Never a public file: a private file's own address
  would follow the Field Site's form permissions, which the site's people may not have.

Settings (site config `custom_hr_site_map`; default, range): `max_mb` 25 (1 to 256), the largest map file taken.
"""
import hashlib
import hmac
import json
import re
import struct
import urllib.parse
import zlib

import frappe
from frappe.utils import now_datetime

from erpnext_drive_integrations.custom_hr.domain import RuleError, at_own_path

HEADER = 'X-Site-Map-Token'
UPLOAD = 'erpnext_drive_integrations.custom_hr.site_map.upload'
MAX_MB = (25, 1, 256)  # owner, 22 December 2026: as Frappe's own max_file_size
MAX_DETAILS = 8 << 20  # the unpacked details (credit, building outlines): about 32,000 buildings
SENTINEL_CREDIT = 'Contains modified Copernicus Sentinel data'
FILE_PREFIX = 'site-map-'


def refuse(error, status=409):
    frappe.local.response['http_status_code'] = status
    return {'ok': False, 'code': getattr(error, 'code', 'refused'), 'message': str(error)}


def _config():
    return frappe.conf.get('custom_hr_site_map') or {}


def max_bytes():
    value = _config().get('max_mb', MAX_MB[0])
    try:
        value = int(value)
    except (TypeError, ValueError):
        value = MAX_MB[0]
    return (value if MAX_MB[1] <= value <= MAX_MB[2] else MAX_MB[0]) * 1024 * 1024


def token_ok(given):
    """The upload token against the SHA-256 kept in the site config; no token kept means no upload at all."""
    kept = str(_config().get('upload_token_sha256') or '').strip().lower()
    if len(kept) != 64 or not given:
        return False
    return hmac.compare_digest(hashlib.sha256(str(given).encode()).hexdigest(), kept)


def read_pmtiles(data):
    """What the server needs from a PMTiles v3 file: {min_zoom, max_zoom, bounds [w, s, e, n], metadata}, or a
    refusal (`map_invalid`). Only the header and the metadata are read; the tiles are the app's (JPEG only)."""
    if len(data) < 127 or data[:7] != b'PMTiles' or data[7] != 3:
        raise RuleError('This is not a PMTiles version 3 file.', 'map_invalid')
    if data[99] != 3:
        raise RuleError('The map file\'s tiles are not JPEG pictures.', 'map_invalid')
    offsets = struct.unpack_from('<11Q', data, 8)
    meta_offset, meta_length = offsets[2], offsets[3]
    internal, min_zoom, max_zoom = data[97], data[100], data[101]
    west, south, east, north = (v / 1e7 for v in struct.unpack_from('<4i', data, 102))
    if meta_offset + meta_length > len(data) or not meta_length:
        raise RuleError('The map file has no details.', 'map_invalid')
    raw = data[meta_offset:meta_offset + meta_length]
    try:
        if internal == 2:
            unpack = zlib.decompressobj(31)  # gzip, never unpacked past MAX_DETAILS (a small file can hold gigabytes)
            raw = unpack.decompress(raw, MAX_DETAILS)
            if not unpack.eof or unpack.unused_data:
                raise ValueError('cut off, too large, or more behind it')
        elif internal != 1 or len(raw) > MAX_DETAILS:
            raise ValueError('compression or size')
        metadata = json.loads(raw.decode('utf-8'))
    except (ValueError, zlib.error, RecursionError):
        raise RuleError('The map file\'s details cannot be read or are too large.', 'map_invalid')
    if not isinstance(metadata, dict) or not (-180 <= west < east <= 180 and -90 <= south < north <= 90) \
            or not min_zoom <= max_zoom <= 22:
        raise RuleError('The map file\'s place or zooms are not valid.', 'map_invalid')
    return {'min_zoom': min_zoom, 'max_zoom': max_zoom, 'bounds': [west, south, east, north], 'metadata': metadata}


def check_map(site, info):
    """The map covers the site's point (when it has one) and carries the Sentinel-2 credit."""
    credit = str(info['metadata'].get('attribution') or '')
    if SENTINEL_CREDIT not in credit or len(credit) > 2000:
        raise RuleError('The map file must carry the Copernicus Sentinel credit.', 'map_credit_missing')
    row = frappe.db.get_value('Field Site', site, ['latitude', 'longitude'], as_dict=True) or {}
    if row.get('latitude') or row.get('longitude'):
        west, south, east, north = info['bounds']
        if not (south <= float(row['latitude'] or 0) <= north and west <= float(row['longitude'] or 0) <= east):
            raise RuleError('The map file does not cover the site.', 'map_wrong_place')


def _body(cap):
    """The request body, or None when it says (or turns out) larger than `cap`. Frappe has already read the body
    (its own `max_file_size` and the frontend's body limit come first); this keeps `max_mb` the largest file kept."""
    request = getattr(frappe, 'request', None)
    if request is None:
        return b''
    if (request.content_length or 0) > cap:
        return None
    data = request.get_data()
    return None if len(data) > cap else data


def _from_private_side():
    """MD, 21 December 2026: the upload runs only inside the private network. The map-maker sends no sign-in, so a
    signed-in caller (a staff bearer token on the public gateway's route, a browser session) or a request that passed
    the sign-in gateway (it adds the X-authentik-* headers) is not the map-maker and is refused. So is a request at
    any path but the upload's own: the gateway lets some paths through without a sign-in and with those headers
    emptied (the token endpoint, the phone's sign-up), and Frappe would run the upload there from a `cmd` in the query
    or the form."""
    return (at_own_path(getattr(frappe, 'request', None), UPLOAD) and frappe.session.user == 'Guest'
            and not frappe.get_request_header('X-Authentik-Username'))


def file_name(site, version):
    """The stored file's name: the site's name kept to safe characters (no path separators, no dots run together)."""
    safe = re.sub(r'[^A-Za-z0-9_-]+', '-', str(site)).strip('-')[:60] or 'site'
    return f'{FILE_PREFIX}{safe}-{int(version)}.pmtiles'


@frappe.whitelist(allow_guest=True, methods=['POST'])
def upload(site):
    """The map-maker's upload: the whole PMTiles file as the request body, only with the upload token. Answers
    {ok, site, version, sha256, size_bytes}; refusals `not_allowed` (403), `map_too_large` (413), `site_unknown`,
    `map_invalid`, `map_credit_missing`, `map_wrong_place` (409). Only from the private side ([_from_private_side])."""
    if not _from_private_side() or not token_ok(frappe.get_request_header(HEADER)):
        return refuse(RuleError('Not allowed.', 'not_allowed'), 403)
    data = _body(max_bytes())
    if data is None:
        return refuse(RuleError('The map file is too large.', 'map_too_large'), 413)
    try:
        if not site or not frappe.db.exists('Field Site', site):
            raise RuleError('Unknown site.', 'site_unknown')
        info = read_pmtiles(data)
        check_map(site, info)
    except RuleError as error:
        return refuse(error)
    frappe.db.get_value('Field Site', site, 'name', for_update=True)  # one upload per site at a time
    before = frappe.db.get_value('Field Site', site, ['site_map_file', 'site_map_version'], as_dict=True) or {}
    version = int(before.get('site_map_version') or 0) + 1
    digest = hashlib.sha256(data).hexdigest()
    # Private, attached to nothing and owned by Administrator (the upload runs as Guest): no Frappe file rule gives it to
    # anyone; only `site_map_file` hands it out, after `_may_see` (the Opus review of P298).
    saved = frappe.get_doc(dict(doctype='File', file_name=file_name(site, version), content=data,
                                is_private=1))
    saved.flags.ignore_permissions = True
    caller = frappe.session.user
    frappe.set_user('Administrator')
    try:
        saved.insert(ignore_permissions=True)
    finally:
        frappe.set_user(caller)
    meta = info['metadata']
    details = {'bounds': info['bounds'], 'min_zoom': info['min_zoom'], 'max_zoom': info['max_zoom'],
               'scene_id': meta.get('scene_id'), 'scene_date': meta.get('scene_date'),
               'cloud_cover': meta.get('cloud_cover'), 'credit': meta.get('attribution'),
               'size_bytes': len(data), 'sha256': digest}
    frappe.db.set_value('Field Site', site, {'site_map_file': saved.name, 'site_map_version': version,
                                             'site_map_made_at': now_datetime(),
                                             'site_map_info': json.dumps(details)}, update_modified=False)
    old = before.get('site_map_file')
    if old and frappe.db.exists('File', old):
        frappe.delete_doc('File', old, ignore_permissions=True)
    return {'ok': True, 'site': site, 'version': version, 'sha256': digest, 'size_bytes': len(data)}


class _NotYours(Exception):
    """The signed-in person may not see this site."""


def _may_see(site, user):
    """The admin and the site's people, as the zone list (site_zones.zones)."""
    return 'System Manager' in frappe.get_roles(user) or frappe.db.exists('Field Site Member', {'parent': site, 'user': user,
                                                                               'enabled': 1})


def _current(site):
    user = frappe.session.user
    if user == 'Guest':
        frappe.throw('Sign in first.', frappe.PermissionError)
    if not site or not frappe.db.exists('Field Site', site):
        raise RuleError('Unknown site.', 'site_unknown')
    if not _may_see(site, user):
        raise _NotYours
    return frappe.db.get_value('Field Site', site, ['site_map_file', 'site_map_version', 'site_map_made_at',
                                                    'site_map_info'], as_dict=True) or {}


def _deny():
    frappe.local.response['http_status_code'] = 403
    return {'ok': False, 'code': 'not_allowed', 'message': 'Not your site.'}


@frappe.whitelist(methods=['GET'])
def site_map(site):
    """The site's current map for the app: `map` null when none was made yet (the app offers the walk), else
    {version, made_at, url, bounds, min_zoom, max_zoom, scene_date, credit, size_bytes, sha256}."""
    try:
        row = _current(site)
    except RuleError as error:
        return refuse(error)
    except _NotYours:
        return _deny()
    if not row.get('site_map_file'):
        return {'ok': True, 'site': site, 'map': None}
    details = json.loads(row.get('site_map_info') or '{}')
    return {'ok': True, 'site': site, 'map': {
        'version': row.get('site_map_version'), 'made_at': str(row.get('site_map_made_at') or '') or None,
        'url': f'/api/method/erpnext_drive_integrations.custom_hr.site_map.site_map_file?site={urllib.parse.quote(site, safe="")}',
        **{k: details.get(k) for k in ('bounds', 'min_zoom', 'max_zoom', 'scene_date', 'credit', 'size_bytes',
                                       'sha256')}}}


@frappe.whitelist(methods=['GET'])
def site_map_file(site):
    """The current map file's bytes (application/octet-stream) for the same people as `site_map`; never cached, never
    sniffed, as every other private download (face_queue, attendance_exception)."""
    try:
        row = _current(site)
    except RuleError as error:
        return refuse(error)
    except _NotYours:
        return _deny()
    if not row.get('site_map_file') or not frappe.db.exists('File', row['site_map_file']):
        return refuse(RuleError('This site has no map yet.', 'map_missing'))
    content = frappe.get_doc('File', row['site_map_file']).get_content()
    from werkzeug.wrappers import Response
    response = Response(content, status=200, mimetype='application/octet-stream')
    response.headers['Content-Disposition'] = f'attachment; filename="site-map-{int(row.get("site_map_version") or 0)}.pmtiles"'
    response.headers['Cache-Control'] = 'no-store, private'
    response.headers['Pragma'] = 'no-cache'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    return response
