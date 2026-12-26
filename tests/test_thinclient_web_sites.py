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
        signed = {k: signed[k] for k in ('sites', 'media_sites')}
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
