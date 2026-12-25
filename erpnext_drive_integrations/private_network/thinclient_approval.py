"""Thin clients waiting for an approval, approved by the admin from the ERP (P234), the rules with no Frappe.

Owner, 13 December 2026: "mobile phones are personal but thinclients are shared ... adding a usb.key to a pc is a one
time process ... giving QR is a bad idea. lets just keep this to admin only. is sending code necessary? can the admin
see code on his panel? user spells out over phone to confirm".

A thin client that waits for an approval shows a code, as before, and tells the ERP once a minute that it is waiting
(its code, node name and the public half of its machine key; the thin client's `tcwaiting.py`). The admin's page
"Thin clients waiting" (`waiting.py`) lists the entries. The person at the PC phones the admin and reads the code; the
admin finds it, types its last six characters as the person spells them, and approves. Anyone can send such a message,
so the page never approves without that match. The ERP then asks the approval service next to the control server
(`integrations/headscale/thinclient_approval.py`); the ERP never holds the control server's API key.

Site config `cloud_thinclient_approval` (written by the deployment profile, never in Git):
  {"url": "http://100.64.0.10:8087", "token": "<the service's token, from the password manager>"}
`enabled: false`, or no block, turns the page off (`not_available`); the typed-code command is not affected.
`phone_token` (P241, optional): the service's second token, for phones' join keys only; without it phones never join.
"""
import hashlib
import http.client
import ipaddress
import json
import re
import urllib.error
import urllib.parse
import urllib.request

ADMIN_ROLE = 'System Manager'   # the admin (owner, 13 December 2026: "lets just keep this to admin only")
LOG_SUBJECT = 'Thin client approval'
CODE = re.compile(r'[A-Za-z0-9_-]{8,64}')
MACHINE_KEY = re.compile(r'[0-9a-f]{32}')
# A thin client's node name: its prefix, six hexadecimal digits, `-weak` on a weak PC (the service checks the prefix).
NAME = re.compile(r'[a-z][a-z0-9-]{0,40}-[0-9a-f]{6}(-weak)?')
ENTRY_ID = re.compile(r'[0-9a-f]{16}')
TYPED = 6                 # the admin types the code's last six characters (owner's flow)
FRESH_SECONDS = 180       # fixed: a waiting thin client says so every minute; one silent for three minutes is no
                          # longer waiting (approved with the command, restarted, switched off)
MAX_WAITING = 50          # fixed: anyone may send the message, so at most this many entries are kept at once
TIMEOUT = 20
TOKEN = re.compile(r'[A-Za-z0-9._~-]{32,200}')
KEY_ID = re.compile(r'[0-9]{1,12}')
CREATED = re.compile(r'(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(\.\d{1,9})?Z')


def created_at(value):
    """Headscale's `createdAt` of a key, to the second (`YYYY-MM-DDTHH:MM:SSZ`), as the key service keeps it; ''
    otherwise. With the key id it names one key even after the control server was rebuilt (ids restart)."""
    match = CREATED.fullmatch(value) if isinstance(value, str) else None
    return match.group(1) + 'Z' if match else ''

# The service's refusals, as the admin's page shows them (code, sentence).
SERVICE_REFUSALS = {
    'unknown_code': 'The control server has no thin client waiting with this code: it was approved already, or it '
                    'restarted and shows a new code. Ask the person to read the code on the screen again.',
    'key_mismatch': 'Another device answered to this code than the thin client that announced it. Nothing was '
                    'approved and that device was removed. Treat it as an incident.',
    'not_a_thin_client': 'The control server found a device that is not one of our thin clients behind this code. '
                         'Nothing was approved.',
    'daily_limit': 'The approval service has approved as many thin clients as it may today. Use the typed-code '
                   'command on the control server.',
    'unknown_key': 'The key service no longer holds this join key: it was expired already.',
}


class RuleError(ValueError):
    def __init__(self, message, code, down=False):
        super().__init__(message)
        self.code, self.down = code, down   # down: nothing answers there now, so no other call is worth trying


def service_config(raw):
    """The checked site config, or None when approving from the page is off here. Errors name no secret."""
    if not raw:
        return None
    if not isinstance(raw, dict):
        raise RuleError('cloud_thinclient_approval must be an object.', 'not_available')
    if raw.get('enabled') is False:
        return None
    parts = urllib.parse.urlsplit(raw.get('url') or '')
    ok = False
    if not (parts.username or parts.password or parts.query or parts.fragment or parts.path not in ('', '/')):
        host = parts.hostname or ''
        if parts.scheme == 'https' and re.fullmatch(r'[a-z0-9.-]+', host):
            ok = True
        elif parts.scheme == 'http':
            try:
                address = ipaddress.ip_address(host)
            except ValueError:
                address = None
            ok = bool(address and not address.is_loopback and (
                address.is_private or address in ipaddress.ip_network('100.64.0.0/10')))
    if not ok:
        raise RuleError('cloud_thinclient_approval.url must be https, or http on a private address.', 'not_available')
    token = raw.get('token')
    if not isinstance(token, str) or not TOKEN.fullmatch(token):
        raise RuleError('cloud_thinclient_approval.token is missing or too short.', 'not_available')
    phone_token = raw.get('phone_token')
    if phone_token is not None and (not isinstance(phone_token, str) or not TOKEN.fullmatch(phone_token)
                                    or phone_token == token):
        raise RuleError('cloud_thinclient_approval.phone_token is too short or the same as token.', 'not_available')
    return {'url': f'{parts.scheme}://{parts.netloc}', 'token': token, **({'phone_token': phone_token}
                                                                          if phone_token else {})}


def announced(code, machine_key, name):
    """The thin client's message, checked: {code, machine_key, name}. Refused `not_a_thin_client` otherwise."""
    code = re.sub(r'\s+', '', code) if isinstance(code, str) else ''
    if code.startswith('hskey-authreq-'):
        code = code[len('hskey-authreq-'):]
    if not (CODE.fullmatch(code) and isinstance(machine_key, str) and MACHINE_KEY.fullmatch(machine_key)
            and isinstance(name, str) and NAME.fullmatch(name)):
        raise RuleError('This is not a thin client\'s message.', 'not_a_thin_client')
    return {'code': code, 'machine_key': machine_key, 'name': name}


def entry_id(fields):
    """The entry's id on the page: from the name and the code, so a repeated message updates the same entry and a new
    code (the PC restarted) is a new one. The code itself is not in the id."""
    return hashlib.sha256(f'{fields["name"]}\n{fields["code"]}'.encode()).hexdigest()[:16]


def grouped(code):
    """The code as the thin client's screen shows it: groups of four."""
    return ' '.join(code[i:i + 4] for i in range(0, len(code), 4))


def state(entry, now, minutes):
    """'waiting', 'expired' (asked more than `minutes` ago) or 'gone' (silent for FRESH_SECONDS)."""
    if now - entry['first_seen'] > minutes * 60:
        return 'expired'
    if now - entry['last_seen'] > FRESH_SECONDS:
        return 'gone'
    return 'waiting'


def pending(entries, now, minutes):
    """The entries the page lists: waiting ones only, oldest first."""
    rows = [e for e in entries if isinstance(e, dict) and state(e, now, minutes) == 'waiting']
    return sorted(rows, key=lambda e: (e['first_seen'], e['name']))


def row(entry, now, minutes):
    """One entry for the page: never the machine key."""
    left = int((entry['first_seen'] + minutes * 60 - now) // 60)
    return {'id': entry['id'], 'name': entry['name'], 'code': grouped(entry['code']),
            'asked': int(entry['first_seen']), 'address': entry.get('address') or '', 'minutes_left': max(0, left)}


def matches(code, typed):
    """The admin typed the code's last six characters. Letters are compared without case: spelled over the phone,
    "capital L" is easily lost, and the match picks one of a few waiting entries; it is not a password."""
    typed = re.sub(r'\s+', '', typed) if isinstance(typed, str) else ''
    return len(typed) == TYPED and typed.lower() == code[-TYPED:].lower()


class Service:
    """The approval service's two calls. Errors are RuleError with the service's code (never the service's secret)."""

    def __init__(self, config, opener=None):
        self.base = config['url'].rstrip('/')
        self._secret = config['token']
        self._phone = config.get('phone_token') or ''
        self._open = opener or urllib.request.urlopen

    def _post(self, path, body, phone=False):
        if phone and not self._phone:
            raise RuleError('The key service has no phone token here.', 'not_available')
        request = urllib.request.Request(self.base + path, data=json.dumps(body).encode(), method='POST', headers={
            'Authorization': 'Bearer ' + (self._phone if phone else self._secret), 'Content-Type': 'application/json',
            'Accept': 'application/json'})
        try:
            with self._open(request, timeout=TIMEOUT) as answer:
                data = json.loads(answer.read().decode('utf-8', 'replace') or '{}')
        except urllib.error.HTTPError as error:
            try:
                code = str(json.loads(error.read().decode('utf-8', 'replace')).get('code') or '')
            except (ValueError, AttributeError):
                code = ''
            if code in SERVICE_REFUSALS:
                raise RuleError(SERVICE_REFUSALS[code], code) from None
            raise RuleError('The approval service refused the request. Tell the operator.', 'approval_service_error',
                            down=code == 'headscale_unreachable') from None
        except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError):
            raise RuleError('The approval service cannot be reached. Try again in a minute, or use the typed-code '
                            'command on the control server.', 'approval_service_error', down=True) from None
        if not isinstance(data, dict) or data.get('ok') is not True:
            raise RuleError('The approval service sent an answer that cannot be read.', 'approval_service_error')
        return data

    def approve(self, entry):
        data = self._post('/approve', {'code': entry['code'], 'machine_key': entry['machine_key'],
                                       'name': entry['name']})
        if not re.fullmatch(r'[0-9]{1,12}', str(data.get('node_id') or '')):
            raise RuleError('The approval service sent an answer that cannot be read.', 'approval_service_error')
        return {'node_id': str(data['node_id']), 'name': str(data.get('name') or entry['name']),
                'until': str(data.get('until') or '')}

    def phone_key(self, tag, seconds, ephemeral):
        """P241 (phones join the private network): a single-use join key for one phone, made by this service with its
        phone token, so the ERP never needs the control server's admin key for it. Answers (key, its id, its
        createdAt); a key without both is refused here (the service expires it, unacknowledged, about 2 minutes later)."""
        data = self._post('/phone-key', {'tag': tag, 'seconds': seconds, 'ephemeral': ephemeral}, phone=True)
        key_id, created = str(data.get('id') or ''), created_at(data.get('created'))
        if not isinstance(data.get('key'), str) or not data['key'] or not KEY_ID.fullmatch(key_id) or not created:
            raise RuleError('The approval service sent an answer that cannot be read.', 'approval_service_error')
        return data['key'], key_id, created

    def ack_phone_key(self, key_id):
        """P241: the key's person is recorded; the service keeps the key (it expires one not acknowledged in 120 s)."""
        self._post('/phone-key-ack', {'id': key_id}, phone=True)

    def expire_phone_key(self, key_id):
        """P241: expire a phone's join key the ERP will not hand out, by its id only (the key never travels back)."""
        self._post('/phone-key-expire', {'id': key_id}, phone=True)

    def remove_phone_nodes(self, keys):
        """P241, 3d: expire these keys, [(id, createdAt), ...] (1 to 200), then delete the `tag:phone` nodes that joined
        with them. Answers (the removed node ids, how many keys are not finished; the service goes on with them)."""
        data = self._post('/phone-nodes-remove', {'keys': [{'id': i, 'created': c} for i, c in keys]}, phone=True)
        removed, failed = data.get('removed'), data.get('failed')
        if not isinstance(removed, list) or type(failed) is not int or failed < 0:   # never read as "all done"
            raise RuleError('The approval service sent an answer that cannot be read.', 'approval_service_error')
        return [str(n) for n in removed if KEY_ID.fullmatch(str(n))], failed

    def reject(self, entry):
        """Tell the control server to turn the waiting request down; one it no longer has is fine."""
        try:
            self._post('/reject', {'code': entry['code']})
        except RuleError as error:
            if error.code != 'unknown_code':
                raise


def log_subject(result, name):
    return f'{LOG_SUBJECT}: {result}: {name or "-"}'[:140]
