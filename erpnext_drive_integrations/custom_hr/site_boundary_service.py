"""Recording a site's boundary on site, by the admin or by someone the admin delegates (P177).

Calls (all POST except `boundary`), for the phone app's admin screen; see API.md "Site boundary":
- `issue_token(site, user)` / `cancel_token(token)`: the admin lets one named person record one site's boundary
  once. The token's value is answered once and only its hash is kept.
- `start(site, token=None)` → a recording session; `add_points(session, points)`; `close(session)` validates and
  saves the boundary; `cancel(session)`.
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

from erpnext_drive_integrations.custom_hr import site_boundary
from erpnext_drive_integrations.custom_hr.domain import RuleError

BOUNDARY = 'Field Site Boundary'
SESSION = 'Field Site Boundary Session'
TOKEN = 'Field Site Boundary Token'
ADMIN_ROLE = 'System Manager'


def values():
    return site_boundary.settings(frappe.conf.get('custom_hr_boundary') or {})


def refuse(error):
    frappe.local.response['http_status_code'] = 409
    return {'ok': False, 'code': getattr(error, 'code', 'refused'), 'message': str(error)}


def is_admin(user=None):
    return ADMIN_ROLE in frappe.get_roles(user or frappe.session.user)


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
    """The keyword arguments domain.validate_location / own_location take for this site's boundary."""
    return {'boundary': points_for(site), 'margin_m': values()['margin_m']}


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
    """The admin invites one person to record this site's boundary once. Answers the token value once."""
    require_signed_in()
    if not is_admin():
        frappe.throw('Only the admin may invite someone to record a site boundary.', frappe.PermissionError)
    if not frappe.db.exists('Field Site', site):
        frappe.throw('Unknown site.')
    if not frappe.db.get_value('User', user, 'enabled'):
        frappe.throw('Choose an enabled user.')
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
def start(site, token=None):
    """Open a recording session for the site. The admin, or the holder of a valid invitation for it."""
    require_signed_in()
    user = frappe.session.user
    try:
        if not frappe.db.exists('Field Site', site):
            raise RuleError('Unknown site.', 'site_unknown')
        admin = is_admin(user)
        invitation = _valid_token(token, site, user) if token else (None if admin else _own_invitation(site, user))
        if not admin and not invitation:
            raise RuleError('Only the admin, or someone the admin invited, may record this site boundary.',
                            'not_allowed')
        current = frappe.db.get_value(BOUNDARY, {'site': site}, ['name', 'set_on'], as_dict=True)
        lock = values()['lock_hours']
        if current and not admin and lock and get_datetime(current.set_on) > add_to_date(now_datetime(), hours=-lock):
            raise RuleError(f'This boundary was set less than {lock} hours ago; only the admin may change it now.',
                            'boundary_locked')
        if frappe.db.exists(SESSION, {'site': site, 'status': 'Open'}):
            raise RuleError('A recording for this site is already open. Finish or cancel it first.',
                            'session_open')
    except RuleError as error:
        return refuse(error)
    session = _saved(frappe.get_doc(dict(doctype=SESSION, site=site, recorded_by=user, status='Open',
                                         started_at=now_datetime(), token=invitation.name if invitation else None)))
    session.insert(ignore_permissions=True)
    if invitation:  # single use: the invitation covers this one session
        invitation.status, invitation.used_session = 'Used', session.name
        _saved(invitation).save(ignore_permissions=True)
        _tell(invitation, False)
    return {'ok': True, 'session': session.name, 'settings': {k: values()[k] for k in
            ('point_accuracy_m', 'max_points', 'min_area_m2', 'max_area_m2')}}


def _own_open(session):
    doc = frappe.get_doc(SESSION, session)
    if doc.recorded_by != frappe.session.user:
        frappe.throw('This recording is not yours.', frappe.PermissionError)
    if doc.status != 'Open':
        raise RuleError('This recording is closed.', 'session_closed')
    return doc


@frappe.whitelist(methods=['POST'])
def add_points(session, points):
    """Add walked points in order: [{latitude, longitude, accuracy_m, device_captured_at}]. A point that is not
    accurate enough refuses the whole batch, so nothing half-recorded is kept; the app records it again. The points
    are signed once, at close (N16); a per-point `signature` is ignored."""
    require_signed_in()
    try:
        doc = _own_open(session)
        batch = json.loads(points) if isinstance(points, str) else points
        if not isinstance(batch, list) or not batch:
            raise RuleError('Send at least one point.', 'points_invalid')
        limit = values()
        checked = [site_boundary.point(p, limit['point_accuracy_m']) for p in batch]
        if len(doc.points) + len(checked) > limit['max_points']:
            raise RuleError(f'A site boundary may have at most {limit["max_points"]} points.', 'too_many_points')
    except RuleError as error:
        return refuse(error)
    for raw, (lat, lon, acc) in zip(batch, checked):
        captured = raw.get('device_captured_at') or raw.get('recorded_at')
        doc.append('points', dict(latitude=lat, longitude=lon, accuracy_m=acc,
                                  device_captured_at=str(captured)[:40] if captured else None))
    _saved(doc).save(ignore_permissions=True)
    return {'ok': True, 'count': len(doc.points)}


@frappe.whitelist(methods=['POST'])
def close(session, signed=None, signature=None):
    """Verify the recording's one signature by the person's phone key (N16), validate the walked points and save
    them as the site's boundary, keeping the previous one in the session."""
    require_signed_in()
    try:
        doc = _own_open(session)
        if not signed or not signature:
            raise RuleError('Sign the recording with your phone key to close it.', 'signature_needed')
        payload = site_boundary.verify_recording(phone_key_spki(frappe.session.user), signed, signature)
        site_boundary.matches_signed(payload, frappe.session.user, doc.site, doc.name,
                                     [(p.latitude, p.longitude, p.accuracy_m, p.device_captured_at or '')
                                      for p in doc.points])
    except RuleError as error:
        return refuse(error)
    doc.signature_verified = 1
    raw = [dict(latitude=p.latitude, longitude=p.longitude, accuracy_m=p.accuracy_m) for p in doc.points]
    try:
        kept, area = site_boundary.validate(raw, values())
    except RuleError as error:
        doc.status, doc.refusal_code, doc.closed_at = 'Refused', error.code, now_datetime()
        _saved(doc).save(ignore_permissions=True)
        return refuse(error)
    previous = points_for(doc.site)
    name = frappe.db.get_value(BOUNDARY, {'site': doc.site}, 'name')
    boundary = frappe.get_doc(BOUNDARY, name) if name else frappe.get_doc(dict(doctype=BOUNDARY, site=doc.site))
    boundary.set('points', [])
    for lat, lon, acc in kept:
        boundary.append('points', dict(latitude=lat, longitude=lon, accuracy_m=acc))
    boundary.area_m2, boundary.point_count = round(area, 1), len(kept)
    boundary.set_by, boundary.set_on, boundary.session = frappe.session.user, now_datetime(), doc.name
    _saved(boundary).save(ignore_permissions=True) if name else _saved(boundary).insert(ignore_permissions=True)
    doc.status, doc.closed_at, doc.area_m2 = 'Accepted', now_datetime(), round(area, 1)
    doc.previous_boundary = json.dumps(previous) if previous else None
    _saved(doc).save(ignore_permissions=True)
    _tell_project_managers(doc.site, doc)
    return {'ok': True, 'site': doc.site, 'points': len(kept), 'area_m2': round(area, 1)}


@frappe.whitelist(methods=['POST'])
def cancel(session):
    require_signed_in()
    try:
        doc = _own_open(session)
    except RuleError as error:
        return refuse(error)
    doc.status, doc.closed_at = 'Cancelled', now_datetime()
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
