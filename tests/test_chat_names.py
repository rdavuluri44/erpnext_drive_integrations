"""Chat names for everyone before the release, and the old Notices rooms closed (P146, C5, C8; owner, 1 December 2026).

Offline. The naming rule of `integrations/chat/chat_names.py` runs for real (its sign-in service part needs
authentik and is tried live: a look-only run on the test sign-in service). The business system's two steps
(`chat_rooms/names.py`) run against a minimal stand-in for Frappe and a chat server kept in memory. Every name and
address below is made up.
"""
import importlib.util
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

FRAPPE = sys.modules.setdefault('frappe', types.ModuleType('frappe'))
if not hasattr(FRAPPE, 'conf'):
    FRAPPE.conf = {}
from erpnext_drive_integrations.chat_rooms import names, rules  # noqa: E402
from erpnext_drive_integrations.chat_rooms.matrix import ChatError  # noqa: E402

spec = importlib.util.spec_from_file_location('chat_names', ROOT / 'integrations/chat/chat_names.py')
maker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(maker)


class Naming(unittest.TestCase):
    def test_firstname_dot_initial_in_plain_lower_case(self):
        self.assertEqual(maker.base_name('Asha Devi'), 'asha.d')
        self.assertEqual(maker.base_name('  RAVI   kumar  '), 'ravi.k')
        self.assertEqual(maker.base_name('K. Ravi'), 'ravi.k', 'an initial written first is not the first name')
        self.assertEqual(maker.base_name('Ravi Kumar Reddy'), 'ravi.r', 'the initial of the last name')
        self.assertEqual(maker.base_name('Renée Dupont'), 'renee.d', 'accents are taken off')
        self.assertEqual(maker.base_name('Anne-Marie Lee'), 'anne.l')
        self.assertEqual(maker.base_name('x' * 40 + ' Y'), 'x' * 20 + '.y')
        for nothing in ('Ravi', '', None, 'रवि कुमार', 'A B'):
            self.assertIsNone(maker.base_name(nothing), repr(nothing))

    def test_the_rule_is_the_business_system_s_own(self):
        self.assertEqual(maker.CHAT_NAME.pattern, rules.CHAT_NAME.pattern)

    def test_a_clash_gets_a_number_and_earlier_people_keep_the_plain_name(self):
        people = [{'key': 1, 'name': 'Asha Devi', 'active': True, 'chat_name': None},
                  {'key': 2, 'name': 'Asha Dutta', 'active': True, 'chat_name': None},
                  {'key': 3, 'name': 'asha das', 'active': True, 'chat_name': None}]
        made, counts = maker.propose(people)
        self.assertEqual(made, {1: 'asha.d', 2: 'asha.d2', 3: 'asha.d3'})
        self.assertEqual(counts['made'], 3)

    def test_existing_names_are_kept_and_stay_taken_even_for_people_who_left(self):
        people = [{'key': 1, 'name': 'Asha Devi', 'active': False, 'chat_name': 'asha.d'},
                  {'key': 2, 'name': 'Asha Dutta', 'active': True, 'chat_name': 'asha.d2'},
                  {'key': 3, 'name': 'Asha Das', 'active': True, 'chat_name': None},
                  {'key': 4, 'name': 'Odd One', 'active': True, 'chat_name': 'Not A Name'},
                  {'key': 5, 'name': 'Mononym', 'active': True, 'chat_name': None},
                  {'key': 6, 'name': 'Gone Person', 'active': False, 'chat_name': None}]
        made, counts = maker.propose(people)
        self.assertEqual(made, {3: 'asha.d3'}, 'a deactivated person\'s name is never given to someone else')
        self.assertEqual(counts, {'people': 4, 'had_name': 1, 'invalid': 1, 'made': 1, 'needs_name': 1,
                                  'no_free_number': 0}, 'inactive people are not counted or named')

    def test_a_second_run_changes_nothing(self):
        people = [{'key': 1, 'name': 'Asha Devi', 'active': True, 'chat_name': None}]
        made, _ = maker.propose(people)
        people[0]['chat_name'] = made[1]
        self.assertEqual(maker.propose(people)[0], {})

    def test_all_numbers_taken_is_counted_not_forced(self):
        people = [{'key': n, 'name': 'X', 'active': False, 'chat_name': 'asha.d' + (str(n) if n > 1 else '')}
                  for n in range(1, 100)]
        people.append({'key': 'new', 'name': 'Asha Devi', 'active': True, 'chat_name': None})
        made, counts = maker.propose(people)
        self.assertEqual((made, counts['no_free_number']), ({}, 1))

    def test_it_runs_only_when_asked_and_prints_counts_only(self):
        source = (ROOT / 'integrations/chat/chat_names.py').read_text(encoding='utf-8')
        self.assertIn("if os.environ.get('CHAT_NAMES_RUN') == '1':", source, 'importing it does nothing')
        self.assertIn("os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600", source, 'the list is readable by its owner only')
        self.assertIn("exclude(username__in=LEFT_OUT)", source)
        self.assertIn("select_for_update()", source)
        self.assertIn("if attributes.get(ATTRIBUTE):", source, 'a name set meanwhile is kept')


class FakeFrappe:
    """The few Frappe calls of names.py."""

    def __init__(self, users):
        self.users = users
        self.errors, self.enqueued, self.committed = [], [], 0

    def install(self):
        FRAPPE.only_for = lambda role: None
        FRAPPE.throw = self.throw
        FRAPPE.get_all = self.get_all
        FRAPPE.db = types.SimpleNamespace(set_value=self.set_value, commit=self.commit)
        FRAPPE.enqueue = lambda method, **kw: self.enqueued.append(method)
        FRAPPE.log_error = lambda title=None, message=None: self.errors.append((title, message))

    @staticmethod
    def throw(message):
        raise ValueError(message)

    def get_all(self, doctype, filters=None, fields=None, pluck=None, limit=None):
        rows = [dict(u) for u in self.users]
        if filters:
            rows = [r for r in rows if r.get(names.CHAT_NAME_FIELD)]
        return [r[pluck] for r in rows] if pluck else rows

    def set_value(self, doctype, name, field, value):
        next(u for u in self.users if u['name'] == name)[field] = value

    def commit(self):
        self.committed += 1


class MemoryChat:
    def __init__(self, rooms, fail=None):
        self.rooms, self.fail = rooms, fail
        self.user_id = '@erp:chat.example.net'
        self.calls = []

    def room_id(self, alias):
        if alias == self.fail:
            raise ChatError('The chat server answered 500 (no code).', 500)
        return alias in self.rooms and '!' + alias

    def members(self, room):
        return [self.user_id] + list(self.rooms[room[1:]])

    def remove(self, room, user, reason):
        self.calls.append(('remove', room, user, reason))

    def delete_alias(self, alias):
        self.calls.append(('delete_alias', alias))

    def leave(self, room):
        self.calls.append(('leave', room))


USERS = [
    {'name': 'asha@example.net', 'email': 'asha@example.net', names.CHAT_NAME_FIELD: None},
    {'name': 'ravi@example.net', 'email': 'Ravi@Example.net', names.CHAT_NAME_FIELD: 'ravi.k'},
    {'name': 'lata@example.net', 'email': 'lata@example.net', names.CHAT_NAME_FIELD: 'lata.p'},
    {'name': 'john@example.net', 'email': 'john@example.net', names.CHAT_NAME_FIELD: None},
]


class BusinessSystem(unittest.TestCase):
    def setUp(self):
        self.frappe = FakeFrappe([dict(u) for u in USERS])
        self.frappe.install()
        self.folder = tempfile.TemporaryDirectory()
        self.path = Path(self.folder.name) / 'chat-names.json'
        self.path.write_text(json.dumps({'ASHA@example.net': 'asha.d', 'ravi@example.net': 'ravi.k',
                                         'lata@example.net': 'lata.q', 'john@example.net': 'ravi.k',
                                         'nobody@example.net': 'no.b', 'bad@example.net': 'Bad Name'}))
        self.original_bot = names.bot

    def tearDown(self):
        names.bot = self.original_bot
        self.folder.cleanup()

    def test_names_go_only_onto_users_without_one_and_never_change(self):
        names.bot = lambda: None
        looked = names.apply_chat_names(str(self.path))
        self.assertEqual(looked, {'names': 6, 'set': 1, 'unchanged': 1, 'conflict': 2, 'no_user': 1, 'invalid': 1,
                                  'applied': False})
        self.assertIsNone(self.frappe.users[0][names.CHAT_NAME_FIELD], 'looking changes nothing')
        done = names.apply_chat_names(str(self.path), apply=1)
        self.assertEqual(done['set'], 1)
        self.assertEqual(self.frappe.users[0][names.CHAT_NAME_FIELD], 'asha.d', 'found by mail, in any case')
        self.assertEqual(self.frappe.users[2][names.CHAT_NAME_FIELD], 'lata.p', 'a different name is not changed')
        self.assertIsNone(self.frappe.users[3][names.CHAT_NAME_FIELD], 'someone else\'s name is not given')
        again = names.apply_chat_names(str(self.path), apply=1)
        self.assertEqual((again['set'], again['unchanged']), (0, 2), 'a second run changes nothing')

    def test_the_rooms_follow_once_names_were_written(self):
        names.bot = lambda: object()
        names.apply_chat_names(str(self.path), apply=1)
        self.assertEqual(self.frappe.enqueued, ['erpnext_drive_integrations.chat_rooms.sync.sync_all'])

    def test_a_file_that_is_not_a_list_of_names_is_refused(self):
        self.path.write_text('[1, 2]')
        with self.assertRaises(ValueError):
            names.apply_chat_names(str(self.path))

    def test_notices_rooms_are_counted_then_closed(self):
        chat = MemoryChat({rules.notices_alias('ravi.k'): ['@ravi.k:chat.example.net']})
        names.bot = lambda: chat
        self.assertEqual(names.close_notices_rooms(), {'people': 2, 'rooms': 1, 'members': 1, 'closed': 0,
                                                        'failed': 0, 'applied': False})
        self.assertEqual(chat.calls, [], 'looking changes nothing')
        names.close_notices_rooms(apply=1)
        self.assertEqual(chat.calls, [('remove', '!notices-ravi.k', '@ravi.k:chat.example.net', names.CLOSED_REASON),
                                      ('delete_alias', 'notices-ravi.k'), ('leave', '!notices-ravi.k')])

    def test_a_chat_server_problem_is_logged_and_counted(self):
        chat = MemoryChat({}, fail=rules.notices_alias('lata.p'))
        names.bot = lambda: chat
        result = names.close_notices_rooms(apply=1)
        self.assertEqual(result['failed'], 1)
        self.assertEqual(self.frappe.errors[0][0], 'Chat Notices room not closed')

    def test_without_a_chat_server_nothing_happens(self):
        names.bot = lambda: None
        self.assertEqual(names.close_notices_rooms(apply=1), {'chat': 'not set up'})


class BotCalls(unittest.TestCase):
    def test_leaving_and_removing_an_address(self):
        from erpnext_drive_integrations.chat_rooms.matrix import Bot
        sent = []

        def send(method, url, headers, body, timeout):
            sent.append((method, url))
            return (404, b'{"errcode": "M_NOT_FOUND"}') if method == 'DELETE' else (200, b'{}')
        bot = Bot('http://chat-synapse:8008', 'chat.example.net', 'placeholder-token', send=send)
        bot.leave('!room:chat.example.net')
        bot.delete_alias('notices-asha.d')
        self.assertEqual(sent, [
            ('POST', 'http://chat-synapse:8008/_matrix/client/v3/rooms/%21room%3Achat.example.net/leave'),
            ('DELETE', 'http://chat-synapse:8008/_matrix/client/v3/directory/room/%23notices-asha.d%3Achat.example.net')])


if __name__ == '__main__':
    unittest.main()
