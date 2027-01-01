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
import file_rule  # noqa: E402
import mail_filter  # noqa: E402
import mime_parts as mime  # noqa: E402
import reader  # noqa: E402
from erpnext_drive_integrations.file_links import incoming, programs  # noqa: E402
from test_file_requests import Files as Made  # noqa: E402

Files = type('Files', (), {name: Made.__dict__[name] for name in ('zipped', 'office', 'deflated')})      # its files, not its tests
del Made
RULE = {'refused': sorted(file_rule.DEFAULT), 'more': []}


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

    def test_com_pl_and_run_are_also_the_end_of_an_address(self):
        """A space, "www." and an "@" weigh the same: what runs is refused under each of them, and so is what nobody can look into."""
        def locked(name, data):
            made = bytearray(Files.zipped(name, content=data))
            made[made.index(b'PK\1\2') + 8] |= 1
            return bytes(made)
        shown = (b'%PDF-1.7\n1 0 obj', b'\x89PNG\r\n\x1a\n', b'\xff\xd8\xff\xe0', b'GIF89a', b'RIFF\1\2\3\4WEBPVP8 ')
        for name, address in (
                ('Site list www.example.com', True), ('my tool.pl', True), ('my tool.com', True), ('Notes 12.run', True), ('Notes%2012.run', True), ('www.b.pl', True),
                ('WWW.B.PL', True), ('info@firm.com', True), ('info%40firm.com', True), ('a@b.pl', True), ('a/www.b.pl', True),
                ('order-firm.com', False), ('tool.pl', False), ('night.run', False), ('my tools/tool.pl', False), ('a@b/tool.pl', False), ('www.b/tool.pl', False), ('tool .pl', False)):
            kind = name.rsplit('.')[-1].lower()
            for data in shown:
                self.assertIsNone(self.program(data, name), name)
                self.assertIsNone(self.program(Files.zipped(name, content=data), 'a.zip'), name)
                self.assertIsNone(self.program(Files.deflated(**{name: data}), 'a.zip'), name)
            for data, plain in ((b'MZ\x90\0', kind), (b'\x7fELF', kind), (b'#!/usr/bin/perl', kind), (b'words', None if address else kind)):
                self.assertEqual(self.program(data, name), plain, (name, data))
                self.assertEqual(self.program(Files.zipped(name, content=data), 'a.zip'), plain, (name, data))
                self.assertEqual(self.program(locked(name, data), 'a.zip'), kind, (name, data, 'locked'))
        for name in ('my setup.exe', 'www.exe', 'info@firm.exe', 'plan.exe'):
            for data in (b'words', *shown):
                self.assertEqual(self.program(data, name), 'exe', name)

    def test_an_empty_file_and_what_a_mac_keeps_beside_a_file(self):
        beside = b'\0\5\x16\7\0\2\0\0Mac OS X'
        for packed in (lambda name, data: Files.zipped(name, 'b.txt', content=data), lambda name, data: Files.zipped(name, content=data), lambda name, data: Files.deflated(**{name: data})):
            self.assertIsNone(self.program(packed('Offer v2.pl', b''), 'a.zip'))
            self.assertEqual(self.program(packed('offer.pl', b''), 'a.zip'), 'pl')
            self.assertIsNone(self.program(packed('__MACOSX/._order-firm.com', beside), 'a.zip'))
            for name in ('order-firm.com', 'a._b.com', '._/order-firm.com'):
                self.assertEqual(self.program(packed(name, beside), 'a.zip'), 'com', name)
            self.assertEqual(self.program(packed('._order-firm.com', b'words'), 'a.zip'), 'com')
            self.assertEqual(self.program(packed('._order.exe', beside), 'a.zip'), 'exe')
        self.assertIsNone(self.program(b'', 'Offer v2.pl'))
        out = io.BytesIO()
        with zipfile.ZipFile(out, 'w', zipfile.ZIP_BZIP2) as archive:
            archive.writestr('Offer v2.pl', b'words')
        self.assertEqual(self.program(out.getvalue(), 'a.zip'), 'pl', 'nobody can look into it')

    def test_a_file_counts_once_and_a_limit_is_told(self):
        def many(count, name='a%d.txt'):
            return Files.zipped(*(name % n for n in range(count)))

        def found(data, **more):
            room = programs.Room(**more)
            return programs.program(io.BytesIO(data), ['a.zip'], room), room.names, room.unseen
        whole = many(900)
        for why, data in (('whole', whole), ('no end', whole[:-22]), ('another name before one file', whole.replace(b'a7.txt', b'b7.txt', 1))):
            self.assertIn(found(data, names=2000), ((None, 1100, False), (None, 1099, False)), why)
        real = programs._begins
        with mock.patch.object(programs, '_begins', side_effect=real) as unpacked:
            found(whole[:-22])
        self.assertEqual(unpacked.call_count, 900)
        for why, data, more in (('names', whole, {'names': 800}), ('names, no end', whole[:-22], {'names': 800}), ('names of one zip', many(programs.ZIP_NAMES + 1), {}),
                                ('bytes', whole, {'size': 100}), ('one file', Files.zipped('b.zip', content=many(900)), {'one': 5000}),
                                ('depth', Files.zipped('b.zip', content=Files.zipped('b.zip', content=Files.zipped('b.zip', content=Files.zipped('b.txt')))), {})):
            answer = found(data, **more)
            self.assertEqual((answer[0], answer[2]), (None, True), why)
        self.assertFalse(found(Files.zipped('b.zip', content=Files.zipped('b.docx', content=Files.zipped('word/document.xml'))))[2])

    def test_a_program_in_the_second_zip_of_a_mail(self):
        def arrived(*zips):
            sent = b'Content-Type: multipart/mixed; boundary=q\r\n\r\n' + b''.join(
                b'--q\r\nContent-Type: application/zip; name=a.zip\r\nContent-Transfer-Encoding: base64\r\n\r\n' + base64.encodebytes(one) for one in zips) + b'--q--\r\n'
            for take in (True, False):
                answer = reader.arrived(sent, {'files': True, 'rule': RULE, 'take': take}, Sink())
                yield [row['no'][1] for row in answer.get('files', []) + answer['refused'] if row['no']], answer['partly']
        first = Files.zipped(*(f'a{n}.txt' for n in range(programs.ZIP_NAMES)))
        for one in (first, first[:-22], first.replace(b'a7.txt', b'b7.txt', 1)):
            self.assertEqual(list(arrived(one, Files.zipped('setup.exe'))), [(['exe'], False)] * 2)
        self.assertEqual(list(arrived(first, Files.zipped('note.txt'))), [([], False)] * 2)
        self.assertEqual(list(arrived(*[first] * 4, Files.zipped('note.txt'))), [([], True)] * 2)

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

    def test_the_names_of_a_zip_whose_list_python_does_not_read(self):
        """Beside these cases, on 1 January 2027, two trials with 30,000 zips each that hold setup.exe, and none was missed:
        `random.Random(5)`: one to three bytes changed in the list or the end (not in the name, the marks, the lengths and the mark of a password); before, 5,434 were missed.
        `random.Random(6)`: a false line added to the list, the line of setup.exe taken out, any bytes changed, the end damaged or gone; before, 23,285 were missed.
        1,500 whole zips were refused or let through as before."""
        def zipped(*names, comment=b'', **more):
            out = io.BytesIO()
            with zipfile.ZipFile(out, 'w') as archive:
                archive.comment = comment
                for name in names:
                    entry = zipfile.ZipInfo(name)
                    entry.extra = b'\xfe\xca\2\0ab' if name in more.get('extra', ()) else b''
                    archive.writestr(entry, more.get('content', b'words'))
            return bytearray(out.getvalue())

        def changed(data, where, at, put):
            data = bytearray(data)
            begin = data.rindex(where) + at if where == b'PK\5\6' else data.index(where) + at
            data[begin:begin + len(put)] = put
            return bytes(data)
        listed, end, words = b'PK\1\2', b'PK\5\6', {}
        for name in ('setup.exe', 'inner.zip', 'plan.pdf'):
            inside = {'content': bytes(zipped('setup.exe'))} if name == 'inner.zip' else {'content': b'MZ\0\0'} if name == 'plan.pdf' else {}
            plain = zipped('note.txt', name, **inside)
            letter = zipped('n\u00f6te.txt', name, **inside)
            size, start = (int.from_bytes(plain[plain.rindex(end) + at:plain.rindex(end) + at + 4], 'little') for at in (12, 16))
            two = bytes(plain[:start + size]) + bytes(zipped('note.txt'))
            two = changed(two, end, 16, start.to_bytes(4, 'little'))
            first = plain.index(listed, start + 4) - start
            words[name] = {
                'a version nobody has': changed(plain, listed, 6, b'\x63\0'),
                'a broken letter': changed(letter, listed, 47, b'\xff'),
                'a wrong length in the extra field': changed(zipped('note.txt', name, extra=['note.txt'], **inside), listed, 46 + 8 + 2, b'\xff\xff'),
                'a list that is too long': changed(plain, end, 12, (size + 9).to_bytes(4, 'little')),
                'a list that is too short': changed(plain, end, 12, (size - 9).to_bytes(4, 'little')),
                'only the last file in the list': changed(plain, end, 12, (size - first).to_bytes(4, 'little')),
                'no list': changed(plain, end, 8, bytes(8)),
                'more files than there are': changed(plain, end, 10, b'\xff\xfe'),
                'many disks': changed(plain, end, 4, b'\5\0\5\0'),
                'no end': bytes(plain[:-22]),
                'no list and no end': bytes(plain[:start]),
                'a wrong comment length': changed(plain, end, 20, b'\xff\0'),
                'a comment behind it': changed(zipped('note.txt', name, comment=b'c' * 900, **inside), listed, 6, b'\x63\0'),
                'two lists': two,
            }
        for name, cases in words.items():
            for why, data in cases.items():
                kind = 'content' if name == 'plan.pdf' else 'exe'
                self.assertEqual(self.program(data, 'a.zip'), kind, (name, why))
                self.assertEqual(self.program(Files.zipped('b.zip', content=data), 'a.zip'), kind, (name, why, 'in a zip'))
        for data in (bytes(zipped('note.txt', 'plan.pdf')), changed(zipped('note.txt', 'www.firm.com'), listed, 6, b'\x63\0'), bytes(zipped('note.txt'))[:-22],
                     b'PK\3\4' + bytes(200), b'PK\3\4' * 40000, b'PK\3\4' + b'PK\1\2' * 40000):
            self.assertIsNone(self.program(data, 'a.zip'), data[:40])
        self.assertEqual(self.program(changed(zipped('setup.exe', 'note.txt'), b'setup.exe', 0, b'notes.txt'), 'a.zip'), 'exe', 'the list says so')

    def test_a_false_line_in_the_list_hides_no_other_file(self):
        good = Files.zipped('setup.bat')
        start, end = good.index(b'PK\1\2'), good.rindex(b'PK\5\6')
        other = Files.zipped('note.txt')
        line = other[other.index(b'PK\1\2'):other.rindex(b'PK\5\6')]
        for why, data in (('instead', good[:start] + line + good[end:]), ('before', good[:start] + line + good[start:]), ('behind', good[:end] + line + good[end:]),
                          ('half a line', good[:start] + line[:30] + good[end:]), ('and no end', good[:start] + line)):
            self.assertEqual(self.program(data, 'a.zip'), 'bat', why)
        for at in (0, start):        # one name before the file, another one in the list
            other = good[:at] + good[at:].replace(b'setup.bat', b'plan1.txt', 1)
            self.assertEqual(self.program(other, 'a.zip'), 'bat', at)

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


class Lines(unittest.TestCase):
    """A line that names a file may be only so long, and only where it names one."""
    LONG = b'Content-Type: application/json' + b'\r\n    "a": "b",' * 700 + b'\r\n\r\nabc\r\n'
    PART = b'Content-Type: multipart/%s; boundary=q\r\n\r\n--q\r\n'

    def test_what_a_text_quotes_is_no_such_line(self):
        for before in (b'Subject: s\r\nMessage-ID: <a@b>\r\n\r\n', b'Subject: s\r\n\r\nPlease look:\r\n', b'Subject: s\r\n\r\nPlease look:\r\n\r\n',
                       self.PART % b'mixed' + b'Content-Type: text/plain\r\n\r\nPlease look:\r\n\r\n'):
            for sent in (before + self.LONG, (before + self.LONG).replace(b'\r', b'')):
                self.assertFalse(mime.too_long(sent), before)
                self.assertEqual(reader.arrived(sent, {'files': True, 'rule': RULE}, Sink())['refused'], [])

    def test_the_head_of_every_part_counts(self):
        mail = b'Content-Type: message/rfc822\r\n\r\n'
        for before in (b'', b'Subject: s\r\n', self.PART % b'mixed', self.PART % b'mixed' + b'\r\ntext\r\n--q\r\n', self.PART % b'digest' + b'\r\n', mail, mail + mail,
                       self.PART % b'mixed' + mail, self.PART % b'mixed' + mail.replace(b' ', b'\r\n '), mail + self.PART % b'mixed', b'Subject: s\r\n\r\ntext\r\n--q\r\nX: y\r\n'):
            for sent in (before + self.LONG, (before + self.LONG).replace(b'\r', b''), before.replace(b'\n', b'') + self.LONG):
                self.assertTrue(mime.too_long(sent), sent[:90])
        coded = b'Content-Type: message/rfc822\r\nContent-Transfer-Encoding: base64\r\n\r\n' + base64.encodebytes(self.LONG)
        self.assertEqual([row['no'][1] for row in reader.arrived(coded, {'files': True, 'rule': RULE}, Sink())['refused']], ['unreadable'])

    def test_many_places_beside_such_a_line_hold_nothing_up(self):
        for one in (b'--\n\n', b'message/\n\n', b'\r\r', b'--a\n'):
            begin = time.perf_counter()
            mime.too_long(b'A: /digest\n\n' + self.LONG + one * (1 << 20))
            self.assertLess(time.perf_counter() - begin, 2 * ALL_IN, one)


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
                    found = reader.arrived(sent, {'files': True, 'rule': RULE}, Sink())
                    peak = tracemalloc.get_traced_memory()[1]
                finally:
                    tracemalloc.stop()
                self.assertEqual([row['no'][1] for row in found.get('files', []) + found['refused']], ['content'], (above, line, end))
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
                found = reader.arrived(sent, {'files': True, 'take': take, 'rule': RULE, 'report': dice.random() < 0.3}, Sink())
                self.assertLess(time.perf_counter() - begin, 1.0, sent)
                self.assertTrue(any(row['no'] for row in found.get('files', []) + found['refused']), (turn, sent))
            self.assertTrue(mail_filter.FILES.search(sent), sent)


if __name__ == '__main__':
    unittest.main()
