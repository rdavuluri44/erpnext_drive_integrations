"""The ERP's own mails carry links, not files (P17, P182): the rules of `file_links/erp_mail_rules.py` on mails as Frappe writes them (P182).

How the queue uses them, with the real Frappe, MariaDB and a mail server that listens: tools/new_site/erp_mails.py (the check "New site").

These checks fail if a file stays in a mail, whatever way it is in there; if a small picture of the text is lost; if the links stand in only one
of the two texts, or outside the page; if a text with other letters breaks; or if a full copy leaves with other bytes than the recorded ones.
"""
import base64
import sys
import unittest
from datetime import datetime
from email import encoders, message_from_bytes, policy
from email.charset import QP, Charset
from email.mime.application import MIMEApplication
from email.mime.base import MIMEBase
from email.mime.image import MIMEImage
from email.mime.message import MIMEMessage
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from erpnext_drive_integrations.file_links import erp_mail_rules as mails  # noqa: E402

PAGE = ('<html><body><table><tr><td class="email-body-cell"><div><p>Grüße, ₹ 500 = fine</p>{0}</div></td></tr>'
        '<tr><td class="email-footer-cell"><div>Sent by us</div></td></tr></table></body></html>')
PDF = b'%PDF ' + bytes(range(256)) * 9
KB = 1024


def charset():
    out = Charset('utf-8')
    out.body_encoding = QP
    return out


def mail(html=PAGE.format(''), files=(), pictures=()):
    """As `frappe.email.email_body` puts a mail together."""
    root, both = MIMEMultipart('mixed', policy=policy.SMTP), MIMEMultipart('alternative', policy=policy.SMTP)
    root.attach(both)
    root['Subject'], root['To'], root['Message-Id'] = 'Order', 'a@example.com, b@example.com', '<1@example.com>'
    both.attach(MIMEText('Grüße, ₹ 500 = fine\n<!--unsubscribe_url-->', 'plain', charset(), policy=policy.SMTP))
    page = MIMEText(html, 'html', charset(), policy=policy.SMTP)
    if pictures:
        related = MIMEMultipart('related', policy=policy.SMTP)
        related.attach(page)
        for ident, content in pictures:
            part = MIMEImage(content, 'png')
            part.add_header('Content-Disposition', 'inline', filename=f'{ident}.png')
            part.add_header('Content-ID', f'<{ident}>')
            related.attach(part)
        both.attach(related)
    else:
        both.attach(page)
    for part in files:
        root.attach(part)
    return root.as_string()


def attached(name, content=PDF):
    part = MIMEApplication(content)
    if name:
        part.add_header('Content-Disposition', 'attachment', filename=name)
    return part


def texts(message):
    return {part.get_content_type(): part.get_payload(decode=True).decode() for part in mails.read(message).walk() if part.get_content_maintype() == 'text'}


class Taking(unittest.TestCase):
    def test_every_attached_file_is_taken_out_whatever_way_it_is_in_there(self):
        page = MIMEText('<p>a report</p>', 'html', 'utf-8')
        page.add_header('Content-Disposition', 'attachment', filename='report.html')
        notes = MIMEText('Größe;1\n', 'csv', 'utf-8')
        notes.add_header('Content-Disposition', 'inline', filename='Größe.csv')
        nameless = attached(None)
        message = mail(files=[attached('order.pdf'), page, notes, nameless])
        found = mails.files_in(message, 300 * KB)
        self.assertEqual([name for name, _ in found], ['order.pdf', 'report.html', 'Größe.csv', 'file.bin'])
        self.assertEqual((found[0][1], found[1][1], found[2][1].decode().strip()), (PDF, b'<p>a report</p>', 'Größe;1'))
        thin = mails.without_files(message, 300 * KB)
        self.assertEqual(mails.files_in(thin, 300 * KB), [])
        self.assertEqual(texts(thin), texts(mail()))
        for header in ('Subject', 'To', 'Message-Id'):
            self.assertEqual(mails.read(thin)[header], mails.read(message)[header])

    def test_an_attached_mail_is_one_file_and_its_text_gets_no_links(self):
        inner = b'Subject: The offer\r\nContent-Type: text/plain\r\n\r\nTheir own words\r\n'
        as_frappe = MIMEBase('message', 'rfc822')       # as Frappe adds an .eml: base64, although it is a mail
        as_frappe.set_payload(inner)
        encoders.encode_base64(as_frappe)
        for part in (as_frappe, MIMEMessage(message_from_bytes(inner, policy=policy.SMTP))):
            part.add_header('Content-Disposition', 'attachment', filename='offer.eml')
            message = mail(files=[part])
            (name, content), = mails.files_in(message, 300 * KB)
            self.assertEqual((name, content.replace(b'\r\n', b'\n')), ('offer.eml', inner.replace(b'\r\n', b'\n')))
            linked = mails.with_links(message, '<p>LINK</p>', 'LINK')
            self.assertEqual(linked.count('LINK'), 2, 'not into the mail inside')
            thin = mails.without_files(message, 300 * KB)
            self.assertNotIn('rfc822', thin)
            self.assertEqual(mails.files_in(thin, 300 * KB), [])
        self.assertEqual(mails.files_in(mails.with_files(mail(), [('offer.eml', inner)], 'FC-1'), 300 * KB), [('offer.eml', inner)])

    def test_the_word_for_the_filter_is_ours_alone(self):
        word = lambda message: mails.read(message).get_all(mails.CHECKED_HEADER)  # noqa: E731
        forged = mails.CHECKED_HEADER + ': checked\n' + mail()
        self.assertIsNone(word(mails.with_links(forged, '<p>x</p>', 'x')))
        self.assertEqual(word(mails.with_links(forged, '<p>x</p>', 'x', to_outside=True)), ['checked'])
        other = mail(PAGE.format('<a href="https://erp.example.com/received-file?id=1">another file</a>'))
        self.assertIsNone(word(mails.with_links(other, '<p>x</p>', 'x', to_outside=True)), 'a link somebody wrote is not checked by us')

    def test_a_mail_loses_the_word_for_the_filter_when_it_comes_into_the_queue(self):
        clean = mail()
        self.assertEqual(mails.without_word(clean), clean)
        for name in (mails.CHECKED_HEADER, mails.CHECKED_HEADER.lower()):
            out = mails.without_word(f'{name}: checked\n{clean}')
            self.assertIsNone(mails.read(out)[mails.CHECKED_HEADER])
            self.assertEqual((texts(out), mails.read(out)['Subject']), (texts(clean), 'Order'))
        said = mail(PAGE.format(f'{mails.CHECKED_HEADER}: checked'))
        self.assertEqual(mails.without_word(said), said, 'in the text it is only a word')
        self.assertIsNone(mails.without_word(None))

    def test_an_address_is_found_and_compared_whatever_way_a_person_wrote_it(self):
        for text, found in ((None, set()), ('none', set()), (' A@X.example ', {'a@x.example'}), ('Ann <a@x.example>', {'a@x.example'}),
                            ('a@x.example, B <b@x.example>;c@x.example\nd+e@x.example', {'a@x.example', 'b@x.example', 'c@x.example', 'd+e@x.example'})):
            self.assertEqual(mails.addresses(text), found)
        for sign in "'!#$%&*+-/=?^_`{|}~.éßñ":
            own = f'd{sign}souza@x.example'
            for text in (own, f'Ann <{own}>', f'"Souza, Ann" <{own}>', f"'{own}'", f'({own}), b@x.example', f'{own};b@x.example', f'mailto:{own}'):
                with self.subTest(text=text):
                    self.assertEqual(mails.addresses(text) - {'b@x.example'}, {own})
        self.assertEqual(mails.addresses('e\u0301va@x.example'), {'éva@x.example'}, 'one letter, however it was typed')
        self.assertEqual(mails.addresses('"x, ann@y.example"@z.example "ann"@y.example'), set(), 'what we cannot read is nobody, never somebody else')
        self.assertEqual([mails.plain(a) for a in ('Family+a@x.example', 'family@x.example', '+a@x.example')], ['family@x.example'] * 2 + ['+a@x.example'])

    def test_only_a_small_picture_the_text_shows_stays(self):
        logo, big, loose = b'\x89PNG' + b'1' * 500, b'\x89PNG' + b'2' * 21 * KB, b'\x89PNG' + b'3' * 500
        page = PAGE.format('<img src="cid:logo"><img src="cid:big">')
        message = mail(page, pictures=[('logo', logo), ('big', big), ('loose', loose)])
        self.assertEqual([name for name, _ in mails.files_in(message, 20 * KB)], ['big.png', 'loose.png'])
        thin = mails.without_files(message, 20 * KB)
        self.assertEqual([part.get_payload(decode=True) for part in mails.read(thin).walk() if part.get_content_maintype() == 'image'], [logo])


class Links(unittest.TestCase):
    HTML, TEXT = '<div data-file-links="1"><a href="https://erp.example.com/file-link#Ab=1">Größe.pdf</a></div>', 'Größe.pdf: https://erp.example.com/file-link#Ab=1'

    def test_the_links_stand_in_both_texts_after_the_mails_own_words(self):
        for page in (PAGE.format(''), '<html><body><p>Grüße, ₹ 500 = fine</p></body></html>', '<p>Grüße, ₹ 500 = fine</p>'):
            with self.subTest(page=page[:30]):
                out = texts(mails.with_links(mail(page), self.HTML, self.TEXT))
                html = out['text/html']
                self.assertEqual(html.count(self.HTML), 1)
                self.assertLess(html.index('Grüße, ₹ 500 = fine'), html.index(self.HTML))
                for after in ('email-footer-cell', 'Sent by us', '</body>'):
                    if after in page:
                        self.assertLess(html.index(self.HTML), html.index(after))
                self.assertEqual(html.replace(self.HTML, '').replace('\r', '').replace('\n', ''), page)
                self.assertIn('Grüße, ₹ 500 = fine', out['text/plain'])
                self.assertTrue(out['text/plain'].rstrip().endswith(self.TEXT))

    def test_what_frappe_fills_in_later_is_still_found_and_the_texts_are_quoted_printable(self):
        message = mails.with_links(mail(), self.HTML, self.TEXT)
        self.assertIn('<!--unsubscribe_url-->', message)
        self.assertEqual({part['Content-Transfer-Encoding'] for part in mails.read(message).walk() if part.get_content_maintype() == 'text'},
                         {'quoted-printable'})
        self.assertLess(max(len(line) for line in message.splitlines()), 200)

    def test_a_mail_that_was_only_a_file_has_the_links_as_its_text(self):
        root = MIMEMultipart('mixed', policy=policy.SMTP)
        root.attach(attached('order.pdf'))
        out = mails.with_links(mails.without_files(root.as_string(), KB), self.HTML, self.TEXT)
        self.assertEqual((mails.files_in(out, KB), out.count('file-link#')), ([], 1))


class FullCopy(unittest.TestCase):
    FILES = [('order.pdf', PDF), ('Größe.txt', 'Zeile eins\nZeile zwei\r\n₹ 500'.encode()), ('page.html', b'<p>x</p>\n')]

    def recorded(self, files):
        return '\n'.join(f'{name}\t{len(content)}\t{mails.digest(content)}' for name, content in files)

    def test_exactly_the_recorded_bytes_leave_with_one_header(self):
        message = mails.with_files(mail(), self.FILES, 'REC-1')
        again = mails.with_files(mails.without_files(message, KB), self.FILES, 'REC-1')
        for out in (message, again):
            self.assertEqual(out.count(f'{mails.FULL_COPY_HEADER}: REC-1'), 1)
            self.assertEqual(mails.read(out).get_all(mails.FULL_COPY_HEADER), ['REC-1'])
            self.assertEqual(mails.files_in(out, 300 * KB), self.FILES)
            parts = [part for part in mails.read(out).walk() if part.get_content_disposition() == 'attachment']
            self.assertEqual({part['Content-Transfer-Encoding'] for part in parts}, {'base64'})
            self.assertEqual(base64.b64decode(parts[1].get_payload()), self.FILES[1][1], 'the bytes on the way, with their line ends')
        self.assertTrue(mails.as_recorded([(len(c), mails.digest(c)) for _, c in self.FILES], self.recorded(self.FILES)))

    def test_one_other_file_or_none_is_not_the_recorded_copy(self):
        record, given = self.recorded(self.FILES[:2]), [(len(c), mails.digest(c)) for _, c in self.FILES]
        self.assertFalse(mails.as_recorded(given, record))
        self.assertFalse(mails.as_recorded([], record))
        self.assertFalse(mails.as_recorded(given[:1], ''))
        self.assertTrue(mails.as_recorded([(str(given[0][0]), given[0][1].upper())], record))


class Waiting(unittest.TestCase):
    def test_the_queue_row_says_since_when_its_files_wait(self):
        moment = datetime(2026, 12, 29, 16, 5, 9)
        self.assertEqual(mails.waits_since(mails.waits(moment)), moment)
        for other in (None, '', mails.WAITS, 'Traceback', mails.waits(moment) + ' x'):
            self.assertIsNone(mails.waits_since(other))

    def test_a_mail_tries_again_after_a_minute_and_at_least_every_hour(self):
        self.assertEqual([mails.wait_minutes(n) for n in (0, 1, 2, 3, 7, 8, 400)], [1, 1, 2, 4, 60, 60, 60])

    def test_a_payslips_mail_holds_no_amount(self):
        self.assertEqual(mails.SLIP_TEXT.format(month='November 2026'), 'Your payslip for November 2026 is ready.')


if __name__ == '__main__':
    unittest.main()
