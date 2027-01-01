"""The mail server's filter for files in mails (P17): `integrations/mail/filter/` as it runs, asked over its own port the
way the mail server asks, with a stand-in for the ERP. What the mail server's script then does with the lines was tried
on the real server (docs/guides/files-in-mail.md, "Tried"), not here.

These checks fail if a mail is changed that must stay whole; if one byte outside the changed text differs; if a file is
lost, put in the wrong place or taken twice; if a recipient gets lines that are not theirs or an unfinished block; if a mail
passes when something needed is not known; if one mail, however it is made, holds up the others; if an attached file goes to an outsider while that is refused; or if an address, a file
name or a link gets into the log.
"""
import base64
import contextlib
import email
import email.policy
import hashlib
import html
import http.client
import io
import json
import random
import re
import socket
import struct
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import zipfile
import zlib
from email.message import EmailMessage
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'integrations/mail/filter'))
import mail_filter  # noqa: E402
import mime_parts as mime  # noqa: E402

from erpnext_drive_integrations.file_links import erp_mail_rules  # noqa: E402

LINE = 'x-' + 'ab' * 16
OUTSIDER, OURS, OTHER = 'vendor@supplier.example', 'ravi@example.com', 'priya@example.com'
PDF, PNG = b'%PDF-1.7 plan ' + bytes(range(256)) * 40, b'\x89PNG\r\n' + bytes(range(200))
ID = 'k' * 43
INSIDE = f'https://desk.example.com/received-file?id={ID}'
SMTP = email.policy.SMTP


class Erp:
    """Keeps what the filter hands over and answers like the ERP."""

    def __init__(self):
        self.asked, self.files, self.fail, self.left = [], {}, {}, set()
        self.switches = dict(dict.fromkeys(mail_filter.SWITCHES, True), inside_mail=False)       # it has a class of its own
        self.answer, self.may_attach, self.rule = {}, [], {}

    def good(self, call, question, timeout):
        self.asked.append((call, question))
        if call in self.fail:
            raise self.fail[call]
        if call == 'mail_arrivals.beat':
            return {'ok': True, 'switches': self.switches, 'domains': ['example.com'], 'picture_kb': 1, 'may_attach': self.may_attach, **self.rule}
        if call == 'mail_arrivals.part':
            have = self.files.setdefault((question['upload'], question['number']), bytearray())
            assert len(have) == question['start']
            have += base64.b64decode(question['data'])
            return {'ok': True}
        if call == 'mail_arrivals.finish':
            rows = []
            for row in question['files']:
                data = bytes(self.files[question['upload'], row['number']])
                assert (len(data), hashlib.sha256(data).hexdigest()) == (row['size'], row['sha256'])
                rows.append({'number': row['number'], 'name': row['name'],
                             'address': None if row['name'] in self.left else f"https://desk.example.com/received-file?id={row['sha256'][:43]}"})
            return {'ok': True, 'files': rows}
        return self.answer

    def calls(self, name):
        return [question for call, question in self.asked if call == name]


class Case(unittest.TestCase):
    def setUp(self):
        self.erp, self.log = Erp(), io.StringIO()
        quiet = contextlib.redirect_stdout(self.log)
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)
        self.server = mail_filter.serve({'line': LINE}, '127.0.0.1', 0, self.erp)
        self.addCleanup(self.server.server_close)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.shutdown)
        self.filter = self.server.filter
        self.filter.beat()

    def ask(self, raw, user='', to=(OURS,), sender=OUTSIDER):
        """One mail through the protocol: (the decision, the mail after the changes, the added lines)."""
        head, body = raw.split(b'\r\n\r\n', 1)
        rows = [(k.strip(), v.lstrip(b' ')) for k, _, v in (h.partition(b':') for h in re.split(rb'\r\n(?![ \t])', head))]
        with socket.create_connection(self.server.server_address, 30) as conn:
            stream = conn.makefile('rb')

            def say(code, data=b''):
                conn.sendall(struct.pack('>I', len(data) + 1) + code + data)

            def hear():
                size, = struct.unpack('>I', stream.read(4))
                frame = stream.read(size)
                return frame[:1], frame[1:]
            say(b'O', struct.pack('>III', 6, 0x1ff, 0))
            code, data = hear()
            self.assertEqual(code, b'O')
            self.shown = not struct.unpack('>III', data)[2]     # the real server sends only the end when told so
            macros = b'{auth_authen}\0' + user.encode() + b'\0' if user else b'{i}\0x\0'
            say(b'D', b'M' + macros)
            for code, data in [] if not self.shown else [(b'M', f'<{sender}>\0'.encode())] + [(b'R', f'<{a}>\0'.encode()) for a in to] + [
                    (b'L', k + b'\0' + v + b'\0') for k, v in rows] + [(b'N', b'')] + [
                    (b'B', body[at:at + 65535]) for at in range(0, len(body), 65535)]:
                say(code, data)
                self.assertEqual(hear()[0], b'c')
            say(b'E')
            new, added = b'', {}
            while True:
                code, data = hear()
                if code in (b'c', b'y'):
                    break
                if code == b'b':
                    new += data
                elif code == b'h':
                    k, v = data.split(b'\0')[:2]
                    added[k.decode()] = v.decode()
                    rows.append((k, v))
                elif code == b'm':
                    number, (k, v) = struct.unpack('>I', data[:4])[0], data[4:].split(b'\0')[:2]
                    at = [n for n, (name, _) in enumerate(rows) if name.lower() == k.lower()][number - 1]
                    rows[at:at + 1] = [(rows[at][0], v)] if v else []
        after = b''.join(k + b': ' + v + b'\r\n' for k, v in rows) + b'\r\n' + (new or body)
        return ('pass' if code == b'c' else data.rstrip(b'\0').decode()), after, added


def zipped(**files):
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return out.getvalue()


def mail(files=(), text='Hello, the plan is here.', page=None, to=OURS, **headers):
    made = EmailMessage()
    made['From'], made['To'], made['Subject'], made['Message-ID'] = OUTSIDER, to, 'Plan', '<one@supplier.example>'
    for name, value in headers.items():
        made[name.replace('_', '-')] = value
    made.set_content(text)
    if page is not None:
        made.add_alternative(page, subtype='html')
    for name, data, kind in files:
        made.add_attachment(data, maintype=kind.split('/')[0], subtype=kind.split('/')[1], filename=name)
    return made


def raw(made):
    return made.as_bytes(policy=SMTP)


def written(kind, body, extra=''):
    return (f'From: {OUTSIDER}\r\nTo: {OURS}\r\nSubject: s\r\nMessage-ID: <w@supplier.example>\r\nMIME-Version: 1.0\r\n'
            f'{extra}Content-Type: {kind}\r\n\r\n{body}').encode()


class Arriving(Case):
    def test_each_file_goes_to_the_erp_and_its_line_names_its_part_and_size(self):
        sent = raw(mail([('plan.pdf', PDF, 'application/pdf'), ('नक्शा <1>.pdf', PDF + b'2', 'application/pdf')], page='<p>Hi</p>'))
        said, after, added = self.ask(sent)
        self.assertEqual(said, 'pass')
        self.assertEqual([bytes(v) for v in self.erp.files.values()], [PDF, PDF + b'2'])
        parts = [p.get_filename() for p in email.message_from_bytes(sent, policy=SMTP).walk()]
        self.assertEqual(set(added), {LINE, f'{LINE}-4', f'{LINE}-5'})
        self.assertEqual((parts[4], added[LINE]), ('plan.pdf', str(len(parts))))
        self.assertEqual(added[f'{LINE}-4'], f'{len(PDF)} <p><a href="https://desk.example.com/received-file?id='
                                             f'{hashlib.sha256(PDF).hexdigest()[:43]}">plan.pdf</a> (10 KB)</p>')
        line = added[f'{LINE}-5']
        self.assertTrue(line.isascii() and '<1>' not in line)
        self.assertIn('नक्शा <1>.pdf', html.unescape(line))
        self.assertTrue(after.endswith(sent.split(b'\r\n\r\n', 1)[1]), 'the mail itself is not touched here')
        asked = self.erp.calls('mail_arrivals.finish')[0]
        self.assertEqual((asked['from'], asked['recipients'], asked['message_id']), (OUTSIDER, [OURS], 'one@supplier.example'))

    def test_a_large_file_goes_in_pieces(self):
        big = b'%PDF' + bytes(9 * 1024 * 1024)
        self.assertEqual(self.ask(raw(mail([('big.pdf', big, 'application/pdf')])))[0], 'pass')
        self.assertEqual([len(base64.b64decode(q['data'])) for q in self.erp.calls('mail_arrivals.part')],
                         [4 << 20, 4 << 20, len(big) - (8 << 20)])

    NO = "554 5.7.1 Programs can't be sent to us by email."

    def told(self, sent, **more):
        """'program', or the names of the files the ERP is given to keep."""
        self.erp.asked.clear()
        said = self.ask(sent, **more)[0]
        rows = [row for asked in self.erp.calls('mail_arrivals.finish') for row in asked['files']]
        return 'program' if said == self.NO else (said, [row['name'] for row in rows if not row.get('program')])

    def test_a_program_gets_one_sentence_and_the_log_its_kind(self):
        sent = raw(mail([('Secret plan.exe', b'MZ', 'application/x-msdownload')]))
        self.assertEqual(self.ask(sent)[0], self.NO)
        self.assertEqual((self.filter.counts['refused_program'], self.filter.counts['refused_program_exe']), (1, 1))
        self.assertIn('refused program exe', self.log.getvalue())
        self.assertNotIn('Secret', self.log.getvalue())
        with self.assertRaises(mail_filter.NotAllowed) as caught:
            mail_filter.Erp.told({'ok': False, 'code': 'program', 'kind': 'a name.exe', 'retry': False}, 'x')
        self.assertEqual(str(caught.exception), 'other')

    def test_only_a_virus_needs_the_erp(self):
        sent = raw(mail([('plan.pdf', PDF, 'application/pdf'), ('tool.exe', b'MZ', 'application/octet-stream')]))
        for take in (True, False):
            self.erp.switches['take_files'] = take
            self.filter.beat()
            self.erp.fail = {'mail_arrivals.finish': mail_filter.Refused('infected')}
            self.assertEqual(self.ask(sent)[0], '554 5.7.1 infected')
            for error in (mail_filter.Later('x'), mail_filter.TooSlow('x'), mail_filter.Left('limit')):
                self.erp.fail = {'mail_arrivals.part': error}
                self.assertEqual(self.ask(sent)[0], self.NO, 'it waits for nobody')
            self.erp.fail = {}

    def test_without_taking_files_no_other_mail_asks_the_erp(self):
        self.erp.switches['take_files'] = False
        self.filter.beat()
        self.assertFalse(self.filter.idle())
        self.erp.asked.clear()
        self.erp.fail = {'mail_arrivals.part': mail_filter.Later('x'), 'mail_arrivals.finish': mail_filter.Later('x')}
        for files in ([('plan.pdf', PDF, 'application/pdf')], [], [('a.docm', b'x', 'application/x-y'), ('a.rar', b'Rar!', 'application/x-y')]):
            self.assertEqual(self.ask(raw(mail(files)))[::2], ('pass', {}))
        self.assertEqual(self.erp.asked, [])

    def test_before_the_first_word_of_the_erp_the_refusal_is_on(self):
        self.filter.settings = None
        self.assertEqual(self.told(raw(mail([('tool.exe', b'MZ', 'application/octet-stream')]))), 'program')
        self.assertEqual(self.told(raw(mail([('a.pdf', PDF, 'application/pdf')]))), ('pass', []))

    def test_the_files_of_a_mail_that_stays_whole_are_looked_at(self):
        tool = ('tool.exe', b'MZ', 'application/octet-stream')
        outer = mail()
        outer.add_attachment(mail([tool]))
        many = [(f'{n}.dat', b'x%d' % n, 'application/x-y') for n in range(400)]
        odd = '--q\r\nContent-Type: application/x-y; name=a.%s\r\n\r\nABC\r\n'
        for sent in (raw(outer), raw(mail([('invite.ics', b'BEGIN:VCALENDAR', 'text/calendar'), tool])), raw(mail([*many, tool])),
                     written('multipart/mixed; boundary=q', odd % 'exe')):
            self.assertEqual(self.told(sent), 'program')
        for sent in (raw(mail(many)), written('multipart/mixed; boundary=q', odd % 'dat')):
            self.assertEqual(self.told(sent), ('pass', []))

    def test_only_our_own_mail_comes_back_in_a_delivery_report_without_a_look(self):
        back = ('--q\r\nContent-Type: message/rfc822\r\n\r\nSubject: s\r\nMessage-ID: <ours@example.com>\r\nContent-Type: application/x-y; name=mine.exe\r\n\r\nABC\r\n')
        beside = '--q\r\nContent-Type: application/x-y; name=beside.exe\r\n\r\nABC\r\n'
        report, false = (written('multipart/report; report-type=delivery-status; boundary=q', back + more + '--q--\r\n') for more in ('', beside))
        self.assertEqual(self.told(report, sender=''), 'program', 'nobody here sent that mail')
        for files in ((), [('mine.exe', b'ABC', 'application/x-y')]):
            self.assertEqual(self.told(report, sender=''), 'program', 'what we sent had no file')
            own = mail(files, to=OUTSIDER)
            own.replace_header('Message-ID', '<ours@example.com>')
            self.ask(raw(own), user=OURS, to=(OUTSIDER,), sender=OURS)
        self.assertEqual(self.told(report, sender=''), ('pass', []))
        self.assertEqual(self.told(false, sender=''), 'program', 'beside it')
        self.assertEqual(self.told(report), 'program', 'a report has no sender')
        with mock.patch.object(mail_filter, 'LEFT_MAX', 1):
            self.ask(raw(mail([('plan.pdf', b'%PDF', 'application/pdf')])), user=OURS, to=(OUTSIDER,), sender=OURS)
        self.assertEqual(len(self.filter.left), 1)

    def test_a_program_beside_the_taken_files_is_found(self):
        def made(name, data):
            one = mail(page='<p>see <img src="cid:logo1"></p>')
            one.get_payload()[1].add_related(data, maintype='image', subtype='png', cid='<logo1>', filename=name)
            one.add_attachment(PDF, maintype='application', subtype='pdf', filename='a.pdf')
            return raw(one)
        self.assertEqual(self.told(made('logo.exe', b'MZ')), 'program')
        self.assertEqual(self.told(made('logo.png', PNG)), ('pass', ['a.pdf']))
        self.assertEqual(self.told(written('multipart/mixed; boundary=q', '--q\r\nContent-Type: application/x-msdownload\r\n\r\nMZ\0\0\r\n--q--\r\n')), 'program')

    def test_a_zip_not_looked_at_to_the_end_is_counted(self):
        def zipped(names):
            out = io.BytesIO()
            with zipfile.ZipFile(out, 'w') as archive:
                for number in range(names):
                    archive.writestr(f'{number}.txt', b'')
            return raw(mail([('a.zip', out.getvalue(), 'application/zip')]))
        self.assertEqual(self.told(zipped(5000)), ('pass', ['a.zip']))
        self.assertNotIn('left_partly', self.filter.counts)
        self.assertEqual(self.told(zipped(5001)), ('pass', ['a.zip']))
        self.assertEqual(self.filter.counts['left_partly'], 1)
        self.assertIn('not looked at to the end', self.log.getvalue())

    LOCKED = 'Locked files are not allowed. Unlock it and attach it again.'

    def test_a_locked_file_is_refused_in_both_directions_and_a_locked_pdf_is_not(self):
        locked = bytearray(zipped(**{'plan.pdf': PDF}))
        locked[locked.index(b'PK\1\2') + 8] |= 1
        file, pdf = ('Plans.zip', bytes(locked), 'application/zip'), ('plan.pdf', b'%PDF-1.7 <</Encrypt 5 0 R>>', 'application/pdf')
        self.assertEqual(self.ask(raw(mail([file])))[0], '554 5.7.1 ' + self.LOCKED)
        self.assertEqual((self.filter.counts['refused_locked_archive'], self.filter.counts['refused_locked_archive_zip']), (1, 1))
        for to in (OTHER, OUTSIDER):
            self.assertEqual(self.ask(raw(mail([file])), user=OURS, to=(to,), sender=OURS)[0], '554 5.7.1 locked-file ' + self.LOCKED)
            self.assertEqual(self.ask(raw(mail([('a.exe', b'MZ', 'application/x-y')])), user=OURS, to=(to,), sender=OURS)[0],
                             '554 5.7.1 program-file Programs are not allowed.')
        self.erp.switches = dict.fromkeys(mail_filter.SWITCHES, False)
        self.filter.beat()
        self.assertFalse(self.filter.idle(), 'the table works by itself')
        self.assertEqual(self.ask(raw(mail([file])), user=OURS, to=(OTHER,), sender=OURS)[0], '554 5.7.1 locked-file ' + self.LOCKED)
        self.assertEqual(self.ask(raw(mail([pdf])), user=OURS, to=(OTHER,), sender=OURS)[0], 'pass')
        self.assertEqual(self.ask(raw(mail([pdf])))[0], 'pass')
        self.filter.settings = None
        self.assertEqual(self.ask(raw(mail([file])), user=OURS, to=(OTHER,), sender=OURS)[0], '554 5.7.1 locked-file ' + self.LOCKED)
        self.erp.rule = {'refused': ['locked_pdf', 'nonsense'], 'more': ['dwg']}
        self.filter.beat()
        self.assertEqual(self.filter.rule(), {'refused': ['locked_pdf'], 'more': ['dwg']})
        self.assertEqual(self.ask(raw(mail([file])))[0], 'pass')
        self.assertEqual(self.ask(raw(mail([pdf])))[0], '554 5.7.1 ' + self.LOCKED)

    def test_an_encrypted_mail_is_no_locked_file(self):
        text = '-----BEGIN PGP MESSAGE-----\r\n\r\nabc\r\n-----END PGP MESSAGE-----\r\n'
        whole = (f'--q\r\nContent-Type: application/pgp-encrypted\r\n\r\nVersion: 1\r\n--q\r\nContent-Type: application/octet-stream; name=encrypted.asc\r\n\r\n'
                 f'{text}--q--\r\n')
        self.assertEqual(self.ask(written('multipart/encrypted; boundary=q', whole))[0], 'pass')
        self.assertEqual(self.ask(written('text/plain', text))[0], 'pass')
        self.assertEqual(self.ask(written('multipart/mixed; boundary=q', whole))[0], '554 5.7.1 ' + self.LOCKED, 'a file of its own')

    def test_a_mail_of_ours_that_cannot_be_read_goes_and_is_counted(self):
        sent = written('multipart/mixed; boundary=q', '--q\r\nContent-Type: application/json' + '\r\n    "a": "b",' * 700 + '\r\n\r\nabc\r\n--q--\r\n')
        self.erp.switches = dict.fromkeys(mail_filter.SWITCHES, False)
        self.filter.beat()
        self.assertEqual(self.ask(sent, user=OURS, to=(OTHER,), sender=OURS)[0], 'pass')
        self.assertEqual(self.filter.counts['left_partly'], 1)

    def test_with_the_table_open_a_program_arrives(self):
        self.erp.rule = {'refused': []}
        self.filter.beat()
        outer = mail()
        outer.add_attachment(mail([('tool.exe', b'MZ', 'application/octet-stream')]))
        self.assertEqual(self.told(raw(outer)), ('pass', []))

    def test_two_numbers_are_never_the_same_for_the_erp(self):
        self.told(raw(mail([(f'{n}.pdf', PDF + bytes([n]), 'application/pdf') for n in range(5)] + [('a.exe', b'MZ', 'application/x-y')])))
        self.assertEqual([row['number'] for row in self.erp.calls('mail_arrivals.finish')[0]['files']], [0, 1, 2, 3, 4, 5])

    def test_mails_that_must_stay_whole(self):
        part = '--q\r\nContent-Type: application/pdf; name=a.pdf\r\n\r\nABC\r\n--q--\r\n'
        inner = mail()
        inner.add_attachment(mail([('in.pdf', PDF, 'application/pdf')]))
        whole = {
            'signed': written('multipart/signed; protocol="application/pkcs7-signature"; boundary=q', part),
            'sealed': written('multipart/encrypted; protocol="application/pgp-encrypted"; boundary=q', part),
            'smime': written('application/pkcs7-mime; name=smime.p7m', 'QUJD', 'Content-Transfer-Encoding: base64\r\n'),
            'report': written('multipart/report; report-type=delivery-status; boundary=q', part),
            'invitation': raw(mail([('invite.ics', b'BEGIN:VCALENDAR', 'text/calendar')])),
            'outlook': raw(mail([('winmail.dat', b'\x78\x9f\x3e\x22aaa', 'application/ms-tnef')])),
            'a mail inside': raw(inner),
            'pgp in the text': raw(mail([('x.pdf', PDF, 'application/pdf')], text='-----BEGIN PGP MESSAGE-----\n\nabc')),
            'no end mark': written('multipart/mixed; boundary=q', part.replace('--q--', '')),
            'too many parts': raw(mail([(f'{n}.pdf', b'%PDF' + bytes([n]), 'application/pdf') for n in range(60)])),
            'bad base64': written('multipart/mixed; boundary=q', '--q\r\nContent-Type: application/pdf; name=a.pdf\r\n'
                                  'Content-Transfer-Encoding: base64\r\n\r\nQUJ*D\r\n--q--\r\n'),
        }
        for name, sent in whole.items():
            said, after, added = self.ask(sent)
            self.assertEqual((said, added), ('pass', {}), name)
            self.assertEqual(after.split(b'\r\n\r\n', 1)[1], sent.split(b'\r\n\r\n', 1)[1], name)
        self.assertEqual(self.erp.files, {})

    def test_the_picture_in_the_text_stays_and_a_file_not_taken_too(self):
        made = mail(page='<p>see <img src="cid:logo1"></p>')
        made.get_payload()[1].add_related(PNG, maintype='image', subtype='png', cid='<logo1>', filename='logo.png')
        made.add_attachment(PDF, maintype='application', subtype='pdf', filename='a.pdf')
        made.add_attachment(b'x', maintype='application', subtype='octet-stream', filename='tool.docm')
        self.erp.left = {'tool.docm'}
        _, _, added = self.ask(raw(made))
        self.assertEqual(sorted(added), [LINE, f'{LINE}-6'])
        self.assertEqual([r['name'] for r in self.erp.calls('mail_arrivals.finish')[0]['files']], ['a.pdf', 'tool.docm'])

    def test_when_the_erp_does_not_answer_the_sender_tries_again_but_only_with_files(self):
        sent = raw(mail([('plan.pdf', PDF, 'application/pdf')]))
        for call in ('mail_arrivals.part', 'mail_arrivals.finish'):
            self.erp.fail = {call: mail_filter.Later('x')}
            said, _, added = self.ask(sent)
            self.assertEqual((said, added), ('451 4.3.0 later', {}))
        self.erp.fail = {'mail_arrivals.finish': mail_filter.Refused('infected')}
        self.assertEqual(self.ask(sent)[0], '554 5.7.1 infected')
        self.filter.settings = None
        self.assertEqual((self.ask(sent)[0], self.filter.counts['left_unknown']), ('pass', 1), 'before the first word of the ERP')

    def test_switched_off_nothing_is_taken(self):
        self.erp.switches.update(take_files=False)
        self.erp.rule = {'refused': []}
        self.filter.beat()
        self.assertEqual(self.ask(raw(mail([('plan.pdf', PDF, 'application/pdf')])))[2], {})
        self.assertEqual(self.erp.files, {})

    def one(self, head, body='ABC', above='multipart/mixed'):
        return self.told(written(f'{above}; boundary=q', f'--q\r\n{head}\r\n\r\n{body}\r\n--q--\r\n'))

    def test_every_name_a_file_has_counts(self):
        kind = 'Content-Type: application/x-y'
        for head in (f'{kind}\r\nContent-Disposition: attachment; filename="a.pdf"; filename*=UTF-8\'\'a.js',
                     f'{kind}\r\nContent-Disposition: attachment; filename="a.pdf"; filename="a.js"',
                     f'{kind}; name=a.js\r\nContent-Disposition: attachment; filename=a.pdf',
                     f'{kind}; name=a.pdf\r\nContent-Disposition: attachment; filename=a.js',
                     f'{kind}\r\nContent-Disposition: attachment; filename=a.pdf\r\nContent-Disposition: attachment; filename=a.js',
                     f'{kind}; name="=?x-nobody?B?YS5qcw==?="', f'{kind}; name="=?utf-8?Q?a=2Ejs?="', f"{kind}; name*=x-nobody''a%2Ejs",
                     f'{kind}; name*0="a."; name*1="js"', f'{kind}; name*{"0" * 5000}="a."; name*1="js"', f'{kind}; name="=?utf-8?B?YS4=?= =?utf-8?B?anM=?="',
                     f"{kind}; name*=\x00''a.js", f'{kind}; name = "a\\.js"', f'{kind}; name=a.js (a plan)', f'{kind}; name="a%2Ejs"', f'{kind};\r\n name=\r\n a.js',
                     f'{kind}; name*{"7" * 5000}=a.js', f'{kind}; name{" " * 5000}=a.js', f'{kind}; name="{"x" * 400}.bat"', f'{kind}; x={"y" * 9000}; name=a.pdf'):
            self.assertEqual(self.one(head), 'program', head[:200])
        hindi = '%E0%A4%95' * 199
        pieces = ''.join(f"; filename*{n}*={hindi[at:at + 60]}" for n, at in enumerate(range(0, len(hindi), 60)))
        self.assertEqual(self.one(f"{kind}\r\nContent-Disposition: attachment{pieces.replace('=', '=UTF-8' + chr(39) * 2, 1)}.pdf")[0], 'pass', 'a long name of ours')

    def test_a_file_that_does_not_decode_is_read_as_a_lenient_program_does(self):
        page = ('--q\r\nContent-Type: text/html\r\n\r\n<img src="cid:l1">\r\n--q\r\nContent-Type: image/png; name=%s\r\nContent-ID: <l1>\r\n'
                'Content-Transfer-Encoding: base64\r\n\r\nTVq*QAAM=\r\n--q--\r\n')
        for name in ('a.js', 'a.png'):
            self.assertEqual(self.told(written('multipart/mixed; boundary=q', page % name)), 'program', name)
        self.assertEqual(self.one('Content-Type: application/x-y; name=a.pdf\r\nContent-Transfer-Encoding: base64', 'TVq*QAAM='), 'program')

    def test_one_odd_part_hides_none_of_the_others(self):
        for odd in ("name*=\x00''x", 'name*' + '7' * 5000 + '=x', 'name' + ' ' * 5000 + '=x', 'name="' + '\\' * 5000, 'x="' + ';' * 8000):
            parts = f'--q\r\nContent-Type: application/x-y; {odd}\r\n\r\nABC\r\n--q\r\nContent-Type: application/x-y; name=b.exe\r\n\r\nMZ\r\n--q--\r\n'
            for above in ('multipart/signed; protocol="x"', 'multipart/mixed'):
                self.assertEqual(self.told(written(above + '; boundary=q', parts)), 'program', (above, odd[:9]))
        deep = ''.join(f'Content-Type: multipart/mixed; boundary=b{n}\r\n\r\n--b{n}\r\n' for n in range(1200))
        self.assertEqual(self.told(written('multipart/mixed; boundary=q', f'--q\r\n{deep}Content-Type: application/x-y; name=b.exe\r\n\r\nMZ\r\n')), 'program')
        self.assertIn('refused_program_unreadable', self.filter.counts)

    def test_a_part_that_only_says_it_is_a_mail_is_a_file(self):
        coded = 'Content-Transfer-Encoding: base64'
        inner = base64.b64encode(raw(mail([('in.exe', b'MZ', 'application/x-y')]))).decode()
        for head, body in ((f'Content-Type: message/rfc822; name="a.js"\r\n{coded}', 'dmFyIGE7'), (f'Content-Type: message/rfc822\r\n{coded}', 'TVqQAAM='),
                           ('Content-Type: message/rfc822', 'MZ\0\0'), ('Content-Type: message/partial; id=x; number=1; name=a.js', 'ABC'),
                           ('Content-Type: message/external-body; name=a.js', 'Subject: s\r\n\r\nABC'), (f'Content-Type: message/rfc822\r\n{coded}', inner)):
            self.assertEqual(self.one(head, body), 'program', head)
        self.assertEqual(self.one('Content-Type: message/rfc822', 'Subject: s\r\n\r\nHello'), ('pass', []))

    def test_a_link_that_travels_on_is_told_to_the_erp_until_it_took_it(self):
        self.ask(raw(mail(text='see ' + INSIDE)))
        self.erp.fail = {'mail_arrivals.beat': mail_filter.Later('x')}
        self.assertFalse(self.filter.beat())
        self.erp.fail = {}
        self.assertTrue(self.filter.beat())
        told = self.erp.calls('mail_arrivals.beat')[-1]['carried']
        self.assertEqual(told, [{'links': [hashlib.sha256(ID.encode()).hexdigest()], 'recipients': [OURS], 'by': '', 'quoted': []}])
        self.assertNotIn(ID, json.dumps(told))
        self.filter.beat()
        self.assertEqual(self.erp.calls('mail_arrivals.beat')[-1]['carried'], [])


class Sending(Case):
    BLOCK, PAGE = '[files 1]\nplan.pdf', '<div data-files="1"><p>plan.pdf</p></div>'

    def setUp(self):
        super().setUp()
        self.erp.answer = {'ok': True, 'replace': {
            'text': {'find': self.BLOCK, 'put': 'plan.pdf https://desk.example.com/file-link#AAA'},
            'html': {'find': self.PAGE, 'put': '<p><a href="https://desk.example.com/file-link#AAA">plan.pdf – π</a></p>'}},
            'swap': [{'find': INSIDE, 'put': 'https://desk.example.com/file-link#B&1'}]}

    def send(self, made, to=('client@outside.example',), user=OURS):
        return self.ask(raw(made), user=user, to=to, sender=OURS)

    def with_block(self, **more):
        return mail(text=f'Hello\n{INSIDE}\n{self.BLOCK}\n', page=f'<p>Héllo</p><a href="{INSIDE}">x</a>{self.PAGE}',
                    X_Cloud_Files='ref-1', X_Cloud_Inside_Links='checked', **more)

    def test_the_recipients_lines_come_in_and_our_headers_go(self):
        said, after, _ = self.send(self.with_block())
        self.assertEqual(said, 'pass')
        self.assertNotIn(b'x-cloud-', after.lower())
        got = email.message_from_bytes(after, policy=SMTP)
        text = got.get_body(('plain',)).get_content().replace('\r\n', '\n')
        page = got.get_body(('html',)).get_content()
        self.assertEqual(text, 'Hello\nhttps://desk.example.com/file-link#B&1\nplan.pdf https://desk.example.com/file-link#AAA\n')
        self.assertIn('Héllo', page)
        self.assertIn('plan.pdf – π', page)
        self.assertIn('file-link#B&amp;1', page)
        self.assertNotIn('received-file', text + page)
        self.assertNotIn(b'\n', after.replace(b'\r\n', b''), 'a bare line end breaks the signature')
        self.assertLessEqual(max(map(len, after.split(b'\r\n'))), 998)
        asked = self.erp.calls('mail_server.lines')[0]
        self.assertEqual((asked['sender'], asked['from'], asked['recipients'], asked['reference'], asked['message_id']),
                         (OURS, OURS, ['client@outside.example'], 'ref-1', 'one@supplier.example'))

    def test_a_mail_of_one_text_only(self):
        said, after, _ = self.send(mail(text=f'Hello\n{self.BLOCK}\n', X_Cloud_Files='ref-1'))
        got = email.message_from_bytes(after, policy=SMTP)
        self.assertEqual((said, got.get_content().replace('\r\n', '\n')), ('pass', 'Hello\nplan.pdf https://desk.example.com/file-link#AAA\n'))

    def test_every_other_byte_stays(self):
        made = self.with_block()
        made.add_attachment(PNG, maintype='image', subtype='png', cid='<x>', disposition='inline')
        sent = raw(made)
        _, after, _ = self.send(made)
        self.assertEqual(sent.split(b'image/png')[1], after.split(b'image/png')[1])

    def test_an_unfinished_block_never_leaves(self):
        for made in (mail(text='Hello', X_Cloud_Files='ref-1'),
                     mail(text=self.BLOCK, page='<p>no block</p>', X_Cloud_Files='ref-1')):
            self.assertEqual(self.send(made)[0], '554 5.7.1 block-missing')
        sealed = written('multipart/signed; protocol="application/pkcs7-signature"; boundary=q',
                         '--q\r\n\r\nABC\r\n--q--\r\n', 'X-Cloud-Files: ref-1\r\n')
        self.assertEqual(self.ask(sealed, user=OURS, to=['c@outside.example'])[0], '554 5.7.1 cannot-change')
        signature = '--q\r\nContent-Type: application/pkcs7-signature; name=smime.p7s\r\nContent-Disposition: attachment;\r\n filename=smime.p7s\r\n\r\nQUJD\r\n--q--\r\n'
        for first, word in (('Content-Type: text/plain\r\n\r\nname=x', 'cannot-change'),
                            ('Content-Type: application/pdf; name=a.pdf\r\n\r\nABC', 'cannot-change ' + mail_filter.file_rule.UNCHECKED_TEXT)):
            signed = written('multipart/signed; protocol="application/pkcs7-signature"; boundary=q', f'--q\r\n{first}\r\n{signature}', 'X-Cloud-Files: ref-1\r\n')
            self.erp.switches.update(refuse_files=False, refuse_files_inside=False)
            self.filter.beat()
            self.assertEqual(self.ask(signed, user=OURS, to=['c@outside.example'])[0], '554 5.7.1 ' + word, first)
        self.erp.fail = {'mail_server.lines': mail_filter.Later('x')}
        self.assertEqual(self.send(self.with_block())[0], '451 4.3.0 later')
        self.erp.fail = {'mail_server.lines': mail_filter.Refused('recipients-differ')}
        self.assertEqual(self.send(self.with_block())[0], '554 5.7.1 recipients-differ')
        self.erp.fail = {}
        self.filter.settings = None
        self.assertEqual(self.send(self.with_block())[0], '451 4.3.0 later')
        self.erp.switches['put_links'] = False
        self.filter.beat()
        self.assertEqual(self.send(self.with_block())[0], '554 5.7.1 not-available')

    def test_an_attached_file_to_an_outsider_is_refused_however_it_is_packed(self):
        inner = mail()
        inner.add_attachment(mail())
        signed = written('multipart/signed; protocol="application/pkcs7-signature"; boundary=q',
                         '--q\r\nContent-Type: application/pdf; name=a.pdf\r\n\r\nABC\r\n--q\r\n'
                         'Content-Type: application/pkcs7-signature; name=smime.p7s\r\n\r\nQUJD\r\n--q--\r\n')
        for name, sent in (('plain', raw(mail([('a.pdf', PDF, 'application/pdf')]))), ('a mail', raw(inner)), ('signed', signed),
                           ('no end mark', written('multipart/mixed; boundary=q', '--q\r\nContent-Type: application/pdf; name=a.pdf\r\n\r\nA\r\n'))):
            self.assertEqual(self.ask(sent, user=OURS, to=['c@outside.example'])[0], '554 5.7.1 attached-files', name)
            self.assertEqual(self.ask(sent, user=OURS, to=[OTHER])[0], self.INSIDE, name + ' among us')
        for name, sent in (('invitation', raw(mail([('i.ics', b'BEGIN:VCALENDAR', 'text/calendar')]))), ('text', raw(mail()))):
            self.assertEqual(self.ask(sent, user=OURS, to=['c@outside.example'])[0], 'pass', name)
        self.erp.switches['refuse_files'] = False
        self.filter.beat()
        self.assertEqual(self.ask(signed, user=OURS, to=['c@outside.example'])[0], 'pass')

    INSIDE = '554 5.7.1 attached-inside Send the file as a link.'

    def test_an_attached_file_to_a_colleague_has_a_switch_and_a_list_of_its_own(self):
        file = raw(mail([('a.pdf', PDF, 'application/pdf')]))
        out, both = ['c@outside.example'], [OTHER, 'c@outside.example']
        name, domain = OURS.split('@')
        for refuse, inside, listed, answers in (
                (False, False, [], ('pass', 'pass', 'pass')),
                (False, True, [], (self.INSIDE, 'pass', self.INSIDE)),
                (False, True, [OURS.upper()], ('pass', 'pass', 'pass')),
                (False, True, [name], ('pass', 'pass', 'pass')),
                (False, True, [name + '@outside.example', 'x' + name, domain], (self.INSIDE, 'pass', self.INSIDE)),
                (True, False, [], ('pass', '554 5.7.1 attached-files', '554 5.7.1 attached-files')),
                (True, True, [OURS], ('pass', '554 5.7.1 attached-files', '554 5.7.1 attached-files'))):
            self.erp.switches.update(refuse_files=refuse, refuse_files_inside=inside)
            self.erp.may_attach = listed
            self.filter.beat()
            self.assertEqual(tuple(self.ask(file, user=OURS, to=to)[0] for to in ([OTHER], out, both)), answers, (refuse, inside, listed))
        self.erp.may_attach = []
        self.filter.beat()
        self.assertEqual(self.ask(raw(mail()), user=OURS, to=[OTHER])[0], 'pass')
        self.assertNotEqual(self.ask(file)[0], self.INSIDE, 'a mail that arrives is not refused by it')
        legal = raw(mail([('a.pdf', PDF, 'application/pdf')], X_Cloud_Full_Copy='FC-1'))
        self.assertEqual(self.ask(legal, user=OURS, to=both)[0], 'pass', 'the ERP decides about a full copy')
        self.assertEqual(len(self.erp.calls('mail_server.lines')), 1)

    def test_a_small_picture_in_the_text_may_stay_a_large_one_not(self):
        for size, said in ((900, 'pass'), (1100, '554 5.7.1 attached-files')):
            made = mail(page='<img src="cid:logo1">')
            made.get_payload()[1].add_related(bytes(size), maintype='image', subtype='png', cid='<logo1>', filename='logo.png')
            self.assertEqual(self.send(made)[0], said, size)

    def test_a_full_copy_for_a_legal_reason_only_with_the_erps_yes(self):
        made = mail([('a.pdf', PDF, 'application/pdf')], X_Cloud_Full_Copy='FC-1')
        said, after, _ = self.send(made)
        self.assertEqual(said, 'pass')
        self.assertNotIn(b'x-cloud-', after.lower())
        asked = self.erp.calls('mail_server.lines')[0]
        self.assertEqual((asked['full_copy'], asked['attachments']), ('FC-1', [
            {'name': 'a.pdf', 'size': len(PDF), 'sha256': hashlib.sha256(PDF).hexdigest()}]))
        self.erp.fail = {'mail_server.lines': mail_filter.Refused('full-copy-refused')}
        self.assertEqual(self.send(made)[0], '554 5.7.1 full-copy-refused')

    def test_an_inside_link_to_an_outsider_needs_the_apps_word(self):
        self.assertEqual(self.send(mail(text=INSIDE))[0], '554 5.7.1 inside-link')
        self.filter.beat()
        self.assertEqual(self.send(mail(text=INSIDE), to=[OTHER])[0], 'pass')
        self.filter.beat()
        carried = self.erp.calls('mail_arrivals.beat')[-1]['carried'][-1]
        self.assertEqual((carried['by'], carried['recipients']), (OURS, [OTHER]), 'who shares it with whom')
        said, after, _ = self.send(mail(text=INSIDE, X_Cloud_Inside_Links='checked'))
        self.assertEqual((said, b'X-Cloud' in after), ('pass', False))
        self.erp.switches['check_inside_links'] = False
        self.filter.beat()
        self.assertEqual(self.send(mail(text=INSIDE))[0], 'pass')

    def test_the_erp_mails_a_payslips_link_to_the_employees_address_outside(self):
        """The ERP's own mail (`file_links/erp_mail_rules.py`), as its queue writes it."""
        block = f'<div><a href="{INSIDE}">Payslip.pdf</a></div>'
        for to_outside, said in ((True, 'pass'), (False, '554 5.7.1 inside-link')):
            made = erp_mail_rules.with_links(raw(mail(text='Your payslip is ready.')).decode(), block, INSIDE, to_outside=to_outside)
            now, after, _ = self.send(email.message_from_string(made, policy=SMTP))
            self.assertEqual(now, said)
            if to_outside:
                self.assertIn(ID, email.message_from_bytes(after, policy=SMTP).get_content(), 'the link is in it')
                self.assertNotIn(b'X-Cloud', after)

    def test_the_outsiders_address_is_told_too_but_is_no_inside_link(self):
        link = 'https://desk.example.com/file-link#' + ID
        self.assertEqual(self.send(mail(text=link))[0], 'pass', 'an outsider may have it')
        self.filter.beat()
        self.assertEqual(self.erp.calls('mail_arrivals.beat')[-1]['carried'][-1]['links'], [hashlib.sha256(ID.encode()).hexdigest()])

    def test_a_reply_says_which_links_stand_only_in_its_quote(self):
        answer, link = {'In_Reply_To': '<m1@x.example>'}, f'<a href="{INSIDE}">x</a>'
        for text, page, subject, more, quoted in (
                (f'ok\n\n> {INSIDE}\n', None, 'Re: Plan', answer, True), (f'{INSIDE}\n\n> old\n', None, 'Re: Plan', answer, False),
                (f'ok\n> {INSIDE}\n> more\n', f'<p>ok</p><blockquote>{link}</blockquote>', 'Re: Fwd: Plan', answer, True),
                ('here', f'<p>{link}</p><blockquote>old</blockquote>', 'Re: Plan', answer, False),
                ('ok', f'<p>ok</p><div id="divRplyFwdMsg">From: x</div>{link}', 'Re: Plan', answer, True),
                (f'ok\nWrote somebody:\n{INSIDE}', None, 'Re: Plan', answer, True),       # a quote nobody marked: not shared by mistake
                (f'ok\n> {INSIDE}\n', None, 'Fwd: Plan', answer, False), (f'see\n> {INSIDE}\n', None, 'Plan', {}, False)):
            with self.subTest(text=text, page=page, subject=subject):
                made = mail(text=text, page=page, **more)
                made.replace_header('Subject', subject)
                self.assertEqual(self.send(made, to=[OTHER])[0], 'pass')
                self.filter.beat()
                told = self.erp.calls('mail_arrivals.beat')[-1]['carried'][-1]
                self.assertEqual(told['quoted'], told['links'] if quoted else [])
                self.assertEqual(len(told['links']), 1)

    def test_the_sender_s_own_list_of_files_leaves_with_no_mail(self):
        one, two = b'X-Cloud-Draft-Files: b25l\r\n', b'x-cloud-draft-files: dHdv\r\n'
        plain, files = raw(mail(text='Hello')), raw(self.with_block())
        self.erp.asked.clear()
        for to in ('client@outside.example', OTHER):
            said, after, _ = self.ask(one + plain.replace(b'Subject:', two + b'Subject:', 1), user=OURS, to=[to])
            self.assertEqual((said, after), ('pass', plain))
        self.assertEqual(self.erp.asked, [], 'it asks for nothing')
        said, after, _ = self.ask(one + two + files, user=OURS, to=['client@outside.example'])
        self.assertEqual((said, b'x-cloud-' in after.lower()), ('pass', False))
        arriving = one + plain
        self.assertEqual(self.ask(arriving)[1], arriving)
        for name in self.erp.switches:
            self.erp.switches[name] = name == 'take_files'
        self.filter.beat()
        self.assertEqual(self.ask(one + plain, user=OURS, to=['client@outside.example'])[1], plain, 'whatever is switched on')

    def test_a_stranger_s_header_of_ours_is_left_and_means_nothing(self):
        sent = raw(self.with_block())
        said, after, _ = self.ask(sent)
        self.assertEqual((said, self.erp.calls('mail_server.lines')), ('pass', []))
        self.assertIn(b'X-Cloud-Files: ref-1', after)

    def test_the_log_holds_no_address_name_or_link(self):
        self.send(self.with_block())
        self.send(mail([('secret-plan.pdf', PDF, 'application/pdf')]))
        self.ask(raw(mail([('secret-plan.pdf', PDF, 'application/pdf')], text=INSIDE)))
        said = self.log.getvalue()
        self.assertIn('attached-files', said)
        for word in ('@', 'secret-plan', 'file-link', 'received-file', 'ref-1', 'Plan'):
            self.assertNotIn(word, said)


SLOW = """import sys, time
sys.stdin.read()
time.sleep(60)
"""
PUNY = b'a' * 1000 + b'-' + b'b' * (4 << 20)


def hostile():
    """Mails made to be slow or impossible to read."""
    part = '--q\r\nContent-Type: {}\r\n\r\n'
    head = b'Subject: s\r\nMIME-Version: 1.0\r\n'
    return {
        'a folded line without end': head + b'X-Long: a\r\n' + b' b\r\n' * (2 << 20) + b'Content-Type: application/pdf; name=a.pdf\r\n\r\nA',
        'the same in a part': written('multipart/mixed; boundary=q', '--q\r\nX-Long: a\r\n' + ' b\r\n' * (2 << 20) +
                                      'Content-Type: application/pdf; name=a.pdf\r\n\r\nA\r\n--q--\r\n'),
        'punycode': written('multipart/mixed; boundary=q', part.format('text/plain; charset=punycode') + PUNY.decode() +
                            '\r\n' + part.format('application/pdf; name=a.pdf') + 'A\r\n--q--\r\n'),
        'a charset with a nul': written('multipart/mixed; boundary=q', part.format("text/plain; charset*=utf-8''utf%00-8") + 'x\r\n' +
                                        part.format('application/pdf; name=a.pdf') + 'A\r\n--q--\r\n'),
        'a million boundaries': written('multipart/mixed; boundary=q', '--q\r\n' * (1 << 20) + '--q--\r\n name=a'),
        'many parameters': written('multipart/mixed; boundary=q' + ';a="' * 15000, part.format('application/pdf; name=a.pdf') + 'A\r\n--q--\r\n'),
    }


@unittest.skipUnless(hasattr(__import__('os'), 'memfd_create'), 'the limits are the ones of Linux')
class Heavy(Case):
    UNCHECKED = "This file can't be checked. Send it another way."

    """No mail holds up the others, and no mail waits for ever."""

    def slow(self, seconds=1):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / 'slow.py'
        path.write_text(SLOW)
        for name, value in (('READER', str(path)), ('READ_SECONDS', seconds), ('READ_SECONDS_SENT', seconds)):
            patch = mock.patch.object(mail_filter, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def test_mails_made_to_be_slow_pass_whole_and_an_ordinary_one_beside_them_does_not_wait(self):
        plain = raw(mail([('plan.pdf', PDF, 'application/pdf')]))
        for name, sent in hostile().items():
            began = time.monotonic()
            said, after, added = self.ask(sent)
            # A line of 45 KB that names a file is written by no mail program.
            wanted = "554 5.7.1 Programs can't be sent to us by email." if name == 'many parameters' else 'pass'
            self.assertEqual((said, bool(added)), (wanted, False), name)
            self.assertLess(time.monotonic() - began, 15, name)
            self.assertTrue(self.ask(sent, user=OURS, to=['c@outside.example'])[0][:3] in ('554', '451'), name + ', leaving')
        waited, threads = [], [threading.Thread(target=self.ask, args=(sent,)) for sent in list(hostile().values()) * 3]
        for thread in threads:
            thread.start()
        for _ in range(5):
            began = time.monotonic()
            self.assertEqual(self.ask(raw(mail()))[0], 'pass')
            self.assertEqual(self.ask(raw(mail(text='Hello')), user=OURS, to=['c@outside.example'])[0], 'pass')
            waited.append(time.monotonic() - began)
        for thread in threads:
            thread.join()
        self.assertLess(max(waited), 20)
        self.assertEqual(len(self.ask(plain)[2]), 2, 'afterwards files are taken again')
        self.assertEqual((self.filter.room.held, self.filter.room.work, self.filter.room.free), (0, 0, mail_filter.PLACES))

    def test_a_program_beside_a_zip_that_unfolds_to_very_much_is_found(self):
        def packed(**files):
            out = io.BytesIO()
            with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as archive:
                for name, data in files.items():
                    archive.writestr(name, data)
            return out.getvalue()
        for inner in (packed(a=bytes(60 << 20)), packed(a=packed(b=packed(c=bytes(60 << 20)))), b'PK\3\4' + bytes(60 << 20)):
            sent = raw(mail([('Plans.zip', packed(a=inner, b=inner, c=b'MZ\0\0'), 'application/zip')]))
            begin = time.monotonic()
            self.assertEqual(self.ask(sent)[0], "554 5.7.1 Programs can't be sent to us by email.")
            self.assertLess(time.monotonic() - begin, 5)
        large = random.Random(1).randbytes(20 << 20)
        sent = raw(mail([('Delivery.zip', packed(a=packed(plan=large, setup=b'MZ\0\0')), 'application/zip')]))
        signed = sent.replace(b'multipart/mixed', b'multipart/signed', 1)
        self.assertNotEqual(signed, sent)
        for one in (sent, signed):
            self.assertEqual(self.ask(one)[0], "554 5.7.1 Programs can't be sent to us by email.", 'a zip of 20 MB in a zip')

    def test_what_is_not_read_in_time_or_ends_badly(self):
        self.slow()
        file = raw(mail([('plan.pdf', PDF, 'application/pdf')]))
        self.assertEqual(self.ask(file)[0], 'pass')
        self.assertEqual(self.filter.counts['left_slow'], 1)
        self.assertEqual([self.ask(file, user=OURS, to=['c@outside.example'])[0] for _ in range(3)],
                         ['451 4.3.0 later'] * 2 + ['554 5.7.1 cannot-change ' + self.UNCHECKED], 'a busy hour refuses no mail at once')
        self.assertEqual(self.ask(file, user=OURS, to=[OTHER])[0], '451 4.3.0 later')
        self.erp.switches['refuse_files_inside'] = False
        self.filter.beat()
        self.assertEqual(self.ask(file, user=OURS, to=[OTHER, 'third@example.com'])[0], '451 4.3.0 later', 'the table asks for the look')
        self.erp.rule = {'refused': []}
        self.filter.beat()
        self.assertEqual(self.ask(file, user=OURS, to=[OTHER])[0], 'pass', 'no rule asks about it')
        self.assertEqual(self.ask(raw(mail(X_Cloud_Files='ref-1')), user=OURS, to=[OTHER])[0], '451 4.3.0 later')
        with mock.patch.object(mail_filter, 'READER', '/nothing'):
            self.assertEqual(self.ask(raw(mail(X_Cloud_Files='ref-1')), user=OURS, to=[OTHER])[0], '554 5.7.1 cannot-change')
        self.erp.switches.update(refuse_files=False, check_inside_links=False)
        self.filter.beat()
        said, after, _ = self.ask(b'X-Cloud-Draft-Files: b25l\r\n' + file, user=OURS, to=['c@outside.example'])
        self.assertEqual((said, after), ('pass', file), 'our own header leaves with no mail')

    def test_a_mistake_of_ours_is_met_once_not_for_ever(self):
        self.erp.switches['refuse_files_inside'], self.erp.rule = False, {'refused': []}
        self.filter.beat()
        file = raw(mail([('plan.pdf', PDF, 'application/pdf')]))
        with mock.patch.object(mail_filter.Filter, 'read', side_effect=ValueError('plan.pdf')):
            self.assertEqual(self.ask(file)[0], 'pass')
            self.assertEqual(self.ask(file, user=OURS, to=['c@outside.example'])[0], '554 5.7.1 cannot-change ' + self.UNCHECKED)
            self.assertEqual(self.ask(file, user=OURS, to=[OTHER])[0], 'pass')
        self.assertEqual(self.filter.counts['left_error'], 2)
        self.assertNotIn('plan.pdf', self.log.getvalue())

    def test_a_place_is_waited_for_only_so_long_and_each_sort_has_its_own(self):
        self.erp.switches['refuse_files_inside'] = False
        self.filter.beat()
        file = raw(mail([('plan.pdf', PDF, 'application/pdf')]))
        self.filter.room.free['files'] = 0
        with mock.patch.object(mail_filter, 'PLACE_SECONDS', 0.5):
            self.assertEqual((self.ask(file)[0], self.filter.counts['left_busy']), ('pass', 1))
            self.assertEqual(self.ask(raw(mail(text=INSIDE)))[0], 'pass')
            self.assertEqual(self.filter.counts['left_busy'], 1, 'a mail without files has a place')
            self.filter.room.free['sent'] = 0
            self.assertEqual(self.ask(file, user=OURS, to=['c@outside.example'])[0], '451 4.3.0 later')
            self.assertEqual(self.ask(file, user=OURS, to=[OTHER])[0], '451 4.3.0 later', 'the table asks for the look')
            self.assertEqual(self.ask(raw(mail()), user=OURS, to=[OTHER])[0], 'pass', 'a mail without a file')
            self.filter.settings = None
            self.assertEqual(self.ask(file, user=OURS, to=[OTHER])[0], '451 4.3.0 later', 'the table that ships asks too')
            self.erp.rule = {'refused': []}
            self.filter.beat()
            self.assertEqual(self.ask(file, user=OURS, to=[OTHER])[0], 'pass', 'nothing is refused, so nothing has to be looked at')
            self.erp.rule = {}
            self.filter.beat()
            self.filter.room.free['sent'] = 1
            self.assertEqual(self.ask(file, user=OURS, to=[OTHER])[0], 'pass', 'with a place it is looked at and leaves')

    def test_a_file_that_could_not_be_checked_is_not_taken_as_allowed(self):
        """Nothing else asks for a look: only the table does."""
        self.erp.switches = dict.fromkeys(mail_filter.SWITCHES, False)
        self.filter.beat()
        plain, real = raw(mail([('plan.pdf', PDF, 'application/pdf')])), mail_filter.ask_reader
        for answer in ({'short': True}, {'unchecked': 'memory'}):       # as one that is too slow: a few tries, not for ever
            with mock.patch.object(mail_filter, 'ask_reader', lambda *given, answer=answer: answer if 'short' in answer else {**real(*given), **answer}):
                self.assertEqual([self.ask(plain, user=OURS, to=[OTHER])[0] for _ in range(3)], ['451 4.3.0 later'] * 2 + ['554 5.7.1 cannot-change ' + self.UNCHECKED], answer)
        data = b'\1' + b'\x11\0' * 200001
        marks = b"7z\xbc\xaf'\x1c\0\4" + struct.pack('<IQQI', 0, 0, len(data), zlib.crc32(data)) + data
        crowded = raw(mail([('a.7z', marks, 'application/x-7z-compressed')]))
        self.assertEqual(self.ask(crowded, user=OURS, to=[OTHER])[0], '554 5.7.1 cannot-change ' + self.UNCHECKED)
        both = raw(mail([('a.7z', marks, 'application/x-7z-compressed'), ('a.exe', b'MZ', 'application/x-y')]))
        self.assertEqual(self.ask(both, user=OURS, to=[OTHER])[0], '554 5.7.1 program-file Programs are not allowed.', 'the next file is looked at all the same')
        self.assertNotIn('left_partly', self.filter.counts)
        self.assertEqual((self.ask(crowded)[0], self.filter.counts['left_partly']), ('pass', 1))
        self.assertEqual(self.ask(plain, user=OURS, to=[OTHER])[0], 'pass')

    def test_a_large_mail_without_a_file_is_not_told_about_one(self):
        page = '<meta name="Generator" content="x"><p>' + 'word ' * 250000
        for files, word in (((), 'cannot-change'), ([('plan.pdf', PDF, 'application/pdf')], 'cannot-change ' + self.UNCHECKED)):
            made = raw(mail(files, page=page, X_Cloud_Files='ref-1'))
            self.assertGreater(len(made), mail_filter.SMALL)
            with mock.patch.object(mail_filter, 'READER', '/nothing'):
                self.assertEqual(self.ask(made, user=OURS, to=[OTHER])[0], '554 5.7.1 ' + word)
            with mock.patch.object(mail_filter, 'MAIL_MAX', 1 << 17):
                self.assertEqual(self.ask(made, user=OURS, to=[OTHER])[0], '554 5.7.1 ' + word, 'too large to hold')

    def test_the_memory_for_waiting_mails_has_an_end(self):
        file = raw(mail([('big.pdf', PDF * 50, 'application/pdf')]))
        with mock.patch.object(mail_filter, 'HELD_MAX', 1 << 17):
            self.assertEqual((self.ask(file)[0], self.filter.counts['left_busy']), ('pass', 1))
            self.assertEqual(self.ask(file, user=OURS, to=['c@outside.example'])[0], '451 4.3.0 later')
        with mock.patch.object(mail_filter, 'MAIL_MAX', 1 << 17):
            self.assertEqual((self.ask(file)[0], self.filter.counts['left_large']), ('pass', 1))
            self.assertEqual(self.ask(file, user=OURS, to=['c@outside.example'])[0], '554 5.7.1 attached-files')
        self.assertEqual(self.filter.room.held, 0)

    def test_when_the_mail_server_hangs_up_the_work_stops(self):
        self.slow(30)
        with socket.create_connection(self.server.server_address, 30) as conn:
            for code, data in ((b'O', bytes(12)), (b'M', b'<a@supplier.example>\0'), (b'E', b'')):
                conn.sendall(struct.pack('>I', len(data) + 1) + code + data)
            time.sleep(1)
            self.assertEqual(self.filter.room.free['light'], mail_filter.PLACES['light'] - 1)
        for _ in range(50):
            if self.filter.counts.get('gone'):
                break
            time.sleep(0.1)
        self.assertEqual((self.filter.counts.get('gone'), self.filter.room.free), (1, mail_filter.PLACES))

    def test_files_that_never_fit_into_the_time_stop_no_mail_for_ever(self):
        file = raw(mail([('plan.pdf', PDF, 'application/pdf')]))
        self.erp.fail = {'mail_arrivals.finish': mail_filter.TooSlow('x')}
        self.assertEqual([self.ask(file)[0][:4] for _ in range(4)], ['451 ', '451 ', 'pass', '451 '])
        self.assertEqual(self.filter.counts['left_late'], 1)
        self.erp.fail = {'mail_arrivals.finish': mail_filter.Later('x')}
        self.assertEqual({self.ask(file)[0][:3] for _ in range(4)}, {'451'}, 'without the ERP it waits')

    def test_over_the_hours_limit_files_stay_in_their_mails(self):
        self.erp.fail = {'mail_arrivals.part': mail_filter.Left('limit')}
        self.assertEqual(self.ask(raw(mail([('plan.pdf', PDF, 'application/pdf')])))[::2], ('pass', {}))
        self.assertEqual(self.filter.counts['left_limit'], 1)


class Switches(Case):
    def test_with_every_switch_off_and_an_open_table_no_mail_is_shown(self):
        self.ask(raw(mail()))
        self.assertTrue(self.shown)
        self.erp.switches, self.erp.rule = dict.fromkeys(self.erp.switches, False), {'refused': []}
        self.filter.beat()
        with mock.patch.object(self.filter, 'decide', side_effect=AssertionError):
            sent = raw(mail([('plan.pdf', PDF, 'application/pdf')]))
            self.assertEqual(self.ask(sent), ('pass', sent, {}))
        self.assertFalse(self.shown)

    def test_the_last_known_switches_outlive_a_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            config = {'line': LINE, 'key': 'K' * 40, 'state': folder + '/state.json'}
            one = mail_filter.Filter(config, self.erp)
            self.assertIsNone(one.settings)
            self.erp.switches['take_files'] = False
            self.assertTrue(one.beat())
            two = mail_filter.Filter(config, self.erp)
            self.assertEqual(two.settings, one.settings)
            self.assertEqual((two.on('take_files'), two.on('put_links')), (False, True))
            kept = json.loads(Path(config['state']).read_text())
            self.assertEqual((kept['key'], abs(kept['at'] - time.time()) < 10), (hashlib.sha256(b'K' * 40).hexdigest()[:12], True))
            self.assertNotIn('K' * 40, json.dumps(kept))
            Path(config['state']).write_text('{"switches": 1}')
            self.assertIsNone(mail_filter.Filter(config, self.erp).settings)

    def test_the_reporting_never_ends_silently(self):
        said, real = [], self.filter.beat
        done = threading.Event()

        def beat():
            said.append(1)
            if len(said) == 1:
                raise RuntimeError
            done.set()
            return real()
        with mock.patch.object(self.filter, 'beat', beat), mock.patch.object(self.filter.wake, 'wait', lambda s: time.sleep(0.01)):
            threading.Thread(target=self.filter.beats, daemon=True).start()
            self.assertTrue(done.wait(5))
        self.erp.fail = {'mail_arrivals.beat': RuntimeError('x')}
        self.assertFalse(self.filter.beat())

    def test_a_note_the_erp_could_not_make_is_told_again(self):
        self.ask(raw(mail(text=INSIDE)))
        real = self.erp.good
        with mock.patch.object(self.erp, 'good', lambda *a: dict(real(*a), again=[0])):
            self.assertFalse(self.filter.beat())
        self.assertEqual(self.filter.carried.qsize(), 1)
        self.assertTrue(self.filter.beat())
        self.assertEqual(self.filter.carried.qsize(), 0)


class Attached(unittest.TestCase):
    """What counts as an attached file when that is refused: what it is, not what its label says."""

    def names(self, kind, body, above='multipart/mixed'):
        found = mime.attached(written(f'{above}; boundary=q', f'--q\r\n\r\nHello\r\n--q\r\nContent-Type: {kind}\r\n\r\n{body}\r\n--q--\r\n'))
        return [(name, data) for name, _, data, _ in found]

    def test_a_label_or_a_missing_name_hides_no_file(self):
        self.assertEqual(self.names('application/pdf', '%PDF'), [('', b'%PDF')])
        self.assertEqual(self.names('text/calendar; name=a.pdf', '%PDF'), [('a.pdf', b'%PDF')])
        self.assertEqual(self.names('application/pkcs7-signature; name=a.pdf', '%PDF'), [('a.pdf', b'%PDF')])
        self.assertEqual(self.names('application/pkcs7-mime; name=smime.p7m', '%PDF'), [('smime.p7m', b'%PDF')])
        self.assertEqual(len(self.names('message/delivery-status', 'A: %PDF')), 1)
        large = 'x' * (mime.SIGNATURE_MAX + 1)
        self.assertEqual(len(self.names('application/pgp-signature', large, 'multipart/signed')), 1)

    def test_a_report_hides_no_file_either(self):
        report = 'multipart/report; report-type=delivery-status'
        self.assertEqual(self.names('application/pdf; name=a.pdf', '%PDF', report), [('a.pdf', b'%PDF')])
        self.assertEqual(len(self.names('message/rfc822', 'Subject: x\r\n\r\nThe whole mail', report)), 1)
        for own in ('message/delivery-status', 'message/disposition-notification', 'message/feedback-report', 'text/rfc822-headers'):
            self.assertEqual(self.names(own, 'Reporting-MTA: dns; x.example', report), [], own)
            self.assertEqual(len(self.names(own, 'A: ' + 'x' * mime.SIGNATURE_MAX, report)), 1, own)

    def test_what_belongs_to_a_mail_is_no_file(self):
        self.assertEqual(self.names('text/calendar; name=invite.ics', 'BEGIN:VCALENDAR'), [])
        self.assertEqual(self.names('application/pgp-signature; name=signature.asc', 'abc', 'multipart/signed'), [])
        self.assertEqual(self.names('text/html', '<p>Hi</p>'), [])
        self.assertEqual(mime.attached(written('application/pkcs7-mime; name=smime.p7m', 'MIIB',
                                               'Content-Transfer-Encoding: base64\r\n')), [])


class Calls(unittest.TestCase):
    """The real call to the ERP: signed, and every unclear answer is "later"."""

    def test_what_counts_as_an_answer(self):
        erp = mail_filter.Erp({'erp': 'http://erp.example', 'site': 'erp.example.com', 'key': 'K' * 40, 'line': LINE})
        sent = []

        def answered(body):
            def opened(request, timeout):
                sent.append(request)
                return contextlib.closing(io.BytesIO(body))
            return mock.patch('urllib.request.urlopen', opened)
        with answered(b'{"message": {"ok": true, "x": 1}}'):
            self.assertEqual(erp.good('a.b', {'q': 1}, 5)['x'], 1)
        for body in (b'<html>', b'{}', b'{"message": null}', b'{"message": {"ok": 1}}', b'{"message": {"ok": false}}',
                     b'{"message": {"ok": false, "code": "busy", "retry": true}}'):
            with answered(body), self.assertRaises(mail_filter.Later, msg=body):
                erp.good('a.b', {}, 5)
        with answered(b'{"message": {"ok": false, "code": "reference_ended", "retry": false}}'), \
                self.assertRaisesRegex(mail_filter.Refused, '^reference-ended$'):
            erp.good('a.b', {}, 5)
        with mock.patch('urllib.request.urlopen', side_effect=OSError('erp.example')), \
                self.assertRaisesRegex(mail_filter.Later, '^a.b OSError$'):
            erp.good('a.b', {}, 5)
        for error, kind in ((http.client.IncompleteRead(b''), mail_filter.Later), (TimeoutError(), mail_filter.TooSlow),
                            (urllib.error.URLError(TimeoutError()), mail_filter.TooSlow)):
            with mock.patch('urllib.request.urlopen', side_effect=error), self.assertRaises(mail_filter.Later) as said:
                erp.good('a.b', {}, 5)
            self.assertIs(type(said.exception), kind)
        with answered(b'{"message": {"ok": false, "code": "limit", "retry": true}}'), self.assertRaises(mail_filter.Left):
            erp.good('a.b', {}, 5)
        from erpnext_drive_integrations.notifications import mail_rules
        request = sent[0]
        self.assertTrue(mail_rules.signed(['K' * 40], request.data, request.get_header('X-signature')))
        self.assertEqual(request.get_header('X-frappe-site-name'), 'erp.example.com')


class Parts(unittest.TestCase):
    def test_the_bytes_outside_a_changed_text_are_the_same_ones(self):
        sent = (b'Subject: a\r\nContent-Type: multipart/mixed; boundary="b"\r\n\r\npre\r\n--b\r\nX-Odd:no space\r\n'
                b'Content-Type: text/plain; charset=iso-8859-1; format=flowed\r\nContent-Transfer-Encoding: quoted-printable\r\n\r\n'
                b'caf=E9 one\r\n--b  \r\nContent-Type: application/pdf; name=a.pdf\r\n\r\nABC\r\n\r\n--b--\r\nafter\r\n')
        found = mime.parts(sent)
        self.assertEqual([p.kind for p in found], ['multipart/mixed', 'text/plain', 'application/pdf'])
        self.assertEqual(mime.text(sent, found[1]), 'café one')
        body, top = mime.with_texts(sent, [(found[1], 'café two')])
        after = sent.split(b'\r\n\r\n', 1)[0] + b'\r\n\r\n' + body
        again = mime.parts(after)
        self.assertEqual((top, mime.text(after, again[1])), ({}, 'café two'))
        self.assertIn('format=flowed', again[1].headers['content-type'])
        self.assertIn(b'X-Odd:no space\r\n', after)
        self.assertTrue(after.startswith(sent.split(b'X-Odd')[0].rsplit(b'--b\r\n')[0]))
        self.assertTrue(after.endswith(sent[sent.index(b'--b  \r\n'):]))



class BetweenColleagues(Case):
    """A new mail only to our own people (docs/guides/mail-between-colleagues.md)."""
    REFUSED = '554 5.7.1 internal-mail Write to colleagues in Chat.'

    def setUp(self):
        super().setUp()
        self.erp.switches.update(inside_mail=True, refuse_files_inside=False)
        self.erp.answer = {'ok': True, 'verdict': 'refused'}
        self.filter.beat()

    def send(self, made=None, to=(OTHER,), user=OURS):
        said, after, _ = self.ask(raw(made or mail(to=OTHER)), user=user, to=to, sender=OURS)
        self.assertNotIn(b'x-cloud-', after.lower() if said == 'pass' else b'')
        return said

    def counted(self):
        found = {name: number for name, number in self.filter.counts.items() if name.startswith('inside_')}
        self.filter.counts.clear()
        return found

    def test_a_new_mail_is_refused_with_a_sentence_and_the_erp_hears_only_who_sends_to_whom(self):
        self.assertEqual((self.send(), self.counted()), (self.REFUSED, {'inside_refused': 1}))
        (call, question), = [row for row in self.erp.asked if row[0] != 'mail_arrivals.beat']
        self.assertEqual((call, question), ('inside_mail.may_send', {'sender': OURS, 'from': OURS, 'recipients': [OTHER],
                                                                     'message_id': 'one@supplier.example', 'reference': None}))

    def test_the_other_answers_let_it_go_and_are_counted(self):
        for verdict, counts in (('warn', {'inside_sent': 1}), ('allowed', {'inside_allowed': 1}), ('mixed', {'inside_mixed': 1}), ('unknown', {'inside_unchecked': 1}), ('other', {})):
            self.erp.answer = {'ok': True, 'verdict': verdict}
            self.assertEqual((self.send(), self.counted()), ('pass', counts), verdict)
        for fault in (mail_filter.Later('x'), mail_filter.Refused('x'), mail_filter.Left('limit')):
            self.erp.fail = {'inside_mail.may_send': fault}
            self.assertEqual((self.send(), self.counted()), ('pass', {'inside_unchecked': 1}), 'no fault of ours stops a mail')

    def test_an_answer_and_a_forward_go_and_our_header_leaves_with_no_mail(self):
        for more in ({'In_Reply_To': '<a@b.example>'}, {'References': '<a@b.example>'}, {'X_Cloud_Forwarded': 'a@b.example'}, {'X_Cloud_Forwarded': 'yes'}):
            self.assertEqual((self.send(mail(to=OTHER, **more)), self.counted()), ('pass', {'inside_answer': 1}), more)
        self.assertFalse(self.erp.calls('inside_mail.may_send'))
        self.assertEqual(self.send(mail(to='c@outside.example', X_Cloud_Forwarded='yes'), to=['c@outside.example']), 'pass')
        self.erp.switches['inside_mail'] = False
        self.filter.beat()
        self.assertEqual(self.send(mail(to=OTHER, X_Cloud_Forwarded='yes')), 'pass', 'the header goes also when the rule is off')

    def test_the_addresses_it_really_goes_to_count_and_not_the_written_ones(self):
        self.assertEqual((self.send(mail(to='c@outside.example')), self.counted()), (self.REFUSED, {'inside_refused': 1}))
        self.assertEqual((self.send(to=[OTHER, 'c@outside.example']), self.counted()), ('pass', {'inside_copy': 1}))
        self.assertEqual((self.send(mail(to='c@outside.example'), to=['c@outside.example', OTHER]), self.counted()), ('pass', {}))

    def test_an_address_under_our_domain_is_ours_as_in_the_business_system(self):
        from erpnext_drive_integrations.file_links import mail_rules
        own = OURS.partition('@')[2]
        for domain in (own, 'site.' + own, 'not' + own, own + '.example', 'outside.example'):
            address = 'c@' + domain
            self.assertEqual(self.filter.ours(address), not mail_rules.outside(address, [own]), domain)
        self.assertEqual(self.send(mail(to='c@site.' + own), to=['c@site.' + own]), self.REFUSED)

    def test_what_is_no_letter_of_a_person_goes(self):
        self.assertEqual((self.send(user=''), self.counted()), ('pass', {}), 'an arriving mail')
        receipt = written('multipart/report; report-type=disposition-notification; boundary=q', '--q\r\n\r\nread\r\n--q--\r\n')
        self.assertEqual(self.ask(receipt, user=OURS, to=[OTHER], sender=OURS)[0], 'pass')
        self.erp.switches['inside_mail'] = False
        self.filter.beat()
        self.assertEqual((self.send(), self.erp.calls('inside_mail.may_send')), ('pass', []))


if __name__ == '__main__':
    unittest.main()
