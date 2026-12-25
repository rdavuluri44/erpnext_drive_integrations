"""What the approval service (thinclient_approval.py) needs to approve and renew a Windows client (P198; owner, 24 December
2026: one approval per Windows user, the Windows client's own tag, never the thin client's). Its values and the check of a
renewal's fields, in a file of their own, so the thin clients' service still holds one tag. Installed beside thinclient_approval.py, which reads it.
Written with AI assistance (Claude).
"""
import hashlib
import json
import os
import re

TAG = 'tag:desktopclient'                   # the only tag POST /approve-desktopclient ever gives
NAME = re.compile(r'wc-[0-9a-f]{8}')        # the Windows client's node name (integrations/desktop-client/node, hostname)
REFUSAL = 'not_a_desktop_client'
WHAT = 'Windows client'
NODE_ID = re.compile(r'[0-9]{1,12}')
MACHINE_KEY = re.compile(r'[0-9a-f]{32}')
# The public half of the client's signing key: Ed25519 (kept by Windows for its user), or ECDSA P-256 as 04, X, Y (made in
# the PC's security chip, as the client says; the chip's maker is not asked). The same forms as in the ERP's rules.
RENEW_KEY = re.compile(r'[0-9a-f]{64}|p256:04[0-9a-f]{128}')
RENEW_AGAIN_HOURS = 20                      # a Windows client is renewed at most once in this time
EXPIRY_SETTING = 'HEADSCALE_DESKTOPCLIENT_EXPIRY_DAYS'   # 1 to 365, 30 when absent, as the thin clients'


def name_ok(name, _thin_client_prefix):
    return bool(NAME.fullmatch(name or ''))


def _fields(body, wanted):
    """The body's fields, all text: exactly the wanted ones and, if it is sent, renew_key in one of its forms. None else."""
    try:
        data = json.loads(body.decode('utf-8'))
    except (UnicodeDecodeError, ValueError):
        return None
    if not isinstance(data, dict) or set(data) - {'renew_key'} != set(wanted) \
            or not all(isinstance(value, str) for value in data.values()):
        return None
    if 'renew_key' in data and not RENEW_KEY.fullmatch(data['renew_key']):
        return None
    return data


def approve_fields(body):
    """({code, machine_key, name}, the signing key or '') of POST /approve-desktopclient, or None."""
    data = _fields(body, ('code', 'machine_key', 'name'))
    return (data, data.pop('renew_key', '')) if data else None


def renew_fields(body):
    """(node_id, machine_key, name, the signing key or '') of POST /renew-desktopclient, or None."""
    data = _fields(body, ('node_id', 'machine_key', 'name'))
    if not data or not (NODE_ID.fullmatch(data['node_id']) and MACHINE_KEY.fullmatch(data['machine_key'])
                        and re.fullmatch(r'[a-z][a-z0-9-]{0,62}', data['name'])):
        return None
    return data['node_id'], data['machine_key'], data['name'], data.get('renew_key', '')


def key_kind(renew_key):
    """'tpm' for a key the client says is in the PC's security chip, 'windows' for one Windows keeps, 'none' without."""
    return 'none' if not renew_key else 'tpm' if renew_key.startswith('p256:') else 'windows'


class Keys:
    """Which signing key each approved Windows client was approved with (its kind and SHA-256, never the key), by node id, in
    a small file in the state folder. A renewal with another key, or without it, is refused: a new key needs an approval."""

    def __init__(self, path):
        self.path = path

    def _read(self):
        """OSError or ValueError when the file is there and cannot be read: never taken for an empty one."""
        try:
            with open(self.path, encoding='utf-8') as handle:
                data = json.load(handle)
        except FileNotFoundError:
            return {}
        if not isinstance(data, dict) or not all(isinstance(entry, dict) for entry in data.values()):
            raise ValueError('not our file')
        return data

    @staticmethod
    def _entry(renew_key):
        return {'kind': key_kind(renew_key), 'sha256': hashlib.sha256(renew_key.encode('ascii')).hexdigest()}

    def readable(self):
        try:
            self._read()
            return True
        except (OSError, ValueError):
            return False

    def keep(self, node_id, renew_key, present=None):
        """Record the key; present, when known, are the ids the control server still has: the others are forgotten."""
        data = {k: v for k, v in self._read().items() if present is None or k in present}
        data[node_id] = self._entry(renew_key)
        tmp = self.path + '.new'
        with open(tmp, 'w', encoding='utf-8') as handle:
            json.dump(data, handle, sort_keys=True)
        os.replace(tmp, self.path)

    def same(self, node_id, renew_key):
        """Whether it is the recorded key; None for a node approved before keys were recorded."""
        entry = self._read().get(node_id)
        return None if entry is None else entry == self._entry(renew_key)
