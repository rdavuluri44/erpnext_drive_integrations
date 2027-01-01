"""The ERP's side of files in mails (P17): `file_links/mail_calls.py`, `mail_arrivals.py` and `mail_queued.py`, on the small
Frappe, the virus scanner and the site folder of `test_file_requests`, asked by the real filter with real signatures.

These checks fail if anybody but our mail server is listened to; if a file is kept unscanned or a virus passes; if a
file is lost between the mail and the store; if a link opens for a guest, a customer or a blocked person; if a file goes
before the last mail with its link; if the administrators are not told that mails wait; or if a mail that left counts as not
sent, or the other way round.
"""
import base64
import hashlib
import hmac
import json
import re
import sys
import time
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / 'integrations/mail/filter'))
import test_file_requests as requests  # noqa: E402  (as a module, so its tests run once, there)

import mail_filter  # noqa: E402
from erpnext_drive_integrations.file_links import file_rule, rule_table  # noqa: E402
from erpnext_drive_integrations.custom_hr import app_start, mail_reach  # noqa: E402
from erpnext_drive_integrations.file_links import (file_requests, inside_mail, intake, kept_files, mail_archive, mail_arrivals, mail_boxes, mail_calls,  # noqa: E402
                                                   mail_queued, request_rules as asks, rules)

base, fake = requests.base, requests.fake
KEY, MAIL_SERVER = 'K' * 48, '198.51.100.7'
RAVI, PRIYA, BLIND = requests.OURS
VENDOR, CLIENT = 'vendor@supplier.example', 'client@outside.example'
PDF = b'%PDF-1.7 plan'
APP = ROOT / 'erpnext_drive_integrations'


def setUpModule():
    global _types
    _types = requests.TYPES
    requests.setUpModule()
    requests.TYPES = (*_types, mail_queued.DOCTYPE, inside_mail.COUNT)


def tearDownModule():
    requests.TYPES = _types
    requests.tearDownModule()


Boxes = requests.Boxes


class Http:
    """A call as it reaches the ERP; `Erp.good` of the filter is the real one, from the signature to the answer."""

    def __init__(self, address=MAIL_SERVER, key=KEY, shift=0):
        self.address, self.key, self.shift, self.status = address, key, shift, 200

    def call(self, method, body, signature=None):
        module, name = method.split('.')[-2:]
        run = getattr({'mail_arrivals': mail_arrivals, 'mail_queued': mail_queued, 'mail_archive': mail_archive, 'inside_mail': inside_mail}[module], name)
        signature = signature or base64.b64encode(hmac.new(self.key.encode(), body, hashlib.sha256).digest()).decode()
        fake.local.request_ip = self.address
        fake.local.response = {}
        with mock.patch.object(fake, 'request', types.SimpleNamespace(get_data=lambda cache=True: body), create=True), \
                mock.patch.object(fake, 'get_request_header', lambda name, default=None: signature, create=True), \
                mock.patch.object(kept_files, 'event', _event):
            answer = run()
        self.status = fake.local.response.get('http_status_code', 200)
        return answer

    def good(self, call, question, timeout):
        body = json.dumps(dict(question, v=1, at=int(time.time()) + self.shift)).encode()
        found = self.call(call, body)
        if self.status != 200:
            raise mail_filter.Later(str(self.status))
        return mail_filter.Erp.told(found, call)


def _event(request, kind, outcome='ok', by=None, **more):
    """The trail without the visitor's browser, which these calls have not."""
    kept_files.write(fake.get_doc(dict({'doctype': asks.EVENT, 'request': request, 'kind': kind, 'at': base.NOW[0],
                                        'outcome': outcome, 'by': by}, **more)))


class Case(unittest.TestCase):
    def tell_admins(self, key, is_open, title, severity='warning', detail=''):
        self.told.append((key, bool(is_open)))
        self.details[key] = detail

    def setUp(self):
        self.addCleanup(requests.setup(feature=False).stop)
        base.TABLES[mail_queued.DOCTYPE] = {}
        path = Path(requests.site) / 'mail-files.key'
        path.write_text(KEY)
        fake.conf['cloud_mail_files'] = {'signature_key_file': str(path), 'networks': [MAIL_SERVER + '/32']}
        self.addCleanup(fake.conf.pop, 'cloud_mail_files', None)
        self.settings = base.TABLES[rules.SETTINGS_DOCTYPE][rules.SETTINGS_DOCTYPE]
        self.settings.update(mail_take_files=1)
        self.http = Http()
        self.filter = mail_filter.Filter({'line': 'x-' + 'ab' * 16}, self.http)
        said = mock.patch.object(mail_filter, 'say', lambda *a: None)
        said.start()
        self.addCleanup(said.stop)
        self.boxes = requests.mail_server(self)
        self.boxes.add('hr@example.com', kind='Group')
        self.told, self.details = [], {}
        tell = mock.patch.object(intake, 'tell_admins', self.tell_admins)
        tell.start()
        self.addCleanup(tell.stop)
        self.assertTrue(self.filter.beat())

    def arrive(self, files=(('Plan.pdf', PDF),), to=(RAVI, BLIND), text='Here it is.', sender=VENDOR):
        raw = requests.raw_mail(sender=sender, files=files, text=text).replace(b'\r\n', b'\n').replace(b'\n', b'\r\n')
        mail = mail_filter.Mail()
        head, body = raw.split(b'\r\n\r\n', 1)
        mail.headers = [(k, v.lstrip(b' ')) for k, _, v in (h.partition(b':') for h in re.split(rb'\r\n(?![ \t])', head))]
        mail.sender, mail.recipients = sender, list(to)
        mail.add(body)
        self.addCleanup(mail.close)
        answer = self.filter.decide(mail, '')
        text = b''.join(data for _, data in answer).decode()
        return answer[-1], re.findall(r'/received-file\?id=([A-Za-z0-9_-]{43})"', text)

    def kept(self):
        return list(base.TABLES[asks.KEPT].values())


class Arrivals(Case):
    def test_a_clean_file_is_kept_and_the_mail_gets_its_link(self):
        (code, _), links = self.arrive()
        self.assertEqual((code, len(links)), (b'c', 1))
        mail, = base.TABLES[asks.DOCTYPE].values()
        self.assertEqual((mail['state'], mail['sender'], mail['recipients'].split()), (asks.ARRIVED, VENDOR, [RAVI, BLIND]))
        self.assertFalse(mail.get('subject'))
        row, stream = kept_files.open_file(links[0], RAVI)
        with stream:
            self.assertEqual((row.get('file_name'), stream.read()), ('Plan.pdf', PDF))
        self.assertIn('Opened', requests.kinds())
        self.assertNotIn(links[0], json.dumps(base.TABLES, default=str), 'only its digest is kept')
        self.assertFalse([n for n in requests.stored() if n.endswith('.mail')], 'nothing half is left')

    def test_who_opens_it_is_asked_at_every_opening(self):
        """Who has which mailbox: `test_mail_files_boxes.py`."""
        _, (link,) = self.arrive()
        for user, code in ((RAVI, None), (BLIND, None), (PRIYA, 'not_recipient'), ('Guest', 'not_company'), (requests.CUSTOMER, 'not_company')):
            self.assertEqual(kept_files.find(link, user)[1], code, user)
        base.TABLES['User'][RAVI]['enabled'] = 0
        self.assertEqual(kept_files.find(link, RAVI)[1], 'not_company', 'a blocked person, at once')
        base.TABLES['User'][RAVI]['enabled'] = 1
        fake.conf.pop('cloud_mail_files')
        self.assertFalse(kept_files.openable())

    def test_a_virus_refuses_the_mail_and_a_program_stays_in_it_where_the_table_allows_it(self):
        self.table(program_mail='Allowed')
        (code, said), links = self.arrive((('Plan.pdf', PDF), ('bad.pdf', b'%PDF VIRUS')))
        self.assertEqual((code, said, links, self.kept()), (b'y', b'554 5.7.1 infected\0', [], []))
        (code, _), links = self.arrive((('Plan.pdf', PDF), ('tool.exe', b'MZ..')))
        self.assertEqual((code, len(links), [r['file_name'] for r in self.kept()]), (b'c', 1, ['Plan.pdf']))
        (code, _), links = self.arrive((('tool.exe', b'MZ..'),))
        self.assertEqual((code, links), (b'c', []))

    def test_without_the_scanner_the_mail_waits_and_nothing_is_kept(self):
        requests.scanner.silent = True
        (code, said), _ = self.arrive()
        self.assertEqual((code, said[:3], self.kept(), requests.stored()), (b'y', b'451', [], []))
        requests.scanner.silent = False
        self.assertEqual(self.arrive()[0][0], b'c')

    def test_the_same_file_twice_in_a_mail_is_kept_once(self):
        _, links = self.arrive((('a.pdf', PDF), ('b.pdf', PDF)))
        self.assertEqual((len(links), len(set(links)), len(self.kept())), (2, 1, 1))

    def test_a_file_in_pieces(self):
        with mock.patch.object(mail_filter, 'PART_BYTES', 5):
            _, (link,) = self.arrive()
        with kept_files.open_file(link, RAVI)[1] as stream:
            self.assertEqual(stream.read(), PDF)
        good = {'upload': 'a' * 32, 'number': 0, 'start': 0, 'data': base64.b64encode(b'abc').decode()}
        self.http.good('mail_arrivals.part', good, 5)
        for wrong in (good, dict(good, start=2), dict(good, upload='../x'), dict(good, number=60), dict(good, start=3, data='*'),
                      dict(good, start=3, data='')):
            with self.assertRaises(mail_filter.Later, msg=wrong):
                self.http.good('mail_arrivals.part', wrong, 5)
        with self.assertRaises(mail_filter.Later):
            self.http.good('mail_arrivals.finish', {'upload': 'a' * 32, 'files': [
                {'number': 0, 'name': 'a.pdf', 'size': 3, 'sha256': 'other'}], 'recipients': []}, 5)
        self.assertEqual(len(self.kept()), 1)

    def test_nobody_else_is_listened_to(self):
        body = json.dumps({'v': 1, 'at': int(time.time())}).encode()
        for http in (Http(address='203.0.113.9'), Http(key='X' * 48), Http(shift=-400), Http(shift=400), Http(address='')):
            with self.assertRaisesRegex(mail_filter.Later, '403'):
                http.good('mail_arrivals.beat', {}, 5)
        for signature in ('', 'abc', None):
            http = Http(key='')
            http.call('mail_arrivals.beat', body, signature)
            self.assertEqual(http.status, 403)
        with open(fake.conf['cloud_mail_files']['signature_key_file'], 'w') as short:
            short.write('short')
        with self.assertRaisesRegex(mail_filter.Later, '403'):
            Http(key='short').good('mail_arrivals.beat', {}, 5)

    def test_a_file_stays_as_long_as_the_last_mail_with_its_link(self):
        _, (link,) = self.arrive()
        next(iter(base.TABLES[asks.DOCTYPE].values()))['archived'] = 1
        start = base.NOW[0]
        self.addCleanup(base.NOW.__setitem__, 0, start)
        base.NOW[0] = start + timedelta(days=300)
        self.filter.remember({'links': [hashlib.sha256(link.encode()).hexdigest(), '0' * 64], 'recipients': [PRIYA]})
        self.assertTrue(self.filter.beat())
        for days, there in ((364, 1), (366, 1), (664, 1), (667, 0)):
            kept_files.forget_old(365, start + timedelta(days=days))
            self.assertEqual(len(self.kept()), there, days)
        self.assertEqual((base.TABLES[asks.DOCTYPE], requests.stored()), ({}, []))

    def test_the_switches_come_from_the_settings_each_alone_and_off_at_first(self):
        self.settings.pop('mail_take_files')
        self.filter.beat()
        self.assertEqual(self.filter.settings['switches'], dict.fromkeys(mail_filter.SWITCHES, False))
        self.assertEqual(self.filter.settings['refused'], sorted(file_rule.DEFAULT))
        for name, key in mail_arrivals.SWITCHES.items():
            self.settings.update({key: 1})
            self.filter.beat()
            self.assertEqual([n for n, on in self.filter.settings['switches'].items() if on], [name])
            self.settings[key] = 0
        self.settings.update(mail_refuse_files=1, company_mail_domains='')
        self.filter.beat()
        self.assertFalse(self.filter.settings['switches']['refuse_files'], 'nobody could tell who is outside')
        self.settings.update(mail_refuse_files_inside=1, mail_may_attach='Scanner\n' + PRIYA)
        self.filter.beat()
        self.assertFalse(self.filter.settings['switches']['refuse_files_inside'])
        self.assertEqual(self.filter.settings['may_attach'], {'scanner', PRIYA})

    def test_the_administrators_hear_of_a_silent_filter_and_of_its_return(self):
        for seconds, silent in ((0, False), (170, False), (200, True)):
            with mock.patch.object(mail_arrivals.time, 'time', lambda now=time.time() + seconds: now):
                mail_arrivals.watch()
            self.assertEqual([t for t in self.told if t[0] == 'mail-files-filter'][-1], ('mail-files-filter', silent), seconds)
        self.settings['mail_take_files'] = 0
        with mock.patch.object(mail_arrivals.time, 'time', lambda now=time.time() + 200: now):
            mail_arrivals.watch()
        self.assertEqual([t for t in self.told if t[0] == 'mail-files-filter'][-1], ('mail-files-filter', True), 'also when every switch is off')

    def test_the_administrators_hear_that_mails_passed_unread_until_a_day_without_one(self):
        def told(seconds=0):
            with mock.patch.object(mail_arrivals.time, 'time', lambda now=time.time() + seconds: now):
                mail_arrivals.watch()
            return [is_open for key, is_open in self.told if key == 'mail-files-unread'][-1]
        self.assertFalse(told())
        for counts in (None, [], {'left_whole': 3, 'left_unread': 0}, {'left_slow': 'x'}):
            self.http.good('mail_arrivals.beat', {'counts': counts}, 5)
            self.assertFalse(told(), counts)
        for kind in ('left_unread', 'left_slow', 'left_busy', 'left_error', 'left_large', 'left_partly'):
            mail_arrivals.frappe.cache.delete_value(mail_arrivals.UNREAD)
            self.assertFalse(told())
            self.filter.count(kind)
            self.assertTrue(self.filter.beat())
            self.assertEqual((told(), told(23 * 3600), told(25 * 3600)), (True, True, False), kind)

    def test_an_error_leaves_no_value_behind(self):
        logged = []
        with mock.patch.object(fake, 'log_error', lambda *a, **k: logged.append(str((a, k)))), \
                mock.patch.object(kept_files, 'keep', side_effect=RuntimeError('Plan.pdf ' + RAVI)):
            self.assertEqual(self.arrive()[0][1][:3], b'451')
        self.assertTrue(logged)
        self.assertNotIn(RAVI, ' '.join(logged))
        self.assertEqual(requests.stored(), [])

    def test_the_error_log_gets_nothing_of_the_call(self):
        """Frappe's log_error stores `frappe.form_dict` as the entry's metadata, and the traceback when the message is empty."""
        rows = []

        def log_error(title=None, message=None, **_):
            rows.append({'metadata': json.dumps(dict(fake.local.form_dict)), 'error': message})
        call = {'v': 1, 'at': int(time.time()), 'files': [{'name': 'Plan.pdf'}], 'from': VENDOR, 'data': 'QUJD'}
        fake.cache.store = {k: v for k, v in fake.cache.store.items() if not str(k).startswith('mail-files-logged')}
        with mock.patch.object(fake, 'log_error', log_error), mock.patch.object(fake.local, 'form_dict', dict(call), create=True):
            self.http.call('mail_arrivals.finish', json.dumps(call).encode())
            self.assertEqual(dict(fake.local.form_dict), {})
            mail_calls.log('a text without an error')
        self.assertEqual(len(rows), 2)
        for row in rows:
            self.assertEqual(row['metadata'], '{}')
            self.assertTrue(row['error'])
            self.assertNotIn('Plan', row['error'])

    def test_an_hour_has_a_limit_and_mails_then_keep_their_files(self):
        with mock.patch.object(mail_arrivals, 'CALL_LEAST', 1 << 29):
            said = [len(self.arrive((('a.pdf', PDF),))[1]) for _ in range(3)]
            self.settings['mail_files_gb_hour'] = 1
            fake.cache.store = {k: v for k, v in fake.cache.store.items() if not str(k).startswith('mail-files-hour')}
            said += [len(self.arrive((('a.pdf', PDF),))[1]) for _ in range(3)]
        self.assertEqual(said, [1, 1, 1, 1, 1, 0])

    def test_one_note_that_fails_stops_neither_the_others_nor_the_switches(self):
        done, real = [], mail_arrivals._carried

        def carried(digest, row):
            done.append(digest)
            if digest == 'bad':
                raise RuntimeError
            return real(digest, row)
        for digest in ('bad', '0' * 64):
            self.filter.remember({'links': [digest], 'recipients': [PRIYA]})
        with mock.patch.object(mail_arrivals, '_carried', carried):
            self.assertFalse(self.filter.beat())
        self.assertEqual((done, self.filter.carried.qsize(), self.filter.settings['switches']['take_files']), (['bad', '0' * 64], 1, True))

    NO = b"554 5.7.1 Programs can't be sent to us by email.\0"

    def table(self, **values):
        patch = mock.patch.object(rule_table, 'settings', lambda stored=None: {**rule_table.FIELDS, 'more_programs': '', **values})
        patch.start()
        self.addCleanup(patch.stop)
        self.filter.beat()

    def test_a_program_is_refused_with_one_sentence_unless_the_table_allows_it(self):
        for files in ((('Plan.pdf', PDF), ('tool.exe', b'MZ..')), (('Setup.zip', requests.Files.zipped('Plan.pdf', 'setup.msi')),)):
            (code, said), links = self.arrive(files)
            self.assertEqual((code, said, links, self.kept()), (b'y', self.NO, [], []))
        self.assertEqual((self.filter.counts['refused'], self.filter.counts['refused_program_exe'], self.filter.counts['refused_program_msi']), (2, 1, 1))
        self.table(program_mail='Allowed')
        (code, _), links = self.arrive((('Plan.pdf', PDF), ('tool.exe', b'MZ..')))
        self.assertEqual((code, len(links)), (b'c', 1), 'the table says so')

    def test_a_locked_file_is_refused_and_the_erp_finds_it_too(self):
        locked = bytearray(requests.Files.zipped('Plan.pdf'))
        locked[locked.index(b'PK\1\2') + 8] |= 1
        said = b'554 5.7.1 Locked files are not allowed. Unlock it and attach it again.\0'
        self.assertEqual(self.arrive((('Plan.pdf', PDF), ('a.zip', bytes(locked))))[0][1], said)
        with mock.patch.object(mail_filter.file_rule, 'DEFAULT', frozenset()), mock.patch.object(mail_filter.Filter, 'rule', lambda _: {'refused': [], 'more': []}):
            self.assertEqual(self.arrive((('a.zip', bytes(locked)),))[0][1], said)
        self.assertEqual(self.arrive((('a.pdf', b'%PDF-1.7 <</Encrypt 5 0 R>>'),))[0][0], b'c')

    def test_a_file_the_erp_cannot_check_is_scanned_first_and_then_stays_in_its_mail(self):
        with mock.patch.object(mail_filter.Filter, 'rule', lambda _: {'refused': [], 'more': []}), \
                mock.patch.object(rule_table, 'look', side_effect=file_rule.Unchecked('marks')):
            (code, _), links = self.arrive((('a.7z', b'made up'),))
            self.assertEqual((code, links, self.kept()), (b'c', [], []))
            self.assertEqual(self.arrive((('a.7z', b'a VIRUS'),))[0][1], b'554 5.7.1 infected\0')
            with mock.patch.object(requests.scanner, 'silent', True):
                self.assertEqual(self.arrive((('a.7z', b'made up'),))[0][1], b'451 4.3.0 later\0')

    def test_what_is_no_program_stays_in_the_mail(self):
        files = (('a.docm', b'x'), ('a.rar', b'Rar!\x1a\x07'), ('page.html', b'<p>'), ('notes.txt', b'#!/bin/sh is how it begins'), ('disk.iso', b'x'))
        (code, _), links = self.arrive(files)
        self.assertEqual((code, len(links)), (b'c', 0))

    def test_a_virus_has_its_own_answer_first_and_a_silent_scanner_holds_no_program_back(self):
        for files in ((('tool.exe', b'MZ..'), ('b.pdf', b'VIRUS')), (('tool.exe', b'a VIRUS'),)):
            self.assertEqual(self.arrive(files)[0][1], b'554 5.7.1 infected\0')
        with mock.patch.object(requests.scanner, 'silent', True):
            self.assertEqual(self.arrive((('tool.exe', b'MZ..'),))[0][1], self.NO)
            self.assertEqual(self.arrive((('a.pdf', PDF),))[0][1], b'451 4.3.0 later\0', 'a file to keep waits as before')
            self.settings['mail_take_files'] = 0
            self.filter.beat()
            self.assertEqual(self.arrive((('a.pdf', PDF),))[0][0], b'c')

    def test_a_mail_that_stays_whole_is_looked_at_and_nothing_of_it_is_kept(self):
        def signed(name):
            return (f'From: {VENDOR}\r\nTo: {RAVI}\r\nMessage-ID: <s@supplier.example>\r\nMIME-Version: 1.0\r\nContent-Type: multipart/signed; boundary=q'
                    f'\r\n\r\n--q\r\nContent-Type: application/x-y; name={name}\r\n\r\nABC\r\n--q--\r\n').encode()
        with mock.patch.object(requests, 'raw_mail', lambda **_: signed('tool.bat')):
            self.assertEqual(self.arrive()[0][1], self.NO)
        with mock.patch.object(requests, 'raw_mail', lambda **_: signed('plan.pdf')):
            self.assertEqual((self.arrive()[0][0], self.kept()), (b'c', []))

    def test_it_works_by_itself_and_then_no_file_leaves_its_mail(self):
        self.settings.update(mail_take_files=0)
        self.assertTrue(self.filter.beat())
        self.assertEqual(self.arrive((('Plan.pdf', PDF), ('tool.exe', b'MZ..')))[0][1], self.NO)
        (code, _), links = self.arrive((('Plan.pdf', PDF), ('a.docm', b'x')))
        self.assertEqual((code, links, self.kept()), (b'c', [], []))

    def test_a_second_name_counts(self):
        mail = (f'From: {VENDOR}\r\nTo: {RAVI}\r\nMessage-ID: <n@supplier.example>\r\nMIME-Version: 1.0\r\nContent-Type: multipart/mixed; boundary=q\r\n\r\n--q\r\n'
                'Content-Type: application/x-y; name=a.js\r\nContent-Disposition: attachment; filename=a.pdf\r\n\r\nABC\r\n--q--\r\n').encode()
        with mock.patch.object(requests, 'raw_mail', lambda **_: mail):
            self.assertEqual(self.arrive()[0][1], self.NO)


class Queued(Case):
    def setUp(self):
        super().setUp()
        self.now = mail_queued.utc_now()
        clock = mock.patch.object(mail_queued, 'utc_now', lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)
        fake.conf['cloud_file_requests'] = {'jmap_url': 'http://mail.example'}
        self.addCleanup(fake.conf.pop, 'cloud_file_requests', None)
        fake.conf['cloud_features']['file_requests'] = True
        fake.cache.delete_value(intake.EMPTIED)

    def report(self, to=(CLIENT,), ident='q1', kind=mail_queued.QUEUED, sender=RAVI):
        return self.http.call('mail_queued.queued', json.dumps({'events': [
            {'id': 'e', 'type': kind, 'createdAt': self.now.isoformat() + 'Z', 'data': {'from': sender, 'to': list(to), 'queueId': ident}},
            {'type': 'auth.success', 'data': {'accountName': 'x'}}, 'x']}).encode())

    def slip(self, ident='m1@example.com', to=(CLIENT,)):
        mail_queued.slip(types.SimpleNamespace(envelope=RAVI, to=list(to), id=ident))

    def state(self, seconds, read=None, ident='<m1@example.com>', to=(CLIENT,)):
        asked, self.now = self.now, self.now + timedelta(seconds=seconds)
        if read is not None:
            fake.cache.set_value(intake.EMPTIED, int((asked + timedelta(seconds=read) - mail_queued.datetime(1970, 1, 1)).total_seconds()))
        try:
            return mail_queued.answer(RAVI.upper(), to, ident, asked)
        finally:
            self.now = asked

    def test_either_place_is_enough(self):
        self.slip()
        self.assertEqual(self.state(1), 'sent')
        base.TABLES[mail_queued.DOCTYPE].clear()
        self.assertEqual(self.report((CLIENT.upper(),))['ok'], True)
        self.assertEqual(self.state(200, read=199), 'sent', 'its slip was lost')
        fake.conf['cloud_features']['file_requests'] = False
        self.assertEqual(self.state(1), 'sent', 'nobody reads slips here, so nothing waits for them')

    def test_of_two_mails_to_one_person_the_lost_one_is_not_called_sent(self):
        self.report()
        self.assertEqual([self.state(5, ident=i) for i in ('<m1@example.com>', '<m2@example.com>')], ['waiting'] * 2)
        self.slip()
        self.assertEqual([self.state(200, read=199, ident=i) for i in ('<m1@example.com>', '<m2@example.com>')], ['sent', 'not_sent'])

    def test_not_sent_only_when_both_had_their_time(self):
        self.assertEqual(self.state(10), 'waiting')
        self.assertEqual(self.state(200), 'waiting', 'the slips were never read')
        self.assertEqual(self.state(200, read=30), 'waiting')
        self.assertEqual(self.state(200, read=100), 'not_sent')
        self.assertEqual(self.state(140, read=140), 'waiting')
        fake.conf.pop('cloud_file_requests')
        self.assertEqual(self.state(200), 'not_sent', 'a site without slips has the report alone')

    def test_another_mail_to_the_same_person_or_to_more_people_is_not_this_one(self):
        self.report((CLIENT, 'two@outside.example'))
        self.assertEqual(self.state(200, read=199), 'not_sent')
        self.assertEqual(self.state(200, read=199, to=('two@outside.example', CLIENT)), 'sent')
        self.report(ident='q1b')
        self.slip('other@example.com')
        self.assertEqual(self.state(200, read=199), 'not_sent')
        self.report(ident='q2')
        self.assertEqual(self.state(200, read=199), 'sent')

    def test_a_repeated_report_counts_once_and_a_foreign_one_not(self):
        for _ in range(2):
            self.report()
        self.assertEqual(len(base.TABLES[mail_queued.DOCTYPE]), 1)
        http = Http(key='X' * 48)
        http.call('mail_queued.queued', b'{"events": []}')
        self.assertEqual(http.status, 403)

    def test_a_report_the_erp_could_not_write_is_asked_for_again(self):
        with mock.patch.object(mail_queued, '_write', side_effect=RuntimeError):
            self.report()
        self.assertEqual(self.http.status, 500)

    def test_the_administrators_hear_of_filters_that_cannot_be_reached(self):
        kind, at = mail_queued.TROUBLE[0], int(time.time())
        for key in (mail_queued.TROUBLE_FROM, mail_queued.TROUBLE_LAST):
            fake.cache.delete_value(key)
        self.assertFalse(mail_queued.trouble(at))
        for seconds, told in ((0, False), (60, False), (200, True)):
            with mock.patch.object(mail_queued.time, 'time', lambda now=at + seconds: now):
                self.report(kind=kind)
            self.assertEqual(mail_queued.trouble(at + seconds), told, seconds)
        self.assertFalse(mail_queued.trouble(at + 900), 'over')

    def test_the_rows_go_after_two_days(self):
        self.report()
        self.now += timedelta(days=3)
        mail_queued.sweep()
        self.assertEqual(base.TABLES[mail_queued.DOCTYPE], {})


class Written(unittest.TestCase):
    def test_the_records_the_settings_and_the_guide(self):
        record = json.loads((APP / 'file_links/doctype/mail_queued/mail_queued.json').read_text(encoding='utf-8'))
        self.assertEqual((record['name'], record['field_order']), (mail_queued.DOCTYPE, [f['fieldname'] for f in record['fields']]))
        self.assertEqual(record['permissions'], [{'role': 'System Manager', 'read': 1, 'report': 1}])
        settings = json.loads((APP / 'file_links/doctype/file_link_settings/file_link_settings.json').read_text(encoding='utf-8'))
        fields = {f['fieldname']: f for f in settings['fields']}
        guide = (ROOT / 'docs/guides/files-in-mail.md').read_text(encoding='utf-8')
        for key in (*mail_arrivals.SWITCHES.values(), 'mail_picture_max_kb', 'mail_files_gb_hour'):
            self.assertEqual(fields[key]['default'], str(rules.SETTING[key]['default']))
            self.assertIn(f'`{key}`', guide)
        for key in mail_arrivals.SWITCHES.values():
            self.assertEqual(rules.SETTING[key]['default'], 0, 'off until switched on')
        # Every fixed word the filter or the script can answer an app with stands in the guide.
        source = (ROOT / 'integrations/mail/filter/mail_filter.py').read_text(encoding='utf-8')
        for code in {*re.findall(r"Refused\('([a-z-]+)'\)", source), 'later', 'infected', 'program', 'links-missing', 'attached-files', 'attached-inside', 'program-file', 'locked-file', 'macros-file'}:
            self.assertIn(f'`{code}`', guide)

    def test_one_switch_off_changes_nothing_for_file_requests(self):
        self.assertFalse(mail_arrivals.on() or mail_calls.config())
        self.assertIs(file_requests.kept_files, kept_files)



class BetweenColleagues(Case):
    """A new mail only to colleagues (docs/guides/mail-between-colleagues.md): the choice, who asked, and the numbers."""

    def setUp(self):
        super().setUp()
        base.TABLES[inside_mail.COUNT] = {}
        self.addCleanup(base.TABLES.pop, inside_mail.COUNT, None)
        base.TABLES['Employee'] = {'E1': {'name': 'E1', 'user_id': RAVI, 'status': 'Active', 'designation': 'Director'},
                                   'E2': {'name': 'E2', 'user_id': PRIYA, 'status': 'Active', 'designation': 'Engineer'}}
        base.TABLES['User'][PRIYA]['chat_name'] = 'priya.k'
        name = mock.patch.object(app_start, 'CHAT_NAME_FIELD', 'chat_name')
        name.start()
        self.addCleanup(name.stop)
        self.settings.update(inside_mail_on=1)

    def choose(self, choice, designations=''):
        self.settings.update(inside_mail=choice, inside_mail_designations=designations)

    def check(self, user, *to):
        base.as_user(user)
        return inside_mail.check(to)

    def may(self, sender, *to, address=None, **more):
        return self.http.good('inside_mail.may_send', {'sender': sender, 'from': address or sender, 'recipients': list(to), **more}, 5)['verdict']

    def test_the_four_choices(self):
        for choice, verdicts in ((None, ('refused', 'refused')), (rules.INSIDE_RESTRICT, ('refused', 'refused')), (rules.INSIDE_WARN, ('warn', 'warn')),
                                 (rules.INSIDE_SOME, ('allowed', 'refused')), (rules.INSIDE_ALLOW, ('allowed', 'allowed'))):
            self.choose(choice, 'Director')
            if choice is None:
                self.settings.pop('inside_mail')
            self.assertEqual((self.check(RAVI, PRIYA)['verdict'], self.check(PRIYA, RAVI)['verdict']), verdicts, choice)
            on = choice != rules.INSIDE_ALLOW
            self.assertEqual((self.may(RAVI, PRIYA), self.may(PRIYA, RAVI)), verdicts if on else ('other', 'other'), choice)
        self.choose(rules.INSIDE_SOME, 'Director')
        base.TABLES['Employee']['E1']['status'] = 'Left'
        self.assertEqual(self.may(RAVI, PRIYA), 'refused')

    def test_off_nothing_is_said_whatever_the_choice(self):
        for change in ({'inside_mail_on': 0}, {'inside_mail_on': 1, 'company_mail_domains': ''}):
            self.settings.update(change)
            self.assertEqual((self.check(RAVI, PRIYA)['verdict'], self.may(RAVI, PRIYA)), ('allowed', 'other'), change)
            self.filter.beat()
            self.assertFalse(self.filter.settings['switches']['inside_mail'])

    def test_the_answer_has_the_sentence_and_the_one_person_to_go_to(self):
        said = self.check(RAVI, PRIYA)
        self.assertEqual(said, {'verdict': 'refused', 'message': 'Write to colleagues in Chat.', 'chat_name': 'priya.k'})
        self.assertIsNone(self.check(RAVI, PRIYA, BLIND)['chat_name'])
        self.boxes.add('accounts@example.com', kind='Group')
        self.assertIsNone(self.check(RAVI, 'accounts@example.com')['chat_name'])
        self.assertEqual(self.check(RAVI, PRIYA, CLIENT), {'verdict': 'allowed', 'message': '', 'chat_name': None})
        self.choose(rules.INSIDE_WARN)
        self.assertEqual(self.check(RAVI, PRIYA)['message'], 'This mail is only for colleagues. Use Chat.')

    def test_only_a_colleague_asks_and_not_without_end(self):
        for user in ('Guest', requests.CUSTOMER):
            with self.assertRaises(Exception):
                self.check(user, PRIYA)
        with mock.patch.object(inside_mail, 'ASKS_A_MINUTE', 3), mock.patch.object(fake.cache, 'store', {}):
            for _ in range(3):
                self.check(RAVI, PRIYA)
            with self.assertRaises(Exception):
                self.check(RAVI, PRIYA)
            self.assertEqual(self.check(PRIYA, RAVI)['verdict'], 'refused', 'each person has an own number')

    def test_the_account_the_mail_server_names_counts_and_nothing_anybody_asked(self):
        self.boxes.add('accounts@example.com', kind='Group')
        self.boxes.joins(PRIYA, 'accounts@example.com')
        for choice in (rules.INSIDE_RESTRICT, rules.INSIDE_WARN, rules.INSIDE_SOME):
            self.choose(choice, 'Director')
            before = set(fake.cache.store)
            self.check(PRIYA, RAVI)
            self.assertFalse([key for key in set(fake.cache.store) - before if 'inside-mail' in str(key) and 'asked' in str(key)])
            self.assertEqual(self.may('erp@example.com', RAVI), 'other', 'the mails of the business system go')
        self.assertEqual((self.may(RAVI, BLIND, address='accounts@example.com'), self.may(PRIYA, BLIND, address='accounts@example.com'), self.may(PRIYA, BLIND, address=RAVI)),
                         ('allowed', 'refused', 'refused'), 'the account, not the written address')
        self.assertEqual(self.may('accounts@example.com', PRIYA), 'unknown', 'a mailbox is no person: it goes and is counted')
        self.choose(rules.INSIDE_RESTRICT)
        self.assertEqual(self.may('accounts@example.com', PRIYA), 'refused', 'the same for everybody, whoever writes')

    def test_only_a_mail_that_ends_with_our_people_counts(self):
        self.boxes.add('accounts@example.com', kind='Group')
        self.boxes.add('robot@example.com')
        self.boxes.accounts[PRIYA]['aliases'] = [{'enable': True, 'name': 'pk', 'domainId': 'd1'}]
        self.boxes.lists = [{'id': f'l{n}', 'name': name, 'domainId': 'd1', 'recipients': dict.fromkeys(to, True)} for n, (name, to) in enumerate((
            ('site', (PRIYA, BLIND)), ('guests', (PRIYA, CLIENT)), ('nested', ('site@example.com', RAVI)), ('deep', (PRIYA, 'guests@example.com')),
            ('round', ('round@example.com', PRIYA)), ('empty', ())))]
        self.boxes.changed()
        for to, counts in ((('site@example.com',), True), (('nested@example.com',), True), (('round@example.com',), True), (('accounts@example.com',), True),
                           (('pk@example.com',), True), (('priya+x@example.com',), True), ((PRIYA, RAVI), True),
                           (('guests@example.com',), False), (('deep@example.com',), False), (('empty@example.com',), False), (('robot@example.com',), False),
                           ((PRIYA, 'robot@example.com'), None), (('accounts@example.com', 'nobody@example.com'), None), ((RAVI, 'robot@example.com'), False),
                           (('nobody@example.com',), False), ((RAVI,), False), (('ravi+x@example.com',), False)):
            want = ('refused', 'refused') if counts else ('allowed', 'mixed' if counts is None else 'other')
            self.assertEqual((self.check(RAVI, *to)['verdict'], self.may(RAVI, *to)), want, to)
        self.assertEqual([self.check(RAVI, to)['chat_name'] for to in ('pk@example.com', 'site@example.com')], ['priya.k', None])
        self.boxes.changed()
        self.boxes.away = True
        self.assertEqual((self.check(RAVI, 'pk@example.com')['verdict'], self.may(RAVI, 'pk@example.com')), ('allowed', 'unknown'), 'nobody can say: it goes')
        self.assertEqual((self.check(RAVI, PRIYA)['verdict'], self.may(RAVI, PRIYA)), ('refused', 'refused'), 'known without the mail server')

    def test_the_accounts_of_the_business_system_and_the_servers_always_may(self):
        self.assertEqual(self.may('erp', PRIYA), 'other')
        fake.cache.store.clear()
        self.boxes.away = True
        self.assertEqual(self.may('robot@example.com', PRIYA), 'unknown')
        fake.conf['cloud_mail_logins'] = {RAVI: 'ravi'}
        self.addCleanup(fake.conf.pop, 'cloud_mail_logins', None)
        self.assertEqual(self.may('ravi', PRIYA), 'refused')

    def test_the_numbers_of_a_day_add_up_and_hold_nothing_else(self):
        self.filter.counts = {'inside_refused': 2, 'inside_copy': 1, 'taken': 9}
        self.filter.beat()
        self.filter.counts = {'inside_refused': 3}
        self.filter.beat()
        rows = {row['kind']: row for row in base.TABLES[inside_mail.COUNT].values()}
        self.assertEqual({kind: row['number'] for kind, row in rows.items()}, {'Refused': 5, 'Outside address in copy only': 1})
        self.assertLessEqual({key for row in rows.values() for key in row if row[key] is not None},
                             {'doctype', 'name', 'day', 'kind', 'number', 'creation', 'modified', 'owner', 'modified_by'})
        for wrong in (None, [], {'inside_refused': 'x'}, {'inside_refused': -1}, {'inside_refused': True}):
            inside_mail.note(wrong)
        self.assertEqual(len(base.TABLES[inside_mail.COUNT]), 2)


if __name__ == '__main__':
    unittest.main()
