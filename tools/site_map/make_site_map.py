#!/usr/bin/env python3
"""Make one site's map file (P298): a Sentinel-2 picture, open building outlines, roads and shaded ground in one PMTiles.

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
   the file's metadata, for 3D blocks in the app (its index lists each part's size, no checksum); with
   `--google-heights` (test site only, owner, 24 December 2026) also heights estimated by Google (Open Buildings 2.5D
   Temporal) where they come without;
5. with `--basemap`, adds the box's roads, water and green areas from OpenStreetMap, out of our own copy of a part of
   Protomaps' vector file (a local file, never their servers);
6. writes one PMTiles v3 file with the credits, and sends it to the server with an upload token that can do nothing
   else (`custom_hr.site_map.upload`).

No AI sharpening: a 10 m picture stays a 10 m picture. Runs on any Linux machine with Python 3.12+ and the packages
in requirements.txt (README.md). Pure parts (tile maths, scene choice, PMTiles writing, credits, building clipping,
tile rendering through a given reader) need only the standard library and Pillow, and are tested offline
(tests/test_site_map_maker.py); rasterio and numpy are imported only where the pictures are read.
"""
import argparse
import base64
import bisect
import csv
import datetime as dt
import functools
import gzip
import hashlib
import io
import json
import math
import os
import re
import stat
import statistics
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

CREDIT_SENTINEL = 'Contains modified Copernicus Sentinel data {year}'
CREDIT_DEM = ('produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH '
              '2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved. The '
              'organisations in charge of the Copernicus programme by law or by delegation do not incur any '
              'liability for any use of the Copernicus WorldDEM-30')
CREDIT_STREETS = 'Roads, water and green areas: © OpenStreetMap contributors (ODbL, https://www.openstreetmap.org/copyright)'
CREDIT_HEIGHTS = ('Building heights: estimates adapted from Google Open Buildings 2.5D Temporal Dataset {year} '
                  '(CC BY 4.0, https://creativecommons.org/licenses/by/4.0/)')
CREDIT_BUILDINGS = 'Building footprints: Microsoft Global ML Building Footprints (CDLA Permissive 2.0)'
BUILDINGS_SOURCE = 'Microsoft Global ML Building Footprints, ' + BUILDINGS_INDEX
STREETS_SOURCE = "OpenStreetMap of {date}, cut out of Protomaps' daily file (https://build.protomaps.com)"
HEIGHTS_SOURCE = ('Model estimates: Google Open Buildings 2.5D Temporal Dataset {year}, the median inside each outline, where the outlines '
                  'come without a height')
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


# ---------- roads, water and green areas: OpenStreetMap, out of our own copy of a part of Protomaps' file ----------

BASEMAP_ZOOM = 15  # its finest zoom: about 0.3 m per step
BASEMAP_TILES = 64  # a box over more tiles than this is read one zoom coarser: less detail, no more data
MAX_PIECE = 4 << 20  # the most one packed directory or tile may be (24 December 2026: a city centre's largest was 41 KB)
MAX_PIECE_UNPACKED = 32 << 20
ROAD_CLASS = {'highway': 'major', 'major_road': 'major', 'minor_road': 'minor', 'path': 'path'}  # rail, ferry: left out
GREEN = {'park', 'garden', 'grass', 'forest', 'wood', 'scrub', 'meadow', 'orchard', 'farmland', 'golf_course',
         'recreation_ground', 'cemetery', 'national_park', 'nature_reserve', 'pitch', 'wetland'}


def unpacked(data, what):
    unpack = zlib.decompressobj(31)
    out = unpack.decompress(data, MAX_PIECE_UNPACKED)
    if not unpack.eof:
        raise Refused(f'{what} is cut off or unpacks to far more than it should')
    return out


def read_varint(data, at):
    value = 0
    for shift in range(0, 70, 7):  # ten bytes hold 64 bits, the most both formats have
        byte = data[at]
        at += 1
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value, at
    raise ValueError('a number longer than 10 bytes')


def varints(data, at=0):
    out = []
    while at < len(data):
        value, at = read_varint(data, at)
        out.append(value)
    return out


def read_directory(raw):
    """[(first tile ID, how many tiles, length, offset)] of an unpacked PMTiles directory; "how many" 0 is a leaf."""
    count, *values = varints(raw)
    if len(values) != 4 * count:
        raise Refused('a directory of the OpenStreetMap file cannot be read')
    steps, runs, lengths, offsets = (values[i * count:(i + 1) * count] for i in range(4))
    out, tile_id = [], 0
    for i in range(count):
        tile_id += steps[i]
        offset = offsets[i] - 1 if offsets[i] else out[-1][3] + out[-1][2]
        out.append((tile_id, runs[i], lengths[i], offset))
    return out


def basemap_reader(read, total, bbox, zoom):
    """(a function (z, x, y) -> the unpacked vector tile; the date of its OpenStreetMap data). `read(at, length, what)`
    gives a part of the file. Refused, as they would pass for "no roads here": a file that does not reach the zoom or
    cover the box, one that is cut off, or one of another version or without the layers this tool reads. A tile that the
    file's own list does not name gives None (the list is packed with a checksum: a damaged one cannot be read)."""
    if not total:
        raise Refused('the OpenStreetMap file is empty')
    head = read(0, min(16384, total), 'the start of the OpenStreetMap file')  # holds the header and the root directory
    if len(head) < 127 or head[:8] != b'PMTiles\x03' or tuple(head[97:100]) != (2, 2, 1):  # gzip, gzip, vector tiles
        raise Refused('the OpenStreetMap file is not in the form this tool knows')
    root_at, root_len, meta_at, meta_len, leaf_at, _, data_at, data_len = struct.unpack_from('<8Q', head, 8)
    if total < data_at + data_len:
        raise Refused('the OpenStreetMap file is cut off')
    west, south, east, north = (v / 1e7 for v in struct.unpack_from('<4i', head, 102))
    if head[101] < zoom or not (west <= bbox[0] and south <= bbox[1] and bbox[2] <= east and bbox[3] <= north):
        raise Refused(f'the OpenStreetMap file does not cover the whole box up to zoom {zoom}')
    what = 'the details of the OpenStreetMap file'
    details = json.loads(unpacked(read(meta_at, meta_len, what), what))
    layers = {layer['id'] for layer in details['vector_layers'] if 'kind' in layer['fields']}
    if not str(details.get('version')).startswith('4.') or not {'roads', 'water', 'landuse'} <= layers:
        raise Refused('the OpenStreetMap file is not a Protomaps basemap of version 4 with the layers this tool knows')
    date = re.match(r'\d{4}-\d\d-\d\d', str(details.get('planetiler:osm:osmosisreplicationtime')))

    @functools.lru_cache(maxsize=None)
    def entries(at, length):
        what = 'a directory of the OpenStreetMap file'
        return read_directory(unpacked(read(at, length, what), what))

    def tile(z, x, y):
        tile_id, found = zxy_to_tileid(z, x, y), entries(root_at, root_len)
        for _ in range(4):  # the specification allows a root and at most three levels of leaves
            first, run, length, offset = found[max(bisect.bisect_right(found, tile_id, key=lambda e: e[0]) - 1, 0)]
            if run:
                if not first <= tile_id < first + run:
                    return None
                what = 'a tile of the OpenStreetMap file'
                return unpacked(read(data_at + offset, length, what), what)
            found = entries(leaf_at + offset, length)
        raise Refused('a directory of the OpenStreetMap file cannot be read')
    return tile, date[0] if date else 'an unknown date'


def protobuf(data):
    """(field number, value) of each field of one message: a number, or bytes."""
    at = 0
    while at < len(data):
        key, at = read_varint(data, at)
        if key & 7 == 0:
            value, at = read_varint(data, at)
        else:
            size, at = read_varint(data, at) if key & 7 == 2 else ({1: 8, 5: 4}[key & 7], at)
            value, at = data[at:at + size], at + size
            if at > len(data):
                raise ValueError('cut off')
        yield key >> 3, value


def tile_features(tile):
    """(layer, tags, geometry type, the points of each line or ring, steps per tile side) of each feature of a vector
    tile (Mapbox Vector Tile 2.1)."""
    for number, layer in protobuf(tile):
        if number != 3:
            continue
        name, keys, values, extent, features = '', [], [], 4096, []
        for number, value in protobuf(layer):
            if number == 1:
                name = value.decode()
            elif number == 2:
                features.append(value)
            elif number == 3:
                keys.append(value.decode())
            elif number == 4:
                kind, value = next(protobuf(value))
                values.append(value.decode() if kind == 1 else value)
            elif number == 5:
                extent = value
        for feature in features:
            fields = dict(protobuf(feature))
            tags = varints(fields.get(2, b''))
            yield (name, {keys[k]: values[v] for k, v in zip(tags[::2], tags[1::2])}, fields.get(3),
                   paths(varints(fields.get(4, b''))), extent)


def paths(commands):
    """The lines or rings of a vector tile's geometry (moves, lines and closings, each a step from the last point)."""
    out, x, y, at = [], 0, 0, 0
    while at < len(commands):
        command, count = commands[at] & 7, commands[at] >> 3
        at += 1
        if command == 7:
            out[-1].append(out[-1][0])
            continue
        for _ in range(count):
            dx, dy = commands[at], commands[at + 1]
            at += 2
            x, y = x + ((dx >> 1) ^ -(dx & 1)), y + ((dy >> 1) ^ -(dy & 1))
            if command == 1:
                out.append([])
            out[-1].append((x, y))
    return out


def _sides(rect):
    x0, y0, x1, y1 = rect
    return (0, x0, 1), (1, y0, 1), (0, x1, -1), (1, y1, -1)


def _between(a, b, t):
    return a if t <= 0 else b if t >= 1 else (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))


def clip_line(line, rect):
    """The pieces of the line inside the rectangle (Liang-Barsky, segment by segment)."""
    out, last = [], None
    for a, b in zip(line, line[1:]):
        start, end = 0.0, 1.0
        for axis, limit, sign in _sides(rect):
            da, db = sign * (a[axis] - limit), sign * (b[axis] - limit)
            if da < 0 and db < 0:
                end = -1.0
            elif da < 0:
                start = max(start, da / (da - db))
            elif db < 0:
                end = min(end, da / (da - db))
        if start >= end:
            last = None
            continue
        p, q = _between(a, b, start), _between(a, b, end)
        if last is not None and p == last:
            out[-1].append(q)
        else:
            out.append([p, q])
        last = q
    return out


def clip_ring(ring, rect):
    """The closed ring cut to the rectangle (Sutherland-Hodgman); empty when nothing of it is inside."""
    points = ring[:-1]
    for axis, limit, sign in _sides(rect):
        kept = []
        for a, b in zip(points[-1:] + points, points):
            da, db = sign * (a[axis] - limit), sign * (b[axis] - limit)
            if (da < 0) != (db < 0):
                kept.append(_between(a, b, da / (da - db)))
            if db >= 0:
                kept.append(b)
        points = kept
    return points + points[:1]


def polygons(rings):
    """Rings grouped as [outer, hole, ...]: in a vector tile an outer ring has a positive area, a hole a negative."""
    out = []
    for ring in rings:
        area = sum(ax * by - bx * ay for (ax, ay), (bx, by) in zip(ring, ring[1:]))
        if area > 0:
            out.append([ring])
        elif area < 0 and out:
            out[-1].append(ring)
    return out


def streets_of(tiles, bbox):
    """{'roads', 'water', 'green'}: GeoJSON of the box out of vector tiles {(z, x, y): bytes}, each tile's part cut to
    the tile and the box, coordinates to 6 decimals. Roads in tunnels are left out: nothing of them shows on site."""
    w, s, e, n = bbox
    out = {'roads': [], 'water': [], 'green': []}
    for (z, x, y), data in sorted(tiles.items()):
        side = 1 << z

        def step(lon, lat, extent):
            return (((lon + 180) / 360 * side - x) * extent,
                    ((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * side - y) * extent)

        def degrees(points, extent):
            """The points in degrees; one that rounds to the same place as the one before is left out."""
            placed = [(round((x + px / extent) / side * 360 - 180, 6),
                       round(math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (y + py / extent) / side)))), 6))
                      for px, py in points]
            return [list(p) for i, p in enumerate(placed) if not i or p != placed[i - 1]]

        for layer, tags, shape, parts, extent in tile_features(data):
            (x0, y0), (x1, y1) = step(w, n, extent), step(e, s, extent)
            rect = (max(x0, 0), max(y0, 0), min(x1, extent), min(y1, extent))
            if layer == 'roads' and shape == 2 and tags.get('kind') in ROAD_CLASS and not tags.get('is_tunnel'):
                for part in parts:
                    for piece in clip_line(part, rect):
                        line = degrees(piece, extent)
                        if len(line) > 1:
                            out['roads'].append({'type': 'Feature', 'properties': {'class': ROAD_CLASS[tags['kind']]},
                                                 'geometry': {'type': 'LineString', 'coordinates': line}})
            elif shape == 3 and (layer == 'water' or layer == 'landuse' and tags.get('kind') in GREEN):
                for polygon in polygons(parts):
                    rings = [degrees(clip_ring(ring, rect), extent)[::-1] for ring in polygon]  # outer: counterclockwise
                    if len(rings[0]) > 3:
                        out['water' if layer == 'water' else 'green'].append(
                            {'type': 'Feature', 'properties': {},
                             'geometry': {'type': 'Polygon', 'coordinates': [r for r in rings if len(r) > 3]}})
    return {name: {'type': 'FeatureCollection', 'features': features} for name, features in out.items()}


def read_streets(bbox, copy):
    """The box's roads, water and green areas, and the date of the data (`streets_source`), out of `copy`: our own copy of
    a part of Protomaps' file, made with `pmtiles extract` (README.md). Nothing is asked of their servers. A tile that is
    not in the copy counts as "nothing here", and is said; a copy with none of the box's tiles does not cover the box, whatever
    it states (one made for a wider box out of a smaller copy; real ones have a tile even for open sea)."""
    zoom = next(z for z in range(BASEMAP_ZOOM, -1, -1) if len(tiles_for(bbox, z, z)) <= BASEMAP_TILES)
    with open(copy, 'rb') as file:
        def read(at, length, what):
            if not 0 < length <= MAX_PIECE:
                raise Refused(f'{what} is larger than it may be')
            file.seek(at)
            data = file.read(length)
            if len(data) != length:
                raise Refused(f'{what} is cut off')
            return data
        tile, date = basemap_reader(read, os.path.getsize(copy), bbox, zoom)
        read_tiles = {key: tile(*key) for key in tiles_for(bbox, zoom, zoom)}
    tiles = {key: data for key, data in read_tiles.items() if data is not None}
    if not tiles:
        raise Refused(f'the OpenStreetMap file has none of the {len(read_tiles)} tiles of the box')
    if len(tiles) < len(read_tiles):
        print(f'{len(read_tiles) - len(tiles)} of the {len(read_tiles)} tiles of the box are not in the OpenStreetMap file: '
              'no roads, water or green areas there')
    return {**streets_of(tiles, bbox), 'streets_source': STREETS_SOURCE.format(date=date)}


# ---------- building heights: Google Open Buildings 2.5D Temporal ----------

HEIGHTS_BUCKET = 'open-buildings-temporal-data'
HEIGHTS_LIST = f'https://storage.googleapis.com/storage/v1/b/{HEIGHTS_BUCKET}/o'
HEIGHTS_FILES = f'https://storage.googleapis.com/{HEIGHTS_BUCKET}/'
MAX_OUTLINE = 16_000_000  # points of 1 m around one outline, or read at once; a larger "building" gets no height
SEEN = 0.3  # Google's confidence, per point, that it is a building; Google says it ranks points and is no probability
LOWEST, HIGHEST = 2.0, 100.0  # metres; less is not a building's height, and Google gives no more than 100
SHIFT_STEPS = 20  # of 2 m, each way: how far the outlines are tried on Google's picture
SHIFT_MOST = 9  # steps: how far they may really lie from it; a better place further away means the near one is chance
SHIFT_OUTLINES = 30  # fewer outlines say nothing about it: no heights
SHIFT_CLEAR = 0.1  # the best place must beat every place 6 m or more away by this part of its lead over the usual place
                   # (24 December 2026: parts of a real city 0.09 to 0.36; 20 x 20 equal houses 0.08: refused)


def roof_height(heights, confidence):
    """One building's height from Google's points inside its outline: the median of the points Google too sees as
    building; None (height unknown) when those are less than half of the outline or it comes to under 2 m. The median:
    a few points of a taller neighbour, a tree or the ground at the edge do not move it, as they do a mean or a
    highest value."""
    seen = [h for h, c in zip(heights, confidence) if c >= SEEN]
    if not seen or 2 * len(seen) < len(heights):
        return None
    height = statistics.median(seen)
    return round(height, 1) if LOWEST <= height <= HIGHEST else None


def height_manifests(names, bbox):
    """(the newest year, the names' entries) of the lists of height files for the box's UTM zone(s); the half degree
    around it because a file near a zone's edge may be kept under the next zone."""
    w, s, e, n = bbox
    zones = {f'{326 if s + n >= 0 else 327}{int((lon + 180) % 360 // 6) + 1:02d}' for lon in (w - 0.5, w, e, e + 0.5)}
    found = {}
    for item in names:
        match = re.fullmatch(r'v1/manifests/[0-9a-f]+_EPSG_(\d{5})_(\d{4})_\d\d_\d\d\.json', item['name'])
        if match and match[1] in zones:
            found.setdefault(match[2], []).append(('EPSG:' + match[1], item))
    return max(found.items(), default=(None, []))


def height_tiles(manifest, bounds):
    """The address of each height file in a list that touches `bounds` (metres, the list's zone)."""
    prefix, out = str(manifest['uriPrefix']), []
    if [band['id'] for band in manifest['bands']][1:3] != ['building_height', 'building_presence']:
        raise Refused('the height files are not in the form this tool knows')
    if not prefix.startswith(f'gs://{HEIGHTS_BUCKET}/'):
        raise Refused('the list of height files names another place')
    for source in manifest['tilesets'][0]['sources']:
        at, size = source['affineTransform'], source['dimensions']
        x0, y1 = at['translateX'], at['translateY']
        x1, y0 = x0 + size['width'] * at['scaleX'], y1 + size['height'] * at['scaleY']
        if x0 < bounds[2] and x1 > bounds[0] and y0 < bounds[3] and y1 > bounds[1]:
            name = prefix[len(f'gs://{HEIGHTS_BUCKET}/'):] + source['uris'][0]
            if not re.fullmatch(r'[\w/-]+\.tif', name):
                raise Refused('the list of height files names a file this tool does not know')
            out.append(HEIGHTS_FILES + name)
    return out


def fetch_height_lists(bbox):
    """(the newest year, [(zone, list)]) for the box, each list checked against the size and MD5 its bucket publishes."""
    names, page = [], {}
    for _ in range(20):
        query = {'prefix': 'v1/manifests/', 'fields': 'nextPageToken,items(name,size,md5Hash)',
                 'pageToken': page.get('nextPageToken', '')}
        with FETCHER.open(HEIGHTS_LIST + '?' + urllib.parse.urlencode(query), timeout=60) as answer:
            page = json.loads(whole(answer, MAX_PIECE, 'the list of height files'))
        names += page.get('items', [])
        if not page.get('nextPageToken'):
            break
    year, items = height_manifests(names, bbox)
    lists = []
    for zone, item in items:
        with FETCHER.open(HEIGHTS_FILES + item['name'], timeout=300) as answer:
            data = whole(answer, min(int(item['size']), MAX_INDEX), 'a list of height files')
        if base64.b64encode(hashlib.md5(data, usedforsecurity=False).digest()).decode() != item['md5Hash']:
            raise Refused('a list of height files does not match its published checksum')
        lists.append((zone, json.loads(data)))
    return year, lists


# ---------- credits and metadata (pure) ----------

def attribution(year, buildings=True, terrain=True, streets=False, heights=None):
    """The credits of what is really in the file; `heights` is the year of Google's, or None."""
    parts = [CREDIT_SENTINEL.format(year=year)]
    if streets:
        parts.append(CREDIT_STREETS)
    if buildings:
        parts.append(CREDIT_BUILDINGS)
    if heights:
        parts.append(CREDIT_HEIGHTS.format(year=heights))
    if terrain:
        parts.append(CREDIT_DEM)
    return '; '.join(parts)


STREETS = ('roads', 'water', 'green')


def metadata(scene, buildings, elevation=None, terrain=True, streets=None, heights=None):
    """`streets`: the roads, water and green areas with their `streets_source` (read_streets); `heights`: the year of the
    heights estimated by Google, when one is in the file. What is empty is left out, with its credit."""
    kept = {name: streets[name] for name in STREETS if ((streets or {}).get(name) or {}).get('features')}
    if kept:
        kept['streets_source'] = streets['streets_source']
    if heights := heights if buildings['features'] else None:
        kept['heights_source'] = HEIGHTS_SOURCE.format(year=heights)
    meta = {'name': 'site map', 'format': 'jpg', 'type': 'baselayer',
            'attribution': attribution(scene_date(scene)[:4], bool(buildings['features']), terrain,
                                       'streets_source' in kept, heights),
            'scene_id': scene['id'], 'scene_date': scene_date(scene),
            'cloud_cover': scene['properties']['eo:cloud_cover'],
            'buildings': buildings, 'buildings_source': BUILDINGS_SOURCE, **kept,
            'terrain_source': TERRAIN_SOURCE if terrain else None, 'made_by': MADE_BY}
    if elevation:
        meta['elevation_min_m'], meta['elevation_max_m'] = elevation
    return meta


MAX_DETAILS = 8 << 20  # the server unpacks no more of a file's details (site_map.MAX_DETAILS)


def details_bytes(meta):
    return json.dumps(meta, separators=(',', ':'), ensure_ascii=False).encode()


def fitted_metadata(scene, buildings, elevation=None, terrain=True, streets=None, heights=None):
    """The details, measured before anything is sent: too large for the server, they go without the green areas, then
    the water, the path roads, the building outlines and at last the other roads (each with its credit), said in words;
    still too large: refused."""
    streets = dict(streets or {})
    paths_less = [f for f in (streets.get('roads') or {}).get('features', []) if f['properties']['class'] != 'path']

    def without(name, features=()):
        def drop():
            streets[name] = {'type': 'FeatureCollection', 'features': list(features)}
        return drop

    def without_buildings():
        nonlocal buildings
        buildings = dict(buildings, features=[])

    for said, drop in (
            ('the map goes without green areas', without('green')),
            ('the map goes without water', without('water')),
            ('the map goes without path roads', without('roads', paths_less)),
            (f'{len(buildings["features"])} buildings are too many for one map file: the map goes without buildings '
             '(a smaller --size-km keeps them)', without_buildings),
            ('the map goes without roads', without('roads'))):
        meta = metadata(scene, buildings, elevation, terrain, streets, heights)
        size = len(details_bytes(meta))
        if size < MAX_DETAILS:
            return meta
        drop()
        if len(details_bytes(metadata(scene, buildings, elevation, terrain, streets, heights))) < size:
            print(f'The details are too large for the server: {said}')
    meta = metadata(scene, buildings, elevation, terrain, streets, heights)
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
            'GDAL_HTTP_MAX_RETRY': '4', 'GDAL_HTTP_RETRY_DELAY': '2', 'VSI_CACHE': 'TRUE',
            'GDAL_HTTP_CONNECTTIMEOUT': '20', 'GDAL_HTTP_TIMEOUT': '120'}  # a silent source ends, it never holds up the map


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


def clear_shift(scores):
    """The step (x, y) with the highest score of {(x, y): score}, or None when it is not clearly the one: too far
    away, or some step 6 m or more away is nearly as good (rows of equal houses fit one house further too)."""
    best = max(scores, key=scores.get)
    others = max((v for (x, y), v in scores.items() if math.hypot(x - best[0], y - best[1]) >= 3), default=0)
    usual = statistics.median(scores.values())
    if max(abs(best[0]), abs(best[1])) > SHIFT_MOST or scores[best] - others <= SHIFT_CLEAR * (scores[best] - usual):
        return None
    return best


def _picture_shift(source, shapes):
    """(east, north) in metres from the outlines to Google's picture of the same buildings: the step at which its
    confidence under all outlines together is highest. The two are drawn from different satellites and lie some 5 to
    10 m apart; unmoved, an outline would take the height of the street or the house beside it. None: not known."""
    import numpy as np
    from rasterio import Affine
    from rasterio.features import rasterize
    from rasterio.windows import Window
    if len(shapes) < SHIFT_OUTLINES:
        return None
    points = [p for shape in shapes for p in shape['coordinates'][0]]
    dot, most = source.res[0], int(MAX_OUTLINE ** 0.5)
    every = round(2 / dot)  # the steps are of 2 m: so are the points compared
    margin = 2 * (SHIFT_STEPS + 1)  # metres of the real picture around the outlines, so every step sees the picture
    col = max(int((min(p[0] for p in points) - margin - source.bounds.left) / dot), 0)
    row = max(int((source.bounds.top - max(p[1] for p in points) - margin) / dot), 0)
    width = min(math.ceil((max(p[0] for p in points) + margin - source.bounds.left) / dot) - col, source.width - col, most)
    height = min(math.ceil((source.bounds.top - min(p[1] for p in points) + margin) / dot) - row, source.height - row, most)
    width, height = width // every, height // every
    if min(width, height) <= 2 * SHIFT_STEPS:
        return None
    seen = source.read(3, window=Window(col, row, width * every, height * every), out_shape=(height, width)).clip(0, 1)
    under = rasterize([(shape, 1) for shape in shapes], (height, width), transform=Affine(
        every * dot, 0, source.bounds.left + col * dot, 0, -every * dot, source.bounds.top - row * dot))
    # Only the points that stay on the picture at every step: one that leaves it would count as "no building there".
    rows, cols = (at + SHIFT_STEPS for at in np.nonzero(under[SHIFT_STEPS:-SHIFT_STEPS, SHIFT_STEPS:-SHIFT_STEPS]))
    if not len(rows):
        return None
    steps = range(-SHIFT_STEPS, SHIFT_STEPS + 1)
    best = clear_shift({(x, y): float(seen[rows + y, cols + x].mean()) for x in steps for y in steps})
    return best and (2 * best[0], -2 * best[1])


def estimated_heights(features, bbox):
    """(the year, {position in `features`: metres}) out of Google's height files, only the parts under the outlines
    read, at 1 m (HTTP range requests through GDAL: the bucket's checksum is of a whole file, hundreds of MB)."""
    import rasterio
    from rasterio.features import geometry_mask
    from rasterio.warp import transform_geom
    from rasterio.windows import Window
    year, lists = fetch_height_lists(bbox)
    found = {}
    for zone, manifest in lists:
        shapes = transform_geom('EPSG:4326', zone, [f['geometry'] for f in features])
        boxes = [(min(p[0] for p in r), min(p[1] for p in r), max(p[0] for p in r), max(p[1] for p in r))
                 for r in (shape['coordinates'][0] for shape in shapes)]
        around = (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))
        for url in height_tiles(manifest, around):
            with rasterio.open(url, driver='GTiff') as probe:
                half = probe.overviews(2).index(2)  # these files list their smallest overview first
            with rasterio.open(url, driver='GTiff', overview_level=half) as source:
                (left, bottom, right, top), dot = source.bounds, source.res[0]
                here = [i for i, (x0, y0, x1, y1) in enumerate(boxes) if i not in found
                        and left <= (x0 + x1) / 2 < right and bottom < (y0 + y1) / 2 <= top]
                shift = _picture_shift(source, [shapes[i] for i in here])
                if shift is None:
                    print(f'  no heights for {len(here)} outlines: where they lie in Google\'s picture is not clear')
                    continue
                east, north = shift
                print(f'  heights of {year}: the outlines moved {east} m east and {north} m north to read them')
                jobs = []
                for i in here:
                    x0, y0, x1, y1 = boxes[i]
                    col, row = max(int((x0 + east - left) / dot), 0), max(int((top - y1 - north) / dot), 0)
                    width = min(math.ceil((x1 + east - left) / dot), source.width) - col
                    height = min(math.ceil((top - y0 - north) / dot), source.height) - row
                    if width > 0 and height > 0 and width * height <= MAX_OUTLINE:
                        jobs.append((row // 512, col // 512, i, Window(col, row, width, height)))
                for _, _, i, window in sorted(jobs, key=lambda job: job[:3]):  # neighbours together: each block read once
                    moved = [[(x + east, y + north) for x, y, *_ in ring] for ring in shapes[i]['coordinates']]
                    inside = geometry_mask([{'type': 'Polygon', 'coordinates': moved}], (window.height, window.width),
                                           source.window_transform(window), invert=True)
                    heights, confidence = source.read([2, 3], window=window)
                    metres = roof_height(heights[inside].tolist(), confidence[inside].tolist())
                    if metres is not None:
                        found[i] = metres
    return year, found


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

def part(what, fetch, missing, allowed):
    """What `fetch` gives. When its source does not answer or cannot be read: refused, so the server keeps the fuller map
    it may have; with `allowed` (--allow-missing) None, said in words, and `what` is added to `missing`."""
    try:
        return fetch()
    except Exception as error:  # noqa: BLE001  whatever is wrong with a source: refused in words, or left out
        reason = str(error).split('; the server keeps')[0] or type(error).__name__
        if not allowed:
            raise Refused(f'no {what}: {reason}; the server keeps its current map (--allow-missing makes one without)')
        print(f'the map goes without {what}: {reason}')
        missing.append(what)
        return None


def add_heights(buildings, bbox):
    """Puts Google's heights on the outlines that come without one; the year, or None when none was put."""
    bare = [f for f in buildings['features'] if 'height_m' not in f['properties']]
    if not bare:
        return None
    year, found = estimated_heights(bare, bbox)
    for i, metres in found.items():
        bare[i]['properties']['height_m'] = metres
    return year if found else None


def address(text):
    """(scheme, host, port) of a server's address, to compare two of them."""
    try:
        parts = urllib.parse.urlsplit(text)
        port = parts.port or {'http': 80, 'https': 443}[parts.scheme]
    except (ValueError, KeyError):
        port = None
    if not port or not parts.hostname:
        raise Refused('--server and --google-heights take a full address, such as http://10.0.0.5:8000')
    return parts.scheme, parts.hostname, port


def make(args, today=None):
    if args.google_heights is not None:
        test_site = address(args.google_heights)
        if args.server and address(args.server) != test_site:
            raise Refused('--google-heights is for the test site only, and --server is another address: nothing was asked of '
                          'Google, the server keeps its current map')
    bbox = parse_bbox(args.bbox) if args.bbox else bbox_from_center(*_center(args.center), args.size_km)
    missing, allowed, streets = [], args.allow_missing, None
    if args.basemap is None:
        print('no --basemap: the map is made without roads, water and green areas')
    else:  # before any download: a wrong path fails at once
        streets = part('roads, water and green areas', lambda: read_streets(bbox, args.basemap), missing, allowed)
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
    buildings = None if args.no_buildings else \
        part('building outlines', lambda: fetch_buildings(bbox, args.buildings_index), missing, allowed)
    buildings = buildings or {'type': 'FeatureCollection', 'features': []}
    heights_year = None
    if args.google_heights is not None:
        with _gdal_env():
            heights_year = part('building heights', lambda: add_heights(buildings, bbox), missing, allowed)
    elevation = (round(min(heights), 1), round(max(heights), 1)) if heights else None
    meta = fitted_metadata(scene, buildings, elevation, bool(args.hillshade), streets, heights_year)
    data = write_pmtiles(tiles, meta, bbox, args.min_zoom, args.max_zoom)
    if args.out:
        Path(args.out).write_bytes(data)
    count = {name: len(meta[name]['features']) if name in meta else 0 for name in ('buildings', *STREETS)}
    high = sum('height_m' in f['properties'] for f in meta['buildings']['features'])
    print(f'{len(tiles)} tiles, {count["buildings"]} buildings ({high} with a height), {count["roads"]} roads, '
          f'{count["water"]} water and {count["green"]} green areas, {len(data) / 1e6:.2f} MB')
    if args.no_upload:
        return 0
    answer = upload(args.server, args.site, data, read_token(args.token_file), args.allow_http)
    if args.state_dir and not missing:  # with a part missing, the next run makes this scene's map again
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
    p.add_argument('--basemap', help="our own copy of OpenStreetMap's roads, water and green areas: a local file made with "
                   '`pmtiles extract` (README.md); without it the map has none')
    p.add_argument('--google-heights', metavar='TEST_SITE_ADDRESS', help="add Google's estimated building heights: for the "
                   'TEST SITE ONLY (owner, 24 December 2026); production only on his separate word. Takes the address of the test '
                   'site and stops when --server is another one. Asks Google Cloud for the area')
    p.add_argument('--allow-missing', action='store_true', help='when the source of the buildings, roads or heights fails, '
                   'make the map without them instead of keeping the current one')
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
