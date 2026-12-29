"""The same file sent in Chat and in a mail (P181, P182): what the two have in common, and what neither may do to the other. The
stand-ins are those of `test_mail_sending` (the small Frappe, the Drive) and `test_chat_files` (the chat server).

These checks fail if withdrawing or ending one link touches the other; if a setting of the chat keeps a mail's link open; if the two
share a setting's name; or if a virus scanner that hangs is waited for by more than two of them together.
"""
import json
import re
import sys
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_chat_files as chats  # noqa: E402  (imported as modules, so their tests run once, there)
import test_mail_sending as mail  # noqa: E402

from erpnext_drive_integrations.chat_rooms import sync  # noqa: E402
from erpnext_drive_integrations.file_links import (api, incoming, inside, mail_files, mail_sending_rules as mails,  # noqa: E402
                                                   rules, service)

links, base, fake = mail.links, mail.base, mail.fake
ME, PM, OTHER, ANNA, PLAN = mail.ME, chats.PM, mail.OTHER, mail.ANNA, links.PLAN
SPACE, CONTENT = mail.drives.SPACE, b'%PDF the plan, sent both ways'


class Both(mail.Mails):
    def setUp(self):
        super().setUp()
        chats.ROOMS.clear()
        chats.CHAT_DOWN[0] = False
        chats.ROOMS[chats.ROOM_SITE] = {'alias': f'#site-site-1:{chats.SERVER}', 'name': 'North Yard',
                                        'members': {chats.member(ME): 'join', chats.member(PM): 'join'}}
        for user, name in chats.CHAT_NAMES.items():
            base.TABLES['User'].setdefault(user, {'name': user, 'email': user}).update(
                {sync.CHAT_NAME_FIELD: name, 'enabled': 1, 'user_type': 'System User'})
        for patch in (mock.patch.object(sync, 'bot', chats.bot), mock.patch.object(incoming, 'scan_stream', lambda stream: self.scanned)):
            patch.start()
            self.addCleanup(patch.stop)
        self.drive.put(SPACE, PLAN, CONTENT)

    def in_chat(self, **more):
        base.as_user(ME)
        return api.chat_link(room=more.pop('room', chats.ROOM_SITE), project='PROJ-1', path=PLAN, request_id=self.request(), **more)['link']

    def in_mail(self):
        """(the outside recipient's secret, our own people's)"""
        base.as_user(ME)
        found = self.prepare([mail_files.from_drive('PROJ-1', PLAN, request_id=self.request())['file']], [ANNA, OTHER])
        ours = self.hand_over(found, [OTHER])['replace']['text']['put']
        return self.token(self.hand_over(found, [ANNA])), re.search(r'/received-file\?id=([\w-]{43})', ours).group(1)

    def chat_opens(self, user, link):
        base.as_user(user)
        return api.chat_file(link=link)

    def we_open(self, user, token):
        base.as_user(user)
        return mail_files.received(token)

    def rows(self, through):
        return [row for row in base.TABLES[rules.DOCTYPE].values() if row['sent_through'] == through]

    def test_one_file_sent_both_ways_is_kept_once_and_each_link_opens_for_its_own_people(self):
        chat, (outside, ours) = self.in_chat(), self.in_mail()
        self.assertEqual(self.drive_paths(), [PLAN], 'no copy')
        self.assertEqual(self.chat_opens(PM, chat), CONTENT)
        self.assertEqual(self.opened(outside), CONTENT)
        self.assertEqual(self.we_open(OTHER, ours), CONTENT)
        base.as_user(OTHER)
        self.assertEqual(self.code(api.chat_file, chat), 'not_a_member', 'the mail lets nobody into the chat')
        for row in self.rows('Mail'):
            base.as_user(PM)
            self.assertEqual(self.code(api.chat_file, row['name']), 'not_found', 'a mail\'s link is no chat file')
        self.assertEqual({row['sha256'] for row in base.TABLES[rules.DOCTYPE].values()}, {links.sha(CONTENT)})

    def test_an_address_of_one_in_the_text_of_the_other_opens_as_it_does_at_home(self):
        chat, (_, ours) = self.in_chat(), self.in_mail()
        base.as_user(ME)
        address = service.with_address({'link': chat})['address']
        self.assertFalse(mails.inside_id(address), 'the mail\'s filter changes nothing in it; it opens after sign-in, in the room')
        self.assertEqual(self.we_open(OTHER, ours), CONTENT)
        self.assertEqual(self.we_open(PM, ours)['code'], 'no_access', 'pasted in a chat it still opens only for who the mail was for')

    def test_withdrawing_one_leaves_the_other(self):
        chat, (outside, ours) = self.in_chat(), self.in_mail()
        base.as_user(ME)
        api.revoke(link=chat, request_id=self.request())
        self.assertEqual(self.chat_opens(PM, chat)['code'], 'link_revoked')
        self.assertEqual((self.opened(outside), self.we_open(OTHER, ours)), (CONTENT, CONTENT))
        chat = self.in_chat()
        for row in self.rows('Mail'):
            base.as_user(ME)
            api.revoke(link=row['name'], request_id=self.request())
        self.assertEqual(self.we_open(OTHER, ours)['code'], 'link_revoked')
        self.assertEqual(self.chat_opens(PM, chat), CONTENT)

    def test_no_end_in_chat_is_no_end_in_a_mail(self):
        chat, (outside, ours) = self.in_chat(), self.in_mail()
        self.settings(chat_link_days=0)
        base.SINGLES['chat_link_days'] = '0'
        self.later(days=2600)
        service.sweep()
        self.assertEqual({row['state'] for row in self.rows('Mail')}, {rules.ENDED})
        self.assertEqual(self.we_open(OTHER, ours)['code'], 'link_ended')
        self.assertEqual(self.opened(outside)['code'], 'link_ended')
        self.assertEqual(self.chat_opens(PM, chat), CONTENT)

    def test_a_file_changed_in_drive(self):
        """As built: a mail hands over the version that was sent, a chat says that the file was changed."""
        chat, (outside, ours) = self.in_chat(), self.in_mail()
        self.drive.put(SPACE, PLAN, b'%PDF revision B')
        self.assertEqual((self.opened(outside), self.we_open(OTHER, ours)), (CONTENT, CONTENT))
        self.assertEqual(self.chat_opens(PM, chat)['code'], 'file_changed')

    def test_who_opened_it_is_the_same_account_in_both_records(self):
        chat, (_, ours) = self.in_chat(room=chats.ROOM_ELSE, people=json.dumps(['pm.x'])), self.in_mail()
        self.assertEqual(json.loads(base.TABLES[rules.DOCTYPE][chat]['chat_private'])['people'], sorted([ME, PM]))
        self.assertEqual((self.chat_opens(PM, chat), self.we_open(OTHER, ours)), (CONTENT, CONTENT))
        base.as_user(ME)
        company = next(row['name'] for row in self.rows('Mail') if row['inside_only'])
        self.assertEqual([[e['by'] for e in api.record(link=link)['events']] for link in (chat, company)], [[PM], [OTHER]])

    def test_two_scans_at_once_for_both_together(self):
        def from_chat():
            base.as_user(ME)
            return inside._scanned(mail.io.BytesIO(b'x'), ME)
        file = mail_files.start('a.pdf', 5, self.request())['file']
        self.piece(file, 0, b'%PDF1')
        finish = (mail_files.finish, file, links.sha(b'%PDF1'))
        with mock.patch.object(incoming, 'SCAN_WAIT', 0.01), incoming.SCANNING:
            from_chat()                             # one place is left, and given back
            with incoming.SCANNING:
                self.assertEqual(self.code(*finish), 'not_ready')
                self.assertEqual(self.code(from_chat), 'not_scanned')
        self.assertTrue(finish[0](*finish[1:])['ready'])
        from_chat()


class Names(unittest.TestCase):
    def test_no_setting_and_no_field_has_the_name_of_another(self):
        self.assertEqual([k for k, n in Counter(s['key'] for s in rules.SETTINGS + rules.TEXT_SETTINGS).items() if n > 1], [])
        for name in ('file_link', 'file_link_event', 'file_link_settings'):
            record = json.loads((ROOT / f'erpnext_drive_integrations/file_links/doctype/{name}/{name}.json').read_text(encoding='utf-8'))
            self.assertEqual([k for k, n in Counter(f['fieldname'] for f in record['fields']).items() if n > 1], [], name)


if __name__ == '__main__':
    unittest.main()
