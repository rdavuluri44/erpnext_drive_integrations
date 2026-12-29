"""Who installs the heads of the departments, the HR Head and the administrators (P398; owner, 27 December 2026): custom_hr/installed.py.

Offline, over the stand-in site of `owner_site.py`: its rows, locks and the registered hooks. The live part is the test site.
"""
import contextlib
import datetime
import json
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from owner_site import (A, B, C, OWNER, PASSWORD, PERSON, Account, OwnerSite, Row, administrators, fake, gates, owner_hooks,  # noqa: E402
                        owner_rules, ownership, presence)
from erpnext_drive_integrations.custom_hr import access, installed, personal_roles, personal_window  # noqa: E402

HR = 'hr@x'
ASKED = installed._asked


class Installed(OwnerSite):
    def setUp(self):
        # The parts of others that the first owner's list asks count nothing here; two tests put them in place.
        patch = mock.patch.object(installed, '_asked', return_value=None)
        patch.start()
        self.addCleanup(patch.stop)
        # `personal_window.quiet` as it is during set-up: until the first owner has confirmed.
        patch = mock.patch.object(personal_window, 'quiet', lambda actor=None: not ownership.readable()['owner'], create=True)
        patch.start()
        self.addCleanup(patch.stop)
        super().setUp()
        w = self.world
        for user, roles in ((HR, ['Employee']), ('second@x', ['Employee'])):
            w.committed['User'][user] = {'enabled': 1, 'user_type': 'System User', 'email': user, 'roles': roles, 'role_profiles': [],
                                         'full_name': user.split('@')[0].title()}
            w.committed['Employee'][f'EMP-{user}'] = {'user_id': user, 'status': 'Active', 'employee_name': user}
        for user in w.committed['User']:
            w.committed['Employee'][f'EMP-{user}']['employee_name'] = user
        w.committed['Department'] = {'Accounts': {}, 'Stores': {}}
        patch = mock.patch.object(presence, 'guard')
        self.guard = patch.start()
        self.addCleanup(patch.stop)

    def state_now(self):
        return ownership.current()

    def rows(self, user=OWNER):
        return [(r['role'], r['user'], r['department'], r['by']) for r in self.done(user, installed.installed_list)['items'] if r['by'] not in (None, 'Administrator')]

    # ---------- before the handover ----------

    def test_the_first_administrator_installs_until_the_handover_and_nobody_after_it(self):
        self.done(A, installed.give, PERSON, 'department_head', 'Accounts')
        self.done(A, installed.give, HR, 'hr_head')
        self.done(A, installed.give, 'second@x', 'administrator')
        self.assertEqual((self.roles(HR), self.roles('second@x')), (['Employee', 'HR Manager'], ['Employee', 'System Manager']))
        self.assertEqual(self.rows(A), [('administrator', 'second@x', None, A), ('hr_head', HR, None, A), ('department_head', PERSON, 'Accounts', A)])
        self.make_owner()
        for call in (lambda: installed.give(PERSON, 'department_head', 'Stores'), lambda: installed.give(PERSON, 'hr_head'),
                     lambda: installed.give(PERSON, 'administrator'), lambda: installed.take(PERSON, 'department_head', 'Accounts'),
                     installed.installed_list):
            self.act(A)
            self.assertEqual(self.code(call), 'owner_only')
        self.done(OWNER, installed.give, PERSON, 'department_head', 'Stores')
        self.assertIn(('department_head', PERSON, 'Stores', OWNER), self.rows())

    def test_an_administrator_who_was_installed_installs_nobody(self):
        self.done(A, installed.give, 'second@x', 'administrator')
        self.enrolled.add('second@x')
        self.act('second@x')
        self.assertEqual(self.code(installed.give, PERSON, 'department_head', 'Accounts'), 'owner_only')
        self.act('second@x')
        self.assertEqual(self.code(installed.take, A, 'administrator'), 'owner_only')
        self.act(PERSON)
        self.assertEqual(self.code(installed.give, HR, 'hr_head'), 'not_allowed')

    def test_a_handover_in_between_counts(self):
        """The first administrator's call passed its first look and the owner confirms before it has the lock."""
        self.act(A)
        with mock.patch.object(installed, '_actor', return_value=(A, False)):
            self.make_owner()
            self.act(A)
            self.assertEqual(self.code(installed.give, HR, 'hr_head'), 'owner_only')

    def test_before_the_handover_somebody_is_taken_off_again_but_no_first_administrator(self):
        self.done(A, installed.give, 'second@x', 'administrator')
        self.done(A, installed.give, HR, 'hr_head')
        self.done(A, installed.take, 'second@x', 'administrator')
        self.done(A, installed.take, HR, 'hr_head')
        self.assertEqual((self.roles('second@x'), self.roles(HR), self.state()['admins']), (['Employee'], ['Employee'], [A, B, C]))
        for user in (A, B):
            self.act(A)
            self.assertEqual(self.code(installed.take, user, 'administrator'), 'administrator_protected')

    def test_what_is_refused(self):
        for args, code in ((('nobody@x', 'hr_head'), 'not_found'), ((HR, 'king'), 'not_found'), ((HR, 'department_head'), 'not_found'),
                           ((HR, 'department_head', 'No such'), 'not_found'), ((HR, 'hr_head', 'Accounts'), 'not_found'), ((B, 'administrator'), 'already_admin')):
            self.act(A)
            self.assertEqual(self.code(installed.give, *args), code, args)
        self.world.committed['Employee'].pop(f'EMP-{HR}')
        for role in (('hr_head',), ('department_head', 'Accounts')):
            self.act(A)
            self.assertEqual(self.code(installed.give, HR, *role), 'person_inactive', 'no employee record, no head')
        self.act(A)
        self.assertEqual(self.code(installed.take, HR, 'hr_head'), 'not_admin')

    # ---------- the handover ----------

    def test_the_owner_sees_the_list_until_they_confirm_what_they_saw(self):
        self.done(A, installed.give, PERSON, 'department_head', 'Accounts')
        self.assertIsNone(installed.waiting(self.state()))
        self.make_owner()
        since = installed.waiting(self.state())
        self.assertTrue(since)
        self.act(OWNER)
        self.assertTrue(ownership.view()['list_to_confirm'])
        first = self.done(OWNER, installed.installed_list)
        self.assertEqual((first['to_confirm'], first['no_hr_head']), (True, True))
        # Unconfirmed it blocks nobody: administrators work, a head is a head.
        self.act(A)
        self.assertIsNone(administrators.check_request())
        self.assertEqual(installed.heads(), {PERSON: {'Accounts'}})
        # Somebody comes or goes meanwhile: what was seen no longer counts.
        self.done(OWNER, installed.take, PERSON, 'department_head', 'Accounts')
        self.act(OWNER)
        self.assertEqual(self.code(installed.confirm, first['mark']), 'request_too_old')
        self.act(A)
        self.assertEqual(self.code(installed.confirm, first['mark']), 'owner_only')
        self.done(OWNER, installed.confirm, self.done(OWNER, installed.installed_list)['mark'])
        self.assertIsNone(installed.waiting(self.state()))
        self.assertFalse(self.done(OWNER, installed.installed_list)['to_confirm'])
        with self.on_server():
            self.world.rollback()
            ownership.setup()
            self.world.commit()
        self.assertIsNone(installed.waiting(self.state()), 'an update asks nothing again')

    def test_the_next_owner_sees_it_once_too_and_an_owner_from_before_this_rule(self):
        self.make_owner()
        self.done(OWNER, installed.confirm, self.done(OWNER, installed.installed_list)['mark'])
        self.done(OWNER, ownership.pass_on, PERSON)
        self.done(PERSON, ownership.confirm, PASSWORD)
        self.assertTrue(installed.waiting(self.state()))
        with self.on_server():   # the record as it was before this rule
            self.world.rollback()
            with ownership.change() as state:
                state.pop('installed')
            self.world.commit()
            ownership.setup()
            self.world.commit()
        self.assertTrue(installed.waiting(self.state()))

    def test_who_and_when_is_kept_whatever_way_somebody_became_an_administrator(self):
        self.make_owner()
        self.done(OWNER, administrators.add, 'second@x')
        self.assertIn(('administrator', 'second@x', None, OWNER), self.rows())
        self.done(OWNER, administrators.remove, 'second@x')
        self.assertEqual(self.rows(), [])
        now = ownership.now()
        day = datetime.timedelta(days=1)
        self.world.rollback()
        self.assertEqual([(c['act'], c['role'], c['user'], c['by']) for c in installed.changes(now - day, now + day)],
                         [('on', 'administrator', 'second@x', OWNER), ('off', 'administrator', 'second@x', OWNER)])
        self.assertEqual(installed.changes(now + day, now + 2 * day), [])

    def around(self, user, *roles):
        """A role written into the tables on the server: no rule sees it."""
        self.world.committed['User'][user]['roles'].extend(roles)

    def listed(self, user=OWNER):
        return {(r['role'], r['user']): r for r in self.done(user, installed.installed_list)['items']}

    def test_the_list_shows_who_got_a_role_around_the_system(self):
        self.make_owner()
        seen = self.done(OWNER, installed.installed_list)['mark']
        self.around('second@x', 'System Manager')
        self.around(HR, 'HR Manager')
        self.act(OWNER)
        self.assertEqual(self.code(installed.confirm, seen), 'request_too_old', 'not confirmed unseen')
        found = self.listed()
        self.assertEqual({key for key, row in found.items() if row['unknown']}, {('administrator', 'second@x'), ('hr_head', HR)})
        self.act('second@x')
        self.assertEqual(self.code(administrators.check_request), 'admin_not_confirmed', 'on the list, and still refused')
        self.done(OWNER, installed.take, 'second@x', 'administrator')
        self.assertEqual(self.roles('second@x'), ['Employee'])
        self.assertEqual([(c['act'], c['user']) for c in self.state()['installed']['log']][-1], ('off', 'second@x'))
        self.done(OWNER, installed.give, HR, 'hr_head')   # chosen by the owner: known
        self.assertEqual((self.listed()['hr_head', HR]['unknown'], self.listed()['hr_head', HR]['by']), (False, OWNER))

    def test_a_new_name_an_account_switched_on_and_a_second_role_ask_the_owner_to_look_again(self):
        self.done(A, installed.give, HR, 'hr_head')
        self.make_owner()
        users = self.world.committed['User']
        staff = self.world.committed['Employee']
        for row, field, value in ((staff[f'EMP-{HR}'], 'employee_name', 'Somebody Else'), (users[B], 'enabled', 0), (users[B], 'enabled', 1)):
            seen = self.done(OWNER, installed.installed_list)['mark']
            row[field] = value
            self.act(OWNER)
            self.assertEqual(self.code(installed.confirm, seen), 'request_too_old', field)
        seen = self.done(OWNER, installed.installed_list)['mark']
        users[HR]['mobile_no'] = users[B]['mobile_no'] = '9845012345'   # now they are one person
        self.act(OWNER)
        self.assertEqual(self.code(installed.confirm, seen), 'request_too_old', 'both roles')
        self.done(OWNER, installed.confirm, self.done(OWNER, installed.installed_list)['mark'])

    def test_the_first_administrator_sees_and_takes_off_such_a_one_too(self):
        self.around('second@x', 'System Manager')
        self.assertTrue(self.listed(A)['administrator', 'second@x']['unknown'])
        self.done(A, installed.take, 'second@x', 'administrator')
        self.assertEqual(self.roles('second@x'), ['Employee'])

    def test_an_hr_head_from_before_the_update_is_known_and_so_is_one_the_server_accepts(self):
        with self.on_server():
            self.world.rollback()
            with ownership.change() as state:
                state.pop('installed')
            self.world.commit()
            self.around(HR, 'HR Manager')
            ownership.setup()
            self.world.commit()
        self.assertFalse(self.listed(A)['hr_head', HR]['unknown'])
        self.around('second@x', 'HR Manager')
        self.assertTrue(self.listed(A)['hr_head', 'second@x']['unknown'])
        with self.on_server():
            self.world.rollback()
            ownership.setup()
            self.world.commit()
        self.assertTrue(self.listed(A)['hr_head', 'second@x']['unknown'], 'an update accepts nobody')
        with self.on_server():
            self.world.rollback()
            ownership.accept_on_server()
        self.assertFalse(self.listed(A)['hr_head', 'second@x']['unknown'])

    def test_many_changes_push_none_out_before_the_report_took_it(self):
        self.done(A, installed.give, HR, 'department_head', 'Stores')
        start = ownership.now()
        with self.on_server():
            self.world.rollback()
            with ownership.change() as state:
                for number in range(600):
                    installed._log(installed._book(state), 'on' if number % 2 else 'off', 'department_head', PERSON, A, 'Accounts')
            self.world.commit()
        self.world.rollback()
        day = datetime.timedelta(days=1)
        found = installed.changes(start - day, start + day)
        self.assertEqual((len(found), found[0]['user']), (601, HR))
        for days, kept in ((99, 602), (101, 1)):   # by age only
            with mock.patch.object(ownership, 'now', return_value=start + days * day):
                self.world.rollback()
                with ownership.change() as state:
                    installed._log(installed._book(state), 'on', 'department_head', PERSON, A, 'Accounts')
                    self.assertEqual(len(state['installed']['log']), kept)

    # ---------- one person, one of the two roles ----------

    def test_an_administrator_is_never_the_hr_head_nor_the_other_way(self):
        self.done(A, installed.give, HR, 'hr_head')
        for args in ((B, 'hr_head'), (HR, 'administrator')):
            self.act(A)
            self.assertEqual(self.code(installed.give, *args), 'two_roles', args)
        self.make_owner()
        self.act(OWNER)
        self.assertEqual(self.code(administrators.add, HR), 'two_roles')

    def test_a_second_account_does_not_help(self):
        second = self.world.committed['Employee']['EMP-second@x']
        account, admin = self.world.committed['User']['second@x'], self.world.committed['User'][A]
        own = self.world.committed['Employee'][f'EMP-{A}']
        for where, mine, field, theirs in ((second, own, 'cell_number', ('+91 98450 12345', '9845012345')), (second, own, 'personal_email', ('Anna@home.example', 'anna@home.example')),
                                           (second, own, 'passport_number', ('Z 123-4567', 'z1234567')), (account, admin, 'mobile_no', ('09845012345', '+91-9845012345'))):
            where[field], mine[field] = theirs
            self.act(A)
            self.assertEqual(self.code(installed.give, 'second@x', 'hr_head'), 'two_roles', field)
            where.pop(field), mine.pop(field)
        for row in (second, own):
            row.update(employee_name='Anna Example', date_of_birth='1990-01-01')
        self.act(A)
        self.assertEqual(self.code(installed.give, 'second@x', 'hr_head'), 'two_roles', 'the same name and day of birth')
        own['date_of_birth'] = '1991-01-01'
        self.done(A, installed.give, 'second@x', 'hr_head')   # two people of one name
        own['date_of_birth'] = '1990-01-01'
        found = {(r['role'], r['user']): r for r in self.done(A, installed.installed_list)['items']}
        self.assertEqual(found['hr_head', 'second@x']['both_roles'], A, 'found out later, it stands on the list')
        self.assertEqual(found['administrator', A]['both_roles'], 'second@x')

    def test_the_account_being_saved_counts_too_and_no_number_is_no_mark(self):
        self.world.committed['User'][A]['mobile_no'] = '9845012345'
        self.world.committed['Employee'][f'EMP-{A}'].update(passport_number='NA', cell_number='0000000000', personal_email='none')
        self.make_owner()
        new = Account(self.world, 'new@x', {'enabled': 1, 'user_type': 'System User', 'mobile_no': '+91 98450 12345', 'roles': ['HR Manager']})
        self.act(OWNER)
        with administrators._authority():
            self.assertEqual(self.code(installed.guard_two_roles, new), 'two_roles')
        self.world.committed['Employee'][f'EMP-{HR}'].update(passport_number='NA', cell_number='0000000000', personal_email='none')
        self.done(OWNER, installed.give, HR, 'hr_head')

    def test_two_installed_at_the_same_moment(self):
        """The second waited for the lock with an old view of the accounts: the record under the lock knows the first."""
        for user in (HR, 'second@x'):
            self.world.committed['User'][user]['mobile_no'] = '9845012345'
        self.done(A, installed.give, HR, 'hr_head')
        self.act(B)
        with mock.patch.object(installed, 'holders', return_value=[]):
            self.assertEqual(self.code(installed.give, 'second@x', 'administrator'), 'two_roles')

    def test_nobody_else_gives_or_takes_the_hr_heads_role(self):
        self.done(A, installed.give, HR, 'hr_head')
        self.make_owner()
        self.act(A, 'qr')
        doc = Account(self.world, PERSON)
        doc.append('roles', {'role': 'HR Manager'})
        self.assertEqual(self.code(installed.guard_two_roles, doc), 'owner_phone_only')
        self.act(A, 'qr')
        doc = Account(self.world, HR)
        doc.set('roles', [])
        self.assertEqual(self.code(installed.guard_two_roles, doc), 'owner_phone_only')
        before = Row(roles=[Row(role='HR Manager')])
        for has, was in (([], before), ([Row(role='HR Manager')], Row(roles=[]))):
            self.act(A, 'qr')
            profile = types.SimpleNamespace(is_new=lambda: False, get_doc_before_save=lambda was=was: was, get=lambda key, has=has: has)
            self.assertEqual(self.code(installed.guard_profile, profile), 'owner_phone_only', 'a role profile gives and takes it too')
        row = Row(role='HR Manager', parenttype='User', parent=PERSON)
        for event in ('on_update', 'after_delete'):
            self.act(A, 'qr')
            self.assertEqual(owner_hooks.doc_events['Has Role'][event], 'erpnext_drive_integrations.custom_hr.installed.guard_role_row')
            self.assertEqual(self.code(installed.guard_role_row, row, event), 'owner_phone_only')

    def test_who_gave_the_role_is_true_whatever_way_it_was_given(self):
        self.make_owner()
        self.done(OWNER, installed.give, HR, 'hr_head')
        self.act(OWNER)   # another of the owner's calls (personal_roles.give): under the same authority, not through `give`
        for roles in ([], [{'role': 'HR Manager'}]):
            doc = Account(self.world, HR)
            doc.set('roles', [Row(**r) for r in roles])
            with administrators._authority():
                doc.save()
        self.world.commit()
        self.assertEqual(self.rows(), [('hr_head', HR, None, OWNER)])
        self.assertEqual([c['act'] for c in self.state()['installed']['log'] if c['role'] == 'hr_head'], ['on', 'off', 'on'])

    def test_a_record_nobody_can_read_counts_as_power(self):
        with mock.patch.object(ownership, 'read', return_value=ownership.UNREADABLE):
            self.assertTrue(installed.holds_power(PERSON))

    def test_an_owner_of_the_site_config_who_has_not_confirmed_loses_nobody_their_role(self):
        self.world.committed['User'][A]['roles'].append('HR Manager')
        with self.on_server(), mock.patch.object(ownership, 'users', return_value=[OWNER]):
            self.world.rollback()
            ownership.setup()
            self.world.commit()
        self.assertIn('HR Manager', self.roles(A))

    def test_the_same_name_alone_is_only_shown(self):
        for user in (HR, A):
            self.world.committed['Employee'][f'EMP-{user}']['employee_name'] = 'Anna'
        self.done(A, installed.give, HR, 'hr_head')
        found = {r['user']: r['same_name'] for r in self.done(A, installed.installed_list)['items']}
        self.assertEqual((found[HR], found[A], found[B]), (True, True, False))

    def test_every_way_an_account_is_saved_goes_by_the_rule(self):
        """The Desk, an import, the phone's older call, a role profile: `guard_two_roles` stands before every save."""
        self.assertEqual(owner_hooks.doc_events['User']['before_save'], 'erpnext_drive_integrations.custom_hr.installed.guard_two_roles')
        self.make_owner()
        self.act(OWNER)
        doc = Account(self.world, B)
        doc.append('roles', {'role': 'HR Manager'})
        self.assertEqual(self.code(doc.save), 'administrator_protected')   # the older rule on an administrator's account comes first
        self.act(OWNER)
        doc = Account(self.world, B)
        doc.append('roles', {'role': 'HR Manager'})
        with administrators._authority():
            self.assertEqual(self.code(doc.save), 'two_roles')

    def test_one_person_may_set_up_everything_and_keeps_only_one_role_at_the_handover(self):
        with self.on_server():
            self.world.rollback()
            fake.session.user = 'Administrator'
            doc = Account(self.world, A)
            doc.append('roles', {'role': 'HR Manager'})
            installed.guard_two_roles(doc)   # the setup wizard gives every role
            self.world.write('User', A, dict(self.world.rows('User')[A], roles=['System Manager', 'HR Manager']))
            self.world.commit()
            ownership.setup()
            self.world.commit()
        self.assertIn('HR Manager', self.roles(A), 'nothing is taken while the site has no owner')
        self.make_owner()
        self.assertEqual(self.roles(A), ['System Manager'])
        found = self.done(OWNER, installed.installed_list)
        self.assertEqual([r['user'] for r in found['items'] if r['was_hr_head']], [A])
        self.assertTrue(found['no_hr_head'])

    def test_the_handover_goes_on_when_the_role_cannot_be_taken(self):
        self.world.committed['User'][A].update(roles=['System Manager', 'HR Manager'])
        def profile(*_):
            fake.local.response['code'] = 'role_profile'
            raise fake.ValidationError('a role profile')
        with mock.patch.object(installed, '_role', side_effect=profile), mock.patch.object(fake, 'log_error', create=True):
            self.make_owner()
            self.assertNotIn('code', fake.local.response, 'the answer reads as done')
            self.assertEqual(self.state()['owner']['user'], OWNER)
            self.world.write('User', A, dict(self.world.rows('User')[A], roles=['System Manager', 'HR Manager']))
            self.assertEqual({r['user']: r['both_roles'] for r in installed.items(self.state_now()) if r['both_roles']}, {A: A})

    def test_a_save_that_fails_after_the_roles_were_written_leaves_account_list_and_log_as_they_were(self):
        self.around(A, 'HR Manager')
        saved = Account.save
        def late(doc, **more):
            saved(doc, **more)
            if doc.name == A:
                raise fake.ValidationError('a rule after the save')
        # `personal_roles.settle_now` saves the same account once more, right after this part: not looked at here.
        with mock.patch.object(Account, 'save', late), mock.patch.object(fake, 'log_error', create=True), \
                mock.patch.object(personal_roles, 'settle_now'):
            self.make_owner()
        self.assertEqual(self.roles(A), ['System Manager', 'HR Manager'])
        book = self.state()['installed']
        self.assertNotIn(('off', A), [(c['act'], c['user']) for c in book.get('log', [])])
        self.assertNotIn(A, book.get('was_both', []))
        self.assertEqual(self.listed()['hr_head', A]['both_roles'], A)

    def missing(self):
        """Who was told that there is no HR Head, since the last look."""
        told = sorted(who for who, line in self.world.notices if line == 'There is no HR Head. Choose one.')
        self.world.notices.clear()
        return told

    def hourly(self):
        with self.on_server():
            self.world.rollback()
            administrators.check()
            installed.look_for_leavers()   # a job of its own (owner_hooks)
            self.world.commit()

    def test_no_hr_head_left_is_told_at_once_and_once(self):
        self.hourly()
        self.assertEqual(self.missing(), [], 'a new site: nobody has gone')
        self.done(A, installed.give, HR, 'hr_head')
        self.make_owner()
        everybody = sorted([A, B, C, OWNER])
        self.assertEqual(self.missing(), [])
        def off():
            doc = Account(self.world, HR)
            doc.enabled = 0
            with administrators._authority():
                doc.save()
        self.done(A, off)
        self.assertEqual(self.missing(), everybody, 'the account was closed')
        for _ in range(2):
            self.hourly()
        self.assertEqual(self.missing(), [], 'once, not every hour')
        self.done(OWNER, installed.give, 'second@x', 'hr_head')
        self.assertEqual(self.missing(), [])
        self.done(OWNER, installed.take, 'second@x', 'hr_head')
        self.assertEqual(self.missing(), everybody, 'taken off: another case')
        self.done(OWNER, installed.give, 'second@x', 'hr_head')
        def gone():
            doc = Account(self.world, 'second@x')
            with administrators._authority():
                doc.delete()
        self.done(OWNER, gone)
        self.assertEqual(self.missing(), everybody, 'the account was deleted')
        self.done(OWNER, installed.give, PERSON, 'hr_head')
        self.world.committed['User'][PERSON]['roles'].remove('HR Manager')   # by SQL
        self.hourly()
        self.assertEqual(self.missing(), everybody)
        self.assertEqual(self.done(OWNER, installed.installed_list)['no_hr_head'], True, 'the list goes on saying it')

    def test_a_missing_hr_head_counts_as_told_only_when_somebody_got_it(self):
        self.done(A, installed.give, HR, 'hr_head')
        self.make_owner()
        mails, everybody = [], sorted([A, B, C, OWNER])
        role = self.world.committed['User'][HR]['roles']
        with mock.patch.object(fake, 'sendmail', side_effect=lambda recipients, **_: mails.append(recipients[0]), create=True):
            role.remove('HR Manager')   # by SQL
            with mock.patch.object(ownership, 'tell', return_value=0) as nobody:
                self.hourly()
                self.assertIn('notice_no_hr_head', [call.args[1] for call in nobody.call_args_list])
            self.hourly()
            self.assertEqual((self.missing(), sorted(mails)), (everybody, everybody), 'nobody had got it: sent again')
            self.hourly()
            self.assertEqual(self.missing(), [], 'once')
            mails.clear()
            role.append('HR Manager')
            self.hourly()
            role.remove('HR Manager')
            self.hourly()
            self.assertEqual((self.missing(), mails), (everybody, []), 'another case the same day: the bell, no second mail')

    def test_an_hr_head_whose_leaving_date_has_passed_counts_as_none(self):
        """The account is still on and the staff record still says Active: the date alone says it."""
        self.done(A, installed.give, HR, 'hr_head')
        self.make_owner()
        staff, today = self.world.committed['Employee'][f'EMP-{HR}'], gates.NOW[0].date()
        for day in (None, today, today + datetime.timedelta(days=9)):   # the last day is still a working day
            staff['relieving_date'] = day
            self.hourly()
            self.assertEqual((self.missing(), self.done(OWNER, installed.installed_list)['no_hr_head']), ([], False), day)
        staff['relieving_date'] = today - datetime.timedelta(days=1)
        self.hourly()
        self.assertEqual(self.missing(), sorted([A, B, C, OWNER]), 'nobody saved anything: the hourly look sees it')
        found = self.done(OWNER, installed.installed_list)
        self.assertEqual((found['no_hr_head'], personal_roles.heads()), (True, []))
        self.assertEqual(self.listed()['hr_head', HR]['enabled'], True, 'the list still names them, to be taken off')
        self.world.committed['Employee']['EMP-NEW'] = {'user_id': HR, 'status': 'Active', 'employee_name': HR}   # came back
        self.hourly()
        self.assertFalse(self.done(OWNER, installed.installed_list)['no_hr_head'])

    def test_who_has_left_is_neither_chosen_nor_counted_as_an_administrator(self):
        yesterday = gates.NOW[0].date() - datetime.timedelta(days=1)
        self.world.committed['Employee'][f'EMP-{HR}']['relieving_date'] = yesterday
        for role in (('hr_head',), ('department_head', 'Accounts')):
            self.act(A)
            self.assertEqual(self.code(installed.give, HR, *role), 'person_inactive')
        self.make_owner()
        for user in (B, C):
            self.world.committed['Employee'][f'EMP-{user}']['relieving_date'] = yesterday
        self.act(OWNER)
        self.assertEqual(administrators.active(ownership.current()), [A])
        self.done(OWNER, administrators.remove, A)
        self.assertIn(OWNER, self.state()['admins'], 'nobody who is still here could act: the owner becomes one')
        self.world.committed['Employee'][f'EMP-{OWNER}']['relieving_date'] = yesterday
        self.act(OWNER)
        self.assertEqual(administrators.active(ownership.current()), [OWNER], 'no staff record shuts the owner out')

    def test_one_of_two_hr_heads_going_is_no_alert_and_every_new_owner_hears_of_a_missing_one(self):
        for user in (HR, 'second@x'):
            self.done(A, installed.give, user, 'hr_head')
        self.done(A, installed.take, HR, 'hr_head')
        self.assertEqual(self.missing(), [])
        self.done(A, installed.take, 'second@x', 'hr_head')
        self.hourly()
        self.assertEqual(self.missing(), [], 'nobody is told while the site is being set up')
        self.make_owner()
        self.assertEqual(self.missing(), sorted([A, B, C, OWNER]))
        self.done(OWNER, ownership.pass_on, PERSON)
        self.done(PERSON, ownership.confirm, PASSWORD)
        self.assertIn(PERSON, self.missing())

    def test_the_owner_never_holds_both_either(self):
        self.done(A, installed.give, OWNER, 'hr_head')   # an owner who is no administrator may be the HR Head
        self.make_owner()
        self.assertIn('HR Manager', self.roles(OWNER))
        self.act(OWNER)
        self.assertEqual(self.code(administrators.add, OWNER), 'two_roles', 'they take the HR Head off first')
        self.done(OWNER, installed.take, OWNER, 'hr_head')
        self.done(OWNER, administrators.add, OWNER)
        for call in (lambda: installed.give(OWNER, 'hr_head'), lambda: personal_roles.set_role(OWNER, 'HR Manager', 'add')):
            self.act(OWNER)
            self.assertEqual(self.code(call), 'two_roles')
        self.world.committed['User']['second@x']['mobile_no'] = self.world.committed['User'][OWNER]['mobile_no'] = '9845012345'
        self.act(OWNER)
        self.assertEqual(self.code(installed.give, 'second@x', 'hr_head'), 'two_roles', "nor the owner's second account")

    def last_one_goes(self):
        """The owner is the HR Head; B and C are gone; A, the last administrator, steps down."""
        self.done(A, installed.give, OWNER, 'hr_head')
        self.make_owner()
        for user in (B, C):
            self.done(OWNER, administrators.remove, user)
        self.missing()
        return self.done(A, administrators.leave)

    def test_the_last_administrator_goes_and_an_owner_who_is_the_hr_head_loses_that_role(self):
        self.assertTrue(self.last_one_goes()['owner_is_administrator'])
        self.assertEqual((self.roles(OWNER), self.state()['admins']), (['Employee', 'System Manager'], [OWNER]))
        self.assertIn(('off', 'hr_head', OWNER), [(c['act'], c['role'], c['user']) for c in self.state()['installed']['log']])
        self.assertEqual(self.missing(), [A, OWNER], 'the one who goes is still one at that moment')
        found = self.done(OWNER, installed.installed_list)
        self.assertEqual([(r['role'], r['was_hr_head'], r['both_roles']) for r in found['items']], [('administrator', True, None)])
        self.assertTrue(found['no_hr_head'])

    def test_the_owner_takes_over_also_when_the_role_cannot_be_taken_and_it_is_tried_again(self):
        def profile(*_):
            raise fake.ValidationError('a role profile')
        with mock.patch.object(installed, '_role', side_effect=profile), mock.patch.object(fake, 'log_error', create=True):
            # `_role` gives no role here either: written as the set-up would have left it.
            self.around(OWNER, 'HR Manager')
            self.make_owner()
            for user in (B, C):
                self.done(OWNER, administrators.remove, user)
            self.assertTrue(self.done(A, administrators.leave)['owner_is_administrator'])
            self.assertEqual(sorted(self.roles(OWNER)), ['Employee', 'HR Manager', 'System Manager'])
            self.assertEqual(self.listed()['administrator', OWNER]['both_roles'], OWNER)
            self.assertEqual([(r['user'], r['until_handover']) for r in installed.both_roles()], [(OWNER, False)])
            self.hourly()
            self.assertIn('HR Manager', self.roles(OWNER))
        self.missing()
        self.hourly()
        self.assertNotIn('HR Manager', self.roles(OWNER))
        self.assertEqual((installed.both_roles(), self.missing()), ([], [OWNER]))

    def test_the_owner_takes_over_with_a_second_account_that_is_the_hr_head(self):
        for user in (OWNER, HR):
            self.world.committed['User'][user]['mobile_no'] = '9845012345'
        self.done(A, installed.give, HR, 'hr_head')
        self.make_owner()
        for user in (B, C):
            self.done(OWNER, administrators.remove, user)
        self.assertTrue(self.done(A, administrators.leave)['owner_is_administrator'])
        self.assertEqual(self.listed()['administrator', OWNER]['both_roles'], HR, 'the owner sees it and decides')

    def test_an_administrator_and_hr_head_who_becomes_the_owner_keeps_one_role(self):
        self.done(A, installed.give, A, 'hr_head')
        self.make_owner(A, B)
        self.assertEqual(self.roles(A), ['Employee', 'System Manager'] if 'Employee' in self.roles(A) else ['System Manager'])
        self.assertIn(A, self.missing())

    def test_an_owner_of_the_site_config_who_takes_over_loses_it_too(self):
        self.around(OWNER, 'HR Manager')
        self.act(A)
        with mock.patch.object(ownership, 'users', return_value=[OWNER]):
            with ownership.change() as state:
                with mock.patch.object(administrators, '_others_can_act', return_value=False):
                    self.assertTrue(administrators._hand_to_owner(state, A))
            self.world.commit()
        self.assertEqual(self.roles(OWNER), ['Employee', 'System Manager'])

    # ---------- one person sets up everything ----------

    def test_nobody_is_told_anything_of_this_until_the_first_owner_confirmed(self):
        from erpnext_drive_integrations.mobile_push import events, sender
        jobs = []
        with mock.patch.object(sender, 'configured', return_value=True), mock.patch.object(sender, 'queue', return_value='short'), \
                mock.patch.object(fake, 'enqueue', lambda method, **job: jobs.append(job['users']), create=True):
            self.assertTrue(installed.quiet())
            self.done(A, installed.give, 'second@x', 'administrator')
            self.done(A, installed.give, HR, 'hr_head')
            self.done(A, installed.give, PERSON, 'department_head', 'Accounts')
            self.done(A, installed.take, PERSON, 'department_head', 'Accounts')
            self.done(A, installed.take, 'second@x', 'administrator')
            self.done(A, installed.take, HR, 'hr_head')
            before = Row(name=HR, enabled=1, roles=[Row(role='Employee')])
            for more, told in ((['HR Manager'], 0), (['System Manager'], 0), (['HR Manager', 'Stock User'], 1)):
                doc = types.SimpleNamespace(name=HR, enabled=1, get_doc_before_save=lambda: before,
                                            get=lambda key, more=more: [Row(role=r) for r in ['Employee', *more]])
                jobs.clear()
                fake.flags = type(fake.flags)()
                self.done(A, events.on_user_update, doc)
                self.assertEqual(len(jobs), told, more)
            jobs.clear()
        self.assertEqual((self.world.notices, jobs), ([], []))
        day = datetime.timedelta(days=1)
        self.world.rollback()
        self.assertEqual(len(installed.changes(ownership.now() - day, ownership.now() + day)), 6, 'and all of it is written down')
        self.make_owner()
        self.assertFalse(installed.quiet())
        self.assertEqual(self.missing(), sorted([A, B, C, OWNER]), 'at the handover, because it is true')
        self.done(OWNER, installed.give, 'second@x', 'administrator')
        self.assertTrue(self.world.notices)

    def test_the_list_says_plainly_that_the_handover_has_not_happened_yet(self):
        self.assertIs(self.done(A, installed.installed_list)['handover_done'], False)
        self.make_owner()
        self.assertIs(self.done(OWNER, installed.installed_list)['handover_done'], True)

    def test_the_first_owner_reads_what_was_done_quietly_during_set_up_until_they_confirm(self):
        def during(mailboxes, records):
            part = types.ModuleType('mailbox_access')
            part.during_setup = mailboxes
            path = 'erpnext_drive_integrations.custom_hr.mailbox_access'
            stack = contextlib.ExitStack()
            stack.enter_context(mock.patch.dict(sys.modules, {path: part} if mailboxes else {path: types.ModuleType('mailbox_access')}))
            stack.enter_context(mock.patch.object(personal_window, 'during_setup', records, create=True))
            stack.enter_context(mock.patch.object(fake, 'log_error', create=True))
            stack.enter_context(mock.patch.object(installed, '_asked', ASKED))
            return stack
        def line(user=OWNER):
            answer = self.done(user, installed.installed_list)
            return answer['setup_line'], answer['setup_uncounted']
        def broken():
            raise OSError('the registry')
        with during(lambda: 3, lambda: 5):
            self.assertEqual(line(A), (None, []), 'not for the administrator')
        self.make_owner()
        self.assertEqual(line(), (None, []), 'the other parts do not count yet')
        for mailboxes, records, said in ((3, 5, 'During set-up, 3 mailboxes were opened in an emergency and 5 personal records were read.'),
                                         (1, 1, 'During set-up, 1 mailbox was opened in an emergency and 1 personal record was read.'),
                                         (0, 0, None)):
            with during(lambda: mailboxes, lambda: records):
                self.assertEqual(line(), (said, []))
        with during(None, lambda: 5):
            self.assertEqual(line(), (None, []))
        for bad in (broken, lambda: None, lambda: -1):
            with during(bad, lambda: 5):
                self.assertEqual(line(), (owner_rules.TEXTS['list_uncounted'], ['mailbox_access']), 'never a wrong 0')
        with during(lambda: 3, lambda: 5):
            self.done(OWNER, installed.confirm, self.done(OWNER, installed.installed_list)['mark'])
            self.assertEqual(line(), (None, []), 'confirmed')
            self.done(OWNER, ownership.pass_on, PERSON)
            self.done(PERSON, ownership.confirm, PASSWORD)
            self.assertTrue(self.done(PERSON, installed.installed_list)['to_confirm'])
            self.assertEqual(line(PERSON), (None, []), 'only for the first owner')

    def test_the_first_owner_reads_where_nobody_is_the_top_person(self):
        path = 'erpnext_drive_integrations.team_tasks.areas'
        def line(answer=None, user=OWNER):
            part = types.ModuleType('areas')
            if answer:
                part.without_top = answer
            with mock.patch.dict(sys.modules, {path: part}), mock.patch.object(fake, 'log_error', create=True), \
                    mock.patch.object(installed, '_asked', lambda module, name: ASKED(module, name) if name == 'without_top' else None):
                found = self.done(user, installed.installed_list)
            return found['no_top_line'], found['setup_uncounted']
        def broken():
            raise OSError('the registry')
        two = lambda: {'projects': ['Mill', 'Project A'], 'departments': ['Stores']}   # the shape of `areas.without_top`
        none = lambda: {'projects': [], 'departments': []}
        self.assertEqual(line(two, A), (None, []), 'not for the administrator')
        self.make_owner()
        self.assertEqual(line(two), ('Nobody can let people in here yet: project Mill, Project A, Stores.', []))
        self.assertEqual((line(), line(none)), ((None, []), (None, [])), 'no such function yet, and none missing')
        self.assertEqual(line(broken), (None, ['areas']))
        self.assertEqual(line(lambda: ['Stores']), (None, ['areas']), 'another shape is not read as names')
        self.assertIsNone(ASKED('team_tasks.no_such_part', 'without_top'), 'before the branches are joined')
        self.done(OWNER, installed.confirm, self.done(OWNER, installed.installed_list)['mark'])   # it blocks nothing
        self.assertEqual(line(two), (None, []), 'confirmed')

    def test_whom_one_may_choose_and_who_sees_the_page(self):
        w = self.world.committed
        w['Department'] = {'All Departments': {'disabled': 0}, 'Old - X': {'disabled': 1, 'parent_department': 'All Departments'},
                           'Stores - X': {'disabled': 0, 'department_name': 'Stores', 'parent_department': 'All Departments'}}
        w['Employee'][f'EMP-{HR}']['department'] = 'Stores - X'
        w['User Social Login'] = {'1': {'parent': HR, 'parenttype': 'User', 'provider': 'authentik', 'username': 'hina'}}
        w['User']['second@x']['enabled'] = 0
        w['User']['Administrator'] = dict(w['User'][PERSON])
        w['User']['buyer@y'] = dict(w['User'][PERSON], user_type='Website User')
        def shown(user):
            return self.done(user, installed.chooses_heads, user)
        found = self.done(A, installed.installed_choices)
        self.assertEqual({p['user'] for p in found['people']}, {A, B, C, OWNER, PERSON, HR})
        self.assertIn({'user': HR, 'full_name': HR, 'department': 'Stores - X', 'sign_in_name': 'hina', 'head_until_handover': False}, found['people'])
        self.assertEqual(found['departments'], [{'name': 'Stores - X', 'label': 'Stores'}])
        self.assertEqual((shown(A), shown(OWNER), shown(HR)), (True, False, False))
        self.make_owner()
        self.assertEqual((shown(A), shown(OWNER), shown(HR)), (False, True, False))
        self.assertTrue(self.done(OWNER, installed.installed_choices)['people'])
        for user in (A, HR):
            self.act(user)
            self.assertEqual(self.code(installed.installed_choices), 'owner_only')
        with mock.patch.object(ownership, 'read', return_value=ownership.UNREADABLE):
            self.assertFalse(shown(OWNER), 'the app starts all the same')

    def test_the_choices_say_who_would_end_as_a_head_at_the_handover(self):
        """The same answer as the list gives once they were chosen, and as the handover does."""
        from erpnext_drive_integrations.custom_hr import personal_who
        self.world.committed['User']['second@x']['mobile_no'] = self.world.committed['User'][B]['mobile_no'] = '9876543210'

        def flagged(user):
            return {p['user'] for p in self.done(user, installed.installed_choices)['people'] if p['head_until_handover']}
        with mock.patch.object(personal_who, '_there', return_value={PERSON}):
            first = flagged(A)
            self.assertEqual(first, {A, B, C, 'second@x', PERSON}, 'administrators here, a second account of one, one at the sign-in service only')
            for user in (A, B, 'second@x', PERSON, HR):
                self.done(A, installed.give, user, 'department_head', 'Accounts')
            listed = {r['user'] for r in self.done(A, installed.installed_list)['items'] if r['role'] == 'department_head' and r['until_handover']}
            self.assertEqual(listed, first & {A, B, 'second@x', PERSON, HR})
            self.make_owner()
            self.assertEqual(set(installed.heads()), {HR}, 'and so it was')
            self.assertEqual(flagged(OWNER), set(), 'what an owner chooses stays')

    def test_one_look_at_many_people_answers_as_a_look_at_each(self):
        """`_also_administrators` reads for all at once what `personal_who.same_person` asks for two: by a mail on a staff record, either way."""
        from erpnext_drive_integrations.custom_hr import personal_who
        staff = self.world.committed['Employee']
        staff[f'EMP-{HR}']['company_email'] = B
        staff[f'EMP-{C}'] = {**staff.get(f'EMP-{C}', {}), 'name': f'EMP-{C}', 'user_id': C, 'status': 'Active', 'prefered_email': PERSON}
        self.world.rollback()
        people, admins = [HR, PERSON, 'second@x', OWNER], [A, B, C]
        each = {user for user in people if installed.same_person(user, admins) or any(personal_who.same_person(user, one) for one in admins)}
        self.assertEqual(each, {HR, PERSON})
        self.assertEqual(installed._also_administrators(people, admins), each)
        self.assertEqual(installed._also_administrators(people, []), set())

    def test_whom_the_person_already_named_chooses_stays(self):
        self.done(A, ownership.name_owner, B)
        self.assertEqual({p['user'] for p in self.done(B, installed.installed_choices)['people'] if p['head_until_handover']}, set())
        self.assertIn(B, {p['user'] for p in self.done(A, installed.installed_choices)['people'] if p['head_until_handover']})

    def test_the_list_marks_who_has_left_by_the_staff_record(self):
        self.done(A, installed.give, HR, 'hr_head')
        self.done(A, installed.give, PERSON, 'department_head', 'Accounts')
        self.make_owner()
        left = lambda: {r['user'] for r in self.done(OWNER, installed.installed_list)['items'] if r['left']}
        self.assertEqual(left(), set())
        for user in (HR, PERSON, OWNER):
            self.world.committed['Employee'][f'EMP-{user}']['relieving_date'] = '2020-01-31'
        self.assertEqual(left(), {HR, PERSON}, 'never the owner')
        self.world.committed['User'][HR]['enabled'] = 0
        self.assertEqual(left(), {PERSON}, 'the account is off: `enabled` says it')

    def test_a_paused_first_administrator_gets_the_same_no_everywhere(self):
        self.assertTrue(self.done(A, installed.chooses_heads, A))
        self.world.rollback()
        with self.on_server():
            with ownership.change() as state:
                state['paused'] = [A]
            self.world.commit()
        self.assertFalse(self.done(A, installed.chooses_heads, A))
        for call in (installed.installed_list, installed.installed_choices, lambda: installed.give(PERSON, 'department_head', 'Stores'),
                     lambda: installed.take(PERSON, 'department_head', 'Stores')):
            self.act(A)
            self.assertEqual(self.code(call), 'admin_paused')
        self.assertTrue(self.done(B, installed.chooses_heads, B), 'another first administrator')

    def test_what_the_first_administrator_chose_for_themselves_ends_at_the_handover(self):
        self.world.committed['User']['second@x']['mobile_no'] = self.world.committed['User'][A]['mobile_no'] = '9876543210'
        self.done(A, installed.give, A, 'department_head', 'Accounts')
        self.done(A, installed.give, 'second@x', 'department_head', 'Accounts')   # their own second account
        self.done(A, installed.give, PERSON, 'department_head', 'Stores')
        before = self.done(A, installed.installed_list)
        self.assertEqual(({r['user'] for r in before['items'] if r['until_handover']}, before['ended']), ({A, 'second@x'}, []))
        self.make_owner()
        self.assertEqual(installed.heads(), {PERSON: {'Stores'}})
        found = self.done(OWNER, installed.installed_list)
        self.assertEqual([(r['user'], r['department'], bool(r['full_name']), bool(r['at'])) for r in found['ended']],
                         [(A, 'Accounts', True, True), ('second@x', 'Accounts', True, True)])
        self.assertEqual([r['user'] for r in found['items'] if r['role'] == 'department_head'], [PERSON])
        self.done(OWNER, installed.give, A, 'department_head', 'Accounts')   # the owner may choose them again: that stays
        found = self.done(OWNER, installed.installed_list)
        self.assertEqual([r['user'] for r in found['ended']], ['second@x'])
        self.done(OWNER, installed.confirm, found['mark'])
        self.assertEqual(self.done(OWNER, installed.installed_list)['ended'], [])
        self.done(OWNER, installed.give, OWNER, 'department_head', 'Stores')
        self.done(OWNER, ownership.pass_on, PERSON)
        self.done(PERSON, ownership.confirm, PASSWORD)
        self.assertEqual(installed.heads(), {A: {'Accounts'}, OWNER: {'Stores'}, PERSON: {'Stores'}}, "an owner's own choice is none of set-up")

    def heads_on_the_list(self, user=OWNER):
        found = self.done(user, installed.installed_list)
        return ({r['user'] for r in found['items'] if r['role'] == 'department_head'}, [(r['user'], r['department']) for r in found['ended']],
                {r['user'] for r in found['items'] if r['role'] == 'department_head' and r['until_handover']})

    def test_no_administrator_stays_a_head_through_the_handover_unless_the_owner_chose_them(self):
        """Two administrators could have made each other heads during set-up."""
        self.world.committed['User']['second@x']['mobile_no'] = self.world.committed['User'][C]['mobile_no'] = '9876543210'
        self.done(A, installed.give, B, 'department_head', 'Accounts')
        self.done(B, installed.give, A, 'department_head', 'Stores')
        self.done(A, installed.give, 'second@x', 'department_head', 'Stores')   # the second account of an administrator
        self.done(A, installed.give, PERSON, 'department_head', 'Stores')
        self.assertEqual(self.heads_on_the_list(A)[2], {A, B, 'second@x'})
        self.make_owner()
        ended = [(B, 'Accounts'), (A, 'Stores'), ('second@x', 'Stores')]
        self.assertEqual((installed.heads(), sorted(self.heads_on_the_list()[1])), ({PERSON: {'Stores'}}, sorted(ended)))
        off = [(r['user'], r['department']) for r in self.state()['installed']['log'] if (r['act'], r['role']) == ('off', 'department_head')]
        self.assertEqual(sorted(off), sorted(ended), 'the log and the weekly report have them too')
        self.done(OWNER, installed.give, B, 'department_head', 'Accounts')
        self.done(OWNER, ownership.pass_on, PERSON)
        self.done(PERSON, ownership.confirm, PASSWORD)
        self.assertEqual(installed.heads(), {PERSON: {'Stores'}, B: {'Accounts'}}, 'what an earlier owner chose stays')

    def test_a_head_nobody_is_known_to_have_chosen_was_not_chosen_by_the_owner(self):
        with self.on_server():
            self.world.rollback()
            with ownership.change() as state:
                state['installed']['department_head'] = {'Accounts': {B: {'by': None, 'at': None}, HR: {'by': None, 'at': None}},
                                                         'Stores': {C: {'by': 'Administrator', 'at': ownership.now().isoformat()}}}
            self.world.commit()
        self.assertEqual(self.heads_on_the_list(A)[2], {B, C})
        self.make_owner()
        self.assertEqual((installed.heads(), sorted(self.heads_on_the_list()[1])), ({HR: {'Accounts'}}, [(B, 'Accounts'), (C, 'Stores')]))

    def test_the_first_administrator_who_becomes_the_owner_chose_as_the_owner(self):
        self.done(A, installed.give, B, 'department_head', 'Accounts')
        self.done(B, installed.give, C, 'department_head', 'Stores')
        self.done(A, ownership.name_owner, A)
        self.assertEqual(self.heads_on_the_list(A)[2], {C})
        self.done(A, ownership.confirm, PASSWORD)
        self.assertEqual(self.heads_on_the_list(A)[:2], ({B}, [(C, 'Stores')]))

    def test_an_administrator_of_the_sign_in_service_only_ends_too_and_an_unreadable_approval_stops_no_handover(self):
        from erpnext_drive_integrations.custom_hr import personal_who
        self.done(A, installed.give, PERSON, 'department_head', 'Accounts')
        self.done(A, installed.give, B, 'department_head', 'Stores')
        with mock.patch.object(personal_who, '_there', return_value={PERSON}) as there:
            self.assertEqual(self.heads_on_the_list(A)[2], {PERSON, B})
            self.assertFalse(there.call_args.args[1], 'no question to the sign-in service')
        with mock.patch.object(personal_who, '_there', side_effect=ValueError('unreadable')):
            self.make_owner()
        self.assertEqual(installed.heads(), {PERSON: {'Accounts'}}, 'those here are known all the same')

    def test_an_approval_that_could_not_be_read_at_the_handover_is_looked_at_again(self):
        from erpnext_drive_integrations.custom_hr import personal_who
        self.done(A, installed.give, PERSON, 'department_head', 'Accounts')
        self.done(A, installed.give, HR, 'department_head', 'Stores')
        with mock.patch.object(personal_who, '_there', side_effect=ValueError('unreadable')):
            self.make_owner()
            self.hourly()
        self.done(OWNER, installed.confirm, self.done(OWNER, installed.installed_list)['mark'])
        self.assertEqual(set(installed.heads()), {PERSON, HR})
        with mock.patch.object(personal_who, '_there', return_value={PERSON}):
            self.hourly()
            self.assertEqual(installed.heads(), {HR: {'Stores'}})
            found = self.done(OWNER, installed.installed_list)
            self.assertEqual(([r['user'] for r in found['ended']], found['to_confirm']), ([PERSON], True), 'the list comes back')
            self.done(OWNER, installed.give, HR, 'department_head', 'Accounts')
        with mock.patch.object(personal_who, '_there', return_value={HR}):
            self.hourly()
        self.assertEqual(installed.heads(), {HR: {'Stores', 'Accounts'}}, 'read once: what comes later is no part of the handover')

    def left(self, user, day=None, save=True):
        """The staff record gets a leaving date, by an ordinary save or by the clock."""
        self.world.committed['Employee'][f'EMP-{user}']['relieving_date'] = day
        if save:
            with self.on_server():
                self.world.rollback()
                self.world.event('Employee', 'on_update', types.SimpleNamespace(has_value_changed=lambda field: field == 'relieving_date', name=f'EMP-{user}',
                                                                               status='Active', get={'user_id': user, 'name': f'EMP-{user}'}.get))
                self.world.commit()

    def test_who_no_longer_counts_by_the_staff_record_hears_it_and_so_does_the_owner(self):
        today = gates.NOW[0].date()
        yesterday, tomorrow = str(today - datetime.timedelta(days=1)), str(today + datetime.timedelta(days=1))

        def heard():
            found = sorted((who, line) for who, line in self.world.notices if line.startswith('By the staff record'))
            self.world.notices.clear()
            return found

        def words(user, what, *people):
            line = f'By the staff record, {ownership.full_name(user)} has left and no longer counts as {what}. If this is wrong, ask HR.'
            return sorted((who, line) for who in people)
        self.done(A, installed.give, HR, 'hr_head')
        self.left(C, yesterday)
        self.hourly()
        self.make_owner()
        self.hourly()
        self.assertEqual(heard(), [], 'not before the handover, and nothing of that time later')
        self.left(B, tomorrow)
        self.hourly()
        self.assertEqual(heard(), [], 'a last day that is still to come')
        self.left(B, yesterday, save=False)
        self.hourly()
        self.assertEqual(heard(), words(B, 'administrator', OWNER, B), 'by the clock or a script: within the hour')
        with mock.patch.object(personal_window, 'quiet', lambda actor=None: True):
            self.left(HR, yesterday)
        self.assertEqual(heard(), words(HR, 'HR Head', OWNER, HR), 'at the save, and no window for moving data silences it')
        self.hourly()
        self.assertEqual(heard(), [], 'once')
        self.left(HR)
        self.world.committed['User'][HR]['enabled'] = 0
        self.left(HR, yesterday)
        self.assertEqual(heard(), words(HR, 'HR Head', OWNER), 'here again and gone again is a new change; with the account off the owner alone')
        self.left(PERSON, yesterday)
        self.left(OWNER, yesterday)
        self.assertEqual(heard(), [], 'nobody with one of the two roles, and never the owner')

    def test_who_no_longer_counts_is_told_again_until_the_owner_got_it_and_mailed_once_a_day(self):
        def heard():
            found = sorted(who for who, line in self.world.notices if line.startswith('By the staff record'))
            self.world.notices.clear()
            return found
        self.make_owner()
        self.done(OWNER, installed.confirm, self.done(OWNER, installed.installed_list)['mark'])
        yesterday, mails = str(gates.NOW[0].date() - datetime.timedelta(days=1)), []
        self.world.committed['Employee'][f'EMP-{B}']['employee_name'] = '  Bina\n "The Boss"  ' + 'x' * 80
        name = ("Bina 'The Boss' " + 'x' * 80)[:59] + '\u2026'
        with mock.patch.object(fake, 'sendmail', side_effect=lambda recipients, subject, **_: mails.append((recipients[0], subject)), create=True):
            self.world.committed['User'][OWNER]['enabled'] = 0
            self.left(B, yesterday, save=False)
            self.hourly()
            self.assertEqual((heard(), mails), ([], []), 'the owner could not be told: nobody yet, and it is not taken for told')
            self.world.committed['User'][OWNER]['enabled'] = 1
            self.hourly()
            self.assertEqual(heard(), sorted([OWNER, B]))
            self.assertEqual(sorted(mails), sorted((who, f'By the staff record, {name} has left and no longer counts as administrator. If this is wrong, ask HR.')
                                                   for who in (OWNER, B)))
            mails.clear()
            for hours, mailed in ((2, []), (25, sorted([OWNER, B]))):
                self.left(B)
                gates.NOW[0] += datetime.timedelta(hours=hours)
                self.left(B, yesterday)
                self.assertEqual((heard(), sorted(who for who, _line in mails)), (sorted([OWNER, B]), mailed), 'the bell every time, a mail once a day')
        self.assertIn(installed.__name__ + '.look_for_leavers', owner_hooks.scheduler_events['hourly'])

    def test_a_record_that_cannot_be_read_stops_no_list(self):
        self.done(A, installed.give, HR, 'hr_head')
        self.world.committed['Employee'][f'EMP-{HR}']['relieving_date'] = '2020-01-31'
        self.world.rollback()
        with mock.patch.object(ownership, 'read', lambda: ownership.UNREADABLE):
            self.assertIs(access.works_here(HR), False)

    def test_a_renamed_owner_is_still_the_one_who_chose(self):
        self.make_owner()
        self.done(OWNER, installed.give, B, 'department_head', 'Accounts')
        with self.on_server():
            self.world.rollback()
            with ownership.change() as state:
                installed.renamed(state, OWNER, 'new-name@x')
            self.world.commit()
        book = self.state()['installed']
        self.assertEqual((book['owners'], book['department_head']['Accounts'][B]['by']), (['new-name@x'], 'new-name@x'))

    def test_the_start_answer_says_it_and_the_contract_covers_the_calls(self):
        from erpnext_drive_integrations.custom_hr import contract
        source = (Path(installed.__file__).parent / 'app_start.py').read_text(encoding='utf-8')
        self.assertIn("'chooses_heads': installed.chooses_heads(user)", source)
        # The app's page came with these calls and the new number (P398, #225 8122142610).
        self.assertIn('custom_hr/installed.py', contract.MODULES)
        self.assertEqual(contract.compute(), contract.FINGERPRINT)

    def test_whether_it_is_quiet_is_asked_in_one_place_and_a_missing_function_is_no(self):
        with mock.patch.object(personal_window, 'quiet', return_value=True, create=True) as asked:
            self.assertTrue(installed.quiet(A))
        asked.assert_called_once_with(A)
        with mock.patch.object(personal_window, 'quiet', None, create=True):
            self.assertFalse(installed.quiet())

    def test_the_first_administrator_may_be_the_hr_head_until_the_handover_and_never_again(self):
        found = self.done(A, installed.installed_list)
        self.assertEqual((found['both_until_handover'], installed.both_roles()), (A, []))
        self.act(A)
        self.assertEqual(self.code(installed.give, B, 'hr_head'), 'two_roles', 'only for themselves')
        self.done(A, installed.give, A, 'hr_head')
        self.assertEqual({key[1] for key, row in self.listed(A).items() if row['until_handover']}, {A})
        self.assertEqual([(r['user'], r['until_handover'], bool(r['since'])) for r in installed.both_roles()], [(A, True, True)])
        self.make_owner()
        self.assertEqual((self.roles(A), installed.both_roles()), (['System Manager'], []))
        self.assertIsNone(self.done(OWNER, installed.installed_list)['both_until_handover'])
        for who, call in ((OWNER, lambda: installed.give(A, 'hr_head')), (OWNER, lambda: personal_roles.set_role(A, 'HR Manager', 'add'))):
            self.act(who)
            self.assertEqual(self.code(call), 'two_roles')
        self.act(A)
        self.assertEqual(self.code(installed.give, A, 'hr_head'), 'owner_only')
        with self.on_server():
            self.world.rollback()
            doc = Account(self.world, A)
            doc.append('roles', {'role': 'HR Manager'})
            self.assertEqual(self.code(doc.save), 'two_roles', 'on the server neither')

    def test_an_installed_administrator_does_not_choose_themselves_as_hr_head(self):
        self.done(A, installed.give, 'second@x', 'administrator')
        self.enrolled.add('second@x')
        self.act('second@x')
        self.assertEqual(self.code(installed.give, 'second@x', 'hr_head'), 'owner_only')

    # ---------- the heads ----------

    def test_who_heads_a_department_before_the_update_stays_its_head_and_a_designation_makes_none_after_it(self):
        w = self.world
        w.committed['Team Task Level'] = {'Lead': {'designation': 'Lead', 'level': 'Department head'}}
        w.committed['Employee'][f'EMP-{PERSON}'].update(designation='Lead', department='Stores')
        with self.on_server():
            w.rollback()
            with ownership.change() as state:
                state.pop('installed')
            w.commit()
            self.assertIsNone(installed.heads())
            w.rollback()
            ownership.setup()
            w.commit()
        self.assertEqual(installed.heads(), {PERSON: {'Stores'}})
        words = ('top', 'head', 'pm', 'supervisor')
        for level, user, answer in (('head', PERSON, ('head', {'Stores'})), ('head', HR, ('supervisor', set())), ('member', PERSON, ('head', {'Stores'})),
                                    ('pm', PERSON, ('pm', {'Stores'})), ('pm', HR, ('pm', set())), ('top', HR, ('top', set()))):
            self.assertEqual(installed.level(user, level, {'Accounts'}, installed.heads(), *words), answer)
        self.assertEqual(installed.level(HR, 'head', {'Accounts'}, None, *words), ('head', {'Accounts'}), 'before the first migrate: as it was')

    def test_a_renamed_department_and_account_keep_their_head(self):
        self.done(A, installed.give, PERSON, 'department_head', 'Accounts')
        self.act(A)
        installed.department_renamed(None, 'after_rename', 'Accounts', 'Finance')
        self.world.commit()
        self.assertEqual(installed.heads(), {PERSON: {'Finance'}})
        with self.on_server():
            self.world.rollback()
            administrators.after_rename(None, 'after_rename', PERSON, 'pm2@x')
            self.world.commit()
        self.assertEqual(installed.heads(), {'pm2@x': {'Finance'}})
        self.done(A, installed.give, 'second@x', 'administrator')
        with self.on_server():
            self.world.rollback()
            administrators.after_rename(None, 'after_rename', 'second@x', 'third@x')
            self.world.commit()
        self.assertFalse(installed.is_first('third@x', self.state()), 'a new name makes no first administrator')

    def test_a_merged_department_brings_no_head_along_and_a_deleted_account_none(self):
        self.done(A, installed.give, PERSON, 'department_head', 'Accounts')
        self.done(A, installed.give, HR, 'department_head', 'Stores')
        self.make_owner()
        self.done(OWNER, installed.confirm, self.done(OWNER, installed.installed_list)['mark'])
        self.act(HR)
        installed.department_renamed(None, 'after_rename', 'Stores', 'Accounts', merge=True)
        self.world.commit()
        self.assertEqual(installed.heads(), {PERSON: {'Accounts'}})
        self.assertTrue(installed.waiting(self.state()), 'the owner looks again')
        found = self.done(OWNER, installed.installed_list)
        self.assertEqual(found['merged_lines'], ['Stores is now part of Accounts. Its head was taken off. Please look at the list again.'])
        with self.assertRaises(Exception) as refused:
            self.done(OWNER, installed.confirm, 'old')
        self.assertIn('The list has changed. Please look again. Nothing was changed.', str(refused.exception))
        self.done(OWNER, installed.confirm, found['mark'])
        self.assertEqual(self.done(OWNER, installed.installed_list)['merged_lines'], [])
        with mock.patch.object(installed.frappe.db, 'get_value', lambda *a, **k: 'Accounts'):
            self.assertEqual(installed._labels('Stores - AB', 'Accounts - AB'), ['Stores', 'Accounts'])
            self.assertEqual(installed._labels('The "old"  Stores - AB', 'Accounts - AB')[0], "The 'old' Stores")
        self.act(A)
        installed.deleted(PERSON)
        self.world.commit()
        self.assertEqual(installed.heads(), {})
        self.done(OWNER, installed.give, HR, 'hr_head')
        self.act(A)
        installed.deleted(HR)
        self.world.commit()
        self.assertEqual(self.state()['installed']['hr_head'], {})

    def test_a_head_hears_it_on_the_phone_and_the_app_sees_another_number(self):
        """The app's own alert "your access changed": its kind, nobody's name and no role. For the HR Head and an administrator the save of the
        account sends it (mobile_push/hooks.py, tests/test_access_changed.py)."""
        from erpnext_drive_integrations.mobile_push import hooks, sender
        self.assertTrue(hooks.doc_events['User']['on_update'].endswith('.on_user_update'))
        jobs = []
        def told(call, *args, **kwargs):
            jobs.clear()
            fake.flags = type(fake.flags)()   # another request
            self.done(OWNER, call, *args, **kwargs)
            return [(method, job['users'], job['kind']) for method, job in jobs]
        self.make_owner()
        with mock.patch.object(sender, 'configured', return_value=True), mock.patch.object(sender, 'queue', return_value='short'), \
                mock.patch.object(fake, 'enqueue', lambda method, **job: jobs.append((method, job)), create=True):
            alert = [(sender.JOB + 'deliver', [PERSON], 'access_changed')]
            self.assertEqual(told(installed.give, PERSON, 'department_head', 'Accounts'), alert)
            self.assertEqual((installed.headed(PERSON), installed.headed(HR)), (['Accounts'], []))
            self.assertEqual(told(installed.give, PERSON, 'department_head', 'Stores'), alert)
            self.assertEqual(told(installed.take, PERSON, 'department_head', 'Accounts'), alert)
            self.assertEqual(told(installed.department_renamed, None, 'after_rename', 'Stores', 'Accounts', merge=True), alert)
            with mock.patch.dict(fake.conf, {'cloud_features': {'mobile_push': False}}):
                self.assertEqual(told(installed.give, PERSON, 'department_head', 'Accounts'), [])

    def test_the_calls_are_signed_and_once(self):
        self.done(A, installed.give, PERSON, 'department_head', 'Accounts')
        self.guard.assert_called_with('approve')
        self.make_owner()
        self.signatures.clear()
        self.done(OWNER, installed.take, PERSON, 'department_head', 'Accounts')
        self.assertEqual(self.signatures, [OWNER])
        page = (Path(installed.__file__).parent / 'API.md').read_text(encoding='utf-8')
        for name in ('installed_list', 'installed_choices', 'installed_give', 'installed_take', 'installed_confirm'):
            self.assertIn(f'`{name}`', page)
        for code in ('two_roles', 'request_too_old', 'owner_only'):
            self.assertIn(code, owner_rules.TEXTS)
        self.assertNotIn('installed', json.dumps(owner_rules.NO_TEXT_YET))


if __name__ == '__main__':
    unittest.main()
