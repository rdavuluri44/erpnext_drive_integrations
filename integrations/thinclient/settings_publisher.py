#!/usr/bin/env python3
"""The thin clients' settings publisher (P374; owner, 23 December 2026: "make the allow-list in admin configuration. so
they can hand managed. and make the change quicker. like almost immediately"; "can we send some sort of custom trigger
using local send ... LS_broadcast"; 24 December 2026: "1-9, go as recommended").

The admin keeps the thin clients' web sites list on the ERP's page "Web sites on thin clients". A save there is sent
here, to the host that serves the signed settings file; this service is the only place that signs it, with the key
that never leaves this host (gpg's own key store in GNUPGHOME, readable only by this service's user). It:

1. checks the list (the same rules the thin client applies: tcsettings.web_errors, through sign_settings.make);
2. puts it into the company's settings profile in place of the profile's own web.sites, web.media_sites,
   web.upload_sites and web.download_sites (the profile file itself is not changed: the merged copy is kept in STATE_DIR,
   with the ERP's list as web-sites.json),
   and signs and publishes the settings file with sign_settings.py, as an administrator would by hand (the logo and the
   enrolment bundle too);
3. sends every online thin client on the private network the signed nudge, LS_broadcast (tclocalsend.make_nudge), one
   UDP datagram to its LocalSend port (53317), so it fetches the new file at once. A thin client that misses it fetches
   at its next start or within settings_safety_minutes (an hour by default).

    POST /publish  {"sites": [{"id", "name", "url", "hosts"}], "media_sites": ["<site id>", ...],
                    "upload_sites": ["<site id>", ...], "download_sites": ["<site id>", ...]}
                   -> {"ok": true, "serial": N, "nudged": <thin clients told>}
                   upload_sites and download_sites (P374, CONTRACT.md section 16) may be left out, so an ERP from before
                   the ticks still works: a list left out stays out of the signed settings (a thin client then lets
                   every listed site upload and download); a list sent, also [], is signed as sent (only those sites).
                   Limits are tcsettings' own: 100 sites, 20 hosts a site, 400 hosts together, 100 ids a list.
                   or {"ok": false, "code": "bad_request" | "refused" | "sign_failed" | "busy", "message": "..."}
    GET  /sites    the list in force (the ERP's last one, else the profile's own), for the ERP page's first view;
                   upload_sites and download_sites only when that list has them (left out stays left out)
    GET  /healthz

    settings_publisher.py serve                   the service (systemd/thinclient-settings-publisher.service)
    settings_publisher.py sign                    sign by hand with the ERP's last list (STATE_DIR/web-sites.json)
    settings_publisher.py nudge settings|update   tell the thin clients now (after publishing an update by hand)

Who may call /publish: only the addresses in PUBLISH_ALLOW_FROM (the ERP's), with the ERP's token as a bearer token;
the service keeps only the token's SHA-256 (credential erp-token-sha256). At most PUBLISH_PER_HOUR_MAX publishes an
hour. Logs carry the time, the result, the serial and how many thin clients were told: never the sites, a token or a
key. Standard library and the thin-client tools only (THINCLIENT_TOOLS: a checkout of integrations/thinclient).

Settings (environment, /etc/thinclient-settings-publisher.env):

  PUBLISH_BIND            required: one address to listen on (the host's private-network address), never 0.0.0.0
  PUBLISH_PORT            8088 (1024 to 65535)
  PUBLISH_ALLOW_FROM      required: the ERP's addresses, comma-separated
  PUBLISH_PER_HOUR_MAX    120 (1 to 600)
  THINCLIENT_PROFILE      required: the company's settings profile (JSON), as sign_settings.py --profile takes it
  SETTINGS_FOLDER         required: the folder the settings server serves (sign_settings.py --out)
  SIGNING_KEY             required: the signing key's id or fingerprint (sign_settings.py --key)
  GNUPGHOME               the key store (sign_settings.py --gnupghome); gpg's default when empty
  TAILSCALE               /usr/bin/tailscale (the private network's client on this host, for the thin clients' list)

Written with AI assistance (Claude).
"""
import copy
import datetime
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, os.environ.get('THINCLIENT_TOOLS') or str(Path(__file__).resolve().parent))
import sign_settings  # noqa: E402
import thinclient  # noqa: E402  (puts the image's library on the path)
import tclocalsend  # noqa: E402

PORT = (1024, 65535, 8088)
PER_HOUR = (1, 600, 120)
# P374 (26 December 2026): the largest valid body, at tcsettings' limits (100 sites, 400 hosts together, 100 ids a list)
# and the ERP's longest address (web_sites.parse_address: https://, a host of 253, a path of 201, ASCII), as json.dumps
# writes it (ensure_ascii: a name's letter outside the BMP is 12 bytes):
#   a site: id 32 + name 40 x 12 = 480 + url 8 + 253 + 201 = 462 + its keys and punctuation ~50     ~1 024 bytes
#   100 sites                                                                                      ~102 400
#   400 hosts of 253, each with its quotes and ", "   400 x 257                                    ~102 800
#   media_sites, upload_sites, download_sites: 3 x 100 ids of 32 with quotes and ", " (36)          ~10 800
#   together about 216 KB (measured in test_the_largest_valid_body_fits: 215 666 bytes), over the former 128 KB;
#   512 KB leaves twice that. The ERP reads GET /sites, the same list, up to 256 KB.
BODY_MAX = 512 * 1024
STATE_FILE = 'web-sites.json'      # the ERP's last list, in STATE_DIR
PROFILE_FILE = 'profile.json'      # the merged profile that was signed, in STATE_DIR
NUDGE_PEERS_MAX = 2000


class SettingsError(ValueError):
    pass


class Refused(Exception):
    def __init__(self, status, code, message=''):
        super().__init__(message or code)
        self.status, self.code, self.message = status, code, message


def log(text):
    print(f'{datetime.datetime.now(datetime.timezone.utc):%Y-%m-%dT%H:%M:%SZ} {text}', flush=True)


def _number(env, name, limits):
    low, high, default = limits
    raw = env.get(name, '')
    try:
        value = int(raw) if raw != '' else default
    except ValueError:
        raise SettingsError(f'{name}: a whole number from {low} to {high}') from None
    if not low <= value <= high:
        raise SettingsError(f'{name}: {value} is outside {low} to {high}')
    return value


def _address(text, name):
    try:
        return ipaddress.ip_address(text.strip())
    except ValueError:
        raise SettingsError(f'{name}: {text!r} is not an IP address') from None


def settings(env, credentials, serving=True):
    """Checked settings from the environment and the credentials folder; SettingsError names no secret."""
    out = {'per_hour': _number(env, 'PUBLISH_PER_HOUR_MAX', PER_HOUR), 'port': _number(env, 'PUBLISH_PORT', PORT),
           'gnupghome': env.get('GNUPGHOME') or None, 'tailscale': env.get('TAILSCALE') or '/usr/bin/tailscale',
           'state': (env.get('STATE_DIRECTORY') or '/var/lib/thinclient-settings-publisher').split(':')[0]}
    for name, key in (('THINCLIENT_PROFILE', 'profile'), ('SETTINGS_FOLDER', 'folder'), ('SIGNING_KEY', 'key')):
        if not env.get(name):
            raise SettingsError(f'{name} is required')
        out[key] = env[name]
    if not re.fullmatch(r'[0-9A-Fa-fx]{8,40}|[A-Za-z0-9._@+-]{1,128}', out['key']):
        raise SettingsError('SIGNING_KEY: a gpg key id or fingerprint')
    if not serving:
        return out
    bind = _address(env.get('PUBLISH_BIND', ''), 'PUBLISH_BIND')
    if bind.is_unspecified:
        raise SettingsError('PUBLISH_BIND must be one address, never 0.0.0.0 or ::')
    allow = [_address(a, 'PUBLISH_ALLOW_FROM') for a in env.get('PUBLISH_ALLOW_FROM', '').split(',') if a.strip()]
    if not allow:
        raise SettingsError('PUBLISH_ALLOW_FROM: at least one address (the ERP)')
    try:
        with open(os.path.join(credentials or '', 'erp-token-sha256'), encoding='utf-8') as handle:
            token_sha256 = handle.read().strip().lower()
    except OSError:
        raise SettingsError('the credential erp-token-sha256 is missing (LoadCredential=)') from None
    if not re.fullmatch(r'[0-9a-f]{64}', token_sha256):
        raise SettingsError('the credential erp-token-sha256 must be 64 hexadecimal digits')
    return dict(out, bind=str(bind), allow=allow, token_sha256=token_sha256)


def authorised(config, address, header):
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return 'not_allowed_from'
    if ip not in config['allow']:
        return 'not_allowed_from'
    if not isinstance(header, str) or not header.startswith('Bearer '):
        return 'unauthorised'
    given = hashlib.sha256(header[len('Bearer '):].strip().encode()).hexdigest()
    return None if hmac.compare_digest(given, config['token_sha256']) else 'unauthorised'


# ---------- the list from the ERP ----------

SITE_KEYS = ('id', 'name', 'url', 'hosts')
TICK_KEYS = ('upload_sites', 'download_sites')   # P374: may be left out (an ERP from before the ticks); never filled in
LIST_KEYS = ('media_sites',) + TICK_KEYS
# The thin client's own limits (tcsettings.LIMITS), so the two never drift apart.
SITES_MAX = thinclient.tcsettings.LIMITS['web.sites'][1]
SITE_HOSTS_MAX = thinclient.tcsettings.LIMITS['web.site_hosts'][1]
HOSTS_TOTAL_MAX = thinclient.tcsettings.LIMITS['web.hosts_total'][1]
LIST_MAX = {key: thinclient.tcsettings.LIMITS['web.' + key][1] for key in LIST_KEYS}


def web_list(body):
    """The ERP's list, its shape and sizes checked (the rules themselves are tcsettings', applied when it is signed).
    media_sites left out is []; upload_sites and download_sites left out stay left out."""
    if not isinstance(body, dict) or set(body) - {'sites', *LIST_KEYS}:
        raise Refused(400, 'bad_request', 'a JSON object with sites, media_sites, upload_sites and download_sites')
    sites = body.get('sites')
    if not isinstance(sites, list) or len(sites) > SITES_MAX:
        raise Refused(400, 'bad_request', f'sites is a list of at most {SITES_MAX} sites')
    lists = {key: body.get(key, []) for key in LIST_KEYS if key in body or key == 'media_sites'}
    for key, ids in lists.items():
        if not isinstance(ids, list) or len(ids) > LIST_MAX[key]:
            raise Refused(400, 'bad_request', f'{key} is a list of at most {LIST_MAX[key]} site ids')
    out, total = [], 0
    for site in sites:
        if not isinstance(site, dict) or set(site) != set(SITE_KEYS):
            raise Refused(400, 'bad_request', 'each site has id, name, url and hosts')
        if not isinstance(site['hosts'], list) or len(site['hosts']) > SITE_HOSTS_MAX:
            raise Refused(400, 'bad_request', f'a site has a list of at most {SITE_HOSTS_MAX} hosts')
        total += len(site['hosts'])
        out.append({k: copy.deepcopy(site[k]) for k in SITE_KEYS})
    if total > HOSTS_TOTAL_MAX:
        raise Refused(400, 'bad_request', f'at most {HOSTS_TOTAL_MAX} hosts together')
    return {'sites': out, **{key: list(ids) for key, ids in lists.items()}}


def merged_profile(profile, profile_path, listing):
    """The company's profile with the ERP's list in place of web.sites, web.media_sites, web.upload_sites and
    web.download_sites. upload_sites or download_sites the list leaves out is left out here too, also when the profile
    has it (a thin client then lets every listed site upload and download, as before the ticks); never written as [].
    A site's icon is kept from the profile when the same id is there (the ERP's page has no icons). logo_file is made
    absolute, so the merged copy signs from another folder."""
    out = copy.deepcopy(profile)
    web = dict(out.get('web') or {})
    icons = {s.get('id'): s.get('icon', '') for s in web.get('sites') or [] if isinstance(s, dict)}
    web['sites'] = [dict(s, icon=icons[s['id']]) if icons.get(s['id']) else dict(s) for s in listing['sites']]
    web['media_sites'] = list(listing['media_sites'])
    for key in TICK_KEYS:
        if key in listing:
            web[key] = list(listing[key])
        else:
            web.pop(key, None)
    out['web'] = web
    logo = (out.get('start_screen') or {}).get('logo_file')
    if logo:
        out['start_screen'] = dict(out['start_screen'],
                                   logo_file=str((Path(profile_path).parent / logo).resolve()))
    return out


def check(config, listing):
    """Refused(400, 'refused', <the rule's own words>) when the thin client would refuse the list."""
    profile = json.loads(Path(config['profile']).read_text(encoding='utf-8'))
    candidate = merged_profile(profile, config['profile'], listing)
    try:
        sign_settings.make(candidate, int(time.time()))
    except (thinclient.ProfileError, thinclient.tcsettings.SettingsError, ValueError) as exc:
        # The first line only says that there are problems. The ones about the websites follow, so that the ERP can name the
        # address; a problem elsewhere in the profile stays here.
        lines = [line.strip() for line in str(exc).splitlines()] or ['']
        said = [lines[0][:300], *(line for line in lines[1:] if line.startswith('web.'))]
        raise Refused(400, 'refused', ' | '.join(said)[:1000]) from None
    return candidate


def publish(config, listing, run_sign=None):
    """Check, keep, sign and publish. Returns the serial. Nothing is kept when the signing fails."""
    candidate = check(config, listing)
    state = Path(config['state'])
    state.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=state, prefix='.profile-')
    with os.fdopen(fd, 'w', encoding='utf-8') as handle:
        json.dump(candidate, handle)
    serial = int(time.time())
    argv = ['--profile', tmp, '--key', config['key'], '--out', config['folder'], '--serial', str(serial)]
    if config.get('gnupghome'):
        argv += ['--gnupghome', config['gnupghome']]
    try:
        code = (run_sign or sign_settings.main)(argv)
    except SystemExit as exc:      # sign_settings.sign exits when gpg refuses
        code = 3 if exc.code in (None, 0) else exc.code
    if code != 0:
        os.unlink(tmp)
        raise Refused(500, 'sign_failed', 'the settings could not be signed')
    os.replace(tmp, state / PROFILE_FILE)
    keep = state / STATE_FILE
    keep.with_suffix('.new').write_text(json.dumps(listing, indent=2) + '\n', encoding='utf-8')
    os.replace(keep.with_suffix('.new'), keep)
    return serial


def in_force(config):
    """The web sites list in force: the ERP's last one, else the profile's own web.sites and web.media_sites (and its
    web.upload_sites and web.download_sites when it has them as lists). A list left out stays left out."""
    keep = Path(config['state']) / STATE_FILE
    try:
        return web_list(json.loads(keep.read_text(encoding='utf-8')))
    except (OSError, ValueError, Refused):
        pass
    profile = json.loads(Path(config['profile']).read_text(encoding='utf-8'))
    web = profile.get('web') or {}
    sites = [{k: s.get(k, [urlsplit_host(s.get('url'))] if k == 'hosts' else '') for k in SITE_KEYS}
             for s in web.get('sites') or [] if isinstance(s, dict)]
    out = {'sites': sites, 'media_sites': list(web.get('media_sites') or [])}
    for key in TICK_KEYS:
        if isinstance(web.get(key), list):
            out[key] = list(web[key])
    return out


def urlsplit_host(url):
    return (urlsplit(url or '').hostname or '').lower()


# ---------- LS_broadcast ----------

def thin_clients(config, runner=subprocess.run):
    """The online thin clients' private-network addresses (tag:thinclient, which only an administrator's approval
    gives), from this host's own `tailscale status --json`."""
    try:
        done = runner([config['tailscale'], 'status', '--json'], capture_output=True, timeout=20)
        status = json.loads(done.stdout or b'{}')
    except (OSError, ValueError, subprocess.SubprocessError):
        return []
    _addresses, thin = tclocalsend.tailnet_peers(status)
    return [p['address'] for p in thin][:NUDGE_PEERS_MAX]


def signed_nudge(config, what, runner=subprocess.run):
    """The datagram: the payload and its detached signature by the settings key."""
    payload = tclocalsend.make_nudge(what, int(time.time()), secrets.token_hex(16))
    env = dict(os.environ, **({'GNUPGHOME': config['gnupghome']} if config.get('gnupghome') else {}))
    done = runner(['gpg', '--batch', '--yes', '--local-user', config['key'], '--detach-sign', '--output', '-'],
                  input=payload, env=env, capture_output=True, timeout=30)
    if done.returncode != 0 or not done.stdout:
        raise Refused(500, 'sign_failed', 'the nudge could not be signed')
    return tclocalsend.nudge_datagram(payload, done.stdout)


def nudge(config, what, runner=subprocess.run, sender=None):
    """Tell every online thin client. Returns how many datagrams went out."""
    addresses = thin_clients(config, runner)
    if not addresses:
        return 0
    data = signed_nudge(config, what, runner)
    sent = 0
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        for address in addresses:
            try:
                (sender or sock.sendto)(data, (address, tclocalsend.PORT))
                sent += 1
            except OSError:
                pass
    return sent


# ---------- the service ----------

class Counter:
    """Publishes in the last hour (in memory: a restart forgets them, which only allows more)."""

    def __init__(self, limit, clock=time.monotonic):
        self.limit, self.clock, self.times = limit, clock, []

    def take(self):
        now = self.clock()
        self.times = [t for t in self.times if now - t < 3600]
        if len(self.times) >= self.limit:
            return False
        self.times.append(now)
        return True


def handler(config, counter, lock):
    class Publisher(BaseHTTPRequestHandler):
        timeout = 20
        server_version = 'thinclient-settings-publisher'
        sys_version = ''

        def log_message(self, *args):
            pass

        def answer(self, status, body):
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path == '/healthz':
                return self.answer(200, {'ok': True})
            if self.path == '/sites':
                problem = authorised(config, self.client_address[0], self.headers.get('Authorization'))
                if problem:
                    return self.answer(403 if problem == 'not_allowed_from' else 401, {'ok': False, 'code': problem})
                try:
                    return self.answer(200, dict(in_force(config), ok=True))
                except (OSError, ValueError):
                    return self.answer(500, {'ok': False, 'code': 'no_profile'})
            self.answer(404, {'ok': False, 'code': 'not_found'})

        def do_POST(self):
            if self.path != '/publish':
                return self.answer(404, {'ok': False, 'code': 'not_found'})
            problem = authorised(config, self.client_address[0], self.headers.get('Authorization'))
            if problem:
                log(f'refused {problem} from {self.client_address[0]}')
                return self.answer(403 if problem == 'not_allowed_from' else 401, {'ok': False, 'code': problem})
            try:
                length = int(self.headers.get('Content-Length') or 0)
            except ValueError:
                length = -1
            if not 0 < length <= BODY_MAX:
                return self.answer(400, {'ok': False, 'code': 'bad_request'})
            try:
                try:
                    listing = web_list(json.loads(self.rfile.read(length).decode('utf-8')))
                except (UnicodeDecodeError, ValueError):
                    raise Refused(400, 'bad_request', 'the body must be JSON') from None
                if not counter.take():
                    raise Refused(429, 'busy', 'too many publishes this hour')
                if not lock.acquire(timeout=30):
                    raise Refused(503, 'busy', 'another publish is running')
                try:
                    serial = publish(config, listing)
                    try:
                        told = nudge(config, ['settings'])
                    except Refused:
                        told = 0          # published: the thin clients take it at their next fetch
                finally:
                    lock.release()
            except Refused as error:
                log(f'refused {error.code}')
                return self.answer(error.status, {'ok': False, 'code': error.code, 'message': error.message})
            log(f'published serial {serial}; {told} thin clients told')
            return self.answer(200, {'ok': True, 'serial': serial, 'nudged': told})

        def do_PUT(self):
            self.answer(405, {'ok': False, 'code': 'not_found'})

        do_DELETE = do_PATCH = do_PUT
    return Publisher


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    command = argv[0] if argv else ''
    if command not in ('serve', 'sign', 'nudge') or (command == 'nudge' and argv[1:2] not in (['settings'], ['update'])):
        print(__doc__.split('\n\n')[2], file=sys.stderr)
        return 2
    try:
        config = settings(os.environ, os.environ.get('CREDENTIALS_DIRECTORY'), serving=command == 'serve')
    except SettingsError as error:
        print(f'thinclient-settings-publisher: {error}', file=sys.stderr)
        return 2
    if command == 'nudge':
        try:
            told = nudge(config, [argv[1]])
        except Refused as error:
            print(error.message, file=sys.stderr)
            return 3
        print(f'{told} thin clients told ({argv[1]})')
        return 0
    if command == 'sign':
        keep = Path(config['state']) / STATE_FILE
        try:
            listing = web_list(json.loads(keep.read_text(encoding='utf-8')))
            serial = publish(config, listing)
        except (OSError, ValueError) as exc:
            print(f'no list from the ERP yet, or it cannot be read ({type(exc).__name__}); sign with sign_settings.py',
                  file=sys.stderr)
            return 2
        except Refused as error:
            print(error.message, file=sys.stderr)
            return 3
        print(f'signed settings serial {serial} with the ERP\'s web sites list')
        return 0
    server = HTTPServer((config['bind'], config['port']), handler(config, Counter(config['per_hour']),
                                                                   threading.Lock()))
    log(f'listening on {config["bind"]}:{config["port"]} for {len(config["allow"])} address(es); '
        f'at most {config["per_hour"]} publishes an hour')
    server.serve_forever()
    return 0


if __name__ == '__main__':
    sys.exit(main())
