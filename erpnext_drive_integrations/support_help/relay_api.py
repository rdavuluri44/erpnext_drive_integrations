"""The relay's two questions (P198, P347; CONTRACT.md, section 17): whom a ticket belongs to, and whether a view may go on.

The relay (`integrations/support-relay/`) shows a key of its own in the header `X-Support-Relay-Key`; the site's configuration
holds the same one, `cloud_support_relay` = `{"key": ...}`, at least 32 characters. Without it every call is refused and no
helper gets a ticket. The key opens these two calls only. `host` in the same setting is the relay's own name, for helpers whose
way to the relay is another one than to the Desk (thin clients); empty: the Desk's name. Codes: `not_allowed`, `not_available`. Written with AI assistance (Claude).
"""
import hashlib
import hmac
import re
import time

import frappe

from erpnext_drive_integrations.private_network import once
from erpnext_drive_integrations.private_network import thinclient_approval as rules
from erpnext_drive_integrations.support_help import people, requests
from erpnext_drive_integrations.support_help.device_api import limited

CONF, HEADER = 'cloud_support_relay', 'X-Support-Relay-Key'
KEY_MIN = 32
HOST = re.compile(r'(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,61}[a-z0-9]')
ENDS = ('lost', 'ended_helper')


def _no(code):
    return {'ok': False, 'code': code}


def key():
    conf = frappe.conf.get(CONF)
    value = conf.get('key') if isinstance(conf, dict) else None
    return value if isinstance(value, str) and len(value) >= KEY_MIN else None


def _near(host, own):
    """Whether the Desk takes this name for the relay's: the same rule as `helpRelay` in www/place_holder.html."""
    if not isinstance(host, str) or not HOST.fullmatch(host) or ':' in own:
        return False
    _, _, parent = own.partition('.')
    return host.endswith('.' + own) or '.' in parent and host.endswith('.' + parent)


def address(origin, view, attempt, ticket):
    """Where the helper's Desk connects. The pass at the end, made with the relay's key, holds the ticket's hash: so the relay
    knows an address the ERP gave from a made-up one before it spares a place, and a ticket from a guess before it asks.
    None: the setting names no usable host."""
    own = origin[len('https://'):]
    host = (frappe.conf.get(CONF) or {}).get('host') or own
    if host != own and not _near(host, own):
        frappe.log_error(title='Help: the host in cloud_support_relay cannot be used; no helper gets a picture', message=(
            f"The site configuration names {host!r} as cloud_support_relay.host. The Desk connects to its own name ({own}), a name below it, "
            'or a name beside it under the same parent domain, without a port. Correct it, or leave it empty for the Desk\'s own name.'))
        return None
    what = f'{view}/{int(attempt)}-{hashlib.sha256(ticket.encode("ascii")).hexdigest()}'
    signed = hmac.new(key().encode('utf-8'), f'support-relay-v1 {what}'.encode('ascii'), 'sha256').hexdigest()
    return f'wss://{host}/support-relay/{what}-{signed}'


def _relay():
    mine, shown = key(), frappe.get_request_header(HEADER) or ''
    return bool(mine) and hmac.compare_digest(mine.encode('utf-8'), shown.encode('utf-8'))


@frappe.whitelist(allow_guest=True, methods=['POST'])
@limited
def redeem(ticket=None, view=None):
    """For a ticket shown for the first time within 30 seconds: the device's node name, the tag it must have, the one-time
    secret for it, and how many seconds the view may last."""
    from erpnext_drive_integrations.support_help.api import TICKET_SECONDS, ticket_key
    if not _relay() or not isinstance(ticket, str) or not once.WORD.fullmatch(ticket) or not requests.readable(view):
        return _no('not_allowed')
    place = ticket_key(ticket)
    kept = frappe.cache.get_value(place)
    if not isinstance(kept, dict) or not frappe.cache.set(frappe.cache.make_key(place + ':used'), 1, nx=True, ex=4 * TICKET_SECONDS):
        return _no('not_allowed')
    frappe.cache.delete_value(place)
    if kept['view'] != view or time.time() - kept['at'] > TICKET_SECONDS:
        return _no('not_allowed')
    row = requests.locked(view)
    if not row or row['state'] != requests.ALLOWED or int(row['attempt'] or 0) != kept['attempt'] \
            or not people.same(row['helper'], kept['helper']):
        return _no('not_allowed')
    secret = requests.secret_of(row)
    if not secret:
        return _no('not_allowed')
    return {'ok': True, 'device': row['device'], 'tag': 'tag:desktopclient' if rules.is_desktop(row['device']) else 'tag:thinclient',
            'secret': secret, 'seconds': requests.seconds_left(row), 'attempt': kept['attempt']}


@frappe.whitelist(allow_guest=True, methods=['POST'])
@limited
def still(view=None, attempt=None, over=None):
    """Whether this view may go on: asked every 20 seconds. With `over` the relay says why it ended: `lost` (the device went
    away) or `ended_helper` (the helper's page closed)."""
    if not _relay() or not requests.readable(view):
        return _no('not_allowed')
    row = requests.locked(view)
    if not row or str(attempt) != str(int(row['attempt'] or 0)):
        return {'ok': True, 'allowed': False, 'reason': 'not_allowed', 'seconds': 0}
    if over in ENDS and row['state'] == requests.ALLOWED:
        requests.write(row, requests.ended(over))
    return {'ok': True, 'allowed': row['state'] == requests.ALLOWED, 'reason': row['reason'] or '', 'seconds': requests.seconds_left(row)}
