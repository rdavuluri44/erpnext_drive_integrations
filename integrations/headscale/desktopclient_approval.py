"""What the approval service (thinclient_approval.py) needs to approve a Windows client (P198; owner, 24 December
2026: one approval per Windows user, the Windows client's own tag, never the thin client's). Values only, in a file of
their own, so the thin clients' service still holds one tag. Installed beside thinclient_approval.py, which reads it.
Written with AI assistance (Claude).
"""
import re

TAG = 'tag:desktopclient'                   # the only tag POST /approve-desktopclient ever gives
NAME = re.compile(r'wc-[0-9a-f]{8}')        # the Windows client's node name (integrations/desktop-client/node, hostname)
REFUSAL = 'not_a_desktop_client'
WHAT = 'Windows client'
EXPIRY_SETTING = 'HEADSCALE_DESKTOPCLIENT_EXPIRY_DAYS'   # 1 to 365, 30 when absent, as the thin clients'


def name_ok(name, _thin_client_prefix):
    return bool(NAME.fullmatch(name or ''))
