#!/usr/bin/env python3
"""The thin-client approval service (P234; owner, 13 December 2026): the only holder of a Headscale API key for the
admin's approvals of waiting thin clients in the ERP, next to the control server.

Why a service: Headscale v0.29.8 has no scoped API keys; any key can do everything (users, keys, policy, every node).
The ERP must not hold one. This service holds it, on the control server's host, and offers five operations only:

  POST /approve   {"code": "<the code the thin client shows>", "machine_key": "<32 hex>", "name": "<node name>"}
  POST /reject    {"code": "<the code>"}: the waiting request is turned down (Headscale's auth/reject)
  POST /renew     {"machine_key": "<32 hex>", "name": "<node name>"}: P366 step 4 (owner, 23 December 2026: "steps 3
                  and 4 on from day 1"), a thin client the ERP found proven by its TPM gets its expiry moved on, so it
                  stays on the private network; only a node that is a thin client, has that machine key and name, and
                  has not run out yet
  POST /approve-desktopclient   the same three fields, for a Windows client (P198), and "renew_key" if it has one; see below
  POST /renew-desktopclient   {"node_id": "<digits>", "machine_key": "<32 hex>", "name": "<node name>", "renew_key": "..."}: a Windows
                  client that is approved now gets one full period from now (P198); see below
  GET  /healthz

Headscale 0.29.8 cannot list waiting requests, so the ERP's list of waiting thin clients comes from the thin clients
themselves (each sends the ERP its code, name and machine key while it waits); this service only acts on a code.

`/renew` finds the one node with that machine key and name, checks it has the thin-client tag and no other and that its
expiry has not passed (a node that ran out is approved again, by the admin or by its TPM proof through `/approve`), and
sets its expiry HEADSCALE_THINCLIENT_EXPIRY_DAYS from now. It counts its own renewals per UTC day and refuses past
`RENEWALS_PER_DAY_MAX`.

`/approve` registers the waiting request under one Headscale user (`HEADSCALE_USER`, which the policy gives no rights,
so a node is nothing until it is tagged), checks that the node it got is the thin client that announced itself (its
machine key starts with `machine_key`, its name is `name` and has the thin clients' form, it has no tag but
`tag:thinclient`), then gives it `tag:thinclient` and its expiry. `/reject` does nothing else than turn the request
down; it registers nothing. The tag is a constant: no request can ask for
another. A node that fails a check is removed (a new one) or expired (one that had the tag), and the request refused.

`/approve-desktopclient` (P198; owner, 24 December 2026) approves a Windows client with the same steps and checks and
its own tag, `tag:desktopclient`. Which of the two a device becomes is decided by the path the ERP calls, so by what the
administrator approves, never by what the device says of itself. The device's name only has to agree with it: a Windows
client's name (`wc-` and eight hex digits) is refused by `/approve`, a thin client's by `/approve-desktopclient`
(`not_a_desktop_client`), and a device that already has the other tag is refused by both. The daily limit counts both.

`/renew-desktopclient` (P198; owner, 25 December 2026) moves the expiry of one Windows client on: the very node the ERP
was given at the approval (its id, machine key and name all agree, else `unknown_node`: removed, or approved again), with
`tag:desktopclient` and no other tag and a Windows client's name (`not_a_desktop_client`), and not run out or ended by an
administrator (`node_expired`: Headscale itself would bring such a node back, so it is checked here, just before the
change). The new end is always HEADSCALE_DESKTOPCLIENT_EXPIRY_DAYS from now: never longer, never shorter than the present
one, and not twice within 20 hours (`renewed_recently`). It never registers or tags. Whether the request comes from that
PC, and for which person, is the ERP's to decide (the PC proves itself to the ERP with its own key). It has a count of its
own per UTC day under `RENEWALS_PER_DAY_MAX`.

`renew_key` is the public half of that key: 64 hex digits (Ed25519, kept by Windows) or `p256:04` and 128 (in the PC's
security chip). The service keeps its kind and SHA-256 with the approval (`desktopclient-keys.json` in the state folder) and
refuses a renewal that names another key or none (`key_changed`): a new key needs an administrator's approval. A client approved
before this was recorded gets its key recorded at its first renewal. A file that cannot be read stops the Windows clients'
approvals and renewals (`keys_unreadable`) and nothing else.

Who may call it: only the addresses in `APPROVAL_ALLOW_FROM` (the ERP's), with the ERP's token as a bearer token; the
service keeps only the token's SHA-256. It counts its own approvals per UTC day and refuses past
`APPROVALS_PER_DAY_MAX`, whatever the ERP's setting, so a stolen ERP token approves at most that many a day.

Settings (environment, `/etc/headscale-thinclient-approval.env`; the unit `systemd/headscale-thinclient-approval.service`):

  APPROVAL_BIND           required: one address to listen on (the host's private-network address), never 0.0.0.0
  APPROVAL_PORT           8087 (1024 to 65535)
  APPROVAL_ALLOW_FROM     required: the ERP's addresses, comma-separated
  HEADSCALE_URL           required: Headscale's own address, http on a private address or https
  HEADSCALE_USER          thinclient-approvals: the Headscale user the waiting node is registered under
  THINCLIENT_NAME_PREFIX  thinclient: the thin clients' `hostname_prefix`; names are <prefix>[-<6 hex>][-weak][-d<N>]
  APPROVALS_PER_DAY_MAX   100 (1 to 100)
  RENEWALS_PER_DAY_MAX    500 (1 to 2000): P366, thin clients renew once per start; the Windows clients' renewals have
                          the same limit and their own count
  HEADSCALE_THINCLIENT_EXPIRY_DAYS  30 (1 to 365), the same setting as expire_thinclients.py
  HEADSCALE_DESKTOPCLIENT_EXPIRY_DAYS  30 (1 to 365), the same for Windows clients

Secrets come as systemd credentials (`LoadCredential=`), never in the environment: `headscale-api-key` (the Headscale
API key) and `erp-token-sha256` (64 hex digits). Logs carry the time, the result, the node id and name, never a code,
a key or the token. Standard library only.
"""
import collections
import datetime
import hashlib
import hmac
import ipaddress
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import desktopclient_approval  # noqa: E402  (the file beside this one)

TAG = 'tag:thinclient'                      # the only tag /approve ever gives (a Windows client's: the module below)
AUTH_PREFIX = 'hskey-authreq-'
CODE = re.compile(r'[A-Za-z0-9_-]{8,64}')
MACHINE_KEY = re.compile(r'[0-9a-f]{32}')
NAME = re.compile(r'[a-z][a-z0-9-]{0,62}')
BODY_MAX = 1024
TIMEOUT = 15
PER_DAY = (1, 100, 100)
RENEW_PER_DAY = (1, 2000, 500)
EXPIRY_DAYS = (1, 365, 30)
PORT = (1024, 65535, 8087)


class SettingsError(ValueError):
    pass


class Refused(Exception):
    def __init__(self, status, code, message):
        super().__init__(message)
        self.status, self.code = status, code


def _number(env, name, limits):
    low, high, default = limits
    raw = env.get(name, '')
    try:
        value = int(raw) if raw != '' else default
    except ValueError:
        raise SettingsError(f'{name}: a whole number from {low} to {high}')
    if not low <= value <= high:
        raise SettingsError(f'{name}: {value} is outside {low} to {high}')
    return value


def _address(text, name):
    try:
        return ipaddress.ip_address(text.strip())
    except ValueError:
        raise SettingsError(f'{name}: {text!r} is not an IP address')


def headscale_url(value):
    parts = urllib.parse.urlsplit(value or '')
    if parts.username or parts.password or parts.query or parts.fragment or parts.path not in ('', '/'):
        raise SettingsError('HEADSCALE_URL must be a plain address')
    host = parts.hostname or ''
    if parts.scheme == 'https' and re.fullmatch(r'[a-z0-9.-]+', host):
        return f'https://{parts.netloc}'
    if parts.scheme == 'http':
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            address = None
        if address and (address.is_private or address.is_loopback or address in ipaddress.ip_network('100.64.0.0/10')):
            return f'http://{parts.netloc}'
    raise SettingsError('HEADSCALE_URL must be https, or http on a private address')


def settings(env, credentials):
    """Checked settings from the environment and the credentials folder; SettingsError names no secret."""
    bind = _address(env.get('APPROVAL_BIND', ''), 'APPROVAL_BIND')
    if bind.is_unspecified:
        raise SettingsError('APPROVAL_BIND must be one address, never 0.0.0.0 or ::')
    allow = [_address(a, 'APPROVAL_ALLOW_FROM') for a in env.get('APPROVAL_ALLOW_FROM', '').split(',') if a.strip()]
    if not allow:
        raise SettingsError('APPROVAL_ALLOW_FROM: at least one address (the ERP)')
    user = env.get('HEADSCALE_USER') or 'thinclient-approvals'
    if not re.fullmatch(r'[A-Za-z0-9._@-]{1,64}', user):
        raise SettingsError('HEADSCALE_USER must be a Headscale user name')
    prefix = env.get('THINCLIENT_NAME_PREFIX') or 'thinclient'
    if not re.fullmatch(r'[a-z][a-z0-9-]{0,30}', prefix):
        raise SettingsError('THINCLIENT_NAME_PREFIX must be the thin clients\' hostname_prefix')

    def secret(name):
        try:
            with open(os.path.join(credentials or '', name), encoding='utf-8') as handle:
                return handle.read().strip()
        except OSError:
            raise SettingsError(f'the credential {name} is missing (LoadCredential=)')
    api_key = secret('headscale-api-key')
    if not re.fullmatch(r'[A-Za-z0-9._-]{20,200}', api_key):
        raise SettingsError('the credential headscale-api-key is not a Headscale API key')
    token_sha256 = secret('erp-token-sha256').lower()
    if not re.fullmatch(r'[0-9a-f]{64}', token_sha256):
        raise SettingsError('the credential erp-token-sha256 must be 64 hexadecimal digits')
    return {'bind': str(bind), 'port': _number(env, 'APPROVAL_PORT', PORT), 'allow': allow,
            'headscale': headscale_url(env.get('HEADSCALE_URL')), 'user': user, 'prefix': prefix,
            'per_day': _number(env, 'APPROVALS_PER_DAY_MAX', PER_DAY),
            'renew_per_day': _number(env, 'RENEWALS_PER_DAY_MAX', RENEW_PER_DAY),
            'expiry_days': _number(env, 'HEADSCALE_THINCLIENT_EXPIRY_DAYS', EXPIRY_DAYS),
            'desktop_expiry_days': _number(env, desktopclient_approval.EXPIRY_SETTING, EXPIRY_DAYS),
            'api_key': api_key, 'token_sha256': token_sha256}


def thin_client_name(name, prefix):
    """A PC's node name, or a desk's of a multi-desk PC (<PC's node name>-d<N>): each is approved with its own code."""
    return bool(re.fullmatch(re.escape(prefix) + r'(-[0-9a-f]{6})?(-weak)?(-d[1-9])?', name or ''))


# What /approve and /approve-desktopclient differ in: the tag given, the names taken, the refusal and the expiry.
Kind = collections.namedtuple('Kind', 'tag name_ok refusal what expiry')
THIN_CLIENT = Kind(TAG, thin_client_name, 'not_a_thin_client', 'thin client', 'expiry_days')
DESKTOP_CLIENT = Kind(desktopclient_approval.TAG, desktopclient_approval.name_ok, desktopclient_approval.REFUSAL,
                      desktopclient_approval.WHAT, 'desktop_expiry_days')


def request_fields(body):
    """The three fields of an approval, checked; anything else in the request is refused (a tag included)."""
    try:
        data = json.loads(body.decode('utf-8'))
    except (UnicodeDecodeError, ValueError):
        raise Refused(400, 'bad_request', 'not JSON')
    if not isinstance(data, dict) or set(data) != {'code', 'machine_key', 'name'}:
        raise Refused(400, 'bad_request', 'exactly code, machine_key and name')
    code, key, name = data['code'], data['machine_key'], data['name']
    if not (isinstance(code, str) and CODE.fullmatch(code) and isinstance(key, str) and MACHINE_KEY.fullmatch(key)
            and isinstance(name, str) and NAME.fullmatch(name)):
        raise Refused(400, 'bad_request', 'a field is not in its form')
    return code, key, name


def renew_fields(body):
    """The two fields of a renewal (P366), checked; anything else in the request is refused."""
    try:
        data = json.loads(body.decode('utf-8'))
    except (UnicodeDecodeError, ValueError):
        raise Refused(400, 'bad_request', 'not JSON')
    if not isinstance(data, dict) or set(data) != {'machine_key', 'name'}:
        raise Refused(400, 'bad_request', 'exactly machine_key and name')
    key, name = data['machine_key'], data['name']
    if not (isinstance(key, str) and MACHINE_KEY.fullmatch(key) and isinstance(name, str) and NAME.fullmatch(name)):
        raise Refused(400, 'bad_request', 'a field is not in its form')
    return key, name


def reject_fields(body):
    """The one field of a refusal, checked; anything else in the request is refused."""
    try:
        data = json.loads(body.decode('utf-8'))
    except (UnicodeDecodeError, ValueError):
        raise Refused(400, 'bad_request', 'not JSON')
    if not isinstance(data, dict) or set(data) != {'code'} or not (
            isinstance(data['code'], str) and CODE.fullmatch(data['code'])):
        raise Refused(400, 'bad_request', 'exactly code')
    return data['code']


def _field(node, *names):
    for name in names:
        if node.get(name) not in (None, ''):
            return node.get(name)
    return None


class Headscale:
    """Headscale's REST API with the service's key; errors carry the status only."""

    def __init__(self, base, key, opener=None):
        self.base, self._key, self._open = base.rstrip('/'), key, opener or urllib.request.urlopen

    def call(self, method, path, body=None, query=None):
        url = self.base + '/api/v1/' + path + ('?' + urllib.parse.urlencode(query) if query else '')
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(url, data=data, method=method, headers={
            'Authorization': 'Bearer ' + self._key, 'Accept': 'application/json',
            **({'Content-Type': 'application/json'} if data is not None else {})})
        try:
            with self._open(request, timeout=TIMEOUT) as answer:
                text = answer.read().decode('utf-8', 'replace')
        except urllib.error.HTTPError as error:
            raise Refused(error.code, 'headscale_refused', f'Headscale answered {error.code}') from None
        except (urllib.error.URLError, OSError, ValueError):
            raise Refused(502, 'headscale_unreachable', 'Headscale could not be reached') from None
        try:
            return json.loads(text) if text.strip() else {}
        except ValueError:
            raise Refused(502, 'headscale_unreachable', 'Headscale sent no JSON') from None


class Counter:
    """Approvals per UTC day, in a small file in the state folder (systemd StateDirectory=)."""

    def __init__(self, path):
        self.path = path

    def today(self, now):
        day = now.strftime('%Y-%m-%d')
        try:
            with open(self.path, encoding='utf-8') as handle:
                data = json.load(handle)
            return day, int(data.get(day, 0)) if isinstance(data, dict) else 0
        except (OSError, ValueError, TypeError):
            return day, 0

    def add(self, now):
        day, count = self.today(now)
        tmp = self.path + '.new'
        with open(tmp, 'w', encoding='utf-8') as handle:
            json.dump({day: count + 1}, handle)
        os.replace(tmp, self.path)
        return count + 1


def approve(config, client, counter, code, machine_key, name, now=None, kind=THIN_CLIENT, keep=None):
    """Register the waiting request, check the node, tag it as its kind. Returns the node's id and name. keep(node id) is
    called when the node passed the checks, before it gets its tag."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    if not kind.name_ok(name, config['prefix']):
        raise Refused(409, kind.refusal, f'the name is not a {kind.what}\'s')
    if counter.today(now)[1] >= config['per_day']:
        raise Refused(429, 'daily_limit', 'the service\'s own daily limit is reached')
    try:
        node = client.call('POST', 'auth/register', {'user': config['user'], 'authId': AUTH_PREFIX + code}).get('node')
    except Refused as error:
        if error.code == 'headscale_refused':
            raise Refused(404, 'unknown_code', 'no waiting request has this code (approved, expired or mistyped)')
        raise
    node = node if isinstance(node, dict) else {}
    node_id = str(_field(node, 'id') or '')
    if not re.fullmatch(r'[0-9]{1,12}', node_id):
        raise Refused(502, 'headscale_unreachable', 'Headscale returned no node')
    got_key = str(_field(node, 'machineKey', 'machine_key') or '')
    got_name = str(_field(node, 'name', 'givenName', 'given_name') or '')
    tags = [t for t in (node.get('tags') or []) if isinstance(t, str)]
    problem = None
    if not got_key.startswith('mkey:' + machine_key):
        problem = Refused(409, 'key_mismatch', 'the node is not the one that announced this code')
    elif got_name != name or not kind.name_ok(got_name, config['prefix']) or set(tags) - {kind.tag}:
        problem = Refused(409, kind.refusal, f'the node is not a {kind.what}')
    if problem:
        try:
            if tags:   # a node that had a tag before: it only loses its session
                client.call('POST', f'node/{node_id}/expire')
            else:      # new, owned by the service user with no rights: removed
                client.call('DELETE', f'node/{node_id}')
        except Refused:
            pass
        log(f'refused {problem.code}: node {node_id} ({got_name or "?"}) undone')
        raise problem
    if keep:
        keep(node_id)
    client.call('POST', f'node/{node_id}/tags', {'tags': [kind.tag]})
    until = now + datetime.timedelta(days=config[kind.expiry])
    client.call('POST', f'node/{node_id}/expire', query={'expiry': until.strftime('%Y-%m-%dT%H:%M:%SZ')})
    count = counter.add(now)
    log(f'approved: node {node_id} ({got_name}) as {kind.tag} until {until:%Y-%m-%d}; {count} today')
    return {'ok': True, 'node_id': node_id, 'name': got_name, 'until': until.strftime('%Y-%m-%d'),
            'approved_today': count}


def _expiry(value):
    """Headscale's expiry (RFC 3339, nanoseconds possible) as an aware datetime; None for none (no expiry)."""
    text = str(value or '')
    match = re.fullmatch(r'(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(\.\d+)?(Z|[+-]\d{2}:\d{2})', text)
    if not match or text.startswith('0001-'):
        return None
    zone = '+00:00' if match.group(3) == 'Z' else match.group(3)
    return datetime.datetime.fromisoformat(match.group(1) + zone)


def renew(config, client, counter, machine_key, name, now=None):
    """P366 step 4: move a proven thin client's expiry on. Returns its id and the new expiry."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    if not thin_client_name(name, config['prefix']) or re.search(r'-d[1-9]$', name):   # a desk has no TPM to renew by
        raise Refused(409, 'not_a_thin_client', 'the name is not a thin client\'s')
    if counter.today(now)[1] >= config['renew_per_day']:
        raise Refused(429, 'daily_limit', 'the service\'s own daily limit of renewals is reached')
    nodes = client.call('GET', 'node').get('nodes') or []
    found = [n for n in nodes if isinstance(n, dict)
             and str(_field(n, 'machineKey', 'machine_key') or '').startswith('mkey:' + machine_key)
             and str(_field(n, 'name', 'givenName', 'given_name') or '') == name]
    if len(found) != 1:
        raise Refused(404, 'unknown_node', 'no single node has this machine key and name')
    node = found[0]
    node_id = str(_field(node, 'id') or '')
    tags = [t for t in (node.get('tags') or []) if isinstance(t, str)]
    if not re.fullmatch(r'[0-9]{1,12}', node_id) or set(tags) != {TAG}:
        raise Refused(409, 'not_a_thin_client', 'the node is not a thin client')
    ends = _expiry(node.get('expiry'))
    if ends is not None and ends <= now:
        raise Refused(409, 'node_expired', 'the node ran out: it is approved again, not renewed')
    until = now + datetime.timedelta(days=config['expiry_days'])
    client.call('POST', f'node/{node_id}/expire', query={'expiry': until.strftime('%Y-%m-%dT%H:%M:%SZ')})
    count = counter.add(now)
    log(f'renewed: node {node_id} ({name}) until {until:%Y-%m-%d}; {count} today')
    return {'ok': True, 'node_id': node_id, 'name': name, 'until': until.strftime('%Y-%m-%d')}


def renew_desktop_client(config, client, counter, node_id, machine_key, name, now=None, renew_key='', keys=None):
    """P198: one full period from now for a Windows client that is approved now. Returns its id, name and new end."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    kind = DESKTOP_CLIENT
    if not kind.name_ok(name, config['prefix']):
        raise Refused(409, kind.refusal, f'the name is not a {kind.what}\'s')
    if counter.today(now)[1] >= config['renew_per_day']:
        raise Refused(429, 'daily_limit', 'the service\'s own daily limit of renewals is reached')
    nodes = client.call('GET', 'node').get('nodes') or []
    found = [n for n in nodes if isinstance(n, dict) and str(_field(n, 'id') or '') == node_id
             and str(_field(n, 'machineKey', 'machine_key') or '').startswith('mkey:' + machine_key)
             and str(_field(n, 'name', 'givenName', 'given_name') or '') == name]
    if len(found) != 1:
        raise Refused(404, 'unknown_node', 'no node has this id, machine key and name')
    node = found[0]
    if node.get('tags') != [kind.tag]:
        raise Refused(409, kind.refusal, f'the node is not a {kind.what}')
    ends = _expiry(node.get('expiry'))
    if ends is None and not str(node.get('expiry') or '0001-').startswith('0001-'):
        raise Refused(502, 'headscale_unreachable', 'Headscale sent an expiry that cannot be read')   # never guessed
    if ends is not None and ends <= now:
        raise Refused(409, 'node_expired', 'the node ran out or was ended: it is approved again, not renewed')
    known = keys.same(node_id, renew_key) if keys else True
    if known is False:
        raise Refused(409, 'key_changed', 'it was approved with another signing key: it is approved again, not renewed')
    until = now + datetime.timedelta(days=config[kind.expiry])
    if ends is not None and ends > until - datetime.timedelta(hours=desktopclient_approval.RENEW_AGAIN_HOURS):
        raise Refused(409, 'renewed_recently', 'it has almost a full period, or more, already')
    if known is None and renew_key:
        keys.keep(node_id, renew_key, {str(_field(n, 'id') or '') for n in nodes if isinstance(n, dict)})
    client.call('POST', f'node/{node_id}/expire', query={'expiry': until.strftime('%Y-%m-%dT%H:%M:%SZ')})
    count = counter.add(now)
    log(f'renewed: node {node_id} ({name}) as {kind.tag} until {until:%Y-%m-%d}; {count} today')
    return {'ok': True, 'node_id': node_id, 'name': name, 'until': until.strftime('%Y-%m-%d')}


def reject(client, code):
    """Turn the waiting request down. Headscale answers an error for a code it does not have: unknown_code."""
    try:
        client.call('POST', 'auth/reject', {'authId': AUTH_PREFIX + code})
    except Refused as error:
        if error.code == 'headscale_refused':
            raise Refused(404, 'unknown_code', 'no waiting request has this code')
        raise
    log('rejected a waiting request')
    return {'ok': True}


def log(text):
    print(f'{datetime.datetime.now(datetime.timezone.utc):%Y-%m-%dT%H:%M:%SZ} {text}', flush=True)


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


def handler(config, client, counter, renewals=None, desktop_renewals=None, keys=None):
    class Approval(BaseHTTPRequestHandler):
        timeout = 10
        server_version = 'thinclient-approval'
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
            self.answer(404, {'ok': False, 'code': 'not_found'})

        def do_POST(self):
            if self.path not in ('/approve', '/approve-desktopclient', '/reject', '/renew',
                                 '/renew-desktopclient'):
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
                body = self.rfile.read(length)
                if self.path == '/reject':
                    return self.answer(200, reject(client, reject_fields(body)))
                if self.path == '/renew':
                    key, name = renew_fields(body)
                    return self.answer(200, renew(config, client, renewals or counter, key, name))
                if self.path.endswith('-desktopclient') and keys and not keys.readable():
                    raise Refused(503, 'keys_unreadable', 'the file with the signing keys cannot be read')
                if self.path == '/renew-desktopclient':
                    fields = desktopclient_approval.renew_fields(body)
                    if not fields:
                        raise Refused(400, 'bad_request', 'node_id, machine_key, name and renew_key')
                    *node, renew_key = fields
                    return self.answer(200, renew_desktop_client(config, client, desktop_renewals or counter, *node,
                                                                 renew_key=renew_key, keys=keys))
                if self.path == '/approve-desktopclient':
                    fields, renew_key = desktopclient_approval.approve_fields(body) or (None, '')
                    code, key, name = request_fields(json.dumps(fields).encode())
                    keep = (lambda node_id: keys.keep(node_id, renew_key)) if keys else None
                    return self.answer(200, approve(config, client, counter, code, key, name, kind=DESKTOP_CLIENT, keep=keep))
                code, key, name = request_fields(body)
                return self.answer(200, approve(config, client, counter, code, key, name))
            except Refused as error:
                if error.code in ('bad_request', 'daily_limit', 'unknown_code', 'headscale_unreachable',
                                  'headscale_refused', 'unknown_node', 'node_expired', 'renewed_recently', 'key_changed',
                                  'keys_unreadable'):
                    log(f'refused {error.code}')
                return self.answer(error.status, {'ok': False, 'code': error.code})

        def do_PUT(self):
            self.answer(405, {'ok': False, 'code': 'not_found'})

        do_DELETE = do_PATCH = do_PUT
    return Approval


def main():
    try:
        config = settings(os.environ, os.environ.get('CREDENTIALS_DIRECTORY'))
    except SettingsError as error:
        print(f'thinclient-approval: {error}', file=sys.stderr)
        return 2
    state = os.environ.get('STATE_DIRECTORY') or '/var/lib/headscale-thinclient-approval'
    client = Headscale(config['headscale'], config['api_key'])
    counter = Counter(os.path.join(state.split(':')[0], 'approvals-per-day.json'))
    renewals = Counter(os.path.join(state.split(':')[0], 'renewals-per-day.json'))
    desktop = Counter(os.path.join(state.split(':')[0], 'desktopclient-renewals-per-day.json'))
    keys = desktopclient_approval.Keys(os.path.join(state.split(':')[0], 'desktopclient-keys.json'))
    server = HTTPServer((config['bind'], config['port']),
                        handler(config, client, counter, renewals, desktop, keys))   # one at a time
    log(f'listening on {config["bind"]}:{config["port"]} for {len(config["allow"])} address(es); '
        f'at most {config["per_day"]} approvals a day')
    server.serve_forever()
    return 0


if __name__ == '__main__':
    sys.exit(main())
