#!/usr/bin/env python3
"""The thin-client approval service (P234; owner, 13 December 2026): the only holder of a Headscale API key for the
admin's approvals of waiting thin clients in the ERP, next to the control server.

Why a service: Headscale v0.29.8 has no scoped API keys; any key can do everything (users, keys, policy, every node).
The ERP must not hold one. This service holds it, on the control server's host, and offers two operations only:

  POST /approve   {"code": "<the code the thin client shows>", "machine_key": "<32 hex>", "name": "<node name>"}
  POST /reject    {"code": "<the code>"}: the waiting request is turned down (Headscale's auth/reject)
  GET  /healthz

Headscale 0.29.8 cannot list waiting requests, so the ERP's list of waiting thin clients comes from the thin clients
themselves (each sends the ERP its code, name and machine key while it waits); this service only acts on a code.

`/approve` registers the waiting request under one Headscale user (`HEADSCALE_USER`, which the policy gives no rights,
so a node is nothing until it is tagged), checks that the node it got is the thin client that announced itself (its
machine key starts with `machine_key`, its name is `name` and has the thin clients' form, it has no tag but
`tag:thinclient`), then gives it `tag:thinclient` and its expiry. `/reject` does nothing else than turn the request
down; it registers nothing. The tag is a constant: no request can ask for
another. A node that fails a check is removed (a new one) or expired (one that had the tag), and the request refused.

Who may call it: only the addresses in `APPROVAL_ALLOW_FROM` (the ERP's), with the ERP's token as a bearer token; the
service keeps only the token's SHA-256. It counts its own approvals per UTC day and refuses past
`APPROVALS_PER_DAY_MAX`, whatever the ERP's setting, so a stolen ERP token approves at most that many a day.

Settings (environment, `/etc/headscale-thinclient-approval.env`; the unit `systemd/headscale-thinclient-approval.service`):

  APPROVAL_BIND           required: one address to listen on (the host's private-network address), never 0.0.0.0
  APPROVAL_PORT           8087 (1024 to 65535)
  APPROVAL_ALLOW_FROM     required: the ERP's addresses, comma-separated
  HEADSCALE_URL           required: Headscale's own address, http on a private address or https
  HEADSCALE_USER          thinclient-approvals: the Headscale user the waiting node is registered under
  THINCLIENT_NAME_PREFIX  thinclient: the thin clients' `hostname_prefix`; names are <prefix>[-<6 hex>][-weak]
  APPROVALS_PER_DAY_MAX   100 (1 to 100)
  HEADSCALE_THINCLIENT_EXPIRY_DAYS  30 (1 to 365), the same setting as expire_thinclients.py

Secrets come as systemd credentials (`LoadCredential=`), never in the environment: `headscale-api-key` (the Headscale
API key) and `erp-token-sha256` (64 hex digits). Logs carry the time, the result, the node id and name, never a code,
a key or the token. Standard library only.

Phones' join keys (P241; owner, 14 December 2026: only this narrow service makes them; #225 plan 7911990094, reviewed
in 7912164769). On only when the credential `erp-phone-token-sha256` is given (the drop-in
`systemd/headscale-thinclient-approval.service.d/phones.conf`); without it the four paths answer 404. They take only
that second token, and `/approve` and `/reject` only the first, so a leaked token of one kind opens nothing of the other:

  POST /phone-key          {"tag": "tag:phone", "seconds": 60..3600, "ephemeral": true}: one single-use, ephemeral
                           `tag:phone` key under `PHONE_KEY_USER`; answers {"ok", "key", "id", "created"}
  POST /phone-key-ack      {"id"}: the ERP recorded the key's person; a key not acknowledged within 120 s is expired
  POST /phone-key-expire   {"id"}: only a key this service made (never a thin client's or a hand-made one)
  POST /phone-nodes-remove {"keys": [{"id", "created"}, ...]}: expires those of these keys that may still be used, then
                           deletes the nodes tagged exactly `tag:phone` that joined with one of these keys, matched on
                           the key's id **and** its `createdAt` (a rebuilt Headscale restarts its ids). What fails is
                           kept in the pending file and tried again at every check until it succeeds

  PHONE_KEY_USER          phone-keys: a dedicated Headscale user outside group:admins (never `admin`, never a person's
                          sign-in name), so a node that ever came up untagged has no rights
  PHONE_KEYS_PER_DAY_MAX  100 (1 to 1000): every key made counts, in its own counter file

The pending file in the state folder holds each key's id, `createdAt`, expiry and whether it was acknowledged, and the
id and `createdAt` of every key whose removal is not finished (`end`); never a key.
"""
import datetime
import hashlib
import hmac
import http.client
import ipaddress
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer

TAG = 'tag:thinclient'                      # the only tag this service ever gives
AUTH_PREFIX = 'hskey-authreq-'
CODE = re.compile(r'[A-Za-z0-9_-]{8,64}')
MACHINE_KEY = re.compile(r'[0-9a-f]{32}')
NAME = re.compile(r'[a-z][a-z0-9-]{0,62}')
BODY_MAX = 1024
TIMEOUT = 15
PER_DAY = (1, 100, 100)
EXPIRY_DAYS = (1, 365, 30)
PORT = (1024, 65535, 8087)
PHONE_TAG = 'tag:phone'                     # the only tag a phone's key ever carries
PHONE_SECONDS = (60, 3600)
PHONE_PER_DAY = (1, 1000, 100)
PHONE_ACK_SECONDS = 120                     # fixed: longer than the ERP's 20-second timeout
PHONE_REMOVE_MAX = 200
PHONE_BODY_MAX = 16384                      # 200 key ids with their times
PHONE_PATHS = ('/phone-key', '/phone-key-ack', '/phone-key-expire', '/phone-nodes-remove')
KEY_ID = re.compile(r'[0-9]{1,12}')
CREATED = re.compile(r'(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(\.\d{1,9})?Z')
USER = re.compile(r'[A-Za-z0-9._@-]{1,64}')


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
    if not USER.fullmatch(user):
        raise SettingsError('HEADSCALE_USER must be a Headscale user name')
    # Review 7912164769, blocker 1: never the Devices page's `admin` (in group:admins, which reaches every node) nor a
    # person's sign-in name; a node that ever came up without its tag must have no rights.
    phone_user = env.get('PHONE_KEY_USER') or 'phone-keys'
    if not USER.fullmatch(phone_user) or '@' in phone_user or phone_user in ('admin', user):
        raise SettingsError('PHONE_KEY_USER must be its own Headscale user, outside group:admins (not admin, not a '
                            'person, not HEADSCALE_USER)')
    prefix = env.get('THINCLIENT_NAME_PREFIX') or 'thinclient'
    if not re.fullmatch(r'[a-z][a-z0-9-]{0,30}', prefix):
        raise SettingsError('THINCLIENT_NAME_PREFIX must be the thin clients\' hostname_prefix')

    def secret(name, optional=False):
        if optional and not os.path.exists(os.path.join(credentials or '', name)):
            return None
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
    phone_sha256 = secret('erp-phone-token-sha256', optional=True)
    if phone_sha256 is not None:
        phone_sha256 = phone_sha256.lower()
        if not re.fullmatch(r'[0-9a-f]{64}', phone_sha256) or phone_sha256 == token_sha256:
            raise SettingsError('the credential erp-phone-token-sha256 must be 64 hexadecimal digits, of its own token')
    return {'bind': str(bind), 'port': _number(env, 'APPROVAL_PORT', PORT), 'allow': allow,
            'headscale': headscale_url(env.get('HEADSCALE_URL')), 'user': user, 'prefix': prefix,
            'per_day': _number(env, 'APPROVALS_PER_DAY_MAX', PER_DAY),
            'expiry_days': _number(env, 'HEADSCALE_THINCLIENT_EXPIRY_DAYS', EXPIRY_DAYS),
            'api_key': api_key, 'token_sha256': token_sha256, 'phone_token_sha256': phone_sha256,
            'phone_user': phone_user, 'phone_per_day': _number(env, 'PHONE_KEYS_PER_DAY_MAX', PHONE_PER_DAY)}


def thin_client_name(name, prefix):
    return bool(re.fullmatch(re.escape(prefix) + r'(-[0-9a-f]{6})?(-weak)?', name or ''))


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
        except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError):
            raise Refused(502, 'headscale_unreachable', 'Headscale could not be reached') from None
        try:
            found = json.loads(text)
        except ValueError:
            found = None
        if not isinstance(found, dict):   # an empty answer too: Headscale answers at least {}
            raise Refused(502, 'headscale_unreachable', 'Headscale sent no JSON object')
        return found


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


def approve(config, client, counter, code, machine_key, name, now=None):
    """Register the waiting request, check the node, tag it as a thin client. Returns the node's id and name."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    if not thin_client_name(name, config['prefix']):
        raise Refused(409, 'not_a_thin_client', 'the name is not a thin client\'s')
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
    elif got_name != name or not thin_client_name(got_name, config['prefix']) or set(tags) - {TAG}:
        problem = Refused(409, 'not_a_thin_client', 'the node is not a thin client')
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
    client.call('POST', f'node/{node_id}/tags', {'tags': [TAG]})
    until = now + datetime.timedelta(days=config['expiry_days'])
    client.call('POST', f'node/{node_id}/expire', query={'expiry': until.strftime('%Y-%m-%dT%H:%M:%SZ')})
    count = counter.add(now)
    log(f'approved: node {node_id} ({got_name}) as {TAG} until {until:%Y-%m-%d}; {count} today')
    return {'ok': True, 'node_id': node_id, 'name': got_name, 'until': until.strftime('%Y-%m-%d'),
            'approved_today': count}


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


def _json(body):
    try:
        data = json.loads(body.decode('utf-8'))
    except (UnicodeDecodeError, ValueError):
        raise Refused(400, 'bad_request', 'not JSON')
    if not isinstance(data, dict):
        raise Refused(400, 'bad_request', 'not an object')
    return data


def created_at(value):
    """Headscale's `createdAt`, to the second, as `YYYY-MM-DDTHH:MM:SSZ`; '' when it is not in that form."""
    match = CREATED.fullmatch(value) if isinstance(value, str) else None
    return match.group(1) + 'Z' if match else ''


def _key_id(value):
    value = str(value) if isinstance(value, (str, int)) and not isinstance(value, bool) else ''
    if not KEY_ID.fullmatch(value):
        raise Refused(400, 'bad_request', 'a key id is a number')
    return value


def phone_key_fields(body):
    """Exactly {"tag": "tag:phone", "seconds": 60..3600, "ephemeral": true}; anything else is refused."""
    data = _json(body)
    seconds = data.get('seconds')
    if set(data) != {'tag', 'seconds', 'ephemeral'} or data['tag'] != PHONE_TAG or data['ephemeral'] is not True \
            or isinstance(seconds, bool) or not isinstance(seconds, int) or not PHONE_SECONDS[0] <= seconds <= PHONE_SECONDS[1]:
        raise Refused(400, 'bad_request', 'exactly tag:phone, 60 to 3600 seconds and ephemeral')
    return seconds


def id_fields(body):
    data = _json(body)
    if set(data) != {'id'}:
        raise Refused(400, 'bad_request', 'exactly id')
    return _key_id(data['id'])


def remove_fields(body):
    """{"keys": [{"id", "created"}, ...]}, 1 to 200 of them: the set of (id, createdAt) pairs."""
    data = _json(body)
    keys = data.get('keys')
    if set(data) != {'keys'} or not isinstance(keys, list) or not 1 <= len(keys) <= PHONE_REMOVE_MAX:
        raise Refused(400, 'bad_request', 'exactly keys, 1 to 200 of them')
    out = set()
    for item in keys:
        if not isinstance(item, dict) or set(item) != {'id', 'created'} or not created_at(item['created']):
            raise Refused(400, 'bad_request', 'each key is an id and its createdAt')
        out.add((_key_id(item['id']), created_at(item['created'])))
    return out


class Pending:
    """The phone keys this service made, in a small file in the state folder: id, createdAt, expiry, made, acknowledged.
    Never a key."""

    def __init__(self, path):
        self.path = path

    def load(self):
        try:
            with open(self.path, encoding='utf-8') as handle:
                data = json.load(handle)
            return [e for e in data if isinstance(e, dict) and KEY_ID.fullmatch(str(e.get('id')))] \
                if isinstance(data, list) else []
        except (OSError, ValueError, TypeError):
            return []

    def save(self, entries):
        tmp = self.path + '.new'
        with open(tmp, 'w', encoding='utf-8') as handle:
            json.dump(entries, handle)
        os.replace(tmp, self.path)


def _expire_key(client, key_id):
    # OWNER-AGENT: 3a (#225) - Headscale 0.29.8's body for `preauthkey/expire` (field check C6(c)); by id here.
    client.call('POST', 'preauthkey/expire', {'id': int(key_id)})


def _phone_user_id(client, name):
    for user in client.call('GET', 'user', query={'name': name}).get('users') or []:
        if isinstance(user, dict) and user.get('name') == name and KEY_ID.fullmatch(str(user.get('id'))):
            return int(user['id'])
    raise Refused(502, 'headscale_unreachable', 'the phone key user is not on Headscale')


def phone_key(config, client, counter, pending, seconds, now=None):
    """One single-use, ephemeral `tag:phone` key under PHONE_KEY_USER, checked as Headscale answered it."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    if counter.today(now)[1] >= config['phone_per_day']:
        raise Refused(429, 'daily_limit', 'the service\'s own daily limit of phone keys is reached')
    user_id = _phone_user_id(client, config['phone_user'])
    count = counter.add(now)   # every key made counts, also one refused below
    until = now + datetime.timedelta(seconds=seconds)
    made = client.call('POST', 'preauthkey', {
        'user': user_id, 'reusable': False, 'ephemeral': True, 'expiration': until.strftime('%Y-%m-%dT%H:%M:%SZ'),
        'aclTags': [PHONE_TAG]}).get('preAuthKey')
    made = made if isinstance(made, dict) else {}
    key, key_id, created = made.get('key'), str(made.get('id') or ''), created_at(made.get('createdAt'))
    if not (isinstance(key, str) and key and KEY_ID.fullmatch(key_id) and created
            and made.get('aclTags') == [PHONE_TAG] and made.get('reusable') in (None, False)
            and made.get('ephemeral') is True):
        if KEY_ID.fullmatch(key_id):
            try:
                _expire_key(client, key_id)
            except Refused:
                pass
        log(f'refused phone key {key_id or "-"}: Headscale\'s answer is not a single-use ephemeral tag:phone key')
        raise Refused(502, 'headscale_unreachable', 'Headscale did not make the key asked for')
    try:
        entries = pending.load()
        entries.append({'id': key_id, 'created': created, 'expires': until.timestamp(), 'made': now.timestamp(),
                        'acked': False})
        pending.save(entries)
    except OSError:   # not held, so never swept: expired now, and refused
        try:
            _expire_key(client, key_id)
        except Refused:
            pass
        log(f'refused phone key {key_id}: the pending file could not be written')
        raise Refused(502, 'headscale_unreachable', 'the key could not be held') from None
    log(f'phone key {key_id} made, {seconds} s; {count} today')
    return {'ok': True, 'key': key, 'id': key_id, 'created': created}


def _held(pending, key_id):
    entries = pending.load()
    # One whose person's access ended (`end`) is no longer given out: the service expires it itself.
    entry = next((e for e in entries if str(e['id']) == key_id and not e.get('end')), None)
    if entry is None:
        raise Refused(404, 'unknown_key', 'this service made no such key, or no longer holds it')
    return entries, entry


def phone_key_ack(pending, key_id):
    entries, entry = _held(pending, key_id)
    entry['acked'] = True
    pending.save(entries)
    log(f'phone key {key_id} acknowledged')
    return {'ok': True}


def phone_key_expire(client, pending, key_id):
    entries, entry = _held(pending, key_id)
    _expire_key(client, key_id)
    pending.save([e for e in entries if e is not entry])
    log(f'phone key {key_id} expired')
    return {'ok': True}


def _made(created):
    return datetime.datetime.strptime(created, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=datetime.timezone.utc).timestamp()


def _pair(entry):
    return str(entry['id']), created_at(entry.get('created'))


def sweep(client, pending, now=None):
    """Expire every key not acknowledged within PHONE_ACK_SECONDS, forget keys an hour after they were made (so the
    removal of one whose own time is over is finished at once, as a known key), and go on with the removals that are not
    finished (`end`). Headscale not answering ends the pass: the next one tries again."""
    now = (now or datetime.datetime.now(datetime.timezone.utc)).timestamp()
    entries, keep, down = pending.load(), [], False
    for entry in entries:
        is_open = now < float(entry.get('expires') or 0)
        if is_open and not down and not entry.get('end') and not entry.get('acked') \
                and now - float(entry.get('made') or 0) > PHONE_ACK_SECONDS:
            try:
                _expire_key(client, str(entry['id']))
                log(f'phone key {entry["id"]} expired: not acknowledged')
                continue
            except Refused as error:
                log(f'phone key {entry["id"]} not expired: {error.code}')
                down = error.code == 'headscale_unreachable'
        if is_open or entry.get('end') or now - float(entry.get('made') or 0) < PHONE_SECONDS[1]:
            keep.append(entry)
    if keep != entries:
        pending.save(keep)
    ended = {_pair(e) for e in keep if e.get('end')}
    if ended and not down:
        try:
            _end_access(client, pending, keep, ended, now)
        except Refused as error:
            log(f'phone nodes not removed yet: {error.code}')


def _end_access(client, pending, entries, keys, now):
    """For each of `keys`, (id, createdAt): expire it where it may still be used, acknowledged or not (a key given a
    moment ago would let the phone join again), then delete each node tagged exactly `tag:phone` that joined with it;
    nothing else. In this order, one request at a time: a phone that joined before its key expired is in the list of
    nodes read afterwards. What is finished leaves the pending file; the rest stays for the next sweep, and so do all of
    `keys` while a `tag:phone` node names no readable join key. Stops, and raises, when Headscale does not answer or
    gives no list of nodes."""
    removed, left, problem = [], set(), None

    def tried(pair, call):
        try:
            call()
            return True
        except Refused as error:
            if error.code == 'headscale_unreachable':
                raise
            left.add(pair)
            log(f'phone key {pair[0]}: not ended yet: {error.code}')
            return False
    try:
        for entry in entries:
            if _pair(entry) in keys and now < float(entry.get('expires') or 0) \
                    and tried(_pair(entry), lambda: _expire_key(client, str(entry['id']))):
                entry['expires'] = 0
                log(f'phone key {entry["id"]} expired: access ended')
        nodes = client.call('GET', 'node').get('nodes')
        if not isinstance(nodes, list):   # never read as "no nodes left"
            raise Refused(502, 'headscale_unreachable', 'Headscale sent no list of nodes')
        for node in nodes:
            if not isinstance(node, dict) or node.get('tags') != [PHONE_TAG]:   # never a node with any other tag
                continue
            made = node.get('preAuthKey') if isinstance(node.get('preAuthKey'), dict) else {}
            node_id, pair = str(node.get('id') or ''), (str(made.get('id') or ''), created_at(made.get('createdAt')))
            if not (KEY_ID.fullmatch(pair[0]) and pair[1]):   # it may be one of these keys' nodes: nothing is finished
                log(f'phone node {node_id if KEY_ID.fullmatch(node_id) else "-"}: Headscale names no join key for it')
                left |= keys
                continue
            if pair in keys and KEY_ID.fullmatch(node_id) \
                    and tried(pair, lambda: client.call('DELETE', f'node/{node_id}')):
                removed.append(node_id)
        # A key this file did not know may still be open: its nodes are looked at once more after its longest life.
        left |= {_pair(e) for e in entries if _pair(e) in keys and now < float(e.get('until') or 0)}
    except Refused as error:
        problem, left = error, keys
    try:
        pending.save([e for e in entries if _pair(e) not in keys or _pair(e) in left])
    except OSError:   # the ERP is told below, or asks again by itself
        log('the pending file could not be written')
    log(f'phone nodes removed: {len(removed)}, not finished: {len(left)}')
    if problem:
        raise problem
    return {'ok': True, 'removed': removed, 'failed': len(left)}


def remove_phone_nodes(client, pending, keys, now=None):
    """End these join keys and the phone nodes that joined with them (`_end_access`). Marked in the pending file
    first, so whatever happens then, the sweep goes on until it is done. Answers how many are not finished."""
    entries = pending.load()
    for entry in entries:
        if _pair(entry) in keys:
            entry['end'] = True
    # Unknown here (the file was lost, or the key is old): never expired by its id alone, which a rebuilt Headscale gives
    # to another key, but kept until the key can no longer be used (`until`).
    entries += [{'id': i, 'created': c, 'end': True, 'until': _made(c) + PHONE_SECONDS[1]}
                for i, c in sorted(keys - {_pair(e) for e in entries})]
    try:
        pending.save(entries)
    except OSError:
        log('the pending file could not be written')
    return _end_access(client, pending, entries, keys,
                       (now or datetime.datetime.now(datetime.timezone.utc)).timestamp())


def log(text):
    print(f'{datetime.datetime.now(datetime.timezone.utc):%Y-%m-%dT%H:%M:%SZ} {text}', flush=True)


def authorised(config, address, header, digest='token_sha256'):
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return 'not_allowed_from'
    if ip not in config['allow']:
        return 'not_allowed_from'
    if not isinstance(header, str) or not header.startswith('Bearer '):
        return 'unauthorised'
    given = hashlib.sha256(header[len('Bearer '):].strip().encode()).hexdigest()
    return None if hmac.compare_digest(given, config[digest]) else 'unauthorised'


def handler(config, client, counter, phone_counter=None, pending=None):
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
            phones = self.path in PHONE_PATHS
            if not (self.path in ('/approve', '/reject') or (phones and config.get('phone_token_sha256'))):
                return self.answer(404, {'ok': False, 'code': 'not_found'})
            problem = authorised(config, self.client_address[0], self.headers.get('Authorization'),
                                 'phone_token_sha256' if phones else 'token_sha256')
            if problem:
                log(f'refused {problem} from {self.client_address[0]}')
                return self.answer(403 if problem == 'not_allowed_from' else 401, {'ok': False, 'code': problem})
            try:
                length = int(self.headers.get('Content-Length') or 0)
            except ValueError:
                length = -1
            if not 0 < length <= (PHONE_BODY_MAX if phones else BODY_MAX):
                return self.answer(400, {'ok': False, 'code': 'bad_request'})
            try:
                body = self.rfile.read(length)
                if self.path == '/phone-key':
                    return self.answer(200, phone_key(config, client, phone_counter, pending, phone_key_fields(body)))
                if self.path == '/phone-key-ack':
                    return self.answer(200, phone_key_ack(pending, id_fields(body)))
                if self.path == '/phone-key-expire':
                    return self.answer(200, phone_key_expire(client, pending, id_fields(body)))
                if self.path == '/phone-nodes-remove':
                    return self.answer(200, remove_phone_nodes(client, pending, remove_fields(body)))
                if self.path == '/reject':
                    return self.answer(200, reject(client, reject_fields(body)))
                code, key, name = request_fields(body)
                return self.answer(200, approve(config, client, counter, code, key, name))
            except Refused as error:
                if error.code in ('bad_request', 'daily_limit', 'unknown_code', 'unknown_key', 'headscale_unreachable',
                                  'headscale_refused'):
                    log(f'refused {error.code}')
                return self.answer(error.status, {'ok': False, 'code': error.code})

        def do_PUT(self):
            self.answer(405, {'ok': False, 'code': 'not_found'})

        do_DELETE = do_PATCH = do_PUT
    return Approval


def make_server(config, client, counter, phone_counter, pending):
    """The HTTP server, one request at a time; between requests (stdlib `service_actions`) it expires the phone keys
    not acknowledged in time, at most every 10 seconds, only where phone keys are on."""
    class Server(HTTPServer):
        last = None

        def service_actions(self):
            if not config['phone_token_sha256'] or (self.last is not None and time.monotonic() - self.last < 10):
                return
            self.last = time.monotonic()
            try:
                sweep(client, pending)
            except Exception as error:  # noqa: BLE001 - the service keeps serving; the next pass tries again
                log(f'phone key sweep failed: {type(error).__name__}')
    return Server((config['bind'], config['port']), handler(config, client, counter, phone_counter, pending))


def main():
    try:
        config = settings(os.environ, os.environ.get('CREDENTIALS_DIRECTORY'))
    except SettingsError as error:
        print(f'thinclient-approval: {error}', file=sys.stderr)
        return 2
    state = os.environ.get('STATE_DIRECTORY') or '/var/lib/headscale-thinclient-approval'
    client = Headscale(config['headscale'], config['api_key'])
    folder = state.split(':')[0]
    counter = Counter(os.path.join(folder, 'approvals-per-day.json'))
    phone_counter = Counter(os.path.join(folder, 'phone-keys-per-day.json'))
    pending = Pending(os.path.join(folder, 'phone-keys-pending.json'))
    server = make_server(config, client, counter, phone_counter, pending)
    log(f'listening on {config["bind"]}:{config["port"]} for {len(config["allow"])} address(es); '
        f'at most {config["per_day"]} approvals a day; phone keys '
        + (f'on, at most {config["phone_per_day"]} a day' if config['phone_token_sha256'] else 'off'))
    server.serve_forever()
    return 0


if __name__ == '__main__':
    sys.exit(main())
