"""P422: signing in on a computer with two characters from the phone app, the ERP's side (docs/guides/phone-code-signin.md).

The real `private_network.phone_signin` with the real settings, keys, approvals and device lookup, on a fake site; real signing keys.
Every guard is tried twice (`guard`): as it stands, where the attack fails, and with the guard taken out of the source, where the same
attack must get through. So a test can't pass for another reason. Written with AI assistance (Claude).
"""
import base64
import contextlib
import copy
import datetime
import hashlib
import importlib
import json
import re
import sys
import types
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402

APP = 'erpnext_drive_integrations.'
NAME = APP + 'private_network.phone_signin'
SOURCE = (ROOT / 'erpnext_drive_integrations/private_network/phone_signin.py').read_text(encoding='utf-8')
TOOL = (ROOT / 'integrations/authentik/phone-signin/phone_signin.py').read_text(encoding='utf-8')
RAVI, SITA = 'ravi@x', 'sita@x'
START = datetime.datetime(2027, 1, 2, 9, 0, tzinfo=datetime.timezone.utc).timestamp()
ORIGIN = 'https://erp.example.com'


class PC:
    def __init__(self, name, machine, windows=False):
        self.name, self.machine, self.kind = name, machine * 32, 'wc' if windows else 'tc'
        self.key = Ed25519PrivateKey.generate()
        self.public = self.key.public_key().public_bytes_raw().hex()

    def sign(self, line, *fields, kind=None, name=None, origin=ORIGIN):
        return self.key.sign('\n'.join((f'{kind or self.kind}-{line}-v1', origin, self.machine, name or self.name, *fields)).encode()).hex()


class Frappe(types.ModuleType):
    """What a module only names at its import may be anything; what these calls use is made below."""
    def __getattr__(self, name):
        if name.startswith('__'):
            raise AttributeError(name)
        made = type(name, (Exception,), {}) if name.endswith(('Error', 'Exception')) else mock.MagicMock(name='frappe.' + name)
        setattr(self, name, made)
        return made


def match(row, filters):
    for field, want in (filters or {}).items():
        have = row.get(field)
        if isinstance(want, (list, tuple)):
            sign, value = want
            good = {'>': lambda: have is not None and have > value, '<': lambda: have is not None and have < value, 'in': lambda: have in value, '!=': lambda: have != value}[sign]()
        else:
            good = have == want
        if not good:
            return False
    return True


class Site:
    """One ERP with its cache, its database, its sign-in service and its clock."""
    def __init__(self, test, cut=None):
        self.now, self.user, self.device = START, None, 'phone'
        self.cache, self.tables, self.jobs, self.errors, self.alerts, self.ended = {}, {}, [], [], [], []
        self.service, self.struck, self.off, self.paused, self.outside = True, [], set(), set(), set()
        self.logins, self.coming, self.over = set(), set(), []          # at the sign-in service: a code's login that stands; one on its way; those a strike ended
        self.values = {'computer_sign_in': 'yes', 'computer_unlock': 'yes'}
        self.number = 0
        frappe = self.frappe = Frappe('frappe')
        frappe.__path__ = []
        frappe.conf = {'host_name': ORIGIN}
        frappe.local = types.SimpleNamespace(site='erp.example.com')
        frappe.session = types.SimpleNamespace(user='Guest')
        frappe.whitelist = lambda **how: (lambda fn: setattr(fn, 'how', how) or fn)
        frappe.log_error = lambda title=None, message=None: self.errors.append((title, message))
        frappe.enqueue = lambda job, **more: self.jobs.append((job, more))
        frappe.generate_hash = lambda length=10: self._new()
        self.redis = True

        def ping():
            if not self.redis:
                raise ConnectionError

        def get_value(key, use_local_cache=True):
            if not self.redis:
                return None          # as Frappe: no word of it
            assert not (use_local_cache and key.startswith('p422:')), "Frappe's own copy of this request may be old: " + key
            return copy.deepcopy(self._kept(key))

        def set_value(key, value, expires_in_sec=None):
            if self.redis:          # Frappe says nothing when it is lost
                self.cache[key] = (copy.deepcopy(value), self.now + expires_in_sec)
        frappe.cache = types.SimpleNamespace(get_value=get_value, set_value=set_value, ping=ping)
        frappe.get_doc = self._doc
        frappe.get_all = self._get_all
        frappe.db = types.SimpleNamespace(get_value=self._get_value, set_value=self._set_value, commit=lambda: None, rollback=lambda: None,
                                          sql=lambda query, values: [[1]], delete=lambda doctype, filters: self.tables.__setitem__(
                                              doctype, [row for row in self.tables.get(doctype, []) if not match(row, filters)]))
        limiter = types.ModuleType('frappe.rate_limiter')
        limiter.rate_limit = lambda **how: (lambda fn: setattr(fn, 'limit', how) or fn)
        utils = Frappe('frappe.utils')
        utils.__path__ = []
        utils.now_datetime = lambda: datetime.datetime.fromtimestamp(self.now, datetime.timezone.utc).replace(tzinfo=None)
        password = types.ModuleType('frappe.utils.password')
        password.get_encryption_key = lambda: 'made up'
        frappe.utils = utils
        for name in [n for n in sys.modules if n == 'frappe' or n.startswith(('frappe.', APP))]:
            del sys.modules[name]
        sys.modules.update({'frappe': frappe, 'frappe.utils': utils, 'frappe.utils.password': password, 'frappe.rate_limiter': limiter})
        parent = importlib.import_module(APP + 'private_network')
        module = types.ModuleType(NAME)
        module.__file__ = str(ROOT / 'erpnext_drive_integrations/private_network/phone_signin.py')
        source = SOURCE
        for was, becomes in cut or ():
            assert source.count(was) == 1, f'{source.count(was)} times: {was}'
            source = source.replace(was, becomes)
        sys.modules[NAME] = parent.phone_signin = module
        exec(compile(source, module.__file__, 'exec'), module.__dict__)
        self.m = module
        module.clock = lambda: self.now
        self.renewal = importlib.import_module(APP + 'private_network.client_renewal')
        self.renewal._utc = lambda: datetime.datetime.fromtimestamp(self.now, datetime.timezone.utc)
        importlib.import_module(APP + 'private_network.thinclient_keys')._now = lambda: datetime.datetime.fromtimestamp(self.now, datetime.timezone.utc).replace(tzinfo=None)
        settings = importlib.import_module(APP + 'custom_hr.app_settings')
        settings.value = lambda key: self.values.get(key, settings.BY_KEY[key].default)
        settings.alert = lambda key, title, detail, state='open', severity='warning': self.alerts.append((key, title, detail, state))
        presence = importlib.import_module(APP + 'custom_hr.presence')
        presence.request_device = lambda: self.device
        importlib.import_module(APP + 'custom_hr.administrators').paused = lambda user: user in self.paused
        importlib.import_module(APP + 'outside_access.readers').is_outside = lambda user: user in self.outside
        self.signin = importlib.import_module(APP + 'custom_hr.signin_service')
        self.signin._client_call = self._authentik
        signout = types.ModuleType(APP + 'portal.phone_signout')         # its own tests: test_phone_signout*.py
        signout.end_computers, signout.end_others = lambda user: self.ended.append(('here', user)), lambda user: self.ended.append(('there', user))
        sys.modules[signout.__name__] = importlib.import_module(APP + 'portal').phone_signout = signout
        module.time = types.SimpleNamespace(sleep=lambda seconds: setattr(self, 'now', self.now + seconds))
        self.one, self.two, self.three = PC('tc-office-0a1b2c', 'a'), PC('tc-office-0a1b2d', 'b'), PC('wc-0a1b2c3d', 'c', True)
        self.desk1, self.desk2 = PC('tc-hall-0a1b2e-d1', 'd'), PC('tc-hall-0a1b2e-d2', 'd')
        for pc in (self.one, self.two, self.desk1, self.desk2):
            self._insert({'doctype': 'Thin Client Key', 'node_name': pc.name, 'machine_key': pc.machine, 'public_key': pc.public,
                          'valid_until': datetime.datetime(2027, 3, 1)})
        self._insert({'doctype': 'Windows Client', 'node_name': self.three.name, 'renew_key': self.three.public, 'until': '2027-03-01', 'pc_name': 'RECEPTION'})
        self.tables['Windows Client'][0]['name'] = self.three.machine
        module.standing()

    def _new(self):
        self.number += 1
        return f'row{self.number}'

    def _kept(self, key):
        value, until = self.cache.get(key, (None, 0))
        return value if until > self.now else None

    def _insert(self, data):
        row = {**data, 'name': self._new(), 'creation': self.now}
        self.tables.setdefault(data['doctype'], []).append(row)
        return row

    def _doc(self, data):
        doc = types.SimpleNamespace(**data)
        doc.insert = lambda ignore_permissions=False: setattr(doc, 'name', self._insert(data)['name'])
        return doc

    def _get_all(self, doctype, filters=None, fields=None, pluck=None, limit=None, order_by=None, **_):
        rows = [row for row in self.tables.get(doctype, []) if match(row, filters)]
        if order_by:
            rows = sorted(rows, key=lambda row: row['creation'], reverse=True)
        rows = rows[:limit]
        return [row.get(pluck) for row in rows] if pluck else [{f: row.get(f) for f in fields or ['name']} for row in rows]

    def _get_value(self, doctype, which, field, as_dict=False, **_):
        if doctype == 'User':
            return which not in self.off
        rows = self._get_all(doctype, which if isinstance(which, dict) else {'name': which}, field if isinstance(field, list) else [field])
        return None if not rows else rows[0] if as_dict else rows[0][field]

    def _set_value(self, doctype, name, field, value=None, update_modified=True):
        for row in self.tables[doctype]:
            if row['name'] == name:
                row.update(field if isinstance(field, dict) else {field: value})

    def _authentik(self, method, path, *_):
        if self.service is None:
            raise self.signin.Unavailable('no answer')
        assert (method, path.split('?')[0]) == ('GET', 'core/applications/phone-signin-commands/check_access/')
        got = dict(urllib.parse.parse_qsl(path.split('?')[1], keep_blank_values=True))
        text = json.dumps(['unformat-phone-signin-1', 'erp.example.com', got['kind'], got['number_hash'], got['issued']], separators=(',', ':')).encode()
        self.m._key().public_key().verify(base64.b64decode(got['proof']), text)
        assert abs(int(got['issued']) - self.now) < 2
        if got['kind'] == 'strike':
            r = got['number_hash']
            self.struck.append(r)
            if r in self.logins:
                self.logins.remove(r)
                self.over.append(r)
            return {'passing': r not in self.coming}
        return {'passing': self.service}

    # ---------- the phone and the PCs ----------

    def phone(self, user, call, r, **more):
        self.frappe.session.user = user
        try:
            return getattr(self.m, call)(number_hash=r, **more)
        finally:
            self.frappe.session.user = 'Guest'

    def begin(self, user=RAVI, n=None):
        r = hashlib.sha256((n or self._new()).encode()).hexdigest()
        if self.service:
            self.m.standing()               # as `tick` does every five minutes
        return r, self.phone(user, 'start', r)

    def hear(self, pc, r, place='out', **more):
        fields = {'machine_key': pc.machine, 'name': pc.name, 'number_hash': r, 'place': place, 'signature': pc.sign('heard', r, place)}
        return self.m.heard(**{**fields, **more})

    def type(self, pc, word, two, f='e' * 32, **more):
        fields = {'machine_key': pc.machine, 'name': pc.name, 'secret': word, 'characters': two, 'browser': f, 'signature': pc.sign('typed', word, two, f)}
        return self.m.typed(**{**fields, **more})

    def ready(self, user=RAVI, pc=None, place='out'):
        """A phone with a code and a PC with its window."""
        r, said = self.begin(user)
        assert said['ok'], said
        secret = self.hear(pc or self.one, r, place).get('secret')
        return r, secret, self.phone(user, 'get', r).get('characters')

    def all_of_it(self, user=RAVI, pc=None):
        r, secret, characters = self.ready(user, pc)
        said = self.type(pc or self.one, secret, characters)
        self.m.state(secret=secret, end='signed_in')
        return said

    def wrong(self, user=RAVI, pc=None):
        r, secret, characters = self.ready(user, pc)
        assert self.type(pc or self.one, secret, 'ZZ' if characters != 'ZZ' else 'YY') == {'ok': False, 'code': 'wrong_code'}
        return r

    def work(self):
        """The queued jobs, as the background does them."""
        jobs, self.jobs = self.jobs, []
        for job, more in jobs:
            more = {k: v for k, v in more.items() if k not in ('queue', 'enqueue_after_commit')}
            getattr(self.m, job.rsplit('.', 1)[1])(**more)

    def rows(self, doctype='Computer Sign-in'):
        return self.tables.get(doctype, [])


class Case(unittest.TestCase):
    def setUp(self):
        before = {name: module for name, module in sys.modules.items() if name == 'frappe' or name.startswith(('frappe.', APP))}

        def back():
            for name in [n for n in sys.modules if n == 'frappe' or n.startswith(('frappe.', APP))]:
                del sys.modules[name]
            sys.modules.update(before)
            for name, module in before.items():
                parent, _, last = name.rpartition('.')
                if parent in before:
                    setattr(before[parent], last, module)
        self.addCleanup(back)
        self.s = Site(self)

    def guard(self, name, attack, *cut):
        """`attack(site)`: whether it got through."""
        with self.subTest(name):
            self.assertFalse(attack(Site(self)), 'refused: ' + name)
            self.assertTrue(attack(Site(self, cut)), 'without this check it would get through: ' + name)
        self.s = Site(self)


class TheWay(Case):
    def test_a_sign_in(self):
        s = self.s
        self.assertEqual(s.m.offered(), {'ok': True, 'sign_in': True, 'unlock': True, 'minimum_signal': -75})
        r, said = s.begin()
        self.assertEqual(said, {'ok': True, 'seconds_left': 30})
        self.assertEqual(s.phone(RAVI, 'get', r), {'ok': True, 'wait': 'computer', 'seconds_left': 30})
        first, second = s.hear(s.one, r), s.hear(s.two, r)
        self.assertEqual((first['show'], first['seconds_left'], second['show']), (True, 15, True))
        self.assertNotEqual(first['secret'], second['secret'])
        s.now += 4
        self.assertEqual(s.hear(s.one, r), {**first, 'seconds_left': 11}, 'asked again: the same secret, what is left')
        got = s.phone(RAVI, 'get', r)
        self.assertRegex(got.pop('characters'), '^[2-9A-HJKMNP-Z]{2}$')
        self.assertEqual(got, {'ok': True, 'wait': 'typing', 'seconds_left': 11})
        characters = s.phone(RAVI, 'get', r)['characters']
        said = s.type(s.two, second['secret'], characters)
        self.assertEqual(sorted(said), ['note', 'number_hash', 'ok'])
        self.assertLess(len(said['note']), 1000)
        self.assertEqual(s.type(s.two, second['secret'], characters), said, 'a lost answer: the same once more')
        self.assertEqual(s.m.state(secret=first['secret']), {'ok': True, 'state': 'typed'}, 'the other window closes')
        self.assertEqual(s.m.state(secret=second['secret']), {'ok': True, 'state': 'typed'})
        self.assertEqual(s.phone(RAVI, 'get', r), {'ok': True, 'wait': 'pc', 'pc': s.two.name, 'desk': None, 'purpose': 'sign_in'})
        s.m.state(secret=first['secret'], end='failed')          # not its sign-in: changes nothing
        self.assertEqual(s.m.state(secret=second['secret'], end='signed_in'), {'ok': True, 'state': 'ended', 'accepted': True})
        self.assertEqual(s.m.state(secret=second['secret'], end='failed'), {'ok': True, 'state': 'ended', 'accepted': False}, 'the first one counts, and this is another')
        self.assertEqual(s.phone(RAVI, 'get', r), {'ok': True, 'done': True, 'pc': s.two.name, 'desk': None, 'purpose': 'sign_in'})
        row = s.rows()[0]
        self.assertEqual((row['person'], row['pc'], row['desk'], row['result'], row['wrong_tries']), (RAVI, s.two.name, 0, 'Signed in', 0))
        s.work()
        self.assertEqual((s.struck, s.errors, s.alerts), ([], [], []))

    def test_the_note_is_read_by_the_sign_in_services_own_rule(self):
        s = self.s
        r, secret, characters = s.ready()
        note = s.type(s.one, secret, characters)['note']
        rule = TOOL[TOOL.index('def note_of(text):'):TOOL.index('def admit():')]
        space = {'json': json, 'KEY': s.m.public_key(), 'SITE': 'erp.example.com'}
        exec(rule, space)
        said = space['note_of'](note)
        self.assertEqual((said['number_hash'], said['browser'], said['device'], said['purpose'], said['at']), (r, 'e' * 32, s.one.name, 'sign_in', s.now))
        self.assertEqual((said['person'], said['uid']), (RAVI, ''), 'who started it here; the sign-in service compares that with the finger')
        s._insert({'doctype': 'User Social Login', 'parent': 'Ravi@X', 'parenttype': 'User', 'provider': s.signin.PROVIDER, 'userid': 'u1'})
        self.assertEqual(s.m._whose('Ravi@X'), {'person': RAVI, 'uid': 'u1'}, 'as `signin_service.account` finds the account')
        space['SITE'] = 'test.example.com'
        self.assertIsNone(space['note_of'](note), 'a copy of this site signs for itself only')

    def test_a_windows_client_and_a_desk(self):
        s = self.s
        r, secret, characters = s.ready(pc=s.three)
        self.assertIn('note', s.type(s.three, secret, characters))
        self.assertEqual(s.phone(RAVI, 'get', r)['pc'], 'RECEPTION', "the PC's own name, not ours for it")
        r, secret, characters = s.ready(SITA, s.desk2)
        self.assertIn('note', s.type(s.desk2, secret, characters))
        got = s.phone(SITA, 'get', r)
        self.assertEqual((got['pc'], got['desk']), ('tc-hall-0a1b2e', 2))

    def test_several_people_at_once(self):
        s = self.s
        r1, _, c1 = s.ready(RAVI)
        r2, secret2, c2 = s.ready(SITA)
        self.assertNotEqual(c1, c2)
        said = s.type(s.one, secret2, c1)
        self.assertEqual(said['number_hash'], r1, 'the characters say which start is meant, not the secret')
        self.assertEqual(s.phone(SITA, 'get', r2)['wait'], 'typing', 'the other one goes on')

    def test_no_two_live_codes_are_the_same(self):
        s = self.s
        seen = iter(['7', 'K', '7', 'K', 'M', 'N'])
        with mock.patch.object(s.m.secrets, 'choice', lambda letters: next(seen)):
            self.assertEqual((s.ready(RAVI)[2], s.ready(SITA)[2]), ('7K', 'MN'))

    def test_a_second_start_ends_the_first(self):
        s = self.s
        r1, secret, characters = s.ready()
        r2, _ = s.begin()
        self.assertEqual(s.type(s.one, secret, characters), {'ok': False, 'code': 'too_late'})
        s.work()
        self.assertEqual(s.struck, [r1])
        self.assertEqual(s.phone(RAVI, 'get', r2)['wait'], 'computer')


class Off(Case):
    def test_off_nothing_happens(self):
        s = self.s
        r, _ = s.begin()
        s.values['computer_sign_in'] = 'no'
        calls = len(s.struck)
        self.assertEqual(s.m.offered(), {'ok': True, 'sign_in': False, 'unlock': False, 'minimum_signal': -75})
        self.assertEqual(s.hear(s.one, r), {'ok': True, 'show': False})
        self.assertEqual(s.begin()[1], {'ok': False, 'code': 'not_allowed'})
        self.assertEqual(s.m.for_phone(RAVI), 'no')
        s.service = False
        s.m.tick()
        self.assertEqual((s.alerts, len(s.struck)), ([], calls), 'off: the sign-in service is not even asked')

    def test_it_is_off_by_default(self):
        settings = sys.modules[APP + 'custom_hr.app_settings']
        self.assertEqual([settings.BY_KEY[key].default for key in ('computer_sign_in', 'computer_unlock')], ['no', 'no'])
        self.assertTrue(settings.BY_KEY['computer_sign_in'].owner_only)

    def test_the_setting_and_the_sign_in_service_cannot_disagree(self):
        s = self.s
        for answer in (False, None):
            s.service = answer
            self.assertEqual(s.m.why_not_on(), 'sign_in_service_not_ready')
            s.m.tick()
            self.assertFalse(s.m.offered()['sign_in'])
            self.assertEqual((s.begin()[1]['code'], s.m.for_phone(RAVI)), ('not_allowed', 'no'))
            self.assertEqual(s.alerts[-1][3], 'open')
        s.service = True
        self.assertIsNone(s.m.why_not_on())
        self.assertTrue(s.m.offered()['sign_in'])
        s.now += 13 * 60
        self.assertFalse(s.m.offered()['sign_in'], 'an old yes is no yes')
        s.m.tick()
        self.assertTrue(s.m.offered()['sign_in'])
        self.assertEqual(s.alerts[-1][3], 'resolved')
        told = len(s.alerts)
        s.m.tick()
        self.assertEqual(len(s.alerts), told, 'nothing is told again while all is well')

    def test_no_note_once_the_check_is_red(self):
        def attack(s):
            r, secret, characters = s.ready()
            s.service = False
            s.m.standing()
            return 'note' in s.type(s.one, secret, characters)
        self.guard('a note while the check is red', attack, ('if not ready() or not _allowed(it', 'if not _allowed(it'))


class Guards(Case):
    def test_who_may_start(self):
        for name, change in {'an ordinary browser': lambda s: setattr(s, 'device', None), 'a tablet': lambda s: setattr(s, 'device', 'tablet'),
                             'a computer sign-in': lambda s: setattr(s, 'device', 'qr')}.items():
            self.guard(name, lambda s, change=change: change(s) or s.begin()[1]['ok'], ('presence.request_device() != presence_rules.PHONE', 'False'))
        self.guard('switched off', lambda s: s.off.add(RAVI) or s.begin()[1]['ok'], ("bool(frappe.db.get_value('User', user, 'enabled'))", 'True'))
        self.guard('a paused administrator', lambda s: s.paused.add(RAVI) or s.begin()[1]['ok'], (' and not administrators.paused(user)', ''))
        self.guard('an outside reader', lambda s: s.outside.add(RAVI) or s.begin()[1]['ok'], (' and not readers.is_outside(user)', ''))
        self.assertEqual(self.s.phone('Guest', 'start', 'a' * 64)['code'], 'not_allowed')

    def test_something_changed_between_the_finger_and_the_code(self):
        def attack(group):
            def run(s):
                _, secret, characters = s.ready()
                getattr(s, group).add(RAVI)
                return 'note' in s.type(s.one, secret, characters)
            return run
        for group in ('off', 'paused', 'outside'):
            self.guard(f'{group} in between', attack(group), ("if not ready() or not _allowed(it['user'])", 'if not ready()'))

    def test_another_persons_start(self):
        def attack(call, **more):
            def run(s):
                r, _, _ = s.ready()
                return s.phone(SITA, call, r, **more)['ok']
            return run
        cut = ("if start is None or start['user'] != user:", 'if start is None:')
        self.guard('reading it', attack('get'), cut)
        self.guard('stopping it', attack('refuse'), cut)
        self.guard('signing it out', attack('sign_out'), ("'number_hash': number_hash, 'person': user, 'started_at': ['>'", "'number_hash': number_hash, 'started_at': ['>'"))
        self.assertEqual(self.s.phone(SITA, 'get', 'f' * 64), {'ok': False, 'code': 'not_yours'}, 'none: the same answer')

    def test_the_pcs_own_key(self):
        cut = ('if not key or not client_renewal.signed(key, signature, text):', 'if not key:')

        def heard(**more):
            return lambda s: s.hear(s.one, s.begin()[0], **{k: v(s) if callable(v) else v for k, v in more.items()}).get('show', False)
        self.guard('unsigned', heard(signature='0' * 128), cut)
        self.guard("another PC's key", heard(signature=lambda s: s.two.sign('heard', 'f' * 64, 'out')), cut)
        for name, change in {'for another site': {'origin': 'https://other.example.com'}, 'of the other kind': {'kind': 'wc'}}.items():
            def attack(s, change=change):
                r, _ = s.begin()
                return s.hear(s.one, r, signature=s.one.sign('heard', r, 'out', **change)).get('show', False)
            self.guard('signed ' + name, attack, cut)

        def other_line(s):
            r, secret, characters = s.ready()
            return s.type(s.one, secret, characters, signature=s.one.sign('heard', secret, characters, 'e' * 32))['ok']
        self.guard('a signature for another call', other_line, cut)

        def other_browser(s):
            r, secret, characters = s.ready()
            return s.type(s.one, secret, characters, browser='f' * 32, signature=s.one.sign('typed', secret, characters, 'e' * 32))['ok']
        self.guard('another browser than the signed one', other_browser, cut)
        s = self.s
        s.tables['Thin Client Key'][0]['valid_until'] = datetime.datetime(2026, 12, 1)
        self.assertEqual(s.hear(s.one, s.begin()[0]), {'ok': False, 'code': 'not_proven'}, 'run out')

    def test_only_a_start_this_very_pc_or_desk_reported(self):
        def other_pc(mine, theirs):
            def run(s):
                _, secret, _ = s.ready(SITA, getattr(s, mine))
                r, _, characters = s.ready(RAVI, getattr(s, theirs))
                return s.type(getattr(s, mine), secret, characters)['ok']
            return run
        cut = ("it['pcs'].get(name, {}).get('key') == machine_key and not it['pcs'][name]['tried']]", "not it['pcs'].get(name, {}).get('tried')]")
        # What follows needs the PC's entry, which the check makes sure of.
        needs = ("    it.update(pc=name, purpose='unlock'", "    it['pcs'].setdefault(name, {'place': 'out'})\n    it.update(pc=name, purpose='unlock'")
        place = ("it['pcs'][name]['place'] == 'locked' and not", "it['pcs'].get(name, {}).get('place') == 'locked' and not")
        self.guard('the code of a start in another room', other_pc('one', 'two'), cut, needs, place)
        self.guard('of the neighbouring desk', other_pc('desk1', 'desk2'), cut, needs, place)

        def others_secret(s):
            r, _, characters = s.ready()
            s.hear(s.two, r)
            secret = s.hear(s.two, r)['secret']
            return s.type(s.one, secret, characters)['ok']
        self.guard("another PC's secret", others_secret, ("if whose != name or own['pcs'].get(name, {}).get('key') != machine_key:", 'if False:'))

    def test_the_time(self):
        def late(seconds):
            def run(s):
                r, secret, characters = s.ready()
                s.now += seconds
                s.phone(RAVI, 'get', r)
                return s.type(s.one, secret, characters)['ok']
            return run
        self.assertTrue(late(15.9)(Site(self)), 'typed in time, arrived a moment later')
        self.guard('after the 15 seconds', late(16.5), ('CODE_SECONDS = 15 ', 'CODE_SECONDS = 60 '))
        s = self.s = Site(self)
        r, _ = s.begin()
        s.now += 31
        self.assertEqual(s.hear(s.one, r), {'ok': True, 'show': False}, 'no computer in 30 seconds')
        self.assertEqual(s.phone(RAVI, 'get', r), {'ok': False, 'code': 'too_late'})
        self.assertEqual(s.rows()[0]['result'], 'No computer')

    def test_the_tries(self):
        def again(s):
            r, secret, characters = s.ready()
            s.type(s.one, secret, '22' if characters != '22' else '33')
            secret = s.hear(s.one, r).get('secret', secret)
            return s.type(s.one, secret, characters)['ok']
        self.guard('a second try at the same PC', again, ("it['pcs'][name]['tried'] = True", 'pass'), ("            raise No(before['code'] if before['same'] == same else 'wrong_code')", '            pass'))

        def four(s):
            pcs = [s.one, s.two, s.three, s.desk1]
            r, _ = s.begin()
            secrets = [s.hear(pc, r)['secret'] for pc in pcs]
            characters = s.phone(RAVI, 'get', r)['characters']
            for pc, secret in zip(pcs[:3], secrets):
                s.type(pc, secret, '22' if characters != '22' else '33')
            return s.type(pcs[3], secrets[3], characters)['ok']
        self.guard('after three wrong ones in all', four, ('TRIES = 3 ', 'TRIES = 9 '), ("or len(set(of_person)) >= _value('computer_sign_in_wrong_person')", ''))
        s = self.s = Site(self)
        r = s.wrong()
        self.assertEqual(s.phone(RAVI, 'get', r)['wrong_on'], s.one.name)

    def test_a_wrong_try_counts_for_every_start_here(self):
        def attack(s):
            r1, secret1, c1 = s.ready(RAVI)
            r2, secret2, c2 = s.ready(SITA)
            s.type(s.one, secret2, next(c for c in ('22', '33', '44') if c not in (c1, c2)))
            return s.type(s.one, secret1, c1)['ok']
        self.guard("a second person's start as a second try", attack, ('        _wrong(here, name)\n', '        _wrong([own], name)\n'))

    def test_a_silent_phone(self):
        def attack(s):
            r, secret, characters = s.ready()
            s.now += 6
            return s.type(s.one, secret, characters)['ok']
        self.guard('no sign of the phone for 6 seconds', attack, ("if clock() - it['seen'] > _value('computer_sign_in_silent_seconds'):", 'if False:'))
        s = self.s
        r, secret, characters = s.ready()
        s.now += 6
        self.assertEqual(s.type(s.one, secret, characters), {'ok': False, 'code': 'too_late'})
        s.work()
        self.assertEqual((s.struck, s.rows()[0]['result']), ([r], 'Phone silent'))

    def test_starts_in_ten_minutes(self):
        def attack(s):
            return [s.begin()[1]['ok'] for _ in range(6)][-1]
        self.guard('a sixth start', attack, ('if len(times) >= most:', 'if False:'))
        s = self.s
        for _ in range(5):
            s.begin()
            s.now += 10
        self.assertEqual(s.begin()[1], {'ok': False, 'code': 'limited', 'retry_after': 550})
        self.assertTrue(s.begin(SITA)[1]['ok'])
        s.now += 551
        self.assertTrue(s.begin()[1]['ok'])

    def test_a_lost_answer_to_start(self):
        s = self.s
        for _ in range(4):
            s.begin()
        r, first = s.begin(n='mine')
        s.now += 3
        self.assertEqual(s.begin(n='mine'), (r, {'ok': True, 'seconds_left': 27}), 'the same start, what is left, and it counts once')
        self.assertEqual(len(s.rows()), 5)
        s.hear(s.one, r)
        s.now += 2
        self.assertEqual(s.begin(n='mine')[1], {'ok': True, 'seconds_left': 13}, 'heard meanwhile')
        self.assertEqual(s.begin(SITA, 'mine')[1]['code'], 'too_late', "another person's repeat is none")
        s.phone(RAVI, 'refuse', r)
        self.assertEqual(s.begin(n='mine')[1]['code'], 'too_late', 'over stays over')

    def test_a_number_once(self):
        def attack(s):
            s.begin(RAVI, 'same')
            s.now += 120
            return s.begin(SITA, 'same')[1]['ok']
        self.guard('the number of an earlier start', attack, ('        if known:          # in use', '        if False:          # in use'))

    def test_bad_fields(self):
        s = self.s
        r, secret, _ = s.ready()
        for call, more in ((s.hear, {'number_hash': 'x'}), (s.hear, {'place': 'inside'}), (s.hear, {'machine_key': None}), (s.hear, {'name': ['x']}), (s.hear, {'signature': 'zz'})):
            self.assertEqual(call(s.one, r, **more)['code'], 'bad_request', more)
        for more in ({'characters': 'ab'}, {'characters': 'ABC'}, {'characters': None}, {'browser': 'F' * 32}, {'secret': 5}):
            self.assertEqual(s.type(s.one, secret, 'AB', **more)['code'], 'bad_request', more)
        self.assertEqual(s.hear(s.three, r, 'locked')['code'], 'bad_request', "Windows keeps its own lock")
        self.assertEqual(s.m.state(secret='f' * 64), {'ok': False, 'code': 'not_yours'})
        self.assertEqual(s.m.state(secret=secret, end='gone'), {'ok': False, 'code': 'bad_request'})
        self.assertEqual(s.errors, [])


class Stopping(Case):
    def test_stop_and_strike(self):
        def attack(s):
            r, secret, characters = s.ready()
            s.phone(RAVI, 'refuse', r)
            return s.type(s.one, secret, characters)['ok']
        self.guard('a note after the person stopped', attack, ("        _end(it, 'Stopped', strike=not given)\n", '        pass\n'))
        s = self.s
        r, secret, _ = s.ready()
        self.assertEqual(s.phone(RAVI, 'refuse', r), {'ok': True})
        s.work()
        self.assertEqual((s.struck, s.ended), ([r], []), 'struck out; nobody was signed in, so nothing ends')
        self.assertEqual(s.m.state(secret=secret), {'ok': True, 'state': 'ended'})

    def test_stopped_after_the_note_was_given(self):
        s = self.s
        r, secret, characters = s.ready()
        s.type(s.one, secret, characters)
        s.phone(RAVI, 'refuse', r)
        self.assertEqual((s.struck, s.ended, s.jobs), ([r], [('here', RAVI), ('there', RAVI)], []), 'at once, and the browser may have been quicker')

    def test_leaving_the_page_afterwards_signs_nobody_out(self):
        s = self.s
        r, secret, characters = s.ready()
        s.type(s.one, secret, characters)
        s.m.state(secret=secret, end='signed_in')
        s.phone(RAVI, 'refuse', r)
        s.work()
        self.assertEqual((s.struck, s.ended), ([], []))

    def test_sign_out(self):
        s = self.s
        r, secret, characters = s.ready()
        s.type(s.one, secret, characters)
        s.m.state(secret=secret, end='signed_in')
        before = s.now
        self.assertEqual(s.phone(RAVI, 'sign_out', r), {'ok': True})
        self.assertEqual((s.struck, s.ended), ([r], [('here', RAVI), ('there', RAVI)]))
        self.assertTrue(s.m.ended_on_the_phone(RAVI, before), 'a browser that comes back with that sign-in')
        self.assertFalse(s.m.ended_on_the_phone(RAVI, before + 1), 'a new one')
        self.assertFalse(s.m.ended_on_the_phone(SITA, before))
        s.now += 3 * 3600
        self.assertEqual(s.phone(RAVI, 'sign_out', r), {'ok': True}, 'also hours later')
        self.assertIsNotNone(s.rows()[0]['signed_out_at'])

    def test_sign_out_at_the_same_instant_as_the_login(self):
        """The proof is used and the login not there yet: the strike goes on until it found it, and ends that one only."""
        s = self.s
        r, secret, characters = s.ready()
        s.type(s.one, secret, characters)
        s.coming.add(r)
        self.assertEqual(s.phone(RAVI, 'sign_out', r), {'ok': True})
        self.assertEqual((s.over, s.ended, len(s.jobs)), ([], [('here', RAVI), ('there', RAVI)], 1))
        s.work()
        self.assertEqual((s.over, len(s.jobs)), ([], 1), 'queued again, behind the jobs of others')
        s.coming.clear()
        s.logins.update({r, 'a later one'})
        s.work()
        self.assertEqual((s.over, s.logins, s.jobs), ([r], {'a later one'}, []))
        self.assertEqual(len(s.ended), 2, 'what the person opened since stays')

    def test_sign_out_while_the_sign_in_service_is_away(self):
        s = self.s
        r, secret, characters = s.ready()
        s.type(s.one, secret, characters)
        s.service = None
        self.assertEqual(s.phone(RAVI, 'sign_out', r), {'ok': True})
        for _ in range(30):
            s.work()
        self.assertEqual((s.struck, len(s.jobs)), ([], 1), 'not given up after thirty tries without an answer')
        s.service = True
        s.work()
        self.assertEqual((s.struck, s.jobs, s.errors), ([r], [], []))

    def test_a_strike_never_waits_in_the_queue(self):
        s = self.s
        s.service = None
        before = s.now
        self.assertFalse(s.m.strike_out('a' * 64, s.now + 95))
        self.assertLessEqual(s.now - before, 1, 'the jobs of others go on')
        while s.jobs:
            s.work()
        self.assertLess(s.now - before, 120, 'and it ends')
        self.assertEqual(len(s.errors), 1, 'never reached: written down, without whose')
        s = Site(self)
        s.coming.add('b' * 64)
        s.m.strike_out('b' * 64, s.now + 95)
        while s.jobs:
            s.work()
        self.assertEqual((len(s.struck), len(s.errors)), (10, 1), 'used, and no login of it found: written down too, never in silence')
        self.assertNotIn('b' * 64, str(s.errors))

    def test_sign_out_of_what_has_ended_is_no_error(self):
        s = self.s
        r, secret, characters = s.ready()
        s.type(s.one, secret, characters)
        s.m.state(secret=secret, end='signed_in')
        s.coming.add(r)          # used, and its login is gone: the person signed out there before
        s.phone(RAVI, 'sign_out', r)
        self.assertEqual((s.jobs, s.errors, len(s.ended)), ([], [], 2))

    def test_a_failing_job_writes_no_values(self):
        """Frappe writes a failed job's traceback with all its values into its own log."""
        def attack(s):
            r, secret, characters = s.ready()
            note = s.type(s.one, secret, characters)['note']
            s.now += 90

            def broken(*_, **__):
                raise RuntimeError(note + secret)
            s.m._write = broken
            for job in (s.m.sweep, s.m.tick):
                try:
                    job()
                except RuntimeError:
                    return True
            self.assertEqual(s.errors[0], ('Computer sign-in by phone: a call failed', s.errors[0][1]))
            self.assertFalse([one for one in (r, secret, note, characters + ' ') if one in str(s.errors)])
            self.assertEqual(s.cache[s.m.STANDING][0]['at'], s.now, 'the sign-in service was asked all the same')
            s.work()
            self.assertIn(r, s.struck, 'and the sign-in is ended, though the list could not be written')
            return False
        self.guard('a failing list', attack, ('@_job\ndef sweep', 'def sweep'))

    def test_a_busy_lock_is_no_error(self):
        s = self.s
        s.ready()
        s.frappe.db.sql = lambda query, values: [[0]]
        s.m.sweep()
        s.m.tick()
        self.assertEqual(s.errors, [])

    def test_the_finish_time_is_whole_however_late_the_code_came(self):
        s = self.s
        s.values.update(computer_sign_in_wait_seconds=45, computer_sign_in_finish_seconds=30)
        r, _ = s.begin()
        s.now += 44
        secret = s.hear(s.one, r)['secret']
        s.now += 14
        characters = s.phone(RAVI, 'get', r)['characters']
        self.assertTrue(s.type(s.one, secret, characters)['ok'])
        s.now += 29.5
        s.m.sweep()
        s.now += 0.4
        self.assertEqual(s.m.state(secret=secret, end='signed_in'), {'ok': True, 'state': 'ended', 'accepted': True})

    def test_not_signed_in_is_true(self):
        """However a typed start ends without success, a login it did make ends, and no other."""
        def how(end, left=0):
            def attack(s):
                r, secret, characters = s.ready()
                s.type(s.one, secret, characters)
                s.logins.update({r, 'by QR meanwhile'})          # the browser was in, whatever the PC says
                if end:
                    s.m.state(secret=secret, end=end)
                s.now += left
                s.m.sweep()
                s.work()
                self.assertIn('by QR meanwhile', s.logins)
                return r in s.logins
            return attack
        for end in ('failed', 'other_way', 'unlocked'):
            self.guard(end, how(end), ('    if strike and result not in GOOD:', '    if False:'))
        self.guard('nobody asks for a minute', how(None, 90), ('        with _locked():\n            _live()\n', '        pass\n'))

    def test_a_pc_that_never_says_how_it_ended(self):
        s = self.s
        r, secret, characters = s.ready()
        s.type(s.one, secret, characters)
        s.logins.add(r)
        s.now += 31
        self.assertEqual(s.phone(RAVI, 'get', r), {'ok': False, 'code': 'too_late'})
        s.work()
        self.assertEqual((s.struck, s.over), ([r], [r]), '"Not signed in" on the phone is made true')
        self.assertEqual(s.rows()[0]['result'], 'Not finished')


class Question(Case):
    def suspicious(self, s, times=2):
        for _ in range(times):
            s.wrong()
            s.now += 130                # too late to be forgiven
        r, secret, characters = s.ready()
        return r, secret, s.type(s.one, secret, characters)

    def test_asked_after_several_wrong_codes(self):
        s = self.s
        r, secret, said = self.suspicious(s)
        self.assertEqual(said, {'ok': True, 'number_hash': r, 'wait': True})
        self.assertEqual(s.m.state(secret=secret), {'ok': True, 'state': 'waiting'})
        self.assertEqual(s.phone(RAVI, 'get', r), {'ok': True, 'wait': 'confirm', 'seconds_left': 20, 'pc': s.one.name, 'desk': None, 'purpose': 'sign_in'})
        self.assertEqual(len(s.alerts), 1)
        self.assertNotIn(RAVI, str(s.alerts))
        self.assertEqual(s.phone(RAVI, 'answer', r, yes=True), {'ok': True})
        got = s.m.state(secret=secret)
        self.assertEqual((got['state'], 'note' in got), ('typed', True))
        self.assertEqual(s.m.state(secret=secret, end='signed_in')['state'], 'ended')
        self.assertTrue(s.phone(RAVI, 'get', r)['done'])

    def test_no_or_silence_signs_nobody_in(self):
        for name, act in {'No': lambda s, r: s.phone(RAVI, 'answer', r, yes=False), 'no answer': lambda s, r: setattr(s, 'now', s.now + 21),
                          'the page left': lambda s, r: s.phone(RAVI, 'refuse', r), 'an app that does not know it': lambda s, r: setattr(s, 'now', s.now + 21)}.items():
            with self.subTest(name):
                s = Site(self)
                r, secret, _ = self.suspicious(s)
                act(s, r)
                self.assertNotIn('note', s.m.state(secret=secret))
                self.assertEqual(s.phone(RAVI, 'answer', r, yes=True), {'ok': False, 'code': 'too_late'})
                s.work()
                self.assertIn(r, s.struck)
        self.assertEqual(self.s.phone(RAVI, 'answer', 'a' * 64), {'ok': False, 'code': 'bad_request'}, 'a yes is said, never assumed')

    def test_the_pc_gives_up_while_the_phone_is_asked(self):
        def attack(s):
            r, secret, _ = self.suspicious(s)
            s.m.state(secret=secret, end='failed')
            return s.phone(RAVI, 'answer', r, yes=True)['ok']
        self.guard('a yes after the PC gave up', attack, ("        if it['state'] == 'confirm' and here and end:", '        if False:'))
        s = self.s
        r, secret, _ = self.suspicious(s)
        self.assertEqual(s.m.state(secret=secret, end='signed_in'), {'ok': True, 'state': 'ended', 'accepted': False}, 'it has no note, so it signed nobody in')
        self.assertEqual(s.rows()[-1]['result'], 'Failed')
        self.assertEqual(s.phone(RAVI, 'get', r), {'ok': False, 'code': 'too_late'})
        s.work()
        self.assertIn(r, s.struck)

    def test_allowed_again_at_the_yes(self):
        cut = ('        if not ready() or not _allowed(user):          # it may', '        if False:          # it may')
        for group in ('off', 'paused', 'outside'):
            def attack(s, group=group):
                r, secret, _ = self.suspicious(s)
                person = s.m._person
                getattr(s, group).add(RAVI)
                s.m._person = lambda: RAVI          # it changes right after the call's first look
                try:
                    s.phone(RAVI, 'answer', r, yes=True)
                finally:
                    s.m._person = person
                return 'note' in s.m.state(secret=secret)
            self.guard(f'{group} while the phone was asked', attack, cut)

        def red(s):
            r, secret, _ = self.suspicious(s)
            s.service = False
            s.m.standing()
            s.phone(RAVI, 'answer', r, yes=True)
            s.service = True
            return 'note' in s.m.state(secret=secret)
        self.guard('the check went red while the phone was asked', red, cut)

    def test_it_is_not_skipped(self):
        def attack(s):
            return 'note' in self.suspicious(s)[2]
        self.guard('two wrong codes for a person', attack, ("if _suspicious(pc, it['user']):", 'if False:'))

        def at_pc(s):
            for user in ('a@x', 'b@x', 'c@x', 'd@x'):
                s.wrong(user)
                s.now += 130
            return 'note' in s.all_of_it()
        self.guard('four at a PC, of four people', at_pc, ("len(set(at_pc)) >= _value('computer_sign_in_wrong_pc') or ", ''))

        def at_desks(s):
            for user, desk in (('a@x', s.desk1), ('b@x', s.desk2), ('c@x', s.desk1), ('d@x', s.desk2)):
                s.wrong(user, desk)
                s.now += 130
            return 'note' in s.all_of_it(pc=s.desk1)
        self.guard('spread over the desks of one PC', at_desks, ("    pc, desk = rules.pc_of(name)\n    this =", "    pc, desk = name, 0\n    this ="))

    def test_forgiven(self):
        s = self.s
        for _ in range(6):
            s.wrong()
            s.now += 20
            self.assertIn('note', s.all_of_it(), 'the same person is in at the same PC soon after')
            s.now += 700
        row = s.rows('Computer Sign-in Wrong Code')[0]
        self.assertEqual((row['pc_forgiven'], row['person_forgiven']), (1, 1))

    def test_not_forgiven(self):
        later = lambda s: setattr(s, 'now', s.now + 130)
        for name, attack, cut in (
                ('too late', lambda s: [(s.wrong(), later(s), s.all_of_it(), later(s)) for _ in range(2)] and 'note' in s.all_of_it(),
                 ("_ago(minutes=int(_value('computer_sign_in_forgive_minutes')))", '_ago(minutes=5)')),
                ('at another PC', lambda s: [(s.wrong(), s.all_of_it(pc=s.two), setattr(s, 'now', s.now + 700)) for _ in range(2)] and 'note' in s.all_of_it(),
                 ("filters={'pc': pc, 'person': it['user'], 'person_forgiven': 0", "filters={'person': it['user'], 'person_forgiven': 0")),
                ('by somebody else', lambda s: [(s.wrong(), s.all_of_it(SITA), setattr(s, 'now', s.now + 700)) for _ in range(2)] and 'note' in s.all_of_it(),
                 ("filters={'pc': pc, 'person': it['user'], 'person_forgiven': 0", "filters={'pc': pc, 'person_forgiven': 0"))):
            self.guard(name, attack, cut)

    def test_nobody_covers_guesses_with_their_own_sign_in(self):
        def attack(s):
            """Sita starts herself beside four others, guesses, and then signs in properly."""
            for user in ('a@x', 'b@x', 'c@x', 'd@x', 'e@x'):
                s.now += 700
                s.ready(user)
                _, secret, _ = s.ready(SITA)
                live = {it['code_'] for it in s.m._live()}
                s.type(s.one, secret, next(c for c in ('22', '33', '44') if c not in live))
                s.all_of_it(SITA)
            s.now += 700
            return 'note' in s.all_of_it('f@x')
        self.guard('the PC is forgiven once in 30 days for a person', attack, ('                continue\n            frappe.db.set_value(WRONG', '                pass\n            frappe.db.set_value(WRONG'))

    def test_it_ends_by_itself_or_by_an_administrator(self):
        s = self.s
        self.suspicious(s)
        s.now += 31 * 86400
        s.tables['Thin Client Key'][0]['valid_until'] = datetime.datetime(2027, 6, 1)
        s.m.standing()
        self.assertIn('note', s.all_of_it())
        s = Site(self)
        self.suspicious(s)
        s.now += 700
        s.tables['Computer Sign-in Wrong Code'].clear()
        self.assertIn('note', s.all_of_it())


class Unlocking(Case):
    def at(self, s, user, name=None):
        s._insert({'doctype': 'Thin Client Session', 'device': name or s.one.name, 'status': 'open', 'user': user})

    def test_ones_own_desk(self):
        s = self.s
        self.at(s, SITA)
        s.now += 1
        self.at(s, RAVI)
        r, secret, characters = s.ready(place='locked')
        self.assertIn('note', s.type(s.one, secret, characters))
        self.assertEqual(s.phone(RAVI, 'get', r)['purpose'], 'unlock')
        s.m.state(secret=secret, end='unlocked')
        self.assertEqual(s.rows()[0]['result'], 'Unlocked')

    def test_nobody_elses(self):
        def attack(s):
            self.at(s, SITA)
            return s.hear(s.one, s.begin()[0], 'locked')['show']
        self.guard("somebody else's desk", attack, ("return bool(rows) and rows[0]['user'] == user", 'return bool(rows)'))

        def neighbour(s):
            self.at(s, RAVI, s.desk1.name)
            return s.hear(s.desk2, s.begin()[0], 'locked')['show']
        self.guard('the neighbouring desk', neighbour, ("filters={'device': name, 'status': 'open'}", "filters={'status': 'open'}"))

        def off(s):
            self.at(s, RAVI)
            s.values['computer_unlock'] = 'no'
            return s.hear(s.one, s.begin()[0], 'locked')['show']
        self.guard('while unlocking is off', off, ("    if _value('computer_unlock') != 'yes':\n        return False\n", ''))

        def changed(s):
            self.at(s, RAVI)
            r, secret, characters = s.ready(place='locked')
            s.now += 1
            self.at(s, SITA)
            return s.type(s.one, secret, characters)['ok']
        self.guard('somebody else sits there by now', changed, (" or it['pcs'][name]['place'] == 'locked' and not _own_desk(name, it['user'])", ''))

    def test_an_unlock_told_too_late(self):
        """The thin client opens the desk only when it was accepted, or the phone says "Not signed in" and the desk stands open."""
        def attack(s):
            self.at(s, RAVI)
            r, secret, characters = s.ready(place='locked')
            s.type(s.one, secret, characters)
            s.now += 31
            s.coming.add(r)          # the thin client ended the unlock's own login: the strike finds none
            told = s.m.state(secret=secret, end='unlocked')
            self.assertEqual(s.phone(RAVI, 'get', r)['code'], 'too_late')
            while s.jobs:
                s.work()
            self.assertEqual(len(s.errors), 1, 'the strike for it never ends in silence')
            self.assertIn(s.rows()[0]['name'], s.errors[0][1])
            return told.get('accepted') is not False
        self.guard('told too late', attack, ("'accepted': good}", "'accepted': True}"))
        self.at(self.s, RAVI)
        r, secret, characters = self.s.ready(place='locked')
        self.s.type(self.s.one, secret, characters)
        for _ in range(2):
            self.assertEqual(self.s.m.state(secret=secret, end='unlocked'), {'ok': True, 'state': 'ended', 'accepted': True}, 'the first answer may be lost')

    def test_accepted_is_final(self):
        """The desk opens on it, so from then on the phone never says "Not signed in" for this start, whatever comes after."""
        yes = {'ok': True, 'state': 'ended', 'accepted': True}

        def go(s, lost):
            self.at(s, RAVI)
            r, secret, characters = s.ready(place='locked')
            s.type(s.one, secret, characters)
            s.now += 29
            if lost:          # written in the cache, then an error: the PC hears no answer
                write = s.m._write

                def broken(*_, **__):
                    raise RuntimeError
                s.m._write = broken
                self.assertEqual(s.m.state(secret=secret, end='unlocked'), {'ok': False, 'code': 'not_available'})
                s.m._write = write
                s.now += 5          # by now the finish time is over
            self.assertEqual(s.m.state(secret=secret, end='unlocked'), yes)
            for what in (lambda: None, s.m.sweep, s.m.tick, lambda: s.m.state(secret=secret, end='failed'), lambda: s.phone(RAVI, 'refuse', r),
                         lambda: s.phone(RAVI, 'answer', r, yes=False), lambda: s.phone(RAVI, 'start', r)):
                what()
                s.now += 45
                said = s.phone(RAVI, 'get', r)
                self.assertEqual((said['ok'], said.get('done'), said.get('purpose')), (True, True, 'unlock'))
                self.assertEqual(s.m.state(secret=secret, end='unlocked'), yes, 'asked again')
        for lost in (False, True):
            with self.subTest(lost=lost):
                go(Site(self), lost)
        with self.assertRaises(AssertionError, msg='the test sees it when a later call may end it once more'):
            go(Site(self, [("    if start['state'] == 'ended':\n        return\n    if _left", "    if _left")]), False)

    def test_signed_out_before_the_repeat(self):
        """The answer to `unlocked` was lost and the person pressed "Sign out" meanwhile: the repeat opens no desk."""
        def attack(s):
            self.at(s, RAVI)
            r, secret, characters = s.ready(place='locked')
            s.type(s.one, secret, characters)
            self.assertTrue(s.m.state(secret=secret, end='unlocked')['accepted'])
            self.assertTrue(s.phone(RAVI, 'sign_out', r)['ok'])
            return s.m.state(secret=secret, end='unlocked')['accepted']
        self.guard('signed out', attack, (" and not it.get('out')", ''))

    def test_another_kind_is_not_accepted(self):
        def attack(s):
            r, secret, characters = s.ready()
            s.type(s.one, secret, characters)
            self.assertTrue(s.m.state(secret=secret, end='signed_in')['accepted'])
            return any(s.m.state(secret=secret, end=end)['accepted'] for end in ('unlocked', 'failed', 'other_way'))
        self.guard('another kind on the repeat', attack, (" and ENDS[end] == it['result']", ''))

    def test_accepted_only_when_it_is_kept(self):
        def attack(s):
            self.at(s, RAVI)
            r, secret, characters = s.ready(place='locked')
            s.type(s.one, secret, characters)
            keep, lost = s.frappe.cache.set_value, []

            def drop(key, value, expires_in_sec=None):          # the connection breaks just at this write
                if isinstance(value, dict) and value.get('state') == 'ended' and not lost:
                    return lost.append(key)
                keep(key, value, expires_in_sec=expires_in_sec)
            s.frappe.cache.set_value = drop
            said = s.m.state(secret=secret, end='unlocked')
            if said.get('accepted'):
                return True
            self.assertEqual((said, s.errors), ({'ok': False, 'code': 'not_available'}, []))
            self.assertTrue(s.m.state(secret=secret, end='unlocked')['accepted'], 'asked again, it is')
            return False
        self.guard('the cache lost it', attack, ("        if not kept or kept.get('result') != it['result']:\n", '        if False:\n'))

    def test_while_redis_is_away(self):
        """The PC hears "ask again", not that the window isn't its own, and its sign-in goes on afterwards."""
        def attack(s):
            r, secret, characters = s.ready()
            s.type(s.one, secret, characters)
            s.redis = False
            said = [s.m.state(secret=secret), s.m.state(secret=secret, end='signed_in'), s.type(s.one, secret, characters), s.phone(RAVI, 'get', r)]
            self.assertFalse(s.m.ended_on_the_phone(RAVI, s.now), "nobody's login is refused for it")
            s.m.sweep()
            s.redis = True
            if [one.get('code') for one in said] != ['not_available'] * 4:
                return True
            self.assertEqual(s.errors, [])
            self.assertTrue(s.m.state(secret=secret, end='signed_in')['accepted'])
            return False
        self.guard('Redis is away', attack, ("            raise No('not_available') from None\n", '            pass\n'))

    def test_the_apps_start_answer_while_redis_is_away(self):
        def attack(s):
            self.assertEqual(s.m.for_phone(RAVI), 'yes')
            s.redis = False
            try:
                return s.m.for_phone(RAVI) != 'no'
            except s.m.No:
                return True
        self.guard('the start answer fails', attack, ("    except No:          # Redis is away: the rest of that answer goes on\n        return 'no'", '    except ZeroDivisionError:\n        pass'))

    def test_redis_goes_away_while_a_stop_is_saved(self):
        """The phone is told to ask again; the repeat still ends the sign-in that its note allowed."""
        def attack(s):
            r, secret, characters = s.ready()
            s.type(s.one, secret, characters)
            save, names, broke = s.m._save, s.m._live_names, []

            def away():
                broke.append(1)
                raise s.m.No('not_available')

            def breaks(start):
                s.m._live_names = names if broke else away
                try:
                    save(start)
                finally:
                    s.m._live_names = names
            s.m._save = breaks
            self.assertEqual(s.phone(RAVI, 'refuse', r), {'ok': False, 'code': 'not_available'})
            self.assertTrue(s.phone(RAVI, 'refuse', r)['ok'])
            self.assertEqual(len(broke), 1)
            return r not in s.struck
        line = "    live = [r for r in _live_names() if r != start['r']]          # first: this look can fail, and then nothing is written and a repeat does all of it\n"
        write = "    frappe.cache.set_value(CACHE + 'start:' + start['r'], start, expires_in_sec=KEPT_SECONDS)\n"
        self.guard('a stop that is half saved', attack, (line + write, write + line))

    def test_a_missed_good_end_is_booked_under_the_lock(self):
        def attack(s):
            _, secret, characters = s.ready()
            s.type(s.one, secret, characters)
            book, locked, inside, seen = s.m._book, s.m._locked, [], []
            s.m._book = lambda it: None
            self.assertTrue(s.m.state(secret=secret, end='signed_in')['accepted'])

            @contextlib.contextmanager
            def watched():
                with locked():
                    inside.append(1)
                    try:
                        yield
                    finally:
                        inside.pop()
            s.m._locked, s.m._book = watched, lambda it: (seen.append(bool(inside)), book(it))
            s.now += 301
            s.m.tick()
            self.assertEqual((len(seen), s.rows()[-1]['result']), (1, 'Signed in'))
            return not seen[0]
        self.guard('booked outside the lock', attack, ("        with _locked():\n            it = _load(row['number_hash'])", "        if True:\n            it = _load(row['number_hash'])"))

    def test_a_list_that_missed_a_good_end(self):
        for again in ('the PC repeats it', 'the scheduled job'):
            with self.subTest(again):
                s = Site(self)
                s.wrong()
                r, secret, characters = s.ready()
                s.type(s.one, secret, characters)
                write = s.m._write

                def broken(*_, **__):
                    raise RuntimeError
                s.m._write = broken
                self.assertEqual(s.m.state(secret=secret, end='signed_in')['code'], 'not_available')
                s.m._write = write
                if again == 'the PC repeats it':
                    self.assertTrue(s.m.state(secret=secret, end='signed_in')['accepted'])
                else:
                    s.now += 301
                    s.m.tick()
                self.assertEqual(s.rows()[-1]['result'], 'Signed in')
        self.assertTrue(s.phone(RAVI, 'get', r)['done'])

    def test_a_log_that_fails_too_says_nothing(self):
        s = self.s
        _, secret, _ = s.ready()

        def broken(*_, **__):
            raise RuntimeError
        s.m._write = s.frappe.log_error = broken
        s.now += 90
        s.m.sweep()
        s.m.tick()
        s.frappe.db.rollback = broken
        s.m._save = broken
        self.assertEqual(s.m.state(secret=secret, end='failed')['ok'], True)

    def test_refused_while_the_pc_waited_for_the_lock(self):
        s = self.s
        r, secret, characters = s.ready()
        s.type(s.one, secret, characters)
        locked, first = s.m._locked, []

        def between():
            if not first:
                first.append(1)
                s.phone(RAVI, 'refuse', r)
            return locked()
        s.m._locked = between
        self.assertEqual(s.m.state(secret=secret, end='signed_in'), {'ok': True, 'state': 'ended', 'accepted': False})

    def test_an_end_that_does_not_fit_is_no_sign_in(self):
        s = self.s
        r, secret, characters = s.ready()
        s.type(s.one, secret, characters)
        s.logins.add(r)
        s.m.state(secret=secret, end='unlocked')
        self.assertEqual(s.rows()[0]['result'], 'Failed')
        s.work()
        self.assertEqual(s.over, [r], 'and the login is ended')


class RuleTexts(unittest.TestCase):
    def test_every_rule_of_the_sign_in_service_compiles(self):
        """Else the install fails there; and an error while it runs is a no that says nothing."""
        space = {'__name__': 'phone_signin'}
        exec(compile(TOOL, 'phone_signin.py', 'exec'), space)
        tool = str(ROOT / 'integrations/authentik/signin-page/signin_page.py')
        p = space['checked']({'signin_flow': 'today', 'expect_base_url': 'https://signin.example', 'site': 'x', 'public_key': 'A' * 43 + '=', 'caller_group': 'g', 'signin_page_tool': tool})
        made = space['texts'](p, types.SimpleNamespace(pk='0' * 32))
        self.assertEqual(len(made), 6)
        for name, text in made.items():
            compile('def rule():\n' + ''.join('    ' + line for line in text.splitlines(True)), name, 'exec')
            self.assertIn('except Exception', text, name + ': what was typed never reaches an event')


class NothingSecret(Case):
    def test_what_is_written_down(self):
        s = self.s
        r, secret, characters = s.ready()
        s.type(s.one, secret, 'ZZ' if characters != 'ZZ' else 'YY')
        r, secret, characters = s.ready()
        note = s.type(s.one, secret, characters)['note']
        s.m.state(secret=secret, end='signed_in')
        written = str(s.rows()) + str(s.rows('Computer Sign-in Wrong Code')) + str(s.alerts) + str(s.errors) + str(s.jobs)
        for what in (secret, note):
            self.assertNotIn(what, written)
        self.assertIsNone(re.search(r"'(" + characters + r"|ZZ|YY)'", written))
        fields = {f['fieldname'] for name in ('computer_sign_in', 'computer_sign_in_wrong_code') for f in json.loads(
            (ROOT / f'erpnext_drive_integrations/cloud_integrations/doctype/{name}/{name}.json').read_text(encoding='utf-8'))['fields']}
        used = {key for doctype in ('Computer Sign-in', 'Computer Sign-in Wrong Code') for row in s.rows(doctype) for key in row} - {'doctype', 'name', 'creation'}
        self.assertEqual(used - fields, set(), 'every value written has its field')
        self.assertFalse(fields & {'characters', 'code', 'secret', 'note', 'number'})

    def test_an_error_says_no_and_writes_no_value(self):
        s = self.s
        r, secret, characters = s.ready()
        with mock.patch.object(s.m, '_typed', side_effect=RuntimeError(f'{secret} {characters}')):
            self.assertEqual(s.type(s.one, secret, characters), {'ok': False, 'code': 'not_available'})
        self.assertEqual(len(s.errors), 1)
        self.assertNotIn(secret, str(s.errors))
        self.assertIn('typed: RuntimeError', str(s.errors))

    def test_one_sender_cannot_close_the_way_for_a_gate(self):
        s = self.s
        limited = s.frappe.RateLimitExceededError
        s.frappe.local.request_ip = '10.0.0.1'
        r, _ = s.begin()
        with self.assertRaises(limited):
            for _ in range(601):
                self.assertEqual(s.hear(s.two, r, signature='0' * 128)['code'], 'not_proven')
        with self.assertRaises(limited):
            s.m.state(secret='f' * 64)
        self.assertTrue(s.hear(s.one, r)['show'], 'a proven PC behind the same gate')
        with self.assertRaises(limited):
            for _ in range(601):
                s.hear(s.one, r)
        self.assertTrue(s.hear(s.two, r)['show'], 'one PC that calls too often stops itself only')
        s.now += 60
        r, secret, characters = s.ready()
        self.assertEqual(s.m.state(secret=secret)['state'], 'waiting')
        self.assertEqual(s.errors, [])

    def test_what_is_no_text_writes_no_error(self):
        s = self.s
        _, secret, _ = s.ready()
        for end in (['failed'], {'a': 1}, 5):
            self.assertEqual(s.m.state(secret=secret, end=end), {'ok': False, 'code': 'bad_request'})
            self.assertEqual(s.m.state(secret=end), {'ok': False, 'code': 'bad_request'})
        self.assertEqual(s.errors, [])

    def test_who_may_call_what(self):
        m = self.s.m
        guests = {name for name in ('start', 'get', 'answer', 'refuse', 'sign_out', 'offered', 'heard', 'typed', 'state') if getattr(m, name).how.get('allow_guest')}
        self.assertEqual(guests, {'offered', 'heard', 'typed', 'state'})
        for name in guests:
            self.assertGreaterEqual(getattr(m, name).limit['limit'], 3000, 'all PCs of a gate share its address')
        self.assertEqual({name for name in ('start', 'get', 'answer', 'refuse', 'sign_out', 'offered', 'heard', 'typed', 'state') if getattr(m, name).how['methods'] == ['GET']}, {'offered'})

    def test_the_days_of_the_list(self):
        s = self.s
        r = s.wrong()
        s.now += 89 * 86400
        s.m.clean_up()
        self.assertEqual(len(s.rows()), 1)
        s.now += 2 * 86400
        s.m.clean_up()
        self.assertEqual((s.rows(), s.rows('Computer Sign-in Wrong Code')), ([], []))

    def test_what_nobody_asked_for_any_more(self):
        s = self.s
        s.begin()
        s.ready(SITA)
        s.now += 400
        s.m.tick()
        self.assertEqual([row['result'] for row in s.rows()], ['No computer', 'Time over'])


if __name__ == '__main__':
    unittest.main()
