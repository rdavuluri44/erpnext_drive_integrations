"""The thin clients' profiles and session log, the server's calls (P236; owner, 13 December 2026).

- `offer`: before anyone signs in, whether a thin client shows Personal at its start screen (guest; the answer holds
  nothing but yes or no and until when).
- `ticket`: after the company sign-in, the Desk page on a thin client asks for a ticket for the session the person
  starts there (Work or Personal). For Personal the admin's rules are applied here (rules.decide: the role, the
  site's switch, restricted hours and short sessions). The session's row is written at once, so the record exists
  the moment the person is let in.
- `event`: the thin client itself writes the session's start, a beat every few minutes and its end, with the ticket
  (guest: the ticket is the proof, signed with this site's own key). Every event may arrive more than once (the thin
  client keeps it until it gets an answer): the row comes out the same.
- `live`, `totals`, `sessions`: the admin page's reads, for System Manager and the roles the admin named.

Only who, which thin client, which site, which profile and when is recorded; never the sites visited, page titles or
anything typed (owner, 13 December 2026). Written with AI assistance (Claude).
"""
import datetime
import json
import time

import frappe

from erpnext_drive_integrations.thinclient_sessions import free_time, rules

SETTINGS = 'Thin Client Profile Settings'
SESSION = 'Thin Client Session'
FIELDS = ['name', 'user', 'full_name', 'profile', 'device', 'site', 'started_at', 'last_seen', 'ended_at',
          'duration_seconds', 'end_reason', 'status', 'closed_by_server', 'short', 'planned_end']
clock = time.time            # the tests set their own


# ---------- settings ----------

def stored():
    """(values, devices, sites, restricted hours, office hours) as the settings screen saved them; empty before the
    first save or the migrate."""
    try:
        doc = frappe.get_single(SETTINGS).as_dict()
    except Exception:  # noqa: BLE001 - the doctype is not installed yet: the defaults
        return {}, [], [], [], []
    return (doc, list(doc.get('devices') or []), list(doc.get('sites') or []),
            list(doc.get('restricted_hours') or []), list(doc.get('office_hours') or []))


def settings():
    saved = stored()
    return rules.clean(*saved, holidays=free_time.holidays(saved[1], saved[4], _now_in(None).date()))


def holiday_notes():
    """For the settings page: whose holidays are asked for and cannot be read."""
    _values, devices, _sites, _restricted, office = stored()
    return free_time.notes(devices, office, _now_in(None).date())


def _system_zone():
    try:
        from frappe.utils import get_system_timezone
        return rules.zone(get_system_timezone()) or datetime.timezone.utc
    except Exception:  # noqa: BLE001
        return datetime.timezone.utc


def _now_in(tz):
    return datetime.datetime.fromtimestamp(clock(), rules.zone(tz) or _system_zone())


def _key():
    from frappe.utils.password import get_encryption_key
    return rules.ticket_key(get_encryption_key())


# ---------- rows (the doctype stores the site's own local time; the rules work in unix seconds) ----------

def _dt(unix):
    if unix is None:
        return None
    return datetime.datetime.fromtimestamp(int(unix), _system_zone()).replace(tzinfo=None)


def _unix(value):
    if not value:
        return None
    if isinstance(value, str):
        value = datetime.datetime.fromisoformat(value.split('.')[0])
    if value.tzinfo is None:
        value = value.replace(tzinfo=_system_zone())
    return int(value.timestamp())


def _row(doc):
    return {'session_id': doc['name'], 'user': doc.get('user'), 'full_name': doc.get('full_name'),
            'profile': doc.get('profile'), 'device': doc.get('device'), 'site': doc.get('site') or '',
            'started': _unix(doc.get('started_at')), 'last_seen': _unix(doc.get('last_seen')),
            'ended': _unix(doc.get('ended_at')), 'duration': doc.get('duration_seconds'),
            'reason': doc.get('end_reason') or '', 'status': doc.get('status') or 'open',
            'closed_by_server': bool(doc.get('closed_by_server')), 'short': bool(doc.get('short')),
            'planned_end': _unix(doc.get('planned_end'))}


def _fields(row):
    return {'last_seen': _dt(row.get('last_seen')), 'started_at': _dt(row.get('started')),
            'ended_at': _dt(row.get('ended')), 'duration_seconds': row.get('duration') or 0,
            'end_reason': row.get('reason') or '', 'status': row.get('status') or 'open',
            'closed_by_server': 1 if row.get('closed_by_server') else 0, 'planned_end': _dt(row.get('planned_end'))}


def _load(session_id):
    found = frappe.get_all(SESSION, filters={'name': session_id}, fields=FIELDS, limit=1)
    return _row(found[0]) if found else None


def _locked(session_id):
    """The row as it is now, held until this request is over: whoever writes it at the same moment waits, or is waited for."""
    doc = frappe.db.get_value(SESSION, session_id, FIELDS, as_dict=True, for_update=True)
    return _row(doc) if doc else None


def _save(row):
    frappe.db.set_value(SESSION, row['session_id'], _fields(row), update_modified=False)


def _create(session_id, user, profile, device, site, now, short=False, proof=None):
    doc = frappe.get_doc({'doctype': SESSION, 'name': session_id, 'session_id': session_id, 'user': user,
                          'full_name': _full_name(user), 'profile': rules.PROFILE_NAMES[profile], 'device': device,
                          'site': site, 'started_at': _dt(now), 'last_seen': _dt(now), 'status': 'open',
                          'duration_seconds': 0, 'short': 1 if short else 0, **({'proof': proof} if proof else {})})
    doc.insert(ignore_permissions=True)
    return _load(session_id)


def _full_name(user):
    try:
        return frappe.utils.get_fullname(user) or user
    except Exception:  # noqa: BLE001
        return user


def _close(names, minutes):
    """Each of these sessions that is still open and was not heard from for `minutes` is closed as "unknown", at its last word: asked again
    behind the lock on its own row and written by itself, so an end or a beat that came first counts. Returns how many."""
    closed = 0
    for name in names:
        row = _locked(name)
        for new in rules.stale([row], int(clock()), minutes_=minutes) if row else []:
            _save(new)
            closed += 1
        frappe.db.commit()
    return closed


def _close_others(device, keep):
    """A new session on a thin client closes any other still open there. Called after `ticket` committed: a plain read then shows one that
    a beat opened a moment ago (`_open_again`), and locks nobody else's rows. It never costs the ticket: what could not be closed after
    two tries is closed by the next session there or by the hourly job, also when it is still heard from (`_replaced`)."""
    for last in (False, True):
        try:
            _close([name for name, in frappe.db.get_values(SESSION, {'device': device, 'status': 'open', 'name': ['!=', keep]}, 'name', order_by=None)], 0)
            return
        except Exception:  # noqa: BLE001 - the new session is on record already
            frappe.db.rollback()
            if last:
                frappe.log_error(title='P198: an older session on a thin client could not be closed')


def _refuse(code, message, status):
    frappe.local.response['http_status_code'] = status
    return {'ok': False, 'error': code, 'message': message}


# ---------- the calls ----------

@frappe.whitelist(allow_guest=True, methods=['GET'])
def offer(device=None, tz=None, was=None):
    """Whether this thin client shows Personal now: {personal, until}, whether its site keeps what people do there (keep), and whether a session needs the thin client's proof:
    ticket_proof 'on' or 'off' (P394; 'watch' is 'off' here: nobody is refused, so the thin client does nothing else).
    Nothing else is said. was: `rules.known_as`."""
    if not isinstance(device, str) or not rules.DEVICE.match(device):
        return {'personal': False, 'until': None}
    from erpnext_drive_integrations.thinclient_sessions import ticket_proof
    s = settings()
    known = rules.known_as(s, device, was)
    return {**rules.offer(s, known, _now_in(tz)), 'keep': rules.keeps(s, known),
            'ticket_proof': 'on' if ticket_proof.mode() == 'on' else 'off'}


@frappe.whitelist(methods=['POST'])
def ticket(profile=None, session_id=None, device=None, tz=None, challenge=None, key=None, signature=None,
           was=None):
    """The ticket for a session a signed-in person starts on a thin client; the row is written now. challenge, key and
    signature (P394): the thin client's proof, asked for by the setting `thinclient_ticket_proof` (ticket_proof.py).
    was: the name an older image gave this thin client; the settings made for it still count (`rules.known_as`)."""
    user = frappe.session.user
    if not user or user == 'Guest':
        return _refuse('tc_not_signed_in', 'Sign in first.', 403)
    try:
        rules.check_request(profile, session_id, device)
    except rules.Refused as exc:
        return _refuse(exc.code, exc.message, 400)
    from erpnext_drive_integrations.thinclient_sessions import guest_box, ticket_proof
    proof = ticket_proof.check(profile, session_id, device, challenge, key, signature, was)
    if proof == ticket_proof.NONE and ticket_proof.mode() == 'on':
        return _refuse('tc_not_proven', 'tc_not_proven', 403)
    note = guest_box.note(proof, key) if profile == 'personal' else None
    proof = None if ticket_proof.mode() == 'off' else proof
    tz = rules.tz_name(tz)
    s = settings()
    was = was if isinstance(was, str) and rules.DEVICE.match(was) and was != device else None
    known = rules.known_as(s, device, was)
    now = int(clock())
    row = _load(session_id)
    taken = lambda: _refuse('tc_session_taken', 'This session belongs to someone else; reload the page.', 409)
    if row and row['user'] != user:
        return taken()
    short = bool(row and row.get('short'))
    if profile == 'personal' and row is None:
        try:
            short = rules.decide(s, known, user, frappe.get_roles(user), _now_in(tz), _shorts(user, now))['short']
        except rules.Refused as exc:
            return _refuse(exc.code, exc.message, 403)
    site = (s['devices'].get(known) or {}).get('site', '')
    for last in (False, True):
        try:
            row = row or _create(session_id, user, profile, device, site, now, short, proof)
            _keep_signin(session_id)
            break
        except frappe.QueryDeadlockError:      # with a beat's locking reads: the database undid all of it, so once more
            frappe.db.rollback()
            if last:
                raise
            row = _load(session_id)
            if row and row['user'] != user:
                return taken()
    # When this server wrote the row, not the row's start: the `start` event may have moved that to the PC's own clock.
    issued = _unix(frappe.db.get_value(SESSION, session_id, 'creation')) or now
    answer = {'ok': True, 'ticket': rules.make_ticket(_key(), session_id, user, profile, device, tz, issued, short, was, note),
              'user': user, 'full_name': _full_name(user), 'profile': profile}
    if profile == 'personal':
        answer['short'] = short
        answer['policy'] = rules.policy(s, known, user, frappe.get_roles(user), _now_in(tz), dict(row, started=issued))
    # The answer is ready: nothing after this commit can fail the ticket, so no session is kept that nobody got a ticket for.
    frappe.db.commit()
    _close_others(device, session_id)
    return answer


def _keep_signin(session_id):
    """Which sign-in this session belongs to (a hash, `sso.computer_session`), for `_goes_on`. Without it the session works, and
    only never opens again."""
    try:
        from erpnext_drive_integrations.portal import sso
        key = sso.computer_session()
        if key:
            frappe.db.set_value(SESSION, session_id, 'signin', key, update_modified=False)
    except frappe.QueryDeadlockError:       # the new row went with it: `ticket` writes both again
        raise
    except Exception:  # noqa: BLE001 - no sign-in stops for it
        pass


def _goes_on(row, claim, lock=False):
    """P198: whether a session closed for silence may open again: the account is active, no newer session was opened on that
    thin client (under either of its names) or by that person anywhere, and the person's sign-in still stands and is their
    newest on a computer. "Newer" goes by the server's own time of writing the row, never by a PC's clock. What cannot be read
    is no. lock: a locking read, which also sees a session written since this request began and waits for one being written."""
    if not frappe.db.get_value('User', row['user'], 'enabled'):
        return False
    kept = frappe.db.get_value(SESSION, row['session_id'], ['creation', 'signin'], as_dict=True)
    if not kept or not kept['creation']:
        return False
    names = [name for name in {row['device'], claim['d'], claim.get('w')} if name]
    for whose in ({'device': ['in', names]}, {'user': row['user']}):
        if frappe.db.get_values(SESSION, {**whose, 'name': ['!=', row['session_id']], 'creation': ['>=', kept['creation']]}, 'name',
                                for_update=lock, order_by=None, limit=1):
            return False
    try:
        from erpnext_drive_integrations.portal import sso
        return not sso.enabled() or bool(kept['signin'] and sso.computer_session_current(kept['signin'], row['user']))
    except Exception:  # noqa: BLE001
        return False


def _open_again(row, claim):
    """`event` holds the row, so of two beats the second finds it open and an end that came first stays. Everything else is asked
    again with locking reads. A beat and a new session's ticket that block each other: the database stops either of them. The ticket is
    written once more; a stopped beat leaves the session closed, and the next beat asks again."""
    try:
        if _goes_on(row, claim) and _goes_on(row, claim, lock=True):
            row = rules.opened(row)
            _save(row)
        return row
    except Exception:  # noqa: BLE001 - a deadlock or a wait too long: closed as before
        frappe.db.rollback()               # the lock is gone with it: read again, an end may have come
        return _locked(row['session_id']) or row


def _shorts(user, now):
    """The person's short Personal sessions of the last two days, on any thin client (for the daily limit and the
    gap)."""
    docs = frappe.get_all(SESSION, filters={'user': user, 'short': 1, 'started_at': ['>', _dt(now - 2 * 86400)]},
                          fields=FIELDS)
    return [_row(d) for d in docs]


def _body():
    """The event's values from a JSON or form body."""
    data = dict(frappe.form_dict or {})
    raw = getattr(getattr(frappe, 'request', None), 'data', None)
    if raw and not data.get('ticket'):
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                data.update(parsed)
        except (ValueError, TypeError):
            pass
    return data


@frappe.whitelist(allow_guest=True, methods=['POST'])
def event(ticket=None, kind=None, at=None, reason=None):
    """One event of a session from the thin client: start, beat or end. Answers {ok, policy}. The row is read behind its lock and held
    until it is written: of a beat and an end at the same moment, the end stays, whichever came first."""
    if ticket is None:
        data = _body()
        ticket, kind, at, reason = data.get('ticket'), data.get('kind'), data.get('at'), data.get('reason')
    try:
        now = int(clock())
        s = settings()
        claim = rules.read_ticket(_key(), ticket, now, s['ticket_max_hours'])
        known = rules.known_as(s, claim['d'], claim.get('w'))
    except rules.Refused as exc:
        return _refuse(exc.code, exc.message, 403)
    # The row is the first thing read in a transaction of its own: under MariaDB's `innodb_snapshot_isolation` a row that somebody
    # changed since an earlier read here would be refused.
    frappe.db.commit()
    for last in (False, True):
        try:
            return _event(s, claim, known, kind, at, reason, now)
        except frappe.QueryDeadlockError:      # the database undid all of it: once more, then the thin client sends it again later
            frappe.db.rollback()
            if last:
                raise


def _event(s, claim, known, kind, at, reason, now):
    try:
        row = _locked(claim['s'])
        if row is None:          # the row was lost (or deleted by the retention job): written again from the ticket
            site = (s['devices'].get(known) or {}).get('site', '')
            row = _create(claim['s'], claim['u'], claim['p'], claim['d'], site, rules.clamp_at(at, None, now),
                          bool(claim.get('h')))
        elif row['user'] != claim['u']:
            return _refuse('tc_bad_ticket', 'not a ticket for this session', 403)
        if kind == 'beat' and rules.silent(row) and rules.heard_now(at, row, now):
            row = _open_again(row, claim)
        new = rules.apply_event(row, kind, at, reason, now)
    except rules.Refused as exc:
        return _refuse(exc.code, exc.message, 400)
    if claim['p'] != 'personal':
        if new != row:
            _save(new)
        return {'ok': True, 'policy': {}}
    moment = _now_in(claim.get('z'))
    if new.get('status') == 'open':
        planned = rules.planned_end(s, known, moment, new)
        if planned:
            new = dict(new, planned_end=planned)
    if new != row:
        _save(new)
    # A short session's end counts from the ticket's signed time, this server's clock: the row's start may be the PC's.
    return {'ok': True, 'policy': rules.policy(s, known, claim['u'], frappe.get_roles(claim['u']), moment,
                                                dict(new, started=claim['t']))}


# ---------- the admin page's reads ----------

def may_read(user=None):
    user = user or frappe.session.user
    return bool(user) and user != 'Guest' and rules.may_read(frappe.get_roles(user), settings())


def _reader():
    if not may_read():
        raise frappe.PermissionError('tc_not_allowed: only System Manager and the roles named in Thin Client '
                                     'Profile Settings may read the session log.')


def _out(row):
    return {'session_id': row['session_id'], 'user': row['user'], 'full_name': row['full_name'],
            'profile': row['profile'], 'device': row['device'], 'site': row['site'], 'started': row['started'],
            'last_seen': row['last_seen'], 'ended': row['ended'], 'duration': row['duration'] or 0,
            'reason': row['reason'], 'reason_name': rules.END_REASON_NAMES.get(row['reason'], row['reason']),
            'short': bool(row.get('short')), 'status': row['status']}


@frappe.whitelist(methods=['GET'])
def live():
    """Who is on Personal now: open Personal sessions heard from in the last 15 minutes."""
    _reader()
    docs = frappe.get_all(SESSION, filters={'status': 'open', 'profile': 'Personal'}, fields=FIELDS)
    return {'now': int(clock()), 'sessions': [_out(r) for r in rules.live([_row(d) for d in docs], int(clock()))]}


@frappe.whitelist(methods=['GET'])
def totals(period='day'):
    """Time per person today or this week (Monday first, the site's time zone), Work and Personal, in seconds."""
    _reader()
    now = int(clock())
    try:
        start, end = rules.period_bounds(period, datetime.datetime.fromtimestamp(now, _system_zone()))
    except rules.Refused as exc:
        frappe.throw(f'{exc.code}: {exc.message}')
    docs = frappe.get_all(SESSION, filters={'started_at': ['<', _dt(end)]}, fields=FIELDS)
    rows = [r for r in (_row(d) for d in docs) if r['status'] == 'open' or (r['ended'] or 0) > start]
    return {'period': period, 'start': start, 'end': end, 'people': rules.totals(rows, start, end, now)}


@frappe.whitelist(methods=['GET'])
def sessions(limit=200, offset=0, user=None):
    """The latest sessions, newest first (at most 500 a page)."""
    _reader()
    try:
        limit, offset = max(1, min(500, int(limit))), max(0, int(offset))
    except (TypeError, ValueError):
        frappe.throw('tc_bad_request: limit and offset are whole numbers')
    filters = {'user': user} if isinstance(user, str) and user else {}
    docs = frappe.get_all(SESSION, filters=filters, fields=FIELDS, order_by='started_at desc', limit_start=offset,
                          limit_page_length=limit)
    return {'sessions': [_out(_row(d)) for d in docs]}


# ---------- the jobs ----------

def _replaced():
    """The open sessions on a thin client where a newer one was opened since, by the server's own time of writing the rows."""
    rows = frappe.db.get_values(SESSION, {'status': 'open'}, ['name', 'device', 'creation'], as_dict=True, order_by=None)
    return [r['name'] for r in rows if r['creation'] and frappe.db.get_values(
        SESSION, {'device': r['device'], 'creation': ['>', r['creation']]}, 'name', order_by=None, limit=1)]


def close_stale():
    """Hourly: open sessions not heard from for 30 minutes are closed as "unknown" at their last word (a power cut,
    a lost network). The thin client's own end, when it comes later, replaces it; its next beat opens it again
    (`_open_again`). An open one that was replaced on its thin client and could not be closed then is closed too, although it
    is still heard from; no beat opens that one again. One that cannot be closed now waits for the next hour and stops no other."""
    cutoff = _dt(int(clock()) - rules.STALE_MINUTES * 60 + 1)   # ("<" one second later: not heard from for 30 minutes or more)
    silent = [d['name'] for d in frappe.get_all(SESSION, filters={'status': 'open', 'last_seen': ['<', cutoff]}, fields=['name'])]
    todo, closed = [(name, rules.STALE_MINUTES) for name in silent] + [(name, 0) for name in _replaced()], 0
    frappe.db.commit()
    for name, minutes in todo:
        try:
            closed += _close([name], minutes)
        except Exception:  # noqa: BLE001
            frappe.db.rollback()
            frappe.log_error(title='P198: a thin client session could not be closed')
    return closed


def purge():
    """Daily: sessions that started before the retention (90 days by default, 30 to 365) are deleted."""
    before = rules.purge_before(int(clock()), settings()['retention_days'])
    names = [d['name'] for d in frappe.get_all(SESSION, filters={'started_at': ['<', _dt(before)]}, fields=['name'])]
    for name in names:
        frappe.delete_doc(SESSION, name, ignore_permissions=True, force=True)
    return len(names)
