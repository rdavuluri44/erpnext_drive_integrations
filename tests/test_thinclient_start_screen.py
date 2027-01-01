"""The thin client's start screen, the Wi-Fi default and the way back from a refused page (owner, 7 December 2026).

Every start opens a local page where the logo comes together from small square tiles, then the Desk (or the Wi-Fi or
approval page). The logo is not in the image: it is published next to the signed settings file and the file carries
its SHA-256, so a new logo needs no new image. A page the thin client may not open (the website a sign-out ends on)
sends the tab back to the Desk, which shows the sign-in page. tcsettings, thinclient-settings, thinclient.py and
sign_settings.py are used for real; only the network fetch is replaced. Written with AI assistance (Claude)."""
import hashlib
import importlib.machinery
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations/thinclient'
sys.path.insert(0, str(MODULE))
sys.path.insert(0, str(MODULE / 'rootfs/usr/local/lib/thinclient'))
import tcsettings  # noqa: E402
import thinclient as tc  # noqa: E402
os.environ.setdefault('TC_WEB_NEVER', str(ROOT / 'tests/fixtures/thinclient_web_never.json'))  # P374: an image needs its never-list
import sign_settings  # noqa: E402

PAGES = MODULE / 'rootfs/usr/share/thinclient/pages'
EXTENSION = MODULE / 'rootfs/usr/share/thinclient/consent-extension'
SVG = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 4 4"><rect width="4" height="4"/></svg>'


def example():
    return json.loads((MODULE / 'profile.example.json').read_text(encoding='utf-8'))


def load_service(env):
    with mock.patch.dict(os.environ, env):
        loader = importlib.machinery.SourceFileLoader('thinclient_settings_start',
                                                      str(MODULE / 'rootfs/usr/local/sbin/thinclient-settings'))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        module = importlib.util.module_from_spec(spec)
        loader.exec_module(module)
    return module


class Settings(unittest.TestCase):
    def test_defaults_and_ranges(self):
        ss = tcsettings.check({})['start_screen']
        # owner, 8 December 2026: "60 lines, flip left to right"
        self.assertEqual((ss['logo'], ss['style'], ss['grid'], ss['seconds']), ('', 'flip', 60, 4))
        self.assertEqual(tcsettings.check({'start_screen': {'grid': 120}})['start_screen']['grid'], 120)
        sha = 'a' * 64
        for bad in ({'grid': 3}, {'grid': 121}, {'style': 'tiles', 'grid': 25}, {'style': 'spin'}, {'seconds': 0}, {'seconds': 11}, {'logo': 'evil.html', 'logo_sha256': sha},
                    {'logo': 'logo.svg'}, {'logo': 'logo.svg', 'logo_sha256': 'XYZ'}, {'logo_sha256': sha},
                    {'logo': '../logo.svg', 'logo_sha256': sha}, {'other': 1}):
            with self.assertRaises(tcsettings.SettingsError, msg=bad):
                tcsettings.check({'start_screen': bad})
        self.assertEqual(tcsettings.check({'start_screen': {'logo': 'logo.png', 'logo_sha256': sha}})['start_screen']['logo'],
                         'logo.png')

    def test_repeat_alternates_by_default_and_stays_out_of_the_file_for_older_images(self):
        # P207 (owner, 10 December 2026): the start screen stays and the lines go over the logo, the other way each time
        self.assertEqual(tcsettings.check({})['start_screen']['repeat'], 'alternate')
        self.assertEqual(tcsettings.check({'start_screen': {'repeat': 'once'}})['start_screen']['repeat'], 'once')
        for bad in ('twice', '', 2):
            with self.assertRaises(tcsettings.SettingsError, msg=bad):
                tcsettings.check({'start_screen': {'repeat': bad}})
        s = tc.check_profile(example())
        self.assertNotIn('repeat', tc.settings_file(s, 1).get('start_screen', {}))
        with_logo = sign_settings.make(example(), 1, (b'<svg/>', 'logo.svg'))
        self.assertEqual(with_logo['start_screen']['logo'], 'logo.svg')
        self.assertNotIn('repeat', with_logo['start_screen'], 'an image of 10 December refuses keys it does not know')
        once = tc.check_profile(dict(example(), start_screen={'repeat': 'once'}))
        self.assertEqual(tc.settings_file(once, 1)['start_screen']['repeat'], 'once')
        config = tcsettings.files(tcsettings.check({}), {'wifi': True})['usr/share/thinclient/pages/config.js'][0]
        self.assertIn('"repeat": "alternate"', config)


class OneBrowser(unittest.TestCase):
    """P207: the start screen stays until the next page and opens the Wi-Fi page itself; the browser is not restarted
    for the Wi-Fi page or after an approval (every restart blanked the screen and played the start again)."""

    def test_the_page_sweeps_the_other_way_each_time_and_waits_for_the_next_page(self):
        page = (PAGES / 'start.html').read_text(encoding='utf-8')
        self.assertIn("repeat: 'alternate'", page)
        self.assertIn("const rtl = pass % 2 === 1, lines = rtl ? order.slice().reverse() : order;", page)
        self.assertIn("if (cfg.repeat !== 'once') setTimeout(() => sweep(order, step, 1)", page)
        self.assertIn(".flip.in.turn.back{transform:rotateY(90deg)}", page)
        self.assertIn("if (await sign('wifi-needed.js')) { location.replace(WIFI_PAGE); return; }", page)
        self.assertIn("const WIFI_PAGE = 'http://127.0.0.1:8766/';", page)

    def test_the_checks_start_at_once_and_the_messages_wait_for_the_logo(self):
        # Owner, 21 December 2026 ("are you holding up booting to let user see the logo animation?"): the next page is
        # looked for from the first moment and opens as soon as it is ready; the logo no longer has to finish first.
        page = (PAGES / 'start.html').read_text(encoding='utf-8')
        self.assertIn('img.onload = () => tiles(img, logoDone);', page)
        self.assertNotIn('tiles(img, go)', page)
        script = page[page.rindex('<script>'):]
        self.assertGreater(script.rindex('go();'), script.index("img.src = logoFile;"), 'go() runs at load, not later')
        self.assertIn('if (logoAt) show(text, dots);', page)
        self.assertIn('next && logoAt && Date.now() - logoAt > 8000', page)

    def test_the_wifi_program_raises_a_sign_instead_of_restarting_the_browser(self):
        text = (MODULE / 'rootfs/usr/local/sbin/thinclient-wifi').read_text(encoding='utf-8')
        watch = text[text.index('def watch():'):text.index('def wait_seconds')]
        self.assertNotIn('thinclient-kiosk', watch)
        self.assertIn('show_page(True)', watch)
        self.assertIn("MARKER = 'wifi-needed.js'", text)
        self.assertIn("if(!d.desk||d.desk==='/')", text, 'no settings yet: the page does not reload itself')

    def test_the_approval_restarts_the_browser_once_and_the_page_moves_on_by_itself(self):
        text = (MODULE / 'rootfs/usr/local/sbin/thinclient-tailnet').read_text(encoding='utf-8')
        kiosk = text[text.index('def kiosk('):text.index('def wait_for_approval')]
        self.assertLess(kiosk.index('if show_approval:'), kiosk.index("'systemctl', 'restart'"))
        self.assertLess(kiosk.index("'systemctl', 'restart'"), kiosk.index('elif os.path.exists(flag):'))
        # After the approval no restart (the page moves on by itself), except when the company offers Personal here:
        # then once, so the start page offers Work or Personal (P236; tested in test_thinclient_tailnet).
        after = kiosk[kiosk.index('elif os.path.exists(flag):'):]
        self.assertEqual(kiosk.count("'systemctl', 'restart', 'thinclient-kiosk.service'"), 2)
        self.assertLess(after.index('if os.path.exists(PERSONAL_OFFER):'), after.index("'systemctl', 'restart'"))

    def test_a_file_without_a_logo_still_reaches_older_images(self):
        """Images built before the start screen refuse unknown keys: the group stays out while it holds defaults."""
        s = tc.check_profile(example())
        self.assertNotIn('start_screen', tc.settings_file(s, 1))
        s = tc.check_profile(dict(example(), start_screen={'grid': 16}))
        self.assertEqual(tc.settings_file(s, 1)['start_screen']['grid'], 16)

    def test_the_signing_tool_publishes_the_logo_and_signs_its_fingerprint(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, 'brand.svg').write_bytes(SVG)
            profile = dict(example(), start_screen={'logo_file': 'brand.svg'})
            Path(d, 'p.json').write_text(json.dumps(profile), encoding='utf-8')
            logo = sign_settings.read_logo(profile, str(Path(d, 'p.json')))
            self.assertEqual(logo[1], 'logo.svg')
            out = sign_settings.make(profile, 7, logo)
            self.assertEqual(out['start_screen']['logo_sha256'], hashlib.sha256(SVG).hexdigest())
            Path(d, 'big.png').write_bytes(b'\x89PNG\r\n\x1a\n' + b'0' * (2 * 1024 * 1024))
            with self.assertRaises(ValueError):
                sign_settings.read_logo(dict(profile, start_screen={'logo_file': 'big.png'}), str(Path(d, 'p.json')))
            Path(d, 'fake.png').write_bytes(b'<html>')
            with self.assertRaises(ValueError):
                sign_settings.read_logo(dict(profile, start_screen={'logo_file': 'fake.png'}), str(Path(d, 'p.json')))

    def test_the_settings_write_the_start_page_and_the_desk_for_the_extension(self):
        s = tcsettings.check({'desk_url': 'https://desk.example.com/', 'start_screen': {'grid': 8, 'seconds': 6}})
        files = tcsettings.files(s)
        config = files['usr/share/thinclient/pages/config.js'][0]
        self.assertIn('"grid": 8', config)
        self.assertIn('"seconds": 6', config)
        # P219: the way back to the Desk carries the thin-client marker, as the kiosk's start address does
        self.assertEqual(json.loads(files['usr/share/thinclient/consent-extension/desk.json'][0]),
                         {'desk': 'https://desk.example.com/?thinclient=1',
                          'own_hosts': ['desk.example.com', 'example.com'], 'offline_hours': 12,
                          'signin_hosts': []})
        # P198 (CONTRACT section 10): our own sites: the Desk's host, allowed_hosts (without "*."), media.hosts
        s = tcsettings.check({'desk_url': 'https://erp.example.com/', 'allowed_hosts': ['*.example.com', 'files.example.org'],
                              'media': {'hosts': ['meet.example.com']}})
        self.assertEqual(json.loads(tcsettings.files(s)['usr/share/thinclient/consent-extension/desk.json'][0])['own_hosts'],
                         ['erp.example.com', 'example.com', 'files.example.org', 'meet.example.com'])
        self.assertEqual(json.loads(tcsettings.files(tcsettings.check({}))['usr/share/thinclient/consent-extension/desk.json'][0]),
                         {'desk': '', 'own_hosts': [], 'offline_hours': 12, 'signin_hosts': []})
        self.assertIn('file:///usr/share/thinclient/pages', tcsettings.chromium_policy(s)['URLAllowlist'])


class Logo(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.root, self.keep = base / 'root', base / 'keep'
        self.keep.mkdir()
        self.svc = load_service({'THINCLIENT_ROOT': str(self.root), 'THINCLIENT_RUN': str(base / 'run')})
        self.pages = self.root / 'usr/share/thinclient/pages'
        self.source = {'url': 'https://settings.example.com/thinclient/settings/settings.json'}
        self.s = tcsettings.check({'start_screen': {'logo': 'logo.svg', 'logo_sha256': hashlib.sha256(SVG).hexdigest()}})

    def tearDown(self):
        self.tmp.cleanup()

    def test_a_matching_logo_is_fetched_from_next_to_the_settings_kept_and_shown(self):
        with mock.patch.object(self.svc, 'fetch_logo', return_value=SVG) as fetch:
            self.assertTrue(self.svc.install_logo(self.source, str(self.keep), self.s))
        fetch.assert_called_once_with('https://settings.example.com/thinclient/settings/logo.svg')
        self.assertEqual((self.pages / 'logo.svg').read_bytes(), SVG)
        self.assertEqual((self.keep / 'logo.svg').read_bytes(), SVG)
        self.assertIn('"logo.svg"', (self.pages / 'logo.js').read_text(encoding='utf-8'))
        # Nothing changed: no kiosk restart, no fetch (the kept copy matches).
        with mock.patch.object(self.svc, 'fetch_logo') as fetch:
            self.assertFalse(self.svc.install_logo(self.source, str(self.keep), self.s))
        fetch.assert_not_called()

    def test_a_logo_that_does_not_match_is_refused_and_the_built_in_one_shows(self):
        with mock.patch.object(self.svc, 'fetch_logo', return_value=b'<svg>something else</svg>'):
            self.svc.install_logo(self.source, str(self.keep), self.s)
        self.assertFalse((self.pages / 'logo.svg').exists())
        self.assertFalse((self.keep / 'logo.svg').exists())
        self.assertIn('"default-logo.svg"', (self.pages / 'logo.js').read_text(encoding='utf-8'))

    def test_without_network_at_start_the_kept_logo_shows(self):
        (self.keep / 'logo.svg').write_bytes(SVG)
        with mock.patch.object(self.svc, 'fetch_logo') as fetch:
            self.svc.install_logo(self.source, str(self.keep), self.s, may_fetch=False)
        fetch.assert_not_called()
        self.assertEqual((self.pages / 'logo.svg').read_bytes(), SVG)


class Image(unittest.TestCase):
    def test_wifi_is_on_by_default(self):
        s = tc.check_profile(example())
        self.assertTrue(s['wifi'])
        self.assertIn('/run/thinclient/wifi-needed', tc.kiosk_launcher(s))

    def test_every_start_opens_the_start_page_which_never_leaves_the_screen_blank(self):
        launcher = tc.kiosk_launcher(tc.check_profile(example()))
        self.assertIn('file:///usr/share/thinclient/pages/start.html', launcher)
        self.assertNotIn('data:text/html', launcher)
        page = (PAGES / 'start.html').read_text(encoding='utf-8')
        for text in ('waiting for its settings', 'Waiting for the network', 'config.js', 'logo.js', 'location.replace(next)'):
            self.assertIn(text, page)

    def test_the_built_in_logo_is_our_brand_file(self):
        """The build sees only this module, so the module keeps a copy; it must stay the brand file."""
        self.assertEqual((PAGES / 'default-logo.svg').read_bytes(), (ROOT / 'branding/unformat/logo.svg').read_bytes())

    def test_the_image_carries_our_logo_and_never_a_clients(self):
        with tempfile.TemporaryDirectory() as d:
            tc.render(tc.check_profile(example()), d, 'v1')
            logo = Path(d, 'rootfs/usr/share/thinclient/pages/default-logo.svg')
            self.assertEqual(logo.read_bytes(), (ROOT / 'branding/unformat/logo.svg').read_bytes())
            self.assertEqual(sorted(p.name for p in logo.parent.iterdir()),
                             ['config.js', 'default-logo.svg', 'lock.html', 'logo.js', 'start.html', 'wifi.js'])

    def test_a_refused_page_goes_back_to_the_desk(self):
        manifest = json.loads((EXTENSION / 'manifest.json').read_text(encoding='utf-8'))
        self.assertIn('webNavigation', manifest['permissions'])
        script = (EXTENSION / 'background.js').read_text(encoding='utf-8')
        self.assertIn('net::ERR_BLOCKED_BY_ADMINISTRATOR', script)
        # in the Desk's own window (P198: a window the Desk opened closes instead; tests/test_thinclient_windows.py)
        self.assertIn("chrome.tabs.update(e.tabId, {url: desk}, () => void chrome.runtime.lastError)", script)

    def test_the_settings_server_serves_the_logo_and_nothing_else_new(self):
        conf = (ROOT / 'integrations/headscale/settings-nginx.conf').read_text(encoding='utf-8')
        self.assertIn(r'(settings\.json|settings\.json\.sig|enrol\.json|enrol\.json\.sig|logo\.svg|logo\.png)$', conf)


class BuiltInLogo(unittest.TestCase):
    """Owner, 10 December 2026: "replace the initial unformat splash image" with the deployment's own. The image built
    from a profile with start_screen.logo_file carries that logo, so a new or rewritten stick shows it from the first
    second. The logo itself stays with the private profile: none is in this repository but ours."""

    def test_the_container_build_mounts_the_logo_next_to_the_profile(self):
        # The first test build stopped at "No such file or directory: '/company-logo.svg'": the container saw only the
        # profile. Only the logo file is added, at the same place next to the container's profile; nothing outside.
        script = (Path(__file__).resolve().parents[1] / 'integrations' / 'thinclient' /
                  'build_in_container.sh').read_text(encoding='utf-8')
        self.assertIn('-v "$profile:/p/profile.json:ro" "${logo_mount[@]}"', script)
        self.assertIn('logo_dst=$(realpath -m "/p/$logo")', script)
        self.assertIn("must stay in or below the profile's folder", script)
        self.assertIn('/module/build.sh --profile /p/profile.json', script)

    def test_the_profile_logo_is_built_in_and_shown_until_a_signed_one(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, 'brand.svg').write_bytes(b'<svg xmlns="http://www.w3.org/2000/svg"></svg>')
            profile = json.loads((MODULE / 'profile.example.json').read_text(encoding='utf-8'))
            profile['start_screen'] = {'logo_file': 'brand.svg'}
            Path(d, 'p.json').write_text(json.dumps(profile), encoding='utf-8')
            out = Path(d, 'out')
            self.assertEqual(tc.main(['render', '--profile', str(Path(d, 'p.json')), '--out', str(out)]), 0)
            pages = out / 'rootfs/usr/share/thinclient/pages'
            self.assertEqual((pages / 'builtin-logo.svg').read_bytes(), Path(d, 'brand.svg').read_bytes())
            self.assertEqual((pages / 'logo.js').read_text(encoding='utf-8'), 'window.TC_LOGO = "builtin-logo.svg";\n')
            self.assertTrue((pages / 'default-logo.svg').exists(), 'ours stays in the image, unused')
            self.assertEqual(tcsettings.builtin_logo(str(pages)), 'builtin-logo.svg')

    def test_without_a_profile_logo_ours_is_the_built_in_one(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d, 'out')
            self.assertEqual(tc.main(['render', '--profile', str(MODULE / 'profile.example.json'), '--out', str(out)]), 0)
            pages = out / 'rootfs/usr/share/thinclient/pages'
            self.assertFalse([p for p in pages.iterdir() if p.name.startswith('builtin-logo')])
            self.assertEqual((pages / 'logo.js').read_text(encoding='utf-8'), 'window.TC_LOGO = "default-logo.svg";\n')
            self.assertEqual(tcsettings.builtin_logo(str(pages)), 'default-logo.svg')

    def test_a_wrong_built_in_logo_stops_the_build(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, 'brand.png').write_bytes(b'<html>')
            profile = json.loads((MODULE / 'profile.example.json').read_text(encoding='utf-8'))
            profile['start_screen'] = {'logo_file': 'brand.png'}
            Path(d, 'p.json').write_text(json.dumps(profile), encoding='utf-8')
            self.assertEqual(tc.main(['render', '--profile', str(Path(d, 'p.json')), '--out', str(Path(d, 'o'))]), 2)

    def test_the_settings_helper_falls_back_to_the_built_in_logo(self):
        text = (MODULE / 'rootfs/usr/local/sbin/thinclient-settings').read_text(encoding='utf-8')
        self.assertIn("tcsettings.logo_script(name or tcsettings.builtin_logo(pages))", text)
        self.assertNotIn("logo_script(name or 'default-logo.svg')", text)


if __name__ == '__main__':
    unittest.main()
