"""The personal profile's shared parts (P236; owner, 13 December 2026): its firewall rule, its Chromium policy and
flags, the company's own names it never reaches, and the block list's matching and its small DNS filter.

The personal profile is a full Chromium (tabs, address bar, windows, extensions, the person's own Google sign-in) as
its own user (tcpersonal), sealed from everything of the company: the firewall lets it reach the internet only (no
office network, no private network, no company host), its names go through a DNS filter with the public block list
(adult, gambling, malware) and the company's own names, and everything it has lives in memory and is wiped at the end.

Used by thinclient-profile-ctl (root) and thinclient-personal-dns. Written with AI assistance (Claude).
"""
import ipaddress
import os
import re
import struct
from urllib.parse import urlsplit

import tcweb

USER = 'tcpersonal'
HOME = '/home/tcpersonal'
ETC = '/etc/thinclient-personal'
SESSION = '/run/thinclient-personal/session'
PAGES = '/usr/share/thinclient/personal'
START_PAGE = 'file://' + PAGES + '/start.html'
BLOCKLIST_DIR = PAGES + '/blocklist'
CATEGORIES = ('adult', 'gambling', 'malware')
DNS_ADDRESS, DNS_PORT = '127.0.0.1', 5353     # the DNS filter; the personal user's lookups are sent there
TABLE = 'thinclient_personal'
EXTENSION_ID = re.compile(r'^[a-p]{32}$')
# Bitwarden in Personal (owner, 28 December 2026): the image's own copy of the Bitwarden extension (bitwarden.py), put
# in by policy at every start from this read-only folder, nothing fetched from the Web Store. An admin names Bitwarden
# by its Web Store ID (BITWARDEN_STORE_ID) in the ERP's extension lists; that name counts for our copy too.
BITWARDEN_DIR = PAGES + '/bitwarden'
BITWARDEN_STORE_ID = 'nngceckbapebfimnlniiiahkandclblb'
NOTICE = 'Nothing is saved.'   # P236 follow-up (15 December 2026): the time-record notice is no longer shown
# The warning before a planned end (owner, 13 December 2026): restricted hours starting get a 5-minute warning, a short
# session during restricted hours a 1-minute one. The ERP says which with each answer; these are the fallbacks.
ENDS = {'restricted-hours': 300, 'short-session': 60}
WARN_SECONDS = 300
WARN_RANGE = (30, 600)


def plan(policy):
    """The planned end the ERP's answer gives: (ends_at, reason, warn_seconds), or (None, None, None)."""
    ends_at = policy.get('ends_at') if isinstance(policy, dict) else None
    if not isinstance(ends_at, int) or isinstance(ends_at, bool):
        return None, None, None
    reason = policy.get('end_reason')
    reason = reason if reason in ENDS else 'restricted-hours'
    warn = policy.get('warn_seconds')
    if not isinstance(warn, int) or isinstance(warn, bool):
        warn = ENDS[reason]
    return ends_at, reason, max(WARN_RANGE[0], min(WARN_RANGE[1], warn))


# ---------- the company's own names ----------

def company_hosts(path=ETC + '/company-hosts', settings_url=''):
    """The company's own host names (tcsettings.company_hosts, written from the signed settings), and the settings
    server's."""
    out = []
    try:
        with open(path, encoding='utf-8') as handle:
            out = [h.strip().lower() for h in handle if h.strip()]
    except OSError:
        pass
    host = (urlsplit(settings_url).hostname or '').lower() if settings_url else ''
    return list(dict.fromkeys(out + ([host] if host else [])))


def split_addresses(addresses):
    """Resolved addresses of the company's hosts, as (IPv4, IPv6) lists of single addresses, private ranges left out
    (the firewall refuses those anyway)."""
    v4, v6 = [], []
    for a in addresses:
        try:
            ip = ipaddress.ip_address(a)
        except ValueError:
            continue
        if tcweb.blocked_address(str(ip)):
            continue
        (v4 if ip.version == 4 else v6).append(str(ip))
    return sorted(set(v4)), sorted(set(v6))


# ---------- the firewall rule ----------

def firewall_rules(uid, ports, company_v4=(), company_v6=(), dns=(DNS_ADDRESS, DNS_PORT)):
    """The nftables table for the personal user (nft -f -). Its name lookups (to systemd-resolved's 127.0.0.53) are
    sent to the DNS filter; then the outside world on the allowed ports only; never this machine, the office networks,
    the private network or the company's own addresses. Every other user is untouched.

    Only packets of the personal user's own sockets go to the guard chain (`meta skuid UID jump guard`). Packets
    without a socket (the ICMP answer a reject sends back) are left alone: with "skuid != UID accept" they fell through
    to the rules, were rejected in turn, and every refused connection hung until its timeout (seen in the virtual PC,
    13 December 2026) instead of failing at once."""
    uid = int(uid)
    ports = sorted({int(p) for p in ports})
    plist = ', '.join(str(p) for p in ports)
    dns_addr, dns_port = dns[0], int(dns[1])
    lines = [
        f'table inet {TABLE}',
        f'delete table inet {TABLE}',
        f'table inet {TABLE} {{',
        '  set no_v4 { type ipv4_addr; flags interval; elements = { ' + ', '.join(tcweb.NO_V4) + ' } }',
        '  set no_v6 { type ipv6_addr; flags interval; elements = { ' + ', '.join(tcweb.NO_V6) + ' } }',
    ]
    if company_v4:
        lines.append('  set company_v4 { type ipv4_addr; elements = { ' + ', '.join(company_v4) + ' } }')
    if company_v6:
        lines.append('  set company_v6 { type ipv6_addr; elements = { ' + ', '.join(company_v6) + ' } }')
    lines += [
        '  chain dns {',
        '    type nat hook output priority -100; policy accept;',
        f'    meta skuid {uid} ip daddr {tcweb.RESOLVER} udp dport 53 dnat ip to {dns_addr}:{dns_port}',
        f'    meta skuid {uid} ip daddr {tcweb.RESOLVER} tcp dport 53 dnat ip to {dns_addr}:{dns_port}',
        '  }',
        '  chain out {',
        '    type filter hook output priority 0; policy accept;',
        f'    meta skuid {uid} jump guard',
        '  }',
        '  chain guard {',
        f'    ip daddr {dns_addr} udp dport {dns_port} accept',
        f'    ip daddr {dns_addr} tcp dport {dns_port} accept',
        '    ip daddr @no_v4 reject with icmpx admin-prohibited',
        '    ip6 daddr @no_v6 reject with icmpx admin-prohibited',
    ]
    if company_v4:
        lines.append('    ip daddr @company_v4 reject with icmpx admin-prohibited')
    if company_v6:
        lines.append('    ip6 daddr @company_v6 reject with icmpx admin-prohibited')
    lines += [
        '    oifname "tailscale0" reject with icmpx admin-prohibited',
        f'    tcp dport {{ {plist} }} accept',
        f'    udp dport {{ {plist} }} accept',
        '    reject with icmpx admin-prohibited',
        '  }',
        '}',
        '',
    ]
    return '\n'.join(lines)


def blocked_for_personal(address, company_v4=(), company_v6=()):
    """True when the personal firewall refuses this address (the tests and the trial)."""
    return tcweb.blocked_address(address) or address in company_v4 or address in company_v6


# ---------- the browser ----------

def flags(s):
    """The personal browser's flags: a normal Chromium window (tabs and the address bar), its own window name, the
    profile in memory."""
    return ['--class=thinclient-personal', '--ozone-platform=wayland', '--no-first-run', '--no-default-browser-check',
            '--noerrdialogs', '--disable-session-crashed-bubble', '--password-store=basic',
            f"--lang={s['language']}", f"--force-device-scale-factor={s['display_scale']}"]


def ids(value):
    return [x for x in (value or []) if isinstance(x, str) and EXTENSION_ID.match(x)]


def bitwarden_id(folder=BITWARDEN_DIR):
    """The ID of the image's Bitwarden copy, or None when the image has none (or it is incomplete)."""
    try:
        with open(os.path.join(folder, 'id'), encoding='utf-8') as handle:
            ext_id = handle.read().strip()
    except OSError:
        return None
    if not EXTENSION_ID.match(ext_id):
        return None
    if not all(os.path.isfile(os.path.join(folder, f)) for f in ('bitwarden.crx', 'updates.xml')):
        return None
    return ext_id


def bitwarden_wanted(ext_id, allowed, blocked):
    """Whether the admin's extension lists leave Bitwarden in (owner, 28 December 2026: the admin's lists win). Chromium
    itself would put in a policy-installed extension even when the lists block it (tried, 28 December 2026), so the
    lists are applied here: an allow list that names neither Bitwarden's Web Store ID nor our copy's leaves it out, and
    so does a block list that names either."""
    names = {BITWARDEN_STORE_ID, ext_id}
    if allowed and not names & set(allowed):
        return False
    return not names & set(blocked)


def policy(s, erp=None, company=(), bitwarden_folder=BITWARDEN_DIR):
    """The personal browser's Chromium policy. erp: the company's settings for this session as the ERP sent them
    (extensions_allowed, extensions_blocked: Chrome Web Store IDs). The fixed part keeps the company out and nothing
    kept; the rest is a normal browser, with Bitwarden ready unless the admin's lists leave it out."""
    erp = erp or {}
    allowed, blocked = ids(erp.get('extensions_allowed')), ids(erp.get('extensions_blocked'))
    personal = s.get('personal') or {}
    p = {
        # The company's own names (the DNS filter and the firewall refuse them too), this machine's files except the
        # person's own downloads, and the browser's policy page.
        'URLBlocklist': [h for h in company] + ['file://*', 'chrome://policy', 'chrome://management'],
        'URLAllowlist': ['file://' + PAGES, 'file://' + HOME + '/Downloads'],
        'LocalNetworkAccessBlockedForUrls': ['*'],
        'LocalNetworkBlockedForUrls': ['*'],
        'LoopbackNetworkBlockedForUrls': ['*'],
        'HomepageLocation': START_PAGE,
        'HomepageIsNewTabPage': False,
        'RestoreOnStartup': 4,
        'RestoreOnStartupURLs': [START_PAGE],
        'DnsOverHttpsMode': 'off',          # every name goes through the DNS filter
        'BrowserSignin': 1,                 # the person's own Google sign-in, if they want it
        'BrowserAddPersonEnabled': False,
        'BrowserGuestModeEnabled': False,
        'DefaultBrowserSettingEnabled': False,
        'MetricsReportingEnabled': False,
        'PrintingEnabled': False,           # no office printer can be reached
        'FullscreenAllowed': False,         # the "Personal" bar stays on the screen
        'DownloadDirectory': HOME + '/Downloads',
        'DownloadRestrictions': 1,          # known-dangerous downloads are refused
        'SafeBrowsingProtectionLevel': 1,
        'AuthSchemes': 'negotiate',
        'NativeMessagingBlocklist': ['*'],
        'BlockExternalExtensions': True,    # only from the Web Store (or the sources below), never placed by a program
    }
    if allowed:
        p['ExtensionInstallBlocklist'] = ['*']
        p['ExtensionInstallAllowlist'] = allowed
    elif blocked:
        p['ExtensionInstallBlocklist'] = blocked
    sources = personal.get('extension_sources') or []
    if sources:
        p['ExtensionInstallSources'] = list(sources)
        p['ExtensionAllowedTypes'] = ['extension', 'theme']
    ext_id = bitwarden_id(bitwarden_folder) if bitwarden_folder else None
    if ext_id and bitwarden_wanted(ext_id, allowed, blocked):
        # Put in by policy from the image (an administrator's install: no welcome page, the person cannot remove it);
        # its server is set once, at the install, from the managed storage, and the person may pick another in
        # Bitwarden itself. Chromium's own password saving is off, so there are not two password managers.
        p['ExtensionSettings'] = {ext_id: {'installation_mode': 'force_installed',
                                           'update_url': 'file://' + bitwarden_folder + '/updates.xml'}}
        server = personal.get('bitwarden_server')
        if server:
            p['3rdparty'] = {'extensions': {ext_id: {'environment': {'base': server}}}}
        p['PasswordManagerEnabled'] = False
    return p


# ---------- the block list ----------

DOMAIN = re.compile(r'^(?=.{1,253}$)([a-z0-9_]([a-z0-9_-]{0,61}[a-z0-9_])?)(\.[a-z0-9_]([a-z0-9_-]{0,61}[a-z0-9_])?)+$')


def parse_list(text):
    """Domains from a hosts-format list ("0.0.0.0 example.com") or a plain list (one per line); comments and the
    usual local names are left out."""
    out = set()
    for line in text.splitlines():
        line = line.split('#', 1)[0].strip().lower()
        if not line:
            continue
        parts = line.split()
        name = parts[1] if len(parts) >= 2 and parts[0] in ('0.0.0.0', '127.0.0.1', '::', '::1') else parts[0]
        if name in ('localhost', 'localhost.localdomain', 'local', 'broadcasthost', '0.0.0.0', 'ip6-localhost',
                    'ip6-loopback'):
            continue
        if DOMAIN.match(name):
            out.add(name)
    return out


class Blocklist:
    """Names refused by suffix: a listed domain refuses its subdomains too."""

    def __init__(self, names=()):
        self.names = set(names)

    @classmethod
    def load(cls, folder=BLOCKLIST_DIR, categories=CATEGORIES, extra=()):
        names = set(extra)
        for category in categories:
            path = os.path.join(folder, category + '.txt')
            try:
                with open(path, encoding='utf-8') as handle:
                    names |= parse_list(handle.read())
            except OSError:
                pass
        return cls(names)

    def blocked(self, name):
        name = name.lower().rstrip('.')
        parts = name.split('.')
        return any('.'.join(parts[i:]) in self.names for i in range(len(parts)))

    def __len__(self):
        return len(self.names)


# ---------- the DNS filter's packets ----------

def query_name(packet):
    """(the first question's name, the end of the question) from a DNS query; None for anything else."""
    if len(packet) < 12:
        return None
    flags_, qdcount = struct.unpack('>HH', packet[2:6])
    if flags_ & 0x8000 or qdcount < 1:
        return None
    labels, i = [], 12
    while True:
        if i >= len(packet):
            return None
        n = packet[i]
        if n == 0:
            i += 1
            break
        if n & 0xC0 or i + 1 + n > len(packet):
            return None
        labels.append(packet[i + 1:i + 1 + n].decode('ascii', 'replace'))
        i += 1 + n
    if i + 4 > len(packet):
        return None
    return '.'.join(labels).lower(), i + 4


def refusal(packet, end):
    """The answer for a refused name: "no such name" (NXDOMAIN), the question echoed, nothing else."""
    # QR, RA and NXDOMAIN; the query's "recursion desired" echoed
    head = packet[:2] + struct.pack('>HHHHH', 0x8083 | (struct.unpack('>H', packet[2:4])[0] & 0x0100), 1, 0, 0, 0)
    return head + packet[12:end]
