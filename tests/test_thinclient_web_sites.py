"""The thin clients' web sites list in the admin panel (P374): the ERP's rules (web_sites.py), the settings publisher
next to the settings server (settings_publisher.py) and the thin client's report of blocked addresses (tcblocked.py,
the Web app's native helper). Frappe, gpg, tailscale and the network are not run; the project's own modules are
imported for real. Written with AI assistance (Claude)."""
import importlib.machinery
import importlib.util
import io
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
LIB = MODULE / 'rootfs/usr/local/lib/thinclient'
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(MODULE))
sys.path.insert(0, str(LIB))
sys.dont_write_bytecode = True
from erpnext_drive_integrations.thinclient_sessions import web_sites  # noqa: E402
import settings_publisher as pub  # noqa: E402
import tcblocked  # noqa: E402
import tclocalsend as ls  # noqa: E402
import tcsettings  # noqa: E402

DESK = 'https://erp.example.com'
SCREENS = ROOT / 'docs/guides/thin-clients.md'


def site(name='Zoom', address='zoom.us', media=False, addresses=(), sid=''):
    return {'id': sid, 'name': name, 'address': address, 'media': media, 'addresses': list(addresses)}


class Rules(unittest.TestCase):
    def test_addresses(self):
        self.assertEqual(web_sites.parse_address('zoom.us'), ('https://zoom.us/', 'zoom.us'))
        self.assertEqual(web_sites.parse_address(' https://Zoom.US/signin '), ('https://zoom.us/signin', 'zoom.us'))
        for bad in ('', 'zoom', 'http://zoom.us', 'https://10.0.0.1/', 'https://printer.local', 'ftp://zoom.us',
                    'https://user@zoom.us', 'https://zoom.us:8443', 'zoom us', 'https://localhost', '1.2.3.4', None):
            with self.assertRaises(web_sites.Invalid, msg=repr(bad)) as got:
                web_sites.parse_address(bad)
            self.assertEqual(got.exception.code, 'not_address')
        with self.assertRaises(web_sites.Invalid) as got:
            web_sites.parse_address('zoom')
        self.assertEqual(str(got.exception), 'This is not a web address: zoom.')

    def test_a_save_becomes_the_signed_list(self):
        rows = web_sites.clean([site(media=True, addresses=['zoom.com', 'https://www.zoom.us/x', 'zoom.com']),
                                        site('Tax portal', 'https://www.tax.example.org/login', sid='tax')])
        signed = web_sites.signed(rows)
        self.assertEqual([r['id'] for r in rows], ['zoom', 'tax'])
        self.assertEqual(rows[0]['addresses'], ['zoom.com'], 'covered and repeated addresses are left out')
        self.assertEqual(signed, {'sites': [
            {'id': 'zoom', 'name': 'Zoom', 'url': 'https://zoom.us/', 'hosts': ['zoom.us', 'zoom.com']},
            {'id': 'tax', 'name': 'Tax portal', 'url': 'https://www.tax.example.org/login',
             'hosts': ['www.tax.example.org']}], 'media_sites': ['zoom'], 'upload_sites': [], 'download_sites': []})
        # what the thin client itself applies takes it as it is
        # (a list for the names an image before the two file ticks does not know: it leaves them out, P222)
        s = tcsettings.check({'desk_url': DESK, 'web': signed}, ignored=[])
        self.assertEqual(tcsettings.web_policy(s)['VideoCaptureAllowedUrls'], ['https://[*.]zoom.us', 'https://[*.]zoom.com'])

    def test_ids_are_unique_and_kept(self):
        rows = web_sites.clean([site(sid='zoom'), site('Zoom', 'zoom.com'), site('9 Lives', '9lives.example')])
        self.assertEqual([r['id'] for r in rows], ['zoom', 'zoom-2', 'site-9-lives'])
        for r in rows:
            self.assertRegex(r['id'], tcsettings.SITE_ID.pattern)

    def test_limits(self):
        with self.assertRaises(web_sites.Invalid):
            web_sites.clean([site(f'S{i}', f's{i}.example') for i in range(web_sites.FORMER_LIMITS[0] + 1)])
        with self.assertRaises(web_sites.Invalid):
            web_sites.clean([site(addresses=[f'a{i}.example' for i in range(web_sites.HOSTS_PER_SITE_MAX)])])
        with self.assertRaises(web_sites.Invalid):
            web_sites.clean([site('<b>', 'zoom.us')])
        with self.assertRaises(web_sites.Invalid) as got:
            web_sites.clean([site(addresses=['not an address'])])
        self.assertEqual(got.exception.code, 'not_address')
        self.assertEqual(web_sites.HOSTS_PER_SITE_MAX, tcsettings.LIMITS['web.site_hosts'][1])
        # the thin client of this repository takes the former limits, or the new ones once its image has them
        self.assertIn((tcsettings.LIMITS['web.sites'][1], tcsettings.LIMITS['web.hosts_total'][1]),
                      (web_sites.FORMER_LIMITS, web_sites.NEW_LIMITS))
        self.assertEqual(web_sites.SITE_NAME.pattern, tcsettings.SITE_NAME.pattern)

    def test_blocked_addresses(self):
        rows = web_sites.clean([site(addresses=['zoom.com'], sid='zoom')])
        kept = {}
        new = web_sites.merge_blocked(kept, [
            {'site': 'zoom', 'host': 'zoomcdn.com', 'count': 3, 'last': 1},
            {'site': 'zoom', 'host': 'cdn.zoom.com', 'count': 1, 'last': 1},     # the site has it already
            {'site': 'other', 'host': 'x.example', 'count': 1, 'last': 1},       # not a listed site
            {'site': 'zoom', 'host': '10.1.2.3', 'count': 1, 'last': 1},         # an address, not a name
            {'site': 'zoom', 'host': 'bad', 'count': 0, 'last': 1}], rows, 1000)
        self.assertEqual(new, [('zoom', 'zoomcdn.com')])
        self.assertEqual(kept, {('zoom', 'zoomcdn.com'): {'state': 'Blocked', 'times': 3, 'last_seen': 1000}})
        self.assertEqual(web_sites.merge_blocked(kept, [{'site': 'zoom', 'host': 'zoomcdn.com', 'count': 11}], rows,
                                                 2000), [], 'not new: no second alert')
        self.assertEqual(kept[('zoom', 'zoomcdn.com')]['times'], 14)
        kept[('zoom', 'zoomcdn.com')]['state'] = 'Ignored'
        web_sites.merge_blocked(kept, [{'site': 'zoom', 'host': 'zoomcdn.com', 'count': 1}], rows, 3000)
        self.assertEqual(kept[('zoom', 'zoomcdn.com')]['state'], 'Ignored', 'ignored stays ignored')

    def test_the_alert_line(self):
        line = web_sites.alert('Zoom', 'zoomcdn.com')
        self.assertEqual(line['title'], 'Zoom needed an address that is not allowed: zoomcdn.com.')
        self.assertEqual(line['link'], '/thin-client-web-sites')
        self.assertRegex(line['key'], r'^[a-z0-9._:-]{1,80}$')
        self.assertEqual(line['key'], web_sites.alert('Zoom', 'zoomcdn.com')['key'])

    def test_the_publisher_config(self):
        token = 'x' * 40
        self.assertEqual(web_sites.publisher_config({'url': 'http://100.64.0.10:8088', 'token': token}),
                         {'url': 'http://100.64.0.10:8088', 'token': token})
        for bad in (None, {}, {'url': 'http://example.com:8088', 'token': token},
                    {'url': 'http://100.64.0.10:8088/x', 'token': token}, {'url': 'http://100.64.0.10:8088', 'token': 'short'},
                    {'url': 'http://100.64.0.10:8088', 'token': token, 'enabled': False}):
            self.assertIsNone(web_sites.publisher_config(bad))

    def test_the_agreed_texts(self):
        self.assertEqual(web_sites.TEXT_TITLE, 'Websites')
        self.assertEqual(web_sites.TEXT_SAVED, 'Saved. Thin clients use it within a minute.')
        self.assertEqual(web_sites.TEXT_NOT_SAVED, 'Not saved. Nothing was changed. Try again.')
        page = (ROOT / 'erpnext_drive_integrations/public/thin_client_sessions/web_sites.js').read_text(encoding='utf-8')
        for text in ('Camera and microphone', 'Add an address it needs', "'Remove'", "'Add'", "'Ignore'",
                     ' · blocked · needed by ', "'↳ '", web_sites.TEXT_NOT_SAVED):
            self.assertIn(text, page)
        html = (ROOT / 'erpnext_drive_integrations/www/thin-client-web-sites.html').read_text(encoding='utf-8')
        for text in ('<h1>Websites</h1>', 'Add site', '>Save<'):
            self.assertIn(text, html)

    def test_the_seed_from_the_list_in_force(self):
        rows = web_sites.from_signed({'sites': [{'id': 'zoom', 'name': 'Zoom', 'url': 'https://zoom.us/',
                                                 'hosts': ['zoom.us', 'zoom.com']}], 'media_sites': ['zoom']})
        self.assertEqual(rows, [{'id': 'zoom', 'name': 'Zoom', 'url': 'https://zoom.us/', 'host': 'zoom.us',
                                 'media': True, 'upload': True, 'download': True, 'addresses': ['zoom.com']}])


class Publisher(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.profile = d / 'profile.json'
        self.profile.write_text(json.dumps({'desk_url': DESK, 'web': {'sites': [
            {'id': 'zoom', 'name': 'Zoom', 'url': 'https://zoom.us/', 'hosts': ['zoom.us'], 'icon': ''}]}}))
        self.config = {'profile': str(self.profile), 'folder': str(d / 'out'), 'key': 'ABCDEF0123456789',
                       'gnupghome': None, 'tailscale': 'tailscale', 'state': str(d / 'state')}

    def tearDown(self):
        self.tmp.cleanup()

    def listing(self, **change):
        signed = web_sites.signed(web_sites.clean([site(media=True, addresses=['zoom.com'], sid='zoom')]))
        signed.update(change)
        return signed

    def test_settings(self):
        env = {'THINCLIENT_PROFILE': 'p', 'SETTINGS_FOLDER': 'o', 'SIGNING_KEY': 'ABCDEF0123456789',
               'PUBLISH_BIND': '100.64.0.10', 'PUBLISH_ALLOW_FROM': '100.64.0.20'}
        with tempfile.TemporaryDirectory() as creds:
            Path(creds, 'erp-token-sha256').write_text('a' * 64)
            config = pub.settings(env, creds)
            self.assertEqual((config['port'], config['per_hour']), (8088, 120))
            for bad in (dict(env, PUBLISH_BIND='0.0.0.0'), dict(env, PUBLISH_ALLOW_FROM=''),
                        dict(env, PUBLISH_PORT='80'), {k: v for k, v in env.items() if k != 'SIGNING_KEY'}):
                with self.assertRaises(pub.SettingsError):
                    pub.settings(bad, creds)
        with self.assertRaises(pub.SettingsError):
            pub.settings(env, '/nonexistent')

    def test_the_front_of_a_site_is_named_and_the_desks_own_page_is_not(self):
        for url, front in (('https://desk.example.com/', True), ('https://desk.example.com', True), ('https://desk.example.com/place_holder', False), ('', False)):
            self.assertEqual(pub.sign_settings.front_page({'desk_url': url}), front, url)
        example = json.loads((ROOT / 'integrations/thinclient/profile.example.json').read_text(encoding='utf-8'))
        self.assertFalse(pub.sign_settings.front_page(example))

    def test_who_may_call(self):
        import hashlib
        config = {'allow': [pub.ipaddress.ip_address('100.64.0.20')],
                  'token_sha256': hashlib.sha256(b'the-token').hexdigest()}
        self.assertIsNone(pub.authorised(config, '100.64.0.20', 'Bearer the-token'))
        self.assertEqual(pub.authorised(config, '100.64.0.21', 'Bearer the-token'), 'not_allowed_from')
        self.assertEqual(pub.authorised(config, '100.64.0.20', 'Bearer other'), 'unauthorised')
        self.assertEqual(pub.authorised(config, '100.64.0.20', None), 'unauthorised')

    def test_the_shape_is_checked(self):
        for bad in ([], {'sites': 'x'}, {'sites': [{'id': 'a'}]}, {'sites': [], 'other': 1}):
            with self.assertRaises(pub.Refused):
                pub.web_list(bad)

    def test_a_list_the_thin_client_would_refuse_is_refused(self):
        with self.assertRaises(pub.Refused) as got:
            pub.check(self.config, self.listing(media_sites=['nope']))
        self.assertEqual(got.exception.code, 'refused')
        self.assertIn(' | web.media_sites', got.exception.message)
        self.assertTrue(all(x.startswith('web.') for x in got.exception.message.split(' | ')[1:]), 'nothing else of the profile')
        desk = {'sites': [{'id': 'erp', 'name': 'ERP', 'url': 'https://erp.example.com/', 'hosts': ['erp.example.com']}],
                'media_sites': []}
        with self.assertRaises(pub.Refused):
            pub.check(self.config, desk)

    def test_publish_signs_with_the_tool_and_keeps_the_list(self):
        calls = []
        serial = pub.publish(self.config, self.listing(), run_sign=lambda argv: calls.append(argv) or 0)
        [argv] = calls
        self.assertEqual(argv[argv.index('--key') + 1], 'ABCDEF0123456789')
        self.assertEqual(argv[argv.index('--out') + 1], self.config['folder'])
        self.assertEqual(argv[argv.index('--serial') + 1], str(serial))
        merged = json.loads((Path(self.config['state']) / pub.PROFILE_FILE).read_text())
        self.assertEqual(merged['web']['media_sites'], ['zoom'])
        self.assertEqual(merged['web']['sites'][0]['hosts'], ['zoom.us', 'zoom.com'])
        self.assertEqual(json.loads(self.profile.read_text())['web']['sites'][0]['hosts'], ['zoom.us'],
                         'the profile itself is not changed')
        self.assertEqual(pub.in_force(self.config), self.listing())

    def test_what_the_erp_takes_the_publisher_takes(self):
        """The ERP's real list through the publisher's real rules: one address the thin client refuses fails the whole list,
        so the ERP must refuse it first, by itself."""
        signs = [chr(c) for c in range(32, 127)]
        odd = [*(f'https://tax.example/a{c}b' for c in signs), *(f'https://tax.example{c}' for c in signs),
               *(f'https://t{c}x.example/' for c in signs), *(f'https://tax.example/{c}' for c in signs),
               'https://tax.example/path?x=1', 'https://tax.example?x=1', 'https://tax.example/?', "https://tax.example/it's",
               'https://tax.example/$x', 'https://tax.example/#a', 'https://tax.example//a', 'https://tax.example/a/../b',
               'https://tax.example/%2e%2e/', 'https://tax.example/' + 'p' * 200, 'https://tax.example/' + 'p' * 201,
               'https://tax.example/\u00fc', 'https://t\u00e4x.example/', 'xn--tx-uia.example', 'tax.example.', 'TAX.example',
               'tax.example:443', 'tax.example:8443', 'a@tax.example', '1.2.3.4', '0x7f.1', '127.1', 'tax', 'tax.local', 'tax.lan',
               'x.ts.net', 'localhost', 'a_b.example', '-a.example', 'a-.example', 'a..example', 'a' * 64 + '.example',
               '.'.join(['a' * 60] * 4) + '.example', '.'.join(['a' * 63] * 4), 'http://tax.example', 'tax.example\n', '9.example']
        taken = {}
        for address in odd:
            for listed in (site(address=address), site(address='zoom.us', addresses=[address])):
                try:
                    body = web_sites.signed(web_sites.clean([listed]))
                except web_sites.Invalid:
                    continue
                taken[address] = body['sites'][0]['url']
                with self.subTest(address=address, beneath=bool(listed['addresses'])):
                    pub.check(self.config, pub.web_list(json.loads(json.dumps(body))))
        for name in ('A', '9 Lives', '\u0915\u094d\u0937', 'a' * 40, *(f'A{c}' for c in signs)):
            try:
                body = web_sites.signed(web_sites.clean([site(name=name)]))
            except web_sites.Invalid:
                continue
            with self.subTest(name=name):
                pub.check(self.config, pub.web_list(body))
        self.assertGreater(len(taken), 100)
        for refused in ('https://tax.example/path?x=1', "https://tax.example/it's", 'https://tax.example/$x', 'https://tax.example/#a'):
            with self.assertRaises(web_sites.Invalid) as got:
                web_sites.clean([site(address=refused)])
            self.assertEqual(str(got.exception), f'This is not a web address: {refused}.')

    def test_an_own_host_only_the_profile_knows(self):
        profile = json.loads(self.profile.read_text())
        self.profile.write_text(json.dumps({**profile, 'allowed_hosts': ['*.example.com']}))
        rows = web_sites.clean([site(), site('Files', 'files.example.com')], own='erp.example.com')
        with self.assertRaises(pub.Refused) as got:
            pub.check(self.config, web_sites.signed(rows))
        self.assertEqual(got.exception.code, 'refused')
        self.assertEqual(web_sites.refused_hosts(got.exception.message, ['zoom.us', 'files.example.com'], 'erp.example.com'),
                         ['files.example.com'])

    def test_an_own_host_on_another_domain_is_named(self):
        profile = json.loads(self.profile.read_text())
        self.profile.write_text(json.dumps({**profile, 'allowed_hosts': ['*.example.com', '*.other.example']}))
        rows = web_sites.clean([site(), site('Files', 'files.other.example')], own='erp.example.com')
        with self.assertRaises(pub.Refused) as got:
            pub.check(self.config, web_sites.signed(rows))
        self.assertEqual(web_sites.refused_hosts(got.exception.message, ['zoom.us', 'files.other.example'], 'erp.example.com'),
                         ['files.other.example'], got.exception.message)

    def test_nothing_is_kept_when_the_signing_fails(self):
        with self.assertRaises(pub.Refused) as got:
            pub.publish(self.config, self.listing(), run_sign=lambda argv: 3)
        self.assertEqual(got.exception.code, 'sign_failed')
        self.assertEqual(os.listdir(self.config['state']), [])
        self.assertEqual(pub.in_force(self.config)['sites'][0]['hosts'], ['zoom.us'], "the profile's own list")

    def test_the_real_signing_tool_takes_the_merged_profile(self):
        """sign_settings.main with the merged profile, gpg replaced: the settings file it would sign carries the list."""
        signed = {}

        def fake_sign(settings, key, out, gnupghome=None, name='settings.json'):
            signed[name] = settings
            return Path(out) / name
        with mock.patch.object(pub.sign_settings, 'sign', fake_sign), \
                mock.patch('sys.stdout', io.StringIO()):
            pub.publish(self.config, self.listing())
        web = signed['settings.json']['web']
        self.assertEqual(web['media_sites'], ['zoom'])
        self.assertEqual([s['hosts'] for s in web['sites']], [['zoom.us', 'zoom.com']])

    def signed_web(self, listing):
        """The web group of the settings file the real signing tool would sign (gpg replaced)."""
        signed = {}

        def fake_sign(settings, key, out, gnupghome=None, name='settings.json'):
            signed[name] = settings
            return Path(out) / name
        with mock.patch.object(pub.sign_settings, 'sign', fake_sign), mock.patch('sys.stdout', io.StringIO()):
            pub.publish(self.config, listing)
        return signed['settings.json']['web']

    def test_the_two_file_ticks_present_left_out_and_empty(self):
        """P374, CONTRACT.md section 16: a list sent is signed as sent, [] included; a list left out stays left out
        through the merge, the signed file, the kept list and GET /sites (never written as [])."""
        both = self.listing(upload_sites=[], download_sites=['zoom'])
        self.assertEqual(pub.web_list(both)['upload_sites'], [])
        web = self.signed_web(both)
        self.assertEqual((web['upload_sites'], web['download_sites']), ([], ['zoom']))
        self.assertEqual(pub.in_force(self.config), both)
        got = pub.in_force(self.config)
        self.assertEqual((got['upload_sites'], got['download_sites']), ([], ['zoom']))

        older = self.listing()            # an ERP from before the ticks
        older.pop('upload_sites', None)
        older.pop('download_sites', None)
        self.assertNotIn('upload_sites', pub.web_list(older))
        # the profile's own lists are left out too: the ERP's list replaces the profile's web lists
        self.profile.write_text(json.dumps({'desk_url': DESK, 'web': {'sites': [
            {'id': 'zoom', 'name': 'Zoom', 'url': 'https://zoom.us/', 'hosts': ['zoom.us'], 'icon': ''}],
            'upload_sites': [], 'download_sites': []}}))
        web = self.signed_web(older)
        self.assertNotIn('upload_sites', web)
        self.assertNotIn('download_sites', web)
        merged = json.loads((Path(self.config['state']) / pub.PROFILE_FILE).read_text())
        self.assertNotIn('upload_sites', merged['web'])
        got = pub.in_force(self.config)
        self.assertNotIn('upload_sites', got)
        self.assertNotIn('download_sites', got)
        self.assertNotIn('upload_sites', json.loads((Path(self.config['state']) / pub.STATE_FILE).read_text()))

        only_one = dict(older, download_sites=[])
        got = pub.web_list(only_one)
        self.assertEqual(('upload_sites' in got, got['download_sites']), (False, []))
        for bad in (dict(older, upload_sites=None), dict(older, download_sites='zoom'),
                    dict(older, upload_sites=['s%d' % i for i in range(101)])):
            with self.assertRaises(pub.Refused):
                pub.web_list(bad)
        with self.assertRaises(pub.Refused) as refused:     # an id that is not one of the sites: tcsettings' rule
            pub.check(self.config, dict(older, upload_sites=['nope']))
        self.assertEqual(refused.exception.code, 'refused')

    def test_get_sites_from_the_profile_keeps_left_out_left_out(self):
        """Before the ERP's first save GET /sites answers the profile's own list: its tick lists only when it has them."""
        self.assertNotIn('upload_sites', pub.in_force(self.config))
        self.profile.write_text(json.dumps({'desk_url': DESK, 'web': {'sites': [
            {'id': 'zoom', 'name': 'Zoom', 'url': 'https://zoom.us/', 'hosts': ['zoom.us']}], 'upload_sites': []}}))
        got = pub.in_force(self.config)
        self.assertEqual(got['upload_sites'], [])
        self.assertNotIn('download_sites', got)

    def test_the_limits_are_the_thin_clients(self):
        self.assertEqual((pub.SITES_MAX, pub.SITE_HOSTS_MAX, pub.HOSTS_TOTAL_MAX),
                         (tcsettings.LIMITS['web.sites'][1], tcsettings.LIMITS['web.site_hosts'][1],
                          tcsettings.LIMITS['web.hosts_total'][1]))
        self.assertEqual((pub.SITES_MAX, pub.SITE_HOSTS_MAX, pub.HOSTS_TOTAL_MAX), (100, 20, 400))
        self.assertEqual(set(pub.LIST_MAX.values()), {100})

        def body(count, hosts_each):
            sites = [{'id': f's{i}', 'name': f'Site {i}', 'url': f'https://s{i}.example.org/',
                      'hosts': [f'h{j}.s{i}.example.org' for j in range(hosts_each)]} for i in range(count)]
            sites[0]['hosts'][0] = 's0.example.org'
            return {'sites': sites, 'media_sites': [], 'upload_sites': [], 'download_sites': []}
        for count, each in ((100, 1), (100, 4), (20, 20)):
            self.assertEqual(len(pub.web_list(body(count, each))['sites']), count)
        with self.assertRaises(pub.Refused) as got:
            pub.web_list(body(101, 1))
        self.assertIn('at most 100 sites', got.exception.message)
        over = body(100, 4)
        over['sites'][0]['hosts'].append('one-more.example.org')     # 401 together
        with self.assertRaises(pub.Refused) as got:
            pub.web_list(over)
        self.assertIn('at most 400 hosts together', got.exception.message)
        with self.assertRaises(pub.Refused) as got:
            pub.web_list(body(1, 21))
        self.assertIn('at most 20 hosts', got.exception.message)
        # the thin client's whole check takes 100 sites with 400 hosts
        full = body(100, 4)
        full['sites'] = [dict(s, url=f"https://{s['hosts'][0]}/") for s in full['sites']]
        pub.check(self.config, full)

    def largest_valid_body(self):
        """At every limit: 100 sites of 4 hosts (400 together) of 253 characters, ids of 32, names of 40 letters
        outside the BMP (12 bytes each as JSON), the ERP's longest address (a 201-character path), and all three
        lists with all 100 ids."""
        letter = '\U0001D400'     # MATHEMATICAL BOLD CAPITAL A: a word character, written \\ud835\\udc00
        sites = []
        for i in range(100):
            hosts = [f'h{i:03d}{j}' + 'a' * 58 + '.' + 'b' * 63 + '.' + 'c' * 63 + '.' + 'd' * 61 for j in range(4)]
            sites.append({'id': f's{i:031d}', 'name': letter * 40, 'url': f'https://{hosts[0]}/' + 'p' * 200,
                          'hosts': hosts})
        ids = [s['id'] for s in sites]
        return {'sites': sites, 'media_sites': ids, 'upload_sites': list(ids), 'download_sites': list(ids)}

    def test_the_largest_valid_body_fits(self):
        body = self.largest_valid_body()
        self.assertEqual({len(h) for s in body['sites'] for h in s['hosts']}, {253})
        self.assertEqual(sum(len(s['hosts']) for s in body['sites']), 400)
        self.assertEqual(len(body['sites'][0]['url']), 8 + 253 + 201)
        data = json.dumps(body).encode()        # as the ERP sends it (ensure_ascii)
        self.assertGreater(len(data), 128 * 1024, 'the former BODY_MAX was too small')
        self.assertLessEqual(len(data), pub.BODY_MAX // 2, 'BODY_MAX leaves twice the largest valid body')
        pub.check(self.config, pub.web_list(json.loads(data)))    # valid for the thin client too
        # GET /sites answers the same list; the ERP reads at most 256 KB of the answer
        self.assertLessEqual(len(json.dumps(dict(body, ok=True)).encode()), 256 * 1024)

    def test_the_service_takes_the_largest_body_and_refuses_a_larger_one(self):
        """Through the real request handler: the largest valid body reaches the publish; one over BODY_MAX does not."""
        import hashlib
        import http.client
        import threading
        import urllib.error
        import urllib.request
        from http.server import HTTPServer
        config = dict(self.config, allow=[pub.ipaddress.ip_address('127.0.0.1')],
                      token_sha256=hashlib.sha256(b'the-token').hexdigest())
        published = []
        server = HTTPServer(('127.0.0.1', 0), pub.handler(config, pub.Counter(10), threading.Lock()))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def post(data):
            request = urllib.request.Request(f'http://127.0.0.1:{server.server_port}/publish', data=data,
                                             method='POST', headers={'Authorization': 'Bearer the-token'})
            try:
                with urllib.request.urlopen(request, timeout=20) as answer:
                    return answer.status, json.loads(answer.read())
            except urllib.error.HTTPError as exc:
                return exc.code, json.loads(exc.read())
        try:
            with mock.patch.object(pub, 'publish', lambda c, listing: published.append(listing) or 7), \
                    mock.patch.object(pub, 'nudge', lambda c, what: 0), mock.patch.object(pub, 'log', lambda t: None):
                body = self.largest_valid_body()
                self.assertEqual(post(json.dumps(body).encode()), (200, {'ok': True, 'serial': 7, 'nudged': 0, 'warnings': ['desk_url_front_page']}))
                published.clear()
                self.profile.write_text(self.profile.read_text().replace(DESK, DESK + '/place_holder'))
                self.assertEqual(post(json.dumps(body).encode()), (200, {'ok': True, 'serial': 7, 'nudged': 0}))
                self.assertEqual(published[0]['upload_sites'], body['upload_sites'])
                kept = self.profile.read_text()
                for damage in (lambda: self.profile.write_text('{'), lambda: self.profile.write_text('[]'), self.profile.unlink):   # after the publish: it stays done
                    damage()
                    self.assertEqual(post(json.dumps(body).encode()), (200, {'ok': True, 'serial': 7, 'nudged': 0}))
                self.profile.write_text(kept)
                del published[1:]
                # Refused by the announced length, before a byte of it is read: only the announcement is sent, because
                # a client that is still sending when the refusal comes may see a broken pipe instead.
                line = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=20)
                self.addCleanup(line.close)
                line.putrequest('POST', '/publish')
                line.putheader('Authorization', 'Bearer the-token')
                line.putheader('Content-Length', str(pub.BODY_MAX + 1))
                line.endheaders()
                refused = line.getresponse()
                self.assertEqual((refused.status, json.loads(refused.read())['code']), (400, 'bad_request'))
                # One byte over BODY_MAX: the service refuses on the length alone and never reads the body, so the
                # test sends only the headers (sending the body raced the server's close: a BrokenPipeError on CI).
                import http.client
                over = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=20)
                try:
                    over.putrequest('POST', '/publish')
                    over.putheader('Authorization', 'Bearer the-token')
                    over.putheader('Content-Length', str(pub.BODY_MAX + 1))
                    over.endheaders()
                    refused = over.getresponse()
                    status, answer = refused.status, json.loads(refused.read())
                finally:
                    over.close()
                self.assertEqual((status, answer['code']), (400, 'bad_request'))
                self.assertEqual(len(published), 1)
        finally:
            server.shutdown()
            server.server_close()

    def test_the_nudge_goes_to_the_online_thin_clients(self):
        status = {'Peer': {
            'a': {'Online': True, 'Tags': ['tag:thinclient'], 'TailscaleIPs': ['100.64.0.5', 'fd7a::5'], 'HostName': 'a'},
            'b': {'Online': False, 'Tags': ['tag:thinclient'], 'TailscaleIPs': ['100.64.0.6'], 'HostName': 'b'},
            'c': {'Online': True, 'Tags': ['tag:phone'], 'TailscaleIPs': ['100.64.0.7'], 'HostName': 'c'}}}

        def runner(argv, **kw):
            if argv[1:] == ['status', '--json']:
                return mock.Mock(stdout=json.dumps(status).encode(), returncode=0)
            self.assertIn('--detach-sign', argv)
            self.assertEqual(json.loads(kw['input'])['what'], ['settings'])
            return mock.Mock(stdout=b'SIGNATURE', returncode=0)
        sent = []
        self.assertEqual(pub.nudge(self.config, ['settings'], runner, lambda data, to: sent.append((data, to))), 1)
        [(data, to)] = sent
        self.assertEqual(to, ('100.64.0.5', 53317))
        payload, sig = ls.nudge_parts(data)
        self.assertEqual(sig, b'SIGNATURE')
        self.assertEqual(ls.nudge_message(payload)['what'], ['settings'])


class ThinClientReport(unittest.TestCase):
    def test_clean_and_merge(self):
        items = [{'site': 'zoom', 'host': 'zoomcdn.com', 'count': 2, 'last': 5},
                 {'site': 'zoom', 'host': 'zoomcdn.com', 'count': 3, 'last': 9},
                 {'site': 'Zoom', 'host': 'x.example', 'count': 1, 'last': 1},
                 {'site': 'zoom', 'host': '1.2.3.4', 'count': 1, 'last': 1},
                 {'site': 'zoom', 'host': 'x.example', 'count': True, 'last': 1}, 'junk']
        got = tcblocked.merge({}, items)
        self.assertEqual(got, {('zoom', 'zoomcdn.com'): {'site': 'zoom', 'host': 'zoomcdn.com', 'count': 5, 'last': 9}})

    def test_the_native_helper_writes_and_the_root_service_takes(self):
        loader = importlib.machinery.SourceFileLoader(
            'tc_webbt', str(MODULE / 'rootfs/usr/local/sbin/thinclient-web-bt-host'))
        spec = importlib.util.spec_from_loader('tc_webbt', loader)
        host = importlib.util.module_from_spec(spec)
        loader.exec_module(host)
        with tempfile.TemporaryDirectory() as run:
            item = {'site': 'zoom', 'host': 'zoomcdn.com', 'count': 2, 'last': int(time.time())}
            self.assertEqual(host.blocked({'type': 'blocked', 'items': [item]}, run), {'type': 'blocked', 'ok': True})
            host.blocked({'type': 'blocked', 'items': [item]}, run)
            reporter = tcblocked.Reporter(__import__('threading').Lock())
            self.assertEqual(reporter.collect(run), 1)
            self.assertFalse(os.path.exists(os.path.join(run, tcblocked.FILE_NAME)), 'taken')
            self.assertEqual(reporter.pending[('zoom', 'zoomcdn.com')]['count'], 4)
            self.assertEqual(reporter.send('v1.t.s', 'https://erp.example.com', lambda o, t, i: 'retry'), 'retry')
            self.assertEqual(len(reporter.pending), 1, 'kept for the next round')
            seen = []
            self.assertEqual(reporter.send('v1.t.s', DESK, lambda o, t, i: seen.append((o, t, i)) or 'ok'), 'ok')
            self.assertEqual(seen[0][0], DESK)
            self.assertEqual(reporter.pending, {})
            self.assertEqual(host.blocked({'type': 'blocked', 'items': []}, os.path.join(run, 'gone')),
                             {'type': 'blocked', 'ok': False})

    def test_a_changed_tick_reaches_an_open_web_window_at_once(self):
        """The settings round that changes media.conf also sets the running Web browser's devices (no restart)."""
        loader = importlib.machinery.SourceFileLoader('tc_settings_media', str(LIB.parents[1] / 'sbin/thinclient-settings'))
        spec = importlib.util.spec_from_loader('tc_settings_media', loader)
        svc = importlib.util.module_from_spec(spec)
        loader.exec_module(svc)
        candidate = tcsettings.check({'desk_url': DESK, 'serial': 2, 'web': {'sites': [
            {'id': 'zoom', 'name': 'Zoom', 'url': 'https://zoom.us/', 'hosts': ['zoom.us']}], 'media_sites': ['zoom']}})
        ran = []
        with mock.patch.object(svc, 'fetch', lambda _u: (b'x', b'y')), mock.patch.object(svc, 'load', lambda *_: candidate), \
                mock.patch.object(svc, 'keep', lambda *_: None), mock.patch.object(svc, 'install_logo', lambda *_: False), \
                mock.patch.object(svc, 'log', lambda *_: None), mock.patch.object(svc, 'run_command', ran.append), \
                mock.patch.object(svc.tcsettings, 'apply', lambda *a, **k: {'webmedia'}), \
                mock.patch.object(svc.tcsettings, 'newer', lambda *_: True):
            svc.step({'url': 'https://x.example/'}, '/nonexistent', None)
        self.assertEqual(ran, [['systemctl', 'daemon-reload'], tcsettings.web_media_command(candidate)])
        self.assertNotIn('restart', ' '.join(' '.join(c) for c in ran), 'the Web window is never restarted')

    def test_the_erp_call_is_the_one_the_thin_client_posts_to(self):
        self.assertEqual(tcblocked.API,
                         '/api/method/erpnext_drive_integrations.thinclient_sessions.web_sites_api.blocked')
        api = (ROOT / 'erpnext_drive_integrations/thinclient_sessions/web_sites_api.py').read_text(encoding='utf-8')
        self.assertIn("@frappe.whitelist(allow_guest=True, methods=['POST'])\n@_limited\ndef blocked(", api)
        self.assertIn('rules.read_ticket(', api)


if __name__ == '__main__':
    unittest.main()
