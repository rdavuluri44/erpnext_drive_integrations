#!/usr/bin/env python3
"""Make one site's map file (P298): a Sentinel-2 picture, open building outlines and shaded ground in one PMTiles.

The phone app shows this file under the fence drawing screen (MapLibre), offline once downloaded. For a box of about
2 km x 2 km around the site it:

1. finds the newest Sentinel-2 Level-2A scene with little cloud through the public Earth Search STAC (no account),
   and stops when none is newer than the one the server already has (`--state-dir`): in the monsoon the server keeps
   the last clear map;
2. downloads the scene's true-colour picture (the `visual` cloud-optimised GeoTIFF) whole, checks it against the
   SHA-256 and size Earth Search publishes for it (`file:checksum`, `file:size`; no checksum or a mismatch: nothing is
   sent and the server keeps its map), and makes 256-pixel JPEG tiles in web-map projection, zoom 10 to 16 by default;
3. shades them with the ground's relief from the Copernicus DEM GLO-30 (30 m; read by HTTP range requests through
   GDAL: the bucket publishes no checksum per file);
4. adds the building outlines (and heights where known) of Microsoft's Global ML Building Footprints for the box to
   the file's metadata, for 3D blocks in the app (its index lists each part's size, no checksum);
5. writes one PMTiles v3 file with the credits, and sends it to the server with an upload token that can do nothing
   else (`custom_hr.site_map.upload`).

No AI sharpening: a 10 m picture stays a 10 m picture. Runs on any Linux machine with Python 3.12+ and the packages
in requirements.txt (README.md). Pure parts (tile maths, scene choice, PMTiles writing, credits, building clipping,
tile rendering through a given reader) need only the standard library and Pillow, and are tested offline
(tests/test_site_map_maker.py); rasterio and numpy are imported only where the pictures are read.
"""
import argparse
import csv
import datetime as dt
import gzip
import hashlib
import io
import json
import math
import os
import re
import stat
import struct
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zlib
from pathlib import Path

STAC = 'https://earth-search.aws.element84.com/v1/search'
COLLECTION = 'sentinel-2-c1-l2a'  # Earth Search's Collection 1 (ESA's reprocessed baseline); the older one is legacy
DEM_URL = ('https://copernicus-dem-30m.s3.amazonaws.com/Copernicus_DSM_COG_10_{ns}_00_{ew}_00_DEM/'
           'Copernicus_DSM_COG_10_{ns}_00_{ew}_00_DEM.tif')
BUILDINGS_INDEX = 'https://bfppub.blob.core.windows.net/%24web/2026-11-12/dataset-links.csv'
QUADKEY_ZOOM = 9  # the footprints are split by zoom-9 quadkeys
UPLOAD = '/api/method/erpnext_drive_integrations.custom_hr.site_map.upload'
MAX_ZOOM = 16  # past this Sentinel-2 (10 m) adds nothing but bytes
TILE = 256
WORLD = 20037508.342789244  # half the web-map world in metres (EPSG:3857)
EARTH_M = 6378137.0

CREDIT_SENTINEL = 'Contains modified Copernicus Sentinel data {year}'
CREDIT_DEM = ('produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH '
              '2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved. The '
              'organisations in charge of the Copernicus programme by law or by delegation do not incur any '
              'liability for any use of the Copernicus WorldDEM-30')
CREDIT_BUILDINGS = 'Building footprints: Microsoft Global ML Building Footprints (CDLA Permissive 2.0)'
BUILDINGS_SOURCE = 'Microsoft Global ML Building Footprints, ' + BUILDINGS_INDEX
TERRAIN_SOURCE = 'Copernicus DEM GLO-30 (AWS open data, copernicus-dem-30m)'
MADE_BY = 'tools/site_map/make_site_map.py'


class Refused(Exception):
    """A plain reason the tool stops; printed without a trace."""


# ---------- boxes and tiles (pure) ----------

def bbox_from_center(lat, lon, size_km=2.0):
    """(west, south, east, north) of a square box of `size_km` around the point."""
    if not (-85 < lat < 85 and -180 <= lon <= 180) or not 0.1 <= size_km <= 20:
        raise Refused('the centre must be a real place and the box 0.1 to 20 km wide')
    half = size_km / 2
    dlat = half / 111.32
    dlon = half / (111.32 * math.cos(math.radians(lat)))
    return (round(lon - dlon, 7), round(lat - dlat, 7), round(lon + dlon, 7), round(lat + dlat, 7))


def parse_bbox(text):
    try:
        w, s, e, n = (float(v) for v in text.split(','))
    except ValueError:
        raise Refused('--bbox is west,south,east,north in degrees')
    if not (-180 <= w < e <= 180 and -85 < s < n < 85) or (e - w) > 0.5 or (n - s) > 0.5:
        raise Refused('--bbox must be a real box of at most 0.5 degrees a side')
    return (w, s, e, n)


def tile_xy(lon, lat, z):
    n = 1 << z
    x = int((lon + 180) / 360 * n)
    y = int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)
    return min(max(x, 0), n - 1), min(max(y, 0), n - 1)


def tiles_for(bbox, min_zoom, max_zoom):
    """Every (z, x, y) tile that touches the box, zoom by zoom."""
    if not 0 <= min_zoom <= max_zoom <= MAX_ZOOM:
        raise Refused(f'zooms must satisfy 0 <= min <= max <= {MAX_ZOOM}')
    w, s, e, n = bbox
    out = []
    for z in range(min_zoom, max_zoom + 1):
        x0, y0 = tile_xy(w, n, z)
        x1, y1 = tile_xy(e, s, z)
        out += [(z, x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)]
    return out


def tile_bounds(z, x, y):
    """The tile's (minx, miny, maxx, maxy) in web-map metres (EPSG:3857)."""
    size = 2 * WORLD / (1 << z)
    return (-WORLD + x * size, WORLD - (y + 1) * size, -WORLD + (x + 1) * size, WORLD - y * size)


def ground_metres_per_pixel(z, lat):
    return 2 * WORLD / (1 << z) / TILE * math.cos(math.radians(lat))


def overview_level(metres_per_pixel, native_m, levels):
    """Which overview of a cloud-optimised GeoTIFF to read (None = full resolution): the coarsest one still at least
    as fine as the tile, so a zoom-10 tile reads a few hundred pixels, not the whole scene. Overview i is
    native * 2**(i + 1)."""
    best = None
    for i in range(levels):
        if native_m * 2 ** (i + 1) <= metres_per_pixel:
            best = i
    return best


def quadkey(x, y, z):
    digits = []
    for i in range(z, 0, -1):
        mask = 1 << (i - 1)
        digits.append(str((1 if x & mask else 0) + (2 if y & mask else 0)))
    return ''.join(digits)


def quadkeys_for(bbox):
    return sorted({quadkey(x, y, z) for z, x, y in tiles_for(bbox, QUADKEY_ZOOM, QUADKEY_ZOOM)})


def dem_urls(bbox):
    """The Copernicus DEM 1-degree cells the box touches."""
    w, s, e, n = bbox
    urls = []
    for lat in range(math.floor(s), math.floor(n) + 1):
        for lon in range(math.floor(w), math.floor(e) + 1):
            ns = ('N' if lat >= 0 else 'S') + f'{abs(lat):02d}'
            ew = ('E' if lon >= 0 else 'W') + f'{abs(lon):03d}'
            urls.append(DEM_URL.format(ns=ns, ew=ew))
    return urls


# ---------- the scene (pure, then the search) ----------

def scene_date(feature):
    return str(feature.get('properties', {}).get('datetime', ''))[:10]


def pick_scene(features, max_cloud, state=None):
    """The newest scene with a `visual` picture under the cloud limit and newer than the one the server has
    (`state`); None when there is none: the server keeps its current map."""
    have = (state or {}).get('scene_date') or ''
    have_id = (state or {}).get('scene_id')
    usable = [f for f in features
              if 'visual' in (f.get('assets') or {})
              and isinstance(f.get('properties', {}).get('eo:cloud_cover'), (int, float))
              and f['properties']['eo:cloud_cover'] < max_cloud
              and scene_date(f) > have and f.get('id') != have_id]
    usable.sort(key=lambda f: (f['properties'].get('datetime', ''), -f['properties']['eo:cloud_cover']), reverse=True)
    return usable[0] if usable else None


def stac_query(bbox, days, max_cloud, today=None):
    today = today or dt.datetime.now(dt.timezone.utc).date()
    start = today - dt.timedelta(days=days)
    return {'collections': [COLLECTION], 'bbox': list(bbox),
            'datetime': f'{start.isoformat()}T00:00:00Z/{today.isoformat()}T23:59:59Z',
            'query': {'eo:cloud_cover': {'lt': max_cloud}},
            'sortby': [{'field': 'properties.datetime', 'direction': 'desc'}], 'limit': 50}


def stac_search(bbox, days, max_cloud):
    body = json.dumps(stac_query(bbox, days, max_cloud)).encode()
    request = urllib.request.Request(STAC, data=body, method='POST',
                                     headers={'Content-Type': 'application/json', 'Accept': 'application/geo+json'})
    with FETCHER.open(request, timeout=60) as answer:
        return json.load(answer).get('features', [])


# ---------- the picture, downloaded whole and checked against the scene's published checksum ----------

def published_sha256(asset):
    """The SHA-256 Earth Search publishes for an asset (`file:checksum`, a multihash: 0x12 sha2-256, 0x20 bytes,
    then the digest), as hex; None when it publishes none."""
    value = str((asset or {}).get('file:checksum') or '').lower()
    if len(value) == 68 and value.startswith('1220') and all(c in '0123456789abcdef' for c in value):
        return value[4:]
    return None


def https_only(url):
    """The address as given; anything but https is refused (a scene or the index names the file, not we)."""
    if urllib.parse.urlsplit(str(url)).scheme != 'https':
        raise Refused(f'not an https address: {str(url)[:200]}; the server keeps its current map')
    return url


class _HttpsRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect is followed to an https address only."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(req, fp, code, msg, headers, https_only(newurl))


FETCHER = urllib.request.build_opener(_HttpsRedirect)  # everything the tool reads; the upload has its own, OPENER


MAX_PICTURE_BYTES = 2 << 30  # the most a picture may be, whatever size is published (a full tile is a few hundred MB)


def checked_download(asset, path, opener=None):
    """Downloads the asset whole to `path` and checks its SHA-256 (and `file:size`) against what the scene publishes;
    a picture without a published checksum, or one that does not match, is refused and the server keeps its map."""
    want = published_sha256(asset)
    if want is None:
        raise Refused('the scene publishes no SHA-256 for its picture; the server keeps its current map')
    expected_size = asset.get('file:size')
    expected_size = expected_size if isinstance(expected_size, int) and expected_size > 0 else None
    if expected_size and expected_size > MAX_PICTURE_BYTES:
        raise Refused('the scene publishes a picture larger than 2 GB; the server keeps its current map')
    limit = expected_size or MAX_PICTURE_BYTES
    digest, size = hashlib.sha256(), 0
    with (opener or FETCHER.open)(https_only(asset['href']), timeout=600) as answer, open(path, 'wb') as out:
        while chunk := answer.read(1 << 20):
            size += len(chunk)
            if size > limit:  # stop at once: never more than the published size (or the ceiling) is read
                break
            digest.update(chunk)
            out.write(chunk)
    if size > limit or digest.hexdigest() != want or (expected_size is not None and size != expected_size):
        Path(path).unlink(missing_ok=True)
        raise Refused('the picture does not match the checksum the scene publishes; the server keeps its current map')
    return path


# ---------- state: which scene the server has ----------

def _state_file(state_dir, site):
    safe = hashlib.sha256(site.encode()).hexdigest()[:16]  # a site name is never a path
    return Path(state_dir) / f'{safe}.json'


def load_state(state_dir, site):
    if not state_dir:  # no --state-dir: nothing is known of what the server has
        return {}
    path = _state_file(state_dir, site)
    return json.loads(path.read_text(encoding='utf-8')) if path.is_file() else {}


def save_state(state_dir, site, scene, answer):
    path = _state_file(state_dir, site)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({'site': site, 'scene_id': scene['id'], 'scene_date': scene_date(scene),
                                'version': answer.get('version'), 'sha256': answer.get('sha256')}, indent=1),
                    encoding='utf-8')


# ---------- buildings (pure clipping, then the download) ----------

def clip_buildings(lines, bbox):
    """GeoJSON features (one per line) whose outline touches the box, coordinates to 6 decimals; `height_m` when the
    dataset measured one (it writes null, or -1 in older parts, when not)."""
    w, s, e, n = bbox
    out = []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        feature = json.loads(line)
        geometry = feature.get('geometry') or {}
        if geometry.get('type') != 'Polygon' or not geometry.get('coordinates'):
            continue
        ring = geometry['coordinates'][0]
        xs, ys = [p[0] for p in ring], [p[1] for p in ring]
        if max(xs) < w or min(xs) > e or max(ys) < s or min(ys) > n:
            continue
        kept = {'type': 'Feature', 'properties': {},
                'geometry': {'type': 'Polygon', 'coordinates': [[[round(x, 6), round(y, 6)] for x, y, *_ in r]
                                                                for r in geometry['coordinates']]}}
        height = (feature.get('properties') or {}).get('height')
        if isinstance(height, (int, float)) and height > 0:
            kept['properties']['height_m'] = round(float(height), 1)
        out.append(kept)
    return {'type': 'FeatureCollection', 'features': out}


MAX_INDEX = 64 << 20  # the most the building index may be (22 December 2026: 6 MB)
MAX_PART = 512 << 20  # the most one packed part may be, whatever the index lists (the largest that day: 299.6 MB)


def listed_bytes(size):
    """The most bytes a part of the index's `Size` ("74.7KB", of the packed file) may have: the index rounds to one
    decimal, so a tenth of the unit more."""
    found = re.fullmatch(r'(\d{1,6}(?:\.\d{1,3})?)(B|KB|MB)', str(size or '').strip())
    if not found:
        raise Refused(f'the building index lists no usable size ({str(size)[:40]}); the server keeps its current map')
    most = math.ceil((float(found[1]) + 0.1) * {'B': 1, 'KB': 1 << 10, 'MB': 1 << 20}[found[2]])
    if most > MAX_PART:
        raise Refused(f'the building index lists a part of {size}, more than 512 MB; the server keeps its current map')
    return most


def building_parts(index_lines, keys):
    """(address, the most bytes) of each part of the index in these quadkeys."""
    wanted, rows = set(keys), csv.DictReader(index_lines)
    if not {'QuadKey', 'Url', 'Size'} <= set(rows.fieldnames or ()):  # another page: never "no buildings here"
        raise Refused('the building index cannot be read; the server keeps its current map')
    return [(row['Url'], listed_bytes(row['Size'])) for row in rows if row['QuadKey'] in wanted]


MAX_UNPACKED = 20  # a part unpacks to at most this many times its listed size (the real ones: about 5)


def whole(answer, most, what):
    """All of an answer of at most `most` bytes. A read with a limit does not say that the connection closed early: what
    is left of the announced length (`length`) does."""
    data = answer.read(most + 1)
    if len(data) > most:
        raise Refused(f'{what} is larger than it may be; the server keeps its current map')
    if not data or getattr(answer, 'length', None):
        raise Refused(f'{what} arrived cut off; the server keeps its current map')
    return data


def part_lines(answer, most):
    """The lines of one packed part, unpacked one at a time: refused as soon as more than `most` bytes arrive, more than
    `MAX_UNPACKED` times that come out, or one line is larger than all of a map's details may be."""
    packed, left = whole(answer, most, 'a building part'), most * MAX_UNPACKED
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(packed)) as part:
            while line := part.readline(min(left, MAX_DETAILS) + 1):
                left -= len(line)
                if left < 0 or len(line) > MAX_DETAILS:
                    raise Refused('a building part unpacks to far more than it should; the server keeps its current map')
                yield line.decode('utf-8')
    except (EOFError, OSError, zlib.error, ValueError) as error:
        raise Refused(f'a building part cannot be unpacked ({type(error).__name__}); the server keeps its current map')


def fetch_buildings(bbox, index_url=BUILDINGS_INDEX):
    with FETCHER.open(https_only(index_url), timeout=300) as answer:
        index = whole(answer, MAX_INDEX, 'the building index').decode('utf-8', 'replace')
    parts = building_parts(io.StringIO(index), quadkeys_for(bbox))

    def lines():
        for url, most in parts:
            with FETCHER.open(https_only(url), timeout=300) as answer:
                yield from part_lines(answer, most)
    try:
        return clip_buildings(lines(), bbox)
    except ValueError as error:  # a line that is not GeoJSON
        raise Refused(f'a building part cannot be read ({type(error).__name__}); the server keeps its current map')


# ---------- credits and metadata (pure) ----------

def attribution(year, buildings=True, terrain=True):
    parts = [CREDIT_SENTINEL.format(year=year)]
    if buildings:
        parts.append(CREDIT_BUILDINGS)
    if terrain:
        parts.append(CREDIT_DEM)
    return '; '.join(parts)


def metadata(scene, buildings, elevation=None, terrain=True):
    meta = {'name': 'site map', 'format': 'jpg', 'type': 'baselayer',
            'attribution': attribution(scene_date(scene)[:4], bool(buildings['features']), terrain),
            'scene_id': scene['id'], 'scene_date': scene_date(scene),
            'cloud_cover': scene['properties']['eo:cloud_cover'],
            'buildings': buildings, 'buildings_source': BUILDINGS_SOURCE,
            'terrain_source': TERRAIN_SOURCE if terrain else None, 'made_by': MADE_BY}
    if elevation:
        meta['elevation_min_m'], meta['elevation_max_m'] = elevation
    return meta


MAX_DETAILS = 8 << 20  # the server unpacks no more of a file's details (site_map.MAX_DETAILS)


def details_bytes(meta):
    return json.dumps(meta, separators=(',', ':'), ensure_ascii=False).encode()


def fitted_metadata(scene, buildings, elevation=None, terrain=True):
    """The details, measured before anything is sent: too large for the server with the building outlines, they go
    without them (and without their credit), said in words; still too large: refused."""
    meta = metadata(scene, buildings, elevation, terrain)
    if len(details_bytes(meta)) >= MAX_DETAILS:
        print(f'{len(buildings["features"])} buildings are too many for one map file: the map goes without buildings '
              '(a smaller --size-km keeps them)')
        meta = metadata(scene, dict(buildings, features=[]), elevation, terrain)
        if len(details_bytes(meta)) >= MAX_DETAILS:
            raise Refused('the map\'s details are too large for the server, also without buildings; it keeps its current map')
    return meta


# ---------- PMTiles v3 (pure; https://github.com/protomaps/PMTiles/blob/main/spec/v3/spec.md) ----------

def zxy_to_tileid(z, x, y):
    """The tile's position on the Hilbert curve, counted over all lower zooms first (PMTiles v3)."""
    if not 0 <= x < (1 << z) or not 0 <= y < (1 << z):
        raise ValueError('tile outside its zoom')
    acc = ((1 << (2 * z)) - 1) // 3
    for a in range(z - 1, -1, -1):  # as the specification's reference code, step for step
        s = 1 << a
        rx, ry = s & x, s & y
        acc += ((3 * rx) ^ ry) << a
        if ry == 0:
            if rx != 0:
                x, y = s - 1 - x, s - 1 - y
            x, y = y, x
    return acc


def varint(n):
    out = bytearray()
    while True:
        byte = n & 0x7F
        n >>= 7
        if n:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return bytes(out)


def directory(entries):
    """(tile_id, offset, length) sorted by tile_id, one tile each, as a gzip-compressed PMTiles directory."""
    raw = bytearray(varint(len(entries)))
    last = 0
    for tile_id, _, _ in entries:
        raw += varint(tile_id - last)
        last = tile_id
    raw += b''.join(varint(1) for _ in entries)
    raw += b''.join(varint(length) for _, _, length in entries)
    for i, (_, offset, _) in enumerate(entries):
        previous = entries[i - 1] if i else None
        raw += varint(0) if previous and offset == previous[1] + previous[2] else varint(offset + 1)
    return gzip.compress(bytes(raw), mtime=0)


def _e7(value):
    return int(round(value * 10_000_000))


def write_pmtiles(tiles, meta, bbox, min_zoom, max_zoom):
    """One PMTiles v3 file: header, root directory, metadata, tile data. `tiles`: {(z, x, y): JPEG bytes}. Tiles
    with the same bytes are kept once. Clustered; JPEG tiles (3), stored as they are (1); directory and metadata
    gzip (2)."""
    ordered = sorted((zxy_to_tileid(*key), data) for key, data in tiles.items())
    blob, entries, seen = bytearray(), [], {}
    for tile_id, data in ordered:
        digest = hashlib.sha256(data).digest()
        if digest not in seen:
            seen[digest] = (len(blob), len(data))
            blob += data
        entries.append((tile_id, *seen[digest]))
    root = directory(entries)
    if 127 + len(root) > 16384:
        raise Refused('too many tiles for one root directory: make the box smaller or lower --max-zoom')
    meta_bytes = gzip.compress(details_bytes(meta), mtime=0)
    root_at, meta_at = 127, 127 + len(root)
    data_at = meta_at + len(meta_bytes)
    w, s, e, n = bbox
    header = struct.pack('<7sB11QBBBBBBiiiiBii', b'PMTiles', 3,
                         root_at, len(root), meta_at, len(meta_bytes), data_at, 0, data_at, len(blob),
                         len(entries), len(entries), len(seen),
                         1, 2, 1, 3, min_zoom, max_zoom,
                         _e7(w), _e7(s), _e7(e), _e7(n),
                         max(min_zoom, max_zoom - 2), _e7((w + e) / 2), _e7((s + n) / 2))
    assert len(header) == 127
    return header + root + meta_bytes + bytes(blob)


# ---------- tiles (pure, through a reader) ----------

def render(tiles, picture, shade=None, strength=0.25, quality=85):
    """{(z, x, y): JPEG bytes}. `picture(z, x, y)` gives a 256x256 RGB Pillow image or None (no picture there: the
    tile is left out); `shade(z, x, y)` a 256x256 greyscale relief or None. The relief darkens the picture by at
    most `strength` (0 = none): out = picture * (1 - strength + strength * relief / 255)."""
    from PIL import Image, ImageChops
    if not 0 <= strength <= 1:
        raise Refused('--hillshade is 0 to 1')
    out = {}
    for key in tiles:
        image = picture(*key)
        if image is None:
            continue
        image = image.convert('RGB')
        relief = shade(*key) if shade and strength else None
        if relief is not None:
            relief = relief.convert('L').point(lambda v: round(255 * (1 - strength) + strength * v))
            image = ImageChops.multiply(image, Image.merge('RGB', (relief, relief, relief)))
        buffer = io.BytesIO()
        image.save(buffer, 'JPEG', quality=quality, optimize=True)
        out[key] = buffer.getvalue()
    return out


# ---------- reading the pictures (rasterio and numpy; not in the offline test) ----------

GDAL_ENV = {'GDAL_DISABLE_READDIR_ON_OPEN': 'EMPTY_DIR', 'CPL_VSIL_CURL_ALLOWED_EXTENSIONS': '.tif',
            'GDAL_HTTP_MAX_RETRY': '4', 'GDAL_HTTP_RETRY_DELAY': '2', 'VSI_CACHE': 'TRUE'}


def _warp(url, bands, z, x, y, native_m, lat, resampling):
    import numpy as np
    import rasterio
    from rasterio.transform import from_bounds
    from rasterio.warp import reproject
    with rasterio.open(url, driver='GTiff') as probe:  # only the GeoTIFF reader: nothing else is parsed
        levels = len(probe.overviews(1))
    level = overview_level(ground_metres_per_pixel(z, lat), native_m, levels)
    options = {} if level is None else {'overview_level': level}
    with rasterio.open(url, driver='GTiff', **options) as src:
        out = np.zeros((len(bands), TILE, TILE), dtype='float32')
        reproject(source=rasterio.band(src, bands), destination=out, src_nodata=src.nodata,
                  dst_transform=from_bounds(*tile_bounds(z, x, y), TILE, TILE), dst_crs='EPSG:3857',
                  dst_nodata=np.nan, resampling=resampling)
    return out


def picture_reader(url, lat):
    def picture(z, x, y):
        import numpy as np
        from PIL import Image
        from rasterio.enums import Resampling
        rgb = _warp(url, [1, 2, 3], z, x, y, 10.0, lat, Resampling.bilinear)
        if not np.isfinite(rgb).any() or np.nanmax(rgb) <= 0:
            return None
        return Image.fromarray(np.nan_to_num(rgb).clip(0, 255).astype('uint8').transpose(1, 2, 0), 'RGB')
    return picture


def relief_reader(urls, lat, seen):
    """Relief (hillshade, sun from the north-west at 45 degrees) per tile from the DEM cell(s); `seen` collects the
    lowest and highest ground. A cell that cannot be read (sea, a withheld country tile) gives no relief."""
    def shade(z, x, y):
        import numpy as np
        from PIL import Image
        from rasterio.enums import Resampling
        elevation = None
        for url in urls:
            try:
                part = _warp(url, [1], z, x, y, 30.0, lat, Resampling.bilinear)[0]
            except Exception as error:  # noqa: BLE001  a missing cell is not fatal
                print(f'  no ground data from {url.rsplit("/", 1)[-1]}: {error}', file=sys.stderr)
                continue
            elevation = part if elevation is None else np.where(np.isfinite(part), part, elevation)
        if elevation is None or not np.isfinite(elevation).any():
            return None
        seen.extend([float(np.nanmin(elevation)), float(np.nanmax(elevation))])
        filled = np.where(np.isfinite(elevation), elevation, np.nanmean(elevation))
        dy, dx = np.gradient(filled, ground_metres_per_pixel(z, lat))
        slope = np.arctan(np.hypot(dx, dy))
        aspect = np.arctan2(-dx, dy)
        sun_az, sun_alt = math.radians(315), math.radians(45)
        value = np.sin(sun_alt) * np.cos(slope) + np.cos(sun_alt) * np.sin(slope) * np.cos(sun_az - aspect)
        return Image.fromarray((value.clip(0, 1) * 255).astype('uint8'), 'L')
    return shade


# ---------- upload ----------

def read_token(token_file=None):
    """The upload token: SITE_MAP_TOKEN, or a file only its owner may read. Never a command-line value (it would
    show in the process list and the shell history)."""
    if token_file:
        path = Path(token_file)
        if os.name == 'posix' and path.stat().st_mode & (stat.S_IRWXG | stat.S_IRWXO):
            raise Refused(f'{token_file} must be readable by its owner only (chmod 600)')
        token = path.read_text(encoding='utf-8').strip()
    else:
        token = os.environ.get('SITE_MAP_TOKEN', '').strip()
    if len(token) < 32:
        raise Refused('no upload token: set SITE_MAP_TOKEN or give --token-file (at least 32 characters)')
    return token


def upload_request(server, site, data, token, allow_http=False):
    parts = urllib.parse.urlsplit(server)
    local = parts.hostname in ('localhost', '127.0.0.1', '::1')
    if parts.scheme != 'https' and not (parts.scheme == 'http' and (local or allow_http)):
        raise Refused('--server must be https (http only for this machine, or with --allow-http on a private network)')
    url = server.rstrip('/') + UPLOAD + '?' + urllib.parse.urlencode({'site': site})
    return urllib.request.Request(url, data=data, method='POST',
                                  headers={'X-Site-Map-Token': token, 'Content-Type': 'application/octet-stream',
                                           'Accept': 'application/json'})


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect is never followed: urllib would send the token header on to the new address (the sign-in page)."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


OPENER = urllib.request.build_opener(_NoRedirect)
GATEWAY = ('the ERP itself did not answer the upload ({code}): the sign-in gateway stops it on the public address. Send to the '
           "ERP's own address on the server or private network (--allow-http there); see tools/site_map/README.md")


def page_refusal(code):
    """What to say for an error page that is not the ERP's answer: the sign-in gateway's (401, 403) means the public
    address; 413 a body limit in front of the ERP (Frappe's max_file_size or the frontend's); anything else as is."""
    if code in (401, 403):
        return GATEWAY.format(code=code)
    if code == 413:
        return "The map is too large for the server's limit."
    return f'The ERP did not answer (code {code}).'


def upload(server, site, data, token, allow_http=False):
    request = upload_request(server, site, data, token, allow_http)
    try:
        with OPENER.open(request, timeout=300) as answer:
            body = json.load(answer)
    except urllib.error.HTTPError as error:
        if 300 <= error.code < 400:
            raise Refused(GATEWAY.format(code=error.code))
        try:
            body = json.load(error)
        except ValueError:  # a page, not the ERP's own answer
            raise Refused(page_refusal(error.code))
    except ValueError:  # a 200 that is not the ERP's JSON answer
        raise Refused('The ERP did not answer as expected.')
    if not isinstance(body, dict):
        raise Refused('The ERP did not answer as expected.')
    body = body.get('message', body) if isinstance(body.get('message'), dict) else body  # Frappe wraps answers
    if not body.get('ok'):
        raise Refused(f'the server refused the map: {body.get("code")}: {body.get("message")}')
    return body


# ---------- the run ----------

def make(args, today=None):
    bbox = parse_bbox(args.bbox) if args.bbox else bbox_from_center(*_center(args.center), args.size_km)
    keys = tiles_for(bbox, args.min_zoom, args.max_zoom)
    state = load_state(args.state_dir, args.site)
    scene = pick_scene(stac_search(bbox, args.days, args.max_cloud), args.max_cloud, state)
    if scene is None:
        print('no newer clear scene; the server keeps the current map')
        return 0
    lat = (bbox[1] + bbox[3]) / 2
    print(f'scene {scene["id"]} of {scene_date(scene)}, cloud {scene["properties"]["eo:cloud_cover"]:.1f} %; '
          f'{len(keys)} tiles')
    heights = []
    # ponytail: the whole picture (a few hundred MB at most) is downloaded per site and run, so its published checksum
    # can be checked; keep one copy per scene if many sites share a scene.
    with tempfile.TemporaryDirectory() as folder, _gdal_env():
        picture = checked_download(scene['assets']['visual'], Path(folder) / 'visual.tif')
        tiles = render(keys, picture_reader(str(picture), lat),
                       relief_reader(dem_urls(bbox), lat, heights) if args.hillshade else None, args.hillshade)
    buildings = fetch_buildings(bbox, args.buildings_index) if not args.no_buildings else \
        {'type': 'FeatureCollection', 'features': []}
    elevation = (round(min(heights), 1), round(max(heights), 1)) if heights else None
    meta = fitted_metadata(scene, buildings, elevation, bool(args.hillshade))
    data = write_pmtiles(tiles, meta, bbox, args.min_zoom, args.max_zoom)
    if args.out:
        Path(args.out).write_bytes(data)
    print(f'{len(tiles)} tiles, {len(meta["buildings"]["features"])} buildings, {len(data) / 1e6:.2f} MB')
    if args.no_upload:
        return 0
    answer = upload(args.server, args.site, data, read_token(args.token_file), args.allow_http)
    if args.state_dir:
        save_state(args.state_dir, args.site, scene, answer)
    print(f'uploaded: version {answer.get("version")}')
    return 0


def _center(text):
    try:
        lat, lon = (float(v) for v in text.split(','))
    except (AttributeError, ValueError):
        raise Refused('give --center LAT,LON or --bbox W,S,E,N')
    return lat, lon


def _gdal_env():
    import rasterio
    return rasterio.Env(**GDAL_ENV)


def parser():
    p = argparse.ArgumentParser(description='Make one site map file (PMTiles) and send it to the server (P298).')
    p.add_argument('--site', required=True, help='the Field Site name in the ERP')
    where = p.add_mutually_exclusive_group(required=True)
    where.add_argument('--center', help='LAT,LON of the site')
    where.add_argument('--bbox', help='W,S,E,N in degrees')
    p.add_argument('--size-km', type=float, default=2.0)
    p.add_argument('--min-zoom', type=int, default=10)
    p.add_argument('--max-zoom', type=int, default=16)
    p.add_argument('--max-cloud', type=float, default=20.0, help='percent cloud over the scene, below which it is used')
    p.add_argument('--days', type=int, default=120, help='how far back to look for a clear scene')
    p.add_argument('--hillshade', type=float, default=0.25, help='relief strength 0 to 1 (0 = off)')
    p.add_argument('--no-buildings', action='store_true')
    p.add_argument('--buildings-index', default=BUILDINGS_INDEX)
    p.add_argument('--state-dir', help='keeps which scene the server has, per site')
    p.add_argument('--out', help='also write the file here')
    p.add_argument('--server', help="the ERP's own address on the server or private network, e.g. "
                   'http://10.0.0.5:8000 with --allow-http (the public address is stopped by the sign-in gateway)')
    p.add_argument('--token-file', help='a file (chmod 600) holding the upload token; else SITE_MAP_TOKEN')
    p.add_argument('--allow-http', action='store_true', help='allow http to --server (a private network only)')
    p.add_argument('--no-upload', action='store_true')
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        if args.max_zoom > MAX_ZOOM:
            raise Refused(f'--max-zoom at most {MAX_ZOOM}: Sentinel-2 has no more detail')
        if not args.no_upload and not args.server:
            raise Refused('give --server, or --no-upload with --out')
        return make(args)
    except Refused as error:
        print(f'make_site_map: {error}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
