"""The thin clients' web sites list in the admin panel, the rules with no Frappe (P374; owner, 23 December 2026: "make
the allow-list in admin configuration. so they can hand managed. and make the change quicker. like almost
immediately"; 24 December 2026: "sites need to be added because of dependance will be shown beneath the main site with
an indent", "if the site is blocked on user for want of dependent site, its captured and shown on admin panel so admin
can add it", then "go").

The page "Web sites on thin clients" (System Manager) keeps one row per site (its name, its address and the "Camera and
microphone" tick) and beneath it the other addresses the site needs. A save is checked here, stored, and sent to the
settings publisher next to the settings server (integrations/thinclient/settings_publisher.py), which signs and
publishes the thin clients' settings and tells them at once. Addresses a listed site's own page asked for and the
thin client refused come back with the Work session's ticket (`web_sites_api.blocked`); they are shown beneath the
site, indented and marked "Blocked", with Add and Ignore, and each new one gives one line in the alert inbox. Only
the address, the site, how many times and when are kept: never a person's name. Written with AI assistance (Claude).
"""
import hashlib
import ipaddress
import re
import urllib.parse

SITES_MAX = 20                 # tcsettings LIMITS['web.sites']
HOSTS_PER_SITE_MAX = 20        # tcsettings LIMITS['web.site_hosts']: the site's own address and the ones beneath it
HOSTS_TOTAL_MAX = 100          # tcsettings LIMITS['web.hosts_total']
BLOCKED_PER_SITE_MAX = 50      # blocked addresses kept beneath one site; more are not recorded
BLOCKED_ITEMS_MAX = 200        # entries in one report from a thin client (tcblocked.ITEMS_MAX)
COUNT_MAX = 1000000
SITE_ID = re.compile(r'^[a-z][a-z0-9-]{0,31}$')
SITE_NAME = re.compile(r'^[\w][\w .,()&/-]{0,39}$')          # tcsettings.SITE_NAME
HOST = re.compile(r'^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)+$')
PRIVATE_SUFFIXES = ('.local', '.lan', '.internal', '.home.arpa', '.ts.net', '.localhost')
STATES = ('Address', 'Blocked', 'Ignored')
ALERT_SOURCE = 'thinclient-web'
PAGE = '/thin-client-web-sites'

# The page's texts (agreed by the owner, 24 December 2026; the screens table, section 4).
TEXT_TITLE = 'Web sites on thin clients'
TEXT_SAVED = 'Saved. Thin clients use it within a minute.'
TEXT_NOT_SAVED = 'Not saved. Nothing was changed. Try again.'
TEXT_NOT_ADDRESS = 'This is not a web address: {text}.'
TEXT_ALERT = '{site} needed an address that is not allowed: {host}.'


class Invalid(ValueError):
    """A save the page refuses. code: not_address (text: what the admin typed) or not_saved."""

    def __init__(self, code, text=''):
        super().__init__(TEXT_NOT_ADDRESS.format(text=text) if code == 'not_address' else TEXT_NOT_SAVED)
        self.code, self.text = code, text


def host_ok(host):
    """A public host name: lower case, with a domain, no address, no private name."""
    if not isinstance(host, str) or not HOST.match(host):
        return False
    try:
        ipaddress.ip_address(host)
        return False
    except ValueError:
        pass
    return not (host == 'localhost' or host.endswith(PRIVATE_SUFFIXES) or host.replace('.', '').isdigit())


def parse_address(text):
    """What the admin typed ("zoom.us", "https://zoom.us/signin") as (url, host): https only, a host name with a
    domain, no address, no user name or port. Invalid('not_address', text) otherwise."""
    raw = (text or '').strip() if isinstance(text, str) else ''
    shown = raw[:200]
    if not raw or len(raw) > 300 or any(c.isspace() for c in raw):
        raise Invalid('not_address', shown)
    candidate = raw if '://' in raw else 'https://' + raw
    parts = urllib.parse.urlsplit(candidate)
    host = (parts.hostname or '').lower().rstrip('.')
    if parts.scheme.lower() != 'https' or parts.username or parts.password or parts.port or not host_ok(host):
        raise Invalid('not_address', shown)
    path = parts.path or '/'
    if not re.fullmatch(r'/[A-Za-z0-9._~!$&\'()*+,;=:@%/-]{0,200}', path) or parts.fragment:
        raise Invalid('not_address', shown)
    url = f'https://{host}{path}' + (f'?{parts.query}' if parts.query else '')
    return url, host


def parse_host(text):
    """An address beneath a site: a host name (a typed https:// address gives its host)."""
    return parse_address(text)[1]


def make_id(name, host, taken):
    """A short id for a new site, from its name (else its host), unique in `taken`."""
    base = re.sub(r'[^a-z0-9]+', '-', (name or '').lower()).strip('-') or re.sub(r'[^a-z0-9]+', '-', host).strip('-')
    if not base or not base[0].isalpha():
        base = 'site-' + base
    base = base[:28].strip('-') or 'site'
    out, n = base, 2
    while out in taken:
        out, n = f'{base[:28]}-{n}', n + 1
    return out


def _under(host, domain):
    return host == domain or host.endswith('.' + domain)


def clean(sites):
    """The page's list, checked: [{id (optional for a new site), name, address, media, addresses: [host]}] ->
    (rows, signed). rows: what is stored ({id, name, url, host, media, addresses}); signed: what the publisher signs
    ({'sites': [{id, name, url, hosts}], 'media_sites': [ids]}). Invalid otherwise."""
    if not isinstance(sites, list) or len(sites) > SITES_MAX:
        raise Invalid('not_saved')
    rows, taken, total = [], set(), 0
    for site in sites:
        if not isinstance(site, dict):
            raise Invalid('not_saved')
        name = (site.get('name') or '').strip() if isinstance(site.get('name'), str) else ''
        if not SITE_NAME.match(name):
            raise Invalid('not_saved')
        url, host = parse_address(site.get('address'))
        sid = site.get('id') if isinstance(site.get('id'), str) and SITE_ID.match(site.get('id') or '') else ''
        if not sid or sid in taken:
            sid = make_id(name, host, taken)
        taken.add(sid)
        hosts = [host]
        for text in site.get('addresses') or []:
            extra = parse_host(text)
            if not any(_under(extra, h) for h in hosts):
                hosts.append(extra)
        if len(hosts) > HOSTS_PER_SITE_MAX:
            raise Invalid('not_saved')
        total += len(hosts)
        rows.append({'id': sid, 'name': name, 'url': url, 'host': host, 'media': site.get('media') is True,
                     'addresses': hosts[1:]})
    if total > HOSTS_TOTAL_MAX:
        raise Invalid('not_saved')
    signed = {'sites': [{'id': r['id'], 'name': r['name'], 'url': r['url'], 'hosts': [r['host']] + r['addresses']}
                        for r in rows],
              'media_sites': [r['id'] for r in rows if r['media']]}
    return rows, signed


def from_signed(listing):
    """The publisher's list in force (GET /sites) as the page's rows: the first host is the site's own."""
    rows = []
    for site in (listing or {}).get('sites') or []:
        if not isinstance(site, dict) or not isinstance(site.get('hosts'), list) or not site['hosts']:
            continue
        rows.append({'id': site.get('id'), 'name': site.get('name'), 'address': site.get('url'),
                     'media': site.get('id') in ((listing or {}).get('media_sites') or []),
                     'addresses': [h for h in site['hosts'] if h != (urllib.parse.urlsplit(site.get('url') or '')
                                                                     .hostname or '')]})
    return clean(rows)[0]


def covered(host, rows, site_id):
    """The host is already one of the site's own addresses (with its subdomains)."""
    for r in rows:
        if r['id'] == site_id:
            return any(_under(host, h) for h in [r['host']] + list(r['addresses']))
    return False


def merge_blocked(blocked, items, rows, now):
    """A thin client's report, added to the blocked rows ({(site_id, host): {state, times, last_seen}}, state Blocked or
    Ignored). Entries for a site that is not listed, or an address the site already has, are left out. Returns the
    (site_id, host) pairs that are new (one alert line each). Ignored ones are counted, never shown again."""
    ids = {r['id'] for r in rows}
    new = []
    per_site = {}
    for (sid, _host) in blocked:
        per_site[sid] = per_site.get(sid, 0) + 1
    for item in (items if isinstance(items, list) else [])[:BLOCKED_ITEMS_MAX]:
        if not isinstance(item, dict):
            continue
        sid, host, count = item.get('site'), item.get('host'), item.get('count')
        if sid not in ids or not host_ok(host) or covered(host, rows, sid):
            continue
        if isinstance(count, bool) or not isinstance(count, int) or count < 1:
            continue
        key = (sid, host)
        got = blocked.get(key)
        if got is None:
            if per_site.get(sid, 0) >= BLOCKED_PER_SITE_MAX:
                continue
            per_site[sid] = per_site.get(sid, 0) + 1
            got = blocked[key] = {'state': 'Blocked', 'times': 0, 'last_seen': now}
            new.append(key)
        got['times'] = min(got['times'] + count, COUNT_MAX)
        got['last_seen'] = max(got['last_seen'], now)
    return new


def alert(site_name, host):
    """The alert inbox's line for a new blocked address (once per address)."""
    key = 'web-blocked:' + hashlib.sha256(f'{site_name}\n{host}'.encode()).hexdigest()[:24]
    return {'key': key, 'severity': 'info', 'state': 'open', 'title': TEXT_ALERT.format(site=site_name, host=host),
            'detail': '', 'host': '', 'link': PAGE}


def publisher_config(raw):
    """Site config `cloud_thinclient_settings_publisher` {"url": "http://<private address>:8088", "token": "..."},
    checked; None when it is not set (the page then cannot save). Errors name no secret."""
    if not isinstance(raw, dict) or raw.get('enabled') is False:
        return None
    parts = urllib.parse.urlsplit(raw.get('url') or '')
    host = parts.hostname or ''
    ok = False
    if not (parts.username or parts.password or parts.query or parts.fragment or parts.path not in ('', '/')):
        if parts.scheme == 'https' and re.fullmatch(r'[a-z0-9.-]+', host):
            ok = True
        elif parts.scheme == 'http':
            try:
                address = ipaddress.ip_address(host)
            except ValueError:
                address = None
            ok = bool(address and not address.is_loopback and (
                address.is_private or address in ipaddress.ip_network('100.64.0.0/10')))
    token = raw.get('token') or ''
    if not ok or not re.fullmatch(r'[A-Za-z0-9._~-]{32,200}', token):
        return None
    return {'url': f'{parts.scheme}://{parts.netloc}', 'token': token}
