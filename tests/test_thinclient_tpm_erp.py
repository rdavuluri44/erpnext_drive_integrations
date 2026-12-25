"""P366 on the ERP (owner, 23 December 2026: "steps 3 and 4 on from day 1 / we do this way"): the TPM proof's state
on a fake site, with the real modules (tpm, waiting, thinclient_approval, tpm_proof, request_log, app_settings).

A new TPM is recorded and today's approval follows; the admin's approval (typed on the TPM's six) pins it; from then
on the same PC approves itself (step 3) and renews its key at start (step 4); a blocked TPM, another name, a removed
thin client and the owner's switches each send it back to the admin. Every proof is an Activity Log row (step 2).
"""
import base64
import datetime
import importlib
import json
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
from test_thinclient_tpm_proof import CMDLINE, CODE, MKEY, NAME, RELEASED, Fixture  # noqa: E402
from erpnext_drive_integrations.private_network import tpm_proof as P  # noqa: E402

SECRET = 'tok_' + 'b' * 44
CONF = {'cloud_thinclient_approval': {'url': 'http://100.64.0.5:8087', 'token': SECRET}}


class Refused(Exception):
    pass


class FakeCache:
    def __init__(self):
        self.data = {}

    def hgetall(self, name):
        return dict(self.data.get(name, {}))

    def hset(self, name, key, value):
        self.data.setdefault(name, {})[key] = json.loads(json.dumps(value))

    def hdel(self, name, key):
        self.data.get(name, {}).pop(key, None)


def fake_frappe():
    frappe = types.ModuleType('frappe')
    frappe.conf = dict(CONF)
    frappe.session = types.SimpleNamespace(user='Guest')
    frappe.local = types.SimpleNamespace(response={}, request_ip='203.0.113.7')
    frappe.PermissionError = type('PermissionError', (Refused,), {})
    frappe.ValidationError = type('ValidationError', (Refused,), {})
    frappe.cache = FakeCache()
    frappe.logs, frappe.errors, frappe.docs = [], [], {}

    def throw(message, kind=None):
        raise (kind or Refused)(message)
    frappe.throw = throw
    frappe.roles = ['System Manager']
    frappe.get_roles = lambda user=None: list(frappe.roles)
    frappe.whitelist = lambda **_: (lambda fn: fn)
    frappe.log_error = lambda title=None, message=None: frappe.errors.append(title)

    class Doc(types.SimpleNamespace):
        def insert(self, ignore_permissions=False):
            if self.doctype == 'Activity Log':
                frappe.logs.append(dict(vars(self)))
            else:
                key = getattr(self, {'Thin Client TPM': 'ek_sha256', 'Thin Client Key': 'public_key'}.get(self.doctype, 'version'))
                frappe.docs.setdefault(self.doctype, {})[key] = self
            return self

        def save(self, ignore_permissions=False):
            return self

        def update(self, values):
            vars(self).update(values)

        def db_set(self, values, update_modified=True):
            vars(self).update(values)

    def get_doc(data, name=None):
        if isinstance(data, dict):
            return Doc(**data)
        return frappe.docs[data][name]
    frappe.get_doc = get_doc

    def get_all(doctype, filters=None, fields=None, pluck=None, limit_page_length=None):
        rows = [vars(d) for d in frappe.docs.get(doctype, {}).values()]
        if doctype == 'Activity Log':
            rows = list(frappe.logs)
        for key, want in (filters or {}).items():
            if isinstance(want, list):
                continue
            rows = [r for r in rows if r.get(key) == want]
        if pluck:
            return [r.get(pluck) if pluck != 'name' else (r.get('ek_sha256') or r.get('public_key') or r.get('version')) for r in rows]
        return [{k: r.get(k) for k in fields} for r in rows] if fields else rows
    frappe.get_all = get_all
    frappe.delete_doc = lambda doctype, name, **_: frappe.docs[doctype].pop(name)
    frappe.db = types.SimpleNamespace(exists=lambda doctype, name: name in frappe.docs.get(doctype, {}),
                                      commit=lambda: None, rollback=lambda: None,
                                      sql=lambda query, values=None: [[1]])
    limiter = types.ModuleType('frappe.rate_limiter')
    limiter.rate_limit = lambda **kw: (lambda fn: fn)
    frappe.rate_limiter = limiter
    utils = types.ModuleType('frappe.utils')
    utils.now_datetime = lambda: datetime.datetime(2026, 12, 24, 10, 0)
    utils.add_days = lambda when, days: when + datetime.timedelta(days=days)
    frappe.utils = utils
    return frappe, limiter, utils


class Erp(unittest.TestCase):
    def setUp(self):
        self.frappe, limiter, utils = fake_frappe()
        # the modules this test replaces come back as they were (other test files install their own frappe); only
        # these: dropping every module imported meanwhile would split cryptography's classes in two
        replaced = ('frappe', 'frappe.rate_limiter', 'frappe.utils', 'erpnext_drive_integrations.private_network.tpm',
                    'erpnext_drive_integrations.private_network.waiting',
                    'erpnext_drive_integrations.private_network.thinclient_keys',
                    'erpnext_drive_integrations.custom_hr.request_log',
                    'erpnext_drive_integrations.custom_hr.presence')
        saved = {key: sys.modules.get(key) for key in replaced}

        def restore():
            for key, module in saved.items():
                if module is None:
                    sys.modules.pop(key, None)
                else:
                    sys.modules[key] = module
        self.addCleanup(restore)
        sys.modules.update({'frappe': self.frappe, 'frappe.rate_limiter': limiter, 'frappe.utils': utils})
        for name in replaced[3:]:
            sys.modules.pop(name, None)
        import erpnext_drive_integrations.custom_hr as custom_hr
        import erpnext_drive_integrations.private_network as package
        for module, name in ((package, 'tpm'), (package, 'waiting'), (package, 'thinclient_keys'), (custom_hr, 'request_log'), (custom_hr, 'presence')):
            if name in module.__dict__:
                self.addCleanup(setattr, module, name, module.__dict__.pop(name))
        self.tpm = importlib.import_module('erpnext_drive_integrations.private_network.tpm')
        self.waiting = importlib.import_module('erpnext_drive_integrations.private_network.waiting')
        from erpnext_drive_integrations.custom_hr import app_settings
        self.settings = {'thinclient_waiting_minutes': 30, 'thinclient_tpm_self_approve': 'yes',
                         'thinclient_tpm_renew': 'yes', 'thinclient_key_days': 7}
        mock.patch.object(app_settings, 'value', lambda key: self.settings[key]).start()
        self.addCleanup(mock.patch.stopall)
        presence = types.ModuleType('erpnext_drive_integrations.custom_hr.presence')
        presence.guard = lambda action, *a, **k: None
        presence.in_request = lambda: True
        sys.modules['erpnext_drive_integrations.custom_hr.presence'] = presence
        custom_hr.presence = presence
        self.addCleanup(lambda: custom_hr.__dict__.get('presence') is presence and delattr(custom_hr, 'presence'))
        self.service_calls = []
        test = self

        class Service:
            def __init__(inner, config):
                pass

            def approve(inner, entry):
                test.service_calls.append(('approve', dict(entry)))
                return {'node_id': '23', 'name': entry['name'], 'until': '2027-01-23'}

            def renew(inner, machine_key, name):
                test.service_calls.append(('renew', machine_key, name))
                return {'node_id': '23', 'name': name, 'until': '2027-01-23'}

            def reject(inner, entry):
                pass
        mock.patch.object(self.tpm.rules, 'Service', Service).start()
        mock.patch.object(self.waiting, '_service', Service).start()
        for row in RELEASED:
            self.frappe.docs.setdefault('Thin Client Released Start', {})[row['version']] = types.SimpleNamespace(
                **row)
        self.fx = Fixture()
        self.frappe.conf['host_name'] = 'https://erp.example.com'
        marks = {}
        self.frappe.cache.set_value = lambda key, value, expires_in_sec=None: marks.__setitem__(key, value)
        self.frappe.cache.get_value = marks.get

    # the thin client's two calls, with the fixture's software TPM
    def proof(self, code=CODE, name=NAME, log=None, cmdline=CMDLINE, ek_cert=None, key=None, quoted=None, holds=True):
        f = self.fx
        self.frappe.session.user = 'Guest'
        asked = self.tpm.challenge(name=name, machine_key=MKEY, code=code, ek_cert=ek_cert, session_key=key,
                                   ek=base64.b64encode(f.tpm.tpm2b(f.tpm.ek)).decode(),
                                   ak=base64.b64encode(f.tpm.tpm2b(f.tpm.ak)).decode(),
                                   facts=json.dumps({'manufacturer': 'INTC', 'kind': 'firmware'}))
        secret = f.tpm.activate(base64.b64decode(asked['credential']))
        log = log or f.log
        events = P.parse_log(log)
        attest, signature = f.tpm.quote(P.nonce(secret, code, MKEY, name, key or '' if quoted is None else quoted),
                                        {p: P.replay(events, p) for p in P.QUOTED_PCRS})
        said = importlib.import_module('erpnext_drive_integrations.private_network.thinclient_keys').start_message('https://erp.example.com', asked['id'], MKEY, name, key or '')
        try:
            return self.tpm.prove(id=asked['id'], key_signature=self.HOLDERS[key].sign(said).hex() if holds and key in self.HOLDERS else None, secret=base64.b64encode(secret).decode(),
                                  quote=base64.b64encode(attest).decode(),
                                  signature=base64.b64encode(signature).decode(),
                                  log=base64.b64encode(log).decode(), cmdline=cmdline)
        finally:
            self.frappe.session.user = 'admin@example.com'

    def refused_proof(self, refusal, **kw):
        with self.assertRaises(Refused):
            self.proof(**kw)
        self.assertEqual(self.frappe.local.response.get('code'), refusal)
        self.frappe.local.response = {}

    def admin_approves(self, six):
        self.frappe.session.user = 'Guest'
        self.waiting.announce(CODE, MKEY, NAME, six)
        self.frappe.session.user = 'admin@example.com'
        entry = self.waiting.waiting_list()['waiting'][0]
        self.assertTrue(entry['code'].replace(' ', '').endswith(six), 'the page shows the TPM\'s six at the end')
        return self.waiting.approve(entry['id'], six)

    def subjects(self):
        return [row['subject'] for row in self.frappe.logs]

    def test_a_new_tpm_is_recorded_then_pinned_by_the_admins_approval_then_approves_itself(self):
        got = self.proof()
        six = P.tpm_code(self.fx.ek_area)
        self.assertEqual(got, {'ok': True, 'result': 'recorded', 'tpm': six})
        self.assertEqual(self.service_calls, [], 'a TPM nobody approved never approves itself')
        self.assertEqual(self.admin_approves(six)['node_id'], '23')
        record = self.frappe.docs['Thin Client TPM'][P.tpm_id(self.fx.ek_area)]
        self.assertEqual((record.node_name, record.state, record.tpm_code, record.approved_by),
                         (NAME, 'Approved', six, 'admin@example.com'))
        self.assertEqual((record.trust, record.trust_detail), ('Pinned by key', 'no_certificate'),
                         'condition (e): a TPM without a maker\'s certificate is pinned by its key')
        self.service_calls.clear()
        got = self.proof()   # the next start that needs an approval (an update, an expired stick, a reinstall)
        self.assertEqual(got['result'], 'approved')
        self.assertEqual(self.service_calls, [('approve', {'code': CODE, 'machine_key': MKEY, 'name': NAME})])
        got = self.proof(code='')   # a start with its saved node
        self.assertEqual(got['result'], 'renewed')
        self.assertEqual(self.service_calls[-1], ('renew', MKEY, NAME))
        self.assertEqual(self.subjects()[0], 'Thin client TPM proof: recorded: tc-a1b2c3')
        self.assertIn('Thin client TPM proof: approved: tc-a1b2c3', self.subjects())
        self.assertIn('Thin client TPM proof: renewed: tc-a1b2c3', self.subjects())

    def pinned(self):
        self.proof()
        self.admin_approves(P.tpm_code(self.fx.ek_area))
        self.service_calls.clear()
        return self.frappe.docs['Thin Client TPM'][P.tpm_id(self.fx.ek_area)]

    def test_the_admin_approving_without_the_tpms_six_pins_nothing(self):
        self.proof()
        self.frappe.session.user = 'Guest'
        self.waiting.announce(CODE, MKEY, NAME)   # a message without the six (as from a PC without a TPM)
        self.frappe.session.user = 'admin@example.com'
        entry = self.waiting.waiting_list()['waiting'][0]
        self.waiting.approve(entry['id'], CODE[-6:])
        self.assertEqual(self.frappe.docs.get('Thin Client TPM', {}), {})

    def test_a_start_that_is_not_ours_waits_for_the_admin(self):
        self.pinned()
        log = Fixture().log
        other = log.replace(P.cmdline_digest(CMDLINE), P.cmdline_digest(CMDLINE + ' x'))
        self.refused_proof('start_cmdline', log=other, cmdline=CMDLINE + ' x')
        self.assertEqual(self.service_calls, [])
        self.assertIn('Thin client TPM proof: start_cmdline: tc-a1b2c3', self.subjects())

    def test_a_blocked_tpm_or_another_name_waits_for_the_admin(self):
        record = self.pinned()
        self.refused_proof('tpm_other_name', name='tc-ffffff')
        record.state = 'Blocked'
        self.refused_proof('tpm_blocked')
        self.assertEqual(self.service_calls, [])

    # P394: the key a proven thin client signs its sessions with
    HOLDERS = {k.public_key().public_bytes_raw().hex(): k for k in (Ed25519PrivateKey.from_private_bytes(bytes([n]) * 32) for n in (1, 2))}
    A, B = HOLDERS

    def keys(self):
        return {k: (d.node_name, d.proof, str(d.valid_until)[:10]) for k, d in self.frappe.docs.get('Thin Client Key', {}).items()}

    def test_a_proven_start_brings_its_session_key(self):
        self.proof(key=self.A)
        self.assertEqual(self.keys(), {}, 'a TPM nobody approved brings none')
        self.admin_approves(P.tpm_code(self.fx.ek_area))
        self.proof(key=self.A)
        self.assertEqual(self.keys(), {self.A: (NAME, 'TPM', '2026-12-31')})
        self.proof(code='', key=self.B)
        self.assertEqual(self.keys(), {self.B: (NAME, 'TPM', '2026-12-31')}, 'the next start replaces it')
        self.settings['thinclient_key_days'] = 1
        self.proof(code='', key=self.B)
        self.assertEqual(self.keys()[self.B][2], '2026-12-25')
        self.tpm.forget(NAME)
        self.assertEqual(self.keys(), {}, 'removed or expired by the administrator')

    def test_an_older_image_proves_itself_as_before(self):
        self.pinned()
        self.assertEqual(self.proof()['result'], 'approved')
        self.assertEqual(self.keys(), {})
        self.proof(key='not a key', quoted='')
        self.assertEqual(self.keys(), {}, 'and what is no key is none, not a failure')

    def test_a_key_put_in_on_the_way_is_not_kept(self):
        self.pinned()
        self.refused_proof('quote_nonce', key=self.A, quoted=self.B)
        self.refused_proof('quote_nonce', key=self.A, quoted='')
        self.assertEqual(self.keys(), {})

    def test_a_start_or_a_name_that_is_not_the_approved_one_brings_none(self):
        self.pinned()
        log = self.fx.log.replace(P.cmdline_digest(CMDLINE), P.cmdline_digest(CMDLINE + ' x'))
        self.refused_proof('start_cmdline', log=log, cmdline=CMDLINE + ' x', key=self.A)
        self.refused_proof('tpm_other_name', name='tc-ffffff', key=self.A)
        self.assertEqual(self.keys(), {})

    def test_without_a_tpm_the_key_of_the_approved_request(self):
        def approve(*messages):
            self.frappe.docs.pop('Thin Client Key', None)
            self.frappe.cache.data.clear()
            self.frappe.session.user = 'Guest'
            for tpm, key in messages:
                self.waiting.announce(CODE, MKEY, NAME, tpm, None, key)
            self.frappe.session.user = 'admin@example.com'
            entry = self.waiting.waiting_list()['waiting'][0]
            self.waiting.approve(entry['id'], (messages[-1][0] or CODE)[-6:])
            return self.keys()
        self.assertEqual(approve((None, self.A), (None, self.A)), {self.A: (NAME, 'Approval', '2027-01-24')}, 'its last day too')
        self.assertEqual(approve((None, self.A), (None, self.B)), {}, 'two different ones: none')
        self.assertEqual(approve((None, None), (None, self.A)), {}, 'someone added one')
        self.assertEqual(approve((None, None)), {}, 'an older image')
        self.assertEqual(approve(('ABCDEF', None), ('ABCDEF', self.A)), {}, 'and with a TPM no less strictly')

    def bad(self):
        return {'log': self.fx.log.replace(P.cmdline_digest(CMDLINE), P.cmdline_digest(CMDLINE + ' x')), 'cmdline': CMDLINE + ' x'}

    def approved_with(self, key):
        six = P.tpm_code(self.fx.ek_area)
        self.frappe.session.user = 'Guest'
        self.waiting.announce(CODE, MKEY, NAME, six, None, key)
        self.frappe.session.user = 'admin@example.com'
        self.waiting.approve(self.waiting.waiting_list()['waiting'][0]['id'], six)

    def test_a_tpm_that_failed_works_by_the_administrators_code(self):
        self.pinned()
        self.proof(key=self.B)
        bad = {'log': self.fx.log.replace(P.cmdline_digest(CMDLINE), P.cmdline_digest(CMDLINE + ' x')), 'cmdline': CMDLINE + ' x'}
        self.refused_proof('start_cmdline', key=self.A, **bad)      # the next start is not one of ours
        self.assertNotIn(self.A, self.keys(), 'the failure alone gives nothing')
        self.assertIn('Thin client TPM proof: start_cmdline: tc-a1b2c3', self.subjects(), 'what the administrator can read')
        self.approved_with(self.A)
        self.assertEqual(self.keys(), {self.A: (NAME, 'Approval', '2027-01-24')}, 'Approval, never TPM')
        self.refused_proof('start_cmdline', key=self.A, **bad)
        self.assertIn(self.A, self.keys(), 'the same failure again, every few hours, is no news')
        self.proof(code='', key=self.A)
        self.assertEqual(self.keys(), {self.A: (NAME, 'TPM', '2026-12-31')}, 'a good proof replaces it')
        self.refused_proof('start_cmdline', key=self.A, **bad)
        self.assertEqual(self.keys()[self.A][1], 'TPM', 'what this start proved stays for its days')

    def test_an_approval_from_before_the_failure_does_not_count(self):
        self.pinned()
        bad = {'log': self.fx.log.replace(P.cmdline_digest(CMDLINE), P.cmdline_digest(CMDLINE + ' x')), 'cmdline': CMDLINE + ' x'}
        self.approved_with(self.A)
        self.refused_proof('start_cmdline', key=self.B, **bad)
        self.assertIn(self.A, self.keys(), 'another key\'s failure ends nothing')
        self.refused_proof('start_cmdline', key=self.A, **bad)
        self.assertEqual(self.keys(), {})
        self.approved_with(self.A)
        self.refused_proof('start_cmdline', key=self.A, **bad)
        self.assertIn(self.A, self.keys(), 'approved after it')

    def test_a_desk_enrols_by_itself(self):
        """These checks fail if a desk is not listed, if approving a PC approves a desk or the other way round, or if a
        key outlives its removal or its PC's."""
        desk, other = NAME + '-d1', NAME + '-d2'
        self.frappe.session.user = 'Guest'
        for n, (name, key) in enumerate(((NAME, self.A), (desk, self.B), (other, 'c3' * 32))):
            self.waiting.announce(CODE[:-1] + 'xyz'[n], MKEY[:-1] + str(n), name, None, None, key)
        for bad in (lambda: self.waiting.announce(CODE, MKEY, desk, 'ABCDEF'), lambda: self.proof(name=desk),
                    lambda: self.waiting.announce(CODE, MKEY, 'office-d2')):
            self.frappe.session.user = 'Guest'
            with self.assertRaises(Refused):
                bad()
            self.assertEqual(self.frappe.local.response.get('code'), 'not_a_thin_client')
        self.frappe.session.user = 'admin@example.com'

        def approve(name):
            entry = next(e for e in self.waiting.waiting_list()['waiting'] if e['name'] == name)
            self.waiting.approve(entry['id'], entry['code'].replace(' ', '')[-6:])
        self.assertEqual(sorted(e['name'] for e in self.waiting.waiting_list()['waiting']), [NAME, desk, other])
        approve(NAME)
        self.assertEqual([k[0] for k in self.keys().values()], [NAME], 'the PC alone')
        self.assertEqual(len(self.waiting.waiting_list()['waiting']), 2, 'its desks still wait')
        approve(desk)
        approve(other)
        self.assertEqual({k: v[:2] for k, v in self.keys().items()},
                         {self.A: (NAME, 'Approval'), self.B: (desk, 'Approval'), 'c3' * 32: (other, 'Approval')})
        self.tpm.forget(desk)
        self.assertEqual(sorted(k[0] for k in self.keys().values()), [NAME, other], 'a desk goes alone')
        self.tpm.forget(NAME)
        self.assertEqual(self.keys(), {}, 'a PC takes its desks along')

    def test_a_guest_who_knows_the_key_ends_no_approval(self):
        self.pinned()
        self.approved_with(self.A)
        self.refused_proof('start_cmdline', key=self.A, holds=False, **self.bad())
        self.assertIn(self.A, self.keys(), 'the public half is no secret: only its holder speaks for it')
        doc = self.frappe.docs['Thin Client Key'][self.A]
        for field, other in (('machine_key', 'ff' * 16), ('node_name', 'tc-ffffff')):
            mine, _ = getattr(doc, field), setattr(doc, field, other)
            self.refused_proof('start_cmdline', key=self.A, **self.bad())
            self.assertIn(self.A, self.frappe.docs['Thin Client Key'], 'another thin client\'s record')
            setattr(doc, field, mine)
        self.refused_proof('start_cmdline', key=self.A, **self.bad())
        self.assertEqual(self.keys(), {})

    def test_the_owners_switches(self):
        self.pinned()
        self.settings['thinclient_tpm_self_approve'] = 'no'
        self.assertEqual(self.proof()['result'], 'recorded')
        self.settings['thinclient_tpm_renew'] = 'no'
        self.refused_proof('renew_off', code='')
        self.assertEqual(self.service_calls, [])
        from erpnext_drive_integrations.custom_hr import app_settings as a
        for key in ('thinclient_tpm_self_approve', 'thinclient_tpm_renew'):
            setting = a.BY_KEY[key]
            self.assertEqual((setting.default, setting.kind, setting.owner_only, setting.phone),
                             ('yes', 'yes_no', True, False), key)

    def test_a_removed_or_expired_thin_client_does_not_approve_itself_back(self):
        self.pinned()
        self.tpm.forget(NAME)
        self.assertEqual(self.frappe.docs['Thin Client TPM'], {})
        self.assertEqual(self.proof()['result'], 'recorded')
        source = (ROOT / 'erpnext_drive_integrations/private_network/api.py').read_text(encoding='utf-8')
        self.assertEqual(source.count('tpm.forget(names[node_id])'), 2, 'remove and expire on the Devices page')

    def test_a_challenge_is_used_once(self):
        f = self.fx
        self.frappe.session.user = 'Guest'
        asked = self.tpm.challenge(name=NAME, machine_key=MKEY, code=CODE,
                                   ek=base64.b64encode(f.tpm.tpm2b(f.tpm.ek)).decode(),
                                   ak=base64.b64encode(f.tpm.tpm2b(f.tpm.ak)).decode())
        secret = base64.b64encode(f.tpm.activate(base64.b64decode(asked['credential']))).decode()
        for _ in range(2):
            with self.assertRaises(Refused):
                self.tpm.prove(id=asked['id'], secret=secret, quote='AA==', signature='AA==', log='AA==', cmdline='')
        self.assertEqual(self.frappe.local.response.get('code'), 'challenge_unknown', 'the second time: unknown')

    def test_a_key_that_cannot_attest_is_refused_at_the_challenge(self):
        f = self.fx
        self.frappe.session.user = 'Guest'
        with self.assertRaises(Refused):
            self.tpm.challenge(name=NAME, machine_key=MKEY, code=CODE,
                               ek=base64.b64encode(f.tpm.tpm2b(f.tpm.ak)).decode(),
                               ak=base64.b64encode(f.tpm.tpm2b(f.tpm.ak)).decode())
        self.assertEqual(self.frappe.local.response.get('code'), 'ek_not_standard')

    def test_released_starts_are_registered_by_the_admin_only(self):
        start = dict(RELEASED[0], version='20261231-abcdef0', cmdline='boot=live components quiet panic=10')
        self.frappe.session.user = 'admin@example.com'
        self.assertEqual(self.tpm.register_released_start(json.dumps(start))['version'], '20261231-abcdef0')
        self.assertEqual(self.frappe.docs['Thin Client Released Start']['20261231-abcdef0'].cmdline,
                         'boot=live components quiet')
        self.frappe.roles = []
        with self.assertRaises(Refused):
            self.tpm.register_released_start(json.dumps(start))

    def test_a_tpm_with_its_makers_certificate_is_recorded_as_such(self):
        from test_thinclient_tpm_makers import TestMaker, certificate, name
        from erpnext_drive_integrations.private_network import tpm_makers
        maker = TestMaker()
        cert = certificate(name('TPM EK'), name('Test TPM EK CA'), self.fx.tpm.ek_key.public_key(), maker.inter_key,
                           False)
        with mock.patch.object(tpm_makers, 'shipped', return_value=maker.store()):
            self.proof(ek_cert=base64.b64encode(cert).decode())
            self.admin_approves(P.tpm_code(self.fx.ek_area))
        record = self.frappe.docs['Thin Client TPM'][P.tpm_id(self.fx.ek_area)]
        self.assertEqual((record.trust, record.trust_detail, record.ek_certificate),
                         ('Maker certificate', 'Test maker', 1))
        with mock.patch.object(tpm_makers, 'check', side_effect=RuntimeError('boom')):
            self.assertEqual(self.tpm._trust({'ek': '', 'ek_cert': ''})['trust'], 'Pinned by key')
        self.assertEqual(self.tpm.trust_counts(), {'Maker certificate': 1})
        sent = []
        alerts = types.SimpleNamespace(enabled=lambda: True, validate=lambda row: row,
                                       upsert=lambda source, row: sent.append(row))
        import erpnext_drive_integrations.admin_alerts as package
        with mock.patch.dict(sys.modules, {'erpnext_drive_integrations.admin_alerts.api': alerts}), \
                mock.patch.object(package, 'api', alerts, create=True):
            self.tpm.weekly_line()
        self.assertIn('Approved TPMs: 1 by maker certificate, 0 pinned by key.', sent[0]['detail'])

    def test_the_weekly_line_counts_by_result(self):
        self.assertEqual(self.tpm.weekly_counts(['Thin client TPM proof: approved: a', 'Thin client TPM proof: '
                                                 'approved: b', 'Thin client TPM proof: start_kernel: c', 'Other']),
                         {'approved': 2, 'start_kernel': 1})


if __name__ == '__main__':
    unittest.main()
