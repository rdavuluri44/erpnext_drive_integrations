"""P87: the Cameras application. Who may watch, which recorder addresses a browser request may reach, the
recorder sign-in, and the web server location that forwards only what the ERP allowed."""
import base64
import json
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from erpnext_drive_integrations.cameras import recorder, rules  # noqa: E402

TEMPLATE = (ROOT / 'deployment/erp/frappe.conf.template').read_text()
RAW = {'recorder_url': 'https://100.64.0.20:8971', 'recorder_user': 'erp_gateway',
       'recorder_password': 'x' * 24, 'cameras': {'cam1': {'title': 'Gate', 'live': 'cam1_sub'}}}


def settings(**changes):
    raw = dict(RAW, **changes)
    return rules.settings(raw)


class SettingsTests(unittest.TestCase):
    def test_no_settings_means_no_cameras(self):
        self.assertIsNone(rules.settings(None))
        self.assertIsNone(rules.settings({}))
        self.assertIsNone(rules.settings(RAW, {'cameras': False}))

    def test_defaults(self):
        config = settings()
        self.assertEqual(config['role'], 'System Manager')
        self.assertEqual(config['cameras']['cam1'], {'name': 'cam1', 'title': 'Gate', 'live': 'cam1_sub'})
        self.assertEqual(config['recorder_url'], 'https://100.64.0.20:8971')

    def test_recorder_only_on_a_private_or_tailnet_ip_with_https_and_a_port(self):
        for url in ('https://100.64.0.20:8971', 'https://192.168.0.50:8971', 'https://10.1.2.3:443/'):
            self.assertTrue(settings(recorder_url=url))
        for url in ('http://100.64.0.20:8971', 'https://frigate.local:8971', 'https://8.8.8.8:8971',
                    'https://127.0.0.1:8971', 'https://100.64.0.20', 'https://100.64.0.20:8971/x',
                    'https://u:p@100.64.0.20:8971', 'https://100.64.0.20:8971?a=1', None):
            with self.assertRaises(rules.SettingsError, msg=url):
                settings(recorder_url=url)

    def test_names_and_secrets_are_checked_without_repeating_them(self):
        for change in ({'recorder_password': 'short'}, {'recorder_user': 'a b'}, {'cameras': {}},
                       {'cameras': {'Cam-1': {}}}, {'cameras': {'cam1': {'live': 'x/y'}}}):
            with self.assertRaises(rules.SettingsError) as caught:
                settings(**change)
            self.assertNotIn('x' * 24, str(caught.exception))

    def test_only_the_named_role_may_watch(self):
        config = settings()
        self.assertTrue(rules.may_watch(['Employee', 'System Manager'], config))
        self.assertFalse(rules.may_watch(['Employee'], config))
        self.assertTrue(rules.may_watch(['Security'], settings(role='Security')))
        self.assertFalse(rules.may_watch(['System Manager'], None))


class UpstreamTests(unittest.TestCase):
    config = settings()
    base = 'https://100.64.0.20:8971/'

    def test_recordings_playlists_and_pieces(self):
        for tail in ('master.m3u8', 'index.m3u8', 'index-v1.m3u8', 'seg-1-v1.m4s', 'init-v1.mp4'):
            path = 'vod/cam1/start/1764400000/end/1764403600/' + tail
            self.assertEqual(rules.upstream(rules.PREFIX + path, self.config), self.base + path)

    def test_live_socket_only_for_a_listed_stream(self):
        self.assertEqual(rules.upstream(rules.PREFIX + 'live/mse/api/ws?src=cam1_sub', self.config),
                         self.base + 'live/mse/api/ws?src=cam1_sub')
        for query in ('src=cam2', 'src=cam1', 'src=cam1_sub&src=cam1_sub', 'src=cam1_sub&x=1', ''):
            self.assertIsNone(rules.upstream(rules.PREFIX + 'live/mse/api/ws?' + query, self.config), query)

    def test_stills_keep_only_the_height(self):
        self.assertEqual(rules.upstream(rules.PREFIX + 'api/cam1/latest.jpg?height=360&t=123', self.config),
                         self.base + 'api/cam1/latest.jpg?height=360')
        for query in ('height=5000', 'height=360&bbox=1', 'height=a'):
            self.assertIsNone(rules.upstream(rules.PREFIX + 'api/cam1/latest.jpg?' + query, self.config), query)

    def test_downloads_and_everything_else_are_refused(self):
        refused = [
            'api/cam1/start/1764400000/end/1764403600/clip.mp4', 'api/events/abc/clip.mp4',
            'api/review/abc/clip.mp4', 'api/events/abc/snapshot.jpg?download=true', 'api/export/cam1',
            'exports/x.mp4', 'recordings/2026-11-29/', 'clips/', 'api/vod/cam1/start/1/end/2',
            'api/notifications/register', 'api/config', 'api/login', 'api/users', 'ws',
            'live/jsmpeg/cam1', 'live/webrtc/api/ws?src=cam1_sub', 'api/go2rtc/streams',
            'vod/cam2/start/1764400000/end/1764403600/master.m3u8',
            'vod/cam1/start/1764400000/end/1764403600/master.m3u8?x=1',
            'vod/cam1/start/1764400000/end/1764500000/master.m3u8',
            'vod/cam1/start/1764403600/end/1764400000/master.m3u8',
            'vod/cam1/start/1764400000/end/1764403600/../../api/config',
            'vod/cam1/start/1764400000/end/1764403600/%2e%2e/x.m4s',
            'vod/cam1/start/1764400000/end/1764403600//x.m4s',
            'api/cam1/latest.jpg/../../config',
        ]
        for path in refused:
            self.assertIsNone(rules.upstream(rules.PREFIX + path, self.config), path)
        for uri in ('/cameras/streamx/vod', '/api/config', '', None, rules.PREFIX + 'x' * 600):
            self.assertIsNone(rules.upstream(uri, self.config))

    def test_browser_addresses_match_the_rules(self):
        camera = self.config['cameras']['cam1']
        for uri in (rules.playlist('cam1', 1764400000, 1764403600), rules.live_socket(camera), rules.still(camera)):
            self.assertTrue(rules.upstream(uri, self.config), uri)


def jwt(claims):
    part = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip('=')
    return 'e30.' + part + '.sig'


class RecorderTests(unittest.TestCase):
    def client(self, answers, now=1764400000):
        calls = []

        def send(method, url, headers, body, timeout):
            calls.append((method, url, headers, body))
            return answers.pop(0)
        return recorder.Recorder(settings(), send=send, now=lambda: now), calls

    def test_login_reads_the_cookie_and_its_expiry(self):
        token = jwt({'sub': 'erp_gateway', 'role': 'viewer', 'exp': 1764443200})
        client, calls = self.client([(200, {'cookies': {'frigate_token': token}}, b'')])
        self.assertEqual(client.login(), (token, 1764443200))
        method, url, headers, body = calls[0]
        self.assertEqual((method, url), ('POST', 'https://100.64.0.20:8971/api/login'))
        self.assertEqual(headers['X-CSRF-TOKEN'], '1')
        self.assertEqual(json.loads(body), {'user': 'erp_gateway', 'password': 'x' * 24})

    def test_refused_or_short_lived_logins_fail_without_the_password(self):
        for answer in ((401, {'cookies': {}}, b''), (200, {'cookies': {}}, b''),
                       (200, {'cookies': {'frigate_token': jwt({'exp': 1764400100})}}, b'')):
            client, _ = self.client([answer])
            with self.assertRaises(recorder.RecorderError) as caught:
                client.login()
            self.assertNotIn('x' * 24, str(caught.exception))

    def test_hours_and_alerts(self):
        rows = [{'start_time': 1764400010, 'end_time': 1764400020}, {'start_time': 1764400030, 'end_time': 1764400040},
                {'start_time': 1764403700, 'end_time': 1764403710}, {'bad': 1}]
        review = [{'camera': 'cam1', 'start_time': 1764400100, 'end_time': 1764400130,
                   'data': {'objects': ['person', 'car-verified']}},
                  {'camera': 'cam1', 'start_time': 1764401000, 'end_time': None, 'data': {}}]
        client, calls = self.client([(200, {}, json.dumps(rows).encode()), (200, {}, json.dumps(review).encode())])
        self.assertEqual(client.hours_with_recordings('t', 'cam1', 1764399600, 1764486000),
                         [(1764399600, 20), (1764403200, 10)])
        alerts = client.alerts('t', ['cam1'], 1764399600, 1764486000)
        self.assertEqual([a['start'] for a in alerts], [1764401000, 1764400100])
        self.assertEqual(alerts[1]['labels'], ['car', 'person'])
        self.assertIn('after=1764399600', calls[0][1])
        self.assertIn('before=1764486000', calls[0][1])
        self.assertEqual(calls[1][2]['Authorization'], 'Bearer t')
        self.assertIn('severity=alert', calls[1][1])

    def test_errors_carry_the_status(self):
        client, _ = self.client([(401, {}, b'')])
        with self.assertRaises(recorder.RecorderError) as caught:
            client.get('t', '/api/review')
        self.assertEqual(caught.exception.status, 401)


class WebServerTests(unittest.TestCase):
    block = re.search(r'location \^~ /cameras/stream/ \{(.*?)\n\t\}', TEMPLATE, re.S).group(1)
    check = re.search(r'location = /cameras-authorize \{(.*?)\n\t\}', TEMPLATE, re.S).group(1)

    def test_every_request_is_checked_by_the_erp_first(self):
        self.assertIn('auth_request /cameras-authorize;', self.block)
        self.assertIn('proxy_pass $camera_upstream;', self.block)
        self.assertIn('limit_except GET { deny all; }', self.block)
        self.assertIn('internal;', self.check)
        self.assertIn('proxy_set_header X-Original-URI $request_uri;', self.check)
        self.assertIn('erpnext_drive_integrations.cameras.api.authorize_stream', self.check)
        self.assertIn('proxy_pass_request_body off;', self.check)

    def test_nothing_of_the_browser_reaches_the_recorder_and_nothing_comes_back(self):
        for header in ('Cookie', 'Origin', 'X-Proxy-Secret', 'X-Ingress-Path', 'Remote-User', 'Remote-Role'):
            self.assertIn('proxy_set_header %s "";' % header, self.block)
        self.assertIn('proxy_set_header Authorization $camera_authorization;', self.block)
        for header in ('Set-Cookie', 'Content-Disposition'):
            self.assertIn('proxy_hide_header %s;' % header, self.block)
        self.assertIn('include /etc/nginx/snippets/security_headers.conf;', self.block)

    def test_the_location_comes_before_the_catch_all(self):
        self.assertLess(TEMPLATE.index('location ^~ /cameras/stream/'), TEMPLATE.index('\tlocation / {'))


class TestSiteTests(unittest.TestCase):
    def test_test_firewall_opens_only_the_recorder_address_and_port(self):
        sys.path.insert(0, str(ROOT / 'tools'))
        import test_egress
        self.assertEqual(test_egress.camera_recorder({}), (None, None))
        self.assertEqual(test_egress.camera_recorder({'test_cameras': {'recorder_url': 'https://100.64.0.20:8971'}}),
                         ('100.64.0.20', 8971))
        for url in ('http://100.64.0.20:8971', 'https://100.64.0.20', 'https://frigate.local:8971'):
            with self.assertRaises(ValueError):
                test_egress.camera_recorder({'test_cameras': {'recorder_url': url}})
        source = (ROOT / 'tools/test_egress.py').read_text()
        self.assertLess(source.index("address,port=camera_recorder(profile)"), source.index("call('-A',staging,'-j','REJECT')"))

    def test_the_workspace_reaches_only_this_host_s_own_proxy(self):
        # P140, 2 December 2026: the call token service creates call rooms through the call host's name, which on the
        # test host means this host's own proxy; the egress firewall refused it, so no call could start.
        import test_egress
        self.assertEqual(test_egress.local_proxy_rule('10.0.0.1'),
                         ['-p', 'tcp', '-m', 'conntrack', '--ctstate', 'DNAT', '--ctorigdst', '10.0.0.1/32',
                          '--ctorigdstport', '443', '-j', 'ACCEPT'])
        with self.assertRaises(ValueError):
            test_egress.local_proxy_rule('example.com')
        source = (ROOT / 'tools/test_egress.py').read_text()
        self.assertLess(source.index("call('-A',staging,*local_proxy_rule(bridge_gateway()))"),
                        source.index("call('-A',staging,'-j','REJECT')"), 'before the final refusal')

    def test_the_workspace_reaches_google_push_only_when_turned_on(self):
        # P289 (owner, 17 December 2026): the test ERP rings the test phones through Google's push service; the
        # firewall opens only its two hosts, on 443, and only when the profile turns it on.
        sys.path.insert(0, str(ROOT / 'tools'))
        import test_egress
        resolve = lambda host: {'oauth2.googleapis.com': {'192.0.2.10'}, 'fcm.googleapis.com': {'192.0.2.11', '192.0.2.10'}}[host]
        self.assertEqual(test_egress.allowed_push_addresses({}, resolve), set())
        self.assertEqual(test_egress.allowed_push_addresses({'test_push': {'enabled': False}}, resolve), set())
        self.assertEqual(test_egress.allowed_push_addresses({'test_push': {'enabled': True}}, resolve),
                         {'192.0.2.10', '192.0.2.11'})
        self.assertEqual(test_egress.PUSH_HOSTS, ('oauth2.googleapis.com', 'fcm.googleapis.com'))
        with self.assertRaises(ValueError):
            test_egress.allowed_push_addresses({'test_push': {'enabled': True}}, lambda host: {'::1'})
        source = (ROOT / 'tools/test_egress.py').read_text()
        self.assertLess(source.index("push=allowed_push_addresses(profile)"), source.index("call('-A',staging,'-j','REJECT')"),
                        'before the final refusal')
        self.assertIn("call('-A',staging,'-d',address,'-p','tcp','--dport','443','-j','ACCEPT')", source)

    def test_a_rerun_removes_only_this_instance_s_old_staging_chains(self):
        sys.path.insert(0, str(ROOT / 'tools'))
        import test_egress
        rules = '-N CTEST-abc\n-N CTEST-abc-111111\n-N CTEST-abc-222222\n-N CTEST-other-333333\n-N DOCKER-USER\n'
        self.assertEqual(test_egress.stale_staging_chains(rules, 'CTEST-abc', 'CTEST-abc-222222'), ['CTEST-abc-111111'])

    def test_example_profile_feeds_valid_settings(self):
        example = json.loads((ROOT / 'deployment/test-runtime.example.json').read_text())['test_cameras']
        raw = dict(example, recorder_password='y' * 20)
        self.assertTrue(rules.settings(raw))
        self.assertIn("'recorder_password':Path(cameras['password_file']).read_text().strip()",
                      (ROOT / 'tools/prepare_test_profiles.py').read_text())

    def test_desk_entry_is_added_last_and_only_through_the_check(self):
        page = (ROOT / 'erpnext_drive_integrations/www/place_holder.py').read_text()
        self.assertLess(page.index('apps.extend(cameras_desk.entries())'), page.index('context.portal_apps = '))
        desk = (ROOT / 'erpnext_drive_integrations/cameras/desk.py').read_text()
        self.assertIn('if not api.allowed(settings):', desk)
        self.assertTrue((ROOT / 'erpnext_drive_integrations/public/app-logos/external-cameras.svg').exists())


class PageTests(unittest.TestCase):
    def test_page_has_no_download_controls(self):
        page = (ROOT / 'erpnext_drive_integrations/www/cameras.html').read_text()
        script = (ROOT / 'erpnext_drive_integrations/public/cameras/cameras.js').read_text()
        # No link, no download attribute, and the browser's own download button is switched off.
        self.assertNotRegex(page, r'<a\b|\sdownload[\s=>]')
        self.assertEqual(page.count('controlslist="nodownload'), 2)
        self.assertNotIn('download', script)

    def test_vendored_player_is_pinned_with_its_licence(self):
        folder = ROOT / 'erpnext_drive_integrations/public/cameras'
        self.assertIn('Apache License, Version 2.0', (folder / 'hls.js-LICENSE.txt').read_text())
        page = (ROOT / 'erpnext_drive_integrations/www/cameras.html').read_text()
        self.assertIn('hls.light.min.js?v=1.7.4', page)


class DarkMode(unittest.TestCase):
    def test_the_page_follows_the_desks_dark_mode(self):
        # Owner, 29 November 2026: every application follows the Desk's mode; session.js sets data-theme.
        css = (ROOT / 'erpnext_drive_integrations/public/cameras/cameras.css').read_text(encoding='utf-8')
        self.assertIn(':root[data-theme=dark]{color-scheme:dark;', css)
        for light_only in ('.cam-card{background:#fff', 'button{font:inherit;border:1px solid var(--line);background:#fff'):
            self.assertNotIn(light_only, css)


if __name__ == '__main__':
    unittest.main(verbosity=2)
