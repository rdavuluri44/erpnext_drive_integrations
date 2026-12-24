"""Zones per site, and the boundary walk's invitations list and people search (P215, S8; GZ and NP-5 on #225).

The MD (10 December 2026): a site may have several zones, kilometres apart (a plant, a camp, two tunnel portals).
Each zone is a walked polygon (the boundary walk with a `zone`, site_boundary_service) or a circle (centre and
radius, `propose_circle`). A check-in inside any approved zone of the site is inside; the site's walked boundary
(P177) counts as one approved zone, so sites with one boundary keep working. Three admin settings per site, on the
Field Site and changed from the phone with `zone_settings`:
- `zone_approver`: who approves a new zone outline: `project_manager` (the site's project managers; the default) or
  `admin`. The admin may always decide. A proposal by someone who may approve it is approved at once when the
  request also meets the key-phone rule below; otherwise it waits as `Proposed`.
- `outside_zones`: a check-in or team mark outside every zone: `review` (kept, marked, sent to the site's approvers)
  or `refuse` (`outside_fence`, as before). A site saved before P215 (no value) keeps `refuse`, so nothing loosens on
  migrate; a new site starts at `review` (guards.FieldSiteBase); the admin switches an existing site per site.
- `zone_max_distance_km` (default 30, 1 to 200): a new zone's centre (a circle's, a walked zone's centroid) lies within
  this distance of the site's point (`zone_too_far`).

Zone decisions follow the key-phone rule (P172; owner review on #319), as the admin's other changes from the phone
(number_check._admin_change): `decide_zone`, `retire_zone` and `zone_settings` pass `presence.guard(APPROVE)`, come
from the person's key phone (`phone_only` otherwise) and carry a reason of 5 to 1,000 characters (`reason_needed`),
and are recorded in the Activity Log (subject `site-zone`).

P298 (19 December 2026): a zone may also be drawn on the map (`propose_drawn`: the corners, signed by the key phone,
safe to repeat by its request ID), by those who may walk the site's edge (the admin, or an open invitation). A drawn
zone starts "not confirmed on site"; a corner walk (`site_boundary_service.start` with `confirm`) or a check-in inside
it by its drawer or the site's project manager confirms it. Fourth setting per site, `drawn_needs_site_confirm` (default
on): while on, an unconfirmed drawn zone lets nobody in, even when approved. Circles and walked zones are unchanged.

Calls (see API.md "Site zones"): `zones` (GET), `zone_settings`, `propose_circle`, `propose_drawn`, `decide_zone`,
`retire_zone` (POST); `invitations` and `people` (GET) for sending a walk invitation from the phone (issue_token). A refusal answers
409 `{ok: false, code, message}`, a permission refusal 403 `{ok: false, code: not_allowed, message}`. Notices carry
no names and no numbers.
"""

import json

import frappe
from frappe.utils import now_datetime

from erpnext_drive_integrations.custom_hr import site_boundary
from erpnext_drive_integrations.custom_hr.access import APPROVER, has_membership
from erpnext_drive_integrations.custom_hr.domain import OUTSIDE_REFUSE, OUTSIDE_REVIEW, RuleError, distance_metres
from erpnext_drive_integrations.custom_hr.domain import ZONE_DISTANCE_KM, outside_setting, zone_distance_ok

ZONE = 'Field Site Zone'
TOKEN = 'Field Site Boundary Token'
ADMIN_ROLE = 'System Manager'
APPROVERS = ('project_manager', 'admin')
OUTSIDE = (OUTSIDE_REVIEW, OUTSIDE_REFUSE)
LIVE = ('Proposed', 'Approved')  # zones that count towards the limit and hold their label
LABEL_MAX = 60
PEOPLE_LIMIT = 20
PEOPLE_READ = 100  # rows read for one search, so `more` is right after accounts that are not enabled are dropped
RECORD = 'site-zone'  # the Activity Log subject of zone decisions
OFF_LOGGED = 'custom_hr:drawing-off'  # why drawing is off, already in the Error Log; cleared once the limits read again
OFF_LOGGED_SECONDS = 30 * 24 * 3600  # about as long as an Error Log entry is kept
# Guard refusals that only mean "not approvable now" (_may_approve_now). `signature_needed`: no signed decision came with
# it, and no approval statement either (`statement`); one that came and does not hold refuses everything.
NOT_NOW = ('no_check_in', 'send_only', 'signature_needed')


def values():
    return site_boundary.settings(frappe.conf.get('custom_hr_boundary') or {})


def refuse(error):
    frappe.local.response['http_status_code'] = 409
    return {'ok': False, 'code': getattr(error, 'code', 'refused'), 'message': str(error), **getattr(error, 'more', {})}


def deny(message):
    """A permission refusal with its code: 403 `not_allowed`."""
    frappe.local.response['http_status_code'] = 403
    return {'ok': False, 'code': 'not_allowed', 'message': message}


def _signed_in():
    if frappe.session.user == 'Guest':
        frappe.throw('Sign in first.', frappe.PermissionError)
    return frappe.session.user


def is_admin(user):
    return ADMIN_ROLE in frappe.get_roles(user)


def _site(site):
    if not site or not frappe.db.exists('Field Site', site):
        raise RuleError('Unknown site.', 'site_unknown')
    return site


def _distance_km(value):
    return float(value) if zone_distance_ok(value) else ZONE_DISTANCE_KM[0]


def settings_of(row):
    """A Field Site's (or its row's) zone settings. A site saved before P215 (no value) keeps `refuse`
    (domain.outside_setting), `project_manager` and 30 km."""
    row = row or {}
    approver = row.get('zone_approver') if row.get('zone_approver') in APPROVERS else 'project_manager'
    confirm = row.get('drawn_needs_site_confirm')
    return {'zone_approver': approver, 'outside_zones': outside_setting(row.get('outside_zones')),
            'zone_max_distance_km': _distance_km(row.get('zone_max_distance_km')),
            # P298: required unless the admin switched it off (no value, a site saved before P298: required)
            'drawn_needs_site_confirm': confirm in (None, '') or bool(int(confirm))}


def site_settings(site):
    return settings_of(frappe.db.get_value('Field Site', site, ['zone_approver', 'outside_zones',
                                                                'zone_max_distance_km', 'drawn_needs_site_confirm'],
                                           as_dict=True))


def source_of(zone):
    """P298: walked, circle or drawn; a zone from before P298 has none (a polygon was walked)."""
    return zone.get('source') or ('circle' if zone.get('shape') == 'Circle' else 'walked')


def drawn_capability():
    """P298: `bootstrap`'s `drawn_zones`: this server takes a zone drawn on the map (`propose_drawn`), with the limits
    the phone checks first (`drawn_values`) and the check-in margin around the line; None while drawing is off."""
    try:
        limits = drawn_values()
    except RuleError:
        return None
    return {k: limits[k] for k in ('min_area_m2', 'max_area_m2', 'max_points', 'margin_m')}


def drawn_values():
    """P298 (owner and MD, 22 December 2026): a walk's limits, but the largest area is a drawing's own: the admin's
    `drawn_max_area_m2` (Phone App Settings), never above `max_area_m2`. A limit that cannot be used switches off drawing
    only: logged once in 30 days (again for another cause, or after it was corrected) and refused `drawing_off`, never in the way of `bootstrap` or a check-in."""
    from erpnext_drive_integrations.custom_hr import app_settings
    try:
        limits = values()
        largest = app_settings.check(app_settings.BY_KEY['drawn_max_area_m2'], app_settings.value('drawn_max_area_m2'))
        largest = min(largest or 0, limits['max_area_m2'])
        if largest <= limits['min_area_m2']:
            raise RuleError('The largest drawn zone must be above the smallest site area.', 'setting_invalid')
    except Exception as error:  # noqa: BLE001  whatever is wrong with a limit, only drawing stops
        if frappe.cache.get_value(OFF_LOGGED) != repr(error):  # every `bootstrap` comes here
            frappe.cache.set_value(OFF_LOGGED, repr(error), expires_in_sec=OFF_LOGGED_SECONDS)
            # defer_insert: a read's own rows may be rolled back
            frappe.log_error(title='Drawing zones on the map is off: a limit cannot be used', defer_insert=True)
        raise RuleError('Zones cannot be drawn on the map now: a setting needs correcting. Ask the admin.',
                        'drawing_off')
    if frappe.cache.get_value(OFF_LOGGED):
        frappe.cache.delete_value(OFF_LOGGED)
    return {**limits, 'max_area_m2': largest}


# Owner, 22 December 2026 (#476); the phone says the same words (core Zones.refusal), held together by a test.
OVER_THE_LIMIT_NOW = 'This drawing is larger than the limit set now. Ask for a smaller one, or raise the limit in the settings.'


def check_drawn_area(zone):
    """P298: a drawing waiting for approval still fits the largest drawn area, which the admin may have lowered since; a
    corner walk's shape is a walk's."""
    if source_of(zone) == 'drawn' and zone.get('confirmed_how') != 'walk' \
            and float(zone.get('area_m2') or 0) > drawn_values()['max_area_m2']:
        raise RuleError(OVER_THE_LIMIT_NOW, 'drawn_too_large')


def needs_site_confirm(zone, settings):
    """P298: a drawn zone not yet confirmed on site, at a site that requires the confirmation."""
    return source_of(zone) == 'drawn' and not zone.get('site_confirmed') and settings['drawn_needs_site_confirm']


def check_distance(site, latitude, longitude):
    """A new zone's centre lies within the site's `zone_max_distance_km` of the site's point (or, for a site without
    one, of its walked boundary's middle); refused `zone_too_far`, or `site_point_missing` without either."""
    from erpnext_drive_integrations.custom_hr.site_boundary_service import points_for
    row = frappe.db.get_value('Field Site', site, ['latitude', 'longitude'], as_dict=True) or {}
    if row.get('latitude') or row.get('longitude'):
        centre = (float(row['latitude'] or 0), float(row['longitude'] or 0))
    else:
        main = points_for(site)
        if not main:
            raise RuleError('Set the site’s point first; a zone is placed near it.', 'site_point_missing')
        centre = centroid(main)
    limit = site_settings(site)['zone_max_distance_km']
    if distance_metres(float(latitude), float(longitude), *centre) > limit * 1000:
        raise RuleError(f'This zone is more than {limit:g} km from the site.', 'zone_too_far')


def centroid(points):
    return (sum(float(p[0]) for p in points) / len(points), sum(float(p[1]) for p in points) / len(points))


def may_decide(site, user):
    """The admin always; the site's project managers when the site's `zone_approver` is `project_manager`."""
    if is_admin(user):
        return True
    return site_settings(site)['zone_approver'] == 'project_manager' and has_membership(site, user, 'Approver', APPROVER)


def _deciders(site):
    if site_settings(site)['zone_approver'] == 'admin':
        people = _admins()
    else:
        people = frappe.get_all('Field Site Member', filters={'parent': site, 'parenttype': 'Field Site',
                                                              'team_role': 'Approver', 'enabled': 1}, pluck='user')
    return sorted(set(people) - {'Administrator', 'Guest'})


def _admins():
    """The admins: enabled System Users holding System Manager."""
    held = frappe.get_all('Has Role', filters={'role': ADMIN_ROLE, 'parenttype': 'User'}, pluck='parent')
    if not held:
        return []
    return frappe.get_all('User', filters={'name': ['in', sorted(set(held))], 'enabled': 1,
                                           'user_type': 'System User'}, pluck='name')


def _points(name):
    rows = frappe.get_all('Field Site Boundary Point', filters={'parent': name, 'parenttype': ZONE},
                          fields=['latitude', 'longitude'], order_by='idx asc')
    return [(r.latitude, r.longitude) for r in rows]


def zones_for(site):
    """The site's approved zones as fence shapes for domain.validate_location: its walked boundary (P177) first, then
    each approved zone. Empty when it has none (the point and radius rule applies)."""
    from erpnext_drive_integrations.custom_hr.site_boundary_service import points_for
    shapes = []
    main = points_for(site)
    if main:
        shapes.append({'points': main})
    settings = None
    for zone in frappe.get_all(ZONE, filters={'site': site, 'status': 'Approved'},
                               fields=['name', 'shape', 'center_latitude', 'center_longitude', 'radius_m', 'source',
                                       'site_confirmed']):
        if zone.get('source') == 'drawn':
            settings = settings or site_settings(site)
            if needs_site_confirm(zone, settings):
                continue  # P298: drawn on the map and not yet confirmed on site: lets nobody in
        if zone.shape == 'Circle':
            shapes.append({'center': (zone.center_latitude, zone.center_longitude), 'radius_m': zone.radius_m})
        else:
            points = _points(zone.name)
            if len(points) >= 3:
                shapes.append({'points': points})
    return shapes


def check_new_label(site, label):
    """A new zone's label, cleaned, or a refusal: given, at most 60 characters, not used by another live zone of the
    site, and room for one more zone (`max_zones`)."""
    label = ' '.join(str(label or '').split())
    if not label or len(label) > LABEL_MAX:
        raise RuleError(f'Give the zone a name of at most {LABEL_MAX} characters.', 'zone_label_invalid')
    # A locking read: under the site's lock (propose_circle, a zone walk's close) it sees zones committed meanwhile.
    live = frappe.db.get_values(ZONE, {'site': site, 'status': ['in', LIVE]}, ['zone_label'], as_dict=True,
                                for_update=True)
    if any(str(z.zone_label).casefold() == label.casefold() for z in live):
        raise RuleError('Another zone of this site has this name.', 'zone_label_taken')
    if len(live) >= values()['max_zones']:
        raise RuleError(f'This site has {values()["max_zones"]} zones already.', 'zone_limit_reached')
    return label


def _guard(*, by_statement=False):
    """P172: a zone decision is an approval under the key-phone rule (raises the guard's refusals)."""
    from erpnext_drive_integrations.custom_hr import presence, presence_rules
    presence.guard(presence_rules.APPROVE, by_statement=by_statement)


def statement(payload, label, reason):
    """One fingerprint for a new zone and its approval (owner, 24 December 2026, #225): `payload` is a drawing or a walk
    the phone key signed as an approval too (`site_boundary.verify_recording_or_approval`). Refused `signature_mismatch`
    when its name or reason is not what was sent. Answers what `add_zone` takes: (the reason, True) when it was signed
    within `decision_signature_seconds` of now, by the corrected phone clock, as a signed decision; else, also when its
    time cannot be used, (None, False): the zone waits, and the guard is not asked, so a kept drawing sent on a day away
    ends nobody's sessions. Used once: it names the drawing's request ID or the walk's session."""
    site_boundary.matches_approval(payload, label, reason)
    from erpnext_drive_integrations.custom_hr import late_save, presence, presence_rules
    try:
        signed_at = presence_rules.signed_moment(payload, late_save._zone())
    except OverflowError:  # the year 9999 and a clock ahead, or a number too large
        signed_at = None
    if signed_at is None or abs((now_datetime() - signed_at).total_seconds()) > int(
            presence.setting('decision_signature_seconds')):
        return None, False
    return reason, True


def _on_key_phone(reason):
    """The rest of the rule, after the role check: the key phone (`phone_only`, raised) and a reason (`reason_needed`).
    Answers the reason as typed, trimmed."""
    from erpnext_drive_integrations.custom_hr import admin_tools, presence_rules
    admin_tools.require_phone()
    why = str(reason or '').strip()
    if presence_rules.reason_problem(why):
        raise RuleError('Give the reason in 5 to 1,000 characters.', 'reason_needed')
    return why


def _may_approve_now(reason, *, by_statement=False):
    """Whether this request meets the key-phone rule for an approval at once (`add_zone`). Only "not approvable now"
    (`NOT_NOW`: no check-in yet, a send-only token, no signed decision) leaves the zone waiting as `Proposed`, so
    proposing from a computer still works; any other refusal (`away_today`, which has already ended the sessions,
    `key_suspended`, a signature that does not hold, ...) refuses the whole request, rolled back as everywhere else."""
    from erpnext_drive_integrations.custom_hr import presence, presence_rules
    if presence.request_device() != presence_rules.PHONE or presence_rules.reason_problem(str(reason or '').strip()):
        return False  # checked first: the guard is asked only for a request that could pass
    try:
        _guard(by_statement=by_statement)
    except (frappe.PermissionError, frappe.AuthenticationError, frappe.ValidationError):
        if frappe.local.response.get('code') not in NOT_NOW:
            raise
        frappe.clear_messages()
        frappe.local.response.pop('code', None)
        return False
    return True


def _record(user, text, why):
    """The Activity Log, as the admin's other phone changes; never stops the change."""
    try:
        frappe.get_doc({'doctype': 'Activity Log', 'subject': f'{RECORD}: {text}'[:140],
                        'content': f'{text}. {why}'[:2000],
                        'operation': '', 'status': 'Success', 'user': user}).insert(ignore_permissions=True)
    except Exception:  # noqa: BLE001
        frappe.log_error(title=f'{RECORD} not recorded')


def _saved(doc):
    doc.flags.field_service = True
    return doc


def _tell(zone, user):
    """The site's deciders are told a zone waits for their decision (no names, no numbers); never fails the call."""
    try:
        if (frappe.conf.get('cloud_features') or {}).get('notifications', True) is False:
            return
        from erpnext_drive_integrations.notifications import rules as notice_rules
        from erpnext_drive_integrations.notifications import service as notices
        notices.notify([u for u in _deciders(zone.site) if u != user], notice_rules.DECIDE, ZONE, zone.name,
                       reason='approval', state='Proposed', site=zone.site)
    except Exception:  # noqa: BLE001
        frappe.log_error(title='Site zones: the approvers were not told')


def _inform_admins(zone, user):
    """A zone approved at once: the admins are told a new zone is in use (no names, no numbers)."""
    try:
        if (frappe.conf.get('cloud_features') or {}).get('notifications', True) is False:
            return
        from erpnext_drive_integrations.notifications import rules as notice_rules
        from erpnext_drive_integrations.notifications import service as notices
        notices.notify([u for u in _admins() if u != user], notice_rules.INFORM, ZONE, zone.name, state='Approved',
                       site=zone.site, text='A new zone of a site is in use.')
    except Exception:  # noqa: BLE001
        frappe.log_error(title='Site zones: the admins were not told')


def _closed(zone):
    try:
        from erpnext_drive_integrations.notifications import service as notices
        notices.resolve(ZONE, zone.name, zone.status)
    except Exception:  # noqa: BLE001
        frappe.log_error(title='Site zones: the waiting notice was not closed')


def add_zone(site, label, user, shape, points=(), circle=None, area=0.0, session=None, reason=None, source=None,
             *, by_statement=False):
    """Keep a proposed zone; approved at once when its proposer may decide it and the request meets the key-phone
    rule (the guard, the key phone, a reason). Answers the zone. `source` (P298): walked, circle or drawn; a walked
    zone is confirmed on site by its walk, a drawn one starts unconfirmed. `by_statement`: the phone key signed the
    approval with the drawing or the walk (`statement`)."""
    source = source or ('circle' if shape == 'Circle' else 'walked')
    zone = frappe.get_doc(dict(doctype=ZONE, site=site, zone_label=label, shape=shape, status='Proposed',
                               area_m2=round(area, 1), proposed_by=user, proposed_on=now_datetime(), session=session,
                               source=source, site_confirmed=1 if source == 'walked' else 0))
    if source == 'walked':
        zone.confirmed_by, zone.confirmed_on, zone.confirmed_how = user, now_datetime(), 'walk'
    if circle:
        zone.center_latitude, zone.center_longitude, zone.radius_m = circle
    for lat, lon, acc, *offset in points:  # P302: a corner computed from a typed distance keeps it and its direction
        zone.append('points', dict(latitude=lat, longitude=lon, accuracy_m=acc,
                                   **dict(zip(('offset_m', 'offset_bearing', 'offset_by'), offset))))
    if may_decide(site, user) and _may_approve_now(reason, by_statement=by_statement):
        zone.status, zone.decided_by, zone.decided_on = 'Approved', user, now_datetime()
        zone.decision_remarks = str(reason).strip()
    _saved(zone).insert(ignore_permissions=True)
    if zone.status == 'Proposed':
        _tell(zone, user)
    else:
        _record(user, f'{zone.name} approved at once', zone.decision_remarks)
        _inform_admins(zone, user)
    return zone


def _answer(zone):
    return {'ok': True, 'zone': zone.name, 'label': zone.zone_label, 'status': zone.status,
            'area_m2': zone.area_m2}


def state(zone, settings):
    """P298: the fields the app reads for a zone's on-site state: `source`, `site_confirmed` (true for a walked zone,
    null for a circle), `needs_site_confirm`, and `counts` (it lets check-ins in now)."""
    source = source_of(zone)
    confirmed = None if source == 'circle' else (True if source == 'walked' else bool(zone.get('site_confirmed')))
    waiting = needs_site_confirm(zone, settings)
    return {'source': source, 'site_confirmed': confirmed, 'needs_site_confirm': waiting,
            'counts': zone.get('status') == 'Approved' and not waiting}


@frappe.whitelist(methods=['GET'])
def zones(site):
    """The site's zones (proposed, approved, rejected and retired, newest first) and its settings, for the map and the
    admin screen. The admin and the site's people."""
    user = _signed_in()
    try:
        _site(site)
    except RuleError as error:
        return refuse(error)
    if not is_admin(user) and not frappe.db.exists('Field Site Member', {'parent': site, 'user': user, 'enabled': 1}):
        return deny('Not your site.')
    from erpnext_drive_integrations.custom_hr.site_boundary_service import points_for
    rows = frappe.get_all(ZONE, filters={'site': site}, order_by='proposed_on desc', limit_page_length=200,
                          fields=['name', 'zone_label', 'shape', 'status', 'center_latitude', 'center_longitude',
                                  'radius_m', 'area_m2', 'proposed_by', 'proposed_on', 'decided_by', 'decided_on',
                                  'source', 'site_confirmed', 'confirmed_by', 'confirmed_on', 'confirmed_how'])
    cache = {}
    settings = site_settings(site)
    for row in rows:
        row.update(state(row, settings))
        row['confirmed_by_name'] = person_name(row.get('confirmed_by'))
        row['points'] = _points(row.name) if row.shape == 'Polygon' else []
        for field in ('proposed_by', 'decided_by'):
            row[field + '_name'] = person_name(row.get(field))
            row[field + '_role_word'] = role_word(row.get(field), site, cache)
    main = points_for(site) or []
    return {'ok': True, 'site': site, 'main_boundary': main, 'zones': rows, **settings,
            'may_decide': may_decide(site, user), 'approve_signed': True, 'margin_m': values()['margin_m'],
            'max_zones': values()['max_zones']}


@frappe.whitelist(methods=['POST'])
def zone_settings(site, zone_approver=None, outside_zones=None, zone_max_distance_km=None, reason=None,
                  drawn_needs_site_confirm=None):
    """The admin sets the site's zone settings from the key phone, with a reason; only those sent change."""
    user = _signed_in()
    _guard()
    if not is_admin(user):
        return deny('Only the admin changes a site’s zone settings.')
    try:
        why = _on_key_phone(reason)
        _site(site)
        change = {}
        if zone_approver not in (None, ''):
            if zone_approver not in APPROVERS:
                raise RuleError('Who approves a zone: project_manager or admin.', 'setting_invalid')
            change['zone_approver'] = zone_approver
        if outside_zones not in (None, ''):
            if outside_zones not in OUTSIDE:
                raise RuleError('A check-in outside every zone: review or refuse.', 'setting_invalid')
            change['outside_zones'] = outside_zones
        if zone_max_distance_km not in (None, ''):
            if not zone_distance_ok(zone_max_distance_km):
                raise RuleError('The largest distance of a zone from the site: 1 to 200 km.', 'setting_invalid')
            change['zone_max_distance_km'] = float(zone_max_distance_km)
        if drawn_needs_site_confirm not in (None, ''):
            flag = str(drawn_needs_site_confirm).strip().lower()
            if flag not in ('1', '0', 'true', 'false'):
                raise RuleError('Whether a drawn zone needs confirming on site: 1 or 0.', 'setting_invalid')
            change['drawn_needs_site_confirm'] = 1 if flag in ('1', 'true') else 0
    except RuleError as error:
        return refuse(error)
    if change:
        doc = frappe.get_doc('Field Site', site)
        doc.update(change)
        doc.save(ignore_permissions=True)  # Field Site keeps its version history (track_changes)
        _record(user, f'{site} settings ' + ', '.join(f'{k}={v}' for k, v in sorted(change.items())), why)
    return {'ok': True, **site_settings(site)}


@frappe.whitelist(methods=['POST'])
def propose_circle(site, label, latitude, longitude, radius_m, reason=None):
    """A circle zone (centre and radius). The admin and the site's project managers; approved at once when the
    proposer may decide it and the request meets the key-phone rule (with `reason`), else it waits for the site's
    approver."""
    user = _signed_in()
    try:
        _site(site)
        if not is_admin(user) and not has_membership(site, user, 'Approver', APPROVER):
            raise RuleError('Only the admin or the site’s project manager adds a circle zone.', 'not_allowed')
        frappe.db.get_value('Field Site', site, 'name', for_update=True)  # one site's new zones one at a time
        label = check_new_label(site, label)
        lat, lon, radius, area = site_boundary.circle(latitude, longitude, radius_m, values())
        check_distance(site, lat, lon)
    except RuleError as error:
        return refuse(error)
    return _answer(add_zone(site, label, user, 'Circle', circle=(lat, lon, radius), area=area, reason=reason))


class _Refused(Exception):
    """A refusal inside a request kept by its ID (propose_drawn): the request ID is not kept, so the same ID may be
    sent again once the cause is put right."""
    def __init__(self, error):
        super().__init__(str(error))
        self.error = error


@frappe.whitelist(methods=['POST'])
def propose_drawn(site, label, points, signed=None, signature=None, request_id=None, token=None, reason=None):
    """P298: a zone drawn on the map: its corners [{latitude, longitude}] in order. Who: those who may walk the site's
    edge (the admin, or the person holding an open invitation for the site; `token` optional as at `start`). The same
    shape checks as a walk (3 corners at least, no crossing sides, the area limits, near the site), signed once by the
    key phone (`signed`, `signature`: as a walk's, context `unformat-drawn-zone-v1`, over {user, site, label,
    request_id, points: [[seq, latitude, longitude], ...]}), and kept once per `request_id`: a resend gets the first
    answer. It goes to the site's zone approver as any proposal (approved at once only for someone who may decide it,
    on the key phone with `reason`); it starts not confirmed on site. An invitation is used up by it. Signed as an
    approval too (context `unformat-drawn-zone-approve-v1`, also over `reason`, `signed_at` and `clock_offset_s`;
    `statement`), that one fingerprint approves it. `may_decide` in the answer: the person may approve this zone."""
    user = _signed_in()
    from erpnext_drive_integrations.custom_hr import request_log
    request_id = request_log.clean(request_log.given(request_id))
    if not request_id:
        return refuse(RuleError('This drawing has no request identifier. Update the app.', 'request_id_needed'))
    try:
        sent = json.loads(points) if isinstance(points, str) else points
    except (ValueError, RecursionError):  # not JSON, or nested too deep
        sent = None  # refused below as `points_invalid`
    try:  # not a list, or over the corner cap: refused before any corner is read or the list is kept for the request log
        if not isinstance(sent, list):
            raise RuleError('Send the corners as a list.', 'points_invalid')
        limits = drawn_values()
        site_boundary.check_count(sent, limits)
    except RuleError as error:
        return refuse(error)

    def run():
        from erpnext_drive_integrations.custom_hr import site_boundary_service as walk
        try:
            _site(site)
            frappe.db.get_value('Field Site', site, 'name', for_update=True)  # one site's new zones one at a time
            invitation = walk._valid_token(token, site, user) if token else (
                None if is_admin(user) else walk._own_invitation(site, user))
            if not is_admin(user) and not invitation:
                raise RuleError('Only the admin, or someone the admin invited, draws a zone of this site.',
                                'not_allowed')
            name = check_new_label(site, label)
            kept, area = site_boundary.validate(sent, limits, drawn=True)
            check_distance(site, *centroid(kept))
            if not signed or not signature:
                raise RuleError('Sign the drawing with your phone key to send it.', 'signature_needed')
            payload, approves = site_boundary.verify_recording_or_approval(
                walk.phone_key_spki(user), signed, signature, site_boundary.DRAWN_CONTEXT,
                site_boundary.DRAWN_APPROVE_CONTEXT)
            site_boundary.matches_drawn(payload, user, site, label, request_id, sent)
            why, by_statement = statement(payload, label, reason) if approves else (reason, False)
        except RuleError as error:
            raise _Refused(error)
        zone = add_zone(site, name, user, 'Polygon', points=kept, area=area, reason=why, source='drawn',
                        by_statement=by_statement)
        if invitation:  # single use, as a walk's
            invitation.status = 'Used'
            walk._saved(invitation).save(ignore_permissions=True)
            walk._tell(invitation, False)
        answer = _answer(zone)
        answer.update(state(zone, site_settings(site)), may_decide=may_decide(site, user))
        return answer

    frappe.db.savepoint('site_zone_drawn')
    try:
        return request_log.once('site_zones.propose_drawn', request_id, run, reference=lambda a: a.get('zone'),
                                reference_doctype=ZONE, content=dict(site=site, label=label, points=sent,
                                                                     token=bool(token)))
    except _Refused as refused:
        frappe.db.rollback(save_point='site_zone_drawn')
        return refuse(refused.error)


def may_confirm_by_check_in(zone, user):
    """P298: the zone's drawer or one of the site's project managers."""
    return user == zone.get('proposed_by') or has_membership(zone.get('site'), user, 'Approver', APPROVER)


def confirm_by_check_in(site, user, latitude, longitude, accuracy, entry):
    """P298: an own check-in kept inside a drawn zone that is not yet confirmed on site, by its drawer or the site's
    project manager, with a location as accurate as a walked point (`point_accuracy_m`), confirms the zone (shape
    unchanged); the zone keeps which check-in (`entry`), for `unconfirm_rejected`. Answers the zones
    confirmed. Never stops the check-in: the caller ignores any error."""
    if latitude in (None, '') or longitude in (None, '') or accuracy in (None, ''):
        return []
    limits = values()
    if float(accuracy) > limits['point_accuracy_m']:
        return []
    done = []
    for zone in frappe.get_all(ZONE, filters={'site': site, 'source': 'drawn', 'site_confirmed': 0,
                                              'status': ['in', list(LIVE)]},
                               fields=['name', 'site', 'proposed_by']):
        if not may_confirm_by_check_in(zone, user):
            continue
        points = _points(zone.name)
        if len(points) < 3 or not site_boundary.contains(points, latitude, longitude, limits['margin_m'])[0]:
            continue
        doc = frappe.get_doc(ZONE, zone.name, for_update=True)
        if doc.site_confirmed or doc.status not in LIVE:
            continue
        doc.site_confirmed, doc.confirmed_by, doc.confirmed_on, doc.confirmed_how = 1, user, now_datetime(), 'check_in'
        doc.confirmed_entry = entry
        _saved(doc).save(ignore_permissions=True)
        _record(user, f'{doc.name} confirmed on site by a check-in', 'check-in inside the drawn zone')
        done.append(doc.name)
    return done


def unconfirm_rejected(entry, user):
    """P298 (owner and MD, 22 December 2026): the check-in that confirmed a drawn zone was rejected, so the zone in use
    goes back to "not confirmed on site", always, until another check-in or a corner walk confirms it. A zone confirmed
    by another check-in or by a walk stays. Answers the zones changed."""
    done = []
    for name in frappe.get_all(ZONE, filters={'confirmed_entry': entry, 'site_confirmed': 1,
                                              'status': ['in', list(LIVE)]}, pluck='name'):
        doc = frappe.get_doc(ZONE, name, for_update=True)
        if doc.confirmed_entry != entry or not doc.site_confirmed or doc.status not in LIVE:
            continue
        doc.site_confirmed, doc.confirmed_by, doc.confirmed_on = 0, None, None
        doc.confirmed_how, doc.confirmed_entry = None, None
        _saved(doc).save(ignore_permissions=True)
        _record(user, f'{doc.name} not confirmed on site any more', 'the check-in that confirmed it was rejected')
        done.append(doc.name)
    return done


def confirmable(site, zone):
    """P298, for a corner walk (`site_boundary_service.start` with `confirm`): the site's drawn zone, in use and not
    yet confirmed on site, or a refusal."""
    row = frappe.db.get_value(ZONE, zone, ['site', 'source', 'status', 'site_confirmed'], as_dict=True) \
        if zone else None
    if not row or row.site != site:
        raise RuleError('Unknown zone.', 'zone_unknown')
    if row.source != 'drawn' or row.status not in LIVE or row.site_confirmed:
        raise RuleError('This zone does not wait for confirming on site.', 'zone_not_open')
    return zone


def confirm_by_walk(site, zone, user, kept, area, session, reason=None):
    """P298: a corner walk confirms a drawn zone: the walked corners replace the drawn ones. A changed shape needs the
    approver again: approved at once only for someone who may decide it (the key-phone rule, as `add_zone`), else it
    waits as Proposed and the approvers are told. Raises RuleError (`zone_not_open`) when the zone was decided or
    confirmed meanwhile."""
    doc = frappe.get_doc(ZONE, zone, for_update=True)
    if doc.site != site or doc.get('source') != 'drawn' or doc.status not in LIVE or doc.get('site_confirmed'):
        raise RuleError('This zone does not wait for confirming on site.', 'zone_not_open')
    doc.set('points', [])
    for lat, lon, acc, *offset in kept:  # P302: a corner walk's typed corner keeps its distance and direction
        doc.append('points', dict(latitude=lat, longitude=lon, accuracy_m=acc,
                                  **dict(zip(('offset_m', 'offset_bearing', 'offset_by'), offset))))
    doc.area_m2, doc.session = round(area, 1), session
    doc.site_confirmed, doc.confirmed_by, doc.confirmed_on, doc.confirmed_how = 1, user, now_datetime(), 'walk'
    if may_decide(site, user) and _may_approve_now(reason):
        doc.status, doc.decided_by, doc.decided_on = 'Approved', user, now_datetime()
        doc.decision_remarks = str(reason).strip()
    else:
        doc.status, doc.decided_by, doc.decided_on, doc.decision_remarks = 'Proposed', None, None, None
    _saved(doc).save(ignore_permissions=True)
    _record(user, f'{doc.name} confirmed on site by a walk, {doc.status.lower()}', str(reason or '').strip())
    if doc.status == 'Proposed':
        _tell(doc, user)
    return doc


def _locked_zone(zone):
    if not zone or not frappe.db.exists(ZONE, zone):
        raise RuleError('Unknown zone.', 'zone_unknown')
    doc = frappe.get_doc(ZONE, zone, for_update=True)
    if not may_decide(doc.site, frappe.session.user):
        raise RuleError('Only the site’s zone approver decides this zone.', 'not_allowed')
    return doc


@frappe.whitelist(methods=['POST'])
def decide_zone(zone, decision, reason=None, remarks=''):
    """Approve or reject a proposed zone (`decision`: approve or reject). Who: may_decide, on the key phone, with a
    reason (`remarks`, the earlier name, is taken as the reason when no `reason` is sent)."""
    user = _signed_in()
    _guard()
    try:
        if decision not in ('approve', 'reject'):
            raise RuleError('Decide with approve or reject.', 'decision_invalid')
        doc = _locked_zone(zone)
        if doc.status != 'Proposed':
            raise RuleError('This zone is no longer waiting for a decision.', 'zone_not_open')
        if decision == 'approve':
            check_drawn_area(doc)
        why = _on_key_phone(reason if reason not in (None, '') else remarks)
    except RuleError as error:
        return refuse(error)
    doc.status = 'Approved' if decision == 'approve' else 'Rejected'
    doc.decided_by, doc.decided_on, doc.decision_remarks = user, now_datetime(), why
    _saved(doc).save(ignore_permissions=True)
    _record(user, f'{doc.name} {doc.status.lower()}', why)
    _closed(doc)
    return _answer(doc)


@frappe.whitelist(methods=['POST'])
def retire_zone(zone, reason=None, remarks=''):
    """Take an approved or proposed zone out of use; it is kept as history, never deleted. Who: may_decide, on the key
    phone, with a reason (as `decide_zone`)."""
    user = _signed_in()
    _guard()
    try:
        doc = _locked_zone(zone)
        if doc.status not in LIVE:
            raise RuleError('This zone is not in use.', 'zone_not_open')
        why = _on_key_phone(reason if reason not in (None, '') else remarks)
    except RuleError as error:
        return refuse(error)
    doc.status, doc.decided_by, doc.decided_on, doc.decision_remarks = 'Retired', user, now_datetime(), why
    _saved(doc).save(ignore_permissions=True)
    _record(user, f'{doc.name} retired', why)
    _closed(doc)
    return _answer(doc)


def person_name(user):
    from erpnext_drive_integrations.custom_hr.service import person_name as name_of
    return name_of(user)


def role_word(user, site=None, cache=None):
    """What the person is, in the organisation's words, at the site when one is given: S4's `service.role_word`
    (P211; switched at the S4 to S9 test join, 11 December 2026, as agreed on #225), so every list says the same.
    Pass one `cache` per list, so each person and site is read once."""
    from erpnext_drive_integrations.custom_hr import service
    return service.role_word(user, site, cache)


@frappe.whitelist(methods=['GET'])
def invitations(site=None):
    """The open walk invitations (issued, not yet expired), newest first, with names and role words; only the admin,
    who issues them. Never the token's value (only its hash is kept)."""
    user = _signed_in()
    if not is_admin(user):
        return deny('Only the admin sees the walk invitations.')
    filters = {'status': 'Issued', 'expires_at': ['>', now_datetime()]}
    if site:
        filters['site'] = site
    rows = frappe.get_all(TOKEN, filters=filters, fields=['name', 'site', 'issued_to', 'issued_by', 'expires_at'],
                          order_by='creation desc', limit_page_length=200)
    cache = {}
    for row in rows:
        row['site_label'] = frappe.db.get_value('Field Site', row.site, 'site_name') or row.site
        for field in ('issued_to', 'issued_by'):
            row[field + '_name'] = person_name(row.get(field))
            row[field + '_role_word'] = role_word(row.get(field), row.site, cache)
    return {'ok': True, 'invitations': rows}


@frappe.whitelist(methods=['GET'])
def people(query, site=None):
    """People to invite to a walk: active employees with an enabled sign-in whose name or user ID holds `query` (at
    least 2 characters), at most 20, as the signed-in admin may see them (frappe.get_list applies ERPNext's
    permissions for that person). Each with `user` (the user ID, to pass to `issue_token`), `name` and `role_word` (at
    `site` when given) and `department` (to tell people of the same name apart; no contact details); `more` when there
    are others. `%` and `_` in the query are matched as themselves."""
    user = _signed_in()
    if not is_admin(user):
        return deny('Only the admin invites someone to walk a site.')
    text = ' '.join(str(query or '').split())[:100]
    if len(text) < 2:
        return refuse(RuleError('Type at least 2 letters of the name.', 'query_too_short'))
    like = '%' + text.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'
    rows = frappe.get_list('Employee', filters={'status': 'Active', 'user_id': ['is', 'set']},
                           or_filters=[['employee_name', 'like', like], ['user_id', 'like', like]],
                           fields=['user_id', 'employee_name', 'department'], order_by='employee_name asc',
                           limit_page_length=PEOPLE_READ)
    enabled = [row for row in rows if row.user_id and frappe.db.get_value('User', row.user_id, 'enabled')]
    cache = {}
    found = [{'user': row.user_id, 'name': row.employee_name or person_name(row.user_id),
              'role_word': role_word(row.user_id, site, cache), 'department': row.department or None} for row in enabled[:PEOPLE_LIMIT]]
    return {'ok': True, 'people': found, 'more': len(enabled) > PEOPLE_LIMIT or len(rows) >= PEOPLE_READ}
