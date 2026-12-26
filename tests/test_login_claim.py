"""P198: the sign-in service's claim `unformat_login` (integrations/authentik/login-claim/login_claim.py).

The login events here are made as authentik 2026.8.7 makes them (events/signals.py and events/utils.py, read 25 December
2026): a device is {app, model_name, pk, name}. The rule is the text authentik itself would run; authentik is a stand-in,
so this proves the rule and the tool, not authentik. These checks fail if a code, a remembered step, a password, a
recovery or another person's login gave the claim; if a name or an attribute could; or if the tool installed beside a
mapping that could give the same claim, on another instance, or did not go back. Written with AI assistance (Claude).
"""
import contextlib
import copy
import hashlib
import importlib.util
import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'integrations/authentik/login-claim/login_claim.py'
spec = importlib.util.spec_from_file_location('login_claim', SCRIPT)
lc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lc)

FLOW = 'cloud-passkey-login'
BASE = 'https://sso.example.com'
PROFILE = {'expect_base_url': BASE, 'providers': ['ERP'], 'login_flows': [FLOW]}


def device(pk=7, kind='webauthn', name='My phone'):
    return {'app': f'authentik_stages_authenticator_{kind}', 'model_name': f'{kind}device', 'pk': pk, 'name': name}


def event(flow=FLOW, user=5, action='login', **context):
    base = {'auth_method': 'auth_mfa', 'auth_method_args': {'mfa_devices': [device()], 'known_device': False},
            'http_request': {'path': f'/api/v3/flows/executor/{flow}/', 'method': 'POST', 'args': {}, 'user_agent': 'x'}}
    base.update(context)
    return types.SimpleNamespace(action=action, user={'pk': user, 'username': 'a', 'email': 'a@example.net'},
                                 context={k: v for k, v in base.items() if v is not None})


class Rows(list):
    """A few of Django's query calls over plain objects."""

    def filter(self, **want):
        def fits(row):
            for key, value in want.items():
                if key == 'property_mappings__name':
                    ok = any(m.name == value for m in row.property_mappings)
                elif key == 'provider':
                    ok = row in value.property_mappings
                elif key == 'name__in':
                    ok = row.name in value
                else:
                    ok = getattr(row, key) == value
                if not ok:
                    return False
            return True
        return Rows(r for r in self if fits(r))

    def exists(self):
        return bool(self)

    def first(self):
        return self[0] if self else None

    def update_or_create(self, name, defaults):
        row = self.filter(name=name).first()
        if row is None:
            row = types.SimpleNamespace(name=name, delete=lambda: self.remove(row))
            self.append(row)
        vars(row).update(defaults)
        return row, True


class Mappings(list):
    def add(self, row):
        if row not in self:
            self.append(row)

    def remove(self, row):
        if row in self:
            super().remove(row)


class Authentik(unittest.TestCase):
    def setUp(self):
        self.keys = Rows([types.SimpleNamespace(pk=7, user=None, confirmed=True)])
        self.event = event()
        mapping = lambda name, text, scope='profile': types.SimpleNamespace(name=name, expression=text, scope_name=scope, description='')
        self.mappings = Rows([mapping('openid', '# scope\nreturn {}', 'openid'),
                              mapping('verified', 'return {"email_verified": request.user.attributes.get("mail") == request.user.email}')])
        make = lambda pk, name: types.SimpleNamespace(pk=pk, name=name, include_claims_in_id_token=True,
                                                      property_mappings=Mappings(self.mappings[:2]))
        self.providers = Rows([make(1, 'ERP'), make(2, 'Mail')])
        self.flows = Rows([types.SimpleNamespace(slug=FLOW, designation='authentication'),
                           types.SimpleNamespace(slug='recovery', designation='enrollment')])
        with_rows = lambda **models: {k: types.SimpleNamespace(objects=v) for k, v in models.items()}
        put = {'authentik.events.signals': {'get_login_event': lambda session: self.event if session else None},
               'authentik.stages.authenticator_webauthn.models': with_rows(WebAuthnDevice=self.keys),
               'authentik.flows.models': with_rows(Flow=self.flows),
               'authentik.providers.oauth2.models': with_rows(OAuth2Provider=self.providers, ScopeMapping=self.mappings),
               'django.db': {'transaction': types.SimpleNamespace(atomic=contextlib.nullcontext)}}
        for name in list(put):
            for part in range(1, name.count('.') + 1):
                put.setdefault('.'.join(name.split('.')[:part]), {'__path__': []})
        modules = {}
        for name, values in put.items():
            modules[name] = types.ModuleType(name)
            vars(modules[name]).update(values)
        patch = mock.patch.dict(sys.modules, modules)
        patch.start()
        self.addCleanup(patch.stop)
        env = mock.patch.dict(os.environ, {'AUTHENTIK_WEB__BASE_URL': BASE + '/'})
        env.start()
        self.addCleanup(env.stop)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.receipt = str(Path(folder.name) / 'receipt.json')

    def claim(self, event=None, user=5, session=True, text=None):
        """The installed text, run as authentik runs a mapping: inside a function, with the token as its context."""
        person = types.SimpleNamespace(pk=user, attributes={'unformat_login': 'passkey'}, name='unformat_login')
        for key in self.keys:
            key.user = person
        self.event = event
        token = types.SimpleNamespace(session=session, user=person)
        code = 'def handler(token, request, provider, user):\n' + ''.join(
            '    ' + line for line in (text or lc.expression([FLOW])).splitlines(True)) + '\nresult = handler(token, None, None, None)'
        space = {'token': token}
        exec(compile(code, 'mapping', 'exec'), space)
        return space['result']


class TheRule(Authentik):
    YES = {'unformat_login': 'passkey'}

    def test_a_passkey(self):
        self.assertEqual(self.claim(event()), self.YES, 'after a user name: amr says only mfa')
        alone = {'mfa_devices': [device()], 'device': device(), 'device_type': {'app': 'x', 'pk': 1}, 'known_device': True}
        self.assertEqual(self.claim(event(auth_method='auth_webauthn_pwl', auth_method_args=alone)), self.YES)
        named = {'device': device(), 'device_type': None}
        self.assertEqual(self.claim(event(auth_method='auth_webauthn_pwl', auth_method_args=named)), self.YES)
        theirs = {'mfa_devices': [device()], 'unformat_device': 'qr', 'unformat_device_pks': [7]}
        self.assertEqual(self.claim(event(auth_method_args=theirs)), self.YES, 'beside P173')

    def test_anything_else_gives_nothing(self):
        args = lambda *devices, **more: {'auth_method_args': dict(more, mfa_devices=list(devices))}
        for why, found in {
            'a code': event(**args(device(kind='totp'))), 'a static token': event(**args(device(kind='static'))),
            'SMS': event(**args(device(kind='sms'))), 'mail': event(**args(device(kind='email'))),
            'Duo': event(**args(device(kind='duo'))),
            'a code named like a passkey': event(**args(device(kind='totp', name='webauthndevice'))),
            'a passkey and a code': event(**args(device(), device(kind='static'))),
            'two passkeys': event(**args(device(), device(8))),
            'a password': event(auth_method='password', auth_method_args={'known_device': True}),
            'a password, then a passkey': event(auth_method='password'),
            'a remembered step': event(auth_method=None, auth_method_args=None),
            'a remembered step after a password': event(auth_method='password', auth_method_args={'known_device': True}),
            'no device': event(**args()), 'a recovery link': event(auth_method=None, auth_method_args=None, http_request={'path': '/recovery/use-token/x/'}),
            'a recovery flow that ends with a new passkey': event(flow='cloud-passkey-recovery-invitation'),
            'a flow named in the address only': event(http_request={'path': '/api/v3/flows/executor/other/', 'args': {'next': f'/api/v3/flows/executor/{FLOW}/'}}),
            'no address': event(http_request=None), 'a smart card': event(**args(device(), certificate={'x': 1})),
            'mtls': event(auth_method='mtls'), 'a token': event(auth_method='token'), 'another source': event(source={'pk': 1}),
            'an outpost': event(outpost={'pk': 1}), 'a switch of user': event(is_user_switch=True),
            'another action': event(action='user_write'), 'another person': event(user=6), 'no event': None,
            'odd forms': event(auth_method_args='x'), 'odd devices': event(auth_method_args={'mfa_devices': 'webauthndevice'}),
            'no pk': event(**args(dict(device(), pk=None))),
        }.items():
            self.assertEqual(self.claim(found), {}, why)
        self.assertEqual(self.claim(event(), session=None), {}, 'a token without a sign-in session')
        self.keys[0].confirmed = False
        self.assertEqual(self.claim(event()), {}, 'an unfinished key')
        self.keys.clear()
        self.assertEqual(self.claim(event()), {}, 'a key removed since')

    def test_an_error_gives_nothing_and_never_breaks_the_token(self):
        sys.modules['authentik.events.signals'].get_login_event = lambda session: 1 / 0
        self.assertEqual(self.claim(event()), {})

    def test_the_erps_own_words(self):
        code = (ROOT / 'erpnext_drive_integrations/portal/sso.py').read_text(encoding='utf-8')
        self.assertIn(f'LOGIN_CLAIM = "{lc.CLAIM}"', code)
        self.assertIn('"passkey" if (claims or {}).get(LOGIN_CLAIM) == "passkey" else None', code)


class WhichSession(Authentik):
    GATE, UUID = '10.0.1.250', 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa'

    def got(self, address, gates=('10.0.1.250',), uuid=UUID, **over):
        found = event(**over)
        found.client_ip = address
        return self.claim(found, session=types.SimpleNamespace(uuid=uuid), text=lc.expression([FLOW], gates))

    def test_the_session_and_the_gate(self):
        name, passkey = {'unformat_session': self.UUID}, {'unformat_login': 'passkey'}
        self.assertEqual(self.got(self.GATE), {**name, 'unformat_gate': True, **passkey})
        self.assertEqual(self.got(self.GATE, auth_method='password'), {**name, 'unformat_gate': True}, 'each on its own')
        for address, more in (('10.0.1.25', {}), ('203.0.113.7', {}), (None, {}), (self.GATE, {'gates': ()}), (self.GATE, {'user': 6}),
                              (self.GATE, {'action': 'user_write'})):
            self.assertNotIn('unformat_gate', self.got(address, **more), (address, more))
            self.assertEqual(self.got(address, **more)['unformat_session'], self.UUID)

    def test_the_windows_clients_gate_is_another_one(self):
        found = event()
        for address, claim in ((self.GATE, 'unformat_gate'), ('10.0.1.251', 'unformat_desktop_gate'), ('10.0.1.252', None)):
            found.client_ip = address
            got = self.claim(found, session=types.SimpleNamespace(uuid=self.UUID), text=lc.expression([FLOW], [self.GATE], ['10.0.1.251']))
            self.assertEqual({k for k in got if 'gate' in k}, {claim} - {None})
        with self.assertRaises(ValueError):
            lc.checked(dict(PROFILE, gate_addresses=[self.GATE], desktop_gate_addresses=[self.GATE]))

    def test_the_erps_own_words(self):
        for file, line in (('sso', 'SESSION_CLAIM = "unformat_session"'), ('browser_block', "GATE_CLAIM, DESKTOP_GATE_CLAIM = 'unformat_gate', 'unformat_desktop_gate'")):
            self.assertIn(line, (ROOT / f'erpnext_drive_integrations/portal/{file}.py').read_text(encoding='utf-8'))

    def test_no_other_mapping_and_no_network_as_a_gate(self):
        for claim in lc.CLAIMS:
            self.assertEqual(len(lc.conflicts([('other', f'return {{"{claim}": True}}')])), 1)
        for bad in (['10.0.1.0/24'], ['gate'], 7, [None]):
            with self.assertRaises(ValueError):
                lc.checked(dict(PROFILE, gate_addresses=bad))


class TheTool(Authentik):
    def test_there_and_back(self):
        before = copy.deepcopy([(p.name, [m.name for m in p.property_mappings]) for p in self.providers])
        self.assertEqual(lc.plan(PROFILE), ['make the scope mapping unformat-login-claim', "give it to 'ERP'"])
        self.assertEqual(len(self.mappings), 2, 'plan changes nothing')
        lc.apply(PROFILE, self.receipt)
        self.assertEqual(lc.check(PROFILE), [])
        self.assertEqual([p.name for p in self.providers if any(m.name == lc.MAPPING for m in p.property_mappings)], ['ERP'])
        self.assertEqual(self.claim(event(), text=self.mappings[-1].expression), {'unformat_login': 'passkey'})
        self.mappings[-1].expression += '# changed by hand'
        self.assertEqual(lc.check(PROFILE), ['renew the scope mapping unformat-login-claim'])
        self.providers[1].property_mappings.add(self.mappings[-1])
        self.assertIn('take it from providers the profile does not name', lc.check(PROFILE))
        lc.apply(PROFILE, self.receipt)
        self.assertEqual(lc.check(PROFILE), [])
        self.assertIsNone(json.loads(Path(self.receipt).read_text())['before']['mapping'], 'a rerun keeps the first before-state')
        lc.rollback(self.receipt)
        self.assertEqual([(p.name, [m.name for m in p.property_mappings]) for p in self.providers], before)
        self.assertEqual(len(self.mappings), 2)

    def test_back_to_an_earlier_one(self):
        lc.apply(PROFILE, self.receipt)
        old = self.mappings[-1].expression = 'return {}  # earlier'
        lc.apply(PROFILE, self.receipt + '2')
        lc.rollback(self.receipt + '2')
        self.assertEqual(self.mappings[-1].expression, old)
        self.assertIn(self.mappings[-1], self.providers[0].property_mappings)

    def test_it_stops_before_anything_changes(self):
        def stops(says, profile=PROFILE):
            with self.assertRaises(ValueError) as why:
                lc.apply(profile, self.receipt)
            self.assertIn(says, str(why.exception))
            self.assertFalse(Path(self.receipt).exists())
            self.assertEqual(self.mappings.filter(name=lc.MAPPING), [])
        stops('not the one the profile names', dict(PROFILE, expect_base_url='https://other.example.com'))
        stops('no OAuth2 provider', dict(PROFILE, providers=['Nobody']))
        stops('is not a sign-in flow', dict(PROFILE, login_flows=[FLOW, 'recovery']))
        for key in ('providers', 'login_flows', 'expect_base_url'):
            stops(key, dict(PROFILE, **{key: []}))
        stops('login_flows', dict(PROFILE, login_flows=["x', 'y"]))
        self.providers[0].include_claims_in_id_token = False
        stops('does not put claims')

    def test_another_mapping_that_could_give_the_claim(self):
        ours = self.mappings[1]
        for text in ('return {"unformat_login": "passkey"}', 'return request.user.attributes', 'return {**request.user.attributes}',
                     'return request.user.group_attributes(request)', 'x = {}\nx.update(request.user.attributes)\nreturn x',
                     'a = request.user.attributes\nreturn a'):
            ours.expression = text
            with self.assertRaises(ValueError) as why:
                lc.check(PROFILE)
            self.assertIn('verified', str(why.exception))
        sha = hashlib.sha256(ours.expression.encode()).hexdigest()
        self.assertIn(sha, str(why.exception))
        self.assertTrue(lc.plan(dict(PROFILE, reviewed_mappings={'verified': sha})))
        ours.expression = 'return {"unformat_login": "passkey"}'
        sha = hashlib.sha256(ours.expression.encode()).hexdigest()
        with self.assertRaises(ValueError):
            lc.plan(dict(PROFILE, reviewed_mappings={'verified': sha}))     # one that names it never passes

    def test_the_erp_provider_we_ship_has_no_conflict(self):
        entries = []

        def walk(node):
            if isinstance(node, dict):
                if 'model' in node:
                    entries.append(node)
                node = list(node.values())
            if isinstance(node, list):
                for item in node:
                    walk(item)
        walk(json.loads((ROOT / 'integrations/authentik/configuration.json').read_text(encoding='utf-8')))
        by_id = {e.get('id'): e for e in entries}
        provider = next(e for e in entries if e['model'].endswith('oauth2provider') and e['identifiers']['name'] == 'Workspace ERPNext')
        found = [by_id[m['$ref']] for m in provider['attrs']['property_mappings']]
        self.assertEqual(len(found), 4)
        self.assertEqual(lc.conflicts([(m['identifiers']['name'], m['attrs']['expression']) for m in found]), [])
        self.assertNotIn('unformat_device', lc.expression([FLOW]), 'P173 would take it for a second writer of its claim')


if __name__ == '__main__':
    unittest.main()
