"""The LocalSend transfer record, the server's calls (P311; owner, 20 December 2026: "LS: server need to keep a track of
who sent whom and what"; "copy not requried", "only admin", then "go, add it to this build").

- `report`: the thin client's LocalSend service reports one send or receive, with the ticket of the Work session it
  happened in (thinclient_sessions.ticket, signed by this site for that person on that thin client). The ticket is the
  proof of who and which thin client; a report naming another person or thin client is refused. Each report carries
  its own id: sent again, it changes nothing.
- `purge`: the daily job; records older than `localsend_retention_days` (Thin Client Profile Settings, 365 by default,
  30 to 3650) are deleted.

The records (doctype LocalSend Transfer) are read only, for System Manager only: no one edits or deletes one; only
the daily job deletes. No copy of any file is kept. Written with AI assistance (Claude).
"""
import json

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


@frappe.whitelist(allow_guest=True, methods=['POST'])
def report(**_ignored):
    """One LocalSend send or receive from a thin client: {ticket, id, at, direction, result, file_name, file_size,
    sha256, detail, peer_alias, peer_address, peer_fingerprint, peer_verified, peer_full_name, drive_path,
    drive_link, user (optional), device (optional)}. Answers {ok} or {ok, duplicate}."""
    data = _body()
    try:
        now = int(clock())
        claim = rules.read_ticket(sessions._key(), data.get('ticket'), now, sessions.settings()['ticket_max_hours'])
    except rules.Refused as exc:
        return _refuse(exc.code, exc.message, 403)
    try:
        values = localsend.check(data, claim)
        existing = frappe.get_all(DOCTYPE, filters={'name': values['id']}, fields=['name', 'user', 'device'], limit=1)
        if existing:
            if not localsend.same_reporter(existing[0], claim):
                return _refuse('ls_id_taken', 'this id belongs to another report', 409)
            return {'ok': True, 'duplicate': True}
        at = localsend.when(values['at'], sessions._load(claim['s']), now)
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
