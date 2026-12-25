"""P198: a Windows client's approval renewed by its person's passkey sign-in, the ERP's side
(integrations/desktop-client/CONTRACT.md, section 8).

The real `private_network.client_renewal` and `thinclient_approval` on a fake site; real signing keys (Ed25519, P-256). These
checks fail if a client the administrator removed, one that ran out, a switched-off person, another person, or a sign-in
that was not with a passkey renewed anything; if a proof could be used twice, for another sign-in, another client or another
site; if more than one renewal a day were asked for; if an old sign-in renewed; or if the lock did not cover what was read
and written. Written with AI assistance.
"""
import datetime
import importlib
import json
import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cryptography.hazmat.primitives import hashes, serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec, utils as asymmetric  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402
from erpnext_drive_integrations.private_network import thinclient_approval as rules  # noqa: E402

NAME, MKEY, NODE = 'wc-0a1b2c3d', 'ab' * 16, '31'
KEY = Ed25519PrivateKey.from_private_bytes(b'\x07' * 32)
PUBLIC = KEY.public_key().public_bytes_raw().hex()


class ChipKey:
    """A key as a security chip makes it, held here; it signs in the client's form: r and s, 32 bytes each."""

    def __init__(self, number):
        self.key = ec.derive_private_key(number, ec.SECP256R1())
        self.public = 'p256:' + self.key.public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint).hex()

    def sign(self, text):
        r, s = asymmetric.decode_dss_signature(self.key.sign(text, ec.ECDSA(hashes.SHA256())))
        return r.to_bytes(32, 'big') + s.to_bytes(32, 'big')


CHIP = ChipKey(7)
PM, HR = 'pm@x', 'hr@x'
CODE = 'LAzpnEyHxUd6DONgAbCdEfGh'


class Refused(Exception):
    pass


class Site(unittest.TestCase):
    def setUp(self):
        self.now = datetime.datetime(2026, 12, 25, 9, 0)
        self.logs, self.docs, self.steps, self.asked = [], {}, [], []
        self.signed_in_at = self.now
        self.enabled, self.by_passkey, self.session, self.free = {PM: 1, HR: 1}, True, 'sess-1', True
        frappe = self.frappe = types.ModuleType('frappe')
        frappe.conf = {'host_name': 'https://ERP.example.com', 'cloud_thinclient_approval': {
            'url': 'http://100.64.0.5:8087', 'token': 'tok_' + 'b' * 44}}
        frappe.session = types.SimpleNamespace(user=PM)
        frappe.whitelist = lambda **_: (lambda fn: fn)
        frappe.log_error = lambda title=None, message=None: self.steps.append('error')
        store, counts = {}, {}
        frappe.cache = types.SimpleNamespace(
            make_key=lambda key: key, incr=lambda key: counts.__setitem__(key, counts.get(key, 0) + 1) or counts[key],
            expire=lambda key, seconds: None, get_value=store.get, delete_value=lambda key: store.pop(key, None),
            set_value=lambda key, value, expires_in_sec=None: (self.steps.append(expires_in_sec), store.__setitem__(key, value)))
        self.store = store
        docs, logs = self.docs, self.logs

        class Doc(types.SimpleNamespace):
            def insert(self, ignore_permissions=False):
                if self.doctype == 'Activity Log':
                    assert self.operation == ''
                    logs.append((self.subject, self.status, self.user, json.loads(self.content)))
                else:
                    self.name = self.machine_key
                    self.__dict__.setdefault('person', None)
                    self.__dict__.setdefault('asked_on', None)
                    docs[self.name] = self

            def db_set(self, values):
                self.__dict__.update(values)
        frappe.get_doc = lambda data, name=None: docs[name] if name else Doc(**data)
        match = lambda filters: [d for d in docs.values() if all(getattr(d, k) == v for k, v in filters.items())]
        frappe.get_all = lambda doctype, filters=None, fields=None, **_: [{f: getattr(d, f) for f in fields} for d in match(filters or {})]

        def delete_doc(doctype, name, **_):
            self.steps.append('dropped')
            docs.pop(name)
        frappe.delete_doc = delete_doc

        def throw(message, kind=None):
            raise Refused(message)
        frappe.throw = throw

        def sql(query, values):
            self.steps.append(query.split('(')[0].split()[-1])
            return [[1 if self.free else 0]]
        frappe.db = types.SimpleNamespace(
            exists=lambda doctype, what: bool(match(what)) if isinstance(what, dict) else what in docs, sql=sql,
            commit=lambda: self.steps.append('commit'), rollback=lambda: self.steps.append('rollback'),
            get_value=lambda doctype, user, field: (self.steps.append('read'), self.enabled.get(user))[1])
        utils = types.ModuleType('frappe.utils')
        utils.now_datetime = lambda: self.now
        frappe.utils = utils
        sso = types.ModuleType('erpnext_drive_integrations.portal.sso')
        sso.computer_session = lambda: self.session
        sso.signed_in_by_passkey = lambda: self.by_passkey
        at = lambda moment: int(moment.replace(tzinfo=datetime.timezone.utc).timestamp())
        sso.passkey_signed_in_at = lambda: at(self.signed_in_at) if isinstance(self.signed_in_at, datetime.datetime) else None
        import erpnext_drive_integrations.portal as portal
        import erpnext_drive_integrations.private_network as package
        old = portal.__dict__.get('sso')
        portal.sso = sso
        self.addCleanup(lambda: portal.__dict__.pop('sso', None) if old is None else setattr(portal, 'sso', old))
        for name, module in (('frappe', frappe), ('frappe.utils', utils), (sso.__name__, sso)):
            before = sys.modules.get(name)
            sys.modules[name] = module
            self.addCleanup(lambda n=name, b=before: sys.modules.pop(n, None) if b is None else sys.modules.__setitem__(n, b))
        full = 'erpnext_drive_integrations.private_network.client_renewal'

        def forget():
            sys.modules.pop(full, None)
            package.__dict__.pop('client_renewal', None)
        forget()
        self.addCleanup(forget)
        self.m = importlib.import_module(full)
        self.m._utc = lambda: self.now.replace(tzinfo=datetime.timezone.utc)
        self.answer = {'node_id': NODE, 'name': NAME, 'until': '2027-01-24'}
        test = self

        class Service(rules.Service):
            def _post(inner, path, body, *_, **__):
                test.asked.append((path, body))
                if isinstance(test.answer, Exception):
                    raise test.answer
                return dict(test.answer)
        self.m.rules = types.SimpleNamespace(**dict(vars(rules), Service=Service))

    def approve(self, until='2027-01-24', **over):
        by, self.frappe.session.user = self.frappe.session.user, 'admin@x'
        self.m.remember(dict({'machine_key': MKEY, 'name': NAME, 'renew_key': PUBLIC}, **over),
                        {'node_id': NODE, 'name': NAME, 'until': until})
        self.frappe.session.user = by

    def proof(self, challenge, origin='https://erp.example.com', mkey=MKEY, name=NAME, key=KEY):
        return key.sign('\n'.join(('wc-renew-v1', origin, challenge, mkey, name)).encode()).hex()

    def renew(self, **over):
        got = self.m.challenge()
        if not got['ok']:
            return got
        return self.m.renew(**dict({'challenge': got['challenge'], 'machine_key': MKEY, 'name': NAME,
                                    'signature': self.proof(got['challenge'])}, **over))


class Renewal(Site):
    def test_its_person_renews_it(self):
        self.approve()
        self.assertEqual(self.renew(), {'ok': True})
        self.assertEqual(self.asked, [('/renew-desktopclient', {'node_id': NODE, 'machine_key': MKEY, 'name': NAME,
                                                                 'renew_key': PUBLIC})])
        doc = self.docs[MKEY]
        self.assertEqual((doc.person, doc.until, doc.approved_by), (PM, '2027-01-24', 'admin@x'))
        self.assertEqual([(s, u) for s, _, u, _ in self.logs],
                         [(f'Windows client renewal: its person: {NAME}', PM), (f'Windows client renewal: renewed: {NAME}', PM)])
        self.assertIn(self.m.CHALLENGE_SECONDS, self.steps, 'a challenge ends by itself')

    def test_a_key_in_the_chip_and_no_swap(self):
        self.approve(renew_key=CHIP.public)
        self.assertEqual(self.docs[MKEY].key_kind, rules.CHIP_KEY)
        self.assertEqual(self.m.key_kinds(), {NODE: rules.CHIP_KEY})
        for other in (KEY, ChipKey(8)):
            got = self.m.challenge()['challenge']
            self.assertEqual(self.m.renew(got, MKEY, NAME, self.proof(got, key=other)), {'ok': False, 'code': 'bad_proof'})
        got = self.m.challenge()['challenge']
        self.assertEqual(self.m.renew(got, MKEY, NAME, self.proof(got, key=CHIP)), {'ok': True})
        self.assertEqual(self.asked[-1][1]['renew_key'], CHIP.public)
        self.approve()                                          # only an administrator's approval takes another key
        self.assertEqual(self.docs[MKEY].key_kind, rules.WINDOWS_KEY)
        self.assertEqual({k: self.logs[-1][3][k] for k in ('key', 'key_before')},
                         {'key': rules.WINDOWS_KEY, 'key_before': rules.CHIP_KEY})
        self.assertNotIn(CHIP.public, json.dumps(self.logs))

    def test_the_two_forms_of_a_signature(self):
        text = b'any text'
        for public, key in ((PUBLIC, KEY), (CHIP.public, CHIP)):
            good = key.sign(text).hex()
            self.assertTrue(self.m.signed(public, good, text))
            for bad in (good[:-1] + ('0' if good[-1] != '0' else '1'), '00' * 64, 'ff' * 64, good.upper() + ' ', good[:-2], None, 7):
                self.assertFalse(self.m.signed(public, bad, text), bad)
            self.assertFalse(self.m.signed(public, good, text + b'.'))
        for public in ('p256:04' + '00' * 64, 'p256:04' + 'ff' * 64, 'p256:' + PUBLIC, CHIP.public[5:], '', None):   # not a key
            self.assertFalse(self.m.signed(public, CHIP.sign(text).hex(), text), public)

    def test_the_services_word_that_the_key_changed_ends_it(self):
        self.approve()
        self.answer = rules.RuleError('x', 'key_changed')
        self.assertEqual(self.renew(), {'ok': False, 'code': 'key_changed'})
        self.assertEqual(self.docs, {})

    def test_once_a_day_at_most(self):
        self.approve()
        self.renew()
        self.now += datetime.timedelta(hours=23, minutes=59)
        self.assertEqual(self.renew(), {'ok': True, 'code': 'renewed_recently'})
        self.assertEqual(len(self.asked), 1)
        self.now += datetime.timedelta(minutes=1)
        self.assertEqual(self.renew(), {'ok': True})
        self.assertEqual(len(self.asked), 2)

    def test_how_old_the_sign_in_may_be(self):
        """The reviewer's case: an ERP session still open, its passkey sign-in 200 days old."""
        day, second = datetime.timedelta(days=1), datetime.timedelta(seconds=1)
        for ago, ok in ((200 * day, False), (30 * day + second, False), (30 * day, True), (second, True),
                        (-120 * second, True), (-121 * second, False), (-day, False)):
            self.approve()
            self.signed_in_at = self.now - ago
            self.assertEqual(self.renew(), {'ok': True} if ok else {'ok': False, 'code': 'sign_in_too_old'}, ago)
        self.signed_in_at = None
        self.assertEqual(self.renew(), {'ok': False, 'code': 'sign_in_too_old'}, 'a token that does not say when')
        self.signed_in_at = self.now
        self.assertEqual(self.renew()['ok'], True, 'the next real sign-in renews')

    def test_never_older_than_the_approvals_own_period(self):
        for until, days in (('2027-01-01', 7), ('2027-03-25', 30), ('', 0), ('soon', 0), ('2026-12-01', 0)):
            self.approve(until=until)
            for ago, ok in ((days, days > 0), (days + 0.01, False)):
                self.signed_in_at = self.now - datetime.timedelta(days=ago)
                self.assertEqual(self.renew().get('code'), None if ok else 'sign_in_too_old', (until, ago))
                self.approve(until=until)
        self.approve(until='2027-03-25')
        self.signed_in_at, self.answer['until'] = self.now, '2027-01-01'
        self.renew()
        self.assertEqual(self.docs[MKEY].period_days, 7, 'the renewal\'s own period from then on')

    def test_the_sign_in_ages_between_the_question_and_the_proof(self):
        self.approve()
        got = self.m.challenge()['challenge']
        self.signed_in_at = self.now - datetime.timedelta(days=31)
        self.assertEqual(self.m.renew(got, MKEY, NAME, self.proof(got))['code'], 'sign_in_too_old')
        self.assertEqual((self.asked, self.docs[MKEY].person), ([], None))

    def test_the_lock_covers_what_is_read_and_written(self):
        self.approve()
        got = self.m.challenge()['challenge']
        self.steps.clear()
        self.assertEqual(self.m.renew(got, MKEY, NAME, self.proof(got)), {'ok': True})
        self.assertEqual(self.steps, ['read', 'GET_LOCK', 'commit', 'read', 'commit', 'RELEASE_LOCK'])
        got = self.m.challenge()['challenge']
        real, self.frappe.db.sql = self.frappe.db.sql, None
        def while_waiting(query, values):
            self.enabled[PM] = 0
            return real(query, values)
        self.frappe.db.sql = while_waiting
        self.assertEqual(self.m.renew(got, MKEY, NAME, self.proof(got))['code'], 'not_signed_in', 'left during the wait')
        self.enabled[PM], self.frappe.db.sql = 1, real
        got = self.m.challenge()['challenge']
        self.m._renew = lambda *_: 1 / 0
        with self.assertRaises(ZeroDivisionError):
            self.m.renew(got, MKEY, NAME, self.proof(got))
        self.assertEqual(self.steps[-2:], ['rollback', 'RELEASE_LOCK'])

    def test_who_may_not(self):
        self.approve()
        self.by_passkey = False
        self.assertEqual(self.renew(), {'ok': False, 'code': 'not_by_passkey'})
        self.by_passkey, self.enabled[PM] = True, 0
        self.assertEqual(self.renew()['code'], 'not_signed_in', 'a switched-off person')
        self.enabled[PM], self.session = 1, None
        self.assertEqual(self.renew()['code'], 'not_signed_in')
        self.session = 'sess-1'
        self.renew()
        self.asked.clear()
        self.now += datetime.timedelta(days=2)
        self.frappe.session.user = HR
        self.assertEqual(self.renew(), {'ok': False, 'code': 'other_person'})
        self.assertEqual((self.asked, self.docs[MKEY].person), ([], PM))

    def test_two_people_on_one_windows_account(self):
        self.approve()
        self.renew()
        before = dict(vars(self.docs[MKEY]))
        self.frappe.session.user, self.session = HR, 'sess-hr'
        for days in (0, 2):     # also later, and when the first person has left
            self.now += datetime.timedelta(days=days)
            self.enabled[PM] = 0 if days else 1
            self.assertEqual(self.renew(), {'ok': False, 'code': 'other_person'})
        self.assertEqual((vars(self.docs[MKEY]), len(self.asked)), (before, 1))
        with self.m.ended(NODE, NAME):
            pass
        self.assertEqual(self.renew()['code'], 'not_known')
        self.approve()
        self.assertEqual(self.renew(), {'ok': True})
        self.assertEqual(self.docs[MKEY].person, HR)

    def test_a_person_who_leaves_between_the_question_and_the_proof(self):
        self.approve()
        got = self.m.challenge()['challenge']
        self.enabled[PM] = 0
        self.assertEqual(self.m.renew(got, MKEY, NAME, self.proof(got))['code'], 'not_signed_in')
        self.assertEqual(self.asked, [])

    def test_a_challenge_is_this_sign_ins_and_used_once(self):
        self.approve()
        got = self.m.challenge()['challenge']
        self.session = 'sess-2'
        self.assertEqual(self.m.renew(got, MKEY, NAME, self.proof(got))['code'], 'bad_challenge')
        self.session = 'sess-1'
        self.assertEqual(self.m.renew(got, MKEY, NAME, self.proof(got))['code'], 'bad_challenge', 'used up by the try')
        for value in (None, '', 'ab' * 31, 'AB' * 32, 7, ['a'], 'cd' * 32, 'cd' * 32 + '\n'):
            self.assertEqual(self.m.renew(value, MKEY, NAME, '00' * 64)['code'], 'bad_challenge')
        self.assertEqual(self.asked, [])

    def test_a_proof_of_another_key_client_or_site(self):
        self.approve()
        other = Ed25519PrivateKey.from_private_bytes(b'\x08' * 32)
        for wrong in ({'key': other}, {'origin': 'https://test.example.com'}, {'mkey': 'cd' * 16}, {'name': 'wc-ffffffff'}):
            got = self.m.challenge()['challenge']
            self.assertEqual(self.m.renew(got, MKEY, NAME, self.proof(got, **wrong))['code'], 'bad_proof', wrong)
        for signature in (None, '', 'zz' * 64, '00' * 64, self.proof('0' * 64).upper()):
            self.assertEqual(self.renew(signature=signature)['code'], 'bad_proof')
        self.assertEqual(self.renew(name='wc-ffffffff')['code'], 'bad_proof')
        self.assertEqual(self.renew(machine_key='cd' * 16)['code'], 'not_known')
        self.assertEqual(self.renew(machine_key=None)['code'], 'not_known')
        self.assertEqual((self.asked, self.docs[MKEY].person), ([], None))
        self.assertEqual({row[1] for row in self.logs}, {'Failed'})

    def test_the_administrators_end_is_the_end(self):
        self.approve()
        self.renew()
        self.steps.clear()
        with self.m.ended(NODE, NAME):
            self.assertEqual(self.docs, {}, 'the record goes before the device')
            self.steps.append('device')
        self.assertEqual(self.steps, ['GET_LOCK', 'commit', 'dropped', 'commit', 'device', 'commit', 'RELEASE_LOCK'])
        self.now += datetime.timedelta(days=3)
        self.assertEqual(self.renew(), {'ok': False, 'code': 'not_known'})
        self.assertEqual(len(self.asked), 1)
        self.approve()
        with self.assertRaises(ValueError), self.m.ended(NODE, 'renamed by hand'):
            raise ValueError('the control server did not answer')
        self.assertEqual(self.docs, {}, 'it stays ended')
        self.assertEqual(self.steps[-2:], ['rollback', 'RELEASE_LOCK'])

    def test_while_another_approval_runs_nothing_is_ended_or_renewed(self):
        self.approve()
        self.free = False
        self.assertEqual(self.renew()['code'], 'busy')
        with self.assertRaises(Refused), self.m.ended(NODE, NAME):
            self.fail('not reached')
        self.assertIn(MKEY, self.docs)

    def test_a_thin_client_is_ended_as_before(self):
        with self.m.ended('7', 'tc-a1b2c3'):
            pass
        self.assertEqual(self.steps, [])

    def test_the_services_answers(self):
        for code, stays in (('node_expired', False), ('unknown_node', False), ('not_a_desktop_client', False),
                            ('daily_limit', True), ('headscale_unreachable', True), ('approval_service_error', True)):
            self.approve()
            self.answer = rules.RuleError('x', code)
            self.assertEqual(self.renew(), {'ok': False, 'code': code})
            self.assertEqual(MKEY in self.docs, stays, code)
            if stays:
                self.assertIsNone(self.docs[MKEY].person)
        self.answer = rules.RuleError('x', 'renewed_recently')
        self.assertEqual(self.renew(), {'ok': True, 'code': 'renewed_recently'})
        self.assertEqual(self.docs[MKEY].person, PM)

    def test_a_new_approval_starts_over(self):
        self.approve()
        self.renew()
        self.approve()
        self.assertIsNone(self.docs[MKEY].person)
        self.frappe.session.user = HR
        self.assertEqual(self.renew(), {'ok': True})
        self.approve(renew_key=None)
        self.assertEqual(self.docs, {}, 'without a signing key: approved, never renewed')

    def test_a_site_that_is_not_set_up_renews_nothing(self):
        self.approve()
        for key, value in (('host_name', None), ('host_name', 'http://erp.example.com'), ('host_name', 'https://a@b.example.com'),
                           ('cloud_thinclient_approval', None)):
            old = self.frappe.conf[key]
            self.frappe.conf[key] = value
            self.assertEqual(self.renew()['code'], 'not_available', (key, value))
            self.frappe.conf[key] = old
        for _ in range(self.m.CHALLENGES_PER_HOUR):
            self.m.challenge()
        self.assertEqual(self.renew()['code'], 'too_many')


class TheKey(unittest.TestCase):
    """The public key in the waiting message: kept only when every message of that request carried it."""

    def test_its_form_and_whose(self):
        said = lambda **over: rules.announced(**dict({'code': CODE, 'machine_key': MKEY, 'name': NAME, 'renew_key': PUBLIC}, **over))
        self.assertEqual(said()['renew_key'], PUBLIC)
        self.assertEqual(said(name='tc-a1b2c3')['renew_key'], PUBLIC, 'a thin client without a TPM (P394)')
        self.assertEqual(said(name='tc-a1b2c3', tpm='ABCDEF')['renew_key'], PUBLIC, 'one whose TPM did not prove itself')
        for none in (None, ''):
            self.assertNotIn('renew_key', said(renew_key=none))
        for bad in (PUBLIC.upper(), PUBLIC[:-1], PUBLIC + '\n', 7, [PUBLIC]):
            with self.assertRaises(rules.RuleError):
                said(renew_key=bad)

    def test_two_keys_or_one_beside_none_and_it_keeps_none(self):
        def after(*keys):
            entry = None
            for key in keys:
                fields = {'machine_key': MKEY, **({'renew_key': key} if key else {})}
                if entry is None:
                    entry = dict(fields)
                else:
                    rules.one_renew_key(entry, fields)
            return entry.get('renew_key')
        self.assertEqual(after(PUBLIC, PUBLIC, PUBLIC), PUBLIC)
        for keys in ((PUBLIC, 'cd' * 32, PUBLIC), (None, PUBLIC, PUBLIC), (PUBLIC, None, PUBLIC), (None, None)):
            self.assertIsNone(after(*keys), keys)
        entry = {'machine_key': MKEY, 'renew_key': PUBLIC}
        rules.one_renew_key(entry, {'machine_key': 'cd' * 16, 'renew_key': PUBLIC})
        self.assertNotIn('renew_key', entry, 'another machine key')


if __name__ == '__main__':
    unittest.main()
