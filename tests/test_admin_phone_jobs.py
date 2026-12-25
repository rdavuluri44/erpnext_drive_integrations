"""The admin's jobs from the key phone (needs 8, 9, 10 on #225): `custom_hr.admin_phone` on the fake site of
`test_presence_gates` (the guard real; Frappe's User, settings pages and Activity Log stood in for).

These checks fail if a person's roles, account or a setting can be changed from anything but the admin's key phone, or
without a reason; if one's own account, Administrator or Guest can be changed; if a role off the owner's list (or a
Frappe role, whatever the list says) can be given or taken; if an administrator's role or account is changed by anyone
but the owner, or the last one goes without the owner becoming it (P398);
if a change the account's role profile undid is reported done; if a security setting is changed by anyone but the
owner, or a page's own checks are bypassed; if a change is not written in the Activity Log.
"""
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_presence_gates as gates  # noqa: E402  (the fake site; imported as a module so its tests run once, there)

from erpnext_drive_integrations.custom_hr import (  # noqa: E402
    access, admin_phone, app_settings, face_settings, ownership, presence, signin_service)

password = types.ModuleType('frappe.utils.password')
password.get_encryption_key = lambda: 'the-site-secret'

fake = gates.fake
Bag = gates.Bag
ADMIN, ADMIN2, PERSON = 'hr@x', 'boss@x', 'pm@x'
REASON = 'new project manager for the site'


class UserDoc:
    def __init__(self, name, roles, enabled=1, profile=False, user_type='System User'):
        self.name, self.enabled, self.profile, self.user_type = name, enabled, profile, user_type
        self.roles = [Bag(role=r) for r in roles]
        self.saved = 0

    def get(self, field):
        return getattr(self, field)

    def append(self, field, row):
        getattr(self, field).append(Bag(row))

    def set(self, field, value):
        setattr(self, field, value)

    def save(self, **_):
        self.saved += 1
        if self.profile:  # a role profile puts its roles back at every save
            self.roles = [Bag(role=r) for r in self.profile]


class SettingsDoc(dict):
    def __init__(self, values, error=None):
        super().__init__(values)
        self.error, self.saved = error, 0

    def set(self, key, value):
        self[key] = value

    def save(self, **_):
        if self.error:
            raise self.error
        self.saved += 1


class Jobs(gates.Site):
    def setUp(self):
        super().setUp()
        self.records, self.ended = [], []
        self.users = {ADMIN: UserDoc(ADMIN, ['System Manager', 'Employee']),
                      ADMIN2: UserDoc(ADMIN2, ['System Manager']),
                      PERSON: UserDoc(PERSON, ['Employee', 'Field Supervisor'])}
        self.allowed = list(app_settings.BY_KEY['phone_admin_roles'].default)
        self.owner = False
        self.enrolled = {ADMIN, ADMIN2}
        self.disabled_roles = set()
        self.sql, self.sealed, self.told = [], None, []   # None: no record yet
        self.page = SettingsDoc({'lock_misses': 5, 'remind_hours': 2})
        patches = [
            mock.patch.object(fake, 'get_doc', side_effect=self.get_doc),
            mock.patch.object(fake, 'get_roles', create=True, side_effect=lambda user=None: [
                r.role for r in self.users[user or fake.session.user].roles] if (user or fake.session.user) in self.users else []),
            mock.patch.object(fake, 'get_all', create=True, side_effect=self.get_all),
            mock.patch.object(fake, 'get_single', create=True, side_effect=lambda doctype: self.page),
            mock.patch.object(fake.db, 'exists', side_effect=lambda d, f=None: (
                d == 'User' and f in self.users) or (d == 'Role' and f in self.allowed + ['System Manager'])),
            mock.patch.object(fake.db, 'get_value', side_effect=self.get_value),
            mock.patch.object(fake.db, 'get_singles_dict', create=True, side_effect=lambda doctype, cast=False: dict(self.page)),
            mock.patch.object(app_settings, 'value', side_effect=lambda key: {'phone_admin_roles': self.allowed}[key]),
            mock.patch.object(access, 'is_owner', side_effect=lambda user=None: self.owner),
            mock.patch.object(presence, 'end_all_sessions', side_effect=self.ended.append),
            mock.patch.object(fake.db, 'sql', create=True, side_effect=self.run_sql),
            mock.patch.object(signin_service, 'phone_public_key', side_effect=self.key),
            mock.patch.object(fake.db, 'set_value', side_effect=lambda d, n, f, v: setattr(self, 'sealed', v)),
            mock.patch.object(ownership, 'tell', side_effect=lambda people, code, **_: self.told.append((list(people), code))),
            mock.patch.dict(sys.modules, {'frappe.utils.password': password}),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def get_doc(self, *args, **_):
        if isinstance(args[0], dict):
            return types.SimpleNamespace(insert=lambda **_: self.records.append(args[0]))
        return self.users[self.stored(args[1])]

    def stored(self, name):
        # The database matches names in any case.
        return next((u for u in self.users if u.casefold() == str(name).casefold()), None)

    def get_value(self, doctype, filters, field=None, **_):
        if doctype == 'Employee':
            return fake.db.employees.get(filters.get('user_id')) if isinstance(filters, dict) else None
        if doctype == 'User' and isinstance(filters, dict):
            return self.stored(filters['name'])
        if doctype == 'User':
            found = self.stored(filters)
            return self.users[found].enabled if found else None
        if doctype == 'Role':
            return 1 if filters in self.disabled_roles else 0
        return None

    def run_sql(self, query, values=None, pluck=False, **_):
        self.sql.append(query)
        if 'tabOwner Record' in query:
            return [[self.sealed]]
        if 'tabSingles' in query:
            return [[self.page[values[1]]]] if values[1] in self.page else []
        return [u for u, d in self.users.items() if values[0] in {r.role for r in d.roles}]

    def key(self, user):
        if user not in self.enrolled:
            raise signin_service.Unavailable('The sign-in service gives no single phone key for this person.')
        return {'spki': 'x'}

    def get_all(self, doctype, filters=None, fields=None, pluck=None, **_):
        if doctype == 'Has Role' and pluck:
            return [u for u, d in self.users.items() if filters['role'] in {r.role for r in d.roles}]
        if doctype == 'Has Role':
            return [{'parent': u, 'role': r.role} for u, d in self.users.items() for r in d.roles]
        if doctype == 'User':
            return [{'name': u, 'full_name': u.upper(), 'enabled': d.enabled} for u, d in self.users.items()]
        if doctype == 'Role':
            return self.allowed + ['System Manager']
        return []

    def as_admin(self, claim='phone', user=ADMIN):
        self.sign_in(claim, user=user, sid=f'a-{claim}-{user}')
        fake.local.response = {}

    def code(self, call, *args):
        fake.local.response = {}
        with self.assertRaises(Exception):
            call(*args)
        return fake.local.response.get('code')

    def roles(self, user):
        return sorted(r.role for r in self.users[user].roles)

    # ---------- who may ----------
    def test_only_the_admin_on_the_key_phone(self):
        calls = ((admin_phone.users,), (admin_phone.settings,), (admin_phone.set_role, PERSON, 'HR User', 'add', REASON),
                 (admin_phone.set_enabled, PERSON, 0, REASON),
                 (admin_phone.change_setting, 'app', 'remind_hours', 3, REASON),
                 (admin_phone.site_change, 'create_shifts', REASON, lambda: {}))
        for call, *args in calls:
            for claim in ('qr', 'tablet', None):
                self.as_admin(claim)
                self.assertEqual(self.code(call, *args), 'phone_only', (call.__name__, claim))
            self.as_admin(user=PERSON)
            self.assertEqual(self.code(call, *args), 'not_allowed', call.__name__)
        self.assertEqual((self.roles(PERSON), self.users[PERSON].enabled, self.page.saved, self.records),
                         (['Employee', 'Field Supervisor'], 1, 0, []))

    def test_every_change_needs_a_reason(self):
        self.as_admin()
        for call, *args in ((admin_phone.set_role, PERSON, 'HR User', 'add'), (admin_phone.set_enabled, PERSON, 0),
                            (admin_phone.change_setting, 'app', 'remind_hours', 3),
                            (admin_phone.site_change, 'save_site', lambda: {})):
            self.assertEqual(self.code(call, *args[:-1], 'no', *args[-1:]) if call is admin_phone.site_change
                             else self.code(call, *args, 'no'), 'reason_needed', call.__name__)
        self.assertEqual(self.records, [])

    # ---------- people ----------
    def test_the_list_has_each_persons_roles_and_what_may_be_given(self):
        self.as_admin()
        answer = admin_phone.users()
        person = next(i for i in answer['items'] if i['user'] == PERSON)
        self.assertEqual(person, {'user': PERSON, 'full_name': 'PM@X', 'enabled': True,
                                  'roles': ['Employee', 'Field Supervisor'], 'admin': False, 'own': False})
        self.assertTrue(next(i for i in answer['items'] if i['user'] == ADMIN)['own'])
        self.assertNotIn('System Manager', answer['assignable'])
        self.assertEqual(answer['limit'], 500)

    def test_give_and_take_a_role_from_the_list(self):
        self.as_admin()
        answer = admin_phone.set_role(PERSON, 'Field Attendance Approver', 'add', REASON)
        self.assertEqual((answer['code'], answer['roles']),
                         ('done', ['Employee', 'Field Attendance Approver', 'Field Supervisor']))
        self.assertEqual(admin_phone.set_role(PERSON, 'Field Attendance Approver', 'add', REASON)['code'], 'nothing_to_do')
        self.assertEqual(admin_phone.set_role(PERSON, 'Field Supervisor', 'remove', REASON)['roles'],
                         ['Employee', 'Field Attendance Approver'])
        self.assertEqual([r['subject'] for r in self.records],
                         ['admin-phone: pm@x: add role Field Attendance Approver',
                          'admin-phone: pm@x: remove role Field Supervisor'])
        self.assertTrue(all(r['user'] == ADMIN and REASON in r['content'] for r in self.records))

    def test_roles_off_the_list_and_frappes_own_roles_are_refused(self):
        self.as_admin()
        self.assertEqual(self.code(admin_phone.set_role, PERSON, 'System Manager', 'add', REASON), 'role_not_allowed')
        self.allowed += ['Administrator', 'All']  # even if the owner lists them
        for role in ('Administrator', 'All', 'Nonsense'):
            self.assertEqual(self.code(admin_phone.set_role, PERSON, role, 'add', REASON), 'role_not_allowed', role)
        self.assertEqual(self.code(admin_phone.set_role, PERSON, 'HR User', 'grant', REASON), 'action_invalid')
        self.assertEqual(self.roles(PERSON), ['Employee', 'Field Supervisor'])

    def test_never_ones_own_account_administrator_guest_or_a_stranger(self):
        self.as_admin()
        for user, code in ((ADMIN, 'own_request'), ('Administrator', 'not_allowed'), ('Guest', 'not_allowed'),
                           ('ghost@x', 'not_found'), ('', 'not_found')):
            self.assertEqual(self.code(admin_phone.set_role, user, 'HR User', 'add', REASON), code, user)
            self.assertEqual(self.code(admin_phone.set_enabled, user, 0, REASON), code, user)
        self.assertEqual(self.records, [])

    def owner_of_the_site(self):
        """The owner of the site config, signed in on their own key phone."""
        self.users['owner@x'] = UserDoc('owner@x', ['System Manager', 'Employee'])
        fake.db.employees['owner@x'] = 'EMP-OWNER'
        fake.conf.custom_hr_owners = [{'user': 'owner@x', 'sub': 'sub-owner@x'}]
        with ownership.change() as state:
            state['admins'] = [ADMIN, ADMIN2, 'owner@x']
        self.owner = True
        self.as_admin(user='owner@x')

    def test_only_the_owner_gives_or_takes_the_administrators_role_p398(self):
        self.allowed.append('System Manager')  # the owner's list no longer opens it to an administrator
        self.as_admin()
        for user in (PERSON, ADMIN2):
            self.assertIn(self.code(admin_phone.set_role, user, 'System Manager', 'add', REASON), ('role_not_allowed', 'owner_only'))
        for call in ((admin_phone.set_role, ADMIN2, 'System Manager', 'remove', REASON),
                     (admin_phone.set_role, 'BOSS@X', 'HR User', 'add', REASON), (admin_phone.set_enabled, ADMIN2, 0, REASON)):
            self.assertEqual(self.code(*call), 'owner_only', 'administrators are equal')
        self.assertNotIn('System Manager', admin_phone.users()['assignable'])
        self.assertEqual(self.roles(ADMIN2), ['System Manager'])

    def test_nobody_goes_while_no_other_administrator_can_act_p398(self):
        # The hand-over to the owner itself: test_owner_and_administrators.py.
        self.owner_of_the_site()
        self.enrolled = {ADMIN, ADMIN2, 'owner@x'}
        self.assertEqual(admin_phone.set_role(ADMIN2, 'System Manager', 'remove', REASON)['code'], 'done')
        self.assertTrue([q for q in self.sql if 'tabOwner Record' in q and 'FOR UPDATE' in q], 'read with a lock')
        self.enrolled = {ADMIN}  # only one with an enrolled phone key counts, and the owner has none
        self.assertEqual(self.code(admin_phone.set_enabled, ADMIN, 0, REASON), 'owner_phone_needed')
        with mock.patch.object(signin_service, 'phone_public_key', side_effect=signin_service.Unavailable('down')):
            self.assertEqual(self.code(admin_phone.set_enabled, ADMIN, 0, REASON), 'signin_service_error')
        self.assertEqual(self.users[ADMIN].enabled, 1)
        self.enrolled = {ADMIN, 'owner@x'}
        self.assertEqual(admin_phone.set_enabled(ADMIN, 0, REASON)['code'], 'done')

    def test_a_name_in_another_case_is_the_same_account(self):
        self.as_admin()
        for user in ('HR@X', ' Hr@x '):
            self.assertEqual(self.code(admin_phone.set_enabled, user, 0, REASON), 'own_request', user)
        for user in ('administrator', 'GUEST'):
            self.assertEqual(self.code(admin_phone.set_role, user, 'HR User', 'add', REASON), 'not_allowed', user)
        answer = admin_phone.set_enabled('PM@X', 0, REASON)
        self.assertEqual((answer['user'], self.ended), (PERSON, [PERSON]), 'the stored name is used')

    def test_the_owners_account_is_changed_by_the_owner_only(self):
        fake.conf.custom_hr_owners = [{'user': 'Boss@X', 'sub': 's-1'}]
        self.as_admin()
        self.assertEqual(self.code(admin_phone.set_enabled, ADMIN2, 0, REASON), 'owner_only')
        self.assertEqual(self.code(admin_phone.set_role, 'boss@x', 'HR User', 'add', REASON), 'owner_only')
        self.owner = True
        self.assertEqual(admin_phone.set_role(ADMIN2, 'HR User', 'add', REASON)['code'], 'done')
        self.assertEqual(self.roles(ADMIN2), ['HR User', 'System Manager'])

    def test_disabled_roles_and_website_users_are_refused(self):
        self.as_admin()
        self.disabled_roles.add('HR User')
        self.assertEqual(self.code(admin_phone.set_role, PERSON, 'HR User', 'add', REASON), 'role_not_allowed')
        self.users[PERSON].user_type = 'Website User'
        self.assertEqual(self.code(admin_phone.set_role, PERSON, 'Field Attendance Approver', 'add', REASON),
                         'not_desk_user')
        self.assertEqual(self.roles(PERSON), ['Employee', 'Field Supervisor'])

    def test_the_search_is_literal(self):
        self.as_admin()
        with mock.patch.object(fake, 'get_all', side_effect=lambda doctype, **kw: self.searched.append(kw) or []):
            self.searched = []
            admin_phone.users('a%b_c')
        self.assertEqual(self.searched[0]['or_filters']['name'], ['like', '%a\\%b\\_c%'])

    def test_a_role_profile_that_undoes_the_change_is_refused(self):
        self.users[PERSON].profile = ['Employee', 'Field Supervisor']
        self.as_admin()
        self.assertEqual(self.code(admin_phone.set_role, PERSON, 'HR User', 'add', REASON), 'role_profile')
        self.assertEqual(self.records, [])

    def test_switch_an_account_off_and_on(self):
        self.as_admin()
        self.assertEqual(admin_phone.set_enabled(PERSON, '0', REASON), {'code': 'done', 'user': PERSON, 'enabled': False})
        self.assertEqual((self.users[PERSON].enabled, self.ended), (0, [PERSON]))
        self.assertEqual(admin_phone.set_enabled(PERSON, 0, REASON)['code'], 'nothing_to_do')
        self.assertEqual(admin_phone.set_enabled(PERSON, 1, REASON)['code'], 'done')
        self.assertEqual((self.users[PERSON].enabled, self.ended), (1, [PERSON]))
        self.assertEqual(self.code(admin_phone.set_enabled, PERSON, 'maybe', REASON), 'action_invalid')
        self.assertEqual([r['subject'] for r in self.records],
                         ['admin-phone: pm@x: account off', 'admin-phone: pm@x: account on'])

    def test_an_account_with_roles_beyond_the_list_is_switched_on_by_the_owner_only(self):
        # P242 (owner's review, 1): switching on gives every role back, System Manager included.
        self.as_admin()
        self.users['old@x'] = UserDoc('old@x', ['System Manager', 'Employee'], enabled=0)
        self.assertEqual(self.code(admin_phone.set_enabled, 'old@x', 1, REASON), 'owner_only')
        self.assertEqual((self.users['old@x'].enabled, self.users['old@x'].saved), (0, 0))
        self.users['sup@x'] = UserDoc('sup@x', ['Employee', 'Field Supervisor'], enabled=0)
        self.assertEqual(admin_phone.set_enabled('sup@x', 1, REASON)['code'], 'done', 'only roles on the list')
        self.owner = True
        self.assertEqual(admin_phone.set_enabled('old@x', 1, REASON)['code'], 'done', 'the owner may')

    def test_a_role_profile_that_fills_in_owner_only_roles_is_refused(self):
        # P242 review: after the save, roles outside the list are counted again (a role profile may add them).
        self.as_admin()
        self.users['pro@x'] = UserDoc('pro@x', ['Employee'], profile=['Employee', 'HR User', 'System Manager'])
        self.assertEqual(self.code(admin_phone.set_role, 'pro@x', 'HR User', 'add', REASON), 'owner_only')
        self.users['off@x'] = UserDoc('off@x', ['Employee'], enabled=0, profile=['Employee', 'System Manager'])
        self.assertEqual(self.code(admin_phone.set_enabled, 'off@x', 1, REASON), 'owner_only')
        self.assertEqual(self.records, [])
        self.owner = True
        self.users['off2@x'] = UserDoc('off2@x', ['Employee'], enabled=0, profile=['Employee', 'System Manager'])
        self.assertEqual(admin_phone.set_enabled('off2@x', 1, REASON)['code'], 'done', 'the owner may')

    def test_the_default_list_leaves_hr_manager_and_system_manager_out(self):
        # P242 (owner, 14 December 2026).
        default = app_settings.BY_KEY['phone_admin_roles'].default
        self.assertNotIn('HR Manager', default)
        self.assertNotIn('System Manager', default)
        self.assertEqual(admin_phone.MAY, ('System Manager',))

    def test_the_systems_sentence_goes_without_html(self):
        self.assertEqual(admin_phone._plain_sentence('<b>Reassign</b> this user&#39;s workers<br>first.'),
                         "Reassign this user's workers first.")

    def test_an_account_save_refused_by_a_rule_or_a_lock_has_its_code(self):
        # P242 (owner's review, suggestion 1).
        self.as_admin()
        person = self.users[PERSON]
        person.save = lambda **_: (_ for _ in ()).throw(
            fake.ValidationError('Reassign this user’s workers before disabling the supervisor or removing their supervisor role.'))
        self.assertEqual(self.code(admin_phone.set_enabled, PERSON, 0, REASON), 'account_rule')
        self.assertEqual(self.code(admin_phone.set_role, PERSON, 'Field Supervisor', 'remove', REASON), 'account_rule')
        person.enabled = 1  # the refused save left its value on the stand-in
        clash = type('QueryTimeoutError', (Exception,), {})
        person.save = lambda **_: (_ for _ in ()).throw(clash('Lock wait timeout exceeded'))
        with mock.patch.object(fake, 'QueryTimeoutError', clash, create=True):
            self.assertEqual(self.code(admin_phone.set_enabled, PERSON, 0, REASON), 'stale_decision')
        self.assertEqual((self.ended, self.records), ([], []))

    # ---------- settings ----------
    def test_the_settings_list_has_every_documented_key(self):
        self.as_admin()
        answer = admin_phone.settings()
        pages = {p['page']: {i['key']: i for i in p['items']} for p in answer['pages']}
        self.assertEqual(set(pages), {'app', 'face', 'signup', 'approvals', 'exceptions', 'crash', 'notifications'})
        self.assertEqual(set(pages['app']), set(app_settings.BY_KEY))
        self.assertEqual(set(pages['face']), set(face_settings.BY_KEY))
        lock = pages['app']['lock_misses']
        self.assertEqual((lock['value'], lock['default'], lock['range'], lock['owner_only'], lock['may_change']),
                         (5, 5, '3 to 10', True, False))
        self.assertTrue(pages['app']['remind_hours']['may_change'])
        self.assertFalse(answer['owner'])
        self.assertEqual(self.code(admin_phone.settings, 'nonsense'), 'page_unknown')

    def test_change_one_setting_through_the_pages_own_checks(self):
        self.as_admin()
        answer = admin_phone.change_setting('app', 'remind_hours', 3, REASON)
        self.assertEqual(answer, {'code': 'done', 'page': 'app', 'key': 'remind_hours', 'value': 3})
        self.assertEqual(self.page.saved, 1)
        self.assertEqual(self.records[0]['subject'], 'admin-phone: setting app.remind_hours: 2 -> 3')
        admin_phone.change_setting('app', 'modules', ['cockpit', 'tasks'], REASON)
        self.assertEqual(self.page['modules'], 'cockpit\ntasks')
        self.page.error = fake.ValidationError('Hours between reminders must lie between 1 and 24.')
        self.assertEqual(self.code(admin_phone.change_setting, 'app', 'remind_hours', 99, REASON), 'setting_invalid')
        self.page.error = fake.PermissionError('only the owner can change it')  # never read from the text
        self.assertEqual(self.code(admin_phone.change_setting, 'app', 'remind_hours', 4, REASON), 'not_allowed')
        self.assertEqual(len(self.records), 2)

    def test_security_settings_by_the_owner_only_and_unknown_keys_refused(self):
        self.as_admin()
        self.assertEqual(self.code(admin_phone.change_setting, 'app', 'lock_misses', 4, REASON), 'owner_only')
        self.assertEqual(self.code(admin_phone.change_setting, 'app', 'phone_admin_roles', 'System Manager', REASON),
                         'owner_only')
        self.assertEqual(self.code(admin_phone.change_setting, 'face', 'match_line', 0.5, REASON), 'owner_only')
        # Who reviews and when: the owner's on the phone until the owner decides otherwise.
        for page, key in (('exceptions', 'no_location_review_count'), ('exceptions', 'reminder_days'),
                          ('approvals', 'away_check_in_approver')):
            self.assertEqual(self.code(admin_phone.change_setting, page, key, 3, REASON), 'owner_only', key)
        self.assertEqual(self.code(admin_phone.change_setting, 'app', 'module_rules', 'x', REASON), 'setting_unknown')
        self.assertEqual(self.code(admin_phone.change_setting, 'cockpit', 'cards', 'x', REASON), 'page_unknown')
        self.assertEqual(self.code(admin_phone.change_setting, 'app', 'remind_hours', {'x': 1}, REASON), 'setting_invalid')
        self.assertEqual((self.page.saved, self.records), (0, []))
        self.owner = True
        self.assertEqual(admin_phone.change_setting('app', 'lock_misses', 4, REASON)['code'], 'done')

    def test_the_allowed_roles_setting_is_the_owners_and_never_holds_frappes_roles(self):
        setting = app_settings.BY_KEY['phone_admin_roles']
        self.assertTrue(setting.owner_only)
        self.assertFalse(setting.phone)
        self.assertFalse({'System Manager', 'Administrator', 'Guest', 'All'} & set(setting.default))

    # ---------- site setup ----------
    def test_site_setup_from_the_phone_is_an_approval_and_recorded(self):
        self.as_admin()
        self.assertEqual(admin_phone.site_change('save_site', REASON, lambda: {'name': 'SITE-1'}), {'name': 'SITE-1'})
        self.assertEqual(self.records[0]['subject'], 'admin-phone: save_site SITE-1')
        self.assertTrue(admin_phone.on_phone())
        self.as_admin('qr')
        self.assertFalse(admin_phone.on_phone(), 'the computer keeps its own path (api.save_site)')

    def test_the_site_calls_take_the_phone_path_first(self):
        text = (gates.ROOT / 'erpnext_drive_integrations/custom_hr/api.py').read_text(encoding='utf-8')
        for name in ('save_site', 'create_shifts'):
            body = text.split(f'def {name}(')[1].split('\ndef ')[0]
            self.assertLess(body.index('if admin_phone.on_phone():'), body.index('require_manager()'), name)
            self.assertIn(f"request_log.once('{name}',request_id,lambda:admin_phone.site_change('{name}',reason,", body)

    # ---------- review of #362: nothing newer is overwritten ----------
    def test_a_setting_changed_since_it_was_read_is_refused(self):
        self.as_admin()
        self.assertEqual(admin_phone.change_setting('app', 'remind_hours', 3, REASON, '2')['code'], 'done')
        self.assertEqual(self.code(admin_phone.change_setting, 'app', 'remind_hours', 4, REASON, '2'), 'stale_decision')
        self.assertEqual((self.page.saved, self.page['remind_hours']), (1, 3))
        self.assertEqual(admin_phone.change_setting('app', 'remind_hours', 4, REASON, ' 3 ')['code'], 'done')
        self.assertEqual(admin_phone.change_setting('app', 'remind_hours', 5, REASON)['code'], 'done', 'an older app sends none')
        # Recheck of #362, 2: the stored value is read under a row lock, after the page was loaded for the save.
        self.assertIn('select value from tabSingles where doctype=%s and field=%s for update', self.sql)
        self.assertEqual([admin_phone.as_text(v) for v in (None, ['a', 'b'], True, 3.0, 0.5, ' x ')],
                         ['', 'a\nb', '1', '3', '0.5', 'x'])

    def test_a_setting_saved_by_someone_else_at_the_same_moment_is_stale_not_invalid(self):
        # Follow-up on #362: Frappe's TimestampMismatchError and the database's lock errors, both subclasses of
        # ValidationError in this fake as TimestampMismatchError is in Frappe, are `stale_decision`.
        self.as_admin()
        for name in ('TimestampMismatchError', 'QueryDeadlockError', 'QueryTimeoutError'):
            error = type(name, (fake.ValidationError,), {})
            with mock.patch.object(fake, name, error, create=True):
                self.page['remind_hours'] = 2  # the failed save left its value on the page object
                self.page.error = error('Document has been modified after you have opened it')
                self.assertEqual(self.code(admin_phone.change_setting, 'app', 'remind_hours', 3, REASON, '2'), 'stale_decision', name)
        # The locking read itself meets the other admin's lock (Opus on 7238209c).
        self.page['remind_hours'] = 2
        self.page.error = None
        timeout = type('QueryTimeoutError', (Exception,), {})
        with mock.patch.object(fake, 'QueryTimeoutError', timeout, create=True), \
                mock.patch.object(fake.db, 'sql', side_effect=timeout('Lock wait timeout exceeded')):
            self.assertEqual(self.code(admin_phone.change_setting, 'app', 'remind_hours', 3, REASON, '2'), 'stale_decision')
        self.assertEqual(self.page['remind_hours'], 2, 'nothing was set')
        self.page['remind_hours'] = 2
        self.page.error = fake.ValidationError('Hours between reminders must lie between 1 and 24.')
        self.assertEqual(self.code(admin_phone.change_setting, 'app', 'remind_hours', 3, REASON, '2'), 'setting_invalid')
        self.assertEqual((self.page.saved, self.records), (0, []))

    def test_a_lock_error_at_the_log_row_is_never_answered_done(self):
        # P364, the second security review: a deadlock at the Activity Log row has undone the change before it.
        self.as_admin()
        calls = {
            'setting': lambda: admin_phone.change_setting('app', 'remind_hours', self.page['remind_hours'] + 1, REASON),
            'role': lambda: admin_phone.set_role(PERSON, 'Field Supervisor', 'add' if 'Field Supervisor' not in self.roles(PERSON)
                                                 else 'remove', REASON),
            'account': lambda: admin_phone.set_enabled(PERSON, 0 if self.users[PERSON].enabled else 1, REASON),
            'site': lambda: admin_phone.site_change('save_site', REASON, lambda: {'name': 'SITE-1'}),
        }
        self.owner = True  # an account is switched on again too
        real = self.get_doc

        def failing(error):
            def get_doc(*args, **more):
                if isinstance(args[0], dict) and args[0]['doctype'] == 'Activity Log':
                    return types.SimpleNamespace(insert=mock.Mock(side_effect=error))
                return real(*args, **more)
            return mock.patch.object(fake, 'get_doc', side_effect=get_doc)
        for name in ('QueryDeadlockError', 'QueryTimeoutError'):
            error = type(name, (Exception,), {})
            for call, work in calls.items():
                with self.subTest(call=call, error=name), mock.patch.object(fake, name, error, create=True), \
                        failing(error('try again')):
                    self.assertEqual(self.code(work), 'in_progress')
        for call, work in calls.items():  # any other failure of the row alone stops nothing, as before
            with self.subTest(call=call), failing(ValueError('no such field')), \
                    mock.patch.object(fake, 'log_error', create=True) as logged:
                self.assertIn(work().get('code', 'done'), ('done',))
                logged.assert_called_once()

    def test_save_site_keeps_what_it_is_not_sent_and_refuses_an_old_read(self):

        class SiteDoc(Bag):
            def set(self, key, value):
                self[key] = value

            def append(self, key, row):
                self.setdefault(key, []).append(row)

            def is_new(self):
                return not self.get('name')

            def save(self, **_):
                if self.get('clash'):
                    raise self['clash']('Document has been modified after you have opened it')
                self['saved'] = (self.get('saved') or 0) + 1

        site = SiteDoc(name='SITE-1', modified='2026-12-13 10:00:00.000001', enabled=0, members=[], assets=[])
        made = SiteDoc()
        with mock.patch.object(fake, 'get_doc', side_effect=lambda doctype, name: site), \
                mock.patch.object(fake, 'new_doc', create=True, side_effect=lambda doctype: made):
            payload = {'name': 'SITE-1', 'site_name': 'A', 'modified': '2026-12-13 10:00:00.000001',
                       'members': [{'user': PERSON, 'team_role': 'Supervisor', 'enabled': 0, 'verifier': ADMIN, 'department': 'Civil'},
                                   {'user': ADMIN2, 'team_role': 'Approver'}], 'assets': ['AST-1']}
            self.assertEqual(admin_phone.write_site(dict(payload), phone=True), {'name': 'SITE-1'})
            self.assertEqual(site['enabled'], 0, 'a switched-off site stays off')
            self.assertEqual([(m['user'], m['enabled'], m['verifier'], m['department']) for m in site['members']],
                             [(PERSON, 0, ADMIN, 'Civil'), (ADMIN2, 1, None, None)])
            self.assertEqual(site['assets'], [{'asset': 'AST-1'}])
            site['modified'] = '2026-12-13 11:00:00'
            fake.local.response = {}
            with self.assertRaises(Exception):
                admin_phone.write_site(dict(payload), phone=True)
            self.assertEqual(fake.local.response.get('code'), 'stale_decision')
            fake.local.response = {}
            with self.assertRaises(Exception):
                admin_phone.write_site({k: v for k, v in payload.items() if k != 'modified'}, phone=True)
            self.assertEqual(fake.local.response.get('code'), 'stale_decision', 'the phone always sends what it read')
            self.assertEqual(site['saved'], 1)
            # A computer that sends no `modified` keeps its old path; `enabled` sent switches the site.
            admin_phone.write_site({k: v for k, v in payload.items() if k != 'modified'} | {'enabled': 1})
            self.assertEqual((site['enabled'], site['saved']), (1, 2))
            admin_phone.write_site({'site_name': 'B', 'members': [{'user': PERSON, 'team_role': 'Supervisor'}]}, phone=True)
            self.assertEqual((made['enabled'], made['members'][0]['enabled']), (1, 1), 'a new site is on')
            # Recheck of #362, 4: a yes/no as text or true/false; null leaves it as it is.
            site['modified'] = '2026-12-14 09:00:00'
            admin_phone.write_site({'name': 'SITE-1', 'site_name': 'A', 'modified': '2026-12-14 09:00:00', 'enabled': 'true',
                                    'team_photo_required': None, 'poor_gps_site': True,
                                    'members': [{'user': PERSON, 'team_role': 'Supervisor', 'enabled': 'true'},
                                                {'user': ADMIN2, 'team_role': 'Approver', 'enabled': None},
                                                {'user': ADMIN, 'team_role': 'Staff', 'enabled': 'false'}], 'assets': []}, phone=True)
            self.assertEqual((site['enabled'], site.get('team_photo_required'), site['poor_gps_site']), (1, None, 1))
            self.assertEqual([m['enabled'] for m in site['members']], [1, 1, 0])
            self.assertEqual([admin_phone._flag(v) for v in (True, 'true', 'TRUE', 'yes', 'Yes', 1, '1', 1.0, False, 'false', 'no', 0, '0', None)],
                             [1, 1, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0, None])
            # P242 (owner's review, 4): anything else is refused, never read as off.
            for odd in ('x', 'on', 2, ''):
                fake.local.response = {}
                with self.assertRaises(Exception):
                    admin_phone._flag(odd)
                self.assertEqual(fake.local.response.get('code'), 'action_invalid', repr(odd))
            # Recheck of #362, 3: another save landing between the check and the save is `stale_decision` too.
            class Mismatch(Exception):
                pass
            site['clash'] = Mismatch
            with mock.patch.object(fake, 'TimestampMismatchError', Mismatch, create=True):
                fake.local.response = {}
                with self.assertRaises(Exception):
                    admin_phone.write_site({'name': 'SITE-1', 'site_name': 'A', 'modified': '2026-12-14 09:00:00', 'members': [], 'assets': []}, phone=True)
                self.assertEqual(fake.local.response.get('code'), 'stale_decision')


if __name__ == '__main__':
    unittest.main()
