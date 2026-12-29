"""The daily check that every mail whose files were taken out is in the archive (P17): both halves, the program on the mail host
(`integrations/mail/archive_check.py`) and the ERP's side (`file_links/mail_archive.py`), on the stand-ins of
`test_mail_files_erp` and a made-up archive.

These checks fail if a mail that is not there, or is there with another content, is not told; if a subject, a file name or a
sender stands in the alert; if a file is deleted while its mail is missing; or if a check that does not run is not noticed.
Written with AI assistance (Claude).
"""
import io
import json
import sys
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(Path(__file__).resolve().parent), str(ROOT / 'integrations/mail')]
import test_mail_files_erp as erp  # noqa: E402  (as a module, so its tests run once, there)

import archive_check  # noqa: E402
import mail_filter  # noqa: E402
import retention  # noqa: E402
from erpnext_drive_integrations.file_links import intake, kept_files, mail_archive, request_rules as asks  # noqa: E402

setUpModule, tearDownModule = erp.setUpModule, erp.tearDownModule
base, fake = erp.base, erp.fake
ADDRESS = 'archive@example.com'
PROFILE = {'archive_address': ADDRESS, 'admin_url': 'http://127.0.0.1:1', 'recovery_credential': 'admin:x'}


class Store:
    """The mail server's administration, as far as the check asks it. It can only be read."""

    def __init__(self):
        self.mails, self.search, self.asked, self.broken = [], True, [], ()

    def put(self, raw, ident, sender=erp.VENDOR, hours=0):
        number, raw = str(len(self.mails)), raw.replace(b'\r\n', b'\n').replace(b'\n', b'\r\n')
        self.mails.append({'id': number, 'blobId': 'b' + number, 'messageId': [ident], 'from': [{'email': sender}], 'raw': raw,
                           'receivedAt': archive_check.stamp(archive_check.time.time() + hours * 3600)})

    def call(self, method, args, using=None):
        self.asked.append(method)
        if method == 'x:Account/get':
            return {'list': [{'id': 'z', '@type': 'User', 'emailAddress': ADDRESS, 'roles': retention.ARCHIVE_ROLES,
                              'permissions': retention.ARCHIVE_PERMISSIONS}]}
        assert args['accountId'] == 'z'
        if method == 'Email/get':
            return {'list': [{k: m[k] for k in ('id', *args['properties'])} for m in self.mails if m['id'] in args['ids']]}
        assert method == 'Email/query', method
        wanted = args['filter']
        if 'header' in wanted:
            found = [m for m in self.mails if self.search and wanted['header'][1] in m['messageId'][0]]
        else:
            found = [m for m in self.mails if wanted['after'] <= m['receivedAt'] < wanted['before']]
        ids = [m['id'] for m in found]
        return {'ids': ids[args['position']:args['position'] + args['limit']], 'total': len(ids)}

    def open(self, request, timeout=None):
        blob = request.full_url.partition('?')[0].split('/')[-2]
        if blob in self.broken:
            raise OSError('gone')
        return io.BytesIO(next(m['raw'] for m in self.mails if m['blobId'] == blob))


class Check(erp.Case):
    def setUp(self):
        super().setUp()
        self.addCleanup(base.NOW.__setitem__, 0, base.NOW[0])
        self.store, self.alerts = Store(), {}
        for patch in (mock.patch.object(archive_check.urllib.request, 'urlopen', self.store.open),
                      mock.patch.object(archive_check.mail_files, 'check_profile', lambda profile: {}),
                      mock.patch.object(intake, 'tell_admins', self.tell)):
            patch.start()
            self.addCleanup(patch.stop)

    def tell(self, key, is_open, title, severity='warning', detail=''):
        self.alerts[key] = (title, severity, detail) if is_open else None

    def mail(self, files=(('Plan.pdf', erp.PDF),), to=(erp.RAVI,), ident='m1@x.example'):
        """A mail arrives and its files are taken; the answer is the mail as it came."""
        raw = erp.requests.raw_mail(sender=erp.VENDOR, files=files, text='Here it is.', ident=ident).replace(b'\r\n', b'\n').replace(b'\n', b'\r\n')
        with mock.patch.object(erp.requests, 'raw_mail', lambda **_: raw):
            _, links = self.arrive(files=files, to=to)
        self.assertEqual(len(links), len(files))
        return raw

    def check(self, hours=2):
        base.NOW[0] += timedelta(hours=hours)
        return archive_check.run(PROFILE, client=self.store, erp=self.http)

    def missing(self):
        return self.alerts.get('mail-archive-missing')

    def test_a_mail_with_its_files_is_there_and_is_not_asked_about_again(self):
        self.store.put(self.mail(files=(('Plan.pdf', erp.PDF), ('Offer.pdf', b'%PDF offer'))), 'm1@x.example')
        self.assertEqual(self.check(), {'there': 1, 'missing': 0, 'unread': 0})
        self.assertIsNone(self.missing())
        self.assertEqual(self.check(), {'there': 0, 'missing': 0, 'unread': 0})
        self.assertEqual({m for m in self.store.asked if not m.endswith(('/get', '/query'))}, set(), 'nothing is changed there')

    def test_a_mail_that_is_not_there_is_told_with_date_and_record_only_until_it_is_there(self):
        raw = self.mail(to=(erp.RAVI, 'hr@example.com', 'friend@outside.example'))
        day, (name,) = base.NOW[0].strftime('%d %b %Y'), base.TABLES[asks.DOCTYPE]
        self.assertEqual(self.check()['missing'], 1)
        self.assertEqual(self.missing(), ('A mail is missing in the archive.', 'critical', f'{day}, {name}'))
        self.assertNotIn('@', self.missing()[2])
        self.store.put(raw, 'm1@x.example', hours=30)       # put back days later: found by its Message-ID
        self.assertEqual(self.check(24)['there'], 1)
        self.assertIsNone(self.missing(), 'the alert goes by itself')

    def test_another_mail_with_the_same_id_does_not_count(self):
        self.mail()
        other = erp.requests.raw_mail(sender=erp.VENDOR, files=(('Plan.pdf', b'%PDF another plan'),), text='x', ident='m1@x.example')
        self.store.put(other, 'm1@x.example')
        self.assertEqual(self.check()['missing'], 1)

    def test_one_of_two_files_is_not_enough(self):
        self.mail(files=(('Plan.pdf', erp.PDF), ('Offer.pdf', b'%PDF offer')))
        self.store.put(erp.requests.raw_mail(sender=erp.VENDOR, files=(('Plan.pdf', erp.PDF),), text='x', ident='m1@x.example'), 'm1@x.example')
        self.assertEqual(self.check()['missing'], 1)

    def test_a_search_that_finds_nothing_is_not_believed_at_once(self):
        self.store.put(self.mail(), 'm1@x.example')
        self.store.search = False
        self.assertEqual(self.check()['there'], 1)

    def test_a_mail_without_an_id_is_found_by_its_time_and_sender(self):
        self.store.put(self.mail(), 'other@x.example')
        next(iter(base.TABLES[asks.DOCTYPE].values()))['mail_id'] = ''
        self.assertEqual(self.check()['there'], 1)

    def test_a_mail_that_cannot_be_read_now_is_no_missing_one(self):
        self.store.put(self.mail(), 'm1@x.example')
        with mock.patch.object(mail_filter, 'ask_reader', side_effect=mail_filter.Left('slow')):
            self.assertEqual(self.check()['unread'], 1)
        self.store.broken = ('b0',)
        self.assertEqual(self.check()['unread'], 1)
        self.assertIsNone(self.missing())
        self.store.broken = ()
        self.assertEqual(self.check()['there'], 1)

    def test_after_three_tries_it_is_noted_and_asked_about_once_a_week(self):
        self.store.put(self.mail(), 'm1@x.example')
        name, = base.TABLES[asks.DOCTYPE]

        def row(field):
            return base.TABLES[asks.DOCTYPE][name].get(field)
        reader = mock.patch.object(mail_filter, 'ask_reader', side_effect=mail_filter.Left('unread'))
        reader.start()
        for hours, tries in ((24, 1), (1, 1), (24, 2)):      # a second run on one day is no try
            self.assertEqual((self.check(hours)['unread'], row('archive_tries'), row('archive_unread_at')), (1, tries, None))
            self.assertIsNone(self.alerts['mail-archive-unread'])
        self.check(24)
        since, day = row('archive_unread_at'), row('noticed_at').strftime('%d %b %Y')
        self.assertEqual(self.alerts['mail-archive-unread'], ("Some mails in the archive can't be read.", 'info', f'Mails: 1\n{day}, {name}'))
        for _ in range(6):
            self.assertEqual(self.check(24), {'there': 0, 'missing': 0, 'unread': 0})
            self.assertEqual((self.missing(), self.alerts['mail-archive-check']), (None, None), 'no alarm')
        self.assertEqual((self.check(24)['unread'], row('archive_unread_at')), (1, since), 'the date stays')
        base.NOW[0] += timedelta(days=400)
        self.assertEqual(kept_files.forget_old(365), (0, 0), 'its files stay')
        reader.stop()
        self.assertEqual((self.check()['there'], row('archive_unread_at'), self.alerts['mail-archive-unread']), (1, None, None))

    def rest(self, row):
        row.update(archive_unread_at=base.NOW[0], archive_checked_at=base.NOW[0], archive_tries=3)

    def test_mails_that_rest_do_not_hide_the_ones_after_them(self):
        for n in range(4):
            self.store.put(self.mail(ident=f'm{n}@x.example'), f'm{n}@x.example')
        for name in sorted(base.TABLES[asks.DOCTYPE])[:3]:
            self.rest(base.TABLES[asks.DOCTYPE][name])
        with mock.patch.object(mail_archive, 'AT_ONCE', 2):
            self.assertEqual(self.check(24), {'there': 1, 'missing': 0, 'unread': 0})

    def test_a_check_that_stopped_is_told_also_when_only_such_mails_are_left(self):
        self.mail()
        self.rest(*base.TABLES[asks.DOCTYPE].values())
        for days, told in ((7, False), (1, True)):
            base.NOW[0] += timedelta(days=days)
            mail_archive.watch()
            self.assertEqual(bool(self.alerts['mail-archive-check']), told, days)

    def test_one_that_can_not_be_read_is_not_closed(self):
        self.mail()
        (name, row), = base.TABLES[asks.DOCTYPE].items()
        self.rest(row)
        with self.assertRaises(ValueError):
            mail_archive.close(name, 'a signed mail has its Message-ID')
        self.assertTrue(mail_archive.waits(name), 'its files stay')

    def test_a_mail_server_that_fails_is_no_mail_that_can_not_be_read(self):
        self.store.put(self.mail(), 'm1@x.example')
        name, = base.TABLES[asks.DOCTYPE]
        fetch, search = (mock.patch.object(archive_check.urllib.request, 'urlopen', side_effect=OSError('away')),
                         mock.patch.object(archive_check.Archive, 'rows', side_effect=OSError('away')))
        for day, fails in enumerate((fetch, search, fetch, search, fetch)):
            with fails:
                self.assertEqual(self.check(24), {'there': 0, 'missing': 0, 'unread': 1})
            row = base.TABLES[asks.DOCTYPE][name]
            self.assertEqual((int(row.get('archive_tries') or 0), row.get('archive_unread_at'), row.get('archive_checked_at')), (0, None, None))
            self.assertIsNone(self.alerts['mail-archive-unread'])
            self.assertEqual(bool(self.alerts['mail-archive-check']), day > 0, 'the check did not run')
        self.assertEqual(self.check(24)['there'], 1)
        self.assertIsNone(self.alerts['mail-archive-check'])

    def test_a_download_that_breaks_and_is_no_mail(self):
        self.store.put(self.mail(), 'm1@x.example')
        self.store.mails[0]['raw'] = b'\x1f\x8bnothing'
        self.assertEqual(self.check(24)['unread'], 1)
        row, = base.TABLES[asks.DOCTYPE].values()
        self.assertEqual(row['archive_tries'], 1, 'it was fetched')

    def test_a_signed_or_an_odd_twin_says_nothing_and_ends_no_check(self):
        first = self.mail()
        self.store.put(self.mail(ident='m2@x.example'), 'm2@x.example')
        signed = (b'From: a@x.example\nMessage-ID: <m1@x.example>\nContent-Type: multipart/signed; boundary=b\n\n--b\n'
                  b'Content-Type: application/pdf; name=p.pdf\n\n%PDF\n--b\nContent-Type: application/pkcs7-signature\n\nx\n--b--\n')
        odd = b'From: a@x.example\nMessage-ID: <m1@x.example>\nContent-Type: multipart/mixed\n\nno boundary\n'
        ask = mail_filter.ask_reader
        for twin, left, others in ((signed, 'whole', 1), (odd, 'odd', 0)):
            self.store.mails = self.store.mails[:1]
            self.store.put(twin, 'm1@x.example')
            answers = []
            with mock.patch.object(mail_filter, 'ask_reader', lambda *a: answers.append(ask(*a)) or answers[-1]):
                self.assertEqual(self.check(24), {'there': others, 'missing': 0, 'unread': 1}, left)
            self.assertIn(left, [a['left'] for a in answers])
        self.store.put(first, 'm1@x.example')
        self.assertEqual(self.check()['there'], 1, 'the right one after the odd one')

    def test_one_mail_that_fails_does_not_stop_the_others_but_a_server_that_is_away_does(self):
        for n in range(3):
            self.store.put(self.mail(ident=f'm{n}@x.example'), f'm{n}@x.example')
        looked, candidates = [], archive_check.Archive.candidates

        def fails(archive, mail):
            looked.append(mail['message_id'])
            if mail['message_id'] == 'm1@x.example':
                raise KeyError('files')
            return candidates(archive, mail)
        with mock.patch.object(archive_check.Archive, 'candidates', fails):
            self.assertEqual(self.check(), {'there': 2, 'missing': 0, 'unread': 1})
        self.assertEqual(len(looked), 3)
        with mock.patch.object(archive_check, 'FAILED_MAX', 1), mock.patch.object(archive_check, 'there', side_effect=OSError('away')), \
                self.assertRaises(OSError):
            self.check()

    def test_a_mail_of_this_hour_is_not_asked_about_yet(self):
        self.mail()
        self.assertEqual(self.check(0), {'there': 0, 'missing': 0, 'unread': 0})

    def test_a_check_that_does_not_run_is_told_and_goes_away(self):
        self.store.put(self.mail(), 'm1@x.example')
        for hours, told in ((20, False), (8, True)):
            base.NOW[0] += timedelta(hours=hours)
            mail_archive.watch()
            self.assertEqual(bool(self.alerts['mail-archive-check']), told, hours)
        self.check(0)
        self.assertIsNone(self.alerts['mail-archive-check'])

    def test_it_is_told_too_while_a_mail_is_missing_and_nobody_looks_again(self):
        self.mail()
        self.check(30)
        self.assertIsNone(self.alerts['mail-archive-check'])
        base.NOW[0] += timedelta(hours=28)
        mail_archive.watch()
        self.assertTrue(self.alerts['mail-archive-check'])
        self.assertTrue(self.missing())

    def test_a_file_stays_as_long_as_its_mail_is_not_in_the_archive(self):
        raw = self.mail()
        self.check()
        base.NOW[0] += timedelta(days=400)
        self.assertEqual(kept_files.forget_old(365), (0, 0))
        self.assertEqual(len(self.kept()), 1)
        self.store.put(raw, 'm1@x.example')
        self.check()
        self.assertEqual(kept_files.forget_old(365), (1, 1))
        self.assertEqual(self.kept(), [])

    def test_a_gap_is_closed_on_the_server_with_a_reason(self):
        self.mail()
        name, = base.TABLES[asks.DOCTYPE]
        with self.assertRaises(ValueError):
            mail_archive.close(name, 'not missing yet')
        self.check()
        with self.assertRaises(ValueError):
            mail_archive.close(name, ' ')
        self.assertTrue(self.missing())
        mail_archive.close(name, 'the sender used one Message-ID twice')
        self.assertIsNone(self.missing())
        self.assertEqual(self.check(24), {'there': 0, 'missing': 0, 'unread': 0}, 'nobody asks about it again')
        event = [e for e in base.TABLES[asks.EVENT].values() if e['kind'] == asks.GAP_CLOSED]
        self.assertEqual([e['outcome'] for e in event], ['the sender used one Message-ID twice'])
        self.assertEqual(kept_files.forget_old(365), (0, 0), 'not before its time')
        base.NOW[0] += timedelta(days=400)
        self.assertEqual(kept_files.forget_old(365)[0], 1)
        self.assertFalse(getattr(mail_archive.close, 'whitelisted', False))

    def test_a_file_of_a_file_request_does_not_wait_for_it(self):
        self.mail()
        row = next(iter(base.TABLES[asks.DOCTYPE].values()))
        row['state'] = asks.RECEIVED
        self.assertFalse(mail_archive.waits(row['name']))
        self.assertFalse(mail_archive.waits('gone'))

    def test_nobody_else_can_ask_or_tell(self):
        self.mail()
        base.NOW[0] += timedelta(hours=2)
        for call, question in (('mail_archive.ask', {'after': ''}), ('mail_archive.tell', {'mails': [], 'done': True})):
            for http in (erp.Http(address='203.0.113.9'), erp.Http(key='X' * 48), erp.Http(shift=-1000)):
                with self.assertRaises(mail_filter.Later):
                    http.good(call, question, 5)
                self.assertEqual(http.status, 403)

    def test_what_the_erp_is_told_is_only_there_or_not(self):
        self.store.put(self.mail(), 'm1@x.example')
        told, good = [], self.http.good
        with mock.patch.object(self.http, 'good', lambda call, question, seconds: (told.append((call, question)), good(call, question, seconds))[1]):
            self.check()
        self.assertEqual([sorted(m) for call, q in told if call.endswith('tell') for m in q['mails']], [['name', 'there']])
        self.assertNotIn('Plan.pdf', json.dumps(told))


class Parts(unittest.TestCase):
    def test_the_timer_the_road_and_the_guide(self):
        service = (ROOT / 'deployment/mail-archive-check.service.example').read_text(encoding='utf-8')
        self.assertIn('integrations/mail/archive_check.py --profile ', service)
        self.assertIn('Unit=mail-archive-check.service', (ROOT / 'deployment/mail-archive-check.timer.example').read_text(encoding='utf-8'))
        self.assertIn('file_links.mail_archive.`)', (ROOT / 'deployment/config/proxy/cloud-alert-report.yaml').read_text(encoding='utf-8'))
        guide = (ROOT / 'docs/guides/files-in-mail.md').read_text(encoding='utf-8')
        for text in (mail_archive.MISSING, mail_archive.NOT_RUN, mail_archive.UNREAD, '`archive_check.py`', 'mail-archive-check'):
            self.assertIn(text, guide)

    def test_a_failure_says_its_kind_and_nothing_else(self):
        with mock.patch.object(archive_check, 'run', side_effect=ValueError('ravi@example.com')), \
                mock.patch.object(archive_check.Path, 'read_text', lambda *a, **k: '{}'), self.assertRaises(SystemExit) as stopped:
            archive_check.main(['--profile', 'x'])
        self.assertEqual(str(stopped.exception), 'the check could not run: ValueError')


if __name__ == '__main__':
    unittest.main()
