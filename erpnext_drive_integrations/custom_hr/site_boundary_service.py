"""Recording a site's boundary on site, by the admin or by someone the admin delegates (P177).

Calls (all POST except `boundary`), for the phone app's admin screen; see API.md "Site boundary":
- `issue_token(site, user)` / `cancel_token(token)`: the admin lets one named person record one site's boundary
  once. The token's value is answered once and only its hash is kept.
- `start(site, token=None, zone=None)` → a recording session; `add_points(session, points, seq=None)`; `close(session)`
  validates and saves the boundary; `cancel(session)`. With `zone` (a new zone's name, P215) the walk becomes a zone
  of the site (site_zones), approved by the site's zone approver, and the site's boundary is left as it is.
- Safe to repeat (NP-1, NP-2 on #225, 10 December 2026): `add_points` with `seq` (the walking-order number of the
  batch's first point) keeps each point once, so a batch sent again after a lost answer adds nothing twice; `start`
  refused `session_open` names the person's own open session (`session`, `started_at`, `count`), so a walk whose
  app was stopped resumes there instead of being stuck. Nothing stays stuck: an open recording with no new point
  for `idle_hours` ends by itself (looked at by `start`), the admin and the HR Head may cancel anyone's, and an
  invitation is used up only when its recording is accepted, so the invited person may walk again after a refusal.
- `boundary(site)` (GET): the current boundary and its history, for the map review.

Who may record: the admin (System Manager), or the holder of a valid token for that site. A boundary set less than
`lock_hours` ago may be changed only by the admin. Every recording, change and token event is kept (the sessions and
tokens are the history) and the site's project managers are told when a boundary changes.
"""
import hashlib
import json
import secrets

import frappe
from frappe.utils import add_to_date, get_datetime, now_datetime

from erpnext_drive_integrations.custom_hr import request_log, site_boundary
from erpnext_drive_integrations.custom_hr.domain import RuleError

BOUNDARY = 'Field Site Boundary'
SESSION = 'Field Site Boundary Session'
TOKEN = 'Field Site Boundary Token'
ADMIN_ROLE = 'System Manager'


def values():
    return site_boundary.settings(frappe.conf.get('custom_hr_boundary') or {})


def corner_settings():
    """P302: (the admin's switch `boundary_corner_points` is yes, the longest typed distance to a corner in metres, the
    longest with a direction picked by hand), from the phone app's settings (app_settings), so the phone and the server
    read the same values."""
    from erpnext_drive_integrations.custom_hr import app_settings
    return (app_settings.value('boundary_corner_points') == 'yes', float(app_settings.value('boundary_corner_offset_max_m')),
            float(app_settings.value('boundary_corner_offset_manual_max_m')))


WAYS = {'walk': 'Walk', 'corners': 'Corners'}


def min_stood():
    """P302 (#430): the fewest corners stood on (not typed) in a corner walk, from the phone app's settings."""
    from erpnext_drive_integrations.custom_hr import app_settings
    return int(app_settings.value('boundary_corner_min_stood'))


def refuse(error, **more):
    frappe.local.response['http_status_code'] = 409
    return {'ok': False, 'code': getattr(error, 'code', 'refused'), 'message': str(error), **more}


def busy():
    """Another call holds a row this one needs (a lock wait ran out, or the database broke a lock cycle:
    request_log._busy). Nothing of this call is kept; 409 `busy`, and the phone sends it again by itself."""
    frappe.db.rollback()
    return refuse(RuleError('The server is busy with this recording. It is sent again by itself.', 'busy'))


def _point_count(session):
    return frappe.db.count('Field Site Boundary Point', {'parent': session, 'parenttype': SESSION})


def _session_open(row, yours):
    """The refusal `session_open` with what the app needs to go on (NP-2): for the person's own open session its
    `session`, `started_at` and the points kept (`count`), to add the rest and close it, or cancel it; for another
    person's only that one is open (`yours: false`, `started_at`, `count`), never its ID."""
    if yours:
        error = RuleError('Your recording for this site is still open. Go on with it, or cancel it.', 'session_open')
    else:
        error = RuleError('A recording for this site is already open. Finish or cancel it first.', 'session_open')
    more = {'yours': yours, 'started_at': str(row.started_at) if row.started_at else None,
            'count': _point_count(row.name)}
    if yours:  # P302: the way it was started (`walk`, `corners`), so the phone goes on in that way
        more['way'] = str(row.get('way') or 'Walk').lower()
    if yours or may_cancel_any():
        more['session'] = row.name  # the admin and the HR Head get it to cancel it (`cancel`)
        more['may_cancel'] = True
    return refuse(error, **more)


def is_admin(user=None):
    return ADMIN_ROLE in frappe.get_roles(user or frappe.session.user)


def may_cancel_any(user=None):
    """The admin and the HR Head (HR Manager) may cancel anyone's open recording (NP-2), from the phone too."""
    roles = frappe.get_roles(user or frappe.session.user)
    return ADMIN_ROLE in roles or 'HR Manager' in roles


def _end_idle(site):
    """Open recordings of this site with no new point for `idle_hours` end by themselves as cancelled (refusal
    `idle`), so a walk abandoned on a lost phone never blocks the site. Every saved batch moves `modified`."""
    since = add_to_date(now_datetime(), hours=-values()['idle_hours'])
    # frappe.get_all has no for_update in v16 (it would raise TypeError); db.get_values locks (S5 review).
    for row in frappe.db.get_values(SESSION, {'site': site, 'status': 'Open'}, ['name', 'started_at', 'modified'],
                                    as_dict=True, for_update=True):
        if get_datetime(row.modified or row.started_at) > since:
            continue
        # Read again under the row lock: a walk whose batch was just saved is never cancelled (review).
        now = frappe.db.get_value(SESSION, row.name, ['status', 'started_at', 'modified'], as_dict=True,
                                  for_update=True)
        if now and now.status == 'Open' and get_datetime(now.modified or now.started_at) <= since:
            frappe.db.set_value(SESSION, row.name, {'status': 'Cancelled', 'closed_at': now_datetime(),
                                                    'refusal_code': 'idle'})


def require_signed_in():
    if frappe.session.user == 'Guest':
        frappe.throw('Sign in first.', frappe.PermissionError)


def _hash(raw):
    return hashlib.sha256(str(raw).encode()).hexdigest()


def _saved(doc):
    doc.flags.field_service = True
    return doc


def phone_key_spki(user):
    """The person's enrolled phone key (SPKI DER, standard base64) from P173's sign-in service. Until P173 is on
    the same branch the import fails and a recording cannot be closed (`signature_unavailable`): fail closed."""
    try:
        from erpnext_drive_integrations.custom_hr.signin_service import phone_public_key
    except ImportError:
        raise RuleError('Recordings cannot be signed yet on this server.', 'signature_unavailable')
    try:
        return phone_public_key(user)['spki']
    except Exception:  # noqa: BLE001  signin_service.Unavailable and lookups
        raise RuleError('No phone key is enrolled for you; sign in on your key phone first.', 'signature_unavailable')


def points_for(site):
    """The site's boundary as [(lat, lon), ...], or None when it has none (the point and radius rule applies)."""
    name = frappe.db.get_value(BOUNDARY, {'site': site}, 'name')
    if not name:
        return None
    rows = frappe.get_all('Field Site Boundary Point', filters={'parent': name, 'parenttype': BOUNDARY},
                          fields=['latitude', 'longitude'], order_by='idx asc')
    return [(r.latitude, r.longitude) for r in rows] or None


def fence_args(site):
    """The keyword arguments domain.validate_location / own_location take for this site's fence: its approved zones,
    the walked boundary among them (P215, site_zones.zones_for), and the margin."""
    from erpnext_drive_integrations.custom_hr import site_zones
    return {'zones': site_zones.zones_for(site) or None, 'margin_m': values()['margin_m']}


def _valid_token(raw, site, user):
    if not raw:
        return None
    name = frappe.db.get_value(TOKEN, {'token_hash': _hash(raw)}, 'name')
    if not name:
        raise RuleError('This invitation is not valid.', 'token_invalid')
    token = frappe.get_doc(TOKEN, name)
    if token.site != site or token.issued_to != user:
        raise RuleError('This invitation is for another site or person.', 'token_not_yours')
    if token.status == 'Used':
        raise RuleError('This invitation has been used.', 'token_used')
    if token.status == 'Cancelled':
        raise RuleError('This invitation was cancelled.', 'token_cancelled')
    if token.status != 'Issued' or get_datetime(token.expires_at) <= now_datetime():
        if token.status == 'Issued':
            token.status = 'Expired'
            _saved(token).save(ignore_permissions=True)
        raise RuleError('This invitation has expired.', 'token_expired')
    return token


def _own_invitation(site, user):
    """The person's own open invitation for this site: the app shows the boundary walk while one is open
    (`bootstrap`, `granted`) and starts it without a token to type (owner, 5 December 2026). An invitation is for
    one named person, so their own sign-in on their key phone is what proves it is theirs."""
    names = frappe.get_all(TOKEN, filters={'site': site, 'issued_to': user, 'status': 'Issued'}, pluck='name')
    for name in sorted(names, reverse=True):
        token = frappe.get_doc(TOKEN, name)
        if get_datetime(token.expires_at) > now_datetime():
            return token
    return None


def _tell(token, open_):
    """The invited person's Inbox: work waits while the invitation is open, and is closed with it. Never fails
    the invitation."""
    try:
        if (frappe.conf.get('cloud_features') or {}).get('notifications', True) is False:
            return
        from erpnext_drive_integrations.notifications import rules as notice_rules
        from erpnext_drive_integrations.notifications import service as notices
        if open_:
            notices.notify([token.issued_to], notice_rules.WORK, TOKEN, token.name, reason='given', state='Issued',
                           site=token.site)
        else:
            notices.resolve(TOKEN, token.name, None)
    except Exception:  # noqa: BLE001
        frappe.log_error(title='Site boundary: the invited person was not told')


@frappe.whitelist(methods=['POST'])
def issue_token(site, user):
    """The admin invites one person to record this site's boundary once. Answers the token value once. P215: while
    that person has an open invitation for the site, a second one is refused `token_already_open` with the open
    one's `name` and `expires_at` (never its token), so a lost answer and a resend make no second invitation."""
    require_signed_in()
    if not is_admin():
        frappe.throw('Only the admin may invite someone to record a site boundary.', frappe.PermissionError)
    if not frappe.db.exists('Field Site', site):
        frappe.throw('Unknown site.')
    if not frappe.db.get_value('User', user, 'enabled'):
        frappe.throw('Choose an enabled user.')
    frappe.db.get_value('Field Site', site, 'name', for_update=True)  # one invitation at a time per site
    # A locking read after the lock: it sees an invitation another request committed meanwhile (a plain read keeps
    # the snapshot taken before the lock).
    open_ = frappe.db.get_value(TOKEN, {'site': site, 'issued_to': user, 'status': 'Issued',
                                        'expires_at': ['>', now_datetime()]}, ['name', 'expires_at'], as_dict=True,
                                for_update=True)
    if open_:
        answer = refuse(RuleError('This person has an open invitation for this site.', 'token_already_open'))
        answer.update(name=open_.name, expires_at=str(open_.expires_at))
        return answer
    raw = secrets.token_urlsafe(32)
    hours = values()['token_hours']
    token = _saved(frappe.get_doc(dict(doctype=TOKEN, site=site, issued_to=user, issued_by=frappe.session.user,
                                       expires_at=add_to_date(now_datetime(), hours=hours), status='Issued',
                                       token_hash=_hash(raw)))).insert(ignore_permissions=True)
    _tell(token, True)
    return {'ok': True, 'token': raw, 'name': token.name, 'expires_at': str(token.expires_at)}


@frappe.whitelist(methods=['POST'])
def cancel_token(token):
    require_signed_in()
    if not is_admin():
        frappe.throw('Only the admin may cancel an invitation.', frappe.PermissionError)
    doc = frappe.get_doc(TOKEN, token)
    if doc.status != 'Issued':
        return refuse(RuleError('This invitation can no longer be cancelled.', 'token_not_open'))
    doc.status, doc.cancelled_by = 'Cancelled', frappe.session.user
    _saved(doc).save(ignore_permissions=True)
    _tell(doc, False)
    return {'ok': True}


@frappe.whitelist(methods=['POST'])
def start(site, token=None, zone=None, way=None, confirm=None):
    """Open a recording session for the site. The admin, or the holder of a valid invitation for it. With `zone`, the
    walk is a new zone of the site (P215): its name is checked now, and the boundary's lock does not apply. `way`
    (P302): `walk` (the default) or `corners`, a point only where the person taps "This is a corner", and a typed
    distance and direction for a corner nobody can reach; refused `corner_points_off` while the admin's switch is no. With
    `confirm` (P298), the name of a zone drawn on the map and not yet confirmed on site: the walk confirms it and its
    walked corners replace the drawn ones."""
    require_signed_in()
    user = frappe.session.user
    try:
        way = WAYS.get(str(way or 'walk').strip().lower())
        if not way:
            raise RuleError('This walk could not be read. Start it again.', 'way_invalid')
        # The site's row is locked first: two starts for one site (or one invitation) never both open a recording.
        if not frappe.db.get_value('Field Site', site, 'name', for_update=True):
            raise RuleError('Unknown site.', 'site_unknown')
        _end_idle(site)
        # NP-2: the person's own open recording first: its invitation is used up by now, and the walk goes on there.
        # Locking reads after the site's lock (REPEATABLE READ): a second start always sees the first one's session.
        own = frappe.db.get_value(SESSION, {'site': site, 'status': 'Open', 'recorded_by': user},
                                  ['name', 'started_at', 'way'], as_dict=True, for_update=True)
        if own:
            return _session_open(own, True)
        admin = is_admin(user)
        if may_cancel_any(user):  # the admin and the HR Head learn an open recording's ID to cancel it (NP-2)
            other = frappe.db.get_value(SESSION, {'site': site, 'status': 'Open'}, ['name', 'started_at'],
                                        as_dict=True, for_update=True)
            if other:
                return _session_open(other, False)
        # P302: only a new corner recording is refused while the switch is off; one already open (above) goes on to its
        # close or cancel (Opus review).
        if way == 'Corners' and not corner_settings()[0]:
            raise RuleError('The admin has switched off recording a site edge by its corners. Walk the edge instead.',
                            'corner_points_off')
        invitation = _valid_token(token, site, user) if token else (None if admin else _own_invitation(site, user))
        tries = values()['tries_per_invitation']
        if invitation and len(frappe.db.get_values(SESSION, {'token': invitation.name}, 'name', pluck=True,
                                                   for_update=True)) >= tries:
            raise RuleError(f'This invitation has started {tries} recordings. Ask the admin for a new one.',
                            'too_many_tries')
        if not admin and not invitation:
            raise RuleError('Only the admin, or someone the admin invited, may record this site boundary.',
                            'not_allowed')
        if zone not in (None, '') and confirm not in (None, ''):
            raise RuleError('A walk either records a new zone or confirms a drawn one.', 'zone_invalid')
        if confirm not in (None, ''):
            from erpnext_drive_integrations.custom_hr import site_zones
            confirm = site_zones.confirmable(site, confirm)
        if zone not in (None, ''):
            from erpnext_drive_integrations.custom_hr import site_zones
            zone = site_zones.check_new_label(site, zone)
        current = frappe.db.get_value(BOUNDARY, {'site': site}, ['name', 'set_on'], as_dict=True)
        lock = values()['lock_hours']
        if current and not zone and not confirm and not admin and lock and get_datetime(current.set_on) > add_to_date(now_datetime(), hours=-lock):
            raise RuleError(f'This boundary was set less than {lock} hours ago; only the admin may change it now.',
                            'boundary_locked')
        other = frappe.db.get_value(SESSION, {'site': site, 'status': 'Open'}, ['name', 'started_at'], as_dict=True,
                                    for_update=True)
        if other:
            return _session_open(other, False)
    except RuleError as error:
        return refuse(error)
    except request_log._busy():
        return busy()
    session = _saved(frappe.get_doc(dict(doctype=SESSION, site=site, recorded_by=user, status='Open',
                                         started_at=now_datetime(), token=invitation.name if invitation else None,
                                         zone_label=zone or None, way=way,
                                         confirms_zone=confirm or None)))
    session.insert(ignore_permissions=True)
    # The invitation stays open until its recording is accepted (`close`; NP-2): after a refusal, a cancel or an
    # idle end the invited person walks again with it, until it expires.
    return {'ok': True, 'session': session.name, 'way': way.lower(), 'settings': {k: values()[k] for k in
            ('point_accuracy_m', 'max_points', 'min_area_m2', 'max_area_m2')}}


def _own_open(session):
    # Locked (NP-1): a batch sent again while the first is still being saved waits here and then sees its points.
    doc = frappe.get_doc(SESSION, session, for_update=True)
    if doc.recorded_by != frappe.session.user:
        frappe.throw('This recording is not yours.', frappe.PermissionError)
    if doc.status != 'Open':
        raise RuleError('This recording is closed.', 'session_closed')
    return doc


def _captured(raw):
    captured = raw.get('device_captured_at') or raw.get('recorded_at')
    return str(captured)[:40] if captured else None


TYPED = ('offset_m', 'offset_bearing', 'offset_by')


def _typed(row):
    """P302: a kept point's (offset_m, offset_bearing, offset_by), or None for a point stood on."""
    return (float(row.offset_m), float(row.offset_bearing), row.offset_by) if row.get('offset_m') else None


def _same_point(stored, raw, checked):
    lat, lon, acc, typed = checked
    return ((round(float(stored.latitude), 7), round(float(stored.longitude), 7), round(float(stored.accuracy_m), 2),
             stored.device_captured_at or None, _typed(stored)) ==
            (round(lat, 7), round(lon, 7), round(acc, 2), _captured(raw), typed))


def _first_new(doc, seq, batch, checked):
    """How many of the batch's first points are kept already (NP-1). `seq` is the walking-order number (1..n, as in
    the signed list) of the batch's first point: a batch sent again after a lost answer, or partly kept, adds only
    what is not kept yet. A batch that would leave a hole is refused (`seq_gap`), and one whose kept points differ
    from what is sent again (`seq_mismatch`), each with the points kept (`count`) so the app sends from there."""
    if seq in (None, ''):
        return 0  # an app that sends no `seq` adds the batch as before
    try:
        seq = int(seq)
    except (TypeError, ValueError):
        raise RuleError('`seq` is the walking-order number of the first point sent, from 1.', 'seq_invalid')
    if seq < 1:
        raise RuleError('`seq` is the walking-order number of the first point sent, from 1.', 'seq_invalid')
    kept = len(doc.points)
    if seq > kept + 1:
        raise RuleError(f'Points are missing before this batch: {kept} are kept; send from point {kept + 1}.',
                        'seq_gap')
    already = min(kept - seq + 1, len(batch))
    if not all(_same_point(doc.points[seq - 1 + i], batch[i], checked[i]) for i in range(already)):
        raise RuleError(f'These points differ from the ones kept as points {seq} on; {kept} are kept.',
                        'seq_mismatch')
    return already


def _parsed(raw):
    """P302: a point's typed corner as `site_boundary.offset` reads it, or `INVALID` when it cannot be read (so a point
    kept with a distance never matches it again, and `_typed_corners` names it)."""
    try:
        return site_boundary.offset(raw)
    except RuleError:
        return INVALID


INVALID = 'invalid'


def _typed_corners(doc, checked, already, first):
    """P302: the new points' typed corners, only in a corner recording and within the admin's limits. Those that fail
    refuse the batch with their walking-order numbers (`bad`), so the app asks only for them again: first the ones that
    cannot be read (`offset_invalid`), then the ones too long (`offset_too_far`)."""
    unread, far, sentence = [], [], None
    settings = None
    for i, (_lat, _lon, _acc, typed) in enumerate(checked):
        if i < already or typed is None:
            continue
        if doc.get('way') != 'Corners':
            # Opus review: a typed corner in a walk is the phone's way gone wrong, not a corner to record again.
            raise RuleError('This recording was started as a walk along the edge; a typed corner is taken only when '
                            'the corners are tapped.', 'way_mismatch')
        if typed == INVALID:
            unread.append(first + i)
            continue
        settings = settings or corner_settings()
        why = site_boundary.too_far(typed, settings[1], settings[2])
        if why:
            far.append(first + i)
            sentence = sentence or why
    if unread:
        error = RuleError('These corners\' distance or direction cannot be read here: record them again.',
                          'offset_invalid')
        error.bad = unread
        raise error
    if far:
        error = RuleError(f'{sentence} Record these corners again.', 'offset_too_far')
        error.bad = far
        raise error


@frappe.whitelist(methods=['POST'])
def add_points(session, points, seq=None):
    """Add walked points in order: [{latitude, longitude, accuracy_m, device_captured_at}]. A point that is not
    accurate enough refuses the whole batch, so nothing half-recorded is kept; the app records it again. The points
    are signed once, at close (N16); a per-point `signature` is ignored. With `seq` it is safe to repeat (NP-1,
    `_first_new`): a batch already kept answers `repeated: true` and adds nothing."""
    require_signed_in()
    doc = None
    try:
        doc = _own_open(session)
        batch = json.loads(points) if isinstance(points, str) else points
        if not isinstance(batch, list) or not batch:
            raise RuleError('Send at least one point.', 'points_invalid')
        limit = values()
        checked = [site_boundary.point(p, limit['point_accuracy_m']) + (_parsed(p),) for p in batch]
        already = _first_new(doc, seq, batch, checked)
        _typed_corners(doc, checked, already, int(seq) if seq not in (None, '') else len(doc.points) + 1)
        if len(doc.points) + len(checked) - already > limit['max_points']:
            raise RuleError(f'A site boundary may have at most {limit["max_points"]} points.', 'too_many_points')
    except RuleError as error:
        more = {'bad': error.bad} if getattr(error, 'bad', None) else {}
        return refuse(error, count=len(doc.points), **more) if doc is not None else refuse(error)
    except request_log._busy():
        return busy()
    if already == len(batch):
        return {'ok': True, 'count': len(doc.points), 'repeated': True}
    for raw, (lat, lon, acc, typed) in list(zip(batch, checked))[already:]:
        doc.append('points', dict(latitude=lat, longitude=lon, accuracy_m=acc, device_captured_at=_captured(raw),
                                  **dict(zip(TYPED, typed or ()))))
    _saved(doc).save(ignore_permissions=True)
    return {'ok': True, 'count': len(doc.points)}


@frappe.whitelist(methods=['POST'])
def close(session, signed=None, signature=None, zone=None, reason=None):
    """Verify the recording's one signature by the person's phone key (N16), validate the walked points and save
    them as the site's boundary, keeping the previous one in the session. A zone walk (P215) whose name was taken
    meanwhile stays open: close again with a new `zone` name. `reason`: a zone walk's approval at once needs it (the
    key-phone rule, site_zones.add_zone). Signed as an approval too (site_boundary.WALK_APPROVE_CONTEXT, also over the
    zone's `label`, `reason`, `signed_at` and `clock_offset_s`; site_zones.statement), one fingerprint approves a new
    zone; for the site's edge or a confirming walk such a signature is refused."""
    require_signed_in()
    try:
        doc = _own_open(session)
        # Locked, and still open: one invitation never gives two accepted boundaries. One that expired while its walk
        # went on still closes (offline first: the walker may have been in a tunnel).
        invitation = frappe.get_doc(TOKEN, doc.token, for_update=True) if doc.token else None
        if invitation and invitation.status == 'Cancelled':
            raise RuleError('This invitation was cancelled.', 'token_cancelled')
        if invitation and invitation.status not in ('Issued', 'Expired'):
            raise RuleError('This invitation has already given an accepted boundary.', 'token_used')
        if zone not in (None, '') and doc.get('zone_label'):
            doc.zone_label = zone
        # P302 (#430): a corner walk needs `boundary_corner_min_stood` corners stood on; refused before anything is
        # verified, and the walk stays open to tap more corners.
        if doc.get('way') == 'Corners':
            least = min_stood()
            why = site_boundary.too_few_stood([(p.latitude, p.longitude, _typed(p)) for p in doc.points], least)
            if why:
                return refuse(RuleError(why, 'too_few_stood'), least=least)
        if not signed or not signature:
            raise RuleError('Sign the recording with your phone key to close it.', 'signature_needed')
        payload, approves = site_boundary.verify_recording_or_approval(
            phone_key_spki(frappe.session.user), signed, signature, site_boundary.SIGNATURE_CONTEXT,
            site_boundary.WALK_APPROVE_CONTEXT)  # a walk's, never a drawing's
        site_boundary.matches_signed(payload, frappe.session.user, doc.site, doc.name,
                                     [(p.latitude, p.longitude, p.accuracy_m, p.device_captured_at or '') +
                                      (_typed(p) or ()) for p in doc.points])
        by_statement = False
        if approves:
            from erpnext_drive_integrations.custom_hr import site_zones
            if doc.get('confirms_zone') or not doc.get('zone_label'):
                raise RuleError('Only a walk for a new zone is approved with its signature.', 'signature_mismatch')
            reason, by_statement = site_zones.statement(payload, doc.zone_label, reason)
    except RuleError as error:
        return refuse(error)
    except request_log._busy():
        return busy()
    doc.signature_verified = 1
    # P302: a typed corner is computed here from where the person stood (kept as sent in the session's points).
    raw, typed = [], {}
    for p in doc.points:
        lat, lon = (p.latitude, p.longitude) if not _typed(p) else site_boundary.corner(p.latitude, p.longitude,
                                                                                        *_typed(p)[:2])
        raw.append(dict(latitude=lat, longitude=lon, accuracy_m=p.accuracy_m))
        if _typed(p):
            typed[(round(lat, 7), round(lon, 7))] = _typed(p)
    try:
        kept, area = site_boundary.validate(raw, values(), corners=doc.get('way') == 'Corners')
        # The boundary's and the zone's points say which corners were computed from a typed distance.
        kept = [k + (typed.get((round(k[0], 7), round(k[1], 7))) or ()) for k in kept]
    except RuleError as error:
        doc.status, doc.refusal_code, doc.closed_at = 'Refused', error.code, now_datetime()
        _saved(doc).save(ignore_permissions=True)
        return refuse(error)
    if doc.get('confirms_zone'):
        return _close_confirm(doc, kept, area, reason, invitation)
    if doc.get('zone_label'):
        return _close_zone(doc, kept, area, reason, invitation, by_statement=by_statement)
    previous = points_for(doc.site)
    name = frappe.db.get_value(BOUNDARY, {'site': doc.site}, 'name')
    boundary = frappe.get_doc(BOUNDARY, name) if name else frappe.get_doc(dict(doctype=BOUNDARY, site=doc.site))
    boundary.set('points', [])
    for lat, lon, acc, *offset in kept:
        boundary.append('points', dict(latitude=lat, longitude=lon, accuracy_m=acc, **dict(zip(TYPED, offset))))
    boundary.area_m2, boundary.point_count = round(area, 1), len(kept)
    boundary.set_by, boundary.set_on, boundary.session = frappe.session.user, now_datetime(), doc.name
    _saved(boundary).save(ignore_permissions=True) if name else _saved(boundary).insert(ignore_permissions=True)
    doc.status, doc.closed_at, doc.area_m2 = 'Accepted', now_datetime(), round(area, 1)
    doc.previous_boundary = json.dumps(previous) if previous else None
    _saved(doc).save(ignore_permissions=True)
    if invitation:  # single use: the invitation is used up by the accepted recording
        invitation.status, invitation.used_session = 'Used', doc.name
        _saved(invitation).save(ignore_permissions=True)
        _tell(invitation, False)
    _tell_project_managers(doc.site, doc)
    return {'ok': True, 'site': doc.site, 'points': len(kept), 'area_m2': round(area, 1)}


def _close_zone(doc, kept, area, reason=None, invitation=None, *, by_statement=False):
    """P215: a walk for a new zone becomes a zone of the site (proposed, or approved at once for a proposer who may
    decide it); the site's boundary is not touched. Its name is checked again under the site's lock: a name taken or
    a site full meanwhile keeps the walk open (`zone_label_taken`, `zone_limit_reached`, `zone_label_invalid`), so the
    walker closes again with a new name; a zone too far from the site (`zone_too_far`) refuses the walk.
    `may_decide` in the answer: the person may approve this zone."""
    from erpnext_drive_integrations.custom_hr import site_zones
    frappe.db.get_value('Field Site', doc.site, 'name', for_update=True)
    try:
        label = site_zones.check_new_label(doc.site, doc.zone_label)
    except RuleError as error:
        _saved(doc).save(ignore_permissions=True)  # still Open, its points and signature check kept
        answer = refuse(error)
        answer['walk_open'] = True  # the app asks for a new name and closes again
        return answer
    try:
        site_zones.check_distance(doc.site, *site_zones.centroid(kept))
    except RuleError as error:
        doc.status, doc.refusal_code, doc.closed_at = 'Refused', error.code, now_datetime()
        _saved(doc).save(ignore_permissions=True)
        return refuse(error)
    zone = site_zones.add_zone(doc.site, label, frappe.session.user, 'Polygon', points=kept, area=area,
                               session=doc.name, reason=reason, by_statement=by_statement)
    doc.status, doc.closed_at, doc.area_m2 = 'Accepted', now_datetime(), round(area, 1)
    _saved(doc).save(ignore_permissions=True)
    if invitation:  # S5 with S8 (test join, 11 December 2026): an accepted zone walk uses its invitation up too
        invitation.status, invitation.used_session = 'Used', doc.name
        _saved(invitation).save(ignore_permissions=True)
        _tell(invitation, False)
    return {'ok': True, 'site': doc.site, 'points': len(kept), 'area_m2': round(area, 1), 'zone': zone.name,
            'zone_status': zone.status, 'may_decide': site_zones.may_decide(doc.site, frappe.session.user)}


def _close_confirm(doc, kept, area, reason=None, invitation=None):
    """P298: a corner walk confirms the drawn zone it names (site_zones.confirm_by_walk). The zone decided, retired or
    confirmed meanwhile, or the walk too far from the site, refuses the walk (closed as refused; the invitation stays
    open)."""
    from erpnext_drive_integrations.custom_hr import site_zones
    frappe.db.get_value('Field Site', doc.site, 'name', for_update=True)
    try:
        site_zones.check_distance(doc.site, *site_zones.centroid(kept))
        zone = site_zones.confirm_by_walk(doc.site, doc.confirms_zone, frappe.session.user, kept, area, doc.name,
                                          reason)
    except RuleError as error:
        doc.status, doc.refusal_code, doc.closed_at = 'Refused', error.code, now_datetime()
        _saved(doc).save(ignore_permissions=True)
        return refuse(error)
    doc.status, doc.closed_at, doc.area_m2 = 'Accepted', now_datetime(), round(area, 1)
    _saved(doc).save(ignore_permissions=True)
    if invitation:
        invitation.status, invitation.used_session = 'Used', doc.name
        _saved(invitation).save(ignore_permissions=True)
        _tell(invitation, False)
    return {'ok': True, 'site': doc.site, 'points': len(kept), 'area_m2': round(area, 1), 'zone': zone.name,
            'zone_status': zone.status, 'site_confirmed': True}


@frappe.whitelist(methods=['POST'])
def cancel(session):
    """Cancel an open recording: one's own, or anyone's for the admin and the HR Head (NP-2), who learn its `session`
    from `start`'s `session_open`."""
    require_signed_in()
    user = frappe.session.user
    try:
        doc = frappe.get_doc(SESSION, session, for_update=True)
        if doc.recorded_by != user and not may_cancel_any(user):
            frappe.throw('This recording is not yours.', frappe.PermissionError)
        if doc.status != 'Open':
            raise RuleError('This recording is closed.', 'session_closed')
    except RuleError as error:
        return refuse(error)
    except request_log._busy():
        return busy()
    doc.status, doc.closed_at, doc.cancelled_by = 'Cancelled', now_datetime(), user
    _saved(doc).save(ignore_permissions=True)
    return {'ok': True}


@frappe.whitelist(methods=['GET'])
def boundary(site):
    """The site's current boundary and its accepted history, for the map review. Admins and the site's people."""
    require_signed_in()
    user = frappe.session.user
    if not is_admin(user) and not frappe.db.exists('Field Site Member', {'parent': site, 'user': user, 'enabled': 1}):
        frappe.throw('Not your site.', frappe.PermissionError)
    current = frappe.db.get_value(BOUNDARY, {'site': site}, ['area_m2', 'set_by', 'set_on'], as_dict=True)
    history = frappe.get_all(SESSION, filters={'site': site, 'status': 'Accepted'},
                             fields=['name', 'recorded_by', 'closed_at', 'area_m2'], order_by='closed_at desc',
                             limit_page_length=20)
    return {'ok': True, 'points': points_for(site) or [], 'current': current, 'history': history,
            'margin_m': values()['margin_m']}


def _tell_project_managers(site, session):
    approvers = frappe.get_all('Field Site Member', filters={'parent': site, 'team_role': 'Approver', 'enabled': 1},
                               pluck='user')
    for user in set(approvers):
        frappe.get_doc(dict(doctype='Notification Log', subject=f'The boundary of site {site} was set by '
                            f'{session.recorded_by}.', for_user=user, type='Alert', document_type=SESSION,
                            document_name=session.name)).insert(ignore_permissions=True)
