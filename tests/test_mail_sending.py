"""Files in a mail (P182; owner, 4 and 29 December 2026): the real calls (`file_links.mail_files`), the mail server's question
(`mail_server`) and the jobs, on the small Frappe and the Drive of `test_sent_files`, with the real filter.

These checks fail if a file reaches somebody it was not sent to; if the sender sees an address; if a mail can leave twice or its
sender is not told that only some have it; if a link is taken from somebody who may have the mail; if another person can use,
see or end a sending; or if a file that was sent goes.
"""
import email
import email.policy
import hashlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
import types
import unittest
from contextlib import nullcontext
from datetime import timedelta
from email.message import EmailMessage
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / 'integrations/mail/filter'))
import test_sent_files as drives  # noqa: E402

import mail_filter  # noqa: E402
from erpnext_drive_integrations.custom_hr import request_log  # noqa: E402
from erpnext_drive_integrations.file_links import (incoming, kept_files, mail_boxes, mail_files, mail_queued, mail_rules,  # noqa: E402
                                                   mail_sending, mail_sending_rules as mails, mail_server, own_people, public, rules,
                                                   sent_files, service, times)
from erpnext_drive_integrations.notifications import service as notices  # noqa: E402

links, base, fake = drives.links, drives.base, drives.fake
ME, OTHER = links.SUP, links.OTHER_SUP
ANNA, BEN = 'anna@customer.example', 'ben@supplier.example'
PDF = b'%PDF the offer'
OWN_TYPES = (mails.FILE, mails.SENDING, mails.HAND_OVER)
_save, _insert = base.Doc.save, base.Doc.insert


def _checked(original):
    def run(self, ignore_permissions=False):
        if self.doctype in OWN_TYPES:
            assert getattr(self.flags, 'file_links_service', False), 'changed around the service'
            self.flags.signup_service = True
        if self.doctype == mail_queued.DOCTYPE:
            self.flags.signup_service = True
        return original(self, ignore_permissions)
    return run


class Dict(dict):
    __getattr__ = dict.get


class Person:
    """Who has which mailbox: everybody their own. The mail server's list itself is tried in `test_mail_files_boxes`."""
    silent = False

    def __init__(self, user):
        self.user = user

    def has(self, mail, file):
        if Person.silent:
            raise mail_boxes.Unknown
        return any(self.user == waits[0] for waits in mail_boxes.read(file)['wait'])


def _no_list(ask=True):
    raise mail_boxes.Unknown


class Mails(drives.Site):
    def setUp(self):
        super().setUp()
        for doctype in (*OWN_TYPES, mail_queued.DOCTYPE, mail_rules.FULL_COPY, 'File Request Kept'):
            base.TABLES.setdefault(doctype, {})
        self.settings(company_mail_domains='example.com', mail_put_links=1)
        self.folder = tempfile.mkdtemp(prefix='p182-')
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.alerts, self.closed, self.scanned = [], [], (incoming.CLEAN, '')
        password = sys.modules['frappe.utils.password']
        locks = types.ModuleType('frappe.utils.synchronization')
        locks.filelock = lambda name, timeout=0: nullcontext()
        file_lock = types.ModuleType('frappe.utils.file_lock')
        file_lock.LockTimeoutError = type('LockTimeoutError', (Exception,), {})
        self.locks, self.timed_out = locks, file_lock.LockTimeoutError
        for patch in (mock.patch.object(base.Doc, 'save', _checked(base.Doc.save)),
                      mock.patch.object(base.Doc, 'insert', _checked(base.Doc.insert)),
                      mock.patch.dict(sys.modules, {locks.__name__: locks, file_lock.__name__: file_lock}),
                      mock.patch.object(fake, '_dict', Dict, create=True),
                      mock.patch.object(fake, 'form_dict', {}, create=True),
                      mock.patch.object(fake, 'get_site_path', lambda *parts: os.path.join(self.folder, *parts)),
                      mock.patch.object(password, 'encrypt', lambda text: 'locked:' + text[::-1], create=True),
                      mock.patch.object(password, 'decrypt', lambda text: text[len('locked:'):][::-1], create=True),
                      mock.patch.object(request_log, 'is_repeat', lambda method, rid, header=True: any(
                          k == (method, rid) for k, _ in links.KEPT)),
                      mock.patch.object(incoming, 'scan', lambda path: self.scanned),
                      mock.patch.object(mail_boxes, 'Person', Person), mock.patch.object(mail_boxes, 'directory', _no_list),
                      mock.patch.object(mail_queued, 'utc_now', times.utc_now),
                      mock.patch.object(notices, 'notify', lambda users, kind, doctype, name, **more:
                                        self.alerts.append((tuple(users), kind, name, more))),
                      mock.patch.object(notices, 'resolve', lambda doctype, name, state=None: self.closed.append(name))):
            patch.start()
            self.addCleanup(patch.stop)
        self.count = 0
        base.as_user(ME)

    def settings(self, **values):
        links.set_settings(**values)

    def later(self, **time):
        base.NOW[0] += timedelta(**time)

    def request(self):
        self.count += 1
        return f'request-{self.count:04d}-xxxxxxxx'

    def code(self, call, *args, **more):
        """The code a call is refused with."""
        fake.local.response = {}
        with self.assertRaises(Exception) as caught:
            call(*args, **more)
        self.assertNotIsInstance(caught.exception, (AssertionError, AttributeError, TypeError, KeyError), caught.exception)
        return fake.local.response.get('code')

    def piece(self, file, start, content):
        part = types.SimpleNamespace(stream=io.BytesIO(content))
        with mock.patch.object(fake, 'request', types.SimpleNamespace(files={'part': part}), create=True):
            return mail_files.part(file, start)

    def upload(self, name='Offer.pdf', content=PDF):
        file = mail_files.start(name, len(content), self.request())['file']
        self.piece(file, 0, content)
        self.assertTrue(mail_files.finish(file, hashlib.sha256(content).hexdigest())['ready'])
        fake.db.commit()
        return file

    def prepare(self, files, to, cc=None, bcc=None, message_id=None, request_id=None, sent_from=ME, **more):
        self.count += 1
        self.message_id = message_id or f'mail-{self.count}@example.com'
        return mail_files.prepare(files, to, cc, bcc, self.message_id, request_id=request_id or self.request(),
                                  **{'from': sent_from}, **more)

    def ask(self, found, people, sender=ME, sent_from=ME, message_id=None, **more):
        """The filter's question, as JSON there and back."""
        question = dict({'v': 1, 'at': 0, 'sender': sender, 'from': sent_from, 'recipients': list(people),
                         'message_id': message_id or self.message_id, 'reference': found['reference']}, **more)
        user, fake.session.user = fake.session.user, 'Guest'
        try:
            return json.loads(json.dumps(mail_server._lines(json.loads(json.dumps(question)))))
        finally:
            fake.session.user = user

    def queued(self, people, sender=ME):
        """The mail server's own report: it has this mail."""
        kept_files.write(fake.get_doc({'doctype': mail_queued.DOCTYPE, 'how': mail_queued.REPORTED, 'sender': sender,
                                       'recipients': mail_queued.people(people), 'queued_at': times.utc_now()}))

    def hand_over(self, found, people, **more):
        answer = self.ask(found, people, **more)
        self.assertTrue(answer['ok'], answer)
        self.queued(people, more.get('sent_from', ME))
        return answer

    def states(self, found):
        return [one['state'] for one in mail_files.sending(found['reference'])['hand_overs']]

    def token(self, answer):
        return re.search(r'#([A-Za-z0-9_-]{43})', answer['replace']['text']['put']).group(1)

    def opened(self, token):
        user = fake.session.user
        links.visitor()
        try:
            return public.download(token, browser='b' * 43)
        finally:
            base.as_user(user)

    def drive_paths(self):
        return [p for s in self.drive.spaces.values() for p, n in s.items() if n.content is not None]


class Files(Mails):
    def test_a_file_arrives_in_parts_and_goes_on_after_a_break(self):
        content = os.urandom(300)
        said = mail_files.start('C:\\Users\\me\\Offer.pdf', 300, 'one-request-0001')
        self.assertEqual((said['received'], said['part_bytes']), (0, 4 * 1024 * 1024))
        file = said['file']
        self.assertEqual(mail_files.start('C:\\Users\\me\\Offer.pdf', 300, 'one-request-0001')['file'], file)
        self.piece(file, 0, content[:100])
        self.assertEqual(self.code(self.piece, file, 150, content[150:]), 'part_invalid')
        self.assertEqual(fake.local.response['received'], 100)
        self.assertEqual(self.code(mail_files.finish, file, 'x'), 'part_invalid')
        self.assertEqual(mail_files.state(file), {'file': file, 'name': 'Offer.pdf', 'size': 300, 'received': 100, 'ready': False})
        self.piece(file, 100, content[100:200])
        self.piece(file, 100, content[100:200])         # its answer was lost
        self.assertEqual(self.piece(file, 200, content[200:])['received'], 300)
        self.assertEqual(self.code(self.piece, file, 300, b'more'), 'part_invalid')
        found = mail_files.finish(file, hashlib.sha256(content).hexdigest())
        self.assertEqual(found, {'file': file, 'name': 'Offer.pdf', 'size': 300, 'ready': True, 'needs_code': False})
        fake.db.commit()
        self.assertEqual(os.listdir(os.path.join(self.folder, 'private', 'mail_files')), [], 'nothing stays here')
        self.assertEqual(mail_files.finish(file, 'x'), found, 'a repeat answers the same')
        self.assertEqual(mail_files.open(file), content)

    def test_a_file_that_differs_a_virus_and_a_scanner_that_is_away(self):
        file = mail_files.start('a.pdf', len(PDF), self.request())['file']
        self.piece(file, 0, PDF)
        self.assertEqual(self.code(mail_files.finish, file, 'a' * 64), 'file_changed')
        self.assertEqual(mail_files.state(file)['received'], 0)
        self.piece(file, 0, PDF)
        self.scanned = (incoming.NOT_SCANNED, 'away')
        self.assertEqual(self.code(mail_files.finish, file, hashlib.sha256(PDF).hexdigest()), 'not_ready')
        self.assertEqual(self.code(self.prepare, [file], ANNA), 'not_ready')
        self.assertEqual(fake.local.response['files'], [file])
        self.scanned = (incoming.INFECTED, 'Bad')
        self.assertEqual(self.code(mail_files.finish, file, hashlib.sha256(PDF).hexdigest()), 'virus')
        self.assertEqual(self.code(mail_files.state, file), 'file_not_found')
        self.assertEqual(self.drive_paths(), [])

    def test_a_file_that_can_never_be_checked_is_told_once(self):
        from erpnext_drive_integrations.file_links import file_rule, rule_table
        file = mail_files.start('a.7z', len(PDF), self.request())['file']
        self.piece(file, 0, PDF)
        for word, code, after in (('memory', 'not_ready', None), ('marks', 'file_uncheckable', 'file_not_found')):
            with mock.patch.object(rule_table, 'look', side_effect=file_rule.Unchecked(word)):
                self.assertEqual(self.code(mail_files.finish, file, hashlib.sha256(PDF).hexdigest()), code)
            self.assertEqual(self.code(mail_files.state, file) if after else None, after)
        self.assertEqual(self.drive_paths(), [])

    def test_what_is_refused_before_anything_is_sent(self):
        self.settings(max_file_mb=1)
        for name, size, code in (('', 5, 'name_invalid'), ('a.exe', 5, 'type_refused'), ('a.pdf', 0, 'file_empty'),
                                 ('a.pdf', 2 * 1024 * 1024, 'file_too_large')):
            self.assertEqual(self.code(mail_files.start, name, size, self.request()), code)
        self.assertEqual(self.code(mail_files.start, 'a.pdf', 5), 'request_id_needed')
        self.settings(mail_files_per_person_day=1)
        mail_files.start('a.pdf', 5, self.request())
        self.assertEqual(self.code(mail_files.start, 'b.pdf', 5, self.request()), 'rate_limited')
        limits = mail_sending.for_start()
        self.assertEqual((limits['file_mb'], 'exe' in limits['refused_types'], 'com' in limits['refused_types']), (1, True, True))
        self.settings(mail_put_links=0)
        self.assertIsNone(mail_sending.for_start())
        base.TABLES['User']['shop@customer.example'] = {'name': 'shop@customer.example', 'enabled': 1, 'user_type': 'Website User'}
        base.as_user('shop@customer.example')
        self.assertEqual(self.code(mail_files.start, 'a.pdf', 5, self.request()), 'not_allowed')
        fake.conf['cloud_features'] = {}
        self.assertEqual(self.code(mail_files.start, 'a.pdf', 5, self.request()), 'not_available')

    def test_another_person_s_file_is_not_there(self):
        file = self.upload()
        base.as_user(OTHER)
        for call in (mail_files.state, mail_files.remove, mail_files.open, lambda f: mail_files.finish(f, 'x'),
                     lambda f: self.piece(f, 0, b'x'), lambda f: self.prepare([f], ANNA, sent_from=OTHER)):
            self.assertEqual(self.code(call, file), 'file_not_found')

    def test_a_file_in_drive_is_named_and_not_copied(self):
        self.drive.put(drives.SPACE, links.PLAN, PDF)
        file = mail_files.from_drive('PROJ-1', links.PLAN, request_id=self.request())['file']
        found = self.prepare([file], ANNA)
        self.assertEqual(self.drive_paths(), [links.PLAN])
        self.drive.put(drives.SPACE, links.PLAN, b'%PDF changed later')
        token = self.token(self.hand_over(found, [ANNA]))
        self.assertEqual(self.opened(token), PDF, 'the version of then')
        self.assertEqual(self.code(mail_files.from_drive, 'PROJ-1', 'Elsewhere/secret.pdf', request_id=self.request()), 'no_access')

    def test_a_program_in_drive_is_not_taken_under_another_name(self):
        for content in (b'MZ program', b'#!/bin/sh made up', b'\x7fELF made up'):
            self.drive.put(drives.SPACE, links.PLAN, content)
            self.assertEqual(self.code(mail_files.from_drive, 'PROJ-1', links.PLAN, request_id=self.request()), 'type_refused', content)

    def test_drives_own_chooser_names_the_space(self):
        self.drive.put(drives.SPACE, links.PLAN, PDF)
        self.assertTrue(mail_files.from_drive(space_id=drives.SPACE, path=links.PLAN, request_id=self.request())['ready'])
        self.assertEqual(self.code(mail_files.from_drive, space_id='somebodys-own', path=links.PLAN, request_id=self.request()), 'no_access')

    def test_the_webmail_asks_for_the_limits_and_nothing_starts_while_it_is_off(self):
        found = mail_files.limits()
        self.assertTrue(found['on'] and found['file_mb'] and found['picture_kb'])
        self.settings(mail_put_links=0)
        self.assertEqual(mail_files.limits(), {'on': False})
        self.assertEqual(self.code(mail_files.start, 'a.pdf', 5, self.request()), 'not_available')

    def test_a_file_taken_out_or_never_sent_goes_and_a_sent_one_stays(self):
        taken, unsent, sent = self.upload('taken.pdf'), self.upload('unsent.pdf'), self.upload('sent.pdf')
        found = self.prepare([sent], ANNA)
        mail_files.remove(taken)
        mail_files.remove(sent)
        self.assertTrue(mail_files.state(sent)['ready'], 'it is on its way out')
        self.hand_over(found, [ANNA])
        mail_files.outcome(found['reference'], 'sent')
        mail_sending.sweep()
        self.assertEqual(sorted(p.rpartition('/')[2] for p in self.drive_paths()), ['sent.pdf', 'unsent.pdf'])
        self.later(days=91)
        mail_sending.sweep()
        self.assertEqual([p.rpartition('/')[2] for p in self.drive_paths()], ['sent.pdf'])
        self.assertEqual([b for b in self.drive.bins.values() if b], [], 'nor in the bin')
        self.assertEqual(self.code(self.prepare, [taken, sent, unsent], ANNA), 'file_not_found')
        self.assertEqual(fake.local.response['files'], [taken, unsent], 'every one that is gone, at once')


    def test_taken_out_twice_an_empty_one_and_two_calls_at_once(self):
        file = self.upload()
        for _ in range(2):
            self.assertEqual(mail_files.remove(file), {'code': 'done'})     # the first answer was lost
        mail_sending.sweep()
        self.assertEqual(mail_files.remove(file), {'code': 'done'}, 'also after the hourly job')
        self.assertEqual(self.code(mail_files.remove, 'never-there'), 'file_not_found')
        base.as_user(OTHER)
        self.assertEqual(self.code(mail_files.remove, file), 'file_not_found', "another person's stays unknown")
        base.as_user(ME)
        self.drive.put(drives.SPACE, links.PLAN, b'')
        self.assertEqual(self.code(mail_files.from_drive, 'PROJ-1', links.PLAN, request_id=self.request()), 'file_empty')
        file = self.upload()

        def busy(name, timeout=0):
            raise self.timed_out('the first one is still at it')
        with mock.patch.object(self.locks, 'filelock', busy):
            self.assertEqual(self.code(mail_files.finish, file, 'x'), 'in_progress')

    def test_the_hourly_count_follows_the_bytes(self):
        content = os.urandom(300 * 1024)
        file = mail_files.start('a.pdf', len(content), self.request())['file']
        for at in range(0, len(content), 2048):          # 150 small parts are one file, not 150
            self.piece(file, at, content[at:at + 2048])
        self.assertTrue(mail_files.finish(file, hashlib.sha256(content).hexdigest())['ready'])
        file = mail_files.start('b.pdf', len(content), self.request())['file']
        for _ in range(210):
            self.piece(file, 0, b'x')
        self.assertEqual(self.code(self.piece, file, 0, b'x'), 'rate_limited', 'the calls have a limit too')


class Sending(Mails):
    def test_one_link_for_each_outside_recipient_and_one_for_our_own(self):
        found = self.prepare([self.upload()], [ANNA, OTHER], cc=[BEN], bcc=[links.ACCOUNTS])
        self.assertEqual([one['recipients'] for one in found['hand_overs']], [[ANNA], [BEN], [OTHER, links.ACCOUNTS]])
        self.assertEqual((found['header'], found['hold_seconds'], found['text']), ('X-Cloud-Files', 30, 'Offer.pdf (1 KB)'))
        self.assertNotIn('http', json.dumps(found), 'the sender sees no address')
        anna, ben = self.hand_over(found, [ANNA]), self.hand_over(found, [BEN])
        self.assertNotEqual(self.token(anna), self.token(ben))
        self.assertEqual(self.opened(self.token(anna)), PDF)
        ours = self.hand_over(found, [links.ACCOUNTS, OTHER])
        token = re.search(r'/received-file\?id=([\w-]{43})', ours['replace']['text']['put']).group(1)
        self.assertEqual(self.opened(token)['code'], 'link_not_found', 'the page for outsiders does not know it')
        for user, code in (('Guest', 'not_signed_in'), (ME, None), (OTHER, None)):
            base.as_user(user)
            self.assertEqual(self.code(mail_files.received, token) if code else mail_files.received(token), code or PDF)
        self.assertEqual(mail_files.received(self.token(anna))['code'], 'link_not_found')
        fake.local.response = {}
        self.assertEqual(mail_files.received(token), PDF, 'the bytes for the webmail and the phone app')
        self.assertEqual(own_people.open_file(token, ME)[0], {'file_name': 'Offer.pdf', 'size': len(PDF)})
        self.assertEqual(own_people.open_file('x' * 43, ME), (None, 'link_not_found'))
        self.assertEqual((mail_files.received(self.token(anna))['code'], fake.local.response['http_status_code']), ('link_not_found', 404))
        self.assertIsNone(service.with_address({'link': next(iter(base.TABLES[rules.DOCTYPE]))}).get('address'))

    def test_only_the_sender_and_who_it_was_sent_to_open_a_colleagues_file(self):
        found = self.prepare([self.upload()], [OTHER])
        ident = re.search(r'id=([\w-]{43})', self.hand_over(found, [OTHER])['replace']['text']['put']).group(1)
        row = base.TABLES[rules.DOCTYPE][service.company_link(ident)]
        self.assertEqual(row['link_digest'], hashlib.sha256(ident.encode()).hexdigest())
        self.assertIn(OTHER, row['boxes'])
        address = f'https://erp.example.com/received-file?id={ident}'
        base.as_user(links.ACCOUNTS)
        fake.local.response = {}
        said = mail_files.received(ident)
        self.assertEqual((said['code'], fake.local.response['http_status_code']), ('no_access', 403), 'the link alone opens nothing')
        self.assertEqual(self.code(self.prepare, [], [ANNA], inside_links=[address], sent_from=links.ACCOUNTS), 'no_access')
        self.assertEqual(fake.local.response['files'], [address])
        for user in (ME, OTHER):
            base.as_user(user)
            self.assertEqual(mail_files.received(ident), PDF)
        with mock.patch.object(Person, 'silent', True):
            self.assertEqual(mail_files.received(ident)['code'], 'mailbox_unknown', 'nobody is let in on a guess')
            self.assertEqual(self.code(self.prepare, [], [ANNA], inside_links=[address], sent_from=OTHER), 'mailbox_unknown')
            base.as_user(ME)
            self.assertEqual(mail_files.received(ident), PDF, 'the sender needs no mailbox')

    def page(self, ident):
        """`/received-file` as Frappe asks for it: (bytes, name), or (code, status) of what the page shows."""
        from erpnext_drive_integrations.www import received_file
        context = types.SimpleNamespace()
        shown = types.ModuleType('frappe.website.page_renderers.template_page')
        shown.TemplatePage = lambda path, status: types.SimpleNamespace(render=lambda: received_file.get_context(context))
        fake.form_dict.update(id=ident)
        with mock.patch.dict(sys.modules, {shown.__name__: shown}), \
                mock.patch.object(fake.local, 'response_headers', {}, create=True), \
                mock.patch.object(fake, 'request', types.SimpleNamespace(cookies={}), create=True), \
                mock.patch.object(public, '_file_response', lambda stream, name, size: (stream.read(), name)):
            said = received_file.Page('received_file', 200).render()
        return (context.code, context.http_status_code) if said is context else said

    def test_the_link_in_the_mail_opens_for_the_sender_and_the_recipient_only(self):
        found = self.prepare([self.upload()], [OTHER])
        ident = re.search(r'id=([\w-]{43})', self.hand_over(found, [OTHER])['replace']['text']['put']).group(1)
        self.assertFalse(kept_files.openable(), 'it needs neither the file requests nor the filter that takes files out')
        for user in (ME, OTHER):
            base.as_user(user)
            self.assertEqual(self.page(ident), (PDF, 'Offer.pdf'))
        base.as_user(links.ACCOUNTS)
        self.assertEqual(self.page(ident), ('no_access', 403))
        base.as_user(OTHER)
        with mock.patch.object(Person, 'silent', True):
            self.assertEqual(self.page(ident), ('mailbox_unknown', 503))
        html = (ROOT / 'erpnext_drive_integrations/www/received_file.html').read_text(encoding='utf-8')
        for code in ('no_access', 'mailbox_unknown'):
            self.assertIn(f'"{code}": "{rules.MESSAGES[code]}"', html)

    def test_a_colleague_opens_an_outsiders_link_only_with_a_right_to_the_file(self):
        found = self.prepare([self.upload()], [ANNA, OTHER])
        anna = self.token(self.hand_over(found, [ANNA]))
        for user, code in ((ME, None), (OTHER, 'no_access'), (links.ACCOUNTS, 'no_access')):
            base.as_user(user)
            said = own_people.open_sent(anna)
            self.assertEqual(said if code is None else said['code'], code or PDF, 'the mail to the colleague has not left')
        self.hand_over(found, [OTHER])
        for user, code in ((OTHER, None), (links.ACCOUNTS, 'no_access')):
            base.as_user(user)
            said = own_people.open_sent(anna)
            self.assertEqual(said if code is None else said['code'], code or PDF, 'who got the file in this mail, behind either link')
        rows = base.TABLES[rules.DOCTYPE].values()
        self.assertTrue(all(row['link_digest'] and row['boxes'] for row in rows))
        self.assertEqual(self.opened(anna), PDF, 'and the recipient is still the first browser')

    def test_the_same_question_gives_the_same_answer(self):
        file, rid = self.upload(), self.request()
        found = self.prepare([file], [ANNA, OTHER], request_id=rid)
        again = self.prepare([file], [ANNA, OTHER], request_id=rid, message_id=self.message_id)
        self.assertEqual({k: again[k] for k in found}, found)
        self.assertEqual(len(base.TABLES[rules.DOCTYPE]), 2)
        self.assertEqual(self.ask(found, [ANNA]), self.ask(found, [ANNA.upper()]))
        self.assertEqual(self.code(mail_files.prepare, [file], ANNA, message_id='m@example.com', **{'from': ME}), 'request_id_needed')

    def test_who_and_what_the_mail_server_answers(self):
        found = self.prepare([self.upload()], [ANNA, OTHER])
        for more, code in (({'reference': 'r' * 43}, 'reference_unknown'), ({'reference': None}, 'reference_unknown'),
                           ({'message_id': 'other@example.com'}, 'reference_unknown'), ({'sent_from': OTHER}, 'reference_unknown'),
                           ({'sender': OTHER}, 'reference_unknown'), ({'sender': ''}, 'reference_unknown')):
            self.assertEqual(self.ask(found, [ANNA], **more), {'ok': False, 'code': code, 'retry': False}, more)
        for people in ([BEN], [ANNA, OTHER], [], [ME]):
            self.assertEqual(self.ask(found, people)['code'], 'recipients_differ')
        self.assertEqual(self.states(found), ['open', 'open'], 'a refused question proves nothing')
        fake.conf['cloud_mail_logins'] = {ME: 'sup'}
        self.assertEqual(self.ask(found, [ANNA])['code'], 'reference_unknown')
        self.assertTrue(self.ask(found, [ANNA], sender='SUP')['ok'])
        self.later(hours=73)
        self.assertEqual(self.ask(found, [OTHER], sender='sup')['code'], 'reference_ended')
        self.settings(mail_put_links=0)
        self.assertEqual(self.ask(found, [ANNA], sender='sup')['code'], 'not_available')

    def test_from_a_group_s_mailbox_only_its_starter_goes_on(self):
        box = 'site-office@example.com'
        found = self.prepare([self.upload()], [ANNA, BEN], sent_from=box)
        self.hand_over(found, [ANNA], sender=box, sent_from=box)
        base.as_user(OTHER)
        for call in (lambda: mail_files.sending(found['reference']), lambda: mail_files.outcome(found['reference'], 'not_sent'),
                     lambda: mail_files.sending('x' * 43)):
            self.assertEqual(self.code(call), 'not_found')
        base.as_user(ME)
        self.assertEqual(self.states(found), ['sent', 'open'])

    def test_one_switch_leaves_it_to_the_maker_roles(self):
        file = self.upload()
        found = self.prepare([file], [ANNA], request_id='kept-request-0001', message_id='first@example.com')
        with mock.patch.object(service.rules, 'may_make', lambda roles, wanted: False), mock.patch.object(
                fake.db, 'get_singles_dict', lambda *a, **k: {'mail_files_for_everybody': '0'}, create=True):
            self.assertEqual(self.prepare([file], [ANNA], request_id='kept-request-0002')['hold_seconds'], 30)
            self.assertTrue(mail_sending.for_start())
            self.settings(mail_files_for_everybody=0)
            self.assertIsNone(mail_sending.for_start())
            for call in (lambda: mail_files.start('Offer.pdf', 9, self.request()), lambda: self.prepare([file], [ANNA])):
                self.assertEqual(self.code(call), 'not_allowed')
            self.assertEqual(self.states(found), ['open'], 'a mail that was begun goes on')
            self.hand_over(found, [ANNA], message_id='first@example.com')
            self.assertEqual(self.states(found), ['sent'])
        self.assertTrue(self.prepare([file], [ANNA]))

    def test_limits_and_wrong_values(self):
        file = self.upload()
        self.settings(mail_recipients_max=2, mail_files_max=1, mails_with_files_per_person_day=1)
        for code, call in (('recipients_needed', lambda: self.prepare([file], [])),
                           ('too_many_recipients', lambda: self.prepare([file], [ANNA, BEN, OTHER])),
                           ('too_many_files', lambda: self.prepare([file, 'other-file'], ANNA)),
                           ('email_invalid', lambda: self.prepare([file], ANNA, sent_from='')),
                           ('message_id_invalid', lambda: self.prepare([file], ANNA, message_id='no id')),
                           ('file_not_found', lambda: self.prepare([], ANNA))):
            self.assertEqual(self.code(call), code)
        self.assertEqual(base.TABLES[mails.SENDING], {})
        self.prepare([file], ANNA)
        self.assertEqual(self.code(self.prepare, [file], ANNA), 'rate_limited')

    def test_a_sensitive_file_asks_each_of_them_for_a_code_also_in_bcc(self):
        self.settings(sensitive_words='payslip')
        file = mail_files.start('Payslip.pdf', len(PDF), self.request())['file']
        self.piece(file, 0, PDF)
        self.assertTrue(mail_files.finish(file, hashlib.sha256(PDF).hexdigest())['needs_code'])
        found = self.prepare([file], [ANNA, OTHER], bcc=[BEN])
        for person in (ANNA, BEN):
            self.assertEqual(self.opened(self.token(self.hand_over(found, [person])))['code'], 'code_needed')
        self.assertEqual(sorted((r['recipient_email'] or '', r['needs_code']) for r in base.TABLES[rules.DOCTYPE].values()),
                         [('', 0), (ANNA, 1), (BEN, 1)], 'our own people are signed in')

    def test_twenty_mails_in_a_row_and_two_at_once(self):
        file = self.upload()
        everyone = [f'person{n}@customer.example' for n in range(20)]
        one = self.prepare([file], everyone)
        first = self.message_id
        two = self.prepare([file], everyone[:1])
        tokens = {self.token(self.hand_over(one, [person], message_id=first)) for person in everyone}
        self.assertEqual((len(tokens), set(self.states(one))), (20, {'sent'}))
        self.assertEqual(self.states(two), ['open'])
        self.assertNotIn(self.token(self.hand_over(two, everyone[:1])), tokens)


class Later(Mails):
    def test_a_mail_that_is_sent_later_can_be_taken_back_until_then(self):
        hold = 5 * 86400
        found = self.prepare([self.upload()], [ANNA, OTHER], hold_for=str(hold))
        self.assertEqual(found['hold_seconds'], hold)
        for people in ([ANNA], [OTHER]):
            self.hand_over(found, people)
        ends = [row['ends_utc'] - times.utc_now() for row in base.TABLES[rules.DOCTYPE].values() if not row.get('inside_only')]
        self.assertGreater(ends[0], timedelta(days=service.settings()['link_days'] + 4), "the link's days begin when the mail leaves")
        self.later(days=3)
        mail_sending.every_minute()
        said = mail_files.sending(found['reference'])
        self.assertEqual((said['state'], said['can_withdraw']), ('open', True), 'nobody calls it sent before it is')
        self.assertAlmostEqual(said['hold_left'], 2 * 86400, delta=60)
        self.assertEqual(mail_files.outcome(found['reference'], 'not_sent'), {'code': 'done'})
        self.assertEqual({row['state'] for row in base.TABLES[rules.DOCTYPE].values()}, {rules.REVOKED})
        self.assertEqual(self.alerts, [])

    def test_and_not_after_it_left(self):
        found = self.prepare([self.upload()], [ANNA], hold_for=86400)
        self.hand_over(found, [ANNA])
        self.later(days=1, seconds=61)
        self.assertEqual(self.code(mail_files.outcome, found['reference'], 'not_sent'), 'already_sent')
        self.assertEqual(mail_files.sending(found['reference'])['hold_left'], 0)

    def test_it_is_taken_back_also_when_the_app_said_partly_before(self):
        found = self.prepare([self.upload()], [ANNA, BEN], hold_for=86400)
        self.hand_over(found, [ANNA])
        mail_files.outcome(found['reference'], 'partly', [BEN])
        self.later(hours=2)
        mail_files.outcome(found['reference'], 'not_sent')
        self.assertEqual({row['state'] for row in base.TABLES[rules.DOCTYPE].values()}, {rules.REVOKED})
        self.later(days=2)
        self.assertEqual(mail_files.outcome(found['reference'], 'sent'), {'code': 'done'})
        self.assertEqual({row['state'] for row in base.TABLES[rules.DOCTYPE].values()}, {rules.REVOKED}, 'and stays so')

    def test_somebody_who_was_missed_is_told_soon(self):
        found = self.prepare([self.upload()], [ANNA, BEN], hold_for=5 * 86400)
        self.hand_over(found, [ANNA])
        self.later(minutes=8)
        mail_sending.every_minute()
        self.assertEqual([more['reason'] for *_, more in self.alerts], ['mail_unfinished'] * 2)

    def test_the_time_has_limits(self):
        file = self.upload()
        for hold in ('-5', '1.5', 'soon', 31 * 86400, '9' * 30):
            self.assertEqual(self.code(self.prepare, [file], ANNA, hold_for=hold), 'send_later_invalid', hold)
        self.assertEqual(self.prepare([file], ANNA, hold_for='1')['hold_seconds'], 30, 'never less than the short hold')


class Breaks(Mails):
    """The app, the network or the mail server stops somewhere."""

    def test_the_app_stops_after_each_step(self):
        file, people = self.upload(), [ANNA, BEN]
        for done in range(3):                   # so many hand-overs before it stopped
            with self.subTest(done=done):
                rid = self.request()
                found = self.prepare([file], people, request_id=rid)
                for person in people[:done]:
                    self.hand_over(found, [person])
                same = self.prepare([file], people, request_id=rid, message_id=self.message_id)
                self.assertEqual(same['reference'], found['reference'])
                said = mail_files.sending(found['reference'])
                self.assertEqual([one['state'] for one in said['hand_overs']], ['sent'] * done + ['open'] * (2 - done))
                self.assertTrue(said['can_withdraw'])
                for person in people[done:]:
                    self.hand_over(found, [person])
                self.assertEqual(mail_files.outcome(found['reference'], 'sent'), {'code': 'done'})
                self.assertEqual(mail_files.outcome(found['reference'], 'sent'), {'code': 'done'}, 'its answer was lost')
                self.assertEqual(mail_files.sending(found['reference'])['state'], 'ended')
                self.assertEqual(self.ask(found, [ANNA])['code'], 'reference_ended')
                self.later(minutes=1)

    def test_taken_back_within_the_hold_and_not_after_it(self):
        file = self.upload()
        found = self.prepare([file], [ANNA, BEN])
        token = self.token(self.hand_over(found, [ANNA]))
        mail_files.outcome(found['reference'], 'not_sent')
        self.assertEqual(self.opened(token)['code'], 'link_revoked')
        self.assertEqual(self.ask(found, [BEN])['code'], 'reference_ended')
        found = self.prepare([file], [ANNA, BEN])
        token = self.token(self.hand_over(found, [ANNA]))
        self.later(seconds=31)
        self.assertFalse(mail_files.sending(found['reference'])['can_withdraw'])
        self.later(seconds=60)
        self.assertEqual(self.code(mail_files.outcome, found['reference'], 'not_sent'), 'already_sent')
        self.assertEqual(self.opened(token), PDF, 'no link is taken from somebody who may have the mail')
        self.hand_over(found, [BEN])            # only forward
        mail_files.outcome(found['reference'], 'sent')

    def test_the_connection_broke_and_the_mail_did_not_leave(self):
        found = self.prepare([self.upload()], [ANNA, BEN])
        token = self.token(self.ask(found, [ANNA]))
        self.assertEqual(self.states(found), ['waiting', 'open'])
        self.later(seconds=149)
        self.assertEqual(self.states(found), ['waiting', 'open'])
        self.later(seconds=2)
        self.assertEqual(self.states(found), ['not_sent', 'open'])
        self.assertEqual(self.opened(token)['code'], 'link_revoked', 'first the link, then the word')
        self.assertEqual(self.ask(found, [ANNA])['code'], 'reference_ended')
        self.assertEqual(mail_files.outcome(found['reference'], 'not_sent'), {'code': 'done'})

    def test_partly_only_ends_what_nobody_has(self):
        found = self.prepare([self.upload()], [ANNA, BEN, OTHER])
        token = self.token(self.hand_over(found, [ANNA]))
        self.ask(found, [BEN])
        mail_files.outcome(found['reference'], 'partly', [BEN, OTHER])
        self.assertEqual(self.states(found), ['sent', 'waiting', 'not_sent'])
        self.assertEqual(self.opened(token), PDF)
        self.later(minutes=3)
        mail_sending.every_minute()             # also with the app closed
        self.assertEqual([row['state'] for row in base.TABLES[mails.HAND_OVER].values()], ['Sent', 'Not sent', 'Not sent'])
        self.assertEqual([row['settled'] for row in base.TABLES[mails.SENDING].values()], [1])

    def test_one_alert_when_only_some_have_it(self):
        file = self.upload()
        some, message = self.prepare([file], [ANNA, BEN]), self.message_id
        self.hand_over(some, [ANNA])
        everybody = self.prepare([file], [OTHER])
        self.hand_over(everybody, [OTHER])
        self.prepare([file], [BEN])             # nobody was handed this one
        for _ in range(5):
            self.later(minutes=1)
            mail_sending.every_minute()
        self.assertEqual(self.alerts, [])
        self.later(minutes=1)
        for _ in range(3):
            mail_sending.every_minute()
        self.assertEqual([(users, kind) for users, kind, *_ in self.alerts], [((ME,), 'work'), ((ME,), 'inform')])
        self.assertNotIn('Offer', str(self.alerts))
        self.assertNotIn(ANNA, str(self.alerts))
        self.assertEqual(mail_files.sending(everybody['reference'])['state'], 'ended', 'all have it: the app had only not said so')
        self.hand_over(some, [BEN], message_id=message)
        mail_files.outcome(some['reference'], 'sent')
        self.assertEqual(self.closed, [self.alerts[0][2]])

    def test_a_reference_ends_by_itself(self):
        found = self.prepare([self.upload()], [ANNA, BEN])
        token = self.token(self.hand_over(found, [ANNA]))
        self.later(hours=73)
        mail_sending.every_minute()
        mail_sending.sweep()
        self.assertEqual(mail_files.sending(found['reference'])['state'], 'ended')
        self.assertEqual(self.states(found), ['sent', 'not_sent'])
        self.assertEqual(self.opened(token), PDF)


class InTheMail(Mails):
    """With the real filter: what each recipient's mail holds."""

    def setUp(self):
        super().setUp()
        self.filter = mail_filter.Filter({'line': 'x-' + 'ab' * 16}, self)
        self.filter.settings = mail_filter.Filter.form({'switches': dict.fromkeys(('take_files', 'put_links', 'refuse_files', 'check_inside_links'), True),
                                                        'domains': ['example.com'], 'picture_kb': 1})
        said = mock.patch.object(mail_filter, 'say', lambda *a: None)
        said.start()
        self.addCleanup(said.stop)

    def good(self, call, question, timeout):
        self.assertEqual(call, 'mail_server.lines')
        user, fake.session.user = fake.session.user, 'Guest'
        try:
            answer = json.loads(json.dumps(mail_server._lines(json.loads(json.dumps(question)))))
        finally:
            fake.session.user = user
        if not answer['ok']:
            raise (mail_filter.Later if answer['retry'] else mail_filter.Refused)(answer['code'])
        return answer

    def through(self, found, people, text='Hello', page='<p>Hello</p>', headers=(), attach=()):
        built = EmailMessage()
        built['From'], built['To'], built['Message-ID'] = ME, ANNA, f'<{self.message_id}>'
        for name, value in ((found['header'], found['reference']), *headers) if found else headers:
            built[name] = value
        built.set_content(text + ('\n\n' + found['text'] if found else ''))
        built.add_alternative(page + (found['html'] if found else ''), subtype='html')
        for name, content in attach:
            built.add_attachment(content, maintype='application', subtype='pdf', filename=name)
        head, body = re.sub(rb'\r?\n', b'\r\n', built.as_bytes()).split(b'\r\n\r\n', 1)
        mail = mail_filter.Mail()
        mail.headers = [(k, v.lstrip(b' ')) for k, _, v in (h.partition(b':') for h in re.split(rb'\r\n(?![ \t])', head))]
        mail.sender, mail.recipients = ME, list(people)
        mail.add(body)
        self.addCleanup(mail.close)
        answer = self.filter.decide(mail, ME)
        body = b''.join(data for kind, data in answer if kind == b'b')
        if not body:
            return answer[-1], ''
        fields = {k.lower(): v for k, v in mail.headers}
        for kind, data in answer:
            if kind in b'mh' and kind != b'b':
                name, value = (data[4:] if kind == b'm' else data).split(b'\0')[:2]
                fields[name.lower()] = value
        whole = email.message_from_bytes(b''.join(k + b': ' + v + b'\r\n' for k, v in fields.items()) + b'\r\n' + body,
                                         policy=email.policy.default)
        return answer[-1], '\n'.join(part.get_content() for part in whole.walk() if part.get_content_maintype() == 'text')

    def test_each_gets_their_own_link_and_the_block_goes(self):
        found = self.prepare([self.upload('Offer & "plan" <1>.pdf')], [ANNA, BEN, OTHER])
        seen = []
        for people in ([ANNA], [BEN], [OTHER]):
            (said, _), body = self.through(found, people)
            self.assertEqual(said, b'c')
            self.assertNotIn('data-mail-file', body)
            self.assertIn('Hello', body)
            seen.append(tuple(set(re.findall(r'(?:#|id=)([\w-]{43})', body))))
        self.assertEqual([len(s) for s in seen], [1, 1, 1])
        self.assertEqual(len(set(seen)), 3)
        self.assertEqual(self.opened(seen[0][0]), PDF)

    def test_a_file_somebody_forwards_opens_for_the_outsider_too(self):
        first = self.prepare([self.upload()], [OTHER])
        ident = re.search(r'id=([\w-]{43})', self.hand_over(first, [OTHER])['replace']['text']['put']).group(1)
        address = kept_files.address(ident)
        found = self.prepare([], [ANNA, OTHER], inside_links=[address])
        self.assertEqual((found['text'], found['html']), ('', ''))
        page, checked = f'<p><a href="{address}">Offer.pdf</a></p>', [('X-Cloud-Inside-Links', 'checked')]
        (said, _), body = self.through(found, [ANNA], text=address, page=page, headers=checked)
        self.assertEqual((said, ident in body), (b'c', False))
        self.assertEqual(self.opened(re.search(r'#([\w-]{43})', body).group(1)), PDF)
        (said, _), body = self.through(found, [OTHER], text=address, page=page, headers=checked)
        self.assertEqual((said, body), (b'c', ''), 'ours keep the address that opens for them')
        self.assertNotIn(ident, json.dumps(base.TABLES, default=str), 'an address stands nowhere')
        self.assertEqual(self.code(self.prepare, [], [ANNA], inside_links=['https://erp.example.com/received-file?id=' + 'z' * 43]),
                         'file_not_found')

    def test_a_file_that_came_by_mail_is_sent_on_from_one_copy(self):
        ident, path = 'k' * 43, os.path.join(self.folder, 'kept.file')
        Path(path).write_bytes(PDF)
        row = {'name': 'KEPT-0001', 'file_name': 'Plan.pdf', 'size': len(PDF), 'sha256': hashlib.sha256(PDF).hexdigest(), 'in_archive': 0}
        said = [(row, None)]
        address = kept_files.address(ident)
        with mock.patch.object(kept_files, 'find', lambda i, user: said[0] if i == ident else (None, 'file_not_found')), \
                mock.patch.object(kept_files, 'path', lambda name: path):
            for _ in range(2):
                found = self.prepare([], [ANNA, OTHER], inside_links=[address])
                answer = self.ask(found, [ANNA])
                self.assertEqual([s['find'] for s in answer['swap']], [address])
                self.assertEqual(self.opened(answer['swap'][0]['put'].partition('#')[2]), PDF)
                self.assertEqual(self.ask(found, [OTHER])['swap'], [])
            self.assertEqual(len(self.drive_paths()), 1, 'copied once')
            self.assertTrue(os.path.exists(path), 'the kept file stays')
            self.prepare([], [OTHER], inside_links=[address])
            for problem, code in (((dict(row, in_archive=1), None), 'in_archive'), ((None, 'not_recipient'), 'no_access'),
                                  ((None, 'file_not_found'), 'file_not_found')):
                said[0] = problem
                self.assertEqual(self.code(self.prepare, [], [ANNA], inside_links=[address]), code)

    def test_a_full_copy_only_as_its_record_says(self):
        sha = hashlib.sha256(PDF).hexdigest()
        self.message_id = 'full@example.com'
        name = 'FULL-0001'
        base.TABLES[mail_rules.FULL_COPY][name] = {'name': name, 'sent_by': ME, 'sent_at': base.NOW[0], 'recipients': f'{ANNA}\n{OTHER}',
                                                   'files': f'Offer.pdf\t{len(PDF)}\t{sha}'}
        full = [('X-Cloud-Full-Copy', name)]
        for people, content, code in (([ANNA], PDF, b'c'), ([BEN], PDF, b'y'), ([ANNA], b'%PDF another', b'y')):
            self.assertEqual(self.through(None, people, headers=full, attach=[('Offer.pdf', content)])[0][0], code)
        self.assertEqual(self.through(None, [ANNA], attach=[('Offer.pdf', PDF)])[0][0], b'y')
        self.later(hours=73)
        self.assertEqual(self.through(None, [ANNA], headers=full, attach=[('Offer.pdf', PDF)])[0][0], b'y')


if __name__ == '__main__':
    unittest.main()
