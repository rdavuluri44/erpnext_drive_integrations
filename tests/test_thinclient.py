"""P166: the thin-client profile is checked against its ranges, and the rendered image and boot-server files are
kiosk-only, proxy-DHCP only, and carry no real address or host from the defaults or the example."""
import ipaddress
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
sys.path.insert(0, str(MODULE))
import thinclient as tc  # noqa: E402
import os  # noqa: E402
os.environ.setdefault('TC_WEB_NEVER', str(ROOT / 'tests/fixtures/thinclient_web_never.json'))  # P374: an image needs its never-list

EXAMPLE = json.loads((MODULE / 'profile.example.json').read_text(encoding='utf-8'))
README = (MODULE / 'README.md').read_text(encoding='utf-8')
# Names and addresses that may appear in the module: reserved for documentation (RFC 2606, RFC 5737, RFC 6761),
# loopback, and the public projects the build downloads from.
RESERVED_SUFFIXES = ('example.com', 'example.org', 'example.net', '.example', '.test', '.invalid', '.localhost')
PUBLIC_HOSTS = {'snapshot.debian.org', 'pkgs.tailscale.com', 'deb.debian.org', 'www.debian.org', 'github.com', 'ipxe.org',
                'chromium.googlesource.com', 'example.com',
                # P236: the block list's pinned release (blocklist.py)
                'raw.githubusercontent.com', 'api.github.com',
                # P279: the build VM's pinned Android command-line tools (buildvm/builder-lock.json)
                'dl.google.com',
                # THINCLIENT-24: Debian's packaging repository, named in our tpm2-tss source package (Vcs-Git)
                'salsa.debian.org',
                'www.w3.org',   # the SVG namespace in the built-in logo
                # The Web app's search (owner, 27 December 2026: "lets go with 'a' / when she type gst portal, load
                # the duckduckgo results automatically"): the one search site, in web-extension/background.js
                'duckduckgo.com', 'html.duckduckgo.com'}
DOC_NETS = [ipaddress.IPv4Network(n) for n in ('192.0.2.0/24', '198.51.100.0/24', '203.0.113.0/24', '127.0.0.0/8',
                                                '0.0.0.0/32', '255.255.255.0/24', '1.1.1.1/32')]
IPV4 = re.compile(r'(?<![\d.])(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})(?![\d.])')
URL_HOST = re.compile(r'(?:https?|ipp|tftp)://([A-Za-z0-9.-]+)')


def render(profile=None, version='20261202-test'):
    settings = tc.check_profile(profile if profile is not None else EXAMPLE)
    folder = Path(tempfile.mkdtemp())
    tc.render(settings, folder, version)
    return settings, folder


def texts(folder):
    return {p.relative_to(folder).as_posix(): p.read_text(encoding='utf-8') for p in folder.rglob('*') if p.is_file()}


CIDR = re.compile(r'(?<![\d.])(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})/(\d{1,2})(?![\d.])')


def leaks(text):
    found = []
    # A whole range that is not public (P219: the ranges the Web app's firewall refuses, 10.0.0.0/8 and the like)
    # names no machine.
    ranges = set()
    for ip, bits in CIDR.findall(text):
        try:
            net = ipaddress.IPv4Network(f'{ip}/{bits}')
            if not net.is_global or net.is_multicast:
                ranges.add(ip)
        except ValueError:
            pass
    for ip in IPV4.findall(text):
        if ip in ranges:
            continue
        try:
            addr = ipaddress.IPv4Address(ip)
        except ValueError:
            continue
        if addr.is_multicast:     # P308: a multicast group (LocalSend's 224.0.0.167) names no machine
            continue
        if not any(addr in net for net in DOC_NETS):
            found.append(ip)
    for host in URL_HOST.findall(text):
        host = host.lower()
        if host in PUBLIC_HOSTS or host.endswith(RESERVED_SUFFIXES) or IPV4.fullmatch(host):
            continue
        found.append(host)
    return found


class ProfileChecks(unittest.TestCase):
    def test_defaults_and_example_are_valid(self):
        self.assertEqual(tc.check_profile({})['desk_url'], 'https://desk.example.com/')
        settings = tc.check_profile(EXAMPLE)
        self.assertEqual([p['name'] for p in settings['printers']], ['Office-MFP', 'Office-Laser'])
        self.assertEqual(settings['printers'][0]['path'], '/ipp/print')

    def test_every_default_is_listed_in_the_readme(self):
        for key, value in tc.DEFAULTS.items():
            names = [f'{key}.{k}' for k in value] if isinstance(value, dict) else [key]
            for name in names:
                self.assertIn(f'`{name}`', README, f'{name} is missing from the README settings table')

    def bad(self, **profile):
        with self.assertRaises(tc.ProfileError):
            tc.check_profile(profile)

    def test_ranges_are_enforced(self):
        self.bad(desk_url='http://desk.example.com/')
        self.bad(desk_url='https://user:pw@desk.example.com/')
        self.bad(desk_url='https://desk.example.com/"; rm -rf /')
        self.bad(display_scale=5)
        self.bad(display_scale=True)
        self.bad(printer_retry_seconds=5)
        self.bad(printer_retry_seconds=7200)
        self.bad(compression='lzma')
        self.bad(time_wait_seconds=-1)
        self.bad(time_wait_seconds=121)
        self.bad(timezone='../../etc/passwd')
        self.bad(keyboard_layout='us; reboot')
        self.bad(debian={'suite': 'sid'})
        self.bad(debian={'snapshot': 'latest'})
        self.bad(firmware_packages=['openssh-server'])
        self.bad(extra_packages=['openssh-server'])
        self.bad(extra_packages=['bad name'])
        self.bad(boot={'unknown': 1})
        self.bad(boot={'serial_log': 'yes'})
        self.bad(unknown_setting=1)

    def test_the_network_screen_and_input_drivers_cannot_be_dropped(self):
        for kept in ('kernel/drivers/net/ethernet', 'kernel/drivers/gpu', 'kernel/drivers/usb', 'kernel/drivers'):
            self.bad(drop_module_dirs=[kept])
        self.bad(drop_module_dirs=['../../etc'])
        # Every real graphics driver needs cec (drivers/media/cec) through drm_display_helper.
        self.bad(drop_module_dirs=['kernel/drivers/media'])
        self.bad(drop_module_dirs=['kernel/drivers/media/cec'])
        self.assertNotIn('kernel/drivers/media', tc.check_profile({})['drop_module_dirs'])

    def test_printers_are_checked(self):
        one = {'name': 'Office', 'address': 'printer.example'}
        self.bad(printers=[one, dict(one)])
        self.bad(printers=[{'name': 'x y', 'address': 'printer.example'}])
        self.bad(printers=[{'name': 'Office', 'address': 'not an address'}])
        self.bad(printers=[{'name': 'Office', 'address': 'printer.example', 'path': 'ipp/print'}])
        self.bad(printers=[{'name': 'Office', 'address': 'printer.example', 'description': 'a|b'}])
        self.bad(printers=[one], default_printer='Other')
        self.bad(printers=[dict(one, name=f'P{i}') for i in range(9)])
        self.assertEqual(tc.check_profile({'printers': [one]})['default_printer'], 'Office')

    def test_the_desk_domain_is_the_default_allow_list(self):
        self.assertEqual(tc.check_profile({'desk_url': 'https://desk.example.com/app'})['allowed_hosts'],
                         ['example.com'])
        self.assertEqual(tc.check_profile({'desk_url': 'https://example.com/'})['allowed_hosts'], ['example.com'])


class RenderedFiles(unittest.TestCase):
    def test_nothing_real_leaks_from_the_defaults_or_the_example(self):
        for profile in ({}, EXAMPLE):
            _, folder = render(profile)
            for name, text in texts(folder).items():
                self.assertEqual(leaks(text), [], f'{name} names a real address or host')

    def test_the_module_itself_names_no_real_address_or_host(self):
        for path in MODULE.rglob('*'):
            # Our own Debian packages and their source tarballs (THINCLIENT-24) are binary, pinned by SHA-256
            # (test_own_debs_are_in_the_repository_as_pinned); their text files are scanned.
            if path.is_file() and path.suffix in ('.deb', '.gz', '.xz') and 'packages' in path.relative_to(MODULE).parts:
                continue
            if path.is_file() and path.suffix != '.pyc':
                found = leaks(path.read_text(encoding='utf-8'))
                if path.name == 'builder-lock.json':   # P279: four-part JDK versions (17.0.21.1) are not addresses
                    found = [f for f in found if not IPV4.fullmatch(f)]
                if path.name == 'winvm-firstlogon.ps1':  # OpenSSH.Server~~~~0.0.1.0 is a Windows capability version
                    found = [f for f in found if f != '0.0.1.0']
                if path.name in ('install-thinclient.ps1', 'autounattend.xml.in'):  # Windows XML namespaces are names, not hosts
                    found = [f for f in found if f != 'schemas.microsoft.com']
                self.assertEqual(found, [], f'{path.name} names a real address')

    def test_profile_values_reach_the_image(self):
        profile = dict(EXAMPLE, desk_url='https://desk.example.org/app', keyboard_layout='de(nodeadkeys)',
                       ntp_servers=['time.example'], display_scale=1.25)
        _, folder = render(profile)
        files = texts(folder)
        # Without a settings address (development only) the profile's values are written into the image as the
        # same files the signed settings would write (P194).
        self.assertEqual(files['rootfs/etc/thinclient/desk-url'], 'https://desk.example.org/app' + chr(10))
        self.assertIn('--force-device-scale-factor=1.25', files['rootfs/etc/thinclient/browser-flags'])
        self.assertIn('/etc/thinclient/desk-url', files['rootfs/usr/local/bin/thinclient-browser'])
        self.assertIn('XKB_DEFAULT_VARIANT=nodeadkeys', files['rootfs/etc/thinclient/kiosk.env'])
        self.assertIn('NTP=time.example', files['rootfs/etc/systemd/timesyncd.conf.d/thinclient.conf'])
        printers = files['rootfs/etc/thinclient/printers.conf']
        self.assertIn('Office-MFP|ipp://printer-mfp.example/ipp/print|HP Laser MFP 136w|Office', printers)
        self.assertIn('Office-Laser|ipp://192.0.2.21/ipp/print|', printers)
        self.assertIn('default=Office-MFP', printers)

    def test_the_browser_is_a_locked_kiosk_that_starts_empty(self):
        _, folder = render()
        files = texts(folder)
        launcher = files['rootfs/usr/local/bin/thinclient-browser']
        flags = files['rootfs/etc/thinclient/browser-flags']
        self.assertIn('--kiosk', flags)
        self.assertIn('rm -rf "$profile_dir"', launcher)
        self.assertNotIn('--kiosk-printing', flags)
        policy = json.loads(files['rootfs/etc/chromium/policies/managed/thinclient.json'])
        self.assertEqual(policy['URLBlocklist'][0], '*')
        self.assertIn('example.com', policy['URLAllowlist'])
        self.assertIn('desk.example.com', policy['URLAllowlist'])
        other = tc.chromium_policy(tc.check_profile({'desk_url': 'https://desk.example.org/', 'allowed_hosts': ['sso.example.net']}))
        self.assertEqual(other['URLAllowlist'][:2], ['desk.example.org', 'sso.example.net'], 'the Desk is always allowed')
        self.assertIn('chrome://print', policy['URLAllowlist'])
        # Local Network Access (owner's HP, 10 December 2026): our own sites may call the sign-in gate's private
        # address; no other site may, and no browser page or extension is on the list.
        self.assertEqual(other['LocalNetworkAccessAllowedForUrls'],
                         ['https://[*.]desk.example.org', 'https://[*.]sso.example.net'])
        self.assertIn('https://[*.]desk.example.com', policy['LocalNetworkAccessAllowedForUrls'])
        self.assertFalse([u for u in policy['LocalNetworkAccessAllowedForUrls'] if not u.startswith('https://')])
        by_ip = tc.chromium_policy(tc.check_profile({'desk_url': 'https://desk.example.org/', 'allowed_hosts': ['192.0.2.7']}))
        self.assertIn('https://192.0.2.7', by_ip['LocalNetworkAccessAllowedForUrls'])
        # P193, 11 December 2026: the Desk's frames (the Drive, the DMS) may use the same allowance; only together with
        # the list above, which still names our sites alone.
        self.assertIs(policy['LocalNetworkAccessPermissionsPolicyDefaultEnabled'], True)
        self.assertIs(other['LocalNetworkAccessPermissionsPolicyDefaultEnabled'], True)
        self.assertNotIn('LocalNetworkAccessRestrictionsTemporaryOptOut', policy)
        self.assertEqual(policy['DeveloperToolsAvailability'], 2)
        self.assertFalse(policy['PasswordManagerEnabled'])
        # P194, 11 December 2026: the "no extensions" rule is replaced. Chromium 156 refuses --load-extension under
        # ExtensionInstallBlocklist ["*"], our consent extension included; extensions placed by other programs are
        # refused instead, and the store and the extensions page stay blocked.
        self.assertNotIn('ExtensionInstallBlocklist', policy)
        self.assertIs(policy['BlockExternalExtensions'], True)
        self.assertNotIn('ExtensionAllowedTypes', policy)
        self.assertNotIn('ExtensionDeveloperModeSettings', policy)
        self.assertEqual(policy['ExtensionInstallAllowlist'], ['oeamfjpiepmaannnpmndjggndklooipa'])
        self.assertIn('chrome://extensions', policy['URLBlocklist'])
        self.assertIn('chrome://*', policy['URLBlocklist'])
        kiosk = files['rootfs/etc/systemd/system/thinclient-kiosk.service']
        self.assertIn('User=kiosk', kiosk)
        # P219: sway in place of cage, with our configuration only (no key bindings, no console switch:
        # test_thinclient_sway checks the file).
        self.assertIn('ExecStart=/usr/bin/sway --config /usr/share/thinclient/sway/config', kiosk)
        self.assertNotIn('/usr/bin/cage', kiosk)
        logind = files['rootfs/etc/systemd/logind.conf.d/thinclient.conf']
        self.assertIn('NAutoVTs=0', logind)
        # the kiosk's session takes the programs it started with it when it ends; only the kiosk user
        self.assertIn('KillUserProcesses=yes', logind.splitlines())
        self.assertIn('KillOnlyUsers=kiosk', logind.splitlines())
        self.assertIn('kernel.sysrq = 0', files['rootfs/etc/sysctl.d/90-thinclient.conf'])
        customize = (MODULE / 'customize.sh').read_text(encoding='utf-8')
        for unit in ('getty@.service', 'serial-getty@.service', 'autovt@.service', 'debug-shell.service',
                     'ctrl-alt-del.target'):
            self.assertIn(unit, customize)
        self.assertIn('--shell /usr/sbin/nologin', customize)
        self.assertIn('usermod --lock', customize)

    def test_the_browsers_own_pages_are_blocked_by_scheme_and_by_name(self):
        # P194, 11 December 2026: since Chromium 147 "*" no longer covers the browser's own pages; on Chromium 156
        # Ctrl+H, Ctrl+J, Ctrl+Shift+Delete and Ctrl+Shift+O opened them until each scheme was listed.
        _, folder = render()
        policy = json.loads(texts(folder)['rootfs/etc/chromium/policies/managed/thinclient.json'])
        block, allow = policy['URLBlocklist'], policy['URLAllowlist']
        for scheme in ('chrome://*', 'chrome-untrusted://*', 'devtools://*', 'view-source:*'):
            self.assertIn(scheme, block)
        for page in ('chrome://history', 'chrome://downloads', 'chrome://settings', 'chrome://bookmarks',
                     'chrome://policy', 'chrome://flags', 'chrome://inspect', 'chrome://task-manager'):
            self.assertIn(page, block, 'the shortcuts\' pages are also blocked by name')
        # Printing needs print preview, its preview pane and the PDF viewer: allowed by their exact names, which
        # win over the scheme entries because they are more specific.
        for page in ('chrome://print', 'chrome-untrusted://print', 'chrome-extension://mhjfbmdgcfjbbpaeojofohoefgiehjai'):
            self.assertIn(page, allow)
            self.assertNotIn(page, block)
        self.assertFalse([u for u in allow if u in block])
        self.assertFalse([u for u in allow if u.startswith(('chrome://', 'chrome-untrusted://')) and u.endswith('*')],
                         'no whole internal scheme is ever allowed')
        self.assertFalse([u for u in allow if u.startswith(('devtools:', 'view-source:'))])
        self.assertEqual(policy['DeveloperToolsAvailability'], 2, 'developer tools: never')

    def test_own_debs_are_in_the_repository_as_pinned(self):
        """Our own Debian packages (THINCLIENT-24): every pinned .deb is in its folder with its pinned SHA-256 and in
        the folder's SHA256SUMS, and the pins reach stage 1 through build.env."""
        import hashlib
        import tcbase
        self.assertEqual(tc.OWN_DEBS['tpm2-tss']['version'], '4.1.7-0unformat1~deb13')
        for source, own in tc.OWN_DEBS.items():
            folder = MODULE / own['folder']
            sums = dict(line.split()[::-1] for line in (folder / 'SHA256SUMS').read_text().splitlines() if line)
            self.assertTrue(own['files'], source)
            for name, sha in own['files'].items():
                self.assertIn('_' + own['version'] + '_', name)
                self.assertEqual(hashlib.sha256((folder / name).read_bytes()).hexdigest(), sha, name)
                self.assertEqual(sums.get(name), sha, name)
        _, rendered = render()
        env = tcbase.read_env(rendered / 'build.env')
        self.assertEqual(env['TC_OWN_DEBS_VERSIONS'], 'tpm2-tss=4.1.7-0unformat1~deb13')
        lines = env['TC_OWN_DEBS'].split('\n')
        self.assertEqual(len(lines), len(tc.OWN_DEBS['tpm2-tss']['files']))
        self.assertTrue(all(re.fullmatch(r'[0-9a-f]{64}  packages/tpm2-tss/libtss2-[a-z0-9.-]+_4\.1\.7-0unformat1~deb13_amd64\.deb', x)
                            for x in lines), lines)

    def test_build_env_is_shell_quoted_and_pinned(self):
        _, folder = render()
        env = (folder / 'build.env').read_text(encoding='utf-8')
        self.assertIn('TC_SUITE=trixie', env)
        self.assertIn('snapshot.debian.org/archive/debian/20261201T000000Z trixie main non-free-firmware', env)
        self.assertIn('debian-security/20261201T000000Z trixie-security', env)
        self.assertRegex(env, r"TC_PACKAGES='?[a-z0-9,.+-]*sway[a-z0-9,.+-]*chromium|chromium[a-z0-9,.+-]*sway")
        self.assertNotRegex(env, r"[',]cage[',]")
        self.assertIn('bluez', env)
        for firmware in ('firmware-realtek', 'firmware-iwlwifi', 'firmware-mediatek', 'firmware-atheros',
                         'firmware-misc-nonfree', 'bluez-firmware', 'firmware-brcm80211', 'firmware-intel-graphics',
                         'firmware-amd-graphics'):
            self.assertIn(firmware, env, 'Bluetooth firmware for every common chip (owner, 2 December 2026)')
        self.assertIn('TC_DROP_WIFI_FIRMWARE=no', env)   # Wi-Fi is on by default (7 December 2026)
        _, folder = render({'wifi': False})
        self.assertIn('TC_DROP_WIFI_FIRMWARE=yes', (folder / 'build.env').read_text(encoding='utf-8'))
        _, folder = render({'bluetooth': False})
        self.assertNotRegex((folder / 'build.env').read_text(encoding='utf-8'), r'TC_PACKAGES=\S*(=|,)bluez(,|\n)')

    def test_network_boot_is_retired(self):
        """Network boot was built and tried out, then retired (7 December 2026): the USB stick and the desktop option
        do not need a boot server. An old profile that still carries its keys is accepted; they change nothing."""
        old = dict(EXAMPLE, boot={'server': '192.0.2.10', 'subnet': '192.0.2.0/24', 'http_port': 80, 'firewall': 'none',
                                  'tftp_ports': [50000, 50049], 'allowed_macs': [], 'serial_log': True})
        settings, folder = render(old)
        self.assertTrue(settings['boot']['serial_log'])
        self.assertEqual(sorted(settings['boot']), ['serial_log', 'software_render'])   # P219: the test image's renderer
        self.assertFalse((folder / 'server').exists(), 'no boot-server files are rendered any more')
        args = tc.kernel_args(settings, 'v')
        self.assertIn('live-media-path=/live', args)
        self.assertNotIn('fetch=', args)
        self.assertIn('console=ttyS0', args)
        for name in ('boot.ipxe', 'dnsmasq', 'nginx', 'tftp'):
            self.assertNotIn(name, ' '.join(texts(folder)))

    def test_the_build_refuses_to_drop_what_a_needed_driver_uses(self):
        # The first office PC lost its screen: kernel/drivers/media was dropped and i915 needs media/cec's cec.ko.
        import subprocess
        text = (MODULE / 'customize-base.sh').read_text(encoding='utf-8')   # P303: stage 1, the cached base
        code = text.split("<<'PY'\n", 1)[1].split('\nPY\n', 1)[0]
        folder = Path(tempfile.mkdtemp())
        (folder / 'check.py').write_text(code, encoding='utf-8')
        (folder / 'modules.dep').write_text(
            'kernel/drivers/gpu/drm/i915/i915.ko.xz: kernel/drivers/gpu/drm/display/drm_display_helper.ko.xz '
            'kernel/drivers/media/cec/core/cec.ko.xz\nkernel/drivers/media/cec/core/cec.ko.xz:\n'
            'kernel/sound/core/snd.ko.xz:\nkernel/sound/soc/snd-soc-core.ko.xz: kernel/sound/core/snd.ko.xz\n'
            'kernel/drivers/media/usb/em28xx/em28xx.ko.xz:\n'
            # an orphan: it needs a module in a dropped folder (since 22 December 2026 the default keeps all of sound,
            # sound/soc too, and drops the USB TV tuners)
            'kernel/sound/usb/snd-tuner-orphan.ko.xz: kernel/drivers/media/usb/em28xx/em28xx.ko.xz '
            'kernel/sound/core/snd.ko.xz\n',
            encoding='utf-8')
        orphan = folder / 'kernel' / 'sound' / 'usb' / 'snd-tuner-orphan.ko.xz'
        kept = folder / 'kernel' / 'sound' / 'soc' / 'snd-soc-core.ko.xz'
        kept.parent.mkdir(parents=True)
        kept.write_bytes(b'')
        orphan.parent.mkdir(parents=True)
        orphan.write_bytes(b'')
        run = lambda *drops: subprocess.run([sys.executable, str(folder / 'check.py'), str(folder), *drops],
                                            capture_output=True, text=True)
        refused = run('kernel/drivers/media', 'kernel/sound')
        self.assertEqual(refused.returncode, 1)
        self.assertIn('i915.ko.xz needs kernel/drivers/media/cec/core/cec.ko.xz', refused.stderr)
        self.assertTrue(orphan.exists(), 'nothing is removed when the check refuses')
        self.assertEqual(run(*tc.DEFAULTS['drop_module_dirs']).returncode, 0)
        self.assertFalse(orphan.exists(), 'a module that needs a dropped one goes with it')
        self.assertTrue(kept.exists(), 'the laptop microphones\' sound/soc stays (owner, 22 December 2026)')

    def test_scripts_pin_the_build_container(self):
        for name in ('build_in_container.sh',):
            text = (MODULE / name).read_text(encoding='utf-8')
            self.assertRegex(text, r"IMAGE='debian:trixie-slim@sha256:[0-9a-f]{64}'")


if __name__ == '__main__':
    unittest.main(verbosity=2)
