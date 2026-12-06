"""Chat rooms follow the sites (P73): the rules, the bot's calls and the run that applies them.

Offline. The rules and the bot's client have no Frappe in them and run for real; the applying run uses a chat
server kept in memory and a minimal stand-in for Frappe. The live part is the run against the test chat server.
"""
import json
import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

FRAPPE = sys.modules.setdefault('frappe', types.ModuleType('frappe'))
if not hasattr(FRAPPE, 'conf'):
    FRAPPE.conf = {}
from erpnext_drive_integrations.chat_rooms import rules, sync  # noqa: E402
from erpnext_drive_integrations.chat_rooms.matrix import Bot, ChatError  # noqa: E402

SERVER = 'chat.example.net'
NAMES = {'sup@example.net': 'asha.k', 'eng@example.net': 'ravi.m', 'pm@example.net': 'meena.s',
         'staff@example.net': 'john.d', 'other-sup@example.net': 'lata.p', 'nameless@example.net': None}
SITE = {'name': 'North Yard / Phase 2', 'label': 'North Yard', 'enabled': True,
        'labels': {'sup@example.net': 'Asha K', 'other-sup@example.net': 'Lata P'},
        'members': [
            {'user': 'sup@example.net', 'team_role': 'Supervisor', 'enabled': True, 'verifier': 'eng@example.net'},
            {'user': 'other-sup@example.net', 'team_role': 'Supervisor', 'enabled': True, 'verifier': None},
            {'user': 'eng@example.net', 'team_role': 'Verifier', 'enabled': True, 'verifier': None},
            {'user': 'pm@example.net', 'team_role': 'Approver', 'enabled': True, 'verifier': None},
            {'user': 'staff@example.net', 'team_role': 'Staff', 'enabled': False, 'verifier': None},
            {'user': 'nameless@example.net', 'team_role': 'Staff', 'enabled': True, 'verifier': None}]}


class Rules(unittest.TestCase):
    def setUp(self):
        self.rooms = rules.wanted_rooms([SITE], NAMES)

    def test_addresses_are_fixed_and_safe(self):
        self.assertEqual(rules.site_alias('North Yard / Phase 2'), 'site-north-yard-phase-2')
        self.assertEqual(rules.team_alias('North Yard / Phase 2', 'asha.k'), 'team-north-yard-phase-2-asha.k')
        self.assertEqual(rules.notices_alias('asha.k'), 'notices-asha.k')
        self.assertLessEqual(len(rules.slug('x' * 90)), 40)
        with self.assertRaises(rules.RuleError):
            rules.slug(' // ')

    def test_site_room_holds_everyone_assigned_and_enabled_with_a_chat_name(self):
        site = self.rooms['site-north-yard-phase-2']
        self.assertEqual(site['members'], ['asha.k', 'lata.p', 'meena.s', 'ravi.m'])
        self.assertEqual((site['kind'], site['name'], site['topic']), ('site', 'North Yard', rules.COMPANY_TOPIC))
        self.assertEqual(rules.missing_people([SITE], NAMES), ['nameless@example.net'],
                         'someone without a chat name is reported, not guessed')

    def test_team_room_is_the_supervisor_their_engineer_and_the_project_managers(self):
        team = self.rooms['team-north-yard-phase-2-asha.k']
        self.assertEqual(team['members'], ['asha.k', 'meena.s', 'ravi.m'])
        self.assertEqual(team['name'], 'North Yard: team of Asha K')
        self.assertEqual(self.rooms['team-north-yard-phase-2-lata.p']['members'], ['lata.p', 'meena.s'],
                         'another team: no engineer assigned, and not the first team\'s engineer')

    def test_no_notices_room_any_more_and_members_write_in_site_rooms(self):
        # Owner, 29 November 2026: notices are in the Inbox only; the per-person Notices room is not made.
        self.assertFalse([alias for alias in self.rooms if alias.startswith('notices-')])
        self.assertEqual(self.rooms['site-north-yard-phase-2']['levels']['events_default'], 0, 'members write in a site room')
        for room in self.rooms.values():
            self.assertNotIn('users', room['levels'], 'the creator is not listed: the room rules give it every right')
            self.assertEqual((room['levels']['invite'], room['levels']['kick'], room['levels']['state_default']),
                             (100, 100, 100), 'only the bot invites, removes and changes the room')

    def test_a_disabled_site_keeps_its_rooms_and_loses_its_people(self):
        rooms = rules.wanted_rooms([dict(SITE, enabled=False)], NAMES)
        self.assertEqual(rooms['site-north-yard-phase-2']['members'], [])
        self.assertEqual(rooms['team-north-yard-phase-2-asha.k']['members'], [])
        self.assertEqual(rules.missing_people([dict(SITE, enabled=False)], NAMES), [])

    def test_membership_changes_never_touch_the_bot_or_another_server(self):
        bot = '@erp:' + SERVER
        present = [bot, '@asha.k:' + SERVER, '@gone.x:' + SERVER, '@guest.y:elsewhere.example']
        invite, remove = rules.membership_changes(['asha.k', 'ravi.m'], present, bot)
        self.assertEqual(invite, ['@ravi.m:' + SERVER])
        self.assertEqual(remove, ['@gone.x:' + SERVER])
        with self.assertRaises(rules.RuleError):
            rules.membership_changes(['Not A Name'], present, bot)

    def test_chat_names(self):
        for good in ('asha.d', 'asha.d2', 'mira.b', 'a.b'):
            self.assertTrue(rules.valid_chat_name(good), good)
        for bad in ('asha', 'Asha.D', 'asha.d@x', 'asha.', '.d', 'as ha.d', '', None, 'asha.dddd'):
            self.assertFalse(rules.valid_chat_name(bad), bad)


class Wire:
    """Records what the bot sends and answers from a list."""
    def __init__(self, answers):
        self.answers, self.sent = list(answers), []

    def __call__(self, method, url, headers, body, timeout):
        self.sent.append((method, url, headers, json.loads(body) if body else None))
        status, content = self.answers.pop(0)
        return status, json.dumps(content).encode()


class Client(unittest.TestCase):
    def bot(self, *answers):
        self.wire = Wire(answers)
        return Bot('http://chat-synapse:8008/', SERVER, 'placeholder-token', send=self.wire)

    def test_every_call_carries_the_token_and_only_there(self):
        bot = self.bot((200, {'room_id': '!r:' + SERVER}))
        self.assertEqual(bot.room_id('site-north-yard'), '!r:' + SERVER)
        method, url, headers, body = self.wire.sent[0]
        self.assertEqual(headers['Authorization'], 'Bearer placeholder-token')
        self.assertEqual(url, 'http://chat-synapse:8008/_matrix/client/v3/directory/room/%23site-north-yard%3Achat.example.net')
        self.assertNotIn('placeholder-token', url)

    def test_a_missing_room_is_none_and_an_error_names_no_credential(self):
        bot = self.bot((404, {'errcode': 'M_NOT_FOUND'}), (403, {'errcode': 'M_FORBIDDEN', 'error': 'placeholder-token'}))
        self.assertIsNone(bot.room_id('site-none'))
        with self.assertRaises(ChatError) as refused:
            bot.invite('!r:' + SERVER, '@asha.k:' + SERVER)
        self.assertEqual((refused.exception.status, refused.exception.code), (403, 'M_FORBIDDEN'))
        self.assertNotIn('placeholder-token', str(refused.exception))

    def test_an_older_room_gets_the_call_entry_and_keeps_every_other_rule(self):
        levels = {'users': {'@erp:' + SERVER: 100}, 'state_default': 100, 'events': {'m.room.name': 100}}
        bot = self.bot((200, levels), (200, {}), (200, dict(levels, events={'m.room.name': 100, rules.CALL_MEMBER: 0})))
        self.assertTrue(bot.allow_calls('!r:' + SERVER, rules.CALL_MEMBER))
        method, url, _, body = self.wire.sent[1]
        self.assertEqual(method, 'PUT')
        self.assertTrue(url.endswith('/state/m.room.power_levels/'))
        self.assertEqual(body, dict(levels, events={'m.room.name': 100, rules.CALL_MEMBER: 0}))
        self.assertFalse(bot.allow_calls('!r:' + SERVER, rules.CALL_MEMBER), 'already there: nothing is sent')
        self.assertEqual(len(self.wire.sent), 3)

    def test_create_members_and_post(self):
        bot = self.bot((200, {'room_id': '!new:' + SERVER}),
                       (200, {'chunk': [{'state_key': '@a.b:' + SERVER, 'content': {'membership': 'join'}},
                                        {'state_key': '@c.d:' + SERVER, 'content': {'membership': 'invite'}},
                                        {'state_key': '@e.f:' + SERVER, 'content': {'membership': 'leave'}}]}),
                       (200, {}))
        self.assertEqual(bot.create_room('site-x', 'X', 'topic', rules.MEMBER_LEVELS, ['@a.b:' + SERVER]), '!new:' + SERVER)
        created = self.wire.sent[0][3]
        self.assertEqual((created['room_alias_name'], created['preset'], created['invite']), ('site-x', 'private_chat', ['@a.b:' + SERVER]))
        self.assertEqual(created['creation_content'], {'m.federate': False}, 'company rooms never leave this server')
        self.assertNotIn('users', created['power_level_content_override'])
        self.assertEqual(bot.members('!new:' + SERVER), ['@a.b:' + SERVER, '@c.d:' + SERVER], 'joined and invited, not left')
        bot.post('!new:' + SERVER, 'approval/42 done', 'Decided.', notice=True)
        method, url, _, body = self.wire.sent[2]
        self.assertEqual((method, body['msgtype']), ('PUT', 'm.notice'))
        self.assertTrue(url.endswith('/send/m.room.message/approval%2F42%20done'), 'the key makes a repeat harmless')

    def test_whether_a_person_has_an_account_and_who_is_only_invited(self):
        bot = self.bot((404, {'errcode': 'M_NOT_FOUND'}), (200, {'displayname': 'Asha K'}),
                       (200, {'chunk': [{'state_key': '@a.b:' + SERVER, 'content': {'membership': 'join'}},
                                        {'state_key': '@c.d:' + SERVER, 'content': {'membership': 'invite'}}]}))
        self.assertFalse(bot.exists('@new.x:' + SERVER), 'no account before the first sign-in')
        self.assertTrue(bot.exists('@asha.k:' + SERVER))
        self.assertTrue(self.wire.sent[0][1].endswith('/_matrix/client/v3/profile/%40new.x%3Achat.example.net'))
        self.assertEqual(bot.states('!r:' + SERVER), {'@a.b:' + SERVER: 'join', '@c.d:' + SERVER: 'invite'})

    def test_no_connection_without_all_three_settings(self):
        for url, server, token in (('', SERVER, 't'), ('http://x', '', 't'), ('http://x', SERVER, '')):
            with self.assertRaises(ChatError):
                Bot(url, server, token)


LAYOUT = [{'space': 'Head Office', 'rooms': ['Accounts', 'HR & Payroll']},
          {'space': 'North Yard', 'rooms': ['Plan', 'Stores']}]


class Spaces(unittest.TestCase):
    def test_a_space_per_office_or_site_and_a_room_per_department(self):
        spaces = rules.wanted_spaces(LAYOUT)
        self.assertEqual([s['alias'] for s in spaces], ['space-head-office', 'space-north-yard'])
        self.assertEqual([(r['alias'], r['name']) for r in spaces[0]['rooms']],
                         [('room-head-office-accounts', 'Accounts'), ('room-head-office-hr-payroll', 'HR & Payroll')])
        self.assertEqual(spaces[1]['rooms'][0]['alias'], 'room-north-yard-plan', 'the same room name in another space')
        self.assertEqual(rules.department_topic('North Yard'), 'North Yard. Messages here are kept by the company.')

    def test_a_wrong_layout_is_refused(self):
        for layout in ({'space': 'x'}, [{'space': '', 'rooms': []}], [{'space': 'A', 'rooms': 'B'}],
                       [{'space': 'A', 'rooms': []}, {'space': 'a', 'rooms': []}],
                       [{'space': 'A', 'rooms': ['Plan', 'plan']}], [{'space': 'A', 'rooms': ['--']}]):
            with self.assertRaises(rules.RuleError, msg=str(layout)):
                rules.wanted_spaces(layout)

    def test_the_bot_makes_a_space_and_a_room_only_its_members_may_join(self):
        wire = Wire([(200, {'room_id': '!s:' + SERVER}), (200, {'room_id': '!r:' + SERVER}),
                     (200, [{'type': 'm.space.child', 'state_key': '!r:' + SERVER, 'content': {'via': [SERVER]}},
                            {'type': 'm.space.child', 'state_key': '!gone:' + SERVER, 'content': {}},
                            {'type': 'm.room.name', 'state_key': '', 'content': {'name': 'x'}}]),
                     (200, {})])
        bot = Bot('http://chat-synapse:8008', SERVER, 'placeholder-token', send=wire)
        self.assertEqual(bot.create_space('space-x', 'X', rules.SPACE_TOPIC, rules.MEMBER_LEVELS), '!s:' + SERVER)
        space = wire.sent[0][3]
        self.assertEqual(space['creation_content'], {'m.federate': False, 'type': 'm.space'})
        self.assertNotIn('invite', space)
        self.assertEqual(bot.create_child('room-x-a', 'A', 't', rules.MEMBER_LEVELS, '!s:' + SERVER), '!r:' + SERVER)
        state = {e['type']: e for e in wire.sent[1][3]['initial_state']}
        self.assertEqual(state['m.room.join_rules']['content'],
                         {'join_rule': 'restricted', 'allow': [{'type': 'm.room_membership', 'room_id': '!s:' + SERVER}]})
        self.assertEqual(state['m.space.parent']['state_key'], '!s:' + SERVER)
        self.assertNotIn('m.room.encryption', state)
        self.assertEqual(bot.children('!s:' + SERVER), {'!r:' + SERVER}, 'a removed link has no "via"')
        bot.add_child('!s:' + SERVER, '!r:' + SERVER)
        method, url, _, body = wire.sent[3]
        self.assertEqual((method, body), ('PUT', {'via': [SERVER]}))
        self.assertTrue(url.endswith('/state/m.space.child/%21r%3Achat.example.net'), url)


class Membership(unittest.TestCase):
    """Owner, 29 November 2026: a site's people from the field site, head office from the employee record, rooms by
    department, widened by the level of the designation (P121)."""
    LAYOUT = [{'space': 'HO', 'head_office': True, 'rooms': ['Accounts', {'name': 'HR-PR', 'departments': ['Human Resources']},
                                                              {'name': 'Notices', 'everyone': True}]},
              {'space': 'North', 'rooms': ['Plan', 'Stores', {'name': 'HR-PR', 'departments': ['Human Resources']}]},
              {'space': 'South', 'sites': ['South Yard'], 'rooms': ['Plan', 'Stores']}]
    SITES = [{'name': 'NORTH', 'label': 'North', 'enabled': True, 'project': 'PRJ-N',
              'members': [{'user': 'sup', 'enabled': True}, {'user': 'old', 'enabled': False}]},
             {'name': 'S-1', 'label': 'South Yard', 'enabled': True, 'project': 'PRJ-S',
              'members': [{'user': 'store', 'enabled': True}]}]
    DEPARTMENTS = [{'name': 'Accounts - XY', 'label': 'Accounts'}, {'name': 'Plan - XY', 'label': 'Plan'},
                   {'name': 'Stores - XY', 'label': 'Stores'}, {'name': 'Human Resources - XY', 'label': 'Human Resources'}]

    def members(self, *people):
        rows = [dict({'projects': set(), 'departments': set(), 'department': None, 'level': 'member'}, **p) for p in people]
        return rules.space_members(rules.wanted_spaces(self.LAYOUT), rows, self.SITES, self.DEPARTMENTS)

    def where(self, result, name):
        return sorted(alias for alias, names in result.items() if name in names)

    def test_a_site_person_is_in_their_site_and_their_department_room(self):
        got = self.members({'user': 'sup', 'chat_name': 'asha.k', 'department': 'Plan - XY'},
                           {'user': 'store', 'chat_name': 'ravi.m', 'department': 'Stores - XY'})
        self.assertEqual(self.where(got, 'asha.k'), ['room-ho-notices', 'room-north-plan', 'space-ho', 'space-north'],
                         'the notices room holds everyone')
        self.assertEqual(self.where(got, 'ravi.m'), ['room-ho-notices', 'room-south-stores', 'space-ho', 'space-south'],
                         'a space names its site by the site name')

    def test_head_office_people_are_those_on_no_site(self):
        got = self.members({'user': 'acc', 'chat_name': 'meena.s', 'department': 'Accounts - XY'},
                           {'user': 'hr', 'chat_name': 'john.d', 'department': 'Human Resources - XY'},
                           {'user': 'old', 'chat_name': 'lata.p', 'department': 'Plan - XY'})
        self.assertEqual(self.where(got, 'meena.s'), ['room-ho-accounts', 'room-ho-notices', 'space-ho'])
        self.assertEqual(self.where(got, 'john.d'), ['room-ho-hr-pr', 'room-ho-notices', 'space-ho'],
                         'a room may name its departments')
        self.assertEqual(self.where(got, 'lata.p'), ['room-ho-notices', 'space-ho'],
                         'a disabled site row does not count; no Plan room at HO')

    def test_the_level_widens_it(self):
        got = self.members({'user': 'boss', 'chat_name': 'raj.d', 'level': 'top'},
                           {'user': 'hrhead', 'chat_name': 'uma.r', 'level': 'head', 'departments': {'Human Resources - XY'},
                            'department': 'Human Resources - XY'},
                           {'user': 'pm', 'chat_name': 'vik.s', 'level': 'pm', 'projects': {'PRJ-S'}, 'department': 'Accounts - XY'},
                           {'user': 'member', 'chat_name': 'ann.k', 'level': 'member', 'projects': {'PRJ-N'}, 'department': 'Accounts - XY'},
                           {'user': 'ghost', 'chat_name': 'no.l', 'level': 'none', 'department': 'Accounts - XY'})
        rooms = sorted(a for a in got if a.startswith('room-'))
        self.assertEqual([a for a in self.where(got, 'raj.d') if a.startswith('room-')], rooms, 'top management: everything')
        self.assertEqual(self.where(got, 'uma.r'), ['room-ho-hr-pr', 'room-ho-notices', 'room-north-hr-pr', 'space-ho',
                                                    'space-north'],
                         'a department head: their department in every space')
        self.assertEqual(self.where(got, 'vik.s'), ['room-ho-accounts', 'room-ho-notices', 'room-south-plan',
                                                    'room-south-stores',
                                                    'space-ho', 'space-south'], 'a project manager: every room of their projects')
        self.assertEqual(self.where(got, 'ann.k'), ['room-ho-accounts', 'room-ho-notices', 'space-ho'],
                         'projects count only for managers')
        self.assertEqual(self.where(got, 'no.l'), [], 'no login: nothing')

    def test_people_without_a_chat_name_and_wrong_layouts(self):
        got = self.members({'user': 'x', 'chat_name': None, 'level': 'top'})
        self.assertFalse(any(got.values()))
        for layout in ([{'space': 'A', 'rooms': [], 'sites': 'S'}], [{'space': 'A', 'rooms': [{'name': 'B', 'departments': ['']}]}]):
            with self.assertRaises(rules.RuleError):
                rules.wanted_spaces(layout)


class MemoryChat:
    """A chat server kept in memory, with the same calls as the bot's client."""
    def __init__(self):
        self.server, self.user_id = SERVER, '@erp:' + SERVER
        self.rooms, self.fail = {}, set()
        self.no_account, self.pending = set(), set()

    def exists(self, user):
        return user.split(':')[0][1:] not in self.no_account

    def states(self, room_id):
        return {m: ('invite' if (room_id[1:], m) in self.pending else 'join')
                for m in self.rooms[room_id[1:]]['members']}

    def room_id(self, alias):
        if alias in self.fail:
            raise ChatError('The chat server answered 500 (no code).', 500)
        return '!' + alias if alias in self.rooms else None

    def create_room(self, alias, name, topic, levels, invite=()):
        self.rooms[alias] = {'name': name, 'topic': topic, 'levels': dict(levels), 'members': {self.user_id, *invite}}
        return '!' + alias

    def members(self, room_id):
        return sorted(self.rooms[room_id[1:]]['members'])

    def invite(self, room_id, user):
        self.rooms[room_id[1:]]['members'].add(user)
        self.pending.discard((room_id[1:], user))  # an invitation to an existing account is accepted at once

    def remove(self, room_id, user, reason):
        self.rooms[room_id[1:]]['members'].discard(user)
        self.pending.discard((room_id[1:], user))

    def name(self, room_id):
        return self.rooms[room_id[1:]]['name']

    def rename(self, room_id, name):
        self.rooms[room_id[1:]]['name'] = name

    def allow_calls(self, room_id, event_type, level=0):
        levels = self.rooms[room_id[1:]].setdefault('levels', {})
        events = dict(levels.get('events') or {})
        if events.get(event_type) == level:
            return False
        levels['events'] = dict(events, **{event_type: level})
        return True

    def create_space(self, alias, name, topic, levels):
        self.rooms[alias] = {'name': name, 'topic': topic, 'levels': dict(levels), 'members': {self.user_id},
                             'space': True, 'children': set()}
        return '!' + alias

    def create_child(self, alias, name, topic, levels, space_id):
        if alias in self.fail:
            raise ChatError('The chat server answered 500 (no code).', 500)
        self.rooms[alias] = {'name': name, 'topic': topic, 'levels': dict(levels), 'members': {self.user_id},
                             'parent': space_id}
        return '!' + alias

    def children(self, space_id):
        return set(self.rooms[space_id[1:]]['children'])

    def add_child(self, space_id, room_id):
        self.rooms[space_id[1:]]['children'].add(room_id)


class Applying(unittest.TestCase):
    def setUp(self):
        self.logged = []
        self.saved = getattr(FRAPPE, 'log_error', None)
        FRAPPE.log_error = lambda title=None, message=None: self.logged.append((title, message))
        self.chat = MemoryChat()

    def tearDown(self):
        if self.saved is None:
            del FRAPPE.log_error
        else:
            FRAPPE.log_error = self.saved

    def people(self, alias):
        return sorted(m.split(':')[0][1:] for m in self.chat.rooms[alias]['members'] if m != self.chat.user_id)

    def test_first_run_creates_and_a_second_run_changes_nothing(self):
        wanted = rules.wanted_rooms([SITE], NAMES)
        first = sync.apply(self.chat, wanted)
        self.assertEqual((first['created'], first['failed']), (len(wanted), 0))
        self.assertEqual(self.people('site-north-yard-phase-2'), ['asha.k', 'lata.p', 'meena.s', 'ravi.m'])
        self.assertEqual(sync.apply(self.chat, wanted), {'created': 0, 'invited': 0, 'removed': 0, 'renamed': 0,
                                                         'calls_allowed': 0, 'failed': 0, 'not_signed_in_yet': 0})
        self.assertEqual(self.chat.rooms['site-north-yard-phase-2']['levels']['events'],
                         {rules.CALL_MEMBER: 0}, 'members may take part in calls (P140)')

    def test_a_room_made_before_calls_existed_lets_its_members_take_part_in_calls(self):
        wanted = rules.wanted_rooms([SITE], NAMES)
        sync.apply(self.chat, wanted)
        old = self.chat.rooms['site-north-yard-phase-2']['levels']
        old.pop('events')
        result = sync.apply(self.chat, wanted)
        self.assertEqual(result['calls_allowed'], 1, 'only the room that lacked it')
        self.assertEqual(old['events'], {rules.CALL_MEMBER: 0})
        self.assertEqual((old['state_default'], old['invite']), (100, 100), 'nothing else in the rules changes')
        self.assertNotIn(rules.CALL_MEMBER, rules.READ_ONLY_LEVELS['events'], 'no calls in a read-only room')

    def test_someone_who_never_signed_in_to_chat_waits_and_is_added_after_their_first_sign_in(self):
        self.chat.no_account = {'ravi.m'}
        wanted = rules.wanted_rooms([SITE], NAMES)
        first = sync.apply(self.chat, wanted)
        self.assertEqual(first['not_signed_in_yet'], 1)
        self.assertEqual(self.people('site-north-yard-phase-2'), ['asha.k', 'lata.p', 'meena.s'], 'no early invitation')
        self.chat.no_account = set()
        later = sync.apply(self.chat, wanted)
        self.assertEqual(self.people('site-north-yard-phase-2'), ['asha.k', 'lata.p', 'meena.s', 'ravi.m'])
        self.assertEqual(self.people('team-north-yard-phase-2-asha.k'), ['asha.k', 'meena.s', 'ravi.m'])
        self.assertEqual(later['not_signed_in_yet'], 0)

    def test_a_pending_invitation_is_made_again_or_withdrawn(self):
        wanted = rules.wanted_rooms([SITE], NAMES)
        sync.apply(self.chat, wanted)
        room, person = 'site-north-yard-phase-2', '@ravi.m:' + SERVER
        self.chat.pending.add((room, person))
        result = sync.apply(self.chat, wanted)
        self.assertEqual(self.chat.states('!' + room)[person], 'join', 'the invitation was made again and accepted')
        self.assertEqual(result['invited'], 1)
        self.chat.pending.add((room, person))
        self.chat.no_account = {'ravi.m'}
        sync.apply(self.chat, wanted)
        self.assertNotIn(person, self.chat.rooms[room]['members'], 'an invitation to a missing account is withdrawn')

    def test_a_change_of_assignment_invites_and_removes_and_a_new_name_renames(self):
        sync.apply(self.chat, rules.wanted_rooms([SITE], NAMES))
        changed = dict(SITE, label='North Yard (Phase 2)', members=[
            m if m['user'] != 'eng@example.net' else dict(m, enabled=False) for m in SITE['members']
        ] + [{'user': 'staff@example.net', 'team_role': 'Staff', 'enabled': True, 'verifier': None}])
        result = sync.apply(self.chat, rules.wanted_rooms([changed], NAMES))
        self.assertEqual(self.people('site-north-yard-phase-2'), ['asha.k', 'john.d', 'lata.p', 'meena.s'])
        self.assertEqual(self.people('team-north-yard-phase-2-asha.k'), ['asha.k', 'meena.s'], 'the engineer left the team too')
        self.assertEqual(self.chat.rooms['site-north-yard-phase-2']['name'], 'North Yard (Phase 2)')
        self.assertGreaterEqual(result['removed'], 2)
        self.assertGreaterEqual(result['renamed'], 1)

    def test_an_empty_room_is_not_created_and_a_disabled_site_empties_its_rooms(self):
        nobody = dict(SITE, name='Empty', label='Empty', members=[])
        sync.apply(self.chat, rules.wanted_rooms([nobody], {}))
        self.assertEqual(self.chat.rooms, {})
        sync.apply(self.chat, rules.wanted_rooms([SITE], NAMES))
        sync.apply(self.chat, rules.wanted_rooms([dict(SITE, enabled=False)], NAMES))
        self.assertEqual(self.people('site-north-yard-phase-2'), [])

    def test_one_failing_room_is_logged_without_stopping_the_rest(self):
        self.chat.fail.add('site-north-yard-phase-2')
        result = sync.apply(self.chat, rules.wanted_rooms([SITE], NAMES))
        self.assertEqual(result['failed'], 1)
        self.assertIn('team-north-yard-phase-2-asha.k', self.chat.rooms)
        self.assertEqual(self.logged[0][0], 'Chat room not updated')
        self.assertIn('site-north-yard-phase-2', self.logged[0][1])

    def test_spaces_and_their_rooms_are_made_once_and_listed_in_their_space(self):
        spaces = rules.wanted_spaces(LAYOUT)
        first = sync.apply_spaces(self.chat, spaces)
        self.assertEqual(first, {'spaces_created': 2, 'rooms_created': 4, 'linked': 4, 'renamed': 0, 'invited': 0,
                                 'removed': 0, 'calls_allowed': 0, 'failed': 0, 'not_signed_in_yet': 0})
        self.assertEqual(self.chat.children('!space-head-office'),
                         {'!room-head-office-accounts', '!room-head-office-hr-payroll'})
        self.assertEqual(self.chat.rooms['room-north-yard-plan']['parent'], '!space-north-yard')
        self.assertEqual(self.people('room-north-yard-plan'), [], 'nobody is put in by this step')
        self.assertEqual(sync.apply_spaces(self.chat, spaces),
                         {'spaces_created': 0, 'rooms_created': 0, 'linked': 0, 'renamed': 0, 'invited': 0,
                          'removed': 0, 'calls_allowed': 0, 'failed': 0, 'not_signed_in_yet': 0})
        self.chat.rooms['room-north-yard-plan']['name'] = 'old'
        self.chat.rooms['space-north-yard']['children'].clear()
        again = sync.apply_spaces(self.chat, spaces)
        self.assertEqual((again['renamed'], again['linked']), (1, 2), 'a lost link or name is put back')

    def test_people_are_put_into_spaces_and_rooms_and_taken_out_again(self):
        spaces = rules.wanted_spaces(LAYOUT)
        members = {'space-north-yard': ['asha.k', 'ravi.m'], 'room-north-yard-plan': ['asha.k', 'ravi.m'],
                   'room-north-yard-stores': ['asha.k']}
        self.chat.no_account.add('ravi.m')
        done = sync.apply_spaces(self.chat, spaces, members)
        self.assertEqual((done['invited'], done['not_signed_in_yet']), (3, 1))
        self.assertEqual(self.people('room-north-yard-stores'), ['asha.k'])
        self.assertEqual(self.people('space-head-office'), [])
        self.chat.no_account.clear()
        members['room-north-yard-stores'] = []
        again = sync.apply_spaces(self.chat, spaces, members)
        self.assertEqual((again['invited'], again['removed']), (2, 1))
        self.assertEqual(self.people('room-north-yard-plan'), ['asha.k', 'ravi.m'])
        self.assertEqual(self.people('room-north-yard-stores'), [])

    def test_one_failing_space_room_is_logged_without_stopping_the_rest(self):
        self.chat.fail.add('room-head-office-accounts')
        done = sync.apply_spaces(self.chat, rules.wanted_spaces(LAYOUT))
        self.assertEqual((done['failed'], done['rooms_created']), (1, 3))
        self.assertEqual(self.logged[0][0], 'Chat room not updated')
        self.assertNotIn('token', self.logged[0][1])

    def test_spaces_need_the_connection_and_the_layout(self):
        saved = dict(FRAPPE.conf)
        try:
            FRAPPE.conf.clear()
            FRAPPE.conf['chat_spaces'] = LAYOUT
            self.assertIsNone(sync.sync_spaces(), 'no connection')
            FRAPPE.conf['chat_rooms'] = {'url': 'http://chat-synapse:8008', 'server_name': SERVER, 'token': 't'}
            FRAPPE.conf['chat_spaces'] = [{'space': 'A'}]
            self.assertEqual(sync.sync_spaces(), {'failed': 1})
            self.assertEqual(self.logged[-1][0], 'Chat spaces not updated')
            FRAPPE.conf.pop('chat_spaces')
            self.assertIsNone(sync.sync_spaces(), 'no layout')
        finally:
            FRAPPE.conf.clear()
            FRAPPE.conf.update(saved)

    def test_nothing_runs_without_the_private_setting(self):
        saved = dict(FRAPPE.conf)
        try:
            FRAPPE.conf.clear()
            self.assertIsNone(sync.settings())
            self.assertIsNone(sync.sync_all())
            FRAPPE.conf['chat_rooms'] = {'url': 'http://chat-synapse:8008', 'server_name': SERVER}
            self.assertIsNone(sync.settings(), 'all three are needed')
        finally:
            FRAPPE.conf.clear()
            FRAPPE.conf.update(saved)


class Wiring(unittest.TestCase):
    def test_the_feature_is_loaded_and_its_hooks_name_real_functions(self):
        hooks = (ROOT / 'erpnext_drive_integrations/hooks.py').read_text(encoding='utf-8')
        self.assertIn('"chat_rooms"', hooks)
        fragment = (ROOT / 'erpnext_drive_integrations/chat_rooms/hooks.py').read_text(encoding='utf-8')
        for name in ('install', 'site_changed', 'validate_user', 'user_changed', 'sync_all'):
            self.assertIn('chat_rooms.sync.' + name, fragment)
            self.assertTrue(callable(getattr(sync, name)), name)

    def test_the_chat_server_lets_the_bot_own_these_addresses(self):
        configure = (ROOT / 'integrations/chat/configure.py').read_text(encoding='utf-8')
        self.assertIn("'#(site|team|notices|space|room|outside)-.*:'", configure)
        for alias in (rules.site_alias('x'), rules.team_alias('x', 'a.b'), rules.notices_alias('a.b'),
                      rules.space_alias('x'), rules.department_alias('x', 'y')):
            self.assertRegex(alias, r'^(site|team|notices|space|room)-')
        self.assertIn('chat_spaces', (ROOT / 'tools/prepare_test_profiles.py').read_text(encoding='utf-8'),
                      'the test site keeps its spaces when it is rebuilt')


if __name__ == '__main__':
    unittest.main()
