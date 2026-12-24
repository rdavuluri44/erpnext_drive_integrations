"""P298: the site map maker (tools/site_map/make_site_map.py), offline. No network: Earth Search, the building
footprints and the server are a tiny fixture (tests/fixtures/site_map) and a patched urlopen; the picture reader is a
Pillow stand-in, so neither rasterio nor numpy is needed.

These checks fail if a tile lands at the wrong place on the PMTiles Hilbert curve, if the header or the directory
breaks the PMTiles v3 layout (read back here by a small reader of our own, written from the specification), if the
newest clear scene is not the one chosen, if a cloudy scene, one without a true-colour picture or one the server
already has is chosen, if "nothing newer" does not keep the current map (no upload), if the box or its tiles are
wrong, if the Copernicus sentence with the scene's year or the building and ground credits are missing, if buildings
outside the box or unmeasured heights get in, if the upload sends the token anywhere but its header, goes over plain
http to another machine, or takes the token from the command line, if a zoom above 16 is accepted, or if a picture that
does not match its published checksum is used.
"""
import contextlib
import gzip
import http.client
import importlib.util
import io
import json
import os
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
FIXTURES = ROOT / 'tests' / 'fixtures' / 'site_map'
SPEC = importlib.util.spec_from_file_location('make_site_map', ROOT / 'tools' / 'site_map' / 'make_site_map.py')
m = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(m)

TOKEN = 't' * 40
BOX = m.bbox_from_center(17.4, 78.4, 2.0)


def stac():
    return json.loads((FIXTURES / 'stac-search.json').read_text(encoding='utf-8'))['features']


def read_varint(data, at):
    value = shift = 0
    while True:
        byte = data[at]
        at += 1
        value |= (byte & 0x7F) << shift
        shift += 7
        if not byte & 0x80:
            return value, at


def read_pmtiles(data):
    """A minimal reader from the v3 specification: header, root directory, metadata, tiles by tile ID."""
    fields = struct.unpack('<7sB11QBBBBBBiiiiBii', data[:127])
    (magic, version, root_at, root_len, meta_at, meta_len, leaf_at, leaf_len, data_at, data_len, addressed, entries,
     contents, clustered, internal, compression, tile_type, min_z, max_z, w, s, e, n, centre_z, cx, cy) = fields
    raw = gzip.decompress(data[root_at:root_at + root_len])
    count, at = read_varint(raw, 0)
    ids, last = [], 0
    for _ in range(count):
        delta, at = read_varint(raw, at)
        last += delta
        ids.append(last)
    runs, lengths, offsets = [], [], []
    for target in (runs, lengths):
        for _ in range(count):
            value, at = read_varint(raw, at)
            target.append(value)
    for i in range(count):
        value, at = read_varint(raw, at)
        offsets.append(offsets[i - 1] + lengths[i - 1] if value == 0 and i else value - 1)
    tiles = {tid: data[data_at + o:data_at + o + ln] for tid, o, ln in zip(ids, offsets, lengths)}
    return {'magic': magic, 'version': version, 'leaf_len': leaf_len, 'data_len': data_len, 'addressed': addressed,
            'entries': entries, 'contents': contents, 'clustered': clustered, 'internal': internal,
            'compression': compression, 'tile_type': tile_type, 'zooms': (min_z, max_z),
            'bounds': (w / 1e7, s / 1e7, e / 1e7, n / 1e7), 'centre': (centre_z, cx / 1e7, cy / 1e7), 'runs': runs,
            'metadata': json.loads(gzip.decompress(data[meta_at:meta_at + meta_len])), 'tiles': tiles,
            'meta_at': meta_at, 'root_at': root_at, 'data_at': data_at}


def colours(z, x, y):
    return Image.new('RGB', (256, 256), ((x * 7) % 256, (y * 3) % 256, z * 10))


class Tiles(unittest.TestCase):
    def test_hilbert_tile_ids_match_the_specification(self):
        known = {(0, 0, 0): 0, (1, 0, 0): 1, (1, 0, 1): 2, (1, 1, 1): 3, (1, 1, 0): 4, (2, 0, 0): 5}
        for key, tile_id in known.items():
            self.assertEqual(m.zxy_to_tileid(*key), tile_id, key)
        ids = [m.zxy_to_tileid(3, x, y) for x in range(8) for y in range(8)]
        self.assertEqual(sorted(ids), list(range(21, 85)), 'zoom 3 fills its range once, after the lower zooms')
        with self.assertRaises(ValueError):
            m.zxy_to_tileid(2, 4, 0)

    def test_a_box_from_the_centre_and_its_tiles(self):
        w, s, e, n = BOX
        self.assertAlmostEqual((n - s) * 111.32, 2.0, places=3)
        self.assertAlmostEqual(m.bbox_from_center(17.4, 78.4, 2.0)[0], 78.4 - (e - 78.4), places=6)
        keys = m.tiles_for(BOX, 10, 16)
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual({z for z, _, _ in keys}, set(range(10, 17)))
        self.assertLessEqual(len(keys), 60, 'a 2 km box stays small')
        for z, x, y in keys:  # every tile touches the box
            minx, miny, maxx, maxy = m.tile_bounds(z, x, y)
            self.assertLess(minx / m.WORLD * 180, e)
            self.assertGreater(maxx / m.WORLD * 180, w)
        with self.assertRaises(m.Refused):
            m.parse_bbox('78,17,79.5,18')  # wider than half a degree
        with self.assertRaises(m.Refused):
            m.bbox_from_center(95, 78.4)

    def test_the_overview_read_matches_the_zoom(self):
        self.assertIsNone(m.overview_level(m.ground_metres_per_pixel(16, 17.4), 10.0, 5), 'full picture at 16')
        self.assertEqual(m.overview_level(m.ground_metres_per_pixel(12, 17.4), 10.0, 5), 0)  # 20 m <= ~36 m
        self.assertEqual(m.overview_level(m.ground_metres_per_pixel(10, 17.4), 10.0, 5), 2)  # 80 m <= ~146 m

    def test_dem_cells_named_as_the_bucket_names_them(self):
        self.assertEqual(m.dem_urls(BOX), [
            'https://copernicus-dem-30m.s3.amazonaws.com/Copernicus_DSM_COG_10_N17_00_E078_00_DEM/'
            'Copernicus_DSM_COG_10_N17_00_E078_00_DEM.tif'])
        self.assertIn('S01_00_W071_00', m.dem_urls((-70.9, -0.9, -70.8, -0.8))[0])
        self.assertEqual(len(m.dem_urls((77.99, 17.4, 78.01, 17.41))), 2, 'a box across a degree line reads both')


class Scene(unittest.TestCase):
    def test_the_newest_clear_scene_with_a_picture(self):
        chosen = m.pick_scene(stac(), 20)
        self.assertEqual(chosen['id'], 'S2A_T43QHV_20261213T051841_L2A',
                         'not the cloudy newest one, not the one without a true-colour picture')

    def test_nothing_newer_keeps_the_current_map(self):
        state = {'scene_id': 'S2A_T43QHV_20261213T051841_L2A', 'scene_date': '2026-12-13'}
        self.assertIsNone(m.pick_scene(stac(), 20, state))
        self.assertIsNone(m.pick_scene(stac(), 1.0), 'nothing clear enough')
        self.assertEqual(m.pick_scene(stac(), 40, state)['id'], 'S2B_T43QHV_20261218T051839_L2A')

    def test_the_search_asks_the_collection_box_dates_and_cloud(self):
        import datetime as dt
        query = m.stac_query(BOX, 120, 20, today=dt.date(2026, 12, 19))
        self.assertEqual(query['collections'], ['sentinel-2-c1-l2a'])
        self.assertEqual(query['datetime'], '2026-08-21T00:00:00Z/2026-12-19T23:59:59Z')
        self.assertEqual(query['query'], {'eo:cloud_cover': {'lt': 20}})
        self.assertEqual(query['bbox'], list(BOX))

    def test_no_newer_scene_ends_without_an_upload(self):
        args = m.parser().parse_args(['--site', 'SITE-1', '--center', '17.4,78.4', '--server', 'https://erp.example.org'])
        with tempfile.TemporaryDirectory() as folder:
            args.state_dir = folder
            m.save_state(folder, 'SITE-1', stac()[1], {'version': 3})
            out = io.StringIO()
            with mock.patch.object(m, 'stac_search', return_value=stac()), \
                    mock.patch.object(m, 'upload', side_effect=AssertionError('no upload')), \
                    contextlib.redirect_stdout(out):
                self.assertEqual(m.make(args), 0)
            self.assertIn('no newer clear scene; the server keeps the current map', out.getvalue())
            self.assertEqual(m.load_state(folder, 'SITE-1')['version'], 3)
            self.assertEqual(len(os.listdir(folder)), 1)
            self.assertNotIn('SITE', os.listdir(folder)[0], 'a site name never becomes a path')


class Checksum(unittest.TestCase):
    """The owner's review of a815beaf: the picture is checked against the SHA-256 Earth Search publishes."""
    BODY = b'picture bytes' * 1000

    def asset(self, body=BODY, size=None):
        import hashlib
        return {'href': 'https://example.org/a/TCI.tif', 'file:checksum': '1220' + hashlib.sha256(body).hexdigest(),
                'file:size': len(body) if size is None else size}

    def fetch(self, asset, body=BODY):
        """The bytes kept after the download, or the refusal; nothing is left behind after a refusal."""
        opener = lambda url, timeout=None: contextlib.closing(io.BytesIO(body))  # noqa: E731
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'visual.tif'
            try:
                return m.checked_download(asset, path, opener).read_bytes()
            except m.Refused:
                self.assertEqual(os.listdir(folder), [], 'a refused picture is not kept')
                raise

    def test_a_matching_picture_is_kept(self):
        self.assertEqual(self.fetch(self.asset()), self.BODY)

    def test_a_changed_picture_a_wrong_size_or_no_checksum_is_refused_and_not_kept(self):
        for asset, body in ((self.asset(), self.BODY + b'x'), (self.asset(size=1), self.BODY),
                            ({'href': 'https://example.org/a/TCI.tif'}, self.BODY),
                            (dict(self.asset(), **{'file:checksum': '1114' + '0' * 64}), self.BODY)):
            with self.subTest(asset=asset), self.assertRaises(m.Refused):
                self.fetch(asset, body)
        self.assertIsNone(m.published_sha256({'file:checksum': '1220' + 'z' * 64}))

    def test_the_download_stops_once_past_the_published_size_or_the_ceiling(self):
        class Endless(io.RawIOBase):
            reads = 0

            def readable(self):
                return True

            def read(self, n=-1):
                Endless.reads += 1
                return b'x' * (1 << 20)

        for asset, ceiling in ((self.asset(), None), (dict(self.asset(), **{'file:size': None}), 3 << 20)):
            Endless.reads = 0
            with self.subTest(size=asset['file:size']), self.assertRaises(m.Refused), \
                    mock.patch.object(m, 'MAX_PICTURE_BYTES', ceiling or m.MAX_PICTURE_BYTES), \
                    tempfile.TemporaryDirectory() as folder:
                try:
                    m.checked_download(asset, Path(folder) / 'visual.tif', lambda url, timeout=None: Endless())
                finally:
                    self.assertEqual(os.listdir(folder), [])
            self.assertLessEqual(Endless.reads, 4, 'stopped at the first chunk past the limit')

    def test_a_published_size_over_the_ceiling_is_refused_before_anything_is_read(self):
        opener = mock.Mock(side_effect=AssertionError('nothing is asked for'))
        with tempfile.TemporaryDirectory() as folder, self.assertRaises(m.Refused):
            m.checked_download(self.asset(size=m.MAX_PICTURE_BYTES + 1), Path(folder) / 'visual.tif', opener)
        opener.assert_not_called()

    def test_make_uses_the_checked_download_and_a_wrong_picture_is_never_uploaded(self):
        scene = dict(stac()[0])
        scene['assets'] = {'visual': dict(self.asset(), href='https://example.org/a/TCI.tif')}
        args = m.parser().parse_args(['--site', 'SITE-1', '--center', '17.4,78.4', '--server', 'https://erp.example.org'])
        with mock.patch.object(m, 'stac_search', return_value=[scene]), \
                mock.patch.object(m, 'pick_scene', return_value=scene), \
                mock.patch.object(m, '_gdal_env', contextlib.nullcontext), \
                mock.patch.object(m.FETCHER, 'open',
                                  lambda url, timeout=None: contextlib.closing(io.BytesIO(self.BODY + b'changed'))), \
                mock.patch.object(m, 'render', side_effect=AssertionError('no tiles from a refused picture')), \
                mock.patch.object(m, 'upload', side_effect=AssertionError('no upload')) as upload:
            with self.assertRaises(m.Refused):
                m.make(args)
        upload.assert_not_called()


    def test_a_redirect_is_followed_to_https_only(self):
        # The Opus recheck of b619f55e5 (S2): the address asked for is https, so where it sends us must be too.
        handler, asked = m._HttpsRedirect(), m.urllib.request.Request('https://example.org/a')
        for url in ('http://example.org/b', 'ftp://example.org/b'):
            with self.subTest(url=url), self.assertRaises(m.Refused):
                handler.redirect_request(asked, None, 302, 'Found', {}, url)
        self.assertEqual(handler.redirect_request(asked, None, 302, 'Found', {}, 'https://example.net/b').full_url,
                         'https://example.net/b')
        self.assertTrue(any(isinstance(h, m._HttpsRedirect) for h in m.FETCHER.handlers))
        source = Path(m.__file__).read_text(encoding='utf-8')
        self.assertNotIn('urlopen(', source, 'nothing is opened around it')

    def test_only_https_addresses_are_opened(self):
        never = mock.Mock(side_effect=AssertionError('nothing is opened'))
        for url in ('http://example.org/a/TCI.tif', 'file:///etc/passwd', 'ftp://example.org/x', '/etc/passwd'):
            with self.subTest(url=url), tempfile.TemporaryDirectory() as folder, \
                    mock.patch.object(m.FETCHER, 'open', never):
                with self.assertRaises(m.Refused):
                    m.checked_download(dict(self.asset(), href=url), Path(folder) / 'visual.tif')
                with self.assertRaises(m.Refused):
                    m.fetch_buildings(BOX, url)
            index = lambda asked, timeout=None: contextlib.closing(  # noqa: E731  the index itself is fine, its row is not
                io.BytesIO(f'Location,QuadKey,Url,Size\nIndia,123301331,{url},1KB\n'.encode()))
            with self.subTest(index_names=url), mock.patch.object(m.FETCHER, 'open', side_effect=index) as opened:
                with self.assertRaises(m.Refused):
                    m.fetch_buildings(BOX, 'https://example.org/index.csv')
                self.assertEqual(opened.call_count, 1)


class Buildings(unittest.TestCase):
    def test_details_too_large_for_the_server_go_without_buildings_or_not_at_all(self):
        server = (ROOT / 'erpnext_drive_integrations/custom_hr/site_map.py').read_text(encoding='utf-8')
        self.assertIn('\nMAX_DETAILS = 8 << 20 ', server)
        self.assertEqual(m.MAX_DETAILS, 8 << 20, 'the same limit as the server')
        scene = stac()[1]
        buildings = m.clip_buildings((FIXTURES / 'buildings.geojsonl').read_text(encoding='utf-8').splitlines(), BOX)
        whole, bare = (len(m.details_bytes(m.metadata(scene, b))) for b in (buildings, dict(buildings, features=[])))

        def made(limit):
            """make() to a file, with the limit; the file's details and what was printed."""
            out = io.StringIO()
            with tempfile.TemporaryDirectory() as folder, mock.patch.object(m, 'MAX_DETAILS', limit), \
                    mock.patch.object(m, 'stac_search', return_value=[scene]), \
                    mock.patch.object(m, 'pick_scene', return_value=scene), \
                    mock.patch.object(m, '_gdal_env', contextlib.nullcontext), \
                    mock.patch.object(m, 'checked_download', return_value='visual.tif'), \
                    mock.patch.object(m, 'render', return_value={(16, 46810, 29972): b'jpeg'}), \
                    mock.patch.object(m, 'fetch_buildings', return_value=buildings), contextlib.redirect_stdout(out):
                path = Path(folder) / 'map.pmtiles'
                args = m.parser().parse_args(['--site', 'S', '--center', '17.4,78.4', '--no-upload', '--out', str(path)])
                try:
                    m.make(args)
                except m.Refused:
                    self.assertFalse(path.exists(), 'no file is made')
                    raise
                return read_pmtiles(path.read_bytes())['metadata'], out.getvalue()

        meta, said = made(whole + 200)  # 200: make() may add nothing more than this test measured
        self.assertEqual((len(meta['buildings']['features']), 'without buildings' in said), (3, False))
        self.assertIn('Microsoft', meta['attribution'])
        meta, said = made(bare + 1)
        self.assertEqual((meta['buildings']['features'], 'without buildings' in said, ' 0 buildings' in said), ([], True, True))
        self.assertNotIn('Microsoft', meta['attribution'])
        with self.assertRaises(m.Refused):
            made(bare)

    def test_only_buildings_in_the_box_with_measured_heights(self):
        lines = (FIXTURES / 'buildings.geojsonl').read_text(encoding='utf-8').splitlines()
        kept = m.clip_buildings(lines, BOX)['features']
        self.assertEqual(len(kept), 3, 'the one far outside the box is left out')
        self.assertEqual(kept[0]['properties'], {'height_m': 7.2})
        self.assertEqual(kept[0]['geometry']['coordinates'][0][0], [78.400123, 17.400123])
        self.assertEqual((kept[1]['properties'], kept[2]['properties']), ({}, {}), 'null and -1 are not heights')

    def test_the_index_rows_of_the_box_s_quadkeys(self):
        self.assertEqual(m.quadkeys_for(BOX), ['123301331'])
        with open(FIXTURES / 'dataset-links.csv', encoding='utf-8') as index:
            self.assertEqual(m.building_parts(index, m.quadkeys_for(BOX)),
                             [('https://example.org/qk=123301331/part-1.csv.gz', 1127)])  # 1KB, and the index's rounding

    def test_the_size_the_index_lists(self):
        # Two real parts (22 December 2026): 74.7KB is 76,481 bytes, 2.1MB is 2,247,168: rounded, so a little over.
        for listed, real in (('305B', 305), ('74.7KB', 76_481), ('2.1MB', 2_247_168)):
            with self.subTest(listed=listed):
                self.assertTrue(real <= m.listed_bytes(listed) <= real * 1.05)
        for listed in (None, '', 'big', '1', '-1KB', '1e9MB', '99999999MB', '5GB', '512MB', '999999MB'):
            with self.subTest(listed=listed), self.assertRaises(m.Refused):
                m.listed_bytes(listed)

    def index(self, size='1KB'):
        return f'Location,QuadKey,Url,Size\nX,123301331,https://example.org/p.gz,{size}\n'.encode()

    def fetched(self, index, part):
        """fetch_buildings with these answers (bytes: sent whole)."""
        answers = [io.BytesIO(a) if isinstance(a, bytes) else a for a in (index, part)]
        with mock.patch.object(m.FETCHER, 'open', side_effect=answers):
            return m.fetch_buildings(BOX, 'https://example.org/index.csv')['features']

    def test_an_answer_cut_off_is_refused_never_no_buildings(self):
        # The Opus review of f7a7e5fa6: a read with a limit does not raise when the connection closes early, so a part of
        # 0 bytes, or cut between two gzip members, was "no buildings" and the good map was replaced.
        def answer(body, sent):
            """A real HTTPResponse that announces all of `body` and closes after `sent` bytes of it."""
            head = f'HTTP/1.1 200 OK\r\nContent-Length: {len(body)}\r\n\r\n'.encode()
            response = http.client.HTTPResponse(mock.Mock(makefile=lambda mode: io.BytesIO(head + body[:sent])))
            response.begin()
            return response

        lines = (FIXTURES / 'buildings.geojsonl').read_bytes().splitlines(keepends=True)
        first = gzip.compress(lines[0])
        part, index = first + gzip.compress(b''.join(lines[1:])), self.index()
        self.assertEqual(len(self.fetched(answer(index, len(index)), answer(part, len(part)))), 3, 'whole')
        for sent in (0, len(first), len(part) - 1):
            with self.subTest(sent=sent), self.assertRaisesRegex(m.Refused, 'a building part arrived cut off'):
                self.fetched(index, answer(part, sent))
        for sent in (0, index.index(b'X,')):
            with self.subTest(index=sent), self.assertRaisesRegex(m.Refused, 'the building index arrived cut off'):
                self.fetched(answer(index, sent), part)

    def test_a_part_or_index_that_cannot_be_read_is_said_in_words(self):
        good = gzip.compress(b'{}\n')
        for why, part in (('EOFError', good[:-4]), ('BadGzipFile', b'<html>sign in</html>'), ('error', good[:10] + b'\xff' * 20),
                          ('UnicodeDecodeError', gzip.compress(b'\xff\xfe\n'))):
            with self.subTest(why=why), self.assertRaisesRegex(m.Refused, rf'cannot be unpacked \({why}\)'):
                self.fetched(self.index(), part)
        with self.assertRaisesRegex(m.Refused, r'a building part cannot be read \(JSONDecodeError\)'):
            self.fetched(self.index(), gzip.compress(b'{"type": "Fea\n'))
        with self.assertRaisesRegex(m.Refused, 'the building index cannot be read'):
            self.fetched(b'<html>sign in</html>', good)
        with mock.patch.object(m, 'MAX_INDEX', 10), self.assertRaisesRegex(m.Refused, 'the building index is larger'):
            self.fetched(self.index(), good)

    def test_a_part_is_read_and_unpacked_up_to_its_listed_size_only(self):
        # The owner's agent on e4c6437ad: a part's download and what it unpacks to had no limit.
        lines = (FIXTURES / 'buildings.geojsonl').read_bytes()

        def fetched(part, size='1KB'):
            return self.fetched(self.index(size), part)

        class Endless(io.BytesIO):
            def read(self, size=-1):
                assert 0 < size <= 1128, f'{size} bytes asked for at once'
                return b'x' * size

        self.assertEqual(len(fetched(io.BytesIO(gzip.compress(lines)))), 3)
        with self.assertRaisesRegex(m.Refused, 'a building part is larger than it may be'):
            fetched(Endless())
        for what, bomb in (('one line', b' ' * 30_000_000), ('many lines', b'\n' * 30_000_000)):
            with self.subTest(what=what), self.assertRaisesRegex(m.Refused, 'unpacks to far more'):
                fetched(io.BytesIO(gzip.compress(bomb)), '60KB')


class File(unittest.TestCase):
    def setUp(self):
        self.scene = stac()[1]
        self.buildings = m.clip_buildings((FIXTURES / 'buildings.geojsonl').read_text().splitlines(), BOX)
        self.keys = m.tiles_for(BOX, 10, 16)
        self.tiles = m.render(self.keys, colours, lambda z, x, y: Image.new('L', (256, 256), 0), 0.25)
        self.data = m.write_pmtiles(self.tiles, m.metadata(self.scene, self.buildings, (480.0, 512.5)), BOX, 10, 16)
        self.read = read_pmtiles(self.data)

    def test_the_header_and_layout(self):
        r = self.read
        self.assertEqual((r['magic'], r['version'], r['root_at']), (b'PMTiles', 3, 127))
        self.assertEqual((r['clustered'], r['internal'], r['compression'], r['tile_type']), (1, 2, 1, 3))
        self.assertEqual(r['zooms'], (10, 16))
        self.assertEqual(r['centre'][0], 14)
        for got, want in zip(r['bounds'], BOX):
            self.assertAlmostEqual(got, want, places=6)
        self.assertEqual((r['addressed'], r['entries'], r['leaf_len']), (len(self.keys), len(self.keys), 0))
        self.assertEqual(set(r['runs']), {1})
        self.assertEqual(r['data_at'] + r['data_len'], len(self.data))

    def test_every_tile_reads_back_at_its_id(self):
        want = {m.zxy_to_tileid(*key): data for key, data in self.tiles.items()}
        self.assertEqual(self.read['tiles'], want)
        self.assertTrue(all(d[:3] == b'\xff\xd8\xff' for d in want.values()), 'JPEG tiles')

    def test_the_same_tile_is_kept_once(self):
        same = m.render(self.keys, lambda z, x, y: Image.new('RGB', (256, 256), 'grey'))
        read = read_pmtiles(m.write_pmtiles(same, m.metadata(self.scene, self.buildings), BOX, 10, 16))
        self.assertEqual(read['contents'], 1)
        self.assertEqual(len(set(read['tiles'].values())), 1)
        self.assertEqual(len(read['tiles']), len(self.keys))

    def test_the_credits_and_what_the_server_reads(self):
        meta = self.read['metadata']
        self.assertIn('Contains modified Copernicus Sentinel data 2026', meta['attribution'])
        self.assertIn('Microsoft Global ML Building Footprints', meta['attribution'])
        self.assertIn('produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014', meta['attribution'])
        self.assertIn('do not incur any liability', meta['attribution'])
        self.assertEqual((meta['scene_id'], meta['scene_date'], meta['cloud_cover']),
                         ('S2A_T43QHV_20261213T051841_L2A', '2026-12-13', 6.1))
        self.assertEqual(len(meta['buildings']['features']), 3)
        self.assertEqual(meta['made_by'], 'tools/site_map/make_site_map.py')
        self.assertEqual((meta['elevation_min_m'], meta['elevation_max_m']), (480.0, 512.5))
        bare = m.attribution('2025', buildings=False, terrain=False)
        self.assertEqual(bare, 'Contains modified Copernicus Sentinel data 2025')

    def test_the_relief_darkens_by_at_most_its_strength(self):
        key = self.keys[0]
        plain = m.render([key], lambda *_: Image.new('RGB', (256, 256), (200, 200, 200)))[key]
        dark = m.render([key], lambda *_: Image.new('RGB', (256, 256), (200, 200, 200)),
                        lambda *_: Image.new('L', (256, 256), 0), 0.25)[key]
        level = Image.open(io.BytesIO(dark)).getpixel((5, 5))[0]
        self.assertAlmostEqual(level, 150, delta=3)  # 200 * 0.75
        self.assertAlmostEqual(Image.open(io.BytesIO(plain)).getpixel((5, 5))[0], 200, delta=3)
        self.assertEqual(m.render([key], lambda *_: None), {}, 'no picture there, no tile')
        with self.assertRaises(m.Refused):
            m.render([key], colours, None, 1.5)


class Upload(unittest.TestCase):
    def test_the_token_goes_only_in_its_header(self):
        request = m.upload_request('https://erp.example.org/', 'SITE 1', b'PMTiles', TOKEN)
        self.assertEqual(request.full_url, 'https://erp.example.org/api/method/'
                         'erpnext_drive_integrations.custom_hr.site_map.upload?site=SITE+1')
        self.assertNotIn(TOKEN, request.full_url)
        self.assertEqual(request.get_header('X-site-map-token'), TOKEN)
        self.assertEqual(request.get_header('Content-type'), 'application/octet-stream')
        self.assertEqual((request.get_method(), request.data), ('POST', b'PMTiles'))

    def test_plain_http_only_to_this_machine_or_when_allowed(self):
        with self.assertRaises(m.Refused):
            m.upload_request('http://erp.example.org', 'S', b'', TOKEN)
        m.upload_request('http://127.0.0.1:8000', 'S', b'', TOKEN)
        m.upload_request('http://10.0.0.5:8000', 'S', b'', TOKEN, allow_http=True)
        with self.assertRaises(m.Refused):
            m.upload_request('ftp://erp.example.org', 'S', b'', TOKEN, allow_http=True)

    def test_the_answer_and_a_refusal(self):
        class Answer(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False
        sent = []

        def urlopen(request, timeout=None):
            sent.append(request)
            return Answer(json.dumps({'message': {'ok': True, 'site': 'S', 'version': 4, 'sha256': 'ab',
                                                  'size_bytes': 7}}).encode())
        with mock.patch.object(m.OPENER, 'open', urlopen):
            self.assertEqual(m.upload('https://erp.example.org', 'S', b'PMTiles', TOKEN)['version'], 4)
        self.assertEqual(len(sent), 1)
        error = m.urllib.error.HTTPError('u', 403, 'Forbidden', {}, io.BytesIO(
            json.dumps({'ok': False, 'code': 'not_allowed', 'message': 'no'}).encode()))
        with mock.patch.object(m.OPENER, 'open', side_effect=error):
            with self.assertRaises(m.Refused) as caught:
                m.upload('https://erp.example.org', 'S', b'PMTiles', TOKEN)
        self.assertIn('not_allowed', str(caught.exception))
        # A page instead of the ERP's answer: the sign-in gateway (401, 403) says "use the private address"; 413 is
        # a body limit in front of the ERP; anything else is said as it is.
        for status, words in ((401, 'private network'), (403, 'private network'),
                              (413, "The map is too large for the server's limit."),
                              (502, 'The ERP did not answer (code 502).')):
            page = m.urllib.error.HTTPError('u', status, 'No', {}, io.BytesIO(b'<html>a page</html>'))
            with mock.patch.object(m.OPENER, 'open', side_effect=page):
                with self.assertRaises(m.Refused) as caught:
                    m.upload('https://erp.example.org', 'S', b'PMTiles', TOKEN)
            self.assertIn(words, str(caught.exception))
            if status in (413, 502):
                self.assertNotIn('private network', str(caught.exception))

    def test_a_redirect_is_never_followed_so_the_token_stays_here(self):
        # The audit of 21 December 2026: on the public address the sign-in gateway answers the upload with a redirect
        # to its sign-in page; urllib would follow it with the token header. Real local servers, no mocks.
        import http.server
        import threading
        seen = []

        class Gate(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers.get('Content-Length') or 0))
                self.send_response(302)
                self.send_header('Location', f'http://127.0.0.1:{login.server_port}/sign-in')
                self.end_headers()

            def log_message(self, *_):
                pass

        class Login(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.rfile.read(int(self.headers.get('Content-Length') or 0))
                seen.append(self.headers.get('X-Site-Map-Token'))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'<html>sign in</html>')
            do_POST = do_GET

            def log_message(self, *_):
                pass
        gate, login = http.server.HTTPServer(('127.0.0.1', 0), Gate), http.server.HTTPServer(('127.0.0.1', 0), Login)
        for server in (gate, login):
            threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with self.assertRaises(m.Refused) as caught:
                m.upload(f'http://127.0.0.1:{gate.server_port}', 'S', b'PMTiles', TOKEN)
            self.assertIn('302', str(caught.exception))
            self.assertIn('private network', str(caught.exception))
            self.assertEqual(seen, [], 'the sign-in page never got the token')
            # A 200 page in place of the ERP's JSON answer is said plainly (no guess at the gateway), not a crash.
            with self.assertRaises(m.Refused) as caught:
                m.upload(f'http://127.0.0.1:{login.server_port}', 'S', b'PMTiles', TOKEN)
            self.assertEqual(str(caught.exception), 'The ERP did not answer as expected.')
        finally:
            for server in (gate, login):
                server.shutdown()
                server.server_close()

    def test_the_token_comes_from_the_environment_or_a_private_file(self):
        with mock.patch.dict(os.environ, {'SITE_MAP_TOKEN': TOKEN}):
            self.assertEqual(m.read_token(), TOKEN)
        with mock.patch.dict(os.environ, {'SITE_MAP_TOKEN': 'short'}):
            with self.assertRaises(m.Refused):
                m.read_token()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'token'
            path.write_text(TOKEN + '\n')
            if os.name == 'posix':
                os.chmod(path, 0o644)
                with self.assertRaises(m.Refused):
                    m.read_token(str(path))
                os.chmod(path, 0o600)
            self.assertEqual(m.read_token(str(path)), TOKEN)
        options = {a.dest for a in m.parser()._actions}
        self.assertNotIn('token', options, 'no token on the command line')


class Command(unittest.TestCase):
    def test_a_zoom_above_16_is_refused(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = m.main(['--site', 'S', '--center', '17.4,78.4', '--max-zoom', '17', '--no-upload'])
        self.assertEqual(code, 2)
        self.assertIn('--max-zoom at most 16', err.getvalue())
        with self.assertRaises(m.Refused):
            m.tiles_for(BOX, 10, 17)

    def test_an_upload_needs_a_server(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(m.main(['--site', 'S', '--center', '17.4,78.4']), 2)
        self.assertIn('--server', err.getvalue())


if __name__ == '__main__':
    unittest.main()
