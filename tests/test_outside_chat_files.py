"""Files to an outsider through the company's Telegram bot (P178, P182), on the small Frappe, Telegram and chat server of
`tests/test_outside_chat.py`: the real `outside_chat` modules and the real link service run; Drive is one function here.

These checks fail if the file, its address in our chat or a code reaches the log, or the outsider gets an address without a
press; if anybody but the checked person, on the very message, gets one; if an address works after its minutes, after a newer
press, or in a second browser; if a file somebody else sent, of another room, or only named by a forged mark goes out; if a
person who is not one clean match of our records gets a file; if a member who may not send files does; if a sensitive file
shows its name or opens without the code from the person's own chat; or if a file goes on opening after it was taken back.
"""
import ast
import hashlib
import json
import re
import sys
import unittest
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_outside_chat as base  # noqa: E402
from test_outside_chat import (ADMIN, ASHA, BEN, BOT, CHAT, LOGGED, NOW, ROOT, SERVER, SINGLES, TABLES, TG, fake, hook, log,  # noqa: E402
                               message, next_minute, room_id, rooms, rules, run_jobs, service, thread_of, verified)
from test_outside_chat_second import press, said, tg  # noqa: E402

from erpnext_drive_integrations.file_links import inside_rules, telegram_links, times  # noqa: E402
from erpnext_drive_integrations.file_links import rules as link_rules  # noqa: E402
from erpnext_drive_integrations.file_links import service as links  # noqa: E402
from erpnext_drive_integrations.outside_chat import files, hooks as HOOKS  # noqa: E402

RAVI, OTHER, STRANGER = 5001, 5002, 5010
FIRST, SECOND = 'A' * 43, 'B' * 43
CONTENT = b'%PDF drawing A-12'
ROLES = {}


def sha(content):
    return hashlib.sha256(content).hexdigest()


class Files(base.Site):
    def setUp(self):
        super().setUp()
        mock = base.mock
        fake.conf['cloud_features']['file_links'] = True
        TABLES[link_rules.DOCTYPE], TABLES[link_rules.EVENT] = {}, {}
        SINGLES[link_rules.SETTINGS_DOCTYPE] = {}
        ROLES.clear()
        fake.local.request_ip = '203.0.113.9'
        self.went_out = []

        def read(space_id, path, limit, into=None):
            if into is not None:
                into.write(CONTENT)
            return sha(CONTENT), len(CONTENT)
        for patch in (mock.patch.object(fake.db, 'has_column', lambda doctype, column: True, create=True),
                      mock.patch.object(fake, 'get_roles', lambda user: ROLES.get(user, []), create=True),
                      mock.patch.object(times, 'utc_now', lambda: NOW[0] - timedelta(hours=5, minutes=30)),
                      mock.patch.object(base.utils, 'get_system_timezone', lambda: 'Asia/Kolkata', create=True),
                      mock.patch.object(links.drive_files, 'fingerprint', read),
                      mock.patch.object(fake, 'get_hooks', lambda name: HOOKS.file_link_outsiders if name == 'file_link_outsiders' and service.feature_on() else [], create=True),
                      mock.patch.object(fake, 'get_attr', lambda path: getattr(sys.modules[path.rpartition('.')[0]], path.rpartition('.')[2]), create=True),
                      mock.patch.object(files.service.telegram, 'answer_callback', lambda callback: None),
                      mock.patch('erpnext_drive_integrations.file_links.sent_files.went_out', lambda *a: self.went_out.append(a)),
                      mock.patch('erpnext_drive_integrations.file_links.who_opens.begin', lambda recipients, in_mail: {})):
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(lambda: setattr(fake.session, 'user', 'Guest'))
        for who, number in ((RAVI, '+919876500001'), (OTHER, '+919876500002')):
            verified(who, number)
            hook(message(who, 'hello'))
        TG[0].calls.clear()

    def in_chat(self, name='Drawing A-12.pdf', user=ASHA, room='PUR', **more):
        """The link that the chat makes for a file sent in a room."""
        row = dict({'name': 'inside%04d' % (len(TABLES[link_rules.DOCTYPE]) + 1), 'state': 'Open', 'made_by': user, 'made_at': NOW[0], 'inside_only': 1,
                    'sent_through': 'Chat', 'chat_room': room_id(room), 'days': 30, 'expires_at': NOW[0] + timedelta(days=30),
                    'space_id': 'space-1', 'path': 'Chat (rooms)/Purchase/' + name, 'file_id': 'f1', 'file_name': name,
                    'size': len(CONTENT), 'sha256': sha(CONTENT)}, **more)
        TABLES[link_rules.DOCTYPE][row['name']] = row
        return row['name']

    def attach(self, link, who='asha.d', sender=RAVI, room='PUR', **mark):
        card = inside_rules.message(link, 'x.pdf', 1, 'application/pdf', '', '', inside_rules.inside_address('https://erp.example.com', link))
        card['m.relates_to'] = rules.thread_content('', thread_of(sender, room)['root_event'])['m.relates_to']
        event = CHAT[0].say(room_id(room), f'@{who}:{SERVER}', {**card, **mark})
        rooms.pull()
        return event

    def sent(self, name='Drawing A-12.pdf', **more):
        """A file on its way to Ravi: (the event in our chat, the bot's row, the button's data)."""
        event = self.attach(self.in_chat(name, **more))
        row = log(kind=rules.KIND_FILE, version=1)[-1]
        return event, row, json.loads(row['markup'])['inline_keyboard'][0][0]['callback_data']

    def press(self, row, data, sender=RAVI, message_id=None):
        """What the bot answers to a press."""
        TG[0].calls.clear()
        hook(press(sender, data, message_id or row['telegram_message_id']))
        return [m['text'] for m in TG[0].sent(sender)][-1]

    def token(self, text):
        return re.fullmatch(r'Your link\. It works for 10 minutes:\nhttps://erp\.example\.com/file-link#(\S{43})', text).group(1)

    def link_of(self, row):
        return TABLES[link_rules.DOCTYPE][row['file_link']]

    # ---------- sent ----------

    def test_the_outsider_gets_a_message_with_a_button_and_the_room_is_told(self):
        event, row, data = self.sent()
        body = TG[0].sent(RAVI)[-1]
        self.assertEqual(body['text'], 'Purchase: Drawing A-12.pdf (17 B). You can open it until 4 January 2027.')
        self.assertEqual(body['reply_markup'], {'inline_keyboard': [[{'text': 'Open the file', 'callback_data': 'file:' + row['file_link']}]]})
        self.assertIs(body['protect_content'], True, 'Telegram may forward it')
        self.assertNotIn('http', json.dumps(body))
        self.assertEqual(said('PUR', RAVI)[-1], (BOT, 'Sent. They can open it until 4 January 2027. To take it back, delete your message.'))
        self.assertEqual((row['written_by'], row['matrix_event_id'], row['delivery']), (ASHA, event, rules.DELIVERED))
        link = self.link_of(row)
        self.assertEqual((link['outside_contact'], link['sent_through'], link['made_by']), (row['outsider'], 'Telegram', ASHA))
        self.assertEqual(len(self.went_out), 1, 'the sent version is looked after')
        self.assertFalse(thread_of(RAVI, 'PUR').get('waiting_since'), 'the outsider was answered')
        rooms.pull()
        self.assertEqual(len(log(kind=rules.KIND_FILE)), 1, 'sent once')

    def test_what_is_not_the_members_own_file_of_this_room_is_not_sent(self):
        good = self.in_chat()
        before = len(TABLES[link_rules.DOCTYPE])
        for what, link in (('somebody else sent it', self.in_chat(user=BEN)), ('of another room', self.in_chat(room='ACC')),
                           ('ended', self.in_chat(expires_at=NOW[0] - timedelta(days=1))), ('withdrawn', self.in_chat(state='Revoked')),
                           ('not of our chat', self.in_chat(sent_through='Mail')), ('between people', self.in_chat(chat_private='{}x')),
                           ('unknown', 'nothing123')):
            with self.subTest(what):
                self.attach(link)
                self.assertEqual(said('PUR', RAVI)[-1], (BOT, rules.FILE_AGAIN))
        for mark in (None, 'text', {}, {'link': 7}, {'link': '../x'}, {'link': {'like': '%'}}):
            with self.subTest(mark):
                self.attach(good, **{rules.FILE_KEY: mark})
                self.assertEqual(said('PUR', RAVI)[-1], (BOT, rules.FILE_AGAIN))
        self.attach(good, who='fay.r')
        self.assertEqual((TG[0].calls, log(kind=rules.KIND_FILE)), ([], []))
        self.assertGreater(len(TABLES[link_rules.DOCTYPE]), before)
        self.assertFalse([r for r in TABLES[link_rules.DOCTYPE].values() if r.get('outside_contact')])

    def test_only_a_person_we_know_for_sure_gets_a_file(self):
        contact = base.contact_of(RAVI)
        for what, change in (('a second supplier with the number', lambda: TABLES['Supplier'].update({'SUP-X': {'name': 'SUP-X', 'mobile_no': '9876500001', 'disabled': 0}})),
                             ('no number shown', lambda: TABLES[rules.CONTACT][contact['name']].update(state=rules.UNKNOWN))):
            with self.subTest(what):
                change()
                self.attach(self.in_chat())
                self.assertEqual(said('PUR', RAVI)[-1], (BOT, rules.FILE_REFUSED['file_person_unsure']))
        self.assertEqual(TG[0].calls, [])

    def test_who_may_send_is_a_setting_and_a_day_has_a_limit(self):
        SINGLES[link_rules.SETTINGS_DOCTYPE].update(telegram_files_for_everybody=0)
        self.attach(self.in_chat())
        self.assertEqual(said('PUR', RAVI)[-1], (BOT, rules.FILE_REFUSED['file_role']))
        ROLES[ASHA] = ['Accounts Manager']
        self.attach(self.in_chat())
        self.assertEqual(len(log(kind=rules.KIND_FILE)), 1)
        SINGLES[link_rules.SETTINGS_DOCTYPE].update(links_per_person_day=1)
        self.attach(self.in_chat())
        self.assertEqual(said('PUR', RAVI)[-1], (BOT, rules.FILE_REFUSED['file_limit']))
        self.assertEqual(len(log(kind=rules.KIND_FILE)), 1)

    def test_switched_off_or_before_the_migrate_nothing_goes_out(self):
        fake.conf['cloud_features']['file_links'] = False
        self.attach(self.in_chat())
        self.assertEqual(said('PUR', RAVI)[-1], (BOT, rules.FILE_NOT_SENT))
        fake.conf['cloud_features']['file_links'] = True
        with base.mock.patch.object(fake.db, 'has_column', lambda doctype, column: column not in ('file_link', 'opens_utc', 'outside_contact')):
            self.attach(self.in_chat())
        self.assertEqual(said('PUR', RAVI)[-1], (BOT, rules.FILE_NOT_SENT))
        self.assertEqual(TG[0].calls, [])

    def test_a_fault_with_one_file_stops_neither_the_room_nor_shows_its_name(self):
        LOGGED.clear()
        with base.mock.patch.object(telegram_links, 'make', side_effect=KeyError('Drawing A-12.pdf')):
            self.attach(self.in_chat())
        self.assertEqual(said('PUR', RAVI)[-1], (BOT, rules.FILE_AGAIN))
        self.assertEqual(LOGGED, [((), {'title': 'Outside chat: a file was not sent', 'message': 'KeyError'})])

    def test_a_blocked_bot_closes_the_link_and_no_mail_goes(self):
        TG[0].fail = 'blocked'
        event, row, _ = self.sent()
        self.assertEqual((row['delivery'], self.link_of(row)['state']), (rules.FAILED, link_rules.REVOKED))
        self.assertEqual(said('PUR', RAVI)[-1][1], rules.NOT_DELIVERED.format(reason=rules.REASONS['telegram_blocked']))
        self.assertEqual(base.MAILS, [])

    # ---------- opened ----------

    def test_a_press_gives_an_address_that_the_first_browser_keeps(self):
        _, row, data = self.sent()
        token = self.token(self.press(row, data))
        page = links.look(token, FIRST)
        self.assertEqual((page['ok'], page['name'], page['needs_code'], page['telegram']), (True, 'Drawing A-12.pdf', False, True))
        self.assertTrue(links.download(token, None, FIRST)['ok'])
        run_jobs()
        self.assertEqual(said('PUR', RAVI)[-1], (BOT, 'Downloaded.'))
        self.assertEqual(links.look(token, SECOND)['code'], 'open_again', 'forwarded after the download')
        self.assertEqual(links.download(token, None, SECOND)['code'], 'open_again')
        self.assertEqual(links.download(token, None, None)['code'], 'open_again')
        NOW[0] += timedelta(days=20)
        self.assertTrue(links.download(token, None, FIRST)['ok'], 'the same browser, days later')
        run_jobs()
        self.assertEqual([t for _, t in said('PUR', RAVI)].count('Downloaded.'), 1, 'said once')
        NOW[0] += timedelta(days=11)
        self.assertEqual(links.look(token, FIRST)['code'], 'link_ended')

    def test_an_address_ends_after_its_minutes_and_at_the_next_press(self):
        _, row, data = self.sent()
        first = self.token(self.press(row, data))
        NOW[0] += timedelta(minutes=10, seconds=1)
        self.assertEqual((links.look(first, FIRST)['code'], links.download(first, None, FIRST)['code']), ('open_again', 'open_again'))
        second = self.token(self.press(row, data))
        self.assertNotEqual(first, second)
        self.assertEqual(links.look(first, FIRST)['code'], 'link_not_found')
        self.assertTrue(links.download(second, None, FIRST)['ok'])
        third = self.token(self.press(row, data))
        self.assertEqual(links.download(second, None, FIRST)['code'], 'link_not_found', 'the newest press counts')
        self.assertTrue(links.download(third, None, SECOND)['ok'])

    def test_only_the_person_and_only_on_that_message(self):
        _, row, data = self.sent()
        link = dict(self.link_of(row))
        for what, sender, message_id in (('another person', OTHER, row['telegram_message_id']), ('another message', RAVI, 12345),
                                         ('a stranger', STRANGER, row['telegram_message_id'])):
            with self.subTest(what):
                self.assertEqual(self.press(row, data, sender, message_id), 'This file is no longer available.')
        self.assertEqual(self.press(row, 'file:' + self.in_chat()), 'This file is no longer available.', 'a link of our chat')
        self.assertEqual(self.link_of(row), link, 'nothing of the link moved')
        TABLES['Supplier']['SUP-1']['disabled'] = 1
        self.assertEqual(self.press(row, data), 'This file is no longer available.', 'no longer a supplier of ours')

    def test_the_page_opens_only_while_the_person_is_one_we_know_for_sure(self):
        for name in ('Drawing A-12.pdf', 'Salary slip.pdf'):
            _, row, data = self.sent(name)
            token = self.token(self.press(row, data))
            contact = TABLES[rules.CONTACT][row['outsider']]
            for what, change, back in (
                    ('the supplier is disabled', lambda: TABLES['Supplier']['SUP-1'].update(disabled=1), lambda: TABLES['Supplier']['SUP-1'].update(disabled=0)),
                    ('no longer verified', lambda: contact.update(state=rules.UNKNOWN), lambda: contact.update(state=rules.VERIFIED)),
                    ('the bot is switched off', lambda: fake.conf['cloud_features'].update(outside_chat=False), lambda: fake.conf['cloud_features'].update(outside_chat=True))):
                with self.subTest((name, what)):
                    before = dict(contact)
                    change()
                    changed = dict(contact)
                    for answer in (links.look(token, FIRST), links.send_code(token, FIRST), links.download(token, None, FIRST)):
                        self.assertEqual((answer['ok'], answer['code']), (False, 'link_not_found'))
                    self.assertEqual(dict(contact), changed, 'opening the page writes nothing about the person')
                    back()
                    self.assertEqual(dict(contact), before)
                    self.assertTrue(links.look(token, FIRST)['ok'])

    def test_presses_are_limited_and_an_ended_or_used_up_file_says_so(self):
        _, row, data = self.sent()
        for _ in range(10):
            token = self.token(self.press(row, data))
        self.assertEqual(self.press(row, data), 'Pressed too often. Try again later.')
        for _ in range(5):
            links.download(token, None, FIRST)
        with base.mock.patch('erpnext_drive_integrations.phone_app.signup.count', lambda *a, **k: True):
            self.assertEqual(self.press(row, data), 'This file was downloaded as often as allowed. Write to us if you still need it.')
            NOW[0] += timedelta(days=31)
            self.assertEqual(self.press(row, data), 'The time for this file has ended. Write to us if you still need it.')
        edit = tg('editMessageText')[-1]
        self.assertEqual((edit['text'], edit['reply_markup']), (row['text'], rules.NO_BUTTONS), 'the button goes')

    def test_neither_the_address_nor_the_code_is_kept(self):
        _, row, data = self.sent('Salary slip.pdf')
        token = self.token(self.press(row, data))
        code = self.ask_code(token)
        kept = base.everything_written() + json.dumps(list(TABLES[link_rules.DOCTYPE].values()), default=str)
        self.assertNotIn(token, kept)
        self.assertFalse(re.search(rf'(?<!\d){code}(?!\d)', kept), 'the code is kept')
        self.assertIn(rules.LINK_MARK, kept)

    # ---------- a sensitive file ----------

    def ask_code(self, token, browser=FIRST):
        TG[0].calls.clear()
        answer = links.send_code(token, browser)
        self.assertEqual((answer['ok'], answer['telegram'], answer['sent_to']), (True, True, ''))
        run_jobs()
        sent = TG[0].sent()
        self.assertEqual([m['chat_id'] for m in sent], [RAVI], 'the code goes into the person\'s own chat')
        return re.fullmatch(r'Your code is (\d{6})\. It works for 10 minutes\. Give it to nobody\.', sent[0]['text']).group(1)

    def test_a_sensitive_file_shows_no_name_and_needs_the_code_from_telegram(self):
        for name in ('Salary slip.pdf', 'my password.txt'):       # a word of each of the two lists
            with self.subTest(name):
                _, row, data = self.sent(name)
                self.assertEqual(TG[0].sent(RAVI)[-1]['text'], 'Purchase: We have a file for you. You can open it until 4 January 2027.')
                token = self.token(self.press(row, data))
                self.assertTrue(links.look(token, FIRST)['needs_code'])
                refused = links.download(token, None, FIRST)
                self.assertEqual((refused['code'], refused['message']), ('code_needed', 'Enter the code we sent to you in Telegram.'))
                old, new = self.ask_code(token), self.ask_code(token)
                if old != new:
                    self.assertEqual(links.download(token, old, FIRST)['code'], 'wrong_code')
                self.assertTrue(links.download(token, new, FIRST)['ok'])
                self.assertEqual(links.download(token, new, FIRST)['code'], 'code_needed', 'a code works once')
                self.assertEqual(links.send_code(token, SECOND)['code'], 'open_again', 'another browser asks for no code')

    def test_an_ordinary_file_sends_no_code(self):
        _, row, data = self.sent()
        self.assertEqual(links.send_code(self.token(self.press(row, data)), FIRST)['code'], 'code_not_needed')

    # ---------- taken back ----------

    def test_the_member_takes_a_file_back_at_any_time(self):
        event, row, data = self.sent()
        token = self.token(self.press(row, data))
        links.download(token, None, FIRST)
        NOW[0] += timedelta(days=3)
        TG[0].calls.clear()
        CHAT[0].redact(room_id('PUR'), f'@asha.d:{SERVER}', event)
        rooms.pull()
        self.assertEqual(links.download(token, None, FIRST)['code'], 'link_revoked')
        edit = tg('editMessageText')[-1]
        self.assertEqual((edit['text'], edit['reply_markup']), ('Purchase: This file is no longer available.', rules.NO_BUTTONS))
        self.assertEqual(said('PUR', RAVI)[-1], (BOT, rules.FILE_TAKEN_BACK))
        self.assertEqual(self.press(row, data), 'This file is no longer available.')
        self.assertEqual(self.link_of(row)['revoked_by'], ASHA)

    def test_who_has_left_the_rooms_list_still_takes_their_own_file_back(self):
        event, row, _ = self.sent()
        for member in TABLES[rules.MEMBER].values():
            if member['user'] == ASHA:
                member['enabled'] = 0
        CHAT[0].redact(room_id('PUR'), f'@ben.k:{SERVER}', event)
        CHAT[0].redact(room_id('PUR'), '@asha.d:other.example.net', event)
        rooms.pull()
        self.assertEqual(self.link_of(row)['state'], link_rules.OPEN, 'neither a stranger nor the same name elsewhere')
        CHAT[0].redact(room_id('PUR'), f'@asha.d:{SERVER}', event)
        rooms.pull()
        self.assertEqual((self.link_of(row)['state'], self.link_of(row)['revoked_by']), (link_rules.REVOKED, ASHA))
        self.assertEqual(tg('editMessageText')[-1]['text'], 'Purchase: This file is no longer available.')

    def test_nobody_else_takes_it_back_in_the_room_and_an_edit_changes_nothing(self):
        base.by_hand({'doctype': rules.MEMBER, 'room': 'PUR', 'user': BEN, 'enabled': 1})
        event, row, _ = self.sent()
        CHAT[0].redact(room_id('PUR'), f'@ben.k:{SERVER}', event)
        rooms.pull()
        self.assertEqual(self.link_of(row)['state'], link_rules.OPEN)
        CHAT[0].say(room_id('PUR'), f'@asha.d:{SERVER}', {'msgtype': 'm.text', 'body': '* x', 'm.new_content': {'msgtype': 'm.text', 'body': 'x'},
                                                          'm.relates_to': {'rel_type': 'm.replace', 'event_id': event}})
        TG[0].calls.clear()
        rooms.pull()
        self.assertEqual(TG[0].calls, [])
        self.assertIn((BOT, rules.ONLY_TEXT_EDIT), said('PUR', RAVI))

    def test_taken_back_before_it_left_it_never_leaves(self):
        TG[0].fail = 'down'
        event, row, _ = self.sent()
        CHAT[0].redact(room_id('PUR'), f'@asha.d:{SERVER}', event)
        TG[0].fail = None
        TG[0].calls.clear()
        rooms.pull()
        next_minute()
        service.heal()
        self.assertEqual(TG[0].calls, [])
        self.assertEqual(self.link_of(row)['state'], link_rules.REVOKED)
        self.assertEqual(said('PUR', RAVI)[-1], (BOT, rules.FILE_TAKEN_BACK))

    def test_taken_back_while_telegram_is_away_the_file_is_closed_all_the_same(self):
        event, row, _ = self.sent()
        TG[0].fail = 'down'
        CHAT[0].redact(room_id('PUR'), f'@asha.d:{SERVER}', event)
        rooms.pull()
        self.assertEqual(self.link_of(row)['state'], link_rules.REVOKED)
        for _ in range(6):
            next_minute()
            service.heal()
        self.assertEqual(said('PUR', RAVI)[-1], (BOT, rules.FILE_BACK_STANDS))

    def test_withdrawn_from_my_links_the_bot_says_so_too_and_the_address_is_not_shown_there(self):
        _, row, data = self.sent()
        self.press(row, data)
        fake.session.user = ASHA
        with base.mock.patch('erpnext_drive_integrations.phone_app.signup.holds_role', lambda user, role: user == ADMIN):
            mine = next(one for one in links.mine()['links'] if one['link'] == row['file_link'])
            self.assertNotIn('address', mine)
            links.revoke(row['file_link'])
        run_jobs()
        self.assertEqual(tg('editMessageText')[-1]['text'], 'Purchase: This file is no longer available.')
        self.assertEqual(said('PUR', RAVI)[-1], (BOT, rules.FILE_TAKEN_BACK))

    def test_after_a_move_the_old_room_sends_nothing_and_what_was_sent_still_opens(self):
        _, row, data = self.sent()
        service.move_thread(thread_of(RAVI, 'PUR')['name'], 'Front desk', ASHA)
        run_jobs()
        self.attach(self.in_chat())
        self.assertEqual(said('PUR', RAVI)[-1], (BOT, rules.THREAD_CLOSED))
        self.token(self.press(row, data))


class Words(unittest.TestCase):
    def test_every_code_has_its_words_and_stands_in_the_documents(self):
        readme = (ROOT / 'erpnext_drive_integrations/outside_chat/README.md').read_text(encoding='utf-8')
        guide = (ROOT / 'docs/guides/outside-communication.md').read_text(encoding='utf-8')
        for code in {*rules.FILE_REFUSED, *rules.FILE_PRESS_REFUSED, rules.FILE_WITHDRAWN}:
            self.assertIn(f'`{code}`', readme, code)
            self.assertIn(f'`{code}`', guide, code)
        self.assertEqual({c for c in rules.FILE_PRESS_CODES.values() if c} | {'rate_limited'}, set(rules.FILE_PRESS_REFUSED))

    def test_the_link_page_reaches_the_bot_through_the_main_hooks(self):
        main = ast.parse((ROOT / 'erpnext_drive_integrations/hooks.py').read_text(encoding='utf-8'))
        taken = next(ast.literal_eval(node.value) for node in main.body
                     if isinstance(node, ast.Assign) and node.targets[0].id == '_list_hooks')
        self.assertIn('file_link_outsiders', taken)
        self.assertEqual(HOOKS.file_link_outsiders, [f'{files.__name__}.{files.for_link.__name__}'])

    def test_a_files_button_is_told_from_the_others(self):
        self.assertEqual(rules.file_press('file:abc123def4'), 'abc123def4')
        for other in ('file:', 'file:../../x', 'file:a b c d e', 'consent:abc123:0', 'room:PUR', None, 'file:' + 'a' * 60):
            self.assertIsNone(rules.file_press(other))

    def test_an_outsiders_own_name_cannot_spoil_the_record(self):
        for name in ('<b>x</b>', '', None, 'a' * 300, '\x00\n'):
            self.assertTrue(link_rules.for_whom(telegram_links.whom(name)))


if __name__ == '__main__':
    unittest.main()
