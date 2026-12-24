"""P215 (S8; GZ and NP-5 on #225, 10 December 2026): zones per site as admin settings, the walk invitations list and
the people search. `custom_hr.site_zones` runs for real on a small faked Frappe; the geometry and the fence rules
need no Frappe at all.

These checks fail if a point inside any approved zone (polygon or circle, the site's walked boundary among them) is
not inside, if a proposed, rejected or retired zone lets a check-in in, if a check-in outside every zone is not kept
for review by default or not refused where the site says `refuse`, if review mode lets an inaccurate location in, if
anyone but the admin changes a site's zone settings or sees the invitations or the people search, if a zone is
decided by someone the site's setting does not name, if a decided zone can be decided again, if a notice carries a
name or a number, or if the people search reads past ERPNext's permissions (frappe.get_list, not get_all).

P298 (class Drawn): they also fail if anyone but the admin or an invited person draws a zone, if a drawn zone skips
the walk's shape checks, is kept unsigned or signed for other corners, another request ID or a walk, if a resend with
the same request ID makes a second zone or a refusal keeps the ID, if an unconfirmed drawn zone lets anyone in while
the site requires confirmation, if a check-in by someone other than the drawer or a project manager, outside, or
inaccurate confirms it, or if a corner walk's new shape counts without the approver; if a drawing larger than
`drawn_max_area_m2` is taken or a walk of that size is not, or if a zone stays confirmed by a check-in that was rejected.
One fingerprint (24 December 2026): they fail if a plain drawing or walk signature approves, if an approval statement
counts out of time, twice, or for anything but what was sent, or if anyone else may pass one to the guard.
"""
import importlib
import importlib.util
import json
import pathlib
import re
import sys
import types
import unittest
from unittest import mock
from datetime import datetime, timedelta

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
HR = ROOT / 'erpnext_drive_integrations/custom_hr'

from erpnext_drive_integrations.custom_hr import domain, site_boundary  # noqa: E402
from erpnext_drive_integrations.custom_hr.domain import RuleError  # noqa: E402

# Two zones about 5 km apart near 17.4°N: a square plant of about 220 m, and a camp as a circle of 150 m.
PLANT = [(17.4000, 78.4000), (17.4000, 78.4020), (17.4020, 78.4020), (17.4020, 78.4000)]
CAMP = {'center': (17.4450, 78.4000), 'radius_m': 150.0}
ZONES = [{'points': PLANT}, CAMP]
NOW = datetime(2026, 12, 10, 9, 0)
ADMIN, PM, ENG, OTHER = 'admin@example.com', 'pm@example.com', 'eng@example.com', 'other@example.com'
WHY = 'Checked on site with the engineer'  # a reason the key-phone rule accepts


class Geometry(unittest.TestCase):
    def test_inside_any_zone_polygon_or_circle(self):
        self.assertTrue(site_boundary.inside_any(ZONES, 17.4010, 78.4010))
        self.assertTrue(site_boundary.inside_any(ZONES, 17.4455, 78.4005), 'inside the camp circle')
        self.assertFalse(site_boundary.inside_any(ZONES, 17.4200, 78.4000), 'between the two zones')
        self.assertFalse(site_boundary.inside_any([], 17.4010, 78.4010))

    def test_the_margin_counts_at_a_circle_edge_too(self):
        edge = (17.4450 + 160 / 111_195, 78.4000)  # about 160 m north of the camp's centre
        self.assertFalse(site_boundary.inside_any([CAMP], *edge, margin_m=0))
        self.assertTrue(site_boundary.inside_any([CAMP], *edge, margin_m=25))

    def test_a_circle_is_checked_with_codes(self):
        values = site_boundary.settings()
        lat, lon, radius, area = site_boundary.circle('17.4', '78.4', '150', values)
        self.assertEqual((lat, lon, radius), (17.4, 78.4, 150.0))
        self.assertAlmostEqual(area, 70685.8, delta=1)
        for args, code in ((('x', 78.4, 100), 'circle_invalid'), ((95, 78.4, 100), 'circle_invalid'),
                           ((17.4, 78.4, 0), 'circle_invalid'), ((17.4, 78.4, 3), 'area_too_small'),
                           ((17.4, 78.4, 5000), 'area_too_large')):
            with self.subTest(args=args), self.assertRaises(RuleError) as caught:
                site_boundary.circle(*args, values)
            self.assertEqual(caught.exception.code, code)

    def test_max_zones_is_a_setting_with_a_range(self):
        self.assertEqual(site_boundary.settings()['max_zones'], 20)
        self.assertEqual(site_boundary.settings({'max_zones': 5})['max_zones'], 5)
        with self.assertRaises(RuleError):
            site_boundary.settings({'max_zones': 0})


    def test_exactly_on_an_edge_or_at_the_radius_is_inside_with_margin_zero(self):
        self.assertTrue(site_boundary.inside_any([{'points': PLANT}], 17.4000, 78.4010, margin_m=0), 'on the south edge')
        self.assertTrue(site_boundary.inside_any([{'points': PLANT}], 17.4000, 78.4000, margin_m=0), 'on a corner')
        point = (17.4450 + 150 / 111_195, 78.4000)
        exact = domain.distance_metres(*point, *CAMP['center'])
        self.assertTrue(site_boundary.inside_any([{'center': CAMP['center'], 'radius_m': exact}], *point, margin_m=0))
        self.assertFalse(site_boundary.inside_any([{'center': CAMP['center'], 'radius_m': exact - 0.01}], *point,
                                                  margin_m=0))


class Fence(unittest.TestCase):
    """domain: zones replace the boundary and the radius when given; the outside rule is the site's."""

    def test_zones_take_over_from_the_radius(self):
        domain.validate_location(17.4455, 78.4005, 5, 17.4010, 78.4010, 100, 50, zones=ZONES)
        with self.assertRaises(RuleError) as caught:
            domain.validate_location(17.4200, 78.4000, 5, 17.4010, 78.4010, 50_000, 50, zones=ZONES)
        self.assertEqual(caught.exception.code, 'outside_fence', 'a wide radius no longer lets a point in')

    def test_no_zones_keeps_the_radius_rule(self):
        domain.validate_location(17.4001, 78.4001, 5, 17.4, 78.4, 100, 50, zones=None)
        with self.assertRaises(RuleError):
            domain.validate_location(17.41, 78.41, 5, 17.4, 78.4, 100, 50, zones=[])

    def test_outside_every_zone_is_kept_for_review_or_refused(self):
        args = (False, 17.4200, 78.4000, 5, 17.4010, 78.4010, 100, 50)
        lat, lon, acc, missing, outside = domain.own_location_zoned(*args, outside='review', zones=ZONES)
        self.assertEqual((lat, lon, missing, outside), (17.42, 78.4, False, True))
        with self.assertRaises(RuleError) as caught:
            domain.own_location_zoned(*args, outside='refuse', zones=ZONES)
        self.assertEqual(caught.exception.code, 'outside_fence')
        self.assertFalse(domain.own_location_zoned(False, 17.4010, 78.4010, 5, 17.4, 78.4, 100, 50,
                                                   outside='review', zones=ZONES)[4])

    def test_review_never_lets_a_bad_location_in(self):
        for latitude, accuracy, code in ((17.42, 200, 'location_inaccurate'), (95, 5, 'location_invalid')):
            with self.subTest(code=code), self.assertRaises(RuleError) as caught:
                domain.own_location_zoned(False, latitude, 78.4, accuracy, 17.4, 78.4, 100, 50, outside='review',
                                          zones=ZONES)
            self.assertEqual(caught.exception.code, code)

    def test_no_location_stays_no_location(self):
        self.assertEqual(domain.own_location_zoned(True, None, None, None, 17.4, 78.4, 100, 50, outside='review',
                                                   zones=ZONES), (None, None, None, True, False))


class Bag(dict):
    __getattr__ = dict.get

    def __setattr__(self, key, value):
        self[key] = value


class Doc(Bag):
    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self.flags = Bag()
        self.setdefault('points', [])

    def append(self, table, row):
        self[table].append(Bag(row))

    def set(self, key, value):
        self[key] = value

    def update(self, values=None, **kw):
        dict.update(self, values or {}, **kw)

    def insert(self, **_):
        if self.doctype == 'Activity Log':
            World.activity.append(self)
            return self
        assert self.flags.field_service, 'changed only through the service'
        if self.doctype == TOKEN:
            self.name = f'SBT{len(World.tokens) + 1}'
            World.tokens.append(self)
            return self
        store = World.sessions if self.doctype == SESSION else World.zones
        self.name = f'{"SBS" if self.doctype == SESSION else "Z"}{len(store) + 1}'
        store[self.name] = self
        return self

    def save(self, **_):
        World.saved.append(self.name)
        return self


ZONE, SESSION, TOKEN = 'Field Site Zone', 'Field Site Boundary Session', 'Field Site Boundary Token'


class World:
    zones, sessions, saved, notices, closed, sites, members, roles, tokens, employees, listed, users, locked = (
        {}, {}, [], [], [], {}, [], {}, [], [], [], {}, [])
    activity, guarded = [], []
    caches = []  # the cache each service.role_word call got (one per list)
    device = 'phone'   # the request's device (presence.request_device)
    guard_code = None  # a refusal presence.guard raises (e.g. no_check_in), or None


def matches(row, filters):
    for key, want in (filters or {}).items():
        have = row.get(key)
        if isinstance(want, list):
            op, value = want
            if op == 'in' and have not in value:
                return False
            if op == '>' and not (have and have > value):
                return False
            if op == 'is' and not have:
                return False
        elif have != want:
            return False
    return True


def enabled(user):
    return World.users.get(user, (True, 'System User'))[0] and user != 'disabled@example.com'


def fake_frappe():
    f = types.ModuleType('frappe')
    f.whitelist = lambda **_: (lambda fn: fn)
    f.PermissionError = type('PermissionError', (Exception,), {})
    f.AuthenticationError = type('AuthenticationError', (Exception,), {})
    f.ValidationError = type('ValidationError', (Exception,), {})
    f.clear_messages = lambda: None
    f.session = Bag(user=ADMIN)
    f.local = types.SimpleNamespace(response={})
    f.conf = {}
    f.get_roles = lambda user=None: World.roles.get(user or f.session.user, [])
    f.log_error = lambda **_: None

    def throw(message, exc=Exception):
        raise exc(message)
    f.throw = throw

    def get_value(doctype, name, fields=None, as_dict=False, for_update=False):
        if doctype == 'Field Site':
            site = World.sites.get(name)
            if site is None:
                return None
            if isinstance(fields, list):
                return Bag({k: site.get(k) for k in fields})
            return site.get(fields) if fields != 'name' else name
        if doctype == 'User':
            return enabled(name)
        if doctype == ZONE and isinstance(name, str):  # P298: one zone's fields (site_zones.confirmable)
            zone = World.zones.get(name)
            return zone and Bag({k: zone.get(k) for k in fields})
        if doctype == TOKEN:
            World.locked.append((TOKEN, for_update))
            row = next((t for t in World.tokens if matches(t, name)), None)
            if isinstance(fields, str):  # one field, its value (the token lookup by hash)
                return row and row.get(fields)
            return row and Bag({k: row.get(k) for k in fields})
        return None

    def get_values(doctype, filters, fields, as_dict=False, for_update=False, pluck=False):
        if doctype == SESSION:  # S5's locking reads (the idle end, the tries per invitation), since the S4-S9 join
            World.locked.append((SESSION, for_update))
            rows = [x for x in World.sessions.values() if matches(x, filters)]
            names = [fields] if isinstance(fields, str) else list(fields)
            if pluck:
                return [r.get(names[0]) for r in rows]
            return [Bag({k: r.get(k) for k in names}) if as_dict else tuple(r.get(k) for k in names) for r in rows]
        assert doctype == ZONE and as_dict
        World.locked.append((ZONE, for_update))
        return [Bag({k: z.get(k) for k in fields}) for z in World.zones.values() if matches(z, filters)]

    def exists(doctype, filters=None):
        if doctype == 'Field Site':
            return filters in World.sites
        if doctype == 'Field Site Member':
            return any(matches(m, filters) for m in World.members)
        if doctype == ZONE:
            return filters in World.zones
        if doctype == SESSION:
            return any(matches(x, filters) for x in World.sessions.values())
        return False

    f.db = types.SimpleNamespace(get_value=get_value, get_values=get_values, exists=exists)

    def get_all(doctype, filters=None, fields=None, pluck=None, order_by=None, limit_page_length=None, **_):
        if doctype == ZONE:
            rows = [Bag(z) for z in World.zones.values() if matches(z, filters)]
        elif doctype == 'Field Site Boundary Point':
            zone = World.zones.get(filters['parent'])
            rows = list(zone.points) if zone and filters.get('parenttype') == ZONE else []
        elif doctype == 'Field Site Member':
            rows = [Bag(m) for m in World.members if matches(m, filters)]
        elif doctype == 'Has Role':
            rows = [Bag(parent=u) for u, roles in World.roles.items() if filters['role'] in roles]
        elif doctype == 'User':
            rows = [Bag(name=u, enabled=1 if enabled(u) else 0,
                        user_type=World.users.get(u, (True, 'System User'))[1]) for u in filters['name'][1]]
            rows = [r for r in rows if matches(r, {k: v for k, v in filters.items() if k != 'name'})]
        elif doctype == 'Field Site Boundary Token':
            rows = [Bag(t) for t in World.tokens if matches(t, filters)]
        else:
            rows = []
        if fields and doctype != 'Field Site Boundary Point':  # the fields asked for, as Frappe answers
            rows = [Bag({k: r.get(k) for k in fields}) for r in rows]
        return [r[pluck] for r in rows] if pluck else rows
    f.get_all = get_all

    def get_list(doctype, filters=None, or_filters=None, fields=None, order_by=None, limit_page_length=None):
        World.listed.append((doctype, f.session.user, or_filters))
        assert doctype == 'Employee'
        text = or_filters[0][2].strip('%').replace('\\', '').lower()
        rows = [Bag(e) for e in World.employees if matches(e, filters) and
                (text in e['employee_name'].lower() or text in e['user_id'])]
        return rows[:limit_page_length]
    f.get_list = get_list

    def get_doc(doctype, name=None, for_update=False):
        if isinstance(doctype, dict):
            return Doc(doctype)
        if doctype == 'Field Site':
            return World.sites[name]
        if doctype == SESSION:
            return World.sessions[name]
        if doctype == TOKEN:
            return next(t for t in World.tokens if t.name == name)
        return World.zones[name]
    f.get_doc = get_doc
    utils = types.ModuleType('frappe.utils')
    utils.now_datetime = lambda: NOW
    utils.get_datetime = lambda value: value
    utils.add_to_date = lambda when, hours=0: when + timedelta(hours=hours)
    f.utils = utils
    return f, utils


def stand_ins(boundary):
    notices = types.ModuleType('erpnext_drive_integrations.notifications.service')
    notices.notify = lambda users, kind, doctype, name, **kw: World.notices.append((list(users), kind, doctype,
                                                                                     name, kw))
    notices.resolve = lambda doctype, name, state=None: World.closed.append((name, state))
    access = types.ModuleType('erpnext_drive_integrations.custom_hr.access')
    access.APPROVER = 'Field Attendance Approver'
    access.has_membership = lambda site, user, role, user_role: (
        user_role in World.roles.get(user, []) and
        any(matches(m, {'parent': site, 'user': user, 'team_role': role, 'enabled': 1}) for m in World.members))
    service = types.ModuleType('erpnext_drive_integrations.custom_hr.service')
    service.person_name = lambda user: {PM: 'Asha Rao', ENG: 'Ravi Kumar'}.get(user)

    def role_word(user, site=None, cache=None):
        World.caches.append(cache)
        # S4's service.role_word (P211) has its own tests; this stand-in gives the words S8's lists show, as S8's
        # own helper did before the S4-S9 join (site_zones.role_word now calls the service's).
        import frappe
        from erpnext_drive_integrations.custom_hr import app_start
        if not user or user in ('Guest', 'Administrator'):
            return None
        held = set(frappe.get_roles(user))
        mine = set(frappe.get_all('Field Site Member', filters={'parent': site, 'parenttype': 'Field Site', 'user': user,
                                                                'enabled': 1}, pluck='team_role')) if site else set()
        words = app_start.role_words(held, approver='Approver' in mine, engineer='Verifier' in mine,
                                     supervisor='Supervisor' in mine)
        return words[0] if words else None
    service.role_word = role_word
    # P172: the key-phone rule, as presence and admin_tools answer it (presence_rules runs for real).
    presence = types.ModuleType('erpnext_drive_integrations.custom_hr.presence')
    presence.request_device = lambda: World.device

    def refuse(code):
        frappe = sys.modules['frappe']
        frappe.local.response['code'] = code
        raise (frappe.AuthenticationError if code in ('away_today', 'key_suspended') else frappe.PermissionError)(code)

    def guard(action, *_, **__):
        World.guarded.append(action)
        if World.guard_code:
            refuse(World.guard_code)
        if World.device != 'phone':
            refuse('phone_only')
    presence.guard = guard
    admin_tools = types.ModuleType('erpnext_drive_integrations.custom_hr.admin_tools')
    admin_tools.require_phone = lambda: None if World.device == 'phone' else refuse('phone_only')
    out = [notices, access, service, presence, admin_tools]
    if boundary:
        stub = types.ModuleType('erpnext_drive_integrations.custom_hr.site_boundary_service')
        stub.points_for = lambda site: [(17.5, 78.5), (17.5, 78.502), (17.502, 78.502)] if site == 'OLD' else None
        out.append(stub)
    return out


class Faked(unittest.TestCase):
    keys = ('frappe', 'frappe.utils', 'erpnext_drive_integrations.notifications.service',
            'erpnext_drive_integrations.custom_hr.site_boundary_service', 'erpnext_drive_integrations.custom_hr.service',
            'erpnext_drive_integrations.custom_hr.access', 'erpnext_drive_integrations.custom_hr.site_zones',
            'erpnext_drive_integrations.custom_hr.presence', 'erpnext_drive_integrations.custom_hr.admin_tools')
    stub_boundary = True  # a stand-in for site_boundary_service; False runs the real one

    @classmethod
    def setUpClass(cls):
        cls.saved = {k: sys.modules.get(k) for k in cls.keys}
        cls.frappe, utils = fake_frappe()
        sys.modules.update({'frappe': cls.frappe, 'frappe.utils': utils})
        sys.modules.pop('erpnext_drive_integrations.custom_hr.site_zones', None)
        sys.modules.pop('erpnext_drive_integrations.custom_hr.site_boundary_service', None)
        for module in stand_ins(cls.stub_boundary):
            sys.modules[module.__name__] = module
        import importlib  # `from package import name` would take a module an earlier class left on the package
        cls.z = importlib.import_module('erpnext_drive_integrations.custom_hr.site_zones')
        cls.walk = importlib.import_module('erpnext_drive_integrations.custom_hr.site_boundary_service')

    @classmethod
    def tearDownClass(cls):
        for key, module in cls.saved.items():
            if module is None:
                sys.modules.pop(key, None)
            else:
                sys.modules[key] = module

    def setUp(self):
        for bag in (World.zones, World.sessions, World.users):
            bag.clear()
        for bag in (World.saved, World.notices, World.closed, World.members, World.tokens, World.employees,
                    World.listed, World.locked, World.activity, World.guarded, World.caches):
            bag.clear()
        World.device, World.guard_code = 'phone', None
        World.sites.clear()
        World.sites.update({'S1': Doc(name='S1', site_name='North works', latitude=17.44, longitude=78.40,
                                      outside_zones='review'),
                            'OLD': Doc(name='OLD', site_name='Old'), 'S2': Doc(name='S2', site_name='No point')})
        World.roles.clear()
        World.roles.update({ADMIN: ['System Manager'], PM: ['Field Attendance Approver'], ENG: ['Field Supervisor']})
        World.members.extend([dict(parent='S1', parenttype='Field Site', user=PM, team_role='Approver', enabled=1),
                              dict(parent='S1', parenttype='Field Site', user=ENG, team_role='Supervisor', enabled=1)])
        self.as_user(ADMIN)

    def as_user(self, user):
        self.frappe.session.user = user
        self.frappe.local.response = {}

    def refused(self, answer, code, status=409):
        self.assertEqual((answer.get('ok'), answer.get('code')), (False, code), answer)
        self.assertEqual(self.frappe.local.response.get('http_status_code'), status)


class Service(Faked):
    def test_a_site_saved_before_zones_keeps_refusing(self):
        self.assertEqual(self.z.site_settings('OLD'), {'zone_approver': 'project_manager', 'outside_zones': 'refuse',
                                                       'zone_max_distance_km': 30.0, 'drawn_needs_site_confirm': True})
        self.assertEqual(self.z.site_settings('S1')['outside_zones'], 'review', 'switched by the admin')
        self.assertEqual((domain.outside_setting(None), domain.outside_setting('')), ('refuse', 'refuse'))

    def test_only_the_admin_changes_the_settings_and_only_what_is_sent(self):
        self.as_user(PM)
        self.refused(self.z.zone_settings('S1', outside_zones='refuse', reason=WHY), 'not_allowed', 403)
        self.as_user(ADMIN)
        self.assertEqual(self.z.zone_settings('OLD', outside_zones='review', reason=WHY)['outside_zones'], 'review')
        self.assertEqual(self.z.site_settings('OLD')['zone_approver'], 'project_manager')
        answer = self.z.zone_settings('OLD', zone_max_distance_km='60', reason=WHY)
        self.assertEqual(answer['zone_max_distance_km'], 60.0)
        for bad in (dict(zone_approver='anyone'), dict(outside_zones='maybe'), dict(zone_max_distance_km=0.5),
                    dict(zone_max_distance_km=201), dict(zone_max_distance_km='far')):
            with self.subTest(bad=bad):
                self.refused(self.z.zone_settings('S1', **bad, reason=WHY), 'setting_invalid')
        self.refused(self.z.zone_settings('NOPE', outside_zones='refuse', reason=WHY), 'site_unknown')

    def test_a_zone_approved_at_once_tells_the_admins_without_names_or_numbers(self):
        self.as_user(PM)
        answer = self.z.propose_circle('S1', ' Camp ', 17.445, 78.4, 150, reason=WHY)
        self.assertEqual((answer['status'], answer['label']), ('Approved', 'Camp'))
        users, kind, doctype, name, extra = World.notices[0]
        self.assertEqual((users, kind, doctype, name), ([ADMIN], 'inform', ZONE, answer['zone']))
        self.assertNotRegex(extra['text'], r'\d|Camp|Asha|North', 'no names and no numbers')

    def test_where_the_admin_approves_a_project_manager_s_zone_waits_and_admins_are_told(self):
        World.sites['S1'].zone_approver = 'admin'
        World.roles.update({'old-admin@example.com': ['System Manager'], 'site-user@example.com': ['System Manager']})
        World.users.update({'old-admin@example.com': (False, 'System User'),
                            'site-user@example.com': (True, 'Website User')})
        self.as_user(PM)
        answer = self.z.propose_circle('S1', 'Camp', 17.445, 78.4, 150, reason=WHY)
        self.assertEqual(answer['status'], 'Proposed')
        users, kind, doctype, name, extra = World.notices[0]
        self.assertEqual((users, kind, doctype, name), ([ADMIN], 'decide', ZONE, answer['zone']),
                         'only enabled System Users among the admins')
        self.assertNotIn('text', extra, 'a decision carries no sentence, so no name and no number')
        self.assertEqual(self.z.zones_for('S1'), [], 'a proposed zone lets nobody in')
        self.refused(self.z.decide_zone(answer['zone'], 'approve', WHY), 'not_allowed')
        self.as_user(ADMIN)
        self.assertEqual(self.z.decide_zone(answer['zone'], 'approve', WHY)['status'], 'Approved')
        self.assertEqual(World.closed[-1], (answer['zone'], 'Approved'))
        self.refused(self.z.decide_zone(answer['zone'], 'reject', WHY), 'zone_not_open')
        self.assertEqual(self.z.zones_for('S1'), [{'center': (17.445, 78.4), 'radius_m': 150.0}])

    def test_who_may_add_and_decide(self):
        self.as_user(ENG)
        self.refused(self.z.propose_circle('S1', 'Camp', 17.445, 78.4, 150, reason=WHY), 'not_allowed')
        World.sites['S1'].zone_approver = 'admin'
        self.as_user(PM)
        zone = self.z.propose_circle('S1', 'Camp', 17.445, 78.4, 150, reason=WHY)['zone']
        self.refused(self.z.decide_zone(zone, 'approve', WHY), 'not_allowed')
        self.as_user(ADMIN)
        self.refused(self.z.decide_zone(zone, 'yes', WHY), 'decision_invalid')
        self.refused(self.z.decide_zone(zone, 'reject', 'x' * 1001), 'reason_needed')
        self.refused(self.z.decide_zone(zone, 'reject', ' ok '), 'reason_needed')
        self.assertEqual(self.z.decide_zone(zone, 'reject', 'wrong place')['status'], 'Rejected')
        self.refused(self.z.retire_zone(zone), 'zone_not_open')
        self.refused(self.z.decide_zone('Z99', 'approve', WHY), 'zone_unknown')
        self.refused(self.z.retire_zone('Z99'), 'zone_unknown')

    # ---------- P172: zone decisions follow the key-phone rule (owner review on #319) ----------
    def test_a_computer_session_cannot_approve_retire_or_change_settings(self):
        World.sites['S1'].zone_approver = 'admin'
        self.as_user(PM)
        zone = self.z.propose_circle('S1', 'Camp', 17.445, 78.4, 150, reason=WHY)['zone']
        self.as_user(ADMIN)
        World.device = 'qr'
        for call in (lambda: self.z.decide_zone(zone, 'approve', WHY), lambda: self.z.retire_zone(zone, WHY),
                     lambda: self.z.zone_settings('S1', outside_zones='refuse', reason=WHY)):
            with self.assertRaises(self.frappe.PermissionError):
                call()
            self.assertEqual(self.frappe.local.response.get('code'), 'phone_only')
            self.frappe.local.response = {}
        self.assertEqual((World.zones[zone].status, World.sites['S1'].outside_zones), ('Proposed', 'review'))
        self.assertEqual((World.activity, World.guarded), ([], ['approve'] * 3), 'the guard is asked first')

    def test_the_guard_s_refusals_stop_a_decision(self):
        World.sites['S1'].zone_approver = 'admin'
        self.as_user(PM)
        zone = self.z.propose_circle('S1', 'Camp', 17.445, 78.4, 150, reason=WHY)['zone']
        self.as_user(ADMIN)
        World.guard_code = 'no_check_in'
        with self.assertRaises(self.frappe.PermissionError):
            self.z.decide_zone(zone, 'approve', WHY)
        self.assertEqual((self.frappe.local.response.get('code'), World.zones[zone].status),
                         ('no_check_in', 'Proposed'))

    def test_a_key_phone_session_with_a_reason_approves_retires_and_changes_settings(self):
        World.sites['S1'].zone_approver = 'admin'
        self.as_user(PM)
        zone = self.z.propose_circle('S1', 'Camp', 17.445, 78.4, 150, reason=WHY)['zone']
        self.as_user(ADMIN)
        self.refused(self.z.decide_zone(zone, 'approve'), 'reason_needed')
        self.refused(self.z.retire_zone(zone, '\u200b' * 5), 'reason_needed')
        self.refused(self.z.zone_settings('S1', outside_zones='refuse'), 'reason_needed')
        self.assertEqual((World.zones[zone].status, World.activity), ('Proposed', []))
        self.assertEqual(self.z.decide_zone(zone, 'approve', remarks=WHY)['status'], 'Approved', 'remarks: the reason')
        self.assertEqual(World.zones[zone].decision_remarks, WHY)
        self.assertEqual(self.z.retire_zone(zone, reason='Camp moved')['status'], 'Retired')
        self.assertEqual(self.z.zone_settings('S1', outside_zones='refuse', reason=WHY)['outside_zones'], 'refuse')
        self.assertEqual([(a.subject, a.user) for a in World.activity],
                         [(f'site-zone: {zone} approved', ADMIN), (f'site-zone: {zone} retired', ADMIN),
                          ('site-zone: S1 settings outside_zones=refuse', ADMIN)])
        self.assertIn('Camp moved', World.activity[1].content)

    def test_add_zone_from_a_computer_or_without_a_reason_stays_proposed(self):
        self.as_user(PM)
        World.device = 'qr'
        answer = self.z.propose_circle('S1', 'Camp', 17.445, 78.4, 150, reason=WHY)
        self.assertEqual(answer['status'], 'Proposed', 'proposing from a computer still works')
        self.assertEqual((World.guarded, self.frappe.local.response.get('code')), ([], None))
        World.device = 'phone'
        self.assertEqual(self.z.propose_circle('S1', 'Plant', 17.441, 78.4, 150)['status'], 'Proposed', 'no reason')
        World.guard_code = 'no_check_in'
        self.frappe.local.response = {}
        self.assertEqual(self.z.propose_circle('S1', 'Gate', 17.442, 78.4, 150, reason=WHY)['status'], 'Proposed')
        self.assertNotIn('code', self.frappe.local.response, 'the guard\'s refusal is no answer here')
        World.guard_code = None
        answer = self.z.propose_circle('S1', 'Yard', 17.443, 78.4, 150, reason=WHY)
        self.assertEqual(answer['status'], 'Approved', 'the key phone, a reason, and the guard passed')
        self.assertEqual([a.subject for a in World.activity], [f'site-zone: {answer["zone"]} approved at once'])
        self.assertEqual([n[1] for n in World.notices], ['decide'] * 3 + ['inform'])

    def test_add_zone_by_someone_away_or_suspended_is_refused_and_nothing_is_kept(self):
        self.as_user(PM)
        for code in ('away_today', 'key_suspended'):
            World.guard_code = code
            self.frappe.local.response = {}
            with self.subTest(code=code), self.assertRaises(self.frappe.AuthenticationError):
                self.z.propose_circle('S1', 'Camp', 17.445, 78.4, 150, reason=WHY)
            self.assertEqual((self.frappe.local.response.get('code'), World.zones, World.activity, World.notices),
                             (code, {}, [], []))

    def test_a_zone_far_from_the_site_is_refused(self):
        self.refused(self.z.propose_circle('S1', 'Far', 17.90, 78.4, 150, reason=WHY), 'zone_too_far')  # about 51 km
        World.sites['S1'].zone_max_distance_km = 60
        self.assertEqual(self.z.propose_circle('S1', 'Far', 17.90, 78.4, 150, reason=WHY)['status'], 'Approved')
        self.refused(self.z.propose_circle('S2', 'Camp', 17.445, 78.4, 150, reason=WHY), 'site_point_missing')

    def test_labels_and_the_zone_limit(self):
        self.z.propose_circle('S1', 'Camp', 17.445, 78.4, 150, reason=WHY)
        self.refused(self.z.propose_circle('S1', 'camp', 17.446, 78.4, 150, reason=WHY), 'zone_label_taken')
        self.refused(self.z.propose_circle('S1', '  ', 17.446, 78.4, 150, reason=WHY), 'zone_label_invalid')
        self.refused(self.z.propose_circle('S1', 'x' * 61, 17.446, 78.4, 150, reason=WHY), 'zone_label_invalid')
        self.refused(self.z.propose_circle('S1', 'Tiny', 17.446, 78.4, 2, reason=WHY), 'area_too_small')
        self.frappe.conf['custom_hr_boundary'] = {'max_zones': 1}
        try:
            self.refused(self.z.propose_circle('S1', 'Portal', 17.446, 78.4, 150, reason=WHY), 'zone_limit_reached')
        finally:
            self.frappe.conf.pop('custom_hr_boundary')

    def test_a_retired_zone_lets_nobody_in_and_frees_its_name(self):
        zone = self.z.propose_circle('S1', 'Camp', 17.445, 78.4, 150, reason=WHY)['zone']
        self.assertEqual(self.z.retire_zone(zone, 'moved')['status'], 'Retired')
        self.assertEqual(self.z.zones_for('S1'), [])
        self.assertEqual(self.z.propose_circle('S1', 'Camp', 17.446, 78.4, 150, reason=WHY)['status'], 'Approved')

    def test_a_walked_zone_and_the_old_boundary_both_count(self):
        self.as_user(ENG)  # an invited walker: the zone waits for the project manager
        zone = self.z.add_zone('OLD', 'Portal', ENG, 'Polygon',
                               points=[(17.6, 78.6, 5), (17.6, 78.602, 5), (17.602, 78.602, 5)], area=40000)
        self.assertEqual(zone.status, 'Proposed')
        self.assertEqual(self.z.zones_for('OLD'), [{'points': [(17.5, 78.5), (17.5, 78.502), (17.502, 78.502)]}])
        self.as_user(ADMIN)
        self.z.decide_zone(zone.name, 'approve', WHY)
        self.assertEqual(len(self.z.zones_for('OLD')), 2, 'the walked boundary is one approved zone among them')

    def test_a_polygon_of_fewer_than_three_points_lets_nobody_in(self):
        zone = Doc(doctype=ZONE, site='S1', zone_label='Line', shape='Polygon', status='Approved',
                   points=[Bag(latitude=17.44, longitude=78.4), Bag(latitude=17.441, longitude=78.4)])
        zone.flags.field_service = True
        zone.insert()
        self.assertEqual(self.z.zones_for('S1'), [])

    def test_the_zone_list_carries_names_and_role_words(self):
        self.as_user(PM)
        self.z.propose_circle('S1', 'Camp', 17.445, 78.4, 150, reason=WHY)
        answer = self.z.zones('S1')
        row = answer['zones'][0]
        self.assertEqual((row['proposed_by_name'], row['proposed_by_role_word']), ('Asha Rao', 'Project Manager'))
        self.assertTrue(answer['may_decide'])
        self.assertEqual((answer['outside_zones'], answer['zone_max_distance_km']), ('review', 30.0))
        self.as_user(OTHER)
        self.refused(self.z.zones('S1'), 'not_allowed', 403)
        self.refused(self.z.zones('NOPE'), 'site_unknown')

    def test_open_invitations_for_the_admin_only(self):
        World.tokens.extend([
            dict(name='T1', site='S1', issued_to=ENG, issued_by=ADMIN, status='Issued',
                 expires_at=NOW + timedelta(hours=3), token_hash='h1'),
            dict(name='T2', site='S1', issued_to=PM, issued_by=ADMIN, status='Issued',
                 expires_at=NOW - timedelta(hours=1)),
            dict(name='T3', site='S1', issued_to=PM, issued_by=ADMIN, status='Used',
                 expires_at=NOW + timedelta(hours=1))])
        rows = self.z.invitations()['invitations']
        self.assertEqual([r['name'] for r in rows], ['T1'])
        self.assertEqual((rows[0]['issued_to_name'], rows[0]['issued_to_role_word'], rows[0]['site_label']),
                         ('Ravi Kumar', 'Supervisor', 'North works'))
        self.assertNotIn('token_hash', rows[0])
        self.assertEqual(len(World.caches), 2)
        self.assertIsNotNone(World.caches[0])
        self.assertIs(World.caches[0], World.caches[1], 'one cache for the whole list')
        self.as_user(PM)
        self.refused(self.z.invitations(), 'not_allowed', 403)

    def test_people_search_as_the_signed_in_admin_through_erpnext_permissions(self):
        World.employees.extend([
            dict(user_id=ENG, employee_name='Ravi Kumar', status='Active', department='Tunnels'),
            dict(user_id='disabled@example.com', employee_name='Ravi Old', status='Active'),
            dict(user_id=PM, employee_name='Asha Rao', status='Left')])
        answer = self.z.people('ravi', site='S1')
        self.assertEqual(answer, {'ok': True, 'more': False,
                                  'people': [{'user': ENG, 'name': 'Ravi Kumar', 'role_word': 'Supervisor',
                                              'department': 'Tunnels'}]})
        self.assertEqual(World.listed[0][:2], ('Employee', ADMIN), 'frappe.get_list: the caller’s own permissions')
        self.refused(self.z.people(' r '), 'query_too_short')
        self.as_user(PM)
        self.refused(self.z.people('ravi'), 'not_allowed', 403)

    def test_people_search_escapes_wildcards_and_counts_more_after_disabled_ones(self):
        self.z.people('a_b%')
        self.assertEqual(World.listed[-1][2][0][2], '%a\\_b\\%%', 'matched as themselves')
        World.employees.extend(dict(user_id=f'p{i}@example.com', employee_name=f'Kiran {i:02d}', status='Active')
                               for i in range(20))
        World.users.update({f'off{i}@example.com': (False, 'System User') for i in range(5)})
        World.employees.extend(dict(user_id=f'off{i}@example.com', employee_name=f'Kiran Off {i}', status='Active')
                               for i in range(5))
        answer = self.z.people('kiran')
        self.assertEqual((len(answer['people']), answer['more']), (20, False), 'the disabled ones are not "more"')
        World.employees.append(dict(user_id='p20@example.com', employee_name='Kiran 20', status='Active'))
        self.assertTrue(self.z.people('kiran')['more'])


def square(lat, lon, side=0.002):
    return [dict(latitude=a, longitude=b, accuracy_m=5.0, device_captured_at=f'2026-12-10T09:0{i}:00Z')
            for i, (a, b) in enumerate([(lat, lon), (lat, lon + side), (lat + side, lon + side), (lat + side, lon)])]


class Walk(Faked):
    """site_boundary_service.start with `zone` and its close, run for real on the faked records (the signature check
    is P177's, tested in tests/test_site_boundary.py, and passes here)."""
    stub_boundary = False

    def setUp(self):
        super().setUp()
        w = self.walk
        saved = (w.phone_key_spki, w.site_boundary.verify_recording, w.site_boundary.matches_signed)
        w.phone_key_spki = lambda user: 'key'
        w.site_boundary.verify_recording = lambda spki, signed, sig, context=None: {'points': []}
        w.site_boundary.matches_signed = lambda *a: None

        def restore():
            w.phone_key_spki, w.site_boundary.verify_recording, w.site_boundary.matches_signed = saved
        self.addCleanup(restore)

    def walked(self, label, lat=17.445, lon=78.40):
        started = self.walk.start('S1', zone=label)
        self.assertTrue(started['ok'], started)
        self.assertEqual(World.sessions[started['session']].zone_label, label.strip())
        self.walk.add_points(started['session'], square(lat, lon))
        return started['session']

    def close(self, session, **more):
        self.frappe.local.response = {}
        return self.walk.close(session, signed='s', signature='g', **{'reason': WHY, **more})

    def test_a_zone_walk_becomes_a_zone_and_leaves_the_boundary(self):
        session = self.walked('Portal ')
        answer = self.close(session)
        self.assertEqual((answer['ok'], answer['zone_status']), (True, 'Approved'), answer)
        self.assertEqual(World.sessions[session].status, 'Accepted')
        zone = World.zones[answer['zone']]
        self.assertEqual((zone.zone_label, zone.shape, len(zone.points), zone.session),
                         ('Portal', 'Polygon', 4, session))
        self.assertEqual(len(self.z.zones_for('S1')), 1, 'the new zone, and no boundary was written')

    def test_a_zone_walk_without_a_reason_waits(self):
        session = self.walked('Portal')
        self.frappe.local.response = {}
        answer = self.walk.close(session, signed='s', signature='g')
        self.assertEqual((answer['ok'], answer['zone_status']), (True, 'Proposed'), answer)

    def test_a_resent_invitation_is_refused_while_one_is_open(self):
        first = self.walk.issue_token('S1', ENG)
        self.assertTrue(first['ok'], first)
        self.frappe.local.response = {}
        again = self.walk.issue_token('S1', ENG)
        self.refused(again, 'token_already_open')
        self.assertEqual((again['name'], again['expires_at']), (first['name'], first['expires_at']))
        self.assertNotIn('token', again, 'the token is shown once only')
        self.assertEqual(len(World.tokens), 1)
        self.assertEqual(World.locked, [(TOKEN, True)] * 2, 'a locking read of the open invitations')
        self.assertTrue(self.walk.issue_token('S1', PM)['ok'], 'another person')
        World.sites['S3'] = Doc(name='S3', site_name='Third')
        self.assertTrue(self.walk.issue_token('S3', ENG)['ok'], 'another site')
        World.tokens[0].expires_at = NOW - timedelta(minutes=1)
        self.assertTrue(self.walk.issue_token('S1', ENG)['ok'], 'after the open one expired')
        World.tokens[-1].status = 'Cancelled'
        self.assertTrue(self.walk.issue_token('S1', ENG)['ok'], 'after it was cancelled')

    def test_a_zone_walked_under_an_invitation_uses_it_up(self):
        raw = self.walk.issue_token('S1', ENG)['token']
        self.as_user(ENG)
        started = self.walk.start('S1', token=raw, zone='Portal')
        self.assertTrue(started['ok'], started)
        self.walk.add_points(started['session'], square(17.445, 78.40))
        answer = self.close(started['session'])
        self.assertTrue(answer['ok'], answer)
        self.assertEqual((World.tokens[0].status, World.tokens[0].used_session), ('Used', started['session']))
        self.assertIn((World.tokens[0].name, None), World.closed, 'its Inbox item is closed')
        self.frappe.local.response = {}
        self.refused(self.walk.start('S1', token=raw, zone='Gate'), 'token_used')

    def test_a_refused_zone_walk_keeps_its_invitation_open(self):
        raw = self.walk.issue_token('S1', ENG)['token']
        self.as_user(ENG)
        started = self.walk.start('S1', token=raw, zone='Far')
        self.assertTrue(started['ok'], started)
        self.walk.add_points(started['session'], square(17.90, 78.40))
        self.refused(self.close(started['session']), 'zone_too_far')
        self.assertEqual((World.tokens[0].status, World.tokens[0].used_session), ('Issued', None),
                         'only an accepted zone uses the invitation up')
        self.assertEqual(World.closed, [], 'its Inbox item stays')

    def test_the_name_and_count_checks_are_locking_reads(self):
        self.z.propose_circle('S1', 'Camp', 17.445, 78.4, 150, reason=WHY)
        session = self.walked('Portal')
        World.locked.clear()
        self.assertTrue(self.close(session)['ok'])
        self.assertEqual(World.locked, [(ZONE, True)], 'close reads the zones with FOR UPDATE')
        source = (HR / 'site_zones.py').read_text(encoding='utf-8')
        self.assertNotIn('get_all(ZONE, filters={\'site\': site, \'status\': [\'in\', LIVE]}', source)

    def test_start_checks_the_name(self):
        self.z.propose_circle('S1', 'Portal', 17.445, 78.4, 150, reason=WHY)
        self.frappe.local.response = {}
        self.refused(self.walk.start('S1', zone='portal'), 'zone_label_taken')
        self.refused(self.walk.start('S1', zone='x' * 61), 'zone_label_invalid')
        self.assertEqual(World.sessions, {})

    def test_a_name_taken_meanwhile_keeps_the_walk_open_for_a_new_name(self):
        session = self.walked('Portal')
        self.z.propose_circle('S1', 'Portal', 17.445, 78.4, 150, reason=WHY)
        answer = self.close(session)
        self.refused(answer, 'zone_label_taken')
        self.assertIs(answer.get('walk_open'), True)
        self.assertEqual((World.sessions[session].status, len(World.sessions[session].points)), ('Open', 4),
                         'the walk is not lost')
        self.frappe.conf['custom_hr_boundary'] = {'max_zones': 1}
        try:
            answer = self.close(session, zone='Portal 2')
            self.refused(answer, 'zone_limit_reached')
            self.assertIs(answer.get('walk_open'), True)
        finally:
            self.frappe.conf.pop('custom_hr_boundary')
        answer = self.close(session, zone='Portal 2')
        self.assertEqual((answer['ok'], World.zones[answer['zone']].zone_label), (True, 'Portal 2'))

    def test_a_walked_zone_far_from_the_site_is_refused(self):
        session = self.walked('Far', lat=17.90)
        self.refused(self.close(session), 'zone_too_far')
        self.assertEqual((World.sessions[session].status, World.zones), ('Refused', {}))


# ---------- P298: a zone drawn on the map, and its confirmation on site ----------

def _b64url(raw):
    import base64
    return base64.urlsafe_b64encode(raw).decode().rstrip('=')


def corners(lat=17.445, lon=78.40, side=0.002):
    return [dict(latitude=a, longitude=b) for a, b in [(lat, lon), (lat, lon + side), (lat + side, lon + side),
                                                        (lat + side, lon)]]


class Drawn(Faked):
    """site_zones.propose_drawn, the check-in and corner-walk confirmations, and `drawn_needs_site_confirm`, run for
    real with the real request log (tests/request_log_site.py) and a real P-256 phone key."""
    stub_boundary = False

    def setUp(self):
        super().setUp()
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        import base64
        spec = importlib.util.spec_from_file_location('request_log_site', pathlib.Path(__file__).with_name(
            'request_log_site.py'))
        request_log_site = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(request_log_site)
        self.key = ec.generate_private_key(ec.SECP256R1())
        spki = base64.b64encode(self.key.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)).decode()
        saved = self.walk.phone_key_spki
        self.walk.phone_key_spki = lambda user: spki
        self.addCleanup(lambda: setattr(self.walk, 'phone_key_spki', saved))
        self.log = request_log_site.RealLog(self.frappe).start()
        self.addCleanup(self.log.stop)
        self.frappe.db.savepoint, self.frappe.db.rollback = self.log.savepoint, self.log.rollback
        self.n = 0
        from erpnext_drive_integrations.custom_hr import app_settings
        self.largest, self.logged = 200_000, []  # Phone App Settings `drawn_max_area_m2`; the Error Log
        patch = mock.patch.object(app_settings, 'value', lambda key: {'drawn_max_area_m2': self.largest}[key])
        patch.start()
        self.addCleanup(patch.stop)
        patch = mock.patch.object(self.frappe, 'log_error', lambda **k: self.logged.append(k.get('title')))
        patch.start()
        self.addCleanup(patch.stop)
        self.cached = {}
        patch = mock.patch.object(self.frappe, 'cache', types.SimpleNamespace(
            get_value=self.cached.get, set_value=lambda key, value, expires_in_sec: self.cached.update({key: value}),
            delete_value=self.cached.pop), create=True)
        patch.start()
        self.addCleanup(patch.stop)

    def sign(self, payload, context=b'unformat-drawn-zone-v1'):
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import ec
        raw = json.dumps(payload).encode()
        return _b64url(raw), _b64url(self.key.sign(context + b'\n' + raw, ec.ECDSA(hashes.SHA256())))

    def draw(self, label='Plant', points=None, request_id=None, signed_points=None, payload=None, **more):
        points = corners() if points is None else points
        if request_id is None:
            self.n += 1
            request_id = f'draw-request-{self.n:08d}'
        body = payload or {'user': self.frappe.session.user, 'site': 'S1', 'label': label, 'request_id': request_id,
                           'points': [[i, p['latitude'], p['longitude']]
                                      for i, p in enumerate(signed_points or points, start=1)]}
        signed, signature = self.sign(body)
        self.log.response.clear()
        self.frappe.local.response = self.log.response  # one response per request, as in Frappe
        return self.z.propose_drawn('S1', label, json.dumps(points), signed=signed, signature=signature,
                                    request_id=request_id, **more)

    def test_a_drawn_zone_starts_unconfirmed_and_lets_nobody_in_until_confirmed(self):
        answer = self.draw(reason=WHY)
        self.assertEqual((answer['ok'], answer['status'], answer['source'], answer['site_confirmed'],
                          answer['needs_site_confirm'], answer['counts']),
                         (True, 'Approved', 'drawn', False, True, False), answer)
        zone = World.zones[answer['zone']]
        self.assertEqual((zone.shape, len(zone.points), zone.points[0].accuracy_m), ('Polygon', 4, None))
        self.assertEqual(self.z.zones_for('S1'), [], 'approved, but not yet confirmed on site')
        row = self.z.zones('S1')['zones'][0]
        self.assertEqual((row['source'], row['site_confirmed'], row['needs_site_confirm'], row['counts']),
                         ('drawn', False, True, False))
        self.assertTrue(self.z.zones('S1')['drawn_needs_site_confirm'])
        self.assertTrue(self.z.zone_settings('S1', drawn_needs_site_confirm='0', reason=WHY)['ok'])
        self.assertEqual(len(self.z.zones_for('S1')), 1, 'the admin may let drawn zones count unconfirmed')
        self.assertTrue(self.z.zones('S1')['zones'][0]['counts'])
        self.refused(self.z.zone_settings('S1', drawn_needs_site_confirm='maybe', reason=WHY), 'setting_invalid')

    def test_walked_and_circle_zones_are_unchanged(self):
        circle = self.z.propose_circle('S1', 'Camp', 17.445, 78.4, 150, reason=WHY)
        row = self.z.zones('S1')['zones'][0]
        self.assertEqual((row['source'], row['site_confirmed'], row['counts']), ('circle', None, True))
        World.zones[circle['zone']].source = None  # a zone from before P298
        self.assertEqual(self.z.state(World.zones[circle['zone']], self.z.site_settings('S1'))['source'], 'circle')
        self.assertEqual(len(self.z.zones_for('S1')), 1)

    def test_only_the_admin_or_an_invited_person_draws_and_the_invitation_is_used_up(self):
        self.as_user(PM)
        self.refused(self.draw(), 'not_allowed')
        self.as_user(ADMIN)
        raw = self.walk.issue_token('S1', ENG)['token']
        self.as_user(ENG)
        answer = self.draw()
        self.assertEqual((answer['ok'], answer['status']), (True, 'Proposed'), answer)
        self.assertEqual(World.tokens[0].status, 'Used')
        self.assertEqual(World.notices[-1][1], 'decide', 'the site\'s zone approver is asked')
        self.refused(self.draw('Gate', points=corners(17.441), token=raw), 'token_used')

    def test_the_walk_s_shape_checks_apply_and_a_refusal_keeps_nothing(self):
        bow = [dict(latitude=17.445, longitude=78.40), dict(latitude=17.447, longitude=78.402),
               dict(latitude=17.445, longitude=78.402), dict(latitude=17.447, longitude=78.40)]
        for points, code in ((corners()[:2], 'too_few_points'), (bow, 'boundary_crosses'),
                             (corners(side=0.00005), 'area_too_small'), (corners(lat=17.90), 'zone_too_far'),
                             ([dict(latitude='x', longitude=1)], 'point_invalid')):
            with self.subTest(code=code):
                self.refused(self.draw(points=points), code)
        for bad in ('not json', '[' * 1_000_000):  # the second is nested too deep to read
            self.refused(self.z.propose_drawn('S1', 'P', bad, signed='s', signature='g',
                                              request_id='draw-request-bad-json'), 'points_invalid')
        from erpnext_drive_integrations.custom_hr import request_log
        with mock.patch.object(request_log, 'once') as once:  # not a list: refused before the request log
            self.refused(self.z.propose_drawn('S1', 'P', json.dumps({'latitude': 17.4}), signed='s', signature='g',
                                              request_id='draw-request-not-list'), 'points_invalid')
        once.assert_not_called()
        self.assertEqual((World.zones, self.log.rows), ({}, {}), 'no zone, and no request ID kept')

    def test_a_list_over_the_corner_cap_is_refused_before_any_corner_is_read(self):
        # The owner's review of a815beaf: no corner is read and nothing is fingerprinted for the request log.
        over = [dict(latitude='x', longitude=1)] * (self.z.values()['max_points'] + 1)
        from erpnext_drive_integrations.custom_hr import request_log, site_boundary
        with mock.patch.object(site_boundary, 'drawn_point') as read, mock.patch.object(request_log, 'once') as once:
            self.refused(self.draw(points=over), 'too_many_points')
        read.assert_not_called()
        once.assert_not_called()
        self.assertEqual((World.zones, self.log.rows), ({}, {}))

    def test_the_drawing_must_be_signed_by_the_phone_key_as_sent(self):
        self.refused(self.z.propose_drawn('S1', 'Plant', corners(), request_id='draw-request-unsigned'),
                     'signature_needed')
        self.refused(self.draw(signed_points=corners(lat=17.4451)), 'signature_mismatch')
        self.refused(self.draw(payload={'user': ADMIN, 'site': 'S1', 'label': 'Plant', 'request_id': 'another-one-1234',
                                        'points': [[i, p['latitude'], p['longitude']]
                                                   for i, p in enumerate(corners(), 1)]}), 'signature_mismatch')
        walk_signed = self.sign({'user': ADMIN}, context=b'unformat-boundary-v1')
        self.frappe.local.response = {}
        self.refused(self.z.propose_drawn('S1', 'Plant', corners(), signed=walk_signed[0], signature=walk_signed[1],
                                          request_id='draw-request-walksig'), 'signature_invalid')
        self.assertEqual(World.zones, {})

    def test_a_resend_with_the_same_request_id_makes_one_zone(self):
        first = self.draw(request_id='draw-request-same-1')
        again = self.draw(request_id='draw-request-same-1')
        self.assertEqual((again['zone'], again.get('repeated')), (first['zone'], True))
        self.assertEqual(len(World.zones), 1)
        with self.assertRaises(Exception):
            self.draw('Other', points=corners(17.441), request_id='draw-request-same-1')
        self.assertEqual(self.log.response.get('code'), 'request_id_mismatch')
        self.frappe.local.response = {}
        self.refused(self.z.propose_drawn('S1', 'Plant', corners()), 'request_id_needed')

    def test_the_tracking_header_must_be_the_drawing_s_request_id(self):
        # The Opus review of fd78b039 (1): the phone sends the drawing's request ID as X-Request-ID; another one is refused.
        header = {'X-Request-ID': 'draw-request-other-header'}
        from erpnext_drive_integrations.custom_hr import request_log
        patch = mock.patch.object(request_log, '_header', lambda: header['X-Request-ID'])
        patch.start()
        self.addCleanup(patch.stop)
        with self.assertRaises(Exception):
            self.draw(request_id='draw-request-header-1')
        self.assertEqual(self.log.response.get('code'), 'request_id_mismatch')
        self.assertEqual(World.zones, {})
        self.frappe.local.response = {}
        header['X-Request-ID'] = 'draw-request-header-1'
        self.assertTrue(self.draw(request_id='draw-request-header-1')['ok'])
        self.assertEqual(len(World.zones), 1)

    def test_a_check_in_inside_by_the_drawer_or_the_pm_confirms(self):
        zone = self.draw(reason=WHY)['zone']
        inside = (17.446, 78.401)
        self.assertEqual(self.z.confirm_by_check_in('S1', ENG, *inside, 5, 'FAE-1'), [], 'not the drawer, not a PM')
        self.assertEqual(self.z.confirm_by_check_in('S1', PM, 17.43, 78.40, 5, 'FAE-1'), [], 'outside')
        self.assertEqual(self.z.confirm_by_check_in('S1', PM, *inside, 40, 'FAE-1'), [], 'not accurate enough')
        self.assertEqual(self.z.confirm_by_check_in('S1', PM, None, None, None, 'FAE-1'), [], 'no location')
        self.assertEqual(self.z.confirm_by_check_in('S1', PM, *inside, 5, 'FAE-1'), [zone])
        doc = World.zones[zone]
        self.assertEqual((doc.site_confirmed, doc.confirmed_by, doc.confirmed_how, doc.confirmed_entry),
                         (1, PM, 'check_in', 'FAE-1'))
        self.assertEqual(len(self.z.zones_for('S1')), 1, 'now it counts')
        self.assertEqual(self.z.confirm_by_check_in('S1', ADMIN, *inside, 5, 'FAE-1'), [], 'confirmed once')

    def test_a_rejected_check_in_takes_its_confirmation_back(self):
        # Owner, 22 December 2026 (question 2 of #476).
        zone, inside = self.draw(reason=WHY)['zone'], (17.446, 78.401)
        self.z.confirm_by_check_in('S1', PM, *inside, 5, 'FAE-1')
        self.assertEqual(self.z.unconfirm_rejected('FAE-2', ADMIN), [], 'another check-in')
        self.assertEqual(len(self.z.zones_for('S1')), 1)
        self.assertEqual(self.z.unconfirm_rejected('FAE-1', ADMIN), [zone])
        doc = World.zones[zone]
        self.assertEqual((doc.site_confirmed, doc.confirmed_by, doc.confirmed_on, doc.confirmed_how,
                          doc.confirmed_entry, doc.status), (0, None, None, None, None, 'Approved'))
        self.assertEqual(self.z.zones_for('S1'), [], 'it lets nobody in until it is confirmed again')
        row = self.z.zones('S1')['zones'][0]
        self.assertEqual((row['site_confirmed'], row['needs_site_confirm'], row['counts']), (False, True, False))
        self.assertIn('not confirmed on site any more', World.activity[-1].subject)
        self.assertEqual(self.z.unconfirm_rejected('FAE-1', ADMIN), [], 'a repeat changes nothing')
        self.assertEqual(self.z.confirm_by_check_in('S1', PM, *inside, 5, 'FAE-3'), [zone], 'confirmed again')
        self.assertEqual(len(self.z.zones_for('S1')), 1)

    def test_a_zone_confirmed_by_a_walk_or_out_of_use_stays_when_a_check_in_is_rejected(self):
        zone, inside = self.draw(reason=WHY)['zone'], (17.446, 78.401)
        self.z.confirm_by_check_in('S1', PM, *inside, 5, 'FAE-1')
        self.z.unconfirm_rejected('FAE-1', ADMIN)
        kept = [(p['latitude'], p['longitude'], 5.0) for p in square(17.4452, 78.4001)]
        self.z.confirm_by_walk('S1', zone, ENG, kept, 1000.0, 'SESS-1')
        self.assertEqual(self.z.unconfirm_rejected('FAE-1', ADMIN), [])
        self.assertEqual((World.zones[zone].site_confirmed, World.zones[zone].confirmed_how), (1, 'walk'))
        old = self.draw(label='Yard')['zone']
        self.z.confirm_by_check_in('S1', PM, *inside, 5, 'FAE-4')
        World.zones[old].status = 'Retired'
        self.assertEqual(self.z.unconfirm_rejected('FAE-4', ADMIN), [], 'history is left as it was')

    def test_a_second_good_check_in_does_not_keep_the_zone_confirmed(self):
        # The agreed rule (owner and MD, 22 December 2026): Monday's check-in confirmed the zone, Tuesday's was good too;
        # Monday's is rejected: back to not confirmed, always, and no other check-in is read or locked.
        zone, inside = self.draw(reason=WHY)['zone'], (17.446, 78.401)
        self.z.confirm_by_check_in('S1', PM, *inside, 5, 'MON')
        self.assertEqual(self.z.confirm_by_check_in('S1', ADMIN, *inside, 5, 'TUE'), [], 'the drawer, inside, the day after')

        def no_entry(real):
            def call(doctype, *a, **k):
                self.assertNotEqual(doctype, 'Field Attendance Entry', 'a check-in is read')
                return real(doctype, *a, **k)
            return call
        with mock.patch.object(self.frappe, 'get_all', no_entry(self.frappe.get_all)), \
                mock.patch.object(self.frappe.db, 'get_value', no_entry(self.frappe.db.get_value)):
            self.assertEqual(self.z.unconfirm_rejected('MON', ADMIN), [zone])
        doc = World.zones[zone]
        self.assertEqual((doc.site_confirmed, doc.confirmed_entry, self.z.zones_for('S1')), (0, None, []))
        self.assertEqual(self.z.confirm_by_check_in('S1', ADMIN, *inside, 5, 'WED'), [zone], 'a later one confirms it')

    def test_a_drawn_zone_has_its_own_largest_area(self):
        # Owner and MD, 22 December 2026 (question 1 of #476): the admin's drawn_max_area_m2; walks keep max_area_m2.
        large = corners(side=0.005)  # about 550 m by 530 m, 29 hectares
        answer = self.draw(points=large)
        self.refused(answer, 'area_too_large')
        self.assertEqual((answer['message'], answer['max_area_m2']), (
            'This drawing is larger than 20 hectares, the most that may be drawn on the map. Draw a smaller one, or walk '
            'the edge instead.', 200_000))
        with self.assertRaises(RuleError) as walk:
            site_boundary.validate([dict(p, accuracy_m=5) for p in large], {**self.z.values(), 'max_area_m2': 200_000})
        self.assertEqual(str(walk.exception), 'The boundary is larger than one site may be.', 'a walk keeps its words')
        self.assertEqual((World.zones, self.z.drawn_capability()['max_area_m2']), ({}, 200_000))
        walked = [dict(p, accuracy_m=5) for p in large]
        self.assertGreater(site_boundary.validate(walked, self.z.values())[1], 200_000, 'the same edge walked is taken')
        self.largest = 400_000
        self.assertEqual(self.z.drawn_capability()['max_area_m2'], 400_000, 'the phone checks the same limit')
        self.assertTrue(self.draw(points=large)['ok'])
        self.addCleanup(self.frappe.conf.pop, 'custom_hr_boundary', None)
        self.frappe.conf['custom_hr_boundary'] = {'max_area_m2': 100_000}
        self.assertEqual(self.z.drawn_capability()['max_area_m2'], 100_000, 'never above a walk\'s')

    def test_a_limit_that_cannot_be_used_switches_off_drawing_only(self):
        # The Opus recheck of b619f55e5 (M2, S3): never bootstrap, a walk or a circle.
        self.addCleanup(self.frappe.conf.pop, 'custom_hr_boundary', None)
        for largest, conf in ((5000, {}), ('20 ha', {}), (None, {}), (200_000, {'min_area_m2': 300_000}),
                              (200_000, {'margin_m': 'wide'})):
            with self.subTest(largest=largest, conf=conf):
                self.largest, self.frappe.conf['custom_hr_boundary'] = largest, conf
                self.logged.clear()
                self.cached.clear()
                for _ in range(3):  # every bootstrap asks
                    self.assertIsNone(self.z.drawn_capability())
                self.refused(self.draw(), 'drawing_off')
                self.assertEqual(self.logged, ['Drawing zones on the map is off: a limit cannot be used'], 'said once')
                self.assertEqual((World.zones, self.log.rows), ({}, {}))
        self.largest, self.frappe.conf['custom_hr_boundary'] = '20 ha', {}
        self.assertIsNone(self.z.drawn_capability())
        self.assertEqual(len(self.logged), 2, 'another cause is said too')
        self.largest = 200_000
        self.assertIsNotNone(self.z.drawn_capability())
        self.largest = '20 ha'
        self.assertIsNone(self.z.drawn_capability())
        self.assertEqual(len(self.logged), 3, 'corrected and broken again: said again')
        self.assertTrue(self.z.propose_circle('S1', 'Camp', 17.445, 78.4, 150, reason=WHY)['ok'])

    def test_the_phone_and_the_server_say_the_same_about_a_drawing_too_large(self):
        # Owner, 22 December 2026 (#476): the agreed sentences, word for word on both sides; the number by one list.
        core = ROOT / 'mobile-native/core/src'
        fence = (core / 'main/kotlin/com/example/erp/core/DrawnFence.kt').read_text(encoding='utf-8')
        self.assertIn('"' + site_boundary.DRAWN_TOO_LARGE.replace('{limit}', '${hectares(limitM2)}') + '"', fence)
        zones = (core / 'main/kotlin/com/example/erp/core/Zones.kt').read_text(encoding='utf-8')
        self.assertIn(f'"drawn_too_large" -> "{self.z.OVER_THE_LIMIT_NOW}"', zones)
        cases = re.findall(r'^ +([0-9_]+\.0) to "([^"]* hectares?)",$', (
            core / 'test/kotlin/com/example/erp/core/DrawnFenceTest.kt').read_text(encoding='utf-8'), re.M)
        self.assertGreaterEqual(len(cases), 8)
        for m2, words in cases:
            with self.subTest(m2=m2):
                self.assertEqual(site_boundary.hectares(float(m2)), words)

    def test_the_drawing_limit_left_in_the_site_config_is_ignored(self):
        # The Opus recheck of 426f821b1 (R2): it moved to Phone App Settings; an old key stops no check-in, said once.
        site_boundary._said_moved.cache_clear()
        with self.assertLogs(site_boundary.__name__, 'WARNING') as said:
            for _ in range(2):
                self.assertEqual(site_boundary.settings({'drawn_max_area_m2': 'x', 'margin_m': 40})['margin_m'], 40)
        self.assertEqual(len(said.output), 1)
        with self.assertRaises(RuleError):
            site_boundary.settings({'drawn_max_area': 1})

    def test_a_drawing_over_a_limit_lowered_since_is_not_approved(self):
        # The Opus recheck of b619f55e5 (S6): about 47,000 m² drawn, then the admin lowers the limit.
        zone = self.draw()['zone']
        self.largest = 20_000
        answer = self.z.decide_zone(zone, 'approve', WHY)
        self.refused(answer, 'drawn_too_large')
        self.assertEqual(answer['message'], 'This drawing is larger than the limit set now. Ask for a smaller one, or raise '
                                            'the limit in the settings.')
        self.assertEqual(World.zones[zone].status, 'Proposed')
        World.zones[zone].confirmed_how = 'walk'  # its walked corners replaced the drawn ones: a walk's limit
        self.assertEqual(self.z.decide_zone(zone, 'approve', WHY)['status'], 'Approved')
        second = self.draw('Yard', points=corners(17.441, side=0.001))['zone']
        self.largest = 10_000
        self.assertEqual(self.z.decide_zone(second, 'reject', WHY)['status'], 'Rejected', 'refusing it always works')

    def test_a_rejected_or_retired_drawn_zone_is_never_confirmed_and_a_proposed_one_never_counts(self):
        inside = (17.446, 78.401)
        proposed = self.draw()['zone']  # no reason: it waits for the approver
        self.assertEqual(self.z.confirm_by_check_in('S1', PM, *inside, 5, 'FAE-1'), [proposed])
        self.assertEqual(self.z.zones_for('S1'), [], 'confirmed on site but not approved: it does not count')
        for status in ('Rejected', 'Retired'):
            zone = self.draw(label=f'Yard {status}')['zone']
            World.zones[zone].status = status
            self.assertEqual(self.z.confirm_by_check_in('S1', PM, *inside, 5, 'FAE-1'), [], status)
            self.assertFalse(World.zones[zone].site_confirmed, status)

    def test_a_drawing_s_signature_never_closes_a_walk(self):
        zone = self.draw(reason=WHY)['zone']
        raw = self.walk.issue_token('S1', ENG)['token']
        self.as_user(ENG)
        started = self.walk.start('S1', token=raw, confirm=zone)
        walked = square(17.4452, 78.4001)
        self.walk.add_points(started['session'], walked)
        rows = [[i, p['latitude'], p['longitude'], p['accuracy_m'], p['device_captured_at']] for i, p in enumerate(walked, 1)]
        body = {'user': ENG, 'site': 'S1', 'session': started['session'], 'points': rows, 'closed_at': '2026-12-10 09:10:00'}
        signed, signature = self.sign(body)  # the drawing's first line
        self.refused(self.walk.close(started['session'], signed=signed, signature=signature), 'signature_invalid')
        signed, signature = self.sign(body, b'unformat-boundary-v1')
        self.assertTrue(self.walk.close(started['session'], signed=signed, signature=signature)['ok'], 'the walk\'s own')

    def test_a_confirming_corner_walk_keeps_a_typed_corner_s_distance_and_direction(self):
        # P302 on P298: a corner walk's kept points may carry a typed corner's offset; confirming keeps it, as add_zone.
        zone = self.draw(reason=WHY)['zone']
        kept = [(p['latitude'], p['longitude'], 5.0) for p in square(17.4452, 78.4001)]
        kept[1] = kept[1] + (12.5, 90.0, 'compass')
        self.z.confirm_by_walk('S1', zone, ENG, kept, 1000.0, 'SESS-1')
        points = World.zones[zone].points
        self.assertEqual((points[1].offset_m, points[1].offset_bearing, points[1].offset_by), (12.5, 90.0, 'compass'))
        self.assertIsNone(getattr(points[0], 'offset_m', None), 'a corner stood on has no offset')

    def test_bootstrap_offers_drawing_with_the_walk_s_limits(self):
        self.assertEqual(set(self.z.drawn_capability()), {'min_area_m2', 'max_area_m2', 'max_points', 'margin_m'})

    def test_a_corner_walk_confirms_with_the_walked_corners_and_goes_back_to_the_approver(self):
        zone = self.draw(reason=WHY)['zone']
        raw = self.walk.issue_token('S1', ENG)['token']
        self.as_user(ENG)
        self.refused(self.walk.start('S1', token=raw, zone='New', confirm=zone), 'zone_invalid')
        self.refused(self.walk.start('S1', token=raw, confirm='Z99'), 'zone_unknown')
        started = self.walk.start('S1', token=raw, confirm=zone)
        self.assertTrue(started['ok'], started)
        walked = square(17.4452, 78.4001)
        self.walk.add_points(started['session'], walked)
        sb = self.walk.site_boundary
        saved = (sb.verify_recording, sb.matches_signed)
        sb.verify_recording, sb.matches_signed = (lambda *a: {'points': []}), (lambda *a: None)
        try:
            answer = self.walk.close(started['session'], signed='s', signature='g')
        finally:
            sb.verify_recording, sb.matches_signed = saved
        self.assertEqual((answer['ok'], answer['zone'], answer['zone_status'], answer['site_confirmed']),
                         (True, zone, 'Proposed', True), answer)
        doc = World.zones[zone]
        self.assertEqual((doc.confirmed_how, doc.confirmed_by, doc.session), ('walk', ENG, started['session']))
        self.assertEqual([p.latitude for p in doc.points], [p['latitude'] for p in walked], 'the walked corners')
        self.assertEqual(World.tokens[0].status, 'Used')
        self.assertEqual(self.z.zones_for('S1'), [], 'a changed shape waits for the approver')
        self.as_user(PM)
        self.assertEqual(self.z.decide_zone(zone, 'approve', WHY)['status'], 'Approved')
        self.assertEqual(len(self.z.zones_for('S1')), 1)
        self.as_user(ADMIN)
        self.refused(self.walk.start('S1', confirm=zone), 'zone_not_open', 409)

    def real_guard(self, header=''):
        """The rest of this test: the real `presence` (its guard, signed decisions on) for the key phone's app, and
        `header` as its `X-Signed-Decision` (the app sends none with a zone it draws or walks)."""
        from erpnext_drive_integrations import custom_hr, portal
        mobile = types.SimpleNamespace(token_binding_now=lambda: Bag(device='phone'), method_path=lambda path: path)
        send_token = types.SimpleNamespace(in_use=lambda: False)
        name = 'erpnext_drive_integrations.custom_hr.presence'
        stand_in = sys.modules.pop(name)
        try:
            real = importlib.import_module(name)
        finally:
            sys.modules[name] = stand_in
        if hasattr(custom_hr, 'presence') and custom_hr.presence is real:
            del custom_hr.presence  # the import left it on the package; the tests after this one take the stand-in
        settings = {'decision_signature': 'yes', 'decision_web_view_unsigned': 'no', 'presence_day_start_hour': 9,
                    'check_in_grace_minutes': 60, 'decision_signature_seconds': 120, 'decision_resend_hours': 24}
        more = dict(p172_device='phone', form_dict={},
                    request=types.SimpleNamespace(path='/api/method/x', method='POST', get_data=lambda: b'{}'))
        for patch in (mock.patch.dict(sys.modules, {
                          name: real, 'erpnext_drive_integrations.portal.mobile': mobile,
                          'erpnext_drive_integrations.custom_hr.send_token': send_token}),
                      mock.patch.object(custom_hr, 'presence', real, create=True),
                      mock.patch.object(custom_hr, 'send_token', send_token, create=True),
                      mock.patch.object(portal, 'mobile', mobile, create=True),
                      mock.patch.object(real, 'setting', settings.__getitem__),
                      mock.patch.object(self.frappe, 'flags', Bag(), create=True),
                      mock.patch.object(self.frappe, 'get_request_header',
                                        lambda key, default=None: header if key == 'X-Signed-Decision' else default,
                                        create=True)):
            patch.start()
            self.addCleanup(patch.stop)
        for key, value in more.items():
            setattr(self.frappe.local, key, value)
            self.addCleanup(lambda key=key: hasattr(self.frappe.local, key) and delattr(self.frappe.local, key))
        return real

    def walk_closed(self, **start):
        """A walk of four corners, closed with a reason and the walk's own signature (checked in its own tests)."""
        started = self.walk.start('S1', **start)
        self.assertTrue(started['ok'], started)
        self.walk.add_points(started['session'], square(17.4452, 78.4001))
        self.log.response.clear()
        self.frappe.local.response = self.log.response
        sb = self.walk.site_boundary
        with mock.patch.object(sb, 'verify_recording', lambda *a: {'points': []}), \
                mock.patch.object(sb, 'matches_signed', lambda *a: None):
            return self.walk.close(started['session'], signed='s', signature='g', reason=WHY)

    def waits(self, answer, status):
        """[answer] was kept as Proposed, and nothing of the guard's refusal stays behind."""
        self.assertEqual((answer['ok'], answer[status]), (True, 'Proposed'), answer)
        zone = World.zones[answer['zone']]
        self.assertEqual((zone.status, zone.decided_by, zone.decided_on), ('Proposed', None, None))
        self.assertEqual(self.frappe.local.response, {}, 'no code and no http status of the refusal')
        self.assertFalse(getattr(self.frappe.local, 'p172_passed', None), 'the guard did not pass')
        self.assertFalse(getattr(self.frappe.local, 'p217_signed', None), 'and nothing counts as signed')
        self.assertEqual(World.notices[-1][1], 'decide')
        self.assertEqual(self.z.zones_for('S1'), [])

    def test_a_reason_without_a_signed_decision_leaves_a_drawing_waiting(self):
        guard = self.real_guard()
        with self.assertRaises(self.frappe.ValidationError):
            guard.guard('approve')  # the real rule: an approval without the header
        self.assertEqual(self.log.response['code'], 'signature_needed')
        self.waits(self.draw(reason=WHY), 'status')

    def test_a_reason_without_a_signed_decision_leaves_a_walked_zone_waiting(self):
        self.real_guard()
        self.waits(self.walk_closed(zone='Portal'), 'zone_status')

    def test_a_reason_without_a_signed_decision_leaves_a_confirmed_zone_waiting(self):
        zone = self.draw(reason=WHY)['zone']
        self.assertEqual(World.zones[zone].status, 'Approved')
        self.real_guard()
        answer = self.walk_closed(confirm=zone)
        self.waits(answer, 'zone_status')
        self.assertEqual((answer['zone'], World.zones[zone].site_confirmed), (zone, 1))

    def test_a_signed_decision_that_does_not_hold_still_refuses_the_whole_drawing(self):
        self.real_guard(header='bm90IGEgZG9jdW1lbnQ.c2ln')  # real rule, a header that is no signed document
        with self.assertRaises(self.frappe.ValidationError):
            self.draw(reason=WHY)
        self.assertEqual((self.frappe.local.response['code'], World.zones, World.notices), ('signature_invalid', {}, []))

    def test_only_a_missing_signature_waits_every_other_signature_refusal_refuses(self):
        for code in ('signature_invalid', 'signature_mismatch', 'signature_expired', 'signature_used',
                     'key_check_unavailable', 'decision_too_old', 'stale_decision', 'phone_only', 'apple_pay_limit'):
            World.guard_code = code
            with self.subTest(code=code), self.assertRaises(self.frappe.PermissionError):
                self.draw(reason=WHY)
            self.assertEqual((World.zones, World.activity, World.notices), ({}, [], []), code)

    # One fingerprint for a new zone and its approval (owner, 24 December 2026, #225): the approval statement.

    DRAW, WALK = b'unformat-drawn-zone-approve-v1', b'unformat-boundary-approve-v1'
    IN_TIME = '2026-12-10T08:59:00'  # a minute before NOW

    def fresh(self):
        self.log.response.clear()
        self.frappe.local.response = self.log.response  # one response per request, as in Frappe

    def drawing(self, request_id='draw-approve-000001', context=DRAW, sent=None, **signed):
        """A drawing sent with its approval statement; `signed` and `sent` change what was signed and what is sent."""
        body = {'user': self.frappe.session.user, 'site': 'S1', 'label': 'Plant', 'request_id': request_id, 'source': 'drawn',
                'points': [[i, p['latitude'], p['longitude']] for i, p in enumerate(corners(), 1)],
                'reason': WHY, 'signed_at': self.IN_TIME, **signed}
        call = {'site': 'S1', 'label': 'Plant', 'points': json.dumps(corners()), 'reason': WHY, 'request_id': request_id,
                **(sent or {})}
        document, signature = self.sign(body, context)
        self.fresh()
        return self.z.propose_drawn(**{'signed': document, 'signature': signature, **call})

    def walked(self, **start):
        started = self.walk.start('S1', **start)
        self.assertTrue(started['ok'], started)
        self.walk.add_points(started['session'], square(17.4452, 78.4001))
        return started['session']

    def closing(self, session, /, context=WALK, sent=None, **signed):
        """A walk closed with its approval statement, as `drawing`."""
        body = {'user': self.frappe.session.user, 'site': 'S1', 'session': session, 'label': 'Portal', 'reason': WHY,
                'signed_at': self.IN_TIME, 'closed_at': '2026-12-10 08:59:00',
                'points': [[i, p['latitude'], p['longitude'], p['accuracy_m'], p['device_captured_at']]
                           for i, p in enumerate(square(17.4452, 78.4001), 1)], **signed}
        document, signature = self.sign(body, context)
        self.fresh()
        return self.walk.close(session, **{'signed': document, 'signature': signature, 'reason': WHY, 'zone': 'Portal',
                                           **(sent or {})})

    def nothing_kept(self):
        self.assertEqual((World.zones, World.notices, World.activity, self.log.rows), ({}, [], [], {}))

    def test_one_fingerprint_draws_and_approves(self):
        guard = self.real_guard()
        answer = self.drawing()
        self.assertEqual((answer['ok'], answer['status'], answer['may_decide']), (True, 'Approved', True), answer)
        zone = World.zones[answer['zone']]
        self.assertEqual((zone.decided_by, zone.decided_on, zone.decision_remarks), (ADMIN, NOW, WHY))
        self.assertEqual(len(World.zones), 1)
        self.fresh()
        with self.assertRaises(self.frappe.ValidationError):  # nothing else in the same request is signed by it
            guard.guard('approve')
        self.assertEqual(self.log.response['code'], 'signature_needed')

    def test_one_fingerprint_walks_and_approves(self):
        self.real_guard()
        session = self.walked(zone='Portal')
        answer = self.closing(session)
        self.assertEqual((answer['ok'], answer['zone_status'], answer['may_decide']), (True, 'Approved', True), answer)
        self.assertEqual((World.zones[answer['zone']].decision_remarks, World.sessions[session].status), (WHY, 'Accepted'))

    def test_a_plain_signature_never_approves_whatever_it_says(self):
        # F1 of the plan's review: with the real guard; the fields of a statement under the plain first line change nothing.
        self.real_guard()
        self.waits(self.draw(reason=WHY), 'status')
        self.waits(self.drawing(context=b'unformat-drawn-zone-v1', sent={'label': 'Yard'}, label='Yard'), 'status')
        session = self.walked(zone='Portal')
        self.waits(self.closing(session, context=b'unformat-boundary-v1'), 'zone_status')

    def test_a_statement_passes_for_nothing_else(self):
        guard = self.real_guard()
        for context in (self.WALK, b'unformat-boundary-v1', b'unformat-decision-v1', b'unformat-check-in-v1'):
            with self.subTest(context=context):
                self.refused(self.drawing(context=context), 'signature_invalid')
        self.nothing_kept()
        session = self.walked(zone='Portal')
        for context in (self.DRAW, b'unformat-drawn-zone-v1', b'unformat-decision-v1'):
            with self.subTest(context=context):
                self.refused(self.closing(session, context=context), 'signature_invalid')
        self.assertEqual((World.sessions[session].status, World.zones), ('Open', {}))
        document, signature = self.sign({'user': ADMIN, 'method': '/api/method/x', 'request_id': 'draw-approve-000001',
                                         'body_sha256': 'x', 'signed_at': self.IN_TIME}, self.DRAW)
        with mock.patch.object(guard, '_key_of', lambda user: {'spki': self.walk.phone_key_spki(user)}), \
                mock.patch.object(self.frappe, 'get_request_header', lambda key, default=None: (
                    f'{document}.{signature}' if key == 'X-Signed-Decision' else default)):
            with self.assertRaises(self.frappe.ValidationError):
                self.draw(reason=WHY)
        self.assertEqual((self.log.response['code'], World.zones), ('signature_invalid', {}))

    def test_another_person_s_key_signs_nothing_for_this_one(self):
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        import base64
        self.real_guard()
        keys = {ADMIN: self.key, PM: ec.generate_private_key(ec.SECP256R1())}
        session = self.walked(zone='Portal')
        with mock.patch.object(self.walk, 'phone_key_spki', lambda user: base64.b64encode(keys[user].public_key().public_bytes(
                serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)).decode()):
            self.key = keys[PM]
            for named in (ADMIN, PM):
                with self.subTest(named=named):
                    self.refused(self.drawing(user=named), 'signature_invalid')
                    self.refused(self.closing(session, user=named), 'signature_invalid')
                    self.assertEqual((World.sessions[session].status, World.zones), ('Open', {}))
            self.key = keys[ADMIN]
            self.assertEqual(self.drawing()['status'], 'Approved', 'the person\'s own key counts')

    def test_a_drawing_s_statement_must_match_what_was_sent(self):
        self.real_guard()
        other = json.dumps(corners(lat=17.4451))
        for change in (dict(sent={'reason': 'Another reason'}), dict(sent={'reason': None}), dict(sent={'label': 'Yard'}),
                       dict(sent={'points': other}), dict(sent={'request_id': 'draw-approve-000002'}),
                       dict(user=PM), dict(site='S2'), dict(reason=None), dict(reason=[WHY])):
            with self.subTest(change=change):
                self.refused(self.drawing(**change), 'signature_mismatch')
                self.nothing_kept()
        document, signature = self.sign({'user': ADMIN}, self.DRAW)
        self.refused(self.drawing(sent={'signed': document + 'x', 'signature': signature}), 'signature_invalid')
        self.nothing_kept()

    def test_a_walk_s_statement_must_match_what_was_sent(self):
        self.real_guard()
        session = self.walked(zone='Portal')
        for change in (dict(sent={'reason': 'Another reason'}), dict(sent={'reason': None}), dict(sent={'zone': 'Yard'}),
                       dict(label='Yard'), dict(label=None), dict(user=PM), dict(site='S2'), dict(session='SBS9'),
                       dict(points=[])):
            with self.subTest(change=change):
                self.refused(self.closing(session, **change), 'signature_mismatch')
                self.assertEqual((World.sessions[session].status, World.zones, World.activity), ('Open', {}, []))
                World.sessions[session].zone_label = 'Portal'  # Frappe reads the session again for every request

    def test_the_reason_counts_as_typed(self):
        self.real_guard()
        for n, reason in enumerate(('  Two lines\nand "quotes", it\'s \\ fine  ', 'Camp \U0001F3D7\uFE0F ready now', 'x' * 1000)):
            with self.subTest(reason=reason[:12]):
                answer = self.drawing(f'draw-approve-{n:06d}', reason=reason.strip(), label=f'Z {n}',
                                      sent={'reason': reason, 'label': f' Z  {n} '})
                self.assertEqual((answer['status'], World.zones[answer['zone']].decision_remarks), ('Approved', reason.strip()))

    def test_a_statement_out_of_time_waits_and_the_guard_is_never_asked(self):
        # F2, F3 of the plan's review: also a time that cannot be used; never a refusal, never an error, and a kept drawing
        # sent on a leave day ends nobody's sessions.
        guard = self.real_guard()
        times = (dict(signed_at='2026-12-10T08:57:59'), dict(signed_at='2026-12-10T09:02:01'),
                 dict(signed_at='2026-12-10T08:59:00', clock_offset_s=-3600), dict(signed_at=None), dict(signed_at='soon'),
                 dict(signed_at=1765357140), dict(clock_offset_s='x'), dict(clock_offset_s=86401), dict(clock_offset_s=True),
                 dict(clock_offset_s=10 ** 400),
                 dict(signed_at='9999-12-31T23:59:59', clock_offset_s=86400), dict(signed_at='0001-01-01T00:00:00',
                                                                                  clock_offset_s=-86400))
        with mock.patch.object(guard, 'guard', side_effect=AssertionError('the guard was asked')):
            for n, when in enumerate(times):
                with self.subTest(when=when):
                    answer = self.drawing(f'draw-approve-{n:06d}', label=f'Z {n}', sent={'label': f'Z {n}'}, **when)
                    self.waits(answer, 'status')
                    self.assertIs(answer['may_decide'], True)
            session = self.walked(zone='Portal')
            self.waits(self.closing(session, signed_at='2026-12-10T08:57:59'), 'zone_status')

    def test_a_statement_in_time_to_the_second_and_by_the_corrected_clock(self):
        self.real_guard()
        for n, when in enumerate((dict(signed_at='2026-12-10T08:58:00'), dict(signed_at='2026-12-10T09:02:00'),
                                  dict(signed_at='2026-12-10T07:59:30', clock_offset_s=3600),
                                  dict(signed_at='2026-12-10T10:59:00', clock_offset_s='-7200'))):
            with self.subTest(when=when):
                answer = self.drawing(f'draw-approve-{n:06d}', label=f'Z {n}', sent={'label': f'Z {n}'}, **when)
                self.assertEqual(answer['status'], 'Approved', answer)
        from erpnext_drive_integrations.custom_hr import late_save
        with mock.patch.object(late_save, '_zone', lambda: 'Asia/Kolkata'):
            answer = self.drawing('draw-approve-zone01', label='Far', sent={'label': 'Far'}, signed_at='2026-12-10T03:29:30Z')
        self.assertEqual(answer['status'], 'Approved', answer)

    def test_the_owner_s_switch_changes_nothing_for_a_statement(self):
        guard = self.real_guard()
        real = guard.setting
        with mock.patch.object(guard, 'setting', lambda key: 'no' if key == 'decision_signature' else real(key)):
            self.waits(self.drawing(signed_at='2026-12-10T08:57:59'), 'status')
            self.assertEqual(self.drawing('draw-approve-000002', label='Yard', sent={'label': 'Yard'})['status'], 'Approved')

    def test_a_statement_is_used_once(self):
        self.real_guard()
        first = self.drawing()
        for signed_at in (self.IN_TIME, '2026-12-01T08:00:00'):  # also when its time is over by now
            again = self.drawing(signed_at=signed_at)
            self.assertEqual((again['zone'], again['status'], again['repeated']), (first['zone'], 'Approved', True))
        again = self.drawing(sent={'reason': 'Another reason'})
        self.assertEqual((again['zone'], again['repeated'], World.zones[first['zone']].decision_remarks),
                         (first['zone'], True, WHY), 'the first answer, and nothing changes')
        session = self.walked(zone='Portal')
        self.assertTrue(self.closing(session)['ok'])
        self.refused(self.closing(session), 'session_closed')
        self.assertEqual((len(World.zones), len(World.activity)), (2, 2))

    def test_a_drawing_kept_as_proposed_is_not_approved_by_sending_it_again(self):
        guard = self.real_guard()
        with mock.patch.object(guard, 'checked_in', lambda *a: False), \
                mock.patch.object(guard, 'employee_of', lambda user: 'EMP-1'), \
                mock.patch.object(guard, 'away_today', lambda *a: None), \
                mock.patch.object(guard, 'exempt', lambda user: False), \
                mock.patch.object(guard, 'day_started_at', lambda *a: (NOW.date(), NOW - timedelta(hours=3))):
            self.waits(self.drawing(), 'status')
        again = self.drawing()
        self.assertEqual((again['status'], again['repeated'], len(World.zones)), ('Proposed', True, 1))

    def test_two_identical_drawings_at_once_make_one_zone(self):
        # The second call read the log before the first one's row was committed: the unique request ID stops it.
        from erpnext_drive_integrations.custom_hr import request_log
        self.real_guard()
        first, real = self.drawing(), request_log._earlier
        with mock.patch.object(request_log, '_earlier', lambda *a, current=False, **k: (
                real(*a, current=True, **k) if current else None)):
            second = self.drawing()
        self.assertEqual((second['zone'], second['repeated']), (first['zone'], True))
        self.assertEqual((len(World.zones), len(World.activity)), (1, 1))

    def test_two_identical_walks_at_once_make_one_zone(self):
        # The session is read with a lock, so the second call waits for the first and finds it closed.
        self.real_guard()
        session = self.walked(zone='Portal')
        locks, real = [], self.frappe.get_doc

        def get_doc(doctype, name=None, for_update=False):
            if doctype == SESSION:
                locks.append(for_update)
            return real(doctype, name, for_update)
        with mock.patch.object(self.frappe, 'get_doc', get_doc):
            self.assertEqual(self.closing(session)['zone_status'], 'Approved')
            self.refused(self.closing(session), 'session_closed')
        self.assertEqual((locks, len(World.zones)), ([True, True], 1))

    def test_a_suspended_key_or_a_day_away_refuses_the_whole_statement(self):
        guard = self.real_guard()
        ended = []
        for code, patches in (('key_suspended', dict(suspended=lambda user: True)),
                              ('away_today', dict(exempt=lambda user: False, employee_of=lambda user: 'EMP-1',
                                                  away_today=lambda *a: 'On Leave', cleared_today=lambda *a: False,
                                                  open_incident=lambda *a: ended.append(a[0])))):
            with self.subTest(code=code), mock.patch.multiple(guard, **patches):
                with self.assertRaises(self.frappe.AuthenticationError):
                    self.drawing()
                self.assertEqual((self.log.response['code'], World.zones, World.notices), (code, {}, []))
                self.log.rows.clear()  # Frappe rolls the refused request back
        self.assertEqual(ended, [ADMIN])

    def test_a_statement_from_elsewhere_than_the_app_s_key_phone_waits(self):
        guard = self.real_guard()
        from erpnext_drive_integrations.portal import mobile
        with mock.patch.object(mobile, 'token_binding_now', lambda: None):  # a web page on the phone
            self.waits(self.drawing(), 'status')
        self.frappe.local.p172_device = 'qr'
        with mock.patch.object(guard, 'guard', side_effect=AssertionError('asked')):
            self.waits(self.drawing('draw-approve-000002', label='Yard', sent={'label': 'Yard'}), 'status')

    def test_a_right_lost_meanwhile_leaves_the_zone_waiting(self):
        self.real_guard()
        self.as_user(ADMIN)
        self.walk.issue_token('S1', PM)
        self.as_user(PM)
        World.sites['S1'].zone_approver = 'admin'
        answer = self.drawing()
        self.waits(answer, 'status')
        self.assertIs(answer['may_decide'], False)

    def test_an_invited_project_manager_is_told_he_may_approve(self):
        self.real_guard()
        self.walk.issue_token('S1', PM)
        self.as_user(PM)
        self.assertIs(self.draw()['may_decide'], True)
        self.assertNotIn('may_decide', self.z.propose_circle('S1', 'Camp', 17.445, 78.4, 150), 'a circle\'s answer is as before')

    def test_a_name_taken_needs_a_new_statement(self):
        self.real_guard()
        session = self.walked(zone='Portal')
        World.zones['Z0'] = Doc(doctype=ZONE, name='Z0', site='S1', zone_label='portal', status='Approved')
        answer = self.closing(session)
        self.refused(answer, 'zone_label_taken')
        self.assertIs(answer['walk_open'], True)
        self.refused(self.closing(session, sent={'zone': 'Portal 2'}), 'signature_mismatch')
        answer = self.closing(session, label='Portal 2', sent={'zone': 'Portal 2'})
        self.assertEqual((answer['zone_status'], World.zones[answer['zone']].zone_label), ('Approved', 'Portal 2'))

    def test_a_statement_for_the_site_s_edge_or_a_confirming_walk_is_refused(self):
        self.real_guard()
        session = self.walked()
        self.refused(self.closing(session), 'signature_mismatch')
        self.assertEqual((World.sessions[session].status, World.sessions[session].get('signature_verified'), World.zones),
                         ('Open', None, {}))
        self.assertTrue(self.walk.cancel(session)['ok'])
        zone = self.draw()['zone']
        before = json.dumps(World.zones[zone], default=str)
        session = self.walked(confirm=zone)
        self.refused(self.closing(session), 'signature_mismatch')
        self.assertEqual((World.sessions[session].status, World.sessions[session].get('signature_verified')), ('Open', None))
        self.assertEqual(json.dumps(World.zones[zone], default=str), before)

    def test_the_app_learns_that_a_statement_counts_here(self):
        self.assertIs(self.z.zones('S1')['approve_signed'], True)

    def test_only_the_zones_pass_a_statement_to_the_guard_and_only_true_counts(self):
        import ast
        passed = {}
        for path in sorted((ROOT / 'erpnext_drive_integrations').rglob('*.py')):
            for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
                if isinstance(node, ast.Call) and any(k.arg == 'by_statement' for k in node.keywords):
                    passed.setdefault(getattr(node.func, 'attr', getattr(node.func, 'id', None)), set()).add(path.name)
                self.assertNotEqual(getattr(node, 'value', None), 'by_statement', f'{path.name}: never through **')
        self.assertEqual(passed, {'guard': {'site_zones.py'}, '_guard': {'site_zones.py'}, '_may_approve_now': {'site_zones.py'},
                                  'add_zone': {'site_zones.py', 'site_boundary_service.py'},
                                  '_close_zone': {'site_boundary_service.py'}})
        guard = self.real_guard()
        for value in ('eyJ1c2VyIjoi', 1, 'True', [True]):
            with self.subTest(value=value), self.assertRaises(self.frappe.ValidationError):
                guard.guard('approve', by_statement=value)
        for action in ('verify', 'pay'):
            with self.subTest(action=action):
                self.fresh()
                with self.assertRaises(self.frappe.ValidationError):
                    guard.guard(action, by_statement=True)
                self.assertEqual(self.log.response['code'], 'signature_needed')
        with self.assertRaises(TypeError):
            guard.guard('approve', None, None, None, True, True)
        guard.guard('approve', by_statement=True)


class Stopped(Exception):
    pass


class SiteValidate(unittest.TestCase):
    """FieldSiteBase.validate runs for real: a new site gets `review`, a site saved before P215 keeps its empty value
    (refuse), and a zone distance outside 1 to 200 km is refused with the code zone_settings uses."""

    def setUp(self):
        self.saved = {k: sys.modules.get(k) for k in ('frappe', 'frappe.model', 'frappe.model.document',
                                                     'frappe.utils', 'erpnext_drive_integrations.custom_hr.access',
                                                     'erpnext_drive_integrations.custom_hr.guards')}
        frappe = types.ModuleType('frappe')
        frappe.local = types.SimpleNamespace(response={})
        frappe.session = types.SimpleNamespace(user=ADMIN)
        frappe.PermissionError = PermissionError

        def throw(message, exc=None):
            raise Stopped(message)
        frappe.throw = throw
        frappe.whitelist = lambda *a, **k: (lambda fn: fn)  # guards.py answers one call of its own (P325)
        frappe.db = types.SimpleNamespace(sql=lambda *a, **k: [], get_value=lambda *a, **k: None)
        model, document, utils = (types.ModuleType(n) for n in ('frappe.model', 'frappe.model.document',
                                                                 'frappe.utils'))

        class Document:
            def get(self, key, default=None):
                return getattr(self, key, default)
        document.Document = Document
        utils.nowdate, utils.add_days = (lambda: '2026-12-10'), (lambda d, n: d)
        access = types.ModuleType('erpnext_drive_integrations.custom_hr.access')
        access.eligible_supervisor = lambda *a, **k: True
        sys.modules.update({'frappe': frappe, 'frappe.model': model, 'frappe.model.document': document,
                            'frappe.utils': utils, 'erpnext_drive_integrations.custom_hr.access': access})
        sys.modules.pop('erpnext_drive_integrations.custom_hr.guards', None)
        self.frappe = frappe
        self.guards = importlib.import_module('erpnext_drive_integrations.custom_hr.guards')

    def tearDown(self):
        for key, module in self.saved.items():
            if module is None:
                sys.modules.pop(key, None)
            else:
                sys.modules[key] = module

    def site(self, new, **values):
        doc = self.guards.FieldSiteBase()
        # The same day and night shift stops validate right after the P215 lines: nothing else needs faking.
        doc.__dict__.update(name='S1', project=None, company='C', day_shift='Day', night_shift='Day', members=[],
                            is_new=lambda: new, **values)
        with self.assertRaises(Stopped) as stop:
            doc.validate()
        return doc, str(stop.exception)

    def test_a_new_site_reviews_and_an_old_site_stays_refuse(self):
        doc, why = self.site(True, outside_zones=None)
        self.assertEqual((doc.outside_zones, why), ('review', 'Choose different day and night shifts.'))
        doc, why = self.site(True, outside_zones='refuse')
        self.assertEqual(doc.outside_zones, 'refuse', 'a chosen value is kept')
        doc, why = self.site(False, outside_zones='')
        self.assertEqual((doc.outside_zones, why), ('', 'Choose different day and night shifts.'))
        self.assertEqual(domain.outside_setting(doc.outside_zones), domain.OUTSIDE_REFUSE)

    def test_the_zone_distance_is_range_checked(self):
        for km in (0.5, 201, -1, 'x', float('nan')):
            self.frappe.local.response.clear()
            doc, why = self.site(False, outside_zones='review', zone_max_distance_km=km)
            self.assertEqual((self.frappe.local.response.get('code'), why),
                             ('setting_invalid', 'The largest distance of a zone from the site: 1 to 200 km.'), km)
        for km in (None, '', 0, 0.0, 1, 30, 200):  # empty or 0: a site saved before P215 still saves
            self.frappe.local.response.clear()
            doc, why = self.site(False, outside_zones='review', zone_max_distance_km=km)
            self.assertEqual(why, 'Choose different day and night shifts.', km)
            self.assertNotIn('code', self.frappe.local.response)


class Records(unittest.TestCase):
    def test_the_zone_doctype_is_custom_hr_and_controlled(self):
        meta = json.loads((HR / 'doctype/field_site_zone/field_site_zone.json').read_text(encoding='utf-8'))
        self.assertEqual(meta['module'], 'Custom HR')
        self.assertEqual([f['fieldname'] for f in meta['fields']], meta['field_order'])
        self.assertIn('ControlledDocument', (HR / 'doctype/field_site_zone/field_site_zone.py').read_text(
            encoding='utf-8'))
        self.assertFalse(any(p.get('write') or p.get('create') or p.get('delete') for p in meta['permissions']))

    def test_existing_sites_do_not_loosen_on_migrate_and_new_ones_start_at_review(self):
        fields = {f['fieldname']: f for f in json.loads((HR / 'doctype/field_site/field_site.json').read_text(
            encoding='utf-8'))['fields']}
        self.assertNotIn('default', fields['outside_zones'], 'a column default would turn old rows to review')
        self.assertEqual(fields['outside_zones']['options'].split('\n'), ['', 'review', 'refuse'])
        self.assertEqual((fields['zone_approver']['default'], fields['zone_max_distance_km']['default']),
                         ('project_manager', '30'))
        guards = (HR / 'guards.py').read_text(encoding='utf-8')
        self.assertIn("if self.is_new() and not self.get('outside_zones'):", guards)
        self.assertIn("self.outside_zones = 'review'", guards)


if __name__ == '__main__':
    unittest.main()
