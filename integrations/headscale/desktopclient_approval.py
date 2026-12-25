"""What the approval service (thinclient_approval.py) needs to approve and renew a Windows client (P198; owner, 24 December
2026: one approval per Windows user, the Windows client's own tag, never the thin client's). Its values and the check of a
renewal's fields, in a file of their own, so the thin clients' service still holds one tag. Installed beside thinclient_approval.py, which reads it.
Written with AI assistance (Claude).
"""
import json
import re

TAG = 'tag:desktopclient'                   # the only tag POST /approve-desktopclient ever gives
NAME = re.compile(r'wc-[0-9a-f]{8}')        # the Windows client's node name (integrations/desktop-client/node, hostname)
REFUSAL = 'not_a_desktop_client'
WHAT = 'Windows client'
NODE_ID = re.compile(r'[0-9]{1,12}')
MACHINE_KEY = re.compile(r'[0-9a-f]{32}')
RENEW_AGAIN_HOURS = 20                      # a Windows client is renewed at most once in this time
EXPIRY_SETTING = 'HEADSCALE_DESKTOPCLIENT_EXPIRY_DAYS'   # 1 to 365, 30 when absent, as the thin clients'


def name_ok(name, _thin_client_prefix):
    return bool(NAME.fullmatch(name or ''))


def renew_fields(body):
    """The three fields of POST /renew-desktopclient, or None: exactly these, each in its form."""
    try:
        data = json.loads(body.decode('utf-8'))
    except (UnicodeDecodeError, ValueError):
        return None
    if not isinstance(data, dict) or set(data) != {'node_id', 'machine_key', 'name'}:
        return None
    node_id, key, name = data['node_id'], data['machine_key'], data['name']
    if not all(isinstance(value, str) for value in (node_id, key, name)):
        return None
    if not (NODE_ID.fullmatch(node_id) and MACHINE_KEY.fullmatch(key) and re.fullmatch(r'[a-z][a-z0-9-]{0,62}', name)):
        return None
    return node_id, key, name
