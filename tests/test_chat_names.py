"""Chat names for everyone before the release, and the old Notices rooms closed (P146, C5, C8; owner, 1 December 2026).

Offline. The naming rule of `integrations/chat/chat_names.py` runs for real (its sign-in service part needs
authentik and is tried live: a look-only run on the test sign-in service). The business system's two steps
(`chat_rooms/names.py`) run against a minimal stand-in for Frappe and a chat server kept in memory. Every name and
address below is made up.
"""
import importlib.util
import json
import os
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
        self.assertIn("User.objects.all()", source, 'every account name is taken, whatever its kind')
        self.assertIn("select_for_update()", source)
        self.assertIn("if attributes.get(ATTRIBUTE):", source, 'a name set meanwhile is kept')


STAND_IN = ('only_for', 'throw', 'get_all', 'db', 'enqueue', 'log_error', 'get_doc')


class MailList(unittest.TestCase):
    def test_an_address_held_by_two_accounts_is_left_out(self):
        accounts = [{'mail': 'Asha@example.net', 'chat_name': 'asha.d', 'active': True, 'person': True},
                    {'mail': 'asha@example.net', 'chat_name': None, 'active': False, 'person': False},
                    {'mail': 'ravi@example.net', 'chat_name': 'ravi.k', 'active': True, 'person': True},
                    {'mail': 'gone@example.net', 'chat_name': 'gone.p', 'active': False, 'person': True},
                    {'mail': 'bot@example.net', 'chat_name': 'bot.x', 'active': True, 'person': False},
                    {'mail': '', 'chat_name': 'no.m', 'active': True, 'person': True}]
        held, duplicates = maker.held_by_mail(accounts)
        self.assertEqual(held, {'ravi@example.net': 'ravi.k'})
        self.assertEqual(duplicates, 1)

    def test_the_list_is_a_new_private_file_never_an_existing_one(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'chat-names.json'
            maker.write_private(str(path), {'ravi@example.net': 'ravi.k'})
            self.assertEqual(json.loads(path.read_text()), {'ravi@example.net': 'ravi.k'})
            if sys.platform != 'win32':
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            with self.assertRaises(FileExistsError):
                maker.write_private(str(path), {})
            if hasattr(os, 'symlink') and sys.platform != 'win32':
                link = Path(folder) / 'link.json'
                os.symlink(str(Path(folder) / 'target.json'), str(link))
                with self.assertRaises(OSError):
                    maker.write_private(str(link), {})
                self.assertFalse((Path(folder) / 'target.json').exists(), 'never written through a link')


class FakeFrappe:
    """The few Frappe calls of names.py, put on the shared stand-in and taken off again after each test."""

    def __init__(self, users):
        self.users = users
        self.errors, self.enqueued, self.committed, self.comments = [], [], 0, []
        self.saved = {}

    def install(self):
        self.saved = {name: getattr(FRAPPE, name) for name in STAND_IN if hasattr(FRAPPE, name)}
        FRAPPE.only_for = lambda role: None
        FRAPPE.throw = self.throw
        FRAPPE.get_all = self.get_all
        FRAPPE.db = types.SimpleNamespace(set_value=self.set_value, commit=self.commit)
        FRAPPE.enqueue = lambda method, **kw: self.enqueued.append(method)
        FRAPPE.log_error = lambda title=None, message=None: self.errors.append((title, message))
        FRAPPE.get_doc = lambda doc: types.SimpleNamespace(insert=lambda **kw: self.comments.append(doc))

    def remove(self):
        for name in STAND_IN:
            if name in self.saved:
                setattr(FRAPPE, name, self.saved[name])
            elif hasattr(FRAPPE, name):
                delattr(FRAPPE, name)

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
    def __init__(self, rooms, fail=None, accounts=(), gone=()):
        self.rooms, self.fail, self.accounts, self.gone = rooms, fail, set(accounts), set(gone)
        self.stuck, self.leave_refused, self.left = set(), False, set()
        self.server = 'chat.example.net'
        self.user_id = '@erp:chat.example.net'
        self.calls = []

    def room_id(self, alias):
        if alias == self.fail:
            raise ChatError('The chat server answered 500 (no code).', 500)
        return alias in self.rooms and '!' + alias

    def members(self, room):
        if room in self.gone or room in self.left:
            raise ChatError('The chat server answered 403 (M_FORBIDDEN).', 403, 'M_FORBIDDEN')
        return [self.user_id] + list(self.rooms[room[1:]])

    def states(self, room):
        return {m: 'join' for m in self.members(room) if m not in self.gone}

    def exists(self, user_id):
        return user_id in self.accounts

    def remove(self, room, user, reason):
        self.calls.append(('remove', room, user, reason))
        if user in self.gone or user in self.stuck:
            raise ChatError('The chat server answered 403 (M_FORBIDDEN).', 403, 'M_FORBIDDEN')

    def delete_alias(self, alias):
        self.calls.append(('delete_alias', alias))

    def leave(self, room):
        self.calls.append(('leave', room))
        if self.leave_refused == 'already left':
            self.left.add(room)
        if self.leave_refused:
            raise ChatError('The chat server answered 403 (M_FORBIDDEN).', 403, 'M_FORBIDDEN')


USERS = [
    {'name': 'asha@example.net', 'email': 'asha@example.net', names.CHAT_NAME_FIELD: None},
    {'name': 'ravi@example.net', 'email': 'Ravi@Example.net', names.CHAT_NAME_FIELD: 'ravi.k'},
    {'name': 'lata@example.net', 'email': 'lata@example.net', names.CHAT_NAME_FIELD: 'lata.p'},
    {'name': 'john@example.net', 'email': 'john@example.net', names.CHAT_NAME_FIELD: None},
    {'name': 'meena@example.net', 'email': 'meena@example.net', names.CHAT_NAME_FIELD: None},
    {'name': 'mohan@example.net', 'email': 'mohan@example.net', names.CHAT_NAME_FIELD: None},
    {'name': 'old@example.net', 'email': 'old@example.net', names.CHAT_NAME_FIELD: None},
]
LIST = {'ASHA@example.net': 'asha.d', 'ravi@example.net': 'ravi.k', 'lata@example.net': 'lata.q',
        'john@example.net': 'lata.p', 'nobody@example.net': 'no.b', 'bad@example.net': 'Bad Name',
        'meena@example.net': 'm.s', 'mohan@example.net': 'm.s', 'old@example.net': 'old.p'}


class BusinessSystem(unittest.TestCase):
    def setUp(self):
        self.frappe = FakeFrappe([dict(u) for u in USERS])
        self.frappe.install()
        self.folder = tempfile.TemporaryDirectory()
        self.path = Path(self.folder.name) / 'chat-names.json'
        self.path.write_text(json.dumps(LIST))
        self.original_bot = names.bot
        self.tier = os.environ.get('CLOUD_DEPLOYMENT_TIER')
        os.environ['CLOUD_DEPLOYMENT_TIER'] = 'test'
        self.chat = MemoryChat({}, accounts={'@old.p:chat.example.net'})
        names.bot = lambda: self.chat

    def tearDown(self):
        names.bot = self.original_bot
        self.frappe.remove()
        if self.tier is None:
            os.environ.pop('CLOUD_DEPLOYMENT_TIER', None)
        else:
            os.environ['CLOUD_DEPLOYMENT_TIER'] = self.tier
        self.folder.cleanup()

    def test_names_go_only_onto_users_without_one_and_never_change(self):
        looked = names.apply_chat_names(str(self.path))
        self.assertEqual(looked, {'names': 9, 'set': 1, 'unchanged': 1, 'conflict': 2, 'duplicate_name': 2,
                                  'chat_account_exists': 1, 'no_user': 1, 'invalid': 1, 'applied': False})
        self.assertIsNone(self.frappe.users[0][names.CHAT_NAME_FIELD], 'looking changes nothing')
        done = names.apply_chat_names(str(self.path), apply=1)
        self.assertEqual(done['set'], 1)
        self.assertEqual(self.frappe.users[0][names.CHAT_NAME_FIELD], 'asha.d', 'found by mail, in any case')
        self.assertEqual(self.frappe.users[2][names.CHAT_NAME_FIELD], 'lata.p', 'a different name is not changed')
        self.assertIsNone(self.frappe.users[3][names.CHAT_NAME_FIELD], 'someone else\'s name is not given')
        self.assertIsNone(self.frappe.users[4][names.CHAT_NAME_FIELD], 'a name listed for two people is not given')
        self.assertIsNone(self.frappe.users[6][names.CHAT_NAME_FIELD],
                          'a name the chat server already has an account for is not given')
        again = names.apply_chat_names(str(self.path), apply=1)
        self.assertEqual((again['set'], again['unchanged']), (0, 2), 'a second run changes nothing')

    def test_every_name_written_is_kept_on_the_record_and_the_rooms_follow(self):
        names.apply_chat_names(str(self.path), apply=1)
        self.assertEqual(len(self.frappe.comments), 1)
        comment = self.frappe.comments[0]
        self.assertEqual((comment['doctype'], comment['reference_doctype'], comment['reference_name']),
                         ('Comment', 'User', 'asha@example.net'))
        self.assertIn('asha.d', comment['content'])
        self.assertEqual(self.frappe.enqueued, ['erpnext_drive_integrations.chat_rooms.sync.sync_all'])

    def test_writing_needs_the_chat_server_to_check_existing_accounts(self):
        names.bot = lambda: None
        self.assertEqual(names.apply_chat_names(str(self.path))['chat_account_exists'], 0, 'looking still works')
        with self.assertRaises(ValueError):
            names.apply_chat_names(str(self.path), apply=1)
        self.assertIsNone(self.frappe.users[0][names.CHAT_NAME_FIELD])

    def test_a_file_that_is_not_a_list_of_names_is_refused(self):
        self.path.write_text('[1, 2]')
        with self.assertRaises(ValueError):
            names.apply_chat_names(str(self.path))

    def test_notices_rooms_are_counted_then_closed_address_last(self):
        self.chat.rooms = {rules.notices_alias('ravi.k'): ['@ravi.k:chat.example.net']}
        self.assertEqual(names.close_notices_rooms(), {'people': 2, 'rooms': 1, 'members': 1, 'closed': 0,
                                                        'failed': 0, 'applied': False})
        self.assertEqual(self.chat.calls, [], 'looking changes nothing')
        names.close_notices_rooms(apply=1)
        self.assertEqual(self.chat.calls, [
            ('remove', '!notices-ravi.k', '@ravi.k:chat.example.net', names.CLOSED_REASON),
            ('leave', '!notices-ravi.k'), ('delete_alias', 'notices-ravi.k')])

    def test_someone_who_already_left_counts_as_done(self):
        self.chat.rooms = {rules.notices_alias('ravi.k'): ['@ravi.k:chat.example.net']}
        self.chat.gone = {'@ravi.k:chat.example.net'}
        self.assertEqual(names.close_notices_rooms(apply=1)['closed'], 1)
        self.chat.calls.clear()
        self.chat.gone = {'!notices-ravi.k'}
        self.assertEqual(names.close_notices_rooms(apply=1)['closed'], 1, 'the bot left on an earlier run')
        self.assertEqual(self.chat.calls, [('delete_alias', 'notices-ravi.k')])

    def test_a_refusal_counts_as_done_only_when_the_room_confirms_it(self):
        self.chat.rooms = {rules.notices_alias('ravi.k'): ['@ravi.k:chat.example.net']}
        self.chat.stuck = {'@ravi.k:chat.example.net'}
        result = names.close_notices_rooms(apply=1)
        self.assertEqual((result['closed'], result['failed']), (0, 1), 'refused, and still in the room')
        self.assertNotIn(('delete_alias', 'notices-ravi.k'), self.chat.calls, 'the address stays for the next run')
        self.chat.stuck, self.chat.calls = set(), []
        self.chat.leave_refused = True
        self.assertEqual(names.close_notices_rooms(apply=1)['failed'], 1, 'the bot could still read the room')
        self.chat.leave_refused = 'already left'
        self.assertEqual(names.close_notices_rooms(apply=1)['closed'], 1, 'refused, and the room confirms it')
        self.chat.leave_refused = False
        self.chat.calls = []
        self.chat.left = {'!notices-ravi.k'}
        self.chat.gone = set()
        # the bot is no longer in the room: reading its members is refused, so only the address is left
        self.assertEqual(names.close_notices_rooms(apply=1)['closed'], 1)
        self.assertEqual(self.chat.calls, [('delete_alias', 'notices-ravi.k')])

    def test_closing_rooms_is_refused_off_the_test_site(self):
        for tier in ('production', ''):
            os.environ['CLOUD_DEPLOYMENT_TIER'] = tier
            with self.assertRaises(ValueError):
                names.close_notices_rooms()
        self.assertEqual(self.chat.calls, [])

    def test_a_chat_server_problem_is_logged_and_counted(self):
        self.chat.fail = rules.notices_alias('lata.p')
        result = names.close_notices_rooms(apply=1)
        self.assertEqual(result['failed'], 1)
        self.assertEqual(self.frappe.errors[0][0], 'Chat Notices room not closed')

    def test_without_a_chat_server_nothing_happens(self):
        names.bot = lambda: None
        self.assertEqual(names.close_notices_rooms(apply=1), {'chat': 'not set up'})

    def test_the_shared_stand_in_is_left_as_it_was(self):
        self.frappe.remove()
        before = {name: getattr(FRAPPE, name, None) for name in STAND_IN}
        other = FakeFrappe([])
        other.install()
        other.remove()
        self.assertEqual({name: getattr(FRAPPE, name, None) for name in STAND_IN}, before)
        self.frappe.install()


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
