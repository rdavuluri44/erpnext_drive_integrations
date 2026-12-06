#!/usr/bin/env python3
"""Diskless thin clients (P166): check a deployment profile and render the image and boot-server files from it.

    python3 thinclient.py check  --profile PROFILE.json
    python3 thinclient.py render --profile PROFILE.json --out DIR [--version VERSION]

`render` writes three things into DIR:
  rootfs/     files copied over the Debian system before it is packed (kiosk, browser policy, printers, network)
  server/     the boot server's files: boot.ipxe (inside the version folder), dnsmasq and nginx snippets
  build.env   the shell variables build.sh reads (suite, mirrors, packages, compression); values are shell-quoted

Every setting has a default (DEFAULTS) and a checked range (check_profile). Addresses and the Desk address come
from the private profile only; the defaults and the example use reserved names (example.com, .example, 192.0.2.x).
"""
import argparse
import copy
import ipaddress
import json
import re
import shlex
import sys
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
TEMPLATES = HERE / 'templates'
STATIC = HERE / 'rootfs'

# One place for every default (owner's rule: every setting has a default and limits).
DEFAULTS = {
    'desk_url': 'https://desk.example.com/',
    'allowed_hosts': [],            # empty: the Desk's domain and its subdomains
    'language': 'en-US',
    'timezone': 'UTC',
    'keyboard_layout': 'us',
    'ntp_servers': [],              # empty: Debian's pool
    'display_scale': 1.0,
    'silent_printing': False,
    'bluetooth': True,
    'printers': [],
    'default_printer': '',          # empty: the first printer
    'printer_retry_seconds': 60,
    'time_wait_seconds': 15,        # how long the kiosk waits for the network clock (0: not at all)
    'debian': {
        'suite': 'trixie',
        'snapshot': '20261201T000000Z',
        'mirror_base': 'https://snapshot.debian.org/archive',
    },
    # Bluetooth for phone sign-in on USB and built-in adapters (owner, 2 December 2026: "add firmware for all common
    # chips, intel mediatek broadcom"): Realtek, Intel, MediaTek, Qualcomm/Atheros and the Broadcom chips Debian has.
    'firmware_packages': ['firmware-realtek', 'firmware-iwlwifi', 'firmware-mediatek', 'firmware-atheros',
                          'firmware-misc-nonfree', 'bluez-firmware',
                          # The screen: Intel's display and power firmware, and AMD's, without which amdgpu and
                          # radeon cards show nothing (first office PC, 2 December 2026).
                          'firmware-intel-graphics', 'firmware-amd-graphics'],
    'extra_packages': [],
    'compression': 'xz',
    # Never all of kernel/drivers/media: every real graphics driver needs its cec module (through
    # drm_display_helper); dropping it left the first office PC without a screen (2 December 2026).
    'drop_module_dirs': ['kernel/sound', 'kernel/drivers/media/usb', 'kernel/drivers/media/pci',
                         'kernel/drivers/media/dvb-frontends', 'kernel/drivers/media/tuners',
                         'kernel/drivers/media/radio', 'kernel/drivers/media/test-drivers',
                         'kernel/drivers/infiniband', 'kernel/drivers/net/wireless', 'kernel/drivers/isdn',
                         'kernel/drivers/staging'],
    'boot': {
        'server': '192.0.2.10',
        'subnet': '192.0.2.0/24',
        'http_path': '/thinclient',
        'http_root': '/srv/thinclient/http',
        'tftp_root': '/srv/thinclient/tftp',
        'dnsmasq_tftp': True,
        'interface': '',
        'allowed_macs': [],         # empty: any machine that asks for a network boot
        'retry_seconds': 30,
        'menu_seconds': 3,          # the boot menu's wait before the normal entry (0: no menu)
        'http_port': 80,
        'firewall': 'none',         # 'iptables': the boot services open their own ports while they run
        'tftp_ports': [50000, 50049],   # the ports TFTP transfers answer from (after the request on port 69)
        'serial_log': False,
    },
}

# The packages every image has (fixed: what the thin client is). The profile can only add firmware and a short
# list of extras.
CORE_PACKAGES = [
    'linux-image-amd64', 'live-boot', 'initramfs-tools', 'busybox', 'wget', 'tzdata',
    'systemd-sysv', 'systemd-resolved', 'systemd-timesyncd', 'udev', 'dbus', 'libpam-systemd',
    'ca-certificates', 'cage', 'chromium', 'libegl-mesa0', 'libgl1-mesa-dri', 'xkb-data',
    'fonts-dejavu-core', 'fonts-liberation',
    'cups', 'cups-client', 'cups-filters', 'zstd',
    'python3',   # the download helper (P190)
]
BLUETOOTH_PACKAGES = ['bluez']
FIRMWARE_ALLOWED = {'firmware-realtek', 'bluez-firmware', 'intel-microcode', 'amd64-microcode', 'firmware-atheros', 'firmware-iwlwifi', 'firmware-misc-nonfree',
                    'firmware-intel-misc', 'firmware-mediatek', 'firmware-brcm80211', 'firmware-amd-graphics',
                    'firmware-intel-graphics', 'firmware-bnx2', 'firmware-netxen'}
SUITES = {'trixie': {'security': 'trixie-security', 'updates': 'trixie-updates'}}
COMPRESSION = {'xz': '-comp xz -Xbcj x86 -b 1M', 'zstd': '-comp zstd -Xcompression-level 19 -b 1M',
               'gzip': '-comp gzip -b 1M'}

LIMITS = {
    'allowed_hosts': (0, 50), 'ntp_servers': (0, 4), 'printers': (0, 8), 'printer_retry_seconds': (15, 3600),
    'time_wait_seconds': (0, 120), 'display_scale': (0.5, 3.0), 'firmware_packages': (0, 16), 'extra_packages': (0, 20),
    'allowed_macs': (0, 500), 'retry_seconds': (5, 600), 'drop_module_dirs': (0, 20),
}

HOST = re.compile(r'^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)*$')
HOST_PATTERN = re.compile(r'^(\*\.)?' + HOST.pattern[1:])
PRINTER_NAME = re.compile(r'^[A-Za-z][A-Za-z0-9_-]{0,31}$')
PACKAGE = re.compile(r'^[a-z0-9][a-z0-9+.-]{1,62}$')
MAC = re.compile(r'^([0-9a-f]{2}:){5}[0-9a-f]{2}$')
SNAPSHOT = re.compile(r'^\d{8}T\d{6}Z$')
LANGUAGE = re.compile(r'^[a-z]{2,3}(-[A-Z]{2})?$')
TIMEZONE = re.compile(r'^(UTC|[A-Z][A-Za-z_]+(/[A-Z][A-Za-z0-9_+-]+){1,2})$')
LAYOUT = re.compile(r'^[a-z]{2,8}(\([a-z0-9_-]{1,20}\))?$')
PATH = re.compile(r'^/[A-Za-z0-9._/-]{1,120}$')
MODULE_DIR = re.compile(r'^kernel/(sound|drivers/[a-z0-9_/-]+|net/[a-z0-9_/-]+)$')
VERSION = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$')
RESERVED_PORTS = {22, 53, 67, 68, 69, 443, 4011}
FIREWALLS = ('none', 'iptables')
KEEP_MODULE_DIRS = ('kernel/drivers/net/ethernet', 'kernel/drivers/gpu', 'kernel/drivers/hid', 'kernel/drivers/usb',
                    'kernel/drivers/bluetooth', 'kernel/net/bluetooth', 'kernel/drivers/media/cec',
                    'kernel/drivers/media/rc', 'kernel/drivers/media/mc', 'kernel/drivers/video',
                    'kernel/drivers/acpi', 'kernel/drivers/platform', 'kernel/drivers/i2c')


class ProfileError(ValueError):
    pass


def merged(profile):
    """The profile over the defaults (one level deep for the debian and boot groups)."""
    out = copy.deepcopy(DEFAULTS)
    unknown = set(profile) - set(DEFAULTS) - {'_comment'}
    if unknown:
        raise ProfileError('unknown settings: ' + ', '.join(sorted(unknown)))
    for key, value in profile.items():
        if key == '_comment':
            continue
        if key in ('debian', 'boot'):
            if not isinstance(value, dict):
                raise ProfileError(key + ' must be an object')
            extra = set(value) - set(DEFAULTS[key])
            if extra:
                raise ProfileError(f'unknown {key} settings: ' + ', '.join(sorted(extra)))
            out[key].update(value)
        else:
            out[key] = value
    return out


def _host_ok(text):
    """A host name or an IPv4 address."""
    if not isinstance(text, str):
        return False
    try:
        ipaddress.IPv4Address(text)
        return True
    except ValueError:
        return bool(HOST.match(text.lower())) and not text.replace('.', '').isdigit()


def _count(errors, name, value, kind=list):
    if not isinstance(value, kind):
        errors.append(f'{name} must be a {kind.__name__}')
        return False
    low, high = LIMITS[name]
    if not low <= len(value) <= high:
        errors.append(f'{name}: {low} to {high} entries')
        return False
    return True


def check_profile(profile):
    """Return the complete settings, or raise ProfileError listing every problem."""
    s = merged(profile)
    errors = []

    desk = urlsplit(s['desk_url']) if isinstance(s['desk_url'], str) else None
    if not desk or desk.scheme != 'https' or not desk.hostname or not _host_ok(desk.hostname) or desk.username \
            or desk.password or any(c in s['desk_url'] for c in ' "\'\\<>`$'):
        errors.append('desk_url must be a plain https:// address')
    if _count(errors, 'allowed_hosts', s['allowed_hosts']):
        for h in s['allowed_hosts']:
            if not isinstance(h, str) or not HOST_PATTERN.match(h.lower()):
                errors.append(f'allowed_hosts: {h!r} is not a host name (a leading "*." is allowed)')
    if not isinstance(s['language'], str) or not LANGUAGE.match(s['language']):
        errors.append('language must look like en-US')
    if not isinstance(s['timezone'], str) or not TIMEZONE.match(s['timezone']):
        errors.append('timezone must be UTC or Area/City')
    if not isinstance(s['keyboard_layout'], str) or not LAYOUT.match(s['keyboard_layout']):
        errors.append('keyboard_layout must be an XKB layout such as us or de(nodeadkeys)')
    if _count(errors, 'ntp_servers', s['ntp_servers']):
        for h in s['ntp_servers']:
            if not _host_ok(h):
                errors.append(f'ntp_servers: {h!r} is not a host name or IPv4 address')
    scale = s['display_scale']
    if isinstance(scale, bool) or not isinstance(scale, (int, float)) or not \
            LIMITS['display_scale'][0] <= scale <= LIMITS['display_scale'][1]:
        errors.append('display_scale: 0.5 to 3.0')
    for flag in ('silent_printing', 'bluetooth'):
        if not isinstance(s[flag], bool):
            errors.append(flag + ' must be true or false')

    names = []
    if _count(errors, 'printers', s['printers']):
        for i, p in enumerate(s['printers']):
            if not isinstance(p, dict):
                errors.append(f'printers[{i}] must be an object')
                continue
            extra = set(p) - {'name', 'address', 'path', 'description', 'location'}
            if extra:
                errors.append(f'printers[{i}]: unknown keys ' + ', '.join(sorted(extra)))
            name = p.get('name')
            if not isinstance(name, str) or not PRINTER_NAME.match(name):
                errors.append(f'printers[{i}].name: a letter, then letters, digits, - or _ (up to 32)')
            elif name in names:
                errors.append(f'printers[{i}].name: {name} is used twice')
            else:
                names.append(name)
            if not _host_ok(p.get('address')):
                errors.append(f'printers[{i}].address must be a host name or IPv4 address')
            p.setdefault('path', '/ipp/print')
            if not isinstance(p['path'], str) or not PATH.match(p['path']):
                errors.append(f'printers[{i}].path must start with / (default /ipp/print)')
            for text in ('description', 'location'):
                p.setdefault(text, '')
                if not isinstance(p[text], str) or len(p[text]) > 80 or re.search(r'[^\w .,()/-]', p[text]):
                    errors.append(f'printers[{i}].{text}: up to 80 letters, digits, spaces and .,()/-')
    if s['default_printer'] and s['default_printer'] not in names:
        errors.append('default_printer must be the name of one of the printers')
    retry = s['printer_retry_seconds']
    if isinstance(retry, bool) or not isinstance(retry, int) or not \
            LIMITS['printer_retry_seconds'][0] <= retry <= LIMITS['printer_retry_seconds'][1]:
        errors.append('printer_retry_seconds: 15 to 3600')
    wait = s['time_wait_seconds']
    if isinstance(wait, bool) or not isinstance(wait, int) or not \
            LIMITS['time_wait_seconds'][0] <= wait <= LIMITS['time_wait_seconds'][1]:
        errors.append('time_wait_seconds: 0 to 120')

    deb = s['debian']
    if deb['suite'] not in SUITES:
        errors.append('debian.suite: one of ' + ', '.join(SUITES))
    if deb['snapshot'] != '' and (not isinstance(deb['snapshot'], str) or not SNAPSHOT.match(deb['snapshot'])):
        errors.append('debian.snapshot: a snapshot.debian.org time such as 20261201T000000Z, or "" for the live mirror')
    base = urlsplit(deb['mirror_base']) if isinstance(deb['mirror_base'], str) else None
    if not base or base.scheme not in ('http', 'https') or not base.hostname or base.query or base.username:
        errors.append('debian.mirror_base must be an http(s) address')
    if _count(errors, 'firmware_packages', s['firmware_packages']):
        for f in s['firmware_packages']:
            if f not in FIRMWARE_ALLOWED:
                errors.append(f'firmware_packages: {f!r} is not one of ' + ', '.join(sorted(FIRMWARE_ALLOWED)))
    if _count(errors, 'extra_packages', s['extra_packages']):
        for pkg in s['extra_packages']:
            if not isinstance(pkg, str) or not PACKAGE.match(pkg):
                errors.append(f'extra_packages: {pkg!r} is not a Debian package name')
            elif pkg in ('openssh-server', 'xterm', 'foot', 'getty', 'sudo', 'dropbear'):
                errors.append(f'extra_packages: {pkg} would give a way into the machine; not allowed')
    if s['compression'] not in COMPRESSION:
        errors.append('compression: one of ' + ', '.join(COMPRESSION))
    if _count(errors, 'drop_module_dirs', s['drop_module_dirs']):
        for d in s['drop_module_dirs']:
            if not isinstance(d, str) or not MODULE_DIR.match(d) or '..' in d:
                errors.append(f'drop_module_dirs: {d!r} must be kernel/sound, kernel/drivers/... or kernel/net/...')
            elif any(d == k or d.startswith(k + '/') or k.startswith(d + '/') for k in KEEP_MODULE_DIRS):
                errors.append(f'drop_module_dirs: {d} holds drivers the thin client needs (network, screen, '
                              'keyboard, USB, Bluetooth)')

    boot = s['boot']
    if not _host_ok(boot['server']):
        errors.append('boot.server must be a host name or IPv4 address')
    try:
        net = ipaddress.IPv4Network(boot['subnet'], strict=True)
        if net.prefixlen < 8 or net.prefixlen > 30:
            errors.append('boot.subnet: a prefix from /8 to /30')
    except (ValueError, TypeError):
        errors.append('boot.subnet must be a network such as 192.0.2.0/24')
    for key in ('http_path', 'http_root', 'tftp_root'):
        if not isinstance(boot[key], str) or not PATH.match(boot[key]) or '..' in boot[key] or boot[key].endswith('/'):
            errors.append(f'boot.{key} must be an absolute path without a trailing /')
    if not isinstance(boot['dnsmasq_tftp'], bool) or not isinstance(boot['serial_log'], bool):
        errors.append('boot.dnsmasq_tftp and boot.serial_log must be true or false')
    if boot['interface'] and (not isinstance(boot['interface'], str) or not re.match(r'^[a-z][a-z0-9._-]{0,14}$',
                                                                                     boot['interface'])):
        errors.append('boot.interface must be a network interface name, or "" for every interface')
    if _count(errors, 'allowed_macs', boot['allowed_macs']):
        for m in boot['allowed_macs']:
            if not isinstance(m, str) or not MAC.match(m.lower()):
                errors.append(f'boot.allowed_macs: {m!r} is not a MAC address such as 52:54:00:12:34:56')
    retry = boot['retry_seconds']
    if isinstance(retry, bool) or not isinstance(retry, int) or not 5 <= retry <= 600:
        errors.append('boot.retry_seconds: 5 to 600')
    menu = boot['menu_seconds']
    if isinstance(menu, bool) or not isinstance(menu, int) or not 0 <= menu <= 30:
        errors.append('boot.menu_seconds: 0 to 30')
    port = boot['http_port']
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535 or port in RESERVED_PORTS:
        errors.append('boot.http_port: 1 to 65535, not ' + ', '.join(str(p) for p in sorted(RESERVED_PORTS)))
    ports = boot['tftp_ports']
    if not (isinstance(ports, list) and len(ports) == 2 and all(isinstance(p, int) and not isinstance(p, bool)
                                                                 for p in ports)
            and 1024 <= ports[0] <= ports[1] <= 65535 and ports[1] - ports[0] < 1000):
        errors.append('boot.tftp_ports: [first, last], 1024 to 65535, at most 1000 ports')
    if boot['firewall'] not in FIREWALLS:
        errors.append('boot.firewall: one of ' + ', '.join(FIREWALLS))

    if errors:
        raise ProfileError('the thin-client profile has problems:\n  ' + '\n  '.join(errors))
    if not s['allowed_hosts']:
        host = desk.hostname.lower()
        parts = host.split('.')
        s['allowed_hosts'] = [host if len(parts) <= 2 or _is_ip(host) else '.'.join(parts[1:])]
    s['default_printer'] = s['default_printer'] or (names[0] if names else '')
    return s


def _is_ip(text):
    try:
        ipaddress.IPv4Address(text)
        return True
    except ValueError:
        return False


def fill(template_text, values):
    """Replace {{name}} markers; every marker must be known and none may remain."""
    def one(match):
        key = match.group(1)
        if key not in values:
            raise KeyError('template marker without a value: ' + key)
        return str(values[key])
    out = re.sub(r'\{\{([a-z_]+)\}\}', one, template_text)
    if '{{' in out or '}}' in out:
        raise ValueError('a template marker was left unfilled')
    return out


def http_base(s):
    port = s['boot']['http_port']
    return f"http://{s['boot']['server']}{'' if port == 80 else ':' + str(port)}{s['boot']['http_path']}"


def kernel_args(s, version, messages=False):
    """The kernel command line. messages=True is the "show messages" entry: no quiet, systemd's status lines, and
    every log line (the kiosk's own errors too) on the screen; it never opens a login."""
    args = ['boot=live', f"fetch={http_base(s)}/{version}/filesystem.squashfs", 'components', 'sysrq_always_enabled=0',
            'nosplash']
    if messages:
        args += ['loglevel=6', 'systemd.show_status=1', 'systemd.journald.forward_to_console=1']
    else:
        args += ['quiet', 'loglevel=3', 'vt.global_cursor_default=0']
    if s['boot']['serial_log']:
        args += ['console=tty0', 'console=ttyS0,115200n8']
        if not messages:
            args.append('systemd.journald.forward_to_console=1')
    return ' '.join(args)


def chromium_flags(s):
    flags = ['--kiosk', '--no-first-run', '--no-default-browser-check', '--noerrdialogs',
             '--disable-session-crashed-bubble', '--disable-features=Translate,MediaRouter',
             '--ozone-platform=wayland', '--password-store=basic',
             f"--lang={s['language']}", f"--force-device-scale-factor={s['display_scale']}"]
    if s['silent_printing']:
        flags.append('--kiosk-printing')
    return flags


def chromium_policy(s):
    allow = []
    # The Desk itself is always allowed, whatever the profile's list says.
    for h in [urlsplit(s['desk_url']).hostname] + s['allowed_hosts']:
        h = h[2:] if h.startswith('*.') else h
        if h not in allow:
            allow.append(h)
    # Print preview and the PDF viewer are browser pages; blocking them breaks printing.
    allow += ['chrome://print', 'chrome-extension://mhjfbmdgcfjbbpaeojofohoefgiehjai', 'about:blank']
    return {
        'URLBlocklist': ['*'],
        'URLAllowlist': allow,
        'DeveloperToolsAvailability': 2,
        'BrowserSignin': 0,
        'SyncDisabled': True,
        'PasswordManagerEnabled': False,
        'AutofillAddressEnabled': False,
        'AutofillCreditCardEnabled': False,
        'BrowserAddPersonEnabled': False,
        'BrowserGuestModeEnabled': False,
        'IncognitoModeAvailability': 1,
        'DefaultBrowserSettingEnabled': False,
        'MetricsReportingEnabled': False,
        'TranslateEnabled': False,
        'BookmarkBarEnabled': False,
        'TaskManagerEndProcessEnabled': False,
        'PrintingEnabled': True,
        'HomepageLocation': s['desk_url'],
        'RestoreOnStartup': 4,
        'RestoreOnStartupURLs': [s['desk_url']],
        'ExtensionInstallBlocklist': ['*'],
        # P190: no login box from the browser. The mail server answers its session request with a 401 for a person
        # without a mailbox, and Chromium turned that into a username and password box over the page (5 December).
        # Our sign-in is by tokens, never by Basic authentication.
        'AuthSchemes': 'negotiate',
        # Downloads go to a folder in memory; the download helper lets the Desk save them into Drive.
        'DownloadDirectory': '${home}/Downloads',
        'PromptForDownloadLocation': False,
    }


def printers_conf(s):
    lines = ['# name|uri|description|location (rendered from the deployment profile; P166)']
    for p in s['printers']:
        uri = f"ipp://{p['address']}{p['path']}"
        lines.append('|'.join([p['name'], uri, p['description'] or p['name'], p['location']]))
    lines.append('default=' + s['default_printer'])
    return '\n'.join(lines) + '\n'


def dnsmasq_conf(s, version_hint='current'):
    boot = s['boot']
    net = ipaddress.IPv4Network(boot['subnet'])
    url = f"{http_base(s)}/boot.ipxe"
    lines = []
    if boot['interface']:
        lines += [f"interface={boot['interface']}", 'bind-interfaces']
    lines.append(f"dhcp-range={net.network_address},proxy,{net.netmask}")
    restrict = ''
    if boot['allowed_macs']:
        for mac in boot['allowed_macs']:
            lines.append(f"dhcp-host={mac.lower()},set:thinclient")
        restrict = 'tag:thinclient,'
    lines += [
        'dhcp-userclass=set:ipxe,iPXE',
        f'pxe-service={restrict}tag:!ipxe,x86PC,"Thin client",undionly.kpxe',
        f'pxe-service={restrict}tag:!ipxe,X86-64_EFI,"Thin client",ipxe.efi',
        f'pxe-service={restrict}tag:!ipxe,BC_EFI,"Thin client",ipxe.efi',
        f'pxe-service={restrict}tag:ipxe,x86PC,"Thin client",{url}',
        f'pxe-service={restrict}tag:ipxe,X86-64_EFI,"Thin client",{url}',
        f'pxe-service={restrict}tag:ipxe,BC_EFI,"Thin client",{url}',
    ]
    if boot['dnsmasq_tftp']:
        # Transfers answer from a small known range, so a firewall opens port 69 and that range only.
        # (dnsmasq's tftp-single-port was tried and made a 1 MB transfer take close to a minute.)
        first, last = boot['tftp_ports']
        lines += ['enable-tftp', f"tftp-root={boot['tftp_root']}", 'tftp-no-fail', f'tftp-port-range={first},{last}']
    else:
        lines.append(f"# TFTP: another server on this host serves {boot['tftp_root']} (undionly.kpxe, ipxe.efi)")
    return fill((TEMPLATES / 'dnsmasq-thinclient.conf.template').read_text(encoding='utf-8'),
                {'settings': '\n'.join(lines)})


def nginx_conf(s):
    return fill((TEMPLATES / 'nginx-thinclient.conf.template').read_text(encoding='utf-8'),
                {'http_path': s['boot']['http_path'], 'http_root': s['boot']['http_root'],
                 'subnet': s['boot']['subnet']})


def nginx_server_conf(s):
    """A small nginx of its own for the images, on the boot server's office address and port only."""
    return fill((TEMPLATES / 'thinclient-http.conf.template').read_text(encoding='utf-8'),
                {'server': s['boot']['server'], 'port': s['boot']['http_port'],
                 'location': nginx_conf(s)})


def unit(s, name, service):
    hooks = ''
    if s['boot']['firewall'] == 'iptables':
        hooks = (f'ExecStartPre=/etc/thinclient/thinclient-firewall open {service}\n'
                 f'ExecStopPost=/etc/thinclient/thinclient-firewall close {service}')
    return fill((TEMPLATES / (name + '.template')).read_text(encoding='utf-8'), {'firewall': hooks})


def firewall_script(s):
    boot = s['boot']
    iface = f"-i {boot['interface']} " if boot['interface'] else ''
    return fill((TEMPLATES / 'thinclient-firewall.template').read_text(encoding='utf-8'),
                {'subnet': boot['subnet'], 'iface': iface, 'http_port': boot['http_port'],
                 'tftp': '1' if boot['dnsmasq_tftp'] else '0',
                 'tftp_ports': '{}:{}'.format(*boot['tftp_ports'])})


def boot_ipxe(s, version):
    menu = s['boot']['menu_seconds']
    choose = (f'choose --default normal --timeout {menu * 1000} target || goto normal\ngoto ${{target}}'
              if menu else 'goto normal')
    return fill((TEMPLATES / 'boot.ipxe.template').read_text(encoding='utf-8'),
                {'version': version, 'base': f"{http_base(s)}/{version}", 'kernel_args': kernel_args(s, version),
                 'kernel_args_messages': kernel_args(s, version, messages=True), 'choose': choose,
                 'retry_seconds': s['boot']['retry_seconds']})


def packages(s):
    out = list(CORE_PACKAGES)
    if s['bluetooth']:
        out += BLUETOOTH_PACKAGES
    out += s['firmware_packages'] + s['extra_packages']
    seen, unique = set(), []
    for p in out:
        if p not in seen:
            seen.add(p)
            unique.append(p)
    return unique


def sources(s):
    deb, suite = s['debian'], s['debian']['suite']
    base = deb['mirror_base'].rstrip('/')
    comps = 'main non-free-firmware'
    if deb['snapshot']:
        opt = '[check-valid-until=no] '
        main = f"{base}/debian/{deb['snapshot']}"
        sec = f"{base}/debian-security/{deb['snapshot']}"
    else:
        opt, main, sec = '', 'http://deb.debian.org/debian', 'http://deb.debian.org/debian-security'
    return [f'deb {opt}{main} {suite} {comps}',
            f"deb {opt}{main} {SUITES[suite]['updates']} {comps}",
            f"deb {opt}{sec} {SUITES[suite]['security']} {comps}"]


def build_env(s, version):
    values = {
        'TC_VERSION': version,
        'TC_SUITE': s['debian']['suite'],
        'TC_SOURCES': '\n'.join(sources(s)),
        'TC_PACKAGES': ','.join(packages(s)),
        'TC_SQUASHFS_OPTIONS': COMPRESSION[s['compression']],
        'TC_DROP_MODULE_DIRS': ' '.join(s['drop_module_dirs']),
        'TC_TIMEZONE': s['timezone'],
        'TC_BLUETOOTH': 'yes' if s['bluetooth'] else 'no',
        'TC_LANGUAGE': s['language'],
        'TC_TIME_WAIT': s['time_wait_seconds'],
        # Wi-Fi drivers left out: their firmware is dead weight (the network comes over the cable).
        'TC_DROP_WIFI_FIRMWARE': 'yes' if 'kernel/drivers/net/wireless' in s['drop_module_dirs'] else 'no',
    }
    return ''.join(f'{k}={shlex.quote(str(v))}\n' for k, v in values.items())


def kiosk_launcher(s):
    flags = ' \\\n  '.join(shlex.quote(f) for f in chromium_flags(s))
    return fill((TEMPLATES / 'thinclient-browser.template').read_text(encoding='utf-8'),
                {'flags': flags, 'desk_url': shlex.quote(s['desk_url'])})


def rootfs_files(s):
    """Rendered files of the system, by path inside it."""
    files = {
        'usr/local/bin/thinclient-browser': kiosk_launcher(s),
        'etc/chromium/policies/managed/thinclient.json': json.dumps(chromium_policy(s), indent=2) + '\n',
        'etc/thinclient/printers.conf': printers_conf(s),
        'etc/thinclient/desk-origin': '{0.scheme}://{0.netloc}'.format(urlsplit(s['desk_url'])) + '\n',
        'etc/systemd/system/thinclient-printers.timer.d/retry.conf':
            f"[Timer]\nOnUnitInactiveSec=\nOnUnitInactiveSec={s['printer_retry_seconds']}s\n",
        # Sign-in and HTTPS need a right clock; an old PC's own clock may be wrong. Wait briefly, never for ever.
        'etc/systemd/system/systemd-time-wait-sync.service.d/thinclient.conf':
            f"[Service]\nTimeoutStartSec={max(s['time_wait_seconds'], 1)}s\n",
        'etc/thinclient/kiosk.env': f"XKB_DEFAULT_LAYOUT={s['keyboard_layout'].split('(')[0]}\n" + (
            f"XKB_DEFAULT_VARIANT={s['keyboard_layout'].split('(')[1].rstrip(')')}\n"
            if '(' in s['keyboard_layout'] else ''),
    }
    if s['ntp_servers']:
        files['etc/systemd/timesyncd.conf.d/thinclient.conf'] = '[Time]\nNTP=' + ' '.join(s['ntp_servers']) + '\n'
    return files


def server_files(s, version):
    return {
        f'http/{version}/boot.ipxe': boot_ipxe(s, version),
        'dnsmasq-thinclient.conf': dnsmasq_conf(s),
        'nginx-thinclient.conf': nginx_conf(s),
        'thinclient-dnsmasq.service': unit(s, 'thinclient-dnsmasq.service', 'dnsmasq'),
        'thinclient-http.conf': nginx_server_conf(s),
        'thinclient-http.service': unit(s, 'thinclient-http.service', 'http'),
    } | ({'thinclient-firewall': firewall_script(s)} if s['boot']['firewall'] == 'iptables' else {})


def render(s, out, version):
    if not VERSION.match(version):
        raise ProfileError('version: letters, digits, dot, dash or underscore (up to 64)')
    out = Path(out)
    for rel, text in rootfs_files(s).items():
        path = out / 'rootfs' / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8', newline='\n')
    for src in sorted(STATIC.rglob('*')):
        if src.is_file():
            path = out / 'rootfs' / src.relative_to(STATIC)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(src.read_bytes().replace(b'\r\n', b'\n'))
    for rel, text in server_files(s, version).items():
        path = out / 'server' / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8', newline='\n')
    (out / 'build.env').write_text(build_env(s, version), encoding='utf-8', newline='\n')


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('command', choices=('check', 'render'))
    ap.add_argument('--profile', required=True)
    ap.add_argument('--out')
    ap.add_argument('--version', default='dev')
    a = ap.parse_args(argv)
    try:
        s = check_profile(json.loads(Path(a.profile).read_text(encoding='utf-8')))
        if a.command == 'render':
            if not a.out:
                raise ProfileError('render needs --out')
            render(s, a.out, a.version)
    except (ProfileError, json.JSONDecodeError) as exc:
        print(exc, file=sys.stderr)
        return 2
    # Never print the settings themselves: printer addresses and the Desk address are private.
    print(f"profile ok: {len(s['printers'])} printer(s), bluetooth {'on' if s['bluetooth'] else 'off'}, "
          f"debian {s['debian']['suite']} {s['debian']['snapshot'] or 'live mirror'}")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
