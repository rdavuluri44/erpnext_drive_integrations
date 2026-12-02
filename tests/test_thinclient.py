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

EXAMPLE = json.loads((MODULE / 'profile.example.json').read_text(encoding='utf-8'))
README = (MODULE / 'README.md').read_text(encoding='utf-8')
# Names and addresses that may appear in the module: reserved for documentation (RFC 2606, RFC 5737, RFC 6761),
# loopback, and the public projects the build downloads from.
RESERVED_SUFFIXES = ('example.com', 'example.org', 'example.net', '.example', '.test', '.invalid', '.localhost')
PUBLIC_HOSTS = {'snapshot.debian.org', 'deb.debian.org', 'www.debian.org', 'github.com', 'ipxe.org',
                'chromium.googlesource.com', 'example.com'}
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


def leaks(text):
    found = []
    for ip in IPV4.findall(text):
        try:
            addr = ipaddress.IPv4Address(ip)
        except ValueError:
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
        self.bad(boot={'subnet': '192.0.2.1/24'})
        self.bad(boot={'subnet': '192.0.2.0/31'})
        self.bad(boot={'http_path': '/thinclient/'})
        self.bad(boot={'retry_seconds': 1})
        self.bad(boot={'allowed_macs': ['not-a-mac']})
        self.bad(boot={'unknown': 1})
        self.bad(boot={'http_port': 443})
        self.bad(boot={'http_port': 70000})
        self.bad(boot={'firewall': 'ufw'})
        self.bad(boot={'menu_seconds': 31})
        self.bad(boot={'tftp_ports': [60000, 50000]})
        self.bad(boot={'tftp_ports': [1000, 1010]})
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
            if path.is_file() and path.suffix != '.pyc':
                self.assertEqual(leaks(path.read_text(encoding='utf-8')), [], f'{path.name} names a real address')

    def test_profile_values_reach_the_image(self):
        profile = dict(EXAMPLE, desk_url='https://desk.example.org/app', keyboard_layout='de(nodeadkeys)',
                       ntp_servers=['time.example'], display_scale=1.25)
        _, folder = render(profile)
        files = texts(folder)
        self.assertIn('https://desk.example.org/app', files['rootfs/usr/local/bin/thinclient-browser'])
        self.assertIn('--force-device-scale-factor=1.25', files['rootfs/usr/local/bin/thinclient-browser'])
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
        self.assertIn('--kiosk', launcher)
        self.assertIn('rm -rf "$profile_dir"', launcher)
        self.assertNotIn('--kiosk-printing', launcher)
        policy = json.loads(files['rootfs/etc/chromium/policies/managed/thinclient.json'])
        self.assertEqual(policy['URLBlocklist'], ['*'])
        self.assertIn('example.com', policy['URLAllowlist'])
        self.assertIn('desk.example.com', policy['URLAllowlist'])
        other = tc.chromium_policy(tc.check_profile({'desk_url': 'https://desk.example.org/', 'allowed_hosts': ['sso.example.net']}))
        self.assertEqual(other['URLAllowlist'][:2], ['desk.example.org', 'sso.example.net'], 'the Desk is always allowed')
        self.assertIn('chrome://print', policy['URLAllowlist'])
        self.assertEqual(policy['DeveloperToolsAvailability'], 2)
        self.assertFalse(policy['PasswordManagerEnabled'])
        self.assertEqual(policy['ExtensionInstallBlocklist'], ['*'])
        kiosk = files['rootfs/etc/systemd/system/thinclient-kiosk.service']
        self.assertIn('User=kiosk', kiosk)
        self.assertIn('ExecStart=/usr/bin/cage -d -- /usr/local/bin/thinclient-browser', kiosk)
        self.assertNotRegex(kiosk, r'cage[^\n]* -s\b', 'cage -s would allow switching to a console')
        self.assertIn('NAutoVTs=0', files['rootfs/etc/systemd/logind.conf.d/thinclient.conf'])
        self.assertIn('kernel.sysrq = 0', files['rootfs/etc/sysctl.d/90-thinclient.conf'])
        customize = (MODULE / 'customize.sh').read_text(encoding='utf-8')
        for unit in ('getty@.service', 'serial-getty@.service', 'autovt@.service', 'debug-shell.service',
                     'ctrl-alt-del.target'):
            self.assertIn(unit, customize)
        self.assertIn('--shell /usr/sbin/nologin', customize)
        self.assertIn('usermod --lock', customize)

    def test_dnsmasq_is_proxy_dhcp_only(self):
        for profile in (EXAMPLE, dict(EXAMPLE, boot={'allowed_macs': ['52:54:00:12:34:56'], 'interface': 'eth0',
                                                      'dnsmasq_tftp': False})):
            _, folder = render(profile)
            conf = (folder / 'server' / 'dnsmasq-thinclient.conf').read_text(encoding='utf-8')
            lines = [ln for ln in conf.splitlines() if ln and not ln.startswith('#')]
            ranges = [ln for ln in lines if ln.startswith('dhcp-range=')]
            self.assertEqual(len(ranges), 1)
            self.assertRegex(ranges[0], r'^dhcp-range=[\d.]+,proxy,[\d.]+$')
            for forbidden in ('dhcp-authoritative', 'dhcp-option', 'dhcp-boot'):
                self.assertFalse([ln for ln in lines if ln.startswith(forbidden)], forbidden)
            self.assertIn('port=0', lines)
            self.assertIn('pxe-service=tag:!ipxe,x86PC,"Thin client",undionly.kpxe',
                          conf.replace('tag:thinclient,', ''))
            self.assertIn('/thinclient/boot.ipxe', conf)
        self.assertIn('dhcp-host=52:54:00:12:34:56,set:thinclient', conf)
        self.assertNotIn('enable-tftp', conf)
        self.assertIn('interface=eth0', conf)

    def test_tftp_serves_only_the_boot_loaders_and_http_only_the_office(self):
        _, folder = render()
        conf = (folder / 'server' / 'dnsmasq-thinclient.conf').read_text(encoding='utf-8')
        self.assertIn('tftp-root=/srv/thinclient/tftp', conf)
        nginx = (folder / 'server' / 'nginx-thinclient.conf').read_text(encoding='utf-8')
        self.assertIn('allow 192.0.2.0/24;', nginx)
        self.assertIn('deny all;', nginx)
        self.assertIn('autoindex off;', nginx)

    def test_own_nginx_and_firewall_on_a_shared_host(self):
        profile = dict(EXAMPLE, boot={'server': '192.0.2.10', 'subnet': '192.0.2.0/24', 'interface': 'eth0',
                                      'http_port': 8090, 'firewall': 'iptables'})
        settings, folder = render(profile, version='v1')
        server = folder / 'server'
        nginx = (server / 'thinclient-http.conf').read_text(encoding='utf-8')
        self.assertIn('listen 192.0.2.10:8090;', nginx)
        self.assertIn('allow 192.0.2.0/24;', nginx)
        self.assertIn('pid /run/thinclient-http.pid;', nginx)
        self.assertIn('fetch=http://192.0.2.10:8090/thinclient/v1/filesystem.squashfs',
                      (server / 'http' / 'v1' / 'boot.ipxe').read_text(encoding='utf-8'))
        self.assertIn('http://192.0.2.10:8090/thinclient/boot.ipxe',
                      (server / 'dnsmasq-thinclient.conf').read_text(encoding='utf-8'))
        firewall = (server / 'thinclient-firewall').read_text(encoding='utf-8')
        self.assertIn('-i eth0 -p udp --dport 67 -j ACCEPT', firewall)
        self.assertIn('-i eth0 -s 192.0.2.0/24 -p tcp --dport 8090 -j ACCEPT', firewall)
        self.assertNotIn('iptables -P', firewall, 'never changes the host policy')
        self.assertNotIn('{{', firewall)
        for name, service in (('thinclient-dnsmasq.service', 'dnsmasq'), ('thinclient-http.service', 'http')):
            text = (server / name).read_text(encoding='utf-8')
            self.assertIn(f'ExecStartPre=/etc/thinclient/thinclient-firewall open {service}', text)
            self.assertIn(f'ExecStopPost=/etc/thinclient/thinclient-firewall close {service}', text)
        _, plain = render(EXAMPLE)
        self.assertFalse((plain / 'server' / 'thinclient-firewall').exists())
        self.assertNotIn('thinclient-firewall', (plain / 'server' / 'thinclient-http.service').read_text(encoding='utf-8'))
        self.assertIn('tftp-port-range=50000,50049', (plain / 'server' / 'dnsmasq-thinclient.conf').read_text(encoding='utf-8'))
        self.assertIn('-s 192.0.2.0/24 -p udp --dport 50000:50049 -j ACCEPT', firewall)

    def test_ipxe_script_points_at_its_own_version(self):
        settings, folder = render(dict(EXAMPLE, boot={'server': '192.0.2.10', 'subnet': '192.0.2.0/24',
                                                       'serial_log': False}), version='20261202-abc1234')
        script = (folder / 'server' / 'http' / '20261202-abc1234' / 'boot.ipxe').read_text(encoding='utf-8')
        self.assertTrue(script.startswith('#!ipxe'))
        self.assertIn('set base http://192.0.2.10/thinclient/20261202-abc1234', script)
        self.assertIn('boot=live fetch=http://192.0.2.10/thinclient/20261202-abc1234/filesystem.squashfs', script)
        self.assertNotIn('console=ttyS0', script)
        self.assertIn('item messages Thin client (show messages)', script)
        self.assertIn('choose --default normal --timeout 3000 target', script)
        normal = [ln for ln in script.splitlines() if ln.startswith('set args ')]
        self.assertEqual(len(normal), 2)
        self.assertIn(' quiet ', normal[0] + ' ')
        self.assertNotIn('quiet', normal[1])
        self.assertIn('systemd.show_status=1', normal[1])
        self.assertIn('systemd.journald.forward_to_console=1', normal[1])
        _, plain = render(dict(EXAMPLE, boot={'server': '192.0.2.10', 'subnet': '192.0.2.0/24', 'menu_seconds': 0}),
                          version='v2')
        self.assertNotIn('choose', (plain / 'server' / 'http' / 'v2' / 'boot.ipxe').read_text(encoding='utf-8'))
        self.assertNotIn('{{', script)
        with self.assertRaises(tc.ProfileError):
            tc.render(settings, Path(tempfile.mkdtemp()), '../escape')

    def test_build_env_is_shell_quoted_and_pinned(self):
        _, folder = render()
        env = (folder / 'build.env').read_text(encoding='utf-8')
        self.assertIn('TC_SUITE=trixie', env)
        self.assertIn('snapshot.debian.org/archive/debian/20261201T000000Z trixie main non-free-firmware', env)
        self.assertIn('debian-security/20261201T000000Z trixie-security', env)
        self.assertRegex(env, r"TC_PACKAGES='?[a-z0-9,.+-]*chromium[a-z0-9,.+-]*cage|cage[a-z0-9,.+-]*chromium")
        self.assertIn('bluez', env)
        for firmware in ('firmware-realtek', 'firmware-iwlwifi', 'firmware-mediatek', 'firmware-atheros',
                         'firmware-misc-nonfree', 'bluez-firmware', 'firmware-intel-graphics', 'firmware-amd-graphics'):
            self.assertIn(firmware, env, 'Bluetooth firmware for every common chip (owner, 2 December 2026)')
        self.assertIn('TC_DROP_WIFI_FIRMWARE=yes', env)
        _, folder = render({'bluetooth': False})
        self.assertNotRegex((folder / 'build.env').read_text(encoding='utf-8'), r'TC_PACKAGES=\S*(=|,)bluez(,|\n)')

    def test_boot_server_scripts_stay_in_their_lane(self):
        install = (MODULE / 'install_boot_server.sh').read_text(encoding='utf-8')
        remove = (MODULE / 'remove_boot_server.sh').read_text(encoding='utf-8')
        self.assertIn('install -y --no-install-recommends dnsmasq-base', install)
        self.assertNotRegex(install, r'apt-get[^\n]* dnsmasq(\s|$)', 'never the dnsmasq package with its own service')
        for text in (install, remove):
            self.assertNotIn('iptables -P', text)
            self.assertNotRegex(text, r'apt-get[^\n]*autoremove')
            self.assertNotIn('netfilter-persistent', text)
        self.assertIn('sha256sum -c', install)
        self.assertIn('mv -T', install)

    def test_the_build_refuses_to_drop_what_a_needed_driver_uses(self):
        # The first office PC lost its screen: kernel/drivers/media was dropped and i915 needs media/cec's cec.ko.
        import subprocess
        text = (MODULE / 'customize.sh').read_text(encoding='utf-8')
        code = text.split("<<'PY'\n", 1)[1].split('\nPY\n', 1)[0]
        folder = Path(tempfile.mkdtemp())
        (folder / 'check.py').write_text(code, encoding='utf-8')
        (folder / 'modules.dep').write_text(
            'kernel/drivers/gpu/drm/i915/i915.ko.xz: kernel/drivers/gpu/drm/display/drm_display_helper.ko.xz '
            'kernel/drivers/media/cec/core/cec.ko.xz\nkernel/drivers/media/cec/core/cec.ko.xz:\n'
            'kernel/sound/core/snd.ko.xz:\nkernel/drivers/hid/hid-prodikeys.ko.xz: kernel/sound/core/snd.ko.xz\n',
            encoding='utf-8')
        orphan = folder / 'kernel' / 'drivers' / 'hid' / 'hid-prodikeys.ko.xz'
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

    def test_scripts_pin_the_build_container(self):
        for name in ('build_in_container.sh', 'qemu_netboot_test.sh'):
            text = (MODULE / name).read_text(encoding='utf-8')
            self.assertRegex(text, r"IMAGE='debian:trixie-slim@sha256:[0-9a-f]{64}'")


if __name__ == '__main__':
    unittest.main(verbosity=2)
