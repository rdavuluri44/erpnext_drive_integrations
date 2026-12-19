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

Calls (see API.md "Site zones"): `zones` (GET), `zone_settings`, `propose_circle`, `decide_zone`, `retire_zone`
(POST); `invitations` and `people` (GET) for sending a walk invitation from the phone (issue_token). A refusal answers
409 `{ok: false, code, message}`, a permission refusal 403 `{ok: false, code: not_allowed, message}`. Notices carry
no names and no numbers.
"""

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
NOT_NOW = ('no_check_in', 'send_only')  # guard refusals that only mean "not approvable now" (add_zone)


def values():
    return site_boundary.settings(frappe.conf.get('custom_hr_boundary') or {})


def refuse(error):
    frappe.local.response['http_status_code'] = 409
    return {'ok': False, 'code': getattr(error, 'code', 'refused'), 'message': str(error)}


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
    return {'zone_approver': approver, 'outside_zones': outside_setting(row.get('outside_zones')),
            'zone_max_distance_km': _distance_km(row.get('zone_max_distance_km'))}


def site_settings(site):
    return settings_of(frappe.db.get_value('Field Site', site, ['zone_approver', 'outside_zones',
                                                                'zone_max_distance_km'], as_dict=True))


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
    for zone in frappe.get_all(ZONE, filters={'site': site, 'status': 'Approved'},
                               fields=['name', 'shape', 'center_latitude', 'center_longitude', 'radius_m']):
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


def _guard():
    """P172: a zone decision is an approval under the key-phone rule (raises the guard's refusals)."""
    from erpnext_drive_integrations.custom_hr import presence, presence_rules
    presence.guard(presence_rules.APPROVE)


def _on_key_phone(reason):
    """The rest of the rule, after the role check: the key phone (`phone_only`, raised) and a reason (`reason_needed`).
    Answers the reason as typed, trimmed."""
    from erpnext_drive_integrations.custom_hr import admin_tools, presence_rules
    admin_tools.require_phone()
    why = str(reason or '').strip()
    if presence_rules.reason_problem(why):
        raise RuleError('Give the reason in 5 to 1,000 characters.', 'reason_needed')
    return why


def _may_approve_now(reason):
    """Whether this request meets the key-phone rule for an approval at once (`add_zone`). Only "not approvable now"
    (`NOT_NOW`: no check-in yet, a send-only token) leaves the zone waiting as `Proposed`, so proposing from a
    computer still works; any other refusal (`away_today`, which has already ended the sessions, `key_suspended`, ...)
    refuses the whole request, rolled back as everywhere else."""
    from erpnext_drive_integrations.custom_hr import presence, presence_rules
    if presence.request_device() != presence_rules.PHONE or presence_rules.reason_problem(str(reason or '').strip()):
        return False  # checked first: the guard is asked only for a request that could pass
    try:
        _guard()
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


def add_zone(site, label, user, shape, points=(), circle=None, area=0.0, session=None, reason=None):
    """Keep a proposed zone; approved at once when its proposer may decide it and the request meets the key-phone
    rule (the guard, the key phone, a reason). Answers the zone."""
    zone = frappe.get_doc(dict(doctype=ZONE, site=site, zone_label=label, shape=shape, status='Proposed',
                               area_m2=round(area, 1), proposed_by=user, proposed_on=now_datetime(), session=session))
    if circle:
        zone.center_latitude, zone.center_longitude, zone.radius_m = circle
    for lat, lon, acc, *offset in points:  # P302: a corner computed from a typed distance keeps it and its direction
        zone.append('points', dict(latitude=lat, longitude=lon, accuracy_m=acc,
                                   **dict(zip(('offset_m', 'offset_bearing', 'offset_by'), offset))))
    if may_decide(site, user) and _may_approve_now(reason):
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
                                  'radius_m', 'area_m2', 'proposed_by', 'proposed_on', 'decided_by', 'decided_on'])
    cache = {}
    for row in rows:
        row['points'] = _points(row.name) if row.shape == 'Polygon' else []
        for field in ('proposed_by', 'decided_by'):
            row[field + '_name'] = person_name(row.get(field))
            row[field + '_role_word'] = role_word(row.get(field), site, cache)
    main = points_for(site) or []
    return {'ok': True, 'site': site, 'main_boundary': main, 'zones': rows, **site_settings(site),
            'may_decide': may_decide(site, user), 'margin_m': values()['margin_m'], 'max_zones': values()['max_zones']}


@frappe.whitelist(methods=['POST'])
def zone_settings(site, zone_approver=None, outside_zones=None, zone_max_distance_km=None, reason=None):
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
