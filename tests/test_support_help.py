"""P198, P347: help inside the Desk: the request, who may help, the device's and the relay's questions, and `may_show`.

The real `support_help`, `client_renewal`, `once` and `app_settings` on a fake site: its tables are in memory, and the question
of which rows two people see is asked to a real SQL database (SQLite). Written with AI assistance (Claude).
"""
import copy
import datetime
import hashlib
import importlib
import json
import re
import shutil
import sqlite3
import subprocess
import sys
import threading
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import cryptography.exceptions  # noqa: E402,F401 - loaded before `sys.modules` is patched, so every test has the same class
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402

APP = 'erpnext_drive_integrations'
KEY = Ed25519PrivateKey.from_private_bytes(b'\x07' * 32)
SITE = 'https://desk.example.com'
MKEY, WC, TC = 'b' * 32, 'wc-0123abcd', 'thinclient-a1b2c3'
ASKER, LEAD, HEAD, ADMIN, ADMIN2 = (f'{name}@example.com' for name in ('asker', 'lead', 'head', 'admin', 'second'))
SESSION, RELAY_KEY = 'session-1', 'r' * 40
MODULES = ('support_help.people', 'support_help.devices', 'support_help.requests', 'support_help.pages', 'support_help.device_api',
           'support_help.relay_api', 'support_help.api', 'private_network.client_renewal', 'private_network.once',
           'private_network.thinclient_keys', 'custom_hr.access', 'custom_hr.pay_privacy', 'custom_hr.app_settings')


class Row(dict):
    __getattr__ = dict.get


class Denied(Exception):
    pass


def matches(row, filters):
    for field, want in (filters or {}).items():
        have = row.get(field)
        op, value = want if isinstance(want, (list, tuple)) else ('=', want)
        if op == '=' and have != value or op == 'in' and have not in value or op == '>' and not (have and have > value) \
                or op == '<' and not (have and have < value):
            return False
    return True


class Site(unittest.TestCase):
    def setUp(self):
        self.at = datetime.datetime(2026, 12, 26, 9, 0)
        self.clock = 1_800_000_000.0
        self.cache, self.errors, self.live, self.administrators, self.paused = {}, [], {(self.session(user), user) for user in (ASKER, LEAD, HEAD, ADMIN, ADMIN2)}, {ADMIN, ADMIN2}, set()
        self.settings, self.header = {}, RELAY_KEY
        self.way = 'windows-client'
        self.db = {
            'User': [Row(name=user, enabled=1, full_name=user.split('@')[0].title()) for user in (ASKER, LEAD, HEAD, ADMIN, ADMIN2)],
            'Has Role': [Row(name=user, parent=user, parenttype='User', role='System Manager') for user in (ADMIN, ADMIN2)],
            'Employee': [Row(name='E1', user_id=ASKER, status='Active', reports_to='E2'),
                         Row(name='E2', user_id=LEAD, status='Active', reports_to='E3'),
                         Row(name='E3', user_id=HEAD, status='Active', reports_to=None)],
            'Windows Client': [Row(name=MKEY, machine_key=MKEY, node_name=WC, renew_key=KEY.public_key().public_bytes_raw().hex(),
                                   until='2026-12-31', person=ASKER)]}
        f = self.frappe = types.ModuleType('frappe')
        f.conf = {'host_name': SITE, 'cloud_support_relay': {'key': RELAY_KEY}}
        f.session = types.SimpleNamespace(user=ASKER)
        f.local = types.SimpleNamespace(site='site1', flags=types.SimpleNamespace(), response={})
        f.whitelist = lambda **_: lambda fn: fn
        f._ = lambda text: text
        f.PermissionError = Denied
        f.log_error = lambda title=None, message=None: self.errors.append((title, message))
        f.get_request_header = lambda name: self.header
        f.get_roles = lambda user: [row['role'] for row in self.db.get('Has Role', ()) if row['parent'] == user]
        f.get_all = self.get_all
        f.get_doc = self.get_doc
        f.db = types.SimpleNamespace(get_value=self.get_value, get_values=self.get_values, set_value=self.set_value, commit=lambda: None, rollback=lambda: None,
                                     exists=lambda doctype, filters: False)
        f.cache = types.SimpleNamespace(
            make_key=lambda key: key, set_value=lambda key, value, expires_in_sec=None: self.cache.__setitem__(key, value),
            get_value=lambda key: self.cache.get(key), delete_value=lambda key: self.cache.pop(key, None),
            incr=lambda key: self.cache.__setitem__(key, self.cache.get(key, 0) + 1) or self.cache[key], expire=lambda *_: None,
            set=lambda key, value, nx=False, ex=None: None if nx and key in self.cache else (self.cache.__setitem__(key, value) or True))
        utils = types.ModuleType('frappe.utils')
        utils.now_datetime = lambda: self.at
        f.utils = utils
        limiter = types.ModuleType('frappe.rate_limiter')
        limiter.rate_limit = lambda **_: lambda fn: fn
        self.named = {'frappe': f, 'frappe.utils': utils, 'frappe.rate_limiter': limiter}
        patch = mock.patch.dict(sys.modules, self.named)
        patch.start()
        self.addCleanup(patch.stop)
        for name in MODULES:
            package, _, last = f'{APP}.{name}'.rpartition('.')
            kept = mock.patch.dict(vars(importlib.import_module(package)))
            kept.start()
            self.addCleanup(kept.stop)
            vars(sys.modules[package]).pop(last, None)
            sys.modules.pop(f'{APP}.{name}', None)
        for name in MODULES:
            setattr(self, name.split('.')[1], importlib.import_module(f'{APP}.{name}'))
        self.people._administrators = lambda: types.SimpleNamespace(paused=lambda user: user in self.paused,
                                                                   is_admin=lambda user: user in self.administrators)
        presence = types.ModuleType('presence')
        presence.INCIDENT = 'Presence Incident'
        sso = types.ModuleType('sso')
        sso.computer_session = lambda: self.session(f.session.user) if (self.session(f.session.user), f.session.user) in self.live else None
        sso.current_record = lambda: {'way': self.way}
        registry = sqlite3.connect(':memory:', check_same_thread=False)
        self.addCleanup(registry.close)
        registry.row_factory = sqlite3.Row
        registry.execute('CREATE TABLE sessions (site TEXT, hash TEXT, client TEXT)')
        registry.execute('INSERT INTO sessions VALUES(?,?,NULL)', ('site1', SESSION))
        sso.registry = lambda: registry
        sso.computer_session_live = lambda session, user: (session, user) in self.live
        for package, name, fake in (('custom_hr', 'presence', presence), ('portal', 'sso', sso)):
            for each in (mock.patch.dict(sys.modules, {f'{APP}.{package}.{name}': fake}),
                         mock.patch.object(importlib.import_module(f'{APP}.{package}'), name, fake, create=True)):
                each.start()
                self.addCleanup(each.stop)
        real = self.app_settings.BY_KEY
        self.app_settings.value = lambda key: self.settings.get(key, real[key].default)
        for module in (self.device_api, self.relay_api, self.api):
            clock = mock.patch.object(module, 'time', types.SimpleNamespace(time=lambda: self.clock))
            clock.start()
            self.addCleanup(clock.stop)

    @staticmethod
    def session(user):
        return SESSION if user == ASKER else 'session-' + user

    # ---- the fake site ----
    def get_values(self, doctype, filters, field, for_update=False, pluck=False):
        self.assertTrue(for_update and pluck)
        return [row[field] for row in self.db.get(doctype, ()) if matches(row, filters)]

    def get_all(self, doctype, filters=None, fields=None, pluck=None, order_by=None, limit=None, limit_page_length=None, **_):
        rows = [Row(row) for row in self.db.get(doctype, ()) if matches(row, filters)]
        if order_by:
            field, _, way = order_by.partition(' ')
            rows.sort(key=lambda row: str(row.get(field)), reverse=way == 'desc')
        rows = rows[:limit or limit_page_length or None]
        if fields and 'name' in fields:
            rows = [Row({field: row.get(field) for field in fields}) for row in rows]
        return [row.get(pluck) for row in rows] if pluck else rows

    def get_value(self, doctype, name, fields, as_dict=False, for_update=False):
        row = next((row for row in self.db.get(doctype, ()) if str(row['name']).lower() == str(name).lower()), None)
        if not row:
            return None
        if isinstance(fields, str):
            return row.get(fields)
        return Row({field: row.get(field) for field in fields})

    def set_value(self, doctype, name, values, update_modified=True):
        next(row for row in self.db[doctype] if row['name'] == name).update(values)

    def get_doc(self, values, name=None):
        if name:
            return next(row for row in self.db[values] if row['name'] == name)
        return types.SimpleNamespace(insert=lambda ignore_permissions=False: self.db.setdefault(values['doctype'], []).append(Row(values)))

    def later(self, **span):
        step = datetime.timedelta(**span)
        self.at += step
        self.clock += step.total_seconds()

    def as_(self, user, call, *args, **fields):
        self.frappe.session.user = user
        return call(*args, **fields)

    def ask(self, kind='work'):
        answer = self.as_(ASKER, self.api.ask, kind)
        self.assertTrue(answer['ok'], answer)
        return answer['id']

    def row(self, id_):
        return next(row for row in self.db['Help Request'] if row['name'] == id_)

    def lines(self, id_):
        return [(row['helper'], row.get('reason'), bool(row.get('allowed_at')), row.get('ended_at')) for row in self.db['Help Attempt']
                if row['request'] == id_]

    def sign(self, what, *rest, name=WC, key=KEY, site=SITE):
        kind = 'wc' if name.startswith('wc-') else 'tc'
        return key.sign('\n'.join((f'{kind}-support-{what}-v1', site, MKEY, name, *rest)).encode()).hex()

    def view(self, id_, name=WC, **changed):
        return self.device_api.view(**dict(dict(machine_key=MKEY, name=name, view=id_, signature=self.sign('view', id_, name=name)), **changed))

    def answer(self, id_, word='allow', challenge=None, name=WC):
        challenge = challenge or self.view(id_, name=name)['challenge']
        return self.device_api.answer(MKEY, name, id_, challenge, word, self.sign('answer', id_, challenge, word, name=name))

    def allowed(self, helper=LEAD):
        id_ = self.ask()
        self.assertEqual(self.as_(helper, self.api.take, id_), {'ok': True})
        self.assertEqual(self.answer(id_), {'ok': True})
        return id_

    def ticket(self, id_, helper=LEAD):
        return self.as_(helper, self.api.viewer, id_)


class Who(Site):
    def test_everyone_up_the_line_and_only_them(self):
        self.assertEqual(self.people.helpers(ASKER, 'work'), [LEAD, HEAD])
        self.assertEqual(self.people.helpers(ASKER, 'computer'), [ADMIN, ADMIN2])
        self.assertEqual(self.people.helpers(ASKER, 'anything'), [])

    def test_nobody_above_means_the_administrators(self):
        self.assertEqual(self.people.helpers(HEAD, 'work'), [ADMIN, ADMIN2])
        self.db['Employee'] = []
        self.assertEqual(self.people.helpers(ASKER, 'work'), [ADMIN, ADMIN2])
        self.assertEqual(self.people.helpers(ADMIN, 'work'), [ADMIN2], 'never the person themselves')

    def test_a_loop_ends(self):
        self.db['Employee'][2]['reports_to'] = 'E2'
        self.assertEqual(self.people.helpers(ASKER, 'work'), [LEAD, HEAD])
        self.db['Employee'][2]['reports_to'] = 'E1'
        self.assertEqual(self.people.helpers(ASKER, 'work'), [LEAD, HEAD], 'never the person themselves')
        self.db['Employee'][0]['reports_to'] = 'E1'
        self.assertEqual(self.people.helpers(ASKER, 'work'), [ADMIN, ADMIN2])

    def test_the_walk_ends_at_who_left_or_is_switched_off(self):
        self.db['Employee'][1]['status'] = 'Left'
        self.assertEqual(self.people.helpers(ASKER, 'work'), [ADMIN, ADMIN2])
        self.db['Employee'][1]['status'] = 'Active'
        self.db['User'][1]['enabled'] = 0
        self.assertEqual(self.people.helpers(ASKER, 'work'), [ADMIN, ADMIN2])

    def test_someone_without_an_account_is_passed_over_and_a_paused_one_does_not_count(self):
        self.db['Employee'][1]['user_id'] = None
        self.assertEqual(self.people.helpers(ASKER, 'work'), [HEAD])
        self.db['Employee'][1]['user_id'] = LEAD
        self.paused.add(LEAD)
        self.assertEqual(self.people.helpers(ASKER, 'work'), [HEAD])

    def test_administrators_by_role_and_by_the_sealed_record(self):
        self.administrators.discard(ADMIN)
        self.assertEqual(self.people.helpers(ASKER, 'computer'), [ADMIN2])
        self.db['Has Role'].clear()
        self.assertEqual(self.people.helpers(ASKER, 'computer'), [])
        self.assertEqual(self.as_(ASKER, self.api.ask, 'computer')['code'], 'nobody')


class Requests(Site):
    def test_the_whole_way(self):
        id_ = self.ask()
        mine = self.as_(ASKER, self.api.mine)['request']
        self.assertEqual((mine['state'], mine['asked_at'], mine['remind_minutes'], mine['attempt']), ('waiting', int(self.clock), 10, 0))
        self.assertEqual([(each['id'], each['name'], each['state']) for each in self.as_(HEAD, self.api.list)['requests']],
                         [(id_, 'Asker', 'waiting')])
        self.assertEqual(self.as_(ADMIN, self.api.list)['requests'], [], 'work goes to the line, not to administrators')
        self.assertEqual(self.as_(LEAD, self.api.take, id_), {'ok': True})
        self.assertEqual(self.as_(HEAD, self.api.list)['requests'][0]['state'], 'taken_by_other')
        seen = self.view(id_)
        self.assertEqual((seen['allowed'], seen['state'], seen['helper'], seen['kind'], seen['until']), (True, 'taken', 'Lead', 'work', 0))
        self.assertEqual(self.ticket(id_)['code'], 'waiting', 'no ticket before Allow')
        self.assertEqual(self.answer(id_, challenge=seen['challenge']), {'ok': True})
        ticket = self.ticket(id_)
        self.assertTrue(ticket['url'].startswith(f'wss://desk.example.com/support-relay/{id_}/1-'))
        self.assertNotIn(ticket['ticket'], ticket['url'])
        got = self.relay_api.redeem(ticket['ticket'], id_)
        self.assertEqual((got['device'], got['tag'], got['seconds']), (WC, 'tag:desktopclient', 3600))
        self.assertEqual(hashlib.sha256(got['secret'].encode()).hexdigest(), seen['secret_sha256'])
        self.assertTrue(self.relay_api.still(id_, got['attempt'])['allowed'])
        self.assertEqual(self.as_(ASKER, self.api.end, id_), {'ok': True})
        self.assertEqual((self.view(id_)['allowed'], self.relay_api.still(id_, 1)['allowed']), (False, False))
        self.assertEqual(self.as_(ASKER, self.api.mine)['request']['reason'], 'ended_person')
        self.assertNotIn(got['secret'], repr(self.db), 'the secret itself is never in the database')

    def test_one_request_of_a_person_at_a_time_and_ten_an_hour(self):
        for _ in range(self.api.ASKS_PER_HOUR):
            id_ = self.ask()
            self.assertEqual(self.as_(ASKER, self.api.ask, 'computer')['code'], 'already')
            self.as_(ASKER, self.api.cancel, id_)
        self.assertEqual(self.as_(ASKER, self.api.ask, 'work')['code'], 'too_many')
        self.assertEqual(self.as_(ASKER, self.api.ask, 'all')['code'], 'bad_request')

    def test_two_helpers_take_at_the_same_moment(self):
        id_ = self.ask()
        self.assertEqual(self.as_(LEAD, self.api.take, id_), {'ok': True})
        self.assertEqual(self.as_(HEAD, self.api.take, id_), {'ok': False, 'code': 'taken_by_other'})
        source = (ROOT / APP / 'support_help/requests.py').read_text(encoding='utf-8')
        self.assertIn('for_update=True', source.partition('def locked')[2].partition('\ndef ')[0], 'the row is locked before it is read')
        for name in ('take', 'drop', 'end', 'cancel', 'keep_waiting', 'viewer'):
            body = (ROOT / APP / 'support_help/api.py').read_text(encoding='utf-8').partition(f'def {name}(')[2].partition('\n@')[0]
            self.assertTrue('locked(' in body or '_own(' in body, name)

    def at_once(self, calls):
        """The calls in threads of their own, as MariaDB runs them: an ordinary read sees the tables as they were when the call
        began, a locking one waits for the other call's row and sees it as it is. All have begun before the first goes on."""
        begun, local, lock, out = threading.Barrier(len(calls)), threading.local(), threading.Lock(), []
        value, rows, values = self.get_value, self.get_all, self.get_values

        def locking():
            if not getattr(local, 'holds', False):
                lock.acquire()
                local.holds = True

        def snapshot(read, doctype, *args, **more):
            if doctype != 'Help Request':
                return read(doctype, *args, **more)
            kept = copy.copy(self)
            kept.db = local.db
            return read.__func__(kept, doctype, *args, **more)

        def get_value(*args, for_update=False, **more):
            if for_update:
                locking()
                return value(*args, **more)
            return snapshot(value, *args, **more)

        def get_values(*args, **more):
            locking()
            return values(*args, **more)

        def run(user, call, args):
            local.user, local.db = user, copy.deepcopy(self.db)
            begun.wait(5)
            try:
                out.append(call(*args))
            finally:
                if getattr(local, 'holds', False):
                    lock.release()
        session = type('Session', (), {'user': property(lambda _: local.user)})()
        with mock.patch.object(self.frappe, 'session', session), mock.patch.object(self.frappe, 'get_all', lambda *a, **k: snapshot(rows, *a, **k)), \
                mock.patch.multiple(self.frappe.db, get_value=get_value, get_values=get_values):
            threads = [threading.Thread(target=run, args=each) for each in calls]
            [each.start() for each in threads]
            [each.join(10) for each in threads]
        self.assertEqual(len(out), len(calls))
        return sorted(answer.get('code', 'ok') for answer in out)

    def test_two_takes_at_once_make_one_helper(self):
        for _ in range(20):
            self.db.pop('Help Request', None), self.db.pop('Help Attempt', None)
            id_ = self.ask()
            self.assertEqual(self.at_once([(LEAD, self.api.take, (id_,)), (HEAD, self.api.take, (id_,))]), ['ok', 'taken_by_other'])
            self.assertEqual((len(self.db['Help Attempt']), self.db['Help Attempt'][0]['helper']), (1, self.row(id_)['helper']))
            self.later(hours=2)

    def test_two_asks_at_once_make_one_request(self):
        for _ in range(20):
            self.db.pop('Help Request', None)
            self.assertEqual(self.at_once([(ASKER, self.api.ask, ('work',)), (ASKER, self.api.ask, ('computer',))]), ['already', 'ok'])
            self.assertEqual(len(self.db['Help Request']), 1)

    def test_every_attempt_keeps_its_line(self):
        id_ = self.allowed()
        start = self.at
        for _ in range(40):
            self.later(seconds=60)
            self.view(id_)
        seen = self.at
        self.later(minutes=5)
        self.assertEqual(self.as_(LEAD, self.api.take, id_), {'ok': True}, 'asked again after it was lost')
        lost = seen + datetime.timedelta(seconds=75)
        self.assertEqual(self.lines(id_), [(LEAD, 'lost', True, lost), (LEAD, None, False, None)])
        self.assertEqual(self.db['Help Attempt'][0]['allowed_at'], start, 'a view of 40 minutes stays in the record')
        self.as_(LEAD, self.api.drop, id_)
        self.as_(HEAD, self.api.take, id_)
        self.answer(id_, 'no_answer')
        over = self.at
        self.later(minutes=1)
        self.as_(HEAD, self.api.take, id_)
        self.answer(id_, 'decline')
        self.assertEqual(self.lines(id_), [(LEAD, 'lost', True, lost), (LEAD, 'ended_helper', False, over), (HEAD, 'no_answer', False, over),
                                           (HEAD, 'declined', False, self.at)])
        self.assertEqual(len({row['name'] for row in self.db['Help Attempt']}), 4)

    def test_a_question_nobody_saw_through_has_its_time(self):
        id_ = self.ask()
        self.as_(LEAD, self.api.take, id_)
        at = self.at
        self.later(minutes=30)
        self.requests.sweep()
        self.assertEqual(self.lines(id_), [(LEAD, 'no_answer', False, at + datetime.timedelta(seconds=90))])
        self.assertEqual(self.row(id_)['state'], 'waiting')

    def test_the_view_ends_with_the_helpers_sign_in(self):
        id_ = self.allowed()
        self.live.discard((self.session(LEAD), LEAD))
        self.assertFalse(self.view(id_)['allowed'])
        self.assertEqual((self.row(id_)['reason'], self.lines(id_)[0][1]), ('not_allowed', 'not_allowed'))
        id_ = self.ask()
        self.assertEqual(self.as_(LEAD, self.api.take, id_)['code'], 'not_allowed', 'no sign-in on a computer')
        self.as_(HEAD, self.api.take, id_)
        self.live.discard((self.session(HEAD), HEAD))
        self.requests.sweep()
        self.assertEqual(self.row(id_)['state'], 'waiting')

    def test_sixty_minutes_at_most(self):
        setting = self.app_settings.BY_KEY['support_help_minutes']
        self.assertEqual((setting.low, setting.default, setting.high), (5, 60, 60))

    def test_only_who_may_help_takes(self):
        id_ = self.ask()
        for user in (ASKER, ADMIN, 'Guest', 'nobody@example.com'):
            self.assertEqual(self.as_(user, self.api.take, id_)['code'], 'not_allowed', user)
        for bad in (None, '', 'x' * 32, [id_], {'name': id_}):
            self.assertEqual(self.as_(LEAD, self.api.take, bad)['code'], 'not_allowed')

    def test_no_answer_ask_again_and_back_to_the_others(self):
        id_ = self.ask()
        self.as_(LEAD, self.api.take, id_)
        old = self.view(id_)
        self.assertEqual(self.as_(LEAD, self.api.take, id_)['code'], 'not_allowed', 'the question is still open')
        self.assertEqual(self.answer(id_, 'no_answer', old['challenge']), {'ok': True})
        own = self.as_(LEAD, self.api.list)['requests'][0]
        self.assertEqual((own['mine'], own['state'], own['reason']), (True, 'taken', 'no_answer'))
        self.assertEqual(self.ticket(id_)['code'], 'no_answer')
        self.assertFalse(self.view(id_)['allowed'])
        self.assertEqual(self.answer(id_)['code'], 'not_known', 'a late Allow opens nothing')
        self.assertEqual(self.as_(LEAD, self.api.take, id_), {'ok': True})
        self.assertNotEqual(self.view(id_)['secret_sha256'], old['secret_sha256'], 'a new secret for each question')
        self.assertEqual(self.as_(LEAD, self.api.drop, id_), {'ok': True})
        self.assertEqual(self.as_(HEAD, self.api.list)['requests'][0]['state'], 'waiting')
        self.assertEqual(self.answer(id_)['code'], 'not_known')

    def test_a_device_that_says_nothing(self):
        id_ = self.ask()
        self.as_(LEAD, self.api.take, id_)
        self.later(seconds=91)
        self.assertEqual(self.as_(LEAD, self.api.list)['requests'][0]['reason'], 'no_answer')
        self.later(minutes=10)
        self.assertEqual(self.as_(HEAD, self.api.list)['requests'][0]['state'], 'waiting')

    def test_declined_ends_it(self):
        id_ = self.ask()
        self.as_(LEAD, self.api.take, id_)
        self.answer(id_, 'decline')
        self.assertEqual((self.row(id_)['state'], self.row(id_)['reason']), ('ended', 'declined'))
        self.assertEqual(self.ticket(id_)['code'], 'declined')
        self.assertEqual(self.as_(LEAD, self.api.take, id_)['code'], 'not_allowed')

    def test_time_limit_lost_and_take_again(self):
        id_ = self.allowed()
        for _ in range(3):
            self.later(seconds=60)
            self.assertTrue(self.view(id_)['allowed'])
        self.later(seconds=80)
        self.assertEqual(self.as_(LEAD, self.api.list)['requests'][0]['reason'], 'lost')
        self.assertFalse(self.view(id_)['allowed'])
        self.assertEqual(self.as_(HEAD, self.api.take, id_)['code'], 'not_allowed')
        self.assertEqual(self.as_(LEAD, self.api.take, id_), {'ok': True}, 'the same helper asks again')
        self.assertEqual(self.ticket(id_)['code'], 'waiting', 'the person is asked anew')
        self.assertEqual(self.answer(id_), {'ok': True})
        for _ in range(60):
            self.later(seconds=61)
            self.view(id_)
        self.assertEqual(self.row(id_)['reason'], 'time_limit')

    def test_rights_are_read_anew(self):
        id_ = self.allowed()
        self.paused.add(LEAD)
        self.assertFalse(self.view(id_)['allowed'])
        self.assertEqual(self.row(id_)['reason'], 'not_allowed')
        self.paused.clear()
        self.later(minutes=1)
        id_ = self.allowed()
        self.live.discard((SESSION, ASKER))
        self.assertFalse(self.relay_api.still(id_, 1)['allowed'])
        self.assertEqual(self.row(id_)['reason'], 'signed_out')

    def test_the_sweep_writes_and_the_purge_deletes_only_old_ones(self):
        id_ = self.ask()
        self.as_(LEAD, self.api.take, id_)
        self.as_(LEAD, self.api.drop, id_)
        self.later(hours=13)
        self.requests.sweep()
        self.assertEqual(self.row(id_)['reason'], 'no_answer')
        gone = []
        self.frappe.delete_doc = lambda doctype, name, **_: gone.append((name, self.frappe.local.flags.support_help_purge))
        self.later(days=300)
        self.requests.purge()
        self.assertEqual(gone, [])
        self.later(days=100)
        self.requests.purge()
        self.assertEqual((gone, self.frappe.local.flags.support_help_purge), ([(f'{id_}-1', True), (id_, True)], False))

    def test_a_long_wait_is_said_and_may_go_on(self):
        id_ = self.ask()
        self.assertFalse(self.as_(ASKER, self.api.mine)['request']['remind'])
        self.later(minutes=11)
        self.assertTrue(self.as_(ASKER, self.api.mine)['request']['remind'])
        self.assertEqual(self.as_(ASKER, self.api.keep_waiting, id_), {'ok': True})
        self.assertFalse(self.as_(ASKER, self.api.mine)['request']['remind'])
        self.assertEqual(self.as_(LEAD, self.api.keep_waiting, id_)['code'], 'not_allowed')

    def test_a_get_writes_nothing(self):
        id_ = self.ask()
        self.later(hours=13)
        self.as_(ASKER, self.api.mine), self.as_(LEAD, self.api.list)
        self.assertEqual(self.row(id_)['state'], 'waiting')


class Devices(Site):
    def test_the_device_is_the_one_the_erp_knows(self):
        self.assertEqual(self.row(self.ask())['device'], WC)
        self.db['Windows Client'][0]['person'] = HEAD
        self.assertIsNone(self.devices.of(SESSION, ASKER, self.way))
        self.devices.keep(SESSION, MKEY)
        self.assertEqual(self.devices.of(SESSION, ASKER, self.way)['device'], WC)
        self.db['Windows Client'][0]['until'] = '2026-12-25'
        self.assertIsNone(self.devices.of(SESSION, ASKER, self.way), 'an approval that ran out')

    def test_two_clients_of_one_person_are_not_guessed(self):
        self.db['Windows Client'].append(Row(self.db['Windows Client'][0], name='c' * 32, node_name='wc-ffffffff'))
        self.assertIsNone(self.devices.of(SESSION, ASKER, self.way))

    def thin(self, proof='TPM'):
        self.way = 'thin-client'
        self.db['Thin Client Session'] = [Row(name='s', user=ASKER, status='open', profile='Work', proof=proof, last_seen=self.at,
                                              started_at=self.at, device=TC)]
        self.db['Thin Client Key'] = [Row(name='k', node_name=TC, machine_key=MKEY, valid_until=self.at + datetime.timedelta(days=1),
                                          public_key=KEY.public_key().public_bytes_raw().hex())]

    def test_a_thin_client_only_with_its_proof(self):
        self.thin(self.thinclient_keys.TPM)
        id_ = self.ask()
        self.as_(LEAD, self.api.take, id_)
        self.assertTrue(self.view(id_, name=TC)['allowed'])
        self.assertEqual(self.answer(id_, name=TC), {'ok': True})
        self.assertEqual(self.relay_api.redeem(self.ticket(id_)['ticket'], id_)['tag'], 'tag:thinclient')
        self.thin('none')
        self.assertIsNone(self.devices.of(SESSION, ASKER, self.way))

    def test_signatures(self):
        id_ = self.ask()
        self.as_(LEAD, self.api.take, id_)
        other = Ed25519PrivateKey.from_private_bytes(b'\x01' * 32)
        challenge = self.view(id_)['challenge']
        for why, signature in {'another key': self.sign('view', id_, key=other), 'another site': self.sign('view', id_, site='https://x.example.com'),
                               'an answer': self.sign('answer', id_, challenge, 'allow'), 'none': None, 'short': 'ab'}.items():
            self.assertEqual(self.view(id_, signature=signature)['code'], 'bad_proof', why)
        good = self.sign('answer', id_, challenge, 'decline')
        self.assertEqual(self.device_api.answer(MKEY, WC, id_, challenge, 'allow', good)['code'], 'bad_proof', 'the word is signed')
        self.assertEqual(self.device_api.answer(MKEY, WC, id_, challenge, 'yes', good)['code'], 'bad_request')
        self.assertEqual(self.answer(id_, 'allow', challenge), {'ok': True})
        self.assertEqual(self.answer(id_, 'allow', challenge)['code'], 'bad_proof', 'a replay')
        old = self.view(id_)['challenge']
        self.later(seconds=61)
        self.assertEqual(self.answer(id_, 'ended:lost', old)['code'], 'bad_proof', 'too old')

    def test_a_challenge_of_the_question_before(self):
        id_ = self.ask()
        self.as_(LEAD, self.api.take, id_)
        old = self.view(id_)['challenge']
        self.as_(LEAD, self.api.drop, id_)
        self.as_(HEAD, self.api.take, id_)
        self.assertEqual(self.answer(id_, 'allow', old)['code'], 'not_known', 'an Allow for one helper is none for another')
        self.assertEqual(self.row(id_)['state'], 'taken')

    def test_only_its_own_request(self):
        id_ = self.ask()
        self.db['Windows Client'].append(Row(self.db['Windows Client'][0], name='c' * 32, node_name='wc-ffffffff'))
        text = '\n'.join(('wc-support-view-v1', SITE, 'c' * 32, 'wc-ffffffff', id_)).encode()
        self.assertEqual(self.device_api.view('c' * 32, 'wc-ffffffff', id_, KEY.sign(text).hex())['code'], 'not_known')
        self.assertEqual(self.view('0' * 32)['code'], 'not_known')
        self.assertEqual(self.view(id_, machine_key='B' * 32)['code'], 'bad_request')

    def test_too_many(self):
        id_ = self.ask()
        self.cache.update({key: 600 for key in [f'{self.device_api.COUNTS}{MKEY}:{self.at:%Y%m%d%H}']})
        self.assertEqual(self.view(id_)['code'], 'too_many')

    def test_the_vectors_of_the_interface_page(self):
        """The thin client's and the node's tests hold the same values."""
        view, challenge = 'c' * 32, 'd' * 64
        for name, what, rest, signature in VECTORS:
            text = self.device_api.message(what, SITE, MKEY, name, view, *([challenge] if rest else []), *rest)
            self.assertEqual(KEY.sign(text).hex(), signature, (name, what))


# (node name, question, its answer, signature); key 32 bytes 07, machine key 32 x b, view 32 x c, challenge 64 x d.
VECTORS = [
    ('thinclient-a1b2c3', 'view', [],
     'f93bd4225500f39fa71302e5fc77feaee6dedb39bac827997c546c6c087d6b018b6c4191895efbf10a74fef8c6b180c655241b651120d691cf91172053562607'),
    ('thinclient-a1b2c3', 'answer', ['allow'],
     '6cd25fa9f43cbbf60feb3e0e2950cc35ba08ce03bd1e2634f964f311b45af80a700ba3275830f39ac5c4c24d88dc619631dc6b91f1c04da0c06d7fb9c1765d06'),
    ('wc-0123abcd', 'view', [],
     'e8fb8b963a4ff688ed28e612e221a60b8e888c89e7ae7609b2f558e3b56fd9d26ac8097f021cb1f9b9400fa05d864bb2515811b9dd15d0815fd6246edbc7f104'),
    ('wc-0123abcd', 'answer', ['allow'],
     '5255728d9f9c541f781f0462d33c7101dc6d4a8066d3eeb17b66c58b6b56d8c2b0e20bc225169355876446a9fcd3b0ec3e3ef8612c6b4bc83568792a377bd90f'),
]


class Relay(Site):
    def test_a_ticket_is_good_once_for_30_seconds_and_for_its_request(self):
        id_ = self.allowed()
        ticket = self.ticket(id_)['ticket']
        self.assertNotIn(ticket, repr(self.cache), 'kept as a hash')
        self.assertEqual(self.relay_api.redeem(ticket, '0' * 32)['code'], 'not_allowed')
        self.assertEqual(self.relay_api.redeem(ticket, id_)['code'], 'not_allowed', 'used up by the wrong try')
        late = self.ticket(id_)['ticket']
        self.later(seconds=31)
        self.assertEqual(self.relay_api.redeem(late, id_)['code'], 'not_allowed')
        self.view(id_)
        one, two = self.ticket(id_)['ticket'], self.ticket(id_)['ticket']
        self.assertTrue(self.relay_api.redeem(one, id_)['ok'])
        self.assertEqual(self.relay_api.redeem(two, id_)['code'], 'not_allowed', 'the secret leaves once')
        self.assertEqual(self.ticket(id_)['code'], 'not_allowed')

    @unittest.skipUnless(shutil.which('node'), 'node is not installed')
    def test_the_desk_takes_the_address_the_erp_gives(self):
        """The ERP's real function against the Desk's real check (www/place_holder.html): each alone was green while the two did
        not fit (27 December 2026)."""
        page = (ROOT / 'erpnext_drive_integrations/www/place_holder.html').read_text(encoding='utf-8')
        check = page[page.index('function helpRelay('):page.index('/* P347-MODEL-END */')]
        for host in ('', 'help.example.com'):
            self.frappe.conf['cloud_support_relay']['host'] = host
            url = self.relay_api.address(SITE, 'c' * 32, 1, '1' * 64)
            out = subprocess.run(['node', '-e', check + f'console.log(helpRelay({json.dumps(url)},{json.dumps(SITE)}))'], capture_output=True, text=True, timeout=60)
            self.assertEqual(out.stdout.strip(), url, out.stderr)

    def test_the_relays_address(self):
        """The same value stands in integrations/support-relay/relay_test.go."""
        conf = self.frappe.conf['cloud_support_relay']
        conf['key'] = 'relay-key-0123456789abcdef-0123456789'
        end = ('/support-relay/cccccccccccccccccccccccccccccccc/1-' + hashlib.sha256(b'1' * 64).hexdigest()
               + '-c6e5025fddc46e8c15ae96156801d25312be03d8b33c6ff31321cf6f32cb31ce')
        self.assertEqual(self.relay_api.address(SITE, 'c' * 32, 1, '1' * 64), 'wss' + SITE[5:] + end)
        for host in ('', None):
            conf['host'] = host
            self.assertEqual(self.relay_api.address(SITE, 'c' * 32, 1, '1' * 64), 'wss' + SITE[5:] + end)
        conf['host'] = 'help.example.com'
        self.assertEqual(self.relay_api.address(SITE, 'c' * 32, 1, '1' * 64), 'wss://help.example.com' + end)
        id_ = self.allowed()
        self.assertTrue(self.ticket(id_)['url'].startswith('wss://help.example.com/support-relay/' + id_))
        for bad in ('https://help.example.com', 'help.example.com/x', 'help.example.com:444', 'Help.example.com', '192.0.2.1', 'help',
                    'a@b.example.com', 7):
            conf['host'] = bad
            self.assertEqual(self.ticket(id_)['code'], 'not_available', bad)

    def test_only_a_host_the_desk_takes_is_given_out(self):
        """The same rule as the Desk's own check (helpRelay): its name, one below it, or one beside it."""
        page = (ROOT / 'erpnext_drive_integrations/www/place_holder.html').read_text(encoding='utf-8')
        check = page[page.index('function helpRelay('):page.index('/* P347-MODEL-END */')]
        pairs, tail = [], 'c' * 32 + '/1-' + '0' * 64 + '-' + '0' * 64
        for site, good, bad in (
                (SITE, ('help.example.com', 'a.b.example.com', 'help.desk.example.com', 'desk.example.com'),
                 ('example.com', 'help.example.net', 'example.com.evil.net', 'helpexample.com', 'desk.example.com.evil.net')),
                ('https://example.com', ('help.example.com',), ('help.com', 'other.com')),
                ('https://desk.example.com:8443', ('desk.example.com:8443',), ('help.example.com', 'desk.example.com'))):
            for host in (*good, *bad):
                self.frappe.conf['cloud_support_relay']['host'] = host
                self.errors.clear()
                url = self.relay_api.address(site, 'c' * 32, 1, '1' * 64)
                self.assertEqual(url is not None, host in good, (site, host))
                self.assertEqual(len(self.errors), int(host in bad))
                if host in bad:
                    self.assertIn('cloud_support_relay', self.errors[0][0])
                    self.assertIn(host, self.errors[0][1])
                pairs.append((f'wss://{host}/support-relay/{tail}', site, host in good))
        if shutil.which('node'):
            out = subprocess.run(['node', '-e', check + f'console.log(JSON.stringify({json.dumps(pairs)}.map(x=>!!helpRelay(x[0],x[1]))))'],
                                 capture_output=True, text=True, timeout=60)
            self.assertEqual(json.loads(out.stdout), [each[2] for each in pairs], out.stderr)

    def test_the_relays_own_key(self):
        id_ = self.allowed()
        ticket = self.ticket(id_)['ticket']
        for shown in (None, '', 'x' * 40, RELAY_KEY + 'x', 'é' * 40):
            self.header = shown
            self.assertEqual(self.relay_api.redeem(ticket, id_)['code'], 'not_allowed')
            self.assertEqual(self.relay_api.still(id_, 1)['code'], 'not_allowed')
        self.header = ''
        for conf in (None, {}, {'key': ''}, {'key': 'short'}, 'word'):
            self.frappe.conf['cloud_support_relay'] = conf
            self.assertEqual(self.relay_api.still(id_, 1)['code'], 'not_allowed')
            self.assertEqual(self.ticket(id_)['code'], 'not_available')

    def test_the_relay_says_why_it_ended(self):
        id_ = self.allowed()
        self.assertEqual(self.relay_api.still(id_, 1, over='time_limit')['allowed'], True, 'not its word to say')
        self.assertFalse(self.relay_api.still(id_, 0, over='lost')['allowed'], 'another question\'s view')
        self.assertEqual(self.row(id_)['state'], 'allowed')
        self.assertFalse(self.relay_api.still(id_, 1, over='lost')['allowed'])
        self.assertEqual(self.row(id_)['reason'], 'lost')


class Pages(Site):
    """The page rules on a site with a few record types; `rights` is what Frappe itself would say."""

    def setUp(self):
        super().setUp()
        self.meta = {}
        for name, module, more in (
                ('Item', 'Stock', {}), ('Task', 'Projects', {}), ('Salary Slip', 'Payroll', {'fields': [Row(fieldname='employee')]}),
                ('Employee', 'HR', {}), ('Item Price List', 'Stock', {}), ('Stock Settings', 'Stock', {'issingle': 1}),
                ('Communication', 'Core', {}), ('Bank Line', 'Accounts', {'istable': 1, 'fields': [Row(fieldname='number', mask=1, permlevel=0)]}),
                ('Bank Letter', 'Accounts', {'fields': [Row(fieldname='lines', fieldtype='Table', options='Bank Line')]}), ('Lead', 'CRM', {'default_view': 'Kanban'}),
                ('Bank Account', 'Accounts', {'fields': [Row(fieldname='number', mask=1, permlevel=0)]})):
            self.meta[name] = types.SimpleNamespace(**dict(dict(
                name=name, module=module, istable=0, is_virtual=0, issingle=0, default_view=None, fields=[], levels={}), **more))
            meta = self.meta[name]
            meta.has_field = lambda field, meta=meta: any(each['fieldname'] == field for each in meta.fields)
            meta.get_permlevel_access = lambda kind, user=None, meta=meta: meta.levels.get((kind, user), [0] if kind == 'read' else [])
        self.db.update({
            'DocType': [Row(name=name, istable=self.meta[name].istable) for name in self.meta], 'DocType Layout': [],
            'Module Def': [Row(name=name) for name in ('Stock', 'HR', 'Projects', 'Payroll', 'Core')],
            'Workspace': [Row(name='Stock', title='Stock', public=1, module='Stock'),
                          Row(name='Selling', title='Selling', public=1, module='Selling', number_cards=[1]),
                          Row(name=f'Mine-{ASKER}', title='Mine', public=0, for_user=ASKER, module='Stock')],
            'Report': [Row(name='Stock Ledger', ref_doctype='Item', module='Stock', disabled=0, report_type='Script Report'),
                       Row(name='Stock Balance', ref_doctype='Item', module='Stock', disabled=0, report_type='Query Report'),
                       Row(name='Salary Register', ref_doctype='Salary Slip', module='Payroll', disabled=0, report_type='Query Report'),
                       Row(name='My Balance', ref_doctype='Item', module='Stock', disabled=0, report_type='Custom Report',
                           reference_report='Stock Balance')],
            'Item': [Row(name='I-1'), Row(name='A/B')], 'Task': [Row(name='T-1', owner=LEAD)], 'Employee': self.db['Employee'],
            'Salary Slip': [Row(name='Sal Slip/1', employee='E1'), Row(name='Sal Slip/2', employee='E2')]})
        self.rights = {(LEAD, name, right) for name in self.meta for right in ('read', 'create', 'report')}
        self.record = lambda user, doctype, name: True
        self.where, self.user_permissions, self.see_pay = {}, {}, set()
        f = self.frappe
        f.get_meta = lambda name: self.meta[name]
        f.get_installed_apps = lambda: ['frappe', 'erpnext', APP]
        f.has_permission = lambda doctype, right='read', doc=None, user=None: (user, doctype, right) in self.rights and (
            doc is None or self.record(user, doctype, doc))
        base = sqlite3.connect(':memory:')
        self.addCleanup(base.close)
        base.execute('CREATE TABLE tabItem (name, owner, item_group)')
        base.executemany('INSERT INTO tabItem VALUES (?, ?, ?)', [('I-1', LEAD, 'Steel'), ('I-2', ASKER, 'Wood'), ('I-3', ASKER, None)])
        f.db.sql = lambda query, values: base.execute(
            re.sub(r'^SET STATEMENT \S+ FOR ', '', query).replace('%(one)s', ':one').replace('%%', '%'), values).fetchall()
        view = types.ModuleType('frappe.desk.reportview')

        def conditions(doctype, user=None):
            if (user, doctype, 'read') not in self.rights and user != ASKER:
                raise Denied
            return self.where.get((user, doctype), '')
        view.build_match_conditions = conditions
        permissions = types.ModuleType('frappe.permissions')
        permissions.get_user_permissions = lambda user: self.user_permissions.get(user, {})
        patch = mock.patch.dict(sys.modules, {'frappe.desk': types.ModuleType('frappe.desk'), 'frappe.desk.reportview': view,
                                              'frappe.permissions': permissions})
        patch.start()
        self.addCleanup(patch.stop)
        self.pay_privacy.sees_all = lambda user=None: user in self.see_pay
        self.pay_privacy.may_see = lambda employee, user=None: user in self.see_pay or bool(employee) and any(
            row['name'] == employee and row['user_id'] == user for row in self.db['Employee'])
        self.id = self.ask()
        self.as_(LEAD, self.api.take, self.id)

    def shows(self, route, app='erpnext'):
        answer = self.as_(ASKER, self.api.may_show, self.id, app, route)
        self.assertEqual((set(answer), answer['ok']), ({'ok', 'show'}, True))
        return answer['show']

    def test_plain_pages_of_the_helper(self):
        for route in ('/desk/item', '/desk/item/view/list', '/desk/item/I-1', '/desk/item/A/B', '/desk/item/A%2FB', '/desk/stock/item',
                      '/desk/stock/item/I-1', '/desk/stock-settings', '/desk/stock', '/desk/item?status=x',
                      '/desk/query-report/Stock Balance', '/desk/query-report/Stock%20Balance', '/desk/stock/query-report/Stock%20Balance'):
            self.assertTrue(self.shows(route), route)
        self.assertEqual(self.errors, [])

    def test_everything_unknown_is_covered(self):
        for route in (None, '', '/', '/desk', '/desk/', '/app/item', 'desk/item', '//desk/item', '/desk//item', '/desk/./item', '/desk/../item',
                      '/desk/%2e%2e/item', '/desk/item/', '/desk/item%', '/desk/item%2', '/desk/%69tem%00', '/desk/item/I-1%2525', '/desk/item/%252e',
                      '/desk/item\\I-1', '/desk/item/%5cx', '/desk/item/\u202eI-1', '/desk/item/%E2%80%AEI-1', '/desk/item/%ff', '/desk/Item',
                      '/desk/item/ I-1', '/desk/item/i-1', '/desk/item/I-9', '/desk/item/view', '/desk/item/view/kanban/x', '/desk/item/view/calendar',
                      '/desk/item/view/dashboard', '/desk/item/view/image', '/desk/lead', '/desk/print/Item/I-1', '/desk/List/Item', '/desk/Form/Item/I-1',
                      '/desk/private/mine', '/desk/mine', '/desk/selling', '/desk/onboarding', '/desk/dashboard-view/x', '/desk/communication',
                      '/desk/communication/c', '/desk/stock/unknown', '/desk/query-report', '/desk/query-report/None', '/desk/query-report/Stock Balance/x',
                      '/desk/item#/desk/task', '/desk/item/' + 'x' * 700, '/desk/a/b/c/d/e/f/g/h/i', ['/desk/item'], {'a': 1}, 5):
            self.assertFalse(self.shows(route), route)

    def test_other_apps_are_covered(self):
        for app in (None, '', 'mail', 'chat', 'drive', 'web', 'editor', 'cameras', ['erpnext']):
            self.assertFalse(self.shows('/desk/item', app), app)

    def test_only_the_persons_own_running_request(self):
        self.assertTrue(self.shows('/desk/item'))
        for user in (LEAD, HEAD, 'Guest'):
            self.assertFalse(self.as_(user, self.api.may_show, self.id, 'erpnext', '/desk/item')['show'])
        self.as_(LEAD, self.api.drop, self.id)
        self.assertFalse(self.shows('/desk/item'))

    def test_records_by_the_helpers_rights(self):
        self.record = lambda user, doctype, name: name != 'I-1'
        self.assertFalse(self.shows('/desk/item/I-1'))
        self.rights.discard((LEAD, 'Item', 'read'))
        for route in ('/desk/item', '/desk/item/A/B', '/desk/query-report/Stock Balance', '/desk/item/new-item-abc'):
            self.assertFalse(self.shows(route), route)

    def test_a_record_not_saved_yet_is_covered(self):
        """Duplicate and "Create" open the same address already filled, from a record the helper may not be able to open."""
        for route in ('/desk/item/new-item-abc', '/desk/item/new', '/desk/item/new-item-1', '/desk/stock/item/new-item-abc'):
            self.assertFalse(self.shows(route), route)

    def test_pay(self):
        for route in ('/desk/salary-slip', '/desk/salary-slip/Sal Slip/1', '/desk/query-report/Salary Register', '/desk/payroll/salary-slip/Sal%20Slip/1',
                      '/desk/salary-slip/new-salary-slip-x'):
            self.assertFalse(self.shows(route), route)
        self.assertTrue(self.shows('/desk/salary-slip/Sal Slip/2'), 'the helper\'s own')
        self.see_pay.add(LEAD)
        for route in ('/desk/salary-slip', '/desk/salary-slip/Sal Slip/1', '/desk/query-report/Salary Register'):
            self.assertTrue(self.shows(route), route)

    def test_an_employees_page_with_pay_numbers(self):
        self.assertFalse(self.shows('/desk/employee/E1'), 'the person sees their own pay there, the helper would not')
        self.assertTrue(self.shows('/desk/employee/E3'), 'neither of them sees pay there')

    def test_lists_compare_rows_not_names(self):
        steel, wood = "`tabItem`.`item_group` = 'Steel'", "`tabItem`.`item_group` = 'Wood'"
        cases = [('', steel, False), (steel, steel, True), (steel, wood, False), (steel, f'({steel} OR {wood})', True),
                 (f"`tabItem`.`owner` = '{ASKER}'", wood, False), ("`tabItem`.`item_group` LIKE '%%ood'", wood, True), (steel, '', True)]
        for person, helper, expected in cases:
            self.where = {(ASKER, 'Item'): person, (LEAD, 'Item'): helper}
            self.assertEqual(self.shows('/desk/item'), expected, (person, helper))
            self.assertEqual(self.shows('/desk/item?item_group=Steel'), expected, 'a filter in the address changes nothing')

    def test_shared_records(self):
        """A record shared with the person alone is a row the helper's condition leaves out."""
        self.where = {(ASKER, 'Item'): "(`tabItem`.`owner` = 'x' OR `tabItem`.`name` IN ('I-2'))", (LEAD, 'Item'): "`tabItem`.`owner` = 'x'"}
        self.assertFalse(self.shows('/desk/item'))

    def test_reports(self):
        self.user_permissions = {LEAD: {'Company': [1]}}
        self.assertFalse(self.shows('/desk/query-report/Stock Balance'), 'a report\'s own code may not apply them')
        self.user_permissions = {}
        self.where = {(LEAD, 'Item'): "`tabItem`.`owner` = 'x'"}
        self.assertFalse(self.shows('/desk/query-report/Stock Balance'))
        self.where = {}
        self.db['Has Role'].append(Row(name='r', parent='Stock Balance', parenttype='Report', role='Stock Manager'))
        self.assertFalse(self.shows('/desk/query-report/Stock Balance'))
        self.db['Has Role'].append(Row(name='l', parent=LEAD, parenttype='User', role='Stock Manager'))
        self.assertTrue(self.shows('/desk/query-report/Stock Balance'))
        self.db['Report'][1]['disabled'] = 1
        self.assertFalse(self.shows('/desk/query-report/Stock Balance'))

    def test_reports_that_may_choose_their_rows_by_who_asks_are_covered(self):
        for name in ('Stock Ledger', 'My Balance'):
            self.assertFalse(self.shows('/desk/query-report/' + name), name)

    def test_fields_of_a_higher_level_and_masks(self):
        self.meta['Item'].levels = {('read', ASKER): [0, 1], ('read', LEAD): [0]}
        for route in ('/desk/item', '/desk/item/I-1', '/desk/query-report/Stock Balance'):
            self.assertFalse(self.shows(route), route)
        self.assertTrue(self.shows('/desk/bank-account'))
        self.meta['Bank Account'].levels = {('mask', ASKER): [0]}
        self.assertFalse(self.shows('/desk/bank-account'), 'shown in full to the person, masked for the helper')
        self.assertTrue(self.shows('/desk/bank-letter'))
        self.meta['Bank Letter'].levels = {('mask', ASKER): [0]}
        self.assertFalse(self.shows('/desk/bank-letter'), 'a masked field in its table')

    def test_two_readings_of_one_address(self):
        self.db['DocType'].append(Row(name='item', istable=0))
        self.assertFalse(self.shows('/desk/item'), 'two record types of one address')
        self.db['DocType'].pop()
        self.db['DocType Layout'].append(Row(name='Item'))
        self.assertFalse(self.shows('/desk/item'), 'a layout takes the address')

    def test_a_failure_covers_and_names_no_page(self):
        def broken(name):
            raise RuntimeError('/desk/item')
        self.frappe.get_meta = broken
        self.assertFalse(self.shows('/desk/item'))
        self.assertTrue(self.errors)
        self.assertNotIn('/desk', repr(self.errors))


if __name__ == '__main__':
    unittest.main()
