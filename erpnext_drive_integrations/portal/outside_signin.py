"""Outside readers at the sign-in service (P414): the calls that let them in and out there, and the check of their sign-in here.

Who is one, and until when, is the ERP's record (`outside_access/readers.py`). `outside_access` calls `admit`, `invite`, `dismiss`, `state` and
`tidy`; the sign-in service (integrations/authentik/outside-reader/outside_reader.py) keeps the period on the account and refuses by its own
clock, also while the ERP is down.

Each call is signed for this site and this moment (`full_rights.outside_proof`) and stands in a header, never in an address, so no mail address gets
into a web server's log. The link of an invitation is answered once to the caller, who mails it; it is neither kept nor logged here.
Written with AI assistance (Claude).
"""
import base64
import json
import time
from urllib.parse import urlencode

import frappe

NAME = 'outside-reader'             # the tool's own name for what it makes there
APPLICATION, FLOW = NAME + '-commands', NAME + '-passkey'
HEADER = 'X-Unformat-Outside'
MARK = 'unformat_outside'           # on the account there, and the name of the claim in the signed token
KEYS = {'case', 'ends', 'place'}
PLACES = {'laptop': 'key', 'office': 'phone'}      # where the person may read: the own laptop, our computers; and the passkey of each in the mark


# ---------- the calls ----------

def _service():
    from erpnext_drive_integrations.custom_hr import signin_service
    return signin_service


def _account(user):
    from erpnext_drive_integrations.phone_app import signup_authentik
    service = _service()
    try:
        return service.client().user(service.username(user))
    except signup_authentik.SigninServiceError as error:
        raise service.Unavailable(str(error)) from None


def _mark(account):
    mark = ((account or {}).get('attributes') or {}).get(MARK)
    return mark if isinstance(mark, dict) and (account or {}).get('type') == 'external' else None


def _command(action, user='', starts=0, ends=0, case='', again=False, ways=('laptop',)):
    """Done, or `Refused` (the reason stands in the sign-in service's event log, `custom_outside_reader`) or `Unavailable`."""
    from erpnext_drive_integrations.custom_hr import full_rights
    service = _service()
    said = base64.b64encode(json.dumps({'action': action, 'user': service.username(user), 'starts': int(starts), 'ends': int(ends), 'case': str(case),
                                        'again': bool(again), 'ways': list(ways), 'at': time.time_ns() // 1_000_000}, separators=(',', ':')).encode()).decode()
    signed = base64.b64decode(said).decode('ascii')
    answer = service._client_call('GET', f'core/applications/{APPLICATION}/check_access/', extra={HEADER: said + '.' + full_rights.outside_proof(signed)}) or {}
    if answer.get('passing') is not True:
        raise service.Refused('refused')


def state(user):
    """{starts, ends, active, ways, keys} of the account there (`keys`: the places that have their passkey), or None when there is no outside reader of this address."""
    account = _account(user)
    mark = _mark(account)
    return None if mark is None else {'starts': mark.get('starts'), 'ends': mark.get('ends'), 'active': bool(account.get('is_active') and mark.get('on') is True),
                                      'ways': list(mark.get('ways') or ['laptop']),
                                      'keys': [way for way, key in PLACES.items() if mark.get(key)]}


def admit(user, starts, ends, case, ways=('laptop',)):
    """The account, its period and the places where it may read. A place that is gone takes its passkey with it. Again with other times: they replace the old ones; the key stays only when the new period joins the old one without a gap and
    nobody stopped it.
    `Refused('taken')`: the address already has an ordinary account there, which is never made into this one."""
    service = _service()
    account = _account(user)
    if account and _mark(account) is None:
        raise service.Refused('taken')
    _command('admit', user, starts, ends, case, ways=ways)
    now = state(user)
    if not now or (now['starts'], now['ends'], now['ways'], now['active']) != (int(starts), int(ends), list(ways), True):
        raise service.Unavailable('The sign-in service did not keep the period.')


def invite(user, place='laptop', new_key=False):
    """The one-time link for one place: the own laptop, or our computers (it works through a gate only); it lives a quarter of an hour. An older link dies. Somebody who has a key gets a new link only with `new_key`, and that only after a new yes
    of an administrator (a lost laptop): the old keys of both places and their sessions are gone before the link exists."""
    from erpnext_drive_integrations.phone_app import signup_authentik
    service = _service()
    if place in ((state(user) or {}).get('keys') or ()) and new_key is not True:
        raise service.Refused('has_key')
    _command('invite', user, again=new_key is True, ways=(place,))
    name = (_mark(_account(user)) or {}).get('link')
    try:
        link = service.client().invitation_named(name) if name else None
    except signup_authentik.SigninServiceError as error:
        raise service.Unavailable(str(error)) from None
    if not link:
        raise service.Unavailable('The sign-in service gave no link.')
    return f'{_address()}/if/flow/{FLOW}/?' + urlencode({'itoken': link})


def dismiss(user):
    """Out at once: the account is off; its key, links, sessions and tokens are gone. Nobody there: nothing to do."""
    if state(user) is None:
        return
    _command('dismiss', user)
    now = state(user)
    if now and (now['active'] or now['keys']):
        raise _service().Unavailable('The sign-in service did not end the access.')


def tidy():
    """Every hour: periods that are over are ended there too, keys and tokens somebody made for themselves go, and who became one of the
    staff is an ordinary account from then on."""
    _command('tidy')


def _address():
    """Where a browser reaches the sign-in service."""
    url = str(frappe.db.get_value('Social Login Key', 'authentik', 'base_url') or '').rstrip('/')
    return url if url.startswith('https://') else _service().config()[0]


# ---------- the sign-in here ----------

def claimed(claims):
    """Whether the verified token says that this is an outside reader. The sign-in service says so only while the period runs."""
    said = (claims or {}).get(MARK)
    return isinstance(said, dict) and set(said) == KEYS and isinstance(said['case'], str) and bool(said['case']) and type(said['ends']) is int and said['place'] in PLACES


def check(email, claims, way):
    """`_check`, and the person reads words instead of a code."""
    try:
        _check(email, claims, way)
    except frappe.AuthenticationError as error:
        from erpnext_drive_integrations.outside_access import texts
        code = str(error)
        frappe.local.response['code'] = code
        raise frappe.AuthenticationError(texts.text('outside_not_started' if code == 'outside_not_yet' else code)) from None


def _check(email, claims, way):
    """In `sso.callback`, before anything is kept. Token and record must say the same; an outside reader comes with a computer's own
    browser and in no other way, whether the browser block is on or not. An ordinary account passes untouched."""
    from erpnext_drive_integrations.outside_access import readers

    from . import browser_block, sso
    if MARK not in (claims or {}) and sso.is_approved(claims):
        # The sign-in service vouches for one of the staff, and it never does so for an outside reader. A record that cannot be read must not
        # keep the whole company out; one that says "outside reader" still does (below).
        try:
            readers.reader(email)
        except readers.NotKnown:
            frappe.log_error(title='Outside readers: the record could not be read at a sign-in')
            return
    readers.check_signin(email, claims)
    if MARK not in (claims or {}):
        return
    if not claimed(claims) or claims[MARK]['ends'] <= time.time() or sso.is_approved(claims):
        raise frappe.AuthenticationError('outside_not_known')
    # P415: through a gate of ours only as `office`, everywhere else only as `laptop`. Which computer stands behind the gate is proven after this (browser_key.prove).
    place, gate = claims[MARK]['place'], claims.get(browser_block.GATE_CLAIM) is True or claims.get(browser_block.DESKTOP_GATE_CLAIM) is True
    if sso.claim_device(claims) or gate != (place == 'office') or way not in ((browser_block.BROWSER, browser_block.THIN) if gate else (browser_block.BROWSER,)):
        raise frappe.AuthenticationError('outside_device')
    if place not in readers.reader(email)['ways']:
        raise frappe.AuthenticationError('outside_only_office' if place == 'laptop' else 'outside_device')


def reads_now(user):
    """Whether this is an outside reader whose period runs. What cannot be read is no: no exception from the browser block."""
    try:
        from erpnext_drive_integrations.outside_access import readers
        one = readers.reader(user)
        return bool(one) and one['runs'] is True
    except Exception:  # noqa: BLE001
        return False
