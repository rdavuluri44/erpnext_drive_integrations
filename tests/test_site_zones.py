"""P215 (S8; GZ and NP-5 on #225, 10 December 2026): zones per site as admin settings, the walk invitations list and
the people search. `custom_hr.site_zones` runs for real on a small faked Frappe; the geometry and the fence rules
need no Frappe at all.

These checks fail if a point inside any approved zone (polygon or circle, the site's walked boundary among them) is
not inside, if a proposed, rejected or retired zone lets a check-in in, if a check-in outside every zone is not kept
for review by default or not refused where the site says `refuse`, if review mode lets an inaccurate location in, if
anyone but the admin changes a site's zone settings or sees the invitations or the people search, if a zone is
decided by someone the site's setting does not name, if a decided zone can be decided again, if a notice carries a
name or a number, or if the people search reads past ERPNext's permissions (frappe.get_list, not get_all).
"""
import importlib
import json
import pathlib
import sys
import types
import unittest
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

    def guard(action, *_):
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
                                                       'zone_max_distance_km': 30.0})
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
        w.site_boundary.verify_recording = lambda spki, signed, sig: {'points': []}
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
