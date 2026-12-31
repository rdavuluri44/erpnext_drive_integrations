"""Team tasks (P121), step 1: the rules, and the service and calls on a stand-in for Frappe kept in memory.

Offline. The rules have no Frappe in them and run for real. The service, the permission conditions and the calls
are the project's own modules, imported for real; only Frappe itself is replaced. The live part is the test site.
"""
import datetime
import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

TODAY = datetime.date(2026, 11, 29)


class Doc(dict):
    """A record: fields by name, child rows in lists."""

    def __init__(self, doctype, store, **values):
        super().__init__(values)
        self.doctype, self.store, self.flags = doctype, store, types.SimpleNamespace(from_service=False)

    name = property(lambda self: self.get('name'))

    def set(self, key, value):
        self[key] = value

    def append(self, key, row):
        self.setdefault(key, []).append(dict(row))

    def insert(self, ignore_permissions=False):
        assert self.flags.from_service, 'only the service writes tasks'
        if self.get('source_key') and any(d.get('source_key') == self['source_key']
                                          for d in self.store[self.doctype].values()):
            raise AssertionError('duplicate source key reached the database')
        self['name'] = 'TASK-%05d' % (len(self.store[self.doctype]) + 1)
        self.store[self.doctype][self['name']] = self
        return self

    def save(self, ignore_permissions=False):
        assert self.flags.from_service, 'only the service writes tasks'
        self.store[self.doctype][self['name']] = self
        return self


class Site:
    """The few parts of Frappe the module uses, over dictionaries."""

    def __init__(self):
        self.store = {'Team Task': {}, 'Employee': {}, 'Team Task Level': {}, 'Team Task Scope Item': {}}
        self.user = 'Guest'

    def match(self, row, filters):
        for key, want in (filters or {}).items():
            have = row.get(key)
            if isinstance(want, (list, tuple)):
                assert want[0] in ('in', '>='), want
                if want[0] == 'in' and have not in want[1]:
                    return False
                if want[0] == '>=' and (have is None or str(have)[:19] < str(want[1])[:19]):
                    return False
            elif have != want and not (want == 1 and have is True):
                return False
        return True

    def get_all(self, doctype, filters=None, fields=None, pluck=None):
        found = [row for row in self.store.get(doctype, {}).values() if self.match(row, filters)]
        if pluck:
            return [row.get(pluck) for row in found]
        return [{key: row.get(key) for key in fields} for row in found]

    def get_value(self, doctype, filters, fieldname, as_dict=False):
        if isinstance(filters, str):
            row = self.store[doctype].get(filters)
        else:
            row = next((r for r in self.store[doctype].values() if self.match(r, filters)), None)
        if row is None:
            return None
        if isinstance(fieldname, (list, tuple)):
            return {key: row.get(key) for key in fieldname}
        return row.get(fieldname)

    def get_doc(self, doctype, name, for_update=False):
        return self.store[doctype][name]

    def new_doc(self, doctype):
        return Doc(doctype, self.store)


SITE = Site()
frappe = types.ModuleType('frappe')
frappe.session = type('Session', (), {'user': property(lambda self: SITE.user)})()
frappe.flags = types.SimpleNamespace(in_install=False, in_migrate=False, in_patch=False)
frappe.db = types.SimpleNamespace(get_value=lambda *a, **k: SITE.get_value(*a, **k),
                                  escape=lambda value: "'" + str(value).replace("'", "''") + "'")
frappe.get_all = lambda *a, **k: SITE.get_all(*a, **k)
frappe.get_doc = lambda *a, **k: SITE.get_doc(*a, **k)
frappe.new_doc = lambda doctype: SITE.new_doc(doctype)
frappe.whitelist = lambda **kw: (lambda fn: fn)
frappe.AuthenticationError = type('AuthenticationError', (Exception,), {})
frappe.PermissionError = type('PermissionError', (Exception,), {})


def _throw(message, exc=Exception):
    raise exc(message)


frappe.throw = _throw
utils = types.ModuleType('frappe.utils')
utils.cint = lambda value: int(value or 0)
utils.getdate = lambda value: value if isinstance(value, datetime.date) else datetime.date.fromisoformat(str(value)[:10])
utils.nowdate = lambda: TODAY.isoformat()
utils.now_datetime = lambda: datetime.datetime(2026, 11, 29, 9, 0, 0)
frappe.utils = utils
file_manager = types.ModuleType('frappe.utils.file_manager')
SAVED = []


def _save_file(fname, content, dt, dn, is_private=0):
    SAVED.append({'file_name': fname, 'content': content, 'attached_to_doctype': dt, 'attached_to_name': dn,
                  'is_private': is_private})
    return types.SimpleNamespace(file_url=('/private/files/' if is_private else '/files/') + fname)


file_manager.save_file = _save_file
utils.file_manager = file_manager
sys.modules.update({'frappe': frappe, 'frappe.utils': utils, 'frappe.utils.file_manager': file_manager})

from erpnext_drive_integrations.team_tasks import api, permissions, rules, service  # noqa: E402

D = datetime.timedelta
SERVER = 'Administrator'   # as which the server's own work runs
CEO, HEAD, PM, SUP, MECH, CLERK, OTHER, WORKER = ('ceo@example.net', 'head@example.net', 'pm@example.net',
                                                  'sup@example.net', 'mech@example.net', 'clerk@example.net',
                                                  'other@example.net', 'worker@example.net')


def task(name, **values):
    base = {'name': name, 'title': name, 'state': rules.OPEN, 'due_date': TODAY + D(days=10), 'project': 'Site 1',
            'department': 'Assets', 'responsible': MECH, 'assigned_by': HEAD, 'needs_proof': '',
            'needs_check': False, 'checked_by': None, 'completed_by': None, 'revision': 0}
    base.update(values)
    return base


PEOPLE = {
    CEO: rules.person(CEO, rules.TOP),
    SERVER: rules.person(SERVER, rules.TOP, everything=True),
    HEAD: rules.person(HEAD, rules.HEAD, departments=['Assets']),
    PM: rules.person(PM, rules.PM, projects=['Site 2']),
    SUP: rules.person(SUP, rules.SUPERVISOR, team=[MECH]),
    MECH: rules.person(MECH, rules.MEMBER),
    OTHER: rules.person(OTHER, rules.MEMBER),
    WORKER: rules.person(WORKER, rules.NO_LOGIN),
}
TASKS = [
    task('assets-site1', due_date=TODAY - D(days=4)),
    task('assets-site2', project='Site 2', responsible=CLERK, due_date=TODAY + D(days=2)),
    task('accounts-site2', project='Site 2', department='Accounts', responsible=OTHER, assigned_by=CEO),
    task('accounts-head-office', project=None, department='Accounts', responsible=OTHER, assigned_by=CEO),
    task('assets-unassigned', responsible=None, project='Site 2', due_date=TODAY - D(days=1)),
    task('given-by-mech', department='Stores', project='Site 3', responsible=OTHER, assigned_by=MECH),
]
EVERYONE = {CEO, HEAD, PM, SUP, MECH, CLERK, OTHER}


def seen(user):
    return sorted(t['name'] for t in rules.visible(PEOPLE[user], TASKS))

def setUpModule():
    """Who heads a department stands in the owner record (custom_hr/installed.py); this site has none, so the designations decide."""
    from unittest import mock

    from erpnext_drive_integrations.custom_hr import installed, ownership
    from erpnext_drive_integrations.team_tasks import areas
    for patch in (mock.patch.object(installed, 'heads', return_value=None), mock.patch.object(ownership, 'read', return_value=None),
                  mock.patch.object(areas, '_now', return_value=(True, {}, dict(areas.EMPTY, on=True), False)),
                  mock.patch.object(areas, '_placed', return_value=True)):   # everybody's own place was confirmed
          # the owner switched the rule on: tests/test_team_areas.py has both
        patch.start()
        unittest.addModuleCleanup(patch.stop)


class Levels(unittest.TestCase):
    """One test per level: each sees exactly its slice and nothing else."""

    def test_top_management_sees_only_its_own_and_the_server_everything(self):
        self.assertEqual(seen(CEO), ['accounts-head-office', 'accounts-site2'], 'what they gave (owner, 27 December 2026)')
        self.assertEqual(len(seen(SERVER)), len(TASKS))

    def test_department_head_sees_their_department_in_every_project(self):
        self.assertEqual(seen(HEAD), ['assets-site1', 'assets-site2', 'assets-unassigned'])

    def test_project_manager_sees_every_department_in_their_project(self):
        self.assertEqual(seen(PM), ['accounts-site2', 'assets-site2', 'assets-unassigned'])

    def test_supervisor_sees_their_team_and_nothing_else(self):
        self.assertEqual(seen(SUP), ['assets-site1'], 'the mechanic reports to the supervisor')

    def test_team_member_sees_their_own_and_what_they_gave(self):
        self.assertEqual(seen(MECH), ['assets-site1', 'given-by-mech'])
        self.assertEqual(seen(OTHER), ['accounts-head-office', 'accounts-site2', 'given-by-mech'])

    def test_a_designation_without_a_login_sees_nothing_even_its_own(self):
        own = task('for-a-worker', responsible=WORKER)
        self.assertFalse(rules.can_see(PEOPLE[WORKER], own))
        self.assertEqual(seen(WORKER), [])

    def test_two_levels_are_seen_together(self):
        both = rules.person(PM, rules.PM, projects=['Site 2'], departments=['Accounts'])
        self.assertEqual(sorted(t['name'] for t in rules.visible(both, TASKS)),
                         ['accounts-head-office', 'accounts-site2', 'assets-site2', 'assets-unassigned'])

    def test_rows_given_to_a_team_member_open_nothing(self):
        wrong = rules.person(MECH, rules.MEMBER, projects=['Site 2'], departments=['Accounts'])
        self.assertEqual(sorted(t['name'] for t in rules.visible(wrong, TASKS)), ['assets-site1', 'given-by-mech'])

    def test_every_designation_maps_to_a_level_and_an_unknown_one_is_a_team_member(self):
        for code, label in rules.LEVEL_LABELS.items():
            self.assertEqual(rules.level_of(label), code)
        self.assertEqual(rules.level_of('Something else'), rules.MEMBER)
        self.assertEqual(rules.person('x', 'nonsense')['level'], rules.MEMBER)


class Actions(unittest.TestCase):
    def check(self, user, t, action, **kw):
        return rules.check_action(PEOPLE[user], t, action, **kw)

    def refused(self, code, user, t, action, **kw):
        with self.assertRaises(rules.RuleError) as raised:
            self.check(user, t, action, **kw)
        self.assertEqual(raised.exception.code, code)

    def test_states_follow_each_other(self):
        t = task('t')
        self.assertEqual(self.check(MECH, t, 'start'), rules.WORKING)
        self.assertEqual(self.check(MECH, dict(t, state=rules.WORKING), 'wait', reason='spare part'), rules.WAITING)
        self.assertEqual(self.check(MECH, dict(t, state=rules.WAITING), 'start'), rules.WORKING)
        self.assertEqual(self.check(MECH, dict(t, state=rules.WORKING), 'done'), rules.DONE)
        self.assertEqual(self.check(HEAD, dict(t, state=rules.DONE), 'reopen', reason='not finished'), rules.OPEN)
        self.refused('wrong_state', MECH, dict(t, state=rules.DONE), 'start')
        self.refused('wrong_state', HEAD, dict(t, state=rules.CANCELLED), 'cancel', reason='x')
        self.refused('unknown_action', MECH, t, 'delete')

    def test_someone_outside_the_slice_can_do_nothing(self):
        for action in rules.ACTIONS:
            self.refused('not_allowed', OTHER, task('t'), action, reason='x', to_user=OTHER, assignable=EVERYONE,
                         due_date=TODAY)

    def test_reasons_are_asked_for(self):
        t = task('t')
        self.refused('reason_needed', MECH, t, 'wait')
        self.refused('reason_needed', HEAD, t, 'cancel', reason='  ')
        self.refused('reason_needed', HEAD, t, 'move_due', due_date=TODAY)
        self.refused('reason_needed', HEAD, dict(t, state=rules.DONE), 'reopen')

    def test_done_needs_what_the_task_asks_for(self):
        self.refused('proof_needed', MECH, task('t', needs_proof='Note'), 'done', note=' ')
        self.assertEqual(self.check(MECH, task('t', needs_proof='Note'), 'done', note='changed the filter'), rules.DONE)
        self.refused('proof_needed', MECH, task('t', needs_proof='File'), 'done', note='see photo')
        self.assertEqual(self.check(MECH, task('t', needs_proof='File'), 'done', has_file=True), rules.DONE)

    def test_an_unassigned_task_cannot_be_started_or_finished(self):
        t = task('t', responsible=None)
        self.refused('unassigned', HEAD, t, 'start')
        self.refused('unassigned', HEAD, t, 'done')

    def test_the_second_check_is_another_person_who_manages_the_task(self):
        done = task('t', state=rules.DONE, needs_check=True, completed_by=MECH)
        self.assertEqual(self.check(HEAD, done, 'confirm'), rules.DONE)
        self.refused('not_allowed', MECH, done, 'confirm')
        self.refused('not_allowed', HEAD, dict(done, completed_by=HEAD), 'confirm')
        self.refused('wrong_state', HEAD, dict(done, checked_by=CEO), 'confirm')
        self.refused('wrong_state', HEAD, dict(done, needs_check=False), 'confirm')

    def test_the_due_date_is_moved_by_the_giver_or_a_manager_never_by_the_person_for_themselves(self):
        t = task('t')
        self.assertEqual(self.check(HEAD, t, 'move_due', reason='machine away', due_date=TODAY), rules.OPEN)
        self.refused('not_allowed', MECH, t, 'move_due', reason='busy', due_date=TODAY)
        self.refused('date_needed', HEAD, t, 'move_due', reason='x', due_date='soon')
        own = task('t', assigned_by=MECH)
        self.assertEqual(self.check(MECH, own, 'move_due', reason='my own list', due_date=TODAY), rules.OPEN)
        head_is_responsible = task('t', responsible=HEAD, assigned_by=CEO)
        self.refused('not_allowed', HEAD, head_is_responsible, 'move_due', reason='busy', due_date=TODAY)

    def test_who_may_give_a_task_to_whom(self):
        t = task('t')
        give = lambda user, to: self.check(user, t, 'assign', to_user=to, assignable=EVERYONE)  # noqa: E731
        self.assertEqual(give(HEAD, CLERK), rules.OPEN)
        self.refused('not_allowed', CEO, t, 'assign', to_user=OTHER, assignable=EVERYONE)
        self.assertEqual(give(SERVER, OTHER), rules.OPEN)
        self.assertEqual(give(SUP, SUP), rules.OPEN, 'a supervisor may take over a team task')
        self.refused('not_allowed', SUP, t, 'assign', to_user=OTHER, assignable=EVERYONE)
        self.refused('not_allowed', MECH, t, 'assign', to_user=CLERK, assignable=EVERYONE)
        self.refused('not_allowed', HEAD, t, 'assign', to_user=WORKER, assignable=EVERYONE)

    def test_a_stale_screen_is_refused(self):
        t = task('t', revision=3)
        self.assertEqual(self.check(MECH, t, 'start', revision=3), rules.WORKING)
        self.refused('changed', MECH, t, 'start', revision=2)

    def test_adding_a_task(self):
        new = {'title': 'Check the stock', 'needs_proof': '', 'responsible': MECH}
        rules.check_new(PEOPLE[MECH], new, EVERYONE)
        rules.check_new(PEOPLE[HEAD], dict(new, responsible=CLERK), EVERYONE)
        rules.check_new(PEOPLE[SUP], new, EVERYONE)
        rules.check_new(PEOPLE[HEAD], dict(new, responsible=None, department='Assets'), EVERYONE)
        for who, values, code in [
                (MECH, dict(new, responsible=CLERK), 'not_allowed'),
                (MECH, dict(new, responsible=None, department='Assets'), 'not_allowed'),
                (SUP, dict(new, responsible=OTHER), 'not_allowed'),
                (HEAD, dict(new, responsible=None), 'place_needed'),
                (HEAD, dict(new, title=' '), 'title_needed'),
                (WORKER, new, 'not_allowed')]:
            with self.assertRaises(rules.RuleError) as raised:
                rules.check_new(PEOPLE[who], values, EVERYONE)
            self.assertEqual(raised.exception.code, code, (who, values))


class Numbers(unittest.TestCase):
    def test_overdue_and_due_soon_are_worked_out_from_the_date(self):
        self.assertEqual(rules.days_late(task('t', due_date=TODAY - D(days=3)), TODAY), 3)
        self.assertEqual(rules.days_late(task('t', due_date=TODAY), TODAY), 0, 'due today is not late')
        self.assertEqual(rules.days_late(task('t', due_date=TODAY - D(days=3), state=rules.DONE), TODAY), 0)
        self.assertEqual(rules.days_late(task('t', due_date=None), TODAY), 0)
        self.assertTrue(rules.due_soon(task('t', due_date=TODAY + D(days=6)), TODAY))
        self.assertFalse(rules.due_soon(task('t', due_date=TODAY + D(days=7)), TODAY))
        self.assertFalse(rules.due_soon(task('t', due_date=TODAY - D(days=1)), TODAY))

    def test_the_boards_numbers_equal_the_list_behind_them(self):
        for user in (CEO, HEAD, PM, SUP, MECH):
            b = rules.board(PEOPLE[user], TASKS, TODAY)
            pending = [t for t in b['tasks'] if t['state'] in rules.PENDING]
            self.assertEqual(b['numbers']['open'], len(pending), user)
            self.assertEqual(sum(c['open'] for c in b['grid']['cells']), len(pending), user)
            self.assertEqual(sum(p['open'] for p in b['by_person']), len(pending), user)
            self.assertEqual(sum(c['overdue'] for c in b['grid']['cells']), b['numbers']['overdue'], user)
            self.assertEqual(sorted(t['name'] for t in b['tasks']), seen(user), user)

    def test_who_sees_everything_gets_projects_by_departments(self):
        b = rules.board(PEOPLE[SERVER], TASKS, TODAY)
        self.assertEqual(b['grid']['columns_are'], 'departments')
        self.assertEqual(b['grid']['rows'], ['Site 1', 'Site 2', 'Site 3', ''], 'head-office work is the last row')
        self.assertEqual(b['numbers'], {'open': 6, 'due_soon': 1, 'overdue': 2, 'unassigned': 1, 'to_confirm': 0,
                                        'needs_me': 1})
        self.assertEqual(b['by_person'][0]['user'], '', 'unassigned comes first')
        self.assertEqual(b['tasks'][0]['name'], 'assets-site1', 'the most overdue first')

    def test_a_department_head_gets_projects_by_their_people(self):
        b = rules.board(PEOPLE[HEAD], TASKS, TODAY)
        self.assertEqual(b['grid']['columns_are'], 'people')
        self.assertEqual(b['grid']['columns'], [CLERK, MECH, ''])
        self.assertEqual(b['grid']['rows'], ['Site 1', 'Site 2'])

    def test_a_project_manager_gets_one_row(self):
        b = rules.board(PEOPLE[PM], TASKS, TODAY)
        self.assertEqual((b['grid']['rows'], b['grid']['columns']), (['Site 2'], ['Accounts', 'Assets']))

    def test_filters_cut_everything_together(self):
        b = rules.board(PEOPLE[SERVER], TASKS, TODAY, project='Site 2', department='Assets')
        self.assertEqual(b['numbers']['open'], 2)
        self.assertEqual(rules.board(PEOPLE[SERVER], TASKS, TODAY, project='')['numbers']['open'], 1,
                         'an empty project is head-office work')
        self.assertEqual(rules.board(PEOPLE[SERVER], TASKS, TODAY, user='')['numbers']['open'], 1, 'unassigned')
        self.assertEqual(rules.board(PEOPLE[PM], TASKS, TODAY, project='Site 1')['numbers']['open'], 0,
                         'a filter never opens more than the level does')

    def test_a_finished_task_waiting_for_its_check_needs_the_manager_not_the_one_who_did_it(self):
        waiting = TASKS + [task('done-wait', state=rules.DONE, needs_check=True, completed_by=MECH)]
        self.assertEqual(rules.board(PEOPLE[HEAD], waiting, TODAY)['numbers']['to_confirm'], 1)
        self.assertEqual(rules.board(PEOPLE[HEAD], waiting, TODAY)['numbers']['open'], 3, 'it is not open any more')
        self.assertEqual(rules.board(PEOPLE[MECH], waiting, TODAY)['numbers']['to_confirm'], 0)

    def test_my_tasks_are_grouped_by_date(self):
        mine = [task('late', due_date=TODAY - D(days=1)), task('today', due_date=TODAY),
                task('week', due_date=TODAY + D(days=3)), task('later', due_date=TODAY + D(days=30)),
                task('no-date', due_date=None), task('done', state=rules.DONE), task('not-mine', responsible=CLERK)]
        result = rules.my_tasks(PEOPLE[MECH], mine, TODAY)
        self.assertEqual({k: [t['name'] for t in v] for k, v in result['groups'].items()},
                         {'overdue': ['late'], 'today': ['today'], 'this_week': ['week'],
                          'later': ['later', 'no-date'], 'to_confirm': []})
        self.assertEqual(result['counts'], {'open': 5, 'due_soon': 2, 'overdue': 1, 'to_confirm': 0})
        self.assertEqual([t['name'] for t in rules.given_by_me(PEOPLE[HEAD], mine)],
                         ['late', 'today', 'week', 'later', 'no-date', 'not-mine'])

    def test_due_soon_follows_the_setting_p310(self):
        # P310: `tasks_soon_days` (default 7) decides "due soon" and "this week", for the numbers and the groups alike.
        later = task('later', due_date=TODAY + D(days=20))
        self.assertFalse(rules.due_soon(later, TODAY))
        self.assertTrue(rules.due_soon(later, TODAY, 21))
        result = rules.my_tasks(PEOPLE[MECH], [later], TODAY, 21)
        self.assertEqual([t['name'] for t in result['groups']['this_week']], ['later'])
        self.assertEqual(result['counts']['due_soon'], 1)
        self.assertEqual(rules.board(PEOPLE[MECH], [later], TODAY, soon_days=21)['numbers']['due_soon'], 1)
        self.assertEqual(service.soon_days(), 7, 'the default while nothing is stored')


class Service(unittest.TestCase):
    """The real service, permissions and calls over the stand-in site."""

    def setUp(self):
        SITE.store = {'Team Task': {}, 'Team Task Scope Item': {}, 'Employee': {}, 'Team Task Level': {}}
        for designation, level in [('Managing Director', 'Top management'), ('Assets Manager', 'Department head'),
                                   ('Project Manager', 'Project manager'), ('Foreman', 'Site supervisor or engineer'),
                                   ('Helper', 'No login')]:
            SITE.store['Team Task Level'][designation] = {'designation': designation, 'level': level}
        for user, name, designation, department, reports_to in [
                (CEO, 'E1', 'Managing Director', 'Management', None), (HEAD, 'E2', 'Assets Manager', 'Assets', 'E1'),
                (PM, 'E3', 'Project Manager', 'Projects', 'E1'), (SUP, 'E4', 'Foreman', 'Assets', 'E2'),
                (MECH, 'E5', 'Mechanic', 'Assets', 'E4'), (CLERK, 'E6', 'Clerk', 'Assets', 'E2'),
                (OTHER, 'E7', 'Accountant', 'Accounts', 'E1'), (WORKER, 'E8', 'Helper', 'Assets', 'E4'),
                (None, 'E9', 'Helper', 'Assets', 'E4')]:
            SITE.store['Employee'][name] = {'name': name, 'user_id': user, 'employee_name': name, 'status': 'Active',
                                            'designation': designation, 'department': department,
                                            'reports_to': reports_to}
        SITE.store['Team Task Scope Item']['r1'] = {'parent': PM, 'parenttype': 'Team Task Scope',
                                                    'project': 'Site 2', 'department': None}

    def as_user(self, user):
        SITE.user = user

    def test_whom_the_owner_installed_heads_a_department_whatever_the_designation_says(self):
        from unittest import mock

        from erpnext_drive_integrations.custom_hr import installed
        with mock.patch.object(installed, 'heads', return_value={CLERK: {'Assets'}, 'gone@x': {'Assets'}}):
            head, clerk = service.who(HEAD), service.who(CLERK)
            self.assertEqual((head['level'], head['departments'], head['team']), (rules.SUPERVISOR, set(), {SUP, CLERK}))
            self.assertEqual((clerk['level'], clerk['departments']), (rules.HEAD, {'Assets'}))
            self.assertEqual(service.who('gone@x')['level'], rules.MEMBER, 'without an active employee record nobody heads anything')

    def test_the_level_comes_from_the_designation_and_the_slice_from_onboarding(self):
        self.assertEqual(service.who(CEO)['level'], rules.TOP)
        head = service.who(HEAD)
        self.assertEqual((head['level'], head['departments'], head['team']), (rules.HEAD, {'Assets'}, {SUP, CLERK}),
                         'a head without rows heads the department of their employee record')
        pm = service.who(PM)
        self.assertEqual((pm['level'], pm['projects'], pm['departments']), (rules.PM, {'Site 2'}, set()))
        self.assertEqual(service.who(SUP)['team'], {MECH, WORKER}, 'only people with a login are in a team')
        self.assertEqual(service.who(MECH)['level'], rules.MEMBER, 'a designation nobody listed is a team member')
        self.assertEqual(service.who(WORKER)['level'], rules.NO_LOGIN)
        self.assertEqual(service.who('stranger@example.net')['level'], rules.MEMBER)
        self.assertEqual(service.who('Guest')['level'], rules.NO_LOGIN)
        self.assertEqual(service.who('Administrator')['level'], rules.TOP)

    def test_people_without_a_login_cannot_be_given_tasks(self):
        self.assertEqual(set(service.assignable()), {CEO, HEAD, PM, SUP, MECH, CLERK, OTHER})

    def test_a_task_lives_from_added_to_confirmed_and_keeps_its_trail(self):
        self.as_user(HEAD)
        made = api.add('Excavator service', project='Site 1', department='Assets', responsible=MECH,
                       due_date='2026-12-05', needs_proof='Note', needs_check=1)
        self.assertTrue(made['ok'])
        name = made['name']
        self.as_user(MECH)
        self.assertEqual(api.mine()['counts']['open'], 1)
        self.assertEqual(api.act(name, 'start', revision=0)['task']['state'], rules.WORKING)
        self.assertEqual(api.act(name, 'done', revision=1)['code'], 'proof_needed')
        self.assertEqual(api.act(name, 'done', note='oil and filters changed', revision=0)['code'], 'changed')
        done = api.act(name, 'done', note='oil and filters changed', revision=1)['task']
        self.assertEqual((done['state'], done['waits_for_check'], done['revision']), (rules.DONE, True, 2))
        self.assertEqual(api.act(name, 'confirm')['code'], 'not_allowed', 'not by the person who did it')
        self.as_user(HEAD)
        self.assertEqual(api.mine()['counts']['to_confirm'], 1)
        self.assertEqual(api.act(name, 'confirm')['task']['checked_by'], HEAD)
        trail = api.task(name)['task']['trail']
        self.assertEqual([(s['step'], s['by']) for s in trail],
                         [('added', HEAD), ('assign', HEAD), ('start', MECH), ('done', MECH), ('confirm', HEAD)])
        self.assertEqual(trail[3]['reason'], 'oil and filters changed')
        self.assertEqual(api.board()['numbers']['open'], 0)

    def test_reassigning_and_moving_the_date_are_on_the_trail_with_the_reason(self):
        self.as_user(HEAD)
        name = api.add('Insurance renewal', department='Assets', responsible=MECH, due_date='2026-12-01')['name']
        self.assertEqual(api.act(name, 'assign', to_user=CLERK, reason='office work')['task']['responsible'], CLERK)
        self.assertEqual(api.act(name, 'move_due', due_date='2026-12-10')['code'], 'reason_needed')
        moved = api.act(name, 'move_due', due_date='2026-12-10', reason='insurer closed')['task']
        self.assertEqual(moved['due_date'], '2026-12-10')
        steps = api.task(name)['task']['trail'][-2:]
        self.assertEqual([(s['step'], s['from_value'], s['to_value'], s['reason']) for s in steps],
                         [('assign', MECH, CLERK, 'office work'),
                          ('move_due', '2026-12-01', '2026-12-10', 'insurer closed')])
        self.as_user(MECH)
        self.assertEqual(api.task(name)['code'], 'not_allowed', 'the task left the mechanic: it is not theirs to see')

    def test_each_level_gets_its_slice_through_the_calls_and_the_lists(self):
        self.as_user(CEO)
        api.add('Assets, site 1', project='Site 1', department='Assets', responsible=MECH, due_date='2026-12-05')
        api.add('Assets, site 2', project='Site 2', department='Assets', responsible=CLERK, due_date='2026-12-05')
        api.add('Accounts, site 2', project='Site 2', department='Accounts', responsible=OTHER, due_date='2026-12-05')
        api.add('Assets, nobody yet', project='Site 2', department='Assets', due_date='2026-12-05')
        expected = {CEO: 4, HEAD: 3, PM: 3, SUP: 1, MECH: 1, OTHER: 1, WORKER: 0}
        for user, count in expected.items():
            self.as_user(user)
            self.assertEqual(api.board()['numbers']['open'], count, user)
            docs = list(SITE.store['Team Task'].values())
            self.assertEqual(sum(1 for d in docs if permissions.has_permission(d, 'read', user)), count, user)
            self.assertFalse(any(permissions.has_permission(d, 'write', user) for d in docs), user)
        self.assertEqual(permissions.task_query(SERVER), '')
        self.assertIn('`assigned_by`', permissions.task_query(CEO))
        self.assertEqual(permissions.task_query(WORKER), '1=0')
        self.assertEqual(permissions.task_query(MECH),
                         "(`tabTeam Task`.`responsible` = 'mech@example.net' or "
                         "`tabTeam Task`.`assigned_by` = 'mech@example.net')")
        head = permissions.task_query(HEAD)
        self.assertIn("`tabTeam Task`.`department` in ('Assets')", head)
        self.assertIn("`tabTeam Task`.`responsible` in ('clerk@example.net', 'sup@example.net')", head)
        self.assertIn("`tabTeam Task`.`project` in ('Site 2')", permissions.task_query(PM))
        # P141 review: the trail rows follow their task, in lists and in single reads.
        self.assertEqual(permissions.step_query(SERVER), '')
        self.assertEqual(permissions.step_query(WORKER), '1=0')
        self.assertEqual(permissions.step_query(MECH),
                         "`tabTeam Task Step`.`parenttype` = 'Team Task' and `tabTeam Task Step`.`parent` in "
                         "(select `tabTeam Task`.`name` from `tabTeam Task` where " + permissions.task_query(MECH) + ")")
        seen = {user: [n for n, d in SITE.store['Team Task'].items()
                       if permissions.step_has_permission({'parenttype': 'Team Task', 'parent': n}, 'read', user)]
                for user in expected}
        for user, count in expected.items():
            self.assertEqual(len(seen[user]), count, user)
        self.assertFalse(permissions.step_has_permission({'parenttype': 'Team Task', 'parent': 'no-such'}, 'read', CEO))
        self.assertFalse(permissions.step_has_permission({'parenttype': 'Other', 'parent': seen[CEO][0]}, 'read', CEO))
        self.assertFalse(permissions.step_has_permission({'parenttype': 'Team Task', 'parent': seen[CEO][0]}, 'write',
                                                         CEO))
        self.as_user(HEAD)
        b = api.board()
        self.assertEqual((b['numbers']['unassigned'], b['by_person'][0]['label']), (1, 'Unassigned'))
        self.assertIn('assign', [t for t in b['tasks'] if not t['responsible']][0]['can'])

    def test_the_screens_are_told_which_actions_will_work(self):
        self.as_user(HEAD)
        name = api.add('Stock count', department='Assets', responsible=MECH, due_date='2026-12-05')['name']
        self.assertEqual(api.task(name)['task']['can'], ['start', 'wait', 'done', 'cancel', 'assign', 'move_due'])
        self.as_user(MECH)
        self.assertEqual(api.task(name)['task']['can'], ['start', 'wait', 'done'])
        self.assertEqual([p['user'] for p in api.people()['people']], [MECH], 'a member gives tasks to themselves')
        self.as_user(SUP)
        self.assertEqual(sorted(p['user'] for p in api.people()['people']), [MECH, SUP])

    def test_a_source_is_picked_up_once(self):
        self.as_user(HEAD)
        source = {'app': 'erp', 'key': 'Asset Maintenance Log/AML-0001', 'doctype': 'Asset Maintenance Log',
                  'name': 'AML-0001'}
        first = service.add({'title': 'Service', 'department': 'Assets', 'responsible': MECH}, source=source)
        second = service.add({'title': 'Service again', 'department': 'Assets', 'responsible': MECH}, source=source)
        self.assertEqual((first, len(SITE.store['Team Task'])), (second, 1))

    def test_refusals_are_answers_with_a_code_and_a_guest_is_sent_to_sign_in(self):
        self.as_user(MECH)
        self.assertEqual(api.add('For the clerk', responsible=CLERK, due_date='2026-12-05')['code'], 'not_allowed')
        self.assertEqual(api.add('  ', responsible=MECH, due_date='2026-12-05')['code'], 'title_needed')
        self.assertEqual(api.add('Odd', responsible=MECH, kind='Party', due_date='2026-12-05')['code'], 'bad_value')
        self.as_user('Guest')
        with self.assertRaises(frappe.AuthenticationError):
            api.mine()



def photo_url(size=(400, 300)):
    import base64
    import io
    from PIL import Image
    out = io.BytesIO()
    Image.new('RGB', size, (200, 120, 40)).save(out, format='PNG')
    return 'data:image/png;base64,' + base64.b64encode(out.getvalue()).decode()


try:
    import PIL  # noqa: F401
    HAVE_PIL = True
except ImportError:
    HAVE_PIL = False


class AppAdditions(Service):
    """P121, 30 November 2026: names next to ids, the list of finished tasks, a photo as proof, due dates on add."""

    def setUp(self):
        super().setUp()
        SITE.store['User'] = {u: {'name': u, 'full_name': n} for u, n in
                              [(HEAD, 'Hema Head'), (MECH, 'Manu Mechanic'), (CEO, '')]}
        SAVED.clear()

    def finish(self, title, by_user, given_by=HEAD, responsible=MECH, **kw):
        self.as_user(given_by)
        name = api.add(title, project='Site 1', department='Assets', responsible=responsible,
                       due_date='2026-12-05', **kw)['name']
        self.as_user(by_user)
        api.act(name, 'done', note='done')
        return name

    def test_names_come_next_to_ids_falling_back_to_the_id(self):
        name = self.finish('Grease the pins', MECH, given_by=CEO)
        self.as_user(MECH)
        out = api.task(name)['task']
        self.assertEqual((out['responsible_name'], out['assigned_by_name'], out['completed_by_name'],
                          out['checked_by_name']), ('Manu Mechanic', CEO, 'Manu Mechanic', None))
        self.assertEqual([s['by_name'] for s in out['trail']], [CEO, CEO, 'Manu Mechanic'])
        self.as_user(HEAD)
        api.add('Open one', project='Site 1', department='Assets', responsible=MECH, due_date='2026-12-05')
        self.assertEqual(api.board()['tasks'][0]['assigned_by_name'], 'Hema Head')
        mine = api.mine()
        self.assertEqual(mine['today'], TODAY.isoformat())
        self.assertEqual(mine['given_by_me'][0]['responsible_name'], 'Manu Mechanic')

    def test_finished_tasks_follow_the_same_slices_newest_first_and_page(self):
        first = self.finish('First', MECH)
        stamp = SITE.store['Team Task'][first]
        stamp['completed_on'] = datetime.datetime(2026, 11, 28, 8, 0)
        second = self.finish('Second', MECH, needs_check=1)
        self.as_user(HEAD)
        api.act(second, 'confirm')
        self.finish('Clerk work', CLERK, responsible=CLERK)
        old = self.finish('Long ago', MECH)
        SITE.store['Team Task'][old]['completed_on'] = datetime.datetime(2026, 9, 1, 8, 0)
        self.as_user(MECH)
        got = api.finished()
        self.assertEqual([t['name'] for t in got['tasks']], [second, first], 'newest first; old and others out')
        self.assertEqual((got['tasks'][0]['checked_by'], got['tasks'][0]['checked_by_name']), (HEAD, 'Hema Head'))
        self.assertTrue(got['tasks'][0]['completed_on'])
        self.assertEqual(api.finished(scope='team')['total'], 2, 'a team member sees no more with team')
        self.assertEqual(api.finished(days=120)['total'], 3)
        self.as_user(HEAD)
        self.assertEqual(api.finished(scope='team')['total'], 3)
        self.assertEqual(api.finished(scope='mine')['total'], 3, 'the head gave all of them')
        page = api.finished(scope='team', start=1, limit=1)
        self.assertEqual((len(page['tasks']), page['total']), (1, 3))
        self.as_user(OTHER)
        self.assertEqual(api.finished(scope='team')['total'], 0)
        self.assertEqual(api.finished(scope='all')['code'], 'bad_value')
        self.as_user(WORKER)
        self.assertEqual(api.finished(scope='team')['total'], 0)

    def test_a_new_task_needs_a_due_date_today_or_later(self):
        self.as_user(MECH)
        self.assertEqual(api.add('No date', responsible=MECH)['code'], 'date_needed')
        self.assertEqual(api.add('Past', responsible=MECH, due_date='2026-11-28')['code'], 'date_needed')
        self.assertEqual(api.add('Odd', responsible=MECH, due_date='soon')['code'], 'bad_value')
        self.assertTrue(api.add('Today', responsible=MECH, due_date=TODAY.isoformat())['ok'])
        service.add({'title': 'From a rule', 'responsible': MECH})  # tasks made by the module itself keep their way

    @unittest.skipUnless(HAVE_PIL, 'Pillow is not installed')
    def test_a_photo_is_proof_and_is_kept_private_on_the_task(self):
        self.as_user(HEAD)
        name = api.add('Photo of the guard', project='Site 1', department='Assets', responsible=MECH,
                       due_date='2026-12-05', needs_proof='File')['name']
        self.as_user(MECH)
        self.assertEqual(api.act(name, 'done')['code'], 'proof_needed')
        self.assertEqual(api.act(name, 'done', photo='data:text/plain;base64,aGk=')['code'], 'bad_value')
        self.assertEqual(api.act(name, 'done', photo=photo_url((50, 50)))['code'], 'bad_value')
        self.assertEqual(api.act(name, 'done', photo='x' * 4_000_001)['code'], 'bad_value')
        self.assertEqual(SAVED, [], 'nothing kept from a refused photo')
        done = api.act(name, 'done', photo=photo_url((3000, 2000)))['task']
        self.assertEqual(done['state'], rules.DONE)
        self.assertEqual(len(SAVED), 1)
        kept = SAVED[0]
        self.assertEqual((kept['is_private'], kept['attached_to_doctype'], kept['attached_to_name']),
                         (1, 'Team Task', name))
        self.assertTrue(kept['content'].startswith(b'\xff\xd8'), 'kept as a JPEG')
        import io
        from PIL import Image
        self.assertLessEqual(max(Image.open(io.BytesIO(kept['content'])).size), 1280)
        self.assertTrue(done['proof_file'].startswith('/private/files/'))
        doc = SITE.store['Team Task'][name]
        self.assertFalse(permissions.has_permission(doc, 'read', OTHER), 'the file follows the task')
        self.assertTrue(permissions.has_permission(doc, 'read', HEAD))

    @unittest.skipUnless(HAVE_PIL, 'Pillow is not installed')
    def test_a_photo_is_only_kept_when_finishing(self):
        self.as_user(HEAD)
        name = api.add('Start only', project='Site 1', department='Assets', responsible=MECH,
                       due_date='2026-12-05')['name']
        self.as_user(MECH)
        self.assertTrue(api.act(name, 'start', photo=photo_url())['ok'])
        self.assertEqual(SAVED, [])


class RequestIds(AppAdditions):
    """P121 (acts-21's review of #200): the app's request ID on add and act, as on attendance (P103)."""

    def setUp(self):
        super().setUp()
        # P157 review: the real request log, on an in-memory App Request table (tests/request_log_site.py).
        import importlib.util
        spec = importlib.util.spec_from_file_location('request_log_site', Path(__file__).with_name('request_log_site.py'))
        site = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(site)
        self.log = site.RealLog(api.frappe).start()
        self.addCleanup(self.log.stop)
        for name, fn in (('savepoint', self.log.savepoint), ('rollback', self.log.rollback)):
            original = getattr(api.frappe.db, name, None)
            setattr(api.frappe.db, name, fn)
            self.addCleanup(setattr, api.frappe.db, name, original) if original else self.addCleanup(
                delattr, api.frappe.db, name)

    def test_a_retry_with_the_same_id_makes_one_task(self):
        self.as_user(HEAD)
        first = api.add('Fix the gate', project='Site 1', department='Assets', responsible=MECH,
                        due_date='2026-12-05', request_id='rq-0123456789abcdef')
        again = api.add('Fix the gate', project='Site 1', department='Assets', responsible=MECH,
                        due_date='2026-12-05', request_id='rq-0123456789abcdef')
        self.assertEqual(again['name'], first['name'])
        self.assertTrue(again.get('repeated'))
        self.assertEqual(sum(1 for t in SITE.store.get('Team Task', {}).values() if t.get('title') == 'Fix the gate'), 1)

    def test_the_same_id_with_other_content_is_refused(self):
        self.as_user(HEAD)
        api.add('Fix the gate', project='Site 1', department='Assets', responsible=MECH, due_date='2026-12-05',
                request_id='rq-fedcba9876543210')
        with self.assertRaises(Exception) as refused:
            api.add('Paint the gate', project='Site 1', department='Assets', responsible=MECH,
                    due_date='2026-12-05', request_id='rq-fedcba9876543210')
        self.assertIn('different request', str(refused.exception))
        self.assertEqual(self.log.response.get('code'), 'request_id_mismatch', 'its own code (P157)')

    def test_a_refused_add_keeps_nothing_and_answers_plainly(self):
        self.as_user(HEAD)
        out = api.add('No date', project='Site 1', department='Assets', responsible=MECH,
                      request_id='rq-aaaaaaaaaaaaaaaa')
        self.assertEqual(out['code'], 'date_needed')
        self.assertEqual(self.log.by_id('rq-aaaaaaaaaaaaaaaa'), [], 'a refused call is not kept as an answer')

    def test_a_proof_photo_is_part_of_the_content(self):
        # P157 review: the photo's own fingerprint, not "a photo or none": another proof photo is another request.
        source = (Path(api.__file__)).read_text(encoding='utf-8')
        self.assertIn("'photo': hashlib.sha256(str(photo).encode()).hexdigest() if photo else None", source)


class LateSaves(AppAdditions):
    """A task write kept on the phone without signal and sent later (owner, 6 December 2026, OUT-1 item 3;
    custom_hr/late_save.py, its own tests in tests/test_late_saves.py): taken within `late_save_max_days`, refused
    as an answer after it; a checker's confirm and reopen are online only."""

    NOW = datetime.datetime(2026, 11, 29, 9, 0, 0)  # the stand-in site's clock (utils.now_datetime)

    def setUp(self):
        super().setUp()
        import importlib.util
        spec = importlib.util.spec_from_file_location('request_log_site', Path(__file__).with_name('request_log_site.py'))
        site = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(site)
        self.log = site.RealLog(api.frappe).start()
        self.addCleanup(self.log.stop)
        for name, fn in (('savepoint', self.log.savepoint), ('rollback', self.log.rollback)):
            original = getattr(api.frappe.db, name, None)
            setattr(api.frappe.db, name, fn)
            self.addCleanup(setattr, api.frappe.db, name, original) if original else self.addCleanup(
                delattr, api.frappe.db, name)

    def ago(self, **delta):
        return (self.NOW - datetime.timedelta(**delta)).isoformat()

    def add(self, request_id, **extra):
        return api.add('Fix the fence', project='Site 1', department='Assets', responsible=MECH,
                       due_date='2026-12-05', request_id=request_id, **extra)

    def test_add_takes_a_late_save_and_keeps_its_time(self):
        self.as_user(HEAD)
        made = self.add('late-add-000000001', made_at=self.ago(days=4, hours=23), clock_offset_s=60)
        self.assertTrue(made['ok'])
        (row,) = self.log.by_id('late-add-000000001')
        self.assertEqual(row.made_on_phone_at, self.NOW - datetime.timedelta(days=4, hours=23, seconds=-60))

    def test_add_refuses_a_too_old_save_as_an_answer_and_keeps_nothing(self):
        self.as_user(HEAD)
        out = self.add('late-add-000000002', made_at=self.ago(days=5, seconds=1))
        self.assertEqual((out['ok'], out['code']), (False, 'too_old_to_save'))
        self.assertEqual(self.log.by_id('late-add-000000002'), [])
        self.assertFalse(any(t.get('title') == 'Fix the fence' for t in SITE.store['Team Task'].values()))
        self.assertEqual(self.add('late-add-000000003', made_at=self.ago(days=-1))['code'], 'time_future')
        self.assertEqual(self.add('late-add-000000004', made_at='soon')['code'], 'time_invalid')

    def test_add_without_made_at_is_made_now(self):
        self.as_user(HEAD)
        self.assertTrue(self.add('late-add-000000005')['ok'])
        (row,) = self.log.by_id('late-add-000000005')
        self.assertNotIn('made_on_phone_at', row)

    def test_act_takes_a_late_save_and_refuses_a_too_old_one(self):
        self.as_user(HEAD)
        name = self.add('late-act-000000000')['name']
        self.as_user(MECH)
        old = api.act(name, 'start', revision=0, request_id='late-act-000000001', made_at=self.ago(days=6))
        self.assertEqual((old['ok'], old['code']), (False, 'too_old_to_save'))
        self.assertEqual(SITE.store['Team Task'][name]['state'], rules.OPEN, 'nothing changed')
        late = api.act(name, 'start', revision=0, request_id='late-act-000000002', made_at=self.ago(days=2))
        self.assertEqual(late['task']['state'], rules.WORKING)
        (row,) = self.log.by_id('late-act-000000002')
        self.assertEqual(row.made_on_phone_at, self.NOW - datetime.timedelta(days=2))

    def test_a_checkers_decision_is_never_a_late_save(self):
        self.as_user(HEAD)
        name = api.add('Check the pump', department='Assets', responsible=MECH, due_date='2026-12-05',
                       needs_check=1)['name']
        for action in ('confirm', 'reopen'):
            out = api.act(name, action, request_id='late-decision-' + action.ljust(8, '0'), made_at=self.ago(hours=1))
            self.assertEqual((out['ok'], out['code']), (False, 'online_only'), action)
        self.assertEqual(api.ONLINE_ONLY, ('confirm', 'reopen'))

    def test_the_time_is_part_of_the_content_only_when_sent(self):
        source = Path(api.__file__).read_text(encoding='utf-8')
        self.assertIn('_late_content(content, made_at, clock_offset_s)', source)
        self.assertEqual(api._late_content({'a': 1}, None, None), {'a': 1}, 'earlier fingerprints do not change')
        self.assertEqual(api._late_content({'a': 1}, 'x', 5), {'a': 1, 'made_at': 'x', 'clock_offset_s': 5})


class SendOnlyToken(unittest.TestCase):
    """BG-S4 and BG-S6 (owner, 6 December 2026, on the developer's review of the send-only token on #225): under the
    phone's send-only token a task write is only the person's own step (`start`, `wait`, `done` on their own task, or a
    task for themselves), and each carries the phone key's signature from when it was saved, over that write, its
    request ID and its time, with the call's own prefix. Without the token nothing changes."""

    NOW = LateSaves.NOW
    as_user, ago = Service.as_user, LateSaves.ago

    def setUp(self):
        # The site of LateSaves (the people, the real request log), without running its tests again here.
        Service.setUp(self)
        SITE.store['User'] = {}
        import importlib.util
        spec = importlib.util.spec_from_file_location('request_log_site', Path(__file__).with_name('request_log_site.py'))
        site = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(site)
        self.log = site.RealLog(api.frappe).start()
        self.addCleanup(self.log.stop)
        for name, fn in (('savepoint', self.log.savepoint), ('rollback', self.log.rollback)):
            original = getattr(api.frappe.db, name, None)
            setattr(api.frappe.db, name, fn)
            self.addCleanup(setattr, api.frappe.db, name, original) if original else self.addCleanup(
                delattr, api.frappe.db, name)
        import json
        from unittest import mock
        from erpnext_drive_integrations.custom_hr import send_token, signin_service
        self.json, self.send_token = json, send_token
        self.private, self.jwk = _key_pair()
        self.token = None
        for patch in (mock.patch.object(send_token, 'current', side_effect=lambda: self.token),
                      mock.patch.object(signin_service, 'phone_public_key', side_effect=lambda user: self.jwk)):
            patch.start()
            self.addCleanup(patch.stop)
        self.as_user(HEAD)
        self.task = api.add('Oil the pump', project='Site 1', department='Assets', responsible=MECH,
                            due_date='2026-12-05')['name']
        self.as_user(MECH)
        self.locked(MECH)

    def locked(self, user):
        self.token = {'name': 'PST-1', 'user': user}

    def sign(self, document, kind='late-task-act', private=None):
        raw = self.json.dumps(document).encode()
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import ec
        from erpnext_drive_integrations.custom_hr import presence_rules
        signature = (private or self.private).sign(presence_rules.message(kind, raw), ec.ECDSA(hashes.SHA256()))
        return {'late_signed': _b64(raw), 'late_signature': _b64(signature)}

    def act_document(self, action, request_id, made_at, user=MECH, **values):
        document = {'name': self.task, 'action': action, 'reason': None, 'note': None, 'proof_file': None,
                    'to_user': None, 'due_date': None, 'revision': None, 'photo_sha256': None,
                    'request_id': request_id, 'made_at': made_at, 'clock_offset_s': None, 'user': user}
        document.update(values)
        return document

    def signed_act(self, action, request_id, kind='late-task-act', document=None, **values):
        made_at = self.ago(hours=2)
        document = document or self.act_document(action, request_id, made_at, **values)
        return api.act(self.task, action, request_id=request_id, made_at=made_at,
                       **values, **self.sign(document, kind))

    def test_only_start_wait_and_done_are_sent_with_the_token(self):
        for action in rules.ACTIONS:
            allowed = self.send_token.task_action_allowed(action)
            self.assertEqual(allowed, action in ('start', 'wait', 'done'), action)
        for i, action in enumerate(('confirm', 'reopen', 'cancel', 'assign', 'move_due', 'anything_new')):
            out = self.signed_act(action, 'tok-refused-%010d' % i, reason='why')
            self.assertEqual((out['ok'], out['code']), (False, 'send_only'), action)
        self.assertEqual(SITE.store['Team Task'][self.task]['state'], rules.OPEN, 'nothing changed')

    def test_a_signed_step_on_my_own_task_is_taken(self):
        out = self.signed_act('start', 'tok-start-0000000001')
        self.assertEqual(out['task']['state'], rules.WORKING)
        out = self.signed_act('wait', 'tok-wait-00000000001', reason='no spare part')
        self.assertEqual(out['task']['state'], rules.WAITING)
        out = self.signed_act('done', 'tok-done-00000000001', note='oiled')
        self.assertEqual(out['task']['state'], rules.DONE)

    def test_a_managers_step_on_someone_elses_task_is_not_sent_with_the_token(self):
        self.as_user(HEAD)
        self.locked(HEAD)
        made_at = self.ago(hours=1)
        document = self.act_document('start', 'tok-other-000000001', made_at, user=HEAD)
        out = api.act(self.task, 'start', request_id='tok-other-000000001', made_at=made_at, **self.sign(document))
        self.assertEqual((out['ok'], out['code']), (False, 'send_only'))
        self.assertEqual(SITE.store['Team Task'][self.task]['state'], rules.OPEN)
        self.token = None  # unlocked, the manager may
        self.assertTrue(api.act(self.task, 'start', request_id='tok-other-000000002')['ok'])

    def test_without_a_signature_with_a_bad_one_or_a_replayed_one_nothing_is_done(self):
        made_at = self.ago(hours=2)
        out = api.act(self.task, 'start', request_id='tok-unsigned-000001', made_at=made_at)
        self.assertEqual(out['code'], 'signature_needed')
        good = self.act_document('start', 'tok-sig-00000000001', made_at)
        other_key, _ = _key_pair()
        cases = {
            'signature_invalid': [self.sign(good, private=other_key),           # another key
                                  self.sign(good, kind='check-in'),             # a check-in's signature
                                  self.sign(good, kind='late-task-add'),        # another call's
                                  dict(self.sign(good), late_signed=_b64(b'{"x": 1}'))],  # another document
            'signature_mismatch': [self.sign(dict(good, request_id='tok-sig-00000000002')),  # another request
                                   self.sign(dict(good, made_at=self.ago(hours=3))),       # another time
                                   self.sign(dict(good, action='done')),                   # another action
                                   self.sign(dict(good, user=CLERK)),                      # another person
                                   self.sign(dict(good, request_id=None))],                # no request ID
        }
        for code, signatures in cases.items():
            for signed in signatures:
                out = api.act(self.task, 'start', request_id='tok-sig-00000000001', made_at=made_at, **signed)
                self.assertEqual((out['ok'], out['code']), (False, code))
        self.assertEqual(SITE.store['Team Task'][self.task]['state'], rules.OPEN, 'nothing changed')
        self.assertEqual(self.log.by_id('tok-sig-00000000001'), [], 'nothing kept')
        # A signature without a time is refused, even when the request carries none either.
        no_time = self.act_document('start', 'tok-sig-00000000003', None)
        out = api.act(self.task, 'start', request_id='tok-sig-00000000003', **self.sign(no_time))
        self.assertEqual(out['code'], 'signature_mismatch')

    def test_tasks_left_out_of_late_signature_kinds_are_refused(self):
        # P217 (S10): the owner's switch; nothing is done, and the open app may still send it.
        from unittest import mock
        from erpnext_drive_integrations.custom_hr import app_settings
        real = app_settings.value
        with mock.patch.object(app_settings, 'value', side_effect=lambda key: ['correction', 'check_out']
                               if key == 'late_signature_kinds' else real(key)):
            out = self.signed_act('start', 'tok-off-00000000001')
            self.assertEqual((out['ok'], out['code']), (False, 'late_signature_off'))
            self.assertEqual(SITE.store['Team Task'][self.task]['state'], rules.OPEN)
            self.token = None
            self.assertTrue(self.signed_act('start', 'tok-off-00000000001')['ok'], 'BG-S12: late fields ignored')

    def test_the_same_request_is_the_same_whichever_credential_sends_it(self):
        made_at = self.ago(hours=2)
        signed = self.sign(self.act_document('start', 'tok-same-0000000001', made_at))
        first = api.act(self.task, 'start', request_id='tok-same-0000000001', made_at=made_at, **signed)
        self.token = None  # the app, unlocked, sends it again with its session and without the signature
        again = api.act(self.task, 'start', request_id='tok-same-0000000001', made_at=made_at)
        self.assertTrue(again.get('repeated'))
        self.assertEqual(again['task']['name'], first['task']['name'])

    def test_the_key_check_unavailable_refuses(self):
        from unittest import mock
        from erpnext_drive_integrations.custom_hr import signin_service
        made_at = self.ago(hours=2)
        signed = self.sign(self.act_document('start', 'tok-down-0000000001', made_at))
        with mock.patch.object(signin_service, 'phone_public_key', side_effect=signin_service.Unavailable('down')):
            out = api.act(self.task, 'start', request_id='tok-down-0000000001', made_at=made_at, **signed)
        self.assertEqual(out['code'], 'key_check_unavailable')

    def add_document(self, request_id, made_at, **values):
        document = {'title': 'Buy grease', 'description': None, 'kind': None, 'priority': None,
                    'due_date': '2026-12-05', 'project': 'Site 1', 'department': 'Assets', 'responsible': MECH,
                    'needs_proof': None, 'needs_check': None, 'chat_room': None, 'chat_event': None,
                    'photo_sha256': None, 'request_id': request_id, 'made_at': made_at, 'clock_offset_s': None,
                    'user': MECH}
        document.update(values)
        return document

    def test_add_with_the_token_is_only_a_signed_task_for_myself(self):
        made_at = self.ago(hours=1)
        args = dict(project='Site 1', department='Assets', due_date='2026-12-05', made_at=made_at)
        # For someone else, unassigned, or from a chat message: a manager's act, never with the token.
        for i, extra in enumerate(({'responsible': CLERK}, {'responsible': None},
                                   {'responsible': MECH, 'chat_room': '!r:x', 'chat_event': '$e'})):
            request_id = 'tok-add-refused-%04d' % i
            signed = self.sign(self.add_document(request_id, made_at, **extra), kind='late-task-add')
            out = api.add('Buy grease', request_id=request_id, **dict(args, **extra), **signed)
            self.assertEqual((out['ok'], out['code']), (False, 'send_only'), extra)
        out = api.add('Buy grease', responsible=MECH, request_id='tok-add-unsigned-01', **args)
        self.assertEqual(out['code'], 'signature_needed')
        act_signed = self.sign(self.add_document('tok-add-0000000001', made_at), kind='late-task-act')
        out = api.add('Buy grease', responsible=MECH, request_id='tok-add-0000000001', **args, **act_signed)
        self.assertEqual(out['code'], 'signature_invalid', "an act's signature is no add's")
        signed = self.sign(self.add_document('tok-add-0000000001', made_at), kind='late-task-add')
        out = api.add('Buy grease', responsible=MECH, request_id='tok-add-0000000001', **args, **signed)
        self.assertTrue(out['ok'])
        self.assertEqual(SITE.store['Team Task'][out['name']]['responsible'], MECH)

    def test_a_chat_message_is_found_in_a_room_of_any_version(self):
        manager = {'level': next(iter(api.rules.MANAGERS))}
        twelve = '!Ab_-' + 'x' * 39         # version 12: a hash, without a server's name
        for room in ('!r:chat.example.com', twelve):
            self.assertEqual(api.chat_source(manager, room, '$' + 'e' * 43)['key'], f'chat:{room}/$' + 'e' * 43)
        for room in ('!room', twelve[:-1], twelve + 'x', twelve[:-1] + '/', twelve + '\n', None):
            with self.assertRaises(api.rules.RuleError, msg=room) as caught:
                api.chat_source(manager, room, '$' + 'e' * 43)
            self.assertEqual(caught.exception.code, 'bad_value')

    def test_without_the_token_nothing_changes(self):
        self.token = None
        self.as_user(HEAD)
        self.assertTrue(api.add('For the clerk', department='Assets', responsible=CLERK, due_date='2026-12-05',
                                request_id='notok-add-00000001')['ok'])
        self.assertTrue(api.act(self.task, 'move_due', due_date='2026-12-10', reason='later',
                                request_id='notok-act-00000001')['ok'])
        self.assertTrue(self.send_token.task_add_allowed(CLERK, '!r:x', '$e'))
        self.assertTrue(self.send_token.task_action_allowed('confirm'))


def _b64(data):
    import base64
    return base64.urlsafe_b64encode(data).rstrip(b'=').decode()


def _key_pair():
    from cryptography.hazmat.primitives.asymmetric import ec
    private = ec.generate_private_key(ec.SECP256R1())
    numbers = private.public_key().public_numbers()
    return private, {'kty': 'EC', 'crv': 'P-256', 'x': _b64(numbers.x.to_bytes(32, 'big')),
                     'y': _b64(numbers.y.to_bytes(32, 'big'))}


if __name__ == '__main__':
    unittest.main()
