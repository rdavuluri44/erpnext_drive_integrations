"""The device a person's session is on, as the ERP itself knows it (CONTRACT.md, sections 13 and 14): never one a page names.

* A thin client: the person's open Work session whose ticket was given against the thin client's own proof (`Thin Client
  Session.proof`). While the setting `thinclient_ticket_proof` is off the ERP holds no proof: no help from there.
* A Windows client: the approved client this session proved (`keep`, for the sign-in's proof to call). It stands with the session
  in the sign-in's registry: a cache would lose it at every migrate, and before the session ends. Without it, the one
  approved client recorded as this person's, because its key signed for them (`client_renewal`).

A wrong device here shows nothing to anybody: the device itself signs its questions (`device_api`), and only the request's own
device gets an answer. Written with AI assistance (Claude).
"""
import datetime

import frappe

from erpnext_drive_integrations.private_network import client_renewal, thinclient_keys
from erpnext_drive_integrations.private_network import thinclient_approval as rules

THIN, WINDOWS = 'thin-client', 'windows-client'      # portal.browser_block's words for how a sign-in was made
SEEN_MINUTES = 30        # an open thin client session not heard from for longer is closed by the hourly job


def keep(session, machine_key):
    """This signed-in session (the registry's key) proved itself as this approved Windows client."""
    from erpnext_drive_integrations.portal import sso
    with sso.registry() as db:
        db.execute('UPDATE sessions SET client=? WHERE site=? AND hash=?', (machine_key, frappe.local.site, session))


def kept(session):
    """The machine key `keep` was told, or None; also before the migrate that adds the column."""
    from erpnext_drive_integrations.portal import sso
    with sso.registry() as db:
        row = db.execute('SELECT * FROM sessions WHERE site=? AND hash=?', (frappe.local.site, session)).fetchone()
    return row['client'] if row and 'client' in row.keys() else None


def _windows(name):
    row = frappe.db.get_value(client_renewal.RECORD, name, ['name', 'node_name', 'renew_key', 'until'], as_dict=True) if name else None
    today = client_renewal._now().date().isoformat()
    if not row or not row['renew_key'] or (row['until'] and str(row['until'])[:10] < today):
        return None
    return {'device': row['node_name'], 'machine_key': row['name']}


def _thin(user):
    since = client_renewal._now() - datetime.timedelta(minutes=SEEN_MINUTES)
    rows = frappe.get_all('Thin Client Session', filters={
        'user': user, 'status': 'open', 'profile': 'Work', 'proof': ['in', [thinclient_keys.TPM, thinclient_keys.APPROVAL]],
        'last_seen': ['>', since]}, fields=['device'], order_by='started_at desc', limit=1)
    if not rows:
        return None
    keys = frappe.get_all(thinclient_keys.RECORD, filters={'node_name': rows[0]['device'], 'valid_until': ['>', client_renewal._now()]},
                          pluck='machine_key')
    return {'device': rows[0]['device'], 'machine_key': keys[0]} if len(keys) == 1 else None


def of(session, user, way=None):
    """{device, machine_key} of this session, or None. way: how the sign-in was made (`portal.browser_block`)."""
    if way != THIN:
        found = _windows(kept(session))
        if found:
            return found
    thin = _thin(user) if way != WINDOWS else None
    if thin or way == THIN:
        return thin
    mine = frappe.get_all(client_renewal.RECORD, filters={'person': user}, pluck='name')
    return _windows(mine[0]) if len(mine) == 1 else None


def key(machine_key, name):
    """The public half of this approved client's signing key, or None."""
    if rules.is_desktop(name):
        row = _windows(machine_key)
        return frappe.db.get_value(client_renewal.RECORD, machine_key, 'renew_key') if row and row['device'] == name else None
    rows = frappe.get_all(thinclient_keys.RECORD, filters={
        'machine_key': machine_key, 'node_name': name, 'valid_until': ['>', client_renewal._now()]}, pluck='public_key')
    return rows[0] if len(rows) == 1 else None


def readable(machine_key, name):
    return (isinstance(machine_key, str) and bool(rules.MACHINE_KEY.fullmatch(machine_key))
            and isinstance(name, str) and (rules.is_desktop(name) or bool(rules.NAME.fullmatch(rules.pc_of(name)[0]))))
