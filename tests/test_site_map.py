"""P298: each site's map file (`custom_hr.site_map`), run for real on a small faked Frappe.

These checks fail if a map can be uploaded without the upload token or with a wrong one, if the token check works
without a kept token hash, if a file that is not PMTiles, one without the Copernicus Sentinel credit, one that does not
cover the site or one above the size limit is kept, if the file is not private or is attached to anything, if the
version does not go up or the old file stays, if a small file can unpack into gigabytes of details or its tiles are not JPEG, if the upload answers at any path but its own (Frappe's `cmd` form), or
if anyone but the admin and the site's people can read the map's details or its bytes. The map file is made by the real map-maker's writer (tools/site_map/make_site_map.py), so the
tool's output and the server's reading of it cannot drift apart.
"""
import gzip
import hashlib
import importlib
import importlib.util
import json
import pathlib
import re
import struct
import sys
import types
import unittest
from datetime import datetime

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

TOKEN = 'u' * 40
ADMIN, PM, OTHER = 'admin@example.com', 'pm@example.com', 'other@example.com'
NOW = datetime(2026, 12, 19, 9, 0)
UPLOAD = 'erpnext_drive_integrations.custom_hr.site_map.upload'
OWN = '/api/method/' + UPLOAD
BOX = (78.39, 17.43, 78.41, 17.45)  # around the site's point 17.44, 78.40


def _tool():
    spec = importlib.util.spec_from_file_location('make_site_map', ROOT / 'tools/site_map/make_site_map.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


TOOL = _tool()


def a_map(bbox=BOX, credit=True):
    meta = {'attribution': 'Contains modified Copernicus Sentinel data 2026' if credit else 'Somebody',
            'scene_id': 'S2A_TEST', 'scene_date': '2026-12-01', 'cloud_cover': 3.5}
    return TOOL.write_pmtiles({(16, 46810, 29972): b'\xff\xd8jpeg\xff\xd9'}, meta, bbox, 16, 16)


class Bag(dict):
    __getattr__ = dict.get

    def __setattr__(self, key, value):
        self[key] = value


class World:
    sites, files, members, roles, deleted = {}, {}, [], {}, []
    header, body, length, extra, reads, path = None, b'', None, {}, 0, OWN


class File(Bag):
    def __init__(self, values):
        super().__init__(values)
        self.flags = Bag()

    def insert(self, **_):
        self.owner = World.frappe.session.user  # as Frappe: the inserting session's user
        self.name = f'FILE-{len(World.files) + 1}'
        World.files[self.name] = self
        return self

    def get_content(self):
        return self.content


def fake_frappe():
    f = types.ModuleType('frappe')
    f.whitelist = lambda **_: (lambda fn: fn)
    f.PermissionError = type('PermissionError', (Exception,), {})
    f.session = Bag(user='Guest')
    World.frappe = f
    f.set_user = lambda user: setattr(f.session, 'user', user)
    f.local = types.SimpleNamespace(response=Bag())
    f.conf = {'custom_hr_site_map': {'upload_token_sha256': hashlib.sha256(TOKEN.encode()).hexdigest()}}
    f.get_roles = lambda user=None: World.roles.get(user, [])
    f.get_request_header = lambda key, default=None: (World.header if key == 'X-Site-Map-Token'
                                                      else World.extra.get(key, default))

    class Request:
        @property
        def content_length(self):
            return World.length

        @property
        def path(self):
            return World.path

        def get_data(self):
            World.reads += 1
            return World.body
    f.request = Request()

    def throw(message, exc=Exception):
        raise exc(message)
    f.throw = throw

    def exists(doctype, filters=None):
        if doctype == 'Field Site':
            return filters in World.sites
        if doctype == 'File':
            return filters in World.files
        if doctype == 'Field Site Member':
            return any(all(m.get(k) == v for k, v in filters.items()) for m in World.members)
        return False

    def get_value(doctype, name, fields=None, as_dict=False, for_update=False):
        site = World.sites.get(name)
        if site is None:
            return None
        if isinstance(fields, list):
            return Bag({k: site.get(k) for k in fields})
        return name if fields == 'name' else site.get(fields)

    def set_value(doctype, name, values, update_modified=True):
        World.sites[name].update(values)

    f.db = types.SimpleNamespace(exists=exists, get_value=get_value, set_value=set_value)
    f.get_doc = lambda values, name=None: File(values) if isinstance(values, dict) else World.files[name]

    def delete_doc(doctype, name, ignore_permissions=False):
        World.deleted.append(name)
        World.files.pop(name)
    f.delete_doc = delete_doc
    utils = types.ModuleType('frappe.utils')
    utils.now_datetime = lambda: NOW
    f.utils = utils
    return f, utils


def gateway_match(rule, host, path, method, headers, query):
    """A small evaluator of the gateway's router rules (Traefik v3 syntax) for one request."""
    tokens = []
    for part in re.finditer(r'(\s+)|(&&|\|\||!|\(|\)|[A-Za-z]+\((?:\s*(?:`[^`]*`|"[^"]*")\s*,?)*\s*\))|(.)', rule):
        assert part.group(3) is None, f'cannot read this rule at {part.start()}: {rule}'
        if part.group(2):
            tokens.append(part.group(2))
    position = [0]

    def matcher(token):
        name = token[:token.index('(')]
        args = [a or b for a, b in re.findall(r'`([^`]*)`|"([^"]*)"', token)]
        if name == 'Host':
            return host.lower() in [a.lower() for a in args]
        if name == 'Path':
            return path == args[0]
        if name == 'PathPrefix':
            return path.startswith(args[0])
        if name == 'PathRegexp':
            return re.search(args[0].replace('(?i)', ''), path, re.I if '(?i)' in args[0] else 0) is not None
        if name == 'Method':
            return method == args[0]
        if name in ('Header', 'HeaderRegexp'):
            value = headers.get(args[0].lower())
            if value is None:
                return False
            if name == 'Header':
                return value == args[1]
            return re.search(args[1].replace('(?i)', ''), value, re.I if '(?i)' in args[1] else 0) is not None
        if name in ('Query', 'QueryRegexp'):
            value = query.get(args[0])
            if value is None:
                return False
            return value == args[1] if name == 'Query' else re.search(args[1], value) is not None
        raise AssertionError(f'unknown matcher {name}: look at this rule')

    def peek():
        return tokens[position[0]] if position[0] < len(tokens) else None

    def take():
        position[0] += 1
        return tokens[position[0] - 1]

    def unary():
        token = take()
        if token == '!':
            return not unary()
        if token == '(':
            value = either()
            assert take() == ')'
            return value
        return matcher(token)

    def both():
        value = unary()
        while peek() == '&&':
            take()
            value = unary() and value
        return value

    def either():
        value = both()
        while peek() == '||':
            take()
            value = both() or value
        return value
    result = either()
    assert peek() is None, rule
    return result


def gateway_routers():
    """Every router of every gateway file: (file, name, rule, past the sign-in gate)."""
    import yaml
    routers, middlewares = [], {}
    for path in sorted((ROOT / 'deployment').rglob('*.y*ml')):
        for doc in yaml.safe_load_all(path.read_text(encoding='utf-8')):
            http = doc.get('http') if isinstance(doc, dict) else None
            middlewares.update(((http or {}).get('middlewares')) or {})
            for name, router in (((http or {}).get('routers')) or {}).items():
                if isinstance(router, dict) and 'rule' in router:
                    routers.append((path.name, name, router['rule'],
                                    [m.split('@')[0] for m in router.get('middlewares') or []]))

    def gate(names):
        for m in names:
            spec = middlewares.get(m) or {}
            if 'redirectScheme' in spec:
                return True
            if 'X-authentik-username' in ((spec.get('forwardAuth') or {}).get('authResponseHeaders') or []):
                return True
        return False
    return [(file, name, rule, gate(names)) for file, name, rule, names in routers]


class Response:
    """werkzeug's Response, as far as the download uses it."""
    def __init__(self, body, status=200, mimetype=None):
        self.body, self.status, self.mimetype, self.headers = body, status, mimetype, {}


class SiteMap(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.saved = {k: sys.modules.get(k) for k in ('frappe', 'frappe.utils', 'werkzeug', 'werkzeug.wrappers')}
        cls.frappe, utils = fake_frappe()
        werkzeug, wrappers = types.ModuleType('werkzeug'), types.ModuleType('werkzeug.wrappers')
        wrappers.Response = Response
        werkzeug.wrappers = wrappers
        sys.modules.update({'frappe': cls.frappe, 'frappe.utils': utils, 'werkzeug': werkzeug,
                            'werkzeug.wrappers': wrappers})
        sys.modules.pop('erpnext_drive_integrations.custom_hr.site_map', None)
        cls.m = importlib.import_module('erpnext_drive_integrations.custom_hr.site_map')

    @classmethod
    def tearDownClass(cls):
        for key, module in cls.saved.items():
            if module is None:
                sys.modules.pop(key, None)
            else:
                sys.modules[key] = module

    def setUp(self):
        World.sites.clear()
        World.sites.update({'S1': Bag(name='S1', latitude=17.44, longitude=78.40), 'S2': Bag(name='S2')})
        World.files.clear()
        World.deleted.clear()
        World.members[:] = [dict(parent='S1', user=PM, enabled=1)]
        World.roles.clear()
        World.roles[ADMIN] = ['System Manager']
        World.header, World.body, World.length, World.extra, World.reads = TOKEN, a_map(), None, {}, 0
        World.path = OWN
        self.as_user('Guest')

    def as_user(self, user):
        self.frappe.session.user = user
        self.frappe.local.response = Bag()

    def refused(self, answer, code, status=409):
        self.assertEqual((answer.get('ok'), answer.get('code')), (False, code), answer)
        self.assertEqual(self.frappe.local.response.get('http_status_code'), status)

    def upload(self, site='S1'):
        self.frappe.local.response = Bag()
        return self.m.upload(site)

    def test_the_tool_s_file_is_kept_private_on_its_site_and_replaces_the_last(self):
        first = self.upload()
        self.assertEqual((first['ok'], first['version'], first['size_bytes']), (True, 1, len(World.body)), first)
        self.assertEqual(first['sha256'], hashlib.sha256(World.body).hexdigest())
        kept = World.files['FILE-1']
        self.assertEqual((kept.is_private, kept.attached_to_doctype, kept.attached_to_name, kept.owner),
                         (1, None, None, 'Administrator'), 'private, attached to nothing, owned by Administrator')
        self.assertEqual(self.frappe.session.user, 'Guest', 'the upload goes back to its own session')
        info = json.loads(World.sites['S1'].site_map_info)
        self.assertEqual((info['scene_date'], info['min_zoom'], info['max_zoom']), ('2026-12-01', 16, 16))
        self.assertAlmostEqual(info['bounds'][0], 78.39, places=6)
        self.assertIn('Copernicus Sentinel data 2026', info['credit'])
        second = self.upload()
        self.assertEqual(second['version'], 2)
        self.assertEqual((World.deleted, list(World.files)), (['FILE-1'], ['FILE-2']), 'the old file goes')
        self.assertEqual(World.sites['S1'].site_map_file, 'FILE-2')

    def test_only_the_upload_token_uploads(self):
        for header in (None, '', 'w' * 40, TOKEN + 'x'):
            World.header = header
            with self.subTest(header=header):
                self.refused(self.upload(), 'not_allowed', 403)
        World.header = TOKEN
        self.as_user(ADMIN)
        self.frappe.conf['custom_hr_site_map'] = {}
        try:
            self.refused(self.upload(), 'not_allowed', 403)  # no token hash kept: no upload, not even for the admin
        finally:
            self.frappe.conf['custom_hr_site_map'] = {
                'upload_token_sha256': hashlib.sha256(TOKEN.encode()).hexdigest()}
        self.assertEqual(World.files, {})

    def test_only_the_map_maker_on_the_private_side_uploads(self):
        # The Opus review of 21 December 2026 (MD: private network only): a staff bearer token passes the public
        # gateway's /api/ route, so a signed-in caller is refused even with the right token, and so is a request that
        # came through the sign-in gateway (it carries X-authentik-* headers).
        for user in (ADMIN, PM, OTHER):
            self.as_user(user)
            with self.subTest(user=user):
                self.refused(self.upload(), 'not_allowed', 403)
        self.as_user('Guest')
        World.extra = {'X-Authentik-Username': 'someone'}
        self.refused(self.upload(), 'not_allowed', 403)
        self.assertEqual((World.files, World.reads), ({}, 0), 'nothing kept, the body not even read')
        World.extra = {}
        self.assertTrue(self.upload()['ok'])

    def test_a_declared_length_over_the_cap_is_refused_before_reading(self):
        World.length = 26 * 1024 * 1024  # over the default of 25 MB, as Frappe's own max_file_size
        self.refused(self.upload(), 'map_too_large', 413)
        self.assertEqual(World.reads, 0)
        World.length = None  # no declared length (chunked): the body read is checked too
        World.body = b'P' * (26 * 1024 * 1024)
        self.refused(self.upload(), 'map_too_large', 413)
        self.assertEqual(self.m.max_bytes(), 25 * 1024 * 1024)

    def test_the_kept_file_s_name_has_only_safe_characters(self):
        World.sites['../a/b c\\d'] = Bag(name='../a/b c\\d', latitude=17.44, longitude=78.40)
        self.assertTrue(self.upload('../a/b c\\d')['ok'])
        self.assertEqual(World.files['FILE-1'].file_name, 'site-map-a-b-c-d-1.pmtiles')
        self.assertEqual(self.m.file_name('...', 3), 'site-map-site-3.pmtiles')
        self.assertEqual(self.m.file_name('S1', 2), 'site-map-S1-2.pmtiles')

    def test_a_wrong_file_is_refused_and_nothing_is_kept(self):
        for body, code, status in ((b'not a map at all' * 10, 'map_invalid', 409),
                                   (a_map(credit=False), 'map_credit_missing', 409),
                                   (a_map(bbox=(79.0, 18.0, 79.02, 18.02)), 'map_wrong_place', 409),
                                   (b'P' * (33 * 1024 * 1024), 'map_too_large', 413)):
            World.body = body
            with self.subTest(code=code):
                self.refused(self.upload(), code, status)
        World.body = a_map()
        self.refused(self.upload('NOPE'), 'site_unknown')
        self.assertEqual((World.files, World.sites['S1'].get('site_map_version')), ({}, None))
        self.assertTrue(self.upload('S2')['ok'], 'a site without a point takes any place')

    def test_the_header_is_read_as_the_specification_says(self):
        data = bytearray(a_map())
        info = self.m.read_pmtiles(bytes(data))
        self.assertEqual(info['metadata']['scene_id'], 'S2A_TEST')
        offset, length = struct.unpack_from('<2Q', data, 24)
        self.assertEqual(json.loads(gzip.decompress(data[offset:offset + length]))['scene_id'], 'S2A_TEST')
        data[7] = 2
        with self.assertRaises(Exception) as caught:
            self.m.read_pmtiles(bytes(data))
        self.assertEqual(caught.exception.code, 'map_invalid')

    def test_details_that_cannot_be_read_or_unpack_too_large_are_refused(self):
        def with_details(raw, packing=2, tiles=3):
            data = bytearray(a_map())
            struct.pack_into('<2Q', data, 24, len(data), len(raw))
            data[97], data[99] = packing, tiles
            return bytes(data) + raw

        good = b'{"attribution": "x"}'
        padded = good + b' ' * self.m.MAX_DETAILS  # valid JSON, only too large
        for name, data in (('unpacks too large', with_details(gzip.compress(padded))),
                           ('plain, too large', with_details(padded, packing=1)),
                           ('cut off', with_details(gzip.compress(good)[:-9])),
                           ('a second part behind it', with_details(gzip.compress(good) + gzip.compress(b' '))),
                           ('broken deflate', with_details(gzip.compress(good)[:10] + b'\xff' * 40)),
                           ('not gzip', with_details(good)),
                           ('nested too deep', with_details(gzip.compress(b'[' * 1_000_000))),
                           ('PNG tiles', with_details(gzip.compress(good), tiles=2))):
            with self.subTest(name), self.assertRaises(self.m.RuleError) as caught:
                self.m.read_pmtiles(data)
            self.assertEqual(caught.exception.code, 'map_invalid', name)
        for data in (with_details(gzip.compress(good)), with_details(good, packing=1)):
            self.assertEqual(self.m.read_pmtiles(data)['metadata'], {'attribution': 'x'})

    def test_only_the_admin_and_the_site_s_people_read_the_map(self):
        self.upload()
        self.as_user(OTHER)
        self.refused(self.m.site_map('S1'), 'not_allowed', 403)
        self.refused(self.m.site_map_file('S1'), 'not_allowed', 403)
        self.assertNotIn('filecontent', self.frappe.local.response)
        self.as_user('Guest')
        with self.assertRaises(self.frappe.PermissionError):
            self.m.site_map('S1')
        for user in (PM, ADMIN):
            self.as_user(user)
            answer = self.m.site_map('S1')
            self.assertEqual((answer['map']['version'], answer['map']['sha256']),
                             (1, hashlib.sha256(World.body).hexdigest()))
            self.assertIn('site_map.site_map_file?site=S1', answer['map']['url'])
            got = self.m.site_map_file('S1')
            self.assertEqual((got.body, got.status, got.mimetype), (World.body, 200, 'application/octet-stream'))
            # The audit of 21 December 2026: no-store and nosniff, as every other private download.
            self.assertEqual(got.headers, {'Content-Disposition': 'attachment; filename="site-map-1.pmtiles"',
                                           'Cache-Control': 'no-store, private', 'Pragma': 'no-cache',
                                           'X-Content-Type-Options': 'nosniff'})
        self.as_user(ADMIN)
        self.assertEqual(self.m.site_map('S2'), {'ok': True, 'site': 'S2', 'map': None}, 'no map yet: walk the edge')
        self.refused(self.m.site_map_file('S2'), 'map_missing')
        self.refused(self.m.site_map('NOPE'), 'site_unknown')

    def test_no_gateway_route_passes_the_upload(self):
        # MD, 21 December 2026: the upload runs only inside the private network. Every router of every gateway file is
        # evaluated (Host, Path, PathPrefix, PathRegexp, Method, Header(Regexp), Query(Regexp); &&, ||, !, brackets)
        # for the upload's real paths with a staff bearer token and the upload token: none may take it past the
        # sign-in gate. The gate's own routes (Authentik's forward-auth, and the plain-http redirect to it) may: there
        # Authentik adds X-authentik-username, which the server refuses (test_only_the_map_maker_on_the_private_side_
        # uploads). A matcher this small evaluator does not know fails the test, so a new kind of rule is looked at.
        routers, method = gateway_routers(), UPLOAD
        self.assertTrue(any(gated for _, n, _, gated in routers if n == 'erp-public'), 'the sign-in gate itself is seen')
        self.assertGreater(len(routers), 20)
        paths = [f'/api/{v}method/{method}' for v in ('', 'v1/', 'v2/')] + [f'/api/method/{method.upper()}']
        headers = {'authorization': 'Bearer abc.DEF-123', 'x-site-map-token': TOKEN,
                   'content-type': 'application/octet-stream'}
        # The cmd form: Frappe also runs ?cmd=<method> on another path (Opus recheck, 21 December 2026). The bearer
        # route takes none; the routes that do take one are test_the_cmd_form_is_refused_on_every_path_a_route_takes.
        requests = [(path, {'site': 'S1'}) for path in paths] + [
            (path, {'cmd': method, 'site': 'S1'}) for path in ('/api/', '/api/method/frappe.ping', '/private/files/x')]
        for host in ('erp.example.com', 'test.example.com'):
            for path, query in requests:
                taken = [(f, n) for f, n, rule, gated in routers
                         if not gated and gateway_match(rule, host, path, 'POST', headers, query)]
                self.assertEqual(taken, [], (host, path, query))
        # The evaluator itself: the phone's normal calls still take the bearer route.
        bearer = next(rule for _, n, rule, _ in routers if n == 'cloud-native-bearer')
        self.assertTrue(gateway_match(bearer, 'erp.example.com', '/api/method/' + method.replace('upload', 'site_map'),
                                      'GET', headers, {}))
        self.assertFalse(gateway_match(bearer, 'erp.example.com', '/api/method/x', 'GET', {}, {}))

    def frappe_runs(self, path, query=None, form=None):
        """As Frappe 16 (app.py): a `cmd` in the query or the form decides first, whatever the path; else the path."""
        values = {**(query or {}), **(form or {})}
        World.path = path
        self.assertIn(UPLOAD, (values.get('cmd'), path.removeprefix('/api/method/')), 'this request runs the upload')
        return self.upload(values['site'])

    def test_the_cmd_form_is_refused_on_every_path_a_route_takes(self):
        # The merge review of 22 December 2026: `POST <an open path>?cmd=...site_map.upload` passes the gateway with no
        # sign-in and with the X-authentik-* headers emptied, so Guest and "no gateway header" alone looked private.
        app = '/api/method/erpnext_drive_integrations.'
        named = {'/api/method/frappe.integrations.oauth2.get_token': 'cloud-native-token',
                 app + 'phone_app.mobile_signup.request': 'cloud-native-signup-request',
                 app + 'phone_app.mobile_signup.status': 'cloud-native-signup-status',
                 app + 'phone_app.mobile_signup.rekey_request': 'cloud-native-signup-rekey-request',
                 app + 'phone_app.vendor_check.start': 'cloud-native-vendor-check-start',
                 app + 'phone_app.vendor_check.status': 'cloud-native-vendor-check-status',
                 app + 'file_links.public.look': 'cloud-native-file-link-look',
                 app + 'file_links.public.download': 'cloud-native-file-link-download',
                 app + 'outside_chat.api.telegram': 'cloud-native-telegram-webhook',
                 app + 'phone_app.api.upload_test_report': 'cloud-native-phone-report-upload'}
        routers = gateway_routers()
        cmd = {'cmd': UPLOAD, 'site': 'S1'}
        for path, route in named.items():
            for query in (cmd, {}):  # in the query; in the body, which the gateway does not see
                takes = [n for _, n, rule, gated in routers if not gated and gateway_match(
                    rule, 'erp.example.com', path, 'POST', {'authorization': 'Bearer abc'}, query)]
                self.assertIn(route, takes, 'the gateway does take it: the server must refuse')
        # and every exact path any ungated route names, so a route added later is covered too
        paths = {p for _, _, rule, gated in routers if not gated for p in re.findall(r'Path\(`([^`]+)`\)', rule)}
        self.assertLessEqual(set(named), paths)
        for path in sorted(paths) + ['/', '/api/', '/api/method/', '/api/method/frappe.ping', '/private/files/x', OWN + '/',
                                     OWN.upper(), OWN.replace('/method/', '/v1/method/'), OWN + '_x']:
            for form in (dict(query=cmd), dict(form=cmd), dict(query={'site': 'S1'}, form={'cmd': UPLOAD})):
                with self.subTest(path=path, form=form):
                    self.refused(self.frappe_runs(path, **form), 'not_allowed', 403)
        World.path = None
        self.refused(self.upload(), 'not_allowed', 403)
        self.assertEqual((World.files, World.reads), ({}, 0), 'nothing kept, the body not even read')
        self.assertTrue(self.frappe_runs(OWN, query={'site': 'S1'})['ok'], 'the map-maker\'s own call')

    def test_the_map_maker_calls_the_upload_s_own_path(self):
        self.assertEqual((TOOL.UPLOAD, self.m.UPLOAD), (OWN, UPLOAD))
        self.assertEqual(self.m.UPLOAD, f'{self.m.__name__}.{self.m.upload.__name__}')

    def test_no_public_file_and_no_guest_read(self):
        source = (ROOT / 'erpnext_drive_integrations/custom_hr/site_map.py').read_text(encoding='utf-8')
        self.assertNotIn('is_private=0', source)
        self.assertEqual(source.count('allow_guest=True'), 1, 'only the token-checked upload')


if __name__ == '__main__':
    unittest.main()
