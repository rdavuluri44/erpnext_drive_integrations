"""P236 (owner, 13 December 2026): the thin clients' Work and Personal profiles, the server's side.

Who may open Personal, where and when (the role "Personal profile on thin clients", given to everyone by default; the
switch per site; restricted hours per company or site; short sessions during them), the session log for both profiles (ticket, events from the thin client, resends, the stale and
retention jobs), the admin page's reads and the Desk page's half of the agreement with the thin client's helper.
Frappe is faked; the module's own code is imported for real. Written with AI assistance (Claude).
"""
import contextlib
import datetime
import json
import re
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from cryptography import exceptions as _  # noqa: F401 - loaded once: a test that puts sys.modules back would load it twice
from cryptography.hazmat.primitives.asymmetric import ec as _ec, utils as _utils  # noqa: F401
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
UTC = datetime.timezone.utc
IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))


# ---------- a small Frappe ----------

class PermissionError_(Exception):
    pass


class ValidationError(Exception):
    pass


def _match(doc, filters):
    for key, want in (filters or {}).items():
        have = doc.get(key)
        if isinstance(want, list):
            op, value = want
            if op == 'in' and have not in value or op == '!=' and have == value:
                return False
            if op == '>=' and not (have is not None and have >= value):
                return False
            if op == '<' and not (have is not None and have < value):
                return False
            if op == '>' and not (have is not None and have > value):
                return False
        elif have != want:
            return False
    return True


class Store:
    def __init__(self):
        self.rows = {}
        self.transfers = {}      # P311: LocalSend Transfer
        self.locked, self.at_lock, self.locked_reads = [], lambda: None, []

    def get_all(self, doctype, filters=None, fields=None, limit=None, order_by=None, limit_start=0,
                limit_page_length=None, pluck=None):
        if doctype == 'User':
            return list(FRAPPE.users)
        if doctype == 'Has Role':
            return [user for user, roles in FRAPPE.roles.items() if filters['role'] in roles]
        assert doctype in ('Thin Client Session', 'LocalSend Transfer')
        rows = self.transfers if doctype == 'LocalSend Transfer' else self.rows
        out = [dict(d) for d in rows.values() if _match(d, filters)]
        if order_by == 'started_at desc':
            out.sort(key=lambda d: d['started_at'], reverse=True)
        if order_by == 'at desc':
            out.sort(key=lambda d: d['at'], reverse=True)
        if limit_page_length:
            out = out[limit_start:limit_start + limit_page_length]
        if limit:
            out = out[:limit]
        return [{k: d.get(k) for k in fields} for d in out]


def make_frappe():
    frappe = types.ModuleType('frappe')
    store = Store()
    frappe.store = store
    frappe.roles = {}
    frappe.single = {}
    frappe.users = []
    frappe.enabled = {}
    frappe.existing_roles = set()
    frappe.inserted = []
    frappe.whitelist = lambda **kw: (lambda f: f)
    frappe.session = types.SimpleNamespace(user='Guest')
    frappe.local = types.SimpleNamespace(response={}, flags=types.SimpleNamespace())
    frappe.form_dict = {}
    frappe.PermissionError = PermissionError_
    frappe.QueryDeadlockError = type('QueryDeadlockError', (Exception,), {})
    frappe.log_error = lambda *a, **k: None

    def throw(message, exc=None, title=None):
        raise (exc or ValidationError)(message)
    frappe.throw = throw
    frappe.get_roles = lambda user=None: list(frappe.roles.get(user or frappe.session.user, []))
    frappe.get_single = lambda doctype: types.SimpleNamespace(as_dict=lambda: dict(frappe.single))
    frappe.get_all = store.get_all

    class Doc(dict):
        def insert(self, ignore_permissions=False):
            assert ignore_permissions
            if self['doctype'] == 'Role':
                frappe.existing_roles.add(self['role_name'])
                frappe.inserted.append(dict(self))
                return self
            rows = store.transfers if self['doctype'] == 'LocalSend Transfer' else store.rows
            assert self['name'] not in rows, 'a duplicate row'
            rows[self['name']] = {k: v for k, v in self.items() if k != 'doctype'}
            rows[self['name']].setdefault('creation', api._dt(api.clock()))    # the server's time, as Frappe writes it
            return self

        def db_insert(self):
            assert self['doctype'] == 'Has Role' and self['parenttype'] == 'User'
            frappe.roles.setdefault(self['parent'], []).append(self['role'])
    frappe.get_doc = lambda data: Doc(data)
    frappe.clear_cache = lambda **kw: None

    def set_value(doctype, name, values, value=None, update_modified=True):
        store.rows[name].update(values if isinstance(values, dict) else {values: value})

    def get_value(doctype, name, fields, as_dict=False, for_update=False):
        if doctype == 'User':
            return frappe.enabled.get(name, 0)
        if for_update:
            store.locked.append(name)
            store.at_lock()
        row = store.rows.get(name)
        if row is None or not as_dict:
            return row and row.get(fields)
        return {k: row.get(k) for k in fields}

    def get_values(doctype, filters, fields='name', as_dict=False, for_update=False, order_by=None, limit=None):
        if for_update:
            store.locked_reads.append(dict(filters))
        found = store.get_all(doctype, filters, [fields] if isinstance(fields, str) else fields, limit)
        return found if as_dict else [tuple(d.values()) for d in found]

    def exists(doctype, name):
        return name in frappe.existing_roles if doctype == 'Role' else True

    def set_single_value(doctype, field, value):
        frappe.single[field] = value
    frappe.db = types.SimpleNamespace(set_value=set_value, get_value=get_value, get_values=get_values, rollback=lambda: None, commit=lambda: None, exists=exists, set_single_value=set_single_value,
                                      get_single_value=lambda doctype, field: frappe.single.get(field),
                                      sql_list=lambda query, values=(): [k for k in frappe.single
                                                                         if not isinstance(frappe.single[k], list)])
    model = types.ModuleType('frappe.model')
    document = types.ModuleType('frappe.model.document')

    class Document(dict):
        def __init__(self, data=None, new=True):
            super().__init__(data or {})
            self.new = new

        def is_new(self):
            return self.new
    document.Document = Document
    model.document = document
    frappe.model = model
    sys.modules.update({'frappe.model': model, 'frappe.model.document': document})
    frappe.delete_doc = lambda doctype, name, **kw: (store.transfers if doctype == 'LocalSend Transfer'
                                                     else store.rows).pop(name)
    utils = types.ModuleType('frappe.utils')
    utils.get_fullname = lambda user: {'ann@example.com': 'Ann Example'}.get(user, user)
    utils.get_system_timezone = lambda: 'UTC'
    password = types.ModuleType('frappe.utils.password')
    password.get_encryption_key = lambda: 'a test key, not a secret'
    utils.password = password
    frappe.utils = utils
    limiter = types.ModuleType('frappe.rate_limiter')
    limiter.rate_limit = lambda **kw: (lambda f: f)
    sys.modules.update({'frappe': frappe, 'frappe.utils': utils, 'frappe.utils.password': password, 'frappe.rate_limiter': limiter})
    return frappe


FRAPPE = make_frappe()
from erpnext_drive_integrations.thinclient_sessions import api, free_time, rules, setup  # noqa: E402
from erpnext_drive_integrations.thinclient_sessions import localsend, localsend_api, ticket_proof  # noqa: E402
from erpnext_drive_integrations.private_network import client_renewal, once, thinclient_keys  # noqa: E402

SID = 'a' * 32
SID2 = 'b' * 32
EXT = 'abcdefghijklmnopabcdefghijklmnop'


def at(text, tz=UTC):
    """An aware moment: '2026-12-14 10:30' (a Monday)."""
    return datetime.datetime.strptime(text, '%Y-%m-%d %H:%M').replace(tzinfo=tz)


DEVICE = 'thinclient-a1b2c3'
ROLE = rules.ROLE
PEOPLE = (ROLE, 'Employee')


def settings(**values):
    devices = values.pop('devices', [{'device': DEVICE, 'site': 'Head office', 'company': 'Co A'}])
    sites = values.pop('sites', [])
    restricted = values.pop('restricted', [])
    office, days_off = values.pop('office', []), values.pop('holidays', None)
    return rules.clean(values, devices, sites, restricted, office, days_off)


def hours(level, value, start, end, days=''):
    return {'applies_to': level, 'value': value, 'days': days, 'from_time': start, 'to_time': end}


def office(level, value, start='09:00:00', end='18:00:00', **ticks):
    """A row of "For each company or site" as a new one is saved, limited to free time."""
    return {'applies_to': level, (level or 'Site').lower(): value, 'from_time': start, 'to_time': end, 'free_time_only': 1, **ticks}


def unix(text, tz=UTC):
    return int(at(text, tz).timestamp())


# ---------- the settings ----------

class Settings(unittest.TestCase):
    def test_defaults_in_one_place(self):
        self.assertEqual({k: v[:3] for k, v in rules.SETTINGS.items()},
                         {'idle_minutes': (10, 2, 60), 'retention_days': (90, 30, 365), 'short_minutes': (5, 1, 30),
                          'short_per_day': (3, 1, 20), 'short_gap_minutes': (30, 0, 240),
                          'localsend_retention_days': (365, 30, 3650), 'ticket_max_hours': (24, 1, 24),
                          'guest_stick_mb': (500, 100, 5000), 'guest_disk_mb': (5000, 500, 50000), 'guest_keep_days': (90, 7, 365)})
        self.assertEqual({k: v[0] for k, v in rules.SWITCHES.items()}, {'guest_only_tpm': False, 'short_sessions': True})
        s = rules.clean({})
        self.assertTrue(s['short_sessions'])              # short sessions on by default
        self.assertEqual((s['sites'], s['restricted']), ({}, {}))   # every site on; no restricted hours
        self.assertEqual((s['idle_minutes'], s['retention_days']), (10, 90))
        self.assertEqual((s['short_minutes'], s['short_per_day'], s['short_gap_minutes']), (5, 3, 30))
        self.assertEqual(s['extensions_allowed'], [])     # every extension
        self.assertEqual(s['log_reader_roles'], [])
        self.assertTrue(rules.SITE_PERSONAL_DEFAULT)
        self.assertEqual(rules.ROLE, 'Personal profile on thin clients')

    def test_out_of_range_values_fall_back(self):
        s = rules.clean({'idle_minutes': 1, 'retention_days': '400', 'short_minutes': 31, 'short_per_day': 0,
                         'short_gap_minutes': 241, 'short_sessions': 'maybe'})
        self.assertEqual((s['idle_minutes'], s['retention_days'], s['short_minutes'], s['short_per_day'],
                          s['short_gap_minutes'], s['short_sessions']), (10, 90, 5, 3, 30, True))
        s = rules.clean({'idle_minutes': '60', 'retention_days': 30, 'short_minutes': 30, 'short_per_day': 20,
                         'short_gap_minutes': 0, 'short_sessions': 0})
        self.assertEqual((s['idle_minutes'], s['retention_days'], s['short_minutes'], s['short_per_day'],
                          s['short_gap_minutes'], s['short_sessions']), (60, 30, 30, 20, 0, False))
        s = rules.clean({}, [], [{'site': 'X', 'personal': 0}], [hours('Site', 'X', '25:00', '1')])
        self.assertEqual((s['sites'], s['restricted']), ({'x': False}, {}))     # a bad row is left out

    def code(self, values=None, devices=(), sites=(), restricted=(), **kw):
        with self.assertRaises(rules.SettingError) as caught:
            rules.check(values or {}, devices, sites, restricted, **kw)
        return caught.exception.code

    def test_every_range(self):
        for key, (_default, low, high, _what) in rules.SETTINGS.items():
            rules.check({key: low})
            rules.check({key: high})
            self.assertEqual(self.code({key: low - 1}), 'tc_setting_out_of_range', key)
            self.assertEqual(self.code({key: high + 1}), 'tc_setting_out_of_range', key)
            self.assertEqual(self.code({key: 'soon'}), 'tc_setting_not_a_number', key)
        rules.check({'ticket_max_hours': 24})
        self.assertEqual(self.code({'ticket_max_hours': 25}), 'tc_setting_out_of_range')   # P350: never past 24
        rules.check({'short_sessions': 0})
        rules.check({'short_sessions': True})
        self.assertEqual(self.code({'short_sessions': 2}), 'tc_setting_out_of_range')

    def test_every_refusal_code(self):
        rules.check({}, sites=[{'site': 'Branch', 'personal': 0}],
                    restricted=[hours('Site', 'Branch', '22:00', '06:00', 'mon, Fri'),
                                hours('Site', 'Branch', '12:00', '13:00'), hours('Company', 'Co A', '9:00', '17:00')])
        self.assertEqual(self.code({'retention_days': 2.5}), 'tc_setting_not_a_number')
        self.assertEqual(self.code(restricted=[hours('Site', 'X', '09:00', '')]), 'tc_bad_time')     # to missing
        self.assertEqual(self.code(restricted=[hours('Site', 'X', '09:00', '09:00')]), 'tc_bad_time')
        self.assertEqual(self.code(restricted=[hours('Site', 'X', '24:00', '09:00')]), 'tc_bad_time')
        self.assertEqual(self.code(restricted=[hours('Site', 'X', '9:00', '17:00', 'Monday')]), 'tc_bad_days')
        self.assertEqual(self.code(restricted=[hours('Role', 'Staff', '9:00', '17:00')]), 'tc_bad_level')
        self.assertEqual(self.code(restricted=[hours('Site', '', '9:00', '17:00')]), 'tc_bad_level')
        self.assertEqual(self.code(sites=[{'site': 'A'}, {'site': 'a', 'personal': 0}]), 'tc_duplicate_site')
        self.assertEqual(self.code(sites=[{'site': ''}]), 'tc_bad_site')
        self.assertEqual(self.code(sites=[{'site': 'A', 'personal': 'yes'}]), 'tc_bad_site')
        self.assertEqual(self.code({'extensions_allowed': 'not-an-id'}), 'tc_bad_extension_id')
        self.assertEqual(self.code({'extensions_allowed': EXT, 'extensions_blocked': EXT}), 'tc_bad_extension_id')
        self.assertEqual(self.code({'extensions_blocked': '\n'.join([EXT] * 201)}), 'tc_bad_extension_id')
        self.assertEqual(self.code({'log_reader_roles': 'Nobody'}, role_exists=lambda r: False), 'tc_bad_role')
        self.assertEqual(self.code(devices=[{'device': 'Bad Name', 'site': 'x'}]), 'tc_bad_device')
        self.assertEqual(self.code(devices=[{'device': 'thinclient-1', 'site': ''}]), 'tc_bad_device')
        self.assertEqual(self.code(devices=[{'device': 'thinclient-1', 'site': 'a'}] * 2), 'tc_bad_device')

    def test_every_refusal_code_is_in_the_readme(self):
        readme = (ROOT / 'erpnext_drive_integrations/thinclient_sessions/README.md').read_text(encoding='utf-8')
        source = (ROOT / 'erpnext_drive_integrations/thinclient_sessions/rules.py').read_text(encoding='utf-8') + \
            (ROOT / 'erpnext_drive_integrations/thinclient_sessions/api.py').read_text(encoding='utf-8')
        for code in sorted(set(re.findall(r"'(tc_[a-z_]+)'", source))):
            self.assertIn(code, readme, code)
        for key in (*rules.SETTINGS, *rules.SWITCHES):
            self.assertIn(key, readme)
        self.assertIn(rules.ROLE, readme)

    def test_the_screen_matches_the_defaults_logs_changes_and_is_for_the_admin(self):
        folder = ROOT / 'erpnext_drive_integrations/cloud_integrations/doctype'
        screen = json.loads((folder / 'thin_client_profile_settings/thin_client_profile_settings.json').read_text())
        self.assertEqual((screen['issingle'], screen['track_changes']), (1, 1))
        self.assertEqual([p['role'] for p in screen['permissions']], ['System Manager'])
        fields = {f['fieldname']: f for f in screen['fields']}
        for key, (default, low, high, _what) in rules.SETTINGS.items():
            self.assertEqual(fields[key]['default'], str(default))
            self.assertIn(f'{low} to {high}', fields[key]['description'])
        for key, (default, _what) in rules.SWITCHES.items():
            self.assertEqual(fields[key]['default'], '1' if default else '0')
        self.assertEqual((fields['role_backfill_done']['read_only'], fields['role_backfill_done']['hidden']), (1, 1))
        self.assertEqual(set(screen['field_order']), set(fields))
        self.assertNotIn('personal_enabled', fields)                    # no main switch: the role and the sites
        site = json.loads((folder / 'thin_client_site/thin_client_site.json').read_text())
        self.assertEqual({f['fieldname']: f.get('default') for f in site['fields']}, {'site': None, 'personal': '1', 'keep': '1'})
        rows = json.loads((folder / 'thin_client_restricted_hours/thin_client_restricted_hours.json').read_text())
        self.assertEqual([f for f in rows['fields'] if f['fieldname'] == 'applies_to'][0]['options'], 'Company\nSite')
        self.assertFalse((folder / 'thin_client_personal_rule').exists())
        session = json.loads((folder / 'thin_client_session/thin_client_session.json').read_text())
        self.assertEqual(session['permissions'], [{'role': 'System Manager', 'read': 1, 'report': 1, 'export': 1}])
        names = {f['fieldname'] for f in session['fields']}
        # who, where, which profile and when; nothing about what was done
        self.assertEqual(names, {'session_id', 'user', 'full_name', 'profile', 'device', 'site', 'status',
                                 'started_at', 'last_seen', 'ended_at', 'duration_seconds', 'end_reason',
                                 'closed_by_server', 'short', 'planned_end', 'proof', 'signin'})
        reasons = [f for f in session['fields'] if f['fieldname'] == 'end_reason'][0]['options'].split('\n')
        self.assertEqual(reasons, [''] + list(rules.END_REASONS))
        self.assertEqual(rules.END_REASONS, ('sign-out', 'idle', 'restart', 'short-session', 'restricted-hours',
                                             'unknown'))
        self.assertEqual(rules.END_REASON_NAMES['short-session'], 'short session ended')
        self.assertEqual(rules.END_REASON_NAMES['restricted-hours'], 'restricted hours')


# ---------- who, where and when ----------

class Offer(unittest.TestCase):
    def test_on_by_default(self):
        self.assertEqual(rules.offer(settings(), DEVICE, at('2026-12-14 10:00')), {'personal': True, 'until': None})
        self.assertTrue(rules.offer(settings(), 'thinclient-unlisted', at('2026-12-14 10:00'))['personal'])

    def test_the_site_switch(self):
        s = settings(sites=[{'site': 'head office', 'personal': 0}])
        self.assertEqual(rules.offer(s, DEVICE, at('2026-12-14 10:00')), {'personal': False, 'until': None})
        self.assertTrue(rules.offer(s, 'thinclient-unlisted', at('2026-12-14 10:00'))['personal'])
        s = settings(sites=[{'site': 'Head office', 'personal': 1}])
        self.assertTrue(rules.offer(s, DEVICE, at('2026-12-14 10:00'))['personal'])

    def test_restricted_hours_hide_personal_unless_short_sessions(self):
        s = settings(short_sessions=0, restricted=[hours('Site', 'Head office', '09:00', '17:00', 'Mon,Tue,Wed,Thu,Fri')])
        self.assertFalse(rules.offer(s, DEVICE, at('2026-12-14 10:00'))['personal'])
        self.assertEqual(rules.offer(s, DEVICE, at('2026-12-14 18:00')),
                         {'personal': True, 'until': unix('2026-12-15 09:00')})
        self.assertEqual(rules.offer(s, DEVICE, at('2026-12-13 10:00'))['personal'], True)     # a Sunday
        on = settings(restricted=[hours('Site', 'Head office', '09:00', '17:00')])
        self.assertEqual(rules.offer(on, DEVICE, at('2026-12-14 10:00')), {'personal': True, 'until': None})

    def test_several_windows_and_days_and_the_site_over_the_company(self):
        s = settings(short_sessions=0, restricted=[
            hours('Company', 'Co A', '09:00', '18:00'),
            hours('Site', 'Head office', '09:00', '12:00', 'Mon,Tue'), hours('Site', 'Head office', '14:00', '16:00')])
        offered = lambda when: rules.offer(s, DEVICE, at(when))['personal']    # noqa: E731
        self.assertFalse(offered('2026-12-14 10:00'))            # Monday morning, the site's first window
        self.assertTrue(offered('2026-12-16 10:00'))             # Wednesday: not one of its days
        self.assertTrue(offered('2026-12-14 13:00'))             # between the site's windows (not the company's)
        self.assertFalse(offered('2026-12-16 15:00'))            # the second window, every day
        other = settings(short_sessions=0, devices=[{'device': DEVICE, 'site': 'Branch', 'company': 'Co A'}],
                         restricted=[hours('Company', 'Co A', '09:00', '18:00')])
        self.assertFalse(rules.offer(other, DEVICE, at('2026-12-14 13:00'))['personal'])    # the company's

    def test_an_overnight_window(self):
        s = settings(short_sessions=0, restricted=[hours('Site', 'Head office', '22:00', '06:00', 'Fri')])
        for when, offered in (('2026-12-18 21:59', True), ('2026-12-18 22:00', False), ('2026-12-19 05:59', False),
                              ('2026-12-19 06:00', True), ('2026-12-19 23:00', True), ('2026-12-14 02:00', True)):
            self.assertEqual(rules.offer(s, DEVICE, at(when))['personal'], offered, when)

    def test_the_thin_clients_own_time_zone(self):
        s = settings(short_sessions=0, restricted=[hours('Site', 'Head office', '09:00', '10:00')])
        moment = at('2026-12-14 04:00')                           # 09:30 in India
        self.assertTrue(rules.offer(s, DEVICE, moment)['personal'])
        self.assertFalse(rules.offer(s, DEVICE, moment.astimezone(IST))['personal'])


class Decide(unittest.TestCase):
    def refused(self, s, roles=PEOPLE, when='2026-12-14 10:00', shorts=()):
        with self.assertRaises(rules.Refused) as caught:
            rules.decide(s, DEVICE, 'ann@example.com', roles, at(when), shorts)
        return caught.exception.code

    def test_the_role_is_needed(self):
        self.assertEqual(rules.decide(settings(), DEVICE, 'ann@example.com', PEOPLE, at('2026-12-14 10:00')),
                         {'short': False})
        self.assertEqual(self.refused(settings(), roles=('Employee',)), 'tc_personal_not_for_you')

    def test_the_site_switch(self):
        self.assertEqual(self.refused(settings(sites=[{'site': 'Head office', 'personal': 0}])), 'tc_personal_off')

    def test_restricted_hours(self):
        s = settings(short_sessions=0, restricted=[hours('Company', 'Co A', '09:00', '17:00')])
        self.assertEqual(self.refused(s), 'tc_personal_outside_hours')
        self.assertEqual(rules.decide(s, DEVICE, 'ann@example.com', PEOPLE, at('2026-12-14 17:00')),
                         {'short': False})

    def test_a_short_session_then_the_gap_then_the_daily_limit(self):
        s = settings(restricted=[hours('Site', 'Head office', '09:00', '17:00')])
        self.assertEqual(rules.decide(s, DEVICE, 'ann@example.com', PEOPLE, at('2026-12-14 10:00')), {'short': True})
        first = {'started': unix('2026-12-14 10:00'), 'ended': unix('2026-12-14 10:05'), 'status': 'ended'}
        self.assertEqual(self.refused(s, when='2026-12-14 10:34', shorts=[first]), 'tc_short_gap')
        with self.assertRaises(rules.Refused) as caught:
            rules.decide(s, DEVICE, 'ann@example.com', PEOPLE, at('2026-12-14 10:34'), [first])
        self.assertIn('10:35', caught.exception.message)
        self.assertEqual(rules.decide(s, DEVICE, 'ann@example.com', PEOPLE, at('2026-12-14 10:35'), [first]),
                         {'short': True})
        going = {'started': unix('2026-12-14 10:40'), 'ended': None, 'status': 'open'}
        self.assertEqual(self.refused(s, when='2026-12-14 10:42', shorts=[first, going]), 'tc_short_gap')
        three = [first, {'started': unix('2026-12-14 11:00'), 'ended': unix('2026-12-14 11:05'), 'status': 'ended'},
                 {'started': unix('2026-12-14 12:00'), 'ended': unix('2026-12-14 12:05'), 'status': 'ended'}]
        self.assertEqual(self.refused(s, when='2026-12-14 16:00', shorts=three), 'tc_short_limit')
        # the next day the count starts again (yesterday's sessions are not counted)
        s_all = settings(restricted=[hours('Site', 'Head office', '00:00', '23:59')])
        self.assertEqual(rules.decide(s_all, DEVICE, 'ann@example.com', PEOPLE, at('2026-12-15 10:00'), three),
                         {'short': True})
        # no gap set: one after the other
        s0 = settings(short_gap_minutes=0, restricted=[hours('Site', 'Head office', '09:00', '17:00')])
        self.assertEqual(rules.decide(s0, DEVICE, 'ann@example.com', PEOPLE, at('2026-12-14 10:05'), [first]),
                         {'short': True})

    def test_the_daily_limit_counts_the_thin_clients_own_day(self):
        s = settings(short_per_day=1, short_gap_minutes=0, restricted=[hours('Site', 'Head office', '00:00', '23:59')])
        one = [{'started': unix('2026-12-14 17:00'), 'ended': unix('2026-12-14 17:05'), 'status': 'ended'}]
        now = at('2026-12-14 19:00')                  # 00:30 on the 15th in India; the session was at 22:30 the day before
        self.assertEqual(self.refused(s, when='2026-12-14 19:00', shorts=one), 'tc_short_limit')      # a UTC thin client
        self.assertEqual(rules.decide(s, DEVICE, 'ann@example.com', PEOPLE, now.astimezone(IST), one), {'short': True})


class Policy(unittest.TestCase):
    def test_a_normal_session_ends_when_restricted_hours_begin(self):
        s = settings(restricted=[hours('Site', 'Head office', '12:00', '13:00'), hours('Site', 'Head office', '18:00',
                                                                                     '08:00')])
        p = rules.policy(s, DEVICE, 'ann@example.com', PEOPLE, at('2026-12-14 10:00'),
                         {'started': unix('2026-12-14 10:00')})
        self.assertEqual(set(p), {'allowed', 'idle_minutes', 'now', 'ends_at', 'end_reason', 'warn_seconds',
                                  'extensions_allowed', 'extensions_blocked'})
        self.assertEqual((p['allowed'], p['ends_at'], p['end_reason'], p['warn_seconds']),
                         (True, unix('2026-12-14 12:00'), 'restricted-hours', 300))
        p = rules.policy(s, DEVICE, 'ann@example.com', PEOPLE, at('2026-12-14 14:00'), {})
        self.assertEqual(p['ends_at'], unix('2026-12-14 18:00'))
        p = rules.policy(settings(), DEVICE, 'ann@example.com', PEOPLE, at('2026-12-14 14:00'), {})
        self.assertEqual((p['ends_at'], p['end_reason'], p['warn_seconds']), (None, None, 0))   # no restricted hours

    def test_a_session_found_inside_restricted_hours_gets_its_warning_and_a_stable_end(self):
        s = settings(restricted=[hours('Site', 'Head office', '09:00', '17:00')])
        row = {'profile': 'Personal', 'started': unix('2026-12-14 08:00')}
        now = at('2026-12-14 10:00')
        planned = rules.planned_end(s, DEVICE, now, row)
        self.assertEqual(planned, unix('2026-12-14 10:05'))
        row['planned_end'] = planned
        self.assertIsNone(rules.planned_end(s, DEVICE, at('2026-12-14 10:03'), row))   # set once
        p = rules.policy(s, DEVICE, 'ann@example.com', PEOPLE, at('2026-12-14 10:03'), row)
        self.assertEqual((p['ends_at'], p['end_reason'], p['warn_seconds']), (planned, 'restricted-hours', 300))
        self.assertIsNone(rules.planned_end(settings(), DEVICE, now, {'profile': 'Personal'}))

    def test_a_short_session(self):
        s = settings(restricted=[hours('Site', 'Head office', '09:00', '17:00')])
        p = rules.policy(s, DEVICE, 'ann@example.com', PEOPLE, at('2026-12-14 10:02'),
                         {'short': True, 'started': unix('2026-12-14 10:00')})
        self.assertEqual((p['allowed'], p['ends_at'], p['end_reason'], p['warn_seconds']),
                         (True, unix('2026-12-14 10:05'), 'short-session', 60))
        # a short session keeps its own end when restricted hours end meanwhile
        p = rules.policy(s, DEVICE, 'ann@example.com', PEOPLE, at('2026-12-14 17:01'),
                         {'short': True, 'started': unix('2026-12-14 16:58')})
        self.assertEqual(p['ends_at'], unix('2026-12-14 17:03'))

    def test_the_role_removed_or_the_site_off_while_it_runs(self):
        p = rules.policy(settings(), DEVICE, 'ann@example.com', ('Employee',), at('2026-12-14 10:00'), {})
        self.assertEqual((p['allowed'], p['ends_at']), (False, None))
        p = rules.policy(settings(sites=[{'site': 'Head office', 'personal': 0}]), DEVICE, 'ann@example.com', PEOPLE,
                         at('2026-12-14 10:00'), {})
        self.assertEqual((p['allowed'], p['ends_at']), (False, None))

    def test_the_extension_lists(self):
        p = rules.policy(settings(extensions_blocked=EXT), DEVICE, 'ann@example.com', PEOPLE, at('2026-12-14 10:00'))
        self.assertEqual((p['extensions_allowed'], p['extensions_blocked'], p['idle_minutes']), ([], [EXT], 10))


class Ticket(unittest.TestCase):
    KEY = rules.ticket_key('one key')

    def test_a_ticket_is_read_back_and_a_changed_one_refused(self):
        t = rules.make_ticket(self.KEY, SID, 'ann@example.com', 'personal', 'thinclient-a1b2c3', 'Asia/Kolkata', 1)
        self.assertEqual(rules.read_ticket(self.KEY, t, 1, 24)['u'], 'ann@example.com')
        version, body, mac = t.split('.')
        claim = json.loads(rules._unb64(body))
        claim['u'] = 'boss@example.com'
        forged = '.'.join([version, rules._b64(json.dumps(claim).encode()), mac])
        for bad in (forged, t[:-2] + 'AA', 'v2.' + body + '.' + mac, '', None, 'x' * 3000,
                    rules.make_ticket(rules.ticket_key('another key'), SID, 'ann@example.com', 'work',
                                      'thinclient-a1b2c3', '', 1)):
            with self.assertRaises(rules.Refused) as caught:
                rules.read_ticket(self.KEY, bad, 1, 24)
            self.assertEqual(caught.exception.code, 'tc_bad_ticket')

    def _signed(self, claim):
        body = json.dumps(claim, separators=(',', ':'), sort_keys=True).encode()
        return 'v1.' + rules._b64(body) + '.' + rules._b64(rules.hmac.new(self.KEY, b'v1.' + body,
                                                                          rules.hashlib.sha256).digest())

    def test_the_ticket_age_counts_from_its_signed_time(self):
        """MD, 21 December 2026: a ticket older than 24 hours, or more than 5 minutes ahead, is refused."""
        issued = 1_800_000_000
        t = rules.make_ticket(self.KEY, SID, 'ann@example.com', 'work', 'thinclient-a1b2c3', '', issued)
        self.assertEqual(rules.read_ticket(self.KEY, t, issued + 23 * 3600 + 59 * 60, 24)['u'], 'ann@example.com')
        self.assertEqual(rules.read_ticket(self.KEY, t, issued - 300, 24)['t'], issued)   # 5 min ahead: allowed
        for now, hours in ((issued + 24 * 3600 + 60, 24), (issued - 301, 24), (issued - 3600, 24),
                           (issued + 2 * 3600, 1)):
            with self.assertRaises(rules.Refused) as caught:
                rules.read_ticket(self.KEY, t, now, hours)
            self.assertEqual(caught.exception.code, 'tc_old_ticket', (now - issued, hours))

    def test_a_changed_time_or_a_ticket_without_one_is_refused(self):
        issued = 1_800_000_000
        t = rules.make_ticket(self.KEY, SID, 'ann@example.com', 'work', 'thinclient-a1b2c3', '', issued)
        version, body, mac = t.split('.')
        claim = json.loads(rules._unb64(body))
        claim['t'] = issued + 30 * 86400            # a newer time, kept under the old signature
        forged = '.'.join([version, rules._b64(json.dumps(claim, separators=(',', ':'), sort_keys=True).encode()),
                           mac])
        good = dict(claim, t=issued)
        no_time = {k: v for k, v in good.items() if k != 't'}
        for bad in (forged, self._signed(no_time), self._signed(dict(good, t=str(issued))),
                    self._signed(dict(good, t=float(issued))), self._signed(dict(good, t=True))):
            with self.assertRaises(rules.Refused) as caught:
                rules.read_ticket(self.KEY, bad, issued, 24)
            self.assertEqual(caught.exception.code, 'tc_bad_ticket')

    def test_the_age_is_an_admin_setting_of_24_hours_by_default(self):
        self.assertEqual(rules.clean({})['ticket_max_hours'], 24)
        self.assertEqual(rules.clean({'ticket_max_hours': 8})['ticket_max_hours'], 8)
        self.assertEqual(rules.clean({'ticket_max_hours': 0})['ticket_max_hours'], 24)
        self.assertEqual(rules.clean({'ticket_max_hours': 1})['ticket_max_hours'], 1)
        self.assertEqual(rules.clean({'ticket_max_hours': 25})['ticket_max_hours'], 24)   # never longer than 24
        self.assertEqual(rules.clean({'ticket_max_hours': 1000})['ticket_max_hours'], 24)


class FreeTime(unittest.TestCase):
    """"Limit Personal to free time" (owner, 28 December 2026). 14 December 2026 is a Monday."""
    MONDAY = datetime.date(2026, 12, 14)

    def offered(self, s, when, tz=UTC):
        return rules.offer(s, DEVICE, at(when, tz))['personal']

    def test_off_at_the_start_and_the_office_hours_once_it_is_on(self):
        off = settings(short_sessions=0, office=[office('Company', 'Co A', free_time_only=0)])
        self.assertTrue(self.offered(off, '2026-12-14 10:00'))
        s = settings(short_sessions=0, office=[office('Company', 'Co A')])
        for when, yes in (('2026-12-14 08:59', True), ('2026-12-14 09:00', False), ('2026-12-14 17:59', False),
                          ('2026-12-14 18:00', True), ('2026-12-19 10:00', False), ('2026-12-20 10:00', True)):
            self.assertEqual(self.offered(s, when), yes, when)       # Saturday is an office day, Sunday is open
        s = settings(short_sessions=0, office=[office('Company', 'Co A', sat=1, sun=0)])
        self.assertTrue(self.offered(s, '2026-12-19 10:00'))
        self.assertFalse(self.offered(s, '2026-12-20 10:00'))

    def test_short_ones_in_office_hours_and_no_limit_outside(self):
        s = settings(office=[office('Company', 'Co A')])
        self.assertEqual(rules.decide(s, DEVICE, 'x', PEOPLE, at('2026-12-14 10:00')), {'short': True})
        self.assertEqual(rules.decide(s, DEVICE, 'x', PEOPLE, at('2026-12-14 20:00')), {'short': False})
        p = rules.policy(s, DEVICE, 'x', PEOPLE, at('2026-12-14 20:00'))
        self.assertEqual((p['ends_at'], p['end_reason'], p['warn_seconds'], p['idle_minutes']),
                         (unix('2026-12-15 09:00'), 'restricted-hours', 300, 10))     # the warning and the wipe as before
        p = rules.policy(s, DEVICE, 'x', PEOPLE, at('2026-12-19 20:00'))
        self.assertEqual(p['ends_at'], unix('2026-12-21 09:00'), 'over the Sunday to Monday')

    def test_the_answers_keep_their_form(self):
        s = settings(office=[office('Company', 'Co A')], holidays={'Co A': {self.MONDAY}})
        plain = settings()
        self.assertEqual(set(rules.offer(s, DEVICE, at('2026-12-14 10:00'))), {'personal', 'until'})
        self.assertEqual(set(rules.policy(s, DEVICE, 'x', PEOPLE, at('2026-12-14 10:00'))),
                         set(rules.policy(plain, DEVICE, 'x', PEOPLE, at('2026-12-14 10:00'))))

    def test_a_sites_own_row_that_is_off_means_open_all_day_there(self):
        company = office('Company', 'Co A')
        self.assertFalse(self.offered(settings(short_sessions=0, office=[company]), '2026-12-14 10:00'))
        s = settings(short_sessions=0, office=[company, office('Site', 'head office', free_time_only=0)])
        self.assertTrue(self.offered(s, '2026-12-14 10:00'))
        self.assertEqual(rules.policy(s, DEVICE, 'x', PEOPLE, at('2026-12-14 10:00'))['ends_at'], None)

    def test_the_older_rows_go_on_and_add_up_with_the_new_ones(self):
        lunch = hours('Site', 'Head office', '20:00', '21:00')
        s = settings(short_sessions=0, restricted=[lunch], office=[office('Company', 'Co A')])
        self.assertTrue(self.offered(s, '2026-12-14 10:00'), 'the site has a row of its own')
        self.assertFalse(self.offered(s, '2026-12-14 20:30'))
        s = settings(short_sessions=0, restricted=[lunch], office=[office('Site', 'Head office')])
        self.assertEqual([self.offered(s, f'2026-12-14 {t}') for t in ('10:00', '19:00', '20:30')], [False, True, False])

    def test_overnight_and_a_day_open_from_midnight_to_midnight(self):
        s = settings(short_sessions=0, office=[office('Company', 'Co A', '22:00', '06:00')])
        for when, yes in (('2026-12-14 21:59', True), ('2026-12-14 22:00', False), ('2026-12-15 05:59', False),
                          ('2026-12-15 06:00', True), ('2026-12-19 23:59', False), ('2026-12-20 00:00', True),
                          ('2026-12-20 23:59', True), ('2026-12-21 00:00', False)):
            self.assertEqual(self.offered(s, when), yes, when)
        # midnight is no new beginning: a session of the evening before ends at 22:00
        self.assertEqual(rules.offer(s, DEVICE, at('2026-12-14 12:00'))['until'], unix('2026-12-14 22:00'))
        self.assertEqual(rules.offer(s, DEVICE, at('2026-12-20 12:00'))['until'], unix('2026-12-21 00:00'))
        s = settings(short_sessions=0, office=[office('Company', 'Co A', '18:00', '00:00')])
        self.assertEqual([self.offered(s, w) for w in ('2026-12-14 23:59', '2026-12-15 00:00')], [False, True])

    def test_the_companys_holidays_and_the_tick_for_them(self):
        s = settings(short_sessions=0, office=[office('Company', 'Co A')], holidays={'Co A': {self.MONDAY}})
        self.assertTrue(self.offered(s, '2026-12-14 10:00'))
        self.assertFalse(self.offered(s, '2026-12-15 10:00'))
        self.assertEqual(rules.offer(s, DEVICE, at('2026-12-13 10:00'))['until'], unix('2026-12-15 09:00'))
        s = settings(short_sessions=0, office=[office('Company', 'Co A', holidays=0)], holidays={'Co A': {self.MONDAY}})
        self.assertFalse(self.offered(s, '2026-12-14 10:00'))
        s = settings(short_sessions=0, office=[office('Company', 'Co A')], holidays={'Co B': {self.MONDAY}})
        self.assertFalse(self.offered(s, '2026-12-14 10:00'), 'another company\'s')

    def test_the_thin_clients_own_time_zone(self):
        s = settings(short_sessions=0, office=[office('Company', 'Co A')], holidays={'Co A': {self.MONDAY}})
        moment = at('2026-12-14 20:00')                          # 01:30 on Tuesday in India
        self.assertEqual(rules.offer(s, DEVICE, moment.astimezone(IST))['until'], unix('2026-12-15 09:00', IST))
        self.assertFalse(rules.offer(s, DEVICE, at('2026-12-15 04:00').astimezone(IST))['personal'])    # 09:30 there

    def test_half_filled_rows_are_refused(self):
        def said(*rows):
            with self.assertRaises(rules.SettingError) as caught:
                rules.check({}, office=rows)
            return caught.exception.code, str(caught.exception)
        t = rules.TEXTS
        self.assertEqual(said(office('Site', 'X', start='')), ('tc_bad_time', t['time_missing']))
        self.assertEqual(said(office('Site', 'X', end=None, free_time_only=0)), ('tc_bad_time', t['time_missing']))
        self.assertEqual(said(office('Site', 'X', '09:00', '09:00'))[0], 'tc_bad_time')
        self.assertEqual(said(office('Site', 'X', '25:00'))[0], 'tc_bad_time')
        self.assertEqual(said(office('Site', ' ')), ('tc_bad_level', t['name_missing']))
        self.assertEqual(said(office('', 'X')), ('tc_bad_level', t['name_missing']))
        self.assertEqual(said(office('Site', 'X'), office('Site', 'x')),
                         ('tc_duplicate_site', t['listed_twice'].format(name='x')))
        rules.check({}, office=[office('Site', 'X'), office('Company', 'X'), office('Site', 'Y', '22:00', '06:00')])
        # written some other way: left out
        self.assertEqual(settings(office=[office('Site', 'X', end='')])['office'], {})

    def test_the_name_belongs_to_what_the_row_applies_to(self):
        both = {**office('Site', 'X'), 'company': 'Co A'}
        self.assertEqual(rules.office_name(both), ('Site', 'X'))
        self.assertEqual(rules.office_name({**both, 'applies_to': 'Company'}), ('Company', 'Co A'))
        self.assertEqual(rules.office_name({**both, 'applies_to': 'Role'}), ('Role', ''))

    @unittest.skipUnless(shutil.which('node'), 'node is not here')
    def test_the_pages_script_offers_the_sites_there_are_and_shows_the_notes_as_text(self):
        script = ROOT / ('erpnext_drive_integrations/cloud_integrations/doctype/thin_client_profile_settings/'
                         'thin_client_profile_settings.js')
        out = subprocess.run(['node', '-e', '''
            const on = {}, said = {};
            const frappe = {ui: {form: {on: (name, events) => { on[name] = events; }}},
                            utils: {escape_html: (t) => t.replace(/</g, '&lt;')}};
            new Function('frappe', require('fs').readFileSync(process.argv[1], 'utf8'))(frappe);
            const frm = {doc: {devices: [{site: 'Head office'}, {site: 'head office '}, {}], sites: [{site: 'Branch'}],
                               __onload: {holiday_notes: ['<b>', 'two']}},
                         set_intro: (text) => { said.intro = text; },
                         fields_dict: {office_hours: {grid: {update_docfield_property: (...a) => { said.sites = a; }}}}};
            on['Thin Client Profile Settings'].refresh(frm);
            frm.doc.devices.push({site: 'Depot'});
            const before = said.sites;
            on['Thin Client Device'].site(frm);
            console.log(JSON.stringify([said.intro, before, said.sites[2]]));''', str(script)],
            capture_output=True, text=True, check=True).stdout
        self.assertEqual(json.loads(out), ['&lt;b><br>two', ['site', 'options', ['Branch', 'Head office']],
                                           ['Branch', 'Depot', 'Head office']])

    def test_the_screen_matches_the_defaults(self):
        folder = ROOT / 'erpnext_drive_integrations/cloud_integrations/doctype'
        row = json.loads((folder / 'thin_client_office_hours/thin_client_office_hours.json').read_text())
        fields = {f['fieldname']: f for f in row['fields']}
        self.assertEqual(set(row['field_order']), set(fields))
        self.assertEqual({k: fields[k]['default'] for k in rules.OFFICE_TICKS},
                         {k: str(int(v)) for k, v in rules.OFFICE_TICKS.items()})
        self.assertEqual((fields['from_time']['default'], fields['to_time']['default']), ('09:00:00', '18:00:00'))
        screen = json.loads((folder / 'thin_client_profile_settings/thin_client_profile_settings.json').read_text())
        table = [f for f in screen['fields'] if f['fieldname'] == 'office_hours'][0]
        self.assertEqual((table['fieldtype'], table['options']), ('Table', row['name']))
        self.assertEqual([f['fieldname'] for f in screen['fields'] if 'short' in f['fieldname']],
                         ['short_sessions', 'short_minutes', 'short_per_day', 'short_gap_minutes'], 'no second copy')


class CompanyHolidays(unittest.TestCase):
    """What free_time.py reads from ERPNext and Frappe HR."""
    TODAY = datetime.date(2026, 12, 28)

    def setUp(self):
        self.companies, self.assigned, self.hr = {'Co A': 'List 26', 'Co B': None}, [], True
        self.lists = {'List 26': datetime.date(2026, 12, 31), 'List 27': datetime.date(2027, 12, 31)}
        self.days = [('List 26', '2026-12-29', 0), ('List 26', '2026-12-30', 1), ('List 27', '2027-01-01', 0),
                     ('List 26', '2026-01-26', 0)]
        self.devices = [{'device': DEVICE, 'site': 'Head office', 'company': 'Co A'}]

        def get_all(doctype, filters=None, fields=None, order_by=None, limit=None):
            if doctype == 'Company':
                return [{'name': n} for n in self.companies][:limit]
            if doctype == 'Holiday List Assignment':
                self.assertEqual((filters['applicable_for'], filters['docstatus']), ('Company', 1))
                return [{'holiday_list': n, 'from_date': d} for c, n, d in sorted(self.assigned, key=lambda r: r[2])
                        if c == filters['assigned_to']]
            self.assertEqual((doctype, filters['parenttype']), ('Holiday', 'Holiday List'))
            low, high = filters['holiday_date'][1]
            return [{'holiday_date': datetime.date.fromisoformat(d), 'is_half_day': h} for n, d, h in self.days
                    if n == filters['parent'] and low <= datetime.date.fromisoformat(d) <= high]
        db = types.SimpleNamespace(
            exists=lambda doctype, name: self.hr,
            get_value=lambda doctype, name, field: self.companies.get(name) if doctype == 'Company' else self.lists.get(name))
        self.logged, marks = [], []

        def mark(key, value, nx, ex):
            marks.append(key)
            return marks.count(key) == 1 or None
        patch = mock.patch.multiple(free_time.frappe, create=True, get_all=get_all, db=db,
                                    log_error=lambda **kw: self.logged.append(kw),
                                    cache=types.SimpleNamespace(make_key=lambda key: key, set=mark))
        patch.start()
        self.addCleanup(patch.stop)

    def read(self, *rows):
        return {c: {str(d) for d in days} for c, days in free_time.holidays(self.devices, rows, self.TODAY).items()}

    def notes(self, *rows, today=None):
        return free_time.notes(self.devices, rows, today or self.TODAY)

    def test_full_days_of_the_companys_list(self):
        self.assertEqual(self.read(office('Company', 'Co A')), {'Co A': {'2026-12-29'}}, 'a half day is an ordinary day')
        self.assertEqual(self.read(office('Site', 'HEAD office')), {'Co A': {'2026-12-29'}}, 'a site: its thin clients\' company')
        self.assertEqual(self.notes(office('Company', 'Co A')), [])

    def test_nothing_is_read_when_nobody_asks(self):
        with mock.patch.object(free_time.frappe, 'get_all', side_effect=AssertionError):
            self.assertEqual(self.read(), {})
            self.assertEqual(self.read(office('Company', 'Co A', free_time_only=0), office('Site', 'X', holidays=0)), {})

    def test_the_list_assigned_in_frappe_hr_counts_first_and_changes_with_the_year(self):
        self.assigned = [('Co A', 'List 26', datetime.date(2026, 1, 1)), ('Co A', 'List 27', datetime.date(2027, 1, 1))]
        self.companies['Co A'] = None
        self.assertEqual(self.read(office('Company', 'Co A')), {'Co A': {'2026-12-29', '2027-01-01'}})
        self.hr = False
        self.assertEqual(self.read(office('Company', 'Co A')), {'Co A': set()}, 'without Frappe HR only the company\'s own')

    def test_no_list_or_one_that_ran_out_counts_as_ordinary_days_and_is_said(self):
        t = rules.TEXTS
        self.assertEqual(self.read(office('Company', 'Co B')), {'Co B': set()})
        self.assertEqual(self.notes(office('Company', 'Co B')), [t['no_list'].format(name='Co B')])
        late = datetime.date(2027, 1, 1)
        self.assertEqual(self.notes(office('Company', 'Co A'), today=late),
                         [t['list_ended'].format(name='Co A', day='31 Dec 2026')])
        self.assertEqual(self.notes(office('Company', 'Co A', holidays=0), office('Company', 'Co B', free_time_only=0)), [])

    def test_a_thin_client_without_a_company(self):
        self.devices[0]['company'] = ''
        row = office('Site', 'Head office')
        self.assertEqual(self.read(row), {})
        self.assertEqual(self.notes(row), [rules.TEXTS['no_company'].format(name='Head office')])
        del self.companies['Co B']
        self.assertEqual(self.read(row), {'Co A': {'2026-12-29'}, '': {'2026-12-29'}}, 'the only company there is')
        self.assertEqual(self.notes(row), [])

    def test_a_failure_never_stops_an_answer_or_the_settings_page_and_is_logged_once_an_hour(self):
        with mock.patch.object(free_time.frappe, 'get_all', side_effect=RuntimeError):
            self.assertEqual(self.read(office('Company', 'Co A')), {})
            self.assertEqual(self.read(office('Company', 'Co A')), {})
        with mock.patch.object(free_time.frappe.db, 'get_value', side_effect=RuntimeError):
            self.assertEqual(self.notes(office('Company', 'Co A')), [])
        self.assertEqual(len(self.logged), 1)
        free_time.frappe.cache.set = mock.Mock(side_effect=RuntimeError)
        with mock.patch.object(free_time.frappe, 'get_all', side_effect=RuntimeError):
            self.assertEqual(self.read(office('Company', 'Co A')), {}, 'nor without the cache')


# ---------- the calls, end to end on a small Frappe ----------

class CallsBase(unittest.TestCase):
    T0 = int(at('2026-12-14 10:00').timestamp())

    def setUp(self):
        FRAPPE.store.rows.clear()
        FRAPPE.store.transfers.clear()
        FRAPPE.single = {'devices': [{'device': 'thinclient-a1b2c3', 'site': 'Head office', 'company': 'Co A'}],
                         'sites': [], 'restricted_hours': []}
        FRAPPE.roles = {'ann@example.com': ['Employee', ROLE], 'boss@example.com': ['System Manager', ROLE],
                        'reader@example.com': ['HR Manager', ROLE]}
        FRAPPE.local.response = {}
        FRAPPE.session.user = 'ann@example.com'
        self.now = self.T0
        api.clock = lambda: self.now

    def ticket(self, profile='work', sid=SID, user='ann@example.com', tz='UTC', device='thinclient-a1b2c3'):
        FRAPPE.session.user = user
        FRAPPE.local.response = {}
        return api.ticket(profile, sid, device, tz)

    def event(self, ticket, kind, at_, reason=None):
        FRAPPE.local.response = {}
        FRAPPE.session.user = 'Guest'
        return api.event(ticket, kind, at_, reason)

    def row(self, sid=SID):
        return api._load(sid)


class Calls(CallsBase):

    def test_offer_says_only_yes_or_no_and_until_when(self):
        self.assertEqual(set(api.offer('thinclient-a1b2c3', 'UTC')), {'personal', 'until', 'keep', 'ticket_proof'})
        from erpnext_drive_integrations.thinclient_sessions import ticket_proof
        for mode, told in (('off', 'off'), ('watch', 'off'), ('on', 'on')):   # a guest never learns of 'watch'
            with mock.patch.object(ticket_proof, 'mode', return_value=mode):
                self.assertEqual(api.offer('thinclient-a1b2c3', 'UTC')['ticket_proof'], told)
        self.assertEqual(api.offer('Bad name', 'UTC'), {'personal': False, 'until': None})

    def test_a_work_session_is_logged_from_start_to_sign_out(self):
        answer = self.ticket('work')
        self.assertTrue(answer['ok'])
        row = self.row()
        self.assertEqual((row['profile'], row['device'], row['site'], row['status'], row['started']),
                         ('Work', 'thinclient-a1b2c3', 'Head office', 'open', self.T0))
        self.assertEqual(self.event(answer['ticket'], 'start', self.T0), {'ok': True, 'policy': {}})
        self.now += 300
        self.event(answer['ticket'], 'beat', self.now)
        self.now += 300
        self.event(answer['ticket'], 'end', self.now, 'sign-out')
        row = self.row()
        self.assertEqual((row['status'], row['reason'], row['duration']), ('ended', 'sign-out', 600))
        self.assertEqual(len(FRAPPE.store.rows), 1)

    def test_a_personal_session_and_every_end_reason(self):
        for n, reason in enumerate(rules.END_REASONS):
            sid = f'{n:032x}'
            answer = self.ticket('personal', sid)
            self.assertTrue(answer['ok'], answer)
            self.assertEqual((answer['short'], answer['policy']['allowed']), (False, True))
            got = self.event(answer['ticket'], 'start', self.now)
            self.assertEqual(got['policy']['idle_minutes'], 10)
            self.assertTrue(got['policy']['allowed'])
            self.event(answer['ticket'], 'end', self.now + 60, reason)
            row = self.row(sid)
            self.assertEqual((row['profile'], row['reason'], row['duration']), ('Personal', reason, 60))
        bad = self.event(answer['ticket'], 'end', self.now, 'time-window')
        self.assertEqual(bad['error'], 'tc_bad_request')

    def test_without_the_role_or_at_a_site_switched_off_nothing_is_written(self):
        FRAPPE.roles['ann@example.com'] = ['Employee']
        answer = self.ticket('personal')
        self.assertEqual((answer['ok'], answer['error']), (False, 'tc_personal_not_for_you'))
        self.assertEqual(FRAPPE.local.response['http_status_code'], 403)
        self.assertEqual(FRAPPE.store.rows, {})
        FRAPPE.roles['ann@example.com'] = ['Employee', ROLE]
        FRAPPE.single['sites'] = [{'site': 'Head office', 'personal': 0}]
        self.assertEqual(self.ticket('personal')['error'], 'tc_personal_off')
        self.assertEqual(api.offer('thinclient-a1b2c3', 'UTC'), {'personal': False, 'until': None, 'keep': True, 'ticket_proof': 'off'})
        self.assertTrue(self.ticket('work')['ok'])          # Work is never refused by Personal's rules

    def test_removing_the_role_ends_a_running_session_at_its_next_beat(self):
        answer = self.ticket('personal')
        self.assertTrue(self.event(answer['ticket'], 'start', self.now)['policy']['allowed'])
        FRAPPE.roles['ann@example.com'] = ['Employee']
        self.now += 300
        got = self.event(answer['ticket'], 'beat', self.now)['policy']
        self.assertEqual((got['allowed'], got['ends_at']), (False, None))

    def test_the_answers_carry_the_servers_clock_so_the_end_can_be_counted(self):
        FRAPPE.single.update(restricted_hours=[hours('Site', 'Head office', '09:00', '17:00')], short_sessions=1)
        first = self.ticket('personal')
        for passed, kind in ((0, None), (0, 'start'), (120, 'beat')):
            self.now += passed
            got = self.event(first['ticket'], kind, self.now - 7200)['policy'] if kind else first['policy']      # a PC two hours behind
            self.assertIs(type(got['now']), int, kind)
            self.assertEqual((got['now'], got['ends_at'] - got['now']), (self.now, 300 - passed), kind)
        FRAPPE.roles['ann@example.com'] = ['Employee']
        self.assertEqual(self.event(first['ticket'], 'beat', self.now)['policy']['now'], self.now, 'also when it may not go on')

    def test_a_second_ticket_counts_from_the_servers_time_too(self):
        FRAPPE.single.update(restricted_hours=[hours('Site', 'Head office', '09:00', '17:00')], short_sessions=1)
        for n, off in enumerate((-7200, 90), 1):      # a PC two hours behind, and one ahead
            began = self.now
            self.event(self.ticket('personal', f'{n:032x}')['ticket'], 'start', self.now + off)
            self.assertEqual(self.row(f'{n:032x}')['started'], min(began, began + off), 'the record has the earlier start that the PC tells')
            self.now += 60
            again = self.ticket('personal', f'{n:032x}')
            self.assertEqual(rules.read_ticket(api._key(), again['ticket'], self.now, 24)['t'], began)
            for got in (again['policy'], self.event(again['ticket'], 'beat', self.now + off)['policy']):
                self.assertEqual(got['ends_at'] - got['now'], 240, off)
            self.event(again['ticket'], 'end', self.now + off, 'short-session')
            self.now += 31 * 60

    def test_restricted_hours_and_short_sessions_end_to_end(self):
        FRAPPE.single.update(restricted_hours=[hours('Site', 'Head office', '09:00', '17:00')], short_sessions=0)
        self.assertEqual(api.offer('thinclient-a1b2c3', 'UTC'), {'personal': False, 'until': None, 'keep': True, 'ticket_proof': 'off'})
        self.assertEqual(self.ticket('personal')['error'], 'tc_personal_outside_hours')
        FRAPPE.single['short_sessions'] = 1
        self.assertTrue(api.offer('thinclient-a1b2c3', 'UTC')['personal'])
        first = self.ticket('personal', f'{1:032x}')
        self.assertEqual((first['short'], first['policy']['ends_at'], first['policy']['end_reason'],
                          first['policy']['warn_seconds']), (True, self.now + 300, 'short-session', 60))
        self.assertTrue(self.row(f'{1:032x}')['short'])
        self.assertEqual(rules.read_ticket(api._key(), first['ticket'], self.now, 24)['h'], 1)
        self.event(first['ticket'], 'start', self.now)
        self.assertEqual(self.ticket('personal', f'{2:032x}')['error'], 'tc_short_gap')      # one still open
        self.now += 300
        self.event(first['ticket'], 'end', self.now, 'short-session')
        self.now += 29 * 60
        self.assertEqual(self.ticket('personal', f'{2:032x}')['error'], 'tc_short_gap')
        for n in (2, 3):
            self.now += 60
            answer = self.ticket('personal', f'{n:032x}')
            self.assertTrue(answer['short'], answer)
            self.now += 300
            self.event(answer['ticket'], 'end', self.now, 'short-session')
            self.now += 30 * 60
        self.assertEqual(self.ticket('personal', f'{4:032x}')['error'], 'tc_short_limit')
        self.assertTrue(self.ticket('work', f'{5:032x}')['ok'])           # Work is not limited
        # a short row lost on the server is written again as a short one
        FRAPPE.store.rows.pop(f'{1:032x}')
        self.event(first['ticket'], 'end', self.T0 + 300, 'short-session')
        self.assertTrue(self.row(f'{1:032x}')['short'])

    def test_free_time_end_to_end(self):
        FRAPPE.single.update(office_hours=[office('Company', 'Co A')], short_sessions=0)
        with mock.patch.object(free_time, 'dates', return_value=frozenset()), \
                mock.patch.object(free_time, 'only_company', return_value=''):
            self.assertEqual(api.offer('thinclient-a1b2c3', 'UTC'), {'personal': False, 'until': None, 'keep': True, 'ticket_proof': 'off'})
            self.assertEqual(self.ticket('personal')['error'], 'tc_personal_outside_hours')
            self.assertTrue(self.ticket('work', SID2)['ok'])
        with mock.patch.object(free_time, 'dates', return_value=frozenset({datetime.date(2026, 12, 14)})), \
                mock.patch.object(free_time, 'only_company', return_value=''):
            answer = self.ticket('personal')
            self.assertEqual((answer['short'], answer['policy']['ends_at']), (False, unix('2026-12-15 09:00')))

    def test_a_session_crossing_into_restricted_hours(self):
        FRAPPE.single['restricted_hours'] = [hours('Site', 'Head office', '12:00', '13:00')]
        answer = self.ticket('personal')                                       # 10:00
        got = self.event(answer['ticket'], 'start', self.now)['policy']
        self.assertEqual((got['ends_at'], got['end_reason'], got['warn_seconds']),
                         (unix('2026-12-14 12:00'), 'restricted-hours', 300))
        # the admin adds restricted hours that are already on: five minutes from now, kept across beats
        FRAPPE.single['restricted_hours'] = [hours('Site', 'Head office', '09:00', '13:00')]
        self.now += 600
        got = self.event(answer['ticket'], 'beat', self.now)['policy']
        self.assertEqual((got['ends_at'], got['warn_seconds']), (self.now + 300, 300))
        planned = got['ends_at']
        self.now += 120
        self.assertEqual(self.event(answer['ticket'], 'beat', self.now)['policy']['ends_at'], planned)
        self.event(answer['ticket'], 'end', planned, 'restricted-hours')
        self.assertEqual(self.row()['reason'], 'restricted-hours')


class Role(unittest.TestCase):
    def setUp(self):
        FRAPPE.single = {}
        FRAPPE.roles = {'old@example.com': ['Employee'], 'has@example.com': [ROLE], 'Administrator': ['System Manager']}
        FRAPPE.users = ['Guest', 'Administrator', 'old@example.com', 'has@example.com', 'web@example.com']
        FRAPPE.existing_roles = set()
        FRAPPE.inserted = []

    def test_everyone_gets_it_once_at_the_first_migrate(self):
        self.assertEqual(setup.install(), 2)
        self.assertEqual(FRAPPE.inserted, [{'doctype': 'Role', 'role_name': ROLE, 'desk_access': 0}])
        for user in ('old@example.com', 'has@example.com', 'web@example.com'):
            self.assertEqual(FRAPPE.roles[user].count(ROLE), 1, user)
        self.assertNotIn('Guest', FRAPPE.roles)
        self.assertNotIn(ROLE, FRAPPE.roles['Administrator'])
        self.assertEqual(FRAPPE.single['role_backfill_done'], 1)
        # the admin takes it from someone; the next migrate does not give it back
        FRAPPE.roles['old@example.com'].remove(ROLE)
        FRAPPE.users.append('later@example.com')
        self.assertEqual(setup.install(), 0)
        self.assertNotIn(ROLE, FRAPPE.roles['old@example.com'])

    def test_the_settings_defaults_are_stored_and_never_overwritten(self):
        """P311 test-site finding (20 December 2026): the form showed 0 for idle_minutes, retention_days and
        localsend_retention_days, never stored; the migrate stores each missing setting's default."""
        FRAPPE.single = {'role_backfill_done': 1, 'idle_minutes': 25}
        added = setup.store_defaults()
        self.assertEqual(FRAPPE.single['idle_minutes'], 25)                  # the admin's value stays
        self.assertEqual((FRAPPE.single['retention_days'], FRAPPE.single['localsend_retention_days']), (90, 365))
        self.assertEqual(FRAPPE.single['short_sessions'], 1)
        self.assertNotIn('idle_minutes', added)
        self.assertEqual(setup.store_defaults(), [])                         # the next migrate: nothing to add
        setup.install()
        self.assertEqual(FRAPPE.single['localsend_retention_days'], 365)

    def test_a_new_person_gets_it_when_created(self):
        class User(dict):
            name = 'new@example.com'

            def append(self, field, row):
                self.setdefault(field, []).append(row)
        doc = User(email='new@example.com', roles=[{'role': 'Employee'}])
        setup.give_role(doc)                    # before the first migrate the role does not exist: nothing
        self.assertEqual(doc['roles'], [{'role': 'Employee'}])
        setup.ensure_role()
        setup.give_role(doc)
        setup.give_role(doc)
        self.assertEqual(doc['roles'], [{'role': 'Employee'}, {'role': ROLE}])
        guest = User(roles=[])
        guest.name = 'Guest'
        setup.give_role(guest)
        self.assertEqual(guest['roles'], [])

    def test_the_hooks(self):
        from erpnext_drive_integrations.thinclient_sessions import hooks
        box = 'erpnext_drive_integrations.thinclient_sessions.guest_box.'
        self.assertEqual(hooks.doc_events, {'User': {'before_insert': 'erpnext_drive_integrations.thinclient_sessions.setup.give_role',
                                                     'after_delete': box + 'user_deleted', 'before_rename': box + 'user_renames', 'after_rename': box + 'user_renamed'}, 'Employee': {'on_update': box + 'employee_saved'}})
        self.assertIn(box + 'purge', hooks.scheduler_events['daily'])
        self.assertIn('erpnext_drive_integrations.thinclient_sessions.setup.install', hooks.after_migrate)

    def test_removing_it_hides_personal(self):
        s = settings()
        self.assertTrue(rules.decide(s, DEVICE, 'x@example.com', [ROLE], at('2026-12-14 10:00')) == {'short': False})
        with self.assertRaises(rules.Refused):
            rules.decide(s, DEVICE, 'x@example.com', ['Employee'], at('2026-12-14 10:00'))


class CallsMore(CallsBase):


    def test_a_guest_or_a_bad_request_gets_no_ticket(self):
        self.assertEqual(self.ticket(user='Guest')['error'], 'tc_not_signed_in')
        self.assertEqual(self.ticket(sid='XYZ')['error'], 'tc_bad_request')
        self.assertEqual(self.ticket(profile='admin')['error'], 'tc_bad_request')

    def test_resends_change_nothing(self):
        answer = self.ticket('work')
        self.assertEqual(self.ticket('work')['ticket'], answer['ticket'])      # the Desk asked twice: same ticket
        self.assertEqual(self.ticket('work', user='boss@example.com')['error'], 'tc_session_taken')
        self.now = self.T0 + 900
        for _ in range(3):
            self.event(answer['ticket'], 'start', self.T0)
        self.event(answer['ticket'], 'beat', self.T0 + 300)
        self.event(answer['ticket'], 'beat', self.T0 + 200)      # an older beat arriving late
        self.assertEqual(self.row()['last_seen'], self.T0 + 300)
        self.event(answer['ticket'], 'end', self.T0 + 600, 'sign-out')
        first = self.row()
        self.event(answer['ticket'], 'end', self.T0 + 900, 'restart')    # resent, or a later end: no change
        self.event(answer['ticket'], 'start', self.T0)
        self.assertEqual(self.row(), first)
        self.assertEqual(len(FRAPPE.store.rows), 1)

    def test_a_cut_connection_then_the_resend(self):
        """The ticket row exists; the thin client's start and end arrive late, together, after the network is back;
        an end for a row the server never saw (deleted) writes it again from the ticket, once."""
        answer = self.ticket('work')
        self.now = self.T0 + 3 * 3600
        self.event(answer['ticket'], 'start', self.T0)
        self.event(answer['ticket'], 'end', self.T0 + 1800, 'sign-out')
        self.event(answer['ticket'], 'end', self.T0 + 1800, 'sign-out')
        row = self.row()
        self.assertEqual((row['started'], row['ended'], row['duration']), (self.T0, self.T0 + 1800, 1800))
        FRAPPE.store.rows.clear()
        FRAPPE.store.transfers.clear()
        self.event(answer['ticket'], 'end', self.T0 + 1800, 'sign-out')
        self.event(answer['ticket'], 'end', self.T0 + 1800, 'sign-out')
        self.assertEqual(len(FRAPPE.store.rows), 1)
        self.assertEqual(self.row()['reason'], 'sign-out')

    def test_a_forged_ticket_is_refused(self):
        self.ticket('work')
        got = self.event('v1.e30.AAAA', 'start', self.T0)
        self.assertEqual((got['ok'], got['error']), (False, 'tc_bad_ticket'))
        self.assertEqual(FRAPPE.local.response['http_status_code'], 403)

    def test_an_old_ticket_adds_nothing_and_the_setting_counts(self):
        t = self.ticket('work')['ticket']
        self.now = self.T0 + 23 * 3600 + 59 * 60
        self.assertTrue(self.event(t, 'beat', self.now)['ok'])
        FRAPPE.store.rows.clear()                           # deleted: an old ticket must not write it again
        self.now = self.T0 + 24 * 3600 + 60
        got = self.event(t, 'beat', self.now)
        self.assertEqual((got['ok'], got['error']), (False, 'tc_old_ticket'))
        self.assertEqual(FRAPPE.local.response['http_status_code'], 403)
        self.assertEqual(FRAPPE.store.rows, {})
        FRAPPE.single['ticket_max_hours'] = 48              # out of range: the 24-hour default is kept
        try:
            self.assertEqual(self.event(t, 'beat', self.now)['error'], 'tc_old_ticket')
            FRAPPE.single['ticket_max_hours'] = 1           # the admin's shorter limit is applied
            self.now = self.T0 + 3601
            self.assertEqual(self.event(t, 'beat', self.now)['error'], 'tc_old_ticket')
            self.now = self.T0 + 3599
            self.assertTrue(self.event(t, 'beat', self.now)['ok'])
        finally:
            FRAPPE.single.pop('ticket_max_hours')

    def test_a_clock_far_ahead_is_held_back(self):
        answer = self.ticket('work')
        self.event(answer['ticket'], 'end', self.T0 + 10 ** 7, 'sign-out')
        self.assertEqual(self.row()['ended'], self.T0 + rules.CLOCK_AHEAD_SECONDS)

    def test_a_new_session_on_the_same_thin_client_closes_the_last_as_unknown(self):
        first = self.ticket('work')
        self.event(first['ticket'], 'beat', self.T0 + 120)
        self.now = self.T0 + 3600                               # the power was cut; the PC starts again
        self.ticket('work', SID2)
        old = self.row()
        self.assertEqual((old['status'], old['reason'], old['ended']), ('ended', 'unknown', self.T0 + 120))
        # the thin client kept the end and sends it after the restart: "restart" replaces "unknown"
        self.event(first['ticket'], 'end', self.T0 + 120, 'restart')
        self.assertEqual(self.row()['reason'], 'restart')

    def test_the_stale_job(self):
        answer = self.ticket('personal')
        self.event(answer['ticket'], 'beat', self.T0 + 60)
        self.now = self.T0 + 60 + 29 * 60
        self.assertEqual(api.close_stale(), 0)
        self.now = self.T0 + 60 + 30 * 60
        self.assertEqual(api.close_stale(), 1)
        row = self.row()
        self.assertEqual((row['status'], row['reason'], row['ended'], row['duration']),
                         ('ended', 'unknown', self.T0 + 60, 60))

    def test_the_retention_job(self):
        for n, days_ago in enumerate((10, 89, 91, 400)):
            self.now = self.T0 - days_ago * 86400
            self.ticket('work', f'{n:032x}')
        self.now = self.T0
        self.assertEqual(api.purge(), 2)
        self.assertEqual(sorted(FRAPPE.store.rows), [f'{0:032x}', f'{1:032x}'])
        FRAPPE.single['retention_days'] = 5              # out of range: the default 90 is kept
        self.assertEqual(api.purge(), 0)
        FRAPPE.single['retention_days'] = 30
        self.assertEqual(api.purge(), 1)
        self.assertEqual(rules.purge_before(1000 * 86400, 1), 910 * 86400)   # clamped to the default

    def test_live_lists_only_current_personal_sessions(self):
        work = self.ticket('work', SID, device='thinclient-other')
        personal = self.ticket('personal', SID2)
        quiet = self.ticket('personal', 'c' * 32, user='boss@example.com', device='thinclient-third')
        FRAPPE.store.rows['c' * 32].update(last_seen=api._dt(self.T0 - 20 * 60))     # not heard from for 20 minutes
        ended = self.ticket('personal', 'd' * 32, user='reader@example.com', device='thinclient-fourth')
        self.event(ended['ticket'], 'end', self.T0, 'idle')
        self.assertTrue(work['ok'] and personal['ok'] and quiet['ok'])
        FRAPPE.session.user = 'boss@example.com'
        got = api.live()['sessions']
        self.assertEqual([(s['session_id'], s['user'], s['site']) for s in got],
                         [(SID2, 'ann@example.com', 'Head office')])
        self.assertEqual(set(got[0]), {'session_id', 'user', 'full_name', 'profile', 'device', 'site', 'started',
                                       'last_seen', 'ended', 'duration', 'reason', 'reason_name', 'short',
                                       'status'})

    def test_totals_per_person_per_day_and_week(self):
        monday = int(at('2026-12-14 00:00').timestamp())
        spans = [('Work', monday + 9 * 3600, monday + 13 * 3600), ('Personal', monday + 13 * 3600,
                 monday + 13 * 3600 + 1800), ('Work', monday + 86400 + 9 * 3600, monday + 86400 + 10 * 3600),
                 ('Work', monday - 3600, monday + 3600)]                 # across Sunday midnight
        for n, (profile, start, end) in enumerate(spans):
            self.now = start
            answer = self.ticket(profile.lower(), f'{n:032x}')
            self.now = end
            self.event(answer['ticket'], 'end', end, 'sign-out')
        FRAPPE.session.user = 'boss@example.com'
        self.now = monday + 86400 + 12 * 3600                            # Tuesday noon
        day = api.totals('day')['people']
        self.assertEqual([(p['user'], p['Work'], p['Personal']) for p in day], [('ann@example.com', 3600, 0)])
        week = api.totals('week')['people']
        self.assertEqual([(p['user'], p['Work'], p['Personal']) for p in week],
                         [('ann@example.com', 4 * 3600 + 3600 + 3600, 1800)])
        self.assertEqual(week[0]['full_name'], 'Ann Example')
        with self.assertRaises(ValidationError):
            api.totals('year')

    def test_only_readers_read(self):
        self.ticket('work')
        for user in ('ann@example.com', 'reader@example.com', 'Guest'):
            FRAPPE.session.user = user
            for call in (api.live, api.totals, api.sessions):
                with self.assertRaises(PermissionError_) as caught:
                    call()
                self.assertIn('tc_not_allowed', str(caught.exception))
        FRAPPE.single['log_reader_roles'] = 'HR Manager'
        FRAPPE.session.user = 'reader@example.com'
        self.assertEqual(len(api.sessions()['sessions']), 1)
        FRAPPE.session.user = 'boss@example.com'                 # System Manager always reads
        self.assertEqual(api.sessions(limit=1)['sessions'][0]['profile'], 'Work')


class OpenedAgain(CallsBase):
    """A session the server closed for silence opens again at its own next beat (P198), and at nothing else."""

    def setUp(self):
        super().setUp()
        FRAPPE.enabled = {'ann@example.com': 1, 'boss@example.com': 1}
        FRAPPE.store.locked, FRAPPE.store.at_lock, FRAPPE.store.locked_reads = [], lambda: None, []
        self.signin, self.stands, self.asked, self.enforced = 'key-1', True, [], True

        def current(key, user):
            self.asked.append((key, user))
            if isinstance(self.stands, Exception):
                raise self.stands
            return self.stands
        portal = types.ModuleType('erpnext_drive_integrations.portal')
        portal.sso = types.SimpleNamespace(enabled=lambda: self.enforced, computer_session=lambda: self.signin,
                                           computer_session_current=current)
        patch = mock.patch.dict(sys.modules, {'erpnext_drive_integrations.portal': portal})
        patch.start()
        self.addCleanup(patch.stop)

    def silent(self, profile='work', **more):
        """Heard from until 10:10, closed by the hourly job at 11:00, and now it is 11:30."""
        self.now = self.T0
        self.t = self.ticket(profile, **more)['ticket']
        self.now = self.T0 + 600
        self.event(self.t, 'beat', self.now)
        self.now = self.T0 + 3600
        self.assertEqual(api.close_stale(), 1)
        self.now = self.T0 + 5400

    def beat(self, at_=None):
        return self.event(self.t, 'beat', self.now if at_ is None else at_)

    def final(self):
        before = dict(self.row())
        self.assertTrue(self.beat()['ok'])
        self.assertEqual(self.row(), before)
        self.assertEqual(before['status'], 'ended')

    def test_a_beat_opens_it(self):
        self.silent()
        self.assertEqual(self.beat(), {'ok': True, 'policy': {}})        # the answer is as before
        row = self.row()
        self.assertEqual((row['status'], row['ended'], row['reason'], row['closed_by_server'], row['duration'],
                          row['last_seen']), ('open', None, '', False, 0, self.now))
        self.assertEqual(self.asked, [('key-1', 'ann@example.com')] * 2, 'also behind the lock')
        self.assertEqual(api.close_stale(), 0)
        self.now += 600                                                   # it can end, as any other
        self.event(self.t, 'end', self.now, 'sign-out')
        self.assertEqual((self.row()['reason'], self.row()['duration']), ('sign-out', 6000))
        self.final()

    def test_again_after_a_second_break(self):
        self.silent()
        self.beat()
        self.now += 3600
        self.assertEqual(api.close_stale(), 1)
        self.beat()
        self.assertEqual(self.row()['status'], 'open')

    def test_only_a_beat(self):
        self.silent()
        before = self.row()
        for kind, reason in (('start', None), ('end', 'unknown')):
            self.event(self.t, kind, self.now, reason)
            self.assertEqual(self.row(), before)

    def test_what_the_web_window_sends_is_taken_again(self):
        """`ask_from_pc`, `mark_for_pc` and `blocked` all read the ticket through this one."""
        from erpnext_drive_integrations.thinclient_sessions import web_sites_api
        self.silent()
        self.assertEqual(web_sites_api._work_ticket({'ticket': self.t})[1]['error'], 'tc_session_ended')
        self.beat()
        claim, refusal = web_sites_api._work_ticket({'ticket': self.t})
        self.assertEqual((claim['u'], refusal), ('ann@example.com', None))

    def test_a_beat_kept_from_long_ago_says_nothing_about_now(self):
        self.silent()
        self.beat(self.now - 1800)
        self.assertEqual(self.row()['status'], 'ended')
        self.beat(self.now - 1799)
        self.assertEqual(self.row()['status'], 'open')

    def test_an_end_the_thin_client_said_is_final(self):
        for reason in rules.END_REASONS:
            FRAPPE.store.rows.clear()
            self.now = self.T0
            self.t = self.ticket()['ticket']
            self.event(self.t, 'end', self.T0 + 60, reason)
            self.now += 600
            self.final()

    def test_a_late_end_replaces_the_silence_and_is_final(self):
        self.silent()
        self.event(self.t, 'end', self.T0 + 1200, 'sign-out')
        self.final()

    def test_a_newer_session_on_that_thin_client_is_final(self):
        self.silent()
        newer = self.ticket(sid=SID2, user='boss@example.com')['ticket']
        self.final()
        self.event(newer, 'end', self.now, 'sign-out')
        self.final()                                                      # also when that one is over
        FRAPPE.store.rows[SID2]['started_at'] = api._dt(self.T0 - 7200)   # and when its PC's clock was behind
        self.final()

    def test_a_newer_session_that_closed_it_is_final(self):
        self.t = self.ticket()['ticket']
        self.now += 60
        self.ticket(sid=SID2, user='boss@example.com')
        self.assertTrue(self.row()['closed_by_server'])
        self.final()

    def test_a_newer_session_under_the_thin_clients_other_name_is_final(self):
        FRAPPE.session.user = 'ann@example.com'
        self.t = api.ticket('work', SID, 'thinclient-a1b2c3', 'UTC', was='thinclient-old')['ticket']
        self.now += 3600
        self.assertEqual(api.close_stale(), 1)
        self.ticket(sid=SID2, user='boss@example.com', device='thinclient-old')
        self.final()

    def test_a_newer_session_of_the_person_elsewhere_is_final(self):
        self.silent()
        self.ticket(sid=SID2, device='thinclient-other')
        self.final()

    def test_an_older_session_or_somebody_elses_elsewhere_does_not_matter(self):
        self.now = self.T0 - 7200
        self.ticket(sid='c' * 32, device='thinclient-other')
        self.ticket(sid='d' * 32, user='boss@example.com')
        self.now = self.T0
        self.t = self.ticket()['ticket']
        self.ticket(sid=SID2, user='boss@example.com', device='thinclient-other')
        self.now += 3600
        api.close_stale()
        self.beat()
        self.assertEqual(self.row()['status'], 'open')

    def test_a_sign_in_that_no_longer_stands_is_final(self):
        self.silent()
        for stands in (False, None, OSError('the registry cannot be read')):
            self.stands = stands
            self.final()

    def test_a_session_without_its_sign_in_is_final(self):
        self.signin = None
        self.silent()
        self.final()
        self.assertEqual(self.asked, [])

    def test_asking_the_ticket_again_keeps_the_newer_sign_in_of_the_same_person(self):
        self.silent()
        self.signin = 'key-2'
        self.ticket()
        self.assertEqual(self.row()['status'], 'ended', 'only the beat opens')
        self.signin = None
        self.ticket()
        self.beat()
        self.assertEqual(set(self.asked), {('key-2', 'ann@example.com')})

    def test_a_site_without_the_sign_in_service_has_only_its_own_rows(self):
        self.enforced = False
        self.silent()
        self.beat()
        self.assertEqual(self.row()['status'], 'open')

    def test_an_account_switched_off_is_final(self):
        self.silent()
        for enabled in ({'ann@example.com': 0}, {}):
            FRAPPE.enabled = enabled
            self.final()

    def test_a_ticket_of_somebody_else_or_too_old_opens_nothing(self):
        self.silent()
        mine = self.t
        self.t = rules.make_ticket(api._key(), SID, 'boss@example.com', 'work', 'thinclient-a1b2c3', 'UTC', self.T0)
        self.assertEqual(self.beat()['error'], 'tc_bad_ticket')
        self.t = 'v1.e30.AAAA'
        self.assertEqual(self.beat()['error'], 'tc_bad_ticket')
        self.t, self.now = mine, self.T0 + 25 * 3600
        self.assertEqual(self.beat()['error'], 'tc_old_ticket')
        self.assertEqual(self.row()['status'], 'ended')

    def test_a_beat_never_writes_open_over_a_sign_out(self):
        """The end comes in between the beat's arrival and its reading: read behind the lock, the end stays."""
        for closed in (False, True):
            with self.subTest(closed_by_the_server=closed):
                FRAPPE.store.rows.clear()
                self.silent()
                if not closed:
                    self.beat()
                steps = []

                def at_lock():
                    FRAPPE.store.at_lock = lambda: None
                    steps.append('lock')
                    FRAPPE.store.rows[SID].update(status='ended', end_reason='sign-out', closed_by_server=0)
                FRAPPE.store.at_lock = at_lock
                with mock.patch.object(FRAPPE.db, 'commit', lambda: steps.append('commit')):
                    self.assertTrue(self.beat()['ok'])
                self.assertEqual(steps, ['commit', 'lock'], 'the row is the first thing read')
                self.assertEqual((self.row()['status'], self.row()['reason']), ('ended', 'sign-out'))

    def test_a_sign_out_during_a_deadlock_stays(self):
        self.silent()
        real = FRAPPE.db.get_values

        def deadlock(*a, **k):
            if k.get('for_update'):
                raise FRAPPE.QueryDeadlockError
            return real(*a, **k)

        def undone():
            FRAPPE.store.rows[SID].update(status='ended', end_reason='sign-out', closed_by_server=0)
        with mock.patch.object(FRAPPE.db, 'get_values', deadlock), mock.patch.object(FRAPPE.db, 'rollback', undone):
            self.assertTrue(self.beat()['ok'])
        self.assertEqual(self.row()['reason'], 'sign-out')

    def test_an_event_the_database_undid_is_written_once_more(self):
        self.silent()
        self.beat()
        for times in (1, 2):
            real, left = api._save, [times]

            def stopped(row):
                left[0] -= 1
                if left[0] >= 0:
                    raise FRAPPE.QueryDeadlockError
                real(row)
            self.now += 60
            with mock.patch.object(api, '_save', stopped), mock.patch.object(FRAPPE.db, 'rollback') as back:
                if times == 1:
                    self.assertTrue(self.beat()['ok'])
                    self.assertEqual(self.row()['last_seen'], self.now)
                else:
                    self.assertRaises(FRAPPE.QueryDeadlockError, self.beat)
            self.assertEqual(back.call_count, times)

    def test_the_hourly_job_closes_a_replaced_session_that_is_still_heard_from(self):
        self.silent()
        self.beat()
        with mock.patch.object(api, '_close', side_effect=RuntimeError):
            self.ticket(sid=SID2, user='boss@example.com')
        self.ticket(sid='c' * 32, device='thinclient-other')
        self.now += 60
        self.beat()
        self.assertEqual(self.row()['status'], 'open')
        self.assertEqual(api.close_stale(), 1)
        self.assertEqual((self.row()['status'], self.row()['reason'], self.row()['last_seen']), ('ended', 'unknown', self.now))
        self.assertEqual([self.row(sid)['status'] for sid in (SID2, 'c' * 32)], ['open', 'open'])
        self.beat()
        self.assertEqual((self.row()['status'], api.close_stale()), ('ended', 0), 'for good')

    def test_a_replaced_session_on_a_pc_with_a_fast_clock_is_closed_too(self):
        """Its last word may lie up to two minutes ahead of the server's time (`CLOCK_AHEAD_SECONDS`)."""
        for by_the_job in (False, True):
            with self.subTest(by_the_job=by_the_job):
                FRAPPE.store.rows.clear()
                self.now = self.T0
                self.t = self.ticket()['ticket']
                self.now += 60
                self.beat(self.now + 90)
                self.assertEqual(self.row()['last_seen'], self.now + 90)
                with mock.patch.object(api, '_close', side_effect=RuntimeError) if by_the_job else contextlib.nullcontext():
                    self.ticket(sid=SID2, user='boss@example.com')
                if by_the_job:
                    self.assertEqual((self.row()['status'], api.close_stale()), ('open', 1))
                self.assertEqual((self.row()['status'], self.row()['reason'], self.row(SID2)['status']), ('ended', 'unknown', 'open'))

    def test_a_session_the_job_cannot_close_stops_no_other(self):
        self.ticket(sid=SID2, device='thinclient-other')
        self.ticket()
        self.now += 3600
        real = api._save
        with mock.patch.object(api, '_save', lambda row: real(row) if row['session_id'] == SID else 1 / 0), mock.patch.object(FRAPPE, 'log_error') as log:
            self.assertEqual(api.close_stale(), 1)
        self.assertEqual((self.row()['status'], self.row(SID2)['status'], log.call_count), ('ended', 'open', 1))

    def test_two_beats_at_once_open_it_once(self):
        """The second read the closed row too, and meets the first one's work behind the lock."""
        self.silent()
        FRAPPE.store.locked.clear()
        opened, inner, real = [], [], rules.opened

        def at_lock():
            if not inner:
                inner.append(1)
                self.event(self.t, 'beat', self.now + 5)
        FRAPPE.store.at_lock = at_lock
        with mock.patch.object(rules, 'opened', side_effect=lambda row: opened.append(1) or real(row)):
            self.beat()
        self.assertEqual((FRAPPE.store.locked, len(opened)), ([SID, SID], 1))
        self.assertEqual((self.row()['status'], self.row()['last_seen']), ('open', self.now + 5))

    def test_an_end_that_came_first_behind_the_lock_stays(self):
        self.silent()

        def at_lock():
            FRAPPE.store.at_lock = lambda: None
            self.event(self.t, 'end', self.now, 'sign-out')
        FRAPPE.store.at_lock = at_lock
        self.beat()
        self.assertEqual((self.row()['status'], self.row()['reason']), ('ended', 'sign-out'))

    def test_what_happened_while_it_waited_for_the_lock_counts(self):
        def ended():
            self.stands = False

        def newer_here():
            self.ticket(sid=SID2, user='boss@example.com')

        def newer_elsewhere():
            self.ticket(sid=SID2, device='thinclient-other')
        for happens in (ended, newer_here, newer_elsewhere):
            with self.subTest(happens.__name__):
                FRAPPE.store.rows.clear()
                self.stands = True
                self.silent()

                def at_lock():
                    FRAPPE.store.at_lock = lambda: None
                    happens()
                FRAPPE.store.at_lock = at_lock
                self.beat()
                self.assertEqual(self.row()['status'], 'ended')

    def test_a_session_being_written_just_now_is_waited_for(self):
        """Plain reads show the database as it was when the request began: behind the lock both sides read what is there now."""
        self.silent()
        FRAPPE.store.locked_reads.clear()
        self.beat()
        newer = [set(f) for f in FRAPPE.store.locked_reads]
        self.assertEqual(newer, [{'device', 'name', 'creation'}, {'user', 'name', 'creation'}])

    def test_a_ticket_locks_nobody_elses_rows_and_looks_for_older_sessions_after_its_commit(self):
        """A locking read by `device` and `status` may lock every open row: two people signing in would stop each other."""
        self.silent()
        self.beat()
        FRAPPE.store.locked_reads.clear()
        steps, real = [], FRAPPE.db.get_values

        def read(*a, **k):
            steps.append('read')
            return real(*a, **k)

        def commit():
            steps.append(('commit', FRAPPE.store.rows[SID2]['status'], self.row()['status']))
        with mock.patch.object(FRAPPE.db, 'commit', commit), mock.patch.object(FRAPPE.db, 'get_values', read):
            self.assertTrue(self.ticket(sid=SID2, user='boss@example.com')['ok'])
        self.assertEqual(steps, [('commit', 'open', 'open'), 'read', ('commit', 'open', 'ended')])
        self.assertEqual(FRAPPE.store.locked_reads, [])

    def test_an_end_that_came_while_the_older_session_is_closed_stays(self):
        self.silent()
        self.beat()
        FRAPPE.store.at_lock = lambda: FRAPPE.store.rows[SID].update(status='ended', end_reason='sign-out')
        self.ticket(sid=SID2)
        self.assertEqual(self.row()['reason'], 'sign-out')

    def test_a_deadlock_costs_no_ticket(self):
        """The database undoes the whole of it: the row and its sign-in are written once more, together."""
        for at_ in ('insert', 'signin'):
            with self.subTest(at_):
                FRAPPE.store.rows.clear()
                self.now, undone = self.T0, []
                create, value = api._create, FRAPPE.db.set_value

                def stopped(*a, **k):
                    if not undone:
                        raise FRAPPE.QueryDeadlockError
                    return create(*a, **k)

                def stopped_later(doctype, name, field, *a, **k):
                    if not undone and field == 'signin':
                        raise FRAPPE.QueryDeadlockError
                    return value(doctype, name, field, *a, **k)

                def rollback():
                    undone.append(1)
                    FRAPPE.store.rows.clear()
                with mock.patch.object(FRAPPE.db, 'rollback', rollback), \
                        mock.patch.object(*((api, '_create', stopped) if at_ == 'insert' else (FRAPPE.db, 'set_value', stopped_later))):
                    self.assertTrue(self.ticket()['ok'])
                self.assertEqual((len(undone), self.row()['status'], FRAPPE.store.rows[SID]['signin']), (1, 'open', 'key-1'))

    def test_a_second_deadlock_keeps_nothing(self):
        with mock.patch.object(api, '_create', side_effect=FRAPPE.QueryDeadlockError) as create, mock.patch.object(FRAPPE.db, 'commit') as commit:
            with self.assertRaises(FRAPPE.QueryDeadlockError):
                self.ticket()
        self.assertEqual((create.call_count, commit.called, FRAPPE.store.rows), (2, False, {}))

    def test_what_fails_before_the_commit_keeps_no_session(self):
        with mock.patch.object(api.rules, 'make_ticket', side_effect=RuntimeError), mock.patch.object(FRAPPE.db, 'commit') as commit:
            with self.assertRaises(RuntimeError):
                self.ticket()
        commit.assert_not_called()

    def test_an_older_session_that_cannot_be_closed_costs_no_ticket(self):
        for times, closed in ((1, True), (2, False)):
            with self.subTest(times=times):
                FRAPPE.store.rows.clear()
                self.silent()
                self.beat()
                real, left = FRAPPE.db.get_values, [times]

                def stopped(*a, **k):
                    left[0] -= 1
                    if left[0] >= 0:
                        raise FRAPPE.QueryDeadlockError
                    return real(*a, **k)
                with mock.patch.object(FRAPPE.db, 'get_values', stopped), mock.patch.object(FRAPPE, 'log_error') as log:
                    self.assertTrue(self.ticket(sid=SID2)['ok'])
                self.assertEqual((self.row()['status'], log.called), ('ended' if closed else 'open', not closed))

    def test_two_that_block_each_other_end_no_beat_with_an_error(self):
        self.silent()
        real = FRAPPE.db.get_values

        def deadlock(*a, **k):
            if k.get('for_update'):
                raise RuntimeError('Deadlock found')
            return real(*a, **k)
        with mock.patch.object(FRAPPE.db, 'get_values', deadlock), mock.patch.object(FRAPPE.db, 'rollback') as back:
            self.final()
        back.assert_called_once()
        self.beat()
        self.assertEqual(self.row()['status'], 'open', 'the next one does')

    def test_the_time_is_the_same_whether_the_job_ran_in_between_or_not(self):
        seen = []
        for job in (True, False):
            FRAPPE.store.rows.clear()
            self.now = self.T0
            self.t = self.ticket()['ticket']
            self.now = self.T0 + 3600
            if job:
                self.assertEqual(api.close_stale(), 1)
            self.now = self.T0 + 5400
            self.beat()
            FRAPPE.session.user = 'boss@example.com'
            running = api.totals('day')['people']
            self.now += 600
            self.event(self.t, 'end', self.now, 'sign-out')
            FRAPPE.session.user = 'boss@example.com'
            seen.append((running, api.totals('day')['people'], api.sessions()['sessions']))
        self.assertEqual(seen[0], seen[1])
        running, over, log = seen[0]
        self.assertEqual([running[0]['Work'], over[0]['Work'], log[0]['duration'], len(log)], [5400, 6000, 6000, 1])

    def test_a_personal_session_opens_and_its_policy_still_decides(self):
        self.silent('personal')
        FRAPPE.roles['ann@example.com'] = ['Employee']
        self.assertFalse(self.beat()['policy']['allowed'])
        self.assertEqual(self.row()['status'], 'open')


class TwoNames(CallsBase):
    """P394: the new image names a thin client after its node, the old one after its network card. These checks fail if a
    site or hours set under the old name stop counting for the new one, or if a desk is not at its PC's site."""
    NODE = 'thinclient-c0ffee'

    def setUp(self):
        super().setUp()
        FRAPPE.single['sites'] = [{'site': 'Head office', 'personal': 0}]

    def site(self, device, **more):
        FRAPPE.store.rows.clear()
        FRAPPE.session.user, FRAPPE.local.response = 'ann@example.com', {}
        self.assertTrue(api.ticket('work', SID, device, 'UTC', **more)['ok'])
        self.assertEqual(FRAPPE.store.rows[SID]['device'], device, 'the log keeps the name it was started with')
        return FRAPPE.store.rows[SID]['site']

    def test_what_was_set_under_the_old_name_counts_for_both(self):
        self.assertEqual(self.site(DEVICE), 'Head office')
        self.assertEqual(self.site(self.NODE, was=DEVICE), 'Head office')
        for was in (None, 'thinclient-ffffff', 'No name', ['x'], 7):
            self.assertEqual(self.site(self.NODE, was=was), '', was)
        self.assertFalse(api.offer(DEVICE, 'UTC')['personal'])
        self.assertFalse(api.offer(self.NODE, 'UTC', DEVICE)['personal'])
        self.assertTrue(api.offer(self.NODE, 'UTC')['personal'])
        FRAPPE.store.rows.clear()
        FRAPPE.session.user = 'ann@example.com'
        self.assertEqual(api.ticket('personal', SID, self.NODE, 'UTC', was=DEVICE)['error'], 'tc_personal_off')

    def test_its_own_name_wins_and_a_desk_is_at_its_pcs_site(self):
        FRAPPE.single['devices'] = [{'device': DEVICE, 'site': 'Head office'}, {'device': self.NODE, 'site': 'Branch'}]
        self.assertEqual(self.site(self.NODE, was=DEVICE), 'Branch')
        self.assertEqual(self.site(self.NODE + '-d2', was='thinclient-ffffff'), 'Branch')
        self.assertEqual(self.site(self.NODE + '-d2', was=DEVICE), 'Head office')

    def test_its_later_events_know_it_too(self):
        FRAPPE.single['sites'] = []
        FRAPPE.session.user = 'ann@example.com'
        ticket = api.ticket('personal', SID, self.NODE, 'UTC', was=DEVICE)['ticket']
        self.assertTrue(self.event(ticket, 'beat', self.T0)['policy']['allowed'])
        FRAPPE.single['sites'] = [{'site': 'Head office', 'personal': 0}]
        self.assertFalse(self.event(ticket, 'beat', self.T0)['policy']['allowed'], 'switched off while it runs')
        FRAPPE.store.rows.clear()
        self.event(ticket, 'beat', self.T0)
        self.assertEqual(FRAPPE.store.rows[SID]['site'], 'Head office', 'a lost row is written again with its site')


class OnlyAThinClient(CallsBase):
    """P394: the ticket goes to an approved thin client. These checks fail if an older image loses its sessions while the
    setting is off or watched, or if, with it on, a browser gets a ticket with no proof, or with one of another session,
    person, device, profile, site or key, one used before, or one of a key that ran out or was removed."""
    KEY, OTHER = (Ed25519PrivateKey.from_private_bytes(bytes([n]) * 32) for n in (7, 8))

    def setUp(self):
        super().setUp()
        self.mode, self.now_ = 'on', datetime.datetime(2026, 12, 14, 10, 0)
        self.records, cache = {}, {}
        self.enrol()

        def put(key, value, nx=False, ex=None):
            if key in cache:
                return None
            cache[key] = value
            return True
        db = types.SimpleNamespace(**{**vars(FRAPPE.db), 'exists': lambda doctype, name: name in self.records})
        app = types.ModuleType('erpnext_drive_integrations.custom_hr.app_settings')
        app.value = lambda key: {'thinclient_ticket_proof': self.mode}[key]
        import erpnext_drive_integrations.custom_hr as custom_hr
        for patch in (
                mock.patch.object(FRAPPE, 'cache', types.SimpleNamespace(make_key=lambda k: k, get_value=cache.get, set=put, delete_value=lambda k: cache.pop(k, None),
                                                                        set_value=lambda k, v, expires_in_sec=None: cache.__setitem__(k, v)), create=True),
                mock.patch.object(FRAPPE, 'db', db), mock.patch.object(FRAPPE, 'conf', {'host_name': 'https://erp.example.com'}, create=True),
                mock.patch.object(FRAPPE, 'log_error', lambda *a, **k: None, create=True),
                mock.patch.object(FRAPPE, 'get_doc', lambda data, name=None, real=FRAPPE.get_doc: self.records[name] if name else real(data)),
                mock.patch.object(FRAPPE.utils, 'now_datetime', lambda: self.now_, create=True),
                mock.patch.dict(sys.modules, {app.__name__: app, 'frappe': FRAPPE, 'frappe.utils': FRAPPE.utils}),
                mock.patch.object(custom_hr, 'app_settings', app, create=True),
                mock.patch.object(ticket_proof, 'frappe', FRAPPE), mock.patch.object(once, 'frappe', FRAPPE),
                mock.patch.object(client_renewal, 'frappe', FRAPPE), mock.patch.object(thinclient_keys, 'frappe', FRAPPE),
                mock.patch.object(thinclient_keys, '_now', lambda: self.now_)):
            patch.start()
            self.addCleanup(patch.stop)

    def enrol(self, key=KEY, name=DEVICE, proof='TPM', until=None):
        public = key.public_key().public_bytes_raw().hex()
        self.records[public] = types.SimpleNamespace(public_key=public, node_name=name, proof=proof, valid_until=until or self.now_ + datetime.timedelta(days=7))

    def ask(self, user='ann@example.com', sid=SID, device=DEVICE, profile='work'):
        FRAPPE.session.user = user
        return ticket_proof.challenge(sid, device, profile)

    def signed(self, word, key=KEY, sid=SID, device=DEVICE, profile='work', origin='https://erp.example.com', was=''):
        text = ticket_proof.message(origin, word, sid, device, profile, was)
        return {'challenge': word, 'key': key.public_key().public_bytes_raw().hex(), 'signature': key.sign(text).hex()}

    def get(self, proof, user='ann@example.com', sid=SID, device=DEVICE, profile='work', was=None):
        FRAPPE.session.user, FRAPPE.local.response = user, {}
        return api.ticket(profile, sid, device, 'UTC', was=was, **proof)

    def refused(self, *args, **kw):
        got = self.get(*args, **kw)
        self.assertEqual((got.get('error'), FRAPPE.local.response['http_status_code']), ('tc_not_proven', 403))
        self.assertIsNone(self.row(kw.get('sid', SID)), 'no row either')

    def test_the_contracts_test_values(self):
        from erpnext_drive_integrations.private_network import tpm_proof
        contract = (ROOT / 'integrations/desktop-client/CONTRACT.md').read_text(encoding='utf-8')
        proof = self.signed('c' * 64)
        quoted = tpm_proof.nonce(b's' * 32, 'LAzpnEyHxUd6DONgAbCdEfGh', 'ab' * 16, DEVICE, proof['key']).hex()
        start = self.KEY.sign(thinclient_keys.start_message('https://erp.example.com', 'd' * 32, 'ab' * 16, DEVICE, proof['key'])).hex()
        was = self.signed('c' * 64, was='thinclient-0d0d0d')['signature']
        for value in (proof['key'], proof['signature'], was, quoted, start):
            self.assertIn(f'`{value}`', contract)

    def test_an_approved_one_gets_its_ticket(self):
        got = self.get(self.signed(self.ask()['challenge']))
        self.assertTrue(got['ok'])
        self.assertEqual(FRAPPE.store.rows[SID]['proof'], 'TPM')
        self.mode = 'on'
        self.assertEqual(self.event(got['ticket'], 'start', self.T0), {'ok': True, 'policy': {}}, 'its events are never asked')

    def test_a_guest_session_is_looked_at_in_every_mode(self):
        """The setting off: nobody is refused and the record says nothing, but the ticket names the proven key."""
        self.mode = 'off'
        self.assertEqual(self.ask()['code'], 'not_needed')
        portal = types.ModuleType('erpnext_drive_integrations.portal')
        portal.sso = types.SimpleNamespace(guest_signin=lambda: ('p1', 'i1', int(api.clock()) - 5), computer_session=lambda: None)
        claim = lambda got: rules.read_ticket(api._key(), got['ticket'], int(api.clock()), 24).get('g')
        with mock.patch.dict(sys.modules, {'erpnext_drive_integrations.portal': portal}):
            proof = self.signed(self.ask(profile='personal')['challenge'], profile='personal')
            self.assertEqual(claim(self.get(proof, profile='personal')), {'k': 'p1', 'i': 'i1', 'm': proof['key']})
            self.assertIsNone(FRAPPE.store.rows[SID].get('proof'))
            for wrong in (proof, {}, {**proof, 'signature': 'x'}):          # used once already, none, not one
                self.assertIsNone(claim(self.get(wrong, profile='personal')))
            with mock.patch.object(once, 'take', side_effect=OSError):
                self.assertIsNone(claim(self.get(proof, profile='personal')))

    def test_an_older_image(self):
        for mode, proof in (('off', None), ('watch', 'none')):
            FRAPPE.store.rows.clear()
            self.mode = mode
            self.assertTrue(self.get({})['ok'], mode)
            self.assertEqual(FRAPPE.store.rows[SID].get('proof'), proof)
        FRAPPE.store.rows.clear()
        self.mode = 'on'
        self.refused({})

    def test_a_session_begun_before_goes_on(self):
        self.mode = 'off'
        ticket = self.get({})['ticket']
        self.mode = 'on'
        for kind in ('start', 'beat'):
            self.assertTrue(self.event(ticket, kind, self.T0)['ok'])

    def test_a_setting_that_cannot_be_read_stops_nobody(self):
        self.mode = None
        with mock.patch.object(sys.modules['erpnext_drive_integrations.custom_hr.app_settings'], 'value', side_effect=OSError):
            self.assertTrue(self.get({})['ok'])

    def test_a_proof_for_something_else(self):
        for wrong in ({'sid': SID2}, {'device': 'thinclient-ffffff'}, {'profile': 'personal'}, {'origin': 'https://test.example.com'}, {'key': self.OTHER}):
            self.refused(self.signed(self.ask()['challenge'], **wrong))
        self.refused(self.signed(self.ask(sid=SID2)['challenge']))
        self.refused(self.signed(self.ask(user='boss@example.com')['challenge']))
        self.refused(self.signed('0' * 64))
        good = self.signed(self.ask()['challenge'])
        for part, bad in (('signature', '00' * 64), ('signature', None), ('key', None), ('key', ['x']), ('challenge', None), ('challenge', 7)):
            self.refused(dict(self.signed(self.ask()['challenge']), **{part: bad}))
        self.assertTrue(self.get(good)['ok'])

    def test_another_pcs_old_name_needs_the_proof_too(self):
        """Without it a signed-in person gets another PC's hours and Personal rules by naming it as `was`."""
        self.refused(self.signed(self.ask()['challenge']), was='thinclient-ffffff')
        self.refused(self.signed(self.ask()['challenge'], was=DEVICE[:-1] + '0'))      # signed with one, sent without
        for bad in ('No name', ['x'], 'a\nb'):
            self.refused(self.signed(self.ask()['challenge']), was=bad)
        self.assertTrue(self.get(self.signed(self.ask()['challenge'], was='thinclient-ffffff'), was='thinclient-ffffff')['ok'])

    def test_a_proof_counts_once(self):
        proof = self.signed(self.ask()['challenge'])
        self.assertTrue(self.get(proof)['ok'])
        FRAPPE.store.rows.clear()
        self.refused(proof)

    def test_two_sessions_at_once(self):
        one, two = self.ask(), self.ask(user='boss@example.com', sid=SID2)
        self.refused(self.signed(one['challenge'], sid=SID2), user='boss@example.com', sid=SID2)
        self.assertTrue(self.get(self.signed(two['challenge'], sid=SID2), user='boss@example.com', sid=SID2)['ok'])
        self.assertEqual(self.get(self.signed(one['challenge'])).get('error'), 'tc_not_proven', 'used up by the wrong try')
        self.assertTrue(self.get(self.signed(self.ask()['challenge']))['ok'])

    def test_a_key_that_ran_out_was_removed_or_is_another_ones(self):
        self.records.clear()
        self.refused(self.signed(self.ask()['challenge']))
        self.enrol(until=self.now_)
        self.refused(self.signed(self.ask()['challenge']))
        self.enrol(name='thinclient-ffffff')
        self.refused(self.signed(self.ask()['challenge']))

    def test_a_desk_and_its_pc_never_sign_for_each_other(self):
        names = (DEVICE, DEVICE + '-d1', DEVICE + '-d2')
        for owner in names:
            self.records.clear()
            self.enrol(name=owner, proof='Approval')
            for device in names:
                FRAPPE.store.rows.clear()
                proof = self.signed(self.ask(device=device)['challenge'], device=device)
                if device == owner:
                    self.assertTrue(self.get(proof, device=device)['ok'], owner)
                    self.assertEqual(FRAPPE.store.rows[SID]['proof'], 'Approval')
                else:
                    self.refused(proof, device=device)

    def test_who_gets_a_challenge(self):
        self.assertEqual(self.ask(user='Guest'), {'ok': False, 'code': 'not_needed'})
        self.assertEqual(self.ask(device='Bad name')['code'], 'tc_bad_request')
        self.mode = 'off'
        self.assertEqual(self.ask(), {'ok': False, 'code': 'not_needed'})


# ---------- the Desk page's half ----------

PAGE = (ROOT / 'erpnext_drive_integrations/www/place_holder.html').read_text(encoding='utf-8')
CODE = (ROOT / 'erpnext_drive_integrations/www/place_holder.py').read_text(encoding='utf-8')
SCRIPT = re.search(r'<script>\{% raw %\}(.*?)\{% endraw %\}</script>', PAGE, re.S).group(1)
BLOCK = SCRIPT[SCRIPT.index('/* P236 (owner, 13 December 2026)'):SCRIPT.index('/* P219 (owner, 10 December 2026)')]

PROBE = r"""
const calls=[];let helperState=null,ticketAnswer=null,beginFails=false,finished=0;
const thinClient=true,signoutEnds=[];const finish=()=>{finished++;};
const els={};const mk=id=>({id,hidden:false,style:{},children:[],textContent:'',setAttribute(){},append(...c){this.children.push(...c);},
 replaceChildren(){this.children=[];},addEventListener(t,f){this['on'+t]=f;},focus(){}});
const $=id=>els[id]||null;const told=[],notices={put:n=>told.push([n.text,...n.actions.map(a=>a.label)])};
els['ph-tc-data']={textContent:JSON.stringify({user:'ann@example.com',csrf:'tok'})};
globalThis.document={createElement:t=>{const e=mk(t);return e;},body:{append(e){els[e.id]=e;}}};
globalThis.window={thinclientWebToken:'T0'};const listeners={};globalThis.addEventListener=(t,f)=>{listeners[t]=f;};
globalThis.setTimeout=(f,ms)=>{if(ms===1500)f();return 1;};globalThis.clearTimeout=()=>{};
globalThis.fetch=async(url,init)=>{init=init||{};const body=init.body?JSON.parse(init.body):undefined;calls.push([url.replace('http://127.0.0.1:8768',''),body,init.headers||{}]);
 const reply=(status,data)=>({ok:status<300,status,json:async()=>data});
 if(url.endsWith('/session/status'))return reply(200,helperState);
 if(url.includes('thinclient_sessions.api.ticket'))return ticketAnswer.ok?reply(200,{message:ticketAnswer}):reply(403,{message:ticketAnswer});
 if(url.endsWith('/session/begin'))return beginFails?reply(500,{error:'failed',message:'no'}):reply(200,{ok:true});
 return reply(200,{});};
const settle=()=>new Promise(r=>setImmediate(r));
async function run(state,answer){calls.length=0;helperState=state;ticketAnswer=answer;finished=0;told.length=0;for(const k of Object.keys(els))if(k!=='ph-tc-data')delete els[k];
 signoutEnds.length=0;
""" + '\n' + 'BLOCK_HERE' + '\n' + r"""
 for(let i=0;i<20;i++)await settle();return {calls:calls.map(c=>[c[0].replace(/^\/api\/method\/erpnext_drive_integrations\.thinclient_sessions\.api\./,'api.'),c[1]]),
  finished,told:told.slice(),note:els['ph-tc-note']?els['ph-tc-note'].children.map(c=>c.textContent):[],ends:signoutEnds.length,headers:calls.map(c=>c[2])};}
(async()=>{const st={available:true,device:'thinclient-a1b2c3',tz:'Asia/Kolkata',chosen:'work',offered:true,current:null,next_id:'a'.repeat(32)};
const out={};
out.work=await run(st,{ok:true,ticket:'TK'});
out.same=await run(Object.assign({},st,{current:{session_id:'a'.repeat(32),profile:'work',user:'ann@example.com'}}),{ok:true,ticket:'TK'});
out.personal=await run(Object.assign({},st,{chosen:'personal'}),{ok:true,ticket:'TP'});
out.refused=await run(Object.assign({},st,{chosen:'personal'}),{ok:false,error:'tc_personal_outside_hours',message:'x'});
ticketAnswer={ok:true,ticket:'TK'};els['ph-tc-note'].children[1].onclick();for(let i=0;i<20;i++)await settle();out.afterContinue=calls.map(c=>c[0].replace(/^\/api\/method\/erpnext_drive_integrations\.thinclient_sessions\.api\./,'api.'));
out.old=await run({available:false},{ok:true,ticket:'TK'});
const w=await run(st,{ok:true,ticket:'TK'});signoutEnds[0]();await settle();out.signout=calls.slice(-1).map(c=>[c[0],c[1]]);
delete window.thinclientWebToken;const late=run(st,{ok:true,ticket:'TK'});await settle();out.lateBefore=calls.length;
window.thinclientWebToken='T1';listeners['thinclient-web-token']();const l=await late;out.late=l.calls.map(c=>c[0]);out.lateHeader=l.headers[0];
// P394: with the setting on or watched, the helper signs the server's word for this session; an older helper cannot
els['ph-tc-data'].textContent=JSON.stringify({user:'ann@example.com',csrf:'tok',proof:true});const plain=globalThis.fetch;let signs=true;
globalThis.fetch=async(url,init)=>{if(url.includes('ticket_proof.challenge')){await plain(url,init);return{ok:true,status:200,json:async()=>({message:{ok:true,challenge:'W'}})};}
 if(url.endsWith('/session/proof')){await plain(url,init);return signs?{ok:true,status:200,json:async()=>({key:'K',signature:'S'})}:{ok:false,status:404,json:async()=>({error:'not-found'})};}return plain(url,init);};
out.proven=await run(st,{ok:true,ticket:'TK'});signs=false;out.cannot=await run(st,{ok:true,ticket:'TK'});
// the server refuses the proof: the helper is told once; an older helper answers 404, or nothing at all; without a proof it is not told
const no={ok:false,error:'tc_not_proven',message:'tc_not_proven'};out.untold=await run(st,no);signs=true;out.told=await run(st,no);
out.toldPersonal=await run(Object.assign({},st,{chosen:'personal'}),no);out.otherRefusal=await run(st,{ok:false,error:'tc_bad_request',message:'x'});
const lost=[];process.on('unhandledRejection',e=>lost.push(String(e)));const known=globalThis.fetch;let gone=false;
globalThis.fetch=async(url,init)=>{if(url.endsWith('/session/proof-refused')){await plain(url,init);if(gone)throw new TypeError('no answer');return{ok:false,status:404,json:async()=>({error:'not-found'})};}return known(url,init);};
out.told404=await run(st,no);gone=true;out.toldLost=await run(st,no);await new Promise(r=>setImmediate(r));out.lost=lost;
console.log(JSON.stringify(out));})();
"""


# ---------- P311: the LocalSend transfer record ----------

def ls_report(**over):
    data = {'id': 'c' * 32, 'at': CallsBase.T0 + 60, 'direction': 'sent', 'result': 'sent', 'file_name': 'Quote.pdf',
            'file_size': 2048, 'sha256': 'AB' * 32, 'peer_alias': 'LS_john', 'peer_address': '192.168.1.20',
            'peer_fingerprint': 'f' * 64, 'peer_verified': False}
    data.update(over)
    return data


class LocalSendRecord(CallsBase):
    """P311 (owner, 20 December 2026: "LS: server need to keep a track of who sent whom and what"; "copy not
    requried", "only admin"): the thin client reports each send and receive with its Work session's ticket."""

    def report(self, ticket, **over):
        FRAPPE.local.response = {}
        FRAPPE.session.user = 'Guest'
        FRAPPE.form_dict = dict(ls_report(**over), ticket=ticket)
        try:
            return localsend_api.report()
        finally:
            FRAPPE.form_dict = {}

    def test_a_send_is_recorded_with_the_tickets_person_and_thin_client(self):
        t = self.ticket('work')['ticket']
        self.now = self.T0 + 120
        self.assertEqual(self.report(t), {'ok': True})
        row = FRAPPE.store.transfers['c' * 32]
        self.assertEqual((row['user'], row['full_name'], row['device'], row['session']),
                         ('ann@example.com', 'Ann Example', 'thinclient-a1b2c3', SID))
        self.assertEqual((row['direction'], row['result'], row['file_name'], row['file_size'], row['sha256']),
                         ('Sent', 'sent', 'Quote.pdf', 2048, 'ab' * 32))
        self.assertEqual(row['from_party'], 'Ann Example \u2713 (thinclient-a1b2c3)')
        self.assertEqual(row['to_party'], 'LS_john ? (192.168.1.20)')
        self.assertEqual(row['at'], api._dt(self.T0 + 60))
        self.assertEqual((row['drive_path'], row['drive_link']), ('', ''))      # only a received, accepted file

    def test_a_receive_from_a_verified_colleague_with_the_drive_copy(self):
        t = self.ticket('work')['ticket']
        self.report(t, direction='received', result='accepted', peer_verified=True, peer_full_name='Priya Shah',
                    peer_address='100.64.0.7', drive_path='Personal/Downloads/Quote.pdf',
                    drive_link='https://drive.example.com/f/abc')
        row = FRAPPE.store.transfers['c' * 32]
        self.assertEqual((row['from_party'], row['to_party']),
                         ('Priya Shah \u2713 (100.64.0.7)', 'Ann Example \u2713 (thinclient-a1b2c3)'))
        self.assertEqual((row['result'], row['drive_path'], row['drive_link']),
                         ('accepted', 'Personal/Downloads/Quote.pdf', 'https://drive.example.com/f/abc'))
        self.report(t, id='d' * 32, direction='received', result='virus')
        self.assertEqual(FRAPPE.store.transfers['d' * 32]['result'], 'virus found')

    def test_a_report_naming_another_person_or_thin_client_is_refused(self):
        t = self.ticket('work')['ticket']
        got = self.report(t, user='boss@example.com')
        self.assertEqual((got['error'], FRAPPE.local.response['http_status_code']), ('ls_other_user', 403))
        got = self.report(t, device='thinclient-other')
        self.assertEqual((got['error'], FRAPPE.local.response['http_status_code']), ('ls_other_device', 403))
        self.assertEqual(self.report(t, user='ann@example.com', device='thinclient-a1b2c3'), {'ok': True})
        self.assertEqual(len(FRAPPE.store.transfers), 1)

    def test_an_old_ticket_adds_no_transfer(self):
        t = self.ticket('work')['ticket']
        self.now = self.T0 + 24 * 3600 + 60
        got = self.report(t, at=self.now)
        self.assertEqual((got['error'], FRAPPE.local.response['http_status_code']), ('tc_old_ticket', 403))
        self.assertEqual(FRAPPE.store.transfers, {})

    def test_a_forged_ticket_or_a_personal_session_is_refused(self):
        self.assertEqual(self.report('v1.e30.AAAA')['error'], 'tc_bad_ticket')
        t = self.ticket('personal', SID2)['ticket']
        self.assertEqual(self.report(t)['error'], 'ls_not_work')
        self.assertEqual(FRAPPE.store.transfers, {})

    def test_the_same_id_twice_changes_nothing_and_anothers_id_is_refused(self):
        t = self.ticket('work')['ticket']
        self.assertEqual(self.report(t), {'ok': True})
        self.assertEqual(self.report(t, file_name='Other.pdf'), {'ok': True, 'duplicate': True})
        self.assertEqual(FRAPPE.store.transfers['c' * 32]['file_name'], 'Quote.pdf')
        other = self.ticket('work', SID2, user='boss@example.com', device='thinclient-other')['ticket']
        got = self.report(other)
        self.assertEqual((got['error'], FRAPPE.local.response['http_status_code']), ('ls_id_taken', 409))
        self.assertEqual(len(FRAPPE.store.transfers), 1)

    def test_an_old_ticket_cannot_add_transfers_after_its_session(self):
        t = self.ticket('work')['ticket']
        self.now = self.T0 + 600
        self.event(t, 'end', self.T0 + 600, 'sign-out')
        self.now = self.T0 + 86400
        self.assertEqual(self.report(t, at=self.T0 + 600 + 1700), {'ok': True})     # a late report of its session
        got = self.report(t, id='d' * 32, at=self.T0 + 600 + 1900)
        self.assertEqual(got['error'], 'ls_outside_session')
        got = self.report(t, id='e' * 32, at=self.T0 - 2 * 86400)
        self.assertEqual(got['error'], 'ls_outside_session')

    def test_bad_values(self):
        t = self.ticket('work')['ticket']
        for bad in ({'id': 'short'}, {'direction': 'both'}, {'result': 'accepted'}, {'result': 'virus'},
                    {'file_name': ''}, {'file_size': -1}, {'file_size': 'big'}, {'sha256': 'xyz'}, {'at': 'soon'},
                    {'peer_address': 'not an address'}, {'direction': 'received', 'result': 'accepted',
                                                         'drive_link': 'http://plain'}):
            got = self.report(t, **bad)
            self.assertEqual((got['error'], FRAPPE.local.response['http_status_code']), ('ls_bad_request', 400), bad)
        self.assertEqual(FRAPPE.store.transfers, {})
        self.assertEqual(self.report(t, file_name='a\x00b.pdf'), {'ok': True})       # control characters go
        self.assertEqual(FRAPPE.store.transfers['c' * 32]['file_name'], 'ab.pdf')

    def test_an_offer_refused_before_the_person_is_asked(self):
        """Coordinator, 20 December 2026, on the owner's "who sent whom and what": refused offers are recorded too."""
        t = self.ticket('work')['ticket']
        self.assertEqual(self.report(t, direction='received', result='refused-type', file_name='tool.exe', sha256='',
                                     detail='file type not allowed'), {'ok': True})
        row = FRAPPE.store.transfers['c' * 32]
        self.assertEqual((row['result'], row['sha256'], row['from_party'], row['detail']),
                         ('refused: type not allowed', '', 'LS_john ? (192.168.1.20)', 'file type not allowed'))
        self.assertEqual(self.report(t, id='d' * 32, result='refused-size')['error'], 'ls_bad_request')   # not sent
        for code in localsend.REFUSED:
            self.report(t, id=f'{len(FRAPPE.store.transfers):032x}', direction='received', result=code)
        self.assertEqual(len(FRAPPE.store.transfers), 1 + len(localsend.REFUSED))

    def test_an_unverified_full_name_is_never_kept(self):
        t = self.ticket('work')['ticket']
        self.report(t, peer_full_name='The Boss')
        row = FRAPPE.store.transfers['c' * 32]
        self.assertEqual((row['other_full_name'], row['other_verified'], row['to_party']),
                         ('', 0, 'LS_john ? (192.168.1.20)'))

    def test_the_retention_job(self):
        for n, days_ago in enumerate((10, 364, 366, 4000)):
            self.now = self.T0 - days_ago * 86400 + 10
            FRAPPE.store.rows.clear()                       # the session's row is gone: no window to check
            t = self.ticket('work')['ticket']               # a ticket of that day (a ticket lasts 24 hours)
            FRAPPE.store.rows.clear()
            self.report(t, id=f'{n:032x}', at=self.now)
        self.now = self.T0
        self.assertEqual(localsend_api.purge(), 2)
        self.assertEqual(sorted(FRAPPE.store.transfers), [f'{0:032x}', f'{1:032x}'])
        FRAPPE.single['localsend_retention_days'] = 5      # out of range: the default 365 is kept
        self.assertEqual(localsend_api.purge(), 0)
        FRAPPE.single['localsend_retention_days'] = 30
        self.assertEqual(localsend_api.purge(), 1)
        self.assertEqual(sorted(FRAPPE.store.transfers), [f'{0:032x}'])

    def test_admins_only_read_only_and_no_copy(self):
        folder = ROOT / 'erpnext_drive_integrations/cloud_integrations/doctype/localsend_transfer'
        doc = json.loads((folder / 'localsend_transfer.json').read_text(encoding='utf-8'))
        self.assertEqual(doc['permissions'], [{'role': 'System Manager', 'read': 1, 'report': 1, 'export': 1}])
        # P311 test-site finding: a "read only" doctype gets no list page in Frappe; the records stay immutable
        # through the permissions above (no create, write or delete) and the controller's guard
        self.assertNotIn('read_only', doc)
        self.assertEqual(doc['in_create'], 1)
        fields = {f['fieldname']: f for f in doc['fields']}
        self.assertTrue(all(f.get('read_only') for f in fields.values() if f['fieldtype'] != 'Section Break'))
        self.assertEqual(set(doc['field_order']), set(fields))
        for name in ('user', 'file_name', 'result', 'direction', 'device', 'at'):
            self.assertEqual(fields[name].get('in_standard_filter'), 1, name)
        self.assertEqual(fields['at']['fieldtype'], 'Datetime')
        self.assertEqual(fields['result']['options'].split('\n')[:6],
                         ['sent', 'accepted', 'declined', 'cancelled', 'failed', 'virus found'])
        self.assertEqual(sorted(localsend.RESULTS.values()), sorted(fields['result']['options'].split('\n')))
        self.assertFalse({'Attach', 'Attach Image', 'Long Text'} & {f['fieldtype'] for f in fields.values()})
        self.assertIn('erpnext_drive_integrations.thinclient_sessions.localsend_api.purge',
                      (ROOT / 'erpnext_drive_integrations/thinclient_sessions/hooks.py').read_text(encoding='utf-8'))

    def test_nobody_creates_changes_or_deletes_a_record_but_the_report_and_the_job(self):
        from erpnext_drive_integrations.cloud_integrations.doctype.localsend_transfer.localsend_transfer import \
            LocalSendTransfer
        FRAPPE.local.flags = types.SimpleNamespace()
        for call, new in (('before_insert', True), ('validate', False), ('on_trash', False)):
            with self.assertRaises(PermissionError_) as caught:
                getattr(LocalSendTransfer({}, new=new), call)()
            self.assertIn('ls_read_only', str(caught.exception), call)
        LocalSendTransfer({}, new=True).validate()                    # a new one passes validate
        FRAPPE.local.flags.localsend_report = True
        LocalSendTransfer({}, new=True).before_insert()
        FRAPPE.local.flags = types.SimpleNamespace(localsend_purge=True)
        LocalSendTransfer({}, new=False).on_trash()
        FRAPPE.local.flags = types.SimpleNamespace()
        source = (ROOT / 'erpnext_drive_integrations/thinclient_sessions/localsend_api.py').read_text(encoding='utf-8')
        self.assertIn('frappe.local.flags.localsend_report = True', source)
        self.assertIn('frappe.local.flags.localsend_purge = True', source)
        t = self.ticket('work')['ticket']
        self.assertEqual(self.report(t), {'ok': True})
        self.assertFalse(FRAPPE.local.flags.localsend_report)            # set only around the insert

    def test_the_sections_of_the_admin_tab_only_for_their_readers(self):
        # P369 step 1: Sessions and LocalSend transfers are sections of the Admin tab "Thin clients", no longer
        # entries of their own; each with its rule as before
        from unittest import mock
        from erpnext_drive_integrations.admin_board import desk as admin_desk
        self.enterContext(mock.patch.object(FRAPPE, 'conf', {}, create=True))   # no approval service on this site
        FRAPPE.session.user = 'boss@example.com'
        self.assertEqual(admin_desk.sections(), ['sessions', 'localsend'])
        FRAPPE.session.user = 'reader@example.com'
        FRAPPE.single['log_reader_roles'] = 'HR Manager'
        self.assertEqual(admin_desk.sections(), ['sessions'])
        FRAPPE.session.user = 'ann@example.com'
        self.assertEqual(admin_desk.sections(), [])

    def test_every_refusal_code_and_the_setting_are_in_the_readme(self):
        readme = (ROOT / 'erpnext_drive_integrations/thinclient_sessions/README.md').read_text(encoding='utf-8')
        source = (ROOT / 'erpnext_drive_integrations/thinclient_sessions/localsend.py').read_text(encoding='utf-8') + \
            (ROOT / 'erpnext_drive_integrations/thinclient_sessions/localsend_api.py').read_text(encoding='utf-8')
        for code in sorted(set(re.findall(r"'(ls_[a-z_]+)'", source))):
            self.assertIn(code, readme, code)
        self.assertIn('localsend_retention_days', readme)


class LocalSendTransfersSection(CallsBase):
    """P369 step 1: the section LocalSend transfers of the Admin tab "Thin clients", newest first, System Manager
    only."""
    report = LocalSendRecord.report

    def test_the_newest_first_with_the_lists_columns(self):
        t = self.ticket('work')['ticket']
        self.report(t)
        self.report(t, id='d' * 32, at=self.T0 + 90, file_name='Later.pdf')
        FRAPPE.session.user = 'boss@example.com'
        out = localsend_api.transfers()['transfers']
        self.assertEqual([r['file'] for r in out], ['Later.pdf', 'Quote.pdf'])
        self.assertEqual(set(out[0]), {'at', 'from', 'to', 'file', 'result'})
        self.assertEqual(out[1]['from'], 'Ann Example \u2713 (thinclient-a1b2c3)')
        self.assertEqual(len(localsend_api.transfers(limit='1')['transfers']), 1)
        self.assertEqual(len(localsend_api.transfers(limit='x')['transfers']), 2)

    def test_only_system_manager(self):
        FRAPPE.session.user = 'reader@example.com'
        FRAPPE.single['log_reader_roles'] = 'HR Manager'
        with self.assertRaises(PermissionError_):
            localsend_api.transfers()


THIN_PAGE = (ROOT / 'erpnext_drive_integrations/www/thin-clients.html').read_text(encoding='utf-8')
THIN_JS = (ROOT / 'erpnext_drive_integrations/public/thin_client_sessions/thin-clients.js').read_text(encoding='utf-8')
LIST_FAILED = 'The list did not load. Nothing was changed. Press Refresh to try again.'


class ThinClientsPage(unittest.TestCase):
    """P369 step 1 (the agreed screens, table C): the Admin tab "Thin clients" with its three sections."""

    def test_each_section_only_for_its_readers(self):
        code = (ROOT / 'erpnext_drive_integrations/www/thin_clients.py').read_text(encoding='utf-8')
        self.assertIn('context.sections = desk.sections()\n    if not context.sections:\n        raise frappe.PermissionError',
                      code)
        for part in ("{% if 'thin-clients' in sections %}<h2 class=\"tl-part\" id=\"tl-part\">Thin clients</h2>",
                     "{% if 'sessions' in sections %}<h2 class=\"tl-part\">Sessions</h2>",
                     "{% if 'localsend' in sections %}<h2 class=\"tl-part\" id=\"ls-part\">LocalSend transfers</h2>"):
            self.assertIn(part, THIN_PAGE)
        self.assertIn('<script defer src="/assets/erpnext_drive_integrations/session.js"></script>', THIN_PAGE)

    def test_the_agreed_texts(self):
        for text in ('> Waiting for approval</label>', '> Online</label>', '> Offline</label>'):
            self.assertIn(text, THIN_PAGE)
        self.assertIn("const STATUS = {waiting: 'Waiting for approval', online: 'Online', offline: 'Offline'};", THIN_JS)
        self.assertIn("'Offline, last seen ' + when(row.last_seen)", THIN_JS)
        self.assertIn("'No files sent yet.'", THIN_JS)
        self.assertIn("'Approve'", THIN_JS)
        for path in ('public/thin_client_sessions/thin-clients.js', 'public/thin_client_sessions/sessions.js',
                     'public/private_network/devices.js'):
            text = (ROOT / 'erpnext_drive_integrations' / path).read_text(encoding='utf-8')
            self.assertIn(LIST_FAILED, text, path)
        self.assertNotIn("'The request failed.'", (ROOT / 'erpnext_drive_integrations/public/thin_client_sessions/'
                                                   'sessions.js').read_text(encoding='utf-8'))

    def test_the_sessions_section_is_the_sessions_page(self):
        old = (ROOT / 'erpnext_drive_integrations/www/thin-client-sessions.html').read_text(encoding='utf-8')
        for card in re.findall(r'<section class="pn-card"[^>]*>.*?</section>', old, re.S):
            self.assertIn(card, THIN_PAGE)
        self.assertIn('sessions.js?v=2', old)

    @unittest.skipUnless(shutil.which('node'), 'needs node')
    def test_sorted_filtered_and_each_pc_with_its_desks(self):
        model = THIN_JS[THIN_JS.index('/* TL-MODEL-BEGIN */'):THIN_JS.index('/* TL-MODEL-END */')]
        rows = [{'name': 'b', 'pc': 'b', 'desk': 0, 'status': 'online'},
                {'name': 'a-d2', 'pc': 'a', 'desk': 2, 'status': 'offline', 'last_seen': ''},
                {'name': 'a', 'pc': 'a', 'desk': 0, 'status': 'offline', 'last_seen': ''},
                {'name': 'a-d1', 'pc': 'a', 'desk': 1, 'status': 'online'},
                {'name': 'c', 'pc': 'c', 'desk': 0, 'status': 'waiting'}]
        code = ('const when=v=>v||"—";' + model + 'const R=' + json.dumps(rows) + ';const all=["waiting","online","offline"];'
                'console.log(JSON.stringify({name:arrange(R,"name",false,all).map(r=>r.name),'
                'down:arrange(R,"name",true,all).map(r=>r.name),status:arrange(R,"status",false,all).map(r=>r.name),'
                'online:arrange(R,"name",false,["online"]).map(r=>r.name),texts:R.map(statusText)}));')
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'probe.js'
            path.write_text(code, encoding='utf-8')
            done = subprocess.run(['node', str(path)], capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(done.returncode, 0, done.stderr[:800])
        out = json.loads(done.stdout)
        self.assertEqual(out['name'], ['a', 'a-d1', 'a-d2', 'b', 'c'])
        self.assertEqual(out['down'], ['c', 'b', 'a', 'a-d1', 'a-d2'], 'the desks stay under their PC')
        self.assertEqual(out['status'], ['c', 'b', 'a', 'a-d1', 'a-d2'])
        self.assertEqual(out['online'], ['a-d1', 'b'])
        self.assertEqual(out['texts'], ['Online', 'Offline, last seen —', 'Offline, last seen —', 'Online',
                                        'Waiting for approval'])

    @unittest.skipUnless(shutil.which('node'), 'needs node')
    def test_the_script_parses(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'thin-clients.js'
            path.write_text(THIN_JS, encoding='utf-8')
            done = subprocess.run(['node', '--check', str(path)], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr[:400])


class DeskPage(unittest.TestCase):
    def test_the_block_runs_only_on_a_marked_thin_client_and_before_p219(self):
        self.assertTrue(BLOCK.startswith('/* P236'))
        self.assertIn("if(thinClient){let T={};", BLOCK)
        self.assertEqual(re.findall(r"'http://[^']*'", BLOCK), ["'http://127.0.0.1:8768'"])
        self.assertIn('<script id="ph-tc-data" type="application/json">{{ (thinclient_sessions or {}) | tojson }}'
                      '</script>', PAGE)
        self.assertIn("context.thinclient_sessions = {'user': frappe.session.user, 'csrf': get_csrf_token(),", CODE)
        # P236 follow-up (owner, 15 December 2026): no "your time is recorded" notice; the record itself goes on
        self.assertNotIn('Your time here is recorded', BLOCK.split('*/', 1)[1])
        self.assertIn("'Guest is starting.'", BLOCK)
        self.assertIn("credentials:'omit'", BLOCK)                   # no cookies to the thin client's helper

    @unittest.skipUnless(shutil.which('node'), 'needs node')
    def test_the_calls_in_order(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'probe.js'
            path.write_text(PROBE.replace('BLOCK_HERE', BLOCK), encoding='utf-8')
            done = subprocess.run(['node', str(path)], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr[:800])
        out = json.loads(done.stdout)
        sid = 'a' * 32
        self.assertEqual(out['work']['calls'], [
            ['/session/status', None],
            ['api.ticket', {'profile': 'work', 'session_id': sid, 'device': 'thinclient-a1b2c3', 'tz': 'Asia/Kolkata'}],
            ['/session/begin', {'session_id': sid, 'ticket': 'TK', 'profile': 'work', 'user': 'ann@example.com'}]])
        self.assertEqual(out['work']['note'], [], 'P236 follow-up: Work starts without a notice')
        self.assertEqual(out['work']['headers'][0], {'X-Thinclient-Web-Token': 'T0'})
        self.assertEqual(out['work']['headers'][1]['X-Frappe-CSRF-Token'], 'tok')
        self.assertEqual(out['work']['finished'], 0)
        self.assertEqual(out['same']['calls'], [['/session/status', None]])   # a reload: the session goes on
        self.assertEqual([c[0].rpartition('.')[2] for c in out['personal']['calls'][1:3]], ['challenge', 'ticket'])   # Guest always asks for the proof
        self.assertEqual(out['personal']['calls'][3],
                         ['/session/begin', {'session_id': sid, 'ticket': 'TP', 'profile': 'personal',
                                             'user': 'ann@example.com'}])
        self.assertEqual(out['personal']['finished'], 1)                     # signed out of the Desk at once
        self.assertEqual(out['refused']['note'], ['Guest is closed at this hour.', 'Continue to Work'])
        self.assertEqual(out['refused']['finished'], 0)
        self.assertEqual(out['afterContinue'][-2:], ['api.ticket', '/session/begin'])
        self.assertEqual(out['old']['calls'], [['/session/status', None]])   # an older image: nothing more
        self.assertEqual(out['signout'], [['/session/end', {'reason': 'sign-out'}]])
        # the extension hands the token a moment after the page loads: the first call waits for it
        self.assertEqual(out['lateBefore'], 0)
        self.assertEqual(out['late'], ['/session/status', 'api.ticket', '/session/begin'])
        self.assertEqual(out['lateHeader'], {'X-Thinclient-Web-Token': 'T1'})
        who = {'session_id': sid, 'device': 'thinclient-a1b2c3', 'profile': 'work'}
        ask = {'profile': 'work', 'session_id': sid, 'device': 'thinclient-a1b2c3', 'tz': 'Asia/Kolkata'}
        for name, proof in (('proven', {'challenge': 'W', 'key': 'K', 'signature': 'S'}), ('cannot', {})):
            calls = out[name]['calls']
            self.assertTrue(calls[1][0].endswith('thinclient_sessions.ticket_proof.challenge'))
            self.assertEqual([c[1] for c in calls[1:4]], [who, dict(who, challenge='W'), dict(ask, **proof)], name)
            self.assertEqual([calls[2][0], calls[4][0]], ['/session/proof', '/session/begin'])
        refused = lambda name: [c for c in out[name]['calls'] if c[0] == '/session/proof-refused']
        for name in ('told', 'told404', 'toldLost', 'toldPersonal'):
            self.assertEqual(refused(name), [['/session/proof-refused', {'session_id': sid}]], name)
            self.assertNotIn('/session/begin', [c[0] for c in out[name]['calls']], name)
        self.assertEqual(out['told']['headers'][-1], {'X-Thinclient-Web-Token': 'T1', 'Content-Type': 'application/json'})
        for name in ('proven', 'cannot', 'untold', 'otherRefusal'):
            self.assertEqual(refused(name), [], name)
        self.assertEqual((out['lost'], out['told']['note'], out['told404']['note'], out['toldPersonal']['note']), ([], [], [], []))
        text = 'This thin client could not be confirmed. Switch it off and on again. If it still fails, tell your administrator.'
        for name in ('told', 'told404', 'toldLost', 'toldPersonal', 'untold'):
            self.assertEqual(out[name]['told'], [[text, 'Try again']], name)
        for name in ('proven', 'cannot', 'otherRefusal', 'work', 'refused'):
            self.assertEqual(out[name]['told'], [], name)


class Page(unittest.TestCase):
    def test_the_admin_page_says_what_is_never_recorded_and_checks_the_reader(self):
        page = (ROOT / 'erpnext_drive_integrations/www/thin-client-sessions.html').read_text(encoding='utf-8')
        self.assertIn('never the sites visited, page titles or anything typed', page)
        code = (ROOT / 'erpnext_drive_integrations/www/thin_client_sessions.py').read_text(encoding='utf-8')
        self.assertIn('if not api.may_read():\n        raise frappe.PermissionError', code)
        hooks = (ROOT / 'erpnext_drive_integrations/thinclient_sessions/hooks.py').read_text(encoding='utf-8')
        self.assertIn('thinclient_sessions.api.purge', hooks)
        self.assertIn('thinclient_sessions.api.close_stale', hooks)
        self.assertIn('"thinclient_sessions"', (ROOT / 'erpnext_drive_integrations/hooks.py').read_text())

    @unittest.skipUnless(shutil.which('node'), 'needs node')
    def test_the_scripts_parse(self):
        with tempfile.TemporaryDirectory() as folder:
            for name, text in (('desk.js', SCRIPT), ('sessions.js', (ROOT / 'erpnext_drive_integrations/public/'
                                                                     'thin_client_sessions/sessions.js').read_text())):
                path = Path(folder) / name
                path.write_text(text, encoding='utf-8')
                done = subprocess.run(['node', '--check', str(path)], capture_output=True, text=True)
                self.assertEqual(done.returncode, 0, done.stderr[:400])


if __name__ == '__main__':
    unittest.main()
