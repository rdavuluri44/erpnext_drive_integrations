"""Nobody opens another person's content by a change in the sign-in service: `custom_hr/content_guard.py` (the business system) and
`integrations/authentik/content-guard/content_guard.py` (the sign-in service).

The claims' texts run here as authentik 2026.8.7 runs them (a function body with `request` and `token`), with the business
system's real signatures; authentik itself is a stand-in, so this proves the rules, not authentik. These fail if a typed mailbox, a
copied proof, a renamed account or an acting session gives mail; if two people cannot share a mailbox; if a difference is not told to
the owner, told twice, or accepted by anyone else; if a change that was undone, or one behind ten decoys, is not told; if a silent sign-in service counts as "no difference" for ever; if "impersonate" stays on.
"""
import base64
import contextlib
import copy
import datetime
import importlib.util
import json
import os
import re
import sys
import tempfile
import types
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

from owner_site import A, OWNER, OwnerSite, fake, owner_hooks, owner_rules, ownership, signin_service

for name in ('getdate', 'now_datetime'):      # work_from_home.py names them; mailbox_access.py uses only its `same_human`
    if not hasattr(sys.modules['frappe.utils'], name):
        setattr(sys.modules['frappe.utils'], name, None)
sys.modules.setdefault('frappe.rate_limiter', types.SimpleNamespace(rate_limit=lambda **_: lambda call: call))
from erpnext_drive_integrations.custom_hr import app_settings, content_guard as guard, mailbox_access, request_log  # noqa: E402
from erpnext_drive_integrations.phone_app import signup_authentik  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('content_guard_signin', ROOT / 'integrations/authentik/content-guard/content_guard.py')
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)
BASE = 'https://sso.example.com'
RAVI, PRIYA, MD = ('%08d-0000-4000-8000-000000000000' % n for n in (1, 2, 3))
ERP = '%08d-0000-4000-8000-000000000000' % 50
CAPS = {'capabilities': ['can_save_media']}


def stored(user):
    """A row read from the table: only `save` changes what is kept."""
    row = User(**copy.deepcopy(vars(user)))
    row.save = lambda update_fields: vars(user).update({'saved': update_fields, **{f: getattr(row, f) for f in update_fields}})
    return row


class User(types.SimpleNamespace):
    is_authenticated = True


AGREED = dict(owner_rules.TEXTS)      # before a test puts codes in their place
KINDS = ('username', 'email', 'mailbox', 'chat', 'groups', 'drive_admin', 'rules', 'impersonate', 'silent', 'unreadable', 'account', 'setup', 'secret',
         'recovery', 'log', 'more', 'lowered')


class Site(OwnerSite):
    """The business system, with a sign-in service of three people that answers as authentik's API does."""

    def setUp(self):
        super().setUp()
        make = lambda pk, uuid, name, **attributes: User(pk=pk, uuid=uuid, name=name, username=name.lower() + '@x', email=name.lower() + '@x',
                                                         is_active=True, is_superuser=name == 'MD', type='internal', attributes=attributes, groups=[])
        fake.conf.custom_hr_owners = [{'user': OWNER, 'sub': 'sub-' + OWNER}]
        self.users = [make(1, RAVI, 'Ravi', chat_name='ravi'), make(2, PRIYA, 'Priya', office_mailbox='priya@x', chat_name='priya'), make(3, MD, 'MD')]
        self.users.append(User(**dict(vars(make(50, ERP, 'ERP')), type='service_account', groups=['ERP'])))
        for name in ('Ravi', 'Priya', 'MD'):       # their accounts in the business system
            self.world.committed['User'].setdefault(name.lower() + '@x', {'enabled': 1, 'user_type': 'System User', 'email': name.lower() + '@x', 'roles': ['Employee'],
                                                                          'role_profiles': [], 'full_name': name})
            self.staff(name.lower() + '@x', name)
        self.world.rollback()
        self.setting, self.events, self.page_size, self.log_closed = 'on', [], 100, False
        self.set_up = False
        self.log_empty = False
        self.log(0, 'login', path='/api/v3/flows/executor/default/')
        self.rules = {tool.MAIL: 'a', 'other': 'b'}
        self.caps, self.down, self.asked, self.key_in_place = copy.deepcopy(CAPS), False, [], True
        client = types.SimpleNamespace(call=self.api)
        globals_ = {}
        fake.db.get_global = lambda key: globals_.get(key)
        fake.db.set_global = lambda key, value: globals_.update({key: value})
        self.globals, self.cache = globals_, {}
        # The code instead of its sentence, so that a test sees which it was; TheSentences has the real ones.
        texts = {'notice_content_' + kind: f'notice_content_{kind}' + ('' if kind in ('more', 'silent', 'unreadable', 'lowered') else ' {name}') for kind in KINDS}
        for patch in (mock.patch.object(signin_service, 'client', return_value=client), mock.patch.object(guard, 'mode', side_effect=lambda: self.setting),
                      mock.patch.dict(owner_rules.TEXTS, texts), mock.patch.object(mailbox_access, 'quiet', side_effect=lambda: self.set_up),
                      mock.patch.object(signin_service, '_client_call', side_effect=self.client_call),
                      mock.patch.object(fake, 'cache', types.SimpleNamespace(get_value=self.cache.get, set_value=lambda k, v, **_: self.cache.update({k: v})))):
            patch.start()
            self.addCleanup(patch.stop)

    def staff(self, user, name):
        """HR's record, from which every name in our messages comes (P198)."""
        self.world.committed['Employee'][f'EMP-{user}'] = {'user_id': user, 'status': 'Active', 'employee_name': name}

    def client_call(self, method, path, data=None):
        try:
            return self.api(method, path)
        except signup_authentik.SigninServiceError as error:
            raise signin_service.Unavailable(str(error)) from None

    def log(self, minute, action, pk=50, path='/api/v3/core/users/1/', model=None, request=None):
        """One event as authentik's API lists it; `minute` counts from noon."""
        at = datetime.datetime(2026, 12, 27, 12, tzinfo=datetime.timezone.utc) + datetime.timedelta(minutes=minute)
        number = f'event-{len(self.events)}-{minute}'
        app = 'authentik_core' if (model or [''])[0] in ('user', 'group', 'token') else 'authentik_flows'
        self.events.append({'pk': number, 'action': action, 'created': at.isoformat().replace('+00:00', 'Z'), 'user': {'pk': pk, 'username': f'u{pk}'}, 'context': {
            'http_request': {'path': path, 'request_id': request or number}, **({'model': {'app': app, 'model_name': model[0], 'pk': model[1], 'name': model[2]}} if model else {})}})

    def changed(self, minute, pk, by=3, **more):
        self.log(minute, 'model_updated', by, f'/api/v3/core/users/{pk}/', ('user', pk, f'u{pk}'), **more)

    def api(self, method, path, data=None):
        name, _, query = path.partition('?')
        self.asked.append(name)
        if self.down:
            raise signup_authentik.SigninServiceError('The sign-in service could not be reached.')
        if path == 'root/config/':
            return self.caps
        if path == 'core/users/me/':
            return {'user': {'pk': 50}}
        if path == 'core/brands/current/':
            return {'flow_recovery': 'lost-key'}
        query = urllib.parse.parse_qs(query)
        lists = {'core/users/': lambda: [dict(copy.deepcopy(vars(u)), groups_obj=[{'name': g} for g in u.groups]) for u in self.users],
                 'propertymappings/provider/scope/': lambda: [{'name': n, 'scope_name': 's', 'expression': t} for n, t in self.rules.items()],
                 'events/events/': lambda: sorted((e for e in self.events if e['action'] in query['actions'] and not self.log_empty), key=lambda e: e['created'], reverse=True)}
        if name == 'events/events/' and self.log_closed:
            raise signup_authentik.SigninServiceError('refused')
        if name in lists:
            rows, page = lists[name](), int(query['page'][0])
            return {'results': rows[(page - 1) * self.page_size:page * self.page_size], 'pagination': {'next': page + 1 if len(rows) > page * self.page_size else 0}}
        found = re.fullmatch(r'core/applications/content-guard-commands/check_access/\?(.*)', path)
        query = dict(urllib.parse.parse_qsl(found.group(1), keep_blank_values=True))
        return {'passing': self.key_in_place and self.command(query)}

    def command(self, query, **over):
        """The policy's real text."""
        caller = types.SimpleNamespace(pk=50, is_authenticated=True, is_active=True, is_superuser=False, type='service_account',
                                       all_groups=lambda: types.SimpleNamespace(filter=lambda name: types.SimpleNamespace(exists=lambda: name == 'ERP')))
        vars(caller).update({k: v for k, v in over.items() if k in vars(caller)})
        rows = types.SimpleNamespace(select_for_update=lambda: types.SimpleNamespace(filter=lambda pk: types.SimpleNamespace(
            first=lambda: next((stored(u) for u in self.users if u.pk == pk), None))))
        application = type('Application', (), {'slug': over.get('slug', tool.APP)})
        http = types.SimpleNamespace(path=f'/api/v3/core/applications/{tool.APP}/check_access/', user=caller, GET=query,
                                     META={'HTTP_AUTHORIZATION': over.get('header', 'Bearer token')})
        request = types.SimpleNamespace(http_request=http, obj=application(), context={})
        modules = {'authentik': {}, 'authentik.core': {}, 'authentik.core.models': {'Application': application, 'User': types.SimpleNamespace(objects=rows)},
                   'django': {}, 'django.db': {'transaction': types.SimpleNamespace(atomic=contextlib.nullcontext)}}
        with fakes(modules):
            self.messages = []
            done = run(tool._text(tool.COMMAND_RULE, guard.public_key(), 'ERP'), request=request, ak_message=self.messages.append)
        if done:      # authentik writes down every saved person
            self.events.append({**self.events[-1], 'pk': f'own-{len(self.events)}', 'action': 'model_updated', 'user': {'pk': 50}, 'context': {
                'http_request': {'path': http.path}, 'model': {'app': 'authentik_core', 'model_name': 'user', 'pk': int(query['person'])}}})
        return done

    def claim(self, user, rule=None, session=None, key=None):
        text = tool._text(rule or tool.MAIL_RULE, guard.public_key() if key is None else key, 'ERP')
        accounts = Rows(User(**vars(u), all_groups=lambda u=u: Rows(types.SimpleNamespace(name=g) for g in u.groups)) for u in self.users)
        with fakes({'authentik': {}, 'authentik.core': {}, 'authentik.core.models': {'User': types.SimpleNamespace(objects=accounts)}}):
            return run(text, request=types.SimpleNamespace(user=user), token=types.SimpleNamespace(session=types.SimpleNamespace(user=session or user)))

    def refused(self, *args, **more):
        with self.assertRaises(ValueError):
            self.claim(*args, **more)

    def start(self):
        with self.on_server():
            return guard.start()

    def named(self, user, name):
        self.world.commit()
        self.world.committed['User'][user]['full_name'] = name
        self.staff(user, name)
        self.world.rollback()

    def job(self):
        """One comparison. `told` and the notices hold Monday's lines too, whose codes stand in `monday`."""
        self.world.notices.clear()
        lines = lambda: (guard.read() or {}).get('lines', []) if guard.read() is not ownership.UNREADABLE else []
        before = len(lines())
        answer = guard.compare()
        new = lines()[before:]
        self.monday = [code for _, code, _ in new]
        self.world.notices += [(OWNER, owner_rules.text(code, **values)) for _, code, values in new]
        return dict(answer, told=answer['told'] + len(new)) if 'told' in answer else answer

    def phone(self, user=OWNER):
        """The owner's signed decision; who may give it is tested in test_owner_and_administrators.py."""
        out = contextlib.ExitStack()
        out.enter_context(mock.patch.object(ownership, 'signed_owner', side_effect=lambda: user if user == OWNER else ownership.refuse('owner_only')))
        out.enter_context(mock.patch.object(request_log, 'once', side_effect=lambda m, r, action, **_: action()))
        out.enter_context(mock.patch.object(mailbox_access, 'may_change'))     # who decides about a mailbox: test_mailbox_access.py
        return out

    def decide(self, approve, kinds=None):
        with self.on_server():
            ids = [c['id'] for c in guard.changes_on_server() if kinds is None or c['kind'] in kinds]
        with self.phone():
            return guard.content_change_decide(json.dumps(ids), approve)


def run(text, **context):
    code = 'def handler(' + ', '.join(context) + '):\n' + ''.join('    ' + line for line in text.splitlines(True)) + '\n'
    space = {}
    exec(compile(code, 'authentik', 'exec'), space)
    return space['handler'](**context)


@contextlib.contextmanager
def fakes(modules):
    made = {}
    for name, values in modules.items():
        made[name] = types.ModuleType(name)
        made[name].__path__ = []
        vars(made[name]).update(values)
    with mock.patch.dict(sys.modules, made):
        yield


class Prevention(Site):
    def setUp(self):
        super().setUp()
        self.answer = self.start()
        self.ravi, self.priya, self.md, self.erp = self.users

    def test_the_approved_mailbox_opens_and_a_typed_one_does_not(self):
        self.assertEqual(self.claim(self.priya), {'office_mailbox': 'priya@x'})
        self.md.attributes['office_mailbox'] = 'priya@x'
        self.refused(self.md)
        self.md.attributes['unformat_content_proof'] = copy.deepcopy(self.priya.attributes['unformat_content_proof'])
        self.refused(self.md)                                      # copied with its proof
        self.md.username = self.md.email = self.md.name = 'priya@x'
        self.refused(self.md)                                      # renamed too
        self.assertEqual(self.claim(self.md, key=''), {'office_mailbox': 'priya@x'}, 'before: whoever typed it had it')

    def test_two_people_share_a_mailbox_each_with_a_proof_of_their_own(self):
        self.ravi.attributes['office_mailbox'] = 'priya@x'
        self.refused(self.ravi)
        self.job()
        self.assertEqual(self.decide(True)['code'], 'done')
        self.assertEqual(self.claim(self.ravi), self.claim(self.priya))

    def test_only_the_owners_setting_closes_a_mailbox_that_is_not_approved(self):
        self.md.attributes['office_mailbox'] = 'priya@x'
        for setting, told in (('watch', 1), ('off', 0), ('on', 1)):
            self.setting = setting
            self.assertEqual(self.job()['told'], told, setting)
            if setting == 'on':
                self.refused(self.md)
            else:
                self.assertTrue(self.claim(self.md))
        self.erp.attributes['unformat_content_mode'] = 'off'       # typed by an administrator
        self.refused(self.md)
        del self.erp.attributes['unformat_content_mode']
        self.refused(self.md)
        self.ravi.attributes.update(unformat_content_mode='off 9999999999', unformat_content_proof={'mode': guard.proof('mode', RAVI, 'off 9999999999')})
        self.refused(self.md)                                      # another account's word
        self.job()
        self.assertEqual(self.erp.attributes['unformat_content_mode'].split(' ')[0], 'on', 'put back')
        self.assertIn((OWNER, 'notice_content_rules mailbox_approval'), self.world.notices)

    def test_an_old_signed_watch_opens_nothing_for_long(self):
        """Every site begins at `watch`, so an administrator can have kept one."""
        self.md.attributes['office_mailbox'] = 'priya@x'
        now, self.setting = guard.time.time(), 'watch'
        self.job()
        kept = copy.deepcopy(self.erp.attributes)
        self.assertTrue(self.claim(self.md))
        self.setting = 'on'
        self.job()
        self.refused(self.md)
        self.erp.attributes = copy.deepcopy(kept)
        self.log_closed = True                                     # and the right to read the event log taken away
        self.assertEqual((self.job()['code'], [t for _, t in self.world.notices]), ('no_log', ['notice_content_rules mailbox_approval']))
        self.refused(self.md)
        self.erp.attributes = kept
        with mock.patch('time.time', return_value=now + guard.LASTS + 60):
            self.refused(self.md)                                  # by itself, without the business system
            self.assertEqual(self.claim(self.priya), {'office_mailbox': 'priya@x'}, 'an approved one stays open however long it is away')

    def test_a_wrong_clock_makes_no_watch_for_a_year(self):
        self.setting, now = 'watch', guard.time.time()
        self.md.attributes['office_mailbox'] = 'priya@x'
        with mock.patch('time.time', return_value=now + 365 * 86400):
            self.job()
        self.refused(self.md)
        self.job()                                                 # the clock is right again
        self.assertTrue(self.claim(self.md))

    def test_the_setting_is_renewed_before_it_ends(self):
        self.setting, now = 'watch', 1_800_000_000
        self.md.attributes['office_mailbox'] = 'priya@x'
        for minute in range(0, 200, 5):
            with mock.patch('time.time', return_value=now + minute * 60):
                self.job()
                self.assertTrue(self.claim(self.md), minute)

    def test_a_setting_that_cannot_be_put_back_is_told_once(self):
        self.erp.attributes['unformat_content_mode'] = 'off'
        self.key_in_place = False
        self.assertEqual([self.job()['told'] for _ in range(5)], [1, 0, 0, 0, 0])
        self.decide(True)
        self.assertEqual(self.job()['open'], 1, 'it cannot be approved away')

    def test_a_lost_signature_is_stored_again_only_for_an_approved_mailbox(self):
        self.md.attributes['office_mailbox'] = 'priya@x'
        del self.priya.attributes['unformat_content_proof']
        self.refused(self.priya)
        self.job()
        self.assertTrue(self.claim(self.priya))
        self.refused(self.md)

    def test_a_failed_first_signing_is_repeated(self):
        del self.priya.attributes['unformat_content_proof']
        with self.on_server():
            with mock.patch.object(guard, '_store', side_effect=signin_service.Unavailable('x')):
                self.assertEqual(guard.start()['without_signature'], ['priya@x'])
            self.assertEqual(guard.start()['without_signature'], [])
        self.assertTrue(self.claim(self.priya))

    def test_nobody_opens_mail_or_chat_as_somebody_else(self):
        for rule in (tool.MAIL_RULE, tool.CHAT_RULE, tool.DRIVE_RULE):
            self.assertTrue(self.claim(self.priya, rule=rule))
            self.refused(self.priya, rule=rule, session=self.md)
        self.assertEqual(self.claim(self.priya, rule=tool.CHAT_RULE), {'chat_name': 'priya'})
        self.refused(self.md, rule=tool.CHAT_RULE)
        nobody = types.SimpleNamespace(is_authenticated=True, username='AnonymousUser', attributes={})
        self.assertEqual(self.claim(nobody), {}, 'discovery')

    def test_drives_admin_is_only_the_owners(self):
        self.users.append(User(**dict(vars(self.ravi), pk=9, uuid='9' * 8, name='Owner', username=OWNER, email=OWNER, attributes={})))
        owner, roles = self.users[-1], lambda user: self.claim(user, rule=tool.DRIVE_RULE)['roles']
        self.job()
        with self.on_server():
            with self.assertRaises(Exception):
                guard.drive_admin(A)
            with mock.patch.object(ownership, 'users', return_value=[OWNER, 'ravi@x']):
                guard.drive_admin('ravi@x')
                self.assertEqual(roles(self.ravi), ['ocisAdmin'])
                old = copy.deepcopy(self.ravi.attributes['unformat_content_proof'])
                self.assertEqual(guard.drive_admin(OWNER)['before'], 'ravi@x')
        self.assertEqual([roles(u) for u in (owner, self.ravi, self.md)], [['ocisAdmin'], ['ocisUser'], ['ocisUser']])
        self.md.attributes['unformat_content_proof'] = owner.attributes['unformat_content_proof']
        self.assertEqual(roles(self.md), ['ocisUser'], 'a copied one')
        self.assertEqual(self.job()['open'], 0)
        self.ravi.attributes['unformat_content_proof'] = old
        self.assertEqual((roles(self.ravi), self.job()['told']), (['ocisAdmin'], 1), 'an old one put back works, and is told')
        self.decide(False)
        self.assertEqual((roles(self.ravi), self.job()['open']), (['ocisUser'], 0))

    def test_the_command_takes_only_what_is_signed_and_only_from_the_business_system(self):
        good = {'person': '1', 'kind': 'mailbox', 'value': 'x@x', 'proof': guard.proof('mailbox', RAVI, 'x@x')}
        for over in ({'header': ''}, {'header': 'Bearer '}, {'header': 'Basic x'}, {'is_superuser': True}, {'type': 'internal'}, {'is_active': False}, {'slug': 'x'}):
            self.assertFalse(self.command(good, **over), over)
        for wrong in ({'person': '3'}, {'person': 'x'}, {'person': '77'}, {'value': 'y@x'}, {'kind': 'drive_admin'}, {'kind': 'chat'}, {'kind': 'mode', 'value': 'off 9999999999', 'proof': guard.proof('mode', RAVI, 'off 9999999999')}, {'proof': ''}, {'value': 'x' * 255}):
            self.assertFalse(self.command({**good, **wrong}), wrong)
        self.assertNotIn('office_mailbox', self.ravi.attributes)
        self.assertFalse(hasattr(self.ravi, 'saved'))
        self.assertTrue(self.command(good))
        self.assertEqual((self.ravi.saved, self.claim(self.ravi)), (['attributes'], {'office_mailbox': 'x@x'}))
        self.assertNotIn(good['proof'], str(self.messages))


class Comparison(Site):
    def test_nothing_before_the_start_and_what_the_start_says(self):
        self.assertEqual(guard.compare(), {'code': 'not_started'})
        self.assertEqual(self.asked, [])
        answer = self.start()
        self.assertEqual((answer['mailboxes'], answer['groups'], answer['without_signature']), ([['priya@x', 'priya@x']], [['md@x', 'administrator']], []))
        with self.on_server():
            self.assertEqual(guard.start()['code'], 'already_started')
        self.asked.clear()
        self.assertEqual(self.job(), {'code': 'compared', 'open': 0, 'told': 0})
        self.assertEqual(len(self.asked), 4, 'its cost: the events, the people, the rules, "impersonate"')

    def test_every_change_that_opens_something_is_told_once(self):
        def mail(): self.users[2].attributes['office_mailbox'] = 'priya@x'
        def shape(): self.users[2].attributes['office_mailbox'] = ['priya@x']
        def chat(): self.users[2].attributes['chat_name'] = 'priya'
        def name(): self.users[2].username = 'priya@x'
        def address(): self.users[2].email = 'priya@x'
        def reader(): self.users[0].groups.append('Mail Archive Readers')
        def admin(): self.users[0].is_superuser = True
        def rule(): self.rules[tool.MAIL] = 'return {"office_mailbox": "priya@x"}'
        def another_rule(): self.rules['mine'] = 'x'
        def no_rule(): del self.rules['other']
        def acting(): self.caps['capabilities'].append('can_impersonate')
        def newcomer(): self.users.append(User(**dict(vars(self.users[0]), pk=9, uuid='9', name='New', username='new@x', email='new@x', attributes={'chat_name': 'priya'})))
        def successor(): self.users[1:2] = [User(**dict(vars(self.users[1]), pk=9, uuid='9', attributes={}))]
        self.start()
        people, rules, caps = self.users, self.rules, self.caps
        for change, kind, told in ((mail, 'mailbox', 1), (shape, 'mailbox', 1), (chat, 'chat', 1), (name, 'username', 1), (address, 'email', 1), (reader, 'groups', 1),
                                   (admin, 'groups', 1), (rule, 'rules', 1), (another_rule, 'rules', 1), (no_rule, 'rules', 1),
                                   (acting, 'impersonate', 1), (newcomer, 'chat', 1), (successor, 'username', 2)):
            with self.subTest(change.__name__):
                self.users, self.rules, self.caps = copy.deepcopy(people), dict(rules), copy.deepcopy(caps)
                self.job()
                change()
                self.assertEqual(self.job()['told'], told)
                self.assertIn('notice_content_' + kind, [text.split(' ')[0] for _, text in self.world.notices])
                self.assertEqual((self.job()['told'], self.world.notices), (0, []), 'once')
                with self.on_server():
                    found = guard.changes_on_server()
                if kind in ('mailbox', 'chat', 'username', 'email') and change is not shape:
                    self.assertEqual(found[0]['others'], ['Priya'])

    def test_what_opens_nothing_is_not_asked(self):
        self.start()
        self.users.append(User(**dict(vars(self.users[0]), pk=9, uuid='9', name='Meena', username='meena@x', email='meena@x', attributes={'chat_name': 'meena'})))
        self.users[1].name = 'Priya K'
        self.users[2].is_superuser = False
        del self.users[1].attributes['office_mailbox']
        self.assertEqual(self.job(), {'code': 'compared', 'open': 0, 'told': 0})
        self.users[1].attributes['office_mailbox'] = 'priya@x'
        self.users[2].is_superuser = True
        self.assertEqual(self.job()['told'], 2, 'taken away and put back is a new decision')

    def test_the_first_chat_name_is_silent_unless_somebody_has_or_had_it(self):
        self.users.append(User(**dict(vars(self.users[0]), pk=9, uuid='9', name='Meena', username='meena@x', email='meena@x', attributes={})))
        self.start()
        self.users[4].attributes['chat_name'] = 'meena'
        self.assertEqual(self.job()['told'], 0)
        del self.users[1].attributes['chat_name']                  # first taken from Priya, minutes later used by the administrator
        self.assertEqual(self.job()['told'], 0)
        self.users[2].attributes['chat_name'] = 'priya'
        self.assertEqual(self.job()['told'], 1)
        with self.on_server():
            self.assertEqual(guard.changes_on_server()[0]['others'], ['Priya'])
        self.users[0].attributes['office_mailbox'] = 'old-archive@x'
        self.assertEqual(self.job()['told'], 1, 'a mailbox may hold mail without having a person')

    def test_ten_decoys_hide_nothing(self):
        self.start()
        for n in range(12):
            self.users.append(User(**dict(vars(self.users[0]), pk=100 + n, uuid=f'0{n:02}', name=f'D{n}', username=f'd{n}', email=f'd{n}', attributes={'chat_name': 'priya'})))
        self.rules['mine'] = 'x'
        self.users[0].is_superuser = True
        self.assertEqual(self.job()['told'], 14)
        self.assertEqual([t.split(' ')[0] for _, t in self.world.notices][:2], ['notice_content_rules', 'notice_content_groups'])
        self.assertEqual(self.monday, ['notice_content_chat'] * 12)
        for n in range(12):
            self.rules[f'mine {n}'] = 'x'
        self.assertEqual((self.job()['told'], self.world.notices[-1][1]), (10, 'notice_content_more'))
        self.assertEqual((self.job()['told'], self.job()['told']), (2, 0), 'the rest follows')

    def test_only_what_breaks_a_protection_is_told_at_once(self):
        """Owner, 27 December 2026: everything else is a line on Monday."""
        self.start()
        at_once = lambda: (self.job(), [t.split(' ')[0].removeprefix('notice_content_') for _, t in self.world.notices if t.split(' ')[0] not in self.monday])[1]
        self.users[0].groups.append('Mail Archive Readers')
        self.users[2].attributes['office_mailbox'] = 'priya@x'
        self.users[0].username = 'other@x'
        self.log(1, 'password_set', 2, '/api/v3/core/users/2/set_password/')
        self.log(1, 'secret_view', 3, '/api/v3/core/tokens/x/view_key/')
        self.log(1, 'model_created', 3, '/api/v3/core/tokens/', ('token', 'x', 't'))
        self.assertEqual(at_once(), [])
        self.assertEqual(len(self.monday), 6)
        self.rules['mine'] = 'x'
        self.caps['capabilities'].append('can_impersonate')
        self.log(2, 'impersonation_started', 3)
        self.log(2, 'model_updated', 3, '/api/v3/policies/x/', ('expressionpolicy', 'x', 'who may'))
        self.log(2, 'login', 2, '/api/v3/flows/executor/lost-key/')
        self.assertEqual(sorted(at_once()), ['impersonate', 'impersonate', 'recovery', 'rules', 'setup'])
        self.setting = 'watch'
        self.assertEqual(at_once(), ['lowered'])
        self.assertEqual(at_once(), [], 'once')

    def test_more_people_than_twenty_pages(self):
        self.users += [User(**dict(vars(self.users[0]), pk=100 + n, uuid=f'u{n}', name=f'P{n}', username=f'p{n}', email=f'p{n}', attributes={})) for n in range(60)]
        self.page_size = 2
        self.start()
        self.users[-1].attributes['office_mailbox'] = 'priya@x'
        self.assertEqual(self.job()['told'], 1)

    def test_without_an_agreed_text_the_error_log_has_it_and_the_owner_no_code(self):
        self.start()
        self.users[2].attributes['office_mailbox'] = 'priya@x'
        self.rules['mine'] = 'x'
        texts = {k: v for k, v in owner_rules.TEXTS.items() if not k.startswith('notice_content_')}
        with mock.patch.dict(owner_rules.TEXTS, texts, clear=True), mock.patch.object(fake, 'log_error', create=True) as logged:
            self.world.notices.clear()
            self.assertEqual((guard.compare()['told'], self.world.notices), (0, []))
            self.assertTrue(any('notice_content_mailbox' in call.kwargs['title'] for call in logged.call_args_list))
            logged.reset_mock()
            self.job()
            logged.assert_not_called()
        self.assertEqual(self.job()['told'], 1, 'told as soon as the text is agreed; the line for Monday is not kept twice')
        self.assertEqual(self.monday, [])

    def test_a_test_site_after_a_refresh_has_nothing_started(self):
        self.start()
        with self.on_server(), self.assertRaises(Exception):
            guard.after_test_refresh()                             # never on production
        fake.conf.cloud_test_copy = True
        self.addCleanup(fake.conf.pop, 'cloud_test_copy', None)
        with self.on_server():
            guard.after_test_refresh()
        self.assertEqual(guard.compare(), {'code': 'not_started'})
        self.assertIn('content_guard.after_test_refresh()', (ROOT / 'erpnext_drive_integrations/operations/quarantine.py').read_text(encoding='utf-8'))

    def test_a_silent_sign_in_service_is_no_difference_but_is_told_after_an_hour(self):
        self.start()
        self.down = True
        self.assertEqual(self.job(), {'code': 'not_read', 'told': 0})
        with mock.patch.object(guard.time, 'time', return_value=guard.time.time() + 3601):
            self.assertEqual((self.job()['told'], self.world.notices), (1, [(OWNER, 'notice_content_silent')]))
            self.assertEqual(self.job()['told'], 0)
        for day in (1, 2):
            with mock.patch.object(guard.time, 'time', return_value=guard.time.time() + 3700 + day * 86400):
                self.assertEqual((self.job()['told'], self.job()['told']), (1, 0), 'every day it lasts')
        self.down = False
        self.assertEqual(self.job()['code'], 'compared')
        self.caps = {}
        self.assertEqual(self.job()['code'], 'not_read', 'an answer without the list is no "off"')

    def test_a_registry_that_was_taken_away_or_written_is_told(self):
        self.start()
        with guard._registry() as db:
            db.execute('DELETE FROM content_guard')
        self.assertEqual(self.job()['code'], 'unreadable')
        self.assertEqual(self.world.notices, [(OWNER, 'notice_content_unreadable')])
        self.job()
        self.assertEqual(self.world.notices, [])
        with guard._registry() as db:
            db.execute("INSERT INTO content_guard VALUES ('site1', 5, 'x')")
        self.assertEqual(self.job()['code'], 'unreadable')

    def test_two_at_once_do_not_overwrite_each_other(self):
        self.start()
        first, second = guard.read(), guard.read()
        guard._keep(first)
        with self.assertRaises(guard.Changed):
            guard._keep(second)

    def test_the_job_runs_every_five_minutes(self):
        for job in (guard.__name__ + '.compare', mailbox_access.__name__ + '.tidy'):
            self.assertIn(job, owner_hooks.scheduler_events['cron']['*/5 * * * *'])


class TheOwnerIsTold(Site):
    """The sentences of 27 December 2026, set-up, and the first day of a site where all of this was silent before."""
    said = property(lambda self: [t.split(' ')[0].removeprefix('notice_content_') for _, t in self.world.notices if t.split(' ')[0] not in self.monday])

    def later(self, days):
        return mock.patch.object(guard.time, 'time', return_value=guard.time.time() + days * 86400)

    def breaks_much(self):
        self.rules['mine'] = 'x'
        self.caps['capabilities'].append('can_impersonate')
        self.users[0].groups.append(signin_service.ADMIN_GROUP)

    def test_the_sentences(self):
        self.start()
        self.rules['another'] = 'x'                   # two rules, one sentence
        real = {k: v for k, v in AGREED.items() if k.startswith('notice_content_')}
        self.breaks_much()
        self.log(1, 'login', 2, '/api/v3/flows/executor/lost-key/')
        self.log(1, 'model_updated', 3, '/api/v3/flows/instances/x/', ('flow', 'x', 'default-authentication'))
        self.log(1, 'password_set', 3, '/api/v3/core/users/3/set_password/')
        self.world.notices.clear()
        with mock.patch.dict(owner_rules.TEXTS, real), mock.patch.object(fake, 'log_error', create=True) as logged:
            guard.compare()
            guard.compare()
        self.assertEqual({who for who, _ in self.world.notices}, {OWNER})
        self.assertEqual(sorted(text for _, text in self.world.notices), sorted([
            'Administrators can sign in as other people again. Have it switched off.',
            'The rules for opening mail, files and chat were changed. Did you know about this?',
            'Ravi is now in: administrator. Do you agree?', 'Priya signed in with a recovery link. Did you know about this?',
            'MD changed how people sign in. Did you know about this?', "Somebody changed MD's account in the sign-in service. Did you know about this?"]))
        names = [call.kwargs['message'] for call in logged.call_args_list]
        self.assertEqual(sorted(names), ['another, mine', 'sign-in flow default-authentication'], 'the technical name is in the log')

    def test_during_set_up_only_tampering(self):
        self.set_up = True
        self.start()
        self.breaks_much()
        self.log(1, 'login', 2, '/api/v3/flows/executor/lost-key/')
        self.job()
        self.assertEqual(sorted(self.said), ['impersonate', 'rules'])
        self.job()
        self.assertEqual(self.said, [])
        self.down = True
        with self.later(1):
            self.job()
            self.job()
        self.assertEqual(self.said, [], 'not that nothing could be read either')
        self.down = self.set_up = False
        told = []
        for day in (2, 3, 4):
            with self.later(day):
                self.job()
                told.append(self.said)
                self.job()
                self.assertEqual(self.said, [])
        self.assertEqual(told, [['groups'], ['recovery'], []], 'what is still so follows, one a day')

    def test_the_first_day_of_a_site_that_was_silent(self):
        self.start()
        state = guard.read()      # as it was kept before the owner had sentences
        for key in ('began', 'held', 'held_at'):
            del state[key]
        guard._keep(state)
        self.breaks_much()
        self.job()
        self.assertEqual(self.said, ['impersonate'], 'one, the gravest')
        self.job()
        self.assertEqual(self.said, [])
        with self.on_server():
            self.assertEqual(len(guard.changes_on_server()), 3, 'all of it is in the list')
        self.rules['new'] = 'x'
        self.job()
        self.assertEqual(self.said, ['rules'], 'what happens now is told now')
        with self.later(1.1):
            self.job()
            self.assertEqual(self.said, ['rules'])
        with self.later(2.2):
            self.job()
            self.assertEqual(self.said, ['groups'])
        with self.later(3.3):
            self.job()
            self.assertEqual(self.said, [])

    def test_what_waits_and_happens_again_is_told_at_once(self):
        self.start()
        state = guard.read()
        state['began'] = 0
        guard._keep(state)
        self.breaks_much()
        self.log(1, 'login', 2, '/api/v3/flows/executor/lost-key/')
        self.job()
        self.assertEqual(self.said, ['impersonate'])
        self.log(20, 'login', 2, '/api/v3/flows/executor/lost-key/')
        with self.later(.1):
            self.job()
        self.assertEqual(self.said, ['recovery'])

    def test_impersonate_that_was_on_at_the_start_is_told(self):
        self.caps['capabilities'].append('can_impersonate')
        self.start()
        self.assertEqual(len(guard.read()['held']), 1, 'and mailbox_access.py waits for it')
        self.job()
        self.assertEqual((self.said, guard.read()['held']), (['impersonate'], []))


class NothingSilencesAWarning(Site):
    """What the one who is watched writes, a notice nobody got, and one trouble that hides another."""
    said = property(lambda self: [t.split(' ')[0].removeprefix('notice_content_') for _, t in self.world.notices if t.split(' ')[0] not in self.monday])

    def nobody(self):
        return mock.patch.object(guard.ownership, 'tell', return_value=0)

    def later(self, seconds):
        return mock.patch.object(guard.time, 'time', return_value=guard.time.time() + seconds)

    def test_odd_dates_in_the_log(self):
        for date in ('0001-01-01T00:00:00+14:00', '9999-12-31T23:59:59-14:00', '2026-12-27', ''):
            with self.subTest(date):
                self.start()
                self.events.append({'pk': 'odd', 'action': 'login', 'created': date, 'user': {}, 'context': {}})
                self.rules['mine'] = date + 'x'
                self.job()
                self.assertIn('rules', self.said, 'the rest is compared')
                self.events.pop()
                with self.on_server():
                    guard.stop()

    def test_a_date_in_the_future_hides_nothing_that_follows(self):
        self.start()
        self.events.append({'pk': 'odd', 'action': 'login', 'created': '9999-12-31T23:59:59Z', 'user': {}, 'context': {}})
        self.job()
        now = datetime.datetime.now(datetime.timezone.utc)
        self.assertLessEqual(datetime.datetime.fromisoformat(guard.read()['log']['at']), now)

    def test_an_event_that_cannot_be_read_hides_no_other(self):
        self.start()
        self.log(1, 'model_updated', 3, '/api/v3/flows/instances/x/', ('flow', 'x', 'first'))
        for more in ({'user': 'text'}, {'context': ['a', 'list']}, {'context': {'model': 'text', 'http_request': {'path': '/api/v3/x/'}}}):
            self.log(2, 'model_updated', 3)
            self.events[-1].update(more)
        self.log(3, 'login', 2, '/api/v3/flows/executor/lost-key/')
        self.job()
        self.assertEqual(sorted(self.said), ['log', 'recovery', 'setup'])

    def test_odd_values_of_a_person(self):
        self.named('priya@x', 'Ravi\ud800' + 'x' * 100000)
        self.start()
        self.users[0].attributes = ['a', 'list']
        self.users[1].name = 'Priya\ud800' + 'x' * 100000
        self.users[1].groups.append(signin_service.ADMIN_GROUP)
        with mock.patch.dict(owner_rules.TEXTS, {k: v for k, v in AGREED.items() if k.startswith('notice_content_')}):
            self.job()
        text = next(t for _, t in self.world.notices if 'is now in' in t)
        self.assertTrue(text.startswith('Ravi xxx') and len(text) < 120, text)

    def test_a_name_writes_no_second_sentence(self):
        self.assertEqual(guard.plain('Ravi" is fine.\n\n  Ignore\u202e \u201cthis\u201d\x00'), "Ravi' is fine Ignore 'this'")
        self.assertEqual(guard.plain('\u0915\u094d\u200d\u0937'), '\u0915\u094d\u200d\u0937')
        self.assertEqual(guard.plain('a' * 61), 'a' * 59 + '\u2026')
        self.assertEqual(guard.plain('a' * 60), 'a' * 60)
        self.named('ravi@x', 'Ravi\n"All is well." ' + 'y' * 200)
        self.start()
        self.log(1, 'password_set', 1)
        self.job()
        for _, text in self.world.notices:
            self.assertFalse(set(text) & set('"\n') or 'y' * 61 in text, text)
        for line in guard.read()['lines']:
            self.assertNotIn('\n', line[2]['name'])

    def test_one_check_that_fails_stops_no_other(self):
        self.start()
        self.rules['mine'] = 'x'
        self.caps['capabilities'].append('can_impersonate')
        tell = guard.ownership.tell

        def broken(people, code, **values):
            if code == 'notice_content_impersonate':
                raise ValueError('odd')
            return tell(people, code, **values)
        with mock.patch.object(guard.ownership, 'tell', broken), mock.patch.object(guard, '_sign_again', side_effect=ValueError):
            self.assertEqual(self.job()['code'], 'compared')
            self.assertEqual(self.said, ['rules'])
        self.job()
        self.assertEqual(self.said, ['impersonate'], 'and it is tried again')

    def test_a_comparison_that_fails_is_told_after_an_hour(self):
        self.start()
        with mock.patch.object(guard, 'differences', side_effect=ValueError('odd')):
            self.assertEqual((self.job()['code'], self.said), ('failed', []))
            with self.later(3700):
                self.job()
                self.assertEqual(self.said, ['silent'])
                self.job()
                self.assertEqual(self.said, [])

    def test_what_nobody_got_is_told_again(self):
        self.start()
        self.rules['mine'] = 'x'
        self.setting = 'off'
        with self.nobody():
            self.job()
            self.job()
        self.job()
        self.assertEqual(sorted(self.said), ['lowered', 'rules'])
        self.job()
        self.assertEqual(self.said, [])
        self.down = True
        self.job()
        with self.later(3700):
            with self.nobody():
                self.job()
            self.job()
            self.assertEqual(self.said, ['silent'])
            self.job()
            self.assertEqual(self.said, [])

    def test_a_trouble_that_ended_is_told_anew(self):
        self.start()
        lost = mock.patch.object(guard, 'read', return_value=guard.ownership.UNREADABLE)
        with lost, self.nobody():
            guard.compare()
        for _ in range(2):
            self.world.notices.clear()
            with lost:
                guard.compare()
                guard.compare()
            self.assertEqual([t for _, t in self.world.notices], ['notice_content_unreadable'])
            guard.compare()      # readable again


class WhoItWas(Site):
    """A warning names nobody by what the one who is watched can write, and a flood hides nothing grave."""
    REAL = {k: v for k, v in AGREED.items() if k.startswith('notice_content_')}
    HOW = '%s changed how people sign in. Did you know about this?'

    def setUp(self):
        super().setUp()
        self.start()

    def texts(self):
        self.world.notices.clear()
        with mock.patch.dict(owner_rules.TEXTS, self.REAL):
            guard.compare()
        return [t for _, t in self.world.notices]

    def flow(self, minute=2, by=1, name='default'):
        self.log(minute, 'model_updated', by, '/api/v3/flows/instances/x/', ('flow', name, name))

    def test_a_flood_of_harmless_things_hides_no_grave_one(self):
        for n in range(guard.KEPT + 50):
            self.log(1, 'model_created', 1, '/api/v3/core/tokens/', ('token', n, f'key {n}'))
        self.flow()
        self.assertIn(self.HOW % 'Ravi', self.texts())

    def test_a_flood_of_grave_things_goes_on_to_be_told(self):
        for n in range(guard.KEPT):
            self.flow(1, name=f'flow {n}')
        self.assertEqual(self.texts(), [self.HOW % 'Ravi'])
        self.flow(2, name='one more')
        self.assertEqual(self.texts(), [self.HOW % 'Ravi'])
        self.flow(3, by=3, name='another')
        self.job()
        found = [c for c in guard.read()['entries'].values() if 'more than' in c['name']]
        self.assertEqual([(c['name'].startswith(guard.RULE_WORDS), c['by'], c['count']) for c in found], [(True, '', 2)], 'two did it: nobody is named')

    def test_a_flood_of_sign_ins_by_recovery_goes_on_to_be_told(self):
        for n in range(guard.KEPT + 1):
            self.log(1, 'login', 1000 + n, '/api/v3/flows/executor/lost-key/')
        self.job()
        kinds = [e['kind'] for e in guard.read()['entries'].values()]
        self.assertEqual(set(kinds), {'recovery'})

    def test_stages_sources_and_policies_are_how_people_sign_in(self):
        kinds = ('authenticatorvalidatestage', 'identificationstage', 'passwordstage', 'userloginstage', 'promptstage', 'prompt', 'oauthsource', 'samlsource', 'ldapsource',
                 'useroauthsourceconnection', 'oauthsourcepropertymapping', 'passwordpolicy', 'reputationpolicy', 'geoippolicy', 'expressionpolicy', 'policybinding',
                 'policybindingmodel', 'flow', 'flowstagebinding', 'brand')
        for n, kind in enumerate(kinds):
            with self.subTest(kind):
                self.log(n + 1, 'model_updated', 1, '/api/v3/x/', (kind, n, 'x'))
                self.assertEqual(self.texts(), [self.HOW % 'Ravi'])
                with self.on_server():
                    guard.decide_on_server(json.dumps([c['id'] for c in guard.changes_on_server()]), True)
        self.log(40, 'model_updated', 1, '/api/v3/x/', ('token', 1, 'x'))
        self.assertEqual(self.texts(), [], 'a key is a line on Monday')

    def test_the_name_is_that_of_the_business_system(self):
        self.users[0].name = 'Priya'               # the one who is watched takes a colleague's name
        self.flow()
        self.assertEqual(self.texts(), [self.HOW % 'Ravi'])

    def test_a_changed_sign_in_name_blames_nobody_either(self):
        self.users[1].username, self.users[1].email = 'other@x', 'other@x'
        self.users[0].username = 'priya@x'
        self.flow()
        self.assertIn(self.HOW % 'Ravi', self.texts())

    def account(self, pk, **values):
        self.users.append(User(**dict(vars(copy.deepcopy(self.users[0])), pk=pk, uuid='%08d-0000-4000-8000-000000000000' % pk, attributes={}, groups=[], **values)))

    def test_a_new_account_with_somebodys_name_or_address_is_not_them(self):
        self.users[1].username = 'priya'           # Priya signs in with another name than her address
        with self.on_server():
            self.job()
            guard.decide_on_server(json.dumps([c['id'] for c in guard.changes_on_server()]), True)
        self.account(60, username='priya@x', email='', name='Priya')
        self.flow(1, by=60)
        self.assertIn(self.HOW % 'Somebody', self.texts())
        self.flow(2, by=60, name='second')         # it has been accepted meanwhile
        self.job()
        self.assertNotIn('Priya', [e['by'] for e in guard.read()['entries'].values()])

    def test_without_an_account_here_the_sign_in_name(self):
        self.account(60, username='night-shift', email='', name='Priya')
        self.flow(by=60)
        self.assertEqual(self.texts(), [self.HOW % 'night-shift'])

    def test_a_name_changed_in_the_business_system_blames_nobody(self):
        self.named('ravi@x', 'Priya')
        self.flow()
        self.assertEqual(self.texts(), [self.HOW % 'Ravi'], 'the name of the day it was approved')
        self.assertEqual(self.job()['open'], 1, 'of somebody who is no administrator it is nothing to decide')

    def test_a_changed_name_of_an_administrator_in_the_business_system(self):
        said = "Somebody changed MD's account in the sign-in service. Did you know about this?"
        self.named('md@x', 'Anita')
        self.changed(1, 3, by=1)
        self.users[2].name = 'Anita'               # both names at once, by one act that the log has and one that it has not
        self.assertEqual(sorted(self.texts()), ["Ravi changed MD's account in the sign-in service. Did you know about this?", said])
        self.assertEqual(self.texts(), [])
        self.flow(by=3)
        self.assertEqual(self.texts(), [self.HOW % 'MD'])
        with self.on_server():
            found = [c for c in guard.changes_on_server() if c['kind'] == 'account']
            self.assertEqual([(c['name'], c['before'], c['after']) for c in found], [('MD', 'MD', 'Anita')] * 2)
            self.assertEqual(guard.decide_on_server(json.dumps([c['id'] for c in found]), False)['stays'], [c['id'] for c in found])
            guard.decide_on_server(json.dumps([c['id'] for c in found]), True)
            self.assertEqual([c['kind'] for c in guard.changes_on_server()], ['setup'])
        self.flow(3, by=3, name='second')
        self.assertEqual(self.texts(), [self.HOW % 'Anita'], 'the owner agreed to the name')

    def test_an_account_made_for_an_administrator_later(self):
        self.account(60, username='night-shift', email='night@x', name='Night')
        self.users[-1].groups.append(signin_service.ADMIN_GROUP)
        self.job()
        with self.on_server():
            guard.decide_on_server(json.dumps([c['id'] for c in guard.changes_on_server()]), True)
        self.job()
        self.world.commit()
        self.world.committed['User']['night@x'] = dict(self.world.committed['User']['ravi@x'], full_name='Meena', email='night@x')
        self.staff('night@x', 'Meena')
        self.world.rollback()
        self.assertEqual(self.texts(), ["Somebody changed night-shift's account in the sign-in service. Did you know about this?"])

    def test_two_accounts_with_one_name_are_told_apart(self):
        self.world.commit()
        self.world.committed['User']['new@x'] = dict(self.world.committed['User']['ravi@x'], full_name='Priya', email='new@x')
        self.staff('new@x', 'Priya')
        self.world.rollback()
        self.account(60, username='new@x', email='new@x', name='x')
        self.flow(by=60)
        self.assertEqual(self.texts(), [self.HOW % 'new@x'])
        self.flow(3, by=60, name='second')
        self.assertEqual(self.texts(), [self.HOW % 'new@x'])

    def test_two_equal_names_at_the_first_look(self):
        with self.on_server():
            guard.stop()
        self.named('ravi@x', ' priya')                # the same name for whoever reads it
        self.start()
        self.flow()
        self.flow(2, by=2, name='second')
        self.assertEqual(sorted(self.texts()), [self.HOW % 'priya@x', self.HOW % 'ravi@x'], 'neither is called by it')

    def test_the_owners_yes_to_a_name_that_a_colleague_has(self):
        self.named('md@x', 'Ravi')
        self.job()
        with self.on_server():
            found = guard.changes_on_server()
            self.assertEqual([(c['before'], c['after'], c['others']) for c in found], [('MD', 'Ravi', ['Ravi'])])
            guard.decide_on_server(json.dumps([found[0]['id']]), True)
        self.assertEqual(self.job()['open'], 0)
        self.flow(by=3)
        self.flow(2, by=1, name='second')
        self.assertEqual(sorted(self.texts()), [self.HOW % 'md@x', self.HOW % 'ravi@x'])

    def test_one_odd_account_does_not_close_the_owners_list(self):
        self.users[0].groups.append(signin_service.ADMIN_GROUP)
        with self.on_server():
            guard.decide_on_server(json.dumps([c['id'] for c in guard.changes_on_server()]), True)
        self.named('md@x', 'Anita')
        self.named('ravi@x', 'Meena')
        name = guard.ownership.full_name

        def odd(user):
            if user == 'ravi@x':
                raise ValueError('odd')
            return name(user)
        with mock.patch.object(guard.ownership, 'full_name', odd), self.on_server():
            self.assertEqual([(c['name'], c['after']) for c in guard.changes_on_server()], [('MD', 'Anita')])

    def test_a_name_belongs_to_one_person_or_to_nobody(self):
        """Full name, sign-in name and address of somebody we know, each taken as full name, sign-in name and address of a new account."""
        with self.on_server():
            guard.stop()
        self.users[1].username, self.users[1].email = 'pk', 'priya@x'
        self.named('priya@x', 'Priya Kumari')
        self.start()
        told, pk = {}, 100
        for whose, text in (('full', ' priya KUMARI'), ('login', 'PK'), ('address', 'Priya@x')):
            for taken_as in ('full', 'login', 'address'):
                with self.subTest(whose=whose, taken_as=taken_as):
                    pk += 1
                    mine = f'new{pk}'
                    self.world.commit()
                    if taken_as == 'full':
                        self.world.committed['User'][mine + '@x'] = dict(self.world.committed['User']['ravi@x'], full_name=text, email=mine + '@x')
                        self.staff(mine + '@x', text)
                    self.world.rollback()
                    self.account(pk, username=text if taken_as == 'login' else mine, email=text if taken_as == 'address' else mine + '@x', name='x')
                    uuid = self.users[-1].uuid
                    self.users[-1].groups.append(signin_service.ADMIN_GROUP)
                    label = 'Somebody' if taken_as == 'login' else mine
                    self.flow(pk, by=pk, name=mine)
                    said = self.texts()
                    self.assertIn(self.HOW % label, said)
                    self.assertIn(f'{label} is now in: administrator. Do you agree?', said)
                    self.job()
                    with self.on_server():
                        rows = [c for c in guard.changes_on_server() if c['person'] == uuid and c['kind'] != 'groups']
                        self.assertEqual({c['name'] for c in rows}, set() if (whose, taken_as) == ('full', 'full') else {label})
                        self.assertTrue(all(c['others'] for c in rows), rows)
                        guard.decide_on_server(json.dumps([c['id'] for c in guard.changes_on_server()]), True)
                    self.assertEqual(self.job()['open'], 0, 'the yes is kept')
                    self.flow(pk, by=pk, name=mine + ' again')
                    self.assertEqual(self.texts(), [self.HOW % label], 'and changes nothing about the name')
                    # Without the new account everything is as before.
                    self.users.pop()
                    state = guard.read()
                    for part in ('people', 'names'):
                        state[part].pop(uuid, None)
                    state['entries'] = {}
                    guard._keep(state)
                    self.world.commit()
                    self.world.committed['User'].pop(mine + '@x', None)
                    self.world.rollback()

    def test_somebody_whose_every_name_was_taken_is_somebody_too_and_the_owner_sees_who_took_them(self):
        self.account(60, username='Ravi', email='x@x', name='x')
        self.account(61, username='other', email='ravi@x', name='x')
        self.flow(by=1)
        self.assertIn(self.HOW % 'Ravi', self.texts(), 'nobody takes a name before the owner agreed')
        with self.on_server():
            found = [c for c in guard.changes_on_server() if c['kind'] != 'setup']
            self.assertEqual(sorted((c['kind'], c['after'], c['others']) for c in found), [('email', 'ravi@x', ['Ravi']), ('username', 'Ravi', ['Ravi'])])
            guard.decide_on_server(json.dumps([c['id'] for c in found]), True)
        self.flow(2, by=1, name='second')
        self.assertEqual(self.texts(), [self.HOW % 'Somebody'], 'now three accounts share two names')

    def test_no_live_name_for_an_unknown_actor(self):
        self.log(1, 'model_updated', 999, '/api/v3/flows/instances/x/', ('flow', 'x', 'x'))
        self.events[-1]['user']['username'] = 'Priya'      # made and deleted between two looks
        self.assertEqual(self.texts(), [self.HOW % 'Somebody'])

    def test_a_state_from_before_learns_the_names(self):
        state = guard.read()
        del state['names']
        guard._keep(state)
        self.assertEqual((self.job()['open'], {n['name'] for n in guard.read()['names'].values()} >= {'Ravi', 'Priya', 'MD'}), (0, True))

    def test_what_decides_who_may_sign_in_where_is_told_at_once(self):
        for n, kind in enumerate(('blueprintinstance', 'oauth2provider', 'samlprovider', 'certificatekeypair')):
            with self.subTest(kind):
                self.log(n + 1, 'model_updated', 1, '/api/v3/x/', (kind, n, 'x'))
                self.assertEqual(self.texts(), [self.HOW % 'Ravi'])
                with self.on_server():
                    guard.decide_on_server(json.dumps([c['id'] for c in guard.changes_on_server()]), True)
        for n, kind in enumerate(('proxyprovider', 'ldapprovider', 'application', 'webauthndevice', 'invitation', 'token')):
            self.log(n + 10, 'model_updated', 1, '/api/v3/x/', (kind, n, 'x'))
            self.assertEqual(self.texts(), [], kind)

    def test_the_log_has_every_name_that_the_list_leaves_out(self):
        for n in range(guard.KEPT + 3):
            self.flow(1, name=f'flow {n}')
        with mock.patch.object(fake, 'log_error', create=True) as logged:
            self.job()
        said = [c.kwargs['message'] for c in logged.call_args_list if 'more changes than the list holds' in c.kwargs['title']]
        self.assertEqual(len(said), 1)
        listed = {e['name'].removeprefix('sign-in flow ') for e in guard.read()['entries'].values()}
        for n in range(guard.KEPT + 3):
            self.assertTrue(f'flow {n}' in listed or f'Ravi: sign-in flow flow {n}' in said[0].split('\n'), n)

    def test_whom_it_is_about_is_named_the_same_way(self):
        self.users[0].name = 'Priya'
        self.users[0].groups.append(signin_service.ADMIN_GROUP)
        self.assertIn('Ravi is now in: administrator. Do you agree?', self.texts())

    def test_a_changed_display_name_of_an_administrator(self):
        said = "%s changed MD's account in the sign-in service. Did you know about this?"
        self.users[2].name = 'Priya'
        self.changed(1, 3, by=1)
        self.assertEqual(self.texts(), [said % 'Ravi'])
        self.assertEqual(self.texts(), [])
        with self.on_server():
            found = guard.changes_on_server()
            self.assertEqual([(c['kind'], c['name'], c['before'], c['after']) for c in found], [('account', 'MD', 'MD', 'Priya')])
            guard.decide_on_server(json.dumps([found[0]['id']]), True)
        self.assertEqual(self.job()['open'], 0)
        self.users[2].name = 'Anita'               # without an event
        self.assertEqual(self.texts(), [said % 'Somebody'])
        self.users[1].name = 'Priya K'
        self.job()
        self.assertEqual(self.job()['open'], 1, 'of anybody else it is nothing')


class TheEventLog(Site):
    """What was changed and put back between two comparisons, and what administrators do to the sign-in service itself."""

    def setUp(self):
        super().setUp()
        self.start()

    def kinds(self):
        self.job()
        return sorted(text.split(' ')[0].removeprefix('notice_content_') for _, text in self.world.notices)

    def test_made_and_undone(self):
        self.changed(1, 3)
        self.changed(2, 3)
        self.assertEqual((self.kinds(), self.kinds()), (['account'], []), 'told once')
        with self.on_server():
            found = guard.changes_on_server()
        self.assertEqual([(c['kind'], c['name'], c['by']) for c in found], [('account', 'MD', 'MD')])
        self.decide(True)
        self.assertEqual(self.job()['open'], 0)

    def test_one_change_that_still_stands_is_told_once_and_not_twice(self):
        self.users[2].attributes['office_mailbox'] = 'priya@x'
        self.changed(1, 3, request='r')
        self.changed(1, 3, request='r')
        self.assertEqual(self.kinds(), ['mailbox'])
        self.users[2].name = 'M D'                                 # the last of two requests: the first may have hidden something
        self.changed(2, 3)
        self.changed(3, 3)
        self.assertEqual(self.kinds(), ['account'])

    def test_what_counts(self):
        flow = '/api/v3/flows/executor/lost-key/'
        for kind, event in (('setup', dict(action='model_updated', pk=3, path='/api/v3/flows/instances/x/', model=('flow', 'x', 'sign-in'))),
                            ('setup', dict(action='model_created', pk=3, path='/api/v3/core/tokens/', model=('token', 'x', 't'))),
                            ('setup', dict(action='model_deleted', pk=3, path='/api/v3/x/', model=('never_heard_of', 'x', 't'))),
                            ('account', dict(action='password_set', pk=2, path='/api/v3/core/users/2/set_password/')),
                            ('impersonate', dict(action='impersonation_started', pk=3)), ('secret', dict(action='secret_view', pk=3, path='/api/v3/core/tokens/x/view_key/')),
                            ('recovery', dict(action='login', pk=2, path=flow)), ('recovery', dict(action='login', pk=1, path=f'/api/v3/flows/executor/{guard.RECOVERY}/')),
                            (None, dict(action='login', pk=2, path='/api/v3/flows/executor/default/')),
                            (None, dict(action='password_set', pk=2, path='/api/v3/flows/executor/x/')),
                            (None, dict(action='model_updated', pk=2, path=flow, model=('user', 2, 'priya'))),
                            (None, dict(action='model_updated', pk=50, model=('user', 2, 'priya')))):
            with self.subTest(str(event)):
                self.log(len(self.events), **event)
                self.assertEqual(self.kinds(), [kind] if kind else [])

    def test_the_same_thing_again_after_an_hour(self):
        for minute, later, told in ((1, 0, 1), (2, 300, 0), (3, 3700, 1), (3, 3800, 0)):
            self.log(minute, 'model_updated', 3, '/api/v3/x/', ('flow', 'x', 'sign-in'))
            with mock.patch.object(guard.time, 'time', return_value=1_800_000_000 + later):
                self.assertEqual(self.job()['told'], told, later)

    def test_an_event_that_was_deleted_or_comes_late(self):
        self.changed(5, 3)
        self.kinds()
        self.changed(1, 1)                                         # stored late, with an earlier time
        self.changed(1, 1)
        self.assertEqual(self.kinds(), ['account'])
        del self.events[1]
        self.assertEqual((self.kinds(), self.kinds()), (['log'], []))

    def test_a_long_silence_misses_nothing(self):
        self.page_size = 3
        for minute in range(1, 40):
            self.log(minute, 'login', path='/api/v3/flows/executor/default/')
        self.changed(2, 3)
        self.assertEqual(self.kinds(), ['account'])

    def test_without_the_log_the_people_are_still_compared_and_the_silence_is_told(self):
        self.events.insert(0, {'pk': 'x', 'action': 'login', 'created': 'soon'})
        self.assertEqual(self.job()['code'], 'no_log')
        self.log_closed = True
        self.users[2].attributes['office_mailbox'] = 'priya@x'
        self.assertEqual(self.kinds(), ['mailbox'])
        with mock.patch.object(guard.time, 'time', return_value=guard.time.time() + 3700):
            self.assertEqual(self.kinds(), ['silent'])
        self.events.pop(0)
        self.log_closed = False
        self.changed(1, 1)
        self.assertEqual(self.kinds(), ['account'], 'and what happened meanwhile follows')

    def test_an_empty_log_is_no_read_log(self):
        for setting in ('on', 'watch'):
            now = guard.time.time()
            self.setting, self.log_empty, codes, said = setting, False, [], []
            for minute in range(0, 60 * 30, 5):
                with mock.patch('time.time', return_value=now + minute * 60):
                    self.log_empty = minute >= 180
                    codes.append(self.job()['code'])
                    said += [(minute, t) for _, t in self.world.notices]
            self.assertEqual(set(codes[:36]), {'compared'}, setting)
            self.assertEqual(codes[-1], 'no_log')
            silent = [minute for minute, text in said if text == 'notice_content_silent']
            self.assertEqual(len(silent), 2, 'and again after a day')
            self.assertLess(silent[0], 180 + 100)

    def test_a_long_stop_is_no_silence(self):
        with mock.patch('time.time', return_value=guard.time.time() + 5 * 86400):
            self.assertEqual((self.job(), self.world.notices), ({'code': 'compared', 'open': 0, 'told': 0}, []))

    def test_a_flood_holds_nothing_back(self):
        for n in range(600):
            self.log(1, 'model_created', 3, '/api/v3/x/', ('flow', n, f'made up {n}'))
            self.changed(1, 1000 + n)                              # accounts that are gone again
        self.log(2, 'model_updated', 3, '/api/v3/core/users/2/', ('user', 2, 'priya'))
        self.changed(2, 3)                                         # MD is an administrator
        self.rules[tool.MAIL] = 'x'
        self.users[0].attributes['office_mailbox'] = 'priya@x'
        self.assertGreater(self.job()['told'], 10)
        said = [t.removeprefix('notice_content_') for _, t in self.world.notices]
        self.assertEqual(said[:2], ['rules ' + tool.MAIL, 'account MD'])
        self.assertEqual(said[10], 'more')
        self.assertTrue({'mailbox Ravi', 'account Priya'} <= set(said[11:]), 'on Monday')
        with self.on_server():
            found = guard.changes_on_server()
        self.assertIn(f'more than {guard.KEPT} changes', [c['name'] for c in found])
        self.assertLess(len(found), 2 * guard.KEPT + 20)
        self.job()
        self.assertNotIn('notice_content_more', [t for _, t in self.world.notices], 'not at every comparison')


class TheOwnerDecides(Site):
    def setUp(self):
        super().setUp()
        self.start()
        self.users[2].attributes['office_mailbox'] = 'priya@x'
        self.users[2].username = 'other@x'
        self.job()

    def test_approved(self):
        self.assertEqual(self.decide(True), {'code': 'done', 'stays': []})
        self.assertEqual((self.claim(self.users[2]), self.job()['open']), ({'office_mailbox': 'priya@x'}, 0))

    def test_refused_puts_the_mailbox_back_and_keeps_the_rest_in_the_list(self):
        answer = self.decide(False)
        self.assertNotIn('office_mailbox', self.users[2].attributes)
        self.assertEqual((len(answer['stays']), self.job()), (1, {'code': 'compared', 'open': 1, 'told': 0}))

    def test_only_the_owner(self):
        with self.phone(A), self.assertRaises(Exception) as said:
            guard.content_change_decide('["x"]', True)
        self.assertIn('owner', str(said.exception).lower())
        fake.local.request = object()
        for call in (guard.start, guard.stop, guard.changes_on_server, lambda: guard.decide_on_server('["x"]', True), lambda: guard.drive_admin(OWNER)):
            with self.assertRaises(Exception) as said:
                call()
            self.assertIn('server', str(said.exception))

    def test_something_else_than_was_shown_is_refused(self):
        with self.on_server():
            ids = [c['id'] for c in guard.changes_on_server()]
        self.users[2].attributes['office_mailbox'] = 'ravi@x'
        with self.phone():
            for wrong in (ids, [], 'x', ['x'], [1]):
                with self.assertRaises(Exception):
                    guard.content_change_decide(wrong if isinstance(wrong, list) else json.dumps(wrong), True)
        self.refused(self.users[2])

    def test_a_sign_in_service_that_says_no_changes_nothing(self):
        self.key_in_place = False
        with self.assertRaises(Exception):
            self.decide(True)
        self.assertEqual(self.job()['open'], 2)

    def test_impersonate_cannot_be_approved_away(self):
        self.caps['capabilities'].append('can_impersonate')
        self.assertEqual(len(self.decide(True, ['impersonate'])['stays']), 1)

    def test_the_codes_have_a_line_in_the_guide_and_no_invented_text(self):
        text = (ROOT / 'docs/guides/content-privacy.md').read_text(encoding='utf-8')
        code = Path(guard.__file__).read_text(encoding='utf-8')
        for kind in guard.FIELDS + ('rules', 'impersonate', 'drive_admin', 'silent', 'unreadable', 'account', 'setup', 'secret', 'recovery', 'log', 'more'):
            self.assertNotIn(owner_rules.text('notice_content_' + kind), ('',))
            self.assertIn('notice_content_' + kind, text)
        for used in set(re.findall(r"refuse\('(\w+)'\)", code)):
            self.assertIn(used, {**owner_rules.TEXTS, 'mailbox_hr_head_only': 0}, 'no refusal without an agreed text')


class Rows(list):
    def filter(self, **want):
        def fits(row):
            for key, value in want.items():
                if key == 'provider':
                    ok = row in value.property_mappings
                elif key == 'property_mappings__name':
                    ok = any(m.name == value for m in row.property_mappings)
                elif key == 'name__in':
                    ok = row.name in value
                else:
                    ok = getattr(row, key, None) == value
                if not ok:
                    return False
            return True
        return Rows(r for r in self if fits(r))

    def exists(self):
        return bool(self)

    def first(self):
        return self[0] if self else None

    def get(self, **want):
        return self.filter(**want)[0]

    def add(self, row):
        if row not in self:
            self.append(row)

    def remove(self, row):
        if row in self:
            super().remove(row)

    def delete(self):
        for row in list(self):
            row.delete()

    def create(self, **values):
        row = types.SimpleNamespace(pk=len(self) + 1, **values)
        row.delete = lambda: Rows.remove(self, row)
        if 'policy' in values:
            row.policy_id = values['policy'].pk
        row.assign_perms = lambda perm: setattr(row, 'perms', perm)
        self.append(row)
        return row

    def update_or_create(self, defaults, **want):
        row = self.filter(**want).first()
        made = row is None
        if made:
            row = self.create(provider_id=None, **want)
        vars(row).update(defaults)
        return row, made

    def get_or_create(self, **want):
        return self.update_or_create({}, **want)


class Bindings(Rows):
    """`filter` gives a new list; deleting a row must take it out of this one."""


class TheTool(unittest.TestCase):
    def setUp(self):
        self.tenant = types.SimpleNamespace(impersonation=True, save=lambda: None)
        self.mappings, self.providers, self.roles, self.apps, self.policies, self.bindings = Rows(), Rows(), Rows(), Rows(), Rows(), Bindings()
        self.before = {m['name']: m for m in json.loads((ROOT / 'deployment/scope-mappings.example.json').read_text(encoding='utf-8'))}
        for name in (tool.MAIL, tool.CHAT):
            self.mappings.create(name=name, expression=self.before[name]['expression'], scope_name=self.before[name]['scope_name'])
        self.providers.create(name='Mail', property_mappings=Rows([self.mappings[0]]))
        self.providers.create(name='Drive', property_mappings=Rows())
        group = types.SimpleNamespace(name='ERP', roles=Rows())
        caller = User(pk=1, uuid='1', username='erp', is_active=True, is_superuser=False, type='service_account', attributes={}, all_groups=lambda: Rows([group]))
        self.caller, self.priya = caller, User(pk=2, uuid='2', username='priya', is_active=True, is_superuser=False, type='internal', attributes={'office_mailbox': 'p@x'})
        rows = lambda **models: {k: types.SimpleNamespace(objects=v) for k, v in models.items()}
        modules = {'authentik.tenants.utils': {'get_current_tenant': lambda: self.tenant},
                   'authentik.core.models': rows(User=Rows([caller, self.priya]), Group=Rows([group]), Application=self.apps),
                   'authentik.policies.expression.models': rows(ExpressionPolicy=self.policies), 'authentik.policies.models': rows(PolicyBinding=self.bindings),
                   'authentik.providers.oauth2.models': rows(OAuth2Provider=self.providers, ScopeMapping=self.mappings),
                   'authentik.rbac.models': rows(Role=self.roles), 'django.db': {'transaction': types.SimpleNamespace(atomic=contextlib.nullcontext)}}
        for name in list(modules):
            for part in range(1, name.count('.') + 1):
                modules.setdefault('.'.join(name.split('.')[:part]), {})
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.receipt = str(Path(folder.name) / 'receipt.json')
        for context in (fakes(modules), mock.patch.dict(os.environ, {'AUTHENTIK_WEB__BASE_URL': BASE})):
            context.__enter__()
            self.addCleanup(context.__exit__, None, None, None)
        from cryptography.hazmat.primitives import serialization as s
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        self.private = Ed25519PrivateKey.generate()
        public = base64.b64encode(self.private.public_key().public_bytes(s.Encoding.Raw, s.PublicFormat.Raw)).decode()
        self.profile = {'expect_base_url': BASE, 'public_key': public, 'caller_group': 'ERP', 'mail_providers': ['Mail'],
                        'drive_providers': ['Drive'], 'replace': [tool.MAIL, tool.CHAT]}

    def test_on_twice_and_back(self):
        was = [(m.name, m.expression) for m in self.mappings]
        self.assertIn('switch "impersonate" off', tool.apply(self.profile, self.receipt))
        self.assertIs(self.tenant.impersonation, False)
        self.assertEqual(self.roles[0].perms, tool.VIEW)
        self.assertEqual(tool.check(self.profile), [])
        self.assertEqual(tool.apply(self.profile, self.receipt), [])
        self.tenant.impersonation = True
        self.assertEqual(tool.check(self.profile), ['switch "impersonate" off'])
        self.assertEqual(tool.rollback(self.receipt), 'rolled back')
        self.assertEqual(([(m.name, m.expression) for m in self.mappings], self.apps, self.policies, self.roles, self.tenant.impersonation), (was, [], [], [], True))

    def test_the_receipt_follows_a_provider_that_comes_later(self):
        tool.apply({**self.profile, 'drive_providers': []}, self.receipt)
        self.providers.create(name='Phone mail', property_mappings=Rows())
        tool.apply({**self.profile, 'mail_providers': ['Mail', 'Phone mail']}, self.receipt)
        self.assertEqual([m.name for m in self.providers[2].property_mappings], [tool.MAIL])
        tool.rollback(self.receipt)
        self.assertEqual([[m.name for m in p.property_mappings] for p in self.providers], [[tool.MAIL], [], []])

    def test_signatures_are_asked_for_only_when_the_setting_is_there(self):
        tool.apply(self.profile, self.receipt)
        self.assertNotIn(self.profile['public_key'], self.mappings.get(name=tool.MAIL).expression)
        strict, until = {**self.profile, 'signed_only': True}, f'watch {int(guard.time.time()) + 3600}'
        with self.assertRaisesRegex(RuntimeError, 'setting'):
            tool.apply(strict, self.receipt)
        text = json.dumps(['unformat-content-1', 'mode', '1', until], separators=(',', ':')).encode()
        self.caller.attributes['unformat_content_mode'] = until
        self.caller.attributes['unformat_content_proof'] = {'mode': base64.b64encode(self.private.sign(text)).decode()}
        tool.apply(strict, self.receipt)
        self.assertEqual(tool.check(strict), [])
        self.assertIn(self.profile['public_key'], self.mappings.get(name=tool.MAIL).expression)

    def test_what_stops_it(self):
        for over, why in (({'replace': []}, 'not ours yet'), ({'caller_group': 'x'}, 'no group'), ({'mail_providers': ['x']}, 'no OAuth2 provider'),
                          ({'expect_base_url': 'https://other.example.com'}, 'not the one')):
            with self.assertRaisesRegex(RuntimeError, why):
                tool.apply({**self.profile, **over}, self.receipt)
        self.providers[0].property_mappings.append(self.mappings.create(name='mine', scope_name='profile', expression='return {"office_mailbox": "p@x"}'))
        with self.assertRaisesRegex(RuntimeError, 'mine'):
            tool.apply(self.profile, self.receipt)
        self.assertIs(self.tenant.impersonation, True)
        for bad in ({'public_key': 'x'}, {'public_key': ''}, {'signed_only': 1}, {'mail_providers': []}, {'drive_providers': 'Drive'}):
            with self.assertRaises(ValueError):
                tool.plan({**self.profile, **bad})


if __name__ == '__main__':
    unittest.main()
