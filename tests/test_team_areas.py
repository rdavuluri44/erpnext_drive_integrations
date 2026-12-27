"""Who is let into a department or a project that is not their own (owner, 27 December 2026): team_tasks/areas.py, with what the tasks and the
chat make of it.

Offline, over the stand-in site of `owner_site.py` with the real sealed records. These fail if the level "Top management", a designation, a row, HR,
an administrator or the owner opens an area; if somebody lets in themselves or a second account of theirs; if it outlives the person's work here; if
the old level still opens anything on the first day; or if a letting in or a taking back is missing on Monday.
"""
import datetime
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from owner_site import A, OWNER, PERSON, OwnerSite, fake, owner_rules, ownership, presence  # noqa: E402
import frappe.utils as utils  # noqa: E402

for name in ('cint', 'getdate', 'now_datetime', 'nowdate'):
    if not hasattr(utils, name):
        setattr(utils, name, None)
from erpnext_drive_integrations.admin_record import rules as report  # noqa: E402
from erpnext_drive_integrations.chat_rooms import rules as chat_rules, sync  # noqa: E402
from erpnext_drive_integrations.custom_hr import installed, personal_window, request_log  # noqa: E402
from erpnext_drive_integrations.team_tasks import areas, hooks, permissions, rules, service  # noqa: E402

HEAD, HEAD2, PM, BOSS, MEENA, HR, MEENA2 = 'head@x', 'head2@x', 'manager@x', 'boss@x', 'meena@x', 'hr@x', 'meena2@x'
LAYOUT = [{'space': 'Head Office', 'head_office': True, 'rooms': ['Accounts', 'Stores', 'Management', {'name': 'Money', 'departments': ['Accounts', 'Stores']},
                                                                  {'name': 'Notices', 'everyone': True}]},
          {'space': 'North', 'projects': ['P-1'], 'rooms': ['Accounts', 'Stores', 'Site talk', {'name': 'Pay', 'departments': ['Accounts'], 'closed': True}]}]
MANAGEMENT, PAY = 'room-head-office-management', 'room-north-pay'
WEEK = datetime.timedelta(days=7)


def task(department=None, project=None):
    return {'name': 't', 'department': department, 'project': project, 'responsible': 'other@x', 'assigned_by': 'other@x', 'state': rules.OPEN}


class Areas(OwnerSite):
    def setUp(self):
        super().setUp()
        w = self.world
        designation = {HEAD: 'Accountant', HEAD2: 'Accountant', PM: 'Project Manager', BOSS: 'Director', MEENA: 'Clerk', HR: 'HR Manager',
                       MEENA2: 'Clerk'}
        for user, title in designation.items():
            w.committed['User'][user] = {'enabled': 1, 'user_type': 'System User', 'email': user, 'role_profiles': [],
                                         'roles': ['HR Manager'] if user == HR else ['Employee'], 'full_name': user.split('@')[0].title()}
            w.committed['Employee'][f'EMP-{user}'] = {'user_id': user, 'status': 'Active', 'employee_name': user, 'designation': title}
            self.enrolled.add(user)
        for user in (A, OWNER, PERSON, 'bina@x', 'carl@x'):
            w.committed['Employee'][f'EMP-{user}']['employee_name'] = user
        w.committed['Employee'][f'EMP-{MEENA}']['cell_number'] = w.committed['Employee'][f'EMP-{MEENA2}']['cell_number'] = '9876512345'
        w.committed['Department'] = {'Accounts - X': {'department_name': 'Accounts', 'is_group': 0, 'disabled': 0},
                                     'Stores - X': {'department_name': 'Stores', 'is_group': 0, 'disabled': 0},
                                     'All': {'department_name': 'All', 'is_group': 1, 'disabled': 0}}
        w.committed['Project'] = {'P-1': {'project_name': 'Bridge', 'status': 'Open'}, 'P-2': {'project_name': 'Tunnel', 'status': 'Open'},
                                  'P-3': {'project_name': 'Old', 'status': 'Completed'}}
        w.committed['Team Task Level'] = {'Director': {'designation': 'Director', 'level': 'Top management'},
                                          'Project Manager': {'designation': 'Project Manager', 'level': 'Project manager'}}
        w.committed['Team Task Scope Item'] = {'r1': {'parent': PM, 'parenttype': 'Team Task Scope', 'project': 'P-1'}}
        self.globals, self.suspended, self.queued, self.refused = {}, set(), [], []
        record = types.SimpleNamespace(refused=lambda *a, **k: self.refused.append(k['code']))
        fake.db.get_global, fake.db.set_global = self.globals.get, self.globals.__setitem__
        for patch in (mock.patch.object(request_log, 'once', side_effect=lambda m, r, action, **_: action()),
                      mock.patch.object(presence, 'suspended', side_effect=lambda user: user in self.suspended),
                      mock.patch.object(presence, 'signed_decisions_on', return_value=True),
                      mock.patch.object(fake, 'enqueue', create=True, side_effect=lambda name, **_: self.queued.append(name)),
                      mock.patch.object(fake, 'log_error', create=True, side_effect=lambda **_: None),
                      mock.patch.dict(sys.modules, {'erpnext_drive_integrations.admin_record.service': record}),
                      mock.patch('erpnext_drive_integrations.admin_record.service', record, create=True)):
            patch.start()
            self.addCleanup(patch.stop)
        w.commit()
        self.done(A, installed.give, HEAD, 'department_head', 'Accounts - X')
        self.switch('yes')

    def act(self, user, **more):
        super().act(user, **more)
        setattr(fake.local, areas.LOCAL, None)

    def switch(self, value):
        """What Phone App Settings calls after the owner saved it."""
        self.act(OWNER)
        areas.switched(value)
        self.queued.clear()

    def settle(self):
        """The records of this moment are those of the day the rule was switched on."""
        self.act(OWNER)
        state = areas._read()
        areas._begin(state)
        areas._save(state)

    def let(self, by, user, kind='department', area='Accounts - X'):
        return self.done(by, areas.area_let_in, kind, area, user)

    def refusal(self, by, call, *args):
        self.act(by)
        return self.code(call, *args)

    def sees(self, user, **place):
        self.act(user)
        return rules.can_see(service.who(user), task(**place))

    def mine(self, user):
        return {one['area']: one for one in self.done(user, areas.areas_list)['areas']}

    def lines(self, switch=False):
        """Of the Monday report: those of the owner's switch, or the others."""
        now = datetime.datetime.now(datetime.timezone.utc)
        return [(code, values) for _at, code, values in areas.report_lines(now - WEEK, now + WEEK) if ('switch' in code) == switch]

    # ---------- the level ----------

    def test_top_management_opens_nothing_by_itself(self):
        self.assertFalse(self.sees(BOSS, department='Accounts - X', project='P-1'))
        self.world.committed['Team Task Scope Item']['r2'] = {'parent': BOSS, 'parenttype': 'Team Task Scope', 'project': 'P-1', 'department': 'Accounts - X'}
        self.assertFalse(self.sees(BOSS, department='Accounts - X', project='P-1'), 'nor by a row')
        self.assertNotEqual(permissions.query_for(service.who(BOSS)), '')
        self.assertTrue(self.sees(HEAD, department='Accounts - X', project='P-2'), 'a head: the department across the projects')
        self.assertTrue(self.sees(PM, department='Stores - X', project='P-1'), 'a project manager: the project across the departments')
        self.assertFalse(self.sees(PM, department='Stores - X', project='P-2'))

    def test_a_row_opens_a_project_only_for_a_project_manager(self):
        for user in (HEAD, MEENA):
            self.world.committed['Team Task Scope Item'][user] = {'parent': user, 'parenttype': 'Team Task Scope', 'project': 'P-1'}
            self.assertFalse(self.sees(user, project='P-1'), user)

    def test_a_damaged_owner_record_makes_no_head_by_designation(self):
        self.world.committed['Team Task Level']['Clerk'] = {'designation': 'Clerk', 'level': 'Department head'}
        self.world.committed['Employee'][f'EMP-{MEENA}']['department'] = 'Accounts - X'
        with mock.patch.object(ownership, 'read', return_value=ownership.UNREADABLE):
            self.assertFalse(self.sees(MEENA, department='Accounts - X'))

    # ---------- letting in and taking back ----------

    def test_the_head_lets_somebody_in_who_reads_and_does_not_direct(self):
        self.let(HEAD, MEENA)
        self.act(MEENA)
        me, one = service.who(MEENA), task('Accounts - X', 'P-2')
        self.assertTrue(rules.can_see(me, one))
        self.assertFalse(rules.manages(me, one))
        self.assertFalse(rules.can_see(me, task('Stores - X', 'P-2')))
        self.assertIn("`department` in ('Accounts - X')", permissions.query_for(me))
        self.assertEqual(rules.board(me, [dict(one, responsible=None)], datetime.date(2026, 12, 27))['numbers']['needs_me'], 0)
        listed = self.mine(HEAD)['Accounts - X']
        self.assertEqual([(p['user'], p['by']) for p in listed['people']], [(MEENA, 'Head')])
        self.done(HEAD, areas.area_take_back, 'department', 'Accounts - X', MEENA)
        self.assertFalse(self.sees(MEENA, department='Accounts - X'))
        self.assertEqual([row['act'] for row in self.mine(HEAD)['Accounts - X']['history']], ['off', 'in'])

    def test_it_is_signed_on_the_key_phone(self):
        before = len(self.signatures)
        self.let(HEAD, MEENA)
        self.assertEqual(self.signatures[before:], [HEAD])
        self.act(HEAD, app=False)
        self.assertEqual(self.code(areas.area_let_in, 'department', 'Accounts - X', PM), 'phone_only')

    def test_nobody_else_does_it_in_their_place(self):
        self.make_owner()
        for user in (A, HR, OWNER, PM, BOSS, MEENA):
            for call in (areas.area_let_in, areas.area_take_back):
                self.assertEqual(self.refusal(user, call, 'department', 'Accounts - X', PERSON), 'area_head_only', user)
            self.assertEqual(self.refusal(user, areas.area_answer, 'department', 'Accounts - X', [BOSS]), 'area_head_only', user)
            self.assertNotIn('Accounts - X', self.mine(user))
        self.assertEqual(self.refused, ['area_head_only'] * 3, 'the tries of the administrator are written down')
        self.assertEqual(self.refusal(HEAD, areas.area_let_in, 'project', 'P-1', MEENA), 'area_manager_only', 'a head is not the project manager')
        self.assertEqual(self.refusal(HEAD, areas.area_let_in, 'department', 'Stores - X', MEENA), 'area_head_only', 'another department')
        self.let(PM, MEENA, 'project', 'P-1')
        self.assertTrue(self.sees(MEENA, project='P-1'))

    def test_who_may_write_the_rows_lets_nobody_into_a_project(self):
        """An administrator and HR may write the level and the row that make a project manager, for a second account of theirs too."""
        rows, staff = self.world.committed['Team Task Scope Item'], self.world.committed['Employee']
        for user in (A, HR, MEENA):
            staff[f'EMP-{user}']['designation'] = 'Project Manager'
            rows[user] = {'parent': user, 'parenttype': 'Team Task Scope', 'project': 'P-2'}
        staff[f'EMP-{A}']['cell_number'] = '9876512345'   # the administrator's own number: Meena's account is theirs
        for user in (A, HR, MEENA):
            self.assertEqual(self.refusal(user, areas.area_let_in, 'project', 'P-2', PERSON), 'area_manager_only', user)

    def test_nobody_lets_in_themselves_or_a_second_account(self):
        self.done(A, installed.give, MEENA, 'department_head', 'Stores - X')
        for user in (MEENA, MEENA2):
            self.assertEqual(self.refusal(MEENA, areas.area_let_in, 'department', 'Stores - X', user), 'area_not_for_yourself', user)

    def test_what_is_refused(self):
        self.let(HEAD, MEENA)
        self.world.committed['Team Task Level']['Clerk'] = {'designation': 'Clerk', 'level': 'No login'}
        self.world.committed['Employee'].pop(f'EMP-{PERSON}')
        for user, code in ((PM, None), (MEENA, 'person_inactive'), (PERSON, 'person_inactive'), ('nobody@x', 'not_found')):
            if code:
                self.assertEqual(self.refusal(HEAD, areas.area_let_in, 'department', 'Accounts - X', user), code, user)
        self.world.committed['Team Task Level'].pop('Clerk')
        self.assertEqual(self.refusal(HEAD, areas.area_let_in, 'department', 'Accounts - X', MEENA), 'area_already')
        self.assertEqual(self.refusal(HEAD, areas.area_take_back, 'department', 'Accounts - X', BOSS), 'area_not_in')
        for kind, area in (('king', 'x'), ('department', 'No such'), ('department', ''), ('project', 'Accounts - X')):
            self.assertEqual(self.refusal(HEAD, areas.area_let_in, kind, area, MEENA), 'not_found')

    def test_the_next_head_takes_back_what_the_one_before_gave(self):
        self.let(HEAD, MEENA)
        self.done(A, installed.take, HEAD, 'department_head', 'Accounts - X')
        self.done(A, installed.give, HEAD2, 'department_head', 'Accounts - X')
        self.assertTrue(self.sees(MEENA, department='Accounts - X'), 'it stays with the area')
        self.assertEqual(self.refusal(HEAD, areas.area_take_back, 'department', 'Accounts - X', MEENA), 'area_head_only')
        self.done(HEAD2, areas.area_take_back, 'department', 'Accounts - X', MEENA)
        self.assertFalse(self.sees(MEENA, department='Accounts - X'))

    def test_two_at_the_same_moment(self):
        self.act(HEAD)
        state = areas.read()
        self.let(HEAD, MEENA)
        with self.assertRaises(areas.Changed):
            areas._keep(state)

    # ---------- the end by itself ----------

    def test_it_ends_with_the_person_and_does_not_come_back(self):
        staff, users = self.world.committed['Employee'], self.world.committed['User']
        for end, back in ((lambda: staff[f'EMP-{MEENA}'].update(status='Left'), lambda: staff[f'EMP-{MEENA}'].update(status='Active')),
                          (lambda: users[MEENA].update(enabled=0), lambda: users[MEENA].update(enabled=1)),
                          (lambda: self.suspended.add(MEENA), lambda: self.suspended.discard(MEENA)),
                          (lambda: staff[f'EMP-{MEENA}'].update(user_id='x'), lambda: staff[f'EMP-{MEENA}'].update(user_id=MEENA))):
            self.world.rollback()
            self.let(HEAD, MEENA)
            end()
            self.assertFalse(self.sees(MEENA, department='Accounts - X'), 'at once')
            self.act(A)
            areas.person_changed(types.SimpleNamespace(doctype='User', name=MEENA, get=lambda key: None))
            back()
            self.assertFalse(self.sees(MEENA, department='Accounts - X'), 'and for good')
        self.assertEqual([code for code, _ in self.lines()].count('line_area_over_department'), 4)

    def test_a_new_account_or_area_of_the_same_name_begins_empty(self):
        self.let(HEAD, MEENA)
        self.act(A)
        areas.account_gone(types.SimpleNamespace(name=MEENA), 'after_delete')
        self.assertFalse(self.sees(MEENA, department='Accounts - X'))
        self.let(PM, MEENA, 'project', 'P-1')
        project = types.SimpleNamespace(doctype='Project', name='P-1')
        areas.area_renamed(project, 'after_rename', 'P-1', 'P-9', False)
        self.assertEqual((self.sees(MEENA, project='P-9'), self.sees(MEENA, project='P-1')), (True, False))
        areas.area_renamed(project, 'after_rename', 'P-9', 'P-2', True)
        self.assertEqual((self.sees(MEENA, project='P-9'), self.sees(MEENA, project='P-2')), (False, False), 'not into the one it is merged with')

    def test_a_record_that_is_gone_or_damaged_lets_nobody_in_and_stops_no_task(self):
        self.let(HEAD, MEENA)
        with areas._registry() as db:
            db.execute('DELETE FROM team_areas')
        self.assertFalse(self.sees(MEENA, department='Accounts - X'))
        self.assertTrue(self.sees(HEAD, department='Accounts - X'))
        self.assertEqual(self.refusal(HEAD, areas.area_let_in, 'department', 'Accounts - X', MEENA), 'server_only')
        with self.assertRaises(ValueError):
            self.lines()

    # ---------- the first day ----------

    def test_the_first_day_each_top_person_answers_for_their_area(self):
        self.assertEqual([p['user'] for p in self.mine(HEAD)['Accounts - X']['waiting']], [BOSS])
        self.assertEqual([p['user'] for p in self.mine(PM)['P-1']['waiting']], [BOSS])
        self.assertEqual(self.refusal(HEAD, areas.area_answer, 'department', 'Accounts - X', [MEENA]), 'request_too_old', 'only who waits')
        self.done(HEAD, areas.area_answer, 'department', 'Accounts - X', '["boss@x"]', None)
        self.done(PM, areas.area_answer, 'project', 'P-1', None, [BOSS])
        self.assertEqual((self.sees(BOSS, department='Accounts - X'), self.sees(BOSS, project='P-1')), (True, False))
        self.assertEqual((self.mine(HEAD)['Accounts - X']['waiting'], self.mine(PM)['P-1']['waiting']), ([], []), 'asked once')
        self.assertEqual(self.refusal(PM, areas.area_answer, 'project', 'P-1', [BOSS]), 'request_too_old')
        self.assertEqual([code for code, _ in self.lines()], ['line_area_in_department', 'line_area_no_project'])

    def test_the_list_is_made_once(self):
        self.world.committed['Employee'][f'EMP-{MEENA}']['designation'] = 'Director'
        self.assertEqual([p['user'] for p in self.mine(HEAD)['Accounts - X']['waiting']], [BOSS], 'a designation given afterwards asks nobody')

    # ---------- the rooms ----------

    def rooms(self, user):
        """The rooms the person is in, without the one of everybody."""
        self.act(A)
        people = sync.collect_people({user: 'raj.d'})
        found = chat_rules.space_members(chat_rules.wanted_spaces(LAYOUT), people, [], sync._departments(), True, areas.kept_rooms())
        return sorted(alias for alias, names in found.items() if names and alias.startswith('room') and alias != 'room-head-office-notices')

    def with_groups(self):
        patch = mock.patch.dict(fake.conf, {'chat_spaces': LAYOUT})
        patch.start()
        self.addCleanup(patch.stop)

    # ---------- the groups of nobody else, and the closed rooms ----------

    def test_only_the_hr_head_lets_people_into_a_group(self):
        self.with_groups()
        self.act(A)
        self.assertEqual(set(sync.groups()), {MANAGEMENT, 'room-head-office-money', PAY}, 'no project and no single department, or closed')
        self.make_owner()
        for user in (A, OWNER, HEAD, PM, BOSS, MEENA):
            for call in (areas.area_let_in, areas.area_take_back):
                self.assertEqual(self.refusal(user, call, 'group', MANAGEMENT, PERSON), 'area_hr_head_only', user)
        self.let(HR, BOSS, 'group', MANAGEMENT)
        self.assertEqual(self.rooms(BOSS), [MANAGEMENT])
        self.assertEqual([p['name'] for p in self.mine(HR)[MANAGEMENT]['people']], ['Boss'])
        self.done(HR, areas.area_take_back, 'group', MANAGEMENT, BOSS)
        self.assertEqual(self.rooms(BOSS), [])
        for area in ('room-head-office-notices', 'room-north-accounts', 'room-nowhere'):
            self.assertEqual(self.refusal(HR, areas.area_let_in, 'group', area, BOSS), 'not_found', area)

    def test_without_an_hr_head_nobody_is_let_into_a_group(self):
        self.with_groups()
        roles = self.world.committed['User']
        roles[HR]['roles'] = ['Employee']
        self.assertEqual(self.refusal(HR, areas.area_let_in, 'group', MANAGEMENT, BOSS), 'area_hr_head_only')
        roles[A]['roles'] = ['System Manager', 'HR Manager']
        self.assertEqual(self.refusal(A, areas.area_let_in, 'group', MANAGEMENT, BOSS), 'area_hr_head_only', 'an administrator is no HR Head')
        roles[MEENA]['roles'] = ['HR Manager']
        roles[MEENA2]['roles'] = ['System Manager']
        self.assertEqual(self.refusal(MEENA, areas.area_let_in, 'group', MANAGEMENT, BOSS), 'area_hr_head_only', 'nor with a second account')

    def test_the_hr_heads_own_entry_needs_the_owner(self):
        self.with_groups()
        self.make_owner()
        roles = self.world.committed['User']
        roles[MEENA]['roles'] = ['HR Manager']
        for by, whom in ((MEENA, MEENA), (MEENA, MEENA2), (HR, MEENA)):
            self.assertEqual(self.refusal(by, areas.area_let_in, 'group', MANAGEMENT, whom), 'owner_only', (by, whom))
        listed = self.done(OWNER, areas.areas_list)
        self.assertEqual([p['user'] for p in listed['people'] if p['owner_decides']], [HR, MEENA2, MEENA])
        self.assertEqual({one['area'] for one in listed['areas']}, set(sync.groups()))
        self.assertEqual([one['waiting'] for one in listed['areas']], [[]] * 3, 'the owner is not asked about the others')
        self.assertEqual(self.rooms(MEENA), [], 'the role alone opens none')
        self.let(OWNER, MEENA, 'group', MANAGEMENT)
        self.assertEqual(self.rooms(MEENA), [MANAGEMENT])
        self.assertEqual([p['user'] for one in self.done(OWNER, areas.areas_list)['areas'] for p in one['people']], [MEENA])
        self.assertEqual(self.lines()[-1][1]['role'], 'owner')

    def test_a_closed_room_opens_with_no_department_project_or_level(self):
        self.with_groups()
        self.world.committed['Employee'][f'EMP-{MEENA}']['department'] = 'Accounts - X'
        self.let(HEAD, BOSS)
        self.let(PM, BOSS, 'project', 'P-1')
        for user in (BOSS, HEAD, PM, MEENA):
            self.assertNotIn(PAY, self.rooms(user), user)
        self.assertIn('room-north-site-talk', self.rooms(BOSS))
        self.assertIn('room-north-site-talk', self.rooms(PM))
        self.let(HR, MEENA, 'group', PAY)
        self.assertIn(PAY, self.rooms(MEENA))

    def test_a_room_of_several_departments_keeps_its_own_people_and_opens_with_no_letting_in_of_one(self):
        self.with_groups()
        self.world.committed['Employee'][f'EMP-{MEENA}']['department'] = 'Accounts - X'
        self.settle()
        self.assertEqual(self.rooms(MEENA), ['room-head-office-accounts', 'room-head-office-money'], 'the own place stays')
        self.let(HEAD, BOSS)
        self.assertEqual(self.rooms(BOSS), ['room-head-office-accounts', 'room-north-accounts'])

    def test_the_first_day_asks_the_hr_head_about_the_groups(self):
        self.with_groups()
        self.assertEqual([p['user'] for p in self.mine(HR)[MANAGEMENT]['waiting']], [BOSS])
        self.done(HR, areas.area_answer, 'group', MANAGEMENT, None, [BOSS])
        self.assertEqual((self.mine(HR)[MANAGEMENT]['waiting'], self.rooms(BOSS)), ([], []))

    def test_the_rooms_follow_and_the_own_place_stays(self):
        self.world.committed['Employee'][f'EMP-{BOSS}']['department'] = 'Stores - X'
        self.settle()
        own = ['room-head-office-money', 'room-head-office-stores']
        self.assertEqual(self.rooms(BOSS), own, 'the own place, nothing by the level')
        self.let(HEAD, BOSS)
        self.assertEqual(self.rooms(BOSS), ['room-head-office-accounts', *own, 'room-north-accounts'])
        self.done(HEAD, areas.area_take_back, 'department', 'Accounts - X', BOSS)
        self.let(PM, BOSS, 'project', 'P-1')
        self.assertEqual(self.rooms(BOSS), [*own, 'room-north-accounts', 'room-north-site-talk', 'room-north-stores'])
        self.assertEqual(self.rooms('Administrator'), [], 'the built-in account is in no room')

    def chat(self):
        """A chat server kept in memory where Boss, Meena and the head have accounts, with every room."""
        from test_chat_rooms import MemoryChat
        self.with_groups()
        server = MemoryChat()
        named = {BOSS: 'boss.d', MEENA: 'meena.k', HEAD: 'head.a'}
        for user, row in self.world.committed['User'].items():
            row[sync.CHAT_NAME_FIELD] = named.get(user)
        for space in chat_rules.wanted_spaces(LAYOUT):
            for alias in (space['alias'], *(room['alias'] for room in space['rooms'])):
                server.rooms[alias] = {'name': alias, 'members': {server.user_id}, 'children': set()}
        for patch in (mock.patch.object(sync, 'settings', return_value={'url': 'x'}), mock.patch.object(sync, 'bot', return_value=server),
                      mock.patch.object(server, 'exists', return_value=True)):
            patch.start()
            self.addCleanup(patch.stop)
        return server

    def follows(self, user):
        """The queued job of this person ran."""
        self.assertEqual(self.queued[-1:], [sync.PERSON_JOB])
        self.act(A)
        return sync.sync_person(user)

    def in_rooms(self, server, name):
        return sorted(alias for alias, room in server.rooms.items() if f'@{name}:{server.server}' in room['members'] and alias.startswith('room'))

    def test_the_rooms_of_the_person_follow_at_once(self):
        self.let(HEAD, MEENA)
        self.assertEqual(self.queued, [], 'a site without a chat')
        server = self.chat()
        self.let(HEAD, BOSS)
        self.assertEqual(self.follows(BOSS)['failed'], 0)
        self.assertEqual(self.in_rooms(server, 'boss.d'), ['room-head-office-accounts', 'room-head-office-notices', 'room-north-accounts'])
        self.assertEqual(self.in_rooms(server, 'meena.k'), [], 'only this person')
        self.done(HEAD, areas.area_take_back, 'department', 'Accounts - X', BOSS)
        self.follows(BOSS)
        self.assertEqual(self.in_rooms(server, 'boss.d'), ['room-head-office-notices'])

    def changed(self, doctype, user, *fields, **values):
        """A record as Frappe hands it to the hooks after a save."""
        return types.SimpleNamespace(doctype=doctype, name=values.pop('name', user), get=dict(values, user_id=user, user=user).get,
                                     has_value_changed=lambda field: field in fields, get_doc_before_save=lambda: None)

    def test_a_lock_a_leaver_and_a_switched_off_account_leave_the_rooms_at_once(self):
        server, staff, users = self.chat(), self.world.committed['Employee'], self.world.committed['User']
        staff[f'EMP-{BOSS}']['department'] = 'Stores - X'
        own = ['room-head-office-money', 'room-head-office-notices', 'room-head-office-stores']
        for end, back, record, left in (
                (lambda: self.suspended.add(BOSS), self.suspended.clear, ('Presence Incident', BOSS, 'state'), own),
                (lambda: staff[f'EMP-{BOSS}'].update(status='Left'), lambda: staff[f'EMP-{BOSS}'].update(status='Active'), ('Employee', BOSS, 'status'), []),
                (lambda: users[BOSS].update(enabled=0), lambda: users[BOSS].update(enabled=1), ('User', BOSS, 'enabled'), [])):
            self.world.rollback()
            self.settle()
            self.let(HEAD, BOSS)
            self.follows(BOSS)
            self.assertIn('room-north-accounts', self.in_rooms(server, 'boss.d'))
            self.queued.clear()
            end()
            self.act(A)
            with mock.patch.object(presence, 'forget_suspended') as fresh:
                areas.person_changed(self.changed(*record))
            self.assertEqual(fresh.called, record[0] == 'Presence Incident')
            {'User': sync.user_changed, 'Employee': sync.employee_changed, 'Presence Incident': sync.incident_changed}[record[0]](self.changed(*record))
            self.follows(BOSS)
            self.assertEqual(self.in_rooms(server, 'boss.d'), left, record)
            back()

    def test_who_an_administrator_blocks_is_out_at_once_and_the_block_never_fails_for_it(self):
        from erpnext_drive_integrations.custom_hr import admin_tools, send_token, signin_service
        from erpnext_drive_integrations.portal import phone_signout
        server = self.chat()
        self.let(HEAD, BOSS)
        self.follows(BOSS)
        self.act(A)
        with mock.patch.object(presence, 'end_all_sessions'), mock.patch.object(signin_service, 'end_other_sessions'), \
                mock.patch.object(phone_signout, 'end_everything', return_value=True), mock.patch.object(send_token, '_live', return_value=None), \
                mock.patch.object(fake, 'get_hooks', return_value=hooks.person_locked, create=True), \
                mock.patch.object(fake, 'get_attr', return_value=areas.locked, create=True):
            with mock.patch.object(areas, 'read', side_effect=OSError('no registry')):
                self.assertEqual(admin_tools._end_sessions(BOSS, 'lost phone')['outcome'], admin_tools.DONE)
            self.assertEqual(admin_tools._end_sessions(BOSS, 'lost phone')['outcome'], admin_tools.DONE)
        self.assertEqual(areas.read()['open'], {})
        self.follows(BOSS)
        self.assertEqual(self.in_rooms(server, 'boss.d'), ['room-head-office-notices'])

    def test_rooms_no_run_looks_after_are_an_alert_until_it_is_settled(self):
        from erpnext_drive_integrations.custom_hr import app_settings
        from erpnext_drive_integrations.chat_rooms.matrix import ChatError
        server, told = self.chat(), []
        patch = mock.patch.object(app_settings, 'alert', side_effect=lambda key, title, detail, state='open', **_: told.append((title, detail.split('\n'), state)))
        patch.start()
        self.addCleanup(patch.stop)

        def run(layout=LAYOUT):
            with mock.patch.dict(fake.conf, {'chat_spaces': layout}):
                self.act(A)
                sync.sync_spaces()
            return told[-1]
        self.assertEqual(run()[2], 'resolved')
        server.rooms['old'] = {'name': 'Older', 'members': set()}
        server.rooms['space-north']['children'].add('!old')
        fewer = [LAYOUT[0], dict(LAYOUT[1], rooms=['Accounts'])]
        self.assertEqual(run(fewer), ('Chat room not updated', ['North: Site talk', 'North: Stores', 'a group', 'a room in North'], 'open'), 'a closed room is not named')
        with mock.patch.object(server, 'only_invited', side_effect=ChatError('no', 403, 'M_FORBIDDEN')):
            self.assertIn('Head Office: Accounts', run()[1])
            server.rooms['pay'] = {'name': 'Pay investigation', 'members': set()}
            server.rooms['space-head-office']['children'].add('!pay')
            names = run()[1]
            self.assertTrue({'a group', 'a room in Head Office'} <= set(names), names)
            for word in ('Management', 'Money', 'Pay'):
                self.assertNotIn(word, str(names), 'a group that is not marked closed, or a room nobody wrote down')
            server.rooms['space-head-office']['children'].discard('!pay')
        with mock.patch.object(server, 'only_invited', side_effect=ChatError('down', 500)):
            self.assertNotIn('Head Office: Accounts', run()[1], 'the next run does it')
        with mock.patch.object(areas, 'old_rooms', side_effect=ValueError('x')):
            run(fewer)      # it fails no run
        server.rooms['space-north']['children'].discard('!old')
        self.assertEqual(run()[2], 'resolved')

    def test_no_group_is_named_in_the_error_log(self):
        from erpnext_drive_integrations.chat_rooms.matrix import ChatError
        server = self.chat()
        for way in ('no', 'yes'):
            self.switch(way)
            self.act(A)
            with mock.patch.object(server, 'states', side_effect=ChatError('no', 403)), mock.patch.object(fake, 'log_error') as log:
                sync.sync_spaces()
                sync.sync_person(MEENA)
            said = str(log.call_args_list).lower()
            self.assertIn('a group', said)
            for word in ('management', 'money', 'pay'):
                self.assertNotIn(word, said, way)

    def test_a_chat_server_that_does_not_answer_stops_no_lock_and_is_asked_again(self):
        server = self.chat()
        self.let(HEAD, BOSS)
        self.follows(BOSS)
        self.world.committed['User'][BOSS]['enabled'] = 0
        self.act(A)
        with mock.patch.object(fake, 'enqueue', side_effect=OSError('no queue')):
            sync.user_changed(self.changed('User', BOSS, 'enabled'))       # raises nothing
        server.fail = {'room-north-accounts'}
        self.act(A)
        self.assertEqual(sync.sync_person(BOSS)['failed'], 1)
        self.assertEqual(self.in_rooms(server, 'boss.d'), ['room-north-accounts'], 'the others are closed already')
        later = sync.time.time() + 120
        with mock.patch.object(sync, 'time', types.SimpleNamespace(time=lambda: later)):
            sync.retry()
            self.assertEqual(self.in_rooms(server, 'boss.d'), ['room-north-accounts'])
            server.fail = set()
            sync.retry()
            self.assertEqual(self.in_rooms(server, 'boss.d'), [])
            with mock.patch.object(sync, 'sync_person') as again:
                sync.retry()
            self.assertFalse(again.called, 'done')

    # ---------- the owner's switch ----------

    def test_off_everything_stays_as_it_was_and_the_calls_wait(self):
        self.let(HEAD, MEENA)
        self.world.committed['Team Task Scope Item']['r2'] = {'parent': HEAD, 'parenttype': 'Team Task Scope', 'project': 'P-2'}
        self.switch('no')
        self.assertTrue(self.sees(BOSS, department='Stores - X', project='P-2'), 'top management sees everything')
        self.assertEqual(permissions.query_for(service.who(BOSS)), '')
        self.assertTrue(rules.manages(service.who(BOSS), task('Stores - X')))
        self.assertTrue(self.sees(HEAD, project='P-2'), 'a row of a head')
        self.assertFalse(self.sees(MEENA, department='Accounts - X'), 'letting in opens nothing yet')
        self.assertEqual(self.done(HEAD, areas.areas_list), {'code': 'done', 'on': False, 'areas': [], 'people': []})
        for call in (areas.area_let_in, areas.area_take_back, areas.area_answer):
            self.assertEqual(self.refusal(HEAD, call, 'department', 'Accounts - X', [BOSS] if call is areas.area_answer else BOSS), 'area_not_on')
        spaces = chat_rules.wanted_spaces(LAYOUT)
        people = [{'user': BOSS, 'chat_name': 'boss.d', 'level': rules.TOP}, {'user': PM, 'chat_name': 'pm.m', 'level': rules.PM, 'projects': {'P-1'}}]
        found = chat_rules.space_members(spaces, people, [], [{'name': 'Accounts - X', 'label': 'Accounts'}], ruled=False)
        self.assertTrue(all('boss.d' in names for names in found.values()), 'every room')
        self.assertIn('pm.m', found[PAY], 'no room is closed yet')
        self.assertFalse(sync._ruled())

    def test_off_a_new_department_named_like_a_group_room_opens_it_as_before(self):
        self.switch('no')
        server, w = self.chat(), self.world.committed
        self.act(A)
        areas.keep_rooms()
        w['Department']['Management - X'] = {'department_name': 'Management', 'is_group': 0, 'disabled': 0}
        for user in (MEENA, BOSS):
            w['Employee'][f'EMP-{user}'].update(department='Management - X', designation='Clerk')
        self.act(A)
        sync.sync_person(MEENA)
        self.assertIn(MANAGEMENT, self.in_rooms(server, 'meena.k'))
        self.act(A)
        sync.sync_spaces()
        self.assertIn(MANAGEMENT, self.in_rooms(server, 'boss.d'))
        self.act(A)
        self.assertNotIn(MANAGEMENT, sync.groups())
        self.assertTrue(areas._read()['rooms'][MANAGEMENT]['group'], 'written on: it is asked for once the rule is on')
        self.switch('yes')
        self.act(HR)
        self.assertIn(MANAGEMENT, sync.groups())

    def test_off_a_record_that_cannot_be_written_stops_no_room(self):
        self.switch('no')
        server = self.chat()
        self.world.committed['Employee'][f'EMP-{MEENA}']['department'] = 'Accounts - X'
        self.act(A)
        with mock.patch.object(areas, '_keep', side_effect=OSError('no registry')):
            sync.sync_spaces()
        self.assertIn('room-head-office-accounts', self.in_rooms(server, 'meena.k'))

    def test_a_site_that_never_switched_it_on_goes_on_when_the_record_cannot_be_read(self):
        with areas._registry() as db:
            db.execute('DELETE FROM team_areas')
        self.globals.clear()
        with mock.patch.object(areas, 'read', side_effect=OSError('no registry')):
            self.assertTrue(self.sees(BOSS, department='Stores - X'))
            self.globals[areas.STARTED] = '1'
            self.assertFalse(self.sees(BOSS, department='Stores - X'), 'once switched on, a damage opens nothing')

    def test_switched_on_again_it_is_a_first_day_again(self):
        self.done(HEAD, areas.area_answer, 'department', 'Accounts - X', None, [BOSS])
        self.let(HEAD, MEENA)
        self.switch('no')
        self.switch('yes')
        self.assertTrue(self.sees(MEENA, department='Accounts - X'), 'the head let them in')
        self.assertFalse(self.sees(BOSS, department='Accounts - X'))
        self.assertEqual([p['user'] for p in self.mine(HEAD)['Accounts - X']['waiting']], [BOSS], 'they had access again in between')
        self.assertEqual([code for code, _ in self.lines(True)], ['line_area_switch_on', 'line_area_switch_off', 'line_area_switch_on'])
        self.switch('yes')
        self.assertEqual(len([code for code, _ in self.lines(True)]), 3, 'nothing changed')

    def test_it_waits_for_the_screen_on_the_owners_phone(self):
        self.make_owner()
        self.assertEqual(areas.why_not_on(OWNER), 'area_no_screen')
        self.done(HEAD, areas.areas_list)
        self.assertEqual(areas.why_not_on(OWNER), 'area_no_screen', "another person's phone says nothing about the owner's")
        self.done(OWNER, areas.areas_list)
        self.assertIsNone(areas.why_not_on(OWNER))

    # ---------- where nobody can let people in ----------

    def test_projects_and_departments_without_a_top_person_are_named(self):
        self.act(A)
        self.assertEqual(areas.without_top(), {'projects': ['Tunnel'], 'departments': ['Stores']})
        self.suspended.add(HEAD)
        self.world.committed['User'][PM]['roles'] = ['HR Manager']
        self.act(A)
        self.assertEqual(areas.without_top(), {'projects': ['Bridge', 'Tunnel'], 'departments': ['Accounts', 'Stores']}, 'who cannot let anybody in now')

    # ---------- telling ----------

    def test_who_is_let_in_hears_it_in_the_agreed_words_and_not_while_it_is_quiet(self):
        told = lambda: [line for who, line in self.world.notices if who == MEENA]   # noqa: E731
        with mock.patch.object(personal_window, 'quiet', create=True, side_effect=lambda by: by == HEAD):
            self.let(HEAD, MEENA)
        self.assertEqual(told(), [])
        with mock.patch.object(personal_window, 'quiet', create=True, return_value=False):
            self.done(HEAD, areas.area_take_back, 'department', 'Accounts - X', MEENA)
            self.let(HEAD, MEENA)
            self.let(PM, MEENA, 'project', 'P-1')
        self.assertEqual(told(), ['Head let you into Accounts.', 'Manager let you into project Bridge.'], 'nothing agreed for taking out')
        self.assertEqual(len(self.lines()), 4, 'written down each time')

    def test_the_refusals_are_the_agreed_sentences(self):
        for code, values, text in (('area_head_only', {'area': 'Accounts'}, 'Only the head of Accounts can do this. Nothing was changed.'),
                                   ('area_manager_only', {'area': 'A'}, 'Only the project manager of project A can do this. Nothing was changed.'),
                                   ('area_hr_head_only', {'area': 'x'}, 'Only the HR Head can do this. Nothing was changed.')):
            self.assertEqual(owner_rules.text(code, **values), text)

    def test_every_line_has_its_sentence_on_monday(self):
        self.let(HEAD, MEENA)
        self.done(HEAD, areas.area_take_back, 'department', 'Accounts - X', MEENA)
        self.done(PM, areas.area_answer, 'project', 'P-1', None, [BOSS])
        self.with_groups()
        self.let(HR, BOSS, 'group', MANAGEMENT)
        at = datetime.datetime(2026, 12, 24, 10, 15)
        said = report.said([(at, code, values) for code, values in self.lines()])
        self.assertEqual([part['heading'] for part in said], ['Administrators and heads'])
        self.assertEqual(said[0]['lines'], [
            'Thursday at 10:15: Head (head of Accounts) let Meena into Accounts.',
            'Thursday at 10:15: Head (head of Accounts) took Meena out of Accounts.',
            'Thursday at 10:15: Manager (project manager of project Bridge) did not let Boss into project Bridge.',
            'Thursday at 10:15: Hr (HR Head) let Boss into Management.'])
        self.assertNotIn('@', str(self.lines()), 'names, no accounts')

    # ---------- an own place that somebody wrote into the records ----------

    def test_a_changed_department_opens_nothing_until_the_head_says_yes(self):
        self.with_groups()
        staff = self.world.committed['Employee']
        staff[f'EMP-{A}']['department'] = 'Accounts - X'     # the administrator writes it into their own record
        self.assertEqual(self.rooms(A), [])
        self.assertEqual([p['user'] for p in self.mine(HEAD)['Accounts - X']['placed']], [A])
        self.assertEqual(self.refusal(A, areas.area_answer, 'department', 'Accounts - X', [A], [], 'placed'), 'area_head_only')
        self.done(HEAD, areas.area_answer, 'department', 'Accounts - X', [], [A], 'placed')
        self.assertEqual((self.rooms(A), self.mine(HEAD)['Accounts - X']['placed']), ([], []), 'a no is not asked again')
        staff[f'EMP-{MEENA}']['department'] = 'Accounts - X'
        self.done(HEAD, areas.area_answer, 'department', 'Accounts - X', [MEENA], [], 'placed')
        self.assertIn('room-head-office-accounts', self.rooms(MEENA))
        staff[f'EMP-{MEENA}']['department'] = 'Stores - X'
        self.act(A)
        areas.tidy()
        self.assertEqual(self.rooms(MEENA), [])
        staff[f'EMP-{MEENA}']['department'] = 'Accounts - X'
        self.assertEqual(self.rooms(MEENA), [], 'back again is a new place')

    def test_a_project_manager_made_by_records_counts_after_the_hr_heads_yes(self):
        self.make_owner()
        staff, rows = self.world.committed['Employee'], self.world.committed['Team Task Scope Item']
        for user in (A, MEENA):
            staff[f'EMP-{user}']['designation'] = 'Project Manager'
            rows[user] = {'parent': user, 'parenttype': 'Team Task Scope', 'project': 'P-2'}
            self.assertFalse(self.sees(user, project='P-2'), user)
        self.assertTrue(self.sees(PM, project='P-1'), 'who was one on the first day stays one')
        for user in (A, OWNER, HEAD):
            self.assertEqual(self.refusal(user, areas.area_answer, 'manager', 'P-2', [MEENA], [], 'placed'), 'area_hr_head_only', user)
        for user, waits in ((HR, MEENA), (OWNER, A)):
            listed = next(one for one in self.done(user, areas.areas_list)['areas'] if one['kind'] == 'manager')
            self.assertEqual((listed['area'], [p['user'] for p in listed['placed']]), ('P-2', [waits]))
        self.done(HR, areas.area_answer, 'manager', 'P-2', [MEENA], [], 'placed')
        self.done(OWNER, areas.area_answer, 'manager', 'P-2', [], [A], 'placed')
        self.assertEqual([self.sees(user, project='P-2') for user in (A, MEENA)], [False, True])

    def test_the_hr_head_confirms_project_managers_and_levels(self):
        """Owner, 27 December 2026: "The HR Head. For administrators and HR people, you." By whichever account. Without an HR Head the owner answers."""
        self.make_owner()
        w = self.world.committed
        w['Team Task Level']['Lead'] = {'designation': 'Lead', 'level': 'Site supervisor or engineer'}
        carl, bina = 'carl@x', 'bina@x'
        w['Employee'][f'EMP-{BOSS}']['cell_number'] = w['Employee'][f'EMP-{HR}']['cell_number'] = '9876500001'    # the HR Head's second account
        w['Employee'][f'EMP-{carl}']['cell_number'] = w['Employee'][f'EMP-{A}']['cell_number'] = '9876500002'     # and an administrator's
        for user in (carl, bina):
            w['User'][user]['roles'] = ['Employee']
        w['User'][HEAD2]['roles'] = ['Employee', 'HR User']     # HR too, without being its head
        everybody, theirs = (A, HR, MEENA, BOSS, carl, HEAD2), sorted([A, HR, BOSS, carl, HEAD2])

        def records(kind):
            for user in everybody:
                w['Employee'][f'EMP-{user}'].update(designation='Project Manager' if kind == 'manager' else 'Lead', department=None)
                w['Team Task Scope Item'].pop(user, None)
                if kind == 'manager':
                    w['Team Task Scope Item'][user] = {'parent': user, 'parenttype': 'Team Task Scope', 'project': 'P-2'}
        waits = lambda user, kind: sorted(p['user'] for one in self.mine(user).values() if one['kind'] == kind for p in one['placed'])  # noqa: E731
        for kind, area in (('manager', 'P-2'), ('level', rules.SUPERVISOR)):
            answer = lambda user, *people: self.refusal(user, areas.area_answer, kind, area, list(people), [], 'placed')  # noqa: B023, E731
            records(kind)
            self.assertEqual((waits(OWNER, kind), waits(HR, kind)), (theirs, [MEENA]))
            for person in theirs:
                self.assertEqual(answer(HR, person), 'owner_only', person)
                self.assertEqual(answer(HR, MEENA, person), 'owner_only', 'nor among others')
            for user in (OWNER, A, HEAD):
                self.assertEqual(answer(user, MEENA), 'area_hr_head_only', user)
            self.assertEqual(self.refusal(HR, areas.area_answer, kind, 'none', [MEENA], [], 'placed'), 'not_found')
            self.done(HR, areas.area_answer, kind, area, [MEENA], [], 'placed')
            self.assertEqual(self.lines()[-1][1]['role'], 'hr_head')
            self.done(OWNER, areas.area_answer, kind, area, [HR], [A], 'placed')
            self.assertEqual(self.lines()[-1][1]['role'], 'owner')
            self.assertEqual((waits(OWNER, kind), waits(HR, kind)), (sorted([BOSS, carl, HEAD2]), []))
        w['Employee'][f'EMP-{bina}'].update(designation='Lead', department=None)
        self.assertNotIn(bina, waits(OWNER, 'level'))
        self.suspended.add(HR)
        self.assertIn(bina, waits(OWNER, 'level'), 'without an HR Head the owner answers')
        self.done(OWNER, areas.area_answer, 'level', rules.SUPERVISOR, [bina], [], 'placed')

    def test_before_the_handover_the_first_administrator_answers_of_administrators_and_hr(self):
        """And the line says who did: the first administrator is not called HR Head."""
        w = self.world.committed
        for user in (HR, MEENA):
            w['Employee'][f'EMP-{user}']['designation'] = 'Project Manager'
            w['Team Task Scope Item'][user] = {'parent': user, 'parenttype': 'Team Task Scope', 'project': 'P-2'}
        self.assertEqual(self.refusal(A, areas.area_answer, 'manager', 'P-2', [MEENA], [], 'placed'), 'area_hr_head_only')
        self.assertEqual(self.refusal(HR, areas.area_answer, 'manager', 'P-2', [HR], [], 'placed'), 'not_allowed')     # the same sentence as owner_only
        self.done(A, areas.area_answer, 'manager', 'P-2', [HR], [], 'placed')
        self.done(HR, areas.area_answer, 'manager', 'P-2', [MEENA], [], 'placed')
        self.assertEqual([values['role'] for _code, values in self.lines()], ['administrator', 'hr_head'])

    def test_an_administrator_who_was_project_manager_by_rows_on_the_first_day_waits_too(self):
        self.world.committed['Employee'][f'EMP-{A}']['designation'] = 'Project Manager'
        self.world.committed['Team Task Scope Item'][A] = {'parent': A, 'parenttype': 'Team Task Scope', 'project': 'P-2'}
        self.settle()
        self.assertFalse(self.sees(A, project='P-2'))

    def test_a_site_row_counts_after_the_project_managers_yes(self):
        site = {'name': 'S-1', 'project': 'P-1'}
        row = {'user': A, 'team_role': 'Verifier', 'department': 'Stores - X'}
        self.world.committed['Field Site'] = {'S-1': {'site_name': 'North 1', 'project': 'P-1', 'enabled': 1}}
        self.world.committed['Field Site Member'] = {'m1': dict(row, parent='S-1', parenttype='Field Site', enabled=1)}
        self.act(A)
        self.assertFalse(areas.on_site(site, row))
        self.done(PM, areas.area_answer, 'project', 'P-1', [A], [], 'placed')
        self.act(A)
        self.assertTrue(areas.on_site(site, row))
        self.assertFalse(areas.on_site(site, dict(row, team_role='Approver')), 'another part at the site is asked again')

    def test_a_new_department_or_site_named_like_a_room_opens_nothing(self):
        self.with_groups()
        self.settle()
        w = self.world.committed
        before = self.rooms(A)
        w['Department']['Management - X'] = {'department_name': 'Management', 'is_group': 0, 'disabled': 0}
        w['Employee'][f'EMP-{A}']['department'] = 'Management - X'
        w['Field Site'] = {'S-9': {'site_name': 'Head Office', 'project': None, 'enabled': 1}}
        self.assertEqual(self.rooms(A), before)
        self.assertIn(MANAGEMENT, sync.groups(), 'a group stays one')
        kept = chat_rules.as_kept(sync.facts(), areas.kept_rooms())
        self.assertEqual((sync.facts()['space-head-office']['sites'], kept['space-head-office']['sites']), ({'S-9'}, set()))
        self.assertEqual(self.done(HEAD, areas.areas_list)['rooms'], [])
        news = {one['area']: one for one in self.done(HR, areas.areas_list)['rooms']}
        self.assertEqual(news[MANAGEMENT]['departments'], ['Management'])
        mark = news[MANAGEMENT]['mark']
        self.assertEqual(self.refusal(A, areas.area_room, MANAGEMENT, mark), 'area_hr_head_only')
        self.assertEqual(self.refusal(HR, areas.area_room, MANAGEMENT, 'older'), 'request_too_old')
        self.done(HR, areas.area_room, MANAGEMENT, mark)
        self.act(HR)
        self.assertNotIn(MANAGEMENT, sync.groups())
        self.assertEqual(self.rooms(A), before, 'the own place there still waits for its head')

    def test_no_line_takes_the_list_from_anybody(self):
        """Every kind of line there is, one of a later version, and damaged ones: the list, the Monday report and the next change go on."""
        self.with_groups()
        self.make_owner()
        self.settle()
        w = self.world.committed
        w['Department']['Money - X'] = {'department_name': 'Accounts', 'is_group': 0, 'disabled': 0}
        money = 'room-head-office-money'
        mark = next(one['mark'] for one in self.done(HR, areas.areas_list)['rooms'] if one['area'] == money)
        self.done(HR, areas.area_room, money, mark)
        self.assertIn(money, self.mine(HR), 'it stays a group, and the line has no name of a person')
        self.let(HR, MEENA, 'group', money)
        self.let(HEAD, MEENA)
        w['Team Task Scope Item']['x'] = {'parent': MEENA, 'parenttype': 'Team Task Scope', 'project': 'P-2'}
        w['Employee'][f'EMP-{MEENA}']['designation'] = 'Project Manager'
        self.act(OWNER)
        now = int(datetime.datetime.now().timestamp())
        state, areas_ = areas._read(), ('group:' + money, 'department:Accounts - X', 'project:P-1', 'manager:P-2')
        for area in areas_:
            for code in sorted(code for code in report.SAID if code.startswith('line_area_')) + ['line_area', 'line_area_later_kind', None, 7]:
                state['lines'] += [[now, code, {'area': area}], [now, code, {'area': area, 'name': None, 'user': None, 'by': None}]]
        areas._save(state)
        state = areas._read()
        state['lines'] += [None, [], [1], 'x', [now, 'line_area_in_group', None], [None, 'line_area_in_group', {'area': areas_[0], 'name': 'Anil'}]]
        with mock.patch.object(areas, 'read', return_value=state):
            self.assertIn(money, self.mine(HR))
            self.assertIn('line_area_damaged', [code for code, _ in self.lines()])
        self.act(OWNER)
        areas._save(state)
        for user, area, name in ((HR, money, 'Meena'), (HEAD, 'Accounts - X', 'Meena'), (PM, 'P-1', None), (HR, 'P-2', None)):
            history = self.mine(user)[area]['history']
            self.assertEqual([(row['act'], row['name']) for row in history], [('in', name)] if name else [], user)
        self.assertIn(money, self.mine(OWNER))
        self.done(HR, areas.area_take_back, 'group', money, MEENA)
        self.act(A)
        doc = type('Doc', (dict,), {'doctype': 'Employee', 'name': 'E', 'get_doc_before_save': lambda self: {'department': 'a'}})(department='b')
        areas.record_changed(doc)
        codes = [code for code, _ in self.lines()]
        self.assertTrue({'line_area_changed', 'line_area_off_group', 'line_area_damaged'} <= set(codes))
        areas._move('department', 'Accounts - X', 'Accounts - Y')

    def test_the_hr_head_opens_no_room_to_themselves(self):
        self.with_groups()
        self.make_owner()
        w = self.world.committed
        w['Employee'][f'EMP-{MEENA}']['cell_number'] = w['Employee'][f'EMP-{HR}']['cell_number'] = '9876500001'    # a second account of the HR Head
        self.settle()
        w['Department']['Management - X'] = {'department_name': 'Management', 'is_group': 0, 'disabled': 0}
        for user in (HR, MEENA):
            w['Employee'][f'EMP-{HR}']['department'] = w['Employee'][f'EMP-{MEENA}']['department'] = None
            w['Employee'][f'EMP-{user}']['department'] = 'Management - X'
            mark = next(one['mark'] for one in self.done(HR, areas.areas_list)['rooms'] if one['area'] == MANAGEMENT)
            self.assertEqual(self.refusal(HR, areas.area_room, MANAGEMENT, mark), 'owner_only', user)
        self.done(OWNER, areas.area_room, MANAGEMENT, mark)

    def test_a_letting_in_counts_when_the_hr_head_confirms_a_room(self):
        """Let into a department by its head, by a second account, and the department is renamed to a group's name."""
        self.with_groups()
        self.make_owner()
        w = self.world.committed
        w['Employee'][f'EMP-{MEENA}']['cell_number'] = w['Employee'][f'EMP-{HR}']['cell_number'] = '9876500001'
        self.settle()
        for user in (HR, MEENA):
            self.let(HEAD, user)
            w['Department']['Accounts - X']['department_name'] = 'Management'
            mark = next(one['mark'] for one in self.done(HR, areas.areas_list)['rooms'] if one['area'] == MANAGEMENT)
            self.assertEqual(self.refusal(HR, areas.area_room, MANAGEMENT, mark), 'owner_only', user)
            self.done(HEAD, areas.area_take_back, 'department', 'Accounts - X', user)
        self.done(HR, areas.area_room, MANAGEMENT, mark)

    def test_the_owners_own_places_count_at_once(self):
        self.make_owner()
        w = self.world.committed
        w['User'][OWNER]['roles'] = [*w['User'][OWNER]['roles'], 'System Manager']
        w['Employee'][f'EMP-{OWNER}'].update(designation='Project Manager', department='Stores - X')
        w['Team Task Scope Item']['own'] = {'parent': OWNER, 'parenttype': 'Team Task Scope', 'project': 'P-2'}
        for when in ('written later', 'on the first day'):
            self.assertTrue(self.sees(OWNER, project='P-2'), when)
            self.act(OWNER)
            self.assertEqual(sync.collect_people({OWNER: 'o.w'})[0]['department'], 'Stores - X')
            self.assertEqual([one['placed'] for one in self.mine(OWNER).values() if one['kind'] == 'manager'], [])
            self.settle()
        self.let(OWNER, MEENA, 'project', 'P-2')
        self.assertTrue(self.sees(MEENA, project='P-2'), 'and the project has somebody who can let people in')

    def test_a_wider_level_without_a_department_is_asked_of_the_hr_head_or_the_owner(self):
        self.make_owner()
        w = self.world.committed
        w['Team Task Level']['Lead'] = {'designation': 'Lead', 'level': 'Site supervisor or engineer'}
        for user in (HR, MEENA, BOSS):
            w['Employee'][f'EMP-{user}'].update(designation='Lead', department=None)
        level = lambda user: (self.act(user), service.who(user)['level'])[1]  # noqa: E731
        self.assertEqual([level(user) for user in (HR, MEENA)], [rules.MEMBER] * 2, 'written later')
        for user, waits in ((OWNER, [HR]), (HR, sorted([MEENA, BOSS]))):
            listed = self.mine(user)[rules.SUPERVISOR]
            self.assertEqual((listed['kind'], listed['label'], [p['user'] for p in listed['placed']]), ('level', 'Site supervisor or engineer', waits))
        for user in (A, HR, HEAD):
            self.assertIsNotNone(self.refusal(user, areas.area_answer, 'level', rules.SUPERVISOR, [HR], [], 'placed'))
        self.assertEqual(self.refusal(OWNER, areas.area_answer, 'level', 'member', [HR], [], 'placed'), 'not_found')
        self.assertEqual(self.refusal(OWNER, areas.area_let_in, 'level', rules.SUPERVISOR, PM), 'not_found')
        self.done(OWNER, areas.area_answer, 'level', rules.SUPERVISOR, [HR], [], 'placed')
        self.done(HR, areas.area_answer, 'level', rules.SUPERVISOR, [], [MEENA], 'placed')
        self.assertEqual([level(user) for user in (HR, MEENA, BOSS)], [rules.SUPERVISOR, rules.MEMBER, rules.MEMBER])
        self.assertEqual({code for code, _ in self.lines()}, {'line_area_own_level', 'line_area_not_level'})
        self.settle()
        self.assertEqual([level(user) for user in (HR, BOSS)], [rules.MEMBER, rules.SUPERVISOR], 'on the first day only administrators and HR are asked about')
        self.assertEqual([p['user'] for p in self.mine(OWNER)[rules.SUPERVISOR]['placed']], [HR])

    def test_the_first_day_asks_about_administrators_and_hr(self):
        """They may have written it the day before."""
        w = self.world.committed
        w['Team Task Level']['Lead'] = {'designation': 'Lead', 'level': 'Site supervisor or engineer'}
        w['Field Site'] = {'S-1': {'site_name': 'North 1', 'project': 'P-1', 'enabled': 1}}
        for user in (A, HR, BOSS):
            w['Employee'][f'EMP-{user}'].update(department='Accounts - X', designation='Lead')
            w.setdefault('Field Site Member', {})[user] = {'parent': 'S-1', 'parenttype': 'Field Site', 'enabled': 1, 'user': user, 'team_role': 'Verifier'}
        with areas._registry() as db:
            db.execute('DELETE FROM team_areas')
        for way in ('begin again', 'switch'):
            self.act(A)
            if way == 'switch':
                self.switch('no')
                self.switch('yes')
            else:
                with mock.patch.object(ownership, 'console', return_value=True):
                    areas.begin_again()
            for kind, area, top in (('department', 'Accounts - X', HEAD), ('project', 'P-1', PM)):
                waiting = {p['user'] for p in self.mine(top)[area]['placed']}
                self.assertEqual((waiting & {A, HR, BOSS}), {A, HR}, (way, area))
            self.act(A)
            self.assertEqual([sync.collect_people({user: 'x.y'})[0]['department'] for user in (A, HR, BOSS)], [None, None, 'Accounts - X'])

    def test_a_change_by_an_administrator_or_hr_is_a_line_on_monday(self):
        class Doc(dict):
            doctype, name = 'Employee', f'EMP-{MEENA}'
            def get_doc_before_save(self):
                return {'department': 'Stores - X', 'designation': 'Clerk'}
        doc = Doc(employee_name='Meena', department='Accounts - X', designation='Clerk')
        for user, lines in ((MEENA, 0), (A, 1), (HR, 2)):
            self.act(user)
            areas.record_changed(doc)
            found = [values for code, values in self.lines() if code == 'line_area_changed']
            self.assertEqual(len(found), lines, user)
        self.assertEqual((found[0]['name'], found[0]['part'], found[0]['before'], found[0]['after']), ('Meena', 'department', 'Stores - X', 'Accounts - X'))
        for _ in range(areas.CHANGES_A_DAY + 5):
            self.act(A)
            areas.record_changed(doc)
        found = self.lines()
        self.assertEqual(sum(code == 'line_area_changed' for code, _ in found), areas.CHANGES_A_DAY + 1)
        self.assertEqual([values['count'] for code, values in found if code == 'line_area_changed_more'], [6])

    # ---------- the logs, a lost record, a merged area ----------

    def test_the_activity_log_names_no_group(self):
        self.with_groups()
        with mock.patch.object(ownership, 'record') as log:
            self.done(HR, areas.area_let_in, 'group', PAY, MEENA)
            self.done(HR, areas.area_take_back, 'group', PAY, MEENA)
        said = ' '.join(str(call.args[0]) for call in log.call_args_list)
        self.assertIn('a group', said)
        self.assertNotIn('pay', said.lower())

    def test_a_lost_record_is_begun_afresh_on_the_server_only(self):
        self.let(HEAD, MEENA)
        self.act(A)
        with self.assertRaises(ValueError), mock.patch.object(ownership, 'console', return_value=True):
            areas.begin_again()
        with areas._registry() as db:
            db.execute('DELETE FROM team_areas')
        self.act(A)
        self.assertTrue(areas.damaged())
        with mock.patch.object(ownership, 'console', return_value=False):
            self.assertEqual(self.code(areas.begin_again), 'server_only')
        with mock.patch.object(ownership, 'console', return_value=True):
            self.assertEqual(areas.begin_again()['before'], 1)
        self.assertFalse(self.sees(MEENA, department='Accounts - X'))
        self.assertTrue(self.sees(HEAD, department='Accounts - X'))
        self.act(A)
        self.assertEqual((areas.on(), areas.damaged()), (True, False))
        self.assertIn('line_area_afresh', [code for code, _ in self.lines()])
        self.assertEqual([p['user'] for p in self.mine(HEAD)['Accounts - X']['waiting']], [BOSS])

    def test_a_merged_area_asks_its_top_person_again(self):
        self.done(A, installed.give, HEAD2, 'department_head', 'Stores - X')
        self.let(HEAD, MEENA)
        self.act(A)
        areas._move('department', 'Accounts - X', None, into='Stores - X')
        self.assertFalse(self.sees(MEENA, department='Accounts - X'))
        self.assertFalse(self.sees(MEENA, department='Stores - X'))
        self.assertIn(MEENA, [p['user'] for p in self.mine(HEAD2)['Stores - X']['waiting']])
        self.done(HEAD2, areas.area_answer, 'department', 'Stores - X', [MEENA], [])
        self.assertTrue(self.sees(MEENA, department='Stores - X'))

    def test_the_hooks_name_what_exists(self):
        named = [*hooks.admin_record_told, *hooks.person_locked, *hooks.scheduler_events['hourly'],
                 *(name for events in hooks.doc_events.values() for names in events.values()
                   for name in ([names] if isinstance(names, str) else names))]
        for path in named:
            self.assertTrue(callable(getattr(areas, path.rpartition('.')[2])), path)


if __name__ == '__main__':
    unittest.main()
