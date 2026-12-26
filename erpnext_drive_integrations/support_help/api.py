"""Help inside the Desk: the calls of the person who asks and of the one who helps (P198, P347; owner, 26 December 2026;
integrations/desktop-client/CONTRACT.md, section 17, and docs/guides/support-help.md).

All need the signed-in session of the Desk. A refusal is `{"ok": false, "code": ...}`: `bad_request`, `not_signed_in`, `already`,
`device_unknown`, `nobody`, `too_many`, `not_allowed`, `taken_by_other`, `not_available` (the relay is not set up here); `viewer` also `waiting` and the reasons
of a request that is over.
The texts a person sees are the Desk's. Written with AI assistance (Claude).
"""
import hashlib
import secrets
import time

import frappe

from erpnext_drive_integrations.support_help import devices, pages, people, requests

ASKS_PER_HOUR = 10
SHOWN_SECONDS = 60            # so long the other helpers read that somebody was faster
ENDED_MINUTES = 10            # so long an ended request stays in `mine` and in its helper's list
TICKETS = 'support-help:ticket:'
TICKET_SECONDS = 30


def _no(code):
    return {'ok': False, 'code': code}


def _user():
    user = frappe.session.user
    return people.account(user) if user and user != 'Guest' else None


def _is(row, field, user):
    return bool(row) and people.same(row[field], user)


@frappe.whitelist(methods=['POST'])
def ask(kind=None):
    """The person asks for help: `work` or `computer`. The request belongs to the device whose proof the ERP holds."""
    from erpnext_drive_integrations.portal import sso
    if kind not in (people.WORK, people.COMPUTER):
        return _no('bad_request')
    user, session = _user(), sso.computer_session()
    if not user or not session:
        return _no('not_signed_in')
    frappe.db.get_value('User', user, 'name', for_update=True)       # one ask of a person at a time
    for name in requests.current({'person': user, 'state': ['in', [*requests.OPEN]]}):
        if requests.locked(name)['state'] in requests.OPEN:
            return _no('already')
    hour = requests.now() - requests.datetime.timedelta(hours=1)
    if len(requests.current({'person': user, 'asked_at': ['>', hour]})) >= ASKS_PER_HOUR:
        return _no('too_many')
    record = sso.current_record()
    device = devices.of(session, user, record['way'] if 'way' in record.keys() else None)
    if not device:
        return _no('device_unknown')
    if not people.helpers(user, kind):
        return _no('nobody')
    return {'ok': True, 'id': requests.create(kind, user, session, device)}


def _own(id_, field):
    user = _user()
    row = requests.locked(id_) if user else None
    return (row, user) if _is(row, field, user) else (None, user)


@frappe.whitelist(methods=['POST'])
def cancel(id=None):  # noqa: A002 - the contract's name
    row, _ = _own(id, 'person')
    if not row:
        return _no('not_allowed')
    if row['state'] in requests.OPEN:
        requests.write(row, requests.ended('ended_person' if row['state'] == requests.ALLOWED else 'cancelled'))
    return {'ok': True}


@frappe.whitelist(methods=['POST'])
def keep_waiting(id=None):  # noqa: A002
    row, _ = _own(id, 'person')
    if not row or row['state'] != requests.WAITING:
        return _no('not_allowed')
    requests.write(row, {'waiting_since': requests.now()})
    return {'ok': True}


@frappe.whitelist(methods=['POST'])
def end(id=None):  # noqa: A002
    """Ends the help, by either of the two."""
    row, user = _own(id, 'person')
    reason = 'ended_person'
    if not row:
        (row, user), reason = _own(id, 'helper'), 'ended_helper'
    if not row:
        return _no('not_allowed')
    if row['state'] in requests.OPEN:
        requests.write(row, requests.ended(reason))
    return {'ok': True}


@frappe.whitelist(methods=['GET'])
def mine():
    """The person's request, also for a while after its end. `attempt` rises each time a helper asks the person: the Desk hands
    the id to the device once for each. `remind`: nobody answered for `support_help_wait_minutes`. `asked_at`: seconds since 1970."""
    user = _user()
    row = next(iter(requests.rows({'person': user}, limit=1)), None) if user else None
    row = requests.now_of(row)
    if not row or (row['state'] == requests.ENDED and requests.older(row['ended_at'], minutes=ENDED_MINUTES)):
        return {'request': None}
    return {'request': {
        'id': row['name'], 'kind': row['kind'], 'state': row['state'], 'helper': people.full_name(row['helper']),
        'asked_at': int(time.time() - (requests.now() - row['asked_at']).total_seconds()), 'reason': row['reason'] or '', 'attempt': int(row['attempt'] or 0),
        'remind': row['state'] == requests.WAITING and requests.older(row['waiting_since'],
                                                                      minutes=requests.setting('support_help_wait_minutes')),
        'remind_minutes': requests.setting('support_help_wait_minutes')}}


@frappe.whitelist(methods=['GET'])
def list():  # noqa: A001 - the contract's name
    """The requests this person may take, those another took a moment ago (`taken_by_other`), and their own (`mine`), these with
    `reason`: `no_answer` while taken means that the person did not answer the question."""
    user, out = _user(), []
    if not user:
        return {'requests': out}
    found = {row['name']: row for row in requests.rows({'state': ['in', [requests.WAITING, requests.TAKEN, requests.ALLOWED]]})}
    recent = requests.now() - requests.datetime.timedelta(minutes=ENDED_MINUTES)
    found.update({row['name']: row for row in requests.rows({'helper': user, 'state': requests.ENDED, 'ended_at': ['>', recent]})})
    for row in sorted(found.values(), key=lambda each: str(each['asked_at'])):
        row, before = requests.now_of(row), row
        own = _is(row, 'helper', user) or (_is(before, 'helper', user) and row['state'] == requests.ENDED)
        state = row['state']
        if not own:
            if state == requests.ENDED or not people.may_help(user, row['person'], row['kind']):
                continue
            if state != requests.WAITING:
                if requests.older(row['taken_at'], seconds=SHOWN_SECONDS):
                    continue
                state = 'taken_by_other'
        out.append({'id': row['name'], 'name': people.full_name(row['person']), 'kind': row['kind'], 'state': state, 'mine': own,
                    'reason': (row['reason'] or '') if own else ''})
    return {'requests': out}


@frappe.whitelist(methods=['POST'])
def take(id=None):  # noqa: A002
    """The first helper gets it. The same helper may ask again after no answer or a lost connection; the person is asked anew."""
    from erpnext_drive_integrations.portal import sso
    user, session = _user(), sso.computer_session()
    row = requests.locked(id) if user and session else None      # without a session that can end, no view could end with it
    if not row or not people.may_help(user, row['person'], row['kind']):
        return _no('not_allowed')
    own, state = _is(row, 'helper', user), row['state']
    if state in (requests.TAKEN, requests.ALLOWED) and not own:
        return _no('taken_by_other')
    again = own and (state == requests.TAKEN and row['reason'] == 'no_answer' or (
        state == requests.ENDED and row['reason'] == 'lost' and not requests.older(row['ended_at'], minutes=requests.AGAIN_MINUTES)
        and not requests.current({'person': row['person'], 'state': ['in', [*requests.OPEN]]})
        and _still_there(row)))
    if state != requests.WAITING and not again:
        return _no('not_allowed')
    requests.take(row, user, session)
    return {'ok': True}


def _still_there(row):
    from erpnext_drive_integrations.portal import sso
    return sso.computer_session_live(row['session'], row['person'])


@frappe.whitelist(methods=['POST'])
def drop(id=None):  # noqa: A002
    """The helper lets go before anything was shown: the request goes back to everyone who may help."""
    row, _ = _own(id, 'helper')
    if not row:
        return _no('not_allowed')
    if row['state'] == requests.TAKEN:
        requests.write(row, requests.back('ended_helper'))
    elif row['state'] == requests.ALLOWED:
        requests.write(row, requests.ended('ended_helper'))
    return {'ok': True}


def ticket_key(ticket):
    return TICKETS + hashlib.sha256(ticket.encode('ascii')).hexdigest()


@frappe.whitelist(methods=['POST'])
def viewer(id=None):  # noqa: A002
    """After Allow: the relay's address and a ticket, good once and for 30 seconds. Before that `waiting`; when the
    question or the view is over, its reason as the code."""
    from erpnext_drive_integrations.private_network import client_renewal
    from erpnext_drive_integrations.support_help import relay_api
    row, user = _own(id, 'helper')
    if not row:
        return _no('not_allowed')
    if row['state'] == requests.TAKEN:
        return _no(row['reason'] or 'waiting')
    if row['state'] == requests.ENDED:
        return _no(row['reason'] or 'not_allowed')
    if row['redeemed']:
        return _no('not_allowed')
    origin = client_renewal.site_origin()
    if not origin or not relay_api.key():
        return _no('not_available')
    ticket = secrets.token_hex(32)
    url = relay_api.address(origin, row['name'], row['attempt'], ticket)
    if not url:
        return _no('not_available')
    frappe.cache.set_value(ticket_key(ticket), {'view': row['name'], 'helper': user, 'attempt': int(row['attempt']), 'at': time.time()},
                           expires_in_sec=TICKET_SECONDS)
    return {'ok': True, 'url': url, 'ticket': ticket}


@frappe.whitelist(methods=['POST'])
def may_show(id=None, app=None, route=None):  # noqa: A002
    """Whether the helper may see the page the person's Desk is about to draw, by the helper's own rights. Anything unsure is
    a no, and no reason is given. Neither the page nor the answer is kept."""
    user = _user()
    try:
        row = requests.rows({'name': id}, limit=1) if user and requests.readable(id) else []
        row = requests.now_of(row[0]) if row else None
        show = _is(row, 'person', user) and row['state'] in (requests.TAKEN, requests.ALLOWED) and pages.may_show(
            row['helper'], user, app, route) is True
    except Exception as error:  # noqa: BLE001 - what cannot be told is covered; the page is not named in the log
        frappe.log_error(title='Help: whether a page may be shown could not be told', message=type(error).__name__)
        show = False
    return {'ok': True, 'show': show}
