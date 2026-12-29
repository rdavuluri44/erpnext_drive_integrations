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
from datetime import timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / 'integrations/mail/filter'))
import test_file_requests as requests  # noqa: E402  (as a module, so its tests run once, there)

import mail_filter  # noqa: E402
from erpnext_drive_integrations.file_links import (file_requests, intake, kept_files, mail_arrivals, mail_calls,  # noqa: E402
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
    requests.TYPES = (*_types, mail_queued.DOCTYPE)


def tearDownModule():
    requests.TYPES = _types
    requests.tearDownModule()


class Http:
    """A call as it reaches the ERP; `Erp.good` of the filter is the real one, from the signature to the answer."""

    def __init__(self, address=MAIL_SERVER, key=KEY, shift=0):
        self.address, self.key, self.shift, self.status = address, key, shift, 200

    def call(self, method, body, signature=None):
        module, name = method.split('.')[-2:]
        run = getattr({'mail_arrivals': mail_arrivals, 'mail_queued': mail_queued}[module], name)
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
        if found['ok']:
            return found
        if found['code'] == 'limit':
            raise mail_filter.Left('limit')
        raise (mail_filter.Later if found['retry'] else mail_filter.Refused)(found['code'])


def _event(request, kind, outcome='ok', by=None, **more):
    """The trail without the visitor's browser, which these calls have not."""
    kept_files.write(fake.get_doc(dict({'doctype': asks.EVENT, 'request': request, 'kind': kind, 'at': base.NOW[0],
                                        'outcome': outcome, 'by': by}, **more)))


class Case(unittest.TestCase):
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
        self.told = []
        tell = mock.patch.object(intake, 'tell_admins', lambda key, is_open, *a: self.told.append((key, bool(is_open))))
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
        row, stream = kept_files.open_file(links[0], PRIYA)
        with stream:
            self.assertEqual((row.get('file_name'), stream.read()), ('Plan.pdf', PDF))
        self.assertIn('Opened', requests.kinds())
        self.assertNotIn(links[0], json.dumps(base.TABLES, default=str), 'only its digest is kept')
        self.assertFalse([n for n in requests.stored() if n.endswith('.mail')], 'nothing half is left')

    def test_who_opens_it_is_asked_at_every_opening(self):
        _, (link,) = self.arrive()
        for user, code in ((PRIYA, None), ('Guest', 'not_company'), (requests.CUSTOMER, 'not_company')):
            self.assertEqual(kept_files.find(link, user)[1], code, user)
        base.TABLES['User'][PRIYA]['enabled'] = 0
        self.assertEqual(kept_files.find(link, PRIYA)[1], 'not_company', 'a blocked person, at once')
        base.TABLES['User'][PRIYA]['enabled'] = 1
        fake.conf.pop('cloud_mail_files')
        self.assertFalse(kept_files.openable())

    def share(self, link, by, *to):
        self.filter.remember({'links': [hashlib.sha256(link.encode()).hexdigest()], 'recipients': list(to), 'by': by})
        self.assertTrue(self.filter.beat())

    def who(self, link):
        return [u for u in (RAVI, PRIYA, BLIND) if not kept_files.find(link, u)[1]]

    def test_a_strict_mailbox_s_file_opens_for_who_has_the_mailbox_now(self):
        hr, reach = 'hr@example.com', {RAVI: ['hr@example.com']}
        with mock.patch('erpnext_drive_integrations.custom_hr.mail_reach.reach', lambda user: reach.get(user)):
            _, (link,) = self.arrive(to=(hr,))
            _, (other,) = self.arrive(to=('site@example.com',))
            self.assertEqual(self.who(link), [RAVI, PRIYA, BLIND], 'no strict mailbox: anyone signed in with the link')
            self.settings['mail_strict_mailboxes'] = 'HR@example.com'
            self.assertEqual((self.who(link), self.who(other)), ([RAVI], [RAVI, PRIYA, BLIND]))
            self.assertEqual(kept_files.find(link, PRIYA)[1], 'not_recipient')
            self.share(link, PRIYA, BLIND, PRIYA)
            self.assertEqual(self.who(link), [RAVI], 'who cannot open it cannot share it, nor let themselves in')
            self.share(link, '', PRIYA)
            self.assertEqual(self.who(link), [RAVI], 'a mail from outside shares nothing')
            self.share(link, RAVI, PRIYA, CLIENT)
            self.assertEqual(self.who(link), [RAVI, PRIYA], 'who forwards it decides to share it')
            self.assertNotIn(CLIENT, self.kept()[0]['forwarded_to'])
            self.share(link, hr, 'site@example.com')
            self.assertEqual(self.who(link), [RAVI, PRIYA])
            reach.clear()
            self.assertEqual(self.who(link), [PRIYA], 'he left the mailbox: the link he kept has ended for him')
            self.share(link, RAVI, RAVI)
            self.assertEqual(self.who(link), [PRIYA], 'and mailing it to himself does not help')
            self.share(other, RAVI, hr)
            self.assertEqual(self.who(other), [RAVI, PRIYA, BLIND], 'a forward into a strict mailbox shuts nobody out')

    def test_stricter_for_every_mail(self):
        with mock.patch('erpnext_drive_integrations.custom_hr.mail_reach.reach', lambda user: None):
            _, (link,) = self.arrive()
            self.settings['mail_files_open_for'] = 1
            self.assertEqual(self.who(link), [RAVI, BLIND])

    def test_a_virus_refuses_the_mail_and_a_program_stays_in_it(self):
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
        for name, key in mail_arrivals.SWITCHES.items():
            self.settings[key] = 1
            self.filter.beat()
            self.assertEqual([n for n, on in self.filter.settings['switches'].items() if on], [name])
            self.settings[key] = 0
        self.settings.update(mail_refuse_files=1, company_mail_domains='')
        self.filter.beat()
        self.assertFalse(self.filter.settings['switches']['refuse_files'], 'nobody could tell who is outside')

    def test_the_administrators_hear_of_a_silent_filter_and_of_its_return(self):
        for seconds, silent in ((0, False), (170, False), (200, True)):
            with mock.patch.object(mail_arrivals.time, 'time', lambda now=time.time() + seconds: now):
                mail_arrivals.watch()
            self.assertEqual(self.told[-2], ('mail-files-filter', silent), seconds)
        self.settings['mail_take_files'] = 0
        with mock.patch.object(mail_arrivals.time, 'time', lambda now=time.time() + 200: now):
            mail_arrivals.watch()
        self.assertEqual(self.told[-2], ('mail-files-filter', True), 'also when every switch is off')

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
        with mock.patch.object(fake, 'log_error', log_error), mock.patch.object(fake.local, 'form_dict', fake._dict(call), create=True):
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

    def test_a_program_is_refused_only_with_its_own_switch(self):
        self.settings['mail_refuse_programs'] = 1
        (code, said), links = self.arrive((('Plan.pdf', PDF), ('tool.exe', b'MZ..')))
        self.assertEqual((code, said, links, self.kept()), (b'y', b'554 5.7.1 program\0', [], []))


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
        for key in (*mail_arrivals.SWITCHES.values(), 'mail_picture_max_kb', 'mail_files_gb_hour', 'mail_files_open_for'):
            self.assertEqual(fields[key]['default'], str(rules.SETTING[key]['default']))
            self.assertIn(f'`{key}`', guide)
        self.assertEqual((rules.TEXT_SETTING['mail_strict_mailboxes']['default'], 'mail_strict_mailboxes' in fields), ('', True))
        self.assertIn('`mail_strict_mailboxes`', guide)
        for key in mail_arrivals.SWITCHES.values():
            self.assertEqual(rules.SETTING[key]['default'], 0, 'off until switched on')
        # Every fixed word the filter or the script can answer an app with stands in the guide.
        source = (ROOT / 'integrations/mail/filter/mail_filter.py').read_text(encoding='utf-8')
        for code in {*re.findall(r"Refused\('([a-z-]+)'\)", source), 'later', 'infected', 'program', 'links-missing'}:
            self.assertIn(f'`{code}`', guide)

    def test_one_switch_off_changes_nothing_for_file_requests(self):
        self.assertFalse(mail_arrivals.on() or mail_calls.config())
        self.assertIs(file_requests.kept_files, kept_files)


if __name__ == '__main__':
    unittest.main()
