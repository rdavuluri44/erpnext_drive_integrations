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

P366 (owner, 23 December 2026: "steps 3 and 4 on from day 1"): a PC with a TPM 2.0 adds six characters made from its
TPM's endorsement key to the code it shows (condition a), and sends them with its message (`tpm`). The admin types the
last six characters as before, so the typed match is then on the TPM's six: the admin approves that exact TPM, and the
ERP pins it (private_network/tpm.py) when the same PC proved that TPM a moment before. The control server still gets
only its own code.

Site config `cloud_thinclient_approval` (written by the deployment profile, never in Git):
  {"url": "http://100.64.0.10:8087", "token": "<the service's token, from the password manager>"}
`enabled: false`, or no block, turns the page off (`not_available`); the typed-code command is not affected.
"""
import hashlib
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
DESK_NAME = re.compile(r'^(.+)-d([1-9])$')   # a desk of a multi-desk PC is named <PC's node name>-d<N> (P281)
# P198: a Windows client waits in the same list. Its node name (integrations/headscale/desktopclient_approval.py) makes
# the row's kind and chooses the service's call; the service then checks that name on the control server itself.
DESKTOP_NAME = re.compile(r'wc-[0-9a-f]{8}')
DESKTOP_TAG = 'tag:desktopclient'
DESKTOP_WORD = 'Windows client'
DEVICE_MAX = 64           # the PC's own name, as it says it: only a hint for the list
CONTROL = re.compile(r'[\x00-\x1f\x7f-\x9f\u200b-\u200f\u2028-\u202e\u2060-\u2069]')
ENTRY_ID = re.compile(r'[0-9a-f]{16}')
TPM_CODE = re.compile(r'[A-Z2-7]{6}')   # P366: the six characters from the PC's TPM (tpm_proof.tpm_code)
TYPED = 6                 # the admin types the code's last six characters (owner's flow)
FRESH_SECONDS = 180       # fixed: a waiting thin client says so every minute; one silent for three minutes is no
                          # longer waiting (approved with the command, restarted, switched off)
MAX_WAITING = 50          # fixed: anyone may send the message, so at most this many entries are kept at once
TIMEOUT = 20
TOKEN = re.compile(r'[A-Za-z0-9._~-]{32,200}')

# The service's refusals, as the admin's page shows them (code, sentence).
SERVICE_REFUSALS = {
    'unknown_code': 'The control server has no thin client waiting with this code: it was approved already, or it '
                    'restarted and shows a new code. Ask the person to read the code on the screen again.',
    'key_mismatch': 'Another device answered to this code than the thin client that announced it. Nothing was '
                    'approved and that device was removed. Treat it as an incident.',
    'not_a_thin_client': 'The control server found a device that is not one of our thin clients behind this code. '
                         'Nothing was approved.',
    'not_a_desktop_client': 'The control server found a device that is not one of our Windows clients behind this code. '
                            'Nothing was approved.',
    'daily_limit': 'The approval service has approved as many thin clients as it may today. Use the typed-code '
                   'command on the control server.',
    'unknown_node': 'The control server has no thin client with this machine key and name.',
    'renewed_recently': 'This thin client was renewed a short time ago.',
    # The owner's sentence (26 December 2026), as `worded` says it: "This Windows client was approved with another key. Approve it again."
    'key_changed': 'This thin client was approved with another key. Approve it again.',
    'node_expired': 'This thin client\'s time on the private network ran out: it is approved again, not renewed.',
}


def is_desktop(name):
    """Whether a node name is a Windows client's (P198)."""
    return bool(isinstance(name, str) and DESKTOP_NAME.fullmatch(name))


def worded(text, name):
    """A sentence of these pages for this device: "Windows client" where it says "thin client", for a Windows client, and
    without the typed-code command, which makes thin clients only."""
    if not is_desktop(name):
        return text
    for hint in (' Use the typed-code command on the control server.', ', or use the typed-code command on the control server'):
        text = text.replace(hint, '')
    return re.sub('[Tt]hin client', DESKTOP_WORD, text)


class RuleError(ValueError):
    def __init__(self, message, code):
        super().__init__(message)
        self.code = code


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
    return {'url': f'{parts.scheme}://{parts.netloc}', 'token': token}


def thin_client(name):
    """Whether this is a thin client's node name: a PC's, or a desk's of such a PC. A desk is a thin client of its own, with
    its own machine key, code, approval and signing key (owner, 19 December 2026: one approval per desk)."""
    return isinstance(name, str) and bool(NAME.fullmatch(pc_of(name)[0]))


# P198: the public half of a Windows client's own signing key (client_renewal): Ed25519, or ECDSA P-256 in the PC's security chip.
RENEW_KEY = re.compile(r'[0-9a-f]{64}|p256:04[0-9a-f]{128}')
THIN_KEY = re.compile(r'[0-9a-f]{64}')       # a thin client's is Ed25519 only (P394)
CHIP_KEY, WINDOWS_KEY = 'Key in the security chip', 'Key in Windows'


def key_kind(renew_key):
    """Where a Windows client keeps its signing key, as it says itself: a key's form does not prove a chip. '' without a key."""
    return '' if not renew_key else CHIP_KEY if renew_key.startswith('p256:') else WINDOWS_KEY


def announced(code, machine_key, name, tpm=None, device=None, renew_key=None):
    """The thin client's message, checked: {code, machine_key, name} and, from a PC with a TPM 2.0 (P366), tpm: the
    six characters its screen adds to the code. A Windows client's (P198) may carry device, the PC's own name,
    and no tpm; both a signing key (renew_key; a thin client's: P394). Refused `not_a_thin_client` otherwise."""
    code = re.sub(r'\s+', '', code) if isinstance(code, str) else ''
    if code.startswith('hskey-authreq-'):
        code = code[len('hskey-authreq-'):]
    if not (CODE.fullmatch(code) and isinstance(machine_key, str) and MACHINE_KEY.fullmatch(machine_key)
            and (thin_client(name) or is_desktop(name))):
        raise RuleError('This is not a thin client\'s message.', 'not_a_thin_client')
    if is_desktop(name) and (tpm or not (device is None or isinstance(device, str) and len(device) <= DEVICE_MAX)):
        raise RuleError('This is not a thin client\'s message.', 'not_a_thin_client')
    if tpm and pc_of(name)[1]:     # a desk is a virtual machine without a TPM; its PC's letters are not its own
        raise RuleError('This is not a thin client\'s message.', 'not_a_thin_client')
    if tpm not in (None, '') and not (isinstance(tpm, str) and TPM_CODE.fullmatch(tpm)):
        raise RuleError('This is not a thin client\'s message.', 'not_a_thin_client')
    if renew_key not in (None, '') and not (
            isinstance(renew_key, str) and (RENEW_KEY if is_desktop(name) else THIN_KEY).fullmatch(renew_key)):
        raise RuleError('This is not a thin client\'s message.', 'not_a_thin_client')
    out = {'code': code, 'machine_key': machine_key, 'name': name}
    if renew_key:
        out['renew_key'] = renew_key
    if tpm:
        out['tpm'] = tpm
    device = CONTROL.sub('', device or '').strip() if is_desktop(name) else ''
    if device:
        out['device'] = device
    return out


def one_renew_key(entry, fields):
    """The signing key an entry keeps after one more message of the same request: only one that every message carried. Two
    different ones, or one beside a message without any, and it keeps none for good (someone else may be posting)."""
    if entry.get('renew_mixed') or fields['machine_key'] != entry['machine_key'] \
            or (fields.get('renew_key') or '') != (entry.get('renew_key') or ''):
        entry.pop('renew_key', None)
        entry['renew_mixed'] = True


def entry_id(fields):
    """The entry's id on the page: from the name and the code, so a repeated message updates the same entry and a new
    code (the PC restarted) is a new one. The code itself is not in the id."""
    return hashlib.sha256(f'{fields["name"]}\n{fields["code"]}'.encode()).hexdigest()[:16]


def grouped(code):
    """The code as the thin client's screen shows it: groups of four."""
    return ' '.join(code[i:i + 4] for i in range(0, len(code), 4))


def shown(entry):
    """The whole code the PC's screen shows: the control server's, then (P366) its TPM's six."""
    return entry['code'] + (entry.get('tpm') or '')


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


THIN_CLIENT_TAG = 'tag:thinclient'          # an approved thin client's tag (private_network.rules.APPROVE_TAG)


def pc_of(name):
    """(the PC's name, the desk's number or 0) for a node name: "office-7-d2" is desk 2 of "office-7"."""
    found = DESK_NAME.fullmatch(name or '')
    return (found.group(1), int(found.group(2))) if found else (name or '', 0)


def thin_client_rows(waiting_rows, devices, keys=None):
    """P369 step 1 (the Admin tab "Thin clients", section Thin clients): every thin client and its desks, the waiting ones
    (rows of `row`) with status "waiting", the approved ones (the private network's devices with the thin-client tag)
    "online" or "offline" with when they were last seen. A Windows client (P198) is in the same list with `kind`: an
    approved one by its tag on the control server, a waiting one by the name it announced. A desk is told by its name: its PC's name and "-d<N>"; the page
    shows it under its PC. keys: {device id: key_kind} of the approved Windows clients. No keys themselves, no addresses of
    the approved ones."""
    out = []
    for entry in waiting_rows or []:
        if isinstance(entry, dict) and entry.get('name'):
            pc, desk = pc_of(entry['name'])
            out.append(dict(entry, status='waiting', pc=pc, desk=desk, last_seen=''))
    for device in devices or []:
        if not isinstance(device, dict) or not device.get('name'):
            continue
        tags = device.get('tags') or []
        if THIN_CLIENT_TAG not in tags and DESKTOP_TAG not in tags:
            continue
        pc, desk = pc_of(device['name'])
        out.append({'name': device['name'], 'pc': pc, 'desk': desk,
                    'status': 'online' if device.get('online') else 'offline',
                    'last_seen': '' if str(device.get('last_seen') or '').startswith('0001-') else
                    str(device.get('last_seen') or '')})
        if THIN_CLIENT_TAG not in tags:
            out[-1]['kind'] = DESKTOP_WORD
            out[-1]['key'] = (keys or {}).get(str(device.get('id') or '')) or ''
    return out


def row(entry, now, minutes):
    """One entry for the page: never the machine key."""
    left = int((entry['first_seen'] + minutes * 60 - now) // 60)
    out = {'id': entry['id'], 'name': entry['name'], 'code': grouped(shown(entry)),
           'asked': int(entry['first_seen']), 'address': entry.get('address') or '', 'minutes_left': max(0, left)}
    return dict(out, kind=DESKTOP_WORD, device=entry.get('device') or '',
                key=key_kind(entry.get('renew_key'))) if is_desktop(entry['name']) else out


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
        self._open = opener or urllib.request.urlopen

    def _post(self, path, body):
        request = urllib.request.Request(self.base + path, data=json.dumps(body).encode(), method='POST', headers={
            'Authorization': 'Bearer ' + self._secret, 'Content-Type': 'application/json',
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
            raise RuleError('The approval service refused the request. Tell the operator.',
                            'approval_service_error') from None
        except (urllib.error.URLError, OSError, ValueError):
            raise RuleError('The approval service cannot be reached. Try again in a minute, or use the typed-code '
                            'command on the control server.', 'approval_service_error') from None
        if not isinstance(data, dict) or data.get('ok') is not True:
            raise RuleError('The approval service sent an answer that cannot be read.', 'approval_service_error')
        return data

    def approve(self, entry):
        # P198: a Windows client goes to its own path, so it gets its own tag; the service refuses the wrong kind.
        path = '/approve-desktopclient' if is_desktop(entry['name']) else '/approve'
        body = {'code': entry['code'], 'machine_key': entry['machine_key'], 'name': entry['name']}
        if is_desktop(entry['name']) and entry.get('renew_key'):
            body['renew_key'] = entry['renew_key']
        data = self._post(path, body)
        if not re.fullmatch(r'[0-9]{1,12}', str(data.get('node_id') or '')):
            raise RuleError('The approval service sent an answer that cannot be read.', 'approval_service_error')
        return {'node_id': str(data['node_id']), 'name': str(data.get('name') or entry['name']),
                'until': str(data.get('until') or '')}

    def phone_key(self, tag, seconds, ephemeral):
        """P241 (phones join the private network, built ahead and off): a single-use join key for one phone, made by
        this service so the ERP never needs the control server's admin key for it. Answers (key, its id or '').
        The service's side of `/phone-key` and `/phone-key-expire` is on P241's switch-on list (not built yet: until
        then the service refuses and the phone is told `control_unavailable`)."""
        data = self._post('/phone-key', {'tag': tag, 'seconds': seconds, 'ephemeral': ephemeral})
        if not isinstance(data.get('key'), str) or not data['key']:
            raise RuleError('The approval service sent an answer that cannot be read.', 'approval_service_error')
        return data['key'], str(data.get('id') or '')

    def expire_phone_key(self, key_id, key):
        """P241: expire a phone's join key the ERP will not hand out (by its id; by the key only when it has none)."""
        self._post('/phone-key-expire', {'id': key_id} if key_id else {'key': key})

    def renew(self, machine_key, name):
        """P366 step 4: a thin client proven by its TPM gets its expiry moved on (the service's `/renew`)."""
        data = self._post('/renew', {'machine_key': machine_key, 'name': name})
        if not re.fullmatch(r'[0-9]{1,12}', str(data.get('node_id') or '')):
            raise RuleError('The approval service sent an answer that cannot be read.', 'approval_service_error')
        return {'node_id': str(data['node_id']), 'name': str(data.get('name') or name),
                'until': str(data.get('until') or '')}

    def renew_desktopclient(self, node_id, machine_key, name, renew_key):
        """P198: move an approved Windows client's expiry on (the service checks the node; `client_renewal` the person)."""
        data = self._post('/renew-desktopclient', {'node_id': node_id, 'machine_key': machine_key, 'name': name,
                                                   'renew_key': renew_key})
        if str(data.get('node_id') or '') != node_id or data.get('name') != name:
            raise RuleError('The approval service sent an answer that cannot be read.', 'approval_service_error')
        return str(data.get('until') or '')

    def reject(self, entry):
        """Tell the control server to turn the waiting request down; one it no longer has is fine."""
        try:
            self._post('/reject', {'code': entry['code']})
        except RuleError as error:
            if error.code != 'unknown_code':
                raise


def log_subject(result, name):
    return f'{worded(LOG_SUBJECT, name)}: {result}: {name or "-"}'[:140]
