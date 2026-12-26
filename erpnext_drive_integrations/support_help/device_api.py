"""The device's two questions about a help request (P198, P347; CONTRACT.md, section 17): may a view run, and what the person
answered. The device believes no page: the Desk only names the request, and the device asks here itself, signing with the key it
was approved with (sections 13 and 14).

`view` signs five lines and `answer` seven, joined by a line feed; the first line says which of the two it is and which kind of
device asks, so no signature stands for another. `answer` carries a challenge from the last `view`, good once, for 60 seconds and
for this device, request and question only.

**Codes**: `bad_request` (a field cannot be read), `not_known` (no such approved device, or not this device's request), `bad_proof`
(the signature is wrong, or the challenge used, old or another's), `too_many`, `not_available` (the ERP cannot tell now). Only
`allowed: true` is a yes. Written with AI assistance (Claude).
"""
import functools
import time

import frappe

from erpnext_drive_integrations.private_network import client_renewal, once
from erpnext_drive_integrations.private_network import thinclient_approval as rules
from erpnext_drive_integrations.support_help import devices, people, requests

CHALLENGES = 'support-help'           # the kind in once.py
CHALLENGE_SECONDS = 60
COUNTS = 'support-help:asks:'
ASKS_PER_HOUR = 600                   # one device: a running view asks 180 times an hour
ASKS_PER_ADDRESS = 20000              # many devices may share one address behind the proxy
ANSWERS = {'allow', 'decline', 'no_answer', *(f'ended:{reason}' for reason in (
    'ended_person', 'ended_helper', 'lost', 'time_limit', 'not_allowed', 'cover_failed', 'signed_out'))}


def _no(code):
    return {'ok': False, 'code': code}


def limited(fn):
    """Per address and hour. Without Frappe's rate limiter every question is refused: the calls are open to anyone who
    reaches the site."""
    try:
        from frappe.rate_limiter import rate_limit
    except ImportError:
        @functools.wraps(fn)
        def refused(*args, **kwargs):
            frappe.log_error(title='Help: Frappe\'s rate limiter is missing')
            return _no('not_available')
        return refused
    return rate_limit(limit=ASKS_PER_ADDRESS, seconds=3600, methods=['POST'], ip_based=True, user_based=False)(fn)


def message(what, origin, machine_key, name, *rest):
    """what: `view` or `answer`."""
    kind = 'wc' if rules.is_desktop(name) else 'tc'
    return '\n'.join((f'{kind}-support-{what}-v1', origin, machine_key, name, *rest)).encode('utf-8')


def _within(machine_key):
    key = frappe.cache.make_key(f'{COUNTS}{machine_key}:{client_renewal._now():%Y%m%d%H}')
    count = frappe.cache.incr(key)
    if count == 1:
        frappe.cache.expire(key, 3700)
    return count <= ASKS_PER_HOUR


def _checked(what, machine_key, name, view, signature, *rest):
    """None when this approved device signed this question about its own request; else the refusal."""
    if not devices.readable(machine_key, name) or not requests.readable(view):
        return _no('bad_request')
    origin = client_renewal.site_origin()
    if not origin:
        return _no('not_available')
    key = devices.key(machine_key, name)
    if not key:
        return _no('not_known')
    if not client_renewal.signed(key, signature, message(what, origin, machine_key, name, view, *rest)):
        return _no('bad_proof')
    return None if _within(machine_key) else _no('too_many')


def _mine(row, machine_key, name):
    return bool(row) and row['machine_key'] == machine_key and row['device'] == name


@frappe.whitelist(allow_guest=True, methods=['POST'])
@limited
def view(machine_key=None, name=None, view=None, signature=None):
    """Whether this request may be shown now. `allowed` is true while the question to the person is open (`taken`) and while
    the view runs (`allowed`). `until` is in seconds since 1970, 0 before Allow; `seconds` is the time left, for a
    device whose clock is wrong; `answer_seconds` the time for the question; `reason` why it is over."""
    refused = _checked('view', machine_key, name, view, signature)
    if refused:
        return refused
    try:
        row = requests.locked(view)
        if not _mine(row, machine_key, name):
            return _no('not_known')
        state = row['state']
        if state == requests.ALLOWED:
            requests.write(row, {'device_seen': requests.now()})
        asked = state == requests.TAKEN and not row['reason']
        allowed = asked or state == requests.ALLOWED
        return {'ok': True, 'allowed': allowed, 'state': state, 'helper': people.full_name(row['helper']), 'kind': row['kind'],
                'until': int(time.time()) + requests.seconds_left(row) if state == requests.ALLOWED else 0,
                'secret_sha256': (row['secret_sha256'] or '') if allowed else '',
                'seconds': requests.seconds_left(row), 'reason': row['reason'] or '',
                'answer_seconds': requests.setting('support_help_answer_seconds'),
                'challenge': once.keep(CHALLENGES, {'view': view, 'machine_key': machine_key, 'name': name,
                                                    'attempt': int(row['attempt'] or 0), 'at': time.time()})}
    except Exception:  # noqa: BLE001 - what cannot be read allows nothing
        frappe.db.rollback()
        frappe.log_error(title='Help: a device\'s question could not be answered')
        return _no('not_available')


@frappe.whitelist(allow_guest=True, methods=['POST'])
@limited
def answer(machine_key=None, name=None, view=None, challenge=None, answer=None, signature=None):
    """What the person answered, or that the view ended and why. An answer to a question that is over changes nothing: `not_known`
    for an Allow, so the device closes; `ok` for the rest."""
    if not isinstance(challenge, str) or not once.WORD.fullmatch(challenge) or not isinstance(answer, str) or answer not in ANSWERS:
        return _no('bad_request')
    refused = _checked('answer', machine_key, name, view, signature, challenge, answer)
    if refused:
        return refused
    kept = once.take(CHALLENGES, challenge)
    if not kept or time.time() - kept['at'] > CHALLENGE_SECONDS or (kept['view'], kept['machine_key'], kept['name']) != (
            view, machine_key, name):
        return _no('bad_proof')
    try:
        row = requests.locked(view)
        if not _mine(row, machine_key, name):
            return _no('not_known')
        same = kept['attempt'] == int(row['attempt'] or 0)
        asked = same and row['state'] == requests.TAKEN and not row['reason']
        if answer == 'allow':
            if not asked:
                return _no('not_known')
            requests.allow(row)
        elif answer == 'decline' and asked:
            requests.write(row, requests.ended('declined'))
        elif answer == 'no_answer' and asked:
            requests.write(row, {'reason': 'no_answer', 'secret_sha256': None})
        elif answer.startswith('ended:') and same and row['state'] in (requests.TAKEN, requests.ALLOWED):
            requests.write(row, requests.ended(answer[len('ended:'):]))
        return {'ok': True}
    except Exception:  # noqa: BLE001 - as above
        frappe.db.rollback()
        frappe.log_error(title='Help: a device\'s answer could not be written')
        return _no('not_available')
