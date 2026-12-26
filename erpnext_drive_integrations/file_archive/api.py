"""The archive's calls for the Desk and the phone app (P397, contract section 20), signed in.

A person may ask for, and hears of, only the files they may open now: the kind's own rule answers, at every call. A file
that is not there and one they may not open get the same answer. Refusals: `{ok: false, code}`, codes in `rules.REFUSALS`.

Written with AI assistance (Claude Code).
"""
import json
import re

import frappe
from frappe.utils import add_days, get_datetime, now_datetime

from erpnext_drive_integrations.file_archive import kinds, ledger, rules, service


def _no(code):
    return {'ok': False, 'code': code}


def _person():
    user = frappe.session.user
    if user in ('Guest', '', None):
        frappe.throw('Not permitted', frappe.PermissionError)
    return user


def _here(adapter, item):
    return bool((adapter.look(item) or {}).get('here'))


def _state(entry, waiting, adapter, item):
    """(state, until): `here`, `archived` or `coming`. Whether the bytes are here is asked, not taken from the entry: a move
    may have been cut off, and a file may have disappeared."""
    if entry and entry['state'] in rules.HELD and not _here(adapter, item):
        return ('coming' if waiting else 'archived'), None
    return 'here', entry['here_until'] if entry and entry['state'] == rules.HERE else None


def _open(adapter, item):
    """Where the person opens the file: a path on our own host, or ''. Never an address of another host, whatever a kind
    answers."""
    path = adapter.open_path(item)
    return path if isinstance(path, str) and re.fullmatch(r'/(?![/\\])[!-\[\]-~]*', path) else ''


def _waiting(entry):
    return bool(entry and frappe.db.exists(rules.REQUEST, {'archived_file': entry['name'], 'state': rules.OPEN}))


@frappe.whitelist(methods=['POST'])
def ask(kind=None, id=None):
    """`asked`: noted, it will be here within 24 hours. `coming`: somebody has asked already; this person is told too.
    `here`: it can be opened."""
    user, item = _person(), rules.clean_id(id)
    adapter = kinds.adapters().get(kind) if kind in rules.KINDS else None
    if adapter is None or not adapter.ready():
        return _no('not_available')
    if item is None or not adapter.may_open(item, user):
        return _no('not_found')
    entry = ledger.find(kind, item, lock=True)      # the row is held: the engine cannot pass by between look and note
    if not entry or entry['state'] in (rules.COPYING, rules.HERE) and _here(adapter, item):
        return {'ok': True, 'state': 'here'}
    if entry['state'] not in rules.HELD:
        return _no('not_found')
    already, key = _waiting(entry), ledger.request_key(entry['name'], user)
    mine = frappe.db.get_value(rules.REQUEST, key, ['state'], as_dict=True, for_update=True)
    if not mine or mine['state'] != rules.OPEN:
        today = frappe.get_all(rules.REQUEST, filters={'person': user, 'asked_at': ['>', add_days(now_datetime(), -1)]},
                               pluck='name')
        if len(today) >= service.settings()['archive_asks_per_day']:
            return _no('too_many')
        fresh = {'state': rules.OPEN, 'asked_at': now_datetime(), 'late': 0, 'told': 0, 'here_until': None,
                 'answered_at': None}
        if mine:
            frappe.db.set_value(rules.REQUEST, key, fresh)
        else:
            ledger.insert(rules.REQUEST, {'request_key': key, 'archived_file': entry['name'], 'person': user, **fresh})
    return {'ok': True, 'state': 'coming' if already else 'asked'}


@frappe.whitelist(methods=['GET', 'POST'])
def state(kind=None, ids=None):
    """`{ok, files: {id: {state, until, open}}}` for the note beside each file; a file this person may not open is left out."""
    user = _person()
    if isinstance(ids, str):
        try:
            ids = json.loads(ids)
        except ValueError:
            ids = None
    adapter = kinds.adapters().get(kind) if kind in rules.KINDS else None
    if adapter is None or not adapter.ready():
        return _no('not_available')
    if not isinstance(ids, list) or len(ids) > rules.IDS_MAX:
        return _no('too_many')
    files = {}
    for item in filter(None, map(rules.clean_id, ids)):
        if adapter.may_open(item, user):
            entry = ledger.find(kind, item, ['name', 'state', 'here_until'])
            found, until = _state(entry, _waiting(entry), adapter, item)
            files[item] = {'state': found, 'until': str(until) if until else None,
                           'open': _open(adapter, item) if found == 'here' else ''}
    return {'ok': True, 'files': files}


@frappe.whitelist(methods=['GET'])
def news():
    """What the Desk's fixed place tells this person, until `seen`: `{ok, news: [{id, event, kind, file, name, until,
    open}]}`. `event`: `arrived` (with the last day it can be opened, and the path that opens it), `late`, `failed`."""
    user, now, out = _person(), now_datetime(), []
    adapters = kinds.adapters()
    for row in frappe.get_all(rules.REQUEST, filters={'person': user, 'told': 0, 'state': ['in', (rules.OPEN, rules.SERVED,
                                                                                                rules.FAILED)]},
                              fields=['name', 'archived_file', 'state', 'late', 'here_until'], order_by='asked_at asc',
                              limit_page_length=50):
        if row['state'] == rules.OPEN and not row['late']:
            continue
        if row['state'] == rules.SERVED and get_datetime(row['here_until']) < now:
            continue
        entry = frappe.db.get_value(rules.ENTRY, row['archived_file'], ['kind', 'item'], as_dict=True)
        adapter = adapters.get(entry['kind']) if entry else None
        if adapter is None or not adapter.ready() or not adapter.may_open(entry['item'], user):
            continue
        out.append({'id': row['name'], 'kind': entry['kind'], 'file': entry['item'], 'name': adapter.name(entry['item']),
                    'event': {rules.OPEN: 'late', rules.SERVED: 'arrived', rules.FAILED: 'failed'}[row['state']],
                    'until': str(row['here_until']) if row['state'] == rules.SERVED else None,
                    'open': _open(adapter, entry['item']) if row['state'] == rules.SERVED else ''})
    return {'ok': True, 'news': out}


@frappe.whitelist(methods=['POST'])
def seen(id=None):
    """The person has read this message."""
    user, key = _person(), rules.clean_id(id)
    row = key and frappe.db.get_value(rules.REQUEST, key, ['person', 'state'], as_dict=True, for_update=True)
    if not row or row['person'] != user:
        return _no('not_found')
    frappe.db.set_value(rules.REQUEST, key, {'told': 1, **({} if row['state'] == rules.OPEN else {'state': rules.DONE})})
    return {'ok': True}


@frappe.whitelist(methods=['GET'])
def entries(start=0):
    """The administrators' list: what people wait for and what has a problem, newest first, 50 at a time. Names only, no
    contents; for a private file only the person and the date."""
    from erpnext_drive_integrations.admin_alerts.api import is_admin
    if not is_admin(_person()):
        return _no('not_allowed')
    start = max(0, rules.number(start) or 0)
    rows = frappe.get_all(rules.ENTRY, filters={'state': ['!=', rules.DELETED]}, order_by='modified desc',
                          fields=['name', 'kind', 'file_name', 'private', 'person', 'state', 'problem', 'away_at', 'here_until'],
                          limit_start=start, limit_page_length=51)
    out = []
    for row in rows[:50]:
        asked = frappe.get_all(rules.REQUEST, filters={'archived_file': row['name'], 'state': rules.OPEN},
                               fields=['person', 'asked_at', 'late'], order_by='asked_at asc')
        out.append({'id': row['name'], 'kind': row['kind'], 'name': '' if row['private'] else row['file_name'],
                    'person': row['person'], 'state': row['state'], 'problem': row['problem'] or '',
                    'date': str(row['away_at'] or ''), 'until': str(row['here_until'] or ''),
                    'asked': [{'person': one['person'], 'at': str(one['asked_at']), 'late': bool(one['late'])}
                              for one in asked]})
    return {'ok': True, 'entries': out, 'more': len(rows) > 50}
