"""P414: outside readers at the sign-in service (integrations/authentik/outside-reader), with stand-ins for authentik.

The flows are walked step by step as authentik does it, with the real texts of our policies and of the ordinary flow's own key check. These checks
fail if a laptop's own key opens anything for anybody but an outside reader; if a link works twice, after its end, or beside a newer one; if a
second key counts; if a lost laptop gets a new link without the administrator's yes, or keeps its old key; if an outside reader gets in before the
first or after the last day, stays longer than a session may last, or opens another application than the ERP; if an ordinary account comes into the
group by any call of ours, or an outside reader who became one of the staff keeps anything; if anybody but the ERP with its signature is
heard, or a copied call works again; or if the way back leaves somebody in. `test_native.py` in that folder asks a real authentik. Written with AI
assistance (Claude).
"""
import base64
import datetime
import json
import re
import sys
import time
import types
import unittest
from importlib import util
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_browser_block_signin as signin  # noqa: E402

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / 'integrations/authentik/outside-reader'


def load(name, path):
    spec = util.spec_from_file_location(name, path)
    module = util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


tool, claims = load('outside_reader', FOLDER / 'outside_reader.py'), load('login_claim', ROOT / 'integrations/authentik/login-claim/login_claim.py')
CODES = {text: code for code, text in tool.TEXTS.items()}      # the tests name the code of what a person reads
LISTS = json.loads((ROOT / 'integrations/authentik/passkey-providers.json').read_text(encoding='utf-8'))
HELLO = '08987058-cadc-4b81-b6e1-30de50dcbe96'
APPLE, GOOGLE = 'fbfc3007-154e-4ecc-8c0b-6e020557d7bd', 'ea9b8d66-4d01-1d21-3ce4-b6b48cb575d4'
KEY = Ed25519PrivateKey.from_private_bytes(b'\x05' * 32)
PUBLIC = base64.b64encode(KEY.public_key().public_bytes_raw()).decode()
PROFILE = {'expect_base_url': signin.BASE, 'site': 'erp.example.com', 'public_key': PUBLIC, 'caller_group': 'Issuers', 'staff_groups': ['Workspace Users'],
           'other_groups': ['Apple exception'], 'erp_clients': ['erp', 'gateway'], 'applications': ['erpnext'], 'signin_flow': 'ordinary',
           'gate_addresses': [signin.THIN, signin.DESKTOP]}
MEENA, CASE, DAY = 'meena@auditfirm.example', 'CASE-1', 86400


class Rows(signin.Rows):
    def _fits(self, row, key, want):
        *path, last = key.split('__')
        if last == 'iexact':
            return str(getattr(row, path[0], '')).lower() == want.lower()
        if path[:1] in (['groups'], ['property_mappings']):
            return any(each.name == want for each in getattr(row, path[0], ()))
        return super()._fits(row, key, want)

    def filter(self, **want):
        return Rows([r for r in self if all(self._fits(r, k, v) for k, v in want.items())], self.table)

    def exclude(self, **want):
        return Rows([r for r in self if not all(self._fits(r, k, v) for k, v in want.items())], self.table)

    def all(self):
        return Rows(self, self.table)

    def order_by(self, key):
        return Rows(super().order_by(key), self.table)

    def add(self, row):
        if row not in self:
            list.append(self, row)

    def set(self, rows):
        self[:] = rows

    def remove(self, row):
        if row in self:
            list.remove(self, row)


class Link(signin.Row):
    pass


class Authentik(signin.Authentik):
    held, going = None, '/application/o/authorize/?client_id=erp'       # whose login this browser still holds, and where the sign-in goes back to

    def setUp(self):
        super().setUp()
        self.now, t = [int(time.time())], self.t
        for name, rows in vars(t).items():      # the same tables with the few calls more that this tool makes
            rows.__class__ = Rows
        t.Device_, t.Kind, t.Link, t.Token, t.Mapping = Rows(confirmed=True), Rows(), Rows(), Rows(), Rows(description='')
        for name in ('Make', 'Use', 'Lead', 'Linking'):
            setattr(t, name, Rows())
        t.Flow.defaults.update(authentication='none')
        t.Group.defaults.update(parents=Rows())
        t.PolicyBinding.defaults.update(group=None, policy=None)
        t.Application.defaults.update(backchannel_providers=Rows())
        t.OAuth.defaults.update(property_mappings=None)
        manager = lambda rows: types.SimpleNamespace(objects=rows)
        case = self

        class WebAuthnDevice(signin.Row):
            objects = t.Device_

        self.device_class = WebAuthnDevice
        real = signin.Rows.create

        def created(rows, **values):
            row = real(rows, **values)
            if rows.table is t.Device_:
                row.__class__ = WebAuthnDevice
            if rows.table is t.User:
                row.__dict__.setdefault('groups', Rows())
                row.__dict__.update(is_superuser=False, is_authenticated=True, all_groups=lambda: row.groups, set_unusable_password=lambda: None)
            if rows.table in (t.Make, t.Use):
                row.device_type_restrictions = row.webauthn_allowed_device_types = Rows()
            if rows.table is t.OAuth:
                row.property_mappings = Rows()
            return row
        patch = mock.patch.object(Rows, 'create', created)
        patch.start()
        self.addCleanup(patch.stop)
        for row in t.OAuth:
            row.property_mappings = Rows()
        for user in t.User:
            user.groups = Rows(user.groups)
            user.all_groups = lambda user=user: user.groups
            user.email = user.username + '@example.com'
        for group in t.Group:
            group.parents = Rows()
        t.User.gone.append(lambda gone: [d.delete() for d in list(t.Device_) if d.user is gone])        # the database does this
        t.Flow.gone.append(lambda gone: [r.delete() for r in list(t.Bound) if r.target is gone])
        for table in (t.Deny, t.Make, t.Use, t.Lead, t.Linking, t.Login):
            table.gone.append(lambda gone: [r.delete() for r in list(t.Bound) if r.stage is gone])
        t.Mapping.gone.append(lambda gone: [r.property_mappings.remove(gone) for r in t.OAuth])
        for aaguid in {p['aaguid'] for key in ('providers', 'outside_readers', 'outside_readers_phones') for p in LISTS[key]}:
            t.Kind.create(aaguid=aaguid)
        group_class = type('GroupRow', (signin.Row,), {'is_member': lambda self, user: self in user.all_groups()})
        put = {
            'authentik.core.models': dict(Token=manager(t.Token), TokenIntents=types.SimpleNamespace()),
            'authentik.stages.authenticator': dict(devices_for_user=lambda user, confirmed=True: list(t.Device_.filter(user=user))),
            'authentik.stages.authenticator_webauthn.models': dict(WebAuthnDevice=WebAuthnDevice, WebAuthnDeviceType=manager(t.Kind), AuthenticatorWebAuthnStage=manager(t.Make)),
            'authentik.stages.authenticator_validate.models': dict(AuthenticatorValidateStage=manager(t.Use)),
            'authentik.stages.identification.models': dict(IdentificationStage=manager(t.Other)),
            'authentik.stages.invitation.models': dict(Invitation=manager(t.Link), InvitationStage=manager(t.Linking)),
            'authentik.stages.redirect.models': dict(RedirectStage=manager(t.Lead)),
            'authentik.providers.oauth2.models': dict(ScopeMapping=manager(t.Mapping)),
            'authentik.flows.views.executor': dict(SESSION_KEY_GET='get', SESSION_KEY_HISTORY='history', SESSION_KEY_PLAN='plan'),
            'authentik.core.middleware': dict(SESSION_KEY_IMPERSONATE_USER='acts'),
            'authentik.providers.oauth2.views.authorize': dict(SESSION_KEY_LAST_LOGIN_UID='last'),
            'django.contrib.auth.models': dict(AnonymousUser=lambda: types.SimpleNamespace(is_authenticated=False, is_anonymous=True, pk=None)),
            'django.utils.timezone': dict(now=lambda: datetime.datetime.fromtimestamp(self.now[0], datetime.timezone.utc)),
        }
        added = {}
        for name, values in put.items():
            for part in range(1, name.count('.') + 1):
                parent = '.'.join(name.split('.')[:part])
                if parent not in self.modules and parent not in added:
                    added[parent] = types.ModuleType(parent)
                    added[parent].__path__ = []
            module = self.modules.get(name) or added.setdefault(name, types.ModuleType(name))
            module.__path__ = []
            vars(module).update(values)
        logout = mock.patch.dict(sys.modules, added)
        logout.start()
        self.addCleanup(logout.stop)
        clock = mock.patch.object(time, 'time', side_effect=lambda: self.now[0])
        clock.start()
        self.addCleanup(clock.stop)
        self.group_class = group_class
        self.workspace, self.apple = (t.Group.create(name=name, is_superuser=False, attributes={}) for name in ('Workspace Users', 'Apple exception'))
        t.Group.create(name='authentik Admins', is_superuser=True, attributes={})
        for group in t.Group:
            group.__class__ = group_class
        self.staff.groups.add(self.workspace)
        self.staff.email = 'staff@example.com'
        # the ordinary sign-in as invite-recovery leaves it, with its real key check
        self.ordinary = t.Flow.create(slug='ordinary', designation='authentication')
        t.Bound.create(target=self.ordinary, stage=t.Other[0], order=10)
        ordinary = t.Use.create(name='ordinary-passkey')
        ordinary.webauthn_allowed_device_types.set([k for k in t.Kind if k.aaguid in {p['aaguid'] for p in LISTS['providers']}])
        approved = t.Policy.create(name='approved', expression='user = request.context.get("pending_user")\nreturn bool(user and user.groups.filter(name="Workspace Users").exists())')
        t.PolicyBinding.create(target=t.Bound.create(target=self.ordinary, stage=ordinary, order=20), policy=approved, order=0)
        native = (ROOT / 'integrations/authentik/invite-recovery/native_recovery.py').read_text(encoding='utf-8')
        gate = t.Policy.create(name='allowed', expression=native + "\ntry:\n    return allowed_signin(request.context['flow_plan'].context)\nexcept Exception:\n    return False\n")
        deny = t.Deny.create(name='ordinary-deny', deny_message='refused')
        t.PolicyBinding.create(target=t.Bound.create(target=self.ordinary, stage=deny, order=29), policy=gate, order=0, negate=True, failure_result=True)
        t.Bound.create(target=self.ordinary, stage=self.login_stage, order=30)
        self.erpnext = t.Application.create(slug='erpnext', name='ERPNext', policy_engine_mode='all')
        t.PolicyBinding.create(target=self.erpnext, policy=None, group=self.workspace, order=0)
        self.at = 0

    # ---------- a small authentik ----------

    def evaluate(self, text, request):
        said, body = [], ''.join('    ' + line for line in text.splitlines(True))
        space = {'request': request, 'ak_message': lambda text: said.append(CODES.get(text, text)), 'token': request}
        exec(compile('def handler(request, ak_message):\n' + body + '\nresult = handler(request, ak_message)', 'policy', 'exec'), space)
        return space['result'], said

    def passes(self, target, request):
        rows, said = [], []
        for bound in self.t.PolicyBinding.filter(target=target).order_by('order'):
            if getattr(bound, 'group', None) is not None:
                rows.append((bound.group in request.user.groups) != bound.negate)
                continue
            try:
                result, more = self.evaluate(bound.policy.expression, request)
                said += more
                rows.append(bool(result) != bound.negate)
            except Exception:
                rows.append(bound.failure_result)
        return (all(rows) if target.policy_engine_mode == 'all' else any(rows) or not rows), said

    def walk(self, slug, name=None, key=None, link=None, new=HELLO, address=signin.OUTSIDE, context=None):
        """(the login's event, or None, the text of the refusal). name: what is typed; key: the passkey that is used; new: the kind that is made."""
        flow, t = self.t.Flow.get(slug=slug), self.t
        context = {} if context is None else context
        plan = types.SimpleNamespace(context=context)
        http = self.http(address, path=f'/api/v3/flows/executor/{slug}/', user=self.held)
        http.session = {'get': {'next': self.going}}
        for step in t.Bound.filter(target=flow).order_by('order'):
            request = types.SimpleNamespace(user=context.get('pending_user'), http_request=http, context={'flow_plan': plan, **context}, obj=step)
            if not self.passes(step, request)[0]:
                continue
            stage, person = step.stage, context.get('pending_user')
            if stage in t.Deny:
                text = context.get('deny_message', stage.deny_message)
                return None, CODES.get(text, text)
            if stage in t.Other:
                context['pending_user'] = t.User.filter(username=name).first() or t.User.filter(email=name).first()
            elif stage in t.Lead and stage.mode == 'static':
                return None, 'to ' + stage.target_static
            elif stage in t.Lead:
                return self.walk(stage.target_flow.slug, key=key, new=new, address=address, context=context)
            elif stage in t.Linking:
                found = t.Link.filter(pk=link).first()
                if found:
                    context.update(invitation=found, invitation_in_effect=True)
                    found.delete()
            elif stage in t.Make:
                if new not in {k.aaguid for k in stage.device_type_restrictions}:
                    return None, 'authentik: kind'
                key = t.Device_.create(user=person, aaguid=new)
            elif stage in t.Use:
                asked = person or (http.user if http.user is not None and http.user.pk else None)       # as authentik: nobody named, then who is signed in here, then anybody
                self.asked = asked
                if key is None or key not in t.Device_ or asked and key.user is not asked or key.aaguid not in {k.aaguid for k in stage.webauthn_allowed_device_types}:
                    return None, 'authentik: key'
                context['auth_method_args'] = {'mfa_devices': [key]} if person else {'mfa_devices': [key], 'device': key}
                context['pending_user'] = key.user
                http.user = self.held           # what follows the key is a request of its own
            elif stage in t.Login:
                person = context['pending_user']
                return types.SimpleNamespace(action='login', client_ip=address, user=person, created=datetime.datetime.fromtimestamp(self.now[0], datetime.timezone.utc),
                                             context={'http_request': {'path': http.path}}, hours=getattr(stage, 'session_duration', None)), None
        raise AssertionError('no login step')

    def opens(self, event, client='erp', app=True, address=signin.OUTSIDE, user=None):
        """(whether the application opens, the text)"""
        user = user or event.user
        session = self.t.Session.create(user=user, uuid='u', event=event)
        http = self.http(address, event=event, user=user)
        http.session = {'authenticatedsession': session}
        context = {'goauthentik.io/providers/oauth2/params': types.SimpleNamespace(client_id=client, redirect_uri='https://erp.example.com/x')} if client else {}
        request = types.SimpleNamespace(user=user, http_request=http, context=context, obj=self.flows['to-app'])
        if app and not self.passes(self.erpnext, request)[0]:
            return False, 'closed'
        done, said = self.passes(self.flows['to-app'], request)
        return done, (said or [None])[0]

    def ask(self, action, user=MEENA, starts=None, ends=None, again=False, case=CASE, key=KEY, site='erp.example.com', header=None, caller=None, auth='Bearer t', ways=('laptop',), **over):
        """The ERP's call: (done, its code)."""
        self.at = max(self.at + 1, self.now[0] * 1000)
        said = json.dumps({'action': action, 'user': user, 'starts': self.now[0] if starts is None else starts,
                           'ends': self.now[0] + 14 * DAY if ends is None else ends, 'case': case, 'again': again,
                           'ways': list(ways), 'at': self.at, **over}, separators=(',', ':'))
        proof = key.sign(json.dumps(['unformat-outside-1', site, said], separators=(',', ':')).encode())
        self.header = header or base64.b64encode(said.encode()).decode() + '.' + base64.b64encode(proof).decode()
        http = self.http(path='/api/v3/core/applications/outside-reader-commands/check_access/', user=caller or self.erp, auth=auth)
        http.META['HTTP_X_UNFORMAT_OUTSIDE'] = self.header
        app = self.app_class(self.t.Application, slug='outside-reader-commands')
        text = tool.expression(tool.checked(PROFILE), 'command')
        done, told = self.evaluate(text, types.SimpleNamespace(user=http.user, http_request=http, context={}, obj=app))
        return bool(done), told[0].rpartition(' ')[2]

    def meena(self):
        return self.t.User.filter(username=MEENA).first()

    def mark(self, user=None):
        return (user or self.meena()).attributes['unformat_outside']

    def ready(self, **kw):
        """Let in, with the key made: (the person, the login)."""
        tool.apply(PROFILE, self.receipt)
        self.assertEqual(self.ask('admit', **kw), (True, 'OUTSIDE_OK'))
        self.assertEqual(self.ask('invite'), (True, 'OUTSIDE_OK'))
        event, text = self.walk('outside-reader-passkey', link=self.t.Link[0].pk)
        self.assertIsNone(text)
        return self.meena(), event


class TheKey(Authentik):
    def test_a_laptops_own_key_opens_for_an_outside_reader_and_for_nobody_else(self):
        meena, _ = self.ready()
        key, = self.t.Device_
        event, text = self.walk('ordinary', MEENA, key)
        self.assertIsNone(text)
        self.assertEqual((event.context['http_request']['path'], event.hours), ('/api/v3/flows/executor/outside-reader-signin/', 'hours=8'))
        mine = self.t.Device_.create(user=self.staff, aaguid=HELLO)
        self.assertEqual(self.walk('ordinary', 'staff', mine), (None, 'authentik: key'), 'the list of the ordinary flow is as before')
        for stage in self.t.Use.filter(name='ordinary-passkey'):        # also with an old key without a kind, which authentik's list does not see
            stage.webauthn_allowed_device_types.add(self.t.Kind.get(aaguid=HELLO))
        self.assertEqual(self.walk('ordinary', 'staff', mine), (None, 'refused'), 'and its own check too')
        self.assertIsNone(self.walk('ordinary', 'staff', self.t.Device_.create(user=self.staff, aaguid=APPLE))[1], 'an ordinary sign-in goes on as before')

    def test_nobody_else_can_go_on_in_the_own_flow(self):
        self.ready()
        mine = self.t.Device_.create(user=self.staff, aaguid=HELLO)
        self.assertEqual(self.walk('outside-reader-signin', key=mine, context={'pending_user': self.staff}), (None, 'outside_ended'))
        self.assertEqual(self.t.Flow.get(slug='outside-reader-signin').authentication, 'require_redirect', 'no address opens it')
        self.assertEqual(self.walk('outside-reader-passkey', link='none'), (None, 'outside_link'))

    def test_only_the_key_made_with_the_invitation_counts(self):
        meena, _ = self.ready()
        second = self.t.Device_.create(user=meena, aaguid=APPLE)        # made by herself in the sign-in service
        self.assertEqual(self.walk('ordinary', MEENA, second), (None, 'outside_key'))
        self.ask('tidy')
        self.assertEqual([str(d.pk) for d in self.t.Device_], [self.mark()['key']])

    def test_a_key_that_is_not_the_laptops_is_not_made(self):
        tool.apply(PROFILE, self.receipt)
        self.ask('admit'), self.ask('invite')
        self.assertEqual(self.walk('outside-reader-passkey', link=self.t.Link[0].pk, new=GOOGLE), (None, 'authentik: kind'))
        self.assertIsNone(self.mark()['key'])
        stage = self.t.Make.get(name='outside-reader-make-passkey')
        self.assertEqual((stage.authenticator_attachment, stage.hints, stage.user_verification), ('platform', ['client-device'], 'required'))

    def test_a_kind_authentik_let_through_is_refused_here_and_does_not_stay(self):
        tool.apply(PROFILE, self.receipt)
        self.ask('admit'), self.ask('invite')
        for stage in (*self.t.Make, *self.t.Use):
            stage.device_type_restrictions.set(list(self.t.Kind))
        self.assertEqual(self.walk('outside-reader-passkey', link=self.t.Link[0].pk, new=GOOGLE), (None, 'outside_key'))
        self.assertFalse(self.t.Device_)

    def test_the_lists(self):
        everybody, outside = ({p['aaguid'] for p in LISTS[key]} for key in ('providers', 'outside_readers'))
        hello = {p['aaguid'] for p in LISTS['outside_readers'] if p['name'] == 'Windows Hello'}
        self.assertEqual(hello, {HELLO, '9ddd1817-af5a-4672-a2b9-3e3dd95000a9', '6028b017-b1d4-4c02-b4b3-afcdafc96bb2'})
        self.assertFalse(hello & everybody)
        self.assertEqual(outside - hello, {p['aaguid'] for p in LISTS['providers'] if p['kind'] == 'apple-group'} | {'adce0002-35bc-c60a-648b-0b25f1f05503'},
                         'a Mac\'s own (Apple Passwords, Chrome on Mac); no program that carries the key to a phone, and not our app\'s key')
        self.assertEqual(set(tool.ALLOWED_AAGUIDS), outside)


class WithoutAName(Authentik):
    """Nobody types a mail address: the passkey says whose it is, and only the one made for this person and this place counts."""
    def both(self):
        """(the laptop's passkey, the phone's)"""
        self.ready(ways=('laptop', 'office'))
        self.assertEqual(self.ask('invite', ways=('office',)), (True, 'OUTSIDE_OK'))
        self.assertIsNone(self.walk('outside-reader-passkey', link=self.t.Link[0].pk, new=GOOGLE, address=signin.THIN)[1])
        return (next(d for d in self.t.Device_ if d.aaguid == kind) for kind in (HELLO, GOOGLE))

    def page(self, key, address=signin.OUTSIDE):
        """The page that asks for the passkey at once: what authentik keeps after the key, our rule behind it, then the own flow. None: the key stays the page's own matter."""
        context = {'pending_user': key.user, 'auth_method_args': {'mfa_devices': [key], 'device': key}}
        request = types.SimpleNamespace(user=key.user, http_request=self.http(address), context={'flow_plan': types.SimpleNamespace(context=context), **context}, obj=None)
        if not self.evaluate(tool.expression(tool.checked(PROFILE), 'proven'), request)[0]:
            return None
        return self.walk('outside-reader-signin', address=address, context=context)         # no key at hand: it must not be asked for again

    def test_in_a_marked_browser_the_laptops_passkey_is_enough(self):
        laptop, _ = self.both()
        context = {}
        event, text = self.walk('outside-reader-signin', key=laptop, context=context)
        self.assertIsNone(text)
        self.assertEqual((event.user.username, event.context['http_request']['path']), (MEENA, '/api/v3/flows/executor/outside-reader-signin/'))
        self.assertEqual(context['redirect'], self.going)
        self.assertTrue(self.opens(event)[0])

    def test_on_our_computer_the_phone_scanned_on_the_ordinary_page_is_enough(self):
        _, phone = self.both()
        for gate in (signin.THIN, signin.DESKTOP):
            event, text = self.page(phone, gate)
            self.assertIsNone(text)
            self.assertEqual(event.user.username, MEENA, 'the one account, not the holder')
            self.assertTrue(self.opens(event, address=gate)[0])

    def test_each_passkey_counts_at_its_own_place_only(self):
        laptop, phone = self.both()
        self.assertEqual(self.page(phone), (None, 'outside_key'))
        self.assertEqual(self.page(laptop, signin.THIN), (None, 'outside_key_phone'))
        self.assertEqual(self.walk('outside-reader-signin', key=phone), (None, 'authentik: key'), 'not a kind of a laptop')
        self.assertEqual(self.walk('outside-reader-signin', key=laptop, address=signin.THIN), (None, 'authentik: key'), 'not a kind of a phone')

    def test_a_place_that_is_not_given_is_closed(self):
        laptop, phone = self.both()
        mark = self.mark()
        for ways, key, place, text in ((['office'], laptop, signin.OUTSIDE, 'outside_only_office'), (['laptop'], phone, signin.THIN, 'outside_only_laptop')):
            self.meena().attributes['unformat_outside'] = {**mark, 'ways': ways}
            self.assertEqual(self.page(key, place), (None, text))
            self.assertEqual(self.walk('outside-reader-signin', key=key, address=place), (None, text))

    def test_everybody_elses_key_opens_nothing_in_the_own_flow(self):
        self.both()
        for kind in (HELLO, APPLE):
            self.assertEqual(self.walk('outside-reader-signin', key=self.t.Device_.create(user=self.staff, aaguid=kind)), (None, 'outside_key'), kind)
        self.assertEqual(self.walk('outside-reader-signin', key=self.t.Device_.create(user=self.staff, aaguid=APPLE), address=signin.THIN), (None, 'outside_key_phone'))
        second = self.t.Device_.create(user=self.meena(), aaguid=APPLE)
        self.assertEqual(self.walk('outside-reader-signin', key=second), (None, 'outside_key'), 'nor a second key of her own')
        self.assertEqual(self.page(second), (None, 'outside_key'))

    def test_the_page_keeps_the_staff_and_who_has_proven_nothing(self):
        laptop, _ = self.both()
        self.assertIsNone(self.page(self.t.Device_.create(user=self.staff, aaguid=GOOGLE)))
        text = tool.expression(tool.checked(PROFILE), 'proven')
        for context in ({}, {'pending_user': self.meena()}, {'pending_user': self.meena(), 'auth_method_args': {}},
                        {'pending_user': self.staff, 'auth_method_args': {'mfa_devices': [laptop]}}, {'pending_user': self.meena(), 'auth_method_args': {'mfa_devices': [types.SimpleNamespace(pk=laptop.pk)]}}):
            request = types.SimpleNamespace(user=None, http_request=self.http(), context={'flow_plan': types.SimpleNamespace(context=context)}, obj=None)
            self.assertFalse(self.evaluate(text, request)[0], context)

    def test_which_answers_the_readers_step_on_the_page_takes(self):
        """The staff's list does not know a Google passkey. This rule alone sends an answer past it, to the readers' own list: the one phone passkey of a reader, on our computers."""
        laptop, phone = self.both()
        second, staffs = self.t.Device_.create(user=phone.user, aaguid=GOOGLE), self.t.Device_.create(user=self.staff, aaguid=GOOGLE)
        for name, key in (('laptop', laptop), ('phone', phone), ('second', second), ('staff', staffs)):
            key.credential_id = name
        asked = {'goauthentik.io/stages/authenticator_validate/device_challenges': [{}]}

        def takes(said, address=signin.THIN, method='POST', context=asked):
            http = self.http(address)
            http.method, http.data = method, said
            request = types.SimpleNamespace(user=None, http_request=http, context={'flow_plan': types.SimpleNamespace(context=dict(context))}, obj=None)
            return self.evaluate(tool.expression(tool.checked(PROFILE), 'answer'), request)[0]
        mine = {'webauthn': {'id': 'phone'}}
        self.assertTrue(takes(mine) and takes(mine, signin.DESKTOP))
        self.assertFalse(takes(mine, signin.OUTSIDE), 'not in a browser outside')
        self.assertFalse(takes(mine, method='GET') or takes(mine, context={}), 'only an answer, and only to a question')
        for name in ('laptop', 'second', 'staff', 'nobody'):
            self.assertFalse(takes({'webauthn': {'id': name}}), name)
        for said in (None, [], 'x', {}, {'webauthn': None}, {'webauthn': []}, {'webauthn': {}}, {'webauthn': {'id': None}}, {'webauthn': {'id': ['phone']}}):
            self.assertFalse(takes(said), said)
        phone.aaguid = HELLO
        self.assertFalse(takes(mine), 'not a kind of a phone')
        phone.aaguid = GOOGLE
        self.now[0] += 14 * DAY
        self.assertTrue(takes(mine), 'when the period is over the own flow says so, as with any phone')
        self.assertEqual(self.page(phone, signin.THIN), (None, 'outside_ended'))

    def test_only_in_the_period(self):
        laptop, phone = self.both()
        self.now[0] += 14 * DAY
        self.assertEqual(self.page(phone, signin.THIN), (None, 'outside_ended'))
        self.assertEqual(self.walk('outside-reader-signin', key=laptop), (None, 'outside_ended'))

    def test_a_login_that_is_still_held_does_not_narrow_the_question(self):
        laptop, _ = self.both()
        self.held, self.staff.is_authenticated = self.staff, True
        self.assertEqual(self.walk('outside-reader-signin', key=self.t.Device_.create(user=self.staff, aaguid=HELLO)), (None, 'outside_key'))
        self.assertNotIn('session', self.left, 'a key that does not count ends nobody\'s login')
        event, text = self.walk('outside-reader-signin', key=laptop)
        self.assertEqual((event.user.username, text, self.asked), (MEENA, None, None))
        self.assertEqual(self.left.count('session'), 1, 'the right one ends it')
        self.held = self.meena()
        self.assertIsNone(self.walk('outside-reader-signin', key=laptop)[1])
        self.assertEqual(self.left.count('session'), 1, 'her own goes on')

    def test_it_goes_back_to_this_service_only(self):
        laptop, _ = self.both()
        for self.going in ('https://evil.example/', '//evil.example', '/\\evil.example', '/a b', '', None):
            context = {}
            self.assertIsNone(self.walk('outside-reader-signin', key=laptop, context=context)[1])
            self.assertNotIn('redirect', context, self.going)

    def test_typing_the_address_still_works(self):
        laptop, phone = self.both()
        self.assertIsNone(self.walk('ordinary', MEENA, laptop)[1])
        self.assertIsNone(self.walk('ordinary', MEENA, phone, address=signin.THIN)[1])

    def test_the_browser_looks_on_the_laptop_first(self):
        self.both()
        self.assertEqual(self.t.Use.get(name='outside-reader-use-passkey').webauthn_hints, ['client-device'])


class TheLink(Authentik):
    def test_it_works_once(self):
        self.ready()
        self.assertFalse(self.t.Link)
        self.assertIsNone(self.mark()['link'])
        self.assertEqual(self.meena().attributes['cloud_verified_email'], MEENA)

    def test_opened_and_left_it_is_used_up(self):
        tool.apply(PROFILE, self.receipt)
        self.ask('admit'), self.ask('invite')
        link = self.t.Link[0].pk
        self.walk('outside-reader-passkey', link=link, new=GOOGLE)
        self.assertEqual(self.walk('outside-reader-passkey', link=link), (None, 'outside_link'))
        self.assertEqual(self.ask('invite'), (True, 'OUTSIDE_OK'), 'no key was made: a new link needs no new yes')

    def test_an_older_link_dies_with_a_newer_one(self):
        tool.apply(PROFILE, self.receipt)
        self.ask('admit'), self.ask('invite')
        old = self.t.Link[0]
        self.ask('invite')
        self.assertEqual(self.walk('outside-reader-passkey', link=old.pk), (None, 'outside_link'))
        context = {'invitation': old, 'invitation_in_effect': True}         # opened just before the newer one was made
        self.assertEqual(self.walk('outside-reader-passkey', context=context), (None, 'outside_link'))

    def test_a_link_somebody_else_made_opens_nothing(self):
        self.ready()
        self.ask('invite', again=True)
        real = self.t.Link[0]
        forged = self.t.Link.create(name='outside-x', flow=real.flow, expires=real.expires, fixed_data={'user_id': self.meena().pk})
        staff = self.t.Link.create(name=real.name, flow=real.flow, expires=real.expires, fixed_data={'user_id': self.staff.pk})
        for link in (forged, staff):
            self.assertEqual(self.walk('outside-reader-passkey', link=link.pk), (None, 'outside_link'))

    def test_it_ends_after_a_quarter_of_an_hour_or_with_the_period(self):
        tool.apply(PROFILE, self.receipt)
        for runs, lasts in ((14 * DAY, 900), (600, 600)):
            self.ask('admit', ends=self.now[0] + runs), self.ask('invite')
            self.assertEqual(self.t.Link[0].expires.timestamp(), self.now[0] + lasts)
            self.assertTrue(self.t.Link[0].single_use)
        self.now[0] += 3 * DAY
        self.assertEqual(self.walk('outside-reader-passkey', link=self.t.Link[0].pk), (None, 'outside_link'))

    def test_a_lost_laptop(self):
        meena, _ = self.ready()
        old, = self.t.Device_
        self.t.Session.create(user=meena, uuid='u'), self.t.Token.create(user=meena)
        self.assertEqual(self.ask('invite'), (False, 'has_key'))
        self.assertIn(old, self.t.Device_)
        self.assertEqual(self.ask('invite', again=True), (True, 'OUTSIDE_OK'))
        self.assertFalse(self.t.Device_ or self.t.Session or self.t.Token, 'the old key and what it opened are gone before the new link is used')
        self.assertEqual(self.walk('ordinary', MEENA, old)[0], None)
        self.assertIsNone(self.walk('outside-reader-passkey', link=self.t.Link[0].pk)[1])
        self.assertNotEqual(self.mark()['key'], str(old.pk))


class ThePeriod(Authentik):
    def test_before_the_first_day_the_key_is_made_and_nobody_gets_in(self):
        tool.apply(PROFILE, self.receipt)
        self.ask('admit', starts=self.now[0] + 2 * DAY), self.ask('invite')
        self.assertEqual(self.walk('outside-reader-passkey', link=self.t.Link[0].pk), (None, 'outside_not_yet'))
        key, = self.t.Device_
        self.assertEqual(self.walk('ordinary', MEENA, key), (None, 'outside_not_yet'))
        self.now[0] += 2 * DAY
        self.assertIsNone(self.walk('ordinary', MEENA, key)[1])

    def test_after_the_last_day_without_any_call_of_the_erp(self):
        meena, event = self.ready()
        key, = self.t.Device_
        self.now[0] += 14 * DAY - 60
        event = self.walk('ordinary', MEENA, key)[0]
        self.assertEqual(self.opens(event), (True, None))
        self.now[0] += 60
        self.assertEqual(self.walk('ordinary', MEENA, key), (None, 'outside_ended'))
        self.assertEqual(self.opens(event)[0], False)
        self.t.Token.create(user=meena)
        self.assertEqual(self.opens(event, app=False), (False, 'outside_ended'))
        self.assertFalse(self.t.Session or self.t.Token, 'what was open has ended')
        self.assertIn('session', self.left)

    def test_a_session_lasts_eight_hours_and_is_not_renewed_in_silence(self):
        _, event = self.ready()
        self.now[0] += 8 * 3600 - 60
        self.assertEqual(self.opens(event), (True, None))
        self.now[0] += 180
        self.assertEqual(self.opens(event), (False, 'closed'))
        self.assertEqual(self.opens(event, app=False), (False, 'outside_again'))
        for hours in (0, 9, '8', True):
            with self.assertRaisesRegex(ValueError, 'hours'):
                tool.checked({**PROFILE, 'hours': hours})

    def test_stopped(self):
        meena, event = self.ready()
        key, = self.t.Device_
        self.t.Session.create(user=meena, uuid='u'), self.t.Token.create(user=meena), self.t.Refresh.create(user=meena), self.t.Access.create(user=meena)
        self.assertEqual(self.ask('dismiss'), (True, 'OUTSIDE_OK'))
        self.assertFalse(meena.is_active or self.t.Device_ or self.t.Session or self.t.Token or self.t.Refresh or self.t.Access or self.t.Link)
        self.assertEqual(self.walk('ordinary', MEENA, key)[1], 'outside_ended')
        self.assertEqual(self.ask('invite'), (False, 'ended'))
        self.ask('admit')
        self.assertIsNone(self.mark()['key'], 'let in again: a new link is needed')

    def test_a_period_that_joins_the_last_one_keeps_the_key(self):
        for late in (0, 3 * DAY):              # the ERP's call may come later than the moment itself
            with self.subTest(late=late):
                self.setUp()
                meena, _ = self.ready()
                ends, key = self.mark()['ends'], self.mark()['key']
                self.now[0] = ends + late
                self.assertEqual(self.ask('admit', starts=ends, ends=ends + 14 * DAY, case='CASE-2'), (True, 'OUTSIDE_OK'))
                self.assertEqual((self.mark()['key'], self.mark()['case'], [str(d.pk) for d in self.t.Device_]), (key, 'CASE-2', [key]))
                self.assertIsNone(self.walk('ordinary', MEENA, self.t.Device_[0])[1])

    def test_after_a_stop_a_joining_period_has_no_old_key(self):
        for stop in ('dismiss', 'tidy'):
            with self.subTest(stop=stop):
                self.setUp()
                self.ready()
                ends = self.mark()['ends']
                if stop == 'tidy':
                    self.now[0] = ends
                self.assertTrue(self.ask(stop)[0])
                self.now[0] = max(self.now[0], ends - DAY)
                self.assertEqual(self.ask('admit', starts=ends - DAY, ends=ends + 14 * DAY), (True, 'OUTSIDE_OK'))
                self.assertFalse(self.t.Device_)
                self.assertIsNone(self.mark()['key'])

    def test_a_gap_of_one_second_leaves_no_old_key(self):
        self.ready()
        ends = self.mark()['ends']
        self.now[0] = ends + 1
        self.assertEqual(self.ask('admit', starts=ends + 1, ends=ends + DAY), (True, 'OUTSIDE_OK'))
        self.assertFalse(self.t.Device_)

    def test_a_new_period_after_the_end_leaves_no_old_key(self):
        self.ready()
        self.now[0] += 20 * DAY
        self.assertEqual(self.ask('admit', case='CASE-2'), (True, 'OUTSIDE_OK'))
        self.assertFalse(self.t.Device_)

    def test_longer_while_it_runs_keeps_the_key(self):
        self.ready()
        ends = self.now[0] + 20 * DAY
        self.ask('admit', ends=ends)
        self.assertEqual((self.mark()['ends'], self.mark()['key']), (ends, str(self.t.Device_[0].pk)))

    def test_the_longest_period(self):
        tool.apply(PROFILE, self.receipt)
        now = self.now[0]
        for starts, ends in ((now, now + 92 * DAY), (now, now), (now, now - 1), (now + 5, now + 5), ('1', now + DAY), (now, True)):
            self.assertEqual(self.ask('admit', starts=starts, ends=ends), (False, 'period'))
        self.assertIsNone(self.meena())
        self.assertTrue(self.ask('admit', starts=now + 30 * DAY, ends=now + 120 * DAY)[0])

    def test_tidy_ends_what_is_over(self):
        meena, _ = self.ready()
        self.now[0] += 14 * DAY
        self.assertEqual(self.ask('tidy'), (True, 'OUTSIDE_OK'))
        self.assertFalse(meena.is_active or self.t.Device_)


class TheErpOnly(Authentik):
    def test_every_other_application_is_refused_and_the_session_goes_on(self):
        meena, event = self.ready()
        for client in ('mail', 'chat', 'a-new-one', None):
            self.assertEqual(self.opens(event, client, app=False), (False, 'outside_other'))
        self.assertTrue(self.t.Session)
        self.assertEqual(self.opens(event), (True, None))
        self.assertEqual(self.opens(event, 'gateway'), (True, None))

    def test_an_app_password_or_another_sign_in_opens_nothing(self):
        meena, event = self.ready()
        for other in (None, types.SimpleNamespace(**{**vars(event), 'context': {'http_request': {'path': '/api/v3/flows/executor/ordinary/'}}}),
                      types.SimpleNamespace(**{**vars(event), 'context': {}}), types.SimpleNamespace(**{**vars(event), 'action': 'x'})):
            self.assertEqual(self.opens(other, user=meena), (False, 'closed'))
            self.assertFalse(self.opens(other, user=meena, app=False)[0])
        self.t.Token.create(user=meena)
        self.ask('tidy')
        self.assertFalse(self.t.Token)

    def test_our_own_clients_are_not_theirs(self):
        meena, event = self.ready()
        key, = self.t.Device_
        for gate in (signin.THIN, signin.DESKTOP):
            self.assertEqual(self.walk('ordinary', MEENA, key, address=gate), (None, 'outside_only_laptop'))
            self.assertFalse(self.opens(event, address=gate, app=False)[0])

    def test_everybody_else_is_not_asked(self):
        tool.apply(PROFILE, self.receipt)
        event = types.SimpleNamespace(action='login', context={'http_request': {'path': '/api/v3/flows/executor/ordinary/'}}, created=None, user=self.staff)
        self.assertEqual(self.opens(event), (True, None))
        self.assertEqual(self.opens(event, 'mail', app=False), (True, None))
        self.assertEqual(self.opens(None, 'mail', app=False, user=self.staff), (True, None))
        self.assertEqual(self.opens(event, user=self.anna)[0], False, 'who is not in the staff group gets no more than before')

    def test_the_claim_for_the_erp(self):
        meena, event = self.ready()
        said = lambda user, event: self.evaluate(tool.claim_expression(tool.checked(PROFILE)), types.SimpleNamespace(user=user, session=types.SimpleNamespace(event=event)))[0]
        self.assertEqual(said(meena, event), {'unformat_outside': {'case': CASE, 'ends': self.mark()['ends'], 'place': 'laptop'}})
        self.assertEqual(said(self.staff, event), {})
        self.assertEqual(said(meena, None), {})
        self.now[0] += 14 * DAY
        self.assertEqual(said(meena, event), {})
        self.assertEqual(claims.conflicts([('outside-reader-claim', tool.claim_expression(tool.checked(PROFILE)))]), [], 'the check of the other claims finds nothing in it')


class OurComputers(Authentik):
    """P415: the passkey in the reader's phone counts through our gates only, the laptop's never there."""
    FIRST = (None, 'to https://erp.example.com/outside-office')

    def both(self, ways=('laptop', 'office')):
        tool.apply(PROFILE, self.receipt)
        self.assertEqual(self.ask('admit', ways=ways), (True, 'OUTSIDE_OK'))
        return self.meena()

    def ours(self, key=None, gate=signin.THIN):
        return self.walk('ordinary', MEENA, key, address=gate)

    def phone(self, new=APPLE, gate=signin.THIN):
        """The ERP has seen this computer and the code, and asks for the link."""
        self.assertEqual(self.ask('invite', ways=('office',)), (True, 'OUTSIDE_OK'))
        return self.walk('outside-reader-passkey', link=self.t.Link[0].pk, new=new, address=gate)

    def laptop(self):
        self.assertEqual(self.ask('invite', ways=('laptop',)), (True, 'OUTSIDE_OK'))
        return self.walk('outside-reader-passkey', link=self.t.Link[0].pk)

    def test_the_phone_there_and_the_laptop_elsewhere(self):
        meena = self.both()
        self.assertEqual(self.ours(), self.FIRST, 'no phone yet: the page of the ERP checks the computer and the code')
        event, text = self.phone()
        self.assertIsNone(text)
        self.assertIs(event.user, meena, 'signed in as the one account')
        phone, holder = self.t.Device_[0], self.t.User.get(pk=self.mark()['holder'])
        self.assertEqual((phone.user, holder.is_active, holder.email, len(holder.groups)), (holder, False, '', 0))
        self.assertIsNone(self.laptop()[1])
        self.assertEqual(self.mark()['phone'], str(phone.pk), 'the link for the laptop leaves the phone alone')
        laptop = next(d for d in self.t.Device_ if d is not phone)
        self.assertIsNone(self.ours(phone, signin.DESKTOP)[1], 'the next time without a code, also on the other kind of computer')
        self.assertIsNone(self.walk('ordinary', MEENA, laptop)[1])
        self.assertEqual(self.ours(laptop), (None, 'authentik: key'))
        self.assertEqual(self.walk('ordinary', MEENA, phone), (None, 'authentik: key'))
        self.ask('tidy')
        self.assertEqual(len(self.t.Device_), 2, 'the hourly look leaves both')
        for place in ('laptop', 'office'):
            self.assertEqual(self.ask('invite', ways=(place,)), (False, 'has_key'))

    def test_a_link_works_at_its_own_place_only(self):
        self.both()
        for place, there, text in (('office', signin.OUTSIDE, 'outside_only_office'), ('laptop', signin.THIN, 'outside_only_laptop')):
            self.ask('invite', ways=(place,))
            self.assertEqual(self.walk('outside-reader-passkey', link=self.t.Link[0].pk, new=APPLE, address=there), (None, text))
        self.assertFalse(self.t.Device_)

    def test_a_link_that_is_replaced_while_its_page_is_open_makes_no_key(self):
        """Opened for a computer of ours; before the passkey is made, one for the laptop is asked for."""
        self.both()
        self.ask('invite', ways=('office',))
        real = self.t.Device_.create

        def meanwhile(**values):
            self.ask('invite', ways=('laptop',))
            return real(**values)
        with mock.patch.object(self.t.Device_, 'create', meanwhile, create=True):
            self.assertEqual(self.walk('outside-reader-passkey', link=self.t.Link[0].pk, new=APPLE, address=signin.THIN), (None, 'outside_link'))
        self.assertEqual((self.mark()['key'], self.mark()['phone']), (None, None))

    def test_only_a_phone(self):
        self.both()
        self.assertEqual(self.phone(new=HELLO), (None, 'authentik: kind'))
        self.assertEqual(self.ours(), self.FIRST)

    def test_a_session_counts_only_where_it_was_made(self):
        self.both()
        office, laptop = self.phone()[0], self.laptop()[0]
        for event, there, elsewhere in ((office, signin.THIN, signin.OUTSIDE), (laptop, signin.OUTSIDE, signin.THIN)):
            self.assertEqual(self.opens(event, address=there), (True, None))
            self.assertFalse(self.opens(event, address=elsewhere, app=False)[0])

    def test_a_holder_that_somebody_switched_on_opens_nothing_and_goes(self):
        meena = self.both()
        self.assertIsNone(self.phone()[1])
        holder = self.t.User.get(pk=self.mark()['holder'])
        holder.is_active = True
        event = types.SimpleNamespace(action='login', context={'http_request': {'path': '/api/v3/flows/executor/ordinary/'}}, created=None, user=holder)
        for client in ('erp', 'mail'):
            self.assertEqual(self.opens(event, client, app=False), (False, 'outside_ended'))
        self.ask('tidy')
        self.assertFalse(self.t.User.filter(pk=holder.pk))
        self.assertEqual((self.mark(meena)['holder'], self.mark(meena)['phone']), (None, None), 'a new sign-in with a phone can be made')

    def test_a_place_that_is_not_given_is_closed(self):
        self.both(('office',))
        self.assertEqual(self.ask('invite', ways=('laptop',)), (False, 'ways'), 'no link for a laptop')
        self.assertEqual(self.walk('ordinary', MEENA, None), (None, 'outside_only_office'))
        event, _ = self.phone()
        self.assertEqual(self.ask('admit', ways=('laptop',)), (True, 'OUTSIDE_OK'))
        self.assertFalse(self.t.Device_ or self.t.User.filter(path='outside-readers/phones'))
        self.assertFalse(self.opens(event, address=signin.THIN, app=False)[0])
        self.assertEqual(self.ours(), (None, 'outside_only_laptop'))
        self.ask('admit', ways=('office',)), self.ask('invite', ways=('office',))
        self.ask('admit', ways=('laptop',))
        self.assertFalse(self.t.Link, 'an open link for a place that is taken away goes too')

    def test_every_way_out_takes_the_holder_too(self):
        for out in (lambda: self.ask('dismiss'), lambda: self.ask('invite', ways=('laptop',), again=True), lambda: self.ask('invite', ways=('office',), again=True),
                    lambda: (self.now.__setitem__(0, self.now[0] + 15 * DAY), self.ask('tidy')), lambda: tool.rollback(self.receipt)):
            self.both()
            self.assertIsNone(self.phone()[1])
            old, phone = self.mark()['holder'], self.t.Device_[0]
            out()
            self.assertFalse(self.t.User.filter(pk=old))
            self.assertNotEqual(self.mark().get('phone'), str(phone.pk))
            if self.t.Application.filter(slug='outside-reader-commands'):
                self.ask('dismiss')

    def test_an_invitation_is_for_one_place_and_a_refused_one_closes_nothing(self):
        self.both()
        self.assertIsNone(self.laptop()[1])
        for ways in ((), ('laptop', 'office'), ('home',)):
            self.assertEqual(self.ask('invite', ways=ways, again=True), (False, 'ways'))
        self.assertTrue(self.mark()['key'])
        for ways in ((), ('office', 'laptop'), ('home',), ('laptop', 'laptop')):
            self.assertEqual(self.ask('admit', ways=ways), (False, 'ways'))


class WithoutOurCode(Authentik):
    """authentik lets pass when a policy itself breaks: a second rule, which is no code, refuses then."""
    def setUp(self):
        super().setUp()
        t, provider = self.t, self.t.OAuth[0]
        self.apps = {slug: t.Application.create(slug=slug, name=slug, provider=provider, policy_engine_mode=mode)
                     for slug, mode in (('open', 'any'), ('one', 'any'), ('strict', 'all'), ('mail', 'any'))}
        self.reader = t.Policy.create(name='somebody else\'s', expression='return True')
        t.PolicyBinding.create(target=self.apps['one'], policy=self.reader, order=0)
        t.PolicyBinding.create(target=self.apps['strict'], policy=self.reader, order=4)
        t.PolicyBinding.create(target=self.apps['mail'], group=self.workspace, order=0)
        t.PolicyBinding.create(target=self.apps['mail'], group=self.apple, order=1)

    def at_app(self, slug, user):
        return self.passes(self.apps[slug], types.SimpleNamespace(user=user, http_request=self.http(user=user), context={}, obj=self.apps[slug]))

    def test_every_other_application_refuses_while_our_checks_are_broken(self):
        meena, event = self.ready()
        for slug, texts in (('open', ['outside_other']), ('one', ['outside_other']), ('strict', ['outside_other']), ('mail', [])):
            self.assertEqual(self.at_app(slug, meena), (False, texts), slug)
        for policy in self.t.Policy:
            if policy.name.startswith('outside-reader'):
                policy.expression = 'raise ValueError()'
        self.assertEqual(self.opens(event, 'mail', app=False), (True, None), 'the check on the flow lets pass: why there is a second rule')
        for slug in self.apps:
            self.assertEqual(self.at_app(slug, meena), (False, []), slug)
            self.assertTrue(self.at_app(slug, self.staff)[0], slug)

    def test_nobody_else_gets_more_or_less(self):
        before = {(slug, user.username): self.at_app(slug, user)[0] for slug in self.apps for user in (self.staff, self.anna)}
        tool.apply(PROFILE, self.receipt)
        self.assertEqual({(slug, user.username): self.at_app(slug, user)[0] for slug in self.apps for user in (self.staff, self.anna)}, before)
        self.assertEqual([self.apps[s].policy_engine_mode for s in ('open', 'one', 'strict', 'mail')], ['all', 'all', 'all', 'any'])
        self.assertEqual(len(self.t.PolicyBinding.filter(target=self.apps['mail'])), 2, 'its staff groups keep them out already')

    def test_there_and_back(self):
        state = lambda: (sorted((b.target.slug, b.order, b.group and b.group.name, b.policy and b.policy.name) for b in self.t.PolicyBinding if b.target in self.t.Application), \
            [a.policy_engine_mode for a in self.t.Application])
        before = state()
        tool.apply(PROFILE, self.receipt)
        self.assertEqual((tool.check(PROFILE), tool.apply(PROFILE, self.receipt)), ([], []))
        tool.rollback(self.receipt)
        self.assertEqual(state(), before)

    def test_the_way_back_opens_nothing_wider(self):
        tool.apply(PROFILE, self.receipt)
        for order, group in enumerate((self.workspace, self.apple)):
            self.t.PolicyBinding.create(target=self.apps['open'], group=group, order=order)
        tool.rollback(self.receipt)
        self.assertEqual(self.apps['open'].policy_engine_mode, 'all')

    def test_what_somebody_changed_is_found(self):
        tool.apply(PROFILE, self.receipt)
        says = lambda slug: f'{slug}: the rule without code that keeps outside readers out'
        self.apps['new'] = self.t.Application.create(slug='new', name='new', provider=self.t.OAuth[0], policy_engine_mode='any')
        self.assertEqual(tool.check(PROFILE), [says('new')])
        tool.apply(PROFILE, self.receipt)
        self.apps['open'].policy_engine_mode = 'any'
        self.t.PolicyBinding.filter(target=self.apps['strict'], group=self.t.Group.get(name='Outside Readers')).first().enabled = False
        self.assertEqual(tool.check(PROFILE), [says('open'), says('strict')])
        tool.apply(PROFILE, self.receipt)
        self.apps['one'].policy_engine_mode = 'any'
        self.t.PolicyBinding.create(target=self.apps['one'], group=self.workspace, order=9)
        self.assertIn('one has several rules', tool.check(PROFILE)[0])
        with self.assertRaisesRegex(RuntimeError, 'several rules'):
            tool.apply(PROFILE, self.receipt)

    def test_a_tools_own_commands_are_left_alone(self):
        app = self.t.Application.create(slug='commands', name='x', policy_engine_mode='all')
        tool.apply(PROFILE, self.receipt)
        self.assertFalse(self.t.PolicyBinding.filter(target=app))


class WhoIsOne(Authentik):
    def test_no_call_makes_one_of_an_ordinary_account(self):
        tool.apply(PROFILE, self.receipt)
        before = [(u.username, dict(u.attributes), list(u.groups), u.type) for u in self.t.User]
        for name in ('staff', 'staff@example.com', 'anna@example.com', 'bina@example.com', 'erp@example.com'):
            for action in ('admit', 'invite', 'dismiss'):
                self.assertFalse(self.ask(action, user=name)[0], (action, name))
        self.assertEqual(self.ask('admit', user='staff@example.com'), (False, 'taken'))
        self.assertEqual([(u.username, dict(u.attributes), list(u.groups), u.type) for u in self.t.User], before)

    def test_the_group_or_the_mark_alone_is_nothing(self):
        meena, _ = self.ready()
        mark, group = self.mark(), self.t.Group.get(name='Outside Readers')
        other = self.person('other', False)
        other.groups = Rows([group])
        other.all_groups = lambda: other.groups
        self.assertEqual(self.walk('ordinary', 'other', None)[1], 'refused')
        self.assertTrue(any('was not put into the group' in line for line in tool.check(PROFILE)))
        self.ask('tidy')
        self.assertFalse(other.groups)
        other.attributes = {'unformat_outside': mark}
        self.assertEqual(self.walk('ordinary', 'other', None)[1], 'refused')

    def test_who_becomes_one_of_the_staff_loses_it(self):
        meena, event = self.ready()
        key, = self.t.Device_
        meena.groups.add(self.workspace)
        self.assertEqual(self.walk('ordinary', MEENA, key), (None, 'authentik: key'), 'at once an ordinary account')
        self.assertEqual(self.opens(event, 'mail', app=False), (False, 'outside_ended'), 'and the old session opens nothing')
        self.assertEqual(self.ask('admit'), (False, 'taken'))
        self.ask('tidy')
        self.assertEqual(([g.name for g in meena.groups], meena.is_active), (['Workspace Users'], True))
        self.assertFalse('unformat_outside' in meena.attributes or self.t.Device_)

    def test_nobody_gives_them_a_name(self):
        meena, _ = self.ready()
        meena.name = 'Somebody'
        self.ask('admit')
        self.assertEqual((meena.name, meena.username, meena.type), (MEENA, MEENA, 'external'))
        self.assertIs(meena.attributes['goauthentik.io/user/can-change-name'], False)

    def test_only_the_erp_with_its_signature_is_heard(self):
        tool.apply(PROFILE, self.receipt)
        self.assertEqual(self.ask('admit', caller=self.anna), (False, 'caller'))
        self.assertEqual(self.ask('admit', auth=''), (False, 'caller'))
        self.assertEqual(self.ask('admit', key=Ed25519PrivateKey.generate()), (False, 'proof'))
        self.assertEqual(self.ask('admit', site='test.example.com'), (False, 'proof'))
        self.assertEqual(self.ask('admit', header='x'), (False, 'proof'))
        self.assertEqual(self.ask('admit', more=1), (False, 'fields'))
        self.assertEqual(self.ask('nothing'), (False, 'action'))
        for name in ('', 'x', 'a b@x.example', 'A@x.example', 'a@x@y', None):
            self.assertEqual(self.ask('admit', user=name), (False, 'person'))
        self.assertIsNone(self.meena())

    def test_a_copied_call_works_neither_again_nor_later(self):
        self.ready()
        self.ask('admit')
        copied = self.header
        self.assertTrue(self.ask('dismiss')[0])
        self.assertEqual(self.ask('admit', header=copied), (False, 'late'))
        self.assertFalse(self.meena().is_active)
        self.now[0] += 301
        self.assertEqual(self.ask('admit', header=copied), (False, 'late'))

    def test_no_address_key_or_link_in_the_log(self):
        self.ready()
        text = json.dumps(self.events)
        self.assertNotIn(MEENA, text)
        self.assertNotIn('outside-reader-passkey/?', text)


class TheTool(Authentik):
    def test_there_and_back(self):
        bound = lambda: sorted((b.target.pk, getattr(b.policy, 'name', None), b.order) for b in self.t.PolicyBinding)
        steps = lambda: sorted((b.target.slug, b.stage.name, b.order) for b in self.t.Bound)
        before = bound(), steps(), len(self.t.Policy), len(self.t.Flow), [f.policy_engine_mode for f in self.t.Flow]
        found = tool.plan(PROFILE)
        self.assertEqual(found['problems'], [])
        self.ready()
        self.assertEqual(tool.check(PROFILE), [])
        self.assertEqual(tool.apply(PROFILE, self.receipt), [], 'again: nothing to do')
        self.assertEqual(tool.check(PROFILE), [])
        self.assertEqual(tool.rollback(self.receipt), 'rolled back')
        self.assertEqual((bound(), steps(), len(self.t.Policy), len(self.t.Flow), [f.policy_engine_mode for f in self.t.Flow]), before)
        self.assertFalse(self.meena().is_active or self.t.Device_)

    def test_the_step_stands_right_after_the_name(self):
        tool.apply(PROFILE, self.receipt)
        self.assertEqual([(b.order, b.stage.name) for b in self.t.Bound.filter(target=self.ordinary).order_by('order')][:3],
                         [(10, 'identify'), (11, 'outside-reader-lead'), (20, 'ordinary-passkey')])

    def test_what_somebody_changed_is_found(self):
        tool.apply(PROFILE, self.receipt)
        for stage in self.t.Make:         # invite-recovery/install_native.py does this to every such stage
            stage.device_type_restrictions.set([])
        self.assertIn('renew the stage outside-reader-make-passkey', tool.check(PROFILE))
        tool.apply(PROFILE, self.receipt)
        self.t.Flow.create(slug='to-a-new-app', designation='authorization')
        self.assertIn("to-a-new-app: the check on the application's sign-in", tool.check(PROFILE))
        self.t.Policy.get(name='outside-reader-key').expression += 'x'
        self.assertIn('renew the policy outside-reader-key', tool.check(PROFILE))

    def test_it_stops_before_anything_changes(self):
        for change, says in (({'expect_base_url': 'https://other.example.com'}, 'not the one'), ({'staff_groups': ['Nobody']}, 'no group'), ({'applications': ['x']}, 'no application'),
                             ({'erp_clients': ['x']}, 'client id'), ({'signin_flow': 'to-app'}, 'not a sign-in flow')):
            with self.assertRaisesRegex(RuntimeError, says):
                tool.apply({**PROFILE, **change}, self.receipt)
        self.cache_seconds = 300
        with self.assertRaisesRegex(RuntimeError, 'keeps policy results'):
            tool.apply(PROFILE, self.receipt)
        self.assertFalse(self.t.Policy.filter(name='outside-reader-key'))
        for change, says in (({'group': 'Workspace Users'}, 'of its own'), ({'public_key': 'x'}, 'public_key'), ({'days': 91}, 'days'), ({'name': 'A'}, 'name')):
            with self.assertRaisesRegex(ValueError, says):
                tool.checked({**PROFILE, **change})

    def two(self):
        """A second staff group on the ERP's application, and somebody who is only in that one."""
        self.erpnext.policy_engine_mode = 'any'
        office = self.t.Group.create(name='Office', is_superuser=False, attributes={})
        office.__class__ = self.group_class
        self.t.PolicyBinding.create(target=self.erpnext, policy=None, group=office, order=3)
        omar = self.person('omar', False)
        omar.groups = Rows([office])
        omar.all_groups = lambda: omar.groups
        return office, omar, {**PROFILE, 'staff_groups': ['Workspace Users', 'Office']}

    def rules(self):
        return sorted((b.order, b.group and b.group.name, b.policy and b.policy.name) for b in self.t.PolicyBinding.filter(target=self.erpnext))

    def enters(self, user):
        """Whether the rules on the ERP's application let this person in."""
        return self.passes(self.erpnext, types.SimpleNamespace(user=user, http_request=self.http(user=user), context={}, obj=self.erpnext))[0]

    def test_one_staff_group(self):
        before = self.rules()
        tool.apply(PROFILE, self.receipt)
        self.assertEqual(self.rules(), [(0, None, 'outside-reader-open-erpnext')])
        self.assertEqual((self.enters(self.staff), self.enters(self.anna)), (True, False))
        said = json.loads(Path(self.receipt).read_text(encoding='utf-8'))
        said['staff']['erpnext'], = said['staff']['erpnext']             # a receipt of before there could be several
        Path(self.receipt).write_text(json.dumps(said), encoding='utf-8')
        self.assertEqual(tool.apply(PROFILE, self.receipt), [])
        tool.rollback(self.receipt)
        self.assertEqual(self.rules(), before)

    def test_two_staff_groups(self):
        _, omar, profile = self.two()
        before, people = self.rules(), (self.staff, omar, self.anna)
        self.assertEqual([self.enters(user) for user in people], [True, True, False])
        tool.apply(profile, self.receipt)
        self.assertEqual(self.rules(), [(0, None, 'outside-reader-open-erpnext')])
        self.assertEqual([self.enters(user) for user in people], [True, True, False], 'nobody gets more or less')
        self.assertEqual((tool.check(profile), tool.apply(profile, self.receipt)), ([], []))
        with self.assertRaisesRegex(RuntimeError, 'of the receipt is not in staff_groups'):
            tool.apply(PROFILE, self.receipt)
        self.assertIn('erpnext: also for outside readers', tool.check(PROFILE), 'a group that left the profile is no longer let in quietly')
        tool.rollback(self.receipt)
        self.assertEqual(self.rules(), before)

    def test_the_way_back_without_a_group_that_is_gone(self):
        office, _, profile = self.two()
        tool.apply(profile, self.receipt)
        office.name = 'Another name'
        self.assertEqual(tool.rollback(self.receipt), "rolled back; erpnext: there is no group 'Office' any more, it was not put back")
        self.assertEqual(self.rules(), [(0, 'Workspace Users', None)])

    def test_the_way_back_leaves_no_application_without_a_rule(self):
        tool.apply(PROFILE, self.receipt)
        self.workspace.name = 'Another name'
        with self.assertRaisesRegex(RuntimeError, 'none of its staff groups'):
            tool.rollback(self.receipt)
        self.assertEqual(self.rules(), [(0, None, 'outside-reader-open-erpnext')])

    def test_the_way_back_names_the_mode_all(self):
        _, _, profile = self.two()
        tool.apply(profile, self.receipt)
        self.erpnext.policy_engine_mode = 'all'
        self.assertIn('every one of its groups', tool.rollback(self.receipt))

    def test_two_staff_groups_that_are_both_needed(self):
        _, _, profile = self.two()
        self.erpnext.policy_engine_mode = 'all'
        with self.assertRaisesRegex(RuntimeError, 'every staff group'):
            tool.apply(profile, self.receipt)

    def test_a_group_the_profile_does_not_name(self):
        office, _, profile = self.two()
        before = self.rules()
        for named in (PROFILE, {**PROFILE, 'other_groups': ['Apple exception', 'Office']}):
            self.assertIn("erpnext: staff_groups does not name 'Office', which stands on it", tool.plan(named)['problems'])
            with self.assertRaisesRegex(RuntimeError, "does not name 'Office'"):
                tool.apply(named, self.receipt)
        self.assertEqual(self.rules(), before)
        self.assertFalse(Path(self.receipt).exists())
        for row in self.t.PolicyBinding.filter(target=self.erpnext, group=office):
            row.delete()
        tool.apply(PROFILE, self.receipt)
        self.t.PolicyBinding.create(target=self.erpnext, policy=None, group=office, order=5)
        self.assertEqual(tool.check(PROFILE), ["erpnext: staff_groups does not name 'Office', which stands on it"], 'also one that comes later')
        self.assertEqual(tool.check(profile)[0], 'erpnext: a staff group stands beside our own rule')

    def test_no_staff_group(self):
        with self.assertRaisesRegex(ValueError, 'staff_groups: a list of names'):
            tool.plan({**PROFILE, 'staff_groups': []})
        for row in self.t.PolicyBinding.filter(target=self.erpnext):
            row.delete()
        self.assertEqual(tool.plan(PROFILE)['problems'], ['erpnext: no group of staff_groups opens it'])

    def test_an_error_opens_nothing(self):
        meena, event = self.ready()
        key, = self.t.Device_
        for name in ('outside-reader-begin', 'outside-reader-key'):
            policy = self.t.Policy.get(name=name)
            kept, policy.expression = policy.expression, 'raise ValueError()'
            self.assertIsNone(self.walk('ordinary', MEENA, key)[0])
            policy.expression = kept
        self.t.Policy.get(name='outside-reader-lead').expression = 'raise ValueError()'
        self.assertEqual(self.walk('ordinary', MEENA, key), (None, 'refused'))
        self.assertIsNone(self.walk('ordinary', 'staff', self.t.Device_.create(user=self.staff, aaguid=APPLE))[1], 'and stops nobody of the staff')

    def test_the_profile_in_the_readme_is_a_good_one(self):
        text = (FOLDER / 'README.md').read_text(encoding='utf-8')
        profile = json.loads(re.search(r'```json\n(.*?)```', text, re.S).group(1))
        tool.checked({**profile, 'public_key': PUBLIC})
        self.assertEqual(len(CODES), len(tool.TEXTS), 'no two situations read the same')
        for code, words in tool.TEXTS.items():
            self.assertNotRegex(words, '_', 'words, no code')
            self.assertIn(f'`{code}`', text)


class WithTheBrowserBlock(Authentik):
    BLOCK = {**signin.PROFILE, 'outside_readers': {'group': 'Outside Readers', 'staff': ['Workspace Users']}}

    def test_an_outside_reader_has_a_browser_only_while_the_period_runs(self):
        meena, event = self.ready()
        signin.bb.apply(self.BLOCK, self.receipt + '2')
        self.switch()
        login = lambda user: self.run_policy('login', self.asks(user), profile=self.BLOCK)[0]
        opens = lambda user, event: not self.application(user, event, profile=self.BLOCK)
        self.assertEqual((login(meena), opens(meena, event)), (False, True))
        self.assertEqual((login(self.staff), opens(self.staff, event)), (True, False), 'the block for everybody else is as before')
        mark = self.mark()
        for change in ({'on': False}, {'starts': self.now[0] + 60}, {'ends': self.now[0]}, {'ends': 'x'}, {'starts': None}):
            meena.attributes = {**meena.attributes, 'unformat_outside': {**mark, **change}}
            self.assertEqual((login(meena), opens(meena, event)), (True, False), change)
        meena.attributes = {**meena.attributes, 'unformat_outside': mark}
        self.assertFalse(login(meena))
        meena.groups.add(self.workspace)
        self.assertTrue(login(meena), 'one of the staff has no such browser')
        meena.groups.remove(self.workspace)
        meena.type = 'internal'
        self.assertTrue(login(meena))

    def asks(self, user):
        context = {'pending_user': user, 'auth_method_args': {}}
        return types.SimpleNamespace(user=None, http_request=self.http(), context={'flow_plan': types.SimpleNamespace(context=context), **context}, obj=None)

    def test_neither_the_group_nor_the_mark_alone_and_nothing_without_the_setting(self):
        meena, _ = self.ready()
        self.switch()
        mark, group = self.mark(), self.t.Group.get(name='Outside Readers')
        login = lambda user, profile=self.BLOCK: self.run_policy('login', self.asks(user), profile=profile)[0]
        self.assertTrue(login(meena, signin.PROFILE), 'a profile without outside readers knows none')
        for attributes, groups in (({}, [group]), ({'unformat_outside': mark}, [])):
            for kind in ('internal', 'external'):
                other = self.person('other', False, type=kind)
                other.attributes, other.groups = attributes, Rows(groups)
                other.all_groups = lambda other=other: other.groups
                self.assertTrue(login(other), (attributes, groups))

    def test_both_say_the_same_of_everybody(self):
        meena, _ = self.ready()
        space, ours = {'request': None}, {}
        exec(compile(signin.bb.expression(signin.bb.checked(self.BLOCK), 'login').rpartition('\nreturn ')[0], 'rule', 'exec'), space)
        exec(compile(tool.expression(tool.checked(PROFILE), 'lead').rpartition('\nreturn ')[0], 'rule', 'exec'), ours)
        mark, now = self.mark(), self.now[0]
        for change in ({}, {'on': False}, {'on': 1}, {'starts': now + 1}, {'ends': now}, {'ends': now + 1}, {'ends': None}, {'starts': True}):
            for groups in ([], ['Outside Readers'], ['Outside Readers', 'Workspace Users'], ['Outside Readers', 'authentik Admins']):
                for kind in ('external', 'internal'):
                    meena.attributes, meena.type = {'unformat_outside': {**mark, **change}}, kind
                    meena.groups.set([g for g in self.t.Group if g.name in groups])
                    found = ours['outside'](meena)
                    self.assertEqual(space['outside_reader'](meena), bool(found) and ours['state_of'](found, now) == 'runs', (change, groups, kind))

    def test_its_refusal_finds_a_place_in_the_own_flows(self):
        self.ready()
        signin.bb.apply(self.BLOCK, self.receipt + '2')
        self.assertEqual([p for p in signin.bb.check(self.BLOCK) if 'refusal' in p or 'place' in p], [])
        self.assertEqual(tool.check(PROFILE), [])


if __name__ == '__main__':
    unittest.main()
