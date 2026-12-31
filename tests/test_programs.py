"""What a program or script is (P17): `programs.py`, one text for the ERP and for the mail server's filter.

These checks fail if the two copies differ; if a program is missed or an ordinary file counts as one; or if a text made by a stranger
holds up the reading.
"""
import base64
import io
import random
import sys
import time
import tracemalloc
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(Path(__file__).resolve().parent), str(ROOT / 'integrations/mail/filter')]
import mail_filter  # noqa: E402
import mime_parts as mime  # noqa: E402
import reader  # noqa: E402
from erpnext_drive_integrations.file_links import incoming, programs  # noqa: E402
from test_file_requests import Files as Made  # noqa: E402

Files = type('Files', (), {name: Made.__dict__[name] for name in ('zipped', 'office', 'deflated')})      # its files, not its tests
del Made


class Programs(unittest.TestCase):
    def program(self, content, *names):
        return programs.program(io.BytesIO(content), names or ('plan.pdf',))

    def test_one_text_in_two_places(self):
        ours, filters = ROOT / 'erpnext_drive_integrations/file_links/programs.py', ROOT / 'integrations/mail/filter/programs.py'
        self.assertEqual(ours.read_text(encoding='utf-8'), filters.read_text(encoding='utf-8'), 'change one and copy it over the other')

    def test_programs_are_a_part_of_the_refused_kinds(self):
        self.assertLess(set(programs.KINDS), set(incoming.REFUSED_KINDS))
        self.assertFalse(set(programs.KINDS) & set('docm xlsm xla ppam rar 7z zip iso dmg html svg mdb bin website url'.split()))

    def test_what_is_a_program(self):
        zipped, exe = Files.zipped, b'MZ\x90\0\3'
        locked = bytearray(zipped('a.pdf', 'setup.exe'))
        for at in (6, locked.index(b'PK\1\2') + 8, locked.rindex(b'PK\1\2') + 8):
            locked[at] |= 1         # the mark of a password
        msi = bytearray(Files.office('WordDocument'))
        msi[1024 + 80:1024 + 96] = bytes.fromhex('84100c0000000000c000000000000046')
        deep = lambda n: zipped('a.zip', content=deep(n - 1)) if n else zipped('a.pdf', content=exe)  # noqa: E731
        for name, content, kind in (
                ('a.exe', b'x', 'exe'), ('a.pdf.BAT', b'x', 'bat'), ('a.exe. ', b'x', 'exe'), ('a.pdf', exe, 'content'), ('a.pdf', b'\x7fELF', 'content'),
                ('a.lnk', b'x', 'lnk'), ('a.doc', bytes(msi), 'msi'), ('a.doc', zipped('a.doc', content=bytes(msi)), 'msi'),
                ('a.url', b'[InternetShortcut]\r\nURL=file://10.0.0.1/x.exe', 'url'), ('a.zip', zipped('a.pdf', 'b/run.CMD'), 'cmd'),
                ('a.zip', zipped('x.rar', 'y.docm', 'z.exe'), 'exe'), ('a.zip', bytes(locked), 'exe'), ('a.zip', zipped('a.pdf', content=exe), 'content'),
                ('a.zip', zipped('a.zip', content=zipped('b.js')), 'js'), ('a.zip', deep(2), 'content'), ('a.dat', zipped('b.ps1'), 'ps1'),
                ('a.docx', zipped('word/document.xml', 'setup.exe'), 'exe'), ('a.odt', zipped('mimetype', 'Scripts/x.bat'), 'bat')):
            self.assertEqual(self.program(content, name), kind, (name, kind))
        for name, content in (
                ('a.pdf', b'%PDF-1.7'), ('a.txt', b'#!/bin/sh'), ('a.txt', b'MZ Motors, price list'), ('a.docm', b'x'), ('a.rar', b'Rar!\x1a\x07'),
                ('a.7z', b"7z\xbc\xaf'\x1c"), ('a.iso', b'x'), ('a.html', b'x'), ('a.svg', b'x'), ('a.bin', b'x'), ('a.mdb', b'x'), ('a.txt', b''),
                ('a.url', b'[InternetShortcut]\r\nURL=https://example.com/a.exe'), ('a.doc', Files.office('WordDocument', 'Macros')),
                ('a.docx', zipped('[Content_Types].xml', 'word/vbaProject.bin', 'word/embeddings/oleObject1.bin')), ('a.zip', b'PK\3\4broken'),
                ('a.odt', zipped('mimetype', 'Scripts/python/sums.py')), ('a.zip', zipped('a.pdf', 'b.xlsm')), ('a.zip', deep(3))):
            self.assertIsNone(self.program(content, name), name)

    def test_names_that_only_look_like_a_program_s(self):
        for name in ('Site list www.example.com', 'bill from www.firm.pl', 'Notes 12.run', 'www.example.com', 'Notes%2012.run', 'bill%20from%20firm.pl'):
            self.assertIsNone(self.program(b'words', name), name)
            self.assertIsNone(self.program(Files.zipped(name), 'a.zip'), name)
            self.assertEqual(self.program(b'MZ\x90\0', name), 'content', name)
        for name, kind in (('setup.com', 'com'), ('tool.pl', 'pl'), ('install.run', 'run'), ('my setup.exe', 'exe'), ('www.exe', 'exe')):
            self.assertEqual(self.program(b'words', name), kind, name)

    def test_every_name_counts(self):
        self.assertEqual(self.program(b'words', 'a.pdf', 'a.js'), 'js')
        self.assertIsNone(self.program(b'words', *[f'{n}.pdf' for n in range(50)] * 2))
        self.assertEqual(self.program(b'words', *(f'{n}.pdf' for n in range(51))), 'names')

    def test_a_shortcut_to_a_program_however_it_is_written(self):
        to = lambda where: f'[InternetShortcut]\r\nURL={where}\r\n'  # noqa: E731
        for data in (to('file://x/a.exe').encode('utf-16'), to('file://x/a.exe').encode('utf-16-le'), b'\xef\xbb\xbfURL=file://x/a.exe',
                     b'; ' + b'x' * 9000 + b'\r\n' + to('file://x/a.exe').encode(), b'[InternetShortcut]\rURL=file://x/a.exe', b'x' * (1 << 20)):
            self.assertEqual(self.program(data, 'a.url'), 'url', data[:20])
            self.assertEqual(self.program(Files.zipped('a.url', content=data), 'a.zip'), 'url', data[:20])
        for data in (to('https://example.com/').encode('utf-16'), b'; ' + b'x' * 9000 + b'\r\n' + to('https://example.com/').encode()):
            self.assertIsNone(self.program(data, 'a.url'))

    def test_a_zip_with_much_after_its_end(self):
        for more in (b'x' * 70000, b'PK\5\6' * 20 + b'x' * 70000):
            self.assertEqual(self.program(Files.zipped('a.pdf', 'setup.exe') + more, 'a.zip'), 'exe')
            self.assertIsNone(self.program(Files.zipped('a.pdf') + more, 'a.zip'))

    def test_a_program_in_a_zip_that_says_less_than_it_holds(self):
        lying = Files.deflated(a=b'MZ\x90\0' + bytes(500)).replace((504).to_bytes(4, 'little'), (3).to_bytes(4, 'little'))
        self.assertEqual(self.program(lying, 'a.zip'), 'content')


ALL_IN = 1.0        # seconds, for one megabyte of the worst letters; on a slow machine too
WORST = [one * ((1 << 20) // len(one)) for one in (' ', '\t', '9', '"', '\\', '(', ';', '=', "'", '%', '?', '=?', '?= =?', '=?a?q?', 'name', 'name*', 'name*0', 'name=', 'name="',
                                                  'filename ', '\r\n ', ';"', '";', 'content-type:', '\ncontent-type: ', 'disposition: ', '.', '/', '\0', 'url', 'url ', '\n ')]


class Time(unittest.TestCase):
    """Each text of a stranger's is read once: a megabyte of the worst letters takes no longer than one of others."""

    def quick(self, work, *given):
        for text in WORST:
            begin = time.perf_counter()
            work(text, *given)
            self.assertLess(time.perf_counter() - begin, ALL_IN, (work, text[:12]))

    def test_the_look_whether_a_mail_has_files(self):
        self.quick(lambda text: mail_filter.FILES.search(text.encode()))
        self.quick(lambda text: mail_filter.FILES.search(b'name' + text.encode()))

    def test_the_names(self):
        self.quick(lambda text: mime.every_name(['attachment; name' + text, text]))
        self.quick(lambda text: mime.every_name(['a; name="' + text]))
        self.quick(lambda text: programs.by_name(text))
        self.quick(lambda text: mime.too_long(b'Content-Type: a' + text.encode()))
        self.quick(lambda text: mime.too_long(text.encode()))

    def test_files(self):
        self.quick(lambda text: programs.program(io.BytesIO(text.encode()), ['a.url']))
        self.quick(lambda text: programs.program(io.BytesIO(programs.ZIP + text.encode()), ['a.zip']))

    def test_end_marks_are_asked_before_a_list_is_read(self):
        names = io.BytesIO()
        with zipfile.ZipFile(names, 'w') as archive:
            for n in range(5000):
                archive.writestr(f'{n}.txt', b'')
        for tail in (b'PK\5\6' * 100000, names.getvalue()[-22:] * 20000 + bytes(70000)):
            begin = time.perf_counter()
            programs.program(io.BytesIO(names.getvalue() + tail), ['a.zip'])
            self.assertLess(time.perf_counter() - begin, 2 * ALL_IN)

    def test_whole_mails(self):
        question = {'files': True, 'take': True, 'look': True, 'report': False}
        for text in WORST:
            for sent in (f'Content-Type: application/x-y; name{text}', f'Subject: s\r\nContent-Type: multipart/mixed; boundary=q\r\n\r\n--q\r\nContent-Disposition: a{text}'):
                for take in (True, False):
                    begin = time.perf_counter()
                    reader.arrived(sent.encode() + b'\r\n\r\nABC', dict(question, take=take), Sink())
                    self.assertLess(time.perf_counter() - begin, 2 * ALL_IN, (text[:12], sent[:12]))


class Memory(unittest.TestCase):
    """The reader may use five times the mail and 48 MB, and a mail whose reader has no more goes on unread."""

    def test_a_large_zip_in_a_zip_needs_no_more_than_three_times_the_mail(self):
        def packed(**files):
            out = io.BytesIO()
            with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as archive:
                for name, data in files.items():
                    archive.writestr(name, data)
            return out.getvalue()
        file = packed(a=packed(plan=random.Random(1).randbytes(8 << 20), setup=b'MZ\0\0'))
        for above in ('mixed', 'signed'):
            for line, end in ((57, b'\r\n'), (57, b' \r\n'), (3, b'\r\n')):
                coded = base64.b64encode(file)
                length = line // 3 * 4
                coded = b''.join(coded[at:at + length] + end for at in range(0, len(coded), length))
                sent = (f'From: a@supplier.example\r\nContent-Type: multipart/{above}; boundary=q\r\n\r\n--q\r\nContent-Type: application/zip; name=a.zip\r\n'
                        'Content-Transfer-Encoding: base64\r\n\r\n').encode() + coded + b'--q--\r\n'
                del coded
                tracemalloc.start()
                try:
                    found = reader.arrived(sent, {'files': True, 'look': True}, Sink())
                    peak = tracemalloc.get_traced_memory()[1]
                finally:
                    tracemalloc.stop()
                self.assertEqual([row['program'] for row in found.get('files', []) + found['programs']], ['content'], (above, line, end))
                self.assertLess(peak, 3 * len(sent) + (8 << 20), (above, line, end))

    def test_a_mail_is_read_the_same_with_its_long_stretches_taken_out(self):
        dice = random.Random(18)
        heads = ['Content-Type: text/plain', 'Content-Type: application/zip; name=a.zip', 'Content-Type: message/rfc822',
                 'Content-Type: multipart/mixed; boundary=q', 'Content-Type: multipart/report; boundary=z', 'Content-Transfer-Encoding: base64',
                 'Content-Transfer-Encoding: quoted-printable', 'Content-Transfer-Encoding: x-uuencode', 'Content-Disposition: attachment; filename=b.txt']
        lines = ['', '', '--q', '--z', '--q--', '--z--', ' folded', 'From here', '- x', 'TVqQAAMAAAAEAAAA//8AALgAAAA', 'TVqQ=', 'TVqQ AAMA ', 'begin 644 x',
                 'some text', 'a: b', '\xe4\xf6', 'x\ry', '=4D=5A=']
        same = lambda found: [(one.names, one.kind, b''.join(one.data.split()) if one.kind.startswith('message/') else one.data, one.returned, one.odd)  # noqa: E731
                              for one in found]
        taken = 0
        for _ in range(3000):
            sent = ''.join(''.join(one + dice.choice(('\r\n', '\n')) for one in dice.sample(heads, dice.randrange(4))) + '\r\n' * dice.randrange(2)
                           + ''.join(dice.choice(lines) + dice.choice(('\r\n', '\n')) for _ in range(dice.randrange(12)))
                           for _ in range(dice.randrange(1, 6))).encode('latin-1')
            whole = same(mime.every_file(sent, True))
            with mock.patch.object(mime, 'LEAN', 20):
                runs = mime.Runs()
                runs.read(sent)
                taken += bool(runs.kept)
                self.assertEqual(same(mime.every_file(sent, True)), whole, sent)
        self.assertGreater(taken, 1000)


class Sink:
    def put(self, data):
        return 0


class Attack(unittest.TestCase):
    """Made-up mails with odd heads around one program: it is found each time, and none takes long. The numbers are the same at every run."""

    def test_a_program_among_odd_parts(self):
        dice = random.Random(17)
        bits = ['name', 'filename', '*', '*0', '*1*', '=', '"', ';', ' ', '\t', '\\', "utf-8''", '%2E', '=?utf-8?B?', '=?x?Q?', '?=', '(', ')', '<', '\0', '\x7f', 'é', 'a.pdf', '9' * 30,
                '\r\n ', 'attachment', 'inline', ',', "'", '/']
        fields = ['Content-Type', 'Content-Disposition', 'Content-Transfer-Encoding', 'Content-ID', 'X-A']
        kinds = ['application/x-y', 'text/plain', 'image/png', 'message/rfc822', 'message/partial', 'text/calendar', 'multipart/mixed', 'application/pgp-signature']
        ways = ['Content-Type: application/x-y; name=b.exe', 'Content-Type: image/png; name=a.png\r\nContent-Disposition: inline; filename="b.js"',
                "Content-Type: application/x-y\r\nContent-Disposition: attachment; filename*=utf-8''b%2Ebat", 'Content-Type: application/x-y; name="=?utf-8?B?Yi5leGU=?="',
                'Content-Type: message/rfc822; name=b.vbs', 'Content-Type: application/x-y; name=b.pdf']

        def odd():
            return ''.join(f"{dice.choice(fields)}: {dice.choice(kinds)}; {''.join(dice.choice(bits) for _ in range(dice.randrange(1, 60)))}\r\n"
                           for _ in range(dice.randrange(1, 4)))
        for turn in range(1500):
            parts = [f'--q\r\n{odd()}\r\nABC\r\n' for _ in range(dice.randrange(4))]
            parts.insert(dice.randrange(len(parts) + 1), f'--q\r\n{dice.choice(ways)}\r\n\r\nMZ\0\0\r\n')
            above = dice.choice(['multipart/mixed', 'multipart/signed', 'multipart/related', 'multipart/report', 'multipart/alternative'])
            sent = (f'From: a@supplier.example\r\nSubject: s\r\nContent-Type: {above}; boundary=q\r\n\r\n' + ''.join(parts) + dice.choice(['--q--\r\n', ''])).encode()
            for take in (True, False):
                begin = time.perf_counter()
                found = reader.arrived(sent, {'files': True, 'take': take, 'look': True, 'report': dice.random() < 0.3}, Sink())
                self.assertLess(time.perf_counter() - begin, 1.0, sent)
                self.assertTrue(any(row['program'] for row in found.get('files', []) + found['programs']), (turn, sent))
            self.assertTrue(mail_filter.FILES.search(sent), sent)


if __name__ == '__main__':
    unittest.main()
