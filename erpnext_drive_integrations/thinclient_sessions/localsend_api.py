"""The LocalSend transfer record, the server's calls (P311; owner, 20 December 2026: "LS: server need to keep a track of
who sent whom and what"; "copy not requried", "only admin", then "go, add it to this build").

- `report`: the thin client's LocalSend service reports one send or receive, with the ticket of the Work session it
  happened in (thinclient_sessions.ticket, signed by this site for that person on that thin client). The ticket is the
  proof of who and which thin client; a report naming another person or thin client is refused. Each report carries
  its own id: sent again, it changes nothing.
- `windows_ticket` (P198): a ticket for the reports of a Windows client, for the person signed in to the Desk there. It
  writes reports and nothing else: no Work session, no Personal, no thin client's rights.
- `peer_statement` and `check_statement` (P198): the ERP vouches for who sits at a private-network address, so a Windows
  client's person can be shown as verified; what that PC says of itself never is.
- `purge`: the daily job; records older than `localsend_retention_days` (Thin Client Profile Settings, 365 by default,
  30 to 3650) are deleted.

The records (doctype LocalSend Transfer) are read only, for System Manager only: no one edits or deletes one; only
the daily job deletes. No copy of any file is kept. Written with AI assistance (Claude).
"""
import json
import secrets

import frappe

from erpnext_drive_integrations.thinclient_sessions import api as sessions
from erpnext_drive_integrations.thinclient_sessions import localsend, rules

DOCTYPE = 'LocalSend Transfer'


def clock():
    return sessions.clock()     # the session log's clock (the tests set their own)


def _refuse(code, message, status):
    frappe.local.response['http_status_code'] = status
    return {'ok': False, 'error': code, 'message': message}


def _body():
    data = dict(frappe.form_dict or {})
    raw = getattr(getattr(frappe, 'request', None), 'data', None)
    if raw and not data.get('ticket'):
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                data.update(parsed)
        except (ValueError, TypeError):
            pass
    data.pop('cmd', None)
    return data


def _windows_key():
    from frappe.utils.password import get_encryption_key
    return localsend.windows_key(get_encryption_key())


@frappe.whitelist(methods=['POST'])
def windows_ticket(device=None):
    """P198: the ticket for a Windows client's transfer reports. The person and the sign-in are this request's own
    session; it lasts an hour and ends with that sign-in. `device` is the PC's name, a label only."""
    from erpnext_drive_integrations.portal import sso
    user = frappe.session.user
    key = sso.computer_session() if user and user != 'Guest' else None
    if not key:
        return _refuse('ls_signed_out', 'Sign in first.', 403)
    try:
        return {'ok': True, 'ticket': localsend.windows_ticket(_windows_key(), key, user, device, int(clock()))}
    except localsend.Refused as exc:
        return _refuse(exc.code, exc.message, exc.status)


def _windows_claim(ticket, now):
    """The claim of a Windows client's ticket whose sign-in still stands; None for any other ticket."""
    claim = localsend.read_windows_ticket(_windows_key(), ticket, now)
    if claim:
        from erpnext_drive_integrations.portal import sso
        if not sso.computer_session_live(claim['k'], claim['u']):
            raise localsend.Refused('ls_signed_out', 'the sign-in this ticket was given to has ended', 403)
    return claim


STATEMENTS = 'p198:localsend-statement:'
COUNTS = 'p198:localsend-count:'
STATEMENTS_PER_HOUR = 60       # a person's Desk asks every 5 minutes
CHECKS_PER_HOUR = 1200         # a list of colleagues, each checked again every 2 minutes while it is open


def _within(what, limit):
    """This person's calls of this kind in the current hour, counted; False past the limit."""
    key = frappe.cache.make_key(f'{COUNTS}{what}:{frappe.session.user}:{int(clock()) // 3600}')
    count = frappe.cache.incr(key)
    if count == 1:
        frappe.cache.expire(key, 3700)
    return count <= limit


def _kept(statement):
    key = localsend.statement_key(statement)
    return frappe.cache.get_value(STATEMENTS + key) if key else None


def _name_of(kept):
    """The full name of a statement's person, from the ERP; None for an account that is switched off or has no name."""
    if not frappe.db.get_value('User', kept['user'], 'enabled'):
        return None
    return sessions._full_name(kept['user']) or None


@frappe.whitelist(methods=['POST'])
def peer_statement(address=None):
    """P198: a random statement that this request's person sits at this private-network address, for this computer sign-in
    only. It says nothing by itself: the ERP keeps what it stands for, and `check_statement` answers."""
    from erpnext_drive_integrations.portal import sso
    user = frappe.session.user
    key = sso.computer_session() if user and user != 'Guest' else None
    if not key:
        return _refuse('ls_signed_out', 'Sign in first.', 403)
    where = localsend.private_address(address)
    if not where:
        return _refuse('ls_bad_request', 'address is not a private-network address', 400)
    if not _within('statement', STATEMENTS_PER_HOUR):
        return _refuse('ls_too_many', 'too many statements in this hour', 429)
    statement = secrets.token_urlsafe(32)
    frappe.cache.set_value(STATEMENTS + localsend.statement_key(statement),
                           {'user': user, 'session': key, 'address': where, 'made': int(clock())},
                           expires_in_sec=localsend.STATEMENT_KEPT_SECONDS)
    return {'ok': True, 'statement': statement, 'expires_in': localsend.STATEMENT_SECONDS}


@frappe.whitelist(methods=['POST'])
def check_statement(statement=None, address=None):
    """P198: {ok, full_name} for a live statement made for exactly this address (the one the private network reports for the
    other device); every other case is the same {ok: false}, without a reason."""
    from erpnext_drive_integrations.portal import sso
    no = {'ok': False}
    if frappe.session.user in (None, '', 'Guest') or not _within('check', CHECKS_PER_HOUR):
        return no
    kept = _kept(statement)
    if not localsend.statement_fits(kept, address, int(clock())) or not sso.computer_session_live(kept['session'], kept['user']):
        return no
    name = _name_of(kept)
    return {'ok': True, 'full_name': name} if name else no


def _vouch(values, statement, now):
    """A report's other person, as the ERP vouched for them at the time of the transfer; else the values as they are. The
    sign-in had to stand when the statement was made; one ended since (at most 10 minutes later) still counts here."""
    kept = _kept(statement)
    if not localsend.statement_fits(kept, values['peer_address'], now, values['at']):
        return values
    name = _name_of(kept)
    return localsend.vouched(values, name) if name else values


@frappe.whitelist(allow_guest=True, methods=['POST'])
def report(**_ignored):
    """One LocalSend send or receive from a thin client: {ticket, id, at, direction, result, file_name, file_size,
    sha256, detail, peer_alias, peer_address, peer_fingerprint, peer_verified, peer_full_name, drive_path,
    drive_link, peer_statement (optional, P198), user (optional), device (optional)}. Answers {ok} or {ok, duplicate}."""
    data = _body()
    try:
        now = int(clock())
        windows = _windows_claim(data.get('ticket'), now)
        claim = windows or rules.read_ticket(sessions._key(), data.get('ticket'), now,
                                             sessions.settings()['ticket_max_hours'])
    except (rules.Refused, localsend.Refused) as exc:
        return _refuse(exc.code, exc.message, 403)
    try:
        values = localsend.check(data, claim)
        if windows:
            values, claim = localsend.from_windows(values, claim)
        values = _vouch(values, data.get('peer_statement'), now)
        existing = frappe.get_all(DOCTYPE, filters={'name': values['id']}, fields=['name', 'user', 'device'], limit=1)
        if existing:
            if not localsend.same_reporter(existing[0], claim):
                return _refuse('ls_id_taken', 'this id belongs to another report', 409)
            return {'ok': True, 'duplicate': True}
        # a Windows client's report is recorded at the server's own time (P198)
        at = now if windows else localsend.when(values['at'], sessions._load(claim['s']), now)
    except localsend.Refused as exc:
        return _refuse(exc.code, exc.message, exc.status)
    fields = localsend.record(values, claim, sessions._full_name(claim['u']), at)
    fields['at'] = sessions._dt(at)
    doc = frappe.get_doc(dict(fields, doctype=DOCTYPE, name=values['id']))
    frappe.local.flags.localsend_report = True      # the doctype's guard lets only this insert through
    try:
        doc.insert(ignore_permissions=True)
    finally:
        frappe.local.flags.localsend_report = False
    return {'ok': True}


def purge():
    """Daily: records older than the retention (365 days by default, 30 to 3650) are deleted."""
    default, low, high, _what = rules.SETTINGS['localsend_retention_days']
    before = localsend.purge_before(int(clock()), sessions.settings()['localsend_retention_days'], default, low, high)
    names = [d['name'] for d in frappe.get_all(DOCTYPE, filters={'at': ['<', sessions._dt(before)]}, fields=['name'])]
    frappe.local.flags.localsend_purge = True       # the doctype's guard lets only these deletes through
    try:
        for name in names:
            frappe.delete_doc(DOCTYPE, name, ignore_permissions=True, force=True)
    finally:
        frappe.local.flags.localsend_purge = False
    return len(names)


def may_read(user=None):
    user = user or frappe.session.user
    return bool(user) and user != 'Guest' and 'System Manager' in frappe.get_roles(user)



TRANSFER_FIELDS = ['name', 'at', 'from_party', 'to_party', 'file_name', 'result']   # the doctype's list columns
TRANSFERS_MAX = 200


@frappe.whitelist(methods=['GET'])
def transfers(limit=None):
    """P369 step 1: the section LocalSend transfers of the Admin tab "Thin clients", the newest first: Time, From, To,
    File and Result, the doctype's own list columns. System Manager only, as the records."""
    if not may_read():
        frappe.throw('Not permitted', frappe.PermissionError)
    try:
        count = max(1, min(TRANSFERS_MAX, int(limit or TRANSFERS_MAX)))
    except (TypeError, ValueError):
        count = TRANSFERS_MAX
    rows = frappe.get_all(DOCTYPE, fields=TRANSFER_FIELDS, order_by='at desc', limit=count)
    return {'transfers': [{'at': str(r.get('at') or ''), 'from': r.get('from_party') or '', 'to': r.get('to_party') or '',
                           'file': r.get('file_name') or '', 'result': r.get('result') or ''} for r in rows]}
